"""Tests för API: roller, auth, redaktion, beslut, logg."""
import pytest
import sqlite3
import json
import hashlib
import os
import tempfile
from fastapi.testclient import TestClient

from diarium.db import init_db, logg
from diarium.api import app
from diarium.store import Store


@pytest.fixture
def db_path(tmp_path):
    """Temporär fil-databas."""
    path = str(tmp_path / "test.db")
    os.environ["DIARIUM_DB"] = path
    # Skapa och initiera db
    from diarium.db import connect
    conn = connect(path)
    # Seeda en admin-användare
    token_hash = hashlib.sha256("testadmin".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, ?, ?)",
                 ("Test Admin", "ADMIN", token_hash))
    # Seeda en beslutsfattare
    token_hash2 = hashlib.sha256("testbeslut".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash, delegation_ref) VALUES (?, ?, ?, ?)",
                 ("Test Beslutsfattare", "BESLUTSFATTARE", token_hash2, "del-1"))
    # Seeda en revisor
    token_hash3 = hashlib.sha256("testrevisor".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, ?, ?)",
                 ("Test Revisor", "REVISOR", token_hash3))
    # Seeda MCP token
    mcp_hash = hashlib.sha256("mcpsecret".encode()).hexdigest()
    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)",
                 ("mcp_token", mcp_hash))
    conn.commit()
    conn.close()
    return path


@pytest.fixture
def client(db_path):
    return TestClient(app)


def admin_headers():
    return {"Authorization": "Bearer testadmin"}


def besluts_headers():
    return {"Authorization": "Bearer testbeslut"}


def revisor_headers():
    return {"Authorization": "Bearer testrevisor"}


def test_mcp_token_401_on_api(client):
    """MCP token ska ge 401 på /api."""
    # MCP token är lagrat som sha256 i installning, inte i anvandare
    # Så det ska ge 401
    resp = client.get("/api/idag", headers={"Authorization": "Bearer mcpsecret"})
    assert resp.status_code == 401


def test_no_token_401(client):
    """Ingen token ska ge 401."""
    resp = client.get("/api/idag")
    assert resp.status_code == 401


def test_idag_admin(client):
    """ADMIN ska kunna hämta /api/idag."""
    resp = client.get("/api/idag", headers=admin_headers())
    assert resp.status_code == 200
    data = resp.json()
    assert "ogranskade" in data
    assert "begaraner" in data


def test_idag_revisor_403(client):
    """REVISOR ska inte kunna /api/idag."""
    resp = client.get("/api/idag", headers=revisor_headers())
    assert resp.status_code == 403


def test_granska_admin(client):
    """ADMIN ska kunna granska."""
    resp = client.post("/api/granska", headers=admin_headers(),
                       json={"handling_ids": []})
    assert resp.status_code == 200


def test_rattelse_godkann_krav_orsak(client):
    """Rättelse godkännande ska kräva orsak."""
    resp = client.post("/api/rattelser/1/godkann", headers=admin_headers(), json={})
    assert resp.status_code == 400


def test_begaran_beslut_admin_kan_inte_delvis(client):
    """ADMIN ska inte kunna DELVIS_AVSLAG."""
    # Skapa en begäran först
    resp = client.post("/api/begaran", headers=admin_headers(),
                       json={"text": "Test", "kanal": "TELEFON"})
    assert resp.status_code == 200
    beg = resp.json()

    resp = client.post(f"/api/begaran/{beg['id']}/beslut", headers=admin_headers(),
                       json={"typ": "DELVIS_AVSLAG", "fil_ids": [], "maskning_ids": [],
                              "lagrum": ["OSL 23:2"], "motivering": "Test"})
    assert resp.status_code == 403


def test_begaran_beslut_utlamnande_avgift_0(client):
    """Utlämnande på stället ska ge avgift 0."""
    resp = client.post("/api/begaran", headers=admin_headers(),
                       json={"text": "Test", "kanal": "TELEFON"})
    beg = resp.json()

    resp = client.post(f"/api/begaran/{beg['id']}/beslut", headers=admin_headers(),
                       json={"typ": "UTLAMNANDE", "fil_ids": [], "maskning_ids": [],
                              "lagrum": [], "motivering": "Allt offentligt",
                              "onskad_form": "PA_STALLET"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["avgift_kr"] == 0.0


def test_logg_export_revisor(client):
    """Logg export ska bara gå för REVISOR."""
    resp = client.get("/api/logg/export", headers=revisor_headers())
    assert resp.status_code == 200
    assert "audit_logg" in resp.headers.get("Content-Disposition", "")


def test_logg_export_admin_403(client):
    """ADMIN ska inte kunna exportera logg."""
    resp = client.get("/api/logg/export", headers=admin_headers())
    assert resp.status_code == 403


def test_anvandare_beslutskrav(client):
    """BESLUTSFATTARE ska kräva delegation_ref."""
    resp = client.post("/api/anvandare", headers=admin_headers(),
                       json={"namn": "New User", "roll": "BESLUTSFATTARE",
                              "token": "newtoken"})
    assert resp.status_code == 400

    resp = client.post("/api/anvandare", headers=admin_headers(),
                       json={"namn": "New User", "roll": "BESLUTSFATTARE",
                              "token": "newtoken", "delegation_ref": "del-2"})
    assert resp.status_code == 200


def test_redaction_verify():
    """Redaktion ska ta bort text."""
    import pymupdf
    from diarium.redact import apply_redactions, verify_redacted

    # Skapa en enkel PDF med text
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((100, 100), "Hemlig information här", fontsize=12)
    pdf_bytes = doc.tobytes()
    doc.close()

    # Maskera texten
    rutor = [{"sida": 0, "x0": 0, "y0": 0, "x1": 600, "y1": 800, "lagrum": "OSL 23:2"}]
    redacted = apply_redactions(pdf_bytes, rutor)

    # Verifiera att texten är borta
    assert verify_redacted(pdf_bytes, redacted, rutor)

    # Öppna och verifiera att det ingen text kvar
    redoc = pymupdf.open(stream=redacted)
    text = redoc[0].get_text()
    assert text.strip() == ""
    redoc.close()


def test_redaction_metadata_empty():
    """Rastrerad PDF ska ha tom metadata."""
    import pymupdf
    from diarium.redact import apply_redactions

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((100, 100), "Text att maskera", fontsize=12)
    pdf_bytes = doc.tobytes()
    doc.close()

    rutor = [{"sida": 0, "x0": 0, "y0": 0, "x1": 600, "y1": 800, "lagrum": "OSL 23:2"}]
    redacted = apply_redactions(pdf_bytes, rutor)

    redoc = pymupdf.open(stream=redacted)
    meta = redoc.metadata
    assert meta.get("title", "") == ""
    redoc.close()
