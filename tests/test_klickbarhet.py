"""Gate (senior): en människa ska kunna klicka sig igenom allt.

Varje länk som en roll ser ska ge en riktig sida (aldrig JSON eller fel), varje fält ska ha en
etikett, och varje knapp ska fungera. Flödena testas i den ordning en människa klickar.
"""
import json
import re
import sqlite3
from collections import deque
from urllib.parse import urldefrag, urlencode

import pytest
from bs4 import BeautifulSoup
from lxml import html as lxml_html

from test_ui_flows import KOD, env, htmx_post, hx_element, logga_in, rader, sekretess_kontroll  # noqa: F401

FILTYPER = {"/filer/": ("application/pdf", "image/", "message/", "text/plain", "text/html", "application/octet-stream"),
            "/api/logg/export": ("text/csv",), "/sok.csv": ("text/csv",), "/diarieutdrag.csv": ("text/csv",), "/api/beslut/": ("application/zip",),
            "/granskning/export": ("text/csv",), "/statistik/export": ("text/", "application/", "image/"),
            "/eht/statistik/export": ("text/", "application/", "image/"),
            "/styrdokument/": ("text/html", "application/", "image/")}
_EJ_FYLDA_KLASSER = frozenset({"sekundar", "fara", "ikonknapp", "tagg", "tagg-ta-bort", "chip"})
_FARLIGA_RE = re.compile(r"^(Ta bort|Stäng av|Stäng länk|Återställ|Rensa samtalet|Logga ut på alla)", re.I)

def _klocka_i_2027(monkeypatch):
    """Testet sparar ett datum i 2027, som demodatan. Ett datum före 2027 blir FORE_2027 och ett datum efter
    i dag nekas (M7). Klockan i service ställs därför till mitten av 2027, så att testet inte beror på dagens datum."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from diarium import service
    monkeypatch.setattr(service, "stockholm_now", lambda: datetime(2027, 6, 1, 12, 0, tzinfo=ZoneInfo("Europe/Stockholm")))



def kryp(client, start="/", max_sidor=200, revisor=False, skip_prefix=(), skip_filer=False, max_per_monster=None,
         return_dom=False):
    sett, ko, sidor, monster_antal = {start}, deque([start]), {}, {}
    while ko and len(sidor) < max_sidor:
        url = ko.popleft()
        if skip_prefix and url.startswith(skip_prefix):
            continue
        fil = next((typer for prefix, typer in FILTYPER.items() if url.startswith(prefix)), None)
        if fil and skip_filer:
            continue
        if max_per_monster and not fil:
            pat = re.sub(r"/\d+", "/{id}", url.split("?")[0]) + ("?..." if "?" in url else "")
            if monster_antal.get(pat, 0) >= max_per_monster:
                continue
            monster_antal[pat] = monster_antal.get(pat, 0) + 1
        r = client.get(url, follow_redirects=False)
        if revisor and url.startswith("/filer/") and r.status_code == 403:
            continue
        assert r.status_code == 200, (url, r.status_code, r.text[:200])
        ctype = r.headers.get("content-type", "")
        if fil:
            assert ctype.startswith(fil), (url, ctype)
            continue
        assert ctype.startswith("text/html"), (url, ctype, r.text[:200])
        doc = lxml_html.fromstring(r.text)
        sidor[url] = doc if return_dom else r.text
        if revisor and url.startswith("/hjalp/handbok/") and not url.endswith("/revisor"):
            continue
        for href_raw in doc.xpath("//a/@href"):
            href = urldefrag(href_raw)[0]
            if not href.startswith("/") or href.startswith("//") or href in ("/loggut",) or href.startswith("/static/"):
                continue
            if skip_prefix and href.startswith(skip_prefix):
                continue
            if href not in sett:
                sett.add(href)
                ko.append(href)
    return sidor


def _har_foralder(el, tag):
    p = el.getparent()
    while p is not None:
        if p.tag == tag:
            return True
        p = p.getparent()
    return False


def falt_utan_etikett(html_eller_dom):
    doc = lxml_html.fromstring(html_eller_dom) if isinstance(html_eller_dom, str) else html_eller_dom
    label_for = set(doc.xpath("//label/@for"))
    saknas = []
    for f in doc.xpath("//input | //select | //textarea"):
        if f.attrib.get("type") in ("hidden", "submit", "button"):
            continue
        fid = f.attrib.get("id")
        if f.attrib.get("aria-label") or (fid and fid in label_for) or _har_foralder(f, "label"):
            continue
        saknas.append(f.attrib.get("name") or lxml_html.tostring(f, encoding="unicode")[:60])
    return saknas


def _kolla_knappregler(url, doc):
    fel = []
    for form in doc.xpath("//form"):
        fyllda = [
            " ".join(" ".join(b.itertext()).split()) for b in form.xpath(".//button")
            if not (_EJ_FYLDA_KLASSER & set((b.attrib.get("class") or "").split()))
            and b.attrib.get("type") != "button"
        ]
        if len(fyllda) > 1:
            fel.append(f"{url}: flera fyllda knappar i ett formulär: {fyllda}")
    for b in doc.xpath("//button | //a"):
        text = " ".join(" ".join(b.itertext()).split())
        if _FARLIGA_RE.match(text) and not ({"fara", "tabort"} & set((b.attrib.get("class") or "").split())):
            fel.append(f"{url}: {text!r} ska vara röd (fara)")
    return fel


@pytest.mark.parametrize("roll", ["ADMIN", "BESLUTSFATTARE", "REVISOR"])
def test_alla_lankar_ger_riktiga_sidor_och_alla_falt_har_etikett(env, roll):
    client, _ = env
    logga_in(client, roll)
    skip = () if roll == "ADMIN" else ("/wiki/", "/hjalp/dokument/", "/hjalp/externa/")
    sidor = kryp(client, revisor=(roll == "REVISOR"), skip_prefix=skip, max_per_monster=5, return_dom=True)
    assert len(sidor) > 10, sorted(sidor)
    knappfel = []
    for url, doc in sidor.items():
        assert not falt_utan_etikett(doc), (url, falt_utan_etikett(doc))
        if not url.startswith(("/wiki", "/hjalp")):
            knappfel.extend(_kolla_knappregler(url, doc))
    assert not knappfel, "\n".join(knappfel)


@pytest.mark.parametrize("roll", ["ADMIN", "BESLUTSFATTARE"])
def test_alla_knappar_pa_alla_sidor_fungerar(env, roll):
    client, _ = env
    logga_in(client, roll)
    sidor = kryp(client, skip_prefix=("/wiki", "/hjalp"), skip_filer=True, max_per_monster=3)
    korda_par = {}
    har_postat = False
    for url, html in sidor.items():
        els = hx_element(html)
        if not els:
            continue
        url_pat = re.sub(r"/\d+", "/{id}", url.split("?")[0])
        # Hoppa över ny GET om alla knapptyper på sidan redan är prövade 3 gånger.
        kvar = [e for e in els if not e.has_attr("data-fylls-av-js")
                and korda_par.get((url_pat, re.sub(r"/\d+", "/{id}", e["hx-post"].split("?")[0])), 0) < 3]
        if not kvar:
            continue
        farsk_html = client.get(url, follow_redirects=False).text if har_postat else html
        for el in hx_element(farsk_html):
            if el.has_attr("data-fylls-av-js"):
                continue
            post_pat = re.sub(r"/\d+", "/{id}", el["hx-post"].split("?")[0])
            nyckel = (url_pat, post_pat)
            if korda_par.get(nyckel, 0) >= 3:
                continue
            korda_par[nyckel] = korda_par.get(nyckel, 0) + 1
            r = htmx_post(client, farsk_html, el, kod=KOD[roll][1])
            har_postat = True
            ok = r.status_code < 400 or r.status_code == 409 or (r.status_code == 400 and el.has_attr("data-kraver-inmatning"))
            assert ok, (roll, url, el["hx-post"], r.status_code, r.text[:200])


def _knapp(client, url, del_av_url):
    html = client.get(url, follow_redirects=False).text
    el = [e for e in hx_element(html) if del_av_url in e["hx-post"]]
    assert el, (url, del_av_url, [e["hx-post"] for e in hx_element(html)])
    return html, el[0]


def som_webblasare(form):
    data = {}
    for i in form.find_all(["input", "select", "textarea"]):
        n = i.get("name")
        if not n or i.get("type") in ("submit", "button"):
            continue
        if i.get("type") in ("checkbox", "radio"):
            if i.has_attr("checked"):
                data.setdefault(n, []).append(i.get("value", "on"))
            continue
        if i.name == "select":
            opt = i.find("option", selected=True) or i.find("option")
            v = opt.get("value", opt.text) if opt else ""
        else:
            v = i.get("value") or i.text or ""
        data.setdefault(n, []).append(v)
    return data


def _spara(client, hid, andra, godkann=False):
    soup = BeautifulSoup(client.get(f"/handlingar/{hid}", follow_redirects=False).text, "html.parser")
    form = soup.find("form", id="uppgifter")
    assert form is not None and not form.find(attrs={"name": "orsak"})
    data = som_webblasare(form)
    data.update(andra)
    url = f"/api/handlingar/{hid}" + ("?godkann=1" if godkann else "")
    return client.post(url, data=data, headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)


def test_idag_begaran_visning_avsluta_tema_revisor_och_fel(env):
    """Samlar läsande kontroller: Idag-rader, begäransidan + hopfälld text, avslutsknapp, statiska adresser, revisor och felformat."""
    client, db = env
    logga_in(client, "ADMIN")

    # Idag-rader och Skapa-formulär + tema/statisk hash.
    idag_html = client.get("/", follow_redirects=False).text
    assert re.search(r'/static/app\.css\?v=[0-9a-f]{10}"', idag_html)
    assert client.get("/tema.css").headers["cache-control"] == "private, no-cache"
    soup = BeautifulSoup(idag_html, "html.parser")
    rader_ = soup.select("#att-granska tbody tr")
    assert rader_ and all(r.find("a", href=lambda h: h and h.startswith("/handlingar/")) for r in rader_)
    assert any(a["href"].startswith("/begaran/") for a in soup.select("#att-gora li a"))
    assert soup.find("a", href="/skapa")
    skapa = BeautifulSoup(client.get("/skapa", follow_redirects=False).text, "html.parser")
    assert skapa.find(attrs={"hx-post": "/api/skapa/filer"}) and skapa.find(attrs={"hx-post": "/api/begaran"})

    # Begäransidan visar hela brevet, bakgrunden, hopfälld sammanfattning först, och sökandekortet.
    bid = rader(db, "SELECT b.id FROM begaran b JOIN handling h ON h.id = b.kalla_handling_id "
                    "WHERE h.avsandare LIKE '%karin.s@%' ORDER BY b.id LIMIT 1")
    assert bid
    s_beg = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert "karin.s@example.se" in s_beg.get_text(" ") and "Elsa" in s_beg.select_one("#begaran-text").get_text()
    bak = s_beg.select_one("#bakgrund")
    assert bak and "kränkande behandling" in bak.get_text().lower() and s_beg.select_one("ol.steg li[aria-current=step]")
    vad = s_beg.select_one("details#begaran-text")
    assert vad is not None and not vad.has_attr("open") and vad.has_attr("data-minns")
    assert vad.select_one("summary .begaran-kort").get_text(strip=True)
    ordning = [e["id"] for e in (s_beg.select_one("main") or s_beg).find_all(["details", "section"]) if e.get("id")]
    assert ordning.index("begaran-text") < ordning.index("valda") and s_beg.select_one("#sokande-kort details#sokande")

    # Avsluta heter Godkänn och avsluta ärendet.
    aid = rader(db, "SELECT id FROM arende WHERE status = 'OPPEN' AND typ = 'ARENDE' ORDER BY id LIMIT 1")
    knapp = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one('#avsluta button[type=submit]')
    assert knapp and knapp.get_text(strip=True) == "Godkänn och avsluta ärendet"

    # Revisor verifierar i webbsidan + fel i webbläsaren vs API-JSON.
    logga_in(client, "REVISOR")
    start = BeautifulSoup(client.get("/").text, "html.parser")
    hrefs = [a["href"] for a in start.select("main a[href]")]
    assert "/logg/verifiera" in hrefs and "/api/logg/verifiera" not in hrefs
    r_ver = client.get("/logg/verifiera", follow_redirects=False)
    assert r_ver.status_code == 200 and "Loggen är hel" in r_ver.text
    assert client.get("/sok", headers={"Accept": "text/html"}, follow_redirects=False).status_code == 200
    r_404 = client.get("/wiki/finns-inte", headers={"Accept": "text/html"}, follow_redirects=False)
    assert r_404.status_code == 404 and "Sidan finns inte" in r_404.text
    assert client.get("/api/logg/export", headers={"Accept": "application/json"}).status_code == 200
    client.cookies.clear()
    assert client.get("/", headers={"Accept": "text/html"}, follow_redirects=False).status_code == 303
    assert client.post("/api/granska", data={}, headers={"Accept": "text/html"}).headers["content-type"].startswith("application/json")

    # Beslutsfattare utan delegation får veta varför.
    with sqlite3.connect(db) as c:
        c.execute("UPDATE anvandare SET far_besluta = 0 WHERE roll = 'BESLUTSFATTARE'")
    logga_in(client, "BESLUTSFATTARE")
    assert rader(db, "SELECT COUNT(*) FROM begaran WHERE status = 'NY'")
    assert "du får inte besluta än" in " ".join(BeautifulSoup(client.get("/").text, "html.parser").get_text(" ").split())


def test_handling_granska_redigera_validering_rattelse_och_taggforslag(env, monkeypatch):
    _klocka_i_2027(monkeypatch)
    """Granska en handling, redigera alla fält i tabellen, ändra efter granskning, 400-validering, rättelse- och taggförslag."""
    client, db = env
    logga_in(client, "ADMIN")

    # 1. Granska en handling från handlingssidan.
    hids = [r[0] for r in sqlite3.connect(db).execute("SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 3")]
    hid1, hid2, hid3 = hids[0], hids[1], hids[2]
    html1, el1 = _knapp(client, f"/handlingar/{hid1}", "?godkann=1")
    assert "Spara och godkänn" in el1.get_text()
    assert client.post(el1["hx-post"], data=som_webblasare(el1.find_parent("form")),
                       headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 200
    assert rader(db, f"SELECT granskad_av FROM handling WHERE id = {hid1}") == "Rita Registrator"
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE granskad_av IS NULL") > 0

    # 2. Alla fält redigeras direkt i tabellen.
    form2 = BeautifulSoup(client.get(f"/handlingar/{hid2}").text, "html.parser").find("form", id="uppgifter")
    assert {"beskrivning", "datum", "riktning", "avsandare", "mottagare", "allman_status", "process_kod",
            "sekretess_lagrum", "sekretess_falt", "taggar", "kanal"} <= {i.get("name") for i in form2.find_all(["input", "select"])}
    tagg = rader(db, "SELECT namn FROM tagg WHERE godkand = 1 ORDER BY id LIMIT 1")
    tagg_id = rader(db, "SELECT id FROM tagg WHERE godkand = 1 ORDER BY id LIMIT 1")
    kid = sekretess_kontroll(client, hid2, ["OSL 23:1"])
    r2 = _spara(client, hid2, {"avsandare": "Skolverket", "riktning": "UPPRATTAD", "datum": "2027-03-01T09:30",
                               "process_kod": "3.1", "sekretess_lagrum": ["OSL 23:1"], "sekretess_falt": [],
                               "sekretess_kontroll_id": kid, "kanal": "BREV", "taggar": [str(tagg_id)],
                               "beskrivning": "Brev om skolskjuts"}, godkann=True)
    assert r2.status_code == 200, r2.text
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    h = c.execute("SELECT * FROM handling WHERE id = ?", (hid2,)).fetchone()
    assert (h["avsandare"], h["riktning"], h["process_kod"], h["kanal"], h["beskrivning"]) == (
        "Skolverket", "UPPRATTAD", "3.1", "BREV", "Brev om skolskjuts")
    assert (h["inkom_at"] or h["upprattad_at"]).startswith("2027-03-01T09:30")
    assert h["sekretess_lagrum"] == '["OSL 23:1"]' and h["sekretess_falt"] is None and h["granskad_av"] == "Rita Registrator"
    assert [r[0] for r in c.execute("SELECT t.namn FROM handling_tagg ht JOIN tagg t ON t.id = ht.tagg_id WHERE ht.handling_id = ?", (hid2,))] == [tagg]
    assert "skolskjuts" in [r[0] for r in c.execute("SELECT beskrivning FROM fts_handling WHERE fts_handling MATCH 'skolskjuts'")][0]

    # 3. Ändring efter granskning loggas utan orsak; utan ändring loggas inget.
    gid = rader(db, "SELECT id FROM handling WHERE granskad_av IS NOT NULL ORDER BY id LIMIT 1")
    gammal = rader(db, f"SELECT avsandare FROM handling WHERE id = {gid}")
    antal_r = rader(db, "SELECT COUNT(*) FROM rattelse")
    assert _spara(client, gid, {"avsandare": "Skolinspektionen"}).status_code == 200
    assert rader(db, f"SELECT avsandare FROM handling WHERE id = {gid}") == "Skolinspektionen"
    assert rader(db, "SELECT COUNT(*) FROM rattelse") == antal_r
    fore, efter, kanal = c.execute("SELECT fore, efter, kanal FROM audit_logg WHERE tabell = 'handling' "
                                   "AND rad_id = ? ORDER BY id DESC LIMIT 1", (str(gid),)).fetchone()
    c.close()
    assert json.loads(fore) == {"avsandare": gammal} and json.loads(efter) == {"avsandare": "Skolinspektionen"} and kanal == "andring efter granskning"
    hist = BeautifulSoup(client.get(f"/handlingar/{gid}").text, "html.parser").find(id="andringar")
    assert hist is not None and "Skolinspektionen" in hist.find_next("table").get_text() and "Rita Registrator" in hist.find_next("table").get_text()
    n_logg = rader(db, "SELECT COUNT(*) FROM audit_logg")
    assert _spara(client, gid, {}).status_code == 200 and rader(db, "SELECT COUNT(*) FROM audit_logg") == n_logg

    # 4. Felaktiga uppgifter ger begripligt fel; datum före 2027 blir FORE_2027.
    for andra, text in (({"beskrivning": "Elev 850101-1234"}, "personnummer"), ({"beskrivning": "x" * 81}, "80 tecken"),
                        ({"datum": "igår"}, "datum"), ({"process_kod": "7.7"}, "process"),
                        ({"ny_tagg": "Finns inte alls"}, "Taggen"),
                        ({"sekretess_falt": ["avsandare"], "sekretess_lagrum": []}, "lagrum")):
        r_f = _spara(client, hid3, andra)
        assert r_f.status_code == 400 and text in r_f.json()["detail"], (andra, r_f.text)
    assert _spara(client, hid3, {"datum": "2026-12-30T10:00"}).status_code == 200
    assert rader(db, f"SELECT allman_status FROM handling WHERE id = {hid3}") == "FORE_2027"

    # 5. Rättelseförslag godkänns utan orsak; taggförslag godkänns och avslås.
    rid, rhid = [rader(db, f"SELECT {k} FROM rattelse WHERE status = 'FORSLAG' ORDER BY id LIMIT 1") for k in ("id", "handling_id")]
    nytt = rader(db, f"SELECT nytt_varde FROM rattelse WHERE id = {rid}")
    html_r, el_r = _knapp(client, f"/handlingar/{rhid}", f"/api/rattelser/{rid}/godkann")
    assert htmx_post(client, html_r, el_r).status_code == 200 and rader(db, f"SELECT status FROM rattelse WHERE id = {rid}") == "GODKAND"
    assert nytt in {rader(db, f"SELECT beskrivning FROM handling WHERE id = {rhid}"), rader(db, f"SELECT avsandare FROM handling WHERE id = {rhid}")}

    fore_t = rader(db, "SELECT COUNT(*) FROM tagg WHERE godkand = 0")
    assert fore_t >= 2
    ht1, et1 = _knapp(client, "/", "/api/taggar/")
    assert htmx_post(client, ht1, et1).status_code == 200
    ht2, et2 = _knapp(client, "/", "/avsla")
    assert htmx_post(client, ht2, et2).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM tagg WHERE godkand = 0") == fore_t - 2


def test_begaran_flode_beslut_expediera_och_starta_fran_handling(env):
    """Registrera begäran, besluta, expediera, 409 före beslut, och starta begäran från handlingssidan."""
    client, db = env
    logga_in(client, "ADMIN")
    _knapp(client, "/skapa", "/api/begaran")
    r = client.post("/api/begaran", content=urlencode([("text", "Test av flöde"), ("kanal", "TELEFON"), ("typ", "TF")]),
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"),
                             "Content-Type": "application/x-www-form-urlencoded"}, follow_redirects=False)
    assert r.status_code == 200 and rader(db, "SELECT COUNT(*) FROM begaran WHERE kanal = 'TELEFON'") == 1

    bid = rader(db, "SELECT MIN(b.id) FROM begaran b WHERE b.status = 'NY' "
                    "AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    html, el = _knapp(client, f"/beslut/{bid}", f"/api/begaran/{bid}/beslut")
    assert htmx_post(client, html, el, kod=KOD["BESLUTSFATTARE"][1]).status_code == 200
    aid = rader(db, f"SELECT arende_id FROM begaran WHERE id = {bid}")
    arende = client.get(f"/arenden/{aid}", follow_redirects=False).text
    zip_ = [a["href"] for a in BeautifulSoup(arende, "html.parser").find_all("a", href=True) if "/paket" in a["href"]]
    assert zip_ and client.get(zip_[0]).headers["content-type"] == "application/zip"

    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser").select_one(f'#att-gora a[href="/begaran/{bid}"]')
    html_e, el_e = _knapp(client, f"/begaran/{bid}", f"/api/begaran/{bid}/expediera")
    assert htmx_post(client, html_e, el_e).status_code == 200 and rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "EXPEDIERAD"
    ny = rader(db, "SELECT id FROM begaran WHERE status = 'NY' ORDER BY id LIMIT 1")
    assert client.post(f"/api/begaran/{ny}/expediera", headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 409

    # Starta begäran från handlingssidan.
    hid = rader(db, "SELECT id FROM handling WHERE avsandare LIKE '%lina.b@%'")
    html_s, el_s = _knapp(client, f"/handlingar/{hid}", "/api/begaran")
    assert htmx_post(client, html_s, el_s).status_code == 200
    bid_s = rader(db, "SELECT MAX(id) FROM begaran")
    assert rader(db, f"SELECT kalla_handling_id FROM begaran WHERE id = {bid_s}") == hid
    assert rader(db, f"SELECT kanal FROM begaran WHERE id = {bid_s}") == "MEJL"
    assert "Klagomål" in client.get(f"/begaran/{bid_s}").text or "Bussen" in client.get(f"/begaran/{bid_s}").text
    assert BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").find("a", href=f"/begaran/{bid_s}")


def test_registrator_tar_fram_handlingar_och_anvandare_avgift(env):
    """Samla handlingar till ny begäran + överlämna med kommentar, samt SYSADMIN användare & avgift."""
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/begaran", content=urlencode([("text", "Test av flöde"), ("kanal", "TELEFON"), ("typ", "TF")]),
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"),
                             "Content-Type": "application/x-www-form-urlencoded"}, follow_redirects=False)
    assert r.status_code == 200
    bid = rader(db, "SELECT MAX(id) FROM begaran")
    assert r.headers.get("HX-Redirect") == f"/begaran/{bid}"
    assert BeautifulSoup(client.get("/").text, "html.parser").select_one(f'#att-gora a[href="/begaran/{bid}"]')

    html, el = _knapp(client, f"/begaran/{bid}?q=kränkande", "/lagg-till")
    assert htmx_post(client, html, el).status_code == 200
    assert rader(db, f"SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = {bid}") == 1
    assert "kränkande" in rader(db, f"SELECT sokord FROM begaran WHERE id = {bid}")
    html, el = _knapp(client, f"/begaran/{bid}", "/ta-bort")
    assert htmx_post(client, html, el).status_code == 200 and rader(db, f"SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = {bid}") == 0
    assert not BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").find("a", href=f"/beslut/{bid}")
    html, el = _knapp(client, f"/begaran/{bid}?q=kränkande", "/lagg-till")
    htmx_post(client, html, el)
    sida = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert sida.find(attrs={"hx-post": f"/api/begaran/{bid}/till-provning"})
    bo = rader(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1")
    assert sida.find("form", attrs={"hx-post": f"/api/begaran/{bid}/kommentar"}, id=False) is not None
    assert str(bo) in [o["value"] for o in sida.select("#k-tilldela option")]
    assert client.post(f"/api/begaran/{bid}/kommentar", data={"text": "Sekretessmarkerad, kan du pröva?", "tilldela": str(bo)},
                       headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}, follow_redirects=False).status_code == 200

    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    forsta = BeautifulSoup(client.get(f"/beslut/{bid}").text, "html.parser").select_one(f".begaran#b{bid}")
    assert "Ansvarig: du" in " ".join(forsta.get_text().split()) and forsta.find(attrs={"hx-post": f"/api/begaran/{bid}/beslut"})
    assert "Sekretessmarkerad, kan du pröva?" in forsta.get_text()
    assert BeautifulSoup(client.get("/").text, "html.parser").select_one("#sedan-sist").find("a", href=f"/begaran/{bid}")

    # SYSADMIN: ny användare, dubblett 409, avgift & inloggning med den nya koden.
    client.cookies.clear()
    logga_in(client, "SYSADMIN")
    csrf = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post("/api/anvandare", data={"namn": "Ella Ersättare", "roll": "BESLUTSFATTARE", "token": "ella-kod-123",
                       "delegation_ref": "Delegationsordning 2027 p. 3"}, headers=csrf).status_code == 200
    assert "Ella Ersättare" in client.get("/installningar").text
    assert client.post("/api/anvandare", data={"namn": "Kopia", "roll": "REVISOR", "token": "ella-kod-123"}, headers=csrf).status_code == 409
    r_dup = client.post("/api/anvandare", data={"namn": "ella ersättare", "roll": "REVISOR", "token": "annan-kod-456"}, headers=csrf)
    assert r_dup.status_code == 409 and r_dup.headers.get("X-Fel-Falt") == "namn"
    assert client.post("/api/installningar/uppgifter", data={"avgift_kopia_kr_per_sida": "2,50", "avgift_fri_sidor": "9"},
                       headers=csrf).status_code in (200, 204)
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'avgift_kopia_kr_per_sida'") == "2.50"
    assert client.post("/api/installningar/uppgifter", data={"avgift_fri_sidor": "tio"}, headers=csrf).status_code == 400
    client.cookies.clear()
    assert client.post("/inlogg", data={"token": "ella-kod-123"}, follow_redirects=False).status_code == 303
