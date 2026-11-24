"""Tester för den nya hjälpsidan (/hjalp), kontaktkortet och uppdaterat innehåll för allmänheten (2026-11-23)."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def test_hjalp_publik_har_kort_kontakt_och_klagomalsguide(env):
    """Publik /hjalp visar hjälte-del, snabblänkar, alla externa guider inkl. klagomål och skolans kontaktkort."""
    client, _ = env
    r = client.get("/hjalp")
    assert r.status_code == 200
    soup = BeautifulSoup(r.text, "html.parser")
    assert soup.select_one(".hjalp-hero h1") is not None
    assert len(soup.find_all("h1")) == 1
    assert soup.select_one(".hjalp-genvag[href='/styrdokument']") is not None
    assert soup.select_one(".hjalp-genvag[href='/lamna-in']") is not None
    assert soup.select_one(".hjalp-genvag[href='/wiki']") is not None
    # Ny guide för klagomål och synpunkter samt de fastställda externa guiderna; utkast döljs publikt före beslut (P1-SLIM-01)
    kort_hrefs = {a["href"] for a in soup.select(".hjalp-kort")}
    for namn in ("begara_handlingar", "vardnadshavare", "klagomal_och_synpunkter",
                 "personuppgifter", "myndigheter"):
        assert f"/hjalp/externa/{namn}" in kort_hrefs
    assert "/hjalp/externa/beskrivning_16e_utkast" not in kort_hrefs
    assert client.get("/hjalp/externa/beskrivning_16e_utkast", follow_redirects=False).status_code == 404
    # Kontaktkortet visar huvudmannens sparade uppgifter och snabbfakta
    kontakt = soup.select_one(".hjalp-kontakt").get_text(" ", strip=True)
    assert "Exempelskolan AB" in kontakt
    assert "Snabbfakta" in kontakt
    # Hero-knappen går direkt till begärans webbformulär och ingen "Logga in"-knapp ligger bredvid; DSO & vardagar utan skräptext
    hero_hrefs = {a["href"] for a in soup.select(".hjalp-hero-knappar a")}
    assert "/oppet/begar" in hero_hrefs and "/inlogg" not in hero_hrefs
    beg_html = client.get("/hjalp/externa/begara_handlingar").text
    assert "vardagar vardagar" not in beg_html and "/oppet/begar" in beg_html
    pu_html = client.get("/hjalp/externa/personuppgifter").text
    assert "[kontaktperson dso]" not in pu_html and "Dataskyddsombudet" in pu_html
    # Inga interna länkar för oinloggade
    assert "/installningar" not in r.text
    assert "/hjalp/handbok/" not in r.text


def test_hjalp_klagomalsguide_och_relaterade_lankar(env):
    """Klagomålsguiden och begara_handlingar fylls med riktiga värden och har Läs mer-kort."""
    client, _ = env
    r_klag = client.get("/hjalp/externa/klagomal_och_synpunkter")
    assert r_klag.status_code == 200
    soup = BeautifulSoup(r_klag.text, "html.parser")
    txt = soup.get_text(" ", strip=True)
    assert "{{" not in txt and "}}" not in txt
    assert "Exempelskolan AB" in txt
    assert "Skolinspektionen" in txt
    rel = {a["href"] for a in soup.select(".hjalp-relaterade a.hjalp-kort")}
    assert "/hjalp/externa/begara_handlingar" in rel
    assert "/hjalp/externa/klagomal_och_synpunkter" not in rel

    r_beg = client.get("/hjalp/externa/begara_handlingar")
    assert r_beg.status_code == 200
    beg_txt = BeautifulSoup(r_beg.text, "html.parser").get_text(" ", strip=True)
    assert "{{" not in beg_txt and "}}" not in beg_txt
    assert "hämtlänk" in beg_txt
    assert "arbetsdag" in beg_txt


def test_hjalp_inloggad_har_handbocker_och_rundtur(env):
    """Inloggad ADMIN ser rundtur, Så arbetar vi, handböcker, externa guider, mallar och introduktion."""
    client, _ = env
    logga_in(client, "ADMIN")
    r = client.get("/hjalp")
    assert r.status_code == 200
    soup = BeautifulSoup(r.text, "html.parser")
    assert len(soup.find_all("h1")) == 1
    assert soup.select_one("button[data-tur-start]") is not None
    assert soup.select_one("a[href='/sa-arbetar-vi']") is not None
    assert soup.select_one("a[href='/hjalp/handbok/admin']") is not None
    assert soup.select_one("a[href='/hjalp/onboarding/onboarding']") is not None
