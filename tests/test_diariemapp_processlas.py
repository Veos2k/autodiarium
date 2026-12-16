"""Diariemappen: en annan process som håller låset ska hindra synka (fynd 4)."""
import fcntl

from test_ui_flows import env  # noqa: F401
from test_diariemapp import dm, lage  # noqa: F401
from diarium import diariemapp


def test_annan_process_med_las_stoppar_synkan(dm):
    lage(dm.conn, "pa")
    with open(dm.db + ".diariemapp.lock", "a") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            res = diariemapp.synka(dm.conn, dm.store, dm.mal)
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    assert res == {"hoppade": "pagar"}
    assert dm.mal.anrop == []


def test_skriv_las_mig_och_rutter_stanger_mal(dm, monkeypatch):
    from diarium import diariemapp_mal
    from test_ui_flows import logga_in

    stangda = []

    class SparadMal:
        def __init__(self, inre):
            self._inre = inre

        def __getattr__(self, namn):
            return getattr(self._inre, namn)

        def close(self):
            stangda.append("closed")

    monkeypatch.setattr(diariemapp_mal, "mal_fran_installningar", lambda conn: SparadMal(dm.mal))
    lage(dm.conn, "manuell")
    assert diariemapp.skriv_las_mig(dm.conn, dm.store) is True
    assert len(stangda) == 1

    with dm.conn:
        dm.conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('diariemapp_url', 'https://nc.test')")
        dm.conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('diariemapp_anvandare', 'spegel')")
        dm.conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('diariemapp_losen', 'hemlig')")
        dm.conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('diariemapp_mapp', 'Diarium')")
    logga_in(dm.client, "ADMIN")
    assert dm.client.get("/diariemapp/inlasning").status_code == 200
    assert len(stangda) == 2

    logga_in(dm.client, "SYSADMIN")
    r = dm.client.post("/api/diariemapp/inlasning", headers={"X-CSRF": dm.client.cookies.get("csrf", "")})
    assert r.status_code in (200, 204, 409)
    assert len(stangda) == 3
