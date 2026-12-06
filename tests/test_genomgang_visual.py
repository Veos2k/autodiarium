"""Genomgången 2026-12-05, G27–G32 (fix-visual): det användaren ser på sidorna."""
import re
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _soup(r):
    assert r.status_code == 200, r.text[:300]
    return BeautifulSoup(r.text, "html.parser")


def _aktiv(soup):
    a = soup.select_one(".nav[aria-label=Huvudmeny] a[aria-current=page]")
    return a.get_text(strip=True) if a else None


def test_g31_aktivt_menyval_pa_handling_foljer_varifran_man_kom(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = sqlite3.connect(db).execute("SELECT MIN(id) FROM handling").fetchone()[0]
    bas = str(client.base_url)
    assert _aktiv(_soup(client.get(f"/handlingar/{hid}"))) == "Idag"
    assert _aktiv(_soup(client.get(f"/handlingar/{hid}", headers={"referer": bas + "/sok?q=x"}))) == "Sök"
    assert _aktiv(_soup(client.get(f"/handlingar/{hid}", headers={"referer": bas + "/bladdra"}))) == "Bläddra"
    assert _aktiv(_soup(client.get(f"/handlingar/{hid}", headers={"referer": "https://annan.example/sok"}))) == "Idag"


def test_g32_idag_visar_inte_tomma_steg_tva_ganger(env):
    client, _ = env
    logga_in(client, "BESLUTSFATTARE")
    s = _soup(client.get("/"))
    assert "Inget just nu" not in s.get_text()
    assert len(s.select("#att-gora ol.fasflode li")) == 4


def test_g32_revisor_verifiering_forklarar_raden_och_har_instruktioner(env):
    client, _ = env
    logga_in(client, "REVISOR")
    s = _soup(client.get("/logg/verifiera"))
    assert "som fanns när du verifierade" in s.get_text()
    assert s.find(id="instruktion") is not None
    tur = client.get("/api/tur").json()["steg"]
    assert not any("Bläddra" in st["text"] for st in tur), "revisorn har inget Bläddra i menyn"
    assert not s.select('.nav a[href="/bladdra"]')


def test_g32_huvudman_statistik_ratt_bojning(env):
    client, _ = env
    logga_in(client, "HUVUDMAN")
    text = _soup(client.get("/huvudman/statistik")).get_text(" ")
    m = re.search(r"(\d+) (begäranden|begäran) om redovisning · (\d+) (bedömda|bedömd)", text)
    assert m, text[:2000]
    assert m.group(2) == ("begäran" if m.group(1) == "1" else "begäranden")
    assert m.group(4) == ("bedömd" if m.group(3) == "1" else "bedömda")


def test_g32_statistik_utan_ej_satt_och_ej_kanal(env):
    client, _ = env
    logga_in(client, "ADMIN")
    text = client.get("/statistik").text
    assert "Ej satt" not in text and "Ej kanal" not in text and "Utanprocess" not in text


def test_g32_statistik_pdf_har_tankstreck_som_bindestreck(env):
    import pymupdf
    client, _ = env
    logga_in(client, "HUVUDMAN")
    r = client.get("/huvudman/statistik/export?format=pdf")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/pdf")
    text = "".join(p.get_text() for p in pymupdf.open(stream=r.content, filetype="pdf"))
    # Perioden är till exempel "1-6 dec": Helvetica i PDF:en har inget tankstreck, och förut blev det "1·6 dec".
    assert not re.search(r"\d·\d", text) and "–" not in text, text[:500]
