"""Chatten i EHT (användaren 2026-10-22): samma chatt som i diariet, men bara elevärenden. Falsk AI-modell."""
import json
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import env, logga_in, cid, rader  # noqa: F401,E402
from test_chatt import FalskModell, anrop, svar  # noqa: E402
from test_eht import byt  # noqa: E402

from diarium import chatt  # noqa: E402


def chatta(client, fraga, sida="/eht"):
    return client.post("/api/chat", data={"fraga": fraga, "sida": sida}, headers=cid(client))


def nytt_arende(client, rubrik="Kränkande behandling, 7A"):
    return client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": rubrik}, headers=cid(client)).json()["id"]


def test_eht_far_bara_elevarendenas_verktyg(env, monkeypatch):
    client, db = env
    logga_in(client, "EHT")
    modell = FalskModell(anrop("sok", fraga="protokoll"), anrop("las_sida", lank="/handlingar/1"),
                         anrop("visa_sida", lank="/handlingar/1"), svar("Det kan jag inte."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = chatta(client, "Visa alla protokoll i diariet")
    assert r.status_code == 200, r.text[:300]
    namn = {t["function"]["name"] for t in modell.sett[0]["tools"]}
    # las_installningar/andra_installning: personliga Mitt konto-val (beslut av användaren 2026-12-03,
    # docs/plan/2026-12-03_chatt_installningar_och_sidkarta.md); skol- och systeminställningar nekas för EHT.
    assert namn == {"wiki_sok", "elevarenden_sok", "las_elevarende", "personer_sok", "las_person", "matcha_namn",
                    "vantar_pa_mig", "visa_sida", "ta_arende", "lagg_till_deltagare", "lagg_till_uppgift",
                    "skriv_anteckning", "fyll_i_uppgift", "las_installningar", "andra_installning"}
    sok_, las_, visa_ = (json.loads(t) for t in modell.verktygssvar())
    assert "inte tillåtet" in sok_["fel"] and "inte tillåtet" in las_["fel"] and "finns inte i EHT" in visa_["fel"]
    assert not BeautifulSoup(r.text, "html.parser").select_one("[data-visa]")
    assert "Hjälpen i EHT" in modell.sett[0]["messages"][0]["content"]
    assert "Diariet" not in modell.sett[0]["messages"][0]["content"].split("## Vad du inte kan göra")[0].replace("Autodiarium", "")


def test_sok_och_las_elevarende(env, monkeypatch):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_arende(client)
    sqlite3.connect(db).execute("UPDATE arende SET anmalan_data = ? WHERE id = ?",
                                (json.dumps({"vad": "Hemlig fritext om eleven"}), aid)).connection.commit()
    modell = FalskModell(anrop("elevarenden_sok", fraga="kränkande"), anrop("las_elevarende", id=aid), svar("Ett ärende."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = chatta(client, "Vilka kränkningsärenden finns?")
    sok_, las_ = (json.loads(t) for t in modell.verktygssvar())
    assert sok_["antal"] >= 1 and any(f["id"] == aid for f in sok_["forsta"])
    assert BeautifulSoup(r.text, "html.parser").select_one("[data-visa]")["data-visa"].startswith("/eht?q=kr")
    assert las_["id"] == aid and las_["lank"] == f"/eht/arenden/{aid}"
    # Användaren 2026-10-22: chatten får lika mycket som personen, också anmälans och formulärens text.
    assert las_["anmalan"] == {"vad": "Hemlig fritext om eleven"}
    # Ett vanligt ärende i diariet är inte ett elevärende.
    vanligt = rader(db, "SELECT id FROM arende WHERE typ NOT IN ('KRANKNING','FRANVARO','ELEVHALSA') LIMIT 1")
    modell = FalskModell(anrop("las_elevarende", id=vanligt), svar("Nej."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    chatta(client, "Läs ärendet")
    assert json.loads(modell.verktygssvar()[0]) == {"fel": "Elevärendet finns inte."}


def test_ta_arende_ar_en_fraga_med_ja_och_nej(env, monkeypatch):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_arende(client)
    sqlite3.connect(db).execute("UPDATE arende SET tilldelad_id = NULL WHERE id = ?", (aid,)).connection.commit()
    modell = FalskModell(anrop("ta_arende"), svar("Vill du ta det?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = chatta(client, "Jag tar det här", sida=f"/eht/arenden/{aid}")
    assert f"elevärende {aid}" in modell.sett[0]["messages"][0]["content"], "Chatten vet vilket ärende personen står på"
    form = BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta")
    assert form["action"] == f"/api/eht/arenden/{aid}/ta" and "Vill du ta ärende" in form.get_text()
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) is None, "Inget görs före Ja"
    assert client.post(form["action"], data={"via": "chatten"}, headers=cid(client)).status_code == 200
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) is not None
    # Nu har ärendet en ansvarig: ingen ny fråga.
    modell = FalskModell(anrop("ta_arende"), svar("Redan taget."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = chatta(client, "Jag tar det här", sida=f"/eht/arenden/{aid}")
    assert "redan" in json.loads(modell.verktygssvar()[0])["fel"] and not BeautifulSoup(r.text, "html.parser").find("form")


def test_rektorn_far_eht_chatten_pa_eht_sidorna_och_diariets_annars(env, monkeypatch):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    for sida, verktyg in (("/eht", "elevarenden_sok"), ("/", "sok")):
        modell = FalskModell(svar("Ok."))
        monkeypatch.setattr(chatt, "anropa_llm", modell)
        assert chatta(client, "Hej", sida=sida).status_code == 200
        assert verktyg in {t["function"]["name"] for t in modell.sett[0]["tools"]}, sida
    # Registratorn får aldrig EHT-chatten, inte heller på en EHT-adress.
    byt(client, "ADMIN")
    modell = FalskModell(svar("Ok."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    chatta(client, "Hej", sida="/eht")
    assert "elevarenden_sok" not in {t["function"]["name"] for t in modell.sett[0]["tools"]}


def test_eht_kan_lasa_lagwikin_som_chatten_lankar_till(env):
    client, db = env
    logga_in(client, "EHT")
    r = client.get("/wiki", follow_redirects=False)
    assert r.status_code == 200, r.status_code
    meny = BeautifulSoup(r.text, "html.parser").find("nav", attrs={"aria-label": "Huvudmeny"})
    # Ändrat medvetet (användaren 2026-11-03): Elever och personal blev Sök (/eht/sok).
    assert [a["href"] for a in meny.find_all("a")] == ["/eht", "/eht/sok", "/eht/statistik"]  # Statistik: 2026-10-24


def test_chatten_hittar_matchar_och_foreslar_med_ja_och_nej(env, monkeypatch):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_arende(client)
    vera = rader(db, "SELECT id FROM person WHERE namn = 'Vera Vaskadotter'")
    eva = rader(db, "SELECT id FROM anvandare WHERE roll = 'EHT'")
    modell = FalskModell(anrop("matcha_namn", text="Adam Ahlberg knuffade Vera Vaskadotter"),
                         anrop("personer_sok", fraga="vaskadotter"), anrop("las_person", id=vera),
                         anrop("lagg_till_deltagare", person_id=vera, roll="ELEV"),
                         anrop("lagg_till_uppgift", text="Prata med Vera", ansvarig_id=eva, senast="2027-01-15"),
                         anrop("skriv_anteckning", rubrik="Samtal med eleven", text="Eleven berättade.", typ="MOTE"),
                         svar("Här är tre frågor."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = chatta(client, "Vem är inblandad? Lägg till Vera.", sida=f"/eht/arenden/{aid}")
    matcha, sok_, person, *fragor = (json.loads(t) for t in modell.verktygssvar())
    assert [p["namn"] for p in matcha["hittade"]] == ["Vera Vaskadotter"]
    assert matcha["oklara"][0]["text"] == "Adam Ahlberg" and {k["klass"] for k in matcha["oklara"][0]["kandidater"]} == {"7A", "8A"}
    assert any(p["id"] == vera for p in sok_["personer"])
    assert person["klass"] == "7A" and {v["namn"] for v in person["vardnadshavare"]} >= {"Karin Vaskadotter"}
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'person' AND rad_id = ? AND atgard = 'READ'", (str(vera),)) == 1
    assert all(f.get("vantar_pa_svar") for f in fragor), fragor
    formular = BeautifulSoup(r.text, "html.parser").find_all("form", class_="chatt-bekrafta")
    assert [f["action"] for f in formular] == [f"/api/eht/arenden/{aid}/deltagare-person", f"/api/arenden/{aid}/uppgift",
                                              f"/api/eht/arenden/{aid}/anteckning"]
    assert rader(db, "SELECT COUNT(*) FROM arende_deltagare WHERE arende_id = ? AND person_id = ?", (aid, vera)) == 0, "Inget före Ja"
    # Ja på varje fråga: den vanliga vägen gör det, med personens rättigheter.
    for f in formular:
        data = {i["name"]: i["value"] for i in f.find_all("input")}
        assert client.post(f["action"], data=data, headers=cid(client)).status_code == 200, f["action"]
    assert rader(db, "SELECT roll FROM arende_deltagare WHERE arende_id = ? AND person_id = ?", (aid, vera)) == "ELEV"
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND text = 'Prata med Vera'", (aid,)) == 1
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE arende_id = ?", (aid,)) >= 1
    # Utanför ett ärende: ingen fråga.
    modell = FalskModell(anrop("lagg_till_deltagare", person_id=vera), svar("Öppna ärendet."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = chatta(client, "Lägg till Vera", sida="/eht")
    assert "Öppna elevärendet först" in json.loads(modell.verktygssvar()[0])["fel"]
    assert not BeautifulSoup(r.text, "html.parser").find("form")


def test_chattarna_har_var_sitt_ansikte(env):
    """Användaren 2026-10-22: ett ansikte i stället för bara ikonen. Blått i diariet, rosa i EHT."""
    client, db = env
    for roll, sida, fil in (("ADMIN", "/", "ai-ansikte.svg"), ("EHT", "/eht", "ai-ansikte-eht.svg"),
                            ("BESLUTSFATTARE", "/eht", "ai-ansikte-eht.svg"), ("BESLUTSFATTARE", "/", "ai-ansikte.svg")):
        byt(client, roll)
        chatt_ = BeautifulSoup(client.get(sida).text, "html.parser").find(id="chatt")
        bild = chatt_.find("summary").find("img", class_="chatt-ansikte")
        assert fil in bild["src"] and bild["alt"] == "", (roll, sida)
        assert "Fråga AI" in chatt_.find("summary").get_text()
        assert client.get(bild["src"]).status_code == 200
