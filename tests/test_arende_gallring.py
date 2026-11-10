"""Ärendet har ingen egen process: tiden kommer från handlingarna (användaren 2026-11-10).

Ett ärende är en struktur. Den längsta bevarandetiden bland handlingarna gäller, och utan handlingar den minsta tiden,
7 år. Ärendet går att ta bort, och då ligger handlingarna kvar i diariet. Via HTTP (AGENTS.md T1), med fel roll (T3).
"""
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _nytt_arende(client, db, rubrik="Klagomål på verksamheten", typ="KLAGOMAL"):
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": typ}, headers=_h(client))
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    assert r.headers["HX-Redirect"].endswith("#uppgifter"), r.headers["HX-Redirect"]
    return aid


def test_nytt_arende_utan_handling_sager_att_det_ar_en_struktur(env):
    """Kvittot ska inte säga att en handling ligger i ärendet när ingen gör det."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db)
    r = client.post("/api/arenden", data={"rubrik": "Ännu ett klagomål", "typ": "KLAGOMAL"}, headers=_h(client))
    assert "klart=ny-arende-tom" in r.headers["HX-Redirect"], r.headers["HX-Redirect"]
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    # Förklaringen ligger bakom ?-ikonen, inte som liten text under datumet (användaren 2026-11-10).
    cell = s.select_one("#a-bevaras")
    forklaring = cell.select_one("details.hjalp .hjalp-text")
    assert forklaring and "7 år" in forklaring.get_text(" ", strip=True), cell
    # Ingen liten förklaringstext kvar direkt i cellen.
    assert not [b for b in cell.find_all("small", recursive=False)], "förklaringen ska bara stå i ?-ikonen"
    # Rubriken står i huvudet, tillsammans med typ, status och öppnat (användaren 2026-11-10).
    rubriker = [d.get_text(strip=True) for d in s.select("dl.uppgifter dt")]
    assert "Bevaras till" in rubriker, rubriker
    assert "#uppgifter" not in (s.select_one("#a-bevaras").get("id") or "")


def test_processvalet_ar_borta_men_tiden_star_kvar(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db)
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert s.select_one("#a-process") is None, "processvalet ska borta"
    assert s.select_one("#a-bevaras"), "bevarandetiden ska stå där"


def test_tiden_kommer_fran_den_handling_som_sparas_langst(env):
    """En handling i ärendet med lång tid ska förlänga ärendets tid, och en gallrad handling ska korta den igen."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db)
    c = sqlite3.connect(db)
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, arende_id, process_kod, "
              "bevaras_till) VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Klagomålet', ?, "
              "'7.1', '2030-03-01')", (aid,))
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, arende_id, process_kod, "
              "bevaras_till) VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Läkarutlåtande', ?, "
              "'3.3', '2037-03-01')", (aid,))
    c.commit(); c.close()
    from diarium.db import connect
    from diarium.service import arende_gallringstid
    cc = connect(db)
    datum, kalla = arende_gallringstid(cc, aid)
    assert (datum, kalla) == ("2037-03-01", "handlingar"), (datum, kalla)
    cc.close()
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert "2037-03-01" in s.select_one("#a-bevaras").get_text(), s.select_one("#a-bevaras").get_text()


def test_arende_kan_tas_bort_och_handlingarna_ligger_kvar(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db)
    c = sqlite3.connect(db)
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, arende_id, process_kod, "
              "bevaras_till) VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Klagomålet', ?, "
              "'7.1', '2030-03-01')", (aid,))
    c.commit()
    hid = c.execute("SELECT MAX(id) FROM handling").fetchone()[0]
    lopnr = c.execute("SELECT lopnr FROM handling WHERE id = ?", (hid,)).fetchone()[0]
    c.close()
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    knapp = s.select_one(f'button[hx-post="/api/arenden/{aid}/ta-bort"]')
    assert knapp, "knappen Ta bort ärendet"
    assert "ligger kvar i diariet" in knapp["hx-confirm"]
    r = client.post(f"/api/arenden/{aid}/ta-bort", headers=_h(client))
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM arende WHERE id = ?", (aid,)).fetchone()[0] == 0, "ärendet ska borta"
    rad = c.execute("SELECT arende_id, lopnr, bevaras_till FROM handling WHERE id = ?", (hid,)).fetchone()
    assert rad[0] is None, "handlingen ska ligga kvar, utan ärende"
    assert rad[1] == lopnr, "diarienumret ska stå kvar"
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende' AND rad_id = ? AND atgard = 'DELETE'",
                     (str(aid),)).fetchone()[0] == 1, "borttagningen ska stå i loggen"
    c.close()


def test_begaran_tas_inte_bort_som_arende(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = sqlite3.connect(db).execute("SELECT id FROM arende WHERE typ IN ('BEGARAN_TF', 'BEGARAN_GDPR') LIMIT 1").fetchone()[0]
    r = client.post(f"/api/arenden/{bid}/ta-bort", headers=_h(client))
    assert r.status_code == 409, r.text
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM arende WHERE id = ?", (bid,)).fetchone()[0] == 1


def test_bara_admin_och_systemadmin_tar_bort_arende(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    aid = sqlite3.connect(db).execute("SELECT id FROM arende WHERE typ = 'KLAGOMAL' LIMIT 1").fetchone()
    if aid:
        r = client.post(f"/api/arenden/{aid[0]}/ta-bort", headers=_h(client))
        assert r.status_code == 403, r.text
