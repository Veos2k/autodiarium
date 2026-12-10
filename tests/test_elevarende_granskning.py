"""Fel som den juridiska granskningen 2026-10-21 hittade i elevärendet (plan: docs/plan/2026-10-21_elevarende.md).

1. Deltagare och uppgifter försvann från ärendesidan när ärendet avslutades: listorna låg i formuläret för öppna
   ärenden. Nu syns de i efterhand i EHT för elevhälsoteamet och rektorn, men aldrig för revisorn (och från
   2026-10-21 inte för registratorn: docs/plan/2026-10-21_eht.md).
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
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    r = client.post(DELTAGARE_VAG.format(aid=aid), headers=cid(client), data={"roll": "ELEV", "namn": ELEV, "enhet": "4B"})
    assert r.status_code == 200, r.text[:200]
    r = client.post(UPPGIFT_VAG.format(aid=aid), headers=cid(client),
                    data={"text": UPPGIFT, "ansvarig": str(id_for_roll(db, "EHT")), "tidsmal_at": "2027-05-01"})
    assert r.status_code == 200, r.text[:200]
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ?", (aid,))
    assert client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=cid(client)).status_code == 200
    r = client.post(f"/api/arenden/{aid}/avsluta", headers=cid(client),
                    data={"anteckning": "Utrett med samtal, åtgärder vidtagna och uppföljda."})
    assert r.status_code == 200, r.text[:200]
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "AVSLUTAD"
    return aid


def test_avslutat_arende_visar_deltagare_och_uppgifter(env):
    """I efterhand ser elevhälsoteamet och rektorn i EHT vilka som hörde till ärendet och vad som gjordes. Ett elevärende
    sköts i EHT: registratorn ser dem inte i diariet (docs/plan/2026-10-21_eht.md E4)."""
    client, db = env
    aid = _avslutat_arende_med_deltagare(client, db)
    for roll in ("EHT", "BESLUTSFATTARE"):
        client.cookies.clear()
        logga_in(client, roll)
        r = client.get(f"/eht/arenden/{aid}")
        assert r.status_code == 200, r.text[:200]
        soup = BeautifulSoup(r.text, "html.parser")
        del_, upp = soup.find(id="deltagare"), soup.find(id="uppgifter")
        assert del_ is not None and upp is not None, f"{roll}: deltagare och uppgifter syns inte när ärendet är avslutat"
        assert ELEV in del_.get_text(" ") and UPPGIFT in upp.get_text(" "), roll
        # Ett avslutat ärende ändras inte: inga formulär och ingen knapp Markera som gjord.
        assert del_.find("form") is None and upp.find("form") is None, \
            f"{roll}: ett avslutat ärende har formulär för deltagare eller uppgifter"
        assert "Markera som gjord" not in upp.get_text()
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r = client.get(f"/arenden/{aid}")
    assert r.status_code == 200, r.text[:200]
    assert ELEV not in r.text and UPPGIFT not in r.text, "Registratorn ser elevärendets deltagare eller uppgifter"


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


def test_elevhalsoarende_bevaras_minst_som_elevhalsans_process(env):
    """Ärendets tid kommer från handlingarna (användaren 2026-11-10), men ett elevhälsoärende får aldrig kortare tid än
    process 3.3 Elevhälsa ger: 10 år i planen, eller för alltid om en typ i processen bevaras (beslut B1 2026-11-11,
    som återställer granskningen 2026-10-21, K4: elevhälsa fick 7 år).

    Ändrat medvetet (2026-11-11): testet krävde efter 2026-11-10 "7 år utan handlingar" också för elevhälsa, och dess
    sista kontroll var försvagad till `kalla == "minsta" or ...`, som dolde att en handling som bevaras för alltid gav
    ärendet 7 år. Vägen genom sidorna prövas i test_arende_gallring.py."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client)
    oppnad = rader(db, "SELECT oppnad_at FROM arende WHERE id = ?", (aid,))
    from diarium.db import connect
    from diarium.service import arende_bevaras_till, arende_gallringstid
    cc = connect(db)
    try:
        golv = arende_bevaras_till(cc, "3.3", oppnad)
        ny, kalla = arende_gallringstid(cc, aid)
    finally:
        cc.close()
    assert (ny, kalla) == (golv, "golv"), (ny, kalla, golv)
    assert ny is None or int(ny[:4]) >= int(oppnad[:4]) + 10, f"Elevhälsa ska bevaras minst 10 år, inte till {ny}"
    assert rader(db, "SELECT bevaras_till FROM arende WHERE id = ?", (aid,)) == ny, "det sparade datumet ska vara samma"
    # Processvalet finns inte längre på ärendet: ett inskickat värde ändrar ingenting.
    # Ändrat medvetet (säkerhetsgranskningen pass 03, 2026-12-10): rektorn skickar, inte registratorn, som inte får
    # ändra uppgifter i ett elevärende (E4/E5). Registratorns 403 prövas i test_sakerhet_pass03.py.
    logga_in(client, "BESLUTSFATTARE")
    r = client.post(f"/api/arenden/{aid}/uppgifter", headers=cid(client), data={"process_kod": "9.9"})
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert rader(db, "SELECT process_kod FROM arende WHERE id = ?", (aid,)) is None
    assert rader(db, "SELECT bevaras_till FROM arende WHERE id = ?", (aid,)) == ny


def test_avslutat_arende_andras_inte(env):
    """Vägarna vägrar (409) att lägga till deltagare eller uppgifter i ett avslutat ärende, och att markera en uppgift
    som gjord där. Formulären syns inte, men vägen ska också säga nej (säkerhetsgranskningen 2026-10-21)."""
    client, db = env
    aid = _avslutat_arende_med_deltagare(client, db)
    r = client.post(DELTAGARE_VAG.format(aid=aid), headers=cid(client), data={"roll": "ELEV", "namn": "Ny Person"})
    assert r.status_code == 409, (r.status_code, r.text[:200])
    r = client.post(UPPGIFT_VAG.format(aid=aid), headers=cid(client),
                    data={"text": "En till", "ansvarig": str(id_for_roll(db, "EHT")), "tidsmal_at": "2027-05-01"})
    assert r.status_code == 409, (r.status_code, r.text[:200])
    assert rader(db, "SELECT COUNT(*) FROM arende_deltagare WHERE arende_id = ?", (aid,)) == 1
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 1
    # Ett vanligt ärende (inte elevärende) kan avslutas med en öppen uppgift. Den går sedan inte att markera.
    # Det sköts av registratorn, inte av elevhälsoteamet.
    client.cookies.clear()
    logga_in(client, "ADMIN")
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
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    r = client.post(UPPGIFT_VAG.format(aid=aid), headers=cid(client),
                    data={"text": "Granska", "ansvarig": str(id_for_roll(db, "REVISOR")), "tidsmal_at": "2027-05-01"})
    assert r.status_code == 400, (r.status_code, r.text[:200])
    assert "Revisorn" in r.json().get("detail", r.text)
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 0


def test_avslutsanteckningen_sparas_i_arendet_inte_i_loggen(env):
    """Avslutsanteckningen för ett elevärende sparas i ärendet och visas där. Den står inte i loggen, som revisorn
    kan exportera (juridisk granskning 2026-10-21)."""
    client, db = env
    aid = _avslutat_arende_med_deltagare(client, db)
    text = "Utrett med samtal, åtgärder vidtagna och uppföljda."
    assert rader(db, "SELECT avslut_anteckning FROM arende WHERE id = ?", (aid,)) == text
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende' AND rad_id = ? AND efter LIKE ?",
                 (str(aid), "%åtgärder vidtagna%")) == 0
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    assert text in client.get(f"/eht/arenden/{aid}").text
    client.cookies.clear()
    logga_in(client, "REVISOR")
    export = client.get("/api/logg/export")
    assert export.status_code == 200 and "åtgärder vidtagna" not in export.text
    assert "åtgärder vidtagna" not in client.get(f"/arenden/{aid}").text


def test_revisorn_ser_inte_dolda_falt(env):
    """Säkerhetsgranskningen 2026-10-21: ett fält som är dolt i diariet (sekretess_falt) visas som [sekretess] för
    revisorn, både på handlingssidan och i sok.csv. Registratorn ser det som förut."""
    import json
    import sqlite3
    client, db = env
    c = sqlite3.connect(db)
    try:
        hid, avs = c.execute("SELECT id, avsandare FROM handling WHERE avsandare IS NOT NULL AND avsandare != '' "
                             "AND makulerad_at IS NULL AND gallrad_at IS NULL ORDER BY id LIMIT 1").fetchone()
    finally:
        c.close()
    logga_in(client, "ADMIN")
    r = client.post(f"/api/handlingar/{hid}", headers=cid(client), data={"sekretess_falt": "avsandare"})
    falt = json.loads(rader(db, "SELECT sekretess_falt FROM handling WHERE id = ?", (hid,)) or "[]")
    assert "avsandare" in falt, (r.status_code, r.text[:200], falt)
    assert rader(db, "SELECT avsandare FROM handling WHERE id = ?", (hid,)) == avs, "Bara markeringen ändrades"
    avs = avs.split("<")[0].strip()  # namnet (e-postadressen står HTML-kodad på sidan)
    assert avs in client.get(f"/handlingar/{hid}").text, "Registratorn ser avsändaren"
    client.cookies.clear()
    logga_in(client, "REVISOR")
    sida = client.get(f"/handlingar/{hid}")
    assert sida.status_code == 200 and avs not in sida.text and "[sekretess]" in sida.text
    csv = client.get("/sok.csv", params={"q": ""})
    assert csv.status_code == 200 and avs not in csv.text
    for vag in ("/sok", "/bladdra"):
        assert avs not in client.get(vag, params={"q": ""}).text, vag
