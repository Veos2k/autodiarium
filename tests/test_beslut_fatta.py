"""Test for beslut.html JS fix (WP1c-E item 4)."""
import pytest
import hashlib
import sqlite3
import tempfile
import os

@pytest.fixture
def db_path(tmp_path):
    """Temporär fil-databas."""
    from diarium.db import connect
    path = str(tmp_path / "test.db")
    os.environ["DIARIUM_DB"] = path
    os.environ["DIARIUM_STORE"] = str(tmp_path / "objects")
    conn = connect(path)
    # Seeda en admin-användare
    token_hash = hashlib.sha256("testadmin".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, ?, ?)",
                 ("Test Admin", "ADMIN", token_hash))
    # Seeda en beslutsfattare
    token_hash2 = hashlib.sha256("testbeslut".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash, delegation_ref) VALUES (?, ?, ?, ?)",
                 ("Test Beslutsfattare", "BESLUTSFATTARE", token_hash2, "del-1"))
    conn.commit()
    conn.close()
    return path

@pytest.fixture
def client(db_path):
    from fastapi.testclient import TestClient
    from diarium.api import app
    return TestClient(app)

def test_beslut_fatta_via_bearer_stepup(client, db_path):
    """Beslut should work with Bearer token + X-Step-Up."""
    import sqlite3
    from diarium.db import connect
    
    # Create a begäran using service
    from diarium.service import begaran_skapa
    conn = connect(db_path)
    conn.row_factory = sqlite3.Row
    begaran_skapa(conn, text="Test begäran", kanal="MEJL")
    conn.close()
    
    # Try to fatta beslut with Bearer token + step-up
    resp = client.post(
        "/api/begaran/1/beslut",
        headers={
            "Authorization": "Bearer testbeslut",
            "X-Step-Up": "Bearer testbeslut"
        },
        json={
            "typ": "UTLAMNANDE",
            "fil_ids": [],
            "maskning_ids": [],
            "lagrum": [],
            "motivering": "Test",
            "checklista": {
                "andra_system": True,
                "lagrum_varje_ruta": True,
                "resten_lamnas_ut": True
            }
        }
    )
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
