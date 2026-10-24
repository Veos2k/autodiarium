"""Anmälan utan konto (användaren 2026-10-21): personal utan konto anmäler på webben, ett elevärende skapas och
anmälan sparas som en handling så att elevhälsan kan agera direkt. Allt via HTTP (AGENTS.md T1)."""
import json
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401


@pytest.fixture(autouse=True)
def nollstall():
    from diarium import eht
    eht._ANMAL_SENASTE.clear()


ANMALAN = {"typ": "KRANKNING", "roll": "Personal", "namn": "Ola Idrott", "kontakt": "ola@skola.se", "datum": "2026-10-20",
           "plats": "Idrottshallen", "former": ["Ord (verbalt)"], "elever": "Vera Vaskadotter 7A",
           "vad": "Vera blev kallad fula ord i omklädningsrummet av två elever.", "direkt": "Jag pratade med dem."}


def test_anmalan_utan_konto_blir_ett_elevarende(env):
    client, db = env
    s = BeautifulSoup(client.get("/anmal").text, "html.parser")
    assert s.find("form", action="/anmal") and s.find("input", attrs={"name": "webbplats"}), "Formuläret finns utan inloggning"
    r = client.post("/anmal", data=ANMALAN)
    assert r.status_code == 200, r.text[:300]
    nr = BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text()
    a = sqlite3.connect(db).execute("SELECT id, typ, rubrik, tilldelad_id FROM arende WHERE arende_nr = ?", (nr,)).fetchone()
    aid, typ, rubrik, ansvarig = a
    assert typ == "KRANKNING" and ansvarig is None, "Ett nytt elevärende utan ansvarig: elevhälsan tar det"
    assert rubrik == "Anmälan om kränkande behandling, 7A" and "Vera" not in rubrik
    h = sqlite3.connect(db).execute("SELECT riktning, beskrivning, avsandare, kanal FROM handling WHERE arende_id = ?", (aid,)).fetchall()
    assert h == [("INKOMMANDE", "Anmälan om kränkande behandling", "Webbformuläret för anmälan", "WEBB")]
    deltagare = sqlite3.connect(db).execute("SELECT namn, roll, enhet FROM arende_deltagare WHERE arende_id = ? ORDER BY id",
                                            (aid,)).fetchall()
    assert ("Vera Vaskadotter", "ELEV", "7A") in deltagare and ("Ola Idrott", "PERSONAL", "Lärare i idrott och hälsa") in deltagare
    eva = id_for_roll(db, "EHT")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND skal = 'eht_ny_anmalan' AND lank = ?",
                 (eva, f"/eht/arenden/{aid}")) == 1
    # Elevhälsan ser ärendet bland dem som väntar och informationen till rektorn är förifylld.
    logga_in(client, "EHT")
    vantar = BeautifulSoup(client.get("/eht").text, "html.parser").find(id="vantar")
    assert vantar.find("a", href=f"/eht/arenden/{aid}") and vantar.find("form", attrs={"hx-post": f"/api/eht/arenden/{aid}/ta"}), \
        "Elevhälsan ser anmälan bland ärendena som ingen har tagit"
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,))
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}/uppgifter/{uid}").text, "html.parser")
    assert "Ifyllt från anmälan" in s.get_text()
    assert s.find("textarea", attrs={"name": "vad"}).get_text() == ANMALAN["vad"]
    assert s.find("select", attrs={"name": "plats"}).find("option", selected=True).get_text() == "Idrottshallen"
    vera = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ? AND roll = 'ELEV'", (aid,))
    assert s.find("input", attrs={"name": "inblandade", "value": str(vera)}).has_attr("checked")
    alla = " ".join(str(v) for r in sqlite3.connect(db).execute("SELECT * FROM audit_logg") for v in r)
    assert "Vera" not in alla and "Ola" not in alla, "Loggen har inga namn"


def test_anmalan_provas(env):
    client, db = env
    fore = rader(db, "SELECT COUNT(*) FROM arende")
    for andring, falt in (({"typ": "ARENDE"}, "typ"), ({"roll": "Rektor"}, "roll"), ({"namn": ""}, "namn"),
                          ({"elever": ""}, "elever"), ({"vad": "kort"}, "vad"), ({"datum": "igår"}, "datum"),
                          ({"plats": "Månen"}, "plats")):
        r = client.post("/anmal", data={**ANMALAN, **andring})
        assert r.status_code == 400, andring
        assert BeautifulSoup(r.text, "html.parser").find(id=f"fel-{falt}"), andring
    r = client.post("/anmal", data={**ANMALAN, "webbplats": "http://spam"})
    assert r.status_code == 400, "En robot som fyller i det dolda fältet stoppas"
    assert rader(db, "SELECT COUNT(*) FROM arende") == fore, "Inget skapades"
    # En elev får anmäla utan namn.
    assert client.post("/anmal", data={**ANMALAN, "roll": "Elev", "namn": "", "kontakt": ""}).status_code == 200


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
    r = client.post("/anmal", data=ANMALAN)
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
    assert a == ("KRANKNING", "Anmälan om kränkande behandling, 7A", None)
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
    assert BeautifulSoup(client.get("/eht").text, "html.parser").find(id="vantar").find("a", href=f"/eht/arenden/{aid}")


def test_inloggad_personal_kan_ocksa_anmala(env):
    """Formuläret är ett vanligt formulär utan CSRF-kod: en inloggad användare får inte stoppas av CSRF-skyddet."""
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/anmal", data=ANMALAN)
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
    assert namn("Vera Vaskadotter och hennes mamma Karin Vaskadotter") == (["Karin Vaskadotter", "Vera Vaskadotter"], [])
    # Två elever heter Adam Ahlberg: ingen kopplas, namnet är oklart.
    personer, oklara = hitta_personer(c, "Adam Ahlberg slog till Vera Vaskadotter")
    assert [p["namn"] for p in personer] == ["Vera Vaskadotter"]
    assert oklara[0]["text"] == "Adam Ahlberg" and len(oklara[0]["kandidater"]) == 2


def test_oklara_namn_visas_och_en_manniska_valjer(env):
    client, db = env
    r = client.post("/anmal", data={**ANMALAN, "elever": "Adam Ahlberg och Vera Vaskadotter", "vad": "Adam Ahlberg slog Vera på rasten."})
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


def test_fler_sorter_och_nagot_annat(env):
    """Användaren 2026-10-24: fler sorter i anmälan (bland annat skadegörelse, utpressning, alkohol och droger, sexuella
    övergrepp) och Något annat där anmälaren skriver själv."""
    client, db = env
    s = BeautifulSoup(client.get("/anmal").text, "html.parser")
    typer = {i["value"] for i in s.select("fieldset.anmal-typ input[name=typ]")}
    assert {"KRANKNING", "SKADEGORELSE", "UTPRESSNING", "ALKOHOL_DROGER", "SEXUELLT", "OVRIGT"} <= typer and len(typer) >= 15
    assert len(s.select("fieldset.anmal-typ .anmal-grupp")) == 3 and s.find("input", attrs={"name": "ovrigt"})
    r = client.post("/anmal", data={**ANMALAN, "typ": "OVRIGT", "ovrigt": ""})
    assert r.status_code == 400 and BeautifulSoup(r.text, "html.parser").find(id="fel-ovrigt")
    c = sqlite3.connect(db)
    for typ, extra, arendetyp, rubrik in (
            ("OVRIGT", {"ovrigt": "Spelar om pengar på rasterna"}, "ELEVHALSA", "Anmälan till elevhälsan"),
            ("UTPRESSNING", {}, "KRANKNING", "Anmälan om utpressning eller rån"),
            ("ALKOHOL_DROGER", {}, "ELEVHALSA", "Anmälan om oro för alkohol eller droger"),
            ("SKADEGORELSE", {}, "SKADEGORELSE", "Anmälan om skadegörelse eller stöld")):
        r = client.post("/anmal", data={**ANMALAN, "typ": typ, **extra})
        assert r.status_code == 200, (typ, r.text[:300])
        nr = BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text()
        a = c.execute("SELECT typ, rubrik, anmalan_data FROM arende WHERE arende_nr = ?", (nr,)).fetchone()
        assert a[0] == arendetyp and a[1].startswith(rubrik) and "Vera" not in a[1], (typ, a)
        anm = json.loads(a[2])
        assert anm["sort"] == (extra.get("ovrigt") or eht_typer()[typ])
        assert anm["former"] == (ANMALAN["former"] if arendetyp == "KRANKNING" else []), "Hur? gäller bara kränkningar"


def eht_typer():
    from diarium.eht import ANMAL_TYPER
    return ANMAL_TYPER
