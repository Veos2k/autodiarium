"""Gate (senior): svaret skickas i ett steg med en personlig länk.

Beslut av användaren 2026-09-26: personen får en unik länk som fungerar 1–3 gånger. Diariet vet när hen hämtade.
Svaret sparas i ärendet, begäran blir klar och ärendet avslutas, om man inte kryssar i att hålla det öppet.
"""
import hashlib
import io
import re as _re
import sqlite3
import zipfile

from bs4 import BeautifulSoup

from test_ui_flows import KOD, env, htmx_post, logga_in, rader  # noqa: F401
from test_flode import _id, _med_handlingar, _post, _soup


def _beslutad(client, db):
    bid = _med_handlingar(db)
    logga_in(client, "BESLUTSFATTARE")
    html = client.get(f"/beslut/{bid}").text
    el = BeautifulSoup(html, "html.parser").find(attrs={"hx-post": f"/api/begaran/{bid}/beslut"})
    r = htmx_post(client, html, el, kod=KOD["BESLUTSFATTARE"][1])
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return bid


def _satt(db, sql, *args):
    c = sqlite3.connect(db)
    c.execute(sql, args)
    c.commit()
    c.close()


def test_svaret_med_lank_i_ett_steg(env):
    client, db = env
    bid = _beslutad(client, db)
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST', sokande_kontakt = 'Lisa Holm <lisa@example.se>' WHERE id = ?", bid)
    logga_in(client, "ADMIN")
    nu = _soup(client, f"/begaran/{bid}").select_one("section#nu")
    form = nu.find("form", attrs={"hx-post": f"/api/begaran/{bid}/skicka"})
    assert form, "ett formulär skickar svaret"
    text = form.find("textarea", attrs={"name": "text"}).get_text()
    assert "[länken läggs automatiskt in här]" in text and "{{" not in text
    assert form.find("input", attrs={"name": "hall_oppet"}), "man kan hålla ärendet öppet"
    assert nu.find(attrs={"hx-post": f"/api/begaran/{bid}/expediera"}), "annat sätt finns kvar"

    r = _post(client, f"/api/begaran/{bid}/skicka", {"text": text, "max_antal": "2"})
    assert r.status_code == 200, r.text
    assert r.headers["HX-Redirect"] == f"/begaran/{bid}?klart=sparat#skicka-sjalv", "ingen e-post inställd: registratorn skickar själv"
    lank = r.json()["lank"]
    token = lank.rsplit("/", 1)[1]
    assert "/hamta/" in lank and len(token) >= 40

    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "EXPEDIERAD"
    aid = rader(db, f"SELECT arende_id FROM begaran WHERE id = {bid}")
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "AVSLUTAD", "ärendet avslutas"
    hid = rader(db, f"SELECT svar_handling_id FROM begaran WHERE id = {bid}")
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") == aid, "svaret ligger i ärendet"
    kopia = rader(db, f"SELECT extraherad_text FROM fil WHERE handling_id = {hid}")
    assert token not in kopia and "/hamta/" not in kopia, "diariets kopia är allmän: länken får inte stå där"
    assert "fungerar två gånger" in kopia

    # Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 95): databasen har bara länkens hash, så sidan kan inte
    # visa länken igen. Registratorn klickar "Visa svaret med länken": då görs en ny länk, och den visas en gång.
    s = _soup(client, f"/begaran/{bid}")
    sjalv = s.select_one("#skicka-sjalv")
    assert sjalv and token not in str(s), "länken står inte på sidan efteråt"
    assert rader(db, f"SELECT COUNT(*) FROM utlamning_lank WHERE token = '{token}'") == 0, "koden sparas inte i klartext"
    assert "Hämtad 0 av 2" in s.select_one("#lankar").get_text(" ", strip=True)
    knapp = sjalv.find("form", attrs={"hx-post": f"/api/begaran/{bid}/ny-lank"})
    assert knapp and "Visa svaret med länken" in knapp.get_text()
    r = htmx_post(client, str(s), knapp)
    assert r.status_code == 200, r.text
    sjalv = BeautifulSoup(r.text, "html.parser").select_one("#skicka-sjalv")
    ny = _re.search(r"http://testserver/hamta/[\w-]+", sjalv.select_one("textarea").get_text()).group(0)
    assert ny != lank, "registratorn ser svaret med den nya länken"
    assert sjalv.find("a", href=lambda h: h and h.startswith("mailto:lisa@example.se") and ny.rsplit("/", 1)[1] in h)
    assert client.get(lank.replace("http://testserver", "")).status_code == 410, "den första länken slutar gälla"
    token = ny.rsplit("/", 1)[1]
    assert token not in _soup(client, f"/begaran/{bid}").text, "den nya länken visas inte heller igen"
    assert "Hämtad 0 av 2" in _soup(client, f"/begaran/{bid}").select_one("#lankar").get_text(" ", strip=True)
    hash_ = hashlib.sha256(token.encode()).hexdigest()

    # Personen hämtar, utan inloggning. Att öppna sidan räknas inte.
    client.cookies.clear()
    for _ in range(2):
        assert client.get(f"/hamta/{token}").status_code == 200
    assert rader(db, f"SELECT antal FROM utlamning_lank WHERE token = '{hash_}'") == 0
    r = client.post(f"/hamta/{token}", follow_redirects=False)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    namn = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "beslut.pdf" in namn
    assert rader(db, f"SELECT antal FROM utlamning_lank WHERE token = '{hash_}'") == 1
    assert rader(db, "SELECT anvandare_id FROM notis WHERE skal LIKE 'Personen har hämtat%'") == _id(db, "ADMIN"), \
        "den som skickade länken får veta"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'HAMTNING'") == 1
    assert client.post(f"/hamta/{token}").status_code == 200
    r = client.post(f"/hamta/{token}")
    assert r.status_code == 410 and "använts" in r.text, "högst två gånger"
    assert client.get("/hamta/finns-inte").status_code == 410

    logga_in(client, "ADMIN")
    assert "Hämtad 2 av 2" in _soup(client, f"/begaran/{bid}").select_one("#lankar").get_text(" ", strip=True)


def test_epost_skickas_och_arendet_kan_hallas_oppet(env, monkeypatch):
    client, db = env
    from diarium import epost
    skickat = []
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example.se")
    monkeypatch.setattr(epost, "skicka", lambda till, amne, text, **k: skickat.append((till, amne, text)))
    bid = _beslutad(client, db)
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST', sokande_kontakt = 'Lisa Holm <lisa@example.se>' WHERE id = ?", bid)
    logga_in(client, "ADMIN")
    form = _soup(client, f"/begaran/{bid}").find("form", attrs={"hx-post": f"/api/begaran/{bid}/skicka"})
    assert "Skicka svaret" in form.find("button").get_text()
    text = form.find("textarea").get_text()
    r = _post(client, f"/api/begaran/{bid}/skicka", {"text": text, "hall_oppet": "1"})
    assert r.status_code == 200, r.text
    assert "klart=skickat" in r.headers["HX-Redirect"]
    till, amne, brodtext = skickat[0]
    assert till == "lisa@example.se" and r.json()["lank"] in brodtext
    aid = rader(db, f"SELECT arende_id FROM begaran WHERE id = {bid}")
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") != "AVSLUTAD", "kryssat: ärendet är öppet"
    assert not _soup(client, f"/begaran/{bid}").select_one("#skicka-sjalv"), "redan skickat"


def test_epostfel_sparar_ingenting(env, monkeypatch):
    client, db = env
    from diarium import epost

    def fel(*a, **k):
        raise OSError("servern svarar inte")
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example.se")
    monkeypatch.setattr(epost, "skicka", fel)
    bid = _beslutad(client, db)
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST', sokande_kontakt = 'lisa@example.se' WHERE id = ?", bid)
    logga_in(client, "ADMIN")
    r = _post(client, f"/api/begaran/{bid}/skicka", {"text": "Hej! [länken läggs in här]"})
    assert r.status_code == 502 and "Inget är sparat" in r.json()["detail"]
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "BESLUTAD"
    assert rader(db, "SELECT COUNT(*) FROM utlamning_lank") == 0


def test_ny_lank_och_stang_lanken(env):
    client, db = env
    bid = _beslutad(client, db)
    logga_in(client, "ADMIN")
    _satt(db, "UPDATE begaran SET onskad_form = 'PAPPER' WHERE id = ?", bid)
    forsta = _post(client, f"/api/begaran/{bid}/skicka", {"text": "Hej! [länken läggs in här]"}).json()["lank"]
    # Ändrat medvetet (pass 03, punkt 95): brevet med länken skrivs ut från rutan som visar den nya länken en gång.
    # Utan länken går det inte att skriva ut ett brev som behöver den.
    s = _soup(client, f"/begaran/{bid}")
    knapp = s.select_one("#skicka-sjalv").find("form", attrs={"hx-post": f"/api/begaran/{bid}/ny-lank"})
    assert client.get(f"/api/begaran/{bid}/brev.pdf").status_code == 409, "brevet behöver länken"
    sjalv = BeautifulSoup(htmx_post(client, str(s), knapp).text, "html.parser")
    utskrift = sjalv.find("form", attrs={"action": f"/api/begaran/{bid}/brev.pdf"})
    assert utskrift and utskrift.get("method") == "post", "brev att skriva ut"
    brev = client.post(utskrift["action"], data={i["name"]: i.get("value", "") for i in utskrift.find_all("input")})
    assert brev.headers["content-type"] == "application/pdf"
    forsta_kod = utskrift.find("input", attrs={"name": "lank"})["value"]
    assert client.get(forsta.replace("http://testserver", "")).status_code == 410
    assert client.post(utskrift["action"], data={"csrf": client.cookies.get("csrf"), "lank": forsta}).status_code == 409, \
        "en stängd länk ger inget brev"
    forsta = forsta_kod
    # Ny länk under Länken till handlingarna: den nya länken visas en gång i rutan som kommer tillbaka.
    s = _soup(client, f"/begaran/{bid}")
    assert forsta.rsplit("/", 1)[1] not in str(s)
    form = s.select_one("#lankar").find("form", attrs={"hx-post": f"/api/begaran/{bid}/ny-lank"})
    r = htmx_post(client, str(s), form)
    assert r.status_code == 200
    andra = BeautifulSoup(r.text, "html.parser").select_one("#lankar #ny-lank-falt")["value"]
    assert andra != forsta and "Hämtad 0 av 3" in BeautifulSoup(r.text, "html.parser").get_text(" ", strip=True)
    client.cookies.clear()
    assert client.get(forsta.replace("http://testserver", "")).status_code == 410, "den gamla länken är stängd"
    assert client.get(andra.replace("http://testserver", "")).status_code == 200
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/begaran/{bid}/aterkalla").status_code == 200
    client.cookies.clear()
    assert client.get(andra.replace("http://testserver", "")).status_code == 410


def test_bara_registratorn_och_beslutsfattaren_skickar(env):
    client, db = env
    bid = _beslutad(client, db)
    logga_in(client, "REVISOR")
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": "x"}).status_code == 403
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": ""}).status_code == 400
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": "x", "max_antal": "9"}).status_code == 400


def test_inloggad_kan_ocksa_hamta(env):
    """En inloggad webbläsare har cookies. Hämtningen är ingen ändring i sessionen och kräver ingen CSRF-kod."""
    client, db = env
    bid = _beslutad(client, db)
    logga_in(client, "ADMIN")
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST' WHERE id = ?", bid)
    lank = _post(client, f"/api/begaran/{bid}/skicka", {"text": "[länken läggs in här]"}).json()["lank"]
    assert client.post(lank.replace("http://testserver", "")).status_code == 200


def test_avgiften_och_swish_star_i_svaret(env):
    """Beslut av användaren 2026-09-26: avgiften fylls i av sig själv, och den betalas med Swish.
    Uppdaterad 2026-12-14 (K1, 2 § förordning 2026:1760): elektroniskt utlämnande kostar bara för skannade pappershandlingar."""
    client, db = env
    _satt(db, "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('avgift_kopia_kr_per_sida', '5')")
    _satt(db, "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('avgift_fri_sidor', '0')")
    _satt(db, "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('swish_nummer', '123 456 78 90')")
    bid = _beslutad(client, db)
    _satt(db, "UPDATE handling SET kanal = 'SKANNER' WHERE id IN (SELECT handling_id FROM begaran_handling WHERE begaran_id = ?)", bid)
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST', avgift_kr = NULL WHERE id = ?", bid)
    logga_in(client, "ADMIN")
    text = _soup(client, f"/begaran/{bid}").select_one("#svar-text").get_text()
    nr = rader(db, f"SELECT a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = {bid}")
    assert "[avgift" not in text
    assert "kr. Betala med Swish till 123 456 78 90" in text and nr in text.split("Swish")[1]
    assert _post(client, "/api/installningar/uppgifter", {"swish_nummer": "<script>"}).status_code == 400
    assert _post(client, "/api/installningar/uppgifter", {"swish_nummer": "123 45"}).status_code == 200


def test_samma_fil_bara_en_gang(env):
    """Samma fil registrerad som två handlingar ska inte lämnas ut två gånger."""
    client, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    bid = _med_handlingar(db)
    hid = c.execute("SELECT handling_id FROM begaran_handling WHERE begaran_id = ? LIMIT 1", (bid,)).fetchone()[0]
    f = c.execute("SELECT * FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,)).fetchone()
    c.execute("INSERT INTO handling (riktning, allman_status, inkom_at, beskrivning, kanal) "
              "VALUES ('INKOMMEN', 'ALLMAN', '2026-09-01T10:00:00+02:00', 'Kopia av samma fil', 'MEJL')")
    kopia = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    c.execute("INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, skapad_at) "
              "VALUES (?, ?, ?, ?, ?, 'ORIGINAL', ?)", (kopia, f["sha256"], f["mime"], f["storlek"], f["ursprungsnamn"], f["skapad_at"]))
    c.commit()
    logga_in(client, "ADMIN")
    r = _post(client, f"/api/begaran/{bid}/lagg-till", {"handling_ids": str(kopia)})
    assert r.status_code == 400 and "Samma fil finns redan" in r.text


def test_zip_har_unika_och_sakra_filnamn():
    from diarium.utlamning import _sakert_namn, _unikt_namn
    assert _sakert_namn("../../etc/passwd") == "passwd"
    assert _sakert_namn("..\\..\\x.pdf") == "x.pdf"
    upptagna = set()
    assert [_unikt_namn("a.pdf", upptagna) for _ in range(3)] == ["a.pdf", "a-2.pdf", "a-3.pdf"]


def _gor_kanslig(db, bid):
    """Handlingarna i begäran får en sekretessmarkering efter beslutet (utan maskning i det som lämnas ut)."""
    _satt(db, "UPDATE handling SET sekretess_lagrum = '[\"OSL 23:2 st.2\"]' WHERE id IN "
              "(SELECT handling_id FROM begaran_handling WHERE begaran_id = ?)", bid)


def test_lank_spars_och_ny_lank_nekas_nar_begaran_blivit_kanslig(env):
    """En länk som gjordes när allt var offentligt får inte ge sekretessbelagda uppgifter om begäran blir känslig."""
    client, db = env
    bid = _beslutad(client, db)
    logga_in(client, "ADMIN")
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST' WHERE id = ?", bid)
    lank = _post(client, f"/api/begaran/{bid}/skicka", {"text": "Hej! [länken läggs in här]"}).json()["lank"]
    sida = lank.replace("http://testserver", "")
    assert "Ny länk" in _soup(client, f"/begaran/{bid}").select_one("#lankar").get_text()
    _gor_kanslig(db, bid)
    s = _soup(client, f"/begaran/{bid}").select_one("#lankar")
    assert not s.select_one(f"form[hx-post='/api/begaran/{bid}/ny-lank']"), "knappen Ny länk visas inte"
    assert "sekretess" in s.get_text() and "Spärrad" in s.get_text()
    r = _post(client, f"/api/begaran/{bid}/ny-lank", {"max_antal": "3"})
    assert r.status_code == 409 and "sekretess" in r.json()["detail"]
    assert rader(db, "SELECT COUNT(*) FROM utlamning_lank") == 1
    client.cookies.clear()
    assert client.get(sida).status_code == 410
    r = client.post(sida)
    assert r.status_code == 410 and r.headers["content-type"].startswith("text/html")
    assert rader(db, "SELECT antal FROM utlamning_lank") == 0, "ingen hämtning räknades"


def test_generell_expediering_stoppas_for_kanslig_begaran_med_epost(env):
    """Leveranssteget är None för e-post, men en känslig begäran får ändå inte expedieras utan en säker form."""
    client, db = env
    bid = _beslutad(client, db)
    logga_in(client, "ADMIN")
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST' WHERE id = ?", bid)
    # Ändrat medvetet (S5a, docs/plan/2026-11-13_sex_beslut.md): knappen heter Markera som skickad, inte expedierad.
    assert "Markera som skickad" in _soup(client, f"/begaran/{bid}").select_one("#nu").get_text()
    _gor_kanslig(db, bid)
    assert "Markera som skickad" not in _soup(client, f"/begaran/{bid}").select_one("#nu").get_text()
    r = _post(client, f"/api/begaran/{bid}/expediera")
    assert r.status_code == 409 and "e-post går inte" in r.json()["detail"].lower()
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "BESLUTAD"


def test_ensam_pdf_hamtas_direkt_utan_zip(env):
    """P1-IMP-10: När en hämtlänk bara innehåller en enda PDF hämtas den som ren PDF i stället för zip."""
    client, db = env
    _satt(db, "UPDATE installning SET varde = '0' WHERE nyckel = 'avgift_fri_sidor'")
    bid = _med_handlingar(db)
    _satt(db, "UPDATE begaran_handling SET status = 'SEKRETESS', lagrum = 'OSL 23:2 st.2' WHERE begaran_id = ?", bid)
    logga_in(client, "BESLUTSFATTARE")
    from test_ui_flows import KOD
    r_bes = _post(client, f"/api/begaran/{bid}/beslut", {
        "typ": "AVSLAG", "motivering": "Sekretess.", "andra_system": "1", "lagrum_varje_ruta": "1",
        "resten_lamnas_ut": "1", "step_up": KOD["BESLUTSFATTARE"][1]})
    assert r_bes.status_code == 200, r_bes.text
    logga_in(client, "ADMIN")
    r_sk = _post(client, f"/api/begaran/{bid}/skicka", {"text": "Beslut. [länken läggs automatiskt in här]", "max_antal": "2"})
    assert r_sk.status_code == 200, r_sk.text
    token = r_sk.json()["lank"].rsplit("/", 1)[1]
    client.cookies.clear()
    sida = _soup(client, f"/hamta/{token}")
    assert "Ladda ner (PDF)" in sida.get_text()
    r = client.post(f"/hamta/{token}")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")


def test_hamtlankar_sida_forlang_ateraktivera_revisor_och_antal_handlingar(env):
    """Sidan /hamtlankar: visning, förlängning, återaktivering, bara en aktiv länk, T3 för revisor, och lika antal i Sök & Beslut."""
    from test_ui_flows import beslut_url
    client, db = env
    # 1. Handlingar räknas lika i Sök (ärenden) och på sidan Beslut.
    logga_in(client, "BESLUTSFATTARE")
    url_b = beslut_url(db)
    nr_b = rader(db, f"SELECT a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = {int(url_b.rsplit('/', 1)[1])}")
    meta = BeautifulSoup(client.get(url_b).text, "html.parser").select_one(".beslut-huvud").get_text(" ", strip=True)
    rad_s = [tr for tr in BeautifulSoup(client.get(f"/sok?visa=arenden&q={nr_b}").text, "html.parser").select("table tr") if nr_b in tr.get_text()][0]
    antal = int(rad_s.select_one("td.sekrcell").get_text(strip=True))
    assert antal >= 2 and f"{antal} handlingar i ärendet" in meta

    # 2. Revisorn ser inte /hamtlankar (T3).
    logga_in(client, "REVISOR")
    assert client.get("/hamtlankar", follow_redirects=False).status_code in (303, 403)

    # 3. Skapa hämtlänk -> hämta -> inaktiv -> förläng -> spärra >10 -> återkalla -> aktivera igen -> ny länk.
    bid = _beslutad(client, db)
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST', sokande_kontakt = 'Lisa Holm <lisa@example.se>' WHERE id = ?", bid)
    logga_in(client, "ADMIN")
    text = _soup(client, f"/begaran/{bid}").select_one("section#nu").find("form", attrs={"hx-post": f"/api/begaran/{bid}/skicka"}).find("textarea", attrs={"name": "text"}).get_text()
    r_sk = _post(client, f"/api/begaran/{bid}/skicka", {"text": text, "max_antal": "1"})
    assert r_sk.status_code == 200
    lid, lank = rader(db, f"SELECT MAX(id) FROM utlamning_lank WHERE begaran_id = {bid}"), r_sk.json()["lank"]

    kort = _soup(client, "/hamtlankar").select_one(f"#lank-{lid}")
    assert kort and all(w in kort.get_text(" ", strip=True) for w in ("0 av 1", "Aktiv", "dagar kvar", "beslutet"))
    assert kort.find("details") and kort.select_one("summary") and kort.select_one(f"a[href='/begaran/{bid}#lankar']") and kort.select("a[href^='/handlingar/']")
    assert kort.select_one(f"form[hx-post='/api/hamtlankar/{lid}/forlang']")
    client.cookies.clear()
    assert client.post("/hamta/" + lank.rsplit("/", 1)[1], follow_redirects=False).status_code == 200
    logga_in(client, "ADMIN")
    t_in = _soup(client, "/hamtlankar").select_one(f"#lank-{lid}").get_text(" ", strip=True)
    assert "1 av 1" in t_in and "Inaktiv" in t_in and "Alla hämtningar använda" in t_in
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"dagar": "7"}).status_code == 400
    fore = rader(db, f"SELECT giltig_till FROM utlamning_lank WHERE id = {lid}")
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"dagar": "7", "fler": "2"}).status_code == 200
    assert rader(db, f"SELECT max_antal FROM utlamning_lank WHERE id = {lid}") == 3 and rader(db, f"SELECT giltig_till FROM utlamning_lank WHERE id = {lid}") > fore
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'utlamning_lank' AND orsak = 'Hämtlänken förlängd'") == 1
    assert "Aktiv" in _soup(client, "/hamtlankar").select_one(f"#lank-{lid} summary").get_text()
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {}).status_code == 400 and _post(client, f"/api/hamtlankar/{lid}/forlang", {"dagar": "365"}).status_code == 400
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"fler": "3"}).status_code == 200 and _post(client, f"/api/hamtlankar/{lid}/forlang", {"fler": "3"}).status_code == 200
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"fler": "3"}).status_code == 400 and _post(client, "/api/hamtlankar/99999/forlang", {"dagar": "7"}).status_code == 404
    assert _soup(client, "/").select_one("a[href='/hamtlankar']")
    assert _post(client, f"/api/begaran/{bid}/aterkalla").status_code == 200
    s_st = _soup(client, "/hamtlankar")
    assert "Inaktiv" in s_st.select_one(f"#lank-{lid} summary").get_text() and "inaktiva" in s_st.select_one(".lank-statistik").get_text()
    assert s_st.select_one(f"#lank-{lid} button[type=submit]").get_text(strip=True) == "Aktivera igen"
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"dagar": "7"}).status_code == 200 and rader(db, f"SELECT aterkallad_at FROM utlamning_lank WHERE id = {lid}") is None
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE orsak = 'Hämtlänken aktiverad igen'") == 1
    assert _post(client, f"/api/begaran/{bid}/ny-lank", {"max_antal": "1"}).status_code == 200
    assert rader(db, f"SELECT COUNT(*) FROM utlamning_lank WHERE begaran_id = {bid} AND aterkallad_at IS NULL") == 1
    assert _soup(client, "/hamtlankar").select_one(f"#lank-{lid} form")["hx-confirm"]
    assert _post(client, f"/api/hamtlankar/{lid}/forlang", {"dagar": "7"}).status_code == 200
    assert rader(db, f"SELECT id FROM utlamning_lank WHERE begaran_id = {bid} AND aterkallad_at IS NULL") == lid


def test_lankens_kod_sparas_bara_som_hash_och_gamla_lankar_fungerar(env, tmp_path):
    """Säkerhetsgranskningen pass 03, punkt 95: en kopia av databasen ska inte ge länkar som fungerar. Länkar som
    gjordes före ändringen räknas om en gång och fungerar som förut. Hämtlänkar visar inte heller länken."""
    from diarium import db as dbm
    client, db = env
    bid = _beslutad(client, db)
    logga_in(client, "ADMIN")
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST' WHERE id = ?", bid)
    token = _post(client, f"/api/begaran/{bid}/skicka", {"text": "[länken läggs in här]"}).json()["lank"].rsplit("/", 1)[1]
    assert rader(db, f"SELECT token FROM utlamning_lank WHERE begaran_id = {bid}") == hashlib.sha256(token.encode()).hexdigest()
    sida = client.get("/hamtlankar").text
    assert token not in sida and "/hamta/" not in sida, "Hämtlänkar visar inte länken"

    # En länk från före ändringen: koden står i klartext. Migreringen räknar om den.
    _satt(db, "UPDATE utlamning_lank SET token = 'gammal-kod-i-klartext' WHERE begaran_id = ?", bid)
    c = dbm.connect(db)
    dbm.init_db(c)
    c.close()
    assert rader(db, f"SELECT token FROM utlamning_lank WHERE begaran_id = {bid}") == \
        hashlib.sha256(b"gammal-kod-i-klartext").hexdigest()
    client.cookies.clear()
    assert client.get("/hamta/gammal-kod-i-klartext").status_code == 200, "den gamla länken fungerar"
    assert client.get(f"/hamta/{hashlib.sha256(b'gammal-kod-i-klartext').hexdigest()}").status_code == 410, \
        "hashen själv är ingen länk"


def test_bara_registratorn_och_beslutsfattaren_gor_ny_lank_eller_brev(env):
    client, db = env
    bid = _beslutad(client, db)
    logga_in(client, "ADMIN")
    _satt(db, "UPDATE begaran SET onskad_form = 'PAPPER' WHERE id = ?", bid)
    lank = _post(client, f"/api/begaran/{bid}/skicka", {"text": "Hej! [länken läggs in här]"}).json()["lank"]
    client.cookies.clear()
    logga_in(client, "REVISOR")
    assert _post(client, f"/api/begaran/{bid}/ny-lank", {"visa": "svar"}).status_code == 403
    assert _post(client, f"/api/begaran/{bid}/brev.pdf", {"lank": lank}).status_code == 403
    assert lank.rsplit("/", 1)[1] not in client.get(f"/begaran/{bid}").text
