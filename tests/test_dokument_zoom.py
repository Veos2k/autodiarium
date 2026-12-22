"""Zoom i dokument som visas i Autodiarium (uppdrag B4).

Användaren 2026-10-22: "lägg till en funktion för att zooma in i ett dokument, typ pdf-tjänsteanteckningar och
alla andra dokument som ska maskas eller bara kontrolleras. Nu blir det väldigt smått och svårt att se."

Testerna går via HTTP (inga SQL-fixturer, T1): handlingssidan och beslutsvyn ska ha zoomknappar runt
dokumentet, den nya HTML:en får inte ha inline-JS eller inline-CSS (CSP), och sidbilden ska kunna renderas
skarpare med ?skala=2 utan att behörighetskontrollen ändras.
"""
import re
import sqlite3
import struct

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401

FILTER = "/sida/1.png"


def cell(db, sql, parametrar=()):
    """En fråga, en cell: första kolumnen på första raden."""
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, parametrar).fetchone()[0]
    finally:
        c.close()


def pdf_fil(db):
    """Id på en PDF i demodatabasen och dess handling.

    Handlingen är granskad, så att förhandsvisningen av filen syns på handlingssidan.
    """
    fid = cell(db, "SELECT f.id FROM fil f JOIN handling h ON h.id = f.handling_id "
                   "WHERE f.mime = 'application/pdf' AND f.roll = 'ORIGINAL' AND h.granskad_av IS NOT NULL "
                   "ORDER BY f.id LIMIT 1")
    return fid, cell(db, "SELECT handling_id FROM fil WHERE id = ?", (fid,))


def begaran_med_rutor(db):
    """Id på en begäran som väntar på beslut och har maskningsrutor (demodatabasens begäran 3)."""
    return cell(db, "SELECT bh.begaran_id FROM begaran_handling bh JOIN begaran b ON b.id = bh.begaran_id "
                    "JOIN fil f ON f.handling_id = bh.handling_id JOIN maskning m ON m.fil_id = f.id "
                    "WHERE b.status = 'NY' GROUP BY bh.begaran_id ORDER BY bh.begaran_id LIMIT 1")


def png_storlek(data):
    """Bredd och höjd i pixlar, lästa ur PNG-headern (IHDR)."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "svarar ska vara en PNG"
    return struct.unpack(">II", data[16:24])


def zoom_bar(soup):
    """Zoommenyn (knapparna) på sidan."""
    return soup.select_one(".zoom-bar")


def zoom_ruta(soup, bar):
    """Rutan som visar dokumentet: den som zoommenyn hör ihop med."""
    assert bar is not None, "zoommenyn saknas"
    yta = soup.find(id=bar["data-zoom-for"])
    assert yta is not None, f"rutan {bar['data-zoom-for']} saknas"
    assert yta.has_attr("data-zoom"), "dokumentrutan ska gå att zooma"
    return yta


def test_handlingssidan_har_zoomknappar_runt_dokumentet(env):
    client, db = env
    logga_in(client, "ADMIN")
    _fid, hid = pdf_fil(db)
    r = client.get(f"/handlingar/{hid}")
    assert r.status_code == 200, r.text
    soup = BeautifulSoup(r.text, "html.parser")
    bar = zoom_bar(soup)
    assert bar is not None, "handlingssidan ska ha zoomknappar"
    assert bar.find("button", attrs={"aria-label": "Zooma ut"}), "knapp för att zooma ut saknas"
    assert bar.find("button", attrs={"aria-label": "Zooma in"}), "knapp för att zooma in saknas"
    assert bar.find("button", attrs={"aria-label": "Hela sidan"}), "knappen Hela sidan saknas"
    procent = bar.find(attrs={"aria-live": "polite"})
    assert procent is not None, "procentsiffran ska vara uppläst för skärmläsare"
    assert procent.get_text(strip=True) == "100 %", "startnivån ska vara 100 procent"
    assert procent.name == "button", "procentsiffran ska återställa zoomen när man klickar på den"
    # Knapparna ska ligga i samma ruta som dokumentet.
    ruta = zoom_ruta(soup, bar)
    assert ruta.select("img[src*='/sida/']"), "dokumentrutan ska innehålla sidbilderna"
    # Sidan är ett rutnät med två kolumner: knapparna och filen ska vara EN del av det, annars hamnar filen under
    # uppgifterna i stället för bredvid (fel hittat på demon 2026-10-22).
    assert bar.parent is ruta.parent and "forhand-ram" in bar.parent.get("class", []), "knappar och fil i samma ram"
    assert "handling-vy" in bar.parent.parent.get("class", [])


def test_beslutsvyn_har_zoomknappar_runt_dokumentet(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = begaran_med_rutor(db)
    r = client.get(f"/beslut/{bid}")
    assert r.status_code == 200, r.text
    soup = BeautifulSoup(r.text, "html.parser")
    bar = zoom_bar(soup)
    assert bar is not None, "beslutsvyn ska ha zoomknappar"
    assert bar.find("button", attrs={"aria-label": "Zooma ut"})
    assert bar.find("button", attrs={"aria-label": "Zooma in"})
    assert bar.find("button", attrs={"aria-label": "Hela sidan"})
    procent = bar.find(attrs={"aria-live": "polite"})
    assert procent is not None and procent.get_text(strip=True) == "100 %"
    ruta = zoom_ruta(soup, bar)
    assert ruta.select("img.sida"), "dokumentrutan ska innehålla sidbilderna"


def test_hela_sidan_har_knapp_och_gammal_text_ar_borta(env):
    """"Anpassa till bredden" gav alltid 100 procent (meningslöst) och är ersatt av "Hela sidan".

    Knappen finns på handlingssidan, den gamla texten finns inte kvar någonstans i sidan, och app.js
    har hanteraren (knappen data-zoom-hela och tangenten h). Se uppdrag Z 2026-10-23.
    """
    client, db = env
    logga_in(client, "ADMIN")
    _fid, hid = pdf_fil(db)
    r = client.get(f"/handlingar/{hid}")
    assert r.status_code == 200, r.text
    assert "Anpassa till bredden" not in r.text, "den gamla knappen ska vara borta ur sidan"
    soup = BeautifulSoup(r.text, "html.parser")
    bar = zoom_bar(soup)
    assert bar is not None, "zoommenyn saknas"
    knapp = bar.find("button", attrs={"aria-label": "Hela sidan"})
    assert knapp is not None, "knappen Hela sidan saknas"
    assert knapp.get_text(strip=True) == "Hela sidan", "knappen ska ha tydlig svensk text"
    js = client.get("/static/app.js")
    assert js.status_code == 200, js.status_code
    assert "[data-zoom-hela]" in js.text, "app.js ska ha hanteraren för knappen Hela sidan"
    assert "hela_sidan(" in js.text, "app.js ska räkna ut zoomen så att hela sidan får plats"
    assert "k === 'h'" in js.text, "tangenten h ska ge Hela sidan"
    assert "data-zoom-fit" not in js.text and "Anpassa till bredden" not in js.text, \
        "den gamla hanteraren i app.js ska vara borta"


def test_den_nya_htmlen_har_ingen_inline_js_eller_inline_css(env):
    """CSP: ingen inline-JS och ingen inline-CSS i den nya HTML:en."""
    client, db = env
    logga_in(client, "ADMIN")
    _fid, hid = pdf_fil(db)
    r = client.get(f"/handlingar/{hid}")
    assert r.status_code == 200, r.text
    soup = BeautifulSoup(r.text, "html.parser")
    bar = zoom_bar(soup)
    assert bar is not None
    html = str(bar)
    assert "style=" not in html, "inline-CSS i zoommenyn"
    assert "onclick=" not in html and "onchange=" not in html, "inline-JS i zoommenyn"
    for knapp in bar.find_all("button"):
        assert knapp.get("type") == "button", "zoomknapparna ska vara type=button"
        assert knapp.get("aria-label"), "zoomknapparna ska ha ett svenskt aria-label"


def test_zoomen_andar_bredden_och_inte_transform(env):
    """Maskrutornas koordinater räknas från getBoundingClientRect(): zoomen får inte flytta dem.

    Beviset: CSS:en använder --zoom för sidornas bredd, och ingen transform: scale.
    """
    client, _db = env
    logga_in(client, "ADMIN")
    r = client.get("/static/app.css")
    assert r.status_code == 200, r.text
    css = r.text
    assert "--zoom" in css, "zoomen ska styras med CSS-variabeln --zoom"
    assert "var(--zoom" in css, "sidornas bredd ska räknas från --zoom"
    # Kommentarerna i CSS:en räknas inte: det är själva reglerna som gäller.
    regler = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    zoom_css = regler[regler.index("--zoom"):]
    assert "transform: scale" not in zoom_css, "zoomen får inte göras med transform: scale"
    assert "transform:scale" not in zoom_css, "zoomen får inte göras med transform:scale"


def test_maskrutorna_star_i_procent_sa_de_foljer_med_zoomen(env):
    """Rutornas läge anges i procent av sidan: då följer de med när sidan blir större."""
    client, db = env
    logga_in(client, "ADMIN")
    bid = begaran_med_rutor(db)
    r = client.get(f"/beslut/{bid}")
    assert r.status_code == 200, r.text
    soup = BeautifulSoup(r.text, "html.parser")
    rutor = soup.select(".maskruta")
    assert rutor, "beslutsvyn ska visa maskningsrutor"
    for ruta in rutor:
        stil = ruta.get("style") or ""
        assert "left:" in stil and "%" in stil, f"maskrutan ska ligga i procent: {stil}"
        assert "transform" not in stil, "maskrutan får inte flyttas med en transform"


def test_sidan_kan_renderas_skaprare_med_skala(env):
    """?skala=2 ger en större bild (skarpare) än utan parametern."""
    client, db = env
    logga_in(client, "ADMIN")
    fid, _hid = pdf_fil(db)
    r = client.get(f"/filer/{fid}{FILTER}")
    assert r.status_code == 200, r.text
    assert r.headers.get("content-type", "").startswith("image/png"), r.headers.get("content-type")
    liten = png_storlek(r.content)
    r2 = client.get(f"/filer/{fid}{FILTER}?skala=2")
    assert r2.status_code == 200, r2.text
    stor = png_storlek(r2.content)
    assert stor[0] > liten[0] and stor[1] > liten[1], f"skala=2 ska ge en större bild: {liten} -> {stor}"
    assert liten[0] * 2 <= stor[0] <= liten[0] * 2 + 2, f"skala=2 ska fördubbla bredden: {liten} -> {stor}"


def test_ogiltig_skala_avvisas_eller_begransas(env):
    client, db = env
    logga_in(client, "ADMIN")
    fid, _hid = pdf_fil(db)
    for ogiltigt in ("abc", "0", "-1", "10", "1,5", ""):
        r = client.get(f"/filer/{fid}{FILTER}?skala={ogiltigt}")
        assert r.status_code in (400, 404), f"skala={ogiltigt!r} ska inte ge en bild: {r.status_code}"
        if r.status_code == 400:
            assert "skala" in r.text.lower(), f"felet ska nämna parametern: {r.text[:200]}"
            assert r.headers.get("X-Fel-Falt") == "skala", "felet ska peka ut fältet (projektets regel)"


def test_revisor_far_samma_svar_som_forut(env):
    """Negativ roll: revisorn kommer inte åt sidbilderna, och ?skala ändrar inte det."""
    client, db = env
    fid, _hid = pdf_fil(db)
    logga_in(client, "REVISOR")
    utan = client.get(f"/filer/{fid}{FILTER}")
    med = client.get(f"/filer/{fid}{FILTER}?skala=2")
    assert utan.status_code == med.status_code == 403, (utan.status_code, med.status_code)
    assert med.status_code == 403, "revisorn ska inte få en skarpare bild heller"


def test_forhandsvisning_ligger_i_full_bredd_under_uppgifterna(env):
    """Beslut av användaren 2026-11-23: uppgifter/verktyg först i kolumner och förhandsgranskningen i full bredd under."""
    client, db = env
    logga_in(client, "ADMIN")
    _fid, hid = pdf_fil(db)
    s_h = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    vy = s_h.select_one(".handling-vy.med-fil")
    assert vy is not None
    barn = [c for c in vy.find_all(recursive=False) if c.name == "div"]
    assert "handling-fakta" in barn[0].get("class", []) and "forhand-ram" in barn[1].get("class", [])
    assert s_h.select_one(".forhand-ram > h3.forhand-rubrik") is not None

    bid = begaran_med_rutor(db)
    s_b = BeautifulSoup(client.get(f"/beslut/{bid}").text, "html.parser")
    gy = s_b.select_one(".granska-yta.med-sidor")
    assert gy is not None
    gy_barn = [c for c in gy.find_all(recursive=False) if c.name == "div"]
    assert "granska-verktyg" in gy_barn[0].get("class", []) and "granska-dok" in gy_barn[1].get("class", [])

    css = client.get("/static/app.css").text
    assert ".handling-vy { display: flex; flex-direction: column;" in css
    assert ".granska-yta { display: flex; flex-direction: column;" in css
    assert ".begaran .sidor { grid-template-columns: 1fr; max-width: none;" in css

    # Beskrivning tar 2 kolumner bredvid Upprättad av (eller hela bredden när Upprättad av är dold), ?-ikoner ligger i <th>,
    # Avsändare ligger intill Mottagare och Typ av handling spänner 2 kolumner (beslut av användaren 2026-11-24).
    form_rows = s_h.select("table.fakta.redigera tr")
    assert set(["fakta-span-2", "fakta-beskrivning"]).issubset(form_rows[0].get("class", []))
    assert form_rows[0].find(id="f-beskrivning") is not None
    assert form_rows[0].find("th").select_one("details.hjalp") is not None
    assert form_rows[0].find("td").select_one("details.hjalp") is None
    assert "bara-upprattad" in form_rows[1].get("class", []) and form_rows[1].find(id="f-upprattad-av") is not None
    assert form_rows[1].find("th").select_one("details.hjalp") is not None
    assert form_rows[1].find("td").select_one("details.hjalp") is None
    rader_namn = [r.find("th").find("label").get_text(strip=True) if r.find("th").find("label") else r.find("th").get_text(strip=True) for r in form_rows]
    assert rader_namn.index("Avsändare") + 1 == rader_namn.index("Mottagare")
    typ_rad = next(r for r in form_rows if r.find(id="f-typ") is not None)
    assert "fakta-span-2" in typ_rad.get("class", [])
    assert ":has(> tr.bara-upprattad[hidden]) > tr.fakta-beskrivning" in css


def test_dokumentet_bredvid_eller_under_ar_personens_val(env):
    """GD1 (docs/plan/2026-12-22_granskning_design.md): bredvid uppgifterna från början, och valet sparas."""
    client, db = env
    logga_in(client, "ADMIN")
    _fid, hid = pdf_fil(db)
    soup = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert soup.select_one(".handling-vy.bredvid .lasram .zoom-bar")
    assert soup.select_one("[data-forhand-plats]").get_text(strip=True) == "Visa under"
    r = client.post("/api/konto/oppna-delar", data={"nyckel": "forhand-under", "oppen": "1"},
                    headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 204
    soup = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert soup.select_one(".handling-vy.med-fil") and not soup.select_one(".handling-vy.bredvid")
    assert soup.select_one("[data-forhand-plats]").get_text(strip=True) == "Visa bredvid"
