"""Två sorters klagomål (docs/plan/2026-11-16_styrelsens_sidor.md, K7–K11, användaren 2026-11-16: "Klagomål som är
relevanta för styrelsen ska synas och skickas till styrelsen, men inte andra, och de ska ha olika namn").
Via HTTP (AGENTS.md T1), med rollen som inte ska se klagomålet till skolan (T3), och det användaren ser (T4)."""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("klagomal_ai")


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _skapa(client, typ="KLAGOMAL_SKOLA", omrade="MALTIDER", rubrik="Klagomål på maten i matsalen"):
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": typ, "omrade": omrade}, headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_tva_namn_och_vagledning_nar_man_valjer(env):
    """K7, K8: två typer med olika namn, och texten om vilken man väljer står vid valet."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/skapa").text, "html.parser")
    val = [o.get_text(strip=True) for o in s.select("#nytt-arende-typ option")]
    assert "Klagomål till huvudman" in val and "Klagomål till skolan" in val, val
    assert "Klagomål" not in val
    rad = s.select_one("#nytt-arende-klagomal")
    assert rad and "maten" in rad.get_text() and "rektorn" in rad.get_text()
    assert [o["value"] for o in s.select("#nytt-arende-omrade option") if o.get("value")][:2] == ["UNDERVISNING", "BEMOTANDE"]


def test_klagomal_till_skolan_gar_till_rektorn_inte_till_styrelsen(env):
    """K7, K9: rektorn blir ansvarig och får två uppgifter. Ingen klagomålsprocess, och styrelsen ser det inte."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _skapa(client)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    a = c.execute("SELECT * FROM arende WHERE id = ?", (aid,)).fetchone()
    rektor = c.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1 ORDER BY id").fetchone()[0]
    uppg = [dict(r) for r in c.execute("SELECT text, ansvarig, mall FROM arende_uppgift WHERE arende_id = ? ORDER BY id",
                                       (aid,))]
    finns = c.execute("SELECT 1 FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()
    nr = a["arende_nr"]
    c.close()
    assert a["typ"] == "KLAGOMAL_SKOLA" and a["omrade"] == "MALTIDER" and a["tilldelad_id"] == rektor
    assert [u["mall"] for u in uppg] == ["SKOLA_BEKRAFTA", "SKOLA_SVARA"] and all(u["ansvarig"] == rektor for u in uppg)
    assert finns is None  # ingen process hos huvudmannen
    sida = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert "Klagomål till skolan" in sida.get_text(" ")
    assert sida.find(id="klagomal") is None
    # Rektorn ser uppgiften under Väntar på dig.
    _byt(client, "BESLUTSFATTARE")
    idag = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    assert "Bekräfta till den som klagade" in idag.get_text(" "), idag.get_text(" ")[:500]
    # Styrelsen ser det inte: inte i Klagomål, inte på Idag, inte i Sök, och öppnar det inte.
    _byt(client, "HUVUDMAN")
    for sida_ in ("/klagomal", "/huvudman", "/huvudman/sok?q=maten"):
        r = client.get(sida_)
        assert r.status_code == 200, sida_
        assert nr not in r.text and "maten i matsalen" not in r.text, sida_
    assert client.get(f"/klagomal/{aid}").status_code == 404


def test_fel_omrade_ger_400(env):
    client, _ = env
    logga_in(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": "Klagomål på skolan", "typ": "KLAGOMAL_SKOLA", "omrade": "PARKERING"},
                    headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "omrade"


def test_lyft_till_huvudmannen(env):
    """K10: rektorn byter typen. Då startar styrelsens process och styrelsen ser klagomålet."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _skapa(client, omrade="UNDERVISNING", rubrik="Klagomål på undervisningen i matematik")
    _byt(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert s.select_one("#a-omrade option[selected]")["value"] == "UNDERVISNING"
    r = client.post(f"/api/arenden/{aid}/uppgifter", data={"rubrik": "Klagomål på undervisningen i matematik",
                                                            "typ": "KLAGOMAL", "omrade": "UNDERVISNING"}, headers=_h(client))
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    assert c.execute("SELECT 1 FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()
    c.close()
    _byt(client, "HUVUDMAN")
    assert client.get(f"/klagomal/{aid}").status_code == 200


def test_omradet_gar_att_andra_och_syns_i_statistiken(env):
    """K11: området går att ändra, och styrelsen ser antalet per område, men inte klagomålet."""
    client, _ = env
    logga_in(client, "ADMIN")
    aid = _skapa(client, omrade="")
    r = client.post(f"/api/arenden/{aid}/uppgifter", data={"rubrik": "Klagomål på maten i matsalen",
                                                            "typ": "KLAGOMAL_SKOLA", "omrade": "MALTIDER"}, headers=_h(client))
    assert r.status_code == 200 and "omrade" in r.json()["andrade_falt"]
    r = client.post(f"/api/arenden/{aid}/uppgifter", data={"rubrik": "Klagomål på maten i matsalen",
                                                            "typ": "KLAGOMAL_SKOLA", "omrade": "FEL"}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "omrade"
    _byt(client, "HUVUDMAN")
    s = BeautifulSoup(client.get("/huvudman/statistik").text, "html.parser")
    rad = next(tr for tr in s.select("#klagomal-omrade tbody tr") if tr.th.get_text(strip=True) == "Måltider")
    assert int(rad.find_all("td")[1].get_text(strip=True)) >= 1
    assert "maten i matsalen" not in s.get_text(" ")


def test_rubriken_ar_dold_i_det_oppna_diariet():
    """Klagomålet till skolan har samma skydd som klagomålet till huvudmannen (OSL 23:2)."""
    from diarium.bladdra import publik_rubrik
    assert publik_rubrik("KLAGOMAL_SKOLA", "Klagomål från en förälder") == "Klagomål till skolan"
    assert publik_rubrik("KLAGOMAL", "Klagomål från en förälder") == "Klagomål till huvudman"


def test_handbockerna(env):
    client, _ = env
    logga_in(client, "ADMIN")
    t = BeautifulSoup(client.get("/hjalp/handbok/admin").text, "html.parser").get_text(" ")
    assert "Klagomål till skolan" in t and "Klagomål till huvudman" in t
    _byt(client, "HUVUDMAN")
    t = BeautifulSoup(client.get("/hjalp/handbok/huvudman").text, "html.parser").get_text(" ")
    assert "Klagomål till skolan" in t
