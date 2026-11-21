"""Vem markerar ett klagomål som klart, och sökgränsen på anmälan (docs/plan/2026-11-21_klagomal_vem_markerar.md).

KR1–KR3 och KR5, användaren 2026-11-21. Via HTTP (AGENTS.md T1), med rollerna som inte får (T3) och det användaren ser
(T4). Röda före ändringen."""
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_klagomal import _klagomal  # noqa: E402
from test_klagomal_roller import _byt, _steg, _sida  # noqa: E402
from test_klagomal_skola_granskning import _h, _q, _skapa  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("klagomal_ai")


def _uppgifter(db, aid):
    return {u["mall"]: u["id"] for u in _q(db, "SELECT id, mall FROM arende_uppgift WHERE arende_id = ?", (aid,))}


def test_bara_rektorn_markerar_klagomal_till_skolan_som_gjort(env):
    """KR1: registratorn och en inbjuden i elevhälsan får 403 och ser ingen knapp. Rektorn får."""
    client, db = env
    logga_in(client, "ADMIN")
    aid, _nr = _skapa(client)
    upp = _uppgifter(db, aid)
    assert set(upp) == {"SKOLA_BEKRAFTA", "SKOLA_SVARA"}
    assert client.post(f"/api/arenden/{aid}/uppgift/{upp['SKOLA_BEKRAFTA']}/klar", headers=_h(client)).status_code == 403
    knappar = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select(
        "#uppgifter-lista form[hx-post$='/klar'], form[hx-post$='/klar']")
    assert knappar == [], "registratorn ser ingen knapp Markera som gjord"
    _byt(client, "BESLUTSFATTARE")
    eva = _q(db, "SELECT id FROM anvandare WHERE roll = 'EHT' AND aktiv = 1 ORDER BY id")[0]["id"]
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(eva)},
                       headers=_h(client)).status_code == 200
    _byt(client, "EHT")
    assert client.post(f"/api/arenden/{aid}/uppgift/{upp['SKOLA_SVARA']}/klar", headers=_h(client)).status_code == 403
    _byt(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert len(s.select("form[hx-post$='/klar']")) == 2, "rektorn ser knappen vid båda uppgifterna"
    for mall in ("SKOLA_BEKRAFTA", "SKOLA_SVARA"):
        assert client.post(f"/api/arenden/{aid}/uppgift/{upp[mall]}/klar", headers=_h(client)).status_code == 200
    assert _q(db, "SELECT COUNT(*) AS n FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL", (aid,))[0]["n"] == 0


def _till_brist(client, aid):
    """Styrelsen konstaterar en brist och klaganden får beskedet."""
    _byt(client, "HUVUDMAN")
    assert _steg(client, aid, "beslut", beslut_typ="BRIST", beslut_motivering="Undervisningen kom efter.").status_code == 200
    assert _steg(client, aid, "aterkoppling").status_code == 200


def test_styrelsen_aterrapporterar_inte_atgarden(env):
    """KR2: styrelsen får 403 och ser inget formulär för rektorns återrapport. Registratorn får föra in den åt rektorn
    (användaren 2026-11-21: kom den på papper) och har Åtgärda i Väntar på dig, liksom rektorn."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    _till_brist(client, aid)
    assert _steg(client, aid, "atgardad").status_code == 403
    assert not _sida(client, f"/klagomal/{aid}").select_one("#klagomal-atgard")
    _byt(client, "BESLUTSFATTARE")
    ag = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    assert "Åtgärda det styrelsen har beslutat" in ag.get_text(" ", strip=True)
    form = _sida(client, f"/arenden/{aid}").select_one("#klagomal-atgard")
    assert form and "Din återrapport" in form.get_text(" ", strip=True)
    _byt(client, "ADMIN")
    ag = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    assert "Åtgärda det styrelsen har beslutat" in ag.get_text(" ", strip=True)
    form = _sida(client, f"/arenden/{aid}").select_one("#klagomal-atgard")
    assert form and "Rektorns återrapport" in form.get_text(" ", strip=True)
    assert _steg(client, aid, "atgardad").status_code == 200


def test_styrelsen_avslutar_klagomalet(env):
    """KR3: det sista steget är styrelsens. Rektorn får 403 och ser ingen knapp; styrelsen har steget i Att göra och
    avslutar på klagomålets sida. Inget avslut innan bristen är bedömd (409)."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    _till_brist(client, aid)
    assert _steg(client, aid, "avsluta").status_code == 409, "bristen är inte åtgärdad"
    _byt(client, "BESLUTSFATTARE")
    assert _steg(client, aid, "atgardad").status_code == 200
    _byt(client, "HUVUDMAN")
    assert _steg(client, aid, "atgard_bedomd").status_code == 200
    _byt(client, "BESLUTSFATTARE")
    assert _steg(client, aid, "avsluta").status_code == 403
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=_h(client))
    assert r.status_code == 403
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert not s.select("form[hx-post$='/avsluta']") and not s.select("#klagomal-avsluta")
    assert "Styrelsen avslutar klagomålet" in s.find(id="avsluta").get_text(" ", strip=True)
    _byt(client, "HUVUDMAN")
    ruta = _sida(client, f"/klagomal/{aid}")
    assert "Avsluta klagomålet" in ruta.select_one(".klagomal-steg").get_text(" ", strip=True)
    assert ruta.select_one("#klagomal-avsluta")
    idag = BeautifulSoup(client.get("/huvudman").text, "html.parser").get_text(" ", strip=True)
    assert "Avsluta klagomålet" in idag
    assert _steg(client, aid, "avsluta").status_code == 200
    assert _q(db, "SELECT status FROM arende WHERE id = ?", (aid,))[0]["status"] == "AVSLUTAD"
    assert _steg(client, aid, "avsluta").status_code == 409, "redan avslutat"


def test_registratorn_avslutar_at_styrelsen(env):
    """KR3: registratorn för in styrelsens avslut (B4, HB2). Utan brist räcker beslut och besked."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    assert _steg(client, aid, "beslut", beslut_typ="INGA_BRISTER").status_code == 200
    assert _steg(client, aid, "aterkoppling").status_code == 200
    assert _sida(client, f"/arenden/{aid}").select_one("#klagomal-avsluta")
    assert _steg(client, aid, "avsluta").status_code == 200
    assert _q(db, "SELECT status FROM arende WHERE id = ?", (aid,))[0]["status"] == "AVSLUTAD"


def _sok(client, token):
    return client.get(f"/anmal/bekrafta/{token}/personer?q=Ve")


def test_sokgransen_raknas_per_person(env):
    """KR5: 60 sökningar i timmen per verifierad e-postadress, inte per dator. En ny länk för samma person räknas
    ihop; en annan person från samma dator får söka."""
    from diarium import eht_utkast
    from diarium.db import connect

    client, db = env
    conn = connect(db)
    try:
        tok = {}
        for namn in ("a1", "a2", "b"):
            epost = {"a1": "kr5.anna@skolan.se", "a2": "KR5.Anna@skolan.se", "b": "kr5.bertil@skolan.se"}[namn]
            fel, tok[namn] = eht_utkast.skapa(conn, {"epost": epost, "beskrivning": "x"}, mejla=False)
            assert not fel
    finally:
        conn.close()
    for _ in range(59):
        assert _sok(client, tok["a1"]).status_code == 200
    assert _sok(client, tok["a2"]).status_code == 200, "den 60:e sökningen, med en ny länk"
    assert _sok(client, tok["a1"]).status_code == 429
    assert _sok(client, tok["a2"]).status_code == 429, "samma person med en annan länk"
    assert _sok(client, tok["b"]).status_code == 200, "en annan person från samma dator"
