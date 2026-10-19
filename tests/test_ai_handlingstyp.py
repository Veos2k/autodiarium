"""AI-stödet föreslår typ av handling ur planen när det klassar (användaren 2026-10-19). Typen styr bevarandetiden."""
import json

import pytest

from diarium import service as s
from diarium.db import connect, init_db

ARGS = dict(avsikt="inkommen_handling", allman_status="ALLMAN", process_kod="3.5", riktning="INKOMMEN",
            datum="2027-02-11T08:14:00+01:00", avsandare="Leverantör AB", mottagare="Skolan",
            beskrivning="Faktura – läromedel")


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("DIARIUM_DB", str(tmp_path / "d.db"))
    c = connect(str(tmp_path / "d.db"))
    init_db(c)
    c.execute("INSERT INTO handling (riktning, inkom_at) VALUES ('INKOMMEN', '2027-02-11T08:14:00+01:00')")
    c.commit()
    return c


def _rad(conn):
    return conn.execute("SELECT handlingstyp, bevaras_till FROM handling WHERE id = 1").fetchone()


def test_ai_typ_styr_bevarandetiden(conn):
    s.klassa(conn, 1, **ARGS, handlingstyp="Leverantörsfakturor och kvitton")
    assert tuple(_rad(conn)) == ("Leverantörsfakturor och kvitton", "2034-02-11")


def test_typ_fran_fel_process_ignoreras(conn):
    s.klassa(conn, 1, **ARGS, handlingstyp="Betyg och betygskataloger")
    assert tuple(_rad(conn)) == (None, None), "utan typ: längsta tiden, här för alltid"


def test_vald_typ_som_passar_behalls(conn):
    conn.execute("UPDATE handling SET handlingstyp = 'Ansökningar och beslut om statsbidrag' WHERE id = 1")
    conn.commit()
    s.klassa(conn, 1, **ARGS, handlingstyp="Leverantörsfakturor och kvitton")
    assert _rad(conn)[0] == "Ansökningar och beslut om statsbidrag"


def test_schema_och_verktyg_har_typen(conn):
    import inspect
    from diarium import agent, mcp_server
    sch = agent.klassa_schema(["3.5"], (), ["Leverantörsfakturor och kvitton"])
    assert "handlingstyp" in sch["required"]
    assert sch["properties"]["handlingstyp"]["enum"] == ["", "Leverantörsfakturor och kvitton"]
    for f in (mcp_server.tool_handling_klassa, mcp_server.tool_klassa_kontrollera):
        assert "handlingstyp" in inspect.signature(f).parameters
    data = json.loads(mcp_server.manual_ihp())
    assert any(t["namn"] == "Betyg och betygskataloger" and t["bevarande"] == "Bevaras" for t in data["3.1"]["typer"])
    assert "handlingstyp" in agent.bygg_systemprompt("H", "{}", "")
