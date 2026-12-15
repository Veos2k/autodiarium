"""Styrelsens rum S3 (docs/plan/2026-12-14_styrelsens_rum.md): "Be om att få dokumentet" (B3) och systemadministratörens
tvingade frisläppning (B4), beslut av användaren 2026-12-14. En gång per kvart och person är F3 (förslag, inte beslutat)."""
import sqlite3
from datetime import timedelta

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_styrelsens_rum_s1 import _h, logga_in_ledamot
from test_styrelsens_rum_s2 import SIDA, _soup, checka_in, checka_ut, klocka  # noqa: F401


@pytest.fixture
def mejl(monkeypatch, env):
    from diarium import epost
    skickat = []
    monkeypatch.setattr(epost, "installd", lambda: True)
    monkeypatch.setattr(epost, "skicka", lambda till, amne, text, avsandare=None: skickat.append((till, amne, text)))
    _, db = env
    c = sqlite3.connect(db)
    c.execute("UPDATE anvandare SET epost = 'ordforande@exempel.se' WHERE namn = 'Hugo Huvudman'")
    c.commit()
    c.close()
    return skickat


def be_om(client):
    return client.post("/api/styrdokument/rutin_begaran/be-om", headers=_h(client))


def test_be_om_att_fa_dokumentet_mejlar_den_som_har_laset(env, mejl, klocka):
    client, db = env
    start = klocka[0]
    logga_in(client, "HUVUDMAN")
    assert checka_ut(client).status_code == 200

    logga_in_ledamot(client)
    knapp = _soup(client, SIDA).select_one("#las form[hx-post='/api/styrdokument/rutin_begaran/be-om'] button")
    assert knapp and "Be om att få dokumentet" in knapp.get_text()
    r = be_om(client)
    assert r.status_code == 200, r.text
    assert len(mejl) == 1
    till, amne, text = mejl[0]
    assert till == "ordforande@exempel.se"
    assert "Lena Ledamot" in text and "Rutin: begäran om allmän handling" in text and "släpp" in text.lower()
    # En gång per kvart och person.
    klocka[0] = start + timedelta(minutes=10)
    r = be_om(client)
    assert r.status_code == 409 and "kl." in r.json()["detail"]
    assert len(mejl) == 1
    klocka[0] = start + timedelta(minutes=16)
    # Den som har låset ser begäran på redigeringssidan.
    logga_in(client, "HUVUDMAN")
    r = client.post("/api/styrdokument/rutin_begaran/puls", headers=_h(client))
    assert "Lena Ledamot ber om att få dokumentet" in r.text
    assert "Lena Ledamot ber om att få dokumentet" in _soup(client, SIDA + "/redigera").select_one("#las-puls").get_text()
    # Loggen har inga namn.
    logg = [x[0] for x in sqlite3.connect(db).execute("SELECT efter FROM audit_logg WHERE tabell = 'styrdok_las'")]
    assert any("BE_OM" in x for x in logg) and not any("Lena" in x or "Hugo" in x for x in logg)


def test_be_om_utan_epost_sager_det_och_kraver_ett_las(env):
    client, db = env
    logga_in_ledamot(client)
    assert be_om(client).status_code == 409  # ledigt: inget att be om
    logga_in(client, "HUVUDMAN")
    assert checka_ut(client).status_code == 200
    assert be_om(client).status_code == 409  # sitt eget lås
    logga_in(client, "ADMIN")
    r = be_om(client)
    assert r.status_code == 200
    assert "inget mejl" in r.headers.get("X-Klart", "").lower() or "inget%20mejl" in r.headers.get("X-Klart", "").lower()


def test_sysadmin_tvingar_fram_frislappning_med_skal(env, mejl):
    client, db = env
    logga_in(client, "HUVUDMAN")
    assert checka_ut(client).status_code == 200

    # Registratorn kan be om dokumentet men inte tvinga.
    logga_in(client, "ADMIN")
    s = _soup(client, SIDA)
    assert s.select_one("form[hx-post='/api/styrdokument/rutin_begaran/tvinga-slapp']") is None
    assert client.post("/api/styrdokument/rutin_begaran/tvinga-slapp", data={"skal": "x"}, headers=_h(client)).status_code == 403

    logga_in(client, "SYSADMIN")
    form = _soup(client, SIDA).select_one("form[hx-post='/api/styrdokument/rutin_begaran/tvinga-slapp']")
    assert form is not None and form.select_one("textarea[name=skal], input[name=skal]") is not None
    r = client.post("/api/styrdokument/rutin_begaran/tvinga-slapp", data={"skal": ""}, headers=_h(client))
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "skal"
    r = client.post("/api/styrdokument/rutin_begaran/tvinga-slapp", data={"skal": "Ordföranden är sjuk"}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert "Ledigt" in _soup(client, SIDA).select_one("#las").get_text()
    assert mejl and mejl[-1][0] == "ordforande@exempel.se" and "Ordföranden är sjuk" in mejl[-1][2]
    rad = rader(db, "SELECT efter FROM audit_logg WHERE tabell = 'styrdok_las' ORDER BY id DESC LIMIT 1")
    assert "TVINGAT" in rad and "Ordföranden är sjuk" in rad and "Hugo" not in rad
    # Inget lås att släppa: 409.
    assert client.post("/api/styrdokument/rutin_begaran/tvinga-slapp", data={"skal": "x"}, headers=_h(client)).status_code == 409

    # Ordföranden kan inte spara: texten finns bara kvar i webbläsaren (F4).
    logga_in(client, "HUVUDMAN")
    r = client.post("/api/styrdokument/rutin_begaran/puls", headers=_h(client))
    assert r.status_code == 286 and "Kopiera din text" in r.text
    assert checka_in(client, "# Rutin\n\nNy.", "Ändring").status_code == 409


def test_andra_roller_kan_inte_be_om_eller_tvinga(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    assert checka_ut(client).status_code == 200
    for roll in ("REVISOR", "EHT", "BESLUTSFATTARE"):
        logga_in(client, roll)
        assert be_om(client).status_code == 403, roll
        assert client.post("/api/styrdokument/rutin_begaran/tvinga-slapp", data={"skal": "x"},
                           headers=_h(client)).status_code == 403, roll
    # Ledamoten (den andra styrelseledamoten) tvingar inte fram frisläppning.
    logga_in_ledamot(client)
    assert client.post("/api/styrdokument/rutin_begaran/tvinga-slapp", data={"skal": "x"}, headers=_h(client)).status_code == 403
