"""Gate (junior): statistik export i alla format."""
from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_statistik_csv_export(env):
    """CSV-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=csv&skala=manad")
    assert r.status_code == 200
    assert "text/csv" in r.headers["content-type"]
    # Should have header row
    assert "Period;" in r.text


def test_statistik_json_export(env):
    """JSON-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=json&skala=manad")
    assert r.status_code == 200
    assert "application/json" in r.headers["content-type"]


def test_statistik_svg_export(env):
    """SVG-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=svg&skala=manad")
    assert r.status_code == 200
    assert "image/svg+xml" in r.headers["content-type"]
    assert "<svg" in r.text


def test_statistik_xlsx_export(env):
    """XLSX-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=xlsx&skala=manad")
    assert r.status_code == 200
    import zipfile
    import io
    assert zipfile.is_zipfile(io.BytesIO(r.content))


def test_statistik_png_export(env):
    """PNG-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=png&skala=manad")
    assert r.status_code == 200
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_statistik_pdf_export(env):
    """PDF-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=pdf&skala=manad")
    assert r.status_code == 200
    # PDF starts with %PDF
    assert r.content[:4] == b"%PDF"


def test_statistik_pptx_export(env):
    """PPTX-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=pptx&skala=manad")
    assert r.status_code == 200
    import zipfile
    import io
    assert zipfile.is_zipfile(io.BytesIO(r.content))


def test_statistik_rollkontroll(env):
    """ADMIN kan inte ta fram statistik (rolle: REVISOR/BESLUTSFATTARE/SYSADMIN)."""
    client, db = env
    logga_in(client, "ADMIN")
    r = client.get("/statistik/export?format=csv")
    assert r.status_code == 403
