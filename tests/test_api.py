"""Tests för API: roller, auth, redaktion, beslut, logg."""
import pytest
import sqlite3
import json
import hashlib
import os
import tempfile
import io
import zipfile
from fastapi.testclient import TestClient

from diarium.db import init_db, logg, connect
from diarium.api import app
from diarium.store import Store


@pytest.fixture
def db_path(tmp_path):
    """Temporär fil-databas."""
    path = str(tmp_path / "test.db")
    os.environ["DIARIUM_DB"] = path
    os.environ["DIARIUM_STORE"] = str(tmp_path / "objects")
    # Skapa och initiera db
    conn = connect(path)
    # Seeda en admin-användare
    token_hash = hashlib.sha256("testadmin".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, ?, ?)",
                 ("Test Admin", "ADMIN", token_hash))
    # Seeda en systemadmin (användare och roller, 2026-10-03)
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, ?, ?)",
                 ("Test Sysadmin", "SYSADMIN", hashlib.sha256("testsysadmin".encode()).hexdigest()))
    # Seeda en beslutsfattare
    token_hash2 = hashlib.sha256("testbeslut".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash, delegation_ref, far_besluta) VALUES (?, ?, ?, ?, 1)",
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


def besluts_stepup_headers():
    return {"Authorization": "Bearer testbeslut", "X-Step-Up": "Bearer testbeslut"}


def revisor_headers():
    return {"Authorization": "Bearer testrevisor"}


def test_mcp_token_401_on_api(client):
    """MCP token ska ge 401 på /api."""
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
    assert resp.status_code == 400  # tomt val granskar ingenting


def test_rattelse_godkann_okant_forslag(client):
    """Ett förslag som inte finns ger 404, inte 500."""
    resp = client.post("/api/rattelser/999/godkann", headers=admin_headers(), json={})
    assert resp.status_code == 404


def test_begaran_beslut_admin_kan_inte_delvis(client):
    """ADMIN ska inte kunna DELVIS_AVSLAG."""
    resp = client.post("/api/begaran", headers=admin_headers(),
                       json={"text": "Test", "kanal": "TELEFON"})
    assert resp.status_code == 200
    beg = resp.json()

    resp = client.post(f"/api/begaran/{beg['id']}/beslut", headers=admin_headers(),
                       json={"typ": "DELVIS_AVSLAG", "fil_ids": [], "maskning_ids": [],
                              "lagrum": ["OSL 23:2"], "motivering": "Test",
                              "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}})
    assert resp.status_code == 403


def test_begaran_beslut_utlamnande_avgift_0(client):
    """Utlämnande på stället ska ge avgift 0."""
    resp = client.post("/api/begaran", headers=admin_headers(),
                       json={"text": "Test", "kanal": "TELEFON"})
    beg = resp.json()

    resp = client.post(f"/api/begaran/{beg['id']}/beslut", headers=admin_headers(),
                       json={"typ": "UTLAMNANDE", "fil_ids": [], "maskning_ids": [],
                              "lagrum": [], "motivering": "Allt offentligt",
                              "onskad_form": "PA_STALLET",
                              "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}})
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
    """En ny beslutsfattare skapas utan beslutsrätt. Rätten kommer bara från ett registrerat delegationsbeslut."""
    assert client.post("/api/anvandare", headers=admin_headers(),
                       json={"namn": "New User", "roll": "BESLUTSFATTARE", "token": "newtoken"}).status_code == 403
    resp = client.post("/api/anvandare", headers={"Authorization": "Bearer testsysadmin"},
                       json={"namn": "New User", "roll": "BESLUTSFATTARE", "token": "newtoken"})
    assert resp.status_code == 200
    conn = connect(os.environ["DIARIUM_DB"])
    assert conn.execute("SELECT far_besluta FROM anvandare WHERE namn = 'New User'").fetchone()[0] == 0
    conn.close()


def test_admin_kan_inte_utlamna_sekretess(client):
    """ADMIN ska inte kunna lämna ut sekretessmarkerade handlingar."""
    import pymupdf
    from diarium.intake import ingest
    from diarium.store import get_store
    from diarium.service import klassa

    store = get_store()
    conn = connect(os.environ["DIARIUM_DB"])

    # Skapa en PDF
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((100, 100), "Elsa Andersson 3B", fontsize=12)
    pdf_bytes = doc.tobytes()
    doc.close()

    # Ingest
    hid = ingest(conn, store, pdf_bytes, "test.pdf", "application/pdf")

    # Klassa med sekretess
    klassa(conn, hid, "inkommen_handling", "ALLMAN", "3.1",
           "INKOMMEN", "2027-01-15T10:00:00", "Sensitiv", "Rektor",
           "Beskrivning här", ["OSL 23:2"], ["avsandare"])

    # Skapa begäran
    resp = client.post("/api/begaran", headers=admin_headers(),
                       json={"text": "Test", "kanal": "TELEFON"})
    beg = resp.json()

    # Hämta fil id
    f = conn.execute("SELECT id FROM fil WHERE handling_id = ?", (hid,)).fetchone()
    fid = f["id"]

    # Försök att lämna ut
    resp = client.post(f"/api/begaran/{beg['id']}/beslut", headers=admin_headers(),
                       json={"typ": "UTLAMNANDE", "fil_ids": [fid], "maskning_ids": [],
                              "lagrum": [], "motivering": "Allt offentligt",
                              "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}})
    assert resp.status_code == 403

    conn.close()


def test_maskning_ogiltigt_lagrum(client):
    """Maskning med okänt lagrum ska inte kunna godkännas."""
    # Skapa en handling och fil
    conn = connect(os.environ["DIARIUM_DB"])
    conn.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    conn.commit()
    hid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute("INSERT INTO fil (handling_id, sha256, skapad_at) VALUES (?, 'abc', '2027-01-01')", (hid,))
    conn.commit()
    fid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    # Skapa maskning med okänt lagrum
    conn.execute("""
        INSERT INTO maskning (fil_id, sida, x0, y0, x1, y1, lagrum, status)
        VALUES (?, 1, 0, 0, 100, 100, 'FAKE', 'FORSLAG')
    """, (fid,))
    conn.commit()
    mid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.close()

    resp = client.post(f"/api/maskningar/{mid}/godkann", headers=besluts_stepup_headers())
    assert resp.status_code == 400


def test_full_flow_redaction(client, db_path, tmp_path):
    """Full flöde: ingest -> klassa -> maskning -> godkänn -> beslut -> paket."""
    import pymupdf
    from diarium.intake import ingest
    from diarium.store import get_store
    from diarium.service import klassa, maskning_foresla

    store = get_store()
    conn = connect(os.environ["DIARIUM_DB"])

    # Skapa PDF med personlig info
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((100, 100), "Elsa Andersson 3B", fontsize=12)
    pdf_bytes = doc.tobytes()
    doc.close()

    # Ingest
    hid = ingest(conn, store, pdf_bytes, "test.pdf", "application/pdf")

    # Klassa
    klassa(conn, hid, "inkommen_handling", "ALLMAN", "3.1",
           "INKOMMEN", "2027-01-15T10:00:00", "Sensitiv", "Rektor",
           "Beskrivning här", ["OSL 23:2"], ["avsandare"])

    # Skapa fil för maskning
    f = conn.execute("SELECT id FROM fil WHERE handling_id = ?", (hid,)).fetchone()
    fid = f["id"]

    # Föreslå maskning
    maskning_foresla(conn, fid, [{"sida": 0, "x0": 95, "y0": 85, "x1": 400, "y1": 105,
                                  "lagrum": "OSL 23:2"}], aktor=("AI", "test"))
    mid = conn.execute("SELECT id FROM maskning ORDER BY id DESC LIMIT 1").fetchone()["id"]

    # Godkänn maskning
    resp = client.post(f"/api/maskningar/{mid}/godkann", headers=besluts_stepup_headers())
    assert resp.status_code == 200

    # Skapa begäran
    resp = client.post("/api/begaran", headers=admin_headers(),
                       json={"text": "Test", "kanal": "TELEFON"})
    beg = resp.json()
    resp = client.post(f"/api/begaran/{beg['id']}/handlingar", headers=admin_headers(),
                       data={"handling_ids": [hid]})
    assert resp.status_code == 200, resp.text

    # Fatta beslut med maskning
    resp = client.post(f"/api/begaran/{beg['id']}/beslut", headers=besluts_stepup_headers(),
                       json={"typ": "DELVIS_AVSLAG", "fil_ids": [fid], "maskning_ids": [mid],
                              "lagrum": ["OSL 23:2"], "motivering": "Sekretess",
                              # Markerad handling lämnas ut: frågan om sekretess måste besvaras (användaren 2026-10-22).
                              "sekretess_utlamnas": "0",
                              "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}})
    assert resp.status_code == 200, resp.text
    beslut = resp.json()
    bid = beslut["beslut_id"]

    # Hämta paket
    resp = client.get(f"/api/beslut/{bid}/paket", headers=besluts_stepup_headers())
    assert resp.status_code == 200

    # Öppna zip
    buf = io.BytesIO(resp.content)
    with zipfile.ZipFile(buf) as zf:
        names = zf.namelist()
        # Ska innehålla beslutsdokument
        assert any("beslut" in n.lower() for n in names)

        # Öppna det maskerade dokumentet
        for name in names:
            if name != "beslut.pdf":
                data = zf.read(name)
                # Öppna PDF och verifiera att texten är borta
                pdf_doc = pymupdf.open(stream=data)
                text = pdf_doc[0].get_text()
                assert "Elsa" not in text or text.strip() == ""
                # Metadata ska vara tom
                meta = pdf_doc.metadata
                assert meta.get("title", "") == ""
                pdf_doc.close()

    conn.close()
