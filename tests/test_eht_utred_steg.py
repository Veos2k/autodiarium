"""Utredningen (användaren 2026-10-24): AI-stödet fyller i allt utom frågorna direkt; frågorna står under Utökad
utredning; har ni svar fyller AI-stödet i "Vad har hänt", bedömningen och motiveringen igen utifrån svaren.
Allt via HTTP (AGENTS.md T1), med fel roll (T3)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht import byt  # noqa: E402,F401
from test_eht_formular import nytt_krankningsarende, sida, uppgift  # noqa: E402

SVAR = {"fragor-0-till": "Vera", "fragor-0-fraga": "Berätta vad som hände.", "fragor-0-svar": "Max tog min mössa och knuffade mig.",
        "samtal-0-med": "Ola Idrott", "samtal-0-text": "Ola såg knuffen vid skåpen."}


def _ai(client, aid, uid, data):
    return client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai", data=data, headers=cid(client))


def test_utredningen_fylls_i_utan_fragor_och_fragorna_ar_ihopfallda(env, monkeypatch):
    """Ersätter testet av de tre stegen (2026-10-24 förmiddag). Användaren 2026-10-24 eftermiddag: "Steg 3 Utred vad som
    hänt.. kan direkt fyllas i av AI:n och initialt kan Frågor att ställa vara ihopfälld och bara fällas ut om man
    aktivt väljer en utökad utredning och då kan AI föreslå ytterligare frågor. Men initialt ska bara allt annat fyllas
    i med information från tidigare steg." """
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    s = sida(client, aid, uid)
    # Förut kontrollerade htmx de obligatoriska fälten i hx-include, och knappen gjorde ingenting.
    form = s.select_one("#eht-ai form.eht-ai-form")
    assert form.has_attr("novalidate") and form.button.get_text(strip=True) == "Fyll i med AI-stödet"
    assert "de tidigare stegen" in s.select_one("#eht-ai .eht-ai-steg").get_text()
    utokad = s.select_one("#eht-formular details#utokad")
    assert utokad and not utokad.has_attr("open"), "frågorna är ihopfällda"
    assert "Utökad utredning" in utokad.summary.get_text() and utokad.select_one("fieldset.eht-rader input[name=fragor-0-fraga]")
    knapp = utokad.select_one("#fragor-steg button")
    assert knapp["type"] == "button" and json.loads(knapp["hx-vals"]) == {"steg": "fragor"}
    knapp = s.select_one("#eht-formular #svar-steg button")
    assert knapp["type"] == "button" and json.loads(knapp["hx-vals"]) == {"steg": "svar"}
    assert s.select_one("#svar-steg").find_next("textarea")["name"] == "vad"
    etikett = s.find("label", attrs={"for": "f-vad"}).get_text(" ", strip=True)
    assert "AI-stödet fyller i" in etikett and "Du skriver" not in etikett
    sett = []

    async def ask_llm(prompt, system, schema, tank=False):
        if "pastaenden" in schema["properties"]:
            return {"pastaenden": [], "andringar": []}
        sett.append((prompt, schema))
        if "fragor" in schema["properties"]:
            return {"fragor": [{"till": "Vera", "fraga": "Berätta vad som hände."}, {"till": "Max", "fraga": "Vad hände innan?"}]}
        return {"plats": "Korridoren", "former": [], "grund": "", "vad": "Enligt anmälan knuffade Max Vera.",
                "bedomning": "Det går inte att avgöra", "motivering": ""}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    # Med ett helt tomt formulär: allt utom frågorna, utifrån ärendet och de tidigare stegen.
    assert _ai(client, aid, uid, {}).status_code == 204
    prompt, schema = sett[-1]
    # samtal sedan 2026-10-25: samtal som redan har ägt rum vid händelsen fyller AI-stödet i (användaren).
    assert set(schema["properties"]) == {"samtal", "plats", "former", "grund", "vad", "bedomning", "motivering"}
    # Förut stod "Utredningen har inte börjat än" i prompten. Användaren 2026-10-25: frågorna och samtalen vid händelsen
    # är en utredning som redan är gjord, så AI-stödet får aldrig skriva att den inte har börjat.
    assert "Fyll i det som anmälan och de tidigare stegen" in prompt and "skriv aldrig att utredningen inte har börjat" in prompt
    s = sida(client, aid, uid)
    assert s.find("textarea", attrs={"name": "vad"}).get_text() == "Enligt anmälan knuffade Max Vera."
    assert not s.select_one("details#utokad").has_attr("open")
    # Utökad utredning: AI-stödet föreslår frågor; sedan är frågorna utfällda och knappen föreslår fler.
    # Knappen står i formuläret: htmx skickar med det som står i fälten.
    ifyllt = {"vad": "Enligt anmälan knuffade Max Vera.", "bedomning": "Det går inte att avgöra", "plats": "Korridoren"}
    assert _ai(client, aid, uid, {"steg": "fragor", **ifyllt}).status_code == 204
    assert set(sett[-1][1]["properties"]) == {"fragor"}
    s = sida(client, aid, uid)
    assert s.select_one("details#utokad").has_attr("open")
    assert s.find("input", attrs={"name": "fragor-1-fraga"})["value"] == "Vad hände innan?"
    assert s.find("textarea", attrs={"name": "vad"}).get_text() == "Enligt anmälan knuffade Max Vera.", "resten står kvar"
    assert s.select_one("#fragor-steg button").get_text(strip=True) == "Föreslå fler frågor"


def test_fler_fragor_laggs_till_efter_de_som_finns(env, monkeypatch):
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    sett = []

    async def ask_llm(prompt, system, schema, tank=False):
        sett.append(prompt)
        return {"fragor": [{"till": "Vera", "fraga": "Berätta vad som hände."}, {"till": "Max", "fraga": "Hur mår du nu?"}]}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    assert _ai(client, aid, uid, {"steg": "fragor", **SVAR}).status_code == 204
    assert "Föreslå bara nya frågor" in sett[-1]
    s = sida(client, aid, uid)
    assert [s.find("input", attrs={"name": f"fragor-{i}-fraga"})["value"] for i in range(2)] == [
        "Berätta vad som hände.", "Hur mår du nu?"], "samma fråga en gång, den nya efter"
    assert s.find("textarea", attrs={"name": "fragor-0-svar"}).get_text() == "Max tog min mössa och knuffade mig."


def test_steg_tva_fyller_i_utifran_svaren(env, monkeypatch):
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    sett = []

    async def ask_llm(prompt, system, schema, tank=False):
        if "pastaenden" in schema["properties"]:
            return {"pastaenden": [], "andringar": []}  # kontrollen: allt stämmer (den prövas i testet nedanför)
        sett.append((prompt, schema))
        return {"vad": "Vera berättar att Max tog hennes mössa och knuffade henne.",
                "bedomning": "Ja, eleven har blivit kränkt",
                "motivering": "Det som talar för: Ola såg knuffen. Det som talar emot: inget. Skolans slutsats: en kränkning."}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    # Utan svar finns inget underlag: AI-stödet frågas inte.
    r = _ai(client, aid, uid, {"steg": "svar", "fragor-0-fraga": "Berätta vad som hände."})
    assert r.status_code == 400 and "svaren" in r.json()["detail"] and sett == []
    r = _ai(client, aid, uid, {"steg": "svar", **SVAR})
    assert r.status_code == 204, r.text
    prompt, schema = sett[0]
    assert set(schema["properties"]) == {"vad", "bedomning", "motivering"}
    assert "Max tog min mössa" in prompt and "Ola såg knuffen" in prompt, "svaren och samtalen är underlaget"
    s = sida(client, aid, uid)
    assert s.find("textarea", attrs={"name": "fragor-0-svar"}).get_text() == "Max tog min mössa och knuffade mig."
    assert s.find("textarea", attrs={"name": "vad"}).get_text().startswith("Vera berättar")
    assert s.find("select", attrs={"name": "bedomning"}).find("option", selected=True).get_text() == "Ja, eleven har blivit kränkt"
    assert s.find("textarea", attrs={"name": "motivering"}).get_text().strip() == (
        "Det som talar för:\nOla såg knuffen.\n\nDet som talar emot:\ninget.\n\nSkolans slutsats:\nen kränkning.")
    # Det människan har skrivit i Vad har hänt skrivs inte över.
    r = _ai(client, aid, uid, {"steg": "svar", **SVAR, "vad": "Min egen text."})
    assert r.status_code == 204 and "Min egen text." in sett[1][0]
    assert sida(client, aid, uid).find("textarea", attrs={"name": "vad"}).get_text() == "Min egen text."


def test_foresla_fragorna_igen_behaller_svaren(env, monkeypatch):
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")

    async def ask_llm(prompt, system, schema, tank=False):
        if "fragor" in schema["properties"]:
            return {"fragor": [{"till": "Max", "fraga": "En ny fråga."}] * 6, "plats": "", "former": [], "grund": ""}
        return {"vad": "x", "bedomning": "", "motivering": ""}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    assert _ai(client, aid, uid, {"steg": "svar", **SVAR}).status_code == 204  # utkastet är nu AI-stödets, med svaren
    assert _ai(client, aid, uid, {"steg": "fragor", **SVAR}).status_code == 204
    s = sida(client, aid, uid)
    assert s.find("textarea", attrs={"name": "fragor-0-svar"}).get_text() == "Max tog min mössa och knuffade mig.", \
        "svaren som en människa har skrivit försvinner aldrig"


def test_fel_roll_far_inte_be_om_steg_tva(env):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        assert _ai(client, aid, uid, {"steg": "svar", **SVAR}).status_code in (303, 403), roll


def test_ai_stodet_kontrollerar_vem_som_sa_vad(env, monkeypatch):
    """Användaren 2026-10-24: AI-stödet blandade ihop vem som sa "jag skojade bara". Ett andra anrop kontrollerar texten
    mot svaren och rättar (vad det rättade visas inte, användaren 2026-10-24 kväll). Svarar kontrollen inte, säger sidan det."""
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    kontroller = []

    async def ask_llm(prompt, system, schema, tank=False):
        if "pastaenden" in schema["properties"]:
            kontroller.append(prompt)
            assert "Max tog min mössa" in prompt and "Max sa att han skojade" in prompt, "kontrollen läser svaren"
            assert list(schema["properties"])[:2] == ["pastaenden", "andringar"], "citaten först, sedan texten"
            return {"pastaenden": [{"pastaende": "Vera skojade", "citat": "", "stammer": False}],
                    "andringar": ["Det var Max, inte Vera, som sa att han skojade."],
                    "vad": "Max tog Veras mössa. Max sa att han skojade.", "motivering": ""}
        return {"vad": "Max tog Veras mössa. Vera sa att hon skojade.", "bedomning": "", "motivering": "Skolans slutsats: oklart."}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    data = {"steg": "svar", **SVAR, "fragor-1-fraga": "Vad sa Max?", "fragor-1-svar": "Max sa att han skojade."}
    assert _ai(client, aid, uid, data).status_code == 204 and len(kontroller) == 1
    s = sida(client, aid, uid)
    assert s.find("textarea", attrs={"name": "vad"}).get_text() == "Max tog Veras mössa. Max sa att han skojade."
    assert s.find("textarea", attrs={"name": "motivering"}).get_text().strip() == "Skolans slutsats:\noklart.", \
        "ett tomt fält i kontrollens svar: texten står kvar"
    # Ändrat medvetet 2026-10-24 kväll (användaren: "Det behöver aldrig informeras om ... att AI:n självkontroll
    # åtgärdat något"): vad kontrollen rättade syns inte på sidan, det står bara i uppgiftens data.
    assert not s.select_one("#ai-kontroll") and "rättade" not in s.get_text()
    assert json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (uid,)))["kontroll"]["andringar"] == [
        "Det var Max, inte Vera, som sa att han skojade."]

    async def tyst(prompt, system, schema, tank=False):
        if "pastaenden" in schema["properties"]:
            raise TimeoutError
        return {"vad": "", "bedomning": "", "motivering": "Ny text."}
    monkeypatch.setattr(agent, "ask_llm", tyst)
    assert _ai(client, aid, uid, {**data, "vad": "Min text."}).status_code == 204
    assert "kunde inte kontrollera texten" in sida(client, aid, uid).select_one("#ai-kontroll").get_text()


def test_formulera_om_kontrolleras_ocksa(env, monkeypatch):
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")

    async def ask_llm(prompt, system, schema, tank=False):
        if "pastaenden" in schema["properties"]:
            assert "max sa att han skojade" in prompt
            return {"pastaenden": [], "andringar": ["Max, inte Vera, skojade."], "text": "Max sa att han skojade."}
        return {"text": "Vera sa att hon skojade."}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/formulera", headers=cid(client),
                    data={"_falt": "vad", "_text": "max sa att han skojade"})
    assert r.status_code == 200 and r.json()["text"] == "Max sa att han skojade."
