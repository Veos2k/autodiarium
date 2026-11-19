"""AI-assistentens namn, samtalen och mejlnotiserna (docs/plan/2026-11-19_en_sida_samtal_notiser.md)."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def test_systemadministratoren_namnger_assistenten(env):
    client, db = env
    from diarium import assistent
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s.select_one("#ai-namn input#ai_namn") and "AI-assistenten" in s.select_one("#ai-namn summary").get_text()
    assert "Fråga AI" in s.select_one("#chatt summary").get_text()
    for fel in ("Alba AI", "x" * 31, "<b>", "1234"):
        r = client.post("/api/installningar/ai-namn", data={"ai_namn": fel}, headers=_h(client))
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "ai_namn", fel
    r = client.post("/api/installningar/ai-namn", data={"ai_namn": "  Alba  "}, headers=_h(client))
    assert r.status_code == 200 and "Alba (AI)" in r.text
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s.select_one("#ai_namn")["value"] == "Alba" and "Fråga Alba (AI)" in s.select_one("#chatt summary").get_text()
    import sqlite3
    c = sqlite3.connect(db)
    try:
        assert assistent.visning(c) == "Alba (AI)" and str(assistent.avsandare(c)) == "Alba (AI) via Autodiarium"
        assert assistent.signera("Hej!", c).endswith("Hälsningar\nAlba (AI-assistent i Autodiarium)\n")
        rad = c.execute("SELECT * FROM audit_logg WHERE rad_id = 'ai_namn' ORDER BY id DESC").fetchone()
        assert rad is not None
    finally:
        c.close()
    from diarium.epost import avsandarnamn
    assert avsandarnamn(assistent.avsandare()) == "Alba (AI) via Autodiarium" and avsandarnamn("Kvitto") == "Diarium [Kvitto]"


def test_bara_systemadministratoren_far_namnge(env):
    client, db = env
    for roll in ("ADMIN", "REVISOR", "BESLUTSFATTARE"):
        logga_in(client, roll)
        r = client.post("/api/installningar/ai-namn", data={"ai_namn": "Bob"}, headers=_h(client))
        assert r.status_code == 403, roll
        assert not BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("#ai-namn")
