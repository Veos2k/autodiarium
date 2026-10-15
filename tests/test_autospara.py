"""Gate (senior): inställningar sparas direkt när man ändrar dem. Det finns inga Spara-knappar att glömma.
Rubrikerna på sidan Inställningar går att fälla ihop och fälla ut. Ett nytt tema syns direkt utan att sidan laddas om.
Knappar som gör något nytt (lägga till en användare, ge en ny kod, stänga av någon) finns kvar.
Ändra inte den här filen. Gör koden rätt i stället.
"""
import re
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from test_ui_flows import KOD, env, htmx_post, logga_in, rader  # noqa: F401

AUTOSPARA = {"/api/installningar/tema", "/api/installningar/uppgifter", "/api/installningar/fyra-ogon",
             "/api/konto/tema", "/api/konto/datumformat"}


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"), "Content-Type": "application/x-www-form-urlencoded"}


def _post(client, url, data=None):
    return client.post(url, content=urlencode(data or {}, doseq=True), headers=_h(client), follow_redirects=False)


def _soup(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def _knapptext(soup):
    return [b.get_text(" ", strip=True) for b in soup.select("main button, main input[type=submit]")]


def test_inga_spara_knappar(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    for url in ("/installningar", "/mitt-konto"):
        soup = _soup(client, url)
        spara = [t for t in _knapptext(soup) if t.lower().startswith("spara")]
        assert not spara, (url, spara)
        for form in soup.find_all("form", attrs={"hx-post": True}):
            if form["hx-post"] in AUTOSPARA:
                trig = form.get("hx-trigger", "")
                # Sidans skript laddar annars om sidan efter varje lyckat anrop.
                assert form.has_attr("data-autospara"), form["hx-post"]
                assert "change" in trig, (url, form["hx-post"], trig)
                if form.find(["textarea"]) or form.find("input", attrs={"type": "text"}):
                    assert "delay:" in trig, "text sparas när man har slutat skriva en stund"
                # Man ser att det har sparats (skärmläsare också).
                assert soup.select_one(form.get("hx-target", "#saknas")) is not None or form.select_one("[role=status]"), form["hx-post"]
    # Knappar som gör något nytt finns kvar.
    inst = _soup(client, "/installningar")
    assert inst.find("form", attrs={"hx-post": "/api/anvandare"}).find("button")


def test_rubrikerna_falls_ut(env):
    client, _ = env
    logga_in(client, "ADMIN")
    soup = _soup(client, "/installningar")
    # Grupper med rubrik (h2), och i varje grupp utfällbara delar med rubrik (h3) (användaren 2026-10-15).
    grupper = soup.select("main section.installning-grupp")
    assert len(grupper) >= 4
    for g in grupper:
        assert g.find("h2", recursive=False) is not None
        assert g.select("details.installning > summary h3"), g.find("h2").get_text()
    for h in soup.select("main h3"):
        if h.find_parent("details", class_="installning") and h.find_parent("summary"):
            continue
        assert h.find_parent("details") is not None, h.get_text()
    # Alla inställningar finns inne i en utfällbar del.
    for form in soup.select("main form"):
        assert form.find_parent("details") is not None, form.get("hx-post")


def test_tema_byts_direkt_utan_omladdning(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    sida = _soup(client, "/installningar")
    assert sida.select_one("link#tema-css[rel=stylesheet]") is not None
    r = _post(client, "/api/installningar/tema", {"tema": "galax"})
    assert r.status_code == 200, r.text
    assert "HX-Refresh" not in r.headers and "HX-Redirect" not in r.headers
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'tema'") == "galax"
    r = _post(client, "/api/konto/tema", {"tema": "korsbar"})
    assert r.status_code == 200 and "HX-Refresh" not in r.headers and "HX-Redirect" not in r.headers
    assert "#fff7f9" in client.get("/tema.css").text
    app_js = client.get("/static/app.js").text
    assert "tema-css" in app_js, "skriptet byter temats stilmall direkt när man klickar"


def test_uppgifter_och_fyra_ogon_sparas_med_kvitto(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = _post(client, "/api/installningar/uppgifter", {"avgift_kopia_kr_per_sida": "2", "avgift_fri_sidor": "9"})
    assert r.status_code == 200 and "Sparat" in r.text, r.text
    assert "HX-Refresh" not in r.headers and "HX-Redirect" not in r.headers
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'avgift_fri_sidor'") == "9"
    # Dataskyddsombudets e-post kontrolleras, och felet visas vid fältet (2026-10-01).
    for fel in ("dso skolan.example", "dso@skolan", "a b@skolan.example"):
        r = _post(client, "/api/installningar/uppgifter", {"huvudman_dso_epost": fel})
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "huvudman_dso_epost", fel
    r = _post(client, "/api/installningar/uppgifter", {"huvudman_dso": "Dana Ombud", "huvudman_dso_epost": "dso@skolan.example"})
    assert r.status_code == 200 and rader(db, "SELECT varde FROM installning WHERE nyckel = 'huvudman_dso_epost'") == "dso@skolan.example"
    # Avgifter och Swish: felet visas vid rätt fält (nattestet 2026-10-03).
    for falt, fel in (("avgift_kopia_kr_per_sida", "abc"), ("avgift_fri_sidor", "2.5"), ("swish_nummer", "abc")):
        r = _post(client, "/api/installningar/uppgifter", {falt: fel})
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == falt, falt
    r = _post(client, "/api/installningar/fyra-ogon", {"pa": "1"})
    assert r.status_code == 200 and "Sparat" in r.text
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'fyra_ogon'") == "1"
    r = _post(client, "/api/installningar/fyra-ogon", {})
    assert r.status_code == 200
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'fyra_ogon'") == "0"


def test_formularen_fungerar_som_i_webblasaren(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    sida = client.get("/installningar", follow_redirects=False).text
    soup = BeautifulSoup(sida, "html.parser")
    for url in ("/api/installningar/uppgifter", "/api/installningar/fyra-ogon", "/api/installningar/tema"):
        for form in soup.find_all("form", attrs={"hx-post": url}):
            r = htmx_post(client, sida, form)
            assert r.status_code == 200, (url, r.text)
    sida = client.get("/mitt-konto", follow_redirects=False).text
    for form in BeautifulSoup(sida, "html.parser").find_all("form", attrs={"hx-post": re.compile("^/api/konto/(tema|datumformat)$")}):
        assert htmx_post(client, sida, form).status_code == 200
