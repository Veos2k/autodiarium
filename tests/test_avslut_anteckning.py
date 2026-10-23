"""Granskningen N4 (2026-10-21): avslutsanteckningen läses ur kolumnen arende.avslut_anteckning, inte ur loggen med
LIKE '%AVSLUTAD%'. Ärenden som avslutades före kolumnen får anteckningen kopierad ur loggen en gång, när databasen
öppnas."""
import json
import sqlite3

from test_arende_lagg_till import _h, _nytt_arende
from test_ui_flows import env, logga_in  # noqa: F401


def test_gammal_anteckning_flyttas_fran_loggen_till_kolumnen(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client)
    assert client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Utrett och klart."},
                       headers=_h(client)).status_code == 200
    c = sqlite3.connect(db)
    # Som före kolumnen: anteckningen finns bara i loggen.
    with c:
        c.execute("UPDATE arende SET avslut_anteckning = NULL WHERE id = ?", (aid,))
    efter = c.execute("SELECT efter FROM audit_logg WHERE tabell = 'arende' AND rad_id = ? AND efter LIKE '%AVSLUTAD%' "
                      "ORDER BY id DESC LIMIT 1", (str(aid),)).fetchone()[0]
    assert json.loads(efter).get("motivering") == "Utrett och klart."
    c.close()
    from diarium import db as dbmod
    from diarium.db import connect
    # Migreringen körs en gång per process när databasen öppnas (db._KLARA, mätningen 2026-10-23). Testet låtsas
    # att servern startar om med en äldre databas: glöm att schemat redan är klart.
    dbmod._KLARA.clear()
    connect(db).close()  # migreringen körs när databasen öppnas
    c = sqlite3.connect(db)
    assert c.execute("SELECT avslut_anteckning FROM arende WHERE id = ?", (aid,)).fetchone()[0] == "Utrett och klart."
    # Ingen anteckning i loggen: tom sträng, så att frågan inte görs vid varje öppning.
    aid2 = _nytt_arende(client)
    with c:
        c.execute("UPDATE arende SET status = 'AVSLUTAD', avslut_anteckning = NULL WHERE id = ?", (aid2,))
    dbmod._KLARA.clear()
    connect(db).close()
    assert c.execute("SELECT avslut_anteckning FROM arende WHERE id = ?", (aid2,)).fetchone()[0] == ""
    assert "Utrett och klart." in client.get(f"/arenden/{aid}").text
