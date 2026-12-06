"""Gate (senior): fynd från den visuella genomgången av hela webbplatsen ska inte komma tillbaka.

Inga råa koder, platshållare eller mallhuvuden i det användaren ser. Felrutor hamnar inte i knappar."""
import glob
import os
import re
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401

BAS = os.path.join(os.path.dirname(__file__), "..", "src", "diarium")
CONTENT = os.path.join(BAS, "content")


def text(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code, r.text[:300])
    soup = BeautifulSoup(r.text, "html.parser")
    for s in soup(["script", "style"]):
        s.decompose()
    return soup, soup.get_text(" ", strip=True)


def test_visuell_statiska_filer_och_enheter():
    """Wiki utan kravkoder, app.js felrutor, kort_adress, kortlista på mobil, sok-tabellram och CSS-versioner."""
    from diarium.ui import kort_adress

    for f in glob.glob(os.path.join(CONTENT, "wiki", "*.md")):
        t = open(f, encoding="utf-8").read()
        assert not re.search(r"\(R\d+\)", t), f
        assert "FORE_2027" not in t, f

    app_js = open(os.path.join(BAS, "static", "app.js"), encoding="utf-8").read()
    assert "k.closest('.knapprad')" in app_js and "rad.before(ruta)" in app_js and "plats.after(ruta)" in app_js

    assert str(kort_adress("Kommunen, socialtjänsten <soc@kommunen.example>")) == \
        '<span title="soc@kommunen.example">Kommunen, socialtjänsten</span>'
    assert str(kort_adress('"Lärare, Anna" <anna@skola.example>')).endswith(">Lärare, Anna</span>")
    assert str(kort_adress("bara@adress.example")) == "bara@adress.example"
    assert "&lt;script&gt;" in str(kort_adress("<script>x</script> <a@b.se>"))

    css = open(os.path.join(BAS, "static", "app.css"), encoding="utf-8").read()
    assert "table.kortlista" in css and ".tabellram { overflow-x: auto;" in css
    assert "a.sortera { color: inherit; text-decoration: none; white-space: nowrap; }" not in css
    idag = open(os.path.join(BAS, "templates", "idag.html"), encoding="utf-8").read()
    assert 'class="kortlista"' in idag and "k-rubrik" in idag
    sok = open(os.path.join(BAS, "templates", "sok.html"), encoding="utf-8").read()
    assert '<div class="tabellram"><table class="traffar">' in sok

    for f in glob.glob(os.path.join(BAS, "templates", "*.html")):
        t = open(f, encoding="utf-8").read()
        assert "/static/app.css?v=" not in t, os.path.basename(f)
        if "app.css" in t:
            assert "statisk('app.css')" in t, os.path.basename(f)


def test_visuell_sidor_mallar_roller_och_epostdatum(env):
    """Externa sidor med huvudmansuppgifter, dokumentmallar, inga råa koder, beslutsfattarens sidor och svenskt epostdatum."""
    client, db = env

    # 1. ADMIN: externa sidor (varje fil hämtas en gång), dokumentmallar, svenskt e-postdatum.
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/uppgifter", data={"huvudman_telefon": "08-555 00 00"},
                       headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False).status_code in (200, 204)
    c = sqlite3.connect(db)
    c.execute("DELETE FROM installning WHERE nyckel = 'huvudman_oppettider'")
    c.commit()
    c.close()
    externa_texter = []
    for f in sorted(glob.glob(os.path.join(CONTENT, "externa", "*.md"))):
        _, t = text(client, "/hjalp/externa/" + os.path.basename(f)[:-3])
        assert "{{" not in t and "}}" not in t, f
        externa_texter.append(t)
    alla = " ".join(externa_texter)
    assert "08-555 00 00" in alla and "Exempelskolan AB" in alla and "uppgift saknas: öppettider" in alla
    soup_inst, _ = text(client, "/installningar")
    assert soup_inst.find(attrs={"name": "huvudman_telefon"}).get("value") == "08-555 00 00"

    for f in sorted(glob.glob(os.path.join(CONTENT, "dokument", "*.md"))):
        soup, t = text(client, "/hjalp/dokument/" + os.path.basename(f)[:-3])
        assert "variabler:" not in t and "nar_anvands:" not in t and '["' not in t, f
        assert len(soup.find("main").find_all("h1")) == 1 and "{{" not in t, f
        assert not re.search(r"\((ADMIN|BESLUTSFATTARE|REVISOR)\)", t), f

    fid = rader(db, "SELECT id FROM fil WHERE ursprungsnamn LIKE '%.eml' ORDER BY id LIMIT 1")
    _, t_eml = text(client, f"/filer/{fid}")
    assert not re.search(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun),", t_eml)
    assert re.search(r"Skickat \d{4}-\d{2}-\d{2} \d{2}:\d{2}", t_eml)

    # 2. SYSADMIN: inga råa rollkoder eller engelska taggrupper.
    logga_in(client, "SYSADMIN")
    soup_sys, _ = text(client, "/installningar")
    anv = soup_sys.find("table", id="anvandare").get_text(" ")
    val = soup_sys.find("select", id="ny-roll").get_text(" ")
    for kod in ("SYSADMIN", "ADMIN", "BESLUTSFATTARE", "REVISOR"):
        assert kod not in anv and kod not in val, kod
    _, t_hj = text(client, "/hjalp")
    assert not re.search(r"\((ADMIN|BESLUTSFATTARE|REVISOR)\)", t_hj)
    _, t_idag = text(client, "/")
    assert not re.search(r"\b(amne|dokumenttyp|verksamhet)\b", t_idag)

    # 3. BESLUTSFATTARE: inga registratorsinstruktioner på handling; diarienummer och relevanta kontroller på beslut.
    logga_in(client, "BESLUTSFATTARE")
    hid = rader(db, "SELECT id FROM handling WHERE granskad_av IS NULL LIMIT 1")
    _, t_h = text(client, f"/handlingar/{hid}")
    assert "Spara och godkänn" not in t_h and "Ändra direkt" not in t_h
    ids = [r[0] for r in sqlite3.connect(db).execute(
        "SELECT id FROM begaran b WHERE status = 'NY' AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")]
    assert ids
    for bid in ids:
        soup_b, _ = text(client, f"/beslut/{bid}")
        h1 = soup_b.find("h1").get_text(" ", strip=True)
        assert re.search(r"\d{4}-\d{4}", h1), h1
        form = soup_b.select_one(".begaran").find("form", class_="beslut")
        if form:
            har_rutor = form.find(attrs={"name": "maskning_ids"}) is not None
            ruta = form.find("input", attrs={"name": "lagrum_varje_ruta"})
            assert ruta is not None and (ruta.get("type") == "checkbox") == har_rutor, h1
