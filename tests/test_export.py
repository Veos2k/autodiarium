"""Gate (senior): CSV-exporter kan inte köra formler i kalkylprogram, och loggexporten loggas."""
import sqlite3

from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_csv_cell():
    from diarium.soklista import csv_cell
    assert csv_cell("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    assert csv_cell("+46 8 123") == "'+46 8 123"
    assert csv_cell("@SUM(1)") == "'@SUM(1)"
    assert csv_cell("Anna") == "Anna" and csv_cell(12) == "12" and csv_cell(None) == ""


def test_sok_csv_skyddar_mot_formler(env):
    client, db = env
    c = sqlite3.connect(db)
    c.execute("UPDATE handling SET avsandare = '=cmd|calc' WHERE id = (SELECT MIN(id) FROM handling)")
    c.commit()
    c.close()
    logga_in(client, "ADMIN")
    r = client.get("/sok.csv")
    assert "'=cmd|calc" in r.text and ";=cmd" not in r.text


def test_loggexport_ar_excelvanlig_och_loggas(env):
    client, db = env
    logga_in(client, "REVISOR")
    r = client.get("/api/logg/export")
    assert r.status_code == 200 and r.text.startswith("\ufeff") and "atgard" in r.text.splitlines()[0]
    assert ";" in r.text.splitlines()[0]
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'EXPORT' AND tabell = 'audit_logg'") == 1
