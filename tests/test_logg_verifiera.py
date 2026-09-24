"""Test for hash chain verification (WP1c-E item 5)."""
import pytest
import hashlib
import sqlite3
import tempfile
import os

@pytest.fixture
def db_path(tmp_path):
    from diarium.db import connect, init_db
    path = str(tmp_path / "test.db")
    os.environ["DIARIUM_DB"] = path
    os.environ["DIARIUM_STORE"] = str(tmp_path / "objects")
    conn = connect(path)
    init_db(conn)
    # Seed admin user
    token_hash = hashlib.sha256("testadmin".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, ?, ?)",
                 ("Test Admin", "ADMIN", token_hash))
    # Seed revisor
    token_hash2 = hashlib.sha256("testrevisor".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, ?, ?)",
                 ("Test Revisor", "REVISOR", token_hash2))
    conn.commit()
    conn.close()
    return path

@pytest.fixture
def client(db_path):
    from fastapi.testclient import TestClient
    from diarium.api import app
    return TestClient(app)

def test_logg_verifiera_ok(client, db_path):
    """Verification should pass for unbroken chain."""
    import sqlite3
    from diarium.db import connect, logg
    
    # Add some log entries
    conn = connect(db_path)
    logg(conn, "SYSTEM", "CREATE", "test", 1, efter='{"test": true}')
    logg(conn, "SYSTEM", "UPDATE", "test", 1, efter='{"test": false}')
    conn.commit()
    conn.close()
    
    # Login as revisor
    resp = client.post("/inlogg", data={"namn": "Test Revisor", "token": "testrevisor"}, follow_redirects=False)
    assert resp.status_code == 303
    
    # Call the verification endpoint
    resp = client.get("/api/logg/verifiera", headers={"Authorization": "Bearer testrevisor"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["antal_rader"] == 3  # två rader + inloggningen
    assert data["brott"] == []

def test_logg_verifiera_requires_revisor(client, db_path):
    """Verification should require REVISOR role."""
    # Login as admin
    resp = client.post("/inlogg", data={"namn": "Test Admin", "token": "testadmin"}, follow_redirects=False)
    assert resp.status_code == 303
    
    # Try to call the verification endpoint
    resp = client.get("/api/logg/verifiera", headers={"Authorization": "Bearer testadmin"})
    assert resp.status_code == 403


def test_cli_verifiera(db_path, monkeypatch, capsys):
    from diarium.db import connect, logg
    from diarium.verifiera import main
    conn = connect(db_path)
    logg(conn, "SYSTEM", "CREATE", "test", 1, efter="{}")
    conn.commit()
    conn.close()
    monkeypatch.setenv("DIARIUM_DB", db_path)
    assert main() == 0
    assert '"ok": true' in capsys.readouterr().out
    monkeypatch.setenv("DIARIUM_DB", db_path + ".saknas")
    assert main() == 2
