"""Gate (senior): guiden och listan Att göra. Fasta texter, inga AI-anrop. Valet (på eller av) sparas till nästa inloggning.
Ändra inte den här filen. Gör koden rätt i stället.
"""
import sqlite3

import pytest
from bs4 import BeautifulSoup

from diarium import chatt
from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


@pytest.fixture
def ingen_ai(monkeypatch):
    async def fel(*a, **k):
        raise AssertionError("guiden får inte fråga AI-modellen")
    monkeypatch.setattr(chatt, "anropa_llm", fel)


def _att_gora(client, db, roll):
    from diarium.guide import att_gora
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    user = dict(c.execute("SELECT id, namn, roll FROM anvandare WHERE roll = ? ORDER BY id LIMIT 1", (roll,)).fetchone())
    return att_gora(c, user)


def test_sidhjalp_ger_fast_text_utan_ai(env, ingen_ai):
    client, _ = env
    logga_in(client, "ADMIN")
    s = client.get("/api/sidhjalp", params={"sida": "/"}).json()["sida"]
    assert s["fas_namn"] == "Ta emot" and "Att granska" in s["text"]
    assert client.get("/api/sidhjalp", params={"sida": "/skapa"}).json()["sida"]["text"].startswith("Här lägger du in")
    html = client.get("/", follow_redirects=False).text
    assert 'id="chatt-sidhjalp"' in html and "Hjälp med den här sidan" in html


def test_guiden_ar_borttagen(env, monkeypatch):
    """Guiden som hälsade och bockade av är borttagen. ”Guida mig” är en vanlig fråga till AI:n."""
    client, _ = env
    logga_in(client, "ADMIN")
    assert client.get("/api/guide").status_code in (404, 405)
    fragor = []

    async def falsk(conn, user, fraga, historik, sida=None):
        fragor.append(fraga)
        return "<p>Svar</p>", 0, {"visa": None, "ladda_om": False, "bekrafta": []}
    import diarium.chatt
    monkeypatch.setattr(diarium.chatt, "svara", falsk)
    r = client.post("/api/chat", data={"fraga": "guida mig", "historik": "[]", "sida": "/"}, headers=_h(client))
    assert r.status_code == 200 and "data-guide" not in r.text and fragor == ["guida mig"]
    js = open("src/diarium/static/app.js", encoding="utf-8").read()
    assert "Ska jag guida dig" not in js and "/api/guide" not in js


def test_begaran_sidan_ger_nasta_steg_efter_lage(env, ingen_ai):
    client, db = env
    logga_in(client, "ADMIN")
    c = sqlite3.connect(db)
    tom = c.execute("SELECT b.id FROM begaran b WHERE NOT EXISTS (SELECT 1 FROM begaran_handling bh "
                    "WHERE bh.begaran_id = b.id) AND b.status = 'NY'").fetchone()[0]
    full = c.execute("SELECT b.id FROM begaran b WHERE EXISTS (SELECT 1 FROM begaran_handling bh "
                     "WHERE bh.begaran_id = b.id) AND b.status = 'NY'").fetchone()[0]
    assert client.get("/api/sidhjalp", params={"sida": f"/begaran/{tom}"}).json()["sida"]["fas"] == "samla"
    # Ändrat med avsikt (granskningen N2, 2026-10-23): guiden sa "prova" medan begärans sida sa "samla" för samma
    # registrator. Nu räknas fasen på ett ställe (service.begaran_fas): registratorn samlar tills listan är klar
    # (användaren 2026-10-08), och beslutsfattaren kan pröva direkt.
    assert client.get("/api/sidhjalp", params={"sida": f"/begaran/{full}"}).json()["sida"]["fas"] == "samla"
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/api/sidhjalp", params={"sida": f"/begaran/{full}"}).json()["sida"]["fas"] == "prova"


def test_att_gora_per_roll_och_i_arbetets_ordning(env):
    client, db = env
    admin = _att_gora(client, db, "ADMIN")
    assert any(p["fas"] == "samla" for p in admin), "registratorn tar fram handlingar"
    assert not any(p["url"].startswith("/beslut") for p in admin), "Rita har ingen rätt att besluta i seeden"
    ordning = ["in", "samla", "prova", "skicka"]
    assert [ordning.index(p["fas"]) for p in admin] == sorted(ordning.index(p["fas"]) for p in admin)
    bo = _att_gora(client, db, "BESLUTSFATTARE")
    assert any(p["fas"] == "prova" and p["url"].startswith("/beslut/") for p in bo)
    assert not any(p["id"] == "granska" for p in bo), "bara registratorn granskar handlingar"
    assert _att_gora(client, db, "REVISOR") == []
    # Idag visar faserna numrerade i samma ordning som stegen på Begäran.
    logga_in(client, "ADMIN")
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    # Ändrat medvetet (beslut av användaren 2026-12-21, docs/plan/2026-12-21_idag_flikar.md):
    # Stegen fungerar nu som 5 flikar (4 steg + Elevärenden & personal) med kompakt antalsräknare (.fasflode-raknare)
    # och bara ett synligt steg åt gången som standard.
    steg = [li.select_one(".fasflode-namn").get_text(strip=True) for li in soup.select("#att-gora ol.fasflode li")]
    assert steg[:4] == ["Ta emot", "Samla handlingar", "Pröva och besluta", "Skicka"]
    assert len(steg) == 5 and "Elevärenden" in steg[4]
    assert not soup.select("#att-gora ol.fasflode .fasflode-antal"), "inga stora antal i överblicken"
    rubriker = [h.select_one(".fas").get_text(strip=True) for h in soup.select("#att-gora .att-gora-fas h3") if h.select_one(".fas")]
    har = [li.select_one(".fasflode-namn").get_text(strip=True) for li in soup.select("#att-gora ol.fasflode li.har")]
    assert rubriker == har
    for d in soup.select("#att-gora .att-gora-fas"):
        assert (d.select_one("ul.att-gora") is not None or d.select_one("#fas-tjanst") is not None
                or d.select_one("#granska-kort") is not None or d.select_one("#huvudman-kort") is not None)
    for li in soup.select("#att-gora ol.fasflode li.har"):
        assert soup.find(id=li.a["aria-controls"]) is not None, "fliken leder till sin panel"


def test_forsenat_forst_inom_fasen(env):
    client, db = env
    c = sqlite3.connect(db)
    bid = c.execute("SELECT MAX(id) FROM begaran WHERE status = 'NY'").fetchone()[0]
    c.execute("UPDATE begaran SET mottagen_at = '2020-01-01T09:00:00', tidsmal_at = '2020-01-02T09:00:00' WHERE id = ?", (bid,))
    c.commit()
    forsta = [p for p in _att_gora(client, db, "BESLUTSFATTARE") if p["fas"] == "prova"][0]
    assert forsta["tid"].startswith("Försenad") and forsta["url"] == f"/beslut/{bid}"


def test_idag_har_ingen_begaranlista_och_ingen_uppladdning(env):
    client, _ = env
    logga_in(client, "ADMIN")
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    assert not soup.select_one("#begaran") and not soup.find(attrs={"hx-post": "/api/upload"})
    assert soup.select_one("#att-gora")
    assert soup.find("a", href="/sa-arbetar-vi")


def test_sa_arbetar_vi(env):
    client, _ = env
    for roll in ("ADMIN", "BESLUTSFATTARE", "REVISOR"):
        client.cookies.clear()
        logga_in(client, roll)
        soup = BeautifulSoup(client.get("/sa-arbetar-vi", follow_redirects=False).text, "html.parser")
        assert len(soup.select("section.flode")) == 3
        for namn in ("Ta emot", "Samla", "Pröva och besluta", "Skicka", "Klart"):
            assert namn in soup.select_one(".fasnyckel").get_text()


def test_beslutsdokument_vantar_inte_i_att_granska(env):
    """Ett beslut som systemet skapar har skrivits av skolan och granskats av beslutsfattaren."""
    client, db = env
    from diarium.service import beslut_fatta
    import inspect
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    bid = c.execute("SELECT MIN(b.id) FROM begaran b WHERE EXISTS (SELECT 1 FROM begaran_handling bh "
                    "WHERE bh.begaran_id = b.id) AND b.status = 'NY'").fetchone()[0]
    logga_in(client, "BESLUTSFATTARE")
    from test_klickbarhet import _knapp
    from test_ui_flows import htmx_post, KOD
    html, el = _knapp(client, f"/beslut/{bid}", f"/api/begaran/{bid}/beslut")
    assert htmx_post(client, html, el, kod=KOD["BESLUTSFATTARE"][1]).status_code == 200
    rader = c.execute("SELECT id, avsandare, granskad_av FROM handling WHERE beskrivning LIKE 'Beslut – %'").fetchall()
    assert rader
    for r in rader:
        assert r["avsandare"] and r["granskad_av"], dict(r)
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    assert not any("Beslut –" in tr.get_text() for tr in soup.select("#att-granska tbody tr"))
