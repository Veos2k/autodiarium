"""Gate (senior): "Inget finns" avslutas inte av den som sökte. Svaret sparas, och en annan
kontrollerar och skickar det (firöga, beslut av användaren 2026-10-20). Svaret sparas utan beslut:
begäran står kvar (NY), och nästa steg gör den som får besluta."""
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
    assert status == "NY", "begäran står kvar: ingen hoppar över steget"
    assert "personuppgifter" in utkast and av == _anv(db, "ADMIN")
    assert not svar_at, "svaret är inte skickat än"
    # Registratorn är klar. Det är beslutsfattaren som kontrollerar och skickar.
    assert not BeautifulSoup(client.get("/").text, "html.parser").select_one(f'#att-gora a[href="/begaran/{bid}"]'), \
        "den som sökte ska inte skicka själv"
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    soup = BeautifulSoup(client.get("/").text, "html.parser")
    assert soup.select_one(f'#fas-prova a[href="/begaran/{bid}#inga-handlingar"]'), "beslutsfattaren ska se steget"
    assert "kontrollera" in soup.select_one(f'#fas-prova a[href="/begaran/{bid}#inga-handlingar"]').get_text().lower()


def test_den_som_sokte_far_inte_skicka(env):
    client, db = env
    bid = _spara(client, db)
    r = client.post(f"/api/begaran/{bid}/skicka", data={"text": "Vi har inga personuppgifter om dig."},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 403, "registratorn som sökte får inte skicka svaret själv"


def test_beslutsfattaren_kontrollerar_och_skickar(env):
    client, db = env
    bid = _spara(client, db)
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert "Diariet, elevregistret och e-posten" in nu.get_text(), "beslutsfattaren ska se var registratorn letat"
    form = nu.find("form", attrs={"hx-post": f"/api/begaran/{bid}/skicka"})
    assert form is not None, "beslutsfattaren ska kunna skicka svaret"
    text = form.find("textarea", attrs={"name": "text"}).get_text().strip()
    assert "personuppgifter" in text, "svaret ska vara ifyllt från steget dessförinnan"
    r = client.post(f"/api/begaran/{bid}/skicka", data={"text": text}, headers=_h(client), follow_redirects=False)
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
