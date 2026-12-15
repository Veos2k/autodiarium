"""Elevhälsan bara för elevhälsan (användaren 2026-11-03): klagomål och olycka/tillbud är diariets ärenden, och
rektorn bjuder in någon i elevhälsan till vilket annat ärende som helst. Via HTTP (AGENTS.md T1), med fel roll (T3)."""
import io
import json
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401


def _klagomal(client):
    r = client.post("/api/arenden", data={"typ": "KLAGOMAL", "rubrik": "Klagomål på skolmaten"}, headers=cid(client))
    assert r.status_code == 200, r.text[:300]
    return r.json()["id"], r.headers["HX-Redirect"]


def test_klagomal_diariearende_inbjudan_och_fel_roller(env):
    """Klagomål/olycka är diariets ärenden; fel roll/ärende avvisas; rektorn bjuder in EHT och tar bort inbjudan."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    aid, vart = _klagomal(client)

    # 1. Klagomål och olycka hör till diariet (inte EHT).
    assert vart.startswith(f"/arenden/{aid}")
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 0
    r_red = client.get(f"/eht/arenden/{aid}", follow_redirects=False)
    assert r_red.status_code == 303 and r_red.headers["location"] == f"/arenden/{aid}"
    s_d = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert not s_d.select_one("section#eht") and s_d.select_one("#deltagare-och-uppgifter")

    # 2. Fel användare/ärende/status/roll ger 400/404/409/403 och skapar inga inbjudningar.
    eva, rita = id_for_roll(db, "EHT"), id_for_roll(db, "ADMIN")
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(rita)}, headers=cid(client)).status_code == 400
    elev_id = client.post("/api/arenden", data={"typ": "ELEVHALSA", "rubrik": "Oro för en elev"}, headers=cid(client)).json()["id"]
    assert client.post(f"/api/arenden/{elev_id}/eht-inbjudan", data={"anvandare_id": str(eva)}, headers=cid(client)).status_code == 400
    assert client.post("/api/arenden/999999/eht-inbjudan", data={"anvandare_id": str(eva)}, headers=cid(client)).status_code == 404
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende SET status = 'AVSLUTAD' WHERE id = ?", (aid,))
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(eva)}, headers=cid(client)).status_code == 409
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende SET status = 'OPPEN' WHERE id = ?", (aid,))
    logga_in(client, "ADMIN")
    assert not BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one("#eht-inbjudan form")
    for roll in ("ADMIN", "REVISOR", "EHT"):
        logga_in(client, roll)
        assert client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(eva)},
                           headers=cid(client), follow_redirects=False).status_code in (303, 403), roll
    assert rader(db, "SELECT COUNT(*) FROM arende_inbjudan") == 0
    assert client.get(f"/eht/arenden/{aid}").status_code == 404
    assert client.post("/api/arenden", data={"typ": "OLYCKA", "rubrik": "Tillbud på skolgården"}, headers=cid(client)).status_code == 403
    typer = {o["value"] for o in BeautifulSoup(client.get("/eht").text, "html.parser").select("select[name=typ] option") if o.get("value")}
    assert typer and not typer & {"KLAGOMAL", "OLYCKA"}

    # 3. Rektorn bjuder in EHT; inbjuden ser, antecknar, laddar upp fil men får inte avsluta/ta/bjuda in; rektorn tar bort.
    logga_in(client, "BESLUTSFATTARE")
    ruta = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one("#eht-inbjudan")
    assert ruta and ruta.name == "details" and not ruta.has_attr("open"), "ihopfälld när ingen i elevhälsan är inbjuden"
    assert ruta.select_one(f"select[name=anvandare_id] option[value='{eva}']")
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(eva)}, headers=cid(client)).json() == {"ok": True, "redan": False}
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(eva)}, headers=cid(client)).json()["redan"] is True
    c = sqlite3.connect(db)
    assert c.execute("SELECT lank FROM notis WHERE anvandare_id = ? AND skal = 'eht_inbjuden'", (eva,)).fetchall() == [(f"/eht/arenden/{aid}",)]
    efter = c.execute("SELECT efter FROM audit_logg WHERE tabell = 'arende_inbjudan' ORDER BY id DESC LIMIT 1").fetchone()[0]
    c.close()
    assert json.loads(efter) == {"arende_id": aid, "anvandare_id": eva}
    ruta_inbjuden = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one("#eht-inbjudan")
    assert ruta_inbjuden and ruta_inbjuden.has_attr("open")
    assert "Eva" in ruta_inbjuden.select_one("ul.inbjudna").get_text()

    logga_in(client, "EHT")
    assert BeautifulSoup(client.get("/eht").text, "html.parser").select_one(f"#inbjudna a[href='/eht/arenden/{aid}']")
    s_e = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s_e.select_one("#inbjuden-notis") and s_e.select_one("h1").get_text(strip=True).startswith("Ärende ")
    assert not s_e.select_one("#uppgifter") and not s_e.select_one("#avsluta") and not s_e.select_one("#deltagare")
    r_ant = client.post(f"/api/eht/arenden/{aid}/anteckning", headers=cid(client),
                        data={"rubrik": "Samtal med vårdnadshavaren", "text": "Vi pratade om maten.", "typ": "MOTE"})
    assert r_ant.status_code == 200 and rader(db, "SELECT arende_id FROM handling WHERE id = ?", (r_ant.json()["handling_id"],)) == aid
    r_fil = client.post(f"/api/eht/arenden/{aid}/fil", headers=cid(client), data={"riktning": "UPPRATTAD"},
                        files={"fil": ("matsedel.txt", io.BytesIO(b"Matsedeln vecka 45"), "text/plain")})
    assert r_fil.status_code == 200
    fid = rader(db, "SELECT id FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (r_fil.json()["handling_id"],))
    assert client.get(f"/eht/filer/{fid}").status_code == 200
    assert client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart nu."}, headers=cid(client)).status_code == 403
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 404
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(eva)}, headers=cid(client)).status_code == 403

    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan/{eva}/ta-bort", headers=cid(client)).status_code == 200
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan/{eva}/ta-bort", headers=cid(client)).status_code == 404
    logga_in(client, "EHT")
    assert client.get(f"/eht/arenden/{aid}").status_code == 404 and client.get(f"/eht/filer/{fid}").status_code == 404
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE arende_id = ?", (aid,)) == 2


def test_elevhalsan_behaller_sina_klagomal_efter_flytten(env):
    """Engångsflytten: den i elevhälsan som redan arbetade i ett öppet klagomål eller en olycka bjuds in."""
    from diarium.db import connect, init_db
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    aid, _ = _klagomal(client)
    eva = id_for_roll(db, "EHT")
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende SET tilldelad_id = ? WHERE id = ?", (eva, aid))
        c.execute("DELETE FROM installning WHERE nyckel = 'klagomal_olycka_ut'")
    conn = connect(db)
    init_db(conn)
    init_db(conn)
    conn.close()
    assert rader(db, "SELECT anvandare_id FROM arende_inbjudan WHERE arende_id = ?", (aid,)) == eva
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende_inbjudan' AND aktor_typ = 'SYSTEM'") == 1
    logga_in(client, "EHT")
    assert client.get(f"/eht/arenden/{aid}").status_code == 200
