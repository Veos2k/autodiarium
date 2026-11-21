"""Skalningsindex i SQLite: kritiska uppslag på växande tabeller (audit_logg, fil, handling, begaran, jobb,
tjanstebegaran, handling_lank, arende) ska använda index och inte skanna hela tabellen."""
from diarium.db import connect


def _plan(conn, sql):
    return " | ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql).fetchall())


def test_kritiska_fragor_anvander_index(tmp_path):
    conn = connect(str(tmp_path / "d.db"))
    try:
        fragor = [
            ("audit_logg", "SELECT ts, efter FROM audit_logg WHERE kanal = 'sakerhetskopia' ORDER BY id DESC LIMIT 1"),
            ("audit_logg", "SELECT ts FROM audit_logg WHERE aktor_typ = 'AI' AND ts >= '2026-01-01' ORDER BY ts DESC LIMIT 1"),
            ("fil", "SELECT * FROM fil WHERE harledd_fran = 1 AND roll = 'PDF'"),
            ("handling_lank", "SELECT handling_id FROM handling_lank WHERE arende_id = 1"),
            ("begaran", "SELECT id FROM begaran WHERE arende_id = 1"),
            ("begaran", "SELECT id FROM begaran WHERE status != 'KLAR'"),
            ("jobb", "SELECT id, status FROM jobb WHERE typ = 'PROVLAS' AND status IN ('KLAR', 'FEL') ORDER BY id DESC LIMIT 2"),
            ("tjanstebegaran", "SELECT id FROM tjanstebegaran WHERE status = 'NY'"),
            ("handling", "SELECT id FROM handling WHERE lopnr = '2026-00001'"),
            ("arende", "SELECT id FROM arende WHERE typ = 'KRANKNING' AND status = 'OPPEN'"),
        ]
        for tabell, sql in fragor:
            plan = _plan(conn, sql)
            assert f"SCAN {tabell}" not in plan or "USING INDEX" in plan or "USING COVERING INDEX" in plan, (
                f"{tabell} skannades utan index: {plan}\nSQL: {sql}"
            )
    finally:
        conn.close()
