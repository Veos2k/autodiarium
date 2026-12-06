"""Tests för kärnprocesser: R1, append-only, hashkedja, klassa, gallra, arende, v_diarium och effektivt_lage."""
import hashlib
import json
import os
import sqlite3
import tempfile
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from diarium.db import connect, init_db, logg, verifiera_kedja
from diarium.intake import ingest
from diarium.service import (
    arende_avsluta,
    arende_skapa,
    begaran_skapa,
    effektivt_lage,
    fore_2027,
    gallra,
    gallring_foresla,
    handling_koppla,
    klassa,
    rattelse_godkann,
    stockholm_now,
    validate_beskrivning,
)
from diarium.store import Store
from test_ui_flows import env  # noqa: F401


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_db(conn)
    yield conn
    conn.close()


@pytest.fixture
def store():
    with tempfile.TemporaryDirectory() as d:
        yield Store(d)


def _ny_handling(db, inkom="2027-01-15T10:00:00", extra_cols="", extra_vals=()):
    cols = f"inkom_at{', ' + extra_cols if extra_cols else ''}"
    qs = ",".join("?" for _ in range(1 + len(extra_vals)))
    db.execute(f"INSERT INTO handling ({cols}) VALUES ({qs})", (inkom, *extra_vals))
    db.commit()
    return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def test_r1_append_only_hashkedja_och_process_seed(db):
    """R1 före/efter 2027, append-only på audit_logg & fil, hashkedje-manipulering och seedad process-tabell."""
    assert fore_2027(datetime(2026, 12, 31, 23, 59, tzinfo=ZoneInfo("Europe/Stockholm"))) is True
    assert fore_2027(datetime(2027, 1, 1, 0, 0, tzinfo=ZoneInfo("Europe/Stockholm"))) is False
    assert db.execute("SELECT COUNT(*) FROM process").fetchone()[0] > 0

    logg(db, "SYSTEM", "CREATE", "test", rad_id=1)
    logg(db, "SYSTEM", "CREATE", "test", rad_id=2)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("UPDATE audit_logg SET atgard = 'X' WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("DELETE FROM audit_logg WHERE id = 1")
    ok, brott = verifiera_kedja(db)
    assert ok, brott

    hid = _ny_handling(db)
    db.execute("INSERT INTO fil (handling_id, sha256, skapad_at) VALUES (?, 'abc', '2027-01-01')", (hid,))
    db.commit()
    for sql in ("UPDATE fil SET sha256 = 'xyz' WHERE id = 1",
                "DELETE FROM fil WHERE id = 1",
                "UPDATE fil SET mime = 'x' WHERE id = 1"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute(sql)

    # Simulera manipulering i en ny databas med felaktig prev_hash.
    db2 = sqlite3.connect(":memory:")
    init_db(db2)
    logg(db2, "SYSTEM", "CREATE", "test", rad_id=1)
    now_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    rad = {"ts": now_str, "aktor_typ": "SYSTEM", "aktor_id": None, "kanal": None, "atgard": "CREATE",
           "tabell": "test", "rad_id": "3", "fore": None, "efter": None, "orsak": None, "modell": None,
           "manual_version": None, "prev_hash": "wrong_prev"}
    fake_h = hashlib.sha256(("wrong_prev" + json.dumps(rad, sort_keys=True, ensure_ascii=False)).encode("utf-8")).hexdigest()
    db2.execute("INSERT INTO audit_logg (ts, aktor_typ, atgard, tabell, rad_id, prev_hash, hash) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (now_str, "SYSTEM", "CREATE", "test", "3", "wrong_prev", fake_h))
    db2.commit()
    ok2, brott2 = verifiera_kedja(db2)
    db2.close()
    assert not ok2 and any("mismatch" in b for b in brott2)


def test_klassa_validering_fore_2027_och_transaktion(db, tmp_path):
    """Alla klassa-spärrar, validate_beskrivning, misslyckad klassa utan audit, FORE_2027 och atomisk fil-DB."""
    assert validate_beskrivning("OK") == []
    assert validate_beskrivning("A" * 81) != []
    assert validate_beskrivning("Person 850101-1234") != []
    assert validate_beskrivning("Mail: a@b.com") != []

    hid = _ny_handling(db)
    for match, args in (
        ("beskrivning > 80", ("", "", "A" * 81, None, None)),
        ("personnummer", ("", "", "Gällande person 850101-1234", None, None)),
        ("e-postadress", ("", "", "Kontakt: test@example.com", None, None)),
        ("okänt lagrum", ("", "", "Test", ["FAKE 99:99"], None)),
        ("sekretessfält", ("Sven Svensson", "Rektor", "Gällande Sven Svensson", ["OSL 23:1"], ["avsandare"])),
        ("kräver sekretess_lagrum", ("Anna Lindström", "Registrator", "Begäran om allmän handling – elev åk 5", [], ["avsandare"])),
    ):
        with pytest.raises(ValueError, match=match):
            klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1", "INKOMMEN", "2027-01-15T10:00:00", *args)
    assert db.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'handling' AND rad_id = ?", (str(hid),)).fetchone()[0] == 0

    klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1", "INKOMMEN", "2027-01-15T10:00:00",
           "Vårdnadshavare", "Rektor", "Anmälan om kränkande behandling – åk 4")
    row = db.execute("SELECT allman_status, process_kod FROM handling WHERE id = ?", (hid,)).fetchone()
    assert row["allman_status"] == "ALLMAN" and row["process_kod"] == "3.1"

    hid_gr = _ny_handling(db, extra_cols="granskad_av", extra_vals=("admin",))
    with pytest.raises(ValueError, match="redan granskad"):
        klassa(db, hid_gr, "inkommen_handling", "ALLMAN", "3.1", "INKOMMEN", "2027-01-15T10:00:00", "", "", "Test")

    hid_f = _ny_handling(db, inkom="2026-12-31T23:59:00+01:00")
    klassa(db, hid_f, "inkommen_handling", "ALLMAN", "3.1", "INKOMMEN", "2026-12-31T23:59:00+01:00", "Test", "Rektor", "Testbeskrivning")
    assert db.execute("SELECT allman_status FROM handling WHERE id = ?", (hid_f,)).fetchone()["allman_status"] == "FORE_2027"

    # Atomisk commit i en riktig fil-databas.
    dbpath = str(tmp_path / "test.db")
    conn = connect(dbpath)
    conn.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    conn.commit()
    fhid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    klassa(conn, fhid, "inkommen_handling", "ALLMAN", "3.1", "INKOMMEN", "2027-01-15T10:00:00", "Test", "Rektor", "Test")
    conn2 = connect(dbpath)
    frow = conn2.execute("SELECT allman_status, process_kod FROM handling WHERE id = ?", (fhid,)).fetchone()
    assert frow["allman_status"] == "ALLMAN" and frow["process_kod"] == "3.1"
    assert conn2.execute("SELECT COUNT(*) FROM audit_logg WHERE atgard = 'UPDATE' AND tabell = 'handling'").fetchone()[0] > 0
    conn.close()
    conn2.close()


def test_gallring_regler_sju_ar_och_utforande(db, store):
    """Gallring: före bevaras_till, NULL, utan beslut_id, 7-årsspärr även för upprättade, och lyckad gallring."""
    nu = stockholm_now()
    db.execute("INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) VALUES (1, 'GALLRING', 'admin', ?)", (nu.isoformat(),))
    db.commit()
    bid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    hid_framtid = _ny_handling(db, extra_cols="bevaras_till, beskrivning", extra_vals=("2035-01-15", "Test"))
    with pytest.raises(ValueError, match="bevaras_till"):
        gallra(db, [hid_framtid], bid)

    hid_null = _ny_handling(db, inkom="2020-01-15T10:00:00", extra_cols="bevaras_till, beskrivning", extra_vals=(None, "Test"))
    with pytest.raises(ValueError, match="bevaras för evigt"):
        gallra(db, [hid_null], bid)

    with pytest.raises(ValueError, match="beslut_id"):
        gallra(db, [hid_framtid], None)

    # 7-årsspärren gäller också upprättade handlingar (bara upprattad_at).
    db.execute("INSERT INTO handling (upprattad_at, bevaras_till, beskrivning, riktning) VALUES (?, ?, 'Test', 'UPPRATTAD')",
               ((nu - timedelta(days=365 * 3)).isoformat(), (nu - timedelta(days=1)).date().isoformat()))
    db.commit()
    hid_upp = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    with pytest.raises(ValueError, match="före 7 år"):
        gallra(db, [hid_upp], bid)
    assert db.execute("SELECT gallrad_at FROM handling WHERE id = ?", (hid_upp,)).fetchone()[0] is None
    with pytest.raises(ValueError, match="före 7 år"):
        gallring_foresla(db, [hid_upp])

    # Lyckad gallring efter passerat bevaras_till.
    hid_ok = _ny_handling(db, inkom="2019-01-15T10:00:00", extra_cols="bevaras_till, beskrivning", extra_vals=("2026-01-01", "Test"))
    gallra(db, [hid_ok], bid, store=store)
    row = db.execute("SELECT gallrad_at, avsandare, mottagare FROM handling WHERE id = ?", (hid_ok,)).fetchone()
    assert row["gallrad_at"] is not None and row["avsandare"] is None and row["mottagare"] is None


def test_v_diarium_store_och_intake(db, store, tmp_path):
    """v_diarium maskning/omaskat, Store write-once + hash-mismatch, intake idempotens och RFC2822-datum."""
    h_sek = _ny_handling(db, extra_cols="avsandare, beskrivning, sekretess_falt", extra_vals=("Sensitiv Person", "Test", '["avsandare"]'))
    h_off = _ny_handling(db, extra_cols="avsandare, beskrivning", extra_vals=("Allmän Person", "Test"))
    assert db.execute("SELECT avsandare FROM v_diarium WHERE id = ?", (h_sek,)).fetchone()["avsandare"] == "[sekretess]"
    assert db.execute("SELECT avsandare FROM v_diarium WHERE id = ?", (h_off,)).fetchone()["avsandare"] == "Allmän Person"

    data = b"test content"
    sha = store.write(data)
    assert store.write(data) == sha and store.read(sha) == data
    fake_sha = hashlib.sha256(b"original but different").hexdigest()
    p = os.path.join(store.root, fake_sha[:2], fake_sha)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(b"other content")
    with pytest.raises(ValueError, match="hash mismatch"):
        store.read(fake_sha)

    eml = b"Subject: Test\r\nMessage-ID: <test@example.com>\r\nDate: Mon, 15 Jan 2027 10:00:00 +0100\r\n\r\nBody"
    hid1 = ingest(db, store, eml, "test.eml", "application/eml")
    assert ingest(db, store, eml, "test.eml", "application/eml") == hid1

    eml2 = b"From: a@b.se\nDate: Thu, 11 Feb 2027 08:14:00 +0100\nMessage-ID: <x@y>\n\nhej\n"
    hid2 = ingest(db, Store(str(tmp_path)), eml2, "a.eml", "application/eml")
    r2 = db.execute("SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", (hid2,)).fetchone()
    assert r2[0].startswith("2027-02-11T08:14:00") and r2[1] == 0


def test_arende_numrering_koppla_avsluta_rattelse_och_begaran(db):
    """Sekventiell ärendenumrering, koppla/avsluta, rättelse (frivillig orsak + fält-whitelist) och begäran."""
    a1, a2, a3 = arende_skapa(db, "Test 1"), arende_skapa(db, "Test 2"), arende_skapa(db, "Test 3")
    nums = [r["arende_nr"] for r in db.execute("SELECT arende_nr FROM arende ORDER BY id").fetchall()]
    year = stockholm_now().year
    assert nums == [f"{year}-0001", f"{year}-0002", f"{year}-0003"]

    hid = _ny_handling(db, extra_cols="granskad_av, beskrivning", extra_vals=("admin", "Gammal"))
    handling_koppla(db, hid, a1)
    assert db.execute("SELECT arende_id FROM handling WHERE id = ?", (hid,)).fetchone()["arende_id"] == a1
    arende_avsluta(db, a1, "Slutfört")
    assert db.execute("SELECT status FROM arende WHERE id = ?", (a1,)).fetchone()["status"] == "AVSLUTAD"

    rattelse_godkann(db, hid, "beskrivning", "Nytt", None, "admin")
    assert db.execute("SELECT beskrivning FROM handling WHERE id = ?", (hid,)).fetchone()[0] == "Nytt"
    assert '"Gammal"' in db.execute("SELECT fore FROM audit_logg ORDER BY id DESC LIMIT 1").fetchone()[0]
    with pytest.raises(ValueError, match="ogiltigt fält"):
        rattelse_godkann(db, hid, "invalid_field", "Nytt", "orsak", "admin")

    bid, aid = begaran_skapa(db, text="Jag begär...", kanal="MEJL")
    row = db.execute("SELECT tidsmal_at, status, arende_id FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert bid and aid and row["tidsmal_at"] is not None and row["status"] == "NY" and row["arende_id"] == aid


def test_effektivt_lage_tidsmal_och_gallring_full(db, monkeypatch):
    """effektivt_lage (MINDRE/FULL/default), begärans tidsmål i MINDRE & FULL, samt gallring_foresla med/utan ref."""
    import diarium.service as svc
    tz = ZoneInfo("Europe/Stockholm")
    # Default är STOR -> FULL efter 2029.
    assert effektivt_lage(db, datetime(2030, 6, 15, 12, 0, tzinfo=tz)) == "FULL"
    db.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('huvudman_storlek', 'MINDRE')")
    assert effektivt_lage(db, datetime(2030, 6, 15, 12, 0, tzinfo=tz)) == "MINDRE"
    db.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('huvudman_storlek', 'STOR')")
    assert effektivt_lage(db, datetime(2028, 12, 31, 23, 59, tzinfo=tz)) == "MINDRE"
    assert effektivt_lage(db, datetime(2029, 1, 1, 0, 0, tzinfo=tz)) == "FULL"

    # Begärans tidsmål (2 arbetsdagar i både 2028 och 2029).
    monkeypatch.setattr(svc, "stockholm_now", lambda: datetime(2028, 6, 15, 10, 0, tzinfo=tz))
    bid1, _ = begaran_skapa(db, text="Test", kanal="MEJL", typ="TF")
    assert datetime.fromisoformat(db.execute("SELECT tidsmal_at FROM begaran WHERE id = ?", (bid1,)).fetchone()["tidsmal_at"]).day == 19

    monkeypatch.setattr(svc, "stockholm_now", lambda: datetime(2029, 6, 15, 10, 0, tzinfo=tz))
    bid2, _ = begaran_skapa(db, text="Test", kanal="MEJL", typ="TF")
    assert datetime.fromisoformat(db.execute("SELECT tidsmal_at FROM begaran WHERE id = ?", (bid2,)).fetchone()["tidsmal_at"]).day == 19

    # FULL: gallring_foresla kräver gallringsbeslut_ref på processen.
    hid = _ny_handling(db, inkom="2019-01-15T10:00:00", extra_cols="bevaras_till, process_kod", extra_vals=("2026-01-01", "3.1"))
    with pytest.raises(ValueError, match="gallringsbeslut_ref"):
        gallring_foresla(db, [hid], aktor=("AI", "test"))
    db.execute("UPDATE process SET gallringsbeslut_ref = 'kommun-2029-001' WHERE kod = '3.1'")
    db.commit()
    gallring_foresla(db, [hid], aktor=("AI", "test"))


def test_db_index_wal_och_diarienummer_enhet(tmp_path, monkeypatch):
    """Skalningsindex i SQLite (+ WAL i produktionsläge), diarienummerformat, löpnummer-migrering och indexnamn."""
    from diarium import db as _db
    from diarium.service import diarienummer, handling_for_diarienummer

    monkeypatch.setattr(_db, "FAST_TEST_DB", False)
    conn = connect(str(tmp_path / "d.db"))
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        idx = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        for namn in ("idx_handling_arende", "idx_handling_tagg_tagg", "idx_audit_rad", "idx_begaran_handling_h"):
            assert namn in idx, namn
        fragor = [
            ("audit_logg", "SELECT ts, efter FROM audit_logg WHERE kanal = 'sakerhetskopia' ORDER BY id DESC LIMIT 1"),
            ("audit_logg", "SELECT ts FROM audit_logg WHERE aktor_typ = 'AI' AND ts >= '2026-01-01' ORDER BY ts DESC LIMIT 1"),
            ("fil", "SELECT * FROM fil WHERE harledd_fran = 1 AND roll = 'PDF'"),
            ("handling_lank", "SELECT handling_id FROM handling_lank WHERE arende_id = 1"),
            ("begaran", "SELECT id FROM begaran WHERE arende_id = 1"),
            ("begaran", "SELECT id FROM begaran WHERE status != 'KLAR'"),
            ("jobb", "SELECT id, status FROM jobb WHERE typ = 'PROVLAS' AND status IN ('KLAR', 'FEL') ORDER BY id DESC LIMIT 2"),
            ("tjanstebegaran", "SELECT id FROM tjanstebegaran WHERE status = 'NY'"),
            ("handling", "SELECT id FROM handling WHERE lopnr = '2026-00001'"),
            ("arende", "SELECT id FROM arende WHERE typ = 'KRANKNING' AND status = 'OPPEN'"),
        ]
        for tabell, sql in fragor:
            plan = " | ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql).fetchall())
            assert f"SCAN {tabell}" not in plan or "USING INDEX" in plan or "USING COVERING INDEX" in plan, (tabell, plan, sql)
    finally:
        conn.close()

    assert diarienummer("2026-00017", "2026-0004") == "2026-0004-00017"
    assert diarienummer("2026-00017", None) == "2026-0000-00017" and diarienummer(None, "2026-0004") == ""
    c = connect(":memory:")
    init_db(c)
    for _ in range(3):
        c.execute("INSERT INTO handling (beskrivning, inkom_at) VALUES ('x', '2025-03-01')")
    nr = [r[0] for r in c.execute("SELECT lopnr FROM handling ORDER BY id")]
    assert [n[5:] for n in nr] == ["00001", "00002", "00003"] and all(n[:4].isdecimal() for n in nr)
    c.execute("UPDATE handling SET lopnr = NULL WHERE id > 1")
    init_db(c)
    assert [r[0][5:] for r in c.execute("SELECT lopnr FROM handling ORDER BY id")] == ["00001", "00002", "00003"]
    assert c.execute("SELECT lopnr FROM handling WHERE id = 2").fetchone()[0] == "2025-00002"
    assert handling_for_diarienummer(c, "2099-0007-00003") == 3 and handling_for_diarienummer(c, "00002") == 2
    assert handling_for_diarienummer(c, "hej") is None
    c.close()


def test_diarienummer_sok_och_uppladdning_dubblett(env):
    """Diarienummer på handlingssida/sök, samt uppladdning via webben med dubblettvarning och HX-Redirect."""
    from bs4 import BeautifulSoup
    from test_ui_flows import logga_in, rader
    client, db_path = env
    logga_in(client, "ADMIN")
    hid = rader(db_path, "SELECT id FROM handling WHERE arende_id IS NULL AND gallrad_at IS NULL AND makulerad_at IS NULL ORDER BY id LIMIT 1")
    lopnr = rader(db_path, f"SELECT lopnr FROM handling WHERE id = {hid}")
    dnr = f"{lopnr[:4]}-0000-{lopnr[5:]}"
    assert f"Handling {dnr}" in BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").get_text(" ", strip=True)
    for q in (dnr, lopnr[5:]):
        forsta = BeautifulSoup(client.get(f"/sok?q={q}").text, "html.parser").select_one("table.traffar tbody tr td:first-child > a")
        assert forsta and forsta["href"] == f"/handlingar/{hid}" and forsta.get_text(strip=True) == dnr, q

    h = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}
    fil = ("brev.pdf", b"%PDF-1.4 samma innehall", "application/pdf")
    r1 = client.post("/api/upload", files={"file": fil}, headers=h)
    r2 = client.post("/api/upload", files={"file": fil}, headers=h)
    a, b = r1.json()["handling_id"], r2.json()["handling_id"]
    assert r2.headers["hx-redirect"] == f"/handlingar/{b}"
    sida = client.get(f"/handlingar/{b}").text
    assert f'href="/handlingar/{a}"' in sida and "Samma fil finns också" in sida
    assert "Samma fil finns också" not in client.get("/handlingar/1").text
    r3 = client.post("/api/upload", files={"file": ("x.pdf", b"%PDF-1.4 annat", "application/pdf")},
                     headers={"X-CSRF": client.cookies.get("csrf")})
    assert "hx-redirect" not in r3.headers
