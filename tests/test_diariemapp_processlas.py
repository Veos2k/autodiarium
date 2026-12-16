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
