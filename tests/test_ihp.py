"""Gate (senior): informationshanteringsplanen (önskemål från användaren 2026-09-28).

En mall för en ny skola. Registratorn ändrar själv, eller ber AI-stödet föreslå ändringar och godkänner dem.
Innan planen fastställs granskar AI-stödet den mot lagarna. Hittade AI-stödet brister får registratorn fastställa
planen ändå, men måste uttryckligen säga det. Den gällande planen styr bevarandetiderna och kan bli en handling.
En skola kan behålla sin egen plan. Saknade uppgifter blir frågor."""
import json
from urllib.parse import unquote

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def test_mall_fragor_och_eget_utkast(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert s.select("details.ihp-process"), "mallen har en ruta per process"
    fragor = s.select_one("#fragor").get_text()
    assert "organisationsnummer" in fragor and "kommun" in fragor, "saknade uppgifter blir frågor"
    r = client.post("/api/ihp/utkast", data={"egen_plan": "0", "organisationsnummer": "556000-0000", "kommun": "Exempelstad",
                                            "p_3.5_bevarandetid": "10"}, headers=_h(client))
    assert r.status_code == 200, r.text
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert s.select_one("#u-organisationsnummer")["value"] == "556000-0000"
    assert "organisationsnummer" not in s.select_one("#fragor").get_text()
    r = client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "tio"}, headers=_h(client))
    assert r.status_code == 400
    # Egen plan: bara var den finns, och bevarandetiderna.
    client.post("/api/ihp/utkast", data={"egen_plan": "1", "egen_plan_ref": ""}, headers=_h(client))
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert "Var finns er egen plan" in s.select_one("#fragor").get_text()


def test_granska_och_fastsla_styr_bevarandetiderna_och_blir_handling(env):
    client, db = env
    logga_in(client, "ADMIN")
    # Spara utkastet: AI-stödet granskar det direkt (beslut 2026-09-28: nästa steg börjar av sig självt).
    r = client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "12"}, headers=_h(client))
    assert "granskar" in unquote(r.headers["X-Klart"])
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert "Inga brister" in s.select_one("#granskning").get_text()
    assert client.post("/api/ihp/fastsla", headers=_h(client)).status_code == 200
    assert rader(db, "SELECT bevarandetid_ar FROM process WHERE kod = '3.5'") == 12
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert "Gällande plan" in s.select_one("#lage").get_text()
    r = client.post("/api/ihp/handling", headers=_h(client))
    hid = r.json()["handling_id"]
    assert rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}").startswith("Informationshanteringsplan")
    assert rader(db, f"SELECT riktning FROM handling WHERE id = {hid}") == "UPPRATTAD"
    assert client.post("/api/ihp/handling", headers=_h(client)).status_code == 400, "bara en gång"
    # Utan en lyckad granskning av just det här innehållet går planen inte att fastställa.
    from diarium import ihp

    def trasig(*a):
        raise RuntimeError("modellen svarar inte")
    import pytest
    mp = pytest.MonkeyPatch()
    mp.setattr(ihp, "LLM", trasig)
    try:
        client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "11"}, headers=_h(client))
        assert client.post("/api/ihp/fastsla", headers=_h(client)).status_code == 400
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
    client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "3"}, headers=_h(client))
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert "Tre år är kortare än sju." in s.select_one("#granskning").get_text()
    assert s.select_one("#fastsla input[name=acceptera]")
    r = client.post("/api/ihp/fastsla", headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "acceptera"
    assert client.post("/api/ihp/fastsla", data={"acceptera": "1"}, headers=_h(client)).status_code == 200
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
