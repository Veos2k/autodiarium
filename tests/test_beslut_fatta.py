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
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash, delegation_ref, far_besluta) VALUES (?, ?, ?, ?, 1)",
                 ("Test Beslutsfattare", "BESLUTSFATTARE", token_hash2, "del-1"))
    conn.commit()
    conn.close()
    return path

@pytest.fixture
def client(db_path):
    from fastapi.testclient import TestClient
    from diarium.api import app
    return TestClient(app)

BODY = {"typ": "UTLAMNANDE", "fil_ids": [], "maskning_ids": [], "lagrum": [], "motivering": "Test",
        "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}}


def _begaran(db_path):
    from diarium.db import connect
    from diarium.service import begaran_skapa
    conn = connect(db_path)
    begaran_skapa(conn, text="Test begäran", kanal="MEJL")
    conn.commit()
    conn.close()


def _logga_in(client):
    r = client.post("/inlogg", data={"namn": "Test Beslutsfattare", "token": "testbeslut"}, follow_redirects=False)
    assert r.status_code == 303
    return client.cookies.get("csrf")


def test_beslut_som_sidans_js(client, db_path):
    """Exakt det beslut.html gör: cookie (HttpOnly) + X-CSRF + X-Step-Up, ingen Authorization."""
    _begaran(db_path)
    csrf = _logga_in(client)
    r = client.post("/api/begaran/1/beslut", json=BODY,
                    headers={"X-CSRF": csrf, "X-Step-Up": "Bearer testbeslut"})
    assert r.status_code == 200, r.text


def test_beslut_utan_csrf_nekas(client, db_path):
    _begaran(db_path)
    _logga_in(client)
    r = client.post("/api/begaran/1/beslut", json=BODY, headers={"X-Step-Up": "Bearer testbeslut"})
    assert r.status_code == 403


def test_step_up_maste_vara_egen_kod(client, db_path):
    """Ett program (API, AI-stöd) bekräftar beslutet med sin egen kod. En människa i webben har
    ingen kod mer – hon bekräftar med rutan (användaren 2026-10-12)."""
    _begaran(db_path)
    csrf = _logga_in(client)
    for fel in ("Bearer fel", "Bearer testadmin", ""):
        r = client.post("/api/begaran/1/beslut", json=BODY,
                        headers={"X-CSRF": csrf, "X-Step-Up": fel, "Authorization": "Bearer testbeslut"})
        assert r.status_code == 403, (fel, r.status_code)
    # En människa i webben: samma beslut utan kod går igenom.
    r = client.post("/api/begaran/1/beslut", json=BODY, headers={"X-CSRF": csrf})
    assert r.status_code == 200, r.text


def test_beslut_html_laser_inte_token_cookie():
    from pathlib import Path
    import diarium
    html = (Path(diarium.__file__).parent / "templates" / "beslut.html").read_text(encoding="utf-8")
    assert "token=" not in html and "Authorization" not in html
    assert "data-bekrafta" in html, "beslutet ska bekräftas med en ruta (användaren 2026-10-12)"


def test_formular_med_csrf_falt_nar_appen(client, db_path):
    """CSRF-fält i formulärkroppen: kroppen ska fortfarande nå routen."""
    _logga_in(client)
    csrf = client.cookies.get("csrf")
    r = client.post("/inlogg", data={"namn": "Test Beslutsfattare", "token": "testbeslut", "csrf": csrf},
                    follow_redirects=False)
    assert r.status_code == 303, r.status_code


def test_htmx_skickar_csrf():
    from pathlib import Path
    import diarium
    base = (Path(diarium.__file__).parent / "static" / "app.js").read_text(encoding="utf-8")
    assert "htmx:configRequest" in base and "X-CSRF" in base
