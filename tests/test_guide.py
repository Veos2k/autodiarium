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


def test_guiden_ger_lista_och_sidtext(env, ingen_ai):
    client, _ = env
    logga_in(client, "ADMIN")
    g = client.get("/api/guide", params={"sida": "/"}).json()
    assert g["namn"] == "Rita" and g["lage"] is None
    assert g["att_gora"] and all({"id", "fas", "fas_namn", "text", "url"} <= set(p) for p in g["att_gora"])
    assert g["sida"]["fas_namn"] == "Ta emot" and "Att granska" in g["sida"]["text"]
    assert client.get("/api/guide", params={"sida": "/skapa"}).json()["sida"]["text"].startswith("Här lägger du in")
    g = client.get("/api/guide", params={"sida": "/", "gjort": "/api/skapa/filer"}).json()
    assert "registrerade" in g["gjort"]


def test_begaran_sidan_ger_nasta_steg_efter_lage(env, ingen_ai):
    client, db = env
    logga_in(client, "ADMIN")
    c = sqlite3.connect(db)
    tom = c.execute("SELECT b.id FROM begaran b WHERE NOT EXISTS (SELECT 1 FROM begaran_handling bh "
                    "WHERE bh.begaran_id = b.id) AND b.status = 'NY'").fetchone()[0]
    full = c.execute("SELECT b.id FROM begaran b WHERE EXISTS (SELECT 1 FROM begaran_handling bh "
                     "WHERE bh.begaran_id = b.id) AND b.status = 'NY'").fetchone()[0]
    assert client.get("/api/guide", params={"sida": f"/begaran/{tom}"}).json()["sida"]["fas"] == "samla"
    assert client.get("/api/guide", params={"sida": f"/begaran/{full}"}).json()["sida"]["fas"] == "prova"


def test_att_gora_per_roll(env):
    client, _ = env
    logga_in(client, "ADMIN")
    admin = client.get("/api/guide").json()["att_gora"]
    assert any(p["fas"] == "samla" for p in admin), "registratorn tar fram handlingar"
    assert not any(p["url"].startswith("/beslut") for p in admin), "Rita har ingen rätt att besluta i seeden"
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    bo = client.get("/api/guide").json()["att_gora"]
    assert any(p["fas"] == "prova" and p["url"].startswith("/beslut#b") for p in bo)
    client.cookies.clear()
    logga_in(client, "REVISOR")
    assert client.get("/api/guide").json()["att_gora"] == []


def test_forsenat_forst(env):
    client, db = env
    c = sqlite3.connect(db)
    bid = c.execute("SELECT MAX(id) FROM begaran WHERE status = 'NY'").fetchone()[0]
    c.execute("UPDATE begaran SET mottagen_at = '2020-01-01T09:00:00', tidsmal_at = '2020-01-02T09:00:00' WHERE id = ?", (bid,))
    c.commit()
    logga_in(client, "BESLUTSFATTARE")  # Bo ska pröva den
    forsta = client.get("/api/guide").json()["att_gora"][0]
    assert forsta["tid"] == "Försenad" and forsta["url"] == f"/beslut#b{bid}"


def test_starta_och_stang_av_i_chatten_utan_ai_och_valet_sparas(env, ingen_ai):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/chat", data={"fraga": "Kan du guida mig?", "historik": "[]", "sida": "/"}, headers=_h(client))
    assert r.status_code == 200 and 'data-guide="PA"' in r.text and "minns" in r.text
    # Nästa inloggning: guiden är fortfarande på.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert client.get("/api/guide").json()["lage"] == "PA"
    r = client.post("/api/chat", data={"fraga": "sluta guida", "historik": "[]", "sida": "/"}, headers=_h(client))
    assert 'data-guide="AV"' in r.text and "guida mig" in r.text
    assert client.get("/api/guide").json()["lage"] == "AV"
    # Knapparna i hälsningen gör samma sak.
    r = client.post("/api/guide", data={"lage": "PA"}, headers=_h(client))
    assert r.status_code == 200 and r.json()["lage"] == "PA"
    assert client.post("/api/guide", data={"lage": "KANSKE"}, headers=_h(client)).status_code == 400
    # Guiden gäller bara den som valde den.
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/api/guide").json()["lage"] is None


def test_vanliga_fragor_gar_till_ai(env, monkeypatch):
    from diarium.guide import lage_ur_fraga
    for f in ("Hur registrerar jag en begäran?", "Vad betyder guideline i IHP?", "Vem är rektor?"):
        assert lage_ur_fraga(f) is None, f
    for f, lage in (("guida mig", "PA"), ("Starta guiden", "PA"), ("sluta guida", "AV"), ("stäng av guiden", "AV"),
                    ("Pausa guiden", "AV"), ("jag vill inte bli guidad", "AV")):
        assert lage_ur_fraga(f) == lage, f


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
    html = client.get("/beslut").text
    from test_klickbarhet import _knapp
    from test_ui_flows import htmx_post, KOD
    html, el = _knapp(client, "/beslut", f"/api/begaran/{bid}/beslut")
    assert htmx_post(client, html, el, kod=KOD["BESLUTSFATTARE"][1]).status_code == 200
    rader = c.execute("SELECT id, avsandare, granskad_av FROM handling WHERE beskrivning LIKE 'Beslut – %'").fetchall()
    assert rader
    for r in rader:
        assert r["avsandare"] and r["granskad_av"], dict(r)
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    assert not any("Beslut –" in tr.get_text() for tr in soup.select("#att-granska tbody tr"))
