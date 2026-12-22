"""Elevärendemodulen P1 (plan: docs/plan/2026-10-21_elevarende.md):
P1.1 GDPR-registerutdrag (art. 15) hittar personen i arende_deltagare.
P1.2 Gallring raderar deltagarnas namn när ärendets handlingar gallras; felregistrerad deltagare kan rättas eller tas bort.
P1.4 Tidsvakt: KRANKNING utan ansvarig efter 1 arbetsdag syns som försenad för beslutsfattare.
P1.5 AI-uppdrag content/uppdrag/elevarende.md med krok i agent.py och eht_ai.py (neutral rubrik utan namn).
P1.6 Namnvakt: varning när rubrik eller beskrivning sparas med ett deltagarnamn.
P1.7 E-arkivpaket (E-ARK) och CSV-export läcker inga deltagarnamn.

Alla användarflöden går via HTTP (T1), negativa rolltester finns med (T3) och synlig text kontrolleras (T4).
"""
import asyncio
import os
import sqlite3
import sys
from datetime import datetime, timedelta
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader, skapa_elevarende  # noqa: E402,F401


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _skapa_vanligt_arende(client, rubrik="Skolans ärende utan namn", typ="ARENDE"):
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": typ}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    return r.json()["id"]


def _skapa_elev(client, typ="ELEVHALSA", rubrik="Elevärende – åk 5"):
    data = {"rubrik": rubrik, "typ": typ, **({"allvar": "Upprepad kränkning"} if typ == "KRANKNING" else {})}
    r = client.post("/api/arenden", data=data, headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    return r.json()["id"]


def _lagg_till_handling(client, aid, beskrivning="Neutral anteckning om ärendet"):
    r = client.post(
        "/api/skapa/anteckning",
        data={
            "typ": "MOTE",
            "rubrik": beskrivning,
            "text": "Kort tjänsteanteckning utan några personnamn alls.",
            "arende_id": str(aid),
        },
        headers=cid(client),
    )
    assert r.status_code == 200, r.text[:200]
    return r.json()["handling_id"]


def _logg_text(db):
    c = sqlite3.connect(db)
    try:
        rader_logg = c.execute("SELECT fore, efter, orsak FROM audit_logg").fetchall()
        return " ".join(str(x or "") for rad in rader_logg for x in rad)
    finally:
        c.close()


# --- P1.1: GDPR registerutdrag (art. 15) hittar personen i arende_deltagare ----------------------------------------

def test_p1_1_gdpr_registerutdrag_hittar_person_i_deltagare_och_handlingar(env):
    client, db = env
    _byt(client, "EHT")
    aid_med_fil = _skapa_elev(client, "KRANKNING", rubrik="Kränkande behandling – åk 5")
    r = client.post(
        f"/api/arenden/{aid_med_fil}/deltagare",
        data={"roll": "ELEV", "namn": "Siri Sjöberg", "enhet": "5B"},
        headers=cid(client),
    )
    assert r.status_code == 200, r.text[:200]
    # Även ett elevärende utan egna handlingar än ska synas i GDPR-sökningen.
    aid_utan_fil = _skapa_elev(client, "ELEVHALSA", rubrik="Stödinsats – åk 5")
    r = client.post(
        f"/api/arenden/{aid_utan_fil}/deltagare",
        data={"roll": "ELEV", "namn": "Siri Sjöberg", "enhet": "5B"},
        headers=cid(client),
    )
    assert r.status_code == 200, r.text[:200]

    _byt(client, "ADMIN")
    hid = _lagg_till_handling(client, aid_med_fil, beskrivning="Protokoll från samtal – åk 5")
    nr_med = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid_med_fil,))
    nr_utan = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid_utan_fil,))

    # Skapa en GDPR-begäran om registerutdrag via HTTP.
    r = client.post(
        "/api/begaran",
        data={
            "typ": "GDPR",
            "sokande": "Siri Sjöberg",
            "sokande_kontakt": "siri.vh@example.se",
            "text": "Jag begär registerutdrag enligt artikel 15 GDPR för Siri Sjöberg.",
        },
        headers=cid(client),
    )
    assert r.status_code == 200, r.text[:200]
    bid = r.json()["id"]

    # Sidan /begaran/{bid} visar ärendena där personen är deltagare, med lägg-till-knapp för handlingen.
    sida = client.get(f"/begaran/{bid}")
    assert sida.status_code == 200
    soup = BeautifulSoup(sida.text, "html.parser")
    ruta = soup.find(id="gdpr-deltagare")
    assert ruta is not None, "GDPR-begäran ska visa ärenden där personen finns i arende_deltagare"
    text = ruta.get_text(" ", strip=True)
    assert nr_med in text and nr_utan in text, text
    assert ruta.find("input", attrs={"name": "handling_id", "value": str(hid)}) is not None

    # Sökning på begäransidan hittar också handlingen via deltagaren.
    sok_sida = client.get(f"/begaran/{bid}?q=Siri+Sjöberg")
    assert sok_sida.status_code == 200
    assert f"/handlingar/{hid}" in sok_sida.text

    # AI-verktygets sökning med med_deltagare=True hittar handlingen.
    from diarium.db import connect
    from diarium.service import sok
    conn = connect(db)
    try:
        traffar = sok(conn, "Siri Sjöberg", {"med_deltagare": True})
        assert any(t["id"] == hid for t in traffar)
    finally:
        conn.close()

    # T3: Revisorn får aldrig se deltagarnamn på begäransidan eller hitta elevhandlingar via vanlig sökning.
    _byt(client, "REVISOR")
    rev_beg = client.get(f"/begaran/{bid}")
    assert "Siri Sjöberg" not in rev_beg.text
    assert BeautifulSoup(rev_beg.text, "html.parser").find(id="gdpr-deltagare") is None
    rev_sok = client.get("/sok?q=Siri")
    # Sökordet "Siri" står i sidans egen rubrik (<title>Sök: Siri</title>), men inga träffar eller efternamn får visas.
    assert "Sjöberg" not in rev_sok.text and f"/handlingar/{hid}" not in rev_sok.text


# --- P1.2: Rätta och ta bort deltagare + gallring raderar deltagarnamn --------------------------------------------

def test_p1_2_deltagare_kan_rattas_och_tas_bort_via_http_utan_namn_i_loggen(env):
    client, db = env
    _byt(client, "EHT")
    aid = _skapa_elev(client, "ELEVHALSA", rubrik="Elevhälsostöd – åk 6")
    r = client.post(
        f"/api/arenden/{aid}/deltagare",
        data={"roll": "VARDNADSHAVARE", "namn": "Felstavat Namnsson", "enhet": "6A"},
        headers=cid(client),
    )
    assert r.status_code == 200
    did = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ? ORDER BY id DESC LIMIT 1", (aid,))

    # Formulär och ta-bort-knapp syns på EHT-ärendesidan.
    eht_sida = client.get(f"/eht/arenden/{aid}")
    assert f"/api/arenden/{aid}/deltagare/{did}/andra" in eht_sida.text
    assert f"/api/arenden/{aid}/deltagare/{did}/ta-bort" in eht_sida.text

    # Rätta deltagaren.
    r = client.post(
        f"/api/arenden/{aid}/deltagare/{did}/andra",
        data={"roll": "VARDNADSHAVARE", "namn": "Rättat Namnsson", "enhet": "6B"},
        headers=cid(client),
    )
    assert r.status_code == 200, r.text[:200]
    assert "ändrad" in unquote(r.headers.get("X-Klart", "")).lower()
    assert rader(db, "SELECT namn FROM arende_deltagare WHERE id = ?", (did,)) == "Rättat Namnsson"
    assert rader(db, "SELECT enhet FROM arende_deltagare WHERE id = ?", (did,)) == "6B"

    # Validering: tomt namn -> 400 med X-Fel-Falt, fel roll -> 400 med X-Fel-Falt, fel ärende -> 404.
    r_tom = client.post(
        f"/api/arenden/{aid}/deltagare/{did}/andra",
        data={"roll": "VARDNADSHAVARE", "namn": "   "},
        headers=cid(client),
    )
    assert r_tom.status_code == 400 and r_tom.headers.get("X-Fel-Falt") == "namn"
    r_roll = client.post(
        f"/api/arenden/{aid}/deltagare/{did}/andra",
        data={"roll": "OGILTIG", "namn": "Rättat Namnsson"},
        headers=cid(client),
    )
    assert r_roll.status_code == 400 and r_roll.headers.get("X-Fel-Falt") == "roll"
    r_404 = client.post(
        f"/api/arenden/{aid}/deltagare/999999/andra",
        data={"roll": "ELEV", "namn": "Ingen"},
        headers=cid(client),
    )
    assert r_404.status_code == 404

    # T3: Revisorn och ADMIN får inte ändra eller ta bort deltagare i ett elevärende.
    for roll in ("REVISOR", "HUVUDMAN", "ADMIN"):
        _byt(client, roll)
        for vag in (f"/api/arenden/{aid}/deltagare/{did}/andra", f"/api/arenden/{aid}/deltagare/{did}/ta-bort"):
            r_nej = client.post(vag, data={"roll": "ELEV", "namn": "Hack"}, headers=cid(client))
            assert r_nej.status_code in (403, 404), (roll, vag, r_nej.status_code)

    # Ta bort deltagaren som EHT.
    _byt(client, "EHT")
    r_del = client.post(
        f"/api/arenden/{aid}/deltagare/{did}/ta-bort",
        data={"orsak": "Felregistrerad i fel ärende"},
        headers=cid(client),
    )
    assert r_del.status_code == 200, r_del.text[:200]
    assert "borttagen" in unquote(r_del.headers.get("X-Klart", "")).lower()
    assert rader(db, "SELECT COUNT(*) FROM arende_deltagare WHERE id = ?", (did,)) == 0

    # R2/R10: Revisionsloggen innehåller varken gamla eller nya namnet, men har både UPDATE och DELETE.
    logg = _logg_text(db)
    assert "Felstavat" not in logg and "Rättat" not in logg and "Namnsson" not in logg
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende_deltagare' AND atgard = 'UPDATE' AND rad_id = ?", (str(did),)) >= 1
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende_deltagare' AND atgard = 'DELETE' AND rad_id = ?", (str(did),)) == 1


def test_p1_2_deltagare_kan_inte_andras_i_avslutat_arende(env):
    client, db = env
    _byt(client, "ADMIN")
    aid = _skapa_vanligt_arende(client, "Ärende som avslutas")
    r = client.post(
        f"/api/arenden/{aid}/deltagare",
        data={"roll": "MOTPART", "namn": "Stängd Deltagare"},
        headers=cid(client),
    )
    assert r.status_code == 200
    did = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ?", (aid,))
    # Avsluta ärendet via HTTP.
    r_av = client.post(
        f"/api/arenden/{aid}/avsluta",
        data={"anteckning": "Avslutat efter handläggning utan öppna uppgifter."},
        headers=cid(client),
    )
    assert r_av.status_code == 200, r_av.text[:200]
    assert client.post(
        f"/api/arenden/{aid}/deltagare/{did}/andra",
        data={"roll": "MOTPART", "namn": "Nytt Namn"},
        headers=cid(client),
    ).status_code == 409
    assert client.post(
        f"/api/arenden/{aid}/deltagare/{did}/ta-bort",
        headers=cid(client),
    ).status_code == 409


def test_p1_2_gallring_raderar_deltagarnas_namn_nar_alla_handlingar_gallras(env):
    client, db = env
    _byt(client, "ADMIN")
    aid = _skapa_vanligt_arende(client, "Gammalt ärende för gallring")
    r = client.post(
        f"/api/arenden/{aid}/deltagare",
        data={"roll": "ELEV", "namn": "Gallras Eleven", "enhet": "9A"},
        headers=cid(client),
    )
    assert r.status_code == 200
    hid1 = _lagg_till_handling(client, aid, beskrivning="Gammal handling 1")
    hid2 = _lagg_till_handling(client, aid, beskrivning="Gammal handling 2")

    # Gallringsregeln kräver handling äldre än 7 år och passerat bevaras_till samt ett beslut.
    from diarium.db import connect
    from diarium.service import gallra
    from diarium.store import Store
    gammalt = (datetime.now(ZoneInfo("Europe/Stockholm")) - timedelta(days=365 * 8)).isoformat()
    passerat = (datetime.now(ZoneInfo("Europe/Stockholm")) - timedelta(days=30)).isoformat()
    conn = connect(db)
    try:
        with conn:
            conn.execute(
                "UPDATE handling SET inkom_at = ?, upprattad_at = ?, bevaras_till = ?, granskad_av = 'Rita' "
                "WHERE id IN (?, ?)",
                (gammalt, gammalt, passerat, hid1, hid2),
            )
            cur = conn.execute(
                "INSERT INTO beslut (typ, beslutsfattare, beslutat_at) VALUES ('GALLRING', 'Bo Beslutsfattare', ?)",
                (datetime.now(ZoneInfo("Europe/Stockholm")).isoformat(),),
            )
            bid = cur.lastrowid
        store = Store(os.environ["DIARIUM_STORE"])

        # Gallra bara första handlingen: en handling återstår -> deltagarnamnet finns kvar tills hela ärendet gallrats.
        gallra(conn, [hid1], bid, store=store, aktor=("ANVANDARE", "2"))
        assert conn.execute("SELECT namn FROM arende_deltagare WHERE arende_id = ?", (aid,)).fetchone()[0] == "Gallras Eleven"

        # Gallra den sista handlingen -> nu raderas deltagarnas namn (och person_id).
        gallra(conn, [hid2], bid, store=store, aktor=("ANVANDARE", "2"))
        rad = conn.execute("SELECT namn, person_id FROM arende_deltagare WHERE arende_id = ?", (aid,)).fetchone()
        assert rad["namn"] is None and rad["person_id"] is None
    finally:
        conn.close()
    assert "Gallras Eleven" not in _logg_text(db)


# --- P1.4: Tidsvakt för KRANKNING utan ansvarig efter 1 arbetsdag -------------------------------------------------

def test_p1_4_krankning_utan_ansvarig_blir_forsenad_efter_en_arbetsdag(env):
    client, db = env
    # Registratorn skapar ett KRANKNING-ärende: det står utan ansvarig och utan tidsmål.
    _byt(client, "ADMIN")
    aid = _skapa_elev(client, "KRANKNING", rubrik="Anmälan om kränkning utan ansvarig")
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) is None
    assert rader(db, "SELECT tidsmal_at FROM arende WHERE id = ?", (aid,)) is None

    from diarium.db import connect
    from diarium.guide import att_gora
    from diarium.service import arbetsdagar_fram, stockholm_now

    conn = connect(db)
    try:
        bo = dict(conn.execute("SELECT * FROM anvandare WHERE roll = 'BESLUTSFATTARE' LIMIT 1").fetchone())
        bo["sysadmin"] = False
        nu = stockholm_now()
        # Samma dag: syns för beslutsfattare men inte försenad ännu.
        idag_punkter = [p for p in att_gora(conn, bo, now=nu) if p["id"] == f"a{aid}"]
        assert len(idag_punkter) == 1
        assert "Försenad" not in idag_punkter[0]["tid"]

        # Efter mer än 1 arbetsdag (t.ex. 3 arbetsdagar fram): försenad för beslutsfattare!
        senare_dag = arbetsdagar_fram(nu, 3)
        senare = datetime(senare_dag.year, senare_dag.month, senare_dag.day, 12, 0, tzinfo=ZoneInfo("Europe/Stockholm"))
        sena_punkter = [p for p in att_gora(conn, bo, now=senare) if p["id"] == f"a{aid}"]
        assert len(sena_punkter) == 1
        assert "Försenad" in sena_punkter[0]["tid"], sena_punkter[0]
        assert "Ingen ansvarar" in sena_punkter[0]["text"]
    finally:
        conn.close()

    # Samma kontroll via HTTP på Idag när ärendet öppnades 5 dagar tidigare.
    gammalt = (stockholm_now() - timedelta(days=5)).isoformat()
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE arende SET oppnad_at = ? WHERE id = ?", (gammalt, aid))
    c.close()
    _byt(client, "BESLUTSFATTARE")
    att = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    assert att is not None
    rad = next((li.get_text(" ", strip=True) for li in att.select("article") if "Anmälan om kränkning utan ansvarig" in li.get_text()), "")  # ett kort (NS9, beslut av användaren 2026-12-22)
    assert "Försenad" in rad and "Ingen ansvarar" in rad and "Jag tar ärendet" in rad, rad


# --- P1.5: AI-uppdrag elevarende.md + krok i agent.py & eht_ai.py -------------------------------------------------

def test_p1_5_ai_uppdrag_elevarende_och_rubrikforslag_utan_namn():
    from diarium import agent, eht_ai
    from diarium.katalog import ladda_uppdrag

    uppdrag = ladda_uppdrag()
    assert "elevarende" in uppdrag and len(uppdrag["elevarende"]) > 100
    assert "namn" in uppdrag["elevarende"].lower()
    assert "6 kap." in uppdrag["elevarende"]

    # eht_ai läser uppdraget.
    assert "namn" in eht_ai.system_prompt().lower()

    # agent.elevarende_rubrik_forslag skickar uppdraget till LLM och tar bort ev. läckt deltagarnamn.
    anrop = {}

    async def fake_llm(prompt, system, schema):
        anrop["system"] = system
        anrop["prompt"] = prompt
        return {"rubrik": "Kränkande behandling – Sara Svensson i åk 7"}

    rubrik = asyncio.run(
        agent.elevarende_rubrik_forslag(
            "Anmälan om att Sara Svensson blivit knuffad på rasten.",
            "KRANKNING",
            deltagare=["Sara Svensson"],
            llm=fake_llm,
        )
    )
    assert "6 kap." in anrop["system"]
    assert "Sara" not in rubrik and "Svensson" not in rubrik
    assert len(rubrik) >= 5


# --- P1.6: Namnvakt vid sparande av rubrik och beskrivning --------------------------------------------------------

def test_p1_6_namnvakt_varnar_vid_deltagarnamn_i_rubrik_och_beskrivning(env):
    client, db = env
    _byt(client, "ADMIN")
    aid = _skapa_vanligt_arende(client, "Neutralt ärende i skolan")
    r = client.post(
        f"/api/arenden/{aid}/deltagare",
        data={"roll": "ELEV", "namn": "Klara Lindström", "enhet": "4A"},
        headers=cid(client),
    )
    assert r.status_code == 200
    hid = _lagg_till_handling(client, aid, beskrivning="Neutral beskrivning av handling")

    # Spara rubrik med deltagarens namn -> varnar i svaret, kvittot och på sidan, men loggar inte namnet i varningen.
    r_rub = client.post(
        f"/api/arenden/{aid}/uppgifter",
        data={"rubrik": "Ärende om Klara i åk 4", "typ": "ARENDE"},
        headers=cid(client),
    )
    assert r_rub.status_code == 200, r_rub.text[:200]
    assert r_rub.json().get("namnvakt") is True
    assert "deltagarnamn" in unquote(r_rub.headers.get("X-Klart", "")).lower()

    a_soup = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert a_soup.find(id="namnvakt-varning") is not None

    # Spara beskrivning på handling med deltagarens efternamn -> varnar i kvittot och på handlingssidan.
    r_besk = client.post(
        f"/api/handlingar/{hid}",
        data={
            "beskrivning": "Anteckning om Lindström i klassrummet",
            "riktning": "UPPRATTAD",
            "kanal": "EGEN",
            "allman_status": "ALLMAN",
        },
        headers=cid(client),
    )
    assert r_besk.status_code == 200, r_besk.text[:200]
    assert "deltagarnamn" in unquote(r_besk.headers.get("X-Klart", "")).lower()
    h_soup = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert h_soup.find(id="namnvakt-varning") is not None

    # T3: Revisorn får aldrig se namnvakten (avslöjar att namnet finns bland deltagarna).
    _byt(client, "REVISOR")
    assert BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").find(id="namnvakt-varning") is None
    assert BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").find(id="namnvakt-varning") is None

    # Byt tillbaka till neutrala texter -> varningen försvinner.
    _byt(client, "ADMIN")
    r_ok = client.post(
        f"/api/arenden/{aid}/uppgifter",
        data={"rubrik": "Neutralt ärende utan namn", "typ": "ARENDE"},
        headers=cid(client),
    )
    assert r_ok.status_code == 200 and not r_ok.json().get("namnvakt")
    assert BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").find(id="namnvakt-varning") is None


# --- P1.7: E-arkivpaket och CSV-export läcker aldrig deltagarnamn -------------------------------------------------

def test_p1_7_csv_och_earkiv_lacker_inga_deltagarnamn(env, tmp_path):
    client, db = env
    _byt(client, "EHT")
    e_aid = _skapa_elev(client, "KRANKNING", rubrik="Kränkande behandling – åk 8")
    assert client.post(
        f"/api/arenden/{e_aid}/deltagare",
        data={"roll": "ELEV", "namn": "Hemlig Elevsson", "enhet": "8C"},
        headers=cid(client),
    ).status_code == 200

    _byt(client, "ADMIN")
    v_aid = _skapa_vanligt_arende(client, "Vanligt ärende – exportkontroll")
    assert client.post(
        f"/api/arenden/{v_aid}/deltagare",
        data={"roll": "MOTPART", "namn": "Hemlig Motpartsson", "enhet": ""},
        headers=cid(client),
    ).status_code == 200
    _lagg_till_handling(client, e_aid, beskrivning="Utredningsanteckning – åk 8")
    _lagg_till_handling(client, v_aid, beskrivning="Protokoll i vanligt ärende")

    # CSV-export för både ADMIN och REVISOR.
    for roll in ("ADMIN", "REVISOR"):
        _byt(client, roll)
        csv_resp = client.get("/sok.csv")
        assert csv_resp.status_code == 200
        assert "Hemlig" not in csv_resp.text and "Elevsson" not in csv_resp.text and "Motpartsson" not in csv_resp.text

    # E-ARK SIP-paket: ingen XML eller metadatafil får innehålla deltagarnamnen (beslut F3: deltagare i E-ARK är P2).
    from diarium.earkiv import skapa_sip

    mal = str(tmp_path / "sip")
    skapa_sip(db, os.environ["DIARIUM_STORE"], mal, pdfa=False)
    for rot, _, filer in os.walk(mal):
        for fn in filer:
            raw = open(os.path.join(rot, fn), "rb").read().decode("utf-8", errors="ignore")
            assert "Hemlig" not in raw and "Elevsson" not in raw and "Motpartsson" not in raw, fn

    # Publikt och anonymiserat elevärende.
    client.cookies.clear()
    oppet = client.get("/oppet")
    assert "Hemlig" not in oppet.text
    _byt(client, "HUVUDMAN")
    assert "Hemlig" not in client.get("/elevarenden").text
