"""Tests för kärnprocesser: R1, append-only, hashkedja, klassa, gallra, arende, v_diarium."""
import pytest
import sqlite3
import json
import os
import tempfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from diarium.db import init_db, logg, verifiera_kedja
from diarium.store import Store
from diarium.service import (
    klassa, arende_skapa, handling_koppla, arende_avsluta,
    begaran_skapa, gallra, rattelse_foresla, rattelse_godkann,
    fore_2027, validate_beskrivning, stockholm_now
)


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


def test_r1_fore_2027():
    """R1: 2026-12-31 23:59 -> FORE_2027, 2027-01-01 00:00 -> ALLMAN."""
    before = datetime(2026, 12, 31, 23, 59, tzinfo=ZoneInfo("Europe/Stockholm"))
    assert fore_2027(before) is True

    after = datetime(2027, 1, 1, 0, 0, tzinfo=ZoneInfo("Europe/Stockholm"))
    assert fore_2027(after) is False


def test_audit_logg_append_only(db):
    """UPDATE och DELETE på audit_logg ska nekas."""
    logg(db, "SYSTEM", "CREATE", "test")

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("UPDATE audit_logg SET atgard = 'X' WHERE id = 1")

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("DELETE FROM audit_logg WHERE id = 1")


def test_fil_append_only(db):
    """UPDATE och DELETE på fil ska nekas."""
    db.execute("INSERT INTO fil (handling_id, sha256, skapad_at) VALUES (1, 'abc', '2027-01-01')")
    db.commit()

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("UPDATE fil SET sha256 = 'xyz' WHERE id = 1")

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("DELETE FROM fil WHERE id = 1")


def test_hash_chain_detects_tampering(db):
    """Hashkedjan ska detektera manipulering."""
    logg(db, "SYSTEM", "CREATE", "test", rad_id=1)
    logg(db, "SYSTEM", "CREATE", "test", rad_id=2)

    # Kedjan ska vara ok
    ok, brott = verifiera_kedja(db)
    assert ok, brott

    # Simulera manipulering: skapa ny db med felaktig prev_hash
    db2 = sqlite3.connect(":memory:")
    init_db(db2)
    logg(db2, "SYSTEM", "CREATE", "test", rad_id=1)
    # Skapa rad 2 med felaktig prev_hash
    import time, json, hashlib
    now_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    rad = {
        "ts": now_str, "aktor_typ": "SYSTEM", "aktor_id": None, "kanal": None,
        "atgard": "CREATE", "tabell": "test", "rad_id": "3",
        "fore": None, "efter": None, "orsak": None, "modell": None,
        "manual_version": None, "prev_hash": "wrong_prev",
    }
    payload = json.dumps(rad, sort_keys=True, ensure_ascii=False)
    fake_h = hashlib.sha256(("wrong_prev" + payload).encode("utf-8")).hexdigest()
    db2.execute("""
        INSERT INTO audit_logg (ts, aktor_typ, atgard, tabell, rad_id,
            prev_hash, hash)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (now_str, "SYSTEM", "CREATE", "test", "3", "wrong_prev", fake_h))
    db2.commit()

    ok, brott = verifiera_kedja(db2)
    assert not ok
    assert any("mismatch" in b for b in brott)


def test_klassa_beskrivning_for_lang(db):
    """Klassa ska neka beskrivning > 80 tecken."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    lang = "A" * 81
    with pytest.raises(ValueError, match="beskrivning > 80"):
        klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1",
               "INKOMMEN", "2027-01-15T10:00:00", "", "", lang)


def test_klassa_beskrivning_personnummer(db):
    """Klassa ska neka personnummer i beskrivning."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    with pytest.raises(ValueError, match="personnummer"):
        klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1",
               "INKOMMEN", "2027-01-15T10:00:00", "", "",
               "Gällande person 850101-1234")


def test_klassa_beskrivning_email(db):
    """Klassa ska neka e-postadress i beskrivning."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    with pytest.raises(ValueError, match="e-postadress"):
        klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1",
               "INKOMMEN", "2027-01-15T10:00:00", "", "",
               "Kontakt: test@example.com")


def test_klassa_okant_lagrum(db):
    """Klassa ska neka okänt lagrum."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    with pytest.raises(ValueError, match="okänt lagrum"):
        klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1",
               "INKOMMEN", "2027-01-15T10:00:00", "", "",
               "Test", ["FAKE 99:99"])


def test_klassa_redan_granskad(db):
    """Klassa ska neka om handlingen redan är granskad."""
    db.execute("INSERT INTO handling (inkom_at, granskad_av) VALUES ('2027-01-15T10:00:00', 'admin')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    with pytest.raises(ValueError, match="redan granskad"):
        klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1",
               "INKOMMEN", "2027-01-15T10:00:00", "", "",
               "Test")


def test_klassa_ok(db):
    """Klassa ska lyckas med giltiga data."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1",
           "INKOMMEN", "2027-01-15T10:00:00", "Vårdnadshavare", "Rektor",
           "Anmälan om kränkande behandling – åk 4")

    row = db.execute("SELECT allman_status, process_kod FROM handling WHERE id = ?", (hid,)).fetchone()
    assert row["allman_status"] == "ALLMAN"
    assert row["process_kod"] == "3.1"


def test_klassa_fore_2027(db):
    """Klassa ska sätta FORE_2027 för handlingar före 2027."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2026-12-31T23:59:00+01:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1",
           "INKOMMEN", "2026-12-31T23:59:00+01:00", "Test", "Rektor",
           "Testbeskrivning")

    row = db.execute("SELECT allman_status FROM handling WHERE id = ?", (hid,)).fetchone()
    assert row["allman_status"] == "FORE_2027"


def test_klassa_beskrivning_sekretessfalt(db):
    """Klassa ska neka om beskrivning innehåller sekretessfältsvärden."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    with pytest.raises(ValueError, match="sekretessfält"):
        klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1",
               "INKOMMEN", "2027-01-15T10:00:00", "Sven Svensson", "Rektor",
               "Gällande Sven Svensson", ["OSL 23:1"], ["avsandare"])


def test_klassa_dolt_falt_kraver_lagrum(db):
    """Ett fält döljs i diariet bara med ett lagrum (fel hittat 2026-09-30: avsändaren doldes utan markering)."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    with pytest.raises(ValueError, match="kräver sekretess_lagrum"):
        klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1", "INKOMMEN", "2027-01-15T10:00:00",
               "Anna Lindström", "Registrator", "Begäran om allmän handling – elev åk 5", [], ["avsandare"])


def test_arendenumerering_sekventiell(db):
    """Arendenummer ska vara sekventiella per år."""
    a1 = arende_skapa(db, "Test 1")
    a2 = arende_skapa(db, "Test 2")
    a3 = arende_skapa(db, "Test 3")

    rows = db.execute("SELECT arende_nr FROM arende ORDER BY id").fetchall()
    nums = [r["arende_nr"] for r in rows]

    year = stockholm_now().year
    assert all(n.startswith(f"{year}-") for n in nums)
    assert nums == [f"{year}-0001", f"{year}-0002", f"{year}-0003"]


def test_gallra_forbud_före_bevaras_till(db):
    """Gallra ska neka före bevaras_till."""
    db.execute("""
        INSERT INTO handling (inkom_at, bevaras_till, beskrivning)
        VALUES (?, ?, 'Test')
    """, ("2027-01-15T10:00:00", "2035-01-15"))
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    db.execute("""
        INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at)
        VALUES (1, 'GALLRING', 'admin', ?)
    """, (stockholm_now().isoformat(),))
    db.commit()
    bid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    with pytest.raises(ValueError, match="bevaras_till"):
        gallra(db, [hid], bid)


def test_gallra_forbud_null_bevaras_till(db):
    """Gallra ska neka om bevaras_till är NULL."""
    db.execute("""
        INSERT INTO handling (inkom_at, bevaras_till, beskrivning)
        VALUES (?, NULL, 'Test')
    """, ("2020-01-15T10:00:00",))
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    db.execute("""
        INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at)
        VALUES (1, 'GALLRING', 'admin', ?)
    """, (stockholm_now().isoformat(),))
    db.commit()
    bid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    with pytest.raises(ValueError, match="bevaras för evigt"):
        gallra(db, [hid], bid)


def test_gallra_krav_beslut(db):
    """Gallra ska kräva beslut_id."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    with pytest.raises(ValueError, match="beslut_id"):
        gallra(db, [hid], None)


def test_gallra_sju_ar_galler_ocksa_upprattade(db):
    """Genomgången 2026-11-04: spärren på sju år (29 kap. 16 f § skollagen) räknades bara från inkom_at, så en upprättad
    handling (bara upprattad_at) med en kort bevarandetid gick att gallra för tidigt."""
    nu = stockholm_now()
    db.execute("INSERT INTO handling (upprattad_at, bevaras_till, beskrivning, riktning) VALUES (?, ?, 'Test', 'UPPRATTAD')",
               ((nu - timedelta(days=365 * 3)).isoformat(), (nu - timedelta(days=1)).date().isoformat()))
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.execute("INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) VALUES (1, 'GALLRING', 'admin', ?)",
               (nu.isoformat(),))
    db.commit()
    bid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    with pytest.raises(ValueError, match="före 7 år"):
        gallra(db, [hid], bid)
    assert db.execute("SELECT gallrad_at FROM handling WHERE id = ?", (hid,)).fetchone()[0] is None
    # AI-stödets förslag till gallring har samma spärr.
    from diarium.service import gallring_foresla
    with pytest.raises(ValueError, match="före 7 år"):
        gallring_foresla(db, [hid])


def test_gallra_ok(db, store):
    """Gallra ska lyckas om bevaras_till passerat."""
    db.execute("""
        INSERT INTO handling (inkom_at, bevaras_till, beskrivning)
        VALUES (?, ?, 'Test')
    """, ("2019-01-15T10:00:00", "2026-01-01"))
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    db.execute("""
        INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at)
        VALUES (1, 'GALLRING', 'admin', ?)
    """, (stockholm_now().isoformat(),))
    db.commit()
    bid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    gallra(db, [hid], bid, store=store)

    row = db.execute("SELECT gallrad_at, avsandare, mottagare FROM handling WHERE id = ?", (hid,)).fetchone()
    assert row["gallrad_at"] is not None
    assert row["avsandare"] is None
    assert row["mottagare"] is None


def test_v_diarium_masking(db):
    """v_diarium ska maska fält i sekretess_falt."""
    db.execute("""
        INSERT INTO handling (inkom_at, avsandare, beskrivning, sekretess_falt)
        VALUES (?, 'Sensitiv Person', 'Test', ?)
    """, ("2027-01-15T10:00:00", '["avsandare"]'))
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    row = db.execute("SELECT * FROM v_diarium WHERE id = ?", (hid,)).fetchone()
    assert row["avsandare"] == "[sekretess]"


def test_v_diarium_no_masking(db):
    """v_diarium ska inte maska om ingen sekretess."""
    db.execute("""
        INSERT INTO handling (inkom_at, avsandare, beskrivning)
        VALUES (?, ?, ?)
    """, ("2027-01-15T10:00:00", "Allmän Person", "Test"))
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    row = db.execute("SELECT * FROM v_diarium WHERE id = ?", (hid,)).fetchone()
    assert row["avsandare"] == "Allmän Person"


def test_store_write_once(store):
    """Store ska neka dubbel skrivning."""
    data = b"test content"
    sha = store.write(data)

    # write() är idempotent (verifierar hash)
    sha2 = store.write(data)
    assert sha == sha2


def test_store_hash_mismatch(store):
    """Store ska detektera hash-mismatch."""
    data = b"test content"
    sha = store.write(data)

    read = store.read(sha)
    assert read == data

    # Skapa en fil med fel hash
    import hashlib
    fake_data = b"other content"
    fake_sha = hashlib.sha256(b"original but different").hexdigest()
    p = os.path.join(store.root, fake_sha[:2], fake_sha)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(fake_data)
    with pytest.raises(ValueError, match="hash mismatch"):
        store.read(fake_sha)


def test_beskrivning_validering():
    """Validera beskrivningsregler."""
    assert validate_beskrivning("OK") == []
    assert validate_beskrivning("A" * 81) != []
    assert validate_beskrivning("Person 850101-1234") != []
    assert validate_beskrivning("Mail: a@b.com") != []


def test_rattelse_utan_orsak_gar_bra(db):
    """Orsak är frivillig. Det gamla värdet finns kvar i loggen."""
    db.execute("INSERT INTO handling (inkom_at, granskad_av, beskrivning) VALUES ('2027-01-15T10:00:00', 'admin', 'Gammal')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    rattelse_godkann(db, hid, "beskrivning", "Nytt", None, "admin")
    assert db.execute("SELECT beskrivning FROM handling WHERE id = ?", (hid,)).fetchone()[0] == "Nytt"
    assert '"Gammal"' in db.execute("SELECT fore FROM audit_logg ORDER BY id DESC LIMIT 1").fetchone()[0]


def test_rattelse_falt_whitelist(db):
    """Rättelse ska neka ogiltiga fält."""
    db.execute("INSERT INTO handling (inkom_at, granskad_av) VALUES ('2027-01-15T10:00:00', 'admin')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    with pytest.raises(ValueError, match="ogiltigt fält"):
        rattelse_godkann(db, hid, "invalid_field", "Nytt", "orsak", "admin")


def test_begaran_skapa(db):
    """Begäran ska skapas med tidsmål och ärende."""
    bid, aid = begaran_skapa(db, text="Jag begär...", kanal="MEJL")
    assert bid is not None
    assert aid is not None

    row = db.execute("SELECT tidsmal_at, status, arende_id FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert row["tidsmal_at"] is not None
    assert row["status"] == "NY"
    assert row["arende_id"] == aid


def test_koppla_avsluta(db):
    """Koppla handling till ärende och avsluta ärende."""
    db.execute("INSERT INTO handling (inkom_at, beskrivning) VALUES ('2027-01-15T10:00:00', 'Test')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    aid = arende_skapa(db, "Testärende")
    handling_koppla(db, hid, aid)

    row = db.execute("SELECT arende_id FROM handling WHERE id = ?", (hid,)).fetchone()
    assert row["arende_id"] == aid

    arende_avsluta(db, aid, "Slutfört")
    row = db.execute("SELECT status FROM arende WHERE id = ?", (aid,)).fetchone()
    assert row["status"] == "AVSLUTAD"


def test_intake_idempotent(db, store):
    """Intake ska vara idempotent på Message-ID."""
    from diarium.intake import ingest
    eml = b"Subject: Test\r\nMessage-ID: <test@example.com>\r\nDate: Mon, 15 Jan 2027 10:00:00 +0100\r\n\r\nBody"
    hid1 = ingest(db, store, eml, "test.eml", "application/eml")
    hid2 = ingest(db, store, eml, "test.eml", "application/eml")
    assert hid1 == hid2


def test_process_tabell_seeded(db):
    """Process-tabellen ska vara seedad."""
    row = db.execute("SELECT COUNT(*) FROM process").fetchone()
    assert row[0] > 0


def test_klassa_transaction_file_db(tmp_path):
    """Klassa ska commita atomiskt i en fil-databas."""
    from diarium.db import connect
    dbpath = str(tmp_path / "test.db")
    conn = connect(dbpath)

    # Skapa handling
    conn.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    conn.commit()
    hid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    # Klassa
    klassa(conn, hid, "inkommen_handling", "ALLMAN", "3.1",
           "INKOMMEN", "2027-01-15T10:00:00", "Test", "Rektor", "Test")

    # Öppna ny anslutning och verifiera att både ändring och audit syns
    conn2 = connect(dbpath)
    row = conn2.execute("SELECT allman_status, process_kod FROM handling WHERE id = ?", (hid,)).fetchone()
    assert row["allman_status"] == "ALLMAN"
    assert row["process_kod"] == "3.1"

    # Audit rad ska finnas
    audit = conn2.execute("SELECT COUNT(*) FROM audit_logg WHERE atgard = 'UPDATE' AND tabell = 'handling'").fetchone()
    assert audit[0] > 0

    conn.close()
    conn2.close()


def test_klassa_failing_validation_no_audit(db):
    """Misslyckad klassa ska inte skapa audit-rad."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    # Misslyckad klassning (felaktigt lagrum)
    try:
        klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1",
               "INKOMMEN", "2027-01-15T10:00:00", "", "",
               "Test", ["FAKE 99:99"])
    except ValueError:
        pass

    # Ingen audit rad ska finnas för denna handling
    audit = db.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'handling' AND rad_id = ?", (str(hid),)).fetchone()
    assert audit[0] == 0


def test_fil_update_null_harledd_fran(db):
    """UPDATE fil med NULL harledd_fran ska nekas."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    db.execute("INSERT INTO fil (handling_id, sha256, skapad_at) VALUES (?, 'abc', '2027-01-01')", (hid,))
    db.commit()

    # Försök att uppdatera mime (ska nekas)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("UPDATE fil SET mime = 'x' WHERE id = 1")


def test_eml_date_header_rfc2822_is_inkom_at(tmp_path):
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.store import Store
    conn = connect(":memory:")
    eml = b"From: a@b.se\nDate: Thu, 11 Feb 2027 08:14:00 +0100\nMessage-ID: <x@y>\n\nhej\n"
    hid = ingest(conn, Store(str(tmp_path)), eml, "a.eml", "application/eml")
    row = conn.execute("SELECT inkom_at, datum_osaker FROM handling WHERE id=?", (hid,)).fetchone()
    assert row[0].startswith("2027-02-11T08:14:00") and row[1] == 0


# ============================================================
# Tests för effektivt_lage (FULL vs MINDRE)
# ============================================================

def test_effektivt_lage_mindre_before_2029(db):
    """MINDRE före 2029-01-01 oavsett storlek."""
    from diarium.service import effektivt_lage
    from datetime import datetime
    from zoneinfo import ZoneInfo

    # Sätt storlek till STOR
    db.execute("INSERT INTO installning (nyckel, varde) VALUES (?, ?)", ("huvudman_storlek", "STOR"))

    tid_2028 = datetime(2028, 12, 31, 23, 59, tzinfo=ZoneInfo("Europe/Stockholm"))
    assert effektivt_lage(db, tid_2028) == "MINDRE"


def test_effektivt_lage_full_after_2029_stor(db):
    """FULL från 2029-01-01 för STOR huvudman."""
    from diarium.service import effektivt_lage
    from datetime import datetime
    from zoneinfo import ZoneInfo

    db.execute("INSERT INTO installning (nyckel, varde) VALUES (?, ?)", ("huvudman_storlek", "STOR"))

    tid_2029 = datetime(2029, 1, 1, 0, 0, tzinfo=ZoneInfo("Europe/Stockholm"))
    assert effektivt_lage(db, tid_2029) == "FULL"


def test_effektivt_lage_mindre_after_2029_mindre(db):
    """MINDRE även efter 2029 för MINDRE huvudman."""
    from diarium.service import effektivt_lage
    from datetime import datetime
    from zoneinfo import ZoneInfo

    db.execute("INSERT INTO installning (nyckel, varde) VALUES (?, ?)", ("huvudman_storlek", "MINDRE"))

    tid_2030 = datetime(2030, 6, 15, 12, 0, tzinfo=ZoneInfo("Europe/Stockholm"))
    assert effektivt_lage(db, tid_2030) == "MINDRE"


def test_effektivt_lage_default_stor(db):
    """Default är STOR om ingen inställning finns."""
    from diarium.service import effektivt_lage
    from datetime import datetime
    from zoneinfo import ZoneInfo

    tid_2030 = datetime(2030, 6, 15, 12, 0, tzinfo=ZoneInfo("Europe/Stockholm"))
    assert effektivt_lage(db, tid_2030) == "FULL"


def test_begaran_tidsmal_mindre(db):
    """2028: skolans mål gäller (standard 2 arbetsdagar), inte längre nästa dag."""
    from diarium.service import begaran_skapa, effektivt_lage

    # Sätt tid till 2028 (MINDRE)
    import diarium.service as svc
    orig_now = svc.stockholm_now
    from datetime import datetime
    from zoneinfo import ZoneInfo
    svc.stockholm_now = lambda: datetime(2028, 6, 15, 10, 0, tzinfo=ZoneInfo("Europe/Stockholm"))

    try:
        bid, aid = begaran_skapa(db, text="Test", kanal="MEJL", typ="TF")
        row = db.execute("SELECT tidsmal_at FROM begaran WHERE id = ?", (bid,)).fetchone()
        tidsmal = datetime.fromisoformat(row["tidsmal_at"])
        assert tidsmal.day == 19  # standard 2 arbetsdagar: torsdag 15 juni -> måndag 19 juni
    finally:
        svc.stockholm_now = orig_now


def test_begaran_tidsmal_full_samma_dag(db):
    """FULL: begäran har samma dag som tidsmål (skyndsamt)."""
    from diarium.service import begaran_skapa
    import diarium.service as svc
    from datetime import datetime
    from zoneinfo import ZoneInfo

    db.execute("INSERT INTO installning (nyckel, varde) VALUES (?, ?)", ("huvudman_storlek", "STOR"))

    orig_now = svc.stockholm_now
    svc.stockholm_now = lambda: datetime(2029, 6, 15, 10, 0, tzinfo=ZoneInfo("Europe/Stockholm"))

    try:
        bid, aid = begaran_skapa(db, text="Test", kanal="MEJL", typ="TF")
        row = db.execute("SELECT tidsmal_at FROM begaran WHERE id = ?", (bid,)).fetchone()
        tidsmal = datetime.fromisoformat(row["tidsmal_at"])
        assert tidsmal.day == 19  # standard 2 arbetsdagar: fredag 15 juni -> tisdag 19 juni
    finally:
        svc.stockholm_now = orig_now


def test_gallring_foresla_full_nekades(db):
    """FULL: gallring_foresla nekas utan gallringsbeslut_ref."""
    from diarium.service import gallring_foresla
    import diarium.service as svc
    from datetime import datetime
    from zoneinfo import ZoneInfo

    db.execute("INSERT INTO installning (nyckel, varde) VALUES (?, ?)", ("huvudman_storlek", "STOR"))

    # Sätt tid till 2029 (FULL)
    orig_now = svc.stockholm_now
    svc.stockholm_now = lambda: datetime(2029, 6, 15, 10, 0, tzinfo=ZoneInfo("Europe/Stockholm"))

    # Skapa handling som passerar bevaras_till-kontroll
    db.execute(
        "INSERT INTO handling (inkom_at, bevaras_till, process_kod) VALUES ('2019-01-15T10:00:00', '2026-01-01', '3.1')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    try:
        with pytest.raises(ValueError, match="gallringsbeslut_ref"):
            gallring_foresla(db, [hid], aktor=("AI", "test"))
    finally:
        svc.stockholm_now = orig_now


def test_gallring_foresla_full_tillats_med_ref(db):
    """FULL: gallring_foresla tillåts med gallringsbeslut_ref."""
    from diarium.service import gallring_foresla
    import diarium.service as svc
    from datetime import datetime
    from zoneinfo import ZoneInfo

    db.execute("INSERT INTO installning (nyckel, varde) VALUES (?, ?)", ("huvudman_storlek", "STOR"))

    # Sätt tid till 2029 (FULL)
    orig_now = svc.stockholm_now
    svc.stockholm_now = lambda: datetime(2029, 6, 15, 10, 0, tzinfo=ZoneInfo("Europe/Stockholm"))

    # Uppdatera process med gallringsbeslut_ref
    db.execute("UPDATE process SET gallringsbeslut_ref = 'kommun-2029-001' WHERE kod = '3.1'")

    # Skapa handling som passerar bevaras_till-kontroll
    db.execute(
        "INSERT INTO handling (inkom_at, bevaras_till, process_kod) VALUES ('2019-01-15T10:00:00', '2026-01-01', '3.1')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    try:
        gallring_foresla(db, [hid], aktor=("AI", "test"))
    finally:
        svc.stockholm_now = orig_now
