"""Gate (senior): inloggningen sparar aldrig koden i cookien, sessioner går ut, och gissning spärras."""
import sqlite3
from datetime import datetime, timedelta, timezone

from test_ui_flows import KOD, env, logga_in, rader  # noqa: F401


def test_cookien_innehaller_inte_koden(env):
    client, db = env
    logga_in(client, "ADMIN")
    sid = client.cookies.get("token")
    assert sid and sid != KOD["ADMIN"][1], "cookien får inte vara inloggningskoden"
    assert rader(db, "SELECT COUNT(*) FROM session") == 1
    c = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM session WHERE id_hash = ?", (sid,)).fetchone()[0] == 0, "bara hash sparas"
    c.close()
    assert client.get("/", follow_redirects=False).status_code == 200


def test_koden_som_cookie_ger_ingen_inloggning(env):
    client, _ = env
    client.cookies.set("token", KOD["ADMIN"][1])
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/inlogg"


def test_utloggning_avslutar_sessionen(env):
    client, db = env
    logga_in(client, "ADMIN")
    sid = client.cookies.get("token")
    client.get("/loggut", follow_redirects=False)
    assert rader(db, "SELECT COUNT(*) FROM session") == 0
    client.cookies.set("token", sid)
    assert client.get("/", follow_redirects=False).status_code == 303, "en gammal cookie ska inte fungera"
    atg = [r for r in sqlite3.connect(db).execute("SELECT atgard FROM audit_logg WHERE atgard LIKE '%LOGG'")]
    assert ("INLOGG",) in atg and ("UTLOGG",) in atg


def test_session_gar_ut_efter_inaktivitet(env):
    client, db = env
    logga_in(client, "ADMIN")
    gammal = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    c = sqlite3.connect(db)
    c.execute("UPDATE session SET senast_at = ?", (gammal,))
    c.commit()
    c.close()
    assert client.get("/", follow_redirects=False).status_code == 303


def test_manga_felaktiga_koder_ger_sparr(env):
    client, db = env
    from diarium.auth import FORSOK
    for _ in range(FORSOK):
        r = client.post("/inlogg", data={"token": "fel-kod-123"}, follow_redirects=False)
        assert r.status_code == 401
    r = client.post("/inlogg", data={"token": KOD["ADMIN"][1]}, follow_redirects=False)
    assert r.status_code == 429, "även rätt kod nekas under spärren"
    assert "För många felaktiga försök" in r.text
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'INLOGG_SPARRAD'") == 1


def test_bearer_fungerar_for_api_klienter(env):
    client, _ = env
    r = client.get("/api/idag", headers={"Authorization": "Bearer " + KOD["ADMIN"][1]})
    assert r.status_code == 200
