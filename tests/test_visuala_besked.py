"""Visuella brister från testrundan 2026-10-21 (FL2): en begäran utan handlingar ska tala om
beslutet, inte om handlingar som inte finns. Nya tester i ny fil; test_guide.py är grind."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _besluta(c, bid, typ="AVSLAG"):
    """Fattar ett beslut på begäran, som i flödet: begäran blir BESLUTAD och beslutet sparas på ärendet."""
    arende_id = c.execute("SELECT arende_id FROM begaran WHERE id = ?", (bid,)).fetchone()[0]
    bo = c.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1").fetchone()[0]
    c.execute("UPDATE begaran SET status = 'BESLUTAD' WHERE id = ?", (bid,))
    c.execute("INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) "
              "VALUES (?, ?, ?, '2026-10-21T08:00:00')", (arende_id, typ, str(bo)))
    c.commit()
    return c.execute("SELECT MAX(id) FROM beslut").fetchone()[0]


def test_idag_talar_inte_om_handlingar_som_inte_finns(env):
    """Punkten under 4. Skicka ska bara säga "och handlingarna" när något dokument följer med."""
    client, db = env
    from diarium.guide import att_gora
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    med = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                    "AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) ORDER BY b.id").fetchone()[0]
    utan = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                     "AND b.id != ? ORDER BY b.id", (med,)).fetchone()[0]
    c.execute("DELETE FROM begaran_handling WHERE begaran_id = ?", (utan,))
    c.commit()
    for bid in (med, utan):
        _besluta(c, bid)
    admin = dict(c.execute("SELECT id, roll FROM anvandare WHERE roll = 'ADMIN' ORDER BY id").fetchone())
    skicka = {p["url"]: p["text"] for p in att_gora(c, admin) if p["fas"] == "skicka"}
    # Ändrat medvetet (UX-svepet 2026-11-13): "markera som expedierad" fanns inte som knapp. Texten säger nu samma
    # sak som steget Skicka: skicka till personen.
    assert "skicka beslutet till personen" in skicka[f"/begaran/{utan}"]
    assert "handlingarna" not in skicka[f"/begaran/{utan}"], "beslutet har inga handlingar att skicka"
    assert "skicka beslutet och handlingarna till personen" in skicka[f"/begaran/{med}"]

    logga_in(client, "ADMIN")
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    rad = soup.select_one(f'#fas-skicka a[href="/begaran/{utan}"]')
    assert rad is not None, "begäran ska stå under 4. Skicka på Idag"
    text = rad.get_text(" ", strip=True)
    assert "skicka beslutet till personen" in text
    assert "handlingarna" not in text
    assert soup.select_one(f'#fas-skicka a[href="/begaran/{med}"]').get_text(" ", strip=True).endswith(
        "skicka beslutet och handlingarna till personen")


def test_lanken_till_beslutet_nar_begaran_saknar_handlingar(env):
    """Länkrubriken ska beskriva det länken faktiskt innehåller: beslutet, när inga handlingar finns."""
    client, db = env
    from diarium import utlamning
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                    "ORDER BY b.id DESC").fetchone()[0]
    c.execute("DELETE FROM begaran_handling WHERE begaran_id = ?", (bid,))
    c.commit()
    beslut_id = _besluta(c, bid)
    admin_id = c.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id").fetchone()[0]
    c.execute("UPDATE begaran SET status = 'EXPEDIERAD', expedierad_at = '2026-10-21T08:30:00' WHERE id = ?", (bid,))
    c.commit()
    utlamning.skapa_lank(c, bid, beslut_id, admin_id)
    c.commit()

    logga_in(client, "ADMIN")
    soup = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    rubrik = soup.select_one("#lankar h3")
    assert rubrik is not None, "länken ska visas på en expedierad begäran"
    assert rubrik.get_text(" ", strip=True) == "Länken till beslutet"


def test_inga_handlingar_oppnas_nar_ai_stodet_har_letat(env):
    """Fältet Var har du letat? är förifyllt med AI-stödets sökning. Svaret som redan är sparat öppnar rutan.

    Ändrat medvetet (2026-11-12, docs/plan/2026-11-12_samla_handlingar_ux.md, regel U1): förut skulle rutan vara öppen
    så fort AI-stödet hade sökt. Användaren 2026-11-12 tyckte att sidan inte visade vad man ska göra nu: den öppna rutan
    fick undantaget "inga handlingar" att se ut som huvudvägen. Nu är rutan stängd tills man väljer den eller har
    sparat ett svar. Fältet är fortfarande förifyllt."""
    client, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    b = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                  "AND b.ai_forslag_at IS NOT NULL ORDER BY b.id DESC").fetchone()
    assert b is not None, "seed har en TF-begäran som AI-stödet har letat i"
    bid = b[0]
    c.execute("DELETE FROM begaran_handling WHERE begaran_id = ?", (bid,))
    c.commit()

    logga_in(client, "ADMIN")
    soup = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    ruta = soup.select_one("details#inga-handlingar")
    assert ruta is not None and not ruta.has_attr("open"), "rutan är stängd tills man väljer den (regel U1)"
    letat = soup.select_one("details#inga-handlingar textarea#inga-sokta")
    assert "diariet" in letat.get_text(), "fältet Var har du letat? ska vara förifyllt med AI-stödets sökning"

    # Svaret sparat (som förut): rutan ska fortfarande vara öppen.
    c.execute("UPDATE begaran SET svar_utkast = 'Vi har sökt men inte hittat något.', ai_forslag_at = NULL WHERE id = ?",
              (bid,))
    c.commit()
    soup = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    ruta = soup.select_one("details#inga-handlingar")
    assert ruta is not None and ruta.has_attr("open"), "sparat svar ska fortfarande öppna rutan"


def test_kvittot_lovar_inte_text_och_lank_som_inte_visas(env):
    """FL4 steg 15: på vägen "inga personuppgifter finns" visas varken svarstexten eller någon länk.
    Kvittot ska beskriva det som händer, men panelen "Skicka svaret själv" ska behålla sin text."""
    client, db = env
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' "
                    "AND b.status = 'NY' AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) "
                    "ORDER BY b.id").fetchone()[0]
    # Registratorn letar och sparar svaret utan beslut (vägen "Inga personuppgifter finns").
    logga_in(client, "ADMIN")
    r = client.post(f"/api/begaran/{bid}/inga-handlingar",
                    data={"sokta": "Diariet och elevregistret", "svar": "Vi har inga personuppgifter om dig."},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    # Den som får besluta kontrollerar och skickar svaret.
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    r = client.post(f"/api/begaran/{bid}/skicka", data={"text": "Vi har inga personuppgifter om dig."},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    vart = r.headers["HX-Redirect"]
    # Ändrat medvetet (användaren 2026-11-14): förut visades inte svaret på den här vägen, och den som avslutade utan
    # att ha skickat hittade det inte. Nu står texten på sidan (utan länk: det finns inget beslut), och kvittot säger det.
    assert vart == f"/begaran/{bid}?klart=sparat-avslutat#skicka-sjalv"
    sida = BeautifulSoup(client.get(vart.split("#")[0]).text, "html.parser")
    kvitto = sida.select_one(".notis.klar")
    assert kvitto is not None, "kvittot ska synas på sidan"
    assert kvitto.get_text(" ", strip=True) == ("Svaret är sparat i ärendet, och begäran är avslutad. "
                                                "Skicka nu svaret till personen. Texten står nedan.")
    assert "Texten och länken" not in sida.get_text()
    panel = sida.select_one("#skicka-sjalv")
    assert panel is not None and "Vi har inga personuppgifter om dig." in panel.select_one("textarea#svar-sjalv").get_text()
    assert "länken fungerar" not in panel.get_text(), "ingen länk utan beslut"

    # Med beslut renderas panelen "Skicka svaret själv": där står texten och länken kvar i kvittot.
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                    "ORDER BY b.id DESC").fetchone()[0]
    c.execute("DELETE FROM begaran_handling WHERE begaran_id = ?", (bid,))
    c.commit()
    _besluta(c, bid)
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r = client.post(f"/api/begaran/{bid}/skicka", data={"text": "Här är beslutet."},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    vart = r.headers["HX-Redirect"]
    assert vart == f"/begaran/{bid}?klart=sparat#skicka-sjalv"
    sida = BeautifulSoup(client.get(vart).text, "html.parser")
    # Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 95): länken sparas inte i klartext och visas bara en gång,
    # när registratorn klickar Visa svaret med länken. Kvittot lovade "Texten och länken står nedan" fast de inte stod
    # där. Nu säger kvittot vad man ska klicka, och texten med länken kommer i svaret på klicket.
    assert "Klicka Visa svaret med länken nedan." in sida.select_one(".notis.klar").get_text(" ", strip=True)
    panel = sida.select_one("#skicka-sjalv")
    assert panel is not None and "Visa svaret med länken" in panel.get_text(" ")
    r = client.post(f"/api/begaran/{bid}/ny-lank", data={"visa": "svar"}, headers=_h(client))
    assert r.status_code == 200, r.text
    panel = BeautifulSoup(r.text, "html.parser").select_one("#skicka-sjalv")
    assert panel is not None and "Här är beslutet." in panel.select_one("textarea#svar-sjalv").get_text()
