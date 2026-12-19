"""Anmälan utan konto (användaren 2026-10-21): personal utan konto anmäler på webben, ett elevärende skapas och
anmälan sparas som en handling så att elevhälsan kan agera direkt. Användaren 2026-10-24: AI först, så få fält som
möjligt; AI-stödet sorterar och fyller i enligt mallen, och anmälarens egna ord står kvar ordagrant.
Allt via HTTP (AGENTS.md T1)."""
import json
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401
from anmal_hjalp import falsk_post, porten, skicka_anmalan  # noqa: E402


@pytest.fixture(autouse=True)
def nollstall(monkeypatch):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    falsk_post(monkeypatch)


# Användaren 2026-10-26: bara personalen anmäler, med e-postadressen på jobbet (namnet tar koden ur adressen), och
# anmälan säger alltid om det har upphört; annars en dag för uppföljningen.
UPPF_DAG = (__import__("datetime").date.today() + __import__("datetime").timedelta(days=14)).isoformat()
# Ändrat medvetet (användaren 2026-11-01): anmälaren väljer vad det är (allvar), och e-posten verifieras med en länk
# innan anmälan blir en handling (skicka_anmalan gör båda stegen). VET_INTE ger elevhälsans flöde som förut.
ANMALAN = {"epost": "ola.idrott@skola.se", "lost": "Vet inte", "uppfoljning": UPPF_DAG, "allvar": "VET_INTE",
           "vad": "Vera Vaskadotter i 7A blev kallad fula ord i omklädningsrummet vid idrottshallen av två elever. "
                  "Jag pratade med dem direkt."}
FORMULAR = {"datum": "2026-10-20", "allvar": "Eleven upplever sig kränkt", "plats": "Idrottshallen", "former": ["Ord (verbalt)"],
            "vad": "Anmälaren berättar att Vera Vaskadotter blev kallad fula ord av två elever.", "direkt": "Ola pratade med eleverna."}

@pytest.fixture(autouse=True)
def _genom_porten(request):
    """Ändrat medvetet (2026-11-19, P1 och P5 i docs/plan/2026-11-19_porten.md): anmälan finns bakom porten. Varje test
    med en klient går först igenom porten med anmälarens adress, över HTTP. Porten själv prövas i test_porten.py."""
    if "env" in request.fixturenames:
        porten(request.getfixturevalue("env")[0], ANMALAN["epost"])



def falsk_ai(monkeypatch, sort="KRANKNING", sort_text="", formular=None, andringar=(), anrop=None, personer=()):
    """AI-stödet i testerna: sorten, det första formuläret enligt mallen, och kontrollen. anrop: lista som får
    (vad, schema) för varje anrop."""
    from diarium import agent

    async def ask_llm(prompt, system, schema, tank=False):
        p = schema["properties"]
        if anrop is not None:
            anrop.append(("sort" if "sort" in p else "kontroll" if "pastaenden" in p else "formular", schema, prompt))
        if "sort" in p:
            return {"sort": sort, "sort_text": sort_text, "sammanfattning": "Anmälaren berättar att en elev blev illa behandlad.",
                    "personer": list(personer)}
        if "pastaenden" in p:
            return {"pastaenden": [], "andringar": list(andringar),
                    **({k: "Rättad: " + v for k, v in ((k, "x") for k in p if k not in ("pastaenden", "andringar"))} if andringar else {})}
        return {k: v for k, v in (formular if formular is not None else FORMULAR).items() if k in p}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)


def _skicka(client, db, data=None):
    r = skicka_anmalan(client, data or ANMALAN)
    assert r.status_code == 200, r.text[:300]
    nr = BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text()
    return rader(db, "SELECT id FROM arende WHERE arende_nr = ?", (nr,))


def test_formularet_har_sa_fa_falt_som_mojligt(env):
    """Användaren 2026-10-24: "väldigt få anmäler något om det ser avancerat och svårt ut"."""
    client, db = env
    s = BeautifulSoup(client.get("/anmal").text, "html.parser")
    form = s.find("form", action="/anmal")
    # Ändrat medvetet (användaren 2026-10-26): formuläret är bara för personalen på intranätet. Vem är du? (roll),
    # namn och kontakt är borta; i stället e-postadressen på jobbet, obligatorisk. Har det upphört? (lost) är flyttad ut
    # ur de frivilliga frågorna och är obligatorisk, med en dag för uppföljningen.
    # Ändrat medvetet (användaren 2026-11-01): anmälaren väljer vad det är (allvar, obligatoriskt), eftersom det är
    # personalen som avgör om kränkningen är allvarlig eller upprepad (skollagen 6 kap. 10 §).
    # Ändrat medvetet (2026-11-19, E2 i docs/plan/2026-11-19_en_sida_samtal_notiser.md): frivilliga filer.
    # Ändrat medvetet (beslut av användaren 2026-11-23): inget separat e-poststeg/fält bakom porten; inloggad adress används automatiskt.
    # Ändrat medvetet (beslut av användaren 2026-12-04, PT8): personval (q) ur skolregistret finns på steg 1 bakom porten så läraren kan hitta och infoga elevnamn direkt i beskrivningen.
    assert {f["name"] for f in form.find_all(["input", "textarea", "select"])} == {
        "webbplats", "vad", "hur", "samtal", "lost", "uppfoljning", "allvar", "filer", "q"}
    assert all(x.has_attr("required") for x in form.select("fieldset.anmal-allvar input[name=allvar]"))
    assert {f["name"] for f in form.select("details.anmal-mer input, details.anmal-mer textarea")} == {"hur", "samtal"}
    assert not form.select("details.anmal-mer [required]"), "de ledande frågorna är frivilliga"
    assert form.find("textarea", attrs={"name": "vad"}).has_attr("required")
    assert form.find("input", attrs={"name": "epost"}) is None
    assert all(x.has_attr("required") for x in form.select("fieldset.anmal-lost input[name=lost]"))
    assert form.select_one("input[name=uppfoljning]")["type"] == "date"
    assert not form.find(attrs={"name": "roll"}) and "Vem är du" not in form.get_text()
    # Ändrat medvetet (beslut av användaren 2026-11-23): 112-boxen är borttagen från Personalingång/anmälan och
    # ersatt av upplysning om att enklare kränkningar inte behöver registreras (+ ?-lathund).
    assert not s.select_one(".anmal-fara") and s.select_one("#anmal-enklare-info")


def test_anmalan_utan_konto_blir_ett_elevarende(env, monkeypatch):
    client, db = env
    falsk_ai(monkeypatch)
    s = BeautifulSoup(client.get("/anmal").text, "html.parser")
    assert s.find("form", action="/anmal") and s.find("input", attrs={"name": "webbplats"}), "Formuläret finns utan inloggning"
    aid = _skicka(client, db)
    c = sqlite3.connect(db)
    typ, rubrik, ansvarig, anm = c.execute("SELECT typ, rubrik, tilldelad_id, anmalan_data FROM arende WHERE id = ?", (aid,)).fetchone()
    assert typ == "KRANKNING" and ansvarig is None, "AI-stödet sorterade: ett elevärende om kränkning, utan ansvarig"
    # Ändrat medvetet (genomgång 2026-12-05, G29): nya rubriker har årskursen, inte klassen.
    assert rubrik == "Anmälan om kränkande behandling, åk 7" and "Vera" not in rubrik
    anm = json.loads(anm)
    # Ändrat medvetet (användaren 2026-10-26): originalet är anmälarens ord följt av svaren på frågorna (Har det
    # upphört, dagen för uppföljningen); orden står fortfarande kvar ordagrant först.
    assert anm["original"].startswith(ANMALAN["vad"] + "\n\n"), "anmälarens egna ord står kvar ordagrant"
    assert "Har det upphört: Vet inte" in anm["original"] and anm["uppfoljning"] == UPPF_DAG
    assert anm["epost"] == "ola.idrott@skola.se" and anm["anmalare"] == "Ola Idrott", "namnet tar koden ur adressen"
    assert anm["sort_nyckel"] == "KRANKNING" and anm["plats"] == "Idrottshallen" and anm["sorterad"]["kontroll"]["gjord"]
    h = c.execute("SELECT riktning, beskrivning, upprattad_av, avsandare, kanal FROM handling WHERE arende_id = ?", (aid,)).fetchall()
    # Ändrat medvetet (beslut av användaren 2026-11-23): personalens anmälningar via Personalportalen är upprättade
    # handlingar (2 kap. 10–11 §§ TF) med upprattad_av = anmälaren, ingen avsändare och kanal PERSONALPORTAL.
    assert h == [("UPPRATTAD", "Anmälan om kränkande behandling", "Ola Idrott", None, "PERSONALPORTAL")]
    text = rader(db, "SELECT f.extraherad_text FROM fil f JOIN handling h ON h.id = f.handling_id WHERE h.arende_id = ?", (aid,))
    assert "omklädningsrummet vid idrottshallen" in " ".join((text or "").split()), "handlingen är anmälarens ord"
    deltagare = c.execute("SELECT namn, roll, enhet FROM arende_deltagare WHERE arende_id = ? ORDER BY id", (aid,)).fetchall()
    assert ("Vera Vaskadotter", "ELEV", "7A") in deltagare and ("Ola Idrott", "PERSONAL", "Lärare i idrott och hälsa") in deltagare
    eva = id_for_roll(db, "EHT")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND skal = 'eht_ny_anmalan' AND lank = ?",
                 (eva, f"/eht/arenden/{aid}")) == 1
    # Ärendesidan: anmälarens ord ordagrant och AI-stödets sortering, märkt som AI.
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s.select_one("#anmal-original").get_text().startswith(ANMALAN["vad"])  # och svaren på frågorna (2026-10-26)
    sortering = dict(zip([x.get_text() for x in s.select("#anmal-sortering dt")], [x.get_text() for x in s.select("#anmal-sortering dd")]))
    assert sortering["Sort"].startswith("En elev har blivit kränkt") and sortering["Var hände det?"] == "Idrottshallen"
    assert s.select_one("#anmalan .vem-fyller.ai") and s.select_one("#anmal-oro") is None
    # Ändrat medvetet (användaren 2026-11-02): listorna är egna hopfällbara delar; de otagna står i #utan-del, och "Jag tar ärendet" stannar på /eht (?stanna=1).
    vantar = BeautifulSoup(client.get("/eht").text, "html.parser").find(id="utan-del")
    assert vantar.find("a", href=f"/eht/arenden/{aid}") and vantar.find("form", attrs={"hx-post": f"/api/eht/arenden/{aid}/ta?stanna=1"})
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,))
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}/uppgifter/{uid}").text, "html.parser")
    # Ändrat medvetet (användaren 2026-11-02: "Ingenting är heller automatiskt ifyllt av AI"): AI-stödet fyller också i
    # det första formuläret när någon tar ärendet, med anmälan som underlag.
    assert "AI-stödet har fyllt i ett förslag" in s.get_text()
    assert s.find("textarea", attrs={"name": "vad"}).get_text() == FORMULAR["vad"]
    assert s.find("select", attrs={"name": "plats"}).find("option", selected=True).get_text() == "Idrottshallen"
    vera = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ? AND roll = 'ELEV'", (aid,))
    # Ändrat medvetet (användaren 2026-11-02): de inblandade står som en lista med sin del, inte som kryssrutor.
    inbl = s.find(id="inblandade-inblandade")
    assert inbl.find("input", attrs={"type": "hidden", "name": "inblandade", "value": str(vera)})
    assert "Vera Vaskadotter" in inbl.get_text() and "Utsatt" in inbl.select_one(".del-bricka").get_text()
    alla = " ".join(str(v) for r in sqlite3.connect(db).execute("SELECT * FROM audit_logg") for v in r)
    assert "Vera" not in alla and "Ola" not in alla, "Loggen har inga namn"


def test_ai_stodet_sorterar_till_ratt_mall(env, monkeypatch):
    """Sorten avgör ärendets typ, och fälten fylls i enligt det första formuläret för den typen."""
    client, db = env
    anrop = []
    # Förut skadegörelse; den är inte elevhälsans längre (användaren 2026-10-24 kväll), så kränkningen visar det.
    falsk_ai(monkeypatch, sort="HOT_VALD", formular={"plats": "Korridoren", "vad": "Max knuffade Vera in i ett skåp."},
             anrop=anrop)
    aid = _skicka(client, db, {**ANMALAN, "vad": "Max knuffade Vera in i ett skåp i korridoren i dag."})
    assert rader(db, "SELECT typ FROM arende WHERE id = ?", (aid,)) == "KRANKNING"
    from diarium import eht_mallar as M
    formular = [a for a in anrop if a[0] == "formular"][0]
    assert set(formular[1]["properties"]) == {f["namn"] for f in M.ai_falt("INFORMERA_REKTOR") if f["typ"] not in ("deltagare", "rader")}
    assert "Max knuffade Vera" in formular[2], "underlaget är anmälarens ord"
    anm = json.loads(rader(db, "SELECT anmalan_data FROM arende WHERE id = ?", (aid,)))
    assert anm["plats"] == "Korridoren"
    # Något annat: AI-stödets egna ord blir sorten. Oro för självskada: rutan om orosanmälan.
    falsk_ai(monkeypatch, sort="OVRIGT", sort_text="Spelar om pengar")
    aid = _skicka(client, db, {**ANMALAN, "vad": "Några elever spelar om pengar på rasterna varje dag."})
    anm = json.loads(rader(db, "SELECT anmalan_data FROM arende WHERE id = ?", (aid,)))
    assert anm["sort"] == "Spelar om pengar" and rader(db, "SELECT typ FROM arende WHERE id = ?", (aid,)) == "ELEVHALSA"
    falsk_ai(monkeypatch, sort="SJALVSKADA")
    aid = _skicka(client, db, {**ANMALAN, "vad": "En elev har skrivit att hon vill skada sig själv."})
    logga_in(client, "EHT")
    assert BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").select_one("#anmal-oro")


def test_utan_ai_star_anmalan_kvar_och_kan_sorteras_senare(env, monkeypatch):
    """AI-stödet svarar inte (testerna når aldrig modellen): anmälan står som en anmälan till elevhälsan, och
    elevhälsan kan be AI-stödet sortera den senare. Har någon redan tagit ärendet kommer typens uppgifter då."""
    client, db = env
    aid = _skicka(client, db)
    # Ändrat medvetet (genomgång 2026-12-05, G29): nya rubriker har årskursen, inte klassen.
    assert sqlite3.connect(db).execute("SELECT typ, rubrik FROM arende WHERE id = ?", (aid,)).fetchone() == \
        ("ELEVHALSA", "Anmälan till elevhälsan, åk 7")
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s.select_one("#anmal-osorterad") and s.select_one(f'form[hx-post="/api/eht/arenden/{aid}/sortera"]')
    assert s.select_one("#anmal-original").get_text().startswith(ANMALAN["vad"])  # och svaren på frågorna (2026-10-26)
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 0
    assert client.post(f"/api/eht/arenden/{aid}/sortera", headers=cid(client)).status_code == 503
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        assert client.post(f"/api/eht/arenden/{aid}/sortera", headers=cid(client)).status_code in (303, 403), roll
    logga_in(client, "EHT")
    falsk_ai(monkeypatch, andringar=["Det var två elever, inte en."])
    assert client.post(f"/api/eht/arenden/{aid}/sortera", headers=cid(client)).status_code == 204
    assert rader(db, "SELECT typ FROM arende WHERE id = ?", (aid,)) == "KRANKNING"
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 4, \
        "typens uppgifter kom, utom Anmäl till huvudmannen: eleven upplever sig kränkt, och lagen kräver anmälan bara " \
        "vid allvarlig eller upprepad kränkning eller av personal (ändrat medvetet, användaren 2026-10-25)"
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    # Vad kontrollen rättade visas inte (ändrat medvetet, användaren 2026-10-24 kväll: "Det behöver aldrig informeras om").
    assert not s.select_one("#anmalan .eht-kontroll") and "rättade" not in s.select_one("#anmalan").get_text()
    # Nu finns uppgifter: en ny sortering ändrar inte typen, den står bara som AI-stödets förslag.
    # Ändrat medvetet (användaren 2026-11-03): olycka är ingen sort i anmälan längre, så en annan sort här.
    falsk_ai(monkeypatch, sort="FRANVARO")
    assert client.post(f"/api/eht/arenden/{aid}/sortera", headers=cid(client)).status_code == 204
    assert rader(db, "SELECT typ FROM arende WHERE id = ?", (aid,)) == "KRANKNING"


def test_anmalan_provas(env):
    client, db = env
    fore = rader(db, "SELECT COUNT(*) FROM arende")
    igar = (__import__("datetime").date.today() - __import__("datetime").timedelta(days=1)).isoformat()
    # Ändrat medvetet (2026-11-19, P5 i docs/plan/2026-11-19_porten.md): adressen kommer från porten, och fältet räknas
    # inte. Felen för adressen prövas i porten (test_porten.py); här att en annan adress i fältet inte används.
    for andring, falt in (({"vad": "kort"}, "vad"), ({"lost": ""}, "lost"), ({"lost": "Kanske"}, "lost"), ({"uppfoljning": ""}, "uppfoljning"),
                          ({"uppfoljning": igar}, "uppfoljning"), ({"uppfoljning": "2099-01-01"}, "uppfoljning")):
        r = client.post("/anmal", data={**ANMALAN, **andring})
        assert r.status_code == 400, andring
        assert BeautifulSoup(r.text, "html.parser").find(id=f"fel-{falt}"), andring
    r = client.post("/anmal", data={**ANMALAN, "webbplats": "http://spam"})
    assert r.status_code == 400, "En robot som fyller i det dolda fältet stoppas"
    assert rader(db, "SELECT COUNT(*) FROM arende") == fore, "Inget skapades"
    # Ändrat medvetet (användaren 2026-10-26): elever anmäler inte längre här, bara personalen med sin e-post. Har det
    # upphört behövs ingen dag för uppföljningen.
    r = client.post("/anmal", data={"vad": ANMALAN["vad"], "epost": "nagon.annan@skola.se", "allvar": "VET_INTE",
                                    "lost": "Ja, det har upphört"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/anmal/bekrafta/")
    assert rader(db, "SELECT epost FROM anmal_utkast") == "ola.idrott@skola.se"


def test_manga_anmalningar_stoppas_och_formularet_kan_stangas_av(env):
    client, db = env
    for _ in range(5):
        assert client.post("/anmal", data=ANMALAN).status_code == 200
    assert client.post("/anmal", data=ANMALAN).status_code == 400, "Högst fem i timmen från samma adress"
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('eht_anmalan', 'av')")
    assert client.get("/anmal").status_code == 404


def test_anmalan_syns_i_det_oppna_diariet_forst_nar_en_manniska_har_provat_sekretessen(env):
    """Användaren 2026-10-22: elevärendens handlingar syns i det öppna diariet om de är rätt klassade och maskerade,
    men inte före. AI-stödets prövning räcker inte."""
    import json as _json
    from diarium import bladdra
    from diarium.db import connect, logg
    client, db = env
    r = skicka_anmalan(client, ANMALAN)
    hid = rader(db, "SELECT h.id FROM handling h JOIN arende a ON a.id = h.arende_id WHERE a.arende_nr = ?",
                (BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text(),))
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'pa')")
        c.execute("UPDATE handling SET granskad_av = 1, allman_status = 'ALLMAN', sekretess_ai_at = '2026-10-21' WHERE id = ?", (hid,))
    assert bladdra.publik_handling(connect(db), hid) is None, "Granskad och prövad av AI-stödet: syns inte än"
    assert client.get(f"/oppet/handlingar/{hid}").status_code == 404
    # En människa markerar sekretess: handlingen syns bara som maskerad version, och någon sådan finns inte.
    k = connect(db)
    with k:
        k.execute("UPDATE handling SET sekretess_lagrum = '[\"OSL 23:2\"]' WHERE id = ?", (hid,))
        logg(k, "ANVANDARE", "UPDATE", "handling", hid, efter=_json.dumps({"sekretess_lagrum": ["OSL 23:2"]}), aktor_id="1")
    assert bladdra.publik_handling(connect(db), hid) is None, "Markerad men inte maskerad: syns inte"
    # Människan prövar igen och tar bort markeringen: nu är handlingen klassad av en människa och syns.
    with k:
        k.execute("UPDATE handling SET sekretess_lagrum = '[]' WHERE id = ?", (hid,))
        logg(k, "ANVANDARE", "UPDATE", "handling", hid, efter=_json.dumps({"sekretess_lagrum": []}), aktor_id="1")
    assert bladdra.publik_handling(connect(db), hid) is not None, "Prövad av en människa utan sekretess: syns"

def test_mejl_om_krankning_blir_ett_elevarende(env, monkeypatch):
    """AI-stödet märker ett inkommet mejl med larmet kränkning: ett elevärende skapas och mejlet blir dess handling."""
    from diarium import mcp_server
    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    from diarium.api import get_store
    from diarium.db import connect
    from diarium.intake import ingest
    hid = ingest(connect(db), get_store(), "Hej! Vera Vaskadotter i 7A blev knuffad av två elever på rasten. /Maja Mentorsson"
                 .encode(), "mejl.txt", "text/plain")
    svar = mcp_server.tool_handling_klassa(
        id=hid, avsikt="inkommen_handling", allman_status="ALLMAN", process_kod="3.3", riktning="INKOMMEN",
        datum="2026-10-21T08:14:00+02:00", avsandare="Mentor", mottagare="Skolan",
        beskrivning="Mejl om kränkande behandling av elev", larm="krankning")
    aid = svar["elevarende_id"]
    assert aid, svar
    a = sqlite3.connect(db).execute("SELECT typ, rubrik, tilldelad_id FROM arende WHERE id = ?", (aid,)).fetchone()
    # Ändrat medvetet (genomgång 2026-12-05, G29): nya rubriker har årskursen, inte klassen.
    assert a == ("KRANKNING", "Anmälan om kränkande behandling, åk 7", None)
    assert rader(db, "SELECT arende_id FROM handling WHERE id = ?", (hid,)) == aid, "Mejlet är ärendets handling"
    roller = dict(sqlite3.connect(db).execute("SELECT namn, roll FROM arende_deltagare WHERE arende_id = ?", (aid,)).fetchall())
    assert roller == {"Vera Vaskadotter": "ELEV", "Maja Mentorsson": "PERSONAL"}
    assert rader(db, "SELECT aktor_typ FROM audit_logg WHERE tabell = 'arende_deltagare' ORDER BY id DESC LIMIT 1") == "AI"
    # En gång till: handlingen hör redan till ärendet, inget nytt skapas.
    assert mcp_server.tool_handling_klassa(
        id=hid, avsikt="inkommen_handling", allman_status="ALLMAN", process_kod="3.3", riktning="INKOMMEN",
        datum="2026-10-21T08:14:00+02:00", avsandare="Mentor", mottagare="Skolan",
        beskrivning="Mejl om kränkande behandling av elev", larm="krankning")["elevarende_id"] is None
    logga_in(client, "EHT")
    # Ändrat medvetet (användaren 2026-11-02): listorna är egna hopfällbara delar; de otagna står i #utan-del, och "Jag tar ärendet" stannar på /eht (?stanna=1).
    assert BeautifulSoup(client.get("/eht").text, "html.parser").find(id="utan-del").find("a", href=f"/eht/arenden/{aid}")


def test_inloggad_personal_kan_ocksa_anmala(env):
    """Formuläret är ett vanligt formulär utan CSRF-kod: en inloggad användare får inte stoppas av CSRF-skyddet."""
    client, db = env
    logga_in(client, "ADMIN")
    r = skicka_anmalan(client, ANMALAN)
    assert r.status_code == 200, r.text[:200]


def test_namn_kopplas_med_ett_fornamn_och_ett_efternamn(env):
    """Användaren 2026-10-22: personer kan ha flera förnamn och upp till tre efternamn. Ett förnamn och ett efternamn
    räcker; adresser som fornamn.efternamn@ räknas också. Ett förnamn ensamt räcker inte."""
    from diarium.db import connect
    from diarium.eht import hitta_personer
    client, db = env
    c = connect(db)

    def namn(text):
        p, o = hitta_personer(c, text)
        return sorted(x["namn"] for x in p), [x["text"] for x in o]
    assert namn("Ella Lind blev knuffad") == (["Ella Maria Ulvsdotter Lind Berg"], [])
    assert namn("Det gäller Ulvsdotter, Maria i 8A") == (["Ella Maria Ulvsdotter Lind Berg"], [])
    assert namn("mejl från ella.maria.ulvsdotter.lind.berg@demo.skola.se") == (["Ella Maria Ulvsdotter Lind Berg"], [])
    assert namn("Vera var ledsen") == ([], []), "Bara ett förnamn"
    assert namn("Gustav tog Vera Vaskadotters mobil") == (["Vera Vaskadotter"], []), "genitiv (2026-10-24)"
    assert namn("Vera Vaskadotter och hennes mamma Karin Vaskadotter") == (["Karin Vaskadotter", "Vera Vaskadotter"], [])
    # Två elever heter Adam Ahlberg: ingen kopplas, namnet är oklart.
    personer, oklara = hitta_personer(c, "Adam Ahlberg slog till Vera Vaskadotter")
    assert [p["namn"] for p in personer] == ["Vera Vaskadotter"]
    assert oklara[0]["text"] == "Adam Ahlberg" and len(oklara[0]["kandidater"]) == 2


def test_oklara_namn_visas_och_en_manniska_valjer(env):
    client, db = env
    r = skicka_anmalan(client, {**ANMALAN, "vad": "Adam Ahlberg slog Vera Vaskadotter på rasten."})
    aid = rader(db, "SELECT id FROM arende WHERE arende_nr = ?", (BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text(),))
    namn = [x[0] for x in sqlite3.connect(db).execute("SELECT namn FROM arende_deltagare WHERE arende_id = ?", (aid,))]
    assert "Adam Ahlberg" not in namn and "Vera Vaskadotter" in namn
    logga_in(client, "EHT")
    oklart = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="oklara-namn")
    assert "”Adam Ahlberg”" in oklart.get_text() and "7A" in oklart.get_text() and "8A" in oklart.get_text()
    knappar = oklart.find_all("input", attrs={"name": "person_id"})
    assert len(knappar) == 2
    assert client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": knappar[1]["value"]},
                       headers=cid(client)).status_code == 200
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s.find(id="oklara-namn") is None, "Rätt person är vald: rutan försvinner"
    # Användaren 2026-10-24: ett ärende per elev. Ärendet har redan Vera, så Adam får ett eget ärende i samma händelse
    # (förut lades han i samma ärende).
    adam = sqlite3.connect(db).execute("SELECT a.id, a.handelse_id FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id "
                                       "WHERE d.namn = 'Adam Ahlberg' AND d.person_id = ?", (int(knappar[1]["value"]),)).fetchall()
    assert len(adam) == 1 and adam[0][0] != aid and adam[0][1] == aid, adam


def test_vardnadshavarna_foreslas_for_eleverna_i_arendet(env):
    client, db = env
    logga_in(client, "EHT")
    vera = rader(db, "SELECT id FROM person WHERE namn = 'Vera Vaskadotter'")
    aid = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, 7A", "person_id": str(vera)},
                      headers=cid(client)).json()["id"]
    forslag = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="vh-forslag")
    assert "Karin Vaskadotter" in forslag.get_text() and "Per Vaskadotter" in forslag.get_text()
    karin = rader(db, "SELECT id FROM person WHERE namn = 'Karin Vaskadotter'")
    assert client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": str(karin)}, headers=cid(client)).status_code == 200
    assert rader(db, "SELECT roll FROM arende_deltagare WHERE arende_id = ? AND person_id = ?", (aid, karin)) == "VARDNADSHAVARE"
    forslag = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="vh-forslag")
    assert "Karin" not in forslag.get_text() and "Per Vaskadotter" in forslag.get_text()


KLOTTER = {"epost": "ola.idrott@skola.se", "lost": "Ja, det har upphört", "allvar": "ANNAT",
           "vad": "Någon har klottrat på väggen på våning 3. Jag tror det var Adam A i klass 7A. Bella i 7A såg det också, "
                  "och Adam i 8A stod bredvid."}


def _elever_i_handelsen(db, aid):
    c = sqlite3.connect(db)
    try:
        return {r[0] for r in c.execute(
            "SELECT p.namn || ' ' || p.klass FROM arende_deltagare d JOIN person p ON p.id = d.person_id JOIN arende a "
            "ON a.id = d.arende_id WHERE d.roll = 'ELEV' AND (a.id = ? OR a.handelse_id = (SELECT COALESCE(handelse_id, id) "
            "FROM arende WHERE id = ?))", (aid, aid))}
    finally:
        c.close()


def test_ai_kopplar_personerna_i_anmalan_till_registret(env, monkeypatch):
    """Användaren 2026-10-24: "AI ska försöka lägga in så mycket information den kan i ärendet automatiskt, till exempel
    matcha de inblandade personerna mot rätt elev/personal i systemet." Skärmbilden: "Anton B i klass 8B" och "Lisa i
    klass 8B" blev inte deltagare. AI-stödet läser ut namnen; koden matchar mot registret."""
    client, db = env
    falsk_ai(monkeypatch, sort="OVRIGT", formular={}, personer=[
        {"namn": "Adam A", "roll": "ELEV", "klass": "klass 7A"},  # förnamn och efternamnets första bokstav, och klassen
        {"namn": "Bella", "roll": "ELEV", "klass": "7A"},  # bara förnamnet och klassen
        {"namn": "Adam", "roll": "ELEV", "klass": "8A"},  # samma förnamn i en annan klass
        {"namn": "Disa", "roll": "ELEV", "klass": "7A"},  # finns i registret men står inte i anmälan: AI-stödet hittade på
        {"namn": "Kalle Okänd", "roll": "ELEV", "klass": ""}])  # finns inte i registret
    aid = _skicka(client, db, KLOTTER)
    assert _elever_i_handelsen(db, aid) == {"Adam Ahlberg 7A", "Bella Berg 7A", "Adam Ahlberg 8A"}
    assert rader(db, "SELECT count(*) FROM arende WHERE COALESCE(handelse_id, id) = (SELECT COALESCE(handelse_id, id) "
                     "FROM arende WHERE id = ?)", (aid,)) == 3, "ett ärende per elev"
    # Ändrat medvetet (genomgång 2026-12-05, G29): nya rubriker har årskursen, inte klassen.
    assert rader(db, "SELECT rubrik FROM arende WHERE id = ?", (aid,)).endswith(", åk 7")
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    sek = s.find(id="anmalan").find(id="anmal-personer")
    assert sek and "stod som ”Adam A”" in sek.get_text() and "Adam Ahlberg (7A)" in sek.get_text()
    assert "Disa" not in sek.get_text()


def test_ett_namn_som_passar_flera_blir_ett_oklart_namn(env, monkeypatch):
    """Adam utan klass passar två elever: ingen kopplas, en människa väljer (Oklara namn)."""
    client, db = env
    falsk_ai(monkeypatch, sort="OVRIGT", formular={}, personer=[{"namn": "Adam", "roll": "ELEV", "klass": ""}])
    aid = _skicka(client, db, dict(KLOTTER, vad="Någon har klottrat på väggen på våning 3. Jag tror det var Adam."))
    assert _elever_i_handelsen(db, aid) == set()
    oklara = json.loads(rader(db, "SELECT oklara_namn FROM arende WHERE id = ?", (aid,)))
    assert [o["text"] for o in oklara] == ["Adam"] and len(oklara[0]["kandidater"]) == 2


def test_ai_kopplar_ingen_nar_arbetet_har_borjat(env, monkeypatch):
    """Sortera igen när någon har tagit ärendet: då bestämmer människorna vilka som är med."""
    client, db = env
    # En typ med fasta uppgifter (förut skadegörelse, som inte är elevhälsans längre, 2026-10-24 kväll).
    falsk_ai(monkeypatch, sort="FRANVARO", formular={})
    aid = _skicka(client, db, KLOTTER)
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    falsk_ai(monkeypatch, sort="FRANVARO", formular={}, personer=[{"namn": "Bella", "roll": "ELEV", "klass": "7A"}])
    assert client.post(f"/api/eht/arenden/{aid}/sortera", headers=cid(client)).status_code == 204
    assert _elever_i_handelsen(db, aid) == set()


def test_personalanmalan_upprattad_personalportal_och_olycka_sekretess(env, monkeypatch):
    """Personalens anmälan blir UPPRATTAD med kanal PERSONALPORTAL; olycka får typ OLYCKA utan tvångs-23:2 men bevarar manuell sekretess."""
    from diarium import eht, eht_ai, service
    client, db = env
    falsk_ai(monkeypatch)

    # 1. Kränkningsanmälan via personalportalen: UPPRATTAD + PERSONALPORTAL + ingen e-post/namn i audit_logg + AI skriver inte över.
    aid1 = _skicka(client, db)
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    h = c.execute("SELECT * FROM handling WHERE arende_id = ?", (aid1,)).fetchone()
    assert h["riktning"] == "UPPRATTAD" and h["upprattad_at"] and h["inkom_at"] is None and h["upprattad_av"] == "Ola Idrott"
    assert h["avsandare"] is None and h["kanal"] == "PERSONALPORTAL"
    assert all("Ola Idrott" not in (r["efter"] or "") for r in c.execute("SELECT efter FROM audit_logg WHERE tabell = 'handling' AND rad_id = ?", (str(h["id"]),)))
    kod = c.execute("SELECT kod FROM process LIMIT 1").fetchone()[0]
    service.klassa(c, h["id"], "inkommen_handling", "ALLMAN", kod, "INKOMMEN", "2026-11-23", "Diarium", "Skolan", "Anmälan om kränkande behandling", aktor=("AI", "AI"))
    h2 = c.execute("SELECT riktning, avsandare, upprattad_av, inkom_at, upprattad_at FROM handling WHERE id = ?", (h["id"],)).fetchone()
    assert h2["riktning"] == "UPPRATTAD" and h2["avsandare"] is None and h2["upprattad_av"] == "Ola Idrott" and h2["inkom_at"] is None and h2["upprattad_at"]
    logga_in(client, "ADMIN")
    sida = client.get(f"/handlingar/{h['id']}")
    assert sida.status_code == 200 and "Personalportal (webben)" in sida.text and "Öppet diarium (webben)" not in sida.text
    assert BeautifulSoup(sida.text, "html.parser").select_one("#f-kanal option[selected]")["value"] == "PERSONALPORTAL"
    assert client.post(f"/api/handlingar/{h['id']}", data={
        "beskrivning": h["beskrivning"], "datum": h["upprattad_at"][:10], "riktning": "UPPRATTAD", "upprattad_av": "Ola Idrott",
        "allman_status": "ALLMAN", "process_kod": kod, "sekretess_lagrum": "OSL 23:2 st.2", "kanal": "PERSONALPORTAL"},
        headers=cid(client), follow_redirects=False).status_code == 200

    # 2. Olyckshändelse sorteras till OLYCKA utan tvångsmässig OSL 23:2 st.2 och följer innehållet.
    client.cookies.clear()
    porten(client, ANMALAN["epost"])
    async def falsk_olycka_llm(prompt, system, schema):
        if "sort" in schema["properties"]:
            return {"sort": "OLYCKA", "sort_text": "", "sammanfattning": "En elev i 7A ramlade på skolgården och fick skrubbsår.",
                    "personer": [{"namn": "Vera Vaskadotter", "roll": "ELEV", "klass": "7A", "del": "UTSATT"}], "saknas": []}
        return {"andringar": []}
    monkeypatch.setattr(eht_ai, "_test_llm", None, raising=False)
    monkeypatch.setattr("diarium.agent.ask_llm", lambda p, s, sc, tank=False: falsk_olycka_llm(p, s, sc))
    aid2 = _skicka(client, db, data={**ANMALAN, "allvar": "ANNAT", "vad": "Vera Vaskadotter i 7A snubblade på skolgården och fick skrubbsår."})
    a2 = c.execute("SELECT typ, rubrik FROM arende WHERE id = ?", (aid2,)).fetchone()
    h_o = c.execute("SELECT id, beskrivning, riktning, kanal, upprattad_av, sekretess_lagrum FROM handling WHERE arende_id = ?", (aid2,)).fetchone()
    assert a2["typ"] == "OLYCKA" and a2["rubrik"].startswith("Anmälan om olycka eller tillbud")
    assert (h_o["beskrivning"], h_o["riktning"], h_o["kanal"], h_o["upprattad_av"]) == ("Anmälan om olycka eller tillbud", "UPPRATTAD", "PERSONALPORTAL", "Ola Idrott")
    assert json.loads(h_o["sekretess_lagrum"] or "[]") == []
    pdf_txt = c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (h_o["id"],)).fetchone()["extraherad_text"]
    assert "Anmälan till elevhälsan" not in pdf_txt and "Personalportalen" in pdf_txt
    assert c.execute("SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan' AND lank = ? AND lest = 0", (f"/eht/arenden/{aid2}",)).fetchone()[0] == 0
    service.klassa(c, h_o["id"], "inkommen_handling", "ALLMAN", kod, "UPPRATTAD", "2026-11-23", "", "", "Anmälan om olycka eller tillbud", sekretess_lagrum=[], aktor=("AI", "AI"))
    assert json.loads(c.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (h_o["id"],)).fetchone()[0] or "[]") == []
    service.klassa(c, h_o["id"], "inkommen_handling", "ALLMAN", kod, "UPPRATTAD", "2026-11-23", "", "", "Anmälan om olycka på fritidshem", sekretess_lagrum=["OSL 23:3"], aktor=("AI", "AI"))
    assert json.loads(c.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (h_o["id"],)).fetchone()[0] or "[]") == ["OSL 23:3"]

    # 3. Människans manuella sekretessmarkering (OSL 21:1) rörs aldrig vid AI-sortering till OLYCKA (T3).
    monkeypatch.setattr("diarium.eht_ai.sortera_anmalan", lambda *a, **k: None)
    aid3 = _skicka(client, db, data={**ANMALAN, "allvar": "ANNAT", "vad": "Elev svimmade på skolgården, har epilepsi."})
    hid3 = c.execute("SELECT id FROM handling WHERE arende_id = ?", (aid3,)).fetchone()["id"]
    uid_adm = str(c.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1").fetchone()["id"])
    kid = service.sekretess_kontroll_skapa(c, hid3, uid_adm, ["OSL 21:1"], [], "Känslig diagnos i olycksanmälan.", {"instammer": True, "kommentar": "OK"})["id"]
    service.handling_andra(c, hid3, {"sekretess_lagrum": ["OSL 21:1"]}, aktor=("ANVANDARE", uid_adm), sekretess_kontroll_id=kid)
    eht.anmal_sortering_spara(c, aid3, "OLYCKA", {"sammanfattning": "Elev svimmade."}, {"gjord": True, "andringar": []})
    assert json.loads(c.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (hid3,)).fetchone()[0]) == ["OSL 21:1"]
    c.close()


def test_ha8_hemkommunsteg_for_franvaro_och_inte_forskola(env):
    """HA8 (7 kap. 22 § skollagen): skolpliktig frånvaro får steget UNDERRATTA_HEMKOMMUN för rektorn (ej EHT/HUVUDMAN/REVISOR), styrelsen ser status utan namn; förskola får inget steg."""
    from test_elevarende_p0 import id_for_roll
    client, db = env
    with sqlite3.connect(db) as c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('huvudman_kommun', 'Exempelkommun')")
    def uppg(aid_, mall_):
        c = sqlite3.connect(db)
        try:
            r = c.execute("SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = ?", (aid_, mall_)).fetchone()
            return r[0] if r else None
        finally:
            c.close()

    logga_in(client, "EHT")
    aid = client.post("/api/arenden", data={"typ": "FRANVARO", "rubrik": "Frånvaro – åk 7"}, headers=cid(client)).json()["id"]
    assert client.post(f"/api/arenden/{aid}/deltagare", data={"roll": "ELEV", "namn": "Oskar Frånvarosson", "enhet": "7A"}, headers=cid(client)).status_code == 200
    uid = uppg(aid, "UNDERRATTA_HEMKOMMUN")
    assert uid and rader(db, "SELECT ansvarig FROM arende_uppgift WHERE id = ?", (uid,)) == id_for_roll(db, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", data={"hemkommun": "Exempelkommun", "datum": "2026-11-30", "satt": "E-tjänst"}, headers=cid(client)).status_code == 403

    # Förskolebarn i frånvaroärende får INTE steget UNDERRATTA_HEMKOMMUN.
    assert client.post("/api/eht/personer", data={"typ": "ELEV", "namn": "Lille Förskolebarn", "klass": "Avdelning Solen", "enhet": "Förskolan"}, headers=cid(client)).status_code in (200, 204)
    pid_f = rader(db, "SELECT id FROM person WHERE namn = 'Lille Förskolebarn' ORDER BY id DESC LIMIT 1")
    aid_f = client.post("/api/arenden", data={"typ": "FRANVARO", "rubrik": "Frånvaro – förskolan", "person_id": str(pid_f)}, headers=cid(client)).json()["id"]
    assert uppg(aid_f, "UNDERRATTA_HEMKOMMUN") is None

    # Rektorn anmäler till huvudman -> styrelsen ser 'inte underrättad'; HUVUDMAN/REVISOR får 403/404; rektorn sparar -> styrelsen ser 'underrättad' utan namn/kommun.
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{aid}/uppgifter/{uppg(aid, 'ANMAL_HUVUDMAN_FRANVARO')}",
                       data={"omfattning": "Över 20 procent", "sammanfattning": "Utredning om längre frånvaro har inletts."}, headers=cid(client)).status_code == 200
    rid = rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ? AND sort = 'FRANVARO'", (aid,))
    logga_in(client, "HUVUDMAN")
    s_fore = BeautifulSoup(client.get(f"/huvudman/{rid}").text, "html.parser")
    assert "inte underrättad" in s_fore.find(id="hemkommun-status").get_text(" ", strip=True).lower() and "Underrätta hemkommunen" in s_fore.find(id="huvudman-steg").get_text(" ", strip=True)
    for roll in ("HUVUDMAN", "REVISOR"):
        logga_in(client, roll)
        assert client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", data={"hemkommun": "Exempelkommun", "datum": "2026-11-30", "satt": "E-tjänst"}, headers=cid(client)).status_code in (403, 404)

    logga_in(client, "BESLUTSFATTARE")
    assert "hemkommun" in BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora").get_text(" ", strip=True).lower()
    assert BeautifulSoup(client.get(f"/eht/arenden/{aid}/uppgifter/{uid}").text, "html.parser").find("input", attrs={"name": "hemkommun"}).get("value") == "Exempelkommun"
    r_fel = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", data={"hemkommun": "", "datum": "2026-11-30", "satt": "E-tjänst"}, headers=cid(client))
    assert r_fel.status_code == 400 and r_fel.headers.get("X-Fel-Falt") == "hemkommun"
    assert client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", data={
        "hemkommun": "Upplands-Bro kommun", "datum": "2026-11-30", "satt": "Rekommenderat brev",
        "referens": "Dnr UBN-2026-99", "anteckning": "Underrättelse om inledd frånvaroutredning skickad enligt 7 kap. 22 §."}, headers=cid(client)).status_code == 200
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is not None
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    h_u = c.execute("SELECT beskrivning, sekretess_lagrum FROM handling WHERE arende_id = ? AND beskrivning LIKE '%hemkommun%'", (aid,)).fetchone()
    c.close()
    assert h_u and "OSL 23:2 st.2" in json.loads(h_u["sekretess_lagrum"] or "[]")
    logga_in(client, "HUVUDMAN")
    h_txt = client.get(f"/huvudman/{rid}").text
    st_efter = BeautifulSoup(h_txt, "html.parser").find(id="hemkommun-status").get_text(" ", strip=True).lower()
    assert "underrättad" in st_efter and "inte underrättad" not in st_efter
    assert all(w not in h_txt for w in ("Oskar", "Frånvarosson", "Upplands-Bro", "UBN-2026-99"))


def test_registratorn_stanger_anmalan_om_elever_pa_sidan_installningar(env):
    """eht_anmalan fanns bara i databasen (användaren 2026-12-10: lägg till den på sidan). Registratorn och
    systemadministratören öppnar och stänger vägen "Något har hänt en elev" under Inställningar. Revisorn får inte."""
    from fastapi.testclient import TestClient
    from diarium.api import app
    client, db = env
    oppen = TestClient(app)
    assert oppen.get("/anmal", follow_redirects=False).status_code in (302, 303, 307)
    logga_in(client, "REVISOR")
    assert client.post("/api/installningar/skolregister", data={"eht_anmalan": "av"}, headers=cid(client)).status_code == 403
    logga_in(client, "ADMIN")
    falt = BeautifulSoup(client.get("/installningar").text, "html.parser").find("select", {"name": "eht_anmalan"})
    assert falt and falt.find("option", {"value": "pa"}).has_attr("selected")
    r = client.post("/api/installningar/skolregister", data={"eht_anmalan": "kanske"}, headers=cid(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "eht_anmalan"
    assert client.post("/api/installningar/skolregister", data={"eht_anmalan": "av"}, headers=cid(client)).status_code in (200, 204)
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'eht_anmalan'") == "av"
    assert oppen.get("/anmal").status_code == 404, "vägen är stängd för alla"
    logga_in(client, "SYSADMIN")
    falt = BeautifulSoup(client.get("/installningar").text, "html.parser").find("select", {"name": "eht_anmalan"})
    assert falt and falt.find("option", {"value": "av"}).has_attr("selected")
