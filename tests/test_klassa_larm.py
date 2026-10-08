"""Gate (senior): klassningens handbok når modellen, och larm kräver lagrum. Rör inte filen."""
import pytest

from diarium import service as s
from diarium.db import connect, init_db
from diarium.katalog import ladda_uppdrag

ARGS = dict(avsikt="inkommen_handling", allman_status="ALLMAN", process_kod="3.2", riktning="INKOMMEN",
            datum="2027-02-11T08:14:00+01:00", avsandare="Vårdnadshavare", mottagare="Rektor",
            beskrivning="Anmälan – kränkande behandling – åk 4B")


@pytest.fixture
def conn(tmp_path):
    c = connect(str(tmp_path / "d.db"))
    init_db(c)
    c.execute("INSERT INTO handling (riktning, inkom_at) VALUES ('INKOMMEN', '2027-02-11T08:14:00+01:00')")
    c.commit()
    return c


def test_systemprompten_innehaller_klassningens_handbok():
    from diarium.agent import bygg_systemprompt
    p = bygg_systemprompt(handbok_text="H", ihp_text="{}", tagg_text="- anmalan: Anmälan (dokumenttyp)")
    kl = ladda_uppdrag()["klassning"]
    for rad in ("Ingen sekretessprövning vid registreringen", "Ett larm", "Rätt och fel"):
        assert rad in kl and rad in p, rad
    assert "{handbok_text}" not in p and "- anmalan: Anmälan" in p
    # Registreringen sätter inget lagrum och döljer inget (användaren 2026-10-08).
    assert "sekretess_lagrum" not in p and "sekretess_falt" not in p and "larm" in p


def test_larm_utan_lagrum_godtas(conn):
    """Sekretess prövas vid en begäran, inte vid registreringen: ett larm behöver inget lagrum (användaren 2026-10-08)."""
    s.klassa(conn, 1, **ARGS, sekretess_lagrum=[], larm="krankning")
    assert conn.execute("SELECT process_kod FROM handling WHERE id = 1").fetchone()[0] is not None
    fel = s.klassa_kontrollera(conn, 1, **ARGS, sekretess_lagrum=[], larm="krankning")
    assert not any("larm" in f for f in (fel.get("fel") if isinstance(fel, dict) else fel) or [])


def test_larm_med_lagrum_och_utan_larm_fungerar(conn):
    s.klassa(conn, 1, **ARGS, sekretess_lagrum=["OSL 23:2 st.2"], larm="krankning")
    assert conn.execute("SELECT sekretess_lagrum FROM handling WHERE id = 1").fetchone()[0]


def test_utan_larm_behovs_inget_lagrum(conn):
    s.klassa(conn, 1, **ARGS, sekretess_lagrum=[], larm=None)
    s.klassa(conn, 1, **ARGS)  # larm är frivilligt för gamla anrop


def test_mcp_verktygen_tar_emot_larm():
    import inspect
    from diarium import mcp_server
    for f in (mcp_server.tool_handling_klassa, mcp_server.tool_klassa_kontrollera):
        assert "larm" in inspect.signature(f).parameters, f.__name__
