"""Uppgifter först när någon har tagit elevärendet (användaren 2026-10-24): "det är lätt hänt att någon fyller i olika
uppgifter för att förbereda, sedan tar någon annan ärendet och då läggs föreslagna uppgifter till och det blir
dubletter eller felaktigt. jag föreslår att man inte ska kunna lägga till uppgifter direkt utan först efter att
uppgiftslistan har skapats efter att någon har tagit tag i ärendet." Allt via HTTP (AGENTS.md T1)."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401
from test_eht_anmal import _skicka, falsk_ai, nollstall  # noqa: E402,F401


def _uppgift(client, aid, ansvarig):
    return client.post(f"/api/arenden/{aid}/uppgift", data={"text": "Ringa hem", "ansvarig": str(ansvarig),
                                                           "tidsmal_at": "2027-06-01"}, headers=cid(client))


def test_ingen_uppgift_for_hand_innan_nagon_tagit_arendet(env, monkeypatch):
    client, db = env
    falsk_ai(monkeypatch)
    aid = _skicka(client, db)  # en anmälan på webben: ett elevärende utan ansvarig och utan uppgifter
    logga_in(client, "EHT")
    eva = id_for_roll(db, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    sek = s.find(id="uppgifter")
    assert not sek.find(id="lagg-till-uppgift"), "ingen Lägg till en uppgift innan någon har tagit ärendet"
    assert "när någon tar ärendet" in sek.find(id="uppgifter-vantar").get_text()
    r = _uppgift(client, aid, eva)
    assert r.status_code == 409 and "Ingen har tagit ärendet" in r.text
    assert rader(db, "SELECT count(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 0

    # Någon tar ärendet: typens uppgifter kommer, och sedan går det att lägga till fler.
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    mall = rader(db, "SELECT count(*) FROM arende_uppgift WHERE arende_id = ?", (aid,))
    assert mall > 0
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s.find(id="uppgifter").find(id="lagg-till-uppgift")
    assert _uppgift(client, aid, eva).status_code == 200
    assert rader(db, "SELECT count(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == mall + 1


def test_att_satta_ansvarig_ger_uppgiftslistan(env, monkeypatch):
    """Byt ansvarig på ett ärende som ingen har tagit: den som sätts får typens uppgifter, som med Jag tar ärendet.
    En gång: att byta igen lägger inte till dem en gång till."""
    client, db = env
    falsk_ai(monkeypatch)
    aid = _skicka(client, db)
    logga_in(client, "EHT")
    eva, bo = id_for_roll(db, "EHT"), id_for_roll(db, "BESLUTSFATTARE")
    r = client.post(f"/api/arenden/{aid}/tilldela", data={"tilldelad_id": str(eva)}, headers=cid(client))
    assert r.status_code in (200, 204), r.text[:200]
    mall = rader(db, "SELECT count(*) FROM arende_uppgift WHERE arende_id = ?", (aid,))
    assert mall > 0 and rader(db, "SELECT count(*) FROM arende_uppgift WHERE arende_id = ? AND ansvarig = ?",
                              (aid, eva)) > 0
    assert client.post(f"/api/arenden/{aid}/tilldela", data={"tilldelad_id": str(bo)},
                       headers=cid(client)).status_code in (200, 204)
    assert rader(db, "SELECT count(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == mall, "inga dubbletter"


def test_revisorn_kan_inte_lagga_till_uppgifter(env, monkeypatch):
    """Negativ roll (AGENTS.md T3)."""
    client, db = env
    falsk_ai(monkeypatch)
    aid = _skicka(client, db)
    logga_in(client, "REVISOR")
    # 404, inte 403, sedan 2026-10-25 (K4): revisorn får inte ens veta att elevärendet finns.
    assert _uppgift(client, aid, id_for_roll(db, "EHT")).status_code == 404
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND text = 'Ringa hem'", (aid,)) == 0
