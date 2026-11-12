"""Gate (senior): "Inget finns". Svaret sparas utan beslut och begäran står kvar (NY) tills svaret är skickat.

Ändrat medvetet (beslut av användaren 2026-11-12, regel M1 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): förut fick den som sökte inte skicka svaret själv (firöga, 2026-10-20). Användaren tog bort den andra
kontrollen: den som sökte skickar själv. Den som får besluta kan fortfarande skicka, om den är ombedd."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _gdpr(db):
    c = sqlite3.connect(db)
    return c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' "
                     "AND b.status = 'NY' AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) "
                     "ORDER BY b.id").fetchone()[0]


def _anv(db, roll):
    c = sqlite3.connect(db)
    return c.execute("SELECT id FROM anvandare WHERE roll = ?", (roll,)).fetchone()[0]


def _spara(client, db, roll="ADMIN"):
    """Registratorn letar, skriver svaret och sparar det. Returnerar begärandets id."""
    client.cookies.clear()
    logga_in(client, roll)
    bid = _gdpr(db)
    r = client.post(f"/api/begaran/{bid}/inga-handlingar",
                    data={"sokta": "Diariet, elevregistret och e-posten",
                          "svar": "Vi har inga personuppgifter om dig."},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    return bid


def test_svaret_sparas_och_begaran_star_kvar(env):
    client, db = env
    bid = _spara(client, db)
    c = sqlite3.connect(db)
    status, utkast, av, svar_at = c.execute(
        "SELECT status, svar_utkast, ingar_av, svar_epost_at FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert status == "NY", "begäran står kvar tills svaret är skickat"
    assert "personuppgifter" in utkast and av == _anv(db, "ADMIN")
    assert not svar_at, "svaret är inte skickat än"
    # Ändrat medvetet (beslut av användaren 2026-11-12, regel M1 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): förut var det beslutsfattaren som kontrollerade och skickade. Nu är det den som sökte.
    a = BeautifulSoup(client.get("/").text, "html.parser").select_one(f'#att-gora a[href="/begaran/{bid}#inga-handlingar"]')
    assert a and "skicka svaret" in a.get_text().lower(), "den som sökte skickar själv"
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    soup = BeautifulSoup(client.get("/").text, "html.parser")
    assert not soup.select(f'#att-gora a[href^="/begaran/{bid}"]'), "rektorn behövs inte"


def test_den_som_sokte_skickar_sjalv(env):
    """Ändrat medvetet (beslut av användaren 2026-11-12, regel M1 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): förut 403 här."""
    client, db = env
    bid = _spara(client, db)
    r = client.post(f"/api/begaran/{bid}/skicka", data={"text": "Vi har inga personuppgifter om dig."},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    status, hid = sqlite3.connect(db).execute("SELECT status, svar_handling_id FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert status == "EXPEDIERAD" and hid


def test_beslutsfattaren_kan_ocksa_skicka(env):
    """Rektorn ser var registratorn letade och kan skicka svaret, om han är ombedd (regel M6)."""
    client, db = env
    bid = _spara(client, db)
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert "Diariet, elevregistret och e-posten" in nu.get_text(), "beslutsfattaren ska se var registratorn letat"
    knapp = nu.select_one("details#inga-handlingar button[data-skicka-svar]")
    assert knapp is not None, "beslutsfattaren ska kunna skicka svaret"
    text = nu.select_one("textarea#inga-svar").get_text().strip()
    assert "personuppgifter" in text, "svaret ska vara ifyllt från steget dessförinnan"
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"svar": text, "skicka": "1"},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    status, hid = c.execute("SELECT status, svar_handling_id FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert status == "EXPEDIERAD" and hid, "svaret registreras i ärendet när det skickas"
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert "Inga personuppgifter fanns" in nu.get_text()


def test_svar_kravt_sokta_valfritt(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _gdpr(db)
    # Var du har letat är valfritt.
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"svar": "Vi har inga personuppgifter om dig."},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    # Svaret till personen krävs.
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"sokta": "Diariet"},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 400 and "svaret till personen" in r.text
