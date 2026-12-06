"""Modern webbplattform i gränssnittet (docs/plan/2026-11-14_modern_webb.md). Beteendet prövas i webbläsaren med
Playwright (rapporten i planen); här låses det som syns i HTML:en och skriptet, så att det inte försvinner."""
import os
import re
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, htmx_post, logga_in  # noqa: E402,F401

STATIC = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static")
MALLAR = os.path.join(STATIC, "..", "templates")


def _js(namn="app.js"):
    return open(os.path.join(STATIC, namn), encoding="utf-8").read()


def _farg(html):
    return BeautifulSoup(html, "html.parser").select_one('meta[name="color-scheme"]')["content"]


def test_modern_webb_statiska_js_css_och_mallar():
    """W2–W3, W5–W9, W12–W15, W18–W19 och W22: alla statiska JS/CSS/HTML-låsningar utan databas."""
    js = _js()
    css = _js("app.css")

    # W1 JS-del: bara två dlg.close(), closedBy-reserv, inga egna avbryt-lyssnare.
    assert js.count("dlg.close()") == 2 and ".mv-avbryt').forEach" not in js
    assert "'closedBy' in HTMLDialogElement.prototype" in js and "e.target === dlg" not in js

    # W2: IME komponerar(e) på Enter-lyssnare.
    assert "function komponerar(e) { return e.isComposing || e.keyCode === 229; }" in js
    block = re.findall(r"addEventListener\(['\"]keydown['\"],[^\n]*(?:\n(?!\s*\}\);)[^\n]*){0,6}", js)
    gor = [b for b in block if re.search(r"Enter", b) and re.search(r"requestSubmit|skapa\(|laggLank|filtrera|click\(", b)]
    assert len(gor) >= 5 and all("komponerar(e)" in b for b in gor)

    # W3: kopiera säger fel när det inte gick.
    blk = js[js.index("closest('[data-kopiera]')"):]
    blk = blk[:blk.index("\n});")]
    assert "Det gick inte att kopiera" in blk and "return document.execCommand('copy')" in blk and "ruta.value || ruta.textContent" not in blk

    # W4 JS-del.
    assert "aria-pressed" not in _js("visa-kod.js")

    # W5: kvitton har namngiven ruta från början och stannar kvar vid fokus.
    assert "ruta.setAttribute('aria-label', 'Meddelanden')" in js and "'ariaNotify' in document" in js
    assert "if (document.body) skapa(); else document.addEventListener('DOMContentLoaded', skapa);" in js
    assert "m.contains(document.activeElement)" in js

    # W6–W8: field-sizing, rulla(), aria-describedby.
    assert re.search(r"\.formulera-falt > textarea \{[^}]*field-sizing: content", css)
    assert "if (VAXER_SJALV ||" in js
    assert "- 90;" not in js and "behavior: 'smooth'" not in js
    assert "setAttribute('aria-describedby', ruta.id)" not in js
    assert "lankaFel(falt, ruta.id, true)" in js and "lankaFel(f, id, false)" in js

    # W9: låsta knappar förklaras i synlig text (aria-describedby).
    for namn in ("begaran.html", "eht_uppgift.html"):
        assert not re.search(r"disabled title=", open(os.path.join(MALLAR, namn), encoding="utf-8").read()), namn
    eu = open(os.path.join(MALLAR, "eht_uppgift.html"), encoding="utf-8").read()
    assert 'disabled aria-describedby="steg-vantar"' in eu and 'id="steg-vantar"' in eu
    bg = open(os.path.join(MALLAR, "begaran.html"), encoding="utf-8").read()
    assert 'disabled aria-describedby="brev-hinder"' in bg and 'id="brev-hinder"' in bg

    # W12–W15: forced-colors, reduced-motion, time-input, mobilchatt.
    fc = css[css.index("@media (forced-colors: active) {\n  input[type=search]"):]
    for sel in ("input[type=search]:focus", '.nav a[aria-current="page"]', '.flikar a[aria-current="page"]',
                ".stegvis-rad li.klar", ".reglage input:checked + .reglage-spar"):
        assert sel in fc, sel
    rm = re.search(r"@media \(prefers-reduced-motion: reduce\) \{\n  \.snurra,[^}]*\}", css).group(0)
    for sel in ("#chatt-form button.upptagen::before", "button[data-skickar].htmx-request::before"):
        assert sel in rm and "animation-duration: 3s" in rm, sel
    assert ".chatt-aktiv-prick { animation-duration: 5s; }" in css
    assert "upptagen::before { animation: none; }" not in css
    assert "color-scheme" not in re.search(r"input\[type=time\] \{[^}]*\}", css).group(0)
    assert "max-height: calc(100dvh - 6rem)" in css and "overscroll-behavior: contain" in css
    assert "text-wrap: balance" in css and "text-wrap: pretty" in css

    # W18–W19: första PDF-sidan fetchpriority=high; breda tabeller rullningsbara med tangentbordet.
    h_html = open(os.path.join(MALLAR, "handling.html"), encoding="utf-8").read()
    assert '{% if n == 1 %} fetchpriority="high"{% else %} loading="lazy"{% endif %}' in h_html
    i = js.index("Tabeller som är bredare än sin ruta")
    del_ = js[i:i + 2200]
    for bit in ("r.tabIndex = 0", "setAttribute('role', 'region')", "setAttribute('aria-label'", "new ResizeObserver",
                "removeAttribute(a)", "htmx:afterSettle"):
        assert bit in del_, bit

    # W22: frågetecknet tar ingen egen rad.
    for namn in os.listdir(MALLAR):
        assert not re.search(r"</select>\s*\{% call hjalp", open(os.path.join(MALLAR, namn), encoding="utf-8").read()), namn
    assert re.search(r"\.sektion-om \{ float: right;", css)
    assert '<th scope="row">Sekretess {% call hjalp(etikett="Om sekretessmarkeringen")' in h_html
    assert '<div class="etikett-rad"><label for="ny-begaran-typ">Typ</label>{% call hjalp(' in open(
        os.path.join(MALLAR, "skapa.html"), encoding="utf-8").read()


def test_modern_webb_sidor_dialog_etag_och_roller(env):
    """W1, W4, W10, W11, W17, W20 och W21: HTML-kontroller över inlogg, chatt, dialog, ETag, EHT, kalendarium och ärenden."""
    client, db = env

    # W4 & W17 (utloggad /inlogg): #visa-kod utan aria-pressed, required-fält, egen kod-form.
    s_in = BeautifulSoup(client.get("/inlogg").text, "html.parser")
    k = s_in.select_one("#visa-kod")
    assert k is not None and k.get("aria-label") == "Visa koden" and not k.has_attr("aria-pressed")
    former = s_in.select('form[action="/inlogg"]')
    assert len(former) == 2
    assert former[0].select_one("#epost").has_attr("required") and former[0].select_one("#losenord").has_attr("required")
    assert former[0].select_one("#token") is None
    assert former[1].select_one("#token").has_attr("required") and former[1].find_parent("details", class_="kod-inlogg")
    r_login = client.post("/inlogg", data={"token": "admin-token"}, follow_redirects=False)
    assert r_login.status_code in (302, 303) and client.get("/", follow_redirects=False).status_code == 200

    # ADMIN: enterkeyhint, htmx defer före app.js, /tema.css ETag 304/200, ingen mappvaljare, kalendarium summary utan h2.
    s_idag = BeautifulSoup(client.get("/").text, "html.parser")
    assert s_idag.select_one("textarea#chatt-fraga")["enterkeyhint"] == "send"
    skript = [x for x in s_idag.select("script[src]") if "/static/" in x["src"]]
    assert skript and all(x.has_attr("defer") for x in skript)
    namn = [x["src"].split("?")[0].rsplit("/", 1)[-1] for x in skript]
    assert namn.index("htmx.min.js") < namn.index("app.js")
    assert "mappvaljare" not in client.get("/sakerhetskopia").text

    r_css = client.get("/tema.css")
    assert r_css.status_code == 200 and r_css.headers["cache-control"] == "private, no-cache"
    etag = r_css.headers["etag"]
    r_304 = client.get("/tema.css", headers={"If-None-Match": etag})
    assert r_304.status_code == 304 and r_304.text == ""
    assert client.get("/tema.css", headers={"If-None-Match": "W/" + etag}).status_code == 304
    assert client.get("/tema.css?tema=enhorning").headers["etag"] != etag
    assert client.get("/tema.css?tema=enhorning", headers={"If-None-Match": etag}).status_code == 200

    sm_kal = BeautifulSoup(client.get("/kalendarium").text, "html.parser").select_one("#kalender-lista > summary")
    assert sm_kal is not None and sm_kal.find(["h1", "h2", "h3"]) is None
    assert sm_kal.select_one(".sum-rubrik").get_text(strip=True) == "Alla datum framöver"

    # W1 & W21 (SYSADMIN): mappdialog på /installningar & /sakerhetskopia; ärenden summary utan h2.
    logga_in(client, "SYSADMIN")
    for sida in ("/installningar", "/sakerhetskopia"):
        d = BeautifulSoup(client.get(sida).text, "html.parser").select_one("dialog#mappvaljare")
        assert d is not None and d.get("closedby") == "any", sida
        form = d.find("form", recursive=False)
        assert form is not None and form.get("method") == "dialog"
        avbryt = form.select("button.mv-avbryt")
        assert len(avbryt) == 2 and all(b.get("type") is None for b in avbryt)
        assert all(b.get("type") == "button" for b in form.select("button:not(.mv-avbryt)"))
        assert d.select_one("#mv-ny")["enterkeyhint"] == "done"
    with sqlite3.connect(db) as c:
        ids = [r[0] for r in c.execute("SELECT id FROM arende ORDER BY id")]
    sedda = 0
    for aid in ids:
        a = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
        for sel, text in (("#uppgifter > summary", "Ändra rubrik och typ"), ("#ta-bort-arende > summary", "Ta bort ärendet")):
            sm = a.select_one(sel)
            if sm is not None:
                sedda += 1
                assert sm.find(["h1", "h2", "h3"]) is None and sm.select_one(".sum-rubrik").get_text(strip=True) == text
    assert sedda >= 2

    # W20 (EHT): ingen knapp/details i summary på /eht.
    logga_in(client, "EHT")
    s_eht = BeautifulSoup(client.get("/eht").text, "html.parser")
    assert not s_eht.select("summary details, summary button, summary a")
    om = s_eht.select("div.sektion-om > details.hjalp")
    assert om and all(d.find_parent("details", class_="eht-fall") for d in om)


def test_sidhuvudet_sager_om_temat_ar_morkt(env):
    """W16: <meta name="color-scheme"> följer temat, även vid förhandsvisning och på /inlogg."""
    client, _ = env
    assert _farg(client.get("/inlogg").text) == "light"
    logga_in(client, "SYSADMIN")
    sida = client.get("/installningar?tema=norrsken").text
    assert _farg(sida) == "dark"
    form = BeautifulSoup(sida, "html.parser").select_one("form[hx-post='/api/installningar/tema']")
    assert htmx_post(client, sida, form).status_code < 400
    assert _farg(client.get("/").text) == "dark"
    client.cookies.clear()
    assert _farg(client.get("/inlogg").text) == "dark"
