"""Store.write: två samtidiga skrivningar av samma innehåll får inte krocka (granskningen 2026-12-16, fynd 1)."""
import hashlib
import threading

from diarium.store import Store


def test_tva_samtidiga_skrivningar_av_samma_fil(tmp_path):
    class BarrieredStore(Store):
        def __init__(self, root):
            super().__init__(root)
            self.bar = threading.Barrier(4)

        def path(self, sha256):
            p = super().path(sha256)
            try:
                self.bar.wait(timeout=3)
            except threading.BrokenBarrierError:
                pass
            return p

    s = BarrieredStore(str(tmp_path))
    data = b"x" * 1_000_000
    fel = []

    def skriv():
        try:
            s.write(data)
        except Exception as e:  # noqa: BLE001
            fel.append(e)

    ts = [threading.Thread(target=skriv) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not fel, [type(e).__name__ for e in fel]
    assert s.read(hashlib.sha256(data).hexdigest()) == data
