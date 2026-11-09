"""/halsa: hälsokontrollen för kommunens övervakning (analysen 2026-11-02, 5.1). Den öppnas utan inloggning och säger
bara ok eller fel per del. Via HTTP (AGENTS.md T1)."""
import sqlite3

import httpx

from test_ui_flows import env, logga_in  # noqa: F401


def test_halsa_utan_inloggning_bara_ok_eller_fel(env, monkeypatch):
    client, db = env
    client.cookies.clear()
    r = client.get("/halsa")
    assert r.status_code == 200, r.text
    d = r.json()
    # Ändrat medvetet (2026-11-09): ai_agent är en egen del, så att en övervakning ser att AI-stödet står stilla
    # (docs/reference/http-api.md).
    assert set(d["delar"]) == {"tjansten", "databasen", "jobben", "ai", "ai_agent"}
    assert set(d["delar"].values()) <= {"ok", "fel"} and d["status"] in ("ok", "fel")
    assert d["delar"]["databasen"] == "ok" and r.headers["cache-control"] == "no-store"
    # I testerna finns ingen AI-modell: då är AI-stödet fel och hela tjänsten fel, men sidan svarar 200.
    assert d["delar"]["ai"] == "fel" and d["status"] == "fel"

    class Svar:
        status_code = 200

    async def get(self, url, **kw):
        assert url.endswith("/health")
        return Svar()
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    assert client.get("/halsa").json()["delar"]["ai"] == "ok"


def test_halsa_sager_fel_nar_det_senaste_jobbet_misslyckades(env):
    client, db = env
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT INTO jobb (typ, status, skapad_at, fel) VALUES ('KOPIA', 'FEL', '2026-11-03T02:00:00Z', "
                  "'Disken /mnt/x är full')")
    c.close()
    r = client.get("/halsa")
    assert r.json()["delar"]["jobben"] == "fel"
    assert "/mnt/x" not in r.text and "KOPIA" not in r.text, "inga detaljer utan inloggning"
    logga_in(client, "SYSADMIN")
    assert client.get("/halsa").json()["delar"]["jobben"] == "fel", "samma svar inloggad"
