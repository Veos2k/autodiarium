"""Upprättad av och ledtrådar till att skolans personal skrev en handling (användaren 2026-10-10): en tjänsteanteckning
som kommer som mejl från skolans egen domän eller ur mappen för egna dokument är upprättad, inte inkommen."""
import os
import sys

from diarium import service as s
from diarium import skapa
from diarium.db import connect


def _db(tmp_path, seedmall):
    sys.path.insert(0, os.path.dirname(__file__))
    from seed_demo import seed_kopia
    return connect(seed_kopia(str(tmp_path), seedmall))


def test_ledtradar_och_klassning(tmp_path, seedmall):
    conn = _db(tmp_path, seedmall)
    with conn:
        conn.execute("UPDATE anvandare SET epost = 'rita@skolan.se' WHERE id = 1")
        conn.execute("UPDATE anvandare SET epost = 'privat@gmail.com' WHERE id = 2")
    assert "skolan.se" in s.egna_domaner(conn) and "gmail.com" not in s.egna_domaner(conn)
    assert "skolans egen e-postdomän (skolan.se)" in " ".join(s.kalla_ledtradar(conn, {"avsandare": "Eva <eva@skolan.se>"}))
    assert s.kalla_ledtradar(conn, {"avsandare": "anna@gmail.com", "kanal": "MEJL"}) == []
    assert s.kalla_ledtradar(conn, {"kanal": "EGEN"})
    hid = conn.execute("SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 1").fetchone()[0]
    assert "ledtradar" in s.handling_hamta(conn, hid)
    kod = conn.execute("SELECT kod FROM process LIMIT 1").fetchone()[0]
    s.klassa(conn, hid, "inkommen_handling", "ALLMAN", kod, "UPPRATTAD", "", "", "", "Tjänsteanteckning om frånvaro",
             upprattad_av="  Skolsköterskan  ", aktor=("AI", "AI"))
    assert tuple(conn.execute("SELECT riktning, upprattad_av FROM handling WHERE id = ?", (hid,)).fetchone()) == \
        ("UPPRATTAD", "Skolsköterskan")
    # En människa ändrar den. AI-stödet skriver inte över det.
    s.handling_andra(conn, hid, {"upprattad_av": "Eva Ek"}, aktor=("ANVANDARE", "1"))
    s.klassa(conn, hid, "inkommen_handling", "ALLMAN", kod, "UPPRATTAD", "", "", "", "Tjänsteanteckning om frånvaro",
             upprattad_av="Någon annan", aktor=("AI", "AI"))
    assert conn.execute("SELECT upprattad_av FROM handling WHERE id = ?", (hid,)).fetchone()[0] == "Eva Ek"
    # Inkommen: ingen Upprättad av.
    hid2 = conn.execute("SELECT id FROM handling WHERE granskad_av IS NULL AND id != ? ORDER BY id LIMIT 1",
                        (hid,)).fetchone()[0]
    s.klassa(conn, hid2, "inkommen_handling", "ALLMAN", kod, "INKOMMEN", "", "Anna", "", "Fråga om skolskjuts",
             upprattad_av="Skolsköterskan", aktor=("AI", "AI"))
    assert conn.execute("SELECT upprattad_av FROM handling WHERE id = ?", (hid2,)).fetchone()[0] is None


def test_anteckning_far_skrivarens_namn(tmp_path, seedmall):
    conn = _db(tmp_path, seedmall)
    from diarium.store import get_store
    os.environ.setdefault("DIARIUM_STORE", str(tmp_path / "obj"))
    user = dict(conn.execute("SELECT * FROM anvandare WHERE id = 1").fetchone())
    hid = skapa.anteckning(conn, get_store(), user, "Samtal om frånvaro", "Pappan ringde.", None)
    assert tuple(conn.execute("SELECT upprattad_av, avsandare FROM handling WHERE id = ?", (hid,)).fetchone()) == \
        (user["namn"], None)
    assert "upprattad_av" in s.person_satta_falt(conn, hid)
