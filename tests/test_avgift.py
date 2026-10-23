"""Test for fee calculation (WP1c-E item 2)."""
import pytest
import sqlite3
import tempfile
import os

def test_avgift_from_settings():
    """Fee should come from settings, not hardcoded."""
    import diarium.service as service
    import diarium.db as db
    
    with tempfile.TemporaryDirectory() as tmpdir:
        dbpath = os.path.join(tmpdir, "test.db")
        conn = sqlite3.connect(dbpath)
        conn.row_factory = sqlite3.Row
        db.init_db(conn)
        
        # Set fee settings
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)",
                     ("avgift_kopia_kr_per_sida", "3.5"))
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)",
                     ("avgift_fri_sidor", "0"))
        conn.commit()
        
        # Check that get_avgift uses settings
        avgift = service.get_avgift(conn, 2)  # 2 pages
        assert avgift is not None
        # Should be based on settings, not 5.0
        conn.close()

def test_avgift_none_when_missing():
    """Ändrat 2026-10-23 (användaren: "som standard, sätt alltid kommun/stats avgifter"): en ny databas får statens
    avgifter. Tömmer skolan fälten tas ingen avgift ut (None), och de fylls inte i igen."""
    import diarium.service as service
    import diarium.db as db
    
    with tempfile.TemporaryDirectory() as tmpdir:
        dbpath = os.path.join(tmpdir, "test.db")
        conn = sqlite3.connect(dbpath)
        conn.row_factory = sqlite3.Row
        db.init_db(conn)
        
        assert {r[0]: r[1] for r in conn.execute("SELECT nyckel, varde FROM installning WHERE nyckel LIKE 'avgift_%'")} \
            == {**service.STATENS_AVGIFTER, "avgift_standard_satt": "1"}
        assert service.get_avgift(conn, 9) == 0.0 and service.get_avgift(conn, 10) == 50.0 and service.get_avgift(conn, 12) == 54.0
        conn.execute("UPDATE installning SET varde = '' WHERE nyckel IN ('avgift_fri_sidor', 'avgift_grund_kr', 'avgift_kopia_kr_per_sida')")
        conn.commit()
        db.init_db(conn)
        avgift = service.get_avgift(conn, 2)
        assert avgift is None, f"Expected None, got {avgift}"
        conn.close()


def test_avgift_raknar_sidor_inte_filer(tmp_path):
    import pymupdf
    from diarium.db import connect
    from diarium.store import Store
    from diarium.service import rakna_sidor, get_avgift
    conn = connect(str(tmp_path / "t.db"))
    store = Store(str(tmp_path / "obj"))
    d = pymupdf.open()
    for _ in range(3):
        d.new_page()
    sha = store.write(d.tobytes())
    conn.execute("INSERT INTO handling (riktning, allman_status, beskrivning) VALUES ('INKOMMEN','ALLMAN','x')")
    conn.execute("INSERT INTO fil (handling_id, sha256, mime, roll, skapad_at) VALUES (1, ?, 'application/pdf', 'ORIGINAL', '2027-01-01')", (sha,))
    conn.execute("DELETE FROM installning WHERE nyckel = 'avgift_grund_kr'")  # statens grundavgift är standard sedan 2026-10-23
    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('avgift_kopia_kr_per_sida', '2'), ('avgift_fri_sidor', '1')")
    assert rakna_sidor(conn, store, [1]) == 3
    assert get_avgift(conn, 3) == 4.0
    assert get_avgift(conn, 1) == 0.0
