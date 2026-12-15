"""Styrelsens rum S5 (docs/plan/2026-12-14_styrelsens_rum.md): kommentarer. En tråd per dokument, kopplad till en
version. En kommentar kan markeras som klar. Kommentarer kräver inget lås."""
import sqlite3

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_styrelsens_rum_s1 import _h, logga_in_ledamot
from test_styrelsens_rum_s2 import SIDA, _soup, checka_in, checka_ut, redigera_text


def kommentera(client, text, nyckel="rutin_begaran"):
    return client.post(f"/api/styrdokument/{nyckel}/kommentar", data={"text": text}, headers=_h(client))


def test_kommentarer_i_en_trad_med_version_och_klar(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    assert checka_ut(client).status_code == 200
    assert checka_in(client, redigera_text(client) + "\nNy rad.\n", "Första ändringen").status_code == 200
    # Ordföranden checkar ut igen; ledamoten kommenterar ändå (inget lås behövs).
    assert checka_ut(client).status_code == 200
    logga_in_ledamot(client)
    form = _soup(client, SIDA).select_one("#kommentarer form[hx-post='/api/styrdokument/rutin_begaran/kommentar']")
    assert form is not None and form.select_one("textarea[name=text]")
    r = kommentera(client, "Ska telefonsamtal verkligen antecknas samma dag?")
    assert r.status_code == 200, r.text
    assert kommentera(client, "   ").status_code == 400
    assert kommentera(client, "x" * 2001).status_code == 400

    logga_in(client, "ADMIN")
    assert kommentera(client, "Jag håller med, det räcker inom en dag.").status_code == 200
    s = _soup(client, SIDA)
    k = s.select("#kommentarer .kommentar")
    assert [x.select_one(".kommentar-text").get_text(strip=True) for x in k] == [
        "Ska telefonsamtal verkligen antecknas samma dag?", "Jag håller med, det räcker inom en dag."]
    assert "Lena Ledamot" in k[0].get_text() and "version 1" in k[0].get_text()
    kid = int(k[0]["data-id"])
    knapp = k[0].select_one(f"form[hx-post='/api/styrdokument/kommentar/{kid}/klar'] button")
    assert knapp and "Markera som klar" in knapp.get_text()

    logga_in(client, "HUVUDMAN")
    assert client.post(f"/api/styrdokument/kommentar/{kid}/klar", headers=_h(client)).status_code == 200
    assert client.post(f"/api/styrdokument/kommentar/{kid}/klar", headers=_h(client)).status_code == 409
    assert client.post("/api/styrdokument/kommentar/99999/klar", headers=_h(client)).status_code == 404
    s = _soup(client, SIDA)
    oppna = [x.select_one(".kommentar-text").get_text(strip=True) for x in s.select("#kommentarer .kommentar:not(.klar)")]
    assert oppna == ["Jag håller med, det räcker inom en dag."]
    klara = s.select("#kommentarer details#kommentarer-klara .kommentar.klar")
    assert len(klara) == 1 and "Klar" in klara[0].get_text()
    # Loggen har ingen kommentarstext och inga namn.
    logg = [x[0] or "" for x in sqlite3.connect(db).execute("SELECT efter FROM audit_logg WHERE tabell = 'styrdok_kommentar'")]
    assert len(logg) == 3 and not any("telefonsamtal" in x.lower() or "Lena" in x for x in logg)


def test_kommentarerna_syns_inte_for_andra_roller(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    assert kommentera(client, "En fråga om rutinen.").status_code == 200
    assert kommentera(client, "En fråga om planen.", "plan_krankande").status_code == 200
    kid = rader(db, "SELECT MIN(id) FROM styrdok_kommentar")
    for roll in ("REVISOR", "EHT", "BESLUTSFATTARE"):
        logga_in(client, roll)
        assert kommentera(client, "Får jag?").status_code == 403, roll
        assert client.post(f"/api/styrdokument/kommentar/{kid}/klar", headers=_h(client)).status_code == 403, roll
    # Rektorn arbetar med planen mot kränkande behandling, men ser inte styrelsens kommentarer.
    logga_in(client, "BESLUTSFATTARE")
    s = _soup(client, "/installningar/styrdokument/plan_krankande")
    assert s.select_one("#kommentarer") is None and "En fråga om planen." not in s.get_text()
    assert kommentera(client, "x", "ihp").status_code in (403, 404)
