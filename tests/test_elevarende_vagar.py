"""Tester för de två vägarna i elevärendemodulen: tilldelning av ärende och markering av uppgift som gjord
(beslut: docs/plan/2026-10-21_elevarende.md, P0.5 och P0.6).

Förutsättningarna kommer från tests/test_elevarende_p0.py: samma fixturer, samma hjälpare, samma idiom.
Testerna går genom hela vägen: från sidan, in i databasen, och tillbaka till sidan.
"""
import os
import sqlite3
import sys
from urllib.parse import unquote

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(__file__))
from seed_demo import ANVANDARE, seed_kopia  # noqa: E402

KOD = {roll: (namn, kod) for namn, roll, kod, _ in ANVANDARE}
TILLDELA_VAG = "/api/arenden/{aid}/tilldela"
UPPGIFT_VAG = "/api/arenden/{aid}/uppgift"
KLAR_VAG = "/api/arenden/{aid}/uppgift/{uid}/klar"


@pytest.fixture
def env(tmp_path, monkeypatch, seedmall):
    # Testerna får aldrig nå den riktiga AI-modellen (en plats på :8080).
    monkeypatch.setenv("LOCAL_LLM_URL", "http://127.0.0.1:9")
    db = seed_kopia(str(tmp_path), seedmall)
    from diarium.api import app
    return TestClient(app), db


def logga_in(client, roll):
    namn, kod = KOD[roll]
    r = client.post("/inlogg", data={"namn": namn, "token": kod}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client


def rader(db, sql, parametrar=()):
    """En fråga, en cell: första kolumnen på första raden."""
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, parametrar).fetchone()[0]
    finally:
        c.close()


def radlista(db, sql, parametrar=()):
    """Flera rader, som listor."""
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, parametrar).fetchall()
    finally:
        c.close()


def cid(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def id_for_roll(db, roll):
    return rader(db, "SELECT id FROM anvandare WHERE roll = ? AND aktiv = 1 ORDER BY id LIMIT 1", (roll,))


def skapa_elevarende(client):
    """Ett elevärende (ELEVHALSA, utan fasta uppgifter, se UPPGIFTSMALLAR i service.py) via den riktiga vägen. Returnerar dess id."""
    r = client.post("/api/arenden", data={"rubrik": "Elevärende – åk 4B", "typ": "ELEVHALSA"},
                    headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:300])
    return r.json()["id"]


def lagg_uppgift_vagen(client, db, aid, text, ansvarig_id, tidsmal_at):
    """Lägger till en uppgift genom vägen (ingen SQL). Returnerar uppgiftens id."""
    r = client.post(UPPGIFT_VAG.format(aid=aid),
                    data={"text": text, "ansvarig": str(ansvarig_id), "tidsmal_at": tidsmal_at},
                    headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:300])
    return rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? ORDER BY id DESC LIMIT 1", (aid,))


# ---------------------------------------------------------------- tilldelning



def _uppgiftsrad(sida, text):
    """Raden för uppgiften i uppgiftstabellen på EHT-sidan (det användaren ser), eller None."""
    tabell = BeautifulSoup(sida, "html.parser").find(id="eht-uppgifter")
    return next((tr for tr in (tabell.find_all("tr") if tabell else []) if text in tr.get_text()), None)

def test_v01_fel_datum_gav_400_och_sparade_inte(env):
    """Ett datum som inte är ÅÅÅÅ-MM-DD ska ge 400, peka ut fältet, och inte spara något."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    bo = id_for_roll(db, "BESLUTSFATTARE")
    fore = rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,))  # den som skapade det (E7)
    r = client.post(TILLDELA_VAG.format(aid=aid), data={"tilldelad_id": str(bo), "tidsmal_at": "2027-05-01x"},
                    headers=cid(client))
    assert r.status_code == 400, (r.status_code, r.text[:200])
    assert r.headers.get("X-Fel-Falt") == "tidsmal_at", r.headers.get("X-Fel-Falt")
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) == fore, \
        "Ett fel datum får inte spara ansvarig"
    assert rader(db, "SELECT tidsmal_at FROM arende WHERE id = ?", (aid,)) is None


def test_v02_revisor_far_inte_vara_ansvarig(env):
    """Revisorn är utomstående och får inte ansvara för ett ärende: 400, och inget sparas."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    rut = id_for_roll(db, "REVISOR")
    fore = rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,))  # den som skapade det (E7)
    r = client.post(TILLDELA_VAG.format(aid=aid), data={"tilldelad_id": str(rut), "tidsmal_at": "2027-05-01"},
                    headers=cid(client))
    assert r.status_code == 400, (r.status_code, r.text[:200])
    assert r.headers.get("X-Fel-Falt") == "tilldelad_id", r.headers.get("X-Fel-Falt")
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) == fore


def test_v03_revisor_poster_inte_alls(env):
    """Revisorn får inte skriva i diariet: nekad på båda vägarna.
    Sedan 2026-10-25 (K4) är svaret 404 i stället för 403: revisorn får inte ens veta att elevärendet finns."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    uid = lagg_uppgift_vagen(client, db, aid, "Prata med klassen", id_for_roll(db, "EHT"), "2027-05-01")
    client.cookies.clear()
    logga_in(client, "REVISOR")
    r = client.post(TILLDELA_VAG.format(aid=aid), data={"tilldelad_id": str(id_for_roll(db, "EHT")),
                                                        "tidsmal_at": "2027-05-01"}, headers=cid(client))
    assert r.status_code == 404, (r.status_code, r.text[:200])
    r = client.post(KLAR_VAG.format(aid=aid, uid=uid), headers=cid(client))
    assert r.status_code == 404, (r.status_code, r.text[:200])
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is None


def test_v04_uppgift_i_annat_arende_gav_404(env):
    """En uppgift som hör till ett annat ärende får inte göras klar: 404, och uppgiften står kvar."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    annat = skapa_elevarende(client)
    uid = lagg_uppgift_vagen(client, db, aid, "Prata med klassen", id_for_roll(db, "EHT"), "2027-05-01")
    r = client.post(KLAR_VAG.format(aid=annat, uid=uid), headers=cid(client))
    assert r.status_code == 404, (r.status_code, r.text[:200])
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is None


def test_v05_uppgift_klar_tva_ganger_gav_409(env):
    """En uppgift som redan är gjord går inte att markera igen: 409 med svensk text."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    uid = lagg_uppgift_vagen(client, db, aid, "Prata med klassen", id_for_roll(db, "EHT"), "2027-05-01")
    r = client.post(KLAR_VAG.format(aid=aid, uid=uid), headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    r = client.post(KLAR_VAG.format(aid=aid, uid=uid), headers=cid(client))
    assert r.status_code == 409, (r.status_code, r.text[:200])
    assert "redan gjord" in r.text, r.text[:200]


def test_v06_tom_ansvarig_tar_bort_ansvarig(env):
    """Ett tomt val i formuläret tar bort ansvarigen (NULL) och tidsmålet."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    bo = id_for_roll(db, "BESLUTSFATTARE")
    r = client.post(TILLDELA_VAG.format(aid=aid), data={"tilldelad_id": str(bo), "tidsmal_at": "2027-05-01"},
                    headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) == bo
    r = client.post(TILLDELA_VAG.format(aid=aid), data={"tilldelad_id": "", "tidsmal_at": ""},
                    headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) is None, \
        "Ansvarigen ska tas bort när valet är tomt"
    assert rader(db, "SELECT tidsmal_at FROM arende WHERE id = ?", (aid,)) is None


def test_v07_kvittot_stammer_i_svarshuvudet(env):
    """Efter varje väg ska kvittot stämma: det är det KlartMiddleware sätter i X-Klart."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    bo = id_for_roll(db, "BESLUTSFATTARE")
    r = client.post(TILLDELA_VAG.format(aid=aid), data={"tilldelad_id": str(bo), "tidsmal_at": "2027-05-01"},
                    headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert unquote(r.headers["X-Klart"]) == "Klart. Ansvarig och tidsmål är sparade."
    uid = lagg_uppgift_vagen(client, db, aid, "Prata med klassen", id_for_roll(db, "EHT"), "2027-05-01")
    r = client.post(KLAR_VAG.format(aid=aid, uid=uid), headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert unquote(r.headers["X-Klart"]) == "Klart. Uppgiften är markerad som gjord."


def test_v08_sidan_visar_markera_som_gjord_bara_for_oppen_uppgift(env):
    """På ärendesidan ska en öppen uppgift ha knappen "Markera som gjord" på sin rad, och en gjord uppgift inte ha den,
    utan märket Gjord."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    uid = lagg_uppgift_vagen(client, db, aid, "Prata med klassen", id_for_roll(db, "EHT"), "2027-05-01")
    sida = client.get(f"/eht/arenden/{aid}", follow_redirects=False)
    assert sida.status_code == 200
    rad = _uppgiftsrad(sida.text, "Prata med klassen")
    assert rad is not None and "Markera som gjord" in rad.get_text(), "En öppen uppgift ska ha knappen Markera som gjord"
    r = client.post(KLAR_VAG.format(aid=aid, uid=uid), headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    sida = client.get(f"/eht/arenden/{aid}", follow_redirects=False)
    assert sida.status_code == 200
    rad = _uppgiftsrad(sida.text, "Prata med klassen")
    assert rad is not None and "Markera som gjord" not in rad.get_text(), "En gjord uppgift ska inte ha knappen Markera som gjord"
    assert "Gjord" in rad.get_text()


def test_v09_sidan_visar_ansvarig_och_tidsmal(env):
    """Ansvarig och tidsmål ska synas på ärendesidan när de är satta."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    bo = id_for_roll(db, "BESLUTSFATTARE")
    r = client.post(TILLDELA_VAG.format(aid=aid), data={"tilldelad_id": str(bo), "tidsmal_at": "2027-05-01"},
                    headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    sida = client.get(f"/eht/arenden/{aid}", follow_redirects=False)
    assert sida.status_code == 200
    assert "Ansvarig" in sida.text
    assert KOD["BESLUTSFATTARE"][0] in sida.text, "Den ansvariges namn ska syns på ärandesidan"
    assert "2027-05-01" in sida.text, "Tidsmålet ska syns på ärendesidan"


def test_v10_andringarna_loggas_i_revisionsloggen_utan_namn(env):
    """R10: varje ändring skriver en rad i revisionsloggen (atgard, tabell, rad-id, fore/efter som JSON,
    kanal, aktör), och inga namn får stå i raden."""
    import json
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    bo = id_for_roll(db, "BESLUTSFATTARE")
    r = client.post(TILLDELA_VAG.format(aid=aid), data={"tilldelad_id": str(bo), "tidsmal_at": "2027-05-01"},
                    headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    uid = lagg_uppgift_vagen(client, db, aid, "Prata med klassen", id_for_roll(db, "EHT"), "2027-05-01")
    r = client.post(KLAR_VAG.format(aid=aid, uid=uid), headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])

    loggar = radlista(db, "SELECT atgard, tabell, rad_id, fore, efter, kanal, aktor_id FROM audit_logg "
                          "WHERE atgard = 'UPDATE' AND ((tabell = 'arende' AND rad_id = ?) "
                          "OR (tabell = 'arende_uppgift' AND rad_id = ?)) ORDER BY id", (str(aid), str(uid)))
    # Ändrat medvetet (säkerhetsgranskningen pass 03): att skaparen blir ansvarig när ärendet skapas loggas nu också,
    # så det är tre rader. Kraven på varje rad är desamma.
    assert len(loggar) == 3, loggar
    skapad, tilldela, klar = loggar
    assert skapad[1] == "arende" and json.loads(skapad[3]) == {"tilldelad_id": None}
    assert json.loads(skapad[4]) == {"tilldelad_id": id_for_roll(db, "EHT")}
    assert tilldela[1] == "arende" and str(tilldela[2]) == str(aid)
    assert klar[1] == "arende_uppgift" and str(klar[2]) == str(uid)
    for rad in loggar:
        assert rad[5], "varje rad ska ha en kanal"
        assert str(rad[6]) == str(id_for_roll(db, "EHT")), "raden ska peka på den som gjorde ändringen"
        fore = json.loads(rad[3])
        efter = json.loads(rad[4])
        assert isinstance(fore, dict) and isinstance(efter, dict)
    assert json.loads(tilldela[4])["tilldelad_id"] == bo
    assert json.loads(klar[4])["klar_at"], "efter ska säga när uppgiften blev gjord"
    # Inga namn i revisionsloggen (R2 och R10).
    namn = [a[0] for a in ANVANDARE]
    texter = " ".join(str(x) for rad in loggar for x in rad)
    for n in namn:
        assert n not in texter, f"namnet {n} får inte stå i revisionsloggen"
