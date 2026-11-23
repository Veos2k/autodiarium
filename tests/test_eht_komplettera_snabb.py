"""Frågorna till anmälaren följs upp snabbt och hindrar aldrig arbetet (användaren 2026-11-03):

- en påminnelse efter en arbetsdag utan svar, med en ny länk;
- en enstaka kränkning som anmälaren hanterar själv går till elevhälsan efter två arbetsdagar utan svar;
- ett svar som kommer efter att ett steg är gjort markerar steget, och människan ser över det;
- ett svar efter att ärendet avslutats diarieförs i det avslutade ärendet (val A), och den ansvariga får en notis.

Via HTTP (AGENTS.md T1) utom agentens slinga, med fel roll (T3). AI-stödet och e-posten är falska."""
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht_komplettera import ANMALAN, _ai, _skicka, mejl  # noqa: E402,F401
from test_eht_anmal import nollstall  # noqa: E402,F401  (gränsen för anmälningar per timme nollställs per test)

SE = ZoneInfo("Europe/Stockholm")
MAN = datetime(2026, 11, 2, 8, 0, tzinfo=SE)  # en måndag


def _lankar(mejl):
    return [re.search(r"/komplettera/[\w-]+", m[2]).group(0) for m in mejl if "/komplettera/" in m[2]]


def _conn(db):
    from diarium.db import connect
    return connect(db)


def test_paminnelse_efter_en_arbetsdag_med_ny_lank(env, monkeypatch, mejl):
    from diarium import eht_komplettera as K
    client, db = env
    _ai(monkeypatch)
    _skicka(client, db)
    forsta = _lankar(mejl)[-1]
    with sqlite3.connect(db) as c:
        # Ändrat medvetet (2026-11-16): giltig_till räknas från nu i stället för från MAN. Länken prövas med den
        # riktiga klockan, så med MAN + 14 dagar blev testet en tidsinställd bomb: det slutade gälla 2026-11-16.
        c.execute("UPDATE anmal_komplettering SET skapad_at = ?, giltig_till = ?",
                  (MAN.isoformat(timespec="seconds"), (datetime.now(SE) + timedelta(days=14)).isoformat(timespec="seconds")))
    conn = _conn(db)
    try:
        assert K.paminn_fragor(conn, MAN.replace(hour=16)) == 0, "samma dag: ingen påminnelse"
        assert K.paminn_fragor(conn, MAN + timedelta(days=1, hours=2)) == 1
        assert K.paminn_fragor(conn, MAN + timedelta(days=2)) == 0, "bara en påminnelse"
    finally:
        conn.close()
    till, amne, text = [m for m in mejl if m[1].startswith("Påminnelse")][0]
    assert till == "ola.idrott@skola.se" and "Vera" not in text and "går vidare ändå" in text
    ny = _lankar(mejl)[-1]
    client.cookies.clear()
    assert ny != forsta and client.get(forsta).status_code == 404 and client.get(ny).status_code == 200
    logga_in(client, "EHT")
    aid = rader(db, "SELECT arende_id FROM anmal_komplettering")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").select_one("#komplettering")
    assert "påmind 2026-11-03" in s.get_text() and "Ni kan gå vidare utan svar" in s.get_text()


def test_enstaka_krankning_gar_till_elevhalsan_efter_tva_arbetsdagar(env, monkeypatch, mejl):
    from diarium import eht_vanlig
    client, db = env
    _ai(monkeypatch)
    aid = _skicka(client, db, {**ANMALAN, "allvar": "ENSTAKA"})
    conn = _conn(db)
    try:
        assert eht_vanlig.ar_vanlig(conn, aid) and eht_vanlig.kontrollera(conn, aid) is None, "väntar på svaret"
        with conn:
            conn.execute("UPDATE anmal_komplettering SET skapad_at = ?",
                         ((datetime.now(SE) - timedelta(days=7)).isoformat(timespec="seconds"),))
        assert eht_vanlig.kontrollera(conn, aid) == "TILL_EHT"
        assert not eht_vanlig.ar_vanlig(conn, aid)
    finally:
        conn.close()
    assert rader(db, "SELECT status FROM anmal_komplettering") == "VANTAR", "länken gäller ändå; ett sent svar kommer in"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan'") >= 1


def test_svar_efter_ett_gjort_steg_markerar_steget(env, monkeypatch, mejl):
    client, db = env
    _ai(monkeypatch)
    aid = _skicka(client, db)
    lank = _lankar(mejl)[-1]
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall IS NOT NULL ORDER BY id LIMIT 1", (aid,))
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET klar_at = '2026-01-01T10:00:00+01:00' WHERE id = ?", (uid,))
    assert not BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").select_one(f"#nytt-underlag-{uid}")
    c2 = client.__class__(client.app)
    assert c2.post(lank, data={"val": "svara", "svar-0": "Det har hänt två gånger förut.", "svar-1": "Ja."}).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_komplettering_efter_steg'") >= 1
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    rad = s.select_one(f"#nytt-underlag-{uid}")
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
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) == "2026-01-01T10:00:00+01:00", \
        "steget står kvar som gjort"


def test_svar_efter_avslutet_diarifors_i_det_avslutade_arendet(env, monkeypatch, mejl):
    client, db = env
    _ai(monkeypatch)
    aid = _skicka(client, db)
    lank = _lankar(mejl)[-1]
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET klar_at = '2026-01-01T10:00:00+01:00' WHERE arende_id = ?", (aid,))
        c.execute("UPDATE anmal_komplettering SET giltig_till = ?",
                  ((datetime.now(SE) + timedelta(days=1)).isoformat(timespec="seconds"),))
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Utrett och åtgärdat, det har upphört."},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    till = rader(db, "SELECT giltig_till FROM anmal_komplettering")
    assert till > (datetime.now(SE) + timedelta(days=13)).isoformat(), "länken gäller 14 dagar efter avslutet"
    c2 = client.__class__(client.app)
    assert c2.get(lank).status_code == 200
    assert c2.post(lank, data={"val": "svara", "svar-0": "Eleven sa mer i dag.", "svar-1": "Nej."}).status_code == 200
    hid = rader(db, "SELECT handling_id FROM anmal_komplettering")
    assert rader(db, "SELECT arende_id FROM handling WHERE id = ?", (hid,)) == aid
    # Ändrat medvetet (beslut av användaren 2026-11-23): personalens komplettering är UPPRATTAD med upprattad_av = anmälaren.
    assert rader(db, "SELECT upprattad_av FROM handling WHERE id = ?", (hid,)) == "Ola Idrott", "upprättad av anmälaren"
    assert rader(db, "SELECT avsandare FROM handling WHERE id = ?", (hid,)) is None
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "AVSLUTAD", "människan avgör om det öppnas igen"
    eva = rader(db, "SELECT id FROM anvandare WHERE roll = 'EHT' ORDER BY id LIMIT 1")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_komplettering_avslutat' AND anvandare_id = ?", (eva,)) == 1
    assert c2.get(lank).status_code == 404, "bara en gång"
