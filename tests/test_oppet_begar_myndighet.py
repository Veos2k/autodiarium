"""HTTP-tester för Myndighet / kommun på /oppet/begar (P1-EXT-07).
Prövar formulärvalidering, lagring av myndighet/extern_ref/lagstod, visning på /begaran/{id},
svarshuvud via svarsmall och svar_utkast samt länk från /hjalp/externa/myndigheter (AGENTS.md T1, T3, T4)."""
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


@pytest.fixture(autouse=True)
def _rensa_begar_grans():
    from diarium import ui
    ui._BEGAR_SENASTE.clear()
    yield
    ui._BEGAR_SENASTE.clear()


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def test_myndighet_pa_oppet_begar_visas_for_registrator_och_i_svar(env):
    client, db = env
    anonym = TestClient(client.app)

    # Länk från /hjalp/externa/myndigheter
    r_m = anonym.get("/hjalp/externa/myndigheter")
    assert r_m.status_code == 200
    assert 'href="/oppet/begar"' in r_m.text

    # Formuläret har <details id="begar-myndighet"> med kryssruta, extern_ref och lagstod
    r_get = anonym.get("/oppet/begar")
    assert r_get.status_code == 200
    s = BeautifulSoup(r_get.text, "html.parser")
    det = s.select_one("details#begar-myndighet")
    assert det is not None
    assert det.select_one('input[type="checkbox"][name="myndighet"][value="1"]') is not None
    assert det.select_one('input[name="extern_ref"]') is not None
    assert det.select_one('input[name="lagstod"]') is not None

    # Validering: myndighet=1 utan namn eller kontakt ger 400 + X-Fel-Falt
    r_fel = anonym.post("/oppet/begar", data={
        "text": "Vi begär ut utredning och närvarouppgifter för tillsynsärende.",
        "onskad_form": "PA_STALLET",
        "myndighet": "1",
        "extern_ref": "SOC 2027/42",
    })
    assert r_fel.status_code == 400
    assert r_fel.headers.get("X-Fel-Falt") == "namn"
    assert "myndighet" in r_fel.text.lower()

    # För lång extern_ref avvisas med 400 + X-Fel-Falt: extern_ref
    r_lang = anonym.post("/oppet/begar", data={
        "text": "Vi begär ut utredning och närvarouppgifter för tillsynsärende.",
        "onskad_form": "EPOST",
        "namn": "Socialnämnden",
        "kontakt": "soc@kommun.example",
        "myndighet": "1",
        "extern_ref": "X" * 101,
    })
    assert r_lang.status_code == 400
    assert r_lang.headers.get("X-Fel-Falt") == "extern_ref"

    # Giltig myndighetsbegäran
    r_ok = anonym.post("/oppet/begar", data={
        "text": "Socialnämnden begär handlingar i ärende om stödinsatser för barn.",
        "onskad_form": "EPOST",
        "namn": "Socialnämnden i Exempelkommun",
        "kontakt": "soc@exempelkommun.se",
        "myndighet": "1",
        "extern_ref": "SOC 2027/889",
        "lagstod": "14 kap. 1 § SoL",
    })
    assert r_ok.status_code == 200
    assert "SOC 2027/889" in r_ok.text

    c = _db(db)
    b = c.execute(
        "SELECT id, arende_id, myndighet, extern_ref, lagstod FROM begaran ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert b["myndighet"] == 1
    assert b["extern_ref"] == "SOC 2027/889"
    assert b["lagstod"] == "14 kap. 1 § SoL"
    arende_nr = c.execute("SELECT arende_nr FROM arende WHERE id = ?", (b["arende_id"],)).fetchone()["arende_nr"]
    c.close()

    # Registratorn ser bricka, referens och lagstöd på /begaran/{id}
    logga_in(client, "ADMIN")
    r_reg = client.get(f"/begaran/{b['id']}")
    assert r_reg.status_code == 200
    s_reg = BeautifulSoup(r_reg.text, "html.parser")
    assert s_reg.select_one("#myndighet-badge") is not None
    assert "Myndighetsbegäran" in s_reg.select_one("#myndighet-badge").get_text()
    info = s_reg.select_one("#begaran-myndighet-info")
    assert info is not None
    assert "SOC 2027/889" in info.get_text()
    assert "14 kap. 1 § SoL" in info.get_text()

    # Svarshuvudet (svarsmall + utlamning.svar_utkast) tar med Er referens
    from diarium import ui, utlamning
    conn = _db(db)
    try:
        b_rad = dict(conn.execute(
            "SELECT b.*, a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = ?",
            (b["id"],),
        ).fetchone())
        svar = ui.svarsmall(conn, "svar_handling_finns_ej", arende_nr, b_rad)
        assert "Er referens: SOC 2027/889" in svar
        utkast = utlamning.svar_utkast(conn, b_rad, None, [])
        assert "Er referens: SOC 2027/889" in utkast["text"]
        assert "er ref SOC 2027/889" in utkast["amne"]
    finally:
        conn.close()


def test_vanlig_anonym_begaran_fortsatter_fungera(env):
    """Bakåtkompatibilitet: anonym begäran utan myndighetsfält sparar myndighet=0 och None."""
    client, db = env
    anonym = TestClient(client.app)
    r = anonym.post("/oppet/begar", data={
        "text": "Jag vill läsa styrelseprotokollet från i höstas på plats.",
        "onskad_form": "PA_STALLET",
    })
    assert r.status_code == 200
    c = _db(db)
    b = c.execute("SELECT myndighet, extern_ref, lagstod FROM begaran ORDER BY id DESC LIMIT 1").fetchone()
    assert (b["myndighet"], b["extern_ref"], b["lagstod"]) == (0, None, None)
    c.close()
