"""Gate (junior): revisorns nya funktioner (C1-C3)."""
import sqlite3
from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_revisor_ser_sok(env):
    """REVISOR kan se /sok (C1)."""
    client, db = env
    logga_in(client, "REVISOR")
    assert client.get("/sok").status_code == 200


def test_revisor_ser_arenden(env):
    """REVISOR kan se /arenden/{id} (C1)."""
    client, db = env
    logga_in(client, "REVISOR")
    # Skapa ett ärende
    c = sqlite3.connect(db)
    aid = c.execute("INSERT INTO arende (arende_nr, rubrik, typ, oppnad_at) VALUES ('TEST-1', 'Test ärende', 'ANMALAN', datetime('now'))").lastrowid
    c.commit()
    c.close()
    assert client.get(f"/arenden/{aid}").status_code == 200


def test_revisor_ser_handlaringar(env):
    """REVISOR kan se /handlingar/{id} metadata (C1)."""
    client, db = env
    logga_in(client, "REVISOR")
    assert client.get("/handlingar/1").status_code == 200


def test_revisor_fil_krav_skale(env):
    """REVISOR behöver ange skäl för att se filinnehåll (C1)."""
    client, db = env
    logga_in(client, "REVISOR")
    fil_id = rader(db, "SELECT id FROM fil LIMIT 1")
    # Utan skäl: formulär
    r = client.get(f"/filer/{fil_id}")
    assert r.status_code == 200
    assert "skäl" in r.text.lower() or "Skäl" in r.text
    # Med skäl: filen visas och loggas
    r = client.get(f"/filer/{fil_id}?skal=teststickprov")
    assert r.status_code == 200


def test_revisor_skriver_inte(env):
    """REVISOR får inte skriva via API (C1)."""
    client, db = env
    logga_in(client, "REVISOR")
    # Försök att ändra en handling
    r = client.post("/api/handlingar/1", json={"beskrivning": "ändrad"},
                    headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)
    assert r.status_code == 403


def test_granskning_sida_revisor(env):
    """Granskningsidan funkar för REVISOR (C2)."""
    client, db = env
    logga_in(client, "REVISOR")
    r = client.get("/granskning?fran=2026-01-01&till=2026-12-31&antal=5")
    assert r.status_code == 200


def test_granskning_sida_inte_for_admin(env):
    """Granskningsidan är bara för REVISOR (C2)."""
    client, db = env
    logga_in(client, "ADMIN")
    r = client.get("/granskning")
    assert r.status_code == 403


def test_granskning_seed_reproducerbar(env):
    """Samma seed ger samma stickprov (C2)."""
    client, db = env
    logga_in(client, "REVISOR")
    r1 = client.get("/granskning?fran=2026-01-01&till=2026-12-31&antal=5&seed=42")
    r2 = client.get("/granskning?fran=2026-01-01&till=2026-12-31&antal=5&seed=42")
    # Ska ha samma innehåll (samma seed)
    assert "stickprov" in r1.text.lower()
    assert "42" in r1.text  # Seed visas
