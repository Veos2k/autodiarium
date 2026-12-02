"""Modern webbplattform i gränssnittet (docs/plan/2026-11-14_modern_webb.md). Beteendet prövas i webbläsaren med
Playwright (rapporten i planen); här låses det som syns i HTML:en och skriptet, så att det inte försvinner."""
import os
import re
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, htmx_post, logga_in  # noqa: E402,F401

STATIC = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static")


def _js(namn="app.js"):
    return open(os.path.join(STATIC, namn), encoding="utf-8").read()


def test_mappdialogen_stangs_av_webblasaren(env):
    """W1: klick utanför (closedby) och Stäng/Avbryt (form method=dialog) utan eget skript. Bara systemadminen ser den."""
    client, _ = env
    logga_in(client, "SYSADMIN")
    for sida in ("/installningar", "/sakerhetskopia"):
        s = BeautifulSoup(client.get(sida).text, "html.parser")
        d = s.select_one("dialog#mappvaljare")
        assert d is not None and d.get("closedby") == "any", sida
        form = d.find("form", recursive=False)
        assert form is not None and form.get("method") == "dialog"
        avbryt = form.select("button.mv-avbryt")
        assert len(avbryt) == 2 and all(b.get("type") is None for b in avbryt), "Stäng och Avbryt skickar formen"
        # Alla andra knappar i dialogen är type=button: de får inte stänga den.
        assert all(b.get("type") == "button" for b in form.select("button:not(.mv-avbryt)"))
        assert d.select_one("#mv-ny")["enterkeyhint"] == "done"
    js = _js()
    # Bara två ställen stänger med skript: Välj mappen, och reserven för klick utanför.
    assert js.count("dlg.close()") == 2 and ".mv-avbryt').forEach" not in js, "inga egna stänglyssnare"
    assert "'closedBy' in HTMLDialogElement.prototype" in js, "reserv för webbläsare utan closedby"
    assert "e.target === dlg" not in js, "klick i dialogens marginal stängde den"


def test_mappdialogen_syns_inte_for_registratorn(env):
    client, _ = env
    logga_in(client, "ADMIN")
    assert "mappvaljare" not in client.get("/sakerhetskopia").text


def test_enter_i_inmatningsmetod_skickar_inget():
    """W2: alla egna Enter-lyssnare som skickar eller går vidare frågar först om en IME-komposition pågår."""
    js = _js()
    assert "function komponerar(e) { return e.isComposing || e.keyCode === 229; }" in js
    # Varje keydown-lyssnare som gör något på Enter (inte bara stoppar det) använder komponerar.
    block = re.findall(r"addEventListener\(['\"]keydown['\"],[^\n]*(?:\n(?!\s*\}\);)[^\n]*){0,6}", js)
    gor = [b for b in block if re.search(r"Enter", b) and re.search(r"requestSubmit|skapa\(|laggLank|filtrera|click\(", b)]
    assert len(gor) >= 5, len(gor)
    assert all("komponerar(e)" in b for b in gor), [b[:120] for b in gor if "komponerar(e)" not in b]


def test_chattens_enter_skickar_och_tangentbordet_sager_skicka(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert s.select_one("textarea#chatt-fraga")["enterkeyhint"] == "send"


def test_kopiera_sager_fel_nar_det_inte_gick():
    """W3: kvittot "kopierad" kommer bara när kopieringen gick. Förut kom det alltid."""
    js = _js()
    blk = js[js.index("closest('[data-kopiera]')"):]
    blk = blk[:blk.index("\n});") ]
    assert "Det gick inte att kopiera" in blk
    assert "return document.execCommand('copy')" in blk, "svaret från den gamla vägen räknas"
    assert "ruta.value || ruta.textContent" not in blk, "en tömd ruta kopierade sin gamla text"


def test_visa_koden_har_ingen_tryckt_knapp(env):
    """W4: knappens text säger vad den gör. Då ingen aria-pressed (skärmläsaren sa "Dölj koden, nedtryckt")."""
    client, _ = env
    s = BeautifulSoup(client.get("/inlogg").text, "html.parser")
    k = s.select_one("#visa-kod")
    assert k is not None and k.get("aria-label") == "Visa koden" and not k.has_attr("aria-pressed")
    assert "aria-pressed" not in _js("visa-kod.js")


def test_kvitton_har_en_namngiven_ruta_fran_borjan():
    """W5: rutan för kvitton finns när sidan laddas, och ett kvitto försvinner inte medan man står på dess knapp."""
    js = _js()
    assert "ruta.setAttribute('aria-label', 'Meddelanden')" in js and "'ariaNotify' in document" in js
    assert "if (document.body) skapa(); else document.addEventListener('DOMContentLoaded', skapa);" in js
    assert "m.contains(document.activeElement)" in js


def test_textrutor_vaxer_med_css_och_skriptet_ar_reserv():
    """W6: field-sizing: content där det finns; skriptets höjd bara annars."""
    css = open(os.path.join(STATIC, "app.css"), encoding="utf-8").read()
    assert re.search(r"\.formulera-falt > textarea \{[^}]*field-sizing: content", css)
    assert "if (VAXER_SJALV ||" in _js()


def test_stegformularet_rullar_som_resten():
    """W7: ingen egen mjuk rullning med 90 px: rulla() följer menyraden och prefers-reduced-motion."""
    js = _js()
    assert "- 90;" not in js and "behavior: 'smooth'" not in js


def test_felet_ersatter_inte_faltets_hjalptext():
    """W8: felets id läggs till i aria-describedby och tas bort igen. Förut skrev felet över hjälptextens id."""
    js = _js()
    assert "setAttribute('aria-describedby', ruta.id)" not in js
    assert "lankaFel(falt, ruta.id, true)" in js and "lankaFel(f, id, false)" in js


def test_lasta_knappar_forklaras_i_texten_inte_bara_i_title():
    """W9: en låst knapp säger varför i en synlig text som knappen pekar på (title läses inte av alla och syns inte på
    mobil)."""
    mallar = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "templates")
    for namn in ("begaran.html", "eht_uppgift.html"):
        t = open(os.path.join(mallar, namn), encoding="utf-8").read()
        assert not re.search(r"disabled title=", t), namn
    eu = open(os.path.join(mallar, "eht_uppgift.html"), encoding="utf-8").read()
    assert 'disabled aria-describedby="steg-vantar"' in eu and 'id="steg-vantar"' in eu
    bg = open(os.path.join(mallar, "begaran.html"), encoding="utf-8").read()
    assert 'disabled aria-describedby="brev-hinder"' in bg and 'id="brev-hinder"' in bg


def test_htmx_laddas_utan_att_stoppa_sidan(env):
    """W10: htmx har defer, som app.js. Ordningen mellan dem är kvar (defer körs i dokumentets ordning)."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    skript = [x for x in s.select("script[src]") if "/static/" in x["src"]]
    assert skript and all(x.has_attr("defer") for x in skript), [x["src"] for x in skript]
    namn = [x["src"].split("?")[0].rsplit("/", 1)[-1] for x in skript]
    assert namn.index("htmx.min.js") < namn.index("app.js")


def test_temat_sparas_i_webblasaren_men_fragar_om_det_andrats(env):
    """W11: /tema.css har ETag och "private, no-cache". Samma tema ger 304; ett annat tema ger en ny ETag."""
    client, _ = env
    logga_in(client, "ADMIN")
    r = client.get("/tema.css")
    assert r.status_code == 200 and r.headers["cache-control"] == "private, no-cache"
    etag = r.headers["etag"]
    r2 = client.get("/tema.css", headers={"If-None-Match": etag})
    assert r2.status_code == 304 and r2.text == ""
    # Bakom Cloudflare blir ETag svag (W/"…"); webbläsaren skickar då tillbaka den svaga formen.
    assert client.get("/tema.css", headers={"If-None-Match": "W/" + etag}).status_code == 304
    andra = client.get("/tema.css?tema=enhorning")
    assert andra.headers["etag"] != etag
    assert client.get("/tema.css?tema=enhorning", headers={"If-None-Match": etag}).status_code == 200


def test_css_for_kontrastlage_mindre_rorelse_och_mobil():
    """W12–W15: Windows kontrastteman, långsamma snurror vid mindre rörelse, klockfält som följer temat, och chatten
    som ryms på en mobil."""
    css = _js("app.css")
    fc = css[css.index("@media (forced-colors: active) {\n  input[type=search]"):]
    for sel in ("input[type=search]:focus", '.nav a[aria-current="page"]', '.flikar a[aria-current="page"]',
                ".stegvis-rad li.klar", ".reglage input:checked + .reglage-spar"):
        assert sel in fc, sel
    rm = re.search(r"@media \(prefers-reduced-motion: reduce\) \{\n  \.snurra,[^}]*\}", css).group(0)
    # Ändrat medvetet (beslut av användaren 2026-12-02, docs/plan/2026-12-02_ai_status_i_fraga_ai.md):
    # button.renskriv.arbetar::before-snurran ersattes av Fråga AI:s lugna statusindikator (.chatt-aktiv-prick).
    for sel in ("#chatt-form button.upptagen::before", "button[data-skickar].htmx-request::before"):
        assert sel in rm and "animation-duration: 3s" in rm, sel
    assert ".chatt-aktiv-prick { animation-duration: 5s; }" in css
    assert "upptagen::before { animation: none; }" not in css, "chattens snurra stannar inte helt"
    tid = re.search(r"input\[type=time\] \{[^}]*\}", css).group(0)
    assert "color-scheme" not in tid, "klockfältet följer temat, inte datorns inställning"
    assert "max-height: calc(100dvh - 6rem)" in css and "overscroll-behavior: contain" in css
    assert "text-wrap: balance" in css and "text-wrap: pretty" in css


def _farg(html):
    return BeautifulSoup(html, "html.parser").select_one('meta[name="color-scheme"]')["content"]


def test_sidhuvudet_sager_om_temat_ar_morkt(env):
    """W16: <meta name="color-scheme"> följer temat, så att ett mörkt tema inte blinkar vitt innan /tema.css kommer."""
    client, _ = env
    assert _farg(client.get("/inlogg").text) == "light", "standardtemat är ljust"
    logga_in(client, "SYSADMIN")
    assert _farg(client.get("/installningar?tema=norrsken").text) == "dark", "förhandsvisningen räknas"
    sida = client.get("/installningar?tema=norrsken").text
    form = BeautifulSoup(sida, "html.parser").select_one("form[hx-post='/api/installningar/tema']")
    assert htmx_post(client, sida, form).status_code < 400
    assert _farg(client.get("/").text) == "dark"
    client.cookies.clear()
    assert _farg(client.get("/inlogg").text) == "dark", "skolans tema gäller också inloggningssidan"


def test_inloggningens_falt_ar_obligatoriska_och_koden_har_egen_form(env):
    """W17: e-post och lösenord har required (webbläsaren säger till om ett fält är tomt). Koden har en egen form, så
    att den inte kräver e-post. Inloggning med kod går fortfarande via formuläret."""
    client, _ = env
    s = BeautifulSoup(client.get("/inlogg").text, "html.parser")
    former = s.select('form[action="/inlogg"]')
    assert len(former) == 2
    assert former[0].select_one("#epost").has_attr("required") and former[0].select_one("#losenord").has_attr("required")
    assert former[0].select_one("#token") is None
    assert former[1].select_one("#token").has_attr("required") and former[1].find_parent("details", class_="kod-inlogg")
    r = client.post("/inlogg", data={"token": "admin-token"}, follow_redirects=False)
    assert r.status_code in (302, 303), r.status_code
    assert client.get("/", follow_redirects=False).status_code == 200


def test_forsta_pdf_sidan_laddas_forst():
    """W18: sida 1 av en PDF har fetchpriority=high och laddas direkt; de andra laddas när de syns."""
    t = open(os.path.join(STATIC, "..", "templates", "handling.html"), encoding="utf-8").read()
    assert '{% if n == 1 %} fetchpriority="high"{% else %} loading="lazy"{% endif %}' in t


def test_breda_tabeller_gar_att_rulla_med_tangentbordet():
    """W19: en tabellruta som rullar i sidled får tabindex, role=region och ett namn; en som inte rullar får inget."""
    js = _js()
    i = js.index("Tabeller som är bredare än sin ruta")
    del_ = js[i:i + 2200]
    for bit in ("r.tabIndex = 0", "setAttribute('role', 'region')", "setAttribute('aria-label'", "new ResizeObserver",
                "removeAttribute(a)", "htmx:afterSettle"):
        assert bit in del_, bit


def test_ingen_knapp_i_rubrikraden_pa_elevarenden(env):
    """W20: ?-ikonen för en hel del står först i delens innehåll (div.sektion-om). En <details> i en <summary> är ogiltig HTML."""
    client, _ = env
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get("/eht").text, "html.parser")
    assert not s.select("summary details, summary button, summary a"), "inget klickbart i en rubrikrad"
    # En div, inte ett p: webbläsaren stänger ett <p> före en <details>, och ikonen hamnade då utanför raden.
    om = s.select("div.sektion-om > details.hjalp")
    assert om and all(d.find_parent("details", class_="eht-fall") for d in om)


def test_rubrikrader_utan_rubriktagg_dar_ingen_hoppar_mellan_delar(env):
    """W21: Kalendariet och ärendets två åtgärdsdelar har texten i <summary> utan h2 (JAWS och TalkBack tappar den).
    Texten syns som förut."""
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/kalendarium").text, "html.parser")
    sm = s.select_one("#kalender-lista > summary")
    assert sm is not None and sm.find(["h1", "h2", "h3"]) is None
    assert sm.select_one(".sum-rubrik").get_text(strip=True) == "Alla datum framöver"
    logga_in(client, "SYSADMIN")
    sedda = 0
    import sqlite3
    with sqlite3.connect(db) as c:
        ids = [r[0] for r in c.execute("SELECT id FROM arende ORDER BY id")]
    for aid in ids:
        a = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
        for sel, text in (("#uppgifter > summary", "Ändra rubrik och typ"), ("#ta-bort-arende > summary", "Ta bort ärendet")):
            sm = a.select_one(sel)
            if sm is None:
                continue
            sedda += 1
            assert sm.find(["h1", "h2", "h3"]) is None and sm.select_one(".sum-rubrik").get_text(strip=True) == text
    assert sedda >= 2


def test_fragetecknet_tar_ingen_egen_rad():
    """W22: ?-ikonen står bredvid etiketten eller på samma rad som texten, inte ensam på en rad under ett fält
    (användaren 2026-11-14: "Om listan ? trycker ner allt en rad")."""
    mallar = os.path.join(STATIC, "..", "templates")
    for namn in os.listdir(mallar):
        t = open(os.path.join(mallar, namn), encoding="utf-8").read()
        assert not re.search(r"</select>\s*\{% call hjalp", t), namn
    css = _js("app.css")
    assert re.search(r"\.sektion-om \{ float: right;", css), "Om listan står till höger på delens första rad"
    h = open(os.path.join(mallar, "handling.html"), encoding="utf-8").read()
    assert '<th scope="row">Sekretess {% call hjalp(etikett="Om sekretessmarkeringen")' in h
    s = open(os.path.join(mallar, "skapa.html"), encoding="utf-8").read()
    assert '<div class="etikett-rad"><label for="ny-begaran-typ">Typ</label>{% call hjalp(' in s
