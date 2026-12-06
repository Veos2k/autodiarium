"""Frågorna till anmälaren följs upp snabbt och hindrar aldrig arbetet (användaren 2026-11-03):
påminnelse efter 1 arbetsdag, enstaka till EHT efter 2 arbetsdagar, svar efter gjort steg markerar steget,
svar efter avslutet diarieförs i det avslutade ärendet. Via HTTP (AGENTS.md T1), med fel roll (T3)."""
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_eht_anmal import nollstall  # noqa: E402,F401
from test_eht_komplettera import ANMALAN, _ai, _skicka, mejl  # noqa: E402,F401
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401

SE = ZoneInfo("Europe/Stockholm")
MAN = datetime(2026, 11, 2, 8, 0, tzinfo=SE)


def _lankar(mejl):
    return [re.search(r"/komplettera/[\w-]+", m[2]).group(0) for m in mejl if "/komplettera/" in m[2]]


def _conn(db):
    from diarium.db import connect
    return connect(db)


def test_paminnelse_och_svar_efter_gjort_steg(env, monkeypatch, mejl):
    """Påminnelse efter 1 arbetsdag med ny länk, och svar efter ett gjort steg markerar steget med T3-rollkontroll."""
    from diarium import eht_komplettera as K
    client, db = env
    _ai(monkeypatch)
    aid = _skicka(client, db)
    forsta = _lankar(mejl)[-1]
    with sqlite3.connect(db) as c:
        c.execute("UPDATE anmal_komplettering SET skapad_at = ?, giltig_till = ? WHERE arende_id = ?",
                  (MAN.isoformat(timespec="seconds"), (datetime.now(SE) + timedelta(days=14)).isoformat(timespec="seconds"), aid))
    conn = _conn(db)
    try:
        assert K.paminn_fragor(conn, MAN.replace(hour=16)) == 0
        assert K.paminn_fragor(conn, MAN + timedelta(days=1, hours=2)) == 1
        assert K.paminn_fragor(conn, MAN + timedelta(days=2)) == 0
    finally:
        conn.close()
    till, amne, text = [m for m in mejl if m[1].startswith("Påminnelse")][0]
    assert till == "ola.idrott@skola.se" and "Vera" not in text and "går vidare ändå" in text
    ny = _lankar(mejl)[-1]
    client.cookies.clear()
    assert ny != forsta and client.get(forsta).status_code == 404 and client.get(ny).status_code == 200
    logga_in(client, "EHT")
    s_komp = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").select_one("#komplettering")
    assert "påmind 2026-11-03" in s_komp.get_text() and "Ni kan gå vidare utan svar" in s_komp.get_text()

    # Svar efter att ett steg gjorts markerar steget; bara EHT/rektor får markera sett.
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall IS NOT NULL ORDER BY id LIMIT 1", (aid,))
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET klar_at = '2026-01-01T10:00:00+01:00' WHERE id = ?", (uid,))
    assert not BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").select_one(f"#nytt-underlag-{uid}")
    c2 = client.__class__(client.app)
    assert c2.post(ny, data={"val": "svara", "svar-0": "Det har hänt två gånger förut.", "svar-1": "Ja."}).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_komplettering_efter_steg'") >= 1
    rad = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").select_one(f"#nytt-underlag-{uid}")
    assert rad and "Nytt underlag efter att steget gjordes" in rad.get_text()
    vag = f"/api/eht/arenden/{aid}/uppgifter/{uid}/underlag-sett"
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        assert client.post(vag, headers=cid(client), follow_redirects=False).status_code in (303, 403), roll
    logga_in(client, "EHT")
    oppen = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL ORDER BY id LIMIT 1", (aid,))
    assert client.post(f"/api/eht/arenden/{aid}/uppgifter/{oppen}/underlag-sett", headers=cid(client)).status_code == 409
    assert client.post(vag, headers=cid(client)).status_code == 204
    assert not BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").select_one(f"#nytt-underlag-{uid}")
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) == "2026-01-01T10:00:00+01:00"


def test_enstaka_till_eht_och_svar_efter_avslutet(env, monkeypatch, mejl):
    """Enstaka kränkning går till EHT efter 2 arbetsdagar; svar efter avslutet diarieförs i det avslutade ärendet."""
    from diarium import eht_vanlig
    client, db = env
    _ai(monkeypatch)

    # 1. Enstaka kränkning till EHT efter två arbetsdagar utan svar.
    aid1 = _skicka(client, db, {**ANMALAN, "allvar": "ENSTAKA"})
    conn = _conn(db)
    try:
        assert eht_vanlig.ar_vanlig(conn, aid1) and eht_vanlig.kontrollera(conn, aid1) is None
        with conn:
            conn.execute("UPDATE anmal_komplettering SET skapad_at = ? WHERE arende_id = ?",
                         ((datetime.now(SE) - timedelta(days=7)).isoformat(timespec="seconds"), aid1))
        assert eht_vanlig.kontrollera(conn, aid1) == "TILL_EHT"
        assert not eht_vanlig.ar_vanlig(conn, aid1)
    finally:
        conn.close()
    assert rader(db, "SELECT status FROM anmal_komplettering WHERE arende_id = ?", (aid1,)) == "VANTAR"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan'") >= 1

    # 2. Svar efter avslutet diarieförs i det avslutade ärendet (upprättad av anmälaren), förlänger länken 14 dagar.
    aid2 = _skicka(client, db)
    lank = _lankar(mejl)[-1]
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid2}/ta", headers=cid(client)).status_code == 200
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET klar_at = '2026-01-01T10:00:00+01:00' WHERE arende_id = ?", (aid2,))
        c.execute("UPDATE anmal_komplettering SET giltig_till = ? WHERE arende_id = ?",
                  ((datetime.now(SE) + timedelta(days=1)).isoformat(timespec="seconds"), aid2))
    assert client.post(f"/api/arenden/{aid2}/avsluta", data={"anteckning": "Utrett och åtgärdat, det har upphört."},
                       headers=cid(client)).status_code == 200
    assert rader(db, "SELECT giltig_till FROM anmal_komplettering WHERE arende_id = ?", (aid2,)) > (
        datetime.now(SE) + timedelta(days=13)).isoformat()
    c2 = client.__class__(client.app)
    assert c2.get(lank).status_code == 200
    assert c2.post(lank, data={"val": "svara", "svar-0": "Eleven sa mer i dag.", "svar-1": "Nej."}).status_code == 200
    hid = rader(db, "SELECT handling_id FROM anmal_komplettering WHERE arende_id = ?", (aid2,))
    assert rader(db, "SELECT arende_id FROM handling WHERE id = ?", (hid,)) == aid2
    assert rader(db, "SELECT upprattad_av FROM handling WHERE id = ?", (hid,)) == "Ola Idrott"
    assert rader(db, "SELECT avsandare FROM handling WHERE id = ?", (hid,)) is None
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid2,)) == "AVSLUTAD"
    eva = rader(db, "SELECT id FROM anvandare WHERE roll = 'EHT' ORDER BY id LIMIT 1")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_komplettering_avslutat' AND anvandare_id = ?", (eva,)) == 1
    assert c2.get(lank).status_code == 404
