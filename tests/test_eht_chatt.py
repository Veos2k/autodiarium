"""Chatten i EHT (användaren 2026-10-22): samma chatt som i diariet, men bara elevärenden. Falsk AI-modell."""
import json
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_chatt import FalskModell, anrop, svar  # noqa: E402
from test_eht import byt  # noqa: E402
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: F401,E402

from diarium import chatt  # noqa: E402


def chatta(client, fraga, sida="/eht"):
    return client.post("/api/chat", data={"fraga": fraga, "sida": sida}, headers=cid(client))


def nytt_arende(client, rubrik="Kränkande behandling, 7A"):
    return client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": rubrik}, headers=cid(client)).json()["id"]


def test_eht_chatt_verktyg_sok_ta_roller_wiki_och_ansikte(env, monkeypatch):
    """Samlar verktygsgräns, sök/läs elevärende, ta_arende-bekräftelse, rektor/admin-byte, lagwiki och chattansikten."""
    client, db = env
    logga_in(client, "EHT")

    # 1. EHT får bara elevärendenas verktyg och nekas diariets.
    modell = FalskModell(anrop("sok", fraga="protokoll"), anrop("las_sida", lank="/handlingar/1"),
                         anrop("visa_sida", lank="/handlingar/1"), svar("Det kan jag inte."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = chatta(client, "Visa alla protokoll i diariet")
    assert r.status_code == 200, r.text[:300]
    namn = {t["function"]["name"] for t in modell.sett[0]["tools"]}
    # Uppdaterad med EHT:s nya verktyg i FA4 (beslut: docs/plan/2026-12-09_fraga_ai_och_handbocker_synk.md):
    # isolerad hjalp_sok (bara handbok/eht.md), skapa_elevarende, tilldela_arende och be_om_komplettering.
    assert namn == {"wiki_sok", "hjalp_sok", "elevarenden_sok", "las_elevarende", "personer_sok", "las_person", "matcha_namn",
                    "vantar_pa_mig", "visa_sida", "skapa_elevarende", "ta_arende", "tilldela_arende",
                    "lagg_till_deltagare", "lagg_till_uppgift", "skriv_anteckning", "fyll_i_uppgift",
                    "be_om_komplettering", "las_installningar", "andra_installning"}
    sok_, las_, visa_ = (json.loads(t) for t in modell.verktygssvar())
    assert "inte tillåtet" in sok_["fel"] and "inte tillåtet" in las_["fel"] and "finns inte i EHT" in visa_["fel"]
    assert not BeautifulSoup(r.text, "html.parser").select_one("[data-visa]")
    assert "Hjälpen i EHT" in modell.sett[0]["messages"][0]["content"]
    assert "Diariet" not in modell.sett[0]["messages"][0]["content"].split("## Vad du inte kan göra")[0].replace("Autodiarium", "")

    # 2. Sök och läs elevärende (och vanligt diarieärende nekas).
    aid = nytt_arende(client)
    sqlite3.connect(db).execute("UPDATE arende SET anmalan_data = ? WHERE id = ?",
                                (json.dumps({"vad": "Hemlig fritext om eleven"}), aid)).connection.commit()
    modell = FalskModell(anrop("elevarenden_sok", fraga="kränkande"), anrop("las_elevarende", id=aid), svar("Ett ärende."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = chatta(client, "Vilka kränkningsärenden finns?")
    sok_, las_ = (json.loads(t) for t in modell.verktygssvar())
    assert sok_["antal"] >= 1 and any(f["id"] == aid for f in sok_["forsta"])
    assert BeautifulSoup(r.text, "html.parser").select_one("[data-visa]")["data-visa"].startswith("/eht?q=kr")
    assert las_["id"] == aid and las_["lank"] == f"/eht/arenden/{aid}" and las_["anmalan"] == {"vad": "Hemlig fritext om eleven"}
    vanligt = rader(db, "SELECT id FROM arende WHERE typ NOT IN ('KRANKNING','FRANVARO','ELEVHALSA') LIMIT 1")
    modell = FalskModell(anrop("las_elevarende", id=vanligt), svar("Nej."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    chatta(client, "Läs ärendet")
    assert json.loads(modell.verktygssvar()[0]) == {"fel": "Elevärendet finns inte."}

    # 3. ta_arende frågar med Ja/Nej, ändrar inget före Ja, och nekar när redan taget.
    sqlite3.connect(db).execute("UPDATE arende SET tilldelad_id = NULL WHERE id = ?", (aid,)).connection.commit()
    modell = FalskModell(anrop("ta_arende"), svar("Vill du ta det?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = chatta(client, "Jag tar det här", sida=f"/eht/arenden/{aid}")
    assert f"elevärende {aid}" in modell.sett[0]["messages"][0]["content"]
    form = BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta")
    assert form["action"] == f"/api/eht/arenden/{aid}/ta" and "Vill du ta ärende" in form.get_text()
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) is None
    assert client.post(form["action"], data={"via": "chatten"}, headers=cid(client)).status_code == 200
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) is not None
    modell = FalskModell(anrop("ta_arende"), svar("Redan taget."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = chatta(client, "Jag tar det här", sida=f"/eht/arenden/{aid}")
    assert "redan" in json.loads(modell.verktygssvar()[0])["fel"] and not BeautifulSoup(r.text, "html.parser").find("form")

    # 4. EHT kan läsa lagwikin och har rätt meny.
    r_wiki = client.get("/wiki", follow_redirects=False)
    assert r_wiki.status_code == 200
    meny = BeautifulSoup(r_wiki.text, "html.parser").find("nav", attrs={"aria-label": "Huvudmeny"})
    assert [a["href"] for a in meny.find_all("a")] == ["/eht", "/eht/sok", "/eht/statistik"]

    # 5. Rektorn får EHT-chatt på /eht och diariets på /; registratorn aldrig EHT-chatt; chattarna har varsitt ansikte.
    for roll, sida_url, fil in (("EHT", "/eht", "ai-ansikte-eht.svg"), ("BESLUTSFATTARE", "/eht", "ai-ansikte-eht.svg"),
                                ("BESLUTSFATTARE", "/", "ai-ansikte.svg"), ("ADMIN", "/", "ai-ansikte.svg")):
        byt(client, roll)
        chatt_ = BeautifulSoup(client.get(sida_url).text, "html.parser").find(id="chatt")
        bild = chatt_.find("summary").find("img", class_="chatt-ansikte")
        assert fil in bild["src"] and bild["alt"] == "" and "Fråga AI" in chatt_.find("summary").get_text()
        assert client.get(bild["src"]).status_code == 200
    byt(client, "BESLUTSFATTARE")
    for sida_url, verktyg in (("/eht", "elevarenden_sok"), ("/", "sok")):
        modell = FalskModell(svar("Ok."))
        monkeypatch.setattr(chatt, "anropa_llm", modell)
        assert chatta(client, "Hej", sida=sida_url).status_code == 200
        assert verktyg in {t["function"]["name"] for t in modell.sett[0]["tools"]}, sida_url
    byt(client, "ADMIN")
    modell = FalskModell(svar("Ok."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    chatta(client, "Hej", sida="/eht")
    assert "elevarenden_sok" not in {t["function"]["name"] for t in modell.sett[0]["tools"]}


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
    assert rader(db, "SELECT COUNT(*) FROM arende_deltagare WHERE arende_id = ? AND person_id = ?", (aid, vera)) == 0
    for f in formular:
        data = {i["name"]: i["value"] for i in f.find_all("input")}
        assert client.post(f["action"], data=data, headers=cid(client)).status_code == 200, f["action"]
    assert rader(db, "SELECT roll FROM arende_deltagare WHERE arende_id = ? AND person_id = ?", (aid, vera)) == "ELEV"
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND text = 'Prata med Vera'", (aid,)) == 1
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE arende_id = ?", (aid,)) >= 1
    modell = FalskModell(anrop("lagg_till_deltagare", person_id=vera), svar("Öppna ärendet."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = chatta(client, "Lägg till Vera", sida="/eht")
    assert "Öppna elevärendet först" in json.loads(modell.verktygssvar()[0])["fel"]
    assert not BeautifulSoup(r.text, "html.parser").find("form")
