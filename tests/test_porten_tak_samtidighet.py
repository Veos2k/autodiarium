"""Porten: länktaket (3 per adress och timme) ska hålla också när anropen kommer samtidigt (fynd 2, 2026-12-16)."""
import threading

from diarium import db, porten


def test_taket_haller_for_samtidiga_lankforfragningar(tmp_path):
    vag = str(tmp_path / "t.db")
    db.connect(vag).close()
    bar = threading.Barrier(10)
    ut = []

    def fraga():
        conn = db.connect(vag)
        try:
            bar.wait()
            try:
                fel, _kod = porten.skicka_lank_om_tillaten(conn, "a@skolan.se", "1.2.3.4", mejla=False)
                ut.append("ok" if not fel else "fel")
            except porten.ForManga:
                ut.append("tak")
        finally:
            conn.close()

    ts = [threading.Thread(target=fraga) for _ in range(10)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert ut.count("ok") == porten.PER_ADRESS, ut
    assert ut.count("tak") == 10 - porten.PER_ADRESS, ut
