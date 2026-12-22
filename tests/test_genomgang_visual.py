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


def test_g31_g32_visuella_kontroller_alla_roller(env):
    """Samlar de läsande G31–G32-kontrollerna över ADMIN, BESLUTSFATTARE, REVISOR och HUVUDMAN i en miljö."""
    import pymupdf
    client, db = env

    # ADMIN: aktivt menyval på handling följer referer (G31) och statistik utan Ej satt/Ej kanal/Utanprocess (G32).
    logga_in(client, "ADMIN")
    hid = sqlite3.connect(db).execute("SELECT MIN(id) FROM handling").fetchone()[0]
    bas = str(client.base_url)
    assert _aktiv(_soup(client.get(f"/handlingar/{hid}"))) == "Idag"
    assert _aktiv(_soup(client.get(f"/handlingar/{hid}", headers={"referer": bas + "/sok?q=x"}))) == "Sök"
    assert _aktiv(_soup(client.get(f"/handlingar/{hid}", headers={"referer": bas + "/bladdra"}))) == "Bläddra"
    assert _aktiv(_soup(client.get(f"/handlingar/{hid}", headers={"referer": "https://annan.example/sok"}))) == "Idag"
    stat_text = client.get("/statistik").text
    assert "Ej satt" not in stat_text and "Ej kanal" not in stat_text and "Utanprocess" not in stat_text

    # BESLUTSFATTARE: Idag visar inte tomma steg två gånger (G32).
    # Ändrat medvetet (beslut av användaren 2026-12-21, docs/plan/2026-12-21_idag_flikar.md): 4 steg + 5:e flik Elevärenden & personal.
    logga_in(client, "BESLUTSFATTARE")
    s = _soup(client.get("/"))
    assert "Inget just nu" not in s.get_text()
    assert len(s.select("#att-gora ol.fasflode li")) == 5

    # REVISOR: verifiering förklarar raden, har instruktioner och inget Bläddra (G32).
    logga_in(client, "REVISOR")
    s = _soup(client.get("/logg/verifiera"))
    assert "som fanns när du verifierade" in s.get_text()
    assert s.find(id="sidans-hjalp") is not None
    tur = client.get("/api/tur").json()["steg"]
    assert not any("Bläddra" in st["text"] for st in tur), "revisorn har inget Bläddra i menyn"
    assert not s.select('.nav a[href="/bladdra"]')

    # HUVUDMAN: rätt böjning på statistik + tankstreck som bindestreck i PDF (G32).
    logga_in(client, "HUVUDMAN")
    text = _soup(client.get("/huvudman/statistik")).get_text(" ")
    m = re.search(r"(\d+) (begäranden|begäran) om redovisning · (\d+) (bedömda|bedömd)", text)
    assert m, text[:2000]
    assert m.group(2) == ("begäran" if m.group(1) == "1" else "begäranden")
    assert m.group(4) == ("bedömd" if m.group(3) == "1" else "bedömda")
    r = client.get("/huvudman/statistik/export?format=pdf")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/pdf")
    pdf_text = "".join(p.get_text() for p in pymupdf.open(stream=r.content, filetype="pdf"))
    assert not re.search(r"\d·\d", pdf_text) and "–" not in pdf_text, pdf_text[:500]
