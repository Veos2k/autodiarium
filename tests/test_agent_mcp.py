"""Gate (senior): agenten ordnar ALLA handlingar i inkorgen över riktig MCP (HTTP), även när larm är null.

Fel som testet fångar: bara första handlingen i inkorgen togs (FastMCP ger ett block per listelement),
och handling_klassa nekade larm = null.
"""
import asyncio
import os
import socket
import sqlite3
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(__file__))


def _ledig_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
def mcp_server(tmp_path, monkeypatch):
    import seed_demo
    db = seed_demo.seed(str(tmp_path / "demo"))
    monkeypatch.setenv("DIARIUM_DB", db)
    monkeypatch.setenv("DIARIUM_STORE", str(tmp_path / "demo" / "obj"))
    import uvicorn
    from diarium import mcp_server as m
    monkeypatch.setattr(m, "_check_rate", lambda: None)
    port = _ledig_port()
    monkeypatch.setattr(m.mcp, "_session_manager", None)  # En ny sessionshanterare per server.
    server = uvicorn.Server(uvicorn.Config(m.AuthMiddleware(m.mcp.streamable_http_app()), host="127.0.0.1",
                                           port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    monkeypatch.setenv("MCP_SERVER_URL", f"http://127.0.0.1:{port}/mcp")
    yield db
    server.should_exit = True
    t.join(5)


def test_agenten_ordnar_hela_inkorgen(mcp_server):
    db = mcp_server
    from diarium.agent import process_inkorg_once
    from diarium.intake import ingest
    from diarium.store import Store
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    store = Store(os.environ["DIARIUM_STORE"])
    nya = [ingest(c, store, f"Protokoll nummer {i} från elevrådet.".encode(), f"protokoll_{i}.txt", "text/plain")
           for i in range(3)]
    mejl = ingest(c, store, b"From: Elevradet <elevradet@skolan.example>\r\nTo: arkiv@skolan.example\r\n"
                           b"Subject: Protokoll\r\nDate: Thu, 24 Sep 2026 09:12:00 +0200\r\n\r\nProtokollet.\r\n",
                  "protokoll.eml", "application/eml")
    nya.append(mejl)
    c.commit()

    anrop = []

    async def fake_llm(prompt, system_prompt=None):
        anrop.append(prompt)
        return {"avsikt": "inkommen_handling", "allman_status": "ALLMAN", "process_kod": "9.9",
                "riktning": "INKOMMEN", "datum": "2026-09-10", "avsandare": "Elevrådet", "mottagare": "",
                "beskrivning": "Protokoll från elevrådet", "sekretess_lagrum": [], "sekretess_falt": [],
                "motivering": "Ett protokoll.", "larm": None, "taggar": []}

    asyncio.run(process_inkorg_once("demo-mcp-token", llm_func=fake_llm))
    for hid in nya:
        rad = c.execute("SELECT beskrivning, process_kod FROM handling WHERE id = ?", (hid,)).fetchone()
        assert rad["process_kod"] == "9.9" and rad["beskrivning"] == "Protokoll från elevrådet", (hid, dict(rad))
    assert len(anrop) >= len(nya)
    # Modellen svarar bara "Elevrådet". Adressen från mejlet ska stå kvar.
    assert "elevradet@skolan.example" in c.execute("SELECT avsandare FROM handling WHERE id = ?", (mejl,)).fetchone()[0]


def test_en_enda_vantande_begaran_far_forslag(mcp_server):
    """En lista med ett element kommer som ett block. Agenten ska ändå se begäran."""
    db = mcp_server
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    from diarium.agent import begaran_forslag_once, mcp_call_tool
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    c.execute("UPDATE begaran SET ai_forslag_at = '2026-09-01T00:00:00+02:00'")
    c.execute("UPDATE begaran SET ai_forslag_at = NULL WHERE id = 1")
    c.commit()

    async def fake_llm(prompt, system_prompt=None, schema=None):
        return {"sokord": ["zzzz-finns-inte"]}

    async def kor():
        async with streamablehttp_client(os.environ["MCP_SERVER_URL"],
                                         headers={"Authorization": "Bearer demo-mcp-token"}) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                ct = mcp_call_tool(s)
                assert isinstance(await ct("begaran_vantande", {}), dict), "ett element kommer som ett block"
                await begaran_forslag_once(ct, fake_llm)

    asyncio.run(kor())
    assert c.execute("SELECT ai_forslag_at FROM begaran WHERE id = 1").fetchone()[0] is not None


def test_ai_laser_hur_personen_vill_fa_handlingarna(mcp_server):
    """Beslut av användaren 2026-09-26: AI:n läser i brevet hur personen vill få handlingarna.
    En människas val går före."""
    db = mcp_server
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    from diarium.agent import begaran_forslag_once, mcp_call_tool
    from diarium.service import begaran_uppgifter
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    c.execute("UPDATE begaran SET ai_forslag_at = '2026-09-01T00:00:00+02:00'")
    c.execute("UPDATE begaran SET ai_forslag_at = NULL, status = 'NY', onskad_form = NULL WHERE id IN (1, 2)")
    c.commit()
    begaran_uppgifter(c, 2, sokande="Anna", onskad_form="PA_STALLET", aktor=("ANVANDARE", "1"))

    async def fake_llm(prompt, system_prompt=None, schema=None):
        return {"sokord": ["zzzz-finns-inte"], "onskad_form": "PAPPER"}

    async def kor():
        async with streamablehttp_client(os.environ["MCP_SERVER_URL"],
                                         headers={"Authorization": "Bearer demo-mcp-token"}) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                await begaran_forslag_once(mcp_call_tool(s), fake_llm)

    asyncio.run(kor())
    assert c.execute("SELECT onskad_form FROM begaran WHERE id = 1").fetchone()[0] == "PAPPER"
    assert c.execute("SELECT onskad_form FROM begaran WHERE id = 2").fetchone()[0] == "PA_STALLET", "människans val gäller"
