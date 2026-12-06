"""Säkerhet och rollisolering (2026-11-21): revisorn i /granskning och ärendelänkar, maskat utdrag för
ogranskade/skyddade/makulerade handlingar, EHT på rektorssteg via /klar, IHP AI-godkännande och /anmal/bekrafta/personer."""
import io
import json
import os
import sqlite3
import zipfile

import pytest

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def test_revisor_granskning_utestanger_elevarenden_dolda_falt_och_csv_formler(env):
    """GET /granskning får inte visa elevärenden eller sekretessmarkerad beskrivning; /granskning/export skyddar CSV."""
    client, db = env
    c = sqlite3.connect(db)
    with c:
        aid = c.execute(
            "INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) "
            "VALUES ('2027-9901', 'Anmälan om kränkning 8B', 'KRANKNING', 'OPPEN', '2026-06-01T10:00:00Z')"
        ).lastrowid
        c.execute(
            "INSERT INTO handling (arende_id, lopnr, riktning, allman_status, inkom_at, beskrivning, process_kod) "
            "VALUES (?, '2027-9901-1', 'INKOMMEN', 'ALLMAN', '2026-06-01T10:00:00Z', 'HEMLIG_ELEV_TEXT', '3.3')",
            (aid,),
        )
        c.execute(
            "INSERT INTO handling (lopnr, riktning, allman_status, inkom_at, beskrivning, sekretess_lagrum, sekretess_falt, process_kod) "
            "VALUES ('2027-9902', 'INKOMMEN', 'ALLMAN', '2026-06-01T10:00:00Z', 'DOLD_BESKRIVNING_TEXT', '[\"OSL 21:1\"]', '[\"beskrivning\"]', '9.9')"
        )
    c.close()

    logga_in(client, "REVISOR")
    r = client.get("/granskning?fran=2026-01-01&till=2027-12-31&antal=1000&seed=42")
    assert r.status_code == 200
    assert "HEMLIG_ELEV_TEXT" not in r.text, "elevärende får inte hamna i revisorns stickprov"
    assert "DOLD_BESKRIVNING_TEXT" not in r.text, "sekretessmarkerad beskrivning ska döljas"

    # CSV-export skyddar mot formelinjektion i bedömningskommentar och diarienummer
    hid = rader(db, "SELECT id FROM handling WHERE arende_id IS NULL ORDER BY id LIMIT 1")
    assert client.post(
        "/granskning/spara",
        # Ändrat medvetet (genomgång 2026-12-05): "check_ok" är ingen kontroll i formuläret, och en bedömning utan
        # något val sparas inte längre (G16). Testet gäller formelinjektionen, så det väljer OK för den första kontrollen.
        data={"handling_id": str(hid), "check_1": "OK", "kommentar": "=cmd|calc", "seed": "42"},
        headers=_h(client),
        follow_redirects=False,
    ).status_code in (200, 303)
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE handling SET lopnr = '=HYPERLINK(\"x\")' WHERE id = ?", (hid,))
    c.close()
    csv_r2 = client.get("/granskning/export?seed=42")
    assert csv_r2.status_code == 200 and "'=HYPERLINK" in csv_r2.text


def test_revisor_ser_inte_lankade_elevarenden(env):
    """Ärendelänkar på /arenden/{id} får inte läcka länkade elevärenden till REVISOR."""
    client, db = env
    c = sqlite3.connect(db)
    with c:
        vanligt = c.execute(
            "INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) "
            "VALUES ('2027-9910', 'Vanligt ärende', 'ARENDE', 'OPPEN', '2026-06-01T10:00:00Z')"
        ).lastrowid
        elev = c.execute(
            "INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) "
            "VALUES ('2027-9911', 'Kränkning klass 7C', 'KRANKNING', 'OPPEN', '2026-06-01T10:00:00Z')"
        ).lastrowid
        c.execute(
            "INSERT INTO arende_lank (from_id, till_id, typ, skapad_at) VALUES (?, ?, 'RELATERAT', '2026-06-01T10:00:00Z')",
            (vanligt, elev),
        )
    c.close()

    logga_in(client, "REVISOR")
    r = client.get(f"/arenden/{vanligt}")
    assert r.status_code == 200
    assert "2027-9911" not in r.text and "Kränkning klass 7C" not in r.text


def test_maskat_utdrag_lamnar_inte_ut_ogranskad_eller_skyddad_originalfil(env, tmp_path):
    """I ett maskat utdrag ska varken ogranskade handlingar eller skyddade personuppgifter få sin originalfil exporterad."""
    from diarium.db import connect
    from diarium.store import Store
    from diarium import utdrag

    _, db = env
    store = Store(os.environ["DIARIUM_STORE"])
    sha_ogr = store.write(b"OGRANSKAD_HEMLIG_FIL")
    sha_skydd = store.write(b"SKYDDAD_ELEV_ORIGINAL")

    conn = connect(db)
    try:
        with conn:
            hid_ogr = conn.execute(
                "INSERT INTO handling (lopnr, riktning, allman_status, inkom_at, beskrivning, process_kod) "
                "VALUES ('2027-8801', 'INKOMMEN', 'ALLMAN', '2026-06-02T10:00:00Z', 'Ogranskat mejl', '9.9')"
            ).lastrowid
            conn.execute(
                "INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, skapad_at) "
                "VALUES (?, ?, 'text/plain', ?, 'mejl.txt', 'ORIGINAL', '2026-06-02T10:00:00Z')",
                (hid_ogr, sha_ogr, len(b"OGRANSKAD_HEMLIG_FIL")),
            )
            aid = conn.execute(
                "INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) "
                "VALUES ('2027-8802', 'Vanligt med skydd', 'ARENDE', 'OPPEN', '2026-06-02T10:00:00Z')"
            ).lastrowid
            pid = conn.execute(
                "INSERT INTO person (typ, namn, aktiv, skydd) VALUES ('ELEV', 'Skyddad Elev', 1, 1)"
            ).lastrowid
            conn.execute(
                "INSERT INTO arende_deltagare (arende_id, person_id, namn, roll, del_roll) "
                "VALUES (?, ?, 'Skyddad Elev', 'ELEV', 'UTSATT')",
                (aid, pid),
            )
            hid_skydd = conn.execute(
                "INSERT INTO handling (arende_id, lopnr, riktning, allman_status, inkom_at, beskrivning, "
                "process_kod, granskad_av, granskad_at) "
                "VALUES (?, '2027-8802-1', 'INKOMMEN', 'ALLMAN', '2026-06-02T10:00:00Z', 'Handling med skydd', "
                "'9.9', 'Rita Registrator', '2026-06-02T11:00:00Z')",
                (aid,),
            ).lastrowid
            conn.execute(
                "INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, skapad_at) "
                "VALUES (?, ?, 'text/plain', ?, 'skydd.txt', 'ORIGINAL', '2026-06-02T10:00:00Z')",
                (hid_skydd, sha_skydd, len(b"SKYDDAD_ELEV_ORIGINAL")),
            )
        zip_path = utdrag.skapa(db, os.environ["DIARIUM_STORE"], str(tmp_path), "2026-06-02", "2026-06-02",
                                maskning=True, format_="paket")
    finally:
        conn.close()

    with zipfile.ZipFile(zip_path) as z:
        all_bytes = b"".join(z.read(n) for n in z.namelist())
    assert b"OGRANSKAD_HEMLIG_FIL" not in all_bytes
    assert b"SKYDDAD_ELEV_ORIGINAL" not in all_bytes


def test_eht_far_inte_markera_rektorssteg_klart_via_klar(env):
    """EHT får inte gå förbi rektorskravet (ANMAL_HUVUDMAN) via POST /api/arenden/{id}/uppgift/{uid}/klar."""
    from test_eht_formular import nytt_krankningsarende, uppgift

    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "ANMAL_HUVUDMAN")
    r = client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=_h(client))
    assert r.status_code == 403
    assert rader(db, f"SELECT klar_at FROM arende_uppgift WHERE id = {uid}") is None


def test_ihp_godkann_ai_andring_invaliderar_pdf_och_stoppar_galler(env):
    """godkann_ai_andring ska ogiltigförklara utkast-PDF och aldrig skriva över en aktiv (GALLER) IHP."""
    from diarium import ihp, styrdokument
    from diarium.db import connect

    _, db = env
    conn = connect(db)
    try:
        ihp.forbered(conn)
        styrdokument.forbered(conn)
        u = ihp.utkast(conn, user={"id": 1})
        plan = json.loads(u["plan_json"])
        with conn:
            conn.execute(
                "INSERT INTO styrdokument (nyckel, status, text_md, ref_id, skapad_at, skapad_av) "
                "VALUES ('ihp', 'UTKAST', 'text', ?, '2026-06-01T10:00:00Z', '1')",
                (u["id"],),
            )
            jid = conn.execute(
                "INSERT INTO ihp_ai (version_id, typ, status, plan_hash, resultat_json, skapad_at) "
                "VALUES (?, 'ANDRA', 'KLAR', 'h', ?, '2026-06-01T10:00:00Z')",
                (u["id"], json.dumps({"plan": plan})),
            ).lastrowid
        ihp.godkann_ai_andring(conn, {"id": 1}, jid)
        st = conn.execute("SELECT status FROM styrdokument WHERE nyckel = 'ihp' AND ref_id = ?", (u["id"],)).fetchone()[0]
        assert st == "BORTTAGET", "väntande underskrifts-PDF ska ogiltigförklaras när AI-ändring godkänns"

        # När versionen inte längre är UTKAST ska godkann_ai_andring avvisas
        with conn:
            conn.execute("UPDATE ihp_version SET status = 'GALLER' WHERE id = ?", (u["id"],))
            jid2 = conn.execute(
                "INSERT INTO ihp_ai (version_id, typ, status, plan_hash, resultat_json, skapad_at) "
                "VALUES (?, 'ANDRA', 'KLAR', 'h', ?, '2026-06-01T10:00:00Z')",
                (u["id"], json.dumps({"plan": plan})),
            ).lastrowid
        with pytest.raises(ValueError, match="utkast"):
            ihp.godkann_ai_andring(conn, {"id": 1}, jid2)
    finally:
        conn.close()


def test_anmal_personval_doljer_skyddad_elev_och_loggar_slagning(env):
    """GET /anmal/bekrafta/{token}/personer ska dölja elever med skydd=1 och logga slagningen utan namn."""
    from diarium import eht_utkast
    from diarium.db import connect

    client, db = env
    conn = connect(db)
    try:
        with conn:
            conn.execute(
                "INSERT INTO person (typ, namn, klass, aktiv, skydd) VALUES ('ELEV', 'Hemlig Skyddselev', '9Z', 1, 1)"
            )
        fel, token = eht_utkast.skapa(conn, {"epost": "lisa.larare@skolan.se", "beskrivning": "x"}, mejla=False)
        assert not fel
    finally:
        conn.close()

    r = client.get(f"/anmal/bekrafta/{token}/personer?klass=9Z")
    assert r.status_code == 200
    assert "Hemlig Skyddselev" not in r.text
    r2 = client.get(f"/anmal/bekrafta/{token}/personer?q=Hemlig")
    assert r2.status_code == 200
    assert "Hemlig Skyddselev" not in r2.text
    n = rader(db, "SELECT COUNT(*) FROM audit_logg WHERE kanal = 'anmal_personval'")
    assert n >= 2
    for row in sqlite3.connect(db).execute("SELECT efter FROM audit_logg WHERE kanal = 'anmal_personval'"):
        assert "Hemlig" not in str(row[0])
