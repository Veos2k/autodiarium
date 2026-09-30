"""Gate (senior): notiserna under Sedan sist på Idag (fel hittat av användaren 2026-09-30).

- Länken ledde till /diarium/handling/<id>, en sida som inte finns (404). Den ska leda till handlingen.
- Koden visades som den var ("klassning_misslyckades", "krankning"). Den ska vara en text.
- "AI-stödet kunde inte föreslå uppgifterna" ska försvinna när AI-stödet har lyckats vid ett nytt försök.
- Markera som lästa tog bara bort personliga notiser; rollens notiser stod kvar till nästa inloggning.
"""
import hashlib
import sqlite3

import pytest


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("DIARIUM_DB", str(tmp_path / "d.db"))
    from diarium.db import connect, init_db
    c = connect(str(tmp_path / "d.db"))
    init_db(c)
    c.row_factory = sqlite3.Row
    for namn, roll in (("Rita", "ADMIN"), ("Rolf", "ADMIN"), ("Bo", "BESLUTSFATTARE")):
        c.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, ?, ?)",
                  (namn, roll, hashlib.sha256(namn.encode()).hexdigest()))
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, beskrivning) VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '')")
    c.commit()
    return c


def _anv(conn, namn):
    return dict(conn.execute("SELECT id, namn, roll FROM anvandare WHERE namn = ?", (namn,)).fetchone())


def test_lank_och_text(conn):
    from diarium.service import notifiera, notiser_sedan_sist
    notifiera(conn, "BESLUTSFATTARE", 1, "krankning")
    notifiera(conn, "ADMIN", 1, "klassning_misslyckades")
    with conn:  # en äldre notis med den gamla länken
        conn.execute("INSERT INTO notis (ts, roll, handling_id, skal, lank) VALUES "
                     "('2099-01-01T00:00:00+01:00', 'BESLUTSFATTARE', 1, 'oro', '/diarium/handling/1')")
    bo = notiser_sedan_sist(conn, _anv(conn, "Bo"))
    assert {n["lank"] for n in bo} == {"/handlingar/1"}
    assert "Larm: möjlig kränkande behandling" in [n["skal"] for n in bo]
    assert any(n["skal"].startswith("Larm: möjlig oro") for n in bo)
    rita = notiser_sedan_sist(conn, _anv(conn, "Rita"))
    assert [n["skal"] for n in rita] and rita[0]["skal"].startswith("AI-stödet kunde inte föreslå uppgifterna")
    assert "_" not in " ".join(n["skal"] for n in bo + rita)


def test_misslyckad_klassning_forsvinner_nar_den_lyckas(conn):
    from diarium.service import notifiera, notiser_sedan_sist
    notifiera(conn, "ADMIN", 1, "klassning_misslyckades")
    assert notiser_sedan_sist(conn, _anv(conn, "Rita"))
    with conn:
        conn.execute("UPDATE handling SET beskrivning = 'Inbjudan – konferens' WHERE id = 1")
    assert notiser_sedan_sist(conn, _anv(conn, "Rita")) == []


def test_markera_som_lasta_galler_rollens_notiser_for_personen(conn):
    from diarium.service import notifiera, notiser_sedan_sist, notiser_lasta
    notifiera(conn, "ADMIN", 1, "hot")
    rita, rolf = _anv(conn, "Rita"), _anv(conn, "Rolf")
    assert notiser_sedan_sist(conn, rita) and notiser_sedan_sist(conn, rolf)
    notiser_lasta(conn, rita)
    assert notiser_sedan_sist(conn, rita) == []
    assert notiser_sedan_sist(conn, rolf), "kollegan ser den fortfarande"
    notifiera(conn, "ADMIN", 1, "vald")
    assert [n["skal"] for n in notiser_sedan_sist(conn, rita)] == [notiser_sedan_sist(conn, rolf)[0]["skal"]]
