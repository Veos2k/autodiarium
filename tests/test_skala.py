"""Gate (senior): sökningen räknar rätt när sidan är tom, sorterar datum rätt över tidszoner, och tabellerna har index."""
import sqlite3

from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_antal_ratt_aven_bortom_sista_sidan(env):
    _, db = env
    from diarium.db import connect
    from diarium.soklista import sok_lista
    c = connect(db)
    alla = sok_lista(c, {})
    tom = sok_lista(c, {}, sida=99)
    assert tom["rader"] == [] and tom["antal"] == alla["antal"] > 0
    assert all("_antal" in r for r in alla["rader"])
    c.close()


def test_datumsortering_klarar_olika_tidszoner(env):
    _, db = env
    from diarium.db import connect
    from diarium.soklista import sok_lista
    c = connect(db)
    a, b = [r[0] for r in c.execute("SELECT id FROM handling ORDER BY id LIMIT 2")]
    # 09:30+01:00 är 08:30 UTC, alltså senare än 08:00Z. Som text sorteras de tvärtom.
    c.execute("UPDATE handling SET inkom_at = '2031-01-01T09:30:00+01:00' WHERE id = ?", (a,))
    c.execute("UPDATE handling SET inkom_at = '2031-01-01T08:00:00Z' WHERE id = ?", (b,))
    c.commit()
    ids = [r["id"] for r in sok_lista(c, {"sort": "datum", "ordning": "fallande"})["rader"][:2]]
    assert ids == [a, b], ids
    c.close()


def test_index_finns():
    from diarium.db import connect, init_db
    c = connect(":memory:")
    init_db(c)
    idx = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    for namn in ("idx_handling_arende", "idx_handling_tagg_tagg", "idx_audit_rad", "idx_begaran_handling_h"):
        assert namn in idx, namn
