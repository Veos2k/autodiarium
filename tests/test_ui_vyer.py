"""Gate (senior): de tre vyerna enligt designdokumentet (\"Tre vyer\", R12, WCAG-grunder).

Bygger på seed_demo och htmx-emulatorn i test_ui_flows. Rör inte filen – ändra produkten.
"""
import os
import re
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, htmx_post, logga_in, rader, beslut_url, beslut_alla  # noqa: F401  (env är en fixture)

ISO = re.compile(r"\d{4}-\d\d-\d\dT\d\d")
RAA_ENUM = re.compile(r"\b(ALLMAN|OPPEN|BEGARAN_GDPR|BEGARAN_TF|FORSLAG_KLART|NY|EJ_ALLMAN|INKOMMEN|UPPRATTAD)\b")


def text(html):
    soup = BeautifulSoup(html, "html.parser")
    for s in soup(["script", "style"]):
        s.decompose()
    return soup.get_text(" ", strip=True)


def sida(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code)
    return r.text


# ---------- A: Idag, Sök, ärende, handling, meny, hjälp ----------

def test_datum_visas_lasbart(env):
    client, _ = env
    logga_in(client, "ADMIN")
    for url in ("/", "/sok?q=faktura", "/arenden/1"):
        t = text(sida(client, url))
        assert not ISO.search(t), (url, ISO.search(t).group(0))
        assert not re.search(r"\d\d:\d\d:\d\d\.\d+", t), url


def test_inga_raa_koder_i_vyerna(env):
    client, db = env
    logga_in(client, "ADMIN")
    for url in ("/", "/sok?q=faktura", "/arenden/1", "/arenden/2", beslut_url(db)):
        t = text(sida(client, url))
        assert not RAA_ENUM.search(t), (url, RAA_ENUM.search(t).group(0))


def test_idag_tabell_ar_hel(env):
    client, _ = env
    logga_in(client, "ADMIN")
    soup = BeautifulSoup(sida(client, "/"), "html.parser")
    tabell = soup.select_one("#att-granska")
    assert tabell is not None, "tabellen Att granska ska ha id=att-granska"
    th = len(tabell.select("thead th, tr th"))
    rader_ = tabell.select("tbody tr")
    assert rader_, "inga rader att granska"
    for tr in rader_:
        assert len(tr.find_all("td")) == th, "varje rad ska ha lika många celler som rubriker"
        cb = tr.select_one("input[type=checkbox][name=handling_ids]")
        assert cb is not None and cb.get("value", "").isdigit()
        assert tr.find("label") or cb.get("aria-label"), "kryssrutan behöver en etikett (WCAG)"


def test_idag_att_gora_har_fas_och_tidsmal(env):
    client, _ = env
    logga_in(client, "ADMIN")
    soup = BeautifulSoup(sida(client, "/"), "html.parser")
    rader_ = soup.select("#att-gora ul.att-gora li")
    beg = [li for li in rader_ if li.a["href"].startswith("/begaran/")]
    assert len(beg) >= 3
    for li in rader_:
        # Färgen för fasen har alltid sitt namn i text bredvid sig (WCAG 1.4.1).
        fas = li.find_parent(class_="att-gora-fas").select_one("h3 .fas")
        assert fas and re.search(r"fas-(in|samla|prova|skicka|klar)", " ".join(fas["class"]))
        assert fas.get_text().strip() in ("Ta emot", "Samla handlingar", "Pröva och besluta", "Skicka")
    for li in beg:
        assert re.search(r"(arbetsdagar? kvar|Senast i dag|Försenad)", li.get_text()), li.get_text()
    # Det som är bråttom kommer först: ordningen följer tidsmålet.
    # GDPR-begäran syns som sådan i Att göra nu (listan med alla begäran finns inte längre, 2026-10-11).
    assert any("(GDPR)" in li.get_text() for li in beg)


def test_sok_visar_sekretessmarkering_och_lankar_till_handling(env):
    client, _ = env
    logga_in(client, "ADMIN")
    soup = BeautifulSoup(sida(client, "/sok?q=kränkande"), "html.parser")
    rad = [tr for tr in soup.select("tbody tr") if "Anmälan" in tr.get_text()]
    assert rad, "sökträffen saknas"
    assert "OSL 23:2" in rad[0].get_text(), "R12: sekretessmarkeringen ska synas i sökträffar"
    href = rad[0].find("a")["href"]
    assert re.fullmatch(r"/handlingar/\d+", href), href
    t = text(sida(client, href))
    for maste in ("Anmälan – kränkande behandling – åk 4B", "OSL 23:2", "Kränkande behandling – åk 4B"):
        assert maste in t, maste  # beskrivning, lagrum, ärendets rubrik
    taggar = BeautifulSoup(sida(client, href), "html.parser").select_one(".taggar")
    assert taggar is not None and "Kränkande behandling" in taggar.get_text() and "Anmälan" in taggar.get_text()


def test_handlingssida_har_fil_och_rattaknapp(env):
    client, db = env
    logga_in(client, "ADMIN")
    html = sida(client, "/handlingar/14")
    soup = BeautifulSoup(html, "html.parser")
    fil = [a["href"] for a in soup.find_all("a", href=True) if a["href"].startswith("/filer/")]
    assert fil, "länk till filen saknas"
    r = client.get(fil[0], follow_redirects=False)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/pdf")
    form = soup.find("form", id="uppgifter")
    assert form is not None, "fälten ska gå att ändra direkt på handlingssidan"
    assert form.find(attrs={"name": "orsak"}) is None, "ingen orsak ska krävas"


def test_revisor_far_inte_se_handling_eller_fil(env):
    """C1: REVISOR ser metadata på /handlingar/{id} men filinnehåll kräver skäl."""
    client, _ = env
    logga_in(client, "REVISOR")
    # Metadata syns
    assert client.get("/handlingar/1", follow_redirects=False).status_code == 200
    # Filinnehåll kräver skäl. Ändrat medvetet (2026-11-16): provet väljer ett dokument vars handling inte är
    # sekretessmarkerad, eftersom ett markerat dokument nu ger 403 (fynd 2026-11-16, se
    # tests/test_sekretess_kontroll.py). Påståendet om skälformuläret är oförändrat.
    fil = rader(env[1], "SELECT f.id FROM fil f JOIN handling h ON h.id = f.handling_id "
                        "WHERE (h.sekretess_lagrum IS NULL OR h.sekretess_lagrum = '[]') LIMIT 1")
    r = client.get(f"/filer/{fil}", follow_redirects=False)
    # Skall visa "Öppna för granskning"-formulär, inte 403
    assert r.status_code == 200
    assert "skäl" in r.text.lower() or "Skäl" in r.text


def test_hjalp_rubriker_pa_svenska(env):
    client, _ = env
    logga_in(client, "ADMIN")
    soup = BeautifulSoup(sida(client, "/hjalp"), "html.parser")
    assert len(soup.find_all("h1")) == 1
    h2 = [h.get_text(strip=True) for h in soup.find_all("h2")]
    assert h2 == ["Handböcker", "För allmänheten", "Introduktion", "Dokumentmallar"], h2


# ---------- B: Beslut (Redaction Studio) ----------

def test_beslutsvyn_visar_begaran_med_handlingar(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    soup = BeautifulSoup(beslut_alla(client, db), "html.parser")
    kort = soup.select(".begaran")
    assert len(kort) >= 2, "begäran som registratorn har lämnat ska visas"
    assert not soup.find(string=lambda s: s and "registerutdrag" in s), "begäran som inte är lämnad ska inte visas"
    t = text(str(soup))
    assert "Protokoll – styrelsemöte januari" in t and "Utredning – kränkande behandling – åk 4B" in t
    assert "AI-utkast" in t, "R15: AI:ns bedömning märks AI-utkast"


def test_beslutsvyn_visar_sidbild_med_maskningsruta(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    soup = BeautifulSoup(beslut_alla(client, db), "html.parser")
    img = soup.select("img.sida")
    assert img, "sidorna ska visas som bilder (img.sida)"
    r = client.get(img[0]["src"], follow_redirects=False)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert img[0].get("alt"), "sidbilden behöver alt-text"
    rutor = soup.select(".maskruta[data-lagrum]")
    assert rutor and rutor[0]["data-lagrum"] == "OSL 23:2 st.2"
    assert "OSL 23:2 st.2" in rutor[0].get_text()


def _beslutsformular(soup, beg_nr_text):
    for f in soup.select("form.beslut"):
        if beg_nr_text in f.get_text():
            return f
    raise AssertionError("beslutsformuläret saknas")


def test_beslut_delvis_avslag_fran_vyn(env):
    """Hela vägen i webbläsaren: kryssa checklistan, välj delvis avslag, bekräfta med rutan."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    html = beslut_alla(client, db)
    soup = BeautifulSoup(html, "html.parser")
    form = _beslutsformular(soup, "Utredning – kränkande behandling")
    assert form.get("hx-post", "").startswith("/api/begaran/")
    for namn in ("typ", "maskning_ids", "andra_system", "lagrum_varje_ruta", "resten_lamnas_ut", "motivering"):
        assert form.find(attrs={"name": namn}) is not None, namn
    assert form.find(attrs={"name": "step_up"}) is None, "ingen kod i formuläret – rutan bekräftar (användaren 2026-10-12)"
    # Välj DELVIS_AVSLAG, som användaren gör.
    for radio in form.select("input[name=typ]"):
        if radio["value"] == "DELVIS_AVSLAG":
            radio["checked"] = ""
        else:
            del radio["checked"]
    typ = [r for r in form.select("input[name=typ]") if r.has_attr("checked")]
    assert [r["value"] for r in typ] == ["DELVIS_AVSLAG"]
    # Ändrat medvetet (2026-11-09): testhjälparen skickar nu det som är förvalt i listorna, som en webbläsare. Då är
    # "Lämnar du ut uppgifter som omfattas av sekretess?" förvalt till Ja, och då får svaret inte gå med e-post. En
    # beslutsfattare väljer leverans, precis som i det riktiga flödet.
    for val in form.select("select[name=onskad_form] option"):
        if val.get("value") == "REKOMMENDERAT":
            val["selected"] = ""
        else:
            val.attrs.pop("selected", None)
    r = htmx_post(client, str(soup), form)
    assert r.status_code == 200, r.text[:300]
    assert rader(db, "SELECT COUNT(*) FROM beslut WHERE typ = 'DELVIS_AVSLAG'") == 1
    assert rader(db, "SELECT status FROM maskning LIMIT 1") == "GODKAND"
    bid = rader(db, "SELECT id FROM beslut LIMIT 1")
    p = client.get(f"/api/beslut/{bid}/paket", follow_redirects=False)
    assert p.status_code == 200
    # Beslutet syns i Sök, filtret Beslut (i stället för listan Senaste beslut, 2026-10-11), och begäran har paketet.
    beg = rader(db, f"SELECT b.id FROM begaran b JOIN beslut x ON x.arende_id = b.arende_id WHERE x.id = {bid}")
    s = BeautifulSoup(sida(client, "/sok?visa=arenden&beslut=DELVIS_AVSLAG"), "html.parser")
    celler = s.select("td.beslutcell")
    assert celler and "Maskning" in celler[0].get_text() and "DELVIS_AVSLAG" not in s.get_text()
    assert re.search(r"\d{4}-\d{2}-\d{2}", celler[0].get_text())
    assert BeautifulSoup(sida(client, f"/begaran/{beg}"), "html.parser").find("a", href=f"/api/beslut/{bid}/paket")
    # Registratorn (ADMIN) skickar handlingarna, så hen får också paketet. Andra får det inte.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert BeautifulSoup(sida(client, f"/begaran/{beg}"), "html.parser").find("a", href=f"/api/beslut/{bid}/paket")
    assert client.get(f"/api/beslut/{bid}/paket", follow_redirects=False).status_code == 200
    client.cookies.clear()
    logga_in(client, "REVISOR")
    assert client.get(f"/api/beslut/{bid}/paket", follow_redirects=False).status_code == 403


def test_beslut_programmet_utan_ratt_kod_nekas(env):
    """Ett program måste visa sin kod. En människa i webben bekräftar med rutan (användaren 2026-10-12)."""
    from test_ui_flows import KOD
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    soup = BeautifulSoup(beslut_alla(client, db), "html.parser")
    form = _beslutsformular(soup, "Utredning – kränkande behandling")
    assert htmx_post(client, str(soup), form, extra={"X-Step-Up": "fel-kod",
                                                     "Authorization": "Bearer " + KOD["BESLUTSFATTARE"][1]}).status_code == 403
    assert rader(db, "SELECT COUNT(*) FROM beslut") == 0


def test_lagrum_lankar_till_lagwikin(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    for url in ("/handlingar/14", beslut_url(db, rader(db, "SELECT bh.begaran_id FROM begaran_handling bh JOIN begaran b ON b.id = bh.begaran_id WHERE bh.handling_id = 14 AND b.status = 'NY' LIMIT 1"))):
        soup = BeautifulSoup(sida(client, url), "html.parser")
        lank = [a for a in soup.find_all("a", href=True) if a["href"] == "/wiki/osl-23#p2"]
        assert lank and lank[0].get_text(strip=True).startswith("OSL 23:2"), url
        assert client.get("/wiki/osl-23", follow_redirects=False).status_code == 200


def test_hjalpbilder_finns_och_har_alt_text(env):
    import glob
    import re as _re
    client, _ = env
    logga_in(client, "ADMIN")
    bilder = []
    for p in glob.glob(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "content", "**", "*.md"), recursive=True):
        for alt, src in _re.findall(r"!\[([^\]]*)\]\(([^)]+)\)", open(p, encoding="utf-8").read()):
            bilder.append((os.path.basename(p), alt, src))
    assert len(bilder) >= 8
    for fil, alt, src in bilder:
        assert len(alt) >= 15, f"{fil}: bilden {src} behöver en beskrivande alt-text"
        r = client.get(src, follow_redirects=False)
        assert r.status_code == 200 and r.headers["content-type"] == "image/png", (fil, src)
    soup = BeautifulSoup(sida(client, "/hjalp/handbok/admin"), "html.parser")
    assert soup.select('main img[src="/static/hjalp/admin_idag.png"][alt]')


def test_listor_direkt_efter_text_blir_listor(env):
    from diarium.ui import render_markdown
    html = render_markdown("Så här gör du:\n- ett\n- två\n\n```\ntext\n- inte lista\n```")
    assert "<ul>" in html and "<li>ett</li>" in html and "- inte lista" in html
    client, _ = env
    logga_in(client, "ADMIN")
    soup = BeautifulSoup(sida(client, "/hjalp/handbok/admin"), "html.parser")
    h2 = next(h for h in soup.select("main h2") if h.get_text(strip=True) == "Daglig rutin")
    assert h2.find_next("ul") and "Att granska" in h2.find_next("ul").get_text()


def test_fel_inloggningskod_visar_inloggningssidan_med_felruta(env):
    client, _ = env
    r = client.post("/inlogg", data={"token": "ADMIN"}, follow_redirects=False)
    assert r.status_code == 401 and r.headers["content-type"].startswith("text/html")
    soup = BeautifulSoup(r.text, "html.parser")
    assert '"detail"' not in r.text                                   # ingen rå JSON-fel
    assert soup.select_one('p.fel[role="alert"]') and "Koden stämmer inte" in soup.select_one("p.fel").get_text()
    assert soup.select_one('input#token[name="token"]')
    assert "token" not in r.cookies
