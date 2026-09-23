"""Test for GDPR tidsmål calculation (WP1c-E item 3)."""
import pytest
import sqlite3
import tempfile
import os
from datetime import datetime

def test_gdpr_tidsmal_jan_31():
    """GDPR tidsmål should work for Jan 31 (next month has 28/29 days)."""
    import diarium.service as service
    import diarium.db as db
    
    with tempfile.TemporaryDirectory() as tmpdir:
        dbpath = os.path.join(tmpdir, "test.db")
        conn = sqlite3.connect(dbpath)
        conn.row_factory = sqlite3.Row
        db.init_db(conn)
        
        # Create begäran on Jan 31
        now = datetime(2027, 1, 31, 10, 0, 0)
        try:
            service.begaran_skapa(conn, text="Test GDPR begäran", kanal="epost", typ="GDPR", now=now)
        except Exception as e:
            assert False, f"Crashed on Jan 31: {e}"
        
        # Check tidsmål
        row = conn.execute("SELECT tidsmal_at FROM begaran WHERE arende_id = 1").fetchone()
        assert row is not None
        assert row["tidsmal_at"] is not None
        # Should be Feb 28, 2027
        assert "2027-02-28" in row["tidsmal_at"], f"Expected Feb 28, got {row['tidsmal_at']}"
        conn.close()

def test_gdpr_tidsmal_dec_31():
    """GDPR tidsmål should work for Dec 31 (next year)."""
    import diarium.service as service
    import diarium.db as db
    
    with tempfile.TemporaryDirectory() as tmpdir:
        dbpath = os.path.join(tmpdir, "test.db")
        conn = sqlite3.connect(dbpath)
        conn.row_factory = sqlite3.Row
        db.init_db(conn)
        
        # Create begäran on Dec 31
        now = datetime(2027, 12, 31, 10, 0, 0)
        try:
            service.begaran_skapa(conn, text="Test GDPR begäran", kanal="epost", typ="GDPR", now=now)
        except Exception as e:
            assert False, f"Crashed on Dec 31: {e}"
        
        # Check tidsmål
        row = conn.execute("SELECT tidsmal_at FROM begaran WHERE arende_id = 1").fetchone()
        assert row is not None
        assert row["tidsmal_at"] is not None
        # Should be Jan 31, 2028
        assert "2028-01-31" in row["tidsmal_at"], f"Expected Jan 31, got {row['tidsmal_at']}"
        conn.close()
