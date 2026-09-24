"""Gate (senior): en människa ska kunna klicka sig igenom allt.

Varje länk som en roll ser ska ge en riktig sida (aldrig JSON eller fel), varje fält ska ha en
etikett, och varje knapp ska fungera. Flödena testas i den ordning en människa klickar.
"""
from collections import deque
from urllib.parse import urldefrag

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import KOD, env, htmx_post, hx_element, logga_in, rader  # noqa: F401

FILTYPER = {"/filer/": ("application/pdf", "image/", "message/", "text/plain", "application/octet-stream"),
            "/api/logg/export": ("text/csv",), "/api/beslut/": ("application/zip",)}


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
    beg = soup.select("#begaran tbody tr")
    assert beg and all(r.find("a", href=lambda h: h and h.startswith("/arenden/")) for r in beg)
    for form in ("/api/begaran", "/api/upload"):
        assert soup.find(attrs={"hx-post": form}), f"formulär för {form} saknas på Idag"


@pytest.mark.parametrize("roll", ["ADMIN", "BESLUTSFATTARE"])
def test_alla_knappar_pa_alla_sidor_fungerar(env, roll):
    client, _ = env
    logga_in(client, roll)
    for url, html in kryp(client).items():
        if url.startswith(("/wiki", "/hjalp")):
            continue
        for el in hx_element(client.get(url, follow_redirects=False).text):
            r = htmx_post(client, html, el, kod=KOD[roll][1])
            assert r.status_code < 400 or r.status_code == 409, (roll, url, el["hx-post"], r.status_code, r.text[:200])


def _knapp(client, url, del_av_url):
    html = client.get(url, follow_redirects=False).text
    el = [e for e in hx_element(html) if del_av_url in e["hx-post"]]
    assert el, (url, del_av_url, [e["hx-post"] for e in hx_element(html)])
    return html, el[0]


def test_granska_en_handling_fran_handlingssidan(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 1")
    html, el = _knapp(client, f"/handlingar/{hid}", "/api/granska")
    assert htmx_post(client, html, el).status_code == 200
    assert rader(db, f"SELECT granskad_av FROM handling WHERE id = {hid}") == "Rita Registrator"
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE granskad_av IS NULL") > 0, "bara en handling ska granskas"


def test_rattelse_hela_vagen(env):
    client, db = env
    logga_in(client, "ADMIN")
    # Ogranskad: ändringen görs direkt.
    hid = rader(db, "SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 1")
    html, el = _knapp(client, f"/handlingar/{hid}", "/rattelse")
    data = BeautifulSoup(html, "html.parser").find(attrs={"hx-post": el["hx-post"]})
    r = client.post(el["hx-post"], data={"falt": "avsandare", "nytt_varde": "Skolverket", "orsak": "Fel avsändare"},
                    headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)
    assert r.status_code == 200 and data is not None
    assert rader(db, f"SELECT avsandare FROM handling WHERE id = {hid}") == "Skolverket"
    # Granskad: blir ett förslag, syns på Idag, godkänns och försvinner.
    gid = rader(db, "SELECT id FROM handling WHERE granskad_av IS NOT NULL ORDER BY id LIMIT 1")
    r = client.post(f"/api/handlingar/{gid}/rattelse", data={"falt": "avsandare", "nytt_varde": "Skolinspektionen",
                    "orsak": "Stavfel"}, headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)
    assert r.status_code == 200
    assert rader(db, f"SELECT avsandare FROM handling WHERE id = {gid}") != "Skolinspektionen"
    assert "Skolinspektionen" in client.get("/", follow_redirects=False).text
    html, el = _knapp(client, f"/handlingar/{gid}", "/godkann")
    assert htmx_post(client, html, el).status_code == 200
    assert rader(db, f"SELECT avsandare FROM handling WHERE id = {gid}") == "Skolinspektionen"
    assert "Skolinspektionen" not in BeautifulSoup(client.get("/").text, "html.parser").select_one("main").get_text()
    # Ogiltigt fält ger ett begripligt fel, inte 500.
    r = client.post(f"/api/handlingar/{gid}/rattelse", data={"falt": "id", "nytt_varde": "1", "orsak": "x"},
                    headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)
    assert r.status_code == 400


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
    html, el = _knapp(client, "/", "/api/begaran")
    assert htmx_post(client, html, el).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM begaran WHERE kanal = 'TELEFON'") == 1
    # Beslutsfattaren beslutar en begäran med förslag.
    bid = rader(db, "SELECT id FROM begaran WHERE status = 'FORSLAG_KLART' ORDER BY id LIMIT 1")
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
    html, el = _knapp(client, "/", f"/api/begaran/{bid}/expediera")
    assert htmx_post(client, html, el).status_code == 200
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "EXPEDIERAD"
    # Expediera före beslut går inte.
    ny = rader(db, "SELECT id FROM begaran WHERE status = 'NY' ORDER BY id LIMIT 1")
    r = client.post(f"/api/begaran/{ny}/expediera", headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 409


def test_anvandare_och_avgift_fran_installningar(env):
    client, db = env
    logga_in(client, "ADMIN")
    csrf = {"X-CSRF": client.cookies.get("csrf")}
    r = client.post("/api/anvandare", data={"namn": "Ella Ersättare", "roll": "BESLUTSFATTARE", "token": "ella-kod-123",
                    "delegation_ref": "Delegationsordning 2027 p. 3"}, headers=csrf)
    assert r.status_code == 200
    assert "Ella Ersättare" in client.get("/installningar").text
    assert client.post("/api/anvandare", data={"namn": "Kopia", "roll": "REVISOR", "token": "ella-kod-123"},
                       headers=csrf).status_code == 409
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
    html, el = _knapp(client, "/", "/api/begaran")
    assert htmx_post(client, html, el).status_code == 200
    bid, aid = rader(db, "SELECT MAX(id) FROM begaran"), rader(db, "SELECT arende_id FROM begaran ORDER BY id DESC LIMIT 1")
    idag = BeautifulSoup(client.get("/").text, "html.parser")
    assert idag.find("a", href=f"/arenden/{aid}#ta-fram"), "Idag ska leda till Ta fram handlingarna"
    sida = client.get(f"/arenden/{aid}?q=kränkande", follow_redirects=False).text
    soup = BeautifulSoup(sida, "html.parser")
    form = soup.find("form", attrs={"hx-post": f"/api/begaran/{bid}/handlingar"})
    assert form is not None
    valda = [i["value"] for i in form.find_all("input", attrs={"name": "handling_ids"})]
    assert valda
    r = client.post(form["hx-post"], data={"handling_ids": valda[:1]}, headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "FORSLAG_KLART"
    assert rader(db, f"SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = {bid}") == 1
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    beslut = BeautifulSoup(client.get("/beslut").text, "html.parser")
    assert beslut.find(attrs={"hx-post": f"/api/begaran/{bid}/beslut"}), "begäran ska gå att besluta"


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
