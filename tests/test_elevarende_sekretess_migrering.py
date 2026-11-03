"""Handlingar i elevärenden från före 2026-11-02 får elevärendets sekretess en gång när databasen öppnas (analysen
2026-11-02, 1.1: "handlingarna i elevärendena i demon saknar sekretess_lagrum"). En markering som en människa har
bestämt ändras inte. Migreringen har ingen egen väg; ärendet skapas via HTTP (AGENTS.md T1)."""
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import env, logga_in, skapa_elevarende  # noqa: E402,F401

from diarium import db as dbmod  # noqa: E402


def _handling(c, aid, lagrum, beskrivning):
    return c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, arende_id, "
                     "sekretess_lagrum) VALUES ('INKOMMEN', 'ALLMAN', 'EGEN', '2026-09-01T10:00:00+02:00', ?, ?, ?)",
                     (beskrivning, aid, json.dumps(lagrum))).lastrowid


def test_aldre_handlingar_i_elevarenden_far_sekretess_en_gang(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    c = sqlite3.connect(db)
    with c:
        utan = _handling(c, aid, [], "Gammal anteckning")
        annan = _handling(c, aid, ["OSL 21:1"], "Läkarintyg")
        skola = _handling(c, aid, ["OSL 25:1"], "Skolsköterskans journal")
        bestamd = _handling(c, aid, [], "En människa har tagit bort markeringen")
        vanlig = _handling(c, None, [], "Inte i ett elevärende")
        c.execute("DELETE FROM installning WHERE nyckel = 'elevarende_sekretess_satt'")
    c.close()
    conn = dbmod.connect(db)
    dbmod.logg(conn, "ANVANDARE", "UPDATE", "handling", bestamd, efter=json.dumps({"sekretess_lagrum": []}), aktor_id="1")
    conn.commit()
    dbmod.init_db(conn)
    lagrum = {r[0]: json.loads(r[1] or "[]") for r in conn.execute("SELECT id, sekretess_lagrum FROM handling")}
    assert lagrum[utan] == ["OSL 23:2 st.2"]
    assert lagrum[annan] == ["OSL 21:1", "OSL 23:2 st.2"], "läggs till, aldrig bort"
    assert lagrum[skola] == ["OSL 25:1"], "ett skollagrum räcker"
    assert lagrum[bestamd] == [], "en människas beslut står kvar"
    assert lagrum[vanlig] == []
    loggat = conn.execute("SELECT aktor_typ FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? "
                          "AND efter LIKE '%23:2 st.2%'", (str(utan),)).fetchall()
    assert [r[0] for r in loggat] == ["SYSTEM"]
    # En gång: en handling utan markering efteråt (en människa tog bort den i ett senare steg) får ingen ny.
    conn.execute("UPDATE handling SET sekretess_lagrum = '[]' WHERE id = ?", (utan,))
    conn.commit()
    dbmod.init_db(conn)
    assert conn.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (utan,)).fetchone()[0] == "[]"
    conn.close()
