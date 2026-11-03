"""Elevhälsan bara för elevhälsan (användaren 2026-11-03): klagomål och olycka/tillbud är diariets ärenden, och
rektorn bjuder in någon i elevhälsan till vilket annat ärende som helst. Via HTTP (AGENTS.md T1), med fel roll (T3)."""
import io
import json
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import env, logga_in, cid, id_for_roll, rader  # noqa: E402,F401


def _klagomal(client):
    r = client.post("/api/arenden", data={"typ": "KLAGOMAL", "rubrik": "Klagomål på skolmaten"}, headers=cid(client))
    assert r.status_code == 200, r.text[:300]
    return r.json()["id"], r.headers["HX-Redirect"]


def test_klagomal_och_olycka_ar_diariets_arenden(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    aid, vart = _klagomal(client)
    assert vart.startswith(f"/arenden/{aid}"), "rektorn hamnar i diariet, inte i elevhälsan"
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 0, "inga steg från elevhälsan"
    r = client.get(f"/eht/arenden/{aid}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/arenden/{aid}", "gamla länkar går till diariet"
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert not s.select_one("section#eht"), "ingen ruta om att elevhälsan sköter ärendet"
    assert s.select_one("#deltagare-och-uppgifter"), "rektorn arbetar i ärendet i diariet"
    logga_in(client, "EHT")
    assert client.get(f"/eht/arenden/{aid}").status_code == 404
    assert client.post("/api/arenden", data={"typ": "OLYCKA", "rubrik": "Tillbud på skolgården"},
                       headers=cid(client)).status_code == 403
    s = BeautifulSoup(client.get("/eht").text, "html.parser")
    typer = {o["value"] for o in s.select("select[name=typ] option") if o.get("value")}
    assert typer and not typer & {"KLAGOMAL", "OLYCKA"}


def test_rektorn_bjuder_in_elevhalsan_till_ett_arende(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    aid, _ = _klagomal(client)
    eva = id_for_roll(db, "EHT")
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    ruta = s.select_one("#eht-inbjudan")
    assert ruta and ruta.select_one(f"select[name=anvandare_id] option[value='{eva}']")
    r = client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(eva)}, headers=cid(client))
    assert r.status_code == 200 and r.json() == {"ok": True, "redan": False}
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(eva)},
                       headers=cid(client)).json()["redan"] is True
    c = sqlite3.connect(db)
    assert c.execute("SELECT lank FROM notis WHERE anvandare_id = ? AND skal = 'eht_inbjuden'", (eva,)).fetchall() == \
        [(f"/eht/arenden/{aid}",)]
    efter = c.execute("SELECT efter FROM audit_logg WHERE tabell = 'arende_inbjudan' ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert json.loads(efter) == {"arende_id": aid, "anvandare_id": eva}, "inga namn i loggen"
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert "Eva" in s.select_one("#eht-inbjudan ul.inbjudna").get_text()

    # Den inbjudna ser ärendet i EHT, lägger till en anteckning och en fil och läser filen.
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get("/eht").text, "html.parser")
    assert s.select_one(f"#inbjudna a[href='/eht/arenden/{aid}']")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s.select_one("#inbjuden-notis") and s.select_one("h1").get_text(strip=True).startswith("Ärende ")
    assert not s.select_one("#uppgifter") and not s.select_one("#avsluta") and not s.select_one("#deltagare")
    r = client.post(f"/api/eht/arenden/{aid}/anteckning", headers=cid(client),
                    data={"rubrik": "Samtal med vårdnadshavaren", "text": "Vi pratade om maten.", "typ": "MOTE"})
    assert r.status_code == 200, r.text[:200]
    assert rader(db, "SELECT arende_id FROM handling WHERE id = ?", (r.json()["handling_id"],)) == aid
    r = client.post(f"/api/eht/arenden/{aid}/fil", headers=cid(client), data={"riktning": "UPPRATTAD"},
                    files={"fil": ("matsedel.txt", io.BytesIO(b"Matsedeln vecka 45"), "text/plain")})
    assert r.status_code == 200, r.text[:200]
    fid = rader(db, "SELECT id FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (r.json()["handling_id"],))
    assert client.get(f"/eht/filer/{fid}").status_code == 200
    # Men den inbjudna sköter inte ärendet: inga uppgifter, ingen ansvarig, inget avslut.
    assert client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart nu."}, headers=cid(client)).status_code == 403
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 404
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(eva)},
                       headers=cid(client)).status_code == 403

    # Rektorn tar bort inbjudan: ärendet försvinner för den inbjudna, det hen lade till står kvar.
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan/{eva}/ta-bort", headers=cid(client)).status_code == 200
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan/{eva}/ta-bort", headers=cid(client)).status_code == 404
    logga_in(client, "EHT")
    assert client.get(f"/eht/arenden/{aid}").status_code == 404
    assert client.get(f"/eht/filer/{fid}").status_code == 404
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE arende_id = ?", (aid,)) == 2


def test_inbjudan_fel_roll_och_fel_arende(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    aid, _ = _klagomal(client)
    eva, rita = id_for_roll(db, "EHT"), id_for_roll(db, "ADMIN")
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(rita)},
                       headers=cid(client)).status_code == 400, "bara någon i elevhälsan"
    r = client.post("/api/arenden", data={"typ": "ELEVHALSA", "rubrik": "Oro för en elev"}, headers=cid(client))
    assert client.post(f"/api/arenden/{r.json()['id']}/eht-inbjudan", data={"anvandare_id": str(eva)},
                       headers=cid(client)).status_code == 400, "elevhälsan ser redan elevärendena"
    assert client.post("/api/arenden/999999/eht-inbjudan", data={"anvandare_id": str(eva)},
                       headers=cid(client)).status_code == 404
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende SET status = 'AVSLUTAD' WHERE id = ?", (aid,))
    assert client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(eva)},
                       headers=cid(client)).status_code == 409
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende SET status = 'OPPEN' WHERE id = ?", (aid,))
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert not s.select_one("#eht-inbjudan form"), "registratorn bjuder inte in"
    for roll in ("ADMIN", "REVISOR", "EHT"):
        logga_in(client, roll)
        r = client.post(f"/api/arenden/{aid}/eht-inbjudan", data={"anvandare_id": str(eva)}, headers=cid(client),
                        follow_redirects=False)
        assert r.status_code in (303, 403), roll
    assert rader(db, "SELECT COUNT(*) FROM arende_inbjudan") == 0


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
    init_db(conn)  # en gång
    conn.close()
    assert rader(db, "SELECT anvandare_id FROM arende_inbjudan WHERE arende_id = ?", (aid,)) == eva
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende_inbjudan' AND aktor_typ = 'SYSTEM'") == 1
    logga_in(client, "EHT")
    assert client.get(f"/eht/arenden/{aid}").status_code == 200
