"""Rektorns steg och Utred som fylls i direkt (användaren 2026-10-24): "Steget där det står att det ska anmälas till
huvudmannen är inte EHT:s uppgift utan det måste göras av rektorn. Den kan stå kvar i Uppgifter, men kan enbart
godkännas från rektorns login. Steg 3 Utred vad som hänt.. kan direkt fyllas i av AI:n". Allt via HTTP (AGENTS.md T1),
med fel roll (T3)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401
from test_eht import byt  # noqa: E402,F401
from test_eht_anmal import _skicka, falsk_ai, nollstall  # noqa: E402,F401
from test_eht_formular import nytt_krankningsarende, sida, uppgift  # noqa: E402

HUVUDMAN = {"datum": "2026-10-20", "allvar": "Upprepad kränkning", "sammanfattning": "Eleven blev hånad.",
            "utredning_startad": "Ja"}


def test_bara_rektorn_skickar_anmalan_till_huvudmannen(env):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "ANMAL_HUVUDMAN")
    vag = f"/api/eht/arenden/{aid}/uppgifter/{uid}"
    # EHT: steget står kvar i Uppgifter, men går inte att skicka, spara eller fylla i.
    from bs4 import BeautifulSoup
    tabell = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="eht-uppgifter")
    # Ändrat medvetet (användaren 2026-11-18): "It should be 'Anmäl till huvudman' not ...mannen".
    rad = next(r for r in tabell.select("tbody tr") if "Anmäl till huvudman (" in r.get_text())
    assert rad.select_one(".badge").get_text(strip=True) == "Rektorn gör den" and not rad.select_one("a.knapp")
    # Ändrat medvetet (2026-11-24, T2, P3-SLIM-04): det äldre 5-fältsformuläret för ANMAL_HUVUDMAN är avvecklat;
    # GET-sidan leder till ärendets #huvudman-ruta för alla roller, men EHT får fortfarande 403 på POST (rektorns steg).
    r_get = client.get(f"/eht/arenden/{aid}/uppgifter/{uid}", follow_redirects=False)
    assert r_get.status_code == 303 and r_get.headers["location"].endswith("#huvudman-ruta")
    for data in (HUVUDMAN, {**HUVUDMAN, "utkast": "1"}):
        r = client.post(vag, data=data, headers=cid(client))
        assert r.status_code == 403 and "rektorn" in r.json()["detail"]
    assert client.post(vag + "/ai", headers=cid(client)).status_code == 403
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is None
    # Rektorn anmäler via 1-klicksvägen på ärendets sida; gamla formulär-POST ger 409.
    byt(client, "BESLUTSFATTARE")
    assert client.get(f"/eht/arenden/{aid}/uppgifter/{uid}", follow_redirects=False).status_code == 303
    assert client.post(vag, data=HUVUDMAN, headers=cid(client)).status_code == 409
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", headers=cid(client)).status_code == 200
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is not None


def test_utredningen_fylls_i_direkt_nar_arendet_tas(env, monkeypatch):
    """En anmälan från webben tas: AI-stödet fyller i utredningen direkt (i bakgrunden), utom frågorna. Sedan det
    första formuläret (användaren 2026-11-02), fast sorteringen redan har fyllt i det som anmälan sa."""
    client, db = env
    anrop = []
    falsk_ai(monkeypatch, anrop=anrop)
    aid = _skicka(client, db)
    logga_in(client, "EHT")
    fore = len(anrop)
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    utred = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'UTRED'", (aid,))
    data = json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (utred,)))
    assert data["utkast_av"] == "AI" and data["utkast"]["vad"], "Vad har hänt är ifyllt"
    assert not any(r.get("fraga") for r in data["utkast"].get("fragor") or []), "inga frågor förrän man väljer dem"
    scheman = [set(s["properties"]) for typ, s, _ in anrop[fore:] if typ == "formular"]
    # samtal sedan 2026-10-25: samtal som redan har ägt rum vid händelsen fyller AI-stödet i (användaren).
    assert scheman[0] == {"samtal", "plats", "former", "grund", "vad", "bedomning", "motivering"}, "utredningen först"
    forsta = rader(db, "SELECT MIN(id) FROM arende_uppgift WHERE arende_id = ?", (aid,))
    # Ändrat medvetet (användaren 2026-11-02: "Ingenting är heller automatiskt ifyllt av AI utan jag var tvungen att
    # själv klicka på fyll i med AI-stödet"): det första formuläret fylls också i, efter utredningen.
    assert json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (forsta,)))["utkast_av"] == "AI"
    s = sida(client, aid, utred)
    assert "AI-stödet har fyllt i ett förslag" in s.get_text()


def test_ett_utkast_som_manniskan_sparat_skrivs_inte_over(env, monkeypatch):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    assert client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", data={"vad": "Min egen text.", "utkast": "1"},
                       headers=cid(client)).status_code == 204
    from diarium import agent, eht_ai
    import asyncio

    async def ask_llm(prompt, system, schema, tank=False):
        return {"vad": "AI-text.", "bedomning": "", "motivering": "", "plats": "", "former": [], "grund": ""}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    os.environ["DIARIUM_DB"] = db
    asyncio.run(eht_ai.fyll_arende(aid))
    assert json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (uid,)))["utkast"]["vad"] == "Min egen text."
