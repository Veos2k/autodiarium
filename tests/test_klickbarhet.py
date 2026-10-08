"""Gate (senior): en människa ska kunna klicka sig igenom allt.

Varje länk som en roll ser ska ge en riktig sida (aldrig JSON eller fel), varje fält ska ha en
etikett, och varje knapp ska fungera. Flödena testas i den ordning en människa klickar.
"""
import json
import sqlite3
from collections import deque
from urllib.parse import urldefrag

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import KOD, env, htmx_post, hx_element, logga_in, rader, sekretess_kontroll# noqa: F401

FILTYPER = {"/filer/": ("application/pdf", "image/", "message/", "text/plain", "text/html", "application/octet-stream"),
            "/api/logg/export": ("text/csv",), "/sok.csv": ("text/csv",), "/diarieutdrag.csv": ("text/csv",), "/api/beslut/": ("application/zip",)}


def kryp(client, start="/", max_sidor=200):
    """Följ alla interna länkar från start. Returnerar {url: html}."""
    sett, ko, sidor = {start}, deque([start]), {}
    while ko and len(sidor) < max_sidor:
        url = ko.popleft()
        r = client.get(url, follow_redirects=False)
        assert r.status_code == 200, (url, r.status_code, r.text[:200])
        ctype = r.headers.get("content-type", "")
        fil = next((typer for prefix, typer in FILTYPER.items() if url.startswith(prefix)), None)
        if fil:
            assert ctype.startswith(fil), (url, ctype)
            continue
        assert ctype.startswith("text/html"), (url, ctype, r.text[:200])
        sidor[url] = r.text
        for a in BeautifulSoup(r.text, "html.parser").find_all("a", href=True):
            href = urldefrag(a["href"])[0]
            if not href.startswith("/") or href.startswith("//") or href in ("/loggut",) or href.startswith("/static/"):
                continue
            if href not in sett:
                sett.add(href)
                ko.append(href)
    return sidor


def falt_utan_etikett(html):
    soup = BeautifulSoup(html, "html.parser")
    saknas = []
    for f in soup.find_all(["input", "select", "textarea"]):
        if f.get("type") in ("hidden", "submit", "button"):
            continue
        fid = f.get("id")
        if f.get("aria-label") or f.find_parent("label") or (fid and soup.find("label", attrs={"for": fid})):
            continue
        saknas.append(f.get("name") or str(f)[:60])
    return saknas


@pytest.mark.parametrize("roll", ["ADMIN", "BESLUTSFATTARE", "REVISOR"])
def test_alla_lankar_ger_riktiga_sidor_och_alla_falt_har_etikett(env, roll):
    client, _ = env
    logga_in(client, roll)
    sidor = kryp(client)
    assert len(sidor) > 10, sorted(sidor)
    for url, html in sidor.items():
        assert not falt_utan_etikett(html), (url, falt_utan_etikett(html))


def test_idag_rader_gar_att_oppna(env):
    client, db = env
    logga_in(client, "ADMIN")
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    rader_ = soup.select("#att-granska tbody tr")
    assert rader_ and all(r.find("a", href=lambda h: h and h.startswith("/handlingar/")) for r in rader_)
    # Begäran finns i listan Att göra nu (och på sidan Begäran). Nya filer läggs in på Skapa.
    gora = soup.select("#att-gora li a")
    assert any(a["href"].startswith("/begaran/") for a in gora), "Att göra nu ska leda till begäran"
    assert soup.find("a", href="/skapa"), "Idag ska leda till Skapa"
    skapa = BeautifulSoup(client.get("/skapa", follow_redirects=False).text, "html.parser")
    assert skapa.find(attrs={"hx-post": "/api/skapa/filer"}), "formulär för nya filer saknas på Skapa"
    lista = BeautifulSoup(client.get("/begaran").text, "html.parser")
    assert lista.find(attrs={"hx-post": "/api/begaran"}), "formulär för ny begäran saknas på Begäran"


@pytest.mark.parametrize("roll", ["ADMIN", "BESLUTSFATTARE"])
def test_alla_knappar_pa_alla_sidor_fungerar(env, roll):
    client, _ = env
    logga_in(client, roll)
    for url, html in kryp(client).items():
        if url.startswith(("/wiki", "/hjalp")):
            continue
        for el in hx_element(client.get(url, follow_redirects=False).text):
            if el.has_attr("data-fylls-av-js"):
                continue  # t.ex. en ritad maskningsruta: koordinaterna kommer från musen
            r = htmx_post(client, html, el, kod=KOD[roll][1])
            ok = r.status_code < 400 or r.status_code == 409 or (r.status_code == 400 and el.has_attr("data-kraver-inmatning"))
            assert ok, (roll, url, el["hx-post"], r.status_code, r.text[:200])


def _knapp(client, url, del_av_url):
    html = client.get(url, follow_redirects=False).text
    el = [e for e in hx_element(html) if del_av_url in e["hx-post"]]
    assert el, (url, del_av_url, [e["hx-post"] for e in hx_element(html)])
    return html, el[0]


def test_granska_en_handling_fran_handlingssidan(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 1")
    html, el = _knapp(client, f"/handlingar/{hid}", "?godkann=1")
    assert "Spara och godkänn" in el.get_text()
    r = client.post(el["hx-post"], data=som_webblasare(el.find_parent("form")), headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT granskad_av FROM handling WHERE id = {hid}") == "Rita Registrator"
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE granskad_av IS NULL") > 0, "bara en handling ska granskas"


def som_webblasare(form):
    """Formulärets värden som webbläsaren skickar dem: bara ikryssade rutor, valt alternativ."""
    data = {}
    for i in form.find_all(["input", "select", "textarea"]):
        n = i.get("name")
        if not n or i.get("type") in ("submit", "button"):
            continue
        if i.get("type") in ("checkbox", "radio"):
            if i.has_attr("checked"):
                data.setdefault(n, []).append(i.get("value", "on"))
            continue
        if i.name == "select":
            opt = i.find("option", selected=True) or i.find("option")
            v = opt.get("value", opt.text) if opt else ""
        else:
            v = i.get("value") or i.text or ""
        data.setdefault(n, []).append(v)
    return data


def _spara(client, hid, andra, godkann=False):
    soup = BeautifulSoup(client.get(f"/handlingar/{hid}", follow_redirects=False).text, "html.parser")
    form = soup.find("form", id="uppgifter")
    assert form is not None, "handlingssidan ska ha fälten direkt i tabellen"
    assert not form.find(attrs={"name": "orsak"}), "ingen orsak ska krävas"
    data = som_webblasare(form)
    data.update(andra)
    url = f"/api/handlingar/{hid}" + ("?godkann=1" if godkann else "")
    return client.post(url, data=data, headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)


def test_alla_falt_redigeras_direkt_i_tabellen(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 1")
    form = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").find("form", id="uppgifter")
    namn = {i.get("name") for i in form.find_all(["input", "select"])}
    assert {"beskrivning", "datum", "riktning", "avsandare", "mottagare", "allman_status", "process_kod",
            "sekretess_lagrum", "sekretess_falt", "taggar", "kanal"} <= namn
    tagg = rader(db, "SELECT namn FROM tagg WHERE godkand = 1 ORDER BY id LIMIT 1")
    tagg_id = rader(db, "SELECT id FROM tagg WHERE godkand = 1 ORDER BY id LIMIT 1")
    kid = sekretess_kontroll(client, hid, ["OSL 23:1"])
    r = _spara(client, hid, {"avsandare": "Skolverket", "riktning": "UPPRATTAD", "datum": "2027-03-01T09:30",
                             "process_kod": "3.1", "sekretess_lagrum": ["OSL 23:1"], "sekretess_falt": [], "sekretess_kontroll_id": kid,
                             "kanal": "BREV", "taggar": [str(tagg_id)], "beskrivning": "Brev om skolskjuts"},
               godkann=True)
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    h = c.execute("SELECT * FROM handling WHERE id = ?", (hid,)).fetchone()
    assert (h["avsandare"], h["riktning"], h["process_kod"], h["kanal"], h["beskrivning"]) == (
        "Skolverket", "UPPRATTAD", "3.1", "BREV", "Brev om skolskjuts")
    assert (h["inkom_at"] or h["upprattad_at"]).startswith("2027-03-01T09:30")
    assert h["sekretess_lagrum"] == '["OSL 23:1"]' and h["sekretess_falt"] is None
    assert h["granskad_av"] == "Rita Registrator"
    assert [r[0] for r in c.execute("SELECT t.namn FROM handling_tagg ht JOIN tagg t ON t.id = ht.tagg_id "
                                    "WHERE ht.handling_id = ?", (hid,))] == [tagg]
    assert "skolskjuts" in [r[0] for r in c.execute(
        "SELECT beskrivning FROM fts_handling WHERE fts_handling MATCH 'skolskjuts'")][0]
    c.close()


def test_andring_efter_granskning_loggas_utan_orsak(env):
    client, db = env
    logga_in(client, "ADMIN")
    gid = rader(db, "SELECT id FROM handling WHERE granskad_av IS NOT NULL ORDER BY id LIMIT 1")
    gammal = rader(db, f"SELECT avsandare FROM handling WHERE id = {gid}")
    antal = rader(db, "SELECT COUNT(*) FROM rattelse")
    r = _spara(client, gid, {"avsandare": "Skolinspektionen"})
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT avsandare FROM handling WHERE id = {gid}") == "Skolinspektionen"
    assert rader(db, "SELECT COUNT(*) FROM rattelse") == antal, "ingen omväg via förslag"
    c = sqlite3.connect(db)
    fore, efter, kanal = c.execute("SELECT fore, efter, kanal FROM audit_logg WHERE tabell = 'handling' "
                                   "AND rad_id = ? ORDER BY id DESC LIMIT 1", (str(gid),)).fetchone()
    c.close()
    assert json.loads(fore) == {"avsandare": gammal} and json.loads(efter) == {"avsandare": "Skolinspektionen"}
    assert kanal == "andring efter granskning"
    sida = BeautifulSoup(client.get(f"/handlingar/{gid}").text, "html.parser")
    hist = sida.find(id="andringar")
    assert hist is not None
    assert "Skolinspektionen" in hist.find_next("table").get_text() and "Rita Registrator" in hist.find_next("table").get_text()
    # Utan ändring: inget loggas.
    n = rader(db, "SELECT COUNT(*) FROM audit_logg")
    assert _spara(client, gid, {}).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM audit_logg") == n


def test_felaktiga_uppgifter_ger_begripligt_fel(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 1")
    for andra, text in [({"beskrivning": "Elev 850101-1234"}, "personnummer"),
                        ({"beskrivning": "x" * 81}, "80 tecken"),
                        ({"datum": "igår"}, "datum"),
                        ({"process_kod": "7.7"}, "process"),
                        ({"ny_tagg": "Finns inte alls"}, "Taggen"),
                        ({"sekretess_falt": ["avsandare"], "sekretess_lagrum": []}, "lagrum")]:
        r = _spara(client, hid, andra)
        assert r.status_code == 400 and text in r.json()["detail"], (andra, r.text)
    # Ett datum före 2027 gör handlingen till FORE_2027.
    assert _spara(client, hid, {"datum": "2026-12-30T10:00"}).status_code == 200
    assert rader(db, f"SELECT allman_status FROM handling WHERE id = {hid}") == "FORE_2027"


def test_rattelseforslag_godkanns_utan_orsak(env):
    client, db = env
    logga_in(client, "ADMIN")
    rid, hid = [rader(db, f"SELECT {k} FROM rattelse WHERE status = 'FORSLAG' ORDER BY id LIMIT 1") for k in ("id", "handling_id")]
    nytt = rader(db, f"SELECT nytt_varde FROM rattelse WHERE id = {rid}")
    html, el = _knapp(client, f"/handlingar/{hid}", f"/api/rattelser/{rid}/godkann")
    assert htmx_post(client, html, el).status_code == 200
    assert rader(db, f"SELECT status FROM rattelse WHERE id = {rid}") == "GODKAND"
    assert nytt in {rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}"),
                    rader(db, f"SELECT avsandare FROM handling WHERE id = {hid}")}


def test_taggforslag_godkann_och_avsla(env):
    client, db = env
    logga_in(client, "ADMIN")
    fore = rader(db, "SELECT COUNT(*) FROM tagg WHERE godkand = 0")
    assert fore >= 2
    html, el = _knapp(client, "/", "/api/taggar/")
    assert htmx_post(client, html, el).status_code == 200
    html, el = _knapp(client, "/", "/avsla")
    assert htmx_post(client, html, el).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM tagg WHERE godkand = 0") == fore - 2


def test_begaran_registreras_beslutas_och_expedieras(env):
    client, db = env
    logga_in(client, "ADMIN")
    html, el = _knapp(client, "/begaran", "/api/begaran")
    from urllib.parse import urlencode
    data = [("text", "Test av flöde"), ("kanal", "TELEFON"), ("typ", "TF")]
    r = client.post("/api/begaran", content=urlencode(data),
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"),
                             "Content-Type": "application/x-www-form-urlencoded"},
                    follow_redirects=False)
    assert r.status_code == 200, r.text
    assert rader(db, "SELECT COUNT(*) FROM begaran WHERE kanal = 'TELEFON'") == 1
    # Beslutsfattaren beslutar en begäran med förslag.
    bid = rader(db, "SELECT MIN(b.id) FROM begaran b WHERE b.status = 'NY' "
                    "AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    html, el = _knapp(client, "/beslut", f"/api/begaran/{bid}/beslut")
    assert htmx_post(client, html, el, kod=KOD["BESLUTSFATTARE"][1]).status_code == 200
    aid = rader(db, f"SELECT arende_id FROM begaran WHERE id = {bid}")
    arende = client.get(f"/arenden/{aid}", follow_redirects=False).text
    zip_ = [a["href"] for a in BeautifulSoup(arende, "html.parser").find_all("a", href=True) if "/paket" in a["href"]]
    assert zip_ and client.get(zip_[0]).headers["content-type"] == "application/zip"
    # Registratorn expedierar från Idag.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    idag = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    assert idag.select_one(f'#att-gora a[href="/begaran/{bid}"]'), "Att göra nu ska säga att beslutet ska skickas"
    html, el = _knapp(client, f"/begaran/{bid}", f"/api/begaran/{bid}/expediera")
    assert htmx_post(client, html, el).status_code == 200
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "EXPEDIERAD"
    # Expediera före beslut går inte.
    ny = rader(db, "SELECT id FROM begaran WHERE status = 'NY' ORDER BY id LIMIT 1")
    r = client.post(f"/api/begaran/{ny}/expediera", headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 409


def test_anvandare_och_avgift_fran_installningar(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    csrf = {"X-CSRF": client.cookies.get("csrf")}
    r = client.post("/api/anvandare", data={"namn": "Ella Ersättare", "roll": "BESLUTSFATTARE", "token": "ella-kod-123",
                    "delegation_ref": "Delegationsordning 2027 p. 3"}, headers=csrf)
    assert r.status_code == 200
    assert "Ella Ersättare" in client.get("/installningar").text
    assert client.post("/api/anvandare", data={"namn": "Kopia", "roll": "REVISOR", "token": "ella-kod-123"},
                       headers=csrf).status_code == 409
    # Samma namn som en aktiv användare nekas, med felet vid namnfältet (nattestet 2026-10-03).
    r = client.post("/api/anvandare", data={"namn": "ella ersättare", "roll": "REVISOR", "token": "annan-kod-456"},
                    headers=csrf)
    assert r.status_code == 409 and r.headers.get("X-Fel-Falt") == "namn"
    r = client.post("/api/installningar/uppgifter", data={"avgift_kopia_kr_per_sida": "2,50", "avgift_fri_sidor": "9"},
                    headers=csrf)
    assert r.status_code in (200, 204)
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'avgift_kopia_kr_per_sida'") == "2.50"
    assert client.post("/api/installningar/uppgifter", data={"avgift_fri_sidor": "tio"}, headers=csrf).status_code == 400
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    # Den nya användaren kan logga in.
    client.cookies.clear()
    assert client.post("/inlogg", data={"token": "ella-kod-123"}, follow_redirects=False).status_code == 303


def test_revisor_verifierar_i_webbsidan(env):
    client, _ = env
    logga_in(client, "REVISOR")
    start = BeautifulSoup(client.get("/").text, "html.parser")
    hrefs = [a["href"] for a in start.select("main a[href]")]
    assert "/logg/verifiera" in hrefs and not any(h == "/api/logg/verifiera" for h in hrefs)
    r = client.get("/logg/verifiera", follow_redirects=False)
    assert r.status_code == 200 and "Loggen är hel" in r.text


def test_registrator_tar_fram_handlingar_till_ny_begaran(env):
    client, db = env
    logga_in(client, "ADMIN")
    from urllib.parse import urlencode
    data = [("text", "Test av flöde"), ("kanal", "TELEFON"), ("typ", "TF")]
    r = client.post("/api/begaran", content=urlencode(data),
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"),
                             "Content-Type": "application/x-www-form-urlencoded"},
                    follow_redirects=False)
    assert r.status_code == 200
    bid = rader(db, "SELECT MAX(id) FROM begaran")
    assert r.headers.get("HX-Redirect") == f"/begaran/{bid}", "efter registreringen ska registratorn hamna i begäran"
    idag = BeautifulSoup(client.get("/").text, "html.parser")
    assert idag.select_one(f'#att-gora a[href="/begaran/{bid}"]'), "Idag ska leda till begäran"
    # Sök, lägg till en träff, ta bort den igen, lägg till och lämna.
    html, el = _knapp(client, f"/begaran/{bid}?q=kränkande", "/lagg-till")
    assert htmx_post(client, html, el).status_code == 200
    assert rader(db, f"SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = {bid}") == 1
    assert "kränkande" in rader(db, f"SELECT sokord FROM begaran WHERE id = {bid}")
    html, el = _knapp(client, f"/begaran/{bid}", "/ta-bort")
    assert htmx_post(client, html, el).status_code == 200
    assert rader(db, f"SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = {bid}") == 0
    sida = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert not sida.find("a", href=f"/beslut#b{bid}"), "en tom begäran har inget att pröva"
    html, el = _knapp(client, f"/begaran/{bid}?q=kränkande", "/lagg-till")
    htmx_post(client, html, el)
    sida = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert sida.find(attrs={"hx-post": f"/api/begaran/{bid}/till-provning"}), "med handlingar kan listan skickas till prövning"
    # Registratorn ber beslutsfattaren ta över, med en kommentar.
    bo = rader(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1")
    form = sida.find("form", attrs={"hx-post": f"/api/begaran/{bid}/kommentar"}, id=False)
    val = [o["value"] for o in sida.select("#k-tilldela option")]
    assert str(bo) in val
    r = client.post(f"/api/begaran/{bid}/kommentar", data={"text": "Sekretessmarkerad, kan du pröva?", "tilldela": str(bo)},
                    headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}, follow_redirects=False)
    assert r.status_code == 200 and form is not None
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    beslut = BeautifulSoup(client.get("/beslut").text, "html.parser")
    forsta = beslut.select_one(f"details.begaran#b{bid}")  # varje begäran är ett hopfällt kort (2026-10-01)
    assert "Ansvarig: du" in " ".join(forsta.get_text().split()), "det ska synas att begäran är min"
    assert forsta.find(attrs={"hx-post": f"/api/begaran/{bid}/beslut"}), "begäran ska gå att besluta"
    assert "Sekretessmarkerad, kan du pröva?" in forsta.get_text()
    idag = BeautifulSoup(client.get("/").text, "html.parser")
    assert idag.select_one("#sedan-sist").find("a", href=f"/begaran/{bid}")


def test_begaransidan_visar_hela_begaran_och_bakgrund(env):
    """Registratorn ser hela brevet, tidigare kontakt med samma person och ärenden som kan sakna handlingar."""
    client, db = env
    logga_in(client, "ADMIN")
    bid = rader(db, "SELECT b.id FROM begaran b JOIN handling h ON h.id = b.kalla_handling_id "
                    "WHERE h.avsandare LIKE '%karin.s@%' ORDER BY b.id LIMIT 1")
    assert bid, "demon ska ha en begäran från Karin Svensson"
    sida = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    text = sida.get_text(" ")
    assert "karin.s@example.se" in text, "avsändaren ska synas"
    assert "Elsa" in sida.select_one("#begaran-text").get_text(), "hela brevet ska synas, inte bara en sammanfattning"
    bak = sida.select_one("#bakgrund")
    assert bak and "kränkande behandling" in bak.get_text().lower(), "tidigare anmälan från samma adress ska synas"
    assert sida.select_one("ol.steg li[aria-current=step]")


def test_starta_begaran_fran_handlingssidan(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT id FROM handling WHERE avsandare LIKE '%lina.b@%'")
    html, el = _knapp(client, f"/handlingar/{hid}", "/api/begaran")
    r = htmx_post(client, html, el)
    assert r.status_code == 200, r.text
    bid = rader(db, "SELECT MAX(id) FROM begaran")
    assert rader(db, f"SELECT kalla_handling_id FROM begaran WHERE id = {bid}") == hid
    assert rader(db, f"SELECT kanal FROM begaran WHERE id = {bid}") == "MEJL"
    assert "Klagomål" in client.get(f"/begaran/{bid}").text or "Bussen" in client.get(f"/begaran/{bid}").text
    handling = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert handling.find("a", href=f"/begaran/{bid}")


def test_fel_i_webblasaren_visas_som_sida_men_api_far_json(env):
    client, _ = env
    logga_in(client, "REVISOR")
    r = client.get("/sok", headers={"Accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 403 and r.headers["content-type"].startswith("text/html") and "behörighet" in r.text
    r = client.get("/wiki/finns-inte", headers={"Accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 404 and "Sidan finns inte" in r.text
    r = client.get("/api/logg/export", headers={"Accept": "application/json"})
    assert r.status_code == 200
    client.cookies.clear()
    assert client.get("/", headers={"Accept": "text/html"}, follow_redirects=False).status_code == 303
    r = client.post("/api/granska", data={}, headers={"Accept": "text/html"})
    assert r.headers["content-type"].startswith("application/json")
