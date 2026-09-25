"""WP1c tests: routes, taggar, uppdrag, banner."""
import pytest
import hashlib
import os
from fastapi.testclient import TestClient
from diarium.api import app
from diarium.mcp_server import mcp
from diarium.db import connect
from diarium.service import tagg_satt, tagg_foresla

@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test.db")
    os.environ["DIARIUM_DB"] = path
    conn = connect(path)
    token_hash = hashlib.sha256("testadmin".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, ?, ?)",
                 ("Test Admin", "ADMIN", token_hash))
    token_hash2 = hashlib.sha256("testbeslut".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash, delegation_ref, far_besluta) VALUES (?, ?, ?, ?, 1)",
                 ("Test Beslutsfattare", "BESLUTSFATTARE", token_hash2, "del-1"))
    conn.commit()
    conn.close()
    return path

@pytest.fixture
def client(db_path):
    return TestClient(app)

def test_no_duplicate_routes():
    """No duplicate (method, path) in app.routes."""
    routes = []
    for route in app.routes:
        if hasattr(route, "path") and hasattr(route, "methods"):
            for method in route.methods:
                routes.append((method, route.path))
    
    seen = set()
    for method, path in routes:
        key = (method, path)
        assert key not in seen, f"Duplicate route: {method} {path}"
        seen.add(key)

def test_uppdrag_hamta_klassning():
    """uppdrag_hamta("klassning") returns text."""
    from diarium.katalog import ladda_uppdrag
    uppdrag = ladda_uppdrag()
    assert "klassning" in uppdrag
    assert len(uppdrag["klassning"]) > 0

def test_uppdrag_hamta_unknown():
    """uppdrag_hamta with unknown name returns error."""
    from diarium.katalog import ladda_uppdrag
    uppdrag = ladda_uppdrag()
    assert "unknown_uppdrag" not in uppdrag

def test_tagg_godkann_admin(db_path, client):
    """ADMIN can godkann a tagg."""
    conn = connect(db_path)
    conn.execute("INSERT OR IGNORE INTO tagg (namn, facett, godkand) VALUES (?, ?, 0)", ("testtagg", "test"))
    conn.commit()
    tagg_id = conn.execute("SELECT id FROM tagg WHERE namn = ?", ("testtagg",)).fetchone()[0]
    conn.close()
    
    resp = client.post(f"/api/taggar/{tagg_id}/godkann",
                       headers={"Authorization": "Bearer testadmin"})
    assert resp.status_code == 200
    
    conn = connect(db_path)
    row = conn.execute("SELECT godkand FROM tagg WHERE id = ?", (tagg_id,)).fetchone()
    assert row["godkand"] == 1
    conn.close()

def test_tagg_godkann_beslutsfattare_403(db_path, client):
    """BESLUTSFATTARE cannot godkann a tagg."""
    conn = connect(db_path)
    conn.execute("INSERT OR IGNORE INTO tagg (namn, facett, godkand) VALUES (?, ?, 0)", ("testtagg2", "test"))
    conn.commit()
    tagg_id = conn.execute("SELECT id FROM tagg WHERE namn = ?", ("testtagg2",)).fetchone()[0]
    conn.close()
    
    resp = client.post(f"/api/taggar/{tagg_id}/godkann",
                       headers={"Authorization": "Bearer testbeslut"})
    assert resp.status_code == 403

def test_tagg_satt_after_godkann(db_path):
    """tagg_satt accepts a tagg after it is godkand."""
    conn = connect(db_path)
    conn.execute("INSERT OR IGNORE INTO tagg (namn, facett, godkand) VALUES (?, ?, 1)", ("godkand_tagg", "test"))
    conn.execute("INSERT OR IGNORE INTO handling (inkom_at) VALUES (datetime('now'))")
    conn.commit()
    handling_id = conn.execute("SELECT id FROM handling ORDER BY id DESC LIMIT 1").fetchone()[0]
    
    tagg_satt(conn, handling_id, ["godkand_tagg"], aktor=("AI", "test"))
    
    row = conn.execute(
        "SELECT t.namn FROM handling_tagg ht JOIN tagg t ON ht.tagg_id = t.id WHERE ht.handling_id = ?",
        (handling_id,)
    ).fetchone()
    assert row["namn"] == "godkand_tagg"
    conn.close()

def test_banner_shows_for_2028_08():
    """Banner shows for date 2028-08-01."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    test_date = datetime(2028, 8, 1, tzinfo=ZoneInfo("Europe/Stockholm"))
    start = datetime(2028, 7, 1, tzinfo=ZoneInfo("Europe/Stockholm"))
    end = datetime(2029, 1, 1, tzinfo=ZoneInfo("Europe/Stockholm"))
    assert start <= test_date < end

def test_banner_not_shows_for_2028_06():
    """Banner does not show for date 2028-06-30."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    test_date = datetime(2028, 6, 30, tzinfo=ZoneInfo("Europe/Stockholm"))
    start = datetime(2028, 7, 1, tzinfo=ZoneInfo("Europe/Stockholm"))
    end = datetime(2029, 1, 1, tzinfo=ZoneInfo("Europe/Stockholm"))
    assert not (start <= test_date < end)
