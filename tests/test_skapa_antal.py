"""Steg 2 på Skapa: antalet nya handlingar med ord upp till tio, sedan siffror (användaren 2026-10-09)."""
import sqlite3

from test_ui_flows import env, logga_in  # noqa: F401


def test_antal_med_ord_sedan_siffror(env):
    client, db = env
    logga_in(client, "ADMIN")
    c = sqlite3.connect(db)
    with c:
        ids = [c.execute("INSERT INTO handling (riktning, allman_status, inkom_at, beskrivning) VALUES "
                         "('INKOMMEN', 'ALLMAN', '2027-02-01T10:00:00+01:00', ?)", (f"Test {i}",)).lastrowid for i in range(11)]
    c.close()
    sida = lambda n: client.get("/skapa?nya=" + ",".join(map(str, ids[:n]))).text
    assert "En ny handling." in sida(1)
    assert "Tio nya handlingar." in sida(10)
    t = sida(11)
    assert "11 nya handlingar." in t and "Kontrollera AI:ns förslag och godkänn om det stämmer." in t
    assert "listan Att granska på sidan Idag" in t
