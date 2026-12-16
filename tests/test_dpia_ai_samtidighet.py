"""Två samtidiga AI-starter för konsekvensbedömningar ska bara starta ett jobb (fynd 3)."""
import threading
import time

from diarium import db, dpia


def test_tva_samtidiga_ai_starter_bara_ett_jobb(tmp_path, monkeypatch):
    vag = str(tmp_path / "t.db")
    c = db.connect(vag)
    try:
        u = {"id": 1}
        falt = {"namn": "X", "system": "Y", "beskrivning": "Z", "kriterier": ["1", "5"],
                "dpia": "ja", "motivering": "Två kriterier."}
        a = dpia.ny(c, u, {**falt, "namn": "A"})
        b = dpia.ny(c, u, {**falt, "namn": "B"})
    finally:
        c.close()
    started = []
    monkeypatch.setattr(dpia, "_kor_ai", lambda *a: started.append(a))
    orig_lista = dpia.lista

    def långsam_lista(conn):
        time.sleep(0.05)
        return orig_lista(conn)

    monkeypatch.setattr(dpia, "lista", långsam_lista)
    bar = threading.Barrier(2)
    fel = []

    def starta(bid):
        bar.wait()
        try:
            dpia.starta_ai(vag, bid, {"id": 1})
        except Exception as e:  # noqa: BLE001
            fel.append(e)

    ts = [threading.Thread(target=starta, args=(x,)) for x in (a, b)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(started) == 1, f"{len(started)} AI-jobb startade; fel={fel}"
    assert len(fel) == 1
