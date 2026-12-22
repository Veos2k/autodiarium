"""Tester för systemadministratörens varumärke (namn och logotyp) samt den nya inloggningssidan (2026-11-22)."""
import sqlite3
import pymupdf
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def _png_bytes(bredd=64, hojd=64):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, bredd, hojd), False)
    pix.set_rect(pix.irect, (30, 80, 150))
    return pix.tobytes("png")


def _jpeg_bytes(bredd=64, hojd=64):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, bredd, hojd), False)
    pix.set_rect(pix.irect, (40, 120, 90))
    return pix.tobytes("jpeg")


def test_varumarke_standard_och_inloggningssidan(env, monkeypatch):
    """Standardläget visar Autodiarium, /varumarke/logga ger 404, och nya inloggningssidan visar båda panelerna."""
    client, _ = env
    assert client.get("/varumarke/logga").status_code == 404

    monkeypatch.setenv("DIARIUM_DEMO", "1")

    monkeypatch.setenv("DIARIUM_DEMO_SYSADMIN", "1")  # demo på den egna datorn
    r = client.get("/inlogg")
    assert r.status_code == 200
    soup = BeautifulSoup(r.text, "html.parser")
    assert soup.select_one("main.inlogg-scen .inlogg-ram .inlogg-profil") is not None
    assert soup.select_one("main.inlogg-scen .inlogg-ram .inlogg-panel") is not None
    assert soup.select_one(".inlogg-namn").get_text(strip=True) == "Autodiarium"
    assert soup.select_one(".inlogg-lank-kort.inlogg-hero-kort a[href='/lamna-in']") is not None
    assert soup.select_one(".inlogg-lank-kort a[href='/styrdokument']") is not None
    assert soup.select_one(".inlogg-lank-kort a[href='/hjalp']") is not None
    # Sju demokonton sedan styrelsens andra konto, ledamoten (B1 i docs/plan/2026-12-14_styrelsens_rum.md).
    assert len(soup.select(".demo-inlogg-grid form.demo-inlogg")) == 7
    assert soup.select_one("#epost").get("autofocus") is None


def test_sysadmin_laddar_upp_logga_och_namn_syns_over_allt(env):
    """SYSADMIN kan sätta eget namn och ladda upp PNG/JPEG-logotyp som syns på inloggning, sidhuvud, EHT och huvudman."""
    client, db = env
    logga_in(client, "SYSADMIN")

    # Sektionen finns under Inställningar → Utseende för SYSADMIN
    inst = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert inst.select_one("form[hx-post='/api/installningar/varumarke']") is not None

    png = _png_bytes()
    r = client.post(
        "/api/installningar/varumarke",
        data={"varumarke_namn": "Solbacka Friskola"},
        files={"logga": ("solbacka.png", png, "image/png")},
        headers=_h(client),
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "namn": "Solbacka Friskola", "har_logga": True}

    # Logotypen serveras publikt med rätt MIME och nosniff
    client.cookies.clear()
    lg = client.get("/varumarke/logga")
    assert lg.status_code == 200
    assert lg.headers.get("content-type", "").startswith("image/png")
    assert lg.headers.get("x-content-type-options") == "nosniff"
    assert lg.content == png

    # Syns på inloggningssidan och glömt-lösenord-sidan utan inloggning
    for vag in ("/inlogg", "/glomt"):
        sida = client.get(vag).text
        assert "Solbacka Friskola" in sida
        assert "/varumarke/logga?v=" in sida

    # Syns i sidhuvudet och /varumarke/logga tillåts för EHT och HUVUDMAN (EHT_VAGAR / HUVUDMAN_VAGAR)
    for roll, startsida in (("ADMIN", "/"), ("EHT", "/eht"), ("HUVUDMAN", "/huvudman")):
        logga_in(client, roll)
        html = client.get(startsida).text
        assert "Solbacka Friskola" in html
        assert "/varumarke/logga?v=" in html
        assert client.get("/varumarke/logga").status_code == 200

    # JPEG stöds också och byter ut logotypen
    logga_in(client, "SYSADMIN")
    jpg = _jpeg_bytes()
    r2 = client.post(
        "/api/installningar/varumarke",
        files={"logga": ("ny.jpg", jpg, "image/jpeg")},
        headers=_h(client),
    )
    assert r2.status_code == 200, r2.text
    lg2 = client.get("/varumarke/logga")
    assert lg2.status_code == 200 and lg2.headers.get("content-type", "").startswith("image/jpeg")
    assert lg2.content == jpg

    # Ta bort logotypen behåller namnet och återställer /varumarke/logga till 404
    r3 = client.post(
        "/api/installningar/varumarke",
        data={"ta_bort_logga": "1"},
        headers=_h(client),
    )
    assert r3.status_code == 200, r3.text
    assert r3.json() == {"ok": True, "namn": "Solbacka Friskola", "har_logga": False}
    assert client.get("/varumarke/logga").status_code == 404

    # Tomt namn återställer till Autodiarium
    r4 = client.post(
        "/api/installningar/varumarke",
        data={"varumarke_namn": ""},
        headers=_h(client),
    )
    assert r4.status_code == 200 and r4.json()["namn"] == "Autodiarium"

    # Alla ändringar är loggade i audit_logg
    c = sqlite3.connect(db)
    rader = c.execute(
        "SELECT rad_id, atgard FROM audit_logg WHERE tabell = 'installning' AND rad_id LIKE 'varumarke_%'"
    ).fetchall()
    c.close()
    assert len(rader) >= 5


def test_varumarke_behorighet_och_validering(env):
    """Endast SYSADMIN får ändra varumärke; SVG, trasiga filer, för stora filer och ogiltiga namn avvisas."""
    client, _ = env
    png = _png_bytes()

    for roll in ("ADMIN", "BESLUTSFATTARE", "REVISOR", "EHT", "HUVUDMAN"):
        logga_in(client, roll)
        r = client.post(
            "/api/installningar/varumarke",
            data={"varumarke_namn": "Kapat namn"},
            files={"logga": ("a.png", png, "image/png")},
            headers=_h(client),
        )
        assert r.status_code == 403, (roll, r.status_code)

    # ADMIN (inte SYSADMIN) ser inte varumärkesformuläret på /installningar
    logga_in(client, "ADMIN")
    assert "api/installningar/varumarke" not in client.get("/installningar").text

    logga_in(client, "SYSADMIN")
    # SVG (XSS-risk) ska nekas med 400
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    r_svg = client.post(
        "/api/installningar/varumarke",
        files={"logga": ("logo.svg", svg, "image/svg+xml")},
        headers=_h(client),
    )
    assert r_svg.status_code == 400 and r_svg.headers.get("X-Fel-Falt") == "logga"

    # Förklädd trasig PNG ska nekas med 400
    r_trasig = client.post(
        "/api/installningar/varumarke",
        files={"logga": ("fake.png", b"\x89PNG\r\n\x1a\ninte-en-bild", "image/png")},
        headers=_h(client),
    )
    assert r_trasig.status_code == 400 and r_trasig.headers.get("X-Fel-Falt") == "logga"

    # För stor fil (>2 MB) ska nekas med 413
    r_stor = client.post(
        "/api/installningar/varumarke",
        files={"logga": ("stor.png", b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024 + 10), "image/png")},
        headers=_h(client),
    )
    assert r_stor.status_code == 413

    # Ogiltigt namn (för långt eller med HTML-tecken) ska nekas med 400
    for namn in ("A" * 61, "Skola <script>"):
        r_namn = client.post("/api/installningar/varumarke", data={"varumarke_namn": namn}, headers=_h(client))
        assert r_namn.status_code == 400 and r_namn.headers.get("X-Fel-Falt") == "varumarke_namn"

    # Direkt PUT /api/installningar för varumarke_logga_sha ska avvisas
    r_put = client.put(
        "/api/installningar",
        json={"varumarke_logga_sha": "a" * 64},
        headers=_h(client),
    )
    assert r_put.status_code == 400


def test_sidhuvud_visar_autodiarium_och_skola_samt_lankar_alltid_till_huvudsidan(env):
    """Beslut av användaren 2026-11-23: sidhuvudet visar alltid Autodiariums namn + logga som länk till huvudsidan,
    tillsammans med skolans namn och uppladdad skollogga."""
    client, _ = env

    # Utan inloggning: Autodiarium + logga är fortfarande en klickbar länk till huvudsidan (/), med skolans namn bredvid
    for vag in ("/lamna-in", "/hjalp", "/wiki"):
        s = BeautifulSoup(client.get(vag).text, "html.parser")
        topp = s.select_one("header.topp")
        lank = topp.select_one(".marke-grupp a.marke")
        assert lank is not None and lank["href"] == "/", vag
        assert lank.select_one(".marke-app").get_text(strip=True) == "Autodiarium"
        assert "/static/favicon.svg" in lank.select_one("img.marke-logga")["src"]
        assert topp.select_one(".marke-skola-namn").get_text(strip=True) == "Exempelskolan AB"

    # Inloggade roller: rätt huvudsida per roll + skolans namn
    for roll, hem in (("ADMIN", "/"), ("EHT", "/eht"), ("HUVUDMAN", "/huvudman")):
        logga_in(client, roll)
        s = BeautifulSoup(client.get(hem).text, "html.parser")
        lank = s.select_one("header.topp .marke-grupp a.marke")
        assert lank is not None and lank["href"] == hem, roll
        assert lank.select_one(".marke-app").get_text(strip=True) == "Autodiarium"
        assert s.select_one("header.topp .marke-skola-namn").get_text(strip=True) == "Exempelskolan AB"

    # Med egen skollogga och eget namn: båda Autodiarium och skolan + skolloggan syns tillsammans i sidhuvudet
    logga_in(client, "SYSADMIN")
    r = client.post(
        "/api/installningar/varumarke",
        data={"varumarke_namn": "Solbacka Friskola"},
        files={"logga": ("solbacka.png", _png_bytes(), "image/png")},
        headers=_h(client),
    )
    assert r.status_code == 200, r.text

    for roll, hem in (("ADMIN", "/"), ("EHT", "/eht"), ("HUVUDMAN", "/huvudman")):
        logga_in(client, roll)
        s = BeautifulSoup(client.get(hem).text, "html.parser")
        lank = s.select_one("header.topp .marke-grupp a.marke")
        assert lank["href"] == hem and lank.select_one(".marke-app").get_text(strip=True) == "Autodiarium"
        assert "/static/favicon.svg" in lank.select_one("img.marke-logga")["src"]
        skola_del = s.select_one("header.topp .marke-skola-del")
        assert skola_del is not None
        assert "/varumarke/logga?v=" in skola_del.select_one("img.marke-skola-logga")["src"]
        assert skola_del.select_one(".marke-skola-namn").get_text(strip=True) == "Solbacka Friskola"

    # Rensa varumarke_namn och ändra huvudman_namn via ADMIN: sidhuvudet uppdateras direkt (cache rensad)
    logga_in(client, "SYSADMIN")
    assert client.post("/api/installningar/varumarke", data={"varumarke_namn": ""}, headers=_h(client)).status_code == 200
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/uppgifter", data={"huvudman_namn": "Ekdunge Skola"}, headers=_h(client)).status_code == 200
    s_ny = BeautifulSoup(client.get("/").text, "html.parser")
    assert s_ny.select_one("header.topp .marke-skola-namn").get_text(strip=True) == "Ekdunge Skola"
