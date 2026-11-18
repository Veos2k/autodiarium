"""Ändringar efter användarens svar 2026-11-15 (docs/plan/2026-11-15_huvudmannens_ansvar.md, HB1–HB3).

HB1 Styrelsens bedömning bara där lagen kräver den (kränkning, skollagen 6 kap. 10 a §). HB2 Samma regel för klagomål och
elevärenden: registratorn får föra in styrelsens beslut, rektorn aldrig. HB3 Styrelsen kan se namnet på personalen i en
anmälan om kränkning, men aldrig elevernas. Via HTTP (AGENTS.md T1), med rollerna som inte får (T3).
"""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import json
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import DELTAGARE_VAG, ELEV, cid, env, logga_in, rader  # noqa: E402,F401
from test_eht import byt  # noqa: E402
from test_huvudman_ansvar import SENAST, anmalt_arende, bedom, begar, handlingar, html  # noqa: E402

PERSONAL = "Ola Idrottsson"


def _alla_steg_klara(db, aid):
    c = sqlite3.connect(db)
    with c:  # stegen i utredningen är gjorda (de prövas i test_eht_formular)
        c.execute("UPDATE arende_uppgift SET klar_at = '2026-10-21T08:00:00' WHERE arende_id = ? AND klar_at IS NULL", (aid,))
    c.close()


def _avsluta(client, db, aid):
    _alla_steg_klara(db, aid)
    byt(client, "BESLUTSFATTARE")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Utrett och åtgärdat, uppföljt."}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]


def _franvaroanmalan(client, db):
    """Ett frånvaroärende som rektorn har anmält till huvudmannen (skollagen 7 kap. 19 a §). Anmälan görs med samma
    funktion som rektorns formulär Anmäl till huvudmannen använder (eht.till_huvudmannen)."""
    byt(client, "EHT")
    r = client.post("/api/arenden", data={"typ": "FRANVARO", "rubrik": "Frånvaro, åk 8"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    os.environ["DIARIUM_DB"] = db
    from diarium import eht
    from diarium.db import connect
    conn = connect(db)
    try:
        rektor = dict(conn.execute("SELECT * FROM anvandare WHERE roll = 'BESLUTSFATTARE' LIMIT 1").fetchone())
        rid, _ = eht.till_huvudmannen(conn, rektor, eht._arende(conn, aid), "FRANVARO", {"omfattning": "Över 20 procent"})
    finally:
        conn.close()
    return aid, rid


def _att_gora(client, nr):
    att = html(client, "/huvudman").find(id="att-gora")
    return " ".join(li.get_text(" ", strip=True) for li in (att.select("li") if att else []) if nr in li.get_text())


def _nr(db, aid):
    return rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))


# --- HB1 -----------------------------------------------------------------------------------------------------------
def test_bedoma_bara_for_krankning(env, klagomal_ai):
    client, db = env
    kaid, krid = anmalt_arende(client, db)
    faid, frid = _franvaroanmalan(client, db)
    _avsluta(client, db, kaid)
    _avsluta(client, db, faid)
    byt(client, "HUVUDMAN")
    assert "skriv din bedömning" in _att_gora(client, _nr(db, kaid)).lower(), "kränkning: styrelsen ska utreda (6 kap. 10 a §)"
    fr = _att_gora(client, _nr(db, faid))
    assert "Läs anmälan" in fr and "bedömning" not in fr.lower(), fr
    # Läst: inget kvar för frånvaron. Styrelsen kan ändå skriva en bedömning om den vill.
    assert client.post(f"/api/huvudman/{frid}/last", headers=cid(client)).status_code == 204
    assert _att_gora(client, _nr(db, faid)) == ""
    assert html(client, f"/huvudman/{frid}").select_one("form#huvudman-bedomning")


# --- HB2 -----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("roll", ["ADMIN", "SYSADMIN"])
def test_registratorn_for_in_styrelsens_beslut(env, klagomal_ai, roll):
    client, db = env
    aid, rid = anmalt_arende(client, db)
    byt(client, roll)
    s = html(client, f"/huvudman/{rid}")
    assert s.select_one("form#huvudman-begaran") and s.select_one("form#huvudman-bedomning")
    assert not s.select_one("form#visa-personal"), "Visa namnet är styrelsens (HB3)"
    # Registratorn skriver med namn: rektorn ser namnet, styrelsen ser aliaset (R7).
    r = begar(client, rid, text=f"Styrelsen frågar: hur mår {ELEV} nu?")
    assert r.status_code == 200, r.text[:300]
    byt(client, "HUVUDMAN")
    upp = html(client, f"/huvudman/{rid}").select_one("#uppfoljning").get_text(" ", strip=True)
    assert ELEV not in upp and "Vaskadotter" not in upp and "hur mår" in upp
    byt(client, "BESLUTSFATTARE")
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'SVAR_HUVUDMAN'", (aid,))
    assert ELEV in html(client, f"/eht/arenden/{aid}/uppgifter/{uid}").select_one("#huvudmannens-fraga").get_text()
    # Loggen visar vem som förde in det.
    c = sqlite3.connect(db)
    vem = c.execute("SELECT aktor_id FROM audit_logg WHERE tabell = 'huvudman_steg' ORDER BY id DESC LIMIT 1").fetchone()[0]
    roll_db = c.execute("SELECT roll FROM anvandare WHERE id = ?", (int(vem),)).fetchone()[0]
    c.close()
    assert roll_db in ("ADMIN", "SYSADMIN")


def test_rektorn_gor_aldrig_styrelsens_steg(env, klagomal_ai):
    client, db = env
    aid, rid = anmalt_arende(client, db)
    byt(client, "BESLUTSFATTARE")
    assert client.get(f"/huvudman/{rid}").status_code == 403
    assert client.get("/huvudman").status_code == 403
    assert begar(client, rid).status_code == 403
    assert bedom(client, rid, bedomning="RACKER", beslutsform="SAMMANTRADE").status_code == 403
    att = html(client, "/").find(id="att-gora")
    assert not (att and att.select_one('a[href="/huvudman"]'))


def test_bedomning_inford_av_registratorn_ar_en_handling(env, klagomal_ai):
    client, db = env
    aid, rid = anmalt_arende(client, db)
    _avsluta(client, db, aid)
    byt(client, "ADMIN")
    # Idag: en punkt som leder till styrelsens Att göra, där beslutet förs in (HB2: ingen handling läggs in för hand).
    att = html(client, "/").find(id="att-gora")
    lank = att and att.select_one('a[href="/huvudman"]')
    assert lank and "styrelsen" in lank.get_text().lower(), att and att.get_text(" ", strip=True)
    assert "steg att göra" in lank.get_text(), "inte bara beslut: också till exempel att kvittera ett klagomål"
    assert html(client, "/huvudman").find(id="att-gora")
    r = bedom(client, rid, bedomning="RACKER", beslutsform="SAMMANTRADE", protokoll="2026-11-20 § 3")
    assert r.status_code == 200, r.text[:300]
    assert "Huvudmans bedömning" in handlingar(db, aid)
    byt(client, "HUVUDMAN")
    assert "skriv din bedömning" not in _att_gora(client, _nr(db, aid)).lower()
    byt(client, "ADMIN")
    att = html(client, "/").find(id="att-gora")
    assert not (att and att.select_one('a[href="/huvudman"]')), "inget kvar att föra in"


# --- HB3 -----------------------------------------------------------------------------------------------------------
def _med_personal(client, db):
    aid, rid = anmalt_arende(client, db)
    byt(client, "EHT")
    r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "PERSONAL", "namn": PERSONAL, "enhet": "Idrott"},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    return aid, rid


def visa(client, rid, skal="Styrelsen behöver veta vem det gäller för att kunna vidta åtgärder som arbetsgivare."):
    return client.post(f"/api/huvudman/{rid}/visa-personal", data={"skal": skal}, headers=cid(client))


def test_styrelsen_ser_personalens_namn_men_inte_elevens(env, klagomal_ai):
    client, db = env
    aid, rid = _med_personal(client, db)
    byt(client, "HUVUDMAN")
    s = html(client, f"/huvudman/{rid}")
    assert s.select_one("form#visa-personal"), "knappen ska finnas när någon i personalen är med i ärendet"
    assert PERSONAL not in s.get_text()
    r = visa(client, rid, skal="")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "skal"
    r = visa(client, rid)
    assert r.status_code == 200, r.text[:300]
    assert PERSONAL in r.text and ELEV not in r.text and "Vaskadotter" not in r.text
    # Svaret visas där det hamnar: sidan får inte laddas om (app.js), då syns namnet aldrig (genomgången 2026-11-15).
    assert r.headers.get("X-Ingen-Omladdning") == "1"
    # Loggen: att namnet visades och varför, men inte namnet.
    c = sqlite3.connect(db)
    rad = c.execute("SELECT efter FROM audit_logg WHERE tabell = 'huvudman_anmalan' AND rad_id = ? AND atgard = 'READ' "
                    "ORDER BY id DESC LIMIT 1", (str(rid),)).fetchone()
    c.close()
    assert rad and "arbetsgivare" in rad[0] and PERSONAL not in rad[0] and "Idrottsson" not in rad[0]


def test_visa_personal_utan_personal_i_arendet(env, klagomal_ai):
    client, db = env
    aid, rid = anmalt_arende(client, db)
    byt(client, "HUVUDMAN")
    assert not html(client, f"/huvudman/{rid}").select_one("form#visa-personal")
    assert visa(client, rid).status_code == 409


@pytest.mark.parametrize("roll", ["ADMIN", "BESLUTSFATTARE", "REVISOR", "EHT"])
def test_visa_personal_bara_styrelsen(env, klagomal_ai, roll):
    client, db = env
    aid, rid = _med_personal(client, db)
    byt(client, roll)
    assert visa(client, rid).status_code == 403
