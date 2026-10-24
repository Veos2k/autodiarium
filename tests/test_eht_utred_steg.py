"""Utredningen i tre steg (användaren 2026-10-24): AI-stödet föreslår frågorna utan att något måste vara ifyllt, du
skriver svaren, sedan fyller AI-stödet i "Vad har hänt", bedömningen och motiveringen utifrån svaren och samtalen.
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


def test_tre_steg_pa_sidan_och_ai_knappen_kraver_inget(env, monkeypatch):
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    s = sida(client, aid, uid)
    # Förut kontrollerade htmx de obligatoriska fälten i hx-include, och knappen gjorde ingenting.
    form = s.select_one("#eht-ai form.eht-ai-form")
    assert form.has_attr("novalidate") and form.button.get_text(strip=True) == "Föreslå frågor med AI-stödet"
    steg = [li.get_text(" ", strip=True) for li in s.select("#eht-ai .eht-tresteg li")]
    assert len(steg) == 3 and "Inget behöver vara ifyllt först" in steg[0] and "Fyll i utifrån svaren" in steg[2]
    knapp = s.select_one("#eht-formular #svar-steg button")
    assert knapp["type"] == "button" and json.loads(knapp["hx-vals"]) == {"steg": "svar"}
    assert s.select_one("#svar-steg").find_next("textarea")["name"] == "vad", "knappen står under svaren, före Vad har hänt"
    etikett = s.find("label", attrs={"for": "f-vad"}).get_text(" ", strip=True)
    assert "AI-stödet fyller i utifrån svaren" in etikett and "Du skriver" not in etikett
    # Steg 1 med ett helt tomt formulär.
    sett = {}

    async def ask_llm(prompt, system, schema, tank=False):
        sett["schema"] = schema
        return {"fragor": [{"till": "Vera", "fraga": "Berätta vad som hände."}] * 6, "plats": "", "former": [], "grund": ""}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    assert _ai(client, aid, uid, {}).status_code == 204
    assert set(sett["schema"]["properties"]) == {"fragor", "plats", "former", "grund"}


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
    assert _ai(client, aid, uid, SVAR).status_code == 204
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
    mot svaren, rättar och visar vad det rättade. Svarar kontrollen inte, säger sidan det."""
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
    k = s.select_one("details#ai-kontroll")
    assert "rättade 1 sak" in k.summary.get_text() and "Det var Max, inte Vera" in k.get_text()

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
