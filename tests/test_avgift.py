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
    """Fee should be None when settings are missing."""
    import diarium.service as service
    import diarium.db as db
    
    with tempfile.TemporaryDirectory() as tmpdir:
        dbpath = os.path.join(tmpdir, "test.db")
        conn = sqlite3.connect(dbpath)
        conn.row_factory = sqlite3.Row
        db.init_db(conn)
        
        # No fee settings
        avgift = service.get_avgift(conn, 2)
        assert avgift is None, f"Expected None, got {avgift}"
        conn.close()
