"""Styrelsens rum S1 (docs/plan/2026-12-14_styrelsens_rum.md): styrelsens två konton, uppdraget och vägen till
styrdokumenten. Beslut av användaren 2026-12-14: B1 (två HUVUDMAN-konton) och B4 (registratorn och systemadministratören
gör samma saker)."""
import json

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def logga_in_ledamot(client):
    r = client.post("/inlogg", data={"namn": "Lena Ledamot", "token": "ledamot-token"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client


def _soup(client, url):
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def test_styrelsen_har_tva_konton_och_sysadmin_satter_uppdraget(env):
    client, db = env
    assert rader(db, "SELECT COUNT(*) FROM anvandare WHERE roll = 'HUVUDMAN' AND aktiv = 1") == 2
    lena = rader(db, "SELECT id FROM anvandare WHERE namn = 'Lena Ledamot'")
    rita = rader(db, "SELECT id FROM anvandare WHERE namn = 'Rita Registrator'")

    logga_in(client, "SYSADMIN")
    s = _soup(client, "/installningar")
    form = s.select_one(f"form[hx-post='/api/anvandare/{lena}/uppdrag']")
    assert form is not None and form.select_one("input[name=uppdrag]") is not None
    # Bara styrelsens konton har ett uppdrag.
    assert s.select_one(f"form[hx-post='/api/anvandare/{rita}/uppdrag']") is None

    r = client.post(f"/api/anvandare/{lena}/uppdrag", data={"uppdrag": "Ledamot, ansvarig för regelefterlevnad"},
                    headers=_h(client))
    assert r.status_code == 200, r.text
    assert "Ledamot, ansvarig för regelefterlevnad" in _soup(client, "/installningar").select_one("#anvandare").get_text()
    logg = rader(db, f"SELECT efter FROM audit_logg WHERE tabell = 'anvandare' AND rad_id = '{lena}' ORDER BY id DESC LIMIT 1")
    assert json.loads(logg) == {"uppdrag": "Ledamot, ansvarig för regelefterlevnad"}
    assert "Lena" not in logg

    # Fel indata och fel läge.
    r = client.post(f"/api/anvandare/{lena}/uppdrag", data={"uppdrag": "x" * 81}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "uppdrag"
    assert client.post(f"/api/anvandare/{rita}/uppdrag", data={"uppdrag": "Ordförande"}, headers=_h(client)).status_code == 409
    assert client.post("/api/anvandare/99999/uppdrag", data={"uppdrag": "Ordförande"}, headers=_h(client)).status_code == 404

    # T3: registratorn, styrelsen själv och revisorn sätter inte uppdraget.
    for roll in ("ADMIN", "HUVUDMAN", "REVISOR"):
        logga_in(client, roll)
        assert client.post(f"/api/anvandare/{lena}/uppdrag", data={"uppdrag": "Ordförande"},
                           headers=_h(client)).status_code == 403, roll
    assert rader(db, f"SELECT uppdrag FROM anvandare WHERE id = {lena}") == "Ledamot, ansvarig för regelefterlevnad"


def test_styrelsen_nar_styrdokumenten_fran_sin_idag(env):
    client, db = env
    for logga in (lambda: logga_in(client, "HUVUDMAN"), lambda: logga_in_ledamot(client)):
        logga()
        idag = _soup(client, "/huvudman")
        lank = idag.select_one("#styrdokument-styrelsen a[href='/installningar/styrdokument']")
        assert lank is not None
        s = _soup(client, "/installningar/styrdokument")
        assert s.select_one("a[href='/huvudman']") is not None  # tillbaka till styrelsens Idag
        assert s.select_one("a[href='/installningar/styrdokument/rutin_begaran']") is not None
        # Informationshanteringsplanen och delegationen sköter registratorn på sina egna sidor.
        assert s.select_one("a[href='/installningar/ihp']") is None
        assert s.select_one("a[href^='/installningar#']") is None
        sida = _soup(client, "/installningar/styrdokument/rutin_begaran")
        assert sida.select_one("form[hx-post='/api/styrdokument/rutin_begaran/fardigt']") is not None


def test_styrelsen_gor_utkast_och_registrerar_det_underskrivna_genom_sidorna(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    assert _soup(client, "/installningar/styrdokument/rutin_begaran").select_one("form[hx-post='/api/styrdokument/rutin_begaran/utkast'] #sd-text")
    r = client.post("/api/styrdokument/rutin_begaran/utkast", data={"text": "# Rutin\n\nStyrelsens text."}, headers=_h(client))
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    assert client.get(f"/api/styrdokument/{sid}/pdf").status_code == 200
    r = client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": ("s.jpg", b"\xff\xd8styrelsen", "image/jpeg")},
                    data={"bekraftar": "1"}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert "Gäller" in _soup(client, "/installningar/styrdokument/rutin_begaran").select_one("#lage").get_text()
    # Styrelsen ändrar inte publiceringen (bara registratorn).
    assert client.post("/api/styrdokument/personuppgiftsbitradesavtal/publicera", data={"publicera": "pa"},
                       headers=_h(client)).status_code == 403


def test_andra_roller_nar_inte_styrelsens_styrdokument(env):
    client, db = env
    for roll in ("REVISOR", "BESLUTSFATTARE", "EHT"):
        logga_in(client, roll)
        assert client.get("/installningar/styrdokument", follow_redirects=False).status_code in (403, 303), roll
        assert client.get("/installningar/styrdokument/rutin_begaran", follow_redirects=False).status_code in (403, 303), roll
        assert client.post("/api/styrdokument/rutin_begaran/utkast", data={"text": "# R\n\nx"},
                           headers=_h(client)).status_code == 403, roll
