"""Lathunden för lärare på /lamna-in (L9 i docs/plan/2026-11-19_lamna_in.md; utseendet: docs/plan/2026-11-19_lathund.md).

Samma formspråk som resten av webbplatsen: rubrikrad med ikonplatta (U1), trafikljusets färger som brickorna på Idag →
Att granska, långa listor i två spalter, rutinen för känsliga mejl som numrerade steg och en riktig knapp för PDF:en.
Texten finns fortfarande på ett ställe (content/lathund_lamna_in.md): ingen rad får falla bort på sidan. Allt via HTTP."""
import os
import re
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env  # noqa: E402,F401
from anmal_hjalp import porten  # noqa: E402


def _lathund(client, url="/lamna-in?val=fil"):
    # Ändrat medvetet (2026-11-19, P1 i docs/plan/2026-11-19_porten.md): sidan visas bakom porten.
    porten(client)
    r = client.get(url)
    assert r.status_code == 200, r.status_code
    lat = BeautifulSoup(r.text, "html.parser").select_one("details#lathund")
    assert lat is not None
    return lat


def test_rubrikraden_har_ikon_och_vad_lathunden_svarar_pa(env):
    client, _ = env
    sm = _lathund(client).select_one(":scope > summary")
    assert sm.select_one(":scope > .del-ikon svg.ikon-svg")
    assert sm.select_one(":scope > h3").get_text(strip=True) == "Lathund för lärare"
    # Ändrat medvetet (P1-IMP-04): underrubriken anger nu att lathunden gäller förskola, fritidshem och skola.
    assert sm.select_one(":scope > .kort-om").get_text(" ", strip=True) == "Förskola, fritidshem och skola – vad ska lämnas in till diariet?"


def test_trafikljuset_ar_tre_rutor_i_ordning_med_brickor(env):
    client, _ = env
    lat = _lathund(client)
    rutor = lat.select("section.lathund-ljus")
    assert [r["class"] for r in rutor] == [["lathund-del", "lathund-ljus", f"lathund-{k}"] for k in ("GRON", "GUL", "ROD")]
    for ruta, k, text in zip(rutor, ("GRON", "GUL", "ROD"), ("Grönt", "Gult", "Rött")):
        bricka = ruta.select_one(":scope > h2 > .sakerhet")
        assert bricka is not None and f"sakerhet-{k}" in bricka["class"]
        assert bricka.get_text(strip=True).startswith(text)       # färgen står aldrig ensam (F5)
        assert ruta.select("ul > li")
        assert ruta["aria-labelledby"] == ruta.h2["id"]
    # Rubrikerna läses som förut, också med en skärmläsare.
    assert [r.h2.get_text() for r in rutor] == ["Grönt: lämna inte in", "Gult: du är osäker, lämna in", "Rött: lämna in"]


def test_kansliga_mejl_ar_numrerade_steg_och_bra_att_veta_ar_en_egen_ruta(env):
    client, _ = env
    lat = _lathund(client)
    steg = lat.select_one("section.lathund-steg")
    assert steg is not None and steg.select_one("h2 > .del-ikon svg")
    assert len(steg.select("ol > li")) == 5 and "Skicka det inte vidare" in steg.select_one("ol > li").get_text()
    info = lat.select_one("section.lathund-info")
    assert info is not None and info.select_one("h2 > .del-ikon svg") and len(info.select("ul > li")) == 3
    # Rutorna utan trafikljus har ingen färg (F2): bara klassen för delen.
    assert not lat.select("section.lathund-steg.lathund-ROD, section.lathund-info.lathund-GRON")


def test_ingen_rad_i_texten_faller_bort(env):
    from diarium import inlamning
    client, _ = env
    text = " ".join(_lathund(client).get_text(" ").split())
    md = inlamning.lathund_md()
    rader = [r.strip() for r in md.splitlines() if r.strip() and not r.startswith("#")]
    for rad in rader:
        ren = re.sub(r"^(- |\d+\. )", "", rad)
        assert " ".join(ren.split()) in text, ren


def test_pdf_ar_en_knapp_och_elevvagen_en_lank(env):
    client, db = env
    lat = _lathund(client)
    knapp = lat.select_one('a.knapp.sekundar[download][href="/lamna-in/lathund.pdf"]')
    assert knapp is not None and knapp.select_one("svg") and "PDF" in knapp.get_text()
    rod = lat.select_one("section.lathund-ROD")
    # Ändrat medvetet (P1-IMP-01): lathunden pekar nu till Kränkning och Oro för barn eller elev i stället för "Något har hänt en elev".
    assert "Oro för barn eller elev" in rod.get_text() and "Anmäl till elevhälsan" not in rod.get_text()
    assert rod.select_one('a.lathund-elev[href="/lamna-in?val=elev"]')
    assert rod.select_one('a.lathund-oro[href="/lamna-in?val=oro"]')
    # Är elevvägen avstängd finns ingen länk dit.
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('eht_anmalan', 'av')")
    c.commit()
    c.close()
    assert not _lathund(client, "/lamna-in").select_one("a.lathund-elev")


def test_lathunden_namner_inte_ai(env):
    client, _ = env
    for url in ("/lamna-in", "/lamna-in?val=fil", "/lamna-in?lathund=1"):
        assert "AI" not in _lathund(client, url).get_text()
