"""Gate (senior): informationshanteringsplanen (önskemål från användaren 2026-09-28).

En mall för en ny skola. Registratorn ändrar själv, eller ber AI-stödet föreslå ändringar och godkänner dem.
Innan planen går till styrelsen granskar AI-stödet den mot lagarna. Hittade AI-stödet brister får registratorn skicka
planen ändå, men måste uttryckligen säga det. Styrelsen fastställer planen som delegationsbeslutet (användaren
2026-10-18): en PDF med kontrollkod skrivs under och registreras i diariet. Först då gäller planen och styr
bevarandetiderna. En skola kan behålla sin egen plan. Saknade uppgifter blir frågor."""
import json
from urllib.parse import unquote

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def test_mall_fragor_och_eget_utkast(env):
    """P4-IMP-06 (T2): IHP-mallen hämtar kommun automatiskt från huvudman_kommuner när den är inställd."""
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert s.select("details.ihp-process"), "mallen har en ruta per process"
    assert s.select_one("#u-kommun")["value"] == "Exempelstad och Grannby kommun"
    # Ändrat medvetet (P2-IMP-04 / P4-SLIM-02): IHP synkar nu även organisationsnummer från huvudman_orgnr automatiskt.
    assert s.select_one("#u-organisationsnummer")["value"] == "556000-0000"
    fragor = s.select_one("#fragor").get_text()
    assert "Vem ansvarar för arkivet" in fragor and "I vilken kommun" not in fragor
    r = client.post("/api/ihp/utkast", data={"egen_plan": "0", "organisationsnummer": "556000-0001", "arkivansvarig": "Registratorn", "kommun": "Exempelstad",
                                            "p_3.5_bevarandetid": "10"}, headers=_h(client))
    assert r.status_code == 200, r.text
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert s.select_one("#u-organisationsnummer")["value"] == "556000-0001"
    assert "Vem ansvarar för arkivet" not in s.select_one("#fragor").get_text()
    r = client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "tio"}, headers=_h(client))
    assert r.status_code == 400
    # När huvudman_kommuner saknas blir kommun en fråga i #fragor.
    import sqlite3 as _sq
    with _sq.connect(db) as _c:
        _c.execute("DELETE FROM installning WHERE nyckel = 'huvudman_kommuner'")
        _c.execute("DELETE FROM ihp_version")
    s_tom = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert "I vilken kommun" in s_tom.select_one("#fragor").get_text()
    # Egen plan: bara var den finns, och bevarandetiderna.
    client.post("/api/ihp/utkast", data={"egen_plan": "1", "egen_plan_ref": ""}, headers=_h(client))
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert "Var finns er egen plan" in s.select_one("#fragor").get_text()


def _registrera_underskriven(client, db):
    """Ladda ner PDF:en och ladda upp en "skannad" underskriven plan. Returnerar handlingens id."""
    sid = rader(db, "SELECT MAX(id) FROM styrdokument WHERE nyckel = 'ihp' AND status = 'UTKAST'")
    pdf = client.get(f"/api/styrdokument/{sid}/pdf").content
    h = {"X-CSRF": client.cookies.get("csrf")}
    r = client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": ("plan.pdf", pdf, "application/pdf")},
                    data={"bekraftar": "1"}, headers=h)
    assert r.status_code == 400 and "utan underskrifter" in r.text, "utkastet går inte att registrera osignerat"
    r = client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": ("plan.jpg", b"\xff\xd8skannad", "image/jpeg")},
                    data={"bekraftar": "1"}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["handling_id"]


def test_granska_och_fastsla_styr_bevarandetiderna_och_blir_handling(env):
    client, db = env
    logga_in(client, "ADMIN")
    # Spara utkastet: AI-stödet granskar det direkt (beslut 2026-09-28: nästa steg börjar av sig självt).
    r = client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "12"}, headers=_h(client))
    assert "granskar" in unquote(r.headers["X-Klart"])
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert "Inga brister" in s.select_one("#granskning").get_text()
    assert not s.select_one("form[hx-post='/api/ihp/fastsla']"), "registratorn fastställer inte själv"
    assert client.post("/api/ihp/underskrift", headers=_h(client)).status_code == 200
    # Planen gäller inte förrän styrelsens underskrivna plan är registrerad.
    assert rader(db, "SELECT bevarandetid_ar FROM process WHERE kod = '3.5'") != 12
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert "Väntar på underskrift" in s.select_one("#lage").get_text()
    hid = _registrera_underskriven(client, db)
    assert rader(db, "SELECT bevarandetid_ar FROM process WHERE kod = '3.5'") == 12
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert "Gäller" in s.select_one("#lage").get_text()
    assert rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}").startswith("Informationshanteringsplan")
    assert rader(db, f"SELECT riktning FROM handling WHERE id = {hid}") == "UPPRATTAD"
    assert rader(db, "SELECT handling_id FROM ihp_version WHERE status = 'GALLER'") == hid
    # Utan en lyckad granskning av just det här innehållet går planen inte att fastställa.
    from diarium import ihp

    def trasig(*a):
        raise RuntimeError("modellen svarar inte")
    import pytest
    mp = pytest.MonkeyPatch()
    mp.setattr(ihp, "LLM", trasig)
    try:
        client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "11"}, headers=_h(client))
        assert client.post("/api/ihp/underskrift", headers=_h(client)).status_code == 400
        s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
        assert "kunde inte granska" in s.select_one("#fastsla").get_text() and s.select_one("#fastsla form[hx-post='/api/ihp/granska']")
    finally:
        mp.undo()


def test_brister_kan_accepteras_uttryckligen(env, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")
    from diarium import ihp
    monkeypatch.setattr(ihp, "LLM", lambda s, p, sch: {"foljer_lagen": False, "fragor": [],
                        "brister": [{"avsnitt": "3.5 Ekonomi", "problem": "Tre år är kortare än sju.", "lagrum": "29 kap. 16 f § SL"}]})
    client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "3", "p_3.5_gallringsbeslut_ref": "Exempel kommuns gallringsbeslut"},
                headers=_h(client))
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert "Tre år är kortare än sju." in s.select_one("#granskning").get_text()
    assert s.select_one("#fastsla input[name=acceptera]")
    r = client.post("/api/ihp/underskrift", headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "acceptera"
    assert client.post("/api/ihp/underskrift", data={"acceptera": "1"}, headers=_h(client)).status_code == 200
    _registrera_underskriven(client, db)
    assert rader(db, "SELECT granskning_accepterad FROM ihp_version WHERE status = 'GALLER'") == 1


def test_ai_andring_foreslas_och_godkanns(env, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")
    from diarium import ihp

    def andra(system, prompt, schema):
        plan = json.loads(prompt.split("Planen:\n", 1)[1])
        plan["uppgifter"]["system"] = "Diariet, e-post och lönesystemet Visma"
        for p in plan["processer"]:
            if p["kod"] == "3.4":
                p["bevarandetid_ar"] = 10
            p["kod"] = p["kod"]
        plan["processer"].append({"kod": "8.8", "namn": "Påhittad"})  # nya processer följer inte med
        return {"plan": plan, "andringar": "Lade till lönesystemet och tio år för personal.", "fragor": ["Heter systemet Visma Lön?"]}
    monkeypatch.setattr(ihp, "LLM", andra)
    r = client.post("/api/ihp/andra", data={"instruktion": "Lägg till att vi använder Visma för lön"}, headers=_h(client))
    assert r.status_code == 200, r.text
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    f = s.select_one("#ai-forslag").get_text(" ", strip=True)
    assert "Visma" in f and "Heter systemet Visma Lön?" in f and "Påhittad" not in f
    jid = rader(db, "SELECT MAX(id) FROM ihp_ai WHERE typ = 'ANDRA'")
    assert client.post(f"/api/ihp/ai/{jid}/godkann", headers=_h(client)).status_code == 200
    plan = json.loads(rader(db, "SELECT plan_json FROM ihp_version WHERE status = 'UTKAST'"))
    assert "Visma" in plan["uppgifter"]["system"] and [p for p in plan["processer"] if p["kod"] == "3.4"][0]["bevarandetid_ar"] == 10
    assert not [p for p in plan["processer"] if p["kod"] == "8.8"]


def test_bara_registratorn(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/installningar/ihp").status_code == 403
    assert client.post("/api/ihp/granska", headers=_h(client)).status_code == 403


def test_ihp_kort_tid_och_juridiska_texter_2026_12_19():
    """Granskningen 2026-12-19: kort_tid ska inte luras av nekande kommun-fraser och ska godkänna 'stad',
    samt IHP-rutiner och lagwiki ska sakna verifierade lagfel och läckta spec-taggar."""
    from pathlib import Path
    from diarium import ihp

    # Negation får inte passera som kommunalt stöd; 'Stockholms stad' / 'Göteborgs stad' ska godkännas.
    assert ihp.kort_tid(3, "Ej godkänt av kommunen") is not None
    assert ihp.kort_tid(3, "Inte enligt kommunens beslut") is not None
    assert ihp.kort_tid(3, "Stockholms stads gallringsbeslut 2026") is None
    assert ihp.kort_tid(3, "Göteborgs stad – informationshanteringsplan") is None
    assert ihp.kort_tid(3, "Exempel kommuns gallringsbeslut") is None

    rutiner = dict((k, t) for k, _, t in ihp.RUTINER)
    assert "kallelser till interna möten" not in rutiner["ringa"]
    assert "aldrig före sju år" not in rutiner["gallring"]
    assert "rimlig tid" in rutiner["sekretess"]

    wiki = Path("src/diarium/content/wiki")
    assert "(R2, R3)" not in (wiki / "skollagen-29.md").read_text(encoding="utf-8")
    assert "47 § FL" in (wiki / "osl-6.md").read_text(encoding="utf-8")
    assert "aldrig före sju år" not in (wiki / "arkivlagen.md").read_text(encoding="utf-8")
