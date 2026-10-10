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
