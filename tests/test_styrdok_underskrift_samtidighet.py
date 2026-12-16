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
