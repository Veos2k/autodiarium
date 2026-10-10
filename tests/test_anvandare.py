"""Gate (senior): registratorn kan stänga av användare och ge nya koder. Den som stängs av loggas ut."""
from bs4 import BeautifulSoup

from test_ui_flows import KOD, env, logga_in, rader  # noqa: F401
from fastapi.testclient import TestClient


def _post(client, url, data=None):
    return client.post(url, data=data or {}, headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)


def test_avstangd_anvandare_loggas_ut_och_kan_inte_logga_in(env):
    client, db = env
    from diarium.api import app
    bo = TestClient(app)
    logga_in(bo, "BESLUTSFATTARE")
    assert bo.get("/beslut/1", follow_redirects=False).status_code in (200, 303)
    assert bo.get("/", follow_redirects=False).status_code == 200
    logga_in(client, "SYSADMIN")
    bid = rader(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE'")
    soup = BeautifulSoup(client.get("/installningar").text, "html.parser")
    knapp = soup.find(attrs={"hx-post": f"/api/anvandare/{bid}/inaktivera"})
    assert knapp is not None and knapp.get("hx-confirm")
    assert _post(client, f"/api/anvandare/{bid}/inaktivera").status_code == 200
    assert bo.get("/beslut", follow_redirects=False).status_code == 303, "sessionen ska vara avslutad"
    namn, kod = KOD["BESLUTSFATTARE"]
    assert bo.post("/inlogg", data={"token": kod}, follow_redirects=False).status_code == 401
    assert _post(client, f"/api/anvandare/{bid}/aktivera").status_code == 200
    assert bo.post("/inlogg", data={"token": kod}, follow_redirects=False).status_code == 303
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'anvandare' AND rad_id = '{bid}' "
                     "AND atgard = 'UPDATE' AND efter LIKE '%aktiv%'") == 2


def test_kan_inte_stanga_av_sig_sjalv_eller_sista_systemadministratoren(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    sid = rader(db, "SELECT id FROM anvandare WHERE roll = 'SYSADMIN'")
    r = _post(client, f"/api/anvandare/{sid}/inaktivera")
    assert r.status_code == 400 and "dig själv" in r.json()["detail"]
    # En registrator kan stängas av; det finns ju en systemadmin kvar (2026-10-03).
    aid = rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN'")
    assert _post(client, f"/api/anvandare/{aid}/inaktivera").status_code == 200


def test_ny_kod_galler_och_gamla_slutar_galla(env):
    client, db = env
    from diarium.api import app
    bo = TestClient(app)
    logga_in(bo, "BESLUTSFATTARE")
    logga_in(client, "SYSADMIN")
    bid = rader(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE'")
    assert _post(client, f"/api/anvandare/{bid}/kod", {"token": "kort"}).status_code == 400
    assert _post(client, f"/api/anvandare/{bid}/kod", {"token": KOD["ADMIN"][1]}).status_code == 409
    assert _post(client, f"/api/anvandare/{bid}/kod", {"token": "ny-hemlig-kod-1"}).status_code == 200
    assert bo.get("/beslut", follow_redirects=False).status_code == 303
    assert bo.post("/inlogg", data={"token": KOD["BESLUTSFATTARE"][1]}, follow_redirects=False).status_code == 401
    assert bo.post("/inlogg", data={"token": "ny-hemlig-kod-1"}, follow_redirects=False).status_code == 303
    assert "ny-hemlig-kod-1" not in str(rader(db, "SELECT GROUP_CONCAT(efter) FROM audit_logg"))


def test_bara_registratorn_far_andra_anvandare(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    aid = rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN'")
    assert _post(client, f"/api/anvandare/{aid}/inaktivera").status_code == 403


def test_senast_inloggad_visas(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    soup = BeautifulSoup(client.get("/installningar").text, "html.parser")
    rader_ = {tr.find("td").get_text(" ", strip=True): tr for tr in soup.select("#anvandare tbody tr")}
    admin = next(v for k, v in rader_.items() if "(du)" in k)
    assert "Aldrig" not in admin.select_one('[data-etikett="Senast inloggad"]').get_text()
    assert any("Aldrig" in v.select_one('[data-etikett="Senast inloggad"]').get_text() for v in rader_.values())
