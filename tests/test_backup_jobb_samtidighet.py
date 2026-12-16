"""backup.starta_jobb: samtidiga anrop ska bara ge ett väntande jobb av samma typ (fynd 3, 2026-12-16)."""
import threading

from diarium import backup, db


def test_samtidiga_starta_jobb_ger_ett_jobb(tmp_path, monkeypatch):
    vag = str(tmp_path / "t.db")
    db.connect(vag).close()
    monkeypatch.setattr(backup, "_kor", lambda *a, **k: None)
    for _ in range(12):
        bar = threading.Barrier(8)

        def starta():
            bar.wait()
            backup.starta_jobb(vag, None, "KOPIA", args={}, vanta=False)

        ts = [threading.Thread(target=starta) for _ in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        c = db.connect(vag)
        try:
            n = c.execute("SELECT COUNT(*) FROM jobb WHERE typ = 'KOPIA' AND status = 'VANTAR'").fetchone()[0]
            assert n <= 1, f"{n} jobb av samma typ startades samtidigt"
            c.execute("DELETE FROM jobb")
            c.commit()
        finally:
            c.close()
