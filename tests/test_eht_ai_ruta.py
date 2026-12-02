"""AI-stödet i elevärendenas formulär, användaren 2026-10-26:

- "OM AI-stödet redan har analyserat och fyllt i så ska den inte gå igenom det igen, eller hur, eftersom inget har
  ändrats?" (eht_ai.grund_nyckel, och eht.eht_uppgift_spara som inte fyller i nästa steg igen när det som stod ifyllt
  sparades utan ändring).
- "Man borde kunna slå ihop alla tre rutorna på ett snyggt sätt som tar mindre plats, med möjlighet att expandera en mer
  detaljerad vy" (en ruta, .eht-ai-ruta, med förklaringen i details.eht-ai-mer).
- Anmälan: ledande frågor "utan att skrämma anmälaren" (eht.anmal_text).

Allt via HTTP (AGENTS.md T1), med fel roll (T3), avgränsat till sin del av sidan (T4)."""
import asyncio
import json
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht_formular import INFORMERA, nytt_krankningsarende, sida, skicka, uppgift  # noqa: E402
from test_eht_anmal import ANMALAN, _skicka, falsk_ai, nollstall  # noqa: E402,F401


def _llm(anrop, varden):
    async def llm(prompt, system, schema):
        if "pastaenden" in schema["properties"]:
            return {"pastaenden": [], "andringar": []}
        anrop.append(prompt)
        return {k: v for k, v in varden.items() if k in schema["properties"]}
    return llm


def _formularet(s):
    """Det som formuläret skickar, som en webbläsare: fält med värde, ikryssade rutor och valda alternativ."""
    data = {}
    for el in s.select("#eht-formular input, #eht-formular textarea, #eht-formular select"):
        n = el.get("name")
        if not n or el.has_attr("disabled") or el.find_parent("template"):
            continue
        if el.name == "textarea":
            v = el.get_text()
        elif el.name == "select":
            o = el.find("option", selected=True)
            v = o.get("value", o.get_text()) if o else ""
        elif el.get("type") == "checkbox":
            if not el.has_attr("checked"):
                continue
            v = el.get("value", "on")
        else:
            v = el.get("value", "")
        data.setdefault(n, []).append(v)
    return data


def test_samma_underlag_fylls_inte_i_igen(env):
    from diarium import eht_ai
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    anrop = []
    llm = _llm(anrop, {"plats": "Skolgården", "vad": "Eleven blev kallad fula ord."})
    os.environ["DIARIUM_DB"] = db
    assert asyncio.run(eht_ai.fyll_uppgift(uid, llm)) is True and len(anrop) == 1
    assert asyncio.run(eht_ai.fyll_uppgift(uid, llm)) is False and len(anrop) == 1, "inget nytt: AI-stödet frågas inte"
    # Något nytt i ärendet (ett gjort steg): då fyller det i igen.
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    anrop.clear()
    assert asyncio.run(eht_ai.fyll_uppgift(uid, llm)) is True and len(anrop) == 1
    # Knappen frågar alltid (människan bad om det).
    assert asyncio.run(eht_ai.fyll_uppgift(uid, llm, ifyllt={})) is True and len(anrop) == 2


def test_sparat_utan_andring_fyller_inte_i_nasta_steg_igen(env, monkeypatch):
    from diarium import eht_ai
    client, db = env
    logga_in(client, "EHT")
    sett = []

    async def fyll_arende(arende_id, llm=None, max_antal=3, bara_tomma=False):
        sett.append(bara_tomma)
        return 0
    monkeypatch.setattr(eht_ai, "fyll_arende", fyll_arende)
    os.environ["DIARIUM_DB"] = db
    for andra in (False, True):
        aid = nytt_krankningsarende(client)
        uid = uppgift(db, aid, "INFORMERA_REKTOR")
        assert asyncio.run(eht_ai.fyll_uppgift(uid, _llm([], INFORMERA))) is True
        data = _formularet(sida(client, aid, uid))
        assert data["vad"] == [INFORMERA["vad"]]
        if andra:
            data["vad"] = ["Eleven blev kallad fula ord på rasten. Rastvakten hörde det själv."]
        sett.clear()
        r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", data=data, headers=cid(client))
        assert r.status_code == 200, r.text[:300]
        # Oförändrat: bara steg utan förslag fylls i. Ändrat: förslagen fylls i igen med det nya.
        assert sett == [not andra], andra


def test_en_ruta_for_ai_stodet(env):
    from diarium import eht_ai
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "INFORMERA_REKTOR")
    os.environ["DIARIUM_DB"] = db
    assert asyncio.run(eht_ai.fyll_uppgift(uid, _llm([], INFORMERA))) is True
    s = sida(client, aid, uid)
    rutor = s.select(".eht-ai-ruta")
    assert len(rutor) == 1 and not s.select(".ai-utkast") and not s.select("#ai-pagar"), "en ruta, inte tre"
    ruta = rutor[0]
    assert "AI-stödet har fyllt i ett förslag" in ruta.select_one(".eht-ai-lage").get_text()
    assert ruta.select_one(".eht-ai-form button").get_text(strip=True) == "Fyll i igen med AI-stödet"
    mer = ruta.select_one("details.eht-ai-mer")
    assert mer and not mer.has_attr("open") and "bara i igen när något nytt" in mer.get_text(), "förklaringen är ihopfälld"
    # Medan AI-stödet fyller i: ingen knapp, Fråga AI får kroken data-ai-jobb och /api/ai/aktivitet (beslut 2026-12-02).
    # Ändrat medvetet (T2, docs/plan/2026-12-02_ai_status_i_fraga_ai.md): ersätter per-sida hx-get-polling i .eht-ai-ruta.
    eht_ai.PAGAR.add(uid)
    try:
        ruta = sida(client, aid, uid).select_one(".eht-ai-ruta")
        assert "pagar" in ruta["class"] and ruta.select_one("#ai-pagar") and not ruta.select_one(".eht-ai-form")
        krok = ruta.select_one("[data-ai-jobb]")
        assert krok and f"eht-u:{aid}:{uid}" in krok["data-ai-jobb"]
        akt = client.get(f"/api/ai/aktivitet?bevaka=eht-u:{aid}:{uid}").json()
        assert akt["jobb"][0]["status"] == "pagar"
        r = client.get(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai-lage")
        assert r.status_code == 204 and "HX-Refresh" not in r.headers
    finally:
        eht_ai.PAGAR.discard(uid)
    assert client.get(f"/api/ai/aktivitet?bevaka=eht-u:{aid}:{uid}").json()["jobb"][0]["status"] == "klar"
    r = client.get(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai-lage")
    assert r.status_code == 200 and r.headers["HX-Refresh"] == "true"
    for roll in ("ADMIN", "REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.get(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai-lage").status_code in (403, 404), roll


def test_anmalan_med_de_frivilliga_fragorna(env, monkeypatch):
    client, db = env
    falsk_ai(monkeypatch)
    aid = _skicka(client, db, {**ANMALAN, "hur": "Jag såg det själv", "samtal": "Jag frågade, och de sa att det var lek.",
                               "lost": "Nej, det behöver följas upp"})
    anm = json.loads(rader(db, "SELECT anmalan_data FROM arende WHERE id = ?", (aid,)))
    # Ändrat medvetet (användaren 2026-10-26): "Är det löst" heter "Har det upphört" och är obligatoriskt; dagen för
    # uppföljningen står sist. Ändrat medvetet (användaren 2026-11-01): anmälarens bedömning (allvar) står med.
    assert anm["original"] == (ANMALAN["vad"] + "\n\nHur anmälaren fick veta det: Jag såg det själv\n\nSamtal med "
                               "eleverna: Jag frågade, och de sa att det var lek.\n\nAnmälarens bedömning: Jag är osäker: "
                               "elevhälsan och rektorn får bedöma\n\nHar det upphört: Nej, det behöver "
                               f"följas upp\n\nUppföljning med anmälaren planerad: {ANMALAN['uppfoljning']}")
    assert anm["epost"] == "ola.idrott@skola.se", "personalens e-post, för frågor med en säker länk"
    aid = _skicka(client, db, {**ANMALAN, "hur": "Något annat", "lost": "Ja, det har upphört"})
    anm = json.loads(rader(db, "SELECT anmalan_data FROM arende WHERE id = ?", (aid,)))
    assert anm["original"] == ANMALAN["vad"] + ("\n\nAnmälarens bedömning: Jag är osäker: elevhälsan och rektorn får "
                                                "bedöma\n\nHar det upphört: Ja, det har upphört"), "svar utanför listan räknas inte"
    assert anm["uppfoljning"] == "", "har det upphört sparas ingen dag för uppföljningen"
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s.select_one("#anmal-original").get_text() == anm["original"]
