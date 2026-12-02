"""BV1–BV9: AI-stödet söker i flera varv efter handlingarna i en begäran (docs/plan/2026-12-02_begaran_ai_soker_i_varv.md).

Modellen är ett manus (ingen riktig modell). tests/test_begaran_ai.py är en grind som inte ändras.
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
    yield c
    c.close()


ANROP = []


async def call_tool(namn, args):
    """Som agentens MCP-anrop, men i processen. Svaret går genom JSON som över nätet."""
    from diarium.mcp_server import mcp
    ANROP.append((namn, args))
    fn = mcp._tool_manager._tools[namn].fn
    return json.loads(json.dumps(fn(**args), default=str))


def _alkoholfallet(c):
    """Demons fall 2026-12-02: en orosanmälan där bara texten och ärendets rubrik säger alkohol, och en begäran om
    skolans handlingar som rör alkohol."""
    import seed_demo
    from diarium import service as s
    from diarium.intake import ingest
    from diarium.store import get_store
    hid = ingest(c, get_store(), seed_demo._eml(24, "Personal <v.e@skolan.example>", "Oro för elev",
                 "Tror att en elev i år 9 använder alkohol och är berusad under skoltid. Hon luktade alkohol."),
                 "oro.eml", "application/eml")
    with c:  # Som när registratorn har skrivit beskrivningen och markerat handlingen på dess sida.
        c.execute("UPDATE handling SET beskrivning = 'Anmälan om oro för elev – årskurs 9', "
                  "sekretess_lagrum = '[\"OSL 23:2 st.2\"]' WHERE id = ?", (hid,))
    aid = s.arende_skapa(c, "Anmälan om oro för alkohol eller droger, 9A", aktor=("ANVANDARE", "1"))
    aid = aid[0] if isinstance(aid, tuple) else aid
    s.handling_koppla(c, hid, aid, aktor=("ANVANDARE", "1"))
    bid, _ = s.begaran_skapa(c, text="Kopior av skolans sparade handlingar som rör alkohol.", kanal="TELEFON",
                             typ="TF", aktor=("ANVANDARE", "1"))
    c.commit()
    return bid, hid


def _manus(steg, val=None):
    """En modell som svarar efter manus: steg är en lista med svar (eller funktioner av prompten) för varven."""
    fragor = {"varv": [], "val": []}

    async def llm(prompt, system_prompt=None, schema=None):
        props = (schema or {}).get("properties", {})
        if "sokord" in props:
            fragor["varv"].append((prompt, schema))
            n = len(fragor["varv"]) - 1
            sv = steg[min(n, len(steg) - 1)]
            return sv(prompt) if callable(sv) else sv
        if "val" in props:
            fragor["val"].append((prompt, schema))
            return {"val": val or []}
        if "rutor" in props:
            return {"rutor": []}
        if "passar" in props:
            return {"passar": "JA", "lagrum": "", "skal": ""}
        return {}
    return llm, fragor


def _begaran_sok():
    return [a for n, a in ANROP if n == "begaran_sok"]


def test_alkoholfallet_hittas_via_rubrik_och_utdrag(demo):
    from diarium.agent import begaran_forslag_once
    c = demo
    bid, hid = _alkoholfallet(c)
    ANROP.clear()
    llm, fragor = _manus([
        {"sokord": ["alkohol"], "onskad_form": "", "sokande": "", "anteckning": "Börjar brett.", "klar": False},
        {"sokord": ["alkohol", "berusad"], "nasta_sida": [], "las": [hid], "troliga": [hid],
         "anteckning": "Orosanmälan om alkohol.", "klar": False},
        {"sokord": [], "nasta_sida": [], "las": [], "troliga": [hid], "anteckning": "", "klar": True},
    ], val=[{"handling_id": hid, "status": "DELVIS", "lagrum": "OSL 23:2 st.2", "skal": "Anmälan om alkohol.",
             "motivering": "Elevens uppgifter maskas."}])
    asyncio.run(begaran_forslag_once(call_tool, llm))
    c.commit()
    assert len(fragor["varv"]) == 3, "tre varv: söka, titta och läsa, klar"
    varv2 = fragor["varv"][1][0]
    rad = next(r for r in varv2.splitlines() if f"[{hid}]" in r)
    assert "Anmälan om oro för alkohol eller droger, 9A" in rad, "ärendets rubrik syns i träffen (BV3)"
    assert "Sekretessmarkering: OSL 23:2 st.2" in rad, "markeringen som lista, inte tecken för tecken"
    assert "berusad" in rad.lower() or "luktade alkohol" in rad.lower(), "ett utdrag ur texten (BV3)"
    assert "Börjar brett." in varv2, "anteckningen följer med till nästa varv"
    assert "luktade alkohol" in fragor["varv"][2][0].lower(), "den lästa texten står i nästa varv (BV4)"
    assert [a["fraga"] for a in _begaran_sok()] == ["alkohol", "berusad"], "samma sökord söks inte två gånger (BV2)"
    assert all(a["begaran_id"] == bid for a in _begaran_sok())
    val_prompt, val_schema = fragor["val"][0]
    assert hid in val_schema["properties"]["val"]["items"]["properties"]["handling_id"]["enum"]
    assert "Anmälan om oro för alkohol eller droger, 9A" in val_prompt
    b = c.execute("SELECT ai_sokord, ai_fel FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert json.loads(b["ai_sokord"]) == ["alkohol", "berusad"] and not b["ai_fel"]
    rader = c.execute("SELECT handling_id, kalla FROM begaran_handling WHERE begaran_id = ?", (bid,)).fetchall()
    assert [(r["handling_id"], r["kalla"]) for r in rader] == [(hid, "AI")]


def test_taket_galler_aven_nar_modellen_aldrig_blir_klar(demo):
    # Ändrat medvetet (2026-12-02, användaren: för långsamt): högst 4 varv, 15 sökord i första varvet och 6 sedan (BV2).
    from diarium.agent import begaran_forslag_once
    c = demo
    bid, hid = _alkoholfallet(c)
    ANROP.clear()
    raknare = iter(range(1000))
    # Ny trolig varje varv: varven slutar inte för att listan står still, bara vid taket.
    llm, fragor = _manus([lambda p: {"sokord": [f"ord{next(raknare)}" for _ in range(20)],
                                     "troliga": [hid] if f"[{hid}]" in p and next(raknare) % 2 else [], "klar": False}])
    asyncio.run(begaran_forslag_once(call_tool, llm))
    c.commit()
    assert len(fragor["varv"]) <= 4, "högst 4 varv (BV2)"
    assert len(_begaran_sok()) <= 30, "högst 30 sökningar (BV2)"
    assert fragor["varv"][0][1]["properties"]["sokord"]["maxItems"] == 15
    for _, schema in fragor["varv"][1:]:
        assert schema["properties"]["sokord"]["maxItems"] <= 6
    b = c.execute("SELECT ai_forslag_at, ai_sokord, ai_fel FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert b["ai_forslag_at"] and not b["ai_fel"]
    assert len(json.loads(b["ai_sokord"])) == len(_begaran_sok()), "alla sökord sparas och visas (BV6)"


def test_varven_slutar_nar_de_troliga_inte_andras(demo):
    """BV2: ger ett varv samma troliga som varvet före, har den senaste sökningen inte gett något nytt. Då slutar
    sökningen, också när modellen vill söka mer (provbänken 2026-12-02: rätt handlingar fanns redan efter varv 2)."""
    from diarium.agent import begaran_forslag_once
    c = demo
    bid, hid = _alkoholfallet(c)
    ANROP.clear()
    llm, fragor = _manus([
        {"sokord": ["alkohol"], "klar": False},
        {"sokord": ["berusad"], "troliga": [hid], "klar": False},
        {"sokord": ["sprit", "fylla"], "troliga": [hid], "klar": False},
        {"sokord": ["vin"], "troliga": [hid], "klar": False},
    ])
    asyncio.run(begaran_forslag_once(call_tool, llm))
    assert len(fragor["varv"]) == 3
    assert [a["fraga"] for a in _begaran_sok()] == ["alkohol", "berusad"], "varv 3:s sökord söks inte"


def test_ai_stodet_i_en_begaran_tanker_aldrig(monkeypatch):
    """BV10 (beslut av användaren 2026-12-02): sökningen, valet och granskningen i en begäran går utan tanke, också
    när demon har DIARIUM_AI_NIVA=low. Ändrat medvetet (2026-12-02): förut gick granskningen med tanke (ett eget
    sok_llm för sökningen); användaren valde utan tanke också där efter provbänken tools/granskning_prov."""
    import httpx
    from diarium import agent
    anrop = []

    class Svar:
        status_code = 200
        def raise_for_status(self):
            pass
        def json(self):
            return {"choices": [{"message": {"content": '{"ok": 1}'}, "finish_reason": "stop"}]}

    class Klient:
        def __init__(self, *a, **k):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            pass
        async def post(self, url, headers=None, json=None):
            anrop.append(json)
            return Svar()

    monkeypatch.setattr(httpx, "AsyncClient", Klient)
    monkeypatch.setenv("DIARIUM_AI_NIVA", "low")
    assert asyncio.run(agent.ASK_LLM_UTAN_TANKE("fråga", "system", {"type": "object"})) == {"ok": 1}
    assert anrop[0]["chat_template_kwargs"] == {"enable_thinking": False} and "reasoning_effort" not in anrop[0]


def test_nasta_sida_och_antalet_traffar(demo, monkeypatch):
    from diarium import service
    from diarium.agent import begaran_forslag_once
    monkeypatch.setattr(service, "BEGARAN_SOK_PER_SIDA", 5)  # demon har för få handlingar för sidor om 20
    c = demo
    bid, _ = _alkoholfallet(c)
    ANROP.clear()
    llm, fragor = _manus([
        {"sokord": ["skolan"], "klar": False},
        {"sokord": [], "nasta_sida": ["skolan"], "klar": False},
        {"klar": True},
    ])
    asyncio.run(begaran_forslag_once(call_tool, llm))
    assert [(a["fraga"], a.get("sida", 1)) for a in _begaran_sok()] == [("skolan", 1), ("skolan", 2)]
    antal = asyncio.run(call_tool("begaran_sok", {"begaran_id": bid, "fraga": "skolan"}))["antal"]
    assert antal > 10
    assert f"visar 1–5 av {antal}" in fragor["varv"][1][0]
    assert f"visar 6–10 av {antal}" in fragor["varv"][2][0]
    assert "nasta_sida" in fragor["varv"][1][1]["properties"]


def test_sok_ger_sekretessmarkeringen_som_lista(demo):
    c = demo
    _, hid = _alkoholfallet(c)
    traffar = asyncio.run(call_tool("sok", {"fraga": "alkohol"}))
    t = next(x for x in traffar if x["id"] == hid)
    assert t["sekretess_lagrum"] == ["OSL 23:2 st.2"]


def test_begransad_handling_nar_aldrig_modellen_men_rutan_sager_det(demo):
    """BV7 och BV8. Registratorn begränsar behandlingen på handlingens sida (HTTP)."""
    from fastapi.testclient import TestClient
    from diarium.agent import begaran_forslag_once
    from diarium.api import app
    from test_ui_flows import logga_in
    c = demo
    bid, hid = _alkoholfallet(c)
    with TestClient(app) as client:
        logga_in(client, "ADMIN")
        r = client.post(f"/api/handlingar/{hid}/begransa", data={"skal": "Personen bestrider att uppgifterna stämmer."},
                        headers={"X-CSRF": client.cookies.get("csrf", "")})
        assert r.status_code == 204, r.text
    ANROP.clear()
    llm, fragor = _manus([
        {"sokord": ["alkohol"], "klar": False},
        lambda p: {"sokord": [], "las": [], "klar": True},
    ])
    asyncio.run(begaran_forslag_once(call_tool, llm))
    c.commit()
    for p, schema in fragor["varv"] + fragor["val"]:
        assert f"[{hid}]" not in p and "begränsad" not in p.lower(), "modellen får varken handlingen eller antalet"
        assert str(hid) not in json.dumps(schema)
    assert not c.execute("SELECT 1 FROM begaran_handling WHERE begaran_id = ? AND handling_id = ?", (bid, hid)).fetchone()
    with TestClient(app) as client:
        logga_in(client, "ADMIN")
        sida = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
        ruta = sida.select_one("#valda .ai-ruta")
        assert ruta, sida
        not_ = ruta.select_one("#ai-begransade")
        assert not_ and "1 handling med begränsad behandling" in not_.get_text(" ", strip=True), ruta
        assert not_.select_one(f'a[href="/handlingar/{hid}"]'), "länk så att en människa prövar den själv"
    with TestClient(app) as client:
        logga_in(client, "REVISOR")
        assert client.get(f"/begaran/{bid}").status_code == 403


def test_begransad_handling_ar_ingen_kandidat_fran_tidigare_kontakt(demo):
    """BV7: också handlingarna i samma ärende som tidigare kontakt (begaran_vantande) hoppar över en begränsad."""
    from diarium import service as s
    from test_begaran_ai import _ny_begaran_fran_karin, _utredning
    c = demo
    bid, _ = _ny_begaran_fran_karin(c)
    uid, _ = _utredning(c)
    b = next(x for x in asyncio.run(call_tool("begaran_vantande", {})) if x["id"] == bid)
    assert uid in {k["id"] for k in b["kandidater"]}
    s.handling_begransa(c, uid, "Personen bestrider att uppgifterna stämmer.", 1)
    b = next(x for x in asyncio.run(call_tool("begaran_vantande", {})) if x["id"] == bid)
    assert uid not in {k["id"] for k in b["kandidater"]} | {h["id"] for h in b["bakgrund"]}
