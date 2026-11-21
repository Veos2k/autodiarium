"""Klagomålsprocessen hos huvudmannen (skollagen 4 kap. 7 och 8 §§, användaren 2026-11-10).

Ett klagomål är ett ärende av typen KLAGOMAL. Processen håller kvittot, jävet, frågorna till rektor, yttrandet,
underlaget till styrelsen, beslutet och återkopplingen. Via HTTP (AGENTS.md T1), med fel roll (T3).
"""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import os
import sqlite3
import sys
from datetime import date, timedelta

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

# Ändrat medvetet (2026-11-12): huvudmannen ser klagomålets text först när AI-stödet har kontrollerat den, och underlaget
# till styrelsen byggs av den kontrollerade texten (docs/plan/2026-11-12_huvudmannen_anonymt.md). Testerna här har därför
# ett AI-stöd som svarar (conftest.klagomal_ai). Vad som händer utan svar prövas i test_klagomal_anonymt.py.
pytestmark = pytest.mark.usefixtures("klagomal_ai")



# Ändrat medvetet (K1–K4, docs/plan/2026-11-15_huvudmannens_ansvar.md): yttrandet och återrapporten har en text, och
# beslutet har beslutsform och, vid brist, datum för återrapporten. Kontrollerna i testen är samma som förut.
SENAST_K = (date.today() + timedelta(days=30)).isoformat()
BF = {"beslutsform": "SAMMANTRADE"}

def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _klagomal(client, rubrik="Klagomål om undervisning i hem- och konsumentkunskap"):
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": "KLAGOMAL"}, headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_klagomal_far_en_process_direkt(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    c = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()[0] == 1
    c.close()
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert s.select_one("#klagomal"), "klagomålsrutan på ärendesidan"
    steg = [x.get_text(" ", strip=True) for x in s.select("#klagomal .klagomal-steg li")]
    assert any("Kvittera klaganden" in x for x in steg), steg


def test_kvitto_jav_yttrande_underlag_beslut_och_besked(env):
    """Hela kedjan: kvitto, jäv, fråga, yttrande begärt, yttrande inkommet, underlag, beslut och besked."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    hdr = _h(client)
    r = client.post(f"/api/klagomal/{aid}/falt", data={"vad": "Undervisning i hem- och konsumentkunskap",
                                                       "enhet": "Birkaskolan", "arskurs": "8",
                                                       "kanal": "E-post", "kontakt": "vardnadshavare@example.se"},
                    headers=hdr)
    assert r.status_code == 200, r.text
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "kvittera"}, headers=hdr).status_code == 200
    assert client.post(f"/api/klagomal/{aid}/jav", data={"namn": "Urban Sanderek", "skal": "barn i årskurs 8"},
                       headers=hdr).status_code == 200
    r = client.post(f"/api/klagomal/{aid}/fraga", data={"text": "Vilken undervisningstid gäller?"}, headers=hdr)
    assert r.status_code == 200 and r.json()["nr"] == "a", r.text
    r = client.post(f"/api/klagomal/{aid}/handelse", data={"datum": "2026-10-23", "text": "Formellt klagomål inkom"},
                    headers=hdr)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/klagomal/{aid}/steg", data={"steg": "begar_yttrande", "yttrande_senast": "2026-11-20"},
                    headers=hdr)
    assert r.status_code == 200, r.text
    # Underlaget går först när yttrandet finns: knappen syns inte, men steget får köras ändå.
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "yttrande", "yttrande_text": "Yttrandet."}, headers=hdr).status_code == 200
    r = client.post(f"/api/klagomal/{aid}/steg", data={"steg": "underlag"}, headers=hdr)
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    hid = c.execute("SELECT underlag_handling_id FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()[0]
    assert hid, "underlaget ska sparas som handling"
    h = c.execute("SELECT riktning, beskrivning, arende_id FROM handling WHERE id = ?", (hid,)).fetchone()
    assert h["riktning"] == "UPPRATTAD" and h["arende_id"] == aid, dict(h)
    text = c.execute("SELECT text FROM handling_text WHERE handling_id = ?", (hid,)).fetchone() if c.execute(
        "SELECT 1 FROM sqlite_master WHERE name='handling_text'").fetchone() else None
    c.close()
    # Beslut utan motivering när brist konstateras: fel.
    r = client.post(f"/api/klagomal/{aid}/steg", data={"steg": "beslut", "beslut_typ": "BRIST"}, headers=hdr)
    assert r.status_code == 400, r.text
    r = client.post(f"/api/klagomal/{aid}/steg", data={"steg": "beslut", "beslut_typ": "BRIST", **BF, "atgard_senast": SENAST_K,
                                                       "beslut_motivering": "Eleverna bedömdes före undervisning."},
                    headers=hdr)
    assert r.status_code == 200, r.text
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "aterkoppling"}, headers=hdr).status_code == 200
    # Ändrat medvetet (KR2, användaren 2026-11-21, docs/plan/2026-11-21_klagomal_vem_markerar.md): bara rektorn
    # återrapporterar. Registratorn får 403, och rektorn gör steget.
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "atgardad", "atgard_text": "Åtgärdat."}, headers=hdr).status_code == 403
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    hdr = _h(client)
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "atgardad", "atgard_text": "Åtgärdat."}, headers=hdr).status_code == 200
    c = sqlite3.connect(db)
    k = c.execute("SELECT bekraftad_at, yttrande_at, beslut_typ, beslut_at, aterkoppling_at, atgardad_at "
                  "FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()
    c.close()
    assert all(k), k


def test_underlaget_har_rubrikerna_och_inga_namn(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    hdr = _h(client)
    client.post(f"/api/klagomal/{aid}/falt", data={"vad": "Undervisning", "kontakt": "vardnadshavare@example.se"},
                headers=hdr)
    from diarium.db import connect
    from diarium.klagomal import underlag_markdown
    c = connect(db)
    text = underlag_markdown(c, aid)
    c.close()
    for rubrik in ("## Status", "## Beredning", "## Jäv", "## Bilagor", "## Förslag till beslut om hanteringen",
                   "## Datum och händelse", "## Rektors yttrande", "## Beslut", "## Nästa steg"):
        assert rubrik in text, rubrik
    assert "vardnadshavare@example.se" not in text, "inga kontaktuppgifter i underlaget"
    assert "skollagen 4 kap." in text, "lagrummen ska stå i nästa steg"


def test_huvudmannen_ser_klagomalen_men_inte_diariet(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client, "Klagomål på skolmåltiderna")
    client.cookies.clear()
    logga_in(client, "HUVUDMAN")
    r = client.get("/klagomal")
    assert r.status_code == 200 and "Klagomål på skolmåltiderna" in r.text, r.status_code
    r = client.get(f"/klagomal/{aid}")
    assert r.status_code == 200 and "klagomal" in r.text
    # Huvudmannen ser inte diariets ärendesida. Ändrat medvetet (S4): sidan förklarar varför, i stället för att tyst
    # skicka till huvudmannens sida.
    r = client.get(f"/arenden/{aid}", follow_redirects=False, headers={"accept": "text/html"})
    assert r.status_code == 403 and "Huvudman arbetar på sin egen sida" in r.text, r.status_code


def test_bara_huvudman_och_skolan_ser_klagomalssidan(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    client.cookies.clear()
    logga_in(client, "REVISOR")
    assert client.get("/klagomal").status_code == 403
    assert client.get(f"/klagomal/{aid}").status_code == 403


def test_dokument_kan_bilagas_arendet(env):
    """Ett klagomål behöver sina handlingar: ladda upp en fil, och koppla en som redan finns."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    r = client.post(f"/api/arenden/{aid}/bilaga",
                    data={}, files={"file": ("klagomal.pdf", "%PDF-1.4 klagomål".encode(), "application/pdf")},
                    headers=_h(client))
    assert r.status_code == 200, r.text
    hid = r.json()["handling_id"]
    c = sqlite3.connect(db)
    assert c.execute("SELECT arende_id FROM handling WHERE id = ?", (hid,)).fetchone()[0] == aid
    # Koppla en handling som redan finns, med diarienummer.
    annan = c.execute("SELECT id, lopnr FROM handling WHERE arende_id IS NULL AND lopnr IS NOT NULL LIMIT 1").fetchone()
    c.close()
    r = client.post(f"/api/arenden/{aid}/koppla-handling", data={"handling": annan[1]}, headers=_h(client))
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    assert c.execute("SELECT arende_id FROM handling WHERE id = ?", (annan[0],)).fetchone()[0] == aid
    c.close()


def test_klagomal_med_beslut_tas_inte_bort_med_arendet(env):
    """Styrelsens beslut i ett klagomål försvinner inte när ärendet tas bort."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    hdr = _h(client)
    client.post(f"/api/klagomal/{aid}/falt", data={"vad": "Undervisning"}, headers=hdr)
    r = client.post(f"/api/klagomal/{aid}/steg", data={"steg": "beslut", "beslut_typ": "INGA_BRISTER", **BF}, headers=hdr)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/arenden/{aid}/ta-bort", headers=hdr)
    assert r.status_code == 409, r.text
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM arende WHERE id = ?", (aid,)).fetchone()[0] == 1


def test_arendet_utan_beslut_kan_tas_bort_och_klagomalet_gar_med(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    assert client.post(f"/api/arenden/{aid}/ta-bort", headers=_h(client)).status_code == 200
    c = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()[0] == 0
    c.close()


def test_huvudmannens_sida_visar_alla_steg_aven_beredare_och_underlag(env):
    """Beredaren är en person och underlaget en handling: stegen får inte skickas till datumfiltret."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    hdr = _h(client)
    client.post(f"/api/klagomal/{aid}/falt", data={"vad": "Undervisning", "beredare_id": ""}, headers=hdr)
    c = sqlite3.connect(db)
    beredare = c.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1 LIMIT 1").fetchone()[0]
    c.close()
    assert client.post(f"/api/klagomal/{aid}/falt", data={"vad": "Undervisning", "beredare_id": str(beredare)},
                       headers=hdr).status_code == 200
    # Ändrat medvetet (2026-11-11): yttrandet kan inte ha kommit in innan det är begärt (granskningen, F21). Testet
    # gör nu stegen i den ordning sidan visar dem. Kontrollerna är samma som förut.
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "begar_yttrande"}, headers=hdr).status_code == 200
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "yttrande", "yttrande_text": "Yttrandet."},
                       headers=hdr).status_code == 200
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "underlag"}, headers=hdr).status_code == 200
    client.cookies.clear()
    logga_in(client, "HUVUDMAN")
    r = client.get(f"/klagomal/{aid}")
    assert r.status_code == 200, r.text[:200]
    s = BeautifulSoup(r.text, "html.parser")
    steg = s.select("#klagomal .klagomal-steg li")
    assert len(steg) >= 9, len(steg)


def test_arendesidan_har_formularen_for_att_bifoga_dokument(env):
    """Det ska gå att bifoga dokument från sidan, inte bara via API:t."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert s.select_one(f'form[hx-post="/api/arenden/{aid}/bilaga"] input[type=file]')
    assert s.select_one(f'form[hx-post="/api/arenden/{aid}/koppla-handling"] input[name=handling]')
    # Huvudmannen har samma formulär på sin sida.
    client.cookies.clear()
    logga_in(client, "HUVUDMAN")
    s = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser")
    assert s.select_one(f'form[hx-post="/api/arenden/{aid}/bilaga"] input[type=file]')


def test_klagomal_som_vantar_pa_yttrande_star_pa_idag(env):
    """Rektorns lista på Idag: yttrandet till styrelsen och en brist som ska åtgärdas."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    hdr = _h(client)
    client.post(f"/api/klagomal/{aid}/steg", data={"steg": "begar_yttrande", "yttrande_senast": "2026-12-01"},
                headers=hdr)
    s = BeautifulSoup(client.get("/").text, "html.parser")
    punkter = s.select_one("#att-gora")
    assert punkter and "Rektors yttrande till styrelsen" in punkter.get_text(), punkter.get_text()[:400] if punkter else ""
    # Efter yttrandet, och med ett beslut om brist, står åtgärden kvar.
    client.post(f"/api/klagomal/{aid}/steg", data={"steg": "yttrande", "yttrande_text": "Yttrandet."}, headers=hdr)
    client.post(f"/api/klagomal/{aid}/steg", data={"steg": "beslut", "beslut_typ": "BRIST", **BF, "atgard_senast": SENAST_K,
                                                   "beslut_motivering": "Brist i undervisningen."}, headers=hdr)
    # Ändrat medvetet (KR2, användaren 2026-11-21): bara rektorn återrapporterar, så åtgärden står i rektorns lista och
    # inte i registratorns.
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert "Åtgärda det styrelsen har beslutat" not in s.select_one("#att-gora").get_text()
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert "Åtgärda det styrelsen har beslutat" in s.select_one("#att-gora").get_text()
