"""Diarienummer för handlingar (användaren 2026-10-08): ärendets nummer, eller ÅÅÅÅ-0000 utan ärende, och ett
löpnummer som aldrig ändras och aldrig börjar om. Exempel: 2026-0004-00017."""
import sqlite3

from bs4 import BeautifulSoup

from diarium.db import init_db
from diarium.service import diarienummer, handling_for_diarienummer
from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_format():
    assert diarienummer("2026-00017", "2026-0004") == "2026-0004-00017"
    assert diarienummer("2026-00017", None) == "2026-0000-00017"
    assert diarienummer(None, "2026-0004") == ""


def test_nya_handlingar_far_nasta_lopnummer_och_aldre_fylls_i():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_db(conn)
    for _ in range(3):
        conn.execute("INSERT INTO handling (beskrivning, inkom_at) VALUES ('x', '2025-03-01')")
    nr = [r[0] for r in conn.execute("SELECT lopnr FROM handling ORDER BY id")]
    assert [n[5:] for n in nr] == ["00001", "00002", "00003"] and all(n[:4].isdecimal() for n in nr)
    # En äldre databas: handlingar utan löpnummer får nummer i id-ordning efter det högsta som finns.
    conn.execute("UPDATE handling SET lopnr = NULL WHERE id > 1")
    init_db(conn)
    assert [r[0][5:] for r in conn.execute("SELECT lopnr FROM handling ORDER BY id")] == ["00001", "00002", "00003"]
    assert conn.execute("SELECT lopnr FROM handling WHERE id = 2").fetchone()[0] == "2025-00002"  # handlingens år
    assert handling_for_diarienummer(conn, "2099-0007-00003") == 3 and handling_for_diarienummer(conn, "00002") == 2
    assert handling_for_diarienummer(conn, "hej") is None


def test_numret_syns_och_gar_att_soka_pa(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT id FROM handling WHERE arende_id IS NULL AND gallrad_at IS NULL "
                    "AND makulerad_at IS NULL ORDER BY id LIMIT 1")
    lopnr = rader(db, f"SELECT lopnr FROM handling WHERE id = {hid}")
    dnr = f"{lopnr[:4]}-0000-{lopnr[5:]}"
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert f"Handling {dnr}" in s.get_text(" ", strip=True)
    for q in (dnr, lopnr[5:]):
        s = BeautifulSoup(client.get(f"/sok?q={q}").text, "html.parser")
        forsta = s.select_one("table.traffar tbody tr td:first-child > a")
        assert forsta and forsta["href"] == f"/handlingar/{hid}" and forsta.get_text(strip=True) == dnr, q
