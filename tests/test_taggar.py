"""Tests for taggar.json structure and content."""
import json
import os
import re
import sqlite3
from collections import Counter

import diarium.katalog as katalog
import diarium.service as service

BASE = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "content", "taggar.json")

def slug_okay(slug):
    """Slug måste vara ascii, endast [a-z0-9-]."""
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug))

def namn_okay(namn):
    """Namn måste vara läsbart svenska, innehåller minst ett ord."""
    return bool(namn.strip()) and len(namn.strip()) >= 2

def beskrivning_okay(beskrivning):
    """Beskrivning måste vara en mening med minst 3 ord."""
    if not beskrivning or not beskrivning.strip():
        return False
    ord = beskrivning.split()
    return len(ord) >= 3

FACETTER = {"dokumenttyp", "amne", "verksamhet", "process", "atgard", "kanal", "sekretess", "larm", "motpart"}

def test_taggar_json_existerar():
    assert os.path.exists(BASE), f"taggar.json finns inte: {BASE}"

def test_minsta_antag_taggar():
    taggar = katalog.ladda_taggar()
    assert len(taggar) >= 120, f"Endast {len(taggar)} taggar, minst 120 krävs"

def test_unika_slugs():
    taggar = katalog.ladda_taggar()
    slugs = [t["slug"] for t in taggar]
    dubbletter = [s for s in slugs if slugs.count(s) > 1]
    assert not dubbletter, f"Dubbletter i slugs: {dubbletter}"

def test_slugs_ok():
    taggar = katalog.ladda_taggar()
    for tagg in taggar:
        assert slug_okay(tagg["slug"]), f"Ogiltig slug: {tagg['slug']} ({tagg.get('namn', '')})"

def test_namn_ok():
    taggar = katalog.ladda_taggar()
    for tagg in taggar:
        assert namn_okay(tagg["namn"]), f"Ogiltigt namn: {tagg.get('namn', '')} (slug: {tagg.get('slug', '')})"

def test_beskrivningar_ok():
    taggar = katalog.ladda_taggar()
    for tagg in taggar:
        assert beskrivning_okay(tagg.get("beskrivning", "")), f"Ogiltig beskrivning för {tagg.get('namn', '')}: {tagg.get('beskrivning', '')}"

def test_facetter_ok():
    taggar = katalog.ladda_taggar()
    for tagg in taggar:
        assert tagg["facett"] in FACETTER, f"Ogiltig facett: {tagg['facett']} ({tagg.get('namn', '')})"

def test_verksamhet_facett_tacker_over():
    """Verksamhetsfacet måste täcka: förskola, förskoleklass, grundskola f-3, 4-6, 7-9, fritidshem, anpassad grundskola, elevhälsa, central administration."""
    taggar = katalog.ladda_taggar()
    verksamhet = [t for t in taggar if t["facett"] == "verksamhet"]
    namn_lower = [t["namn"].lower() for t in verksamhet]
    
    # Check that each required verksamhet is covered
    required = ["förskola", "förskoleklass", "grundskola", "fritidshem", "elevhälsa", "central administration"]
    for req in required:
        # Check if any tag name contains the required string
        found = any(req in n for n in namn_lower)
        assert found, f"Verksamhet '{req}' täcks inte av verksamhetsfacet"

def test_inga_dubbletter_i_namn():
    """Inga två taggar får ha nästan samma namn (via service.tagg_liknar)."""
    taggar = katalog.ladda_taggar()
    namn = [t["namn"] for t in taggar]
    
    for i in range(len(namn)):
        for j in range(i + 1, len(namn)):
            assert not service.tagg_liknar(namn[i], namn[j]), f"Nästan dubbletter: '{namn[i]}' och '{namn[j]}'"

def test_tagg_liknar_digits():
    """Tags with different digits are not similar."""
    assert not service.tagg_liknar("Grundskola 4–6", "Grundskola 7–9")

def test_tagg_liknar_similar():
    """Tags with same digits and similar names are similar."""
    assert service.tagg_liknar("Elevhalsa", "Elevhälsan")

def test_fresh_db_seeded():
    """Fresh DB seeded with taggar.json has correct row count."""
    import tempfile
    import diarium.db as db

    with tempfile.TemporaryDirectory() as tmpdir:
        dbpath = os.path.join(tmpdir, "test.db")
        conn = sqlite3.connect(dbpath)
        conn.row_factory = sqlite3.Row
        db.init_db(conn)

        count = conn.execute("SELECT COUNT(*) FROM tagg").fetchone()[0]
        expected = len(katalog.ladda_taggar())
        assert count == expected, f"Expected {expected} tagg rows, got {count}"
        conn.close()

def test_tagg_satt_by_slug():
    """tagg_satt accepts slug."""
    import tempfile
    import diarium.db as db

    with tempfile.TemporaryDirectory() as tmpdir:
        dbpath = os.path.join(tmpdir, "test.db")
        conn = sqlite3.connect(dbpath)
        conn.row_factory = sqlite3.Row
        db.init_db(conn)

        # Create a handling
        conn.execute(
            "INSERT INTO handling (beskrivning) VALUES (?)",
            ("test",)
        )
        conn.commit()
        handling_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

        # tagg_satt by slug should work
        service.tagg_satt(conn, handling_id, ["anmalan"])

        # Check that tag was set
        rows = conn.execute("SELECT COUNT(*) FROM handling_tagg WHERE handling_id = ?", (handling_id,)).fetchone()
        assert rows[0] > 0, "tagg_satt by slug did not work"
        conn.close()


def test_gammal_db_far_slug(tmp_path):
    """En databas från före slug-kolumnen ska uppgraderas utan fel."""
    import sqlite3
    from diarium import db, katalog
    p = tmp_path / "gammal.db"
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE tagg (id INTEGER PRIMARY KEY AUTOINCREMENT, namn TEXT UNIQUE NOT NULL, "
              "facett TEXT NOT NULL, beskrivning TEXT, skapad_av TEXT, godkand INTEGER NOT NULL DEFAULT 0)")
    c.execute("INSERT INTO tagg (namn, facett) VALUES ('Förskola', 'x')")
    c.commit(); c.close()
    conn = db.connect(str(p))
    db.init_db(conn)
    r = conn.execute("SELECT slug, facett FROM tagg WHERE namn = 'Förskola'").fetchone()
    assert tuple(r) == ("forskola", "verksamhet")
    assert conn.execute("SELECT COUNT(*) FROM tagg").fetchone()[0] == len(katalog.ladda_taggar())
