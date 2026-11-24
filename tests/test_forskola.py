"""Förskola och fritidshem som förstaklassiga verksamheter (P2-EXT-02, P3-IMP-06, P3-EXT-01, P4-EXT-04)."""
import json
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_eht import byt  # noqa: E402
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401


def test_verksamhet_arskurs_och_klass_ordning(env):
    from diarium.db import connect
    from diarium.eht_statistik import arskurs
    from diarium.skolregister import ar_forskola, klass_ordning, verksamhet_for

    _client, db = env
    assert verksamhet_for("Förskola Ekorren") == "FORSKOLA"
    assert verksamhet_for("Avd Blåbäret") == "FORSKOLA"
    assert verksamhet_for("Blåbäret", enhet="Förskola") == "FORSKOLA"
    assert verksamhet_for("FA") == "GRUNDSKOLA"
    assert verksamhet_for("Förskoleklass A") == "GRUNDSKOLA"
    assert verksamhet_for("Fritidshem") == "FRITIDSHEM"
    assert verksamhet_for("Fritids Ugglan") == "FRITIDSHEM"
    assert ar_forskola("Förskola Ekorren") is True
    assert ar_forskola("FA") is False
    assert ar_forskola("Fritidshem") is False

    # Buggfixar i arskurs() och klass_ordning(): Fritidshem får inte bli "F" (Förskoleklass)
    assert arskurs("Fritidshem") == "Fritidshem"
    assert arskurs("Förskola Ekorren") == "Förskola"
    assert arskurs("Blåbäret", enhet="Förskola") == "Förskola"
    assert arskurs("FA") == "F"
    assert arskurs("F-klass") == "F"
    assert arskurs("8A") == "8"
    assert klass_ordning("Förskola Ekorren") < klass_ordning("FA") < klass_ordning("1A") < klass_ordning("9A") < klass_ordning("Fritidshem")

    # Valfri inställning forskola_avdelningar
    conn = connect(db)
    try:
        with conn:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('forskola_avdelningar', 'Blåbäret, Lingonet')")
        assert verksamhet_for("Blåbäret", conn=conn) == "FORSKOLA"
        assert arskurs("Lingonet", conn=conn) == "Förskola"
    finally:
        conn.close()


def test_demo_seed_forskolebarn_utan_epost_och_med_vardnadshavare(env):
    _client, db = env
    c = sqlite3.connect(db)
    try:
        forsk = c.execute("SELECT namn, epost FROM person WHERE typ = 'ELEV' AND klass LIKE 'Förskola%'").fetchall()
        assert len(forsk) == 8
        assert all(ep is None for _, ep in forsk), f"Förskolebarn ska inte ha e-post: {forsk}"
        skola = c.execute("SELECT namn, epost FROM person WHERE typ = 'ELEV' AND klass = '7A'").fetchall()
        assert skola and all(ep and "@demo.skola.se" in ep for _, ep in skola)
        alma_vh = c.execute(
            "SELECT v.namn FROM person e JOIN person_vardnadshavare pv ON pv.elev_id = e.id "
            "JOIN person v ON v.id = pv.vh_id WHERE e.namn = 'Alma Asp'"
        ).fetchall()
        assert alma_vh and alma_vh[0][0] == "Sara Asp"
    finally:
        c.close()


def test_eht_kort_forskola_etiketter_och_dold_franvaro(env):
    client, db = env
    logga_in(client, "EHT")
    alma_id = rader(db, "SELECT id FROM person WHERE namn = 'Alma Asp' AND typ = 'ELEV'")
    vera_id = rader(db, "SELECT id FROM person WHERE namn = 'Vera Vaskadotter' AND typ = 'ELEV'")

    s_alma = BeautifulSoup(client.get(f"/eht/personer/{alma_id}").text, "html.parser")
    bakgrund = s_alma.find(id="bakgrund")
    dts = [dt.get_text(strip=True) for dt in bakgrund.select("dl.eht-fakta dt")]
    assert "Avdelning" in dts and "Ansvarig pedagog" in dts
    assert "barn)" in bakgrund.get_text(" ")
    val_typer = {o["value"]: o.get_text(strip=True) for o in s_alma.select("select#ny-typ option") if o.get("value")}
    assert "FRANVARO" not in val_typer, "FRANVARO ska döljas för förskolebarn på kortet"
    assert "8 kap. 9 §" in val_typer["ELEVHALSA"]

    s_vera = BeautifulSoup(client.get(f"/eht/personer/{vera_id}").text, "html.parser")
    dts_v = [dt.get_text(strip=True) for dt in s_vera.find(id="bakgrund").select("dl.eht-fakta dt")]
    assert "Klass" in dts_v and "Mentor" in dts_v
    val_v = {o["value"] for o in s_vera.select("select#ny-typ option") if o.get("value")}
    assert "FRANVARO" in val_v


def test_forskola_franvaro_option_a_och_stod_8_kap_och_5_kap_dold(env):
    client, db = env
    logga_in(client, "EHT")
    alma_id = rader(db, "SELECT id FROM person WHERE namn = 'Alma Asp' AND typ = 'ELEV'")
    vera_id = rader(db, "SELECT id FROM person WHERE namn = 'Vera Vaskadotter' AND typ = 'ELEV'")

    # Alternativ A: POST /api/arenden med FRANVARO + förskolebarn tillåts (200) men visar tydlig varning på sidan
    r_fr = client.post(
        "/api/arenden",
        data={"typ": "FRANVARO", "rubrik": "Lång frånvaro, förskola", "person_id": str(alma_id)},
        headers=cid(client),
    )
    assert r_fr.status_code == 200, r_fr.text
    s_fr = BeautifulSoup(client.get(f"/eht/arenden/{r_fr.json()['id']}").text, "html.parser")
    varning = s_fr.find(id="forskola-franvaro-varning")
    assert varning is not None and "7 kap. 19 a §" in varning.get_text()

    # Särskilt stöd i förskolan -> 8 kap. 9 § uppgifter (inte 3 kap. 9 § åtgärdsprogram)
    r_stod = client.post(
        "/api/arenden",
        data={"typ": "ELEVHALSA", "rubrik": "Särskilt stöd i förskolan", "person_id": str(alma_id), "stod_steg": "1"},
        headers=cid(client),
    )
    assert r_stod.status_code == 200, r_stod.text
    aid_stod = r_stod.json()["id"]
    c = sqlite3.connect(db)
    try:
        uppg = c.execute("SELECT text, mall FROM arende_uppgift WHERE arende_id = ? ORDER BY id", (aid_stod,)).fetchall()
    finally:
        c.close()
    assert [m for _, m in uppg] == ["KARTLAGG_STOD", "FOLJ_UPP_STOD"]
    assert all("8 kap. 9 §" in t for t, _ in uppg)
    assert not any("3 kap. 9 §" in t for t, _ in uppg)

    # Kränkning i förskolan: döljer "Disciplinär åtgärd (skollagen 5 kap.)" och visar förskoleplatser
    r_kr = client.post(
        "/api/arenden",
        data={"typ": "KRANKNING", "rubrik": "Händelse på avdelningen", "person_id": str(alma_id)},
        headers=cid(client),
    )
    assert r_kr.status_code == 200, r_kr.text
    aid_kr = r_kr.json()["id"]
    uid_atg = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'ATGARDER'", (aid_kr,))
    s_atg = BeautifulSoup(client.get(f"/eht/arenden/{aid_kr}/uppgifter/{uid_atg}").text, "html.parser")
    assert "Disciplinär åtgärd (skollagen 5 kap.)" not in s_atg.get_text()
    assert "Anpassning på avdelningen" in s_atg.get_text()

    uid_dok = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid_kr,))
    s_dok = BeautifulSoup(client.get(f"/eht/arenden/{aid_kr}/uppgifter/{uid_dok}").text, "html.parser")
    platser = [o.get_text(strip=True) for o in s_dok.select("select[name=plats] option")]
    assert "Avdelningen" in platser and "Förskolegården" in platser

    # Spara förskoleplats i formuläret -> godtas och handlingen får OSL 23:1 som sekretessgolv!
    r_sp = client.post(
        f"/api/eht/arenden/{aid_kr}/uppgifter/{uid_dok}",
        data={
            "datum": "2026-11-20",
            "allvar": "Eleven upplever sig kränkt",
            "plats": "Avdelningen",
            "vad": "Ett barn blev knuffat i tamburen.",
        },
        headers=cid(client),
    )
    assert r_sp.status_code == 200, r_sp.text
    hid = rader(db, "SELECT id FROM handling WHERE arende_id = ? ORDER BY id DESC LIMIT 1", (aid_kr,))
    lagrum = json.loads(rader(db, "SELECT sekretess_lagrum FROM handling WHERE id = ?", (hid,)) or "[]")
    assert lagrum == ["OSL 23:1"], f"Förskoleärende ska få OSL 23:1 som sekretessgolv, fick {lagrum}"

    # Skolärende har kvar Disciplinär åtgärd (skollagen 5 kap.) och får OSL 23:2 st.2
    r_sk = client.post(
        "/api/arenden",
        data={"typ": "KRANKNING", "rubrik": "Kränkning, 7A", "person_id": str(vera_id)},
        headers=cid(client),
    )
    aid_sk = r_sk.json()["id"]
    uid_sk_atg = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'ATGARDER'", (aid_sk,))
    assert "Disciplinär åtgärd (skollagen 5 kap.)" in client.get(f"/eht/arenden/{aid_sk}/uppgifter/{uid_sk_atg}").text


def test_handling_osl_tips_tjanst_uppdrag_sok_och_statistik_verksamhet(env):
    client, db = env
    from diarium import tjanst

    assert tjanst.UPPDRAG["MENTOR"] == "Mentor till eleven"
    assert "FORSKOLA" in tjanst.UPPDRAG and "FRITIDS" in tjanst.UPPDRAG and "SPECIALPEDAGOG" in tjanst.UPPDRAG

    # Skapa en förskolehandling och en fritidshemshandling via ADMIN och verifiera OSL-tips och /sok + /statistik
    byt(client, "ADMIN")
    r1 = client.post(
        "/api/skapa/anteckning",
        data={"typ": "ANNAT", "rubrik": "Tillbudsrapport från förskolan Solen", "text": "Ett barn föll på förskolegården."},
        headers=cid(client),
    )
    assert r1.status_code == 200, r1.text
    h1 = r1.json()["handling_id"]
    # Tagga handlingen med forskola
    t_forsk = rader(db, "SELECT id FROM tagg WHERE slug = 'forskola'")
    assert t_forsk is not None
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT OR IGNORE INTO handling_tagg (handling_id, tagg_id) VALUES (?, ?)", (h1, t_forsk))
    c.close()

    s_h1 = BeautifulSoup(client.get(f"/handlingar/{h1}").text, "html.parser")
    tips = s_h1.find(id="sekretess-verksamhet-tips")
    assert tips is not None and "OSL 23:1" in tips.get_text()
    # Får inte ligga inuti table.fakta.redigera (layoutbeslut 2026-11-24)
    assert tips.find_parent("table", class_="fakta") is None

    r2 = client.post(
        "/api/skapa/anteckning",
        data={"typ": "ANNAT", "rubrik": "Anteckning om fritidshemmet", "text": "Rutin för hämtning på fritids."},
        headers=cid(client),
    )
    assert r2.status_code == 200, r2.text
    h2 = r2.json()["handling_id"]
    s_h2 = BeautifulSoup(client.get(f"/handlingar/{h2}").text, "html.parser")
    tips2 = s_h2.find(id="sekretess-verksamhet-tips")
    assert tips2 is not None and "OSL 23:3" in tips2.get_text()

    # /sok verksamhetsfilter
    r_sok = client.get("/sok?verksamhet=forskola")
    assert r_sok.status_code == 200
    assert "Tillbudsrapport från förskolan Solen" in r_sok.text
    assert "Anteckning om fritidshemmet" not in r_sok.text

    # /statistik verksamhetsfilter
    r_stat = client.get("/statistik?verksamhet=forskola")
    assert r_stat.status_code == 200
    assert 'value="forskola" selected' in r_stat.text

    # Förskolans handlingstyper under 3.2 i IHP
    from pathlib import Path
    ihp_typer = json.loads((Path(__file__).resolve().parent.parent / "src/diarium/content/ihp_handlingstyper.json").read_text(encoding="utf-8"))
    namn_32 = {r["namn"] for r in ihp_typer["3.2"]}
    assert {"Beslut om plats i förskola", "Avgift / maxtaxa i förskola", "Tillbudsrapport i förskola"} <= namn_32

    # /eht/statistik urval med Förskola (ingen "årskurs Förskola")
    byt(client, "EHT")
    alma_id = rader(db, "SELECT id FROM person WHERE namn = 'Alma Asp' AND typ = 'ELEV'")
    assert client.post(
        "/api/arenden",
        data={"typ": "ELEVHALSA", "rubrik": "Stöd i förskolan", "person_id": str(alma_id)},
        headers=cid(client),
    ).status_code == 200
    s_es = BeautifulSoup(client.get("/eht/statistik?ak=Förskola").text, "html.parser")
    urval_t = s_es.select_one(".urval-text").get_text(" ", strip=True)
    assert "Förskola" in urval_t and "årskurs Förskola" not in urval_t
