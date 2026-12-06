"""Gå tillbaka ett steg i en begäran (användaren 2026-10-08): Pröva -> Samla handlingar -> Ta emot.
Efter beslutet går det inte: då görs en omprövning."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _post(client, url, data):
    return client.post(url, data=data, headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"},
                       follow_redirects=False)


def _ny(client, db):
    r = _post(client, "/api/begaran", {"text": "Protokollen från januari", "kanal": "TELEFON", "typ": "TF"})
    assert r.status_code == 200, r.text
    return rader(db, "SELECT MAX(id) FROM begaran")


def test_andra_registreringen(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _ny(client, db)
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE begaran SET ai_forslag_at = '2026-10-08T10:00:00+02:00', ai_sokord = '[\"protokoll\"]' "
                  "WHERE id = ?", (bid,))
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    form = s.select_one("details#registrering form")
    assert form and form["hx-post"] == f"/api/begaran/{bid}/registrering"
    assert form.select_one("textarea[name=text]").get_text() == "Protokollen från januari"
    r = _post(client, f"/api/begaran/{bid}/registrering",
              {"text": "Protokollen från februari", "kanal": "BREV", "typ": "GDPR", "mottagen_at": "2026-10-05T09:30"})
    assert r.status_code == 200 and r.headers.get("HX-Refresh") == "true", r.text
    rad = c.execute("SELECT b.begaran_text, b.kanal, b.mottagen_at, b.tidsmal_at, b.ai_forslag_at, a.typ "
                    "FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = ?", (bid,)).fetchone()
    assert rad[0] == "Protokollen från februari" and rad[1] == "BREV" and rad[2].startswith("2026-10-05T09:30")
    assert rad[3].startswith("2026-11-05"), "GDPR: en månad från när begäran kom in"
    assert rad[4] is None, "ny text: AI-stödet söker igen"
    assert rad[5] == "BEGARAN_GDPR"
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'begaran' AND rad_id = ? "
                     "AND orsak = 'Registreringen ändrad'", (str(bid),)).fetchone()[0] == 1
    # Fel värden ger ett fel vid fältet, inte en ändring.
    assert _post(client, f"/api/begaran/{bid}/registrering",
                 {"text": "x", "kanal": "FAX", "typ": "TF", "mottagen_at": "2026-10-05T09:30"}).status_code == 400
    assert _post(client, f"/api/begaran/{bid}/registrering",
                 {"text": "x", "kanal": "BREV", "typ": "TF", "mottagen_at": "2999-01-01T09:30"}).status_code == 400
    # Efter beslutet går det inte.
    with c:
        c.execute("UPDATE begaran SET status = 'BESLUTAD' WHERE id = ?", (bid,))
    assert _post(client, f"/api/begaran/{bid}/registrering",
                 {"text": "x", "kanal": "BREV", "typ": "TF", "mottagen_at": "2026-10-05T09:30"}).status_code == 409
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert not s.select_one("details#registrering") and "omprövning" in s.select_one(".tillbaka-rad").get_text()
    c.close()


def test_tillbaka_fran_prova_till_samla(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = rader(db, "SELECT b.id FROM begaran b WHERE b.status = 'NY' AND EXISTS "
                    "(SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) LIMIT 1")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE begaran SET sokning_intygad_at = '2026-10-08T10:00:00+02:00', sokning_platser = '[\"Papper\"]' "
                  "WHERE id = ?", (bid,))
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    knapp = s.select_one(f".tillbaka-rad form[hx-post='/api/begaran/{bid}/tillbaka']")
    assert knapp and not s.select_one("details#registrering"), "ett steg i taget"
    r = _post(client, f"/api/begaran/{bid}/tillbaka", {})
    assert r.status_code == 200 and r.headers.get("HX-Redirect") == f"/begaran/{bid}#nu"
    assert c.execute("SELECT sokning_intygad_at, tilldelad_id FROM begaran WHERE id = ?", (bid,)).fetchone() == (None, None)
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert s.select_one("section#nu")["data-steg"] == "samla" and s.select_one("details#registrering")
    c.close()


def test_beslutsfattaren_skickar_tillbaka_med_skal(env):
    """Rektorn ser på Beslut att förslaget inte stämmer och skickar tillbaka det med ett skäl. Registratorn som
    samlade listan får begäran tillbaka, med en notis, och skälet står överst på begäran (användaren 2026-10-09)."""
    client, db = env
    c = sqlite3.connect(db)
    logga_in(client, "ADMIN")
    rita = c.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1").fetchone()[0]
    bid = rader(db, "SELECT b.id FROM begaran b WHERE b.status = 'NY' AND EXISTS "
                    "(SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) LIMIT 1")
    with c:
        c.execute("UPDATE begaran SET sokning_intygad_at = '2026-10-08T10:00:00+02:00', sokning_intygad_av = ?, "
                  "sokning_platser = '[\"Papper\"]' WHERE id = ?", (rita, bid))
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get(f"/beslut/{bid}").text, "html.parser")
    # Tydligt att handlingar kan tas bort och att begäran kan skickas tillbaka.
    assert s.select_one(f"form.ta-bort-handling[hx-post='/api/begaran/{bid}/ta-bort']")
    assert s.select_one(f"#tillbaka-{bid} form[hx-post='/api/begaran/{bid}/tillbaka'] textarea[name=skal]")
    assert "samlade listan" in s.select_one(f"#tillbaka-{bid}").get_text()
    lank = s.select_one(f"a[href^='/begaran/{bid}?fran_sida=beslut']")
    assert lank, "länken till begäran"
    r = _post(client, f"/api/begaran/{bid}/tillbaka", {"skal": "Utredningen hör inte till begäran."})
    assert r.status_code == 200, r.text
    assert c.execute("SELECT tilldelad_id, tillbaka_skal FROM begaran WHERE id = ?", (bid,)).fetchone() == \
        (rita, "Utredningen hör inte till begäran.")
    assert c.execute("SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND skal LIKE '%Utredningen hör inte%'",
                     (rita,)).fetchone()[0] == 1
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert "Utredningen hör inte till begäran." in s.select_one("#tillbaka-notis").get_text()
    assert s.select_one("section#nu")["data-steg"] == "samla"
    c.close()


def test_fran_beslut_listar_inte_hela_diariet(env):
    """Länken från Beslut till begäran gav förut ?fran=beslut, som söklistan läste som ett datumfilter: hela
    diariet listades (användaren 2026-10-09)."""
    client, db = env
    logga_in(client, "ADMIN")
    bid = rader(db, "SELECT id FROM begaran WHERE status = 'NY' LIMIT 1")
    for url in (f"/begaran/{bid}?fran=beslut#sok", f"/begaran/{bid}?fran_sida=beslut#sok"):
        s = BeautifulSoup(client.get(url).text, "html.parser")
        assert not s.select_one("table.traffar"), url
    s = BeautifulSoup(client.get(f"/begaran/{bid}?fran_sida=beslut").text, "html.parser")
    assert s.select_one(f"a[href='/beslut/{bid}']")


def test_avslutad_begaran_visar_svaret_och_revisorn_ser_det_inte(env):
    """Tidigare test_begaran_svaret_finns.py: avslutad begäran visar svarspanelen för ADMIN, men inte för REVISOR (T3)."""
    client, db = env
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' "
                    "AND b.status = 'NY' AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) "
                    "ORDER BY b.id").fetchone()[0]
    c.close()
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/begaran/{bid}/inga-handlingar",
                 {"sokta": "Diariet", "svar": "Vi har inga personuppgifter om dig."}).status_code == 200
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": "Vi har inga personuppgifter om dig."}).status_code == 200
    hid = rader(db, f"SELECT svar_handling_id FROM begaran WHERE id = {bid}")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    nu = s.select_one("#nu")
    assert "Begäran är avslutad" in nu.get_text(" ")
    assert nu.select_one(f'#svaret a[href="/handlingar/{hid}"]').get_text(strip=True) == "öppna svaret"
    panel = nu.select_one("#skicka-sjalv")
    assert panel and "Vi har inga personuppgifter om dig." in panel.select_one("textarea").get_text()
    assert panel.select_one("button[data-kopiera='svar-sjalv']") and panel.select_one("a[href$='/brev.pdf']")
    assert "Har du redan skickat det på ett annat sätt" in panel.get_text(" ")
    assert "Svar på begäran om registerutdrag" in BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").get_text(" ")
    client.cookies.clear()
    logga_in(client, "REVISOR")
    r_rev = client.get(f"/begaran/{bid}")
    if r_rev.status_code == 200:
        assert not BeautifulSoup(r_rev.text, "html.parser").select_one("#skicka-sjalv")
    else:
        assert r_rev.status_code in (403, 404)


def test_tilldelning_och_idag_for_beslutsfattare_och_registrator(env):
    """Tidigare test_begaran_tilldelning.py + test_idag_beslutsfattare_begaran.py (K5, L6, M3, T3)."""
    import re
    client, db = env
    c = sqlite3.connect(db)
    bo = c.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1").fetchone()[0]
    rita = c.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1").fetchone()[0]
    utan = c.execute("SELECT b.id FROM begaran b WHERE b.status = 'NY' AND b.tilldelad_id IS NULL AND b.ingar_av IS NULL "
                     "AND b.sokning_intygad_at IS NULL AND NOT EXISTS (SELECT 1 FROM begaran_handling bh "
                     "WHERE bh.begaran_id = b.id) ORDER BY b.id LIMIT 1").fetchone()[0]
    med = c.execute("SELECT b.id FROM begaran b WHERE b.status = 'NY' AND b.tilldelad_id IS NULL AND b.ingar_av IS NULL "
                    "AND b.sokning_intygad_at IS NULL AND EXISTS (SELECT 1 FROM begaran_handling bh "
                    "WHERE bh.begaran_id = b.id) ORDER BY b.id LIMIT 1").fetchone()[0]
    c.close()

    def vantar(bid_):
        ruta = BeautifulSoup(client.get("/").text, "html.parser").select_one("#att-gora")
        assert ruta is not None
        return any(re.match(rf"^/(begaran|beslut)/{bid_}(#|$)", a.get("href", "")) for a in ruta.select("a[href]"))

    # L6: ny begäran utan ansvarig väntar bara hos registratorn, inte hos beslutsfattaren.
    logga_in(client, "BESLUTSFATTARE")
    assert not vantar(utan) and not vantar(med)
    logga_in(client, "ADMIN")
    assert vantar(utan) and vantar(med)

    # K5: flyttad till Rita -> inte hos Bo; flyttad till Bo -> hos Bo; tillbaka till Rita -> bara hos Rita.
    assert _post(client, f"/api/begaran/{utan}/kommentar", {"text": "Jag tar den här.", "tilldela": str(rita)}).status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    assert not vantar(utan)
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/begaran/{utan}/kommentar", {"text": "Kan du ta hand om den här?", "tilldela": str(bo)}).status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    assert vantar(utan)
    assert _post(client, f"/api/begaran/{utan}/kommentar", {"text": "Ta tillbaka den.", "tilldela": str(rita)}).status_code == 200
    assert not vantar(utan)
    logga_in(client, "ADMIN")
    assert vantar(utan)

    # M3: offentlig lista intygad för prövning -> registratorn lämnar ut själv, inte beslutsfattaren.
    assert _post(client, f"/api/begaran/{med}/kommentar", {"text": "Jag samlar listan.", "tilldela": str(rita)}).status_code == 200
    assert _post(client, f"/api/begaran/{med}/till-provning",
                 {"sokt_i": "E-post", "sokning_intyg": "1", "beslutsfattare": ""}).status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    assert not vantar(med)
    logga_in(client, "ADMIN")
    assert vantar(med)
    # T3: revisorn har inga begäranden i Väntar på dig.
    logga_in(client, "REVISOR")
    assert not BeautifulSoup(client.get("/").text, "html.parser").select("#att-gora a[href^='/begaran/'], #att-gora a[href^='/beslut/']")


def test_diarieutdrag_i_begaran(env):
    """Tidigare test_diarieutdrag_begaran.py: hela diariet som utdrag i begäran + AI-sekretesskö."""
    from diarium.db import logg
    client, db = env
    logga_in(client, "ADMIN")
    bid = rader(db, "SELECT MIN(b.id) FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.status = 'NY' AND a.typ != 'BEGARAN_GDPR'")
    assert "Vill personen ha hela diariet?" in client.get(f"/begaran/{bid}").text
    r = _post(client, f"/api/begaran/{bid}/diarieutdrag", {})
    assert r.status_code == 200, r.text
    hid = r.json()["handling_id"]
    assert rader(db, f"SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = {bid} AND handling_id = {hid}") == 1
    assert rader(db, f"SELECT riktning FROM handling WHERE id = {hid}") == "UPPRATTAD"
    text = rader(db, f"SELECT extraherad_text FROM fil WHERE handling_id = {hid} AND roll = 'ORIGINAL'") or ""
    dold = rader(db, "SELECT avsandare FROM handling WHERE sekretess_falt LIKE '%avsandare%' AND avsandare != '' "
                     "AND allman_status != 'EJ_ALLMAN' AND gallrad_at IS NULL LIMIT 1")
    if dold and text:
        assert "[sekretess]" in text and dold not in text
    r2 = _post(client, f"/api/begaran/{bid}/diarieutdrag", {"fran": "2026-01-01"})
    assert r2.status_code == 200, r2.text
    assert rader(db, f"SELECT COUNT(*) FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
                     f"WHERE bh.begaran_id = {bid} AND h.beskrivning LIKE 'Diarieutdrag%'") == 1
    vantar = rader(db, "SELECT COUNT(*) FROM handling WHERE sekretess_ai_begard_at IS NOT NULL")
    assert r2.json()["oklar"] == vantar
    sida = client.get(f"/begaran/{bid}").text
    assert "Uppdatera diarieutdraget" in sida and "handlingar om barnet" not in sida
    if vantar:
        assert f"kontrollerar om fler uppgifter ska döljas i {vantar} handlingar" in sida
    c = sqlite3.connect(db)
    c.execute("UPDATE handling SET sekretess_ai_begard_at = NULL")
    logg(c, "AI", "UPDATE", "handling", 1, efter='{"sekretess_falt": ["avsandare"]}')
    c.commit()
    c.close()
    assert "AI-stödet är klart. Klicka" in client.get(f"/begaran/{bid}").text


def test_ingen_begaran(env):
    """Tidigare test_ingen_begaran.py: felaktig begäran makuleras och handlingen frikopplas."""
    from diarium.db import connect
    from diarium.service import begaran_skapa, makulera_hinder
    client, db = env
    logga_in(client, "ADMIN")
    c = connect(db)
    hid = c.execute("INSERT INTO handling (riktning, allman_status, upprattad_at, beskrivning) VALUES "
                    "('UPPRATTAD', 'ALLMAN', '2027-02-01T10:00:00+01:00', 'Samtal med vårdnadshavare')").lastrowid
    c.commit()
    bid, aid = begaran_skapa(c, kalla_handling_id=hid, text="Tjänsteanteckning", kanal="TELEFON", typ="TF")
    assert makulera_hinder(c, hid)
    c.close()
    assert BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").select_one(f"a[href='/begaran/{bid}#ingen-begaran']")
    assert BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("details#ingen-begaran form button.fara")
    assert _post(client, f"/api/begaran/{bid}/ingen-begaran", {"skal": ""}).status_code == 400
    r = _post(client, f"/api/begaran/{bid}/ingen-begaran", {"skal": "Ett samtal, ingen begäran"})
    assert r.status_code == 200 and r.headers["HX-Redirect"] == f"/handlingar/{hid}"
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "MAKULERAD"
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "AVSLUTAD"
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") is None
    c2 = connect(db)
    assert makulera_hinder(c2, hid) is None
    c2.close()
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert s.select_one("#ingen-begaran-klar") and not s.select_one("details#ingen-begaran")
    assert _post(client, f"/api/begaran/{bid}/ingen-begaran", {"skal": "igen igen"}).status_code == 400
