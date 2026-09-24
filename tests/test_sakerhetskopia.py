"""Gate (senior): säkerhetskopian är hel, kan kontrolleras och upptäcker saknade eller ändrade filer."""
import os
import sqlite3

from test_ui_flows import env, rader  # noqa: F401


def test_kopia_och_kontroll(env, tmp_path):
    _, db = env
    from diarium.sakerhetskopia import ta_kopia, kontrollera, main
    store = os.environ["DIARIUM_STORE"]
    mapp, res = ta_kopia(db, store, str(tmp_path))
    assert res["ok"], res
    assert res["antal_filer"] == rader(db, "SELECT COUNT(DISTINCT sha256) FROM fil") > 0
    assert os.path.exists(os.path.join(mapp, "KONTROLL.json"))
    c = sqlite3.connect(os.path.join(mapp, "diarium.db"))
    assert c.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == rader(db, "SELECT COUNT(*) FROM handling")
    c.close()

    # En andra kopia återanvänder filerna (hårda länkar) och är också hel.
    import time
    time.sleep(1.1)
    mapp2, res2 = ta_kopia(db, store, str(tmp_path))
    assert mapp2 != mapp and res2["ok"]

    # Ändrad och saknad fil upptäcks.
    c = sqlite3.connect(os.path.join(mapp, "diarium.db"))
    a, b = [r[0] for r in c.execute("SELECT DISTINCT sha256 FROM fil LIMIT 2")]
    c.close()
    pa = os.path.join(mapp, "filer", a[:2], a)
    os.remove(pa)
    open(pa, "wb").write(b"manipulerad")
    os.remove(os.path.join(mapp, "filer", b[:2], b))
    res = kontrollera(mapp)
    assert not res["ok"] and res["antal_fel"] == 2
    assert main(["--kontrollera", mapp]) == 1
    assert main(["--kontrollera", mapp2]) == 0
