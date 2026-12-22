"""Utredningen (användaren 2026-10-24): AI-stödet fyller i allt utom frågorna direkt; frågorna står under Utökad
utredning; har ni svar fyller AI-stödet i "Vad har hänt", bedömningen och motiveringen igen utifrån svaren, med
självkontroll av vem som sa vad. Allt via HTTP (AGENTS.md T1), med fel roll (T3)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_eht import byt  # noqa: E402,F401
from test_eht_formular import nytt_krankningsarende, sida, uppgift  # noqa: E402
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401

SVAR = {"fragor-0-till": "Vera", "fragor-0-fraga": "Berätta vad som hände.", "fragor-0-svar": "Max tog min mössa och knuffade mig.",
        "samtal-0-med": "Ola Idrott", "samtal-0-text": "Ola såg knuffen vid skåpen."}


def _ai(client, aid, uid, data):
    return client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai", data=data, headers=cid(client))


def test_utredningen_steg_fragor_svar_och_roller(env, monkeypatch):
    """Samlar utredningssteg: ihopfällda frågor, fler frågor efter befintliga, steg 2 från svar, bevarade svar och T3-roller."""
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")

    # 1. Utredningen fylls i utan frågor och frågorna är ihopfällda, sedan Utökad utredning.
    aid1 = nytt_krankningsarende(client)
    uid1 = uppgift(db, aid1, "UTRED")
    s = sida(client, aid1, uid1)
    form = s.select_one("#eht-ai form.eht-ai-form")
    assert form.has_attr("novalidate") and form.button.get_text(strip=True) == "Fyll i med AI-stödet"
    assert "de tidigare stegen" in s.select_one("#eht-ai .eht-ai-steg").get_text()
    utokad = s.select_one("#eht-formular details#utokad")
    assert utokad and not utokad.has_attr("open")
    assert "Utökad utredning" in utokad.summary.get_text() and utokad.select_one("fieldset.eht-rader input[name=fragor-0-fraga]")
    assert utokad.select_one("#fragor-steg button")["type"] == "button"
    assert json.loads(utokad.select_one("#fragor-steg button")["hx-vals"]) == {"steg": "fragor"}
    assert json.loads(s.select_one("#eht-formular #svar-steg button")["hx-vals"]) == {"steg": "svar"}
    assert s.select_one("#svar-steg").find_next("textarea")["name"] == "vad"
    etikett = s.find("label", attrs={"for": "f-vad"}).get_text(" ", strip=True)
    assert "AI-stödet fyller i" in etikett and "Du skriver" not in etikett

    sett = []

    async def ask_1(prompt, system, schema, tank=False):
        if "pastaenden" in schema["properties"]:
            return {"pastaenden": [], "andringar": []}
        sett.append((prompt, schema))
        if "fragor" in schema["properties"]:
            return {"fragor": [{"till": "Vera", "fraga": "Berätta vad som hände."}, {"till": "Max", "fraga": "Vad hände innan?"}]}
        return {"plats": "Korridoren", "former": [], "grund": "", "vad": "Enligt anmälan knuffade Max Vera.",
                "bedomning": "Det går inte att avgöra", "motivering": ""}
    monkeypatch.setattr(agent, "ask_llm", ask_1)
    assert _ai(client, aid1, uid1, {}).status_code == 204
    prompt, schema = sett[-1]
    assert set(schema["properties"]) == {"samtal", "plats", "former", "grund", "vad", "bedomning", "motivering"}
    assert "Fyll i det som anmälan och de tidigare stegen" in prompt and "skriv aldrig att utredningen inte har börjat" in prompt
    s = sida(client, aid1, uid1)
    assert s.find("textarea", attrs={"name": "vad"}).get_text() == "Enligt anmälan knuffade Max Vera."
    assert not s.select_one("details#utokad").has_attr("open")
    ifyllt = {"vad": "Enligt anmälan knuffade Max Vera.", "bedomning": "Det går inte att avgöra", "plats": "Korridoren"}
    assert _ai(client, aid1, uid1, {"steg": "fragor", **ifyllt}).status_code == 204
    assert set(sett[-1][1]["properties"]) == {"fragor"}
    s = sida(client, aid1, uid1)
    assert s.select_one("details#utokad").has_attr("open")
    assert s.find("input", attrs={"name": "fragor-1-fraga"})["value"] == "Vad hände innan?"
    assert s.find("textarea", attrs={"name": "vad"}).get_text() == "Enligt anmälan knuffade Max Vera."
    assert s.select_one("#fragor-steg button").get_text(strip=True) == "Föreslå fler frågor"

    # 2. Fler frågor läggs till efter de som finns och behåller svaren.
    aid2 = nytt_krankningsarende(client)
    uid2 = uppgift(db, aid2, "UTRED")
    sett2 = []

    async def ask_2(prompt, system, schema, tank=False):
        sett2.append(prompt)
        return {"fragor": [{"till": "Vera", "fraga": "Berätta vad som hände."}, {"till": "Max", "fraga": "Hur mår du nu?"}]}
    monkeypatch.setattr(agent, "ask_llm", ask_2)
    assert _ai(client, aid2, uid2, {"steg": "fragor", **SVAR}).status_code == 204
    assert "Föreslå bara nya frågor" in sett2[-1]
    s2 = sida(client, aid2, uid2)
    assert [s2.find("input", attrs={"name": f"fragor-{i}-fraga"})["value"] for i in range(2)] == [
        "Berätta vad som hände.", "Hur mår du nu?"]
    assert s2.find("textarea", attrs={"name": "fragor-0-svar"}).get_text() == "Max tog min mössa och knuffade mig."

    # 3. Steg två fyller i utifrån svaren, avvisar tomt underlag (400), och bevarar egen text.
    aid3 = nytt_krankningsarende(client)
    uid3 = uppgift(db, aid3, "UTRED")
    sett3 = []

    async def ask_3(prompt, system, schema, tank=False):
        if "pastaenden" in schema["properties"]:
            return {"pastaenden": [], "andringar": []}
        sett3.append((prompt, schema))
        return {"vad": "Vera berättar att Max tog hennes mössa och knuffade henne.",
                "bedomning": "Ja, eleven har blivit kränkt",
                "motivering": "Det som talar för: Ola såg knuffen. Det som talar emot: inget. Skolans slutsats: en kränkning."}
    monkeypatch.setattr(agent, "ask_llm", ask_3)
    r_tom = _ai(client, aid3, uid3, {"steg": "svar", "fragor-0-fraga": "Berätta vad som hände."})
    assert r_tom.status_code == 400 and "svaren" in r_tom.json()["detail"] and sett3 == []
    assert _ai(client, aid3, uid3, {"steg": "svar", **SVAR}).status_code == 204
    assert set(sett3[0][1]["properties"]) == {"vad", "bedomning", "motivering"}
    assert "Max tog min mössa" in sett3[0][0] and "Ola såg knuffen" in sett3[0][0]
    s3 = sida(client, aid3, uid3)
    assert s3.find("textarea", attrs={"name": "fragor-0-svar"}).get_text() == "Max tog min mössa och knuffade mig."
    assert s3.find("textarea", attrs={"name": "vad"}).get_text().startswith("Vera berättar")
    assert s3.find("select", attrs={"name": "bedomning"}).find("option", selected=True).get_text() == "Ja, eleven har blivit kränkt"
    assert s3.find("textarea", attrs={"name": "motivering"}).get_text().strip() == (
        "Det som talar för:\nOla såg knuffen.\n\nDet som talar emot:\ninget.\n\nSkolans slutsats:\nen kränkning.")
    assert _ai(client, aid3, uid3, {"steg": "svar", **SVAR, "vad": "Min egen text."}).status_code == 204
    assert "Min egen text." in sett3[1][0]
    assert sida(client, aid3, uid3).find("textarea", attrs={"name": "vad"}).get_text() == "Min egen text."

    # 4. Föreslå frågor igen efter AI-utkast behåller människans svar.
    aid4 = nytt_krankningsarende(client)
    uid4 = uppgift(db, aid4, "UTRED")

    async def ask_4(prompt, system, schema, tank=False):
        if "fragor" in schema["properties"]:
            return {"fragor": [{"till": "Max", "fraga": "En ny fråga."}] * 6, "plats": "", "former": [], "grund": ""}
        return {"vad": "x", "bedomning": "", "motivering": ""}
    monkeypatch.setattr(agent, "ask_llm", ask_4)
    assert _ai(client, aid4, uid4, {"steg": "svar", **SVAR}).status_code == 204
    assert _ai(client, aid4, uid4, {"steg": "fragor", **SVAR}).status_code == 204
    assert sida(client, aid4, uid4).find("textarea", attrs={"name": "fragor-0-svar"}).get_text() == "Max tog min mössa och knuffade mig."

    # 5. T3: fel roll får inte be om steg två.
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        assert _ai(client, aid4, uid4, {"steg": "svar", **SVAR}).status_code in (303, 403), roll


def test_ai_sjalvkontroll_och_formulera_om(env, monkeypatch):
    """AI-stödet kontrollerar vem som sa vad i steg två och i Formulera om, samt meddelar vid timeout."""
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    kontroller = []

    async def ask_llm(prompt, system, schema, tank=False):
        if "pastaenden" in schema["properties"]:
            kontroller.append(prompt)
            assert "Max tog min mössa" in prompt and "Max sa att han skojade" in prompt
            assert list(schema["properties"])[:2] == ["pastaenden", "andringar"]
            return {"pastaenden": [{"pastaende": "Vera skojade", "citat": "", "stammer": False}],
                    "andringar": ["Det var Max, inte Vera, som sa att han skojade."],
                    "vad": "Max tog Veras mössa. Max sa att han skojade.", "motivering": ""}
        return {"vad": "Max tog Veras mössa. Vera sa att hon skojade.", "bedomning": "", "motivering": "Skolans slutsats: oklart."}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    data = {"steg": "svar", **SVAR, "fragor-1-fraga": "Vad sa Max?", "fragor-1-svar": "Max sa att han skojade."}
    assert _ai(client, aid, uid, data).status_code == 204 and len(kontroller) == 1
    s = sida(client, aid, uid)
    assert s.find("textarea", attrs={"name": "vad"}).get_text() == "Max tog Veras mössa. Max sa att hen skojade."  # utan kön (AH8, 2026-12-22)
    assert s.find("textarea", attrs={"name": "motivering"}).get_text().strip() == "Skolans slutsats:\noklart."
    assert not s.select_one("#ai-kontroll") and "rättade" not in s.get_text()
    assert json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (uid,)))["kontroll"]["andringar"] == [
        "Det var Max, inte Vera, som sa att hen skojade."]

    async def tyst(prompt, system, schema, tank=False):
        if "pastaenden" in schema["properties"]:
            raise TimeoutError
        return {"vad": "", "bedomning": "", "motivering": "Ny text."}
    monkeypatch.setattr(agent, "ask_llm", tyst)
    assert _ai(client, aid, uid, {**data, "vad": "Min text."}).status_code == 204
    assert "kunde inte kontrollera texten" in sida(client, aid, uid).select_one("#ai-kontroll").get_text()

    # Formulera om kontrolleras också.
    async def ask_form(prompt, system, schema, tank=False):
        if "pastaenden" in schema["properties"]:
            assert "max sa att han skojade" in prompt
            return {"pastaenden": [], "andringar": ["Max, inte Vera, skojade."], "text": "Max sa att han skojade."}
        return {"text": "Vera sa att hon skojade."}
    monkeypatch.setattr(agent, "ask_llm", ask_form)
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/formulera", headers=cid(client),
                    data={"_falt": "vad", "_text": "max sa att han skojade"})
    assert r.status_code == 200 and r.json()["text"] == "Max sa att hen skojade."
