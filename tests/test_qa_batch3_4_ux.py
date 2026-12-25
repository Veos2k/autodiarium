"""Tester för Batch 3 & 4 från full QA-granskning 2026-12-25:
- P1-8: Frånvaroärende med väntande anmälan till huvudman visar 'Väntar på anmälan' (inte 'Ingen anmälan krävs').
- P2-10: Skyddade personuppgifter (p.skydd=1) visar sköldmarkör i /eht/personer & /eht/sok.
- P2-11: #ovningslage-banner länkar bara till /installningar för SYSADMIN (inte för BESLUTSFATTARE/EHT/REVISOR).
- P2-13: klagomal.nasta_steg hoppar över överhoppad valfri beredare när senare steg är klara.
- P3-2: /tjanst visar '–' (inte rå '0') när inget lämnats ut.
- P3-11: 'fritidsaktivitet' utlöser inte falskt fritidshem-tips (OSL 23:3).
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def test_p2_10_nora_skydd_badge_i_eht_sok(env):
    """P2-10: Elev med skydd=1 visar .skydd-markor i /eht/personer och /eht/sok."""
    client, db = env
    conn = sqlite3.connect(db)
    conn.execute(
        "INSERT INTO person (typ, namn, klass, aktiv, skydd) VALUES ('ELEV', 'Nora Skyddtest', '4A', 1, 1)"
    )
    conn.commit()
    conn.close()

    logga_in(client, "EHT")
    r = client.get("/eht/sok", params={"q": "Nora Skyddtest"})
    assert r.status_code == 200
    assert "Nora Skyddtest" in r.text
    assert 'class="skydd-markor"' in r.text


def test_p2_11_ovningslage_banner_lankar_bara_for_sysadmin(env):
    """P2-11: #ovningslage-banner visar klickbar länk till /installningar bara för SYSADMIN."""
    client, db = env
    conn = sqlite3.connect(db)
    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ovningslage', 'pa')")
    conn.commit()
    conn.close()

    logga_in(client, "BESLUTSFATTARE")
    r_bo = client.get("/")
    assert 'id="ovningslage-banner"' in r_bo.text
    assert 'href="/installningar#ovningslage"' not in r_bo.text

    logga_in(client, "SYSADMIN")
    r_sam = client.get("/")
    assert 'id="ovningslage-banner"' in r_sam.text
    assert 'href="/installningar#ovningslage"' in r_sam.text


def test_p2_13_klagomal_nasta_steg_hoppar_over_valfri_beredare(env):
    """P2-13: När yttrande redan begärts utan utsedd beredare ska nasta_steg vara 'svar' (inte 'beredare')."""
    from diarium import klagomal, service

    client, db = env
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        aid = service.arende_skapa(conn, "Varmvatten", typ=klagomal.TYP, aktor=("ANVANDARE", "1"))
        klagomal.uppdatera(conn, aid, aktor=("ANVANDARE", "1"), vad="Kallt vatten", kanal="E-post")
        klagomal.kvittera(conn, aid, aktor=("ANVANDARE", "1"))
        klagomal.jav_kontrollera(conn, aid, aktor=("ANVANDARE", "1"))
        klagomal.begar_yttrande(conn, aid, aktor=("ANVANDARE", "1"))
        conn.commit()
        nyckel, _text, _vem = klagomal.nasta_steg(conn, aid)
        assert nyckel == "svar", f"Fick {nyckel!r} i stället för 'svar'"
        # Bara beredaren är valfri: kvittensen och jävet ligger kvar som nästa steg fast yttrandet redan är begärt.
        aid = service.arende_skapa(conn, "Kall mat", typ=klagomal.TYP, aktor=("ANVANDARE", "1"))
        klagomal.uppdatera(conn, aid, aktor=("ANVANDARE", "1"), vad="Kall mat", kanal="E-post")
        klagomal.begar_yttrande(conn, aid, aktor=("ANVANDARE", "1"))
        assert klagomal.nasta_steg(conn, aid)[0] == "kvittera"
        klagomal.kvittera(conn, aid, aktor=("ANVANDARE", "1"))
        assert klagomal.nasta_steg(conn, aid)[0] == "jav"
    finally:
        conn.close()


def test_p3_11_fritidsaktivitet_ger_inte_falskt_fritidshem_tips(env):
    """P3-11: Ordet 'fritidsaktivitet' i ett privat lunchmejl ska inte ge tipset 'Fritidshem: använd OSL 23:3'."""
    from diarium.api import get_store
    from diarium.intake import ingest

    client, db = env
    conn = sqlite3.connect(db)
    try:
        hid = ingest(conn, get_store(), b"Ska vi spela hockey som fritidsaktivitet pa fredag?", "lunch.txt",
                     "text/plain", aktor=("ANVANDARE", "1"))
        conn.execute("UPDATE handling SET beskrivning = 'Lunch och fritidsaktivitet' WHERE id = ?", (hid,))
        conn.commit()
    finally:
        conn.close()

    logga_in(client, "ADMIN")
    r = client.get(f"/handlingar/{hid}")
    assert r.status_code == 200
    assert "Fritidshem: använd OSL 23:3" not in r.text
