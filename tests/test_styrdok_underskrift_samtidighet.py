"""Två ledamöter som skriver under samtidigt: dokumentet ska ändå bli registrerat (fynd 1, granskning 2026-12-16)."""
import threading

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_styrelsens_rum_s6 import _ny_version, klar_for_beslut


def test_tva_samtidiga_underskrifter_registrerar_dokumentet(env):
    from diarium import styrdok_arbete as sa
    from diarium.db import connect
    from diarium.store import get_store

    client, db = env
    logga_in(client, "HUVUDMAN")
    _ny_version(client)
    sid = klar_for_beslut(client)

    c = connect(db)
    anv = [dict(r) for r in c.execute("SELECT id, namn FROM anvandare WHERE roll = 'HUVUDMAN' AND aktiv = 1 ORDER BY id")]
    c.close()
    assert len(anv) == 2
    store = get_store()
    bar = threading.Barrier(2)
    fel = []

    def signera(user):
        conn = connect(db)
        try:
            bar.wait()
            sa.skriv_under(conn, store, sid, user, "2026-12-10", "§ 7", "1", db)
        except Exception as e:  # noqa: BLE001
            fel.append(e)
        finally:
            conn.close()

    ts = [threading.Thread(target=signera, args=(u,)) for u in anv]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not fel, fel
    c = connect(db)
    try:
        status = c.execute("SELECT status FROM styrdokument WHERE id = ?", (sid,)).fetchone()[0]
        antal = c.execute("SELECT COUNT(*) FROM styrdok_underskrift WHERE styrdokument_id = ?", (sid,)).fetchone()[0]
    finally:
        c.close()
    assert antal == 2
    assert status == "GALLER", f"två underskrifter men status {status}"


def test_registreringen_kan_goras_om_efter_ett_fel(env, monkeypatch):
    """H1: ett fel i registreringen lämnar utkastet med alla underskrifter; nästa försök registrerar utan ny underskrift."""
    import pytest
    from test_styrelsens_rum_s1 import logga_in_ledamot
    from test_styrelsens_rum_s6 import _ny_version, klar_for_beslut, skriv_under
    from diarium import styrdok_arbete as sa

    client, db = env
    logga_in(client, "HUVUDMAN")
    _ny_version(client)
    sid = klar_for_beslut(client)
    assert skriv_under(client, sid).status_code == 200

    riktig = sa._registrera

    def fel_en_gang(*a, **k):
        raise RuntimeError("PDF-fel")

    monkeypatch.setattr(sa, "_registrera", fel_en_gang)
    logga_in_ledamot(client)
    with pytest.raises(RuntimeError, match="PDF-fel"):
        skriv_under(client, sid)
    assert rader(db, f"SELECT status FROM styrdokument WHERE id = {sid}") == "UTKAST"
    assert rader(db, f"SELECT COUNT(*) FROM styrdok_underskrift WHERE styrdokument_id = {sid}") == 2

    # En redan signerad ledamot försöker igen: ingen ny underskrift läggs till, och dokumentet registreras.
    monkeypatch.setattr(sa, "_registrera", riktig)
    r = skriv_under(client, sid)
    assert r.status_code == 200 and r.json()["handling_id"]
    assert rader(db, f"SELECT status FROM styrdokument WHERE id = {sid}") == "GALLER"
    assert rader(db, f"SELECT COUNT(*) FROM styrdok_underskrift WHERE styrdokument_id = {sid}") == 2
