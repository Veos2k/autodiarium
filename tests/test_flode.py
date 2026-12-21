"""Gate (senior): arbetet går automatiskt vidare till nästa steg. Varje begäran och handling visar överst vad som
är nästa steg. Efter varje steg kommer man till nästa steg, och efter sista steget till nästa sak i listan Att göra.
”Fortsätt senare” leder alltid tillbaka till Idag, och det som inte är klart står kvar i Att göra nu.
Ändra inte den här filen. Gör koden rätt i stället.
Undantag, ändrat av användaren 2026-11-14 (docs/plan/2026-11-14_utseende.md, U9–U10): efter Spara och godkänn på en
handling kommer man tillbaka till listan Att granska på Idag, inte till nästa handling. Listan är nästa steg.
"""
import sqlite3
from urllib.parse import urlencode

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import KOD, env, htmx_post, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"), "Content-Type": "application/x-www-form-urlencoded"}


def _post(client, url, data=None):
    return client.post(url, content=urlencode(data or {}, doseq=True), headers=_h(client), follow_redirects=False)


def _soup(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def _id(db, roll):
    return rader(db, f"SELECT id FROM anvandare WHERE roll = '{roll}' ORDER BY id LIMIT 1")


def _med_handlingar(db):
    return rader(db, "SELECT MIN(b.id) FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.status = 'NY' "
                     "AND a.typ IS NOT 'GDPR' AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")


def _utan_handlingar(db):
    return rader(db, "SELECT MIN(b.id) FROM begaran b WHERE b.status = 'NY' "
                     "AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")


def _ogranskade(db):
    """Ogranskade handlingar. Ändrat medvetet (2026-11-09): godkännande utan process varnar nu och kräver ett eget val
    (api.handling_spara), så de här flödestesterna ger handlingarna en process först: det är flödet mellan handlingar
    som testas, inte processvalet."""
    c = sqlite3.connect(db)
    c.execute("UPDATE handling SET process_kod = COALESCE(process_kod, '9.9') "
              "WHERE granskad_av IS NULL AND gallrad_at IS NULL")
    c.commit()
    return [r[0] for r in c.execute("SELECT id FROM handling WHERE granskad_av IS NULL AND allman_status IS NOT 'EJ_ALLMAN' "
                                    "AND gallrad_at IS NULL ORDER BY id")]


def _aktivt_steg(soup):
    li = soup.select_one("ol.steg li.aktiv")
    return li.get_text(" ", strip=True) if li else None


def test_nasta_steg_overst_pa_begaran(env):
    client, db = env
    logga_in(client, "ADMIN")
    tom, full = _utan_handlingar(db), _med_handlingar(db)
    s = _soup(client, f"/begaran/{tom}")
    nu = s.select_one("section#nu")
    assert nu and nu["data-steg"] == "samla" and "Samla handlingar" in _aktivt_steg(s)
    assert not nu.find(attrs={"hx-post": f"/api/begaran/{tom}/till-provning"}), "tom lista kan inte gå till prövning"
    assert nu.find("a", href="/") and "Fortsätt senare" in nu.get_text()
    # Rita får inte besluta: hon väljer vem som ska pröva.
    nu = _soup(client, f"/begaran/{full}").select_one("section#nu")
    intyg = nu.select_one("form#sok-intyg")
    assert intyg and intyg["hx-post"] == f"/api/begaran/{full}/till-provning" and intyg.find("button"), "en person kan göra hela flödet"
    assert intyg.select("input[name=sokt_i]") and intyg.select_one("input[name=sokning_intyg]"), "den som samlade intygar sökningen"
    form = nu.find("form", attrs={"hx-post": f"/api/begaran/{full}/till-provning", "hx-include": "#sok-intyg"})
    assert form and nu["data-steg"] == "samla" and form.find_parent("details"), "någon annan prövar: ett val"
    val = [o.get("value") for o in form.select("select[name=beslutsfattare] option") if o.get("value")]
    assert str(_id(db, "BESLUTSFATTARE")) in val and str(_id(db, "ADMIN")) not in val
    # Bo får besluta: för honom är steget att pröva.
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    s = _soup(client, f"/begaran/{full}")
    nu = s.select_one("section#nu")
    assert nu["data-steg"] == "prova" and nu.find("a", href=f"/beslut/{full}")
    assert "Pröva och besluta" in _aktivt_steg(s)
    # Revisorn ser bara loggen, inte begäran.
    client.cookies.clear()
    logga_in(client, "REVISOR")
    assert client.get(f"/begaran/{full}", follow_redirects=False).status_code in (303, 403)


def test_listan_klar_till_provning(env):
    client, db = env
    tom, full, bo = _utan_handlingar(db), _med_handlingar(db), _id(db, "BESLUTSFATTARE")
    logga_in(client, "REVISOR")
    assert _post(client, f"/api/begaran/{full}/till-provning", {"beslutsfattare": bo}).status_code == 403
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/begaran/{tom}/till-provning", {"beslutsfattare": bo}).status_code == 400
    # Sökintyget (beslut av användaren 2026-12-15): kryssrutor för andra system är frivilliga (bara diariet räcker),
    # medan intygsrutan (sokning_intyg) krävs och visar felet vid fältet.
    r = _post(client, f"/api/begaran/{full}/till-provning", {})
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "sokning_intyg"
    r = _post(client, f"/api/begaran/{full}/till-provning", {"sokt_i": "E-post"})
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "sokning_intyg"
    # Utan några ikryssade extra system (bara intygsrutan) ska gå igenom utan fel!
    r_bara_diariet = _post(client, f"/api/begaran/{full}/till-provning", {"sokning_intyg": "1"})
    assert r_bara_diariet.status_code == 200 and r_bara_diariet.headers["HX-Redirect"] == f"/beslut/{full}"
    import json as _json
    assert _json.loads(rader(db, f"SELECT sokning_platser FROM begaran WHERE id = {full}")) == []
    assert "bara i diariet" in client.get(f"/beslut/{full}").text
    # Nollställ intyget för att också testa listan med extra system + filtrering av ogiltiga värden.
    import sqlite3 as _sq
    _c = _sq.connect(db); _c.execute("UPDATE begaran SET sokning_intygad_at = NULL, sokning_intygad_av = NULL, sokning_platser = NULL WHERE id = ?", (full,)); _c.commit(); _c.close()
    r = _post(client, f"/api/begaran/{full}/till-provning", {"sokt_i": ["E-post", "Papper", "Hittepå"], "sokt_annat": "Unikum", "sokning_intyg": "1"})
    assert r.status_code == 200 and r.headers["HX-Redirect"] == f"/beslut/{full}", "Rita prövar själv (det offentliga)"
    assert _json.loads(rader(db, f"SELECT sokning_platser FROM begaran WHERE id = {full}")) == ["E-post", "Papper", "Unikum"]
    assert rader(db, f"SELECT sokning_intygad_av FROM begaran WHERE id = {full}") == _id(db, "ADMIN")
    assert rader(db, f"SELECT tilldelad_id FROM begaran WHERE id = {full}") is None
    assert _post(client, f"/api/begaran/{full}/till-provning", {"beslutsfattare": _id(db, "ADMIN")}).status_code == 400
    r = _post(client, f"/api/begaran/{full}/till-provning", {"beslutsfattare": bo})
    assert r.status_code == 200, r.text
    ut = r.headers["HX-Redirect"]
    assert "klart=till-provning" in ut and f"/begaran/{full}" not in ut and f"#b{full}" not in ut
    assert rader(db, f"SELECT tilldelad_id FROM begaran WHERE id = {full}") == bo
    assert "Listan är klar" in rader(db, f"SELECT text FROM begaran_kommentar WHERE begaran_id = {full} ORDER BY id DESC LIMIT 1")
    notis = _soup(client, ut).select_one(".notis.klar")
    assert notis and "väntar nu på beslut" in notis.get_text()
    # Bo får besluta själv: han går direkt till prövningen.
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    r = _post(client, f"/api/begaran/{full}/till-provning", {})
    assert r.status_code == 200 and r.headers["HX-Redirect"] == f"/beslut/{full}"


def test_beslut_leder_till_skicka_och_expediera_till_nasta(env):
    client, db = env
    bid = _med_handlingar(db)
    logga_in(client, "BESLUTSFATTARE")
    html = client.get(f"/beslut/{bid}").text
    el = BeautifulSoup(html, "html.parser").find(attrs={"hx-post": f"/api/begaran/{bid}/beslut"})
    r = htmx_post(client, html, el, kod=KOD["BESLUTSFATTARE"][1])
    assert r.status_code == 200, r.text
    # Ändrat medvetet (beslut av användaren 2026-12-03, BK3 i docs/plan/2026-12-03_beslutsfattare_klar_med_sin_del.md):
    # BESLUTSFATTARE landar överst på "Du är klar med din del" (utan #nu) när registratorn sköter utskicket.
    assert r.headers["HX-Redirect"] == f"/begaran/{bid}?klart=beslut"
    s = _soup(client, f"/begaran/{bid}?klart=beslut")
    assert "Beslutet är fattat" in s.select_one(".notis.klar").get_text()
    nu = s.select_one("section#nu")
    assert nu["data-steg"] == "skicka" and "Skicka" in _aktivt_steg(s)
    assert nu.find(attrs={"hx-post": f"/api/begaran/{bid}/expediera"})
    assert any("/paket" in a["href"] for a in nu.find_all("a", href=True)), "paketet att skicka finns i steget"
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r = _post(client, f"/api/begaran/{bid}/expediera")
    assert r.status_code == 200, r.text
    ut = r.headers["HX-Redirect"]
    assert "klart=expedierad" in ut and f"/begaran/{bid}" not in ut
    # Ändrat medvetet (S5a, docs/plan/2026-11-13_sex_beslut.md): ordet "expedierad" finns inte längre i texterna.
    assert "Svaret är skickat" in _soup(client, ut).select_one(".notis.klar").get_text()
    s = _soup(client, f"/begaran/{bid}")
    assert s.select_one("section#nu")["data-steg"] == "klar"
    assert len(s.select("ol.steg li.klar")) == 4


def test_granska_leder_till_nasta_handling(env):
    client, db = env
    logga_in(client, "ADMIN")
    kvar = _ogranskade(db)
    assert len(kvar) >= 2
    # Ändrat medvetet (beslut av användaren 2026-12-21, docs/plan/2026-12-21_idag_flikar.md, IF6):
    # Att granska (#granska-kort) ligger nu direkt inne i fliken 1 Ta emot (#fas-in) utan duplicerad hopplänk.
    idag = _soup(client, "/")
    assert idag.select_one('#att-gora #fas-in details#granska-kort')
    assert idag.select_one(f'details#granska-kort #att-granska a[href="/handlingar/{kvar[0]}"]')
    s = _soup(client, f"/handlingar/{kvar[0]}")
    assert s.find("a", href="/") and "Fortsätt senare" in s.get_text()
    html = client.get(f"/handlingar/{kvar[0]}").text
    el = BeautifulSoup(html, "html.parser").find(attrs={"hx-post": f"/api/handlingar/{kvar[0]}?godkann=1"})
    r = htmx_post(client, html, el)
    assert r.status_code == 200, r.text
    # Ändrat medvetet (användaren 2026-11-14): efter Spara och godkänn tillbaka till listan på Idag, inte till nästa
    # handling. Den granskade handlingen står inte kvar i listan; nästa gör det.
    assert r.headers["HX-Redirect"] == f"/?klart=granskad&nyss={kvar[0]}#granska-kort"
    efter = _soup(client, r.headers["HX-Redirect"])
    assert "listan med det som är kvar att granska" in efter.select_one(".notis.klar").get_text()
    # Den godkända står kvar en stund som avbockad (U10), inte som en rad att granska.
    assert not efter.select_one(f'#att-granska tr:not([data-nyss-godkand]) a[href="/handlingar/{kvar[0]}"]')
    assert efter.select_one(f'#att-granska a[href="/handlingar/{kvar[1]}"]')
    # Den sista: tillbaka till Idag.
    c = sqlite3.connect(db)
    c.execute("UPDATE handling SET granskad_av = 'x', granskad_at = '2026-01-01' WHERE id IN (%s)"
              % ",".join(str(i) for i in kvar[2:]))
    c.commit()
    html = client.get(f"/handlingar/{kvar[1]}").text
    el = BeautifulSoup(html, "html.parser").find(attrs={"hx-post": f"/api/handlingar/{kvar[1]}?godkann=1"})
    r = htmx_post(client, html, el)
    assert r.headers["HX-Redirect"] == f"/?klart=granskad-alla&nyss={kvar[1]}#granska-kort"
    assert "Alla handlingar är granskade" in _soup(client, "/?klart=granskad-alla").select_one(".notis.klar").get_text()


def test_okand_notis_visas_inte(env):
    client, _ = env
    logga_in(client, "ADMIN")
    assert not _soup(client, "/?klart=<script>").select_one(".notis.klar")
    assert "<script>" not in client.get("/?klart=<script>").text.split("</head>")[1]


def test_granska_foljer_samma_arende_forst(env):
    """Efter Ordna granskar registratorn omgången i följd, inte den äldsta handlingen i hela listan.
    Ändrat medvetet (användaren 2026-11-14): Spara och godkänn leder alltid tillbaka till listan på Idag. Där står
    handlingarna i samma ärende kvar och väljs därifrån."""
    client, db = env
    logga_in(client, "ADMIN")
    c = sqlite3.connect(db)
    kvar = _ogranskade(db)
    aid = c.execute("SELECT id FROM arende ORDER BY id DESC LIMIT 1").fetchone()[0]
    c.execute("UPDATE handling SET arende_id = ? WHERE id IN (?, ?)", (aid, kvar[-2], kvar[-1]))
    c.commit()
    html = client.get(f"/handlingar/{kvar[-2]}").text
    el = BeautifulSoup(html, "html.parser").find(attrs={"hx-post": f"/api/handlingar/{kvar[-2]}?godkann=1"})
    r = htmx_post(client, html, el)
    assert r.headers["HX-Redirect"] == f"/?klart=granskad&nyss={kvar[-2]}#granska-kort"
    assert _soup(client, "/").select_one(f'#att-granska a[href="/handlingar/{kvar[-1]}"]')


def test_tillbaka_gar_till_sidan_man_kom_ifran(env):
    """← går tillbaka dit personen kom ifrån (Idag), inte alltid till listan med alla begäran."""
    client, db = env
    logga_in(client, "ADMIN")
    def pil(ref):
        html = client.get("/begaran/2", headers={"Referer": ref} if ref else {}).text
        a = [x for x in BeautifulSoup(html, "html.parser").select("main a") if x.get_text().startswith("←")][0]
        return a["href"], a.get_text(" ", strip=True)
    assert pil("http://testserver/") == ("/", "← Till Idag")
    assert pil("http://testserver/sok?q=protokoll&klart=x") == ("/sok?q=protokoll", "← Till sökningen")
    # Listan med alla begäran finns inte längre (2026-10-11): utan Referer går pilen till Idag.
    assert pil(None) == ("/", "← Till Idag")
    assert pil("http://annan.example/") == ("/", "← Till Idag")
