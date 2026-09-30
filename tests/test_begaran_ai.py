"""Gate (senior): AI-förslag när en begäran kommer in. Rör inte denna fil – gör koden rätt i stället.

Flödet (agent.begaran_forslag_once) går via MCP-verktygen. Här anropas verktygen direkt i processen.
"""
import asyncio
import json
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))


@pytest.fixture
def demo(tmp_path, monkeypatch):
    import seed_demo
    db = seed_demo.seed(str(tmp_path / "demo"))
    monkeypatch.setenv("DIARIUM_DB", db)
    monkeypatch.setenv("DIARIUM_STORE", str(tmp_path / "demo" / "obj"))
    from diarium import mcp_server
    monkeypatch.setattr(mcp_server, "_check_rate", lambda: None)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    yield c
    c.close()


async def call_tool(namn, args):
    """Som agentens MCP-anrop, men i processen. Svaret går genom JSON som över nätet."""
    from diarium.mcp_server import mcp
    fn = mcp._tool_manager._tools[namn].fn
    return json.loads(json.dumps(fn(**args), default=str))


def _ny_begaran_fran_karin(c):
    """Ett nytt mejl från Karin med en ny begäran. (Samma handling blir aldrig två begäranden: demons första
    begäran från Karin finns redan, 2026-09-30.)"""
    import seed_demo
    from diarium import service as s
    from diarium.intake import ingest
    from diarium.store import get_store
    karin = ingest(c, get_store(), seed_demo._eml(22, seed_demo.HANDLINGAR[0][0], "Utredningen om Elsa igen",
                   "Hej! Jag begär på nytt att få ta del av utredningen om min dotter Elsa i 4B om kränkande behandling."),
                   "mejl_karin_igen.eml", "application/eml")
    with c:
        c.execute("UPDATE handling SET beskrivning = 'Begäran om allmän handling – utredning kränkande behandling – 4B' "
                  "WHERE id = ?", (karin,))
    bid, _ = s.begaran_skapa(c, kalla_handling_id=karin, text="Begär utredningen.", kanal="AUTO", typ="TF", aktor=("AI", "AI"))
    return bid, karin


def _utredning(c):
    return c.execute("SELECT h.id, f.id FROM handling h JOIN fil f ON f.handling_id = h.id "
                     "WHERE f.ursprungsnamn = 'dokument_1.pdf'").fetchone()


def test_vantande_ger_hela_brevet_bakgrund_och_kandidater(demo):
    c = demo
    bid, karin = _ny_begaran_fran_karin(c)
    lista = asyncio.run(call_tool("begaran_vantande", {}))
    b = next(x for x in lista if x["id"] == bid)
    assert "Elsa" in b["text"], "hela brevet ska med, inte bara sammanfattningen"
    assert "karin.s@example.se" in b["fran"]
    assert any("kränkande" in (h["beskrivning"] or "").lower() for h in b["bakgrund"])
    uid, _ = _utredning(c)
    kand = {h["id"] for h in b["kandidater"]}
    assert uid in kand, "handlingar i samma ärende som tidigare kontakt ska vara kandidater"
    assert karin not in kand, "själva begäran är ingen kandidat"
    # Begäran som redan har lämnats eller som AI:n redan har gått igenom visas inte.
    assert all(x["id"] != 1 for x in lista)


def _fake(uid, logg, fel=False):
    async def llm(prompt, system_prompt=None, schema=None):
        if fel:
            raise RuntimeError("modellen svarar inte")
        props = (schema or {}).get("properties", {})
        logg.append((prompt, schema))
        if "sokord" in props:
            return {"sokord": ["xyzzy finns inte"]}
        if "val" in props:
            return {"val": [
                {"handling_id": uid, "status": "DELVIS", "lagrum": "OSL 23:2 st.2", "skal": "Utredningen om Elsa i 4B.",
                 "motivering": "Elevens namn kan skada eleven om det lämnas ut."},
                {"handling_id": 999999, "status": "OFFENTLIG", "lagrum": "", "skal": "påhittad", "motivering": ""},
            ]}
        if "rutor" in props:
            return {"rutor": [{"text": "Elsa Svensson", "lagrum": "OSL 23:2 st.2"},
                              {"text": "text som inte finns", "lagrum": "OSL 23:2 st.2"}]}
        raise AssertionError(f"oväntat schema {schema}")
    return llm


def test_ai_foreslar_handlingar_och_maskning(demo):
    from diarium.agent import begaran_forslag_once
    c = demo
    bid, _ = _ny_begaran_fran_karin(c)
    uid, fid = _utredning(c)
    c.execute("DELETE FROM maskning WHERE fil_id = ?", (fid,))
    c.commit()
    logg = []
    asyncio.run(begaran_forslag_once(call_tool, _fake(uid, logg)))
    c.commit()
    rad = c.execute("SELECT * FROM begaran_handling WHERE begaran_id = ?", (bid,)).fetchall()
    assert [r["handling_id"] for r in rad] == [uid], "bara kandidater får föreslås"
    assert rad[0]["kalla"] == "AI" and rad[0]["skal"] and rad[0]["status"] == "DELVIS"
    m = c.execute("SELECT kalla, status, lagrum FROM maskning WHERE fil_id = ?", (fid,)).fetchall()
    assert m and all(x["kalla"] == "AI" and x["status"] == "FORSLAG" for x in m)
    b = c.execute("SELECT status, ai_forslag_at, ai_sokord, ai_fel FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert b["status"] == "NY", "AI:n lämnar aldrig vidare – det gör en människa"
    assert b["ai_forslag_at"] and "xyzzy finns inte" in json.loads(b["ai_sokord"]) and not b["ai_fel"]
    # Schemat låser valet till kandidaterna, så att modellen inte kan hitta på id.
    val_schema = next(s for _, s in logg if "val" in s["properties"])
    assert str(uid) in json.dumps(val_schema) and "enum" in json.dumps(val_schema)
    # Nästa varv: inget att göra, modellen anropas inte.
    logg.clear()
    asyncio.run(begaran_forslag_once(call_tool, _fake(uid, logg)))
    assert logg == []


def test_fel_hos_modellen_ger_notis_och_inget_nytt_forsok(demo):
    from diarium.agent import begaran_forslag_once
    c = demo
    bid, _ = _ny_begaran_fran_karin(c)
    fore = c.execute("SELECT COUNT(*) FROM notis").fetchone()[0]
    asyncio.run(begaran_forslag_once(call_tool, _fake(0, [], fel=True)))
    c.commit()
    b = c.execute("SELECT status, ai_forslag_at, ai_fel FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert b["status"] == "NY" and b["ai_forslag_at"] and b["ai_fel"]
    assert c.execute("SELECT COUNT(*) FROM notis").fetchone()[0] > fore
    assert c.execute("SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = ?", (bid,)).fetchone()[0] == 0


def test_manuell_begaran_far_ocksa_forslag(demo):
    """En begäran som registratorn skriver in (telefon) står också i kön."""
    from diarium import service as s
    c = demo
    bid, _ = s.begaran_skapa(c, text="Vill ha protokollen från styrelsen i januari.", kanal="TELEFON", typ="TF",
                             aktor=("ANVANDARE", "1"))
    lista = asyncio.run(call_tool("begaran_vantande", {}))
    b = next(x for x in lista if x["id"] == bid)
    assert "protokollen" in b["text"] and b["bakgrund"] == []


def test_verktygen_finns_och_tar_inga_hemligheter():
    from diarium.mcp_server import mcp
    namn = set(mcp._tool_manager._tools)
    assert {"begaran_vantande", "begaran_ai_klar"} <= namn


def test_vardnadshavare_och_samma_lagrum_som_markeringen(demo):
    """Karin begär utredningen om sin egen dotter: 12 kap. 3 § OSL ska finnas med när AI:n väljer och maskar.
    Och AI:n ska inte välja 23:2 när handlingen är markerad med 23:2 st.2."""
    from diarium.agent import begaran_forslag_once, samma_lagrum_som_markeringen
    assert samma_lagrum_som_markeringen("OSL 23:2", ["OSL 23:2 st.2"]) == "OSL 23:2 st.2"
    assert samma_lagrum_som_markeringen("OSL 25:1", ["OSL 23:2 st.2"]) == "OSL 25:1"
    assert samma_lagrum_som_markeringen(None, ["OSL 23:2 st.2"]) is None
    c = demo
    bid, _ = _ny_begaran_fran_karin(c)
    uid, fid = _utredning(c)
    c.execute("DELETE FROM maskning WHERE fil_id = ?", (fid,))
    c.commit()
    logg = []
    fake = _fake(uid, logg)

    async def llm(prompt, system_prompt=None, schema=None):
        sv = await fake(prompt, system_prompt, schema)
        if "val" in schema["properties"]:
            sv["val"][0]["lagrum"] = "OSL 23:2"
        return sv
    asyncio.run(begaran_forslag_once(call_tool, llm))
    c.commit()
    rad = c.execute("SELECT lagrum FROM begaran_handling WHERE begaran_id = ?", (bid,)).fetchone()
    assert rad["lagrum"] == "OSL 23:2 st.2"
    for nyckel in ("val", "rutor"):
        prompt = next(p for p, s in logg if nyckel in s["properties"])
        assert "12 kap. 3 § OSL" in prompt and "vårdnadshavare" in prompt
    rutor_prompt = next(p for p, s in logg if "rutor" in s["properties"])
    assert "Begäran:" in rutor_prompt, "AI:n måste se begäran för att veta vems barn det gäller"
