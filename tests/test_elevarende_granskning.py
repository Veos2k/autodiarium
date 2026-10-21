"""Fel som den juridiska granskningen 2026-10-21 hittade i elevärendet (plan: docs/plan/2026-10-21_elevarende.md).

1. Deltagare och uppgifter försvann från ärendesidan när ärendet avslutades: listorna låg i formuläret för öppna
   ärenden. Nu syns de i efterhand för registratorn och beslutsfattaren, men aldrig för revisorn.
2. Ett ärende fick alltid 7 års bevarandetid, också ett elevhälsoärende där planen säger 10 år.
Allt går genom HTTP, som en människa gör (AGENTS.md T1).
"""
import os
import sys
from datetime import date

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import (DELTAGARE_VAG, ELEV, UPPGIFT_VAG, cid, env, id_for_roll,  # noqa: E402,F401
                                logga_in, rader, skapa_elevarende)

UPPGIFT = "Samtal med vårdnadshavarna"


def _avslutat_arende_med_deltagare(client, db):
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client)
    r = client.post(DELTAGARE_VAG.format(aid=aid), headers=cid(client), data={"roll": "ELEV", "namn": ELEV, "enhet": "4B"})
    assert r.status_code == 200, r.text[:200]
    r = client.post(UPPGIFT_VAG.format(aid=aid), headers=cid(client),
                    data={"text": UPPGIFT, "ansvarig": str(id_for_roll(db, "ADMIN")), "tidsmal_at": "2027-05-01"})
    assert r.status_code == 200, r.text[:200]
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ?", (aid,))
    assert client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=cid(client)).status_code == 200
    r = client.post(f"/api/arenden/{aid}/avsluta", headers=cid(client),
                    data={"anteckning": "Utrett med samtal, åtgärder vidtagna och uppföljda."})
    assert r.status_code == 200, r.text[:200]
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "AVSLUTAD"
    return aid


def test_avslutat_arende_visar_deltagare_och_uppgifter(env):
    client, db = env
    aid = _avslutat_arende_med_deltagare(client, db)
    for roll in ("ADMIN", "BESLUTSFATTARE"):
        client.cookies.clear()
        logga_in(client, roll)
        r = client.get(f"/arenden/{aid}")
        assert r.status_code == 200, r.text[:200]
        del_ = BeautifulSoup(r.text, "html.parser").find(id="deltagare-och-uppgifter")
        assert del_ is not None, f"{roll}: deltagare och uppgifter syns inte när ärendet är avslutat"
        text = del_.get_text(" ")
        assert ELEV in text and UPPGIFT in text, roll
        # Ett avslutat ärende ändras inte: inga formulär och ingen knapp Markera som gjord.
        assert del_.find("form") is None, f"{roll}: ett avslutat ärende har formulär för deltagare eller uppgifter"
        assert "Markera som gjord" not in text


def test_revisorn_ser_aldrig_deltagarna(env):
    """Negativ roll (T3): revisorn ser inte deltagarnas namn, varken i ett öppet eller ett avslutat ärende."""
    client, db = env
    stangt = _avslutat_arende_med_deltagare(client, db)
    oppet = skapa_elevarende(client)
    assert client.post(DELTAGARE_VAG.format(aid=oppet), headers=cid(client),
                       data={"roll": "ELEV", "namn": ELEV, "enhet": "4B"}).status_code == 200
    client.cookies.clear()
    logga_in(client, "REVISOR")
    for aid in (stangt, oppet):
        r = client.get(f"/arenden/{aid}", follow_redirects=False)
        assert ELEV not in r.text, f"Revisorn ser ett deltagarnamn i ärende {aid}"
        assert UPPGIFT not in r.text, f"Revisorn ser en uppgift i ärende {aid}"


def test_elevhalsoarende_bevaras_enligt_processen(env):
    """Ett ärende i process 3.3 Elevhälsa bevaras lika länge som processens handlingar (10 år i planen, eller för alltid om en handlingstyp i processen bevaras), inte 7 år.
    Byter man process räknas dagen om."""
    client, db = env
    from diarium.service import arende_bevaras_till
    import sqlite3
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client)
    sju = rader(db, "SELECT bevaras_till FROM arende WHERE id = ?", (aid,))
    oppnad = rader(db, "SELECT oppnad_at FROM arende WHERE id = ?", (aid,))
    assert sju[:4] == str(int(oppnad[:4]) + 7), "Utan process: 7 år från att ärendet öppnades"
    r = client.post(f"/api/arenden/{aid}/uppgifter", headers=cid(client), data={"process_kod": "3.3"})
    assert r.status_code == 200, (r.status_code, r.text[:200])
    ny = rader(db, "SELECT bevaras_till FROM arende WHERE id = ?", (aid,))
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    try:
        assert ny == arende_bevaras_till(c, "3.3", oppnad)
    finally:
        c.close()
    # I demodatabasen har process 3.3 en handlingstyp som bevaras för alltid, så ärendet bevaras också (None).
    assert ny != sju, f"Elevhälsoärendet har fortfarande 7 år ({ny})"
    assert ny is None or int(ny[:4]) >= int(oppnad[:4]) + 10, f"Elevhälsa ska bevaras minst 10 år, inte till {ny}"


def test_avslutat_arende_andras_inte(env):
    """Vägarna vägrar (409) att lägga till deltagare eller uppgifter i ett avslutat ärende, och att markera en uppgift
    som gjord där. Formulären syns inte, men vägen ska också säga nej (säkerhetsgranskningen 2026-10-21)."""
    client, db = env
    aid = _avslutat_arende_med_deltagare(client, db)
    r = client.post(DELTAGARE_VAG.format(aid=aid), headers=cid(client), data={"roll": "ELEV", "namn": "Ny Person"})
    assert r.status_code == 409, (r.status_code, r.text[:200])
    r = client.post(UPPGIFT_VAG.format(aid=aid), headers=cid(client),
                    data={"text": "En till", "ansvarig": str(id_for_roll(db, "ADMIN")), "tidsmal_at": "2027-05-01"})
    assert r.status_code == 409, (r.status_code, r.text[:200])
    assert rader(db, "SELECT COUNT(*) FROM arende_deltagare WHERE arende_id = ?", (aid,)) == 1
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 1
    # Ett vanligt ärende (inte elevärende) kan avslutas med en öppen uppgift. Den går sedan inte att markera.
    r = client.post("/api/arenden", data={"rubrik": "Avtal med leverantör", "typ": "AVTAL"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    vanligt = r.json()["id"]
    assert client.post(UPPGIFT_VAG.format(aid=vanligt), headers=cid(client),
                       data={"text": "Läs avtalet", "ansvarig": str(id_for_roll(db, "ADMIN")),
                             "tidsmal_at": "2027-05-01"}).status_code == 200
    r = client.post(f"/api/arenden/{vanligt}/avsluta", headers=cid(client), data={"anteckning": "Klart."})
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (vanligt,)) == "AVSLUTAD"
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ?", (vanligt,))
    r = client.post(f"/api/arenden/{vanligt}/uppgift/{uid}/klar", headers=cid(client))
    assert r.status_code == 409, (r.status_code, r.text[:200])
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is None


def test_revisorn_kan_inte_fa_en_uppgift(env):
    """R4: revisorn ansvarar aldrig för något, inte heller för en uppgift (vägen, inte bara listan i formuläret)."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client)
    r = client.post(UPPGIFT_VAG.format(aid=aid), headers=cid(client),
                    data={"text": "Granska", "ansvarig": str(id_for_roll(db, "REVISOR")), "tidsmal_at": "2027-05-01"})
    assert r.status_code == 400, (r.status_code, r.text[:200])
    assert "Revisorn" in r.json().get("detail", r.text)
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 0
