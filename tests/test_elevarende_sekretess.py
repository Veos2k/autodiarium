"""Sekretess och arv i elevärenden (användaren 2026-11-02, beslut på UX-genomgången).

- Varje handling i ett elevärende har minst OSL 23:2 andra stycket. AI-stödet får lägga till en markering, men bara en
  människa får ta bort en. Ett mer precist skollagrum (23:1, 23:2, 23:3, 25:1) räcker.
- Anmälarens komplettering ärver ärendets process, allmänna status och sekretess, som anmälan.

Formulären och kompletteringen via HTTP (AGENTS.md T1); AI-stödets klassning (agentens slinga) direkt i service.
"""
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht_formular import INFORMERA, nytt_krankningsarende, skicka, uppgift  # noqa: E402
from test_eht_komplettera import _ai, _lank, _skicka, mejl  # noqa: E402,F401

GOLV = "OSL 23:2 st.2"


def _conn(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def _lagrum(db, hid):
    return json.loads(rader(db, "SELECT sekretess_lagrum FROM handling WHERE id = ?", (hid,)) or "[]")


def test_formularet_i_elevarendet_far_sekretess(env):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    hid = rader(db, "SELECT MAX(id) FROM handling WHERE arende_id = ?", (aid,))
    assert _lagrum(db, hid) == [GOLV]


def test_ai_lagger_till_men_bara_en_manniska_tar_bort(env, tmp_path):
    from diarium import service
    from diarium.intake import ingest
    from diarium.store import Store
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    c = _conn(db)
    store = Store(str(tmp_path / "obj"))
    hid = ingest(c, store, b"Samtal med eleven om rasten.", "samtal.txt", "text/plain")
    service.handling_koppla(c, hid, aid)
    assert _lagrum(db, hid) == [GOLV], "kopplad till elevärendet: golvet"
    # AI-stödet klassar utan sekretess: golvet står kvar.
    service.klassa(c, hid, "KLASSA", "ALLMAN", "3.3", "INKOMMEN", "2027-02-01", "Mentor", "Skolan", "Samtal med eleven",
                   sekretess_lagrum=[], aktor=("AI", "AI"))
    assert _lagrum(db, hid) == [GOLV]
    # Ett mer precist skollagrum räcker.
    hid2 = ingest(c, store, b"Journalanteckning.", "journal.txt", "text/plain")
    service.handling_koppla(c, hid2, aid)
    with c:
        c.execute("UPDATE handling SET sekretess_lagrum = NULL WHERE id = ?", (hid2,))
    service.klassa(c, hid2, "KLASSA", "ALLMAN", "3.3", "INKOMMEN", "2027-02-01", "Skolsköterskan", "Skolan",
                   "Journalanteckning", sekretess_lagrum=["OSL 25:1"], aktor=("AI", "AI"))
    assert _lagrum(db, hid2) == ["OSL 25:1"]
    # En människa tar bort markeringen (med skäl och AI-stödets kontroll): då lägger inget tillbaka den.
    uid = str(rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1"))
    kid = service.sekretess_kontroll_skapa(c, hid, uid, [], [], "Allmänt samtal utan känsliga uppgifter.",
                                           {"instammer": None, "kommentar": ""})["id"]
    service.handling_andra(c, hid, {"sekretess_lagrum": []}, aktor=("ANVANDARE", uid), sekretess_kontroll_id=kid)
    assert _lagrum(db, hid) == []
    assert service.sekretess_golv(c, hid) is False
    service.handling_koppla(c, hid, aid)
    assert _lagrum(db, hid) == [], "människans val står"
    # Ett vanligt ärende i diariet får inget golv.
    vanligt = service.arende_skapa(c, "Inköp av bänkar")
    hid3 = ingest(c, store, b"Offert.", "offert.txt", "text/plain")
    service.handling_koppla(c, hid3, vanligt)
    assert _lagrum(db, hid3) == []


def test_kompletteringen_arver_arendets_process_status_och_sekretess(env, monkeypatch, mejl):
    client, db = env
    _ai(monkeypatch)
    aid = _skicka(client, db)
    lank = _lank(mejl)
    anm = rader(db, "SELECT MIN(id) FROM handling WHERE arende_id = ?", (aid,))
    c = sqlite3.connect(db)
    with c:  # som AI-stödet klassade anmälan i demon
        c.execute("UPDATE handling SET process_kod = '3.3', allman_status = 'FORE_2027', "
                  "sekretess_lagrum = '[\"OSL 23:2 st.2\", \"OSL 21:1\"]' WHERE id = ?", (anm,))
    client.cookies.clear()
    r = client.post(lank, data={"val": "svara", "svar-0": "Det har pågått en vecka.", "svar-1": "Ja."})
    assert r.status_code == 200
    hid = rader(db, "SELECT handling_id FROM anmal_komplettering")
    rad = c.execute("SELECT process_kod, allman_status, sekretess_lagrum FROM handling WHERE id = ?", (hid,)).fetchone()
    assert rad[:2] == ("3.3", "FORE_2027") and set(json.loads(rad[2])) == {GOLV, "OSL 21:1"}


def test_aldre_handlingar_i_elevarenden_far_sekretess_en_gang(env):
    """Engångsmigrering vid init_db: äldre handlingar i elevärenden får elevärendets sekretess utan att ändra människors beslut."""
    from diarium import db as dbmod
    from test_elevarende_p0 import skapa_elevarende
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    c = sqlite3.connect(db)
    def _h(aid_, lagrum, beskr):
        return c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, arende_id, "
                         "sekretess_lagrum) VALUES ('INKOMMEN', 'ALLMAN', 'EGEN', '2026-09-01T10:00:00+02:00', ?, ?, ?)",
                         (beskr, aid_, json.dumps(lagrum))).lastrowid
    with c:
        utan = _h(aid, [], "Gammal anteckning")
        annan = _h(aid, ["OSL 21:1"], "Läkarintyg")
        skola = _h(aid, ["OSL 25:1"], "Skolsköterskans journal")
        bestamd = _h(aid, [], "En människa har tagit bort markeringen")
        vanlig = _h(None, [], "Inte i ett elevärende")
        c.execute("DELETE FROM installning WHERE nyckel = 'elevarende_sekretess_satt'")
    c.close()
    conn = dbmod.connect(db)
    dbmod.logg(conn, "ANVANDARE", "UPDATE", "handling", bestamd, efter=json.dumps({"sekretess_lagrum": []}), aktor_id="1")
    conn.commit()
    dbmod.init_db(conn)
    lagrum = {r[0]: json.loads(r[1] or "[]") for r in conn.execute("SELECT id, sekretess_lagrum FROM handling")}
    assert lagrum[utan] == ["OSL 23:2 st.2"] and lagrum[annan] == ["OSL 21:1", "OSL 23:2 st.2"]
    assert lagrum[skola] == ["OSL 25:1"] and lagrum[bestamd] == [] and lagrum[vanlig] == []
    assert [r[0] for r in conn.execute("SELECT aktor_typ FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND efter LIKE '%23:2 st.2%'", (str(utan),)).fetchall()] == ["SYSTEM"]
    conn.execute("UPDATE handling SET sekretess_lagrum = '[]' WHERE id = ?", (utan,))
    conn.commit()
    dbmod.init_db(conn)
    assert conn.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (utan,)).fetchone()[0] == "[]"
    conn.close()
