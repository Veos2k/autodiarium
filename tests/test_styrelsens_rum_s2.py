"""Styrelsens rum S2 (docs/plan/2026-12-14_styrelsens_rum.md): versioner, utcheckning och incheckning med ett lås.
B2 (beslut av användaren 2026-12-14): två personer kan aldrig skriva i samma dokument samtidigt. Låsets tider är F3
(förslag, inte beslutat): 30 minuter, förlängs av pulsen, som längst 8 timmar."""
import sqlite3
from datetime import timedelta

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_styrelsens_rum_s1 import _h, logga_in_ledamot

SIDA = "/installningar/styrdokument/rutin_begaran"


def _soup(client, url):
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def checka_ut(client, nyckel="rutin_begaran"):
    return client.post(f"/api/styrdokument/{nyckel}/checka-ut", headers=_h(client))


def checka_in(client, text, andring="", nyckel="rutin_begaran"):
    return client.post(f"/api/styrdokument/{nyckel}/checka-in", data={"text": text, "andring": andring}, headers=_h(client))


def redigera_text(client, nyckel="rutin_begaran"):
    s = _soup(client, f"/installningar/styrdokument/{nyckel}/redigera")
    return s.select_one("form[hx-post$='/checka-in'] textarea[name=text]").get_text()


@pytest.fixture
def klocka(monkeypatch):
    """Styr tiden i låset."""
    from diarium import styrdok_arbete
    nu = [styrdok_arbete._nu()]
    monkeypatch.setattr(styrdok_arbete, "_nu", lambda: nu[0])
    return nu


def test_checka_ut_redigera_checka_in_ger_versioner_med_skillnad(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    s = _soup(client, SIDA)
    assert "Ledigt" in s.select_one("#las").get_text()
    assert s.select_one("#las form[hx-post='/api/styrdokument/rutin_begaran/checka-ut'] button")

    r = checka_ut(client)
    assert r.status_code == 200 and r.headers["HX-Redirect"] == SIDA + "/redigera"
    sida = _soup(client, SIDA + "/redigera")
    puls = sida.select_one("[hx-post='/api/styrdokument/rutin_begaran/puls']")
    assert puls is not None and "every 60s" in puls["hx-trigger"]
    assert sida.select_one("form#sd-slapp[hx-post='/api/styrdokument/rutin_begaran/slapp']")
    assert "Släpp utan att spara" in sida.select_one("button[form=sd-slapp]").get_text()
    text = redigera_text(client)
    assert "Rutin" in text

    # Ändrad text kräver en rad om vad som ändrades.
    ny = text.rstrip() + "\n\nTelefonsamtal antecknas samma dag.\n"
    r = checka_in(client, ny)
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "andring"
    r = checka_in(client, ny, "La till telefonsamtal")
    assert r.status_code == 200, r.text
    assert r.headers["HX-Redirect"] == SIDA
    assert rader(db, "SELECT COUNT(*) FROM styrdok_las") == 0
    assert rader(db, "SELECT nr FROM styrdok_version WHERE nyckel = 'rutin_begaran'") == 1

    # Version 2 tar bort en rad.
    assert checka_ut(client).status_code == 200
    ny2 = ny.replace("Telefonsamtal antecknas samma dag.", "Telefonsamtal antecknas inom en dag.")
    assert checka_in(client, ny2, "Ändrade tiden för telefonsamtal").status_code == 200
    # Utan ändring: ingen ny version. Redigeraren skriver om tomma rader och indrag; det är ingen ändring.
    assert checka_ut(client).status_code == 200
    r = checka_in(client, redigera_text(client).replace("\n", "\n\n").replace("\n- ", "\n  - "))
    assert r.status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM styrdok_version WHERE nyckel = 'rutin_begaran'") == 2

    v = _soup(client, SIDA + "/versioner")
    rader_v = v.select("#versioner .version")
    assert [x["data-nr"] for x in rader_v] == ["2", "1"]
    assert "Ändrade tiden för telefonsamtal" in rader_v[0].get_text() and "Hugo Huvudman" in rader_v[0].get_text()
    assert "Telefonsamtal antecknas samma dag." in rader_v[0].select_one("del").get_text()
    assert "Telefonsamtal antecknas inom en dag." in rader_v[0].select_one("ins").get_text()
    assert "La till telefonsamtal" in rader_v[1].get_text()
    assert "Telefonsamtal antecknas samma dag." in " ".join(x.get_text() for x in rader_v[1].select("ins"))
    # Dokumentets sida visar den senaste versionen och länken till alla.
    s = _soup(client, SIDA)
    assert "Telefonsamtal antecknas inom en dag." in s.select_one("#text").get_text()
    assert s.select_one(f"a[href='{SIDA}/versioner']")
    # Loggen har ingen text och inga namn.
    logg = [r[0] for r in sqlite3.connect(db).execute(
        "SELECT COALESCE(efter, '') FROM audit_logg WHERE tabell IN ('styrdok_version', 'styrdok_las')")]
    assert len(logg) >= 6
    assert not any("Hugo" in x or "Telefonsamtal" in x for x in logg)


def test_laset_syns_for_alla_och_stoppar_de_andra(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    assert checka_ut(client).status_code == 200

    logga_in_ledamot(client)
    s = _soup(client, SIDA)
    las = s.select_one("#las").get_text(" ", strip=True)
    import re
    assert re.search(r"Utcheckat av Hugo Huvudman till (\d+/\d+ )?kl\.", las)  # datumet står med när låset går över midnatt
    assert s.select_one("#las form[hx-post$='/checka-ut']") is None
    assert checka_ut(client).status_code == 409
    assert checka_in(client, "# Annan text", "Försök").status_code == 409
    assert client.get(SIDA + "/redigera", follow_redirects=False).status_code == 303
    # Utkastet för underskrift görs inte medan någon annan skriver.
    assert client.post("/api/styrdokument/rutin_begaran/utkast", data={"text": "# Rutin\n\nx"}, headers=_h(client)).status_code == 409

    logga_in(client, "ADMIN")
    o = _soup(client, "/installningar/styrdokument")
    rad = [tr for tr in o.select("tr[data-lage]") if tr.find("a", href=SIDA)][0]
    assert "Utcheckat av Hugo Huvudman" in rad.get_text(" ")

    # Ordföranden släpper utan att spara: ingen version, och ledamoten kan checka ut.
    logga_in(client, "HUVUDMAN")
    r = client.post("/api/styrdokument/rutin_begaran/slapp", headers=_h(client))
    assert r.status_code == 200 and r.headers["HX-Redirect"] == SIDA
    assert rader(db, "SELECT COUNT(*) FROM styrdok_version") == 0
    logga_in_ledamot(client)
    assert checka_ut(client).status_code == 200


def test_laset_loper_ut_och_pulsen_forlanger_det_som_langst_atta_timmar(env, klocka):
    client, db = env
    start = klocka[0]
    logga_in(client, "HUVUDMAN")
    assert checka_ut(client).status_code == 200
    # Pulsen förlänger: efter 25 minuter gäller låset 30 minuter till.
    klocka[0] = start + timedelta(minutes=25)
    r = client.post("/api/styrdokument/rutin_begaran/puls", headers=_h(client))
    assert r.status_code == 200 and "Du har dokumentet" in r.text
    assert r.headers["X-Ingen-Omladdning"] == "1"  # sidan laddas inte om: texten man skriver finns kvar
    klocka[0] = start + timedelta(minutes=50)
    logga_in_ledamot(client)
    assert checka_ut(client).status_code == 409
    # Som längst 8 timmar, hur länge pulsen än går.
    logga_in(client, "HUVUDMAN")
    for minut in range(50, 8 * 60, 25):
        klocka[0] = start + timedelta(minutes=minut)
        assert "Du har dokumentet" in client.post("/api/styrdokument/rutin_begaran/puls", headers=_h(client)).text
    klocka[0] = start + timedelta(hours=8, minutes=1)
    r = client.post("/api/styrdokument/rutin_begaran/puls", headers=_h(client))
    assert "Kopiera din text" in r.text
    logga_in_ledamot(client)
    assert checka_ut(client).status_code == 200
    # Ordföranden förlorade låset och kan inte spara (F4).
    logga_in(client, "HUVUDMAN")
    r = checka_in(client, "# Rutin\n\nNy text.", "Ändring")
    assert r.status_code == 409 and "Kopiera" in r.json()["detail"]


def test_ett_las_som_har_lopt_ut_ar_fritt(env, klocka):
    client, db = env
    start = klocka[0]
    logga_in(client, "HUVUDMAN")
    assert checka_ut(client).status_code == 200
    klocka[0] = start + timedelta(minutes=31)
    logga_in_ledamot(client)
    assert "Ledigt" in _soup(client, SIDA).select_one("#las").get_text()
    assert checka_ut(client).status_code == 200


def test_roller_som_inte_far_redigera(env):
    client, db = env
    for roll in ("REVISOR", "EHT", "BESLUTSFATTARE"):
        logga_in(client, roll)
        assert checka_ut(client).status_code == 403, roll
        assert client.get(SIDA + "/versioner", follow_redirects=False).status_code in (403, 303), roll
        assert client.get(SIDA + "/redigera", follow_redirects=False).status_code in (403, 303), roll
    # Rektorn redigerar planen mot kränkande behandling, som i dag.
    logga_in(client, "BESLUTSFATTARE")
    assert checka_ut(client, "plan_krankande").status_code == 200
    # Informationshanteringsplanen och delegationen har egna sidor.
    logga_in(client, "ADMIN")
    assert checka_ut(client, "ihp").status_code == 404
    assert checka_ut(client, "delegation").status_code == 404
    assert checka_ut(client, "finns_inte").status_code == 404
