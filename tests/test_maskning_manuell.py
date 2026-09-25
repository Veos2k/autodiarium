"""Gate (senior): beslutsfattaren lägger till egna maskningsrutor (med text eller ritade) och tar bort fel rutor.
Rör inte denna fil – gör koden rätt i stället.
"""
from test_ui_flows import env, logga_in, rader  # noqa: F401
from fastapi.testclient import TestClient


def _post(client, url, data=None):
    return client.post(url, data=data or {}, headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"},
                       follow_redirects=False)


def _utredning(db):
    """Filen med utredningen. Den ingår i en öppen begäran."""
    return rader(db, "SELECT id FROM fil WHERE ursprungsnamn = 'dokument_1.pdf'")


def _bo(client):
    logga_in(client, "BESLUTSFATTARE")
    return client


def test_maska_med_text(env):
    client, db = env
    _bo(client)
    fil = _utredning(db)
    fore = rader(db, f"SELECT COUNT(*) FROM maskning WHERE fil_id = {fil} AND status = 'FORSLAG'")
    r = _post(client, "/api/maskning", {"fil_id": str(fil), "text": "Elsa", "lagrum": "OSL 23:2 st.2"})
    assert r.status_code == 200, r.text
    assert r.headers.get("HX-Refresh") == "true"
    assert rader(db, f"SELECT COUNT(*) FROM maskning WHERE fil_id = {fil} AND status = 'FORSLAG'") > fore
    assert rader(db, f"SELECT kalla FROM maskning WHERE fil_id = {fil} ORDER BY id DESC LIMIT 1") == "ANVANDARE"
    r = _post(client, "/api/maskning", {"fil_id": str(fil), "text": "finns inte alls xyz", "lagrum": "OSL 23:2 st.2"})
    assert r.status_code == 400 and "finns inte" in r.json()["detail"]
    r = _post(client, "/api/maskning", {"fil_id": str(fil), "text": "Elsa", "lagrum": ""})
    assert r.status_code == 400 and "lagrum" in r.json()["detail"].lower()


def test_rita_ruta(env):
    client, db = env
    _bo(client)
    fil = _utredning(db)
    r = _post(client, "/api/maskning", {"fil_id": str(fil), "sida": "0", "x0": "72", "y0": "100", "x1": "300",
                                        "y1": "130", "lagrum": "OSL 23:2 st.2"})
    assert r.status_code == 200, r.text
    mid = rader(db, f"SELECT MAX(id) FROM maskning WHERE fil_id = {fil}")
    assert rader(db, f"SELECT x1 FROM maskning WHERE id = {mid}") == 300
    # Rutor utanför sidan eller utan yta nekas.
    for fel in ({"x0": "10", "y0": "10", "x1": "10", "y1": "50"}, {"x0": "0", "y0": "0", "x1": "5000", "y1": "20"},
                {"x0": "a", "y0": "0", "x1": "5", "y1": "20"}):
        r = _post(client, "/api/maskning", {"fil_id": str(fil), "sida": "0", "lagrum": "OSL 23:2 st.2", **fel})
        assert r.status_code == 400, fel
    r = _post(client, "/api/maskning", {"fil_id": str(fil), "sida": "9", "x0": "72", "y0": "100", "x1": "300",
                                        "y1": "130", "lagrum": "OSL 23:2 st.2"})
    assert r.status_code == 400


def test_ta_bort_ruta(env):
    client, db = env
    _bo(client)
    fil = _utredning(db)
    mid = rader(db, f"SELECT MIN(id) FROM maskning WHERE fil_id = {fil} AND status = 'FORSLAG'")
    r = _post(client, f"/api/maskning/{mid}/ta-bort")
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT status FROM maskning WHERE id = {mid}") == "BORTTAGEN"
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'maskning' AND rad_id = '{mid}'") >= 1
    assert _post(client, f"/api/maskning/{mid}/ta-bort").status_code == 409
    assert _post(client, "/api/maskning/999999/ta-bort").status_code == 404


def test_bara_beslutsfattaren_och_bara_for_lamnad_begaran(env):
    client, db = env
    fil = _utredning(db)
    # Revisorn får inte maska. Registratorn får förbereda maskningen (test_delegation.py), men inte besluta.
    for roll in ("REVISOR",):
        c = TestClient(client.app)
        logga_in(c, roll)
        assert _post(c, "/api/maskning", {"fil_id": str(fil), "text": "Elsa", "lagrum": "OSL 23:2 st.2"}).status_code == 403
        assert _post(c, "/api/maskning/1/ta-bort").status_code == 403
    _bo(client)
    # En fil som inte ingår i någon öppen begäran går inte att maska.
    annan = rader(db, "SELECT id FROM fil WHERE ursprungsnamn = 'dokument_0.pdf'")
    import sqlite3
    c = sqlite3.connect(db)
    c.execute(f"UPDATE begaran SET status = 'BESLUTAD' WHERE id IN (SELECT begaran_id FROM begaran_handling bh "
              f"JOIN fil f ON f.handling_id = bh.handling_id WHERE f.id = {annan})")
    c.commit()
    c.close()
    r = _post(client, "/api/maskning", {"fil_id": str(annan), "text": "Protokoll", "lagrum": "OSL 23:2 st.2"})
    assert r.status_code == 409
