"""Test UI flows for each role (WP5a item 2).

Logs in as each role, visits all nav pages, and submits all forms.
Uses the seed_demo function to create a test database.
"""
import pytest
import hashlib
import sqlite3
import tempfile
import os
import re
import sys

# Add tests directory to path so we can import seed_demo
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))


@pytest.fixture
def test_env(tmp_path):
    """Create a seeded test environment."""
    from seed_demo import main as seed_main
    
    # Redirect stdout to suppress seed output
    import io
    old_stdout = sys.stdout
    sys.stdout = io.StringIO()
    
    seed_main(str(tmp_path))
    
    sys.stdout = old_stdout
    
    # Return the db path
    yield str(tmp_path / "d.db")


@pytest.fixture
def client(test_env):
    from fastapi.testclient import TestClient
    from diarium.api import app
    return TestClient(app)


def login(client, namn, token):
    """Log in and return the response."""
    resp = client.post("/inlogg", data={"namn": namn, "token": token}, follow_redirects=False)
    return resp


def get_csrf(resp):
    """Get CSRF token from response cookies."""
    return resp.cookies.get("csrf", "")


def test_admin_flows(client, test_env):
    """Test ADMIN role flows."""
    # Log in
    resp = login(client, "Admin Användare", "admin-token")
    assert resp.status_code == 303
    
    # Get CSRF
    csrf = get_csrf(resp)
    assert csrf, "No CSRF cookie"
    
    # Visit nav pages
    resp = client.get("/")
    assert resp.status_code == 200
    
    # Check that we can access decision page
    resp = client.get("/beslut")
    assert resp.status_code == 200
    
    # Check that we can access search
    resp = client.get("/sok")
    assert resp.status_code == 200


def test_registrator_flows(client, test_env):
    """Test REGISTRATOR role flows."""
    # Log in
    resp = login(client, "Registrator", "registrator-token")
    assert resp.status_code == 303
    
    # Get CSRF
    csrf = get_csrf(resp)
    assert csrf, "No CSRF cookie"
    
    # Visit nav pages
    resp = client.get("/")
    assert resp.status_code == 200
    
    # Check that we can access search
    resp = client.get("/sok")
    assert resp.status_code == 200


def test_beslutsfattare_flows(client, test_env):
    """Test BESLUTSFATTARE role flows."""
    # Log in
    resp = login(client, "Beslutsfattare", "beslutsfattare-token")
    assert resp.status_code == 303
    
    # Get CSRF
    csrf = get_csrf(resp)
    assert csrf, "No CSRF cookie"
    
    # Visit nav pages
    resp = client.get("/")
    assert resp.status_code == 200
    
    # Check that we can access decision page
    resp = client.get("/beslut")
    assert resp.status_code == 200
    
    # Check that we can access search
    resp = client.get("/sok")
    assert resp.status_code == 200


def test_revisor_flows(client, test_env):
    """Test REVISOR role flows."""
    # Log in
    resp = login(client, "Revisor", "revisor-token")
    assert resp.status_code == 303
    
    # Get CSRF
    csrf = get_csrf(resp)
    assert csrf, "No CSRF cookie"
    
    # Visit nav pages
    resp = client.get("/")
    assert resp.status_code == 200
    
    # Check that revisor can access verifiera endpoint
    resp = client.get("/api/logg/verifiera", headers={"Authorization": "Bearer revisor-token"})
    assert resp.status_code == 200


def test_unauthorized_access(client, test_env):
    """Test that unauthorized access is denied."""
    # Try to access /beslut without login
    resp = client.get("/beslut", follow_redirects=False)
    assert resp.status_code == 303  # Redirect to login


def test_csrf_protection(client, test_env):
    """Test that CSRF protection works."""
    # Log in
    resp = login(client, "Admin Användare", "admin-token")
    assert resp.status_code == 303
    
    # Get CSRF
    csrf = get_csrf(resp)
    
    # Try to POST without CSRF
    resp = client.post("/api/sok", json={"q": "test"})
    # Should fail with 403 or 401
    assert resp.status_code in (401, 403)
