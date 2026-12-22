"""Uppgifternas formulär i elevärenden (användaren 2026-10-21): AI-stödet fyller i, människan granskar och klickar.

Allt via HTTP som en människa gör (AGENTS.md T1); varje väg prövas också med fel roll (T3). Läget nås genom sidorna:
ärendet skapas i EHT-portalen och mallens uppgifter kommer av sig själva.
"""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import asyncio
import json
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import DELTAGARE_VAG, cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401
from test_eht import byt  # noqa: E402


def nytt_krankningsarende(client):
    # Upprepad: lagen kräver då anmälan till huvudmannen, så alla fem stegen finns (användaren 2026-10-25).
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7",
                                          "allvar": "Upprepad kränkning"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": "Vera Vaskadotter", "enhet": "7A"},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    return aid


def uppgift(db, aid, mall):
    return rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = ? AND klar_at IS NULL ORDER BY id", (aid, mall))


def stegen_fore_gjorda(db, aid, mall):
    """Förutsättning: typens steg före mall är gjorda. Ändrat medvetet (användaren 2026-11-02): stegen görs i ordning
    ("Steg 4 och 5 är ju beroende av steg 1-3"), så ett test av ett senare steg börjar med de tidigare gjorda. Stegen
    före prövas var för sig; här sätts de som gjorda direkt."""
    import sqlite3
    from diarium.service import UPPGIFTSMALLAR
    mallar = [m[2] for m in UPPGIFTSMALLAR["KRANKNING"]]
    fore = mallar[:mallar.index(mall)]
    c = sqlite3.connect(db)
    with c:
        c.execute(f"UPDATE arende_uppgift SET klar_at = '2026-10-20T08:00:00' WHERE arende_id = ? AND klar_at IS NULL "
                  f"AND mall IN ({','.join('?' * len(fore))})", (aid, *fore))
    c.close()


def sida(client, aid, uid):
    r = client.get(f"/eht/arenden/{aid}/uppgifter/{uid}")
    assert r.status_code == 200, r.text[:300]
    return BeautifulSoup(r.text, "html.parser")


def skicka(client, aid, uid, data):
    return client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", data=data, headers=cid(client))


INFORMERA = {"datum": "2026-10-20", "allvar": "Upprepad kränkning", "plats": "Skolgården",
             "former": ["Ord (verbalt)", "Utfrysning"], "vad": "Eleven blev kallad fula ord på rasten flera dagar i rad.",
             "direkt": "Rastvakten pratade med eleverna."}


def test_dokumentera_vad_som_hande_skickar_inget(env):
    """Förut "Informera rektorn", en knapp som mejlade rektorn. Användaren 2026-10-24: "Steget att skicka manuellt till
    rektor tas bort"; rektorn får en kort notis automatiskt när kränkningen anmäls (test_eht_rektor_notis.py). Formuläret
    finns kvar som dokumentation: statistiken och anmälan till huvudmannen bygger på det."""
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "INFORMERA_REKTOR")
    s = sida(client, aid, uid)
    assert s.find("select", attrs={"name": "allvar"}) and s.find("textarea", attrs={"name": "vad", "data-renskriv": True})
    rad = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="eht-uppgifter")
    assert rad.find("a", href=f"/eht/arenden/{aid}/uppgifter/{uid}"), "Uppgiften öppnar sitt formulär"
    # Ett obligatoriskt fält saknas: inget sparas, fältet pekas ut.
    r = skicka(client, aid, uid, {**INFORMERA, "allvar": ""})
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "allvar"
    r = skicka(client, aid, uid, {**INFORMERA, "allvar": "Påhittat val"})
    assert r.status_code == 400, "Ett värde utanför listan vägras"
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is None
    r = skicka(client, aid, uid, INFORMERA)
    assert r.status_code == 200, r.text[:300]
    assert r.headers["HX-Redirect"].startswith(f"/eht/arenden/{aid}")
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is not None
    data = json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (uid,)))
    assert data["varden"]["former"] == ["Ord (verbalt)", "Utfrysning"]
    hid = data["handling_id"]
    assert rader(db, "SELECT arende_id FROM handling WHERE id = ?", (hid,)) == aid, "Formuläret är en handling i ärendet"
    assert rader(db, "SELECT beskrivning FROM handling WHERE id = ?", (hid,)) == "Dokumentation av kränkande behandling"
    bo = id_for_roll(db, "BESLUTSFATTARE")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND lank = ?", (bo, f"/eht/arenden/{aid}")) == 1, \
        "rektorn har bara notisen från när ärendet skapades, steget skickar inget"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_informera_rektor'") == 0
    assert skicka(client, aid, uid, INFORMERA).status_code == 409, "En gjord uppgift går inte att skicka igen"


def test_anmalan_till_huvudmannen_ar_rektorns_och_ifylld(env):
    """Ändrat medvetet 2026-10-24 kväll (användaren: rektorn "fastnar" i ett formulär; "rektorn ska kunna läsa notisen
    från EHT, alltså länken till ärendet, utan ytterligare information och skicka notis vidare till Huvudmannen").
    Rektorn skickar anmälan med ett klick i ärendet; det som anmälan säger hämtas ur ärendet."""
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    uid = uppgift(db, aid, "ANMAL_HUVUDMAN")
    assert rader(db, "SELECT ansvarig FROM arende_uppgift WHERE id = ?", (uid,)) == id_for_roll(db, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 403, "bara rektorn"
    byt(client, "BESLUTSFATTARE")
    r = client.get(f"/eht/arenden/{aid}/uppgifter/{uid}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/eht/arenden/{aid}#huvudman-ruta", "inget formulär"
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s.select_one("#huvudman-ruta #huvudman-skicka") and s.select_one("#huvudman-ingen-adress")
    r = client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client))
    assert r.status_code == 200, r.text[:300]
    assert "ingen e-postadress än" in r.json()["text"], "Utan adress sägs det ärligt (demodatan har ett konto)"
    d = json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (uid,)))
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) and d["handling_id"]
    assert d["varden"]["allvar"] == INFORMERA["allvar"] and d["varden"]["datum"] == INFORMERA["datum"]
    assert rader(db, "SELECT beskrivning FROM handling WHERE id = ?", (d["handling_id"],)) == \
        "Anmälan till huvudman om kränkande behandling"
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 409
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert "Huvudmannen har inte läst den än" in s.select_one("#huvudman-gjord").get_text()


def test_atgarder_blir_uppgifter(env):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    stegen_fore_gjorda(db, aid, "ATGARDER")
    uid = uppgift(db, aid, "ATGARDER")
    s = sida(client, aid, uid)
    assert s.find("select", attrs={"name": "atgarder-0-atgard"}) and s.find("datalist", id="lista-personal")
    r = skicka(client, aid, uid, {"atgarder-0-atgard": "Egen åtgärd", "atgarder-0-senast": "2027-01-10"})
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "atgarder-0-egen"
    r = skicka(client, aid, uid, {
        "atgarder-0-atgard": "Ökad vuxennärvaro på platsen", "atgarder-0-vem": "Ola Idrott", "atgarder-0-senast": "2027-01-10",
        "atgarder-1-atgard": "Egen åtgärd", "atgarder-1-egen": "Ny bänkplacering", "atgarder-1-senast": "2027-01-12"})
    assert r.status_code == 200, r.text[:300]
    nya = rader(db, "SELECT text || '|' || tidsmal_at FROM arende_uppgift WHERE arende_id = ? AND text LIKE 'Åtgärd:%' "
                    "ORDER BY id LIMIT 1", (aid,))
    # Ändrat medvetet (användaren 2026-11-15, ärende 2026-0012): "Vem gör det" var otydligt när rektorn ser till att en
    # lärare ber om ursäkt. Fältet heter Ansvarig, och uppgiftens text säger det.
    assert nya == "Åtgärd: Ökad vuxennärvaro på platsen (ansvarig: Ola Idrott)|2027-01-10"
    falt_ = s.select_one('[name="atgarder-0-vem"]')
    assert falt_ and s.select_one(f'label[for="{falt_["id"]}"]').get_text(strip=True) == "Ansvarig"
    assert "Vem gör det" not in s.get_text()
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND text LIKE 'Åtgärd:%'", (aid,)) == 2


def test_uppfoljning_kan_starta_en_ny_runda(env):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    stegen_fore_gjorda(db, aid, "FOLJ_UPP")
    uid = uppgift(db, aid, "FOLJ_UPP")
    r = skicka(client, aid, uid, {"fungerar": "Delvis", "eleven": "Eleven känner sig tryggare men inte helt.",
                                  "nasta": "Nya åtgärder behövs"})
    assert r.status_code == 200, r.text[:300]
    # Ändrat medvetet (användaren 2026-11-02): stegen görs i ordning, så den ursprungliga rundan är redan gjord.
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND mall = 'ATGARDER'",
                 (aid,)) == 2, "Den ursprungliga och den nya rundan"
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL AND mall = 'ATGARDER'",
                 (aid,)) == 1, "den nya rundan väntar"
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL AND mall = 'FOLJ_UPP'",
                 (aid,)) == 1


def test_utkast_sparas_och_ai_skriver_aldrig_over_det(env):
    from diarium import eht_ai
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", data={"utkast": "1", "vad": "Halvfärdigt"},
                    headers=cid(client))
    assert r.status_code == 204, r.text[:200]
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is None, "Ett utkast gör inte uppgiften"
    assert sida(client, aid, uid).find("textarea", attrs={"name": "vad"}).get_text() == "Halvfärdigt"

    async def llm(*a):
        return {"vad": "AI:ns text"}
    os.environ["DIARIUM_DB"] = db
    assert asyncio.run(eht_ai.fyll_uppgift(uid, llm)) is False
    assert sida(client, aid, uid).find("textarea", attrs={"name": "vad"}).get_text() == "Halvfärdigt"


def test_ai_fyller_i_inom_formularet(env):
    """Ändrat medvetet 2026-10-23 och 2026-10-24 (användaren): AI-stödet fyller bara i det som går att hämta ur ärendet.
    I utredningen är det nu allt utom frågorna (de står under Utökad utredning) och samtalen: platsen, formerna,
    diskrimineringsgrunden, vad som har hänt, bedömningen och motiveringen, utifrån anmälan och de tidigare stegen.
    Om vårdnadshavarna vet skriver människan. Ändrat 2026-10-25 (användaren): samtal som redan har ägt rum vid
    händelsen ("de blev tillsagda av personalen direkt, det räknas som samtal") fyller AI-stödet i."""
    from diarium import eht_ai
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    stegen_fore_gjorda(db, aid, "UTRED")
    uid = uppgift(db, aid, "UTRED")
    sett = {}

    async def llm(prompt, system, schema):
        if "pastaenden" in schema["properties"]:
            return {"pastaenden": [], "andringar": []}
        sett["prompt"], sett["schema"] = prompt, schema
        return {"fragor": "Vad hände?\nVem såg det?", "plats": "Skolgården", "former": ["Hot", "Påhittad form"],
                "bedomning": "Det går inte att avgöra", "vad": "Eleven blev hånad.", "motivering": "", "vardnadshavare": "Ja",
                "grund": "Inte ett val", "samtal": [{"med": "Vera Vaskadotter", "datum": "2026-10-21", "satt": "Samtal", "text": "Berättade."}]}
    os.environ["DIARIUM_DB"] = db
    assert asyncio.run(eht_ai.fyll_uppgift(uid, llm)) is True
    assert "Vera Vaskadotter" in sett["prompt"], "AI-stödet läser deltagarna (det lokala AI-stödet, inget lämnar servern)"
    schema = json.dumps(sett["schema"], ensure_ascii=False)
    assert "Funktionsnedsättning" in schema, "Valen står i schemat"
    assert set(sett["schema"]["properties"]) == {"samtal", "plats", "former", "grund", "vad", "bedomning", "motivering"}
    assert "aldrig planerade" in sett["prompt"] and "skriv aldrig att utredningen inte har börjat" in sett["prompt"]
    s = sida(client, aid, uid)
    assert "AI-stödet har fyllt i ett förslag" in s.get_text()
    assert s.find("select", attrs={"name": "plats"}).find("option", selected=True).get_text() == "Skolgården"
    assert s.find("select", attrs={"name": "grund"}).find("option", selected=True) is None, \
        "Ett val utanför listan tas bort: inget är valt"
    kryss = {i["value"] for i in s.find_all("input", attrs={"name": "former", "checked": True})}
    assert kryss == {"Hot"}
    assert s.find("select", attrs={"name": "bedomning"}).find("option", selected=True).get_text() == "Det går inte att avgöra"
    assert s.find("textarea", attrs={"name": "vad"}).get_text() == "Eleven blev hånad."
    # Det som bara människan vet fylls aldrig i, också om modellen svarar med det.
    assert s.find("select", attrs={"name": "vardnadshavare"}).find("option", selected=True) is None
    # Samtalet vid händelsen står i underlaget: det fylls i (förut aldrig, ändrat 2026-10-25).
    assert s.find("input", attrs={"name": "samtal-0-med"}).get("value") == "Vera Vaskadotter"
    assert s.find("select", attrs={"name": "samtal-0-satt"}).find("option", selected=True).get_text() == "Samtal"
    assert s.find("input", attrs={"name": "fragor-0-fraga"}).get("value") in ("", None), "frågorna bara under Utökad utredning"
    tabell = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="eht-uppgifter")
    # Ändrat medvetet (G36, eva-U4 i genomgången 2026-12-05): utredningen sparas, den skickas inte. Förut "Granska och skicka".
    assert tabell.find("a", string="Granska och spara"), "Ärendesidan visar att förslaget väntar på granskning"
    assert rader(db, "SELECT aktor_typ FROM audit_logg WHERE tabell = 'arende_uppgift' AND rad_id = ? AND kanal = 'eht_ai'",
                 (str(uid),)) == "AI"


def test_atgarderna_ar_inte_det_som_redan_gjordes_pa_plats(env):
    """Användaren 2026-10-25: i de flesta fall löser personalen händelsen direkt; det ska inte bli nya åtgärder.
    Användaren 2026-10-26: tillsägelsen och samtalet direkt vid händelsen "borde stå som åtgärd. Ingen ytterliagre åtgärd
    behöver genomföras." Förut lämnade AI-stödet åtgärderna tomma; nu står det som gjordes som en åtgärd med Läge Redan
    gjord, och den blir en uppgift som redan är klar, aldrig en försenad. En elev blir aldrig den som gör åtgärden."""
    from diarium import eht_ai
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    stegen_fore_gjorda(db, aid, "ATGARDER")
    uid = uppgift(db, aid, "ATGARDER")
    sett = {}

    async def llm(prompt, system, schema):
        if "pastaenden" in schema["properties"]:
            return {"pastaenden": [], "andringar": []}
        sett["prompt"], sett["schema"], sett["system"] = prompt, schema, system
        return {"atgarder": [{"atgard": "Egen åtgärd", "egen": "Tillsägelse och samtal med eleverna direkt",
                              "vem": "Ola Idrott", "gjord": "Redan gjord", "senast": "2026-10-20"},
                             {"atgard": "Egen åtgärd", "egen": "Städa matsalen", "vem": "Vera Vaskadotter",
                              "gjord": "Ska göras", "senast": "2026-10-30"}],
                "inga": "Ingen ytterligare åtgärd behövs. Händelsen löstes på plats."}
    os.environ["DIARIUM_DB"] = db
    assert asyncio.run(eht_ai.fyll_uppgift(uid, llm)) is True
    assert set(sett["schema"]["properties"]) == {"atgarder", "inga"}
    assert "Redan gjord" in sett["prompt"] and "Ingen ytterligare åtgärd behövs" in sett["prompt"]
    assert "direkt vid händelsen" in sett["system"]
    s = sida(client, aid, uid)
    assert s.find("textarea", attrs={"name": "inga"}).get_text().startswith("Ingen ytterligare åtgärd")
    assert s.find("input", attrs={"name": "atgarder-0-vem"})["value"] == "Ola Idrott"
    assert s.find("select", attrs={"name": "atgarder-0-gjord"}).find("option", selected=True).get_text() == "Redan gjord"
    assert s.find("input", attrs={"name": "atgarder-1-vem"})["value"] == "", "en elev gör aldrig åtgärden"
    # Spara: den gjorda åtgärden blir en klar uppgift, den andra en öppen.
    r = skicka(client, aid, uid, {"inga": "Ingen ytterligare åtgärd behövs.",
                                  "atgarder-0-atgard": "Egen åtgärd", "atgarder-0-egen": "Tillsägelse och samtal direkt",
                                  "atgarder-0-vem": "Ola Idrott", "atgarder-0-gjord": "Redan gjord",
                                  "atgarder-0-senast": "2026-10-20"})
    assert r.status_code == 200, r.text[:300]
    assert "1 åtgärd var redan gjord" in r.json()["text"]
    klar = rader(db, "SELECT klar_at IS NOT NULL FROM arende_uppgift WHERE arende_id = ? AND text LIKE 'Åtgärd: Tillsägelse%'",
                 (aid,))
    assert klar == 1, "den gjorda åtgärden är en klar uppgift, inte en försenad"


def test_fel_roll_och_fel_arende(env):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "INFORMERA_REKTOR")
    aid2 = nytt_krankningsarende(client)
    assert client.get(f"/eht/arenden/{aid2}/uppgifter/{uid}").status_code == 404, "Uppgiften hör till ett annat ärende"
    for roll in ("ADMIN", "REVISOR", "SYSADMIN"):
        byt(client, roll)
        assert client.get(f"/eht/arenden/{aid}/uppgifter/{uid}", follow_redirects=False).status_code in (403, 303), roll
        assert skicka(client, aid, uid, INFORMERA).status_code == 403, roll
        assert client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai", headers=cid(client)).status_code == 403, roll
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is None


def test_hela_krankningsarendet_med_formular_och_inga_namn_i_loggen(env):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    svar = {
        "INFORMERA_REKTOR": INFORMERA,
        "UTRED": {"vad": "Två elever har kallat Vera Vaskadotter fula ord.", "bedomning": "Ja, eleven har blivit kränkt",
                  "motivering": "Flera har berättat samma sak.", "vardnadshavare": "Ja",
                  "samtal-0-med": "Vera Vaskadotter", "samtal-0-datum": "2026-10-21", "samtal-0-text": "Hon berättade."},
        "ATGARDER": {"inga": "", "atgarder-0-atgard": "Samtal med vårdnadshavare", "atgarder-0-senast": "2027-01-10"},
        "FOLJ_UPP": {"fungerar": "Ja, det har slutat", "eleven": "Eleven är trygg nu.", "nasta": "Avsluta ärendet"},
    }
    for mall, data in svar.items():
        assert skicka(client, aid, uppgift(db, aid, mall), data).status_code == 200, mall
    byt(client, "BESLUTSFATTARE")
    # Ändrat medvetet (2026-11-24, T2, P3-SLIM-04): ANMAL_HUVUDMAN görs via 1-klicksvägen /api/eht/arenden/{id}/huvudman.
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 200
    byt(client, "EHT")
    atgard = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND text LIKE 'Åtgärd:%'", (aid,))
    assert client.post(f"/api/arenden/{aid}/uppgift/{atgard}/klar", headers=cid(client)).status_code == 200
    avsluta = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="avsluta")
    forslag = avsluta.find("textarea", attrs={"name": "anteckning"}).get_text()
    assert "Utredningen: Ja, eleven har blivit kränkt." in forslag and "samtal med vårdnadshavare" in forslag
    assert "Vera" not in forslag, "Avslutstexten har inga namn (R5)"
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": forslag}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    alla = " ".join(str(v) for r in __import__("sqlite3").connect(db).execute("SELECT * FROM audit_logg") for v in r)
    assert "Vera" not in alla and "Vaskadotter" not in alla, "Loggen har inga namn (R2, R10)"
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE arende_id = ? AND riktning = 'UPPRATTAD'", (aid,)) == 5


def test_uppfoljningen_skriver_manniskan_sjalv_med_en_mall(env):
    """Användaren 2026-10-23: i Följ upp har AI-stödet inget att tillägga. Ingen AI-knapp; en mall med rubriker och
    Formulera om med AI-stödet i stället."""
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "FOLJ_UPP")
    s = sida(client, aid, uid)
    assert s.select_one(".eht-ai-form") is None and "Fyll i med AI-stödet" not in s.get_text()
    # Ändrat 2026-10-23 (användaren): panelen säger vad du skriver och hur, och mallen skrivs av AI-stödet utifrån
    # ärendet (data-mall-url); den vanliga mallen (data-mall) är reserv.
    panel = s.select_one("#eht-sjalv").get_text(" ", strip=True)
    assert "Du skriver själv ”Samtal och möten” och ”Hur upplever eleven det nu?”" in panel
    assert "Föreslå rubriker med AI-stödet" in panel and "Formulera om med AI-stödet" in panel
    t = s.find("textarea", attrs={"name": "eleven"})
    assert t["data-mall"].startswith("Hur eleven har det nu:\n")
    assert t["data-mall-url"] == f"/api/eht/arenden/{aid}/uppgifter/{uid}/mall"
    assert t["data-formulera-url"] == f"/api/eht/arenden/{aid}/uppgifter/{uid}/formulera"
    assert s.find("textarea", attrs={"name": "samtal-0-text"})["data-mall-url"].endswith("/mall")
    assert s.select_one('label[for="f-eleven"] .vem-fyller.du').get_text() == "Du skriver"
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai", headers=cid(client))
    assert r.status_code == 400 and "fyller du i själv" in r.json()["detail"]


def test_ai_anvander_och_behaller_det_som_redan_star_i_formularet(env, monkeypatch):
    """Användaren 2026-10-23: det man skrivit skrevs över och användes inte. Nu skickas formuläret med, det som står
    där står kvar och är underlag."""
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    r = client.post("/api/arenden", data={"rubrik": "Frånvaro – åk 4B", "typ": "FRANVARO"}, headers=cid(client))
    aid = r.json()["id"]
    uid = uppgift(db, aid, "UTRED_FRANVARO")
    sett = {}

    async def ask_llm(prompt, system, schema, tank=False):
        sett["prompt"], sett["schema"] = prompt, schema
        return {"omfattning": "Över 20 procent", "orsaker": ["Hälsa"], "plan": "AI:ns plan"}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    s = sida(client, aid, uid)
    assert s.select_one(f'form.eht-ai-form[hx-include="#eht-formular"]'), "formulärets värden följer med"
    assert "”Hur stor är frånvaron?” och ”Möjliga orsaker”" in s.select_one("#eht-ai").get_text()
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai", headers=cid(client),
                    data={"plan": "Mentorn ringer hem varje fredag.", "orsaker": "Skolsituationen (studier, stöd)"})
    assert r.status_code == 204, r.text
    assert "Mentorn ringer hem varje fredag." in sett["prompt"], "det människan skrev är underlag"
    assert set(sett["schema"]["properties"]) == {"omfattning", "orsaker"}
    s = sida(client, aid, uid)
    assert s.find("textarea", attrs={"name": "plan"}).get_text() == "Mentorn ringer hem varje fredag."
    assert s.find("select", attrs={"name": "omfattning"}).find("option", selected=True).get_text() == "Över 20 procent"
    kryss = {i["value"] for i in s.find_all("input", attrs={"name": "orsaker", "checked": True})}
    assert kryss == {"Skolsituationen (studier, stöd)"}, "ett ifyllt fält skrivs inte över"


def test_formulera_om_far_faltet_formularet_och_arendet(env, monkeypatch):
    """Användaren 2026-10-23: "Den skriver inte om korrekt". AI-stödet får veta vilket fält det är, vad fältet är till
    för, resten av formuläret och ärendet."""
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    sett = {}

    async def ask_llm(prompt, system, schema, tank=False):
        if "pastaenden" in schema["properties"]:
            return {"pastaenden": [], "andringar": []}  # kontrollen (2026-10-24): allt stämmer
        sett["prompt"] = prompt
        return {"text": "Skolan bedömer att eleven har blivit kränkt."}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    s = sida(client, aid, uid)
    # Användaren 2026-10-24: motiveringen fyller AI-stödet i utifrån svaren (steg 3), så märket är inte längre "Du skriver".
    assert s.select_one('label[for="f-grund"] .vem-fyller.ai') and \
        s.select_one('label[for="f-motivering"] .vem-fyller.ai').get_text() == "AI-stödet fyller i"  # 2026-10-24 eftermiddag: direkt, utifrån de tidigare stegen
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/formulera", headers=cid(client),
                    data={"_falt": "motivering", "_text": "hon blev kränkt tycker vi", "bedomning": "Ja, eleven har blivit kränkt"})
    assert r.status_code == 200 and r.json() == {"text": "Skolan bedömer att eleven har blivit kränkt."}
    p = sett["prompt"]
    assert "\"Varför bedömer skolan så?\"" in p and "skollagen 6 kap. 3 §" in p and "hon blev kränkt tycker vi" in p
    assert "Skolans bedömning: \"Ja, eleven har blivit kränkt\"" in p and "Ärendet (bara sammanhang)" in p
    assert "förövare" in p, "regeln om neutrala ord finns med"
    assert client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/formulera", headers=cid(client),
                       data={"_falt": "grund", "_text": "x"}).status_code == 400, "bara textfält"


def test_mallen_skrivs_efter_arendet_och_annars_den_vanliga(env, monkeypatch):
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")

    async def ask_llm(prompt, system, schema, tank=False):
        assert "Ärendet:" in prompt and "Vad eleven berättar:" in prompt  # den vanliga mallen som utgångspunkt
        return {"rubriker": ["Vad eleven berättar om rasten", "Har det hänt förut?", "  "]}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    url = f"/api/eht/arenden/{aid}/uppgifter/{uid}/mall"
    r = client.post(url, headers=cid(client), data={"_falt": "vad"})
    assert r.json() == {"text": "Vad eleven berättar om rasten:\n\nHar det hänt förut?\n", "ai": True}

    async def tyst(prompt, system, schema, tank=False):
        raise TimeoutError
    monkeypatch.setattr(agent, "ask_llm", tyst)
    r = client.post(url, headers=cid(client), data={"_falt": "vad"})
    assert r.json()["ai"] is False and r.json()["text"].startswith("Vad eleven berättar:")
    # Frågorna är rader sedan 2026-10-23 (ett textfält finns bara i svaren, och de har ingen mall).
    assert client.post(url, headers=cid(client), data={"_falt": "fragor"}).status_code == 400
    assert client.post(url, headers=cid(client), data={"_falt": "fragor-0-svar"}).json() == {"text": "", "ai": False}
    # Revisorn och registratorn kommer inte åt det.
    logga_in(client, "REVISOR")
    assert client.post(url, headers=cid(client), data={"_falt": "vad"}).status_code == 403


def test_skadegorelse_ar_inte_elevhalsans(env):
    """Ersätter testet av skadegörelse som elevärende (2026-10-23). Användaren 2026-10-24 kväll: "skadegörelse är inget
    för elevhälsan ... Det kan ligga under diariets ärendehantering så länge." Elevhälsan kan inte skapa det, det
    finns inte i anmälan på webben, och registratorns ärende får inga av elevhälsans uppgifter."""
    from diarium import eht
    client, db = env
    logga_in(client, "EHT")
    r = client.post("/api/arenden", data={"rubrik": "Skadegörelse, åk 8", "typ": "SKADEGORELSE"}, headers=cid(client))
    assert r.status_code == 403
    assert "SKADEGORELSE" not in eht.ANMAL_TYPER and "SKADEGORELSE" not in eht.ANMAL_ARENDETYP.values()
    logga_in(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": "Krossat fönster", "typ": "SKADEGORELSE"}, headers=cid(client))
    assert r.status_code == 200, r.text
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (r.json()["id"],)) == 0

def test_motiveringens_rubriker_star_fast_och_far_arendets_fraga(env, monkeypatch):
    """Motiveringen: skälen för och emot och slutsatsen. AI-stödet skriver bara vad skolan ska ta ställning till."""
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    svar = {"fraga": "att Lina har blivit kränkt av Max på bussen."}

    async def ask_llm(prompt, system, schema, tank=False):
        return svar
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    url = f"/api/eht/arenden/{aid}/uppgifter/{uid}/mall"
    r = client.post(url, headers=cid(client), data={"_falt": "motivering"}).json()
    assert r == {"ai": True, "text": "Det som talar för att Lina har blivit kränkt av Max på bussen:\n\n"
                                     "Det som talar emot att Lina har blivit kränkt av Max på bussen:\n\nSkolans slutsats:\n"}
    svar["fraga"] = "Hanna blev kränkt, det är klart"  # ett svar, inte en fråga: den vanliga mallen
    r = client.post(url, headers=cid(client), data={"_falt": "motivering"}).json()
    assert r["ai"] is False and r["text"].startswith("Det som talar för:\n")


def test_fragorna_ar_rader_och_ai_stodet_slar_ihop_samma_fraga(env, monkeypatch):
    """Användaren 2026-10-23: en fråga per rad, lätt att svara på en i taget. Frågorna ska lirka fram orsaken och leda
    till en lösning för eleverna."""
    from diarium import agent
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    sett = {}

    async def ask_llm(prompt, system, schema, tank=False):
        sett["prompt"], sett["schema"] = prompt, schema
        return {"fragor": [{"till": "Lina", "fraga": "Vad hände precis innan?"}, {"till": "Max", "fraga": "Vad hände precis innan?"},
                           {"till": "Lina", "fraga": "Vad behöver du för att det ska bli bra igen?"}],
                "plats": "", "former": [], "grund": ""}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    s = sida(client, aid, uid)
    rad = s.select_one("fieldset.eht-rader")
    assert rad.select_one(".eht-rad-rubrik").get_text() == "Fråga 1" and rad.find("input", attrs={"name": "fragor-0-fraga"})
    # Användaren 2026-10-24 kväll: rader läggs till med en knapp och tas bort, så många som behövs (förut "Fler frågor"
    # med ett fast antal).
    assert rad.find("textarea", attrs={"name": "fragor-0-svar"}) and rad.select_one("button[data-rad-ny]").get_text() == "Lägg till fråga"
    assert rad.select_one(".eht-rad button[data-rad-bort]").get_text() == "Ta bort"
    assert rad.select_one("template#rad-mall-fragor").find("input", attrs={"name": "fragor-__I__-fraga"})
    # Frågorna föreslås under Utökad utredning (steg fragor, användaren 2026-10-24).
    assert client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai", data={"steg": "fragor"}, headers=cid(client)).status_code == 204
    assert "svar" not in sett["schema"]["properties"]["fragor"]["items"]["properties"], "svaren skriver människan"
    assert "Vad som hände precis innan" in sett["prompt"] and "skuldfrågor" in sett["prompt"]
    s = sida(client, aid, uid)
    assert s.find("input", attrs={"name": "fragor-0-till"})["value"] == "Lina och Max, var för sig"
    assert s.find("input", attrs={"name": "fragor-0-fraga"})["value"] == "Vad hände precis innan?"
    assert s.find("input", attrs={"name": "fragor-1-fraga"})["value"] == "Vad behöver du för att det ska bli bra igen?"
    # Samtalsraderna heter Samtal 1, 2 … (förut en siffra i en cirkel). Inga samtal än: en tom rad och Lägg till samtal.
    samtal = s.select_one('fieldset[data-rader="samtal"]')
    assert [p.get_text() for p in samtal.find_all("p", class_="eht-rad-rubrik", recursive=True)
            if not p.find_parent("template")] == ["Samtal 1"]
    assert samtal.select_one("button[data-rad-ny]").get_text() == "Lägg till samtal"


def test_gammalt_fragetext_blir_rader():
    from diarium.eht_mallar import normalisera
    v = normalisera("UTRED", {"fragor": "Vad hände? Var det första gången?\nHur mår du nu?"})
    assert [r["fraga"] for r in v["fragor"]] == ["Vad hände?", "Var det första gången?", "Hur mår du nu?"]


def test_stegen_gors_i_ordning(env):
    """Användaren 2026-11-02: "Steg 4 och 5 är ju beroende av steg 1-3". Ett av typens steg blir klart först när stegen
    före är klara. Formuläret går att förbereda och spara som utkast. Rektorns anmälan till huvudmannen väntar inte och
    hindrar inget annat steg: skolan utreder och gör åtgärder utan att vänta på den."""
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    atg = uppgift(db, aid, "ATGARDER")
    data = {"inga": "", "atgarder-0-atgard": "Samtal med vårdnadshavare", "atgarder-0-senast": "2027-01-10"}
    r = skicka(client, aid, atg, data)
    assert r.status_code == 409 and "Gör steg 1 och 3 först" in r.json()["detail"], r.text
    assert client.post(f"/api/arenden/{aid}/uppgift/{atg}/klar", headers=cid(client)).status_code == 409, "inte förbi formuläret"
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (atg,)) is None
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE arende_id = ?", (aid,)) == 0, "inget sparas som en handling"
    s = sida(client, aid, atg)
    assert "Gör steg 1 och 3 först" in s.find(id="steg-vantar").get_text()
    assert s.find(id="eht-formular").find("button", attrs={"type": "submit", "disabled": True})
    assert client.post(f"/api/eht/arenden/{aid}/uppgifter/{atg}", data={**data, "utkast": "1"},
                       headers=cid(client)).status_code == 204, "ett utkast går att spara"
    rad = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="eht-uppgifter")
    assert [x.get_text() for x in rad.select(".badge-vantar")] == ["Efter steg 1", "Efter steg 1, 3", "Efter steg 1, 3, 4"]
    assert "Utred" in rad.select_one("tr:not(.eht-gjord) .eht-nasta-bricka").find_parent("td").get_text() is False or \
        rad.select_one("tr.eht-nasta") and "Dokumentera" in rad.select_one("tr.eht-nasta").get_text()
    # I ordning: 1, sedan 3 (utan rektorns steg 2), sedan 4.
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    assert skicka(client, aid, uppgift(db, aid, "UTRED"), {
        "vad": "Två elever har kallat Vera fula ord.", "bedomning": "Ja, eleven har blivit kränkt",
        "motivering": "Flera har berättat samma sak.", "vardnadshavare": "Ja"}).status_code == 200
    assert uppgift(db, aid, "ANMAL_HUVUDMAN"), "rektorns steg är inte gjort"
    assert skicka(client, aid, atg, data).status_code == 200
    # Fel roll: revisorn kommer inte åt steget alls.
    byt(client, "REVISOR")
    assert skicka(client, aid, uppgift(db, aid, "FOLJ_UPP"), {"fungerar": "Ja, det har slutat"}).status_code in (403, 404)
