"""AI:ns sekretessförslag i arbetstiden eller på begäran (användaren 2026-10-08)."""
import json
from datetime import datetime

from diarium import service as s
from diarium.db import connect


def _db(tmp_path, seedmall):
    import sys, os
    sys.path.insert(0, os.path.dirname(__file__))
    from seed_demo import seed_kopia
    return connect(seed_kopia(str(tmp_path), seedmall))


def test_arbetstid_over_midnatt_och_dygnet_runt(tmp_path):
    conn = connect(str(tmp_path / "a.db"))
    t = lambda h, m=0: datetime(2027, 3, 1, h, m)
    assert s.ai_arbetstid(conn) == ("22:00", "06:00")
    assert s.i_ai_arbetstid(conn, t(23)) and s.i_ai_arbetstid(conn, t(5, 59)) and not s.i_ai_arbetstid(conn, t(6))
    assert not s.i_ai_arbetstid(conn, t(12))
    conn.execute("INSERT INTO installning (nyckel, varde) VALUES ('ai_arbetstid_fran', '12:00'), ('ai_arbetstid_till', '13:00')")
    assert s.i_ai_arbetstid(conn, t(12, 30)) and not s.i_ai_arbetstid(conn, t(13))
    conn.execute("UPDATE installning SET varde = '12:00' WHERE nyckel = 'ai_arbetstid_till'")
    assert s.i_ai_arbetstid(conn, t(3))


def test_begard_forst_och_forslag_som_rattelse_pa_granskad(tmp_path, seedmall):
    conn = _db(tmp_path, seedmall)
    # Nattläget är ett val i Inställningar sedan 2026-10-09 (standard: direkt vid intaget, se test_sekretess_direkt.py).
    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('sekretess_tid', 'arbetstid')")
    med_text = [r[0] for r in conn.execute(
        "SELECT DISTINCT h.id FROM handling h JOIN fil f ON f.handling_id = h.id WHERE f.roll = 'ORIGINAL' "
        "AND COALESCE(f.extraherad_text, '') != '' AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL ORDER BY h.id")]
    sist = med_text[-1]
    dag = datetime(2027, 3, 1, 12)  # utanför arbetstiden
    assert s.sekretess_att_prova(conn, dag) == []
    assert s.sekretess_begar(conn, [sist], ("ANVANDARE", "1")) == 1
    assert s.sekretess_att_prova(conn, dag) == [sist]
    natt = datetime(2027, 3, 1, 23)
    assert s.sekretess_att_prova(conn, natt, max_antal=3)[0] == sist
    # granskad inkommen handling: förslaget blir en rättelse, inget ändras på handlingen. (En egen, upprättad handling
    # får markeringen direkt sedan 2026-10-22, se test_auto_godkann.py.)
    conn.execute("UPDATE handling SET granskad_av = '1', riktning = 'INKOMMEN', sekretess_lagrum = NULL, sekretess_falt = NULL "
                 "WHERE id = ?", (sist,))
    conn.commit()
    assert s.sekretess_forslag_spara(conn, sist, ["OSL 23:2"], [], "test", ("AI", None)) == "rattelse"
    rad = conn.execute("SELECT sekretess_lagrum, sekretess_ai_at, sekretess_ai_begard_at FROM handling WHERE id = ?", (sist,)).fetchone()
    assert rad[0] is None and rad[1] and rad[2] is None
    assert conn.execute("SELECT COUNT(*) FROM rattelse WHERE handling_id = ? AND falt = 'sekretess_lagrum'", (sist,)).fetchone()[0] == 1
    # ogranskad: förslaget sätts direkt
    forsta = med_text[0]
    conn.execute("UPDATE handling SET granskad_av = NULL WHERE id = ?", (forsta,)); conn.commit()
    assert s.sekretess_forslag_spara(conn, forsta, ["OSL 23:2"], ["avsandare"], "test", ("AI", None)) == "satt"
    assert json.loads(conn.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (forsta,)).fetchone()[0]) == ["OSL 23:2"]
    # utan text väntar inget för evigt
    utan = conn.execute("SELECT h.id FROM handling h WHERE NOT EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id "
                        "AND COALESCE(f.extraherad_text, '') != '') LIMIT 1").fetchone()
    if utan:
        assert s.sekretess_begar(conn, [utan[0]], ("ANVANDARE", "1")) == 0
