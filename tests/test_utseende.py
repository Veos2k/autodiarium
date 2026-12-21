"""Utseende: ikonplattor, ton på öppna delar, tomma lägen, flik/ikon, cache och formspråk (F1–F6, G52).

Samlar även de mindre utseendekontrollerna från tidigare separata filer (favicon, flik/titel, statisk cache,
wikiform/bredd, indrag på beslutradens märken) utan att ta bort någon kontroll.
"""
import os
import re
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

CSS = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.css"), encoding="utf-8").read()
STEGFARG = {"fas-in", "fas-samla", "fas-prova", "fas-skicka", "fas-klar"}


def _sida(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, url
    return BeautifulSoup(r.text, "html.parser")


def _ikonrader(s):
    return [d for d in s.select("details") if d.select_one(":scope > summary > .del-ikon")]


def test_css_regler_ton_fakta_knappar_hjalp_chatt_och_beslutrad():
    """Samlar rena CSS-kontroller (F1–F4, faktarutor, knapphörn, hjälpbredd, chattansikte/knappar, beslutradens indrag)."""
    # F1–F4: --ton kommer bara från steget eller texten.
    m = re.search(r"details, section, \.slapp, \.del-ikon, \.slapp-ikon \{ --ton: ([^;]+);", CSS)
    assert m and m.group(1) == "var(--fas-farg, var(--text))"
    sista = CSS[CSS.index("/* Utseende på hela webbplatsen"):]
    assert "--ton:" not in sista.replace(m.group(0), "")
    for fel in ("var(--ok)", "var(--warn)", "var(--danger)", "var(--primary)"):
        assert fel not in sista, fel

    # Tom-ruta i grått (U3/F4).
    css_tom = re.search(r"\.tom-ruta \{[^}]+\}", CSS).group(0)
    assert "--text" in css_tom and "--ok" not in css_tom

    # Faktarutor lika höga på en rad.
    regler = re.findall(r"dl\.uppgifter\.fakta-rad \{([^}]*)\}", CSS)
    assert regler and "align-items: stretch" in regler[-1]

    # Chattansikte och knappar (2026-11-19, G53).
    def rem(regel, prop):
        hit = re.search(re.escape(regel) + r"\s*\{([^}]*)\}", CSS)
        assert hit, regel
        return float(re.search(prop + r":\s*([\d.]+)rem", hit.group(1)).group(1))
    assert rem("#chatt[open] .chatt-ansikte", "width") >= 3 and rem("#chatt[open] .chatt-ansikte", "height") >= 3
    mobil = re.search(r"@media \(max-width: 640px\) \{\s*#chatt\[open\] \.chatt-ansikte\s*\{([^}]*)\}", CSS)
    assert mobil and float(re.search(r"width:\s*([\d.]+)rem", mobil.group(1)).group(1)) >= 2.5
    nollst = re.search(r"#chatt \.chatt-ansikte\s*\{([^}]*)\}", CSS)
    assert nollst and "border: 0" in nollst.group(1) and "box-shadow: none" in nollst.group(1)
    m_sk = re.search(r"\.chatt-knappar > button\[type=submit\]\s*\{([^}]*)\}", CSS)
    assert m_sk and "margin-left: auto" in m_sk.group(1) and "order: 2" in m_sk.group(1)
    m_rk = re.search(r"#chatt > \.chatt-rubrik-knappar\s*\{([^}]*)\}", CSS)
    assert m_rk and "position: absolute" in m_rk.group(1)

    # Enhetliga knapphörn utan pillerform (2026-12-03) + hjälpsidans bredd.
    assert ".bladdra-sok button { border-radius: 999px" not in CSS
    assert ".sok-panel .knapprad button[type=submit]" not in CSS
    assert ".sok-panel > .form-row > .knapprad button[type=submit]" in CSS
    for rad in CSS.splitlines():
        if "button" in rad and "999px" in rad:
            assert "klassknapp" in rad, f"Oväntad pillerformad knappregel: {rad}"
    assert ".chatt-tanker[hidden] { display: none; }" in CSS
    assert ".prosa.hjalp-innehall, .prosa.hjalp-innehall:has(table) { max-width: none; }" in CSS

    # Beslutradens indrag nollställs i märkets ruta (2026-11-09, tidigare test_beslut_rad_marke.py).
    badge = re.search(r"\.badge \{([^}]*)\}", CSS)
    assert badge and "text-indent: 0" in badge.group(1), "märket ska nollställa indraget"
    assert re.search(r"details\.handling:not\(\.chatt\):not\(\.installning\) > summary > \*[^{]*\{ text-indent: 0; \}", CSS)
    assert re.search(r"\.handling-meta \*, \.begaran-meta \*", CSS)


def test_ikoner_kort_sok_wiki_chatt_favicon_och_statisk_cache(env):
    """Samlar läsande utseendekontroller för ADMIN/SYSADMIN/EHT: U1, F1–F2, U5–U8, wikiform, chatt, favicon och cache."""
    client, _ = env

    # Favicon och statiska ikoner utan inloggning (tidigare test_favicon.py).
    r_ico = client.get("/favicon.ico")
    assert r_ico.status_code == 200 and r_ico.headers["content-type"] == "image/x-icon" and r_ico.content[:4] == b"\x00\x00\x01\x00"
    for fil, typ in (("favicon.svg", "image/svg+xml"), ("favicon-32.png", "image/png"), ("apple-touch-icon.png", "image/png")):
        rf = client.get(f"/static/{fil}")
        assert rf.status_code == 200 and rf.headers["content-type"].startswith(typ), fil
    assert BeautifulSoup(client.get("/inlogg").text, "html.parser").find("link", rel="icon", href=lambda h: h and "favicon.svg" in h)

    # ADMIN: Idag, Skapa, Inställningar, Mitt konto, arbetssidor, Sök, Wiki, statisk cache.
    logga_in(client, "ADMIN")
    r_idag = client.get("/", follow_redirects=False)
    assert r_idag.status_code == 200 and r_idag.headers["cache-control"] == "no-store"
    html_idag = r_idag.text
    for fil in ("app.css", "app.js", "htmx.min.js"):
        u = re.search(r'/static/' + re.escape(fil) + r'\?v=[0-9a-f]+', html_idag)
        assert u, f"{fil} länkas med version"
        rc = client.get(u.group(0))
        assert rc.status_code == 200 and rc.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert "immutable" not in client.get("/static/app.css").headers.get("cache-control", "")

    s = BeautifulSoup(html_idag, "html.parser")
    # F2 / U5 / U6: Idag.
    pag = s.find(id="pagaende")
    assert pag is not None and pag.select_one("summary > .del-ikon") is not None and not STEGFARG & set(pag.get("class", []))
    assert s.select_one("#att-gora-rubrik > .del-ikon svg") is not None
    assert s.select_one("#planering > summary > .del-ikon svg") is not None
    kal, gr = s.find(id="planering"), s.find(id="granska-kort")
    assert kal.name == "details" and not kal.has_attr("open") and gr.name == "details" and not gr.has_attr("open")
    # Ändrat medvetet (beslut av användaren 2026-12-21, docs/plan/2026-12-21_idag_flikar.md, IF6):
    # #granska-kort ligger nu inuti #fas-in (fliken Ta emot) utan duplicerad fas-etikett.
    assert gr.find_parent(id="fas-in") is not None and "fas-in" in gr.find_parent(id="fas-in")["class"]
    rader_k = kal.select("#kalender-snart tbody tr")
    sena = len([tr for tr in rader_k if "sen" in tr.get("class", [])])
    lage_k = kal.select_one("#planering-lage").get_text(" ", strip=True)
    if sena:
        assert re.search(rf"\b{sena} försenad(e)?\b", lage_k), lage_k
    if len(rader_k) - sena:
        assert f"{len(rader_k) - sena} på gång" in lage_k, lage_k
    tabell = [sp["class"][1] for sp in gr.select("#att-granska td.k-sakerhet .sakerhet")]
    assert tabell, "demon har handlingar att granska"
    lage_g = {sp["class"][1]: int(sp.get_text().split()[0]) for sp in gr.select("#granska-lage .sakerhet")}
    assert lage_g == {k: tabell.count(k) for k in set(tabell)}
    assert not gr.select("summary details.hjalp") and gr.select_one(".sektion-om details.hjalp")
    # Chattens ansikte och knappar (ADMIN).
    chatt = s.select_one("details#chatt")
    assert chatt.select_one(":scope > summary img.chatt-ansikte")
    hj = chatt.select_one(":scope > .chatt-rubrik-knappar > button#chatt-sidhjalp.chatt-rubrik-knapp")
    assert hj and hj["aria-label"] == "Hjälp med den här sidan"
    assert not chatt.select_one("summary #chatt-sidhjalp") and not chatt.select_one(".chatt-knappar #chatt-sidhjalp")
    assert chatt.select_one(".chatt-knappar button#chatt-rensa") and chatt.select_one(".chatt-knappar button[type=submit]")
    # ?nyss= för ogodkänd handling och skräpvärde.
    hid_ogr = s.select_one("#att-granska td.k-rubrik a")["href"].rsplit("/", 1)[1]
    s_nyss = _sida(client, f"/?nyss={hid_ogr}")
    assert not s_nyss.select_one("tr[data-nyss-godkand]")
    assert len(s_nyss.select(f'#att-granska a[href="/handlingar/{hid_ogr}"]')) == 1
    assert not _sida(client, "/?nyss=abc").select_one("tr[data-nyss-godkand]")

    # U1: Inställningar och Mitt konto.
    for url in ("/installningar", "/mitt-konto"):
        su = _sida(client, url)
        delar = su.select("details.installning")
        assert delar, url
        for d in delar:
            assert d.select_one(":scope > summary > .del-ikon svg.ikon-svg") is not None, url
            assert not STEGFARG & set(d.get("class", [])), (url, d.get("class"))

    # F1: Skapa.
    sk = _sida(client, "/skapa")
    farg = {d["id"]: STEGFARG & set(d["class"]) for d in sk.select("details.skapa-del")}
    assert farg == {"steg1": {"fas-in"}, "anteckning": {"fas-in"}, "nytt-arende": {"fas-samla"}, "ny-begaran": {"fas-in"}}
    assert len(_ikonrader(sk)) == 4 and not sk.select('[class*="ton-"]')
    assert sk.select_one("#steg1 .slapp .slapp-ikon svg") is not None
    assert sk.select_one("p.skapa-under").get_text(strip=True).startswith("Välj det som passar.")

    # U7: arbetssidorna.
    for url in ("/kalendarium", "/gallring", "/arenden/1"):
        sa = _sida(client, url)
        rubriker = sa.select("section.kort > h2")
        assert rubriker and all(h.select_one(":scope > .del-ikon svg") for h in rubriker), url

    # U8: Sök.
    sok = _sida(client, "/sok")
    celler = sok.select("table.traffar td.datumcell")
    assert celler
    for c in celler:
        text = c.get_text(" ", strip=True)
        assert "Inkommen" not in text and "Upprättad" not in text and re.fullmatch(r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?", text), text
    assert sok.select_one("form.sokform.sok-panel") and sok.select_one("select[name=riktning]")
    chips = sok.select(".snabbval a.chip")
    assert chips and all(c.select_one("svg.ikon-svg") for c in chips)
    assert sok.select_one("td.nrcell a.arende-chip[href^='/arenden/'] svg")
    assert _sida(client, "/sok?q=xyzzyfinnsinte").select_one("#resultat p.tom-ruta").get_text(strip=True).startswith("Inga handlingar matchar")

    # Wikins form (tidigare test_wiki_form.py).
    w_lista = _sida(client, "/wiki")
    assert len(w_lista.select(".hjalp-sektioner > section.kort")) >= 3 and w_lista.select_one("section.kort form.wikisok")
    w_sida = _sida(client, "/wiki/osl-4")
    assert len(w_sida.select("h1")) == 1 and "4 kap. OSL" in w_sida.h1.get_text()
    assert w_sida.select_one("article.kort.hjalp-innehall") and not w_sida.select("article h1")
    assert w_sida.select_one("article footer.wiki-kalla a[href^='https://']")
    assert _sida(client, "/wiki?q=sekretess").select("section.kort .wiki-traffar li.traff a")

    # SYSADMIN: favicon på systemadministratörens sidor.
    client.cookies.clear()
    logga_in(client, "SYSADMIN")
    for url in ("/", "/sakerhetskopia", "/installningar", "/hjalp"):
        sp = _sida(client, url)
        assert sp.find("link", rel="icon", href=lambda h: h and "favicon.svg" in h), url
        assert sp.find("link", rel="apple-touch-icon"), url

    # EHT: tomt läge i grå ruta (U3) + chattens knappar.
    client.cookies.clear()
    logga_in(client, "EHT")
    assert any("matchar sökningen" in p.get_text() for p in _sida(client, "/eht/sok?q=finnsintealls").select("p.tom-ruta"))
    chatt_eht = _sida(client, "/eht").select_one("details#chatt")
    hj_e = chatt_eht.select_one(":scope > .chatt-rubrik-knappar > button#chatt-sidhjalp.chatt-rubrik-knapp")
    assert hj_e and hj_e["aria-label"] == "Hjälp med den här sidan"
    assert not chatt_eht.select_one("summary #chatt-sidhjalp") and not chatt_eht.select_one(".chatt-knappar #chatt-sidhjalp")
    assert chatt_eht.select_one(".chatt-knappar button#chatt-rensa") and chatt_eht.select_one(".chatt-knappar button[type=submit]")

    # T3: REVISOR och BESLUTSFATTARE.
    client.cookies.clear()
    logga_in(client, "REVISOR")
    r_inst = client.get("/installningar", follow_redirects=False)
    assert r_inst.status_code in (302, 303, 403) and "del-ikon" not in r_inst.text
    assert _sida(client, "/").find(id="granska-kort") is None
    sr_sok = _sida(client, "/sok")
    assert sr_sok.select_one(".ladda-rad a.knapp") and "Diarieutdrag" not in sr_sok.select_one(".ladda-rad").get_text()
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    assert not _sida(client, f"/?nyss={hid_ogr}").select_one("#att-granska")


def test_fliken_har_alltid_autodiariums_logga_och_namn_forst(env):
    """G52 (2026-12-06, tidigare test_flik_autodiarium.py): fliken behåller alltid Autodiariums logga och namn."""
    from test_varumarke_och_inloggning import _h, _png_bytes
    client, db = env
    logga_in(client, "SYSADMIN")
    r = client.post("/api/installningar/varumarke", data={"varumarke_namn": "Solbacka Friskola"},
                    files={"logga": ("s.png", _png_bytes(), "image/png")}, headers=_h(client))
    assert r.status_code == 200, r.text

    def _flik(url):
        res = client.get(url)
        assert res.status_code == 200, (url, res.status_code)
        s = BeautifulSoup(res.text, "html.parser")
        ikoner = [l["href"] for l in s.find_all("link", rel=lambda v: v and ("icon" in v or "apple-touch-icon" in v))]
        return s.title.get_text(strip=True), ikoner, res.text

    aid = sqlite3.connect(db).execute("SELECT MIN(id) FROM arende").fetchone()[0]
    for roll, urls in {"ADMIN": ["/", "/sok", "/begaran/3", f"/arenden/{aid}", "/installningar", "/hjalp"],
                       "EHT": ["/eht"], "HUVUDMAN": ["/huvudman"], "REVISOR": ["/logg/verifiera"]}.items():
        logga_in(client, roll)
        for url in urls:
            titel, ikoner, html = _flik(url)
            assert titel.startswith("Autodiarium - ") and "Solbacka" not in titel, (roll, url, titel)
            assert ikoner and all(i.startswith("/static/") for i in ikoner), (roll, url, ikoner)
            if roll == "ADMIN" and url == "/":
                assert titel == "Autodiarium - Idag" and "/varumarke/logga?v=" in html

    client.cookies.clear()
    for url in ("/inlogg", "/glomt", "/styrdokument", "/hjalp", "/lamna-in"):
        titel, ikoner, _ = _flik(url)
        assert titel.startswith("Autodiarium - ") and "Solbacka" not in titel, (url, titel)
        assert ikoner and all(i.startswith("/static/") for i in ikoner), (url, ikoner)
        if url == "/lamna-in":
            assert titel == "Autodiarium - Personalingång"
        elif url == "/inlogg":
            assert titel == "Autodiarium - Logga in"


def _godkann(client, hid):
    from test_ui_flows import htmx_post
    html = client.get(f"/handlingar/{hid}").text
    el = BeautifulSoup(html, "html.parser").find(attrs={"hx-post": f"/api/handlingar/{hid}?godkann=1"})
    r = htmx_post(client, html, el)
    assert r.status_code == 200, r.text
    return r.headers["HX-Redirect"]


def test_nyss_godkand_star_kvar_avbockad_och_nasta_ar_markerad(env):
    """U10 (användaren 2026-11-14): efter Spara och godkänn står handlingen kvar en stund i Att granska, avbockad,
    och raden efter är markerad som nästa. Den räknas inte i antalen. Hela vägen över HTTP (T1)."""
    client, db = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/")
    rader = [tr for tr in s.select("#att-granska tbody tr") if tr.select_one("td.k-rubrik a")]
    hrefs = [tr.select_one("td.k-rubrik a")["href"] for tr in rader]
    enkla = [i for i, tr in enumerate(rader[:-1]) if tr.select_one("input.granska-check")]
    assert enkla, "en handling som går att godkänna direkt"
    i = enkla[0]
    hid = int(hrefs[i].rsplit("/", 1)[1])
    gront_fore = sum(1 for sp in s.select("#granska-lage .sakerhet"))
    ut = _godkann(client, hid)
    assert ut.endswith(f"nyss={hid}#granska-kort")
    s2 = _sida(client, ut.split("#")[0])
    spok = s2.select_one("#att-granska tr[data-nyss-godkand]")
    assert spok and "Godkänd nu" in spok.get_text() and spok.select_one(f'a[href="/handlingar/{hid}"]')
    assert not spok.select("input")
    nasta = s2.select_one("#att-granska tr[data-nasta]")
    assert nasta and nasta.select_one("td.k-rubrik a")["href"] == hrefs[i + 1]
    tal = sum(int(sp.get_text().split()[0]) for sp in s2.select("#granska-lage .sakerhet"))
    fore = sum(int(sp.get_text().split()[0]) for sp in s.select("#granska-lage .sakerhet"))
    assert tal == fore - 1 and gront_fore
    c = sqlite3.connect(db)
    c.execute("UPDATE handling SET granskad_at = '2020-01-01T00:00:00+01:00' WHERE id = ?", (hid,))
    c.commit()
    c.close()
    assert not _sida(client, f"/?nyss={hid}").select_one("tr[data-nyss-godkand]")


def test_klagomalets_steg_ar_en_tidslinje_och_revisorn_saknar_lankar(env):
    """U11 (användaren 2026-11-14): klagomålets steg är en tidslinje för beslutsfattaren och utan länkar för revisorn (T1, T3)."""
    from test_klagomal import _klagomal
    client, _ = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    h = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}
    for st, d in (("kvittera", {}), ("jav_kontrollera", {})):
        assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": st, **d}, headers=h).status_code == 200
    assert client.post(f"/api/klagomal/{aid}/fraga", data={"text": "Vilken tid gäller?"}, headers=h).status_code == 200
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "begar_yttrande", "yttrande_senast": "2027-12-01"},
                       headers=h).status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    s = _sida(client, f"/arenden/{aid}")
    k = s.select_one("#klagomal")
    steg = k.select("ol.steg-tidslinje > li")
    assert len(steg) >= 9
    nu = k.select("ol.steg-tidslinje > li.nu")
    assert len(nu) == 1 and nu[0].get("aria-current") == "step"
    assert nu[0].select_one('a[href="#klagomal-fragor"]').get_text(strip=True) == "Ditt yttrande till styrelsen"
    assert "Nu" in nu[0].select_one(".steg-nu").get_text()
    klara = k.select("ol.steg-tidslinje > li.klar")
    assert klara and all(li.select_one(".steg-punkt svg") for li in klara)
    assert "Klart:" in klara[0].get_text(" ")
    assert "steg klara" in k.select_one("#klagomal-lage").get_text() and "2027-12-01" in k.select_one("#klagomal-lage").get_text()
    assert "Nästa steg:" not in k.get_text(" ") and not k.select_one(".klagomal-tider")
    assert k.select_one("#klagomal-fragor ul.klagomal-fragor .fraga-nr").get_text(strip=True) == "a"
    for del_id in ("klagomal-fragor", "klagomal-jav", "klagomal-bilagor", "klagomal-kronologi"):
        assert k.select_one(f"#{del_id} > summary > .del-ikon svg"), del_id
        assert k.select_one(f"#{del_id} > summary > .kort-om").get_text(strip=True), del_id
    assert [dt.get_text(strip=True) for dt in s.select("dl#a-fakta > div.fakta-ruta > dt")][:4] == [
        "Typ", "Status", "Öppnat", "Bevaras till"]
    assert s.select_one("#handlingar-kort > h2#handlingar > .del-ikon svg")

    # T3: revisorn ser stegen men kan inte göra något (ingen länk i nu-steget).
    logga_in(client, "REVISOR")
    s_rev = _sida(client, f"/arenden/{aid}")
    nu_rev = s_rev.select_one("#klagomal ol.steg-tidslinje > li.nu")
    assert nu_rev is not None and not nu_rev.select("a")


def test_inloggade_chatten_ar_som_man_lamnade_den(env):
    """Användaren 2026-11-20: servern minns om chatten är öppen eller stängd mellan sidor."""
    client, _ = env
    logga_in(client, "ADMIN")
    d = _sida(client, "/").find("details", id="chatt")
    assert d["data-minns"] == "chatt" and not d.has_attr("open"), "stängd från början"
    h = {"X-CSRF": client.cookies.get("csrf", "")}
    assert client.post("/api/konto/oppna-delar", data={"nyckel": "chatt", "oppen": "1"}, headers=h).status_code == 204
    for url in ("/", "/sok", "/installningar"):
        assert _sida(client, url).find("details", id="chatt").has_attr("open"), url
    assert client.post("/api/konto/oppna-delar", data={"nyckel": "chatt", "oppen": "0"}, headers=h).status_code == 204
    assert not _sida(client, "/sok").find("details", id="chatt").has_attr("open")


def test_handlingssidan_och_eht_arendet_foljer_formspraket(env):
    """U11: handlingssidan och EHT-ärendet i samma formspråk som ärendesidan, med behörighetskontroll (T1, T3)."""
    client, db = env
    logga_in(client, "ADMIN")
    hid_granskad = sqlite3.connect(db).execute(
        "SELECT id FROM handling WHERE granskad_av IS NOT NULL AND gallrad_at IS NULL ORDER BY id LIMIT 1"
    ).fetchone()[0]
    s = _sida(client, f"/handlingar/{hid_granskad}")
    # .handling-mer är numera fällbar details.kort.fallbar (beslut av användaren 2026-12-15).
    mer = s.select_one("details.kort.fallbar.handling-mer")
    assert mer is not None and mer.select_one(":scope > summary > .del-ikon svg")
    assert s.select_one("details#andra > summary > .rad-ikon svg")
    from test_elevarende_p0 import skapa_elevarende
    logga_in(client, "EHT")
    eht_aid = skapa_elevarende(client, "KRANKNING")
    es = _sida(client, f"/eht/arenden/{eht_aid}")
    assert [dt.get_text(strip=True) for dt in es.select("dl#a-fakta.fakta-rad > div.fakta-ruta > dt")][:3] == [
        "Typ", "Inkom", "Ansvarig"]
    # #avsluta i EHT är numera stegstyrd details.kort.fallbar (beslut av användaren 2026-12-15).
    assert es.select_one("#avsluta > summary > .del-ikon svg")
    assert es.select_one("#handlingar details.lagg-till-del > summary > .rad-ikon svg")
    logga_in(client, "REVISOR")
    assert not _sida(client, f"/handlingar/{hid_granskad}").select_one("details#andra")
    assert client.get(f"/eht/arenden/{eht_aid}", follow_redirects=False).status_code in (303, 403, 404)


def test_levande_tema_och_rorelse_installning(env):
    """Bara Enhörning är levande som standard; /api/konto/rorelse styr rörlig/stilla bild per användare."""
    import json
    from pathlib import Path
    from urllib.parse import urlencode
    import diarium

    teman = json.loads((Path(diarium.__file__).parent / "content" / "teman.json").read_text(encoding="utf-8"))["teman"]
    assert [t["id"] for t in teman if t.get("levande")] == ["enhorning"]
    client, _ = env
    assert re.search(r"--bild:url\(/static/teman/enhorning\.svg\?v=[0-9a-f]{10}\)", client.get("/tema.css?tema=enhorning").text.replace(" ", ""))
    assert re.search(r"--bild:url\(/tema-bild/regnbage\.svg\?v=[0-9a-f]{10}\)", client.get("/tema.css?tema=regnbage").text.replace(" ", ""))

    logga_in(client, "SYSADMIN")
    assert 'id="rorelse"' not in client.get("/mitt-konto").text

    def bild(tema):
        return re.search(r"--bild:url\((/[^?]+)", client.get(f"/tema.css?tema={tema}").text.replace(" ", "")).group(1)

    def valj(val):
        return client.post("/api/konto/rorelse", content=urlencode({"rorelse": val}),
                           headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"), "Content-Type": "application/x-www-form-urlencoded"},
                           follow_redirects=False)

    assert bild("regnbage") == "/tema-bild/regnbage.svg" and bild("enhorning") == "/static/teman/enhorning.svg"
    assert valj("PA").status_code == 200 and bild("regnbage") == "/static/teman/regnbage.svg"
    assert valj("AV").status_code == 200 and bild("enhorning") == "/tema-bild/enhorning.svg"
    assert valj("").status_code == 200 and bild("enhorning") == "/static/teman/enhorning.svg"
    assert valj("fel").status_code == 400


def test_knappavstand_i_statuscell_och_inline_formular():
    """Knappar i td.statuscell (t.ex. Öppen + Markera som gjord) och inline-formulär får alltid tydligt luftavstånd."""
    from pathlib import Path
    import diarium
    css = (Path(diarium.__file__).parent / "static" / "app.css").read_text(encoding="utf-8")
    assert "table.traffar td.statuscell > .badge + form.inline" in css
    assert "margin-top: .45rem" in css
    assert ":where(form.inline) { display: inline-flex; flex-wrap: wrap;" in css
    assert ":where(:not(.knapprad)) > form + form.inline { margin-top: .5rem; }" in css
