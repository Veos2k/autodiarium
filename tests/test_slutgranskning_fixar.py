"""Rättelserna efter slutgranskningen 2026-10-17 (H1–M29), kodnyckel (M15), hälsokontroll (/halsa) och AI-assistentens namn.

Samlar tidigare test_slutgranskning_fixar.py, test_kod_nyckel.py, test_halsa.py och test_assistent.py."""
import email.utils
import hashlib
import os
import sqlite3
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _db(env_):
    from diarium.db import connect
    return connect(env_[1])


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def test_slutgranskning_diagram_och_kod_nyckel(monkeypatch):
    """XSS/dark-mode i diagram + M15 (tidigare test_kod_nyckel.py): SHA-256 utan nyckel, HMAC & uppgradering med nyckel."""
    from diarium import auth
    from diarium.diagram import stapel

    svg = stapel([("<b>", [1, 2])], ["<i>", "x"], "<script>")
    assert "<script>" not in svg and "<b>" not in svg and "&lt;i&gt;" in svg and 'fill="currentColor"' in svg

    monkeypatch.delenv("DIARIUM_KOD_NYCKEL", raising=False)
    assert auth.kod_hash("hemlig-kod") == hashlib.sha256(b"hemlig-kod").hexdigest()

    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE anvandare (id INTEGER PRIMARY KEY, namn TEXT, roll TEXT, aktiv INT, far_besluta INT,"
              " delegation_ref TEXT, token_hash TEXT, epost TEXT)")
    c.execute("INSERT INTO anvandare VALUES (1, 'Rita', 'ADMIN', 1, 0, NULL, ?, NULL)", (hashlib.sha256(b"hemlig-kod").hexdigest(),))
    monkeypatch.setenv("DIARIUM_KOD_NYCKEL", "nyckel-1")
    ny = auth.kod_hash("hemlig-kod")
    assert ny != hashlib.sha256(b"hemlig-kod").hexdigest()
    assert auth.fran_kod(c, "hemlig-kod")["namn"] == "Rita"
    assert c.execute("SELECT token_hash FROM anvandare").fetchone()[0] == ny
    assert auth.fran_kod(c, "fel-kod") is None
    monkeypatch.setenv("DIARIUM_KOD_NYCKEL", "nyckel-2")
    assert auth.fran_kod(c, "hemlig-kod") is None
    c.close()


def test_slutgranskning_api_param_db_och_logg(env):
    """Samlar H1–H3, M3, M5, M6, M9–M10, M13, M19, M29 och engångslänk i en miljö."""
    from diarium import konto
    from diarium.db import logg
    from diarium.intake import ingest
    from diarium.service import berakna_bevaras_till, handling_andra, plus_ar
    from diarium.statistik import handlingar_per_period
    from diarium.store import get_store
    client, _ = env

    # M19: OpenAPI-dokumentation är stängd.
    for url in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(url, follow_redirects=False).status_code != 200

    # H1 + M3 (SYSADMIN): smtp_pass aldrig i logg, trasig JSON 400, statistik 200.
    logga_in(client, "SYSADMIN")
    assert client.put("/api/installningar", json={"smtp_pass": "hemligt-123"}, headers=_csrf(client)).status_code == 400
    assert client.put("/api/installningar", content=b"{inte json",
                      headers={**_csrf(client), "Content-Type": "application/json"}).status_code == 400
    assert client.get("/statistik", follow_redirects=False).status_code == 200

    # M9–M10 (BESLUTSFATTARE): konstiga parametrar ger aldrig 500.
    logga_in(client, "BESLUTSFATTARE")
    for url in ("/statistik?fran=INTE-ETT-DATUM", "/statistik?till=2027-13-45", "/granskning?antal=x&seed=y",
                "/sok?q=" + "(" * 1000 + "a" + ")" * 1000, "/sok?q=a&sida=99999999999999999999999"):
        assert client.get(url, follow_redirects=False).status_code < 500, url

    # M5 (ADMIN): granska obefintlig handling ger 400.
    logga_in(client, "ADMIN")
    assert client.post("/api/granska", json={"handling_ids": [999999]}, headers=_csrf(client)).status_code == 400

    # DB-kontroller: H1 logg, H2 statistik, H3/M6 bevarandetid, M13 samma minut, M29 dubblettmejl, engångslänk.
    conn = _db(env)
    try:
        with conn:
            logg(conn, "ANVANDARE", "UPDATE", "installning", "smtp_pass", fore="gammalt-456", efter="hemligt-789")
        alla = " ".join(str(v) for rad in conn.execute("SELECT fore, efter FROM audit_logg") for v in rad)
        assert "hemligt" not in alla and "gammalt-456" not in alla

        with conn:
            conn.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning) "
                         "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2031-03-10T15:00:00+01:00', 'Prov')")
        assert sum(handlingar_per_period(conn, "2031-03-10", "2031-03-10", "manad")["serier"][0][1]) == 1

        kod = conn.execute("SELECT kod FROM process LIMIT 1").fetchone()[0]
        with conn:
            conn.execute("UPDATE process SET bevarandetid_ar = NULL WHERE kod = ?", (kod,))
        assert berakna_bevaras_till(conn, kod, "2027-05-01T10:00:00+02:00") is None
        assert plus_ar(datetime(2028, 2, 29), 7) == datetime(2035, 2, 28)

        hid, datum = conn.execute("SELECT id, COALESCE(inkom_at, upprattad_at) FROM handling "
                                  "WHERE gallrad_at IS NULL AND inkom_at LIKE '%:%:%' LIMIT 1").fetchone()
        andrat = handling_andra(conn, hid, {"datum": datetime.fromisoformat(datum).astimezone(
            ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%dT%H:%M")}, spara=False)
        assert "datum" not in andrat

        mejl = (f"From: a@example.se\r\nTo: skolan@example.se\r\nSubject: Prov\r\n"
                f"Message-ID: <prov-{os.getpid()}@example.se>\r\nDate: {email.utils.formatdate()}\r\n\r\nHej\r\n").encode()
        a = ingest(conn, get_store(), mejl, "a.eml", "application/eml")
        assert ingest(conn, get_store(), mejl, "a.eml", "application/eml") == a
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute("INSERT INTO handling (riktning, allman_status, kanal, beskrivning, kalla_ref) "
                             "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '', ?)", (f"<prov-{os.getpid()}@example.se>",))

        with conn:
            conn.execute("INSERT INTO aktivering (anvandare_id, typ, epost, hash, gjord_for, skapad_at, foresl_at) "
                         "VALUES (1, 'LANK', 'a@example.se', 'x', 'LOSEN', '2027-01-01 00:00:00', '2027-01-01 00:00:00')")
        rad = conn.execute("SELECT * FROM aktivering WHERE hash = 'x'").fetchone()
        assert konto.forbrauka(conn, rad) is True and konto.forbrauka(conn, rad) is False
    finally:
        conn.close()


def test_halsa_utan_inloggning_och_misslyckat_jobb(env, monkeypatch):
    """Tidigare test_halsa.py: /halsa svarar bara ok/fel utan inloggning, fångar AI-svar och misslyckat jobb utan detaljer."""
    client, db = env
    client.cookies.clear()
    r = client.get("/halsa")
    assert r.status_code == 200
    d = r.json()
    assert set(d["delar"]) == {"tjansten", "databasen", "jobben", "ai", "ai_agent"}
    assert set(d["delar"].values()) <= {"ok", "fel"} and d["status"] in ("ok", "fel")
    assert d["delar"]["databasen"] == "ok" and r.headers["cache-control"] == "no-store"
    assert d["delar"]["ai"] == "fel" and d["status"] == "fel"

    class Svar:
        status_code = 200

    async def get(self, url, **kw):
        assert url.endswith("/health")
        return Svar()
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    assert client.get("/halsa").json()["delar"]["ai"] == "ok"

    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT INTO jobb (typ, status, skapad_at, fel) VALUES ('KOPIA', 'FEL', '2026-11-03T02:00:00Z', "
                  "'Disken /mnt/x är full')")
    c.close()
    r2 = client.get("/halsa")
    assert r2.json()["delar"]["jobben"] == "fel" and "/mnt/x" not in r2.text and "KOPIA" not in r2.text
    logga_in(client, "SYSADMIN")
    assert client.get("/halsa").json()["delar"]["jobben"] == "fel"


def test_assistent_namn_och_roller(env):
    """Tidigare test_assistent.py: bara SYSADMIN får namnge AI-assistenten, validering 400 och visning/logg."""
    from diarium import assistent
    from diarium.epost import avsandarnamn
    client, db = env

    for roll in ("ADMIN", "REVISOR", "BESLUTSFATTARE"):
        logga_in(client, roll)
        assert client.post("/api/installningar/ai-namn", data={"ai_namn": "Bob"}, headers=_csrf(client)).status_code == 403, roll
        assert not BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("#ai-namn")

    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s.select_one("#ai-namn input#ai_namn") and "AI-assistenten" in s.select_one("#ai-namn summary").get_text()
    assert "Fråga AI" in s.select_one("#chatt summary").get_text()
    for fel in ("Alba AI", "x" * 31, "<b>", "1234"):
        r = client.post("/api/installningar/ai-namn", data={"ai_namn": fel}, headers=_csrf(client))
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "ai_namn", fel
    r_ok = client.post("/api/installningar/ai-namn", data={"ai_namn": "  Alba  "}, headers=_csrf(client))
    assert r_ok.status_code == 200 and "Alba (AI)" in r_ok.text
    s2 = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s2.select_one("#ai_namn")["value"] == "Alba" and "Fråga Alba (AI)" in s2.select_one("#chatt summary").get_text()
    c = sqlite3.connect(db)
    try:
        assert assistent.visning(c) == "Alba (AI)" and str(assistent.avsandare(c)) == "Alba (AI) via Autodiarium"
        assert assistent.signera("Hej!", c).endswith("Hälsningar\nAlba (AI-assistent i Autodiarium)\n")
        assert c.execute("SELECT * FROM audit_logg WHERE rad_id = 'ai_namn' ORDER BY id DESC").fetchone() is not None
    finally:
        c.close()
    assert avsandarnamn(assistent.avsandare()) == "Alba (AI) via Autodiarium" and avsandarnamn("Kvitto") == "Diarium [Kvitto]"
