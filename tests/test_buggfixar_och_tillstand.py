"""Buggfixar och tillståndsmaskiner (2026-11-21): api-importer/kontroller, visa_som på oaktiverat konto,
avgift i besluts-PDF, kalendarium för SYSADMIN + ICS CRLF, EHT-förifyllning, huvudman_ansvar.bedoma,
overklagande och klagomal."""
import json
import os
import sqlite3
from datetime import date, timedelta

import pymupdf
import pytest

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def test_api_har_sys_och_logging_och_hanterar_ogiltig_handling_och_kontroll_id(env):
    """api.py ska ha sys/logging importerade; handling_spara ska ge 404/400 i stället för 500."""
    from diarium import api
    assert hasattr(api, "sys") and hasattr(api, "logging")

    client, db = env
    logga_in(client, "ADMIN")
    r_404 = client.post("/api/handlingar/999999", data={"beskrivning": "x"}, headers=_h(client))
    assert r_404.status_code == 404
    hid = rader(db, "SELECT id FROM handling ORDER BY id LIMIT 1")
    r_400 = client.post(
        f"/api/handlingar/{hid}",
        data={"beskrivning": "Uppdaterad", "sekretess_kontroll_id": "inte-ett-tal"},
        headers=_h(client),
    )
    assert r_400.status_code == 400


def test_visa_som_kan_avslutas_aven_pa_oaktiverat_konto(env):
    """SYSADMIN som använder 'visa som' på ett konto med oaktiverat lösenord får inte låsas ute från /api/visa-som."""
    client, db = env
    c = sqlite3.connect(db)
    with c:
        uid = c.execute(
            "INSERT INTO anvandare (namn, epost, roll, aktiv, losen_hash, aktiverad_at) "
            "VALUES ('Ny Anvandare', 'ny@skolan.se', 'ADMIN', 1, 'scrypt$fake', NULL)"
        ).lastrowid
    c.close()

    logga_in(client, "SYSADMIN")
    assert client.post("/api/visa-som", data={"anvandare_id": str(uid)}, headers=_h(client)).status_code == 204
    # Nu ska SYSADMIN fortfarande kunna avsluta visa-som (anvandare_id="" -> tillbaka till sig själv).
    r = client.post("/api/visa-som", data={"anvandare_id": ""}, headers=_h(client))
    assert r.status_code == 204


def test_kalendarium_ger_sysadmin_lank_till_sakerhetskopia_och_rensar_cr_i_ics():
    """SYSADMIN ska behålla länkar till /sakerhetskopia och /installningar, och _ics_text ska inte lämna kvar \\r."""
    from diarium import kalendarium

    poster = [
        {"titel": "Kopia", "lank": "/sakerhetskopia#exporter", "lista": []},
        {"titel": "Inst", "lank": "/installningar#x", "lista": []},
    ]
    ut = kalendarium.for_roll(poster, "SYSADMIN")
    assert ut[0]["lank"] == "/sakerhetskopia#exporter"
    assert ut[1]["lank"] == "/installningar#x"
    assert "\r" not in kalendarium._ics_text("Rad 1\r\nRad 2\rRad 3")


def test_beslut_pdf_innehaller_avgift_nar_avgift_finns(env):
    """Tidigare var raden som lade till avgift i beslut_fatta död kod (ersatte {{besvarshanvisning}} två gånger)."""
    from diarium.db import connect
    from diarium.service import beslut_fatta
    from diarium.store import Store

    _, db = env
    store = Store(os.environ["DIARIUM_STORE"])
    # Skapa en 12-sidig PDF så att kopieringsavgift utgår (över 9 sidor)
    pdf_doc = pymupdf.open()
    for i in range(12):
        p = pdf_doc.new_page()
        p.insert_text((72, 72), f"Sida {i + 1}")
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()
    sha_pdf = store.write(pdf_bytes)

    conn = connect(db)
    try:
        bid = conn.execute("SELECT id FROM begaran WHERE status = 'NY' ORDER BY id LIMIT 1").fetchone()[0]
        user = dict(conn.execute("SELECT * FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1 LIMIT 1").fetchone())
        with conn:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('avgift_10_sidor', '50')")
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('avgift_per_sida', '2')")
            hid = conn.execute(
                "INSERT INTO handling (lopnr, riktning, beskrivning, allman_status, granskad_av, granskad_at) "
                "VALUES (9991, 'INKOMMEN', 'Lång handling för avgiftstest', 'ALLMAN', '1', '2026-06-01')"
            ).lastrowid
            fid = conn.execute(
                "INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, skapad_at) "
                "VALUES (?, ?, 'application/pdf', ?, 'lang.pdf', 'ORIGINAL', '2026-06-01')",
                (hid, sha_pdf, len(pdf_bytes)),
            ).lastrowid
            conn.execute(
                "INSERT INTO begaran_handling (begaran_id, handling_id, status) VALUES (?, ?, 'UTLAMNAS')",
                (bid, hid),
            )
            beslut_id, avgift_kr = beslut_fatta(
                conn, store, bid, "UTLAMNANDE", [fid], [], [], "Allt lämnas ut.", user,
                onskad_form="PAPPER",
                body={"checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}},
            )
        assert avgift_kr > 0
        fil_id = conn.execute("SELECT dokument_fil_id FROM beslut WHERE id = ?", (beslut_id,)).fetchone()[0]
        sha = conn.execute("SELECT sha256 FROM fil WHERE id = ?", (fil_id,)).fetchone()[0]
    finally:
        conn.close()
    with pymupdf.open(stream=store.read(sha), filetype="pdf") as doc:
        text = "\n".join(p.get_text() for p in doc)
    assert str(int(avgift_kr)) in text and "Avgift" in text


def test_overklagande_rattidsdatum_och_omprovningslas(env):
    """Rättidsprövning får inte godta datum före beslutsdatum eller ändras medan omprövning pågår."""
    from diarium import overklagande
    from diarium.db import connect

    _, db = env
    conn = connect(db)
    try:
        beg = conn.execute("SELECT id, arende_id FROM begaran ORDER BY id LIMIT 1").fetchone()
        with conn:
            bid = conn.execute(
                "INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) "
                "VALUES (?, 'AVSLAG', 'Bo Beslutsfattare', '2026-06-15T10:00:00Z')",
                (beg["arende_id"],),
            ).lastrowid
            oid = conn.execute(
                "INSERT INTO overklagande (begaran_id, beslut_id, arende_id, inkom_at, fick_del_at, status, skapad_at) "
                "VALUES (?, ?, ?, '2026-06-20', '2026-06-16', 'OVERKLAGAD', '2026-06-20T10:00:00Z')",
                (beg["id"], bid, beg["arende_id"]),
            ).lastrowid
        user = dict(conn.execute("SELECT * FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1 LIMIT 1").fetchone())
        # Datum före beslutsdatumet (2026-06-15) ska avvisas
        with pytest.raises(ValueError):
            overklagande.spara_rattidsprovning(conn, oid, user, "2026-06-10", False)
        # Medan omprövning pågår ska rättidsprövning inte få skrivas om
        with conn:
            conn.execute("UPDATE overklagande SET omprovning_pagar = 1 WHERE id = ?", (oid,))
        with pytest.raises(ValueError):
            overklagande.spara_rattidsprovning(conn, oid, user, "2026-06-16", False)
    finally:
        conn.close()


def test_eht_forifyll_folj_upp_franvaro_anvander_falt_text(env):
    """FOLJ_UPP_FRANVARO har fältet 'text' (inte 'eleven'): _forifyll ska fylla i rätt fält."""
    from diarium import eht
    from diarium.db import connect

    _, db = env
    conn = connect(db)
    try:
        arende = {
            "id": 9999,
            "anmalan_data": json.dumps({
                "uppfoljning_svar": {
                    "fungerar": "Ja, det har slutat",
                    "text": "Eleven är tillbaka.",
                    "at": "2026-11-10",
                }
            }),
        }
        uppgift = {"id": 1, "mall": "FOLJ_UPP_FRANVARO", "data_": {}}
        varden, kalla = eht._forifyll(conn, arende, uppgift)
        assert kalla == "ANMALAN"
        assert "Eleven är tillbaka." in (varden.get("text") or "")
    finally:
        conn.close()


def test_huvudman_bedoma_for_lang_text_gor_ingen_halv_commit(env):
    """Om texten + prefixet 'Åtgärda och återrapportera: ' överskrider TEXT_MAX ska bedoma avvisa innan ärendet öppnas."""
    from fastapi import HTTPException
    from diarium import huvudman_ansvar as ha
    from diarium.db import connect

    _, db = env
    conn = connect(db)
    try:
        with conn:
            aid = conn.execute(
                "INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at, avslutad_at) "
                "VALUES ('2027-7701', 'Kränkning', 'KRANKNING', 'AVSLUTAD', '2026-06-01T10:00:00Z', '2026-06-02T10:00:00Z')"
            ).lastrowid
            rid = conn.execute(
                "INSERT INTO huvudman_anmalan (arende_id, sort, skickad_at, skickad_av) "
                "VALUES (?, 'KRANKNING', '2026-06-01T12:00:00Z', 1)",
                (aid,),
            ).lastrowid
        user = dict(conn.execute("SELECT * FROM anvandare WHERE roll = 'HUVUDMAN' AND aktiv = 1 LIMIT 1").fetchone())
        with pytest.raises(HTTPException) as exc:
            ha.bedoma(conn, user, rid, {
                "bedomning": "BRIST",
                "beslutsform": "SAMMANTRADE",
                "senast": (date.today() + timedelta(days=14)).isoformat(),
                "text": "x" * 1990,
            })
        assert exc.value.status_code == 400
        assert conn.execute("SELECT status FROM arende WHERE id = ?", (aid,)).fetchone()[0] == "AVSLUTAD"
        assert conn.execute("SELECT COUNT(*) FROM huvudman_steg WHERE anmalan_id = ?", (rid,)).fetchone()[0] == 0
    finally:
        conn.close()


def test_klagomal_beslut_last_efter_atgardad_och_racker_inte_notis(env):
    """När rektorn redan återrapporterat ska beslutet inte kunna ändras; RACKER_INTE ska skicka notis till BESLUTSFATTARE."""
    from diarium import klagomal
    from diarium.db import connect

    _, db = env
    conn = connect(db)
    try:
        with conn:
            aid = conn.execute(
                "INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) "
                "VALUES ('2027-7710', 'Klagomål test', 'KLAGOMAL', 'OPPEN', '2026-06-01T10:00:00Z')"
            ).lastrowid
        klagomal.oppna(conn, aid)
        senast = (date.today() + timedelta(days=14)).isoformat()
        klagomal.beslut(conn, aid, "BRIST", "Brist i schema.", beslutsform="SAMMANTRADE", senast=senast)
        klagomal.atgardad(conn, aid, text="Schemat är rättat.")
        with pytest.raises(klagomal.Last):
            klagomal.beslut(conn, aid, "INGA_BRISTER", "", beslutsform="SAMMANTRADE")
        fore = conn.execute("SELECT COUNT(*) FROM notis WHERE skal = 'klagomal_atgard_racker_inte'").fetchone()[0]
        klagomal.atgard_bedomd(conn, aid, bedomning="RACKER_INTE", kommentar="Behöver mer uppföljning.")
        efter = conn.execute("SELECT COUNT(*) FROM notis WHERE skal = 'klagomal_atgard_racker_inte'").fetchone()[0]
        assert efter > fore
        from diarium.service import notis_text
        assert notis_text("klagomal_atgard_racker_inte") != "klagomal_atgard_racker_inte", "notisen behöver en text"
    finally:
        conn.close()
