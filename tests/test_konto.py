"""Gate (senior): Mitt konto (tema och datumformat per användare, logga ut överallt) och gamla buggar.
Ändra inte den här filen. Gör koden rätt i stället.
"""
import json
import re
import sqlite3

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _teman():
    return {t["id"]: t for t in json.load(open("src/diarium/content/teman.json", encoding="utf-8"))["teman"]}


@pytest.mark.parametrize("roll", ["ADMIN", "BESLUTSFATTARE", "REVISOR"])
def test_mitt_konto_for_alla_roller(env, roll):
    client, _ = env
    logga_in(client, roll)
    r = client.get("/mitt-konto", follow_redirects=False)
    assert r.status_code == 200
    soup = BeautifulSoup(r.text, "html.parser")
    for url in ("/api/konto/tema", "/api/konto/datumformat", "/api/konto/loggut-overallt"):
        assert soup.find(attrs={"hx-post": url}), url
    # Namnet uppe till höger leder till Mitt konto.
    assert soup.select_one('header a[href="/mitt-konto"]')
    for v in ("AUTO", "ISO", "EU_PUNKT", "EU_SNED", "US"):
        assert soup.find("input", attrs={"name": "datumformat", "value": v}), v


def test_tema_per_anvandare_och_kvar_efter_ny_inloggning(env):
    client, db = env
    teman = _teman()
    valt = "midnatt"
    logga_in(client, "BESLUTSFATTARE")
    assert client.post("/api/konto/tema", data={"tema": "finns-inte"}, headers=_h(client)).status_code == 400
    r = client.post("/api/konto/tema", data={"tema": valt}, headers=_h(client))
    assert r.status_code == 200
    assert teman[valt]["farger"]["bg"].lower() in client.get("/tema.css").text.lower()
    # Ny inloggning (och servern kan ha startats om): temat är kvar, för att det är sparat på kontot.
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    assert teman[valt]["farger"]["bg"].lower() in client.get("/tema.css").text.lower()
    assert sqlite3.connect(db).execute("SELECT tema FROM anvandare WHERE roll = 'BESLUTSFATTARE'").fetchone()[0] == valt
    # En annan användare har kvar standardtemat.
    client.cookies.clear()
    logga_in(client, "REVISOR")
    assert teman[valt]["farger"]["bg"].lower() not in client.get("/tema.css").text.lower()
    # Tomt val = följ standardtemat som registratorn har valt.
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    assert client.post("/api/konto/tema", data={"tema": ""}, headers=_h(client)).status_code == 200
    assert sqlite3.connect(db).execute("SELECT tema FROM anvandare WHERE roll = 'BESLUTSFATTARE'").fetchone()[0] in (None, "")


def test_datumformat_sparas_och_syns(env):
    client, db = env
    logga_in(client, "ADMIN")
    html = client.get("/", headers={"Accept-Language": "en-US,en;q=0.9"}, follow_redirects=False).text
    assert 'data-datumformat="ISO"' in html, "standard är svenskt datum (användaren 2026-10-02)"
    assert re.search(r"\b20\d\d-\d\d-\d\d\b", html) and not re.search(r"\b\d\d/\d\d/20\d\d\b", html), "ISO även med engelsk webbläsare"
    assert client.post("/api/konto/datumformat", data={"datumformat": "XX"}, headers=_h(client)).status_code == 400
    assert client.post("/api/konto/datumformat", data={"datumformat": "US"}, headers=_h(client)).status_code == 200
    html = client.get("/", follow_redirects=False).text
    assert 'data-datumformat="US"' in html
    assert re.search(r"\b\d\d/\d\d/20\d\d\b", html), "datum i listorna följer valt format"
    client.post("/api/konto/datumformat", data={"datumformat": "EU_PUNKT"}, headers=_h(client))
    assert re.search(r"\b\d\d\.\d\d\.20\d\d\b", client.get("/", follow_redirects=False).text)
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert 'data-datumformat="EU_PUNKT"' in client.get("/", follow_redirects=False).text


@pytest.mark.parametrize("sprak, monster", [
    ("sv-SE,sv;q=0.9", r"\b20\d\d-\d\d-\d\d\b"),
    ("en-US,en;q=0.9", r"\b\d\d/\d\d/20\d\d\b"),
    ("de-DE,de;q=0.9", r"\b\d\d\.\d\d\.20\d\d\b"),
    ("en-GB,en;q=0.9", r"\b\d\d/\d\d/20\d\d\b"),
])
def test_automatiskt_datumformat_efter_webblasarens_sprak(env, sprak, monster):
    """Valet Automatiskt: formatet följer platsen, alltså webbläsarens språk och land."""
    client, _ = env
    logga_in(client, "ADMIN")
    assert client.post("/api/konto/datumformat", data={"datumformat": "AUTO"}, headers=_h(client)).status_code == 200
    html = client.get("/", headers={"Accept-Language": sprak}, follow_redirects=False).text
    assert re.search(monster, html), sprak


def test_logga_ut_overallt(env):
    client, _ = env
    from diarium.api import app
    andra = TestClient(app)
    logga_in(client, "BESLUTSFATTARE")
    logga_in(andra, "BESLUTSFATTARE")
    assert andra.get("/", follow_redirects=False).status_code == 200
    r = client.post("/api/konto/loggut-overallt", headers=_h(client), follow_redirects=False)
    assert r.status_code in (200, 303)
    assert r.headers.get("HX-Redirect", r.headers.get("location", "")).endswith("/inlogg")
    for c in (client, andra):
        r = c.get("/", follow_redirects=False)
        assert r.status_code in (302, 303) and "/inlogg" in r.headers["location"]


def test_tom_fil_och_filnamn_ger_svenskt_fel_inte_422(env):
    client, _ = env
    logga_in(client, "ADMIN")
    r = client.post("/api/skapa/filer", files=[("filer", ("", b"", "application/octet-stream"))],
                    data={"riktning": "INKOMMEN", "kanal": "BREV"}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 400 and "fil" in r.text.lower()
    r = client.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "BREV"}, headers=_h(client),
                    follow_redirects=False)
    assert r.status_code == 400
    r = client.post("/api/upload", files={"file": ("", b"hej", "text/plain")}, headers=_h(client), follow_redirects=False)
    assert r.status_code not in (422, 500)


def test_mcp_begaran_foresla_pa_last_begaran_ger_fel_inte_krasch(env, monkeypatch):
    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    c = sqlite3.connect(db)
    bid = c.execute("SELECT MIN(id) FROM begaran").fetchone()[0]
    c.execute("UPDATE begaran SET status = 'EXPEDIERAD' WHERE id = ?", (bid,))
    c.commit()
    from diarium import mcp_server
    monkeypatch.setattr(mcp_server, "_get_db_path", lambda: db)
    svar = mcp_server.tool_begaran_foresla(bid, [])
    assert isinstance(svar, dict) and svar.get("fel")


@pytest.mark.parametrize("fran, aktiv", [("/begaran/1", "/begaran"), ("/beslut", "/beslut"), ("/", "/"),
                                         ("/skapa", "/skapa"), (None, "/sok")])
def test_menyn_markerar_varifran_man_kom(env, fran, aktiv):
    client, db = env
    logga_in(client, "ADMIN")
    hid = sqlite3.connect(db).execute("SELECT MIN(id) FROM handling").fetchone()[0]
    headers = {"Referer": "http://testserver" + fran} if fran else {}
    soup = BeautifulSoup(client.get(f"/handlingar/{hid}", headers=headers).text, "html.parser")
    nuvarande = [a["href"] for a in soup.select('header nav a[aria-current="page"]')]
    assert nuvarande == [aktiv], (fran, nuvarande)


def test_automatiskt_foljer_webblasarens_kaka(env):
    """app.js räknar fram formatet ur språk, land och tidszon och sparar det i kakan datumformat_auto."""
    client, db = env
    logga_in(client, "ADMIN")
    client.post("/api/konto/datumformat", data={"datumformat": "AUTO"}, headers=_h(client))
    client.cookies.set("datumformat_auto", "EU_PUNKT")
    html = client.get("/", headers={"Accept-Language": "en-US"}).text
    import re
    assert re.search(r"\b\d{2}\.\d{2}\.\d{4}\b", html), "Automatiskt ska följa webbläsarens val"
    client.cookies.set("datumformat_auto", "<script>")
    assert client.get("/", headers={"Accept-Language": "sv-SE"}).status_code == 200
