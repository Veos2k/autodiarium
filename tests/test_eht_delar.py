"""Elevernas del i det som hände (användaren 2026-11-02, ärende 2026-0021).

Anmälaren valde två elever i 8A som knuffade en elev i 7A. Diariet visste inte vilka som var utsatta: varje vald elev
fick ett eget ärende som om hen var den utsatta, och "Vilka är inblandade?" visade en ensam kryssruta. Nu:

- Vid varje vald person väljer anmälaren delen: utsatt, utsatte någon, eller såg det eller var med.
- Bara den utsatta eleven får ett eget ärende. De andra står med i ärendet med sin del.
- "Vilka är inblandade?" visar alla i händelsen med sin del, och delen ändras under Deltagare på ärendets sida.

Allt via HTTP (AGENTS.md T1), med fel roll (T3), avgränsat till sin del av sidan (T4). AI-stödet och e-posten är falska.
"""
import os
import re
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht_anmal import ANMALAN, falsk_ai  # noqa: E402
from anmal_hjalp import falsk_post  # noqa: E402

KNUFF = {**ANMALAN, "allvar": "ALLVARLIG",
         "vad": "Två elever knuffade en elev i 7A mot ett skåp och kallade henne fula ord på rasten."}


@pytest.fixture(autouse=True)
def mejl(monkeypatch):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    return falsk_post(monkeypatch)


def _lank(mejl):
    return re.search(r"/anmal/bekrafta/[\w-]+", mejl[-1][2]).group(0)


def _tva_elever(db):
    import sqlite3
    return [r[0] for r in sqlite3.connect(db).execute(
        "SELECT id FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND namn NOT LIKE 'Vera%' ORDER BY id LIMIT 2")]


def _handelse(db, aid):
    import sqlite3
    return sqlite3.connect(db).execute(
        "SELECT d.arende_id, d.person_id, d.del_roll FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id "
        "WHERE COALESCE(a.handelse_id, a.id) = (SELECT COALESCE(handelse_id, id) FROM arende WHERE id = ?) "
        "AND d.roll = 'ELEV' ORDER BY d.id", (aid,)).fetchall()


def _skicka(client, db, mejl, data, valda):
    client.post("/anmal", data=data)
    lank = _lank(mejl)
    r = client.post(lank, data={**data, "person_id": [str(i) for i, _ in valda], **{f"del-{i}": d for i, d in valda}})
    assert r.status_code == 200, r.text[:300]
    nr = BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text()
    return rader(db, "SELECT id FROM arende WHERE arende_nr = ?", (nr,))


def test_elever_som_utsatte_nagon_far_inget_eget_arende(env, mejl, monkeypatch):
    client, db = env
    falsk_ai(monkeypatch)
    a, b = _tva_elever(db)
    aid = _skicka(client, db, mejl, KNUFF, [(a, "UTOVARE"), (b, "UTOVARE")])
    assert _handelse(db, aid) == [(aid, a, "UTOVARE"), (aid, b, "UTOVARE")], "ett ärende, båda med sin del"
    assert rader(db, "SELECT COUNT(*) FROM arende WHERE handelse_id = ?", (aid,)) == 0
    assert not re.search(r", \d", rader(db, "SELECT rubrik FROM arende WHERE id = ?", (aid,))), \
        "rubriken får inte de andra elevernas klass"
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert "Den utsatta eleven är inte med i ärendet än" in s.find(id="ingen-elev").get_text()
    assert not s.find(id="dela"), "inga elever att dela upp"
    # Formuläret: alla inblandade med sin del, inga kryssrutor, och var man ändrar.
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,))
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}/uppgifter/{uid}").text, "html.parser")
    inbl = s.find(id="inblandade-inblandade")
    assert not inbl.select("input[type=checkbox]")
    assert [x.get_text() for x in inbl.select(".del-bricka")] == ["Utsatte någon", "Utsatte någon"]
    assert inbl.find("a", href=f"/eht/arenden/{aid}#deltagare") and inbl.select_one(".inblandade-varning")


def test_den_utsatta_far_arendet_och_de_andra_star_med(env, mejl, monkeypatch):
    client, db = env
    falsk_ai(monkeypatch)
    a, b = _tva_elever(db)
    aid = _skicka(client, db, mejl, KNUFF, [(b, "UTOVARE"), (a, "UTSATT")])
    assert sorted(_handelse(db, aid)) == sorted([(aid, a, "UTSATT"), (aid, b, "UTOVARE")])
    # En elev till som var utsatt: ett eget ärende i samma händelse. En som såg det: i det här ärendet.
    import sqlite3
    c, d = [r[0] for r in sqlite3.connect(db).execute(
        "SELECT id FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND id NOT IN (?, ?) ORDER BY id LIMIT 2", (a, b))]
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    vag = f"/api/eht/arenden/{aid}/deltagare-person"
    assert client.post(vag, data={"person_id": c, "del_roll": "ANNAN"}, headers=cid(client)).status_code == 200
    r = client.post(vag, data={"person_id": d, "del_roll": "UTSATT"}, headers=cid(client))
    assert r.status_code == 200 and r.json()["arende_id"] != aid
    assert (aid, c, "ANNAN") in _handelse(db, aid) and (r.json()["arende_id"], d, "UTSATT") in _handelse(db, aid)
    assert client.post(vag, data={"person_id": c, "del_roll": "FEL"}, headers=cid(client)).status_code == 400
    # Den andra elevens ärende visar också alla inblandade i händelsen.
    eget = r.json()["arende_id"]
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (eget,))
    inbl = BeautifulSoup(client.get(f"/eht/arenden/{eget}/uppgifter/{uid}").text, "html.parser").find(id="inblandade-inblandade")
    assert sorted(x.get_text() for x in inbl.select(".del-bricka")) == sorted(["Utsatt", "Utsatt", "Utsatte någon",
                                                                           "Såg det eller var med"])


def test_delen_andras_pa_arendets_sida(env, mejl, monkeypatch):
    client, db = env
    falsk_ai(monkeypatch)
    a, b = _tva_elever(db)
    aid = _skicka(client, db, mejl, KNUFF, [(a, "UTSATT"), (b, "UTSATT")])
    eget = [x for x, _, _ in _handelse(db, aid) if x != aid][0]
    did = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ? AND person_id = ?", (eget, b))
    vag = f"/api/eht/arenden/{eget}/deltagare/{did}/del"
    logga_in(client, "REVISOR")
    assert client.post(vag, data={"del_roll": "UTOVARE"}, headers=cid(client)).status_code == 403, "fel roll"
    client.cookies.clear()
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{eget}").text, "html.parser")
    val = s.find(id="eht-deltagare").find("form", attrs={"hx-post": vag})
    assert val["hx-trigger"] == "change" and val.find("option", selected=True)["value"] == "UTSATT"
    assert client.post(vag, data={"del_roll": "UTOVARE"}, headers=cid(client)).status_code == 204
    assert rader(db, "SELECT del_roll FROM arende_deltagare WHERE id = ?", (did,)) == "UTOVARE"
    assert client.post(vag, data={"del_roll": "NAGOT"}, headers=cid(client)).status_code == 400
    assert client.post(f"/api/eht/arenden/{eget}/deltagare/999999/del", data={"del_roll": "ANNAN"},
                       headers=cid(client)).status_code == 404
    assert "UTOVARE" in str(rader(db, "SELECT efter FROM audit_logg WHERE tabell = 'arende_deltagare' AND atgard = 'UPDATE' "
                                     "AND rad_id = ? ORDER BY id DESC LIMIT 1", (str(did),))), "ändringen loggas"
