"""Gate (senior): sidan Hämtlänkar (användaren 2026-10-11). Alla länkar som inte är stängda: vad som finns i
länken, hur många gånger den är hämtad, hur länge den gäller, och förläng tid och antal."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_flode import _post, _soup
from test_utlamning import _beslutad, _satt


def _med_lank(client, db, max_antal="1"):
    bid = _beslutad(client, db)
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST', sokande_kontakt = 'Lisa Holm <lisa@example.se>' WHERE id = ?", bid)
    logga_in(client, "ADMIN")
    nu = _soup(client, f"/begaran/{bid}").select_one("section#nu")
    text = nu.find("form", attrs={"hx-post": f"/api/begaran/{bid}/skicka"}).find("textarea", attrs={"name": "text"}).get_text()
    r = _post(client, f"/api/begaran/{bid}/skicka", {"text": text, "max_antal": max_antal})
    assert r.status_code == 200, r.text
    return bid, rader(db, f"SELECT MAX(id) FROM utlamning_lank WHERE begaran_id = {bid}"), r.json()["lank"]


def test_sidan_visar_lanken_och_forlanger(env):
    client, db = env
    bid, lid, lank = _med_lank(client, db)
    kort = _soup(client, "/hamtlankar").select_one(f"#lank-{lid}")
    assert kort, "länken står på sidan"
    t = kort.get_text(" ", strip=True)
    assert "0 av 1" in t and "Aktiv" in t and "dagar kvar" in t and "beslutet" in t
    assert kort.find("details") and kort.select_one("summary")
    assert kort.select_one(f"a[href='/begaran/{bid}#lankar']") and kort.select("a[href^='/handlingar/']")
    assert kort.select_one(f"form[hx-post='/api/hamtlankar/{lid}/forlang']")
    # Personen hämtar: länken är slut. Fler hämtningar gör att den fungerar igen.
    client.cookies.clear()
    assert client.post("/hamta/" + lank.rsplit("/", 1)[1], follow_redirects=False).status_code == 200
    logga_in(client, "ADMIN")
    t = _soup(client, "/hamtlankar").select_one(f"#lank-{lid}").get_text(" ", strip=True)
    assert "1 av 1" in t and "Inaktiv" in t and "Alla hämtningar använda" in t, "inaktiv men kvar i listan"
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"dagar": "7"}).status_code == 400, "fler dagar räcker inte"
    fore = rader(db, f"SELECT giltig_till FROM utlamning_lank WHERE id = {lid}")
    r = _post(client, f"/api/hamtlankar/{lid}/forlang", {"dagar": "7", "fler": "2"})
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT max_antal FROM utlamning_lank WHERE id = {lid}") == 3
    assert rader(db, f"SELECT giltig_till FROM utlamning_lank WHERE id = {lid}") > fore
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'utlamning_lank' AND orsak = 'Hämtlänken förlängd'") == 1
    assert "Aktiv" in _soup(client, "/hamtlankar").select_one(f"#lank-{lid} summary").get_text()
    # Fel som nekas.
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {}).status_code == 400
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"dagar": "365"}).status_code == 400
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"fler": "3"}).status_code == 200
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"fler": "3"}).status_code == 200
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"fler": "3"}).status_code == 400, "högst 10 hämtningar kvar"
    assert _post(client, "/api/hamtlankar/99999/forlang", {"dagar": "7"}).status_code == 404
    # Idag leder till sidan.
    assert _soup(client, "/").select_one("a[href='/hamtlankar']")
    # En stängd länk står kvar som inaktiv och kan aktiveras igen (personen hann inte, 2026-10-11).
    assert _post(client, f"/api/begaran/{bid}/aterkalla").status_code == 200
    s = _soup(client, "/hamtlankar")
    assert "Inaktiv" in s.select_one(f"#lank-{lid} summary").get_text() and "inaktiva" in s.select_one(".lank-statistik").get_text()
    assert s.select_one(f"#lank-{lid} button[type=submit]").get_text(strip=True) == "Aktivera igen"
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"dagar": "7"}).status_code == 200
    assert rader(db, f"SELECT aterkallad_at FROM utlamning_lank WHERE id = {lid}") is None
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE orsak = 'Hämtlänken aktiverad igen'") == 1
    # En ny länk på begäran stänger den gamla; aktiveras den gamla igen stängs den nya. Bara en fungerar.
    assert _post(client, f"/api/begaran/{bid}/ny-lank", {"max_antal": "1"}).status_code == 200
    assert rader(db, f"SELECT COUNT(*) FROM utlamning_lank WHERE begaran_id = {bid} AND aterkallad_at IS NULL") == 1
    assert _soup(client, "/hamtlankar").select_one(f"#lank-{lid} form")["hx-confirm"]
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"dagar": "7"}).status_code == 200
    assert rader(db, f"SELECT id FROM utlamning_lank WHERE begaran_id = {bid} AND aterkallad_at IS NULL") == lid


def test_revisorn_ser_inte_hamtlankar(env):
    client, db = env
    logga_in(client, "REVISOR")
    assert client.get("/hamtlankar", follow_redirects=False).status_code in (303, 403)


def test_handlingar_raknas_lika_i_sok_och_beslut(env):
    """Begäran är en handling av typen Begäran: den räknas med, liksom de begärda handlingarna (2026-10-11)."""
    client, db = env
    from test_ui_flows import beslut_url
    logga_in(client, "BESLUTSFATTARE")
    url = beslut_url(db)
    bid = int(url.rsplit("/", 1)[1])
    nr = rader(db, f"SELECT a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = {bid}")
    meta = BeautifulSoup(client.get(url).text, "html.parser").select_one(".beslut-huvud").get_text(" ", strip=True)
    s = BeautifulSoup(client.get(f"/sok?visa=arenden&q={nr}").text, "html.parser")
    rad = [tr for tr in s.select("table tr") if nr in tr.get_text()][0]
    antal = int(rad.select_one("td.sekrcell").get_text(strip=True))
    assert antal >= 2, "begäran och minst en begärd handling"
    assert f"{antal} handlingar i ärendet" in meta
