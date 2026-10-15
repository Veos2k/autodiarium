"""Gate (senior): fynd från den visuella genomgången av hela webbplatsen ska inte komma tillbaka.

Inga råa koder, platshållare eller mallhuvuden i det användaren ser. Felrutor hamnar inte i knappar.
"""
import glob
import os
import re
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401

CONTENT = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "content")


def text(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code, r.text[:300])
    soup = BeautifulSoup(r.text, "html.parser")
    for s in soup(["script", "style"]):
        s.decompose()
    return soup, soup.get_text(" ", strip=True)


def test_externa_sidor_fylls_med_huvudmannens_uppgifter(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/installningar/uppgifter", data={"huvudman_telefon": "08-555 00 00"},
                    headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)
    assert r.status_code in (200, 204), r.text
    c = sqlite3.connect(db)
    c.execute("DELETE FROM installning WHERE nyckel = 'huvudman_oppettider'")
    c.commit()
    c.close()
    for f in sorted(glob.glob(os.path.join(CONTENT, "externa", "*.md"))):
        soup, t = text(client, "/hjalp/externa/" + os.path.basename(f)[:-3])
        assert "{{" not in t and "}}" not in t, f
    alla = " ".join(text(client, "/hjalp/externa/" + os.path.basename(f)[:-3])[1]
                    for f in glob.glob(os.path.join(CONTENT, "externa", "*.md")))
    assert "08-555 00 00" in alla, "sparat telefonnummer ska synas på de externa sidorna"
    assert "Exempelskolan AB" in alla
    assert "uppgift saknas: öppettider" in alla, "en uppgift som saknas ska synas tydligt"
    soup, _ = text(client, "/installningar")
    assert soup.find(attrs={"name": "huvudman_telefon"}).get("value") == "08-555 00 00"


def test_dokumentmallar_utan_mallhuvud_och_med_en_rubrik(env):
    client, _ = env
    logga_in(client, "ADMIN")
    for f in sorted(glob.glob(os.path.join(CONTENT, "dokument", "*.md"))):
        soup, t = text(client, "/hjalp/dokument/" + os.path.basename(f)[:-3])
        main = soup.find("main")
        assert "variabler:" not in t and "nar_anvands:" not in t and '["' not in t, f
        assert len(main.find_all("h1")) == 1, f
        assert "{{" not in t, f
        assert not re.search(r"\((ADMIN|BESLUTSFATTARE|REVISOR)\)", t), f


def test_inga_roa_koder_for_anvandaren(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    soup, _ = text(client, "/installningar")
    anv = soup.find("table", id="anvandare").get_text(" ")
    val = soup.find("select", id="ny-roll").get_text(" ")
    for kod in ("SYSADMIN", "ADMIN", "BESLUTSFATTARE", "REVISOR"):
        assert kod not in anv and kod not in val, kod
    _, t = text(client, "/hjalp")
    assert not re.search(r"\((ADMIN|BESLUTSFATTARE|REVISOR)\)", t)
    _, t = text(client, "/")
    assert not re.search(r"\b(amne|dokumenttyp|verksamhet)\b", t), "taggrupper ska ha svenska namn"


def test_wikin_visar_inga_kravkoder():
    for f in glob.glob(os.path.join(CONTENT, "wiki", "*.md")):
        t = open(f, encoding="utf-8").read()
        assert not re.search(r"\(R\d+\)", t), f
        assert "FORE_2027" not in t, f


def test_beslutsfattaren_far_inte_instruktion_om_falt_hen_saknar(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    hid = rader(db, "SELECT id FROM handling WHERE granskad_av IS NULL LIMIT 1")
    soup, t = text(client, f"/handlingar/{hid}")
    assert "Spara och godkänn" not in t and "Ändra direkt" not in t


def test_beslut_visar_diarienummer_och_bara_relevanta_kontroller(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    ids = [r[0] for r in sqlite3.connect(db).execute(
        "SELECT id FROM begaran b WHERE status = 'NY' AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")]
    assert ids
    for bid in ids:
        soup, t = text(client, f"/beslut/{bid}")
        sec = soup.select_one(".begaran")
        h2 = soup.find("h1").get_text(" ", strip=True)
        assert re.search(r"\d{4}-\d{4}", h2), h2
        form = sec.find("form", class_="beslut")
        if not form:
            continue
        har_rutor = form.find(attrs={"name": "maskning_ids"}) is not None
        ruta = form.find("input", attrs={"name": "lagrum_varje_ruta"})
        assert ruta is not None
        assert (ruta.get("type") == "checkbox") == har_rutor, h2


def test_epostens_datum_pa_svenska(env):
    client, db = env
    logga_in(client, "ADMIN")
    fid = rader(db, "SELECT id FROM fil WHERE ursprungsnamn LIKE '%.eml' ORDER BY id LIMIT 1")
    _, t = text(client, f"/filer/{fid}")
    assert not re.search(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun),", t)
    assert re.search(r"Skickat \d{4}-\d{2}-\d{2} \d{2}:\d{2}", t)


def test_felrutan_laggs_aldrig_i_en_knapp():
    bas = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"),
               encoding="utf-8").read()
    # Sedan 2026-09-27 (visaFel): felet läggs vid fältet, eller före knappen/knappraden, aldrig i knappen.
    assert "k.closest('.knapprad')" in bas and "rad.before(ruta)" in bas and "plats.after(ruta)" in bas


def test_kort_adress_klarar_kommatecken_i_namnet():
    from diarium.ui import kort_adress
    assert str(kort_adress("Kommunen, socialtjänsten <soc@kommunen.example>")) == \
        '<span title="soc@kommunen.example">Kommunen, socialtjänsten</span>'
    assert str(kort_adress('"Lärare, Anna" <anna@skola.example>')).endswith(">Lärare, Anna</span>")
    assert str(kort_adress("bara@adress.example")) == "bara@adress.example"
    assert "&lt;script&gt;" in str(kort_adress("<script>x</script> <a@b.se>"))


def test_idag_ar_kortlista_pa_mobil():
    css = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.css"), encoding="utf-8").read()
    assert "table.kortlista" in css
    idag = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "templates", "idag.html"), encoding="utf-8").read()
    assert 'class="kortlista"' in idag and "k-rubrik" in idag


def test_soklistan_klipps_inte():
    """Tabeller har overflow: hidden (runda hörn). Söklistan ligger i en rullande ram så att ingen kolumn klipps."""
    bas = os.path.join(os.path.dirname(__file__), "..", "src", "diarium")
    sok = open(os.path.join(bas, "templates", "sok.html"), encoding="utf-8").read()
    assert '<div class="tabellram"><table class="traffar">' in sok
    css = open(os.path.join(bas, "static", "app.css"), encoding="utf-8").read()
    assert ".tabellram { overflow-x: auto;" in css
    assert "a.sortera { color: inherit; text-decoration: none; white-space: nowrap; }" not in css



def test_samma_css_version_pa_alla_sidor():
    """Sidor med eget huvud (inloggning, fel, hämta) laddar samma version av app.css som resten (de hade en gammal).
    Sedan 2026-10-15 räknas versionen ut av statisk() från filens innehåll, så ingen mall får skriva den själv."""
    import glob
    bas = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "templates")
    for f in glob.glob(os.path.join(bas, "*.html")):
        text = open(f, encoding="utf-8").read()
        assert "/static/app.css?v=" not in text, os.path.basename(f)
        if "app.css" in text:
            assert "statisk('app.css')" in text, os.path.basename(f)
