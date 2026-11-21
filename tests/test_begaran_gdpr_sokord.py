"""L3: AI-stödet söker på avsändarens e-postadress vid en begäran om registerutdrag, och rutan säger vad det sökte på.

Plan: docs/plan/2026-11-12_lankar_och_begaran_vy.md. (tests/test_begaran_ai.py är en grind som inte ändras.)
"""
import asyncio
import json
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))


@pytest.fixture
def demo(tmp_path, monkeypatch, seedmall):
    import seed_demo
    db = seed_demo.seed_kopia(str(tmp_path / "demo"), seedmall)
    monkeypatch.setenv("DIARIUM_DB", db)
    monkeypatch.setenv("DIARIUM_STORE", str(tmp_path / "demo" / "obj"))
    from diarium import mcp_server
    monkeypatch.setattr(mcp_server, "_check_rate", lambda: None)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    yield c, db
    c.close()


async def call_tool(namn, args):
    from diarium.mcp_server import mcp
    fn = mcp._tool_manager._tools[namn].fn
    return json.loads(json.dumps(fn(**args), default=str))


async def _llm_utan_sokord(prompt, system_prompt=None, schema=None):
    """Modellen hittar inget namn i brevet och ger inga sökord."""
    props = (schema or {}).get("properties", {})
    if "sokord" in props:
        return {"sokord": [], "onskad_form": "", "sokande": ""}
    if "val" in props:
        return {"val": []}
    return {}


def test_gdpr_soker_pa_avsandarens_adress_och_rutan_visar_det(demo):
    import seed_demo
    from diarium import service as s
    from diarium.agent import begaran_forslag_once
    from diarium.intake import ingest
    from diarium.store import get_store
    c, db = demo
    hid = ingest(c, get_store(), seed_demo._eml(23, "Okänd Person <okand.person@example.se>", "Registerutdrag",
                                                "Hej! Jag vill ha ett registerutdrag med alla uppgifter ni har om mig."),
                 "mejl_gdpr.eml", "application/eml")
    bid, _ = s.begaran_skapa(c, kalla_handling_id=hid, text="Registerutdrag.", kanal="MEJL", typ="GDPR", aktor=("AI", "AI"))
    c.commit()
    asyncio.run(begaran_forslag_once(call_tool, _llm_utan_sokord))
    c.commit()
    rad = c.execute("SELECT ai_forslag_at, ai_sokord FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert rad["ai_forslag_at"], "AI-stödet är klart"
    assert "okand.person@example.se" in (rad["ai_sokord"] or ""), rad["ai_sokord"]
    # Sidan visar sökordet i rutan AI-stödet (T4).
    from fastapi.testclient import TestClient
    from diarium.api import app
    from test_ui_flows import logga_in
    with TestClient(app) as client:
        logga_in(client, "ADMIN")
        sida = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    ruta = sida.select_one("#valda .ai-ruta")
    assert ruta and "okand.person@example.se" in [x.get_text(strip=True) for x in ruta.select(".sokord")], ruta
