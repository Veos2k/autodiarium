"""Gate (senior): på sidan Beslut finns en guide till lagrummen, så att den som beslutar kan kontrollera att varje
lagrum är rätt: vad lagrummet skyddar, hur prövningen går till (rakt eller omvänt skaderekvisit), när det inte gäller,
och en länk till lagwikin. Beslut av användaren 2026-09-27 ("som på de andra sidorna")."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader, beslut_url, beslut_alla  # noqa: F401


def _post(client, url, data=None):
    return client.post(url, data=data or {}, headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"},
                       follow_redirects=False)


def _sida(client, db, fil=None):
    """Sidan Beslut för begäran som har filen (eller den första som väntar). En begäran per sida (2026-10-11)."""
    bid = rader(db, "SELECT bh.begaran_id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id "
                    f"JOIN begaran b ON b.id = bh.begaran_id WHERE f.id = {fil} AND b.status = 'NY' LIMIT 1") if fil else None
    r = client.get(beslut_url(db, bid))
    assert r.status_code == 200
    return BeautifulSoup(r.text, "html.parser")


def test_guide_for_lagrummen_i_beslutet(env):
    client, db = env
    from diarium.katalog import LAGRUM
    logga_in(client, "BESLUTSFATTARE")
    fil = rader(db, "SELECT id FROM fil WHERE ursprungsnamn = 'dokument_1.pdf'")
    assert _post(client, "/api/maskning", {"fil_id": str(fil), "text": "Elsa", "lagrum": "OSL 23:2 st.2"}).status_code == 200
    s = _sida(client, db, fil)
    form = s.find("form", class_="beslut")
    guide = form.find(class_="lagrumsguide")
    assert guide is not None, "guiden står i beslutsformuläret, före kontrollerna"
    text = guide.get_text(" ", strip=True)
    assert "OSL 23:2 st.2" in text and LAGRUM["OSL 23:2 st.2"]["skyddar"][:40] in text
    assert guide.find("a", href=lambda h: h and h.startswith("/wiki/osl-23"))
    assert "rakt" in text.lower() or "skada" in text.lower()
    assert LAGRUM["OSL 23:2 st.2"]["galler_inte"][:30] in text
    # Guiden kommer före kryssrutan "Varje maskning har rätt lagrum."
    html = str(form)
    assert html.index("maskning_ids") < html.index("lagrumsguide") < html.index("lagrum_varje_ruta")


def test_lagrumsvalen_forklarar_varje_lagrum(env):
    client, db = env
    from diarium.katalog import LAGRUM
    logga_in(client, "BESLUTSFATTARE")
    s = _sida(client, db, rader(db, "SELECT fil_id FROM maskning WHERE status = 'FORSLAG' ORDER BY id LIMIT 1"))  # en begäran med en maskning. Ändrat medvetet (analysen 2026-11-02, 1.3, godkänd av användaren 2026-11-03): seeden har också en godkänd maskning utan begäran; här behövs begärans förslag.
    select = s.find("select", attrs={"name": "lagrum"})
    assert select is not None
    for opt in select.find_all("option"):
        if opt.get("value", opt.get_text()) in LAGRUM:
            assert opt.get("title"), opt
    # Under valet: en rad som förklarar det valda lagrummet (app.js byter den när man väljer ett annat).
    form = select.find_parent("form")
    assert form.find(class_="lagrum-forklaring") is not None
    assert all(o.get("data-skyddar") for o in select.find_all("option") if o.get("value") in LAGRUM)
    # En enda hopfälld jämförelse av alla lagrum per handling, utanför formulären (i en tidigare version fanns två
    # likadana guider, en i varje formulär: rörigt, påpekat av användaren 2026-09-27).
    assert form.find(class_="lagrumsguide") is None
    verktyg = form.find_parent(class_="maskning-verktyg")
    alla = verktyg.find_all(class_="lagrumsguide")
    assert len(alla) == 1 and alla[0].name == "details" and not alla[0].has_attr("open")
    assert alla[0].find_parent("form") is None
    text = alla[0].get_text(" ", strip=True)
    for kod in LAGRUM:
        assert kod in text, kod
    assert "omvänt" in text.lower() and "rakt" in text.lower()
    assert len(s.find_all(class_="lagrumsguide")) == len(s.find_all(class_="maskning-verktyg")) + 1


def test_ai_utkastets_lagrum_forklaras(env):
    client, db = env
    from diarium.katalog import LAGRUM
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(beslut_alla(client, db), "html.parser")
    for utkast in s.find_all(class_="ai-utkast"):
        lank = utkast.find("a", href=lambda h: h and h.startswith("/wiki/"))
        if lank and lank.get_text(strip=True) in LAGRUM:
            assert LAGRUM[lank.get_text(strip=True)]["skyddar"][:30] in utkast.get_text(" ", strip=True)
            return
