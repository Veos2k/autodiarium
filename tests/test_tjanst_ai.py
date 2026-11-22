"""AI-förslag och sökning när en tjänstebegäran prövas (TJ13–TJ19, docs/plan/2026-11-19_tjanstebehov.md).

Användaren 2026-11-20: AI-stödet har redan sökt och föreslår vilka handlingar som ska lämnas ut eller inte. I bästa
fall godkänner den som prövar förslaget direkt; annars söker hen med den vanliga sökningen på samma sida, lägger till
eller tar bort, och godkänner. AI-steget körs via MCP-verktygen i processen, som i test_begaran_ai.py; resten via HTTP
(AGENTS.md T1), med de roller som inte får (T3) och det som syns på sidan (T4)."""
import asyncio
import json
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401
from test_tjanst import BEGARAN, LISA, _h, _markera, _ny, _roll, _sql, mejl  # noqa: E402,F401

NR = "2026-0004"            # demons ärende med anmälan (1) och utredning (14) om kränkning, 23 kap. 2 § andra stycket
ANMALAN, UTREDNING, FRANVARO = 1, 14, 4    # FRANVARO: i ett annat ärende, hittas bara med sökning


@pytest.fixture(autouse=True)
def _utan_grans(monkeypatch):
    from diarium import mcp_server
    monkeypatch.setattr(mcp_server, "_check_rate", lambda: None)


async def call_tool(namn, args):
    """Som agentens MCP-anrop, men i processen. Svaret går genom JSON som över nätet."""
    from diarium.mcp_server import mcp
    fn = mcp._tool_manager._tools[namn].fn
    return json.loads(json.dumps(fn(**args), default=str))


def _fake(logg, val=None, fel=False):
    async def llm(prompt, system_prompt=None, schema=None):
        logg.append(prompt)
        if fel:
            raise RuntimeError("modellen svarar inte")
        props = (schema or {}).get("properties", {})
        if "personer" in props:  # steg 1 (TJ20): begäran nämner ingen elev
            return {"personer": [], "sokord": ["Frånvaroanmälan"]}
        if "val" in props:
            return {"val": val if val is not None else [
                {"handling_id": UTREDNING, "lamna": True, "skal": "Utredningen som mentorn behöver för åtgärderna."},
                {"handling_id": ANMALAN, "lamna": False, "skal": "Anmälan behövs inte för åtgärderna."},
                {"handling_id": FRANVARO, "lamna": False, "skal": "Gäller en annan elev."},
                {"handling_id": 999999, "lamna": True, "skal": "påhittad"},
            ]}
        raise AssertionError(f"oväntat schema {schema}")
    return llm


def _ai(llm):
    from diarium.agent import tjanst_forslag_once
    asyncio.run(tjanst_forslag_once(call_tool, llm))


def _begaran(client, db):
    return _ny(client, db, {**BEGARAN, "arende_nr": NR})


def _sida(c, tid, q=None):
    r = c.get(f"/tjanst/{tid}" + (f"?q={q}" if q else ""))
    assert r.status_code == 200, r.text[:300]
    return BeautifulSoup(r.text, "html.parser")


def _ikryssade(s):
    """Det webbläsaren skickar med Lämna ut de valda: de ikryssade rutorna i urvalet."""
    return sorted(int(i["value"]) for i in s.select("form#tjanst-lamna input[name=handling_id]") if i.has_attr("checked"))


def _godkann(c, tid, ids):
    return c.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "lamna", "handling_id": [str(i) for i in ids], "behov": "1"},
                  headers=_h(c))


def _utlamnat(db, tid):
    return sorted(r["handling_id"] for r in _sql(db, "SELECT handling_id FROM tjanstebegaran_handling WHERE "
                                                     "tjanstebegaran_id = ? AND status = 'UTLAMNAD'", (tid,)))


def test_ai_far_begaran_men_aldrig_adressen(env, mejl):
    """TJ13, TJ20, TJ24: underlaget är vad, varför, uppdraget och ärendet; kandidaterna är ärendets handlingar. Ingen
    e-postadress."""
    client, db = env
    tid = _begaran(client, db)
    lista = asyncio.run(call_tool("tjanst_vantande", {}))
    t = next(x for x in lista if x["id"] == tid)
    assert t["vad"] == BEGARAN["vad"] and t["varfor"] == BEGARAN["varfor"] and t["arende_nr"] == NR and t["uppdrag"]
    # Ändrat medvetet (2026-11-20 kväll, TJ20–TJ24): kandidaterna tas fram av verktyget tjanst_kandidater efter namnen,
    # och sökorden används inte när personen har angett ett ärende (förut kom Frånvaroanmälan med via sökordet).
    k = asyncio.run(call_tool("tjanst_kandidater", {"tjanstebegaran_id": tid, "personer": [], "sokord": ["Frånvaroanmälan"]}))
    assert {c["id"] for c in k["kandidater"]} == {ANMALAN, UTREDNING}
    assert {c["styrka"] for c in k["kandidater"]} == {"STARK"}
    assert LISA not in json.dumps(k)
    assert LISA not in json.dumps(lista) and "epost" not in t
    logg = []
    _ai(_fake(logg))
    assert logg and not any(LISA in p for p in logg)
    assert all(x["id"] != tid for x in asyncio.run(call_tool("tjanst_vantande", {}))), "en gång per begäran"


def test_forslaget_blir_urvalet_och_kan_godkannas_direkt(env, mejl):
    """TJ14, TJ15, TJ17: det AI-stödet vill lämna ut är ikryssat, resten okryssat, med skälen. Inget lämnas ut av AI:n.
    Den som prövar godkänner med ett klick."""
    client, db = env
    tid = _begaran(client, db)
    _ai(_fake([]))
    assert _sql(db, "SELECT status FROM tjanstebegaran WHERE id = ?", (tid,))[0]["status"] == "NY"
    assert _utlamnat(db, tid) == [], "AI-stödet lämnar aldrig ut"
    assert _sql(db, "SELECT COUNT(*) AS n FROM audit_logg WHERE atgard = 'TJANST_AI_FORSLAG'")[0]["n"] == 1
    rektor = _roll("BESLUTSFATTARE")
    s = _sida(rektor, tid)
    urval = s.select_one("#tjanst-urval")
    assert "AI-stödet" in urval.get_text()
    assert _ikryssade(s) == [UTREDNING]
    assert "Anmälan behövs inte" in urval.select_one(f"#tu-{ANMALAN}").get_text()
    assert "mentorn behöver" in urval.select_one(f"#tu-{UTREDNING}").get_text()
    assert not urval.select_one("#tu-999999")
    assert _godkann(rektor, tid, _ikryssade(s)).status_code in (200, 204, 303)
    assert _utlamnat(db, tid) == [UTREDNING]
    # Personen ser aldrig förslaget (TJ19).
    m = client.get("/lamna-in/mina").text
    assert "AI" not in BeautifulSoup(m, "html.parser").select_one(f"#tjanst-{tid}").get_text()


def test_soka_lagga_till_och_ta_bort_pa_samma_sida(env, mejl):
    """TJ15, TJ16: den vanliga sökningen på samma sida; lägg till en träff, kryssa ur ett förslag. Varje ändring sparas,
    så sidan är som man lämnade den. Godkänn lämnar ut precis urvalet."""
    client, db = env
    tid = _begaran(client, db)
    _ai(_fake([]))
    reg = _roll("ADMIN")
    s = _sida(reg, tid, "Frånvaroanmälan")
    traff = s.select_one(f"#tjanst-traffar #th-{FRANVARO}")
    assert traff and traff.select_one(f'input[name=handling_id][value="{FRANVARO}"]')
    assert s.select_one('form.tjanst-sok input[name=q]')["value"] == "Frånvaroanmälan"
    r = reg.post(f"/api/tjanst/{tid}/urval", data={"handling_id": [str(FRANVARO)]}, headers=_h(reg))
    assert r.status_code == 200, r.text[:200]
    # Kryssa ur utredningen: htmx skickar formulärets ikryssade rutor, utan den som kryssades ur.
    r = reg.post(f"/api/tjanst/{tid}/urval/{UTREDNING}", data={"handling_id": [str(FRANVARO)], "atgard": "lamna"},
                 headers=_h(reg))
    assert r.status_code == 204 and r.headers.get("X-Ingen-Omladdning")
    s = _sida(reg, tid)
    assert _ikryssade(s) == [FRANVARO], "sparat: sidan är som man lämnade den"
    # Ändrat medvetet (2026-11-20 kväll, TJ24): AI-stödet söker inte på sökord när ett ärende är angivet, så
    # frånvaroanmälan är inte med i förslaget. Raden visar att en människa lade till den, och förslagets skäl står kvar.
    assert "Du lade till den" in s.select_one(f"#tu-{FRANVARO}").get_text()
    assert "Anmälan behövs inte" in s.select_one(f"#tu-{ANMALAN}").get_text(), "AI-stödets skäl står kvar"
    # Kryssa i igen.
    r = reg.post(f"/api/tjanst/{tid}/urval/{UTREDNING}", data={"handling_id": [str(FRANVARO), str(UTREDNING)]},
                 headers=_h(reg))
    assert r.status_code == 204
    assert _ikryssade(_sida(reg, tid)) == [FRANVARO, UTREDNING]
    # AI-stödet skriver aldrig över det en människa valt (TJ14).
    _ai(_fake([], val=[{"handling_id": FRANVARO, "lamna": False, "skal": "nej"}]))
    assert _ikryssade(_sida(reg, tid)) == [FRANVARO, UTREDNING]
    assert _godkann(reg, tid, _ikryssade(_sida(reg, tid))).status_code in (200, 204, 303)
    assert _utlamnat(db, tid) == [FRANVARO, UTREDNING]
    assert reg.post(f"/api/tjanst/{tid}/urval", data={"handling_id": ["1"]}, headers=_h(reg)).status_code == 409
    assert reg.post(f"/api/tjanst/{tid}/urval/{ANMALAN}", data={}, headers=_h(reg)).status_code == 409


def test_arendenummer_i_sokningen_visar_arendets_handlingar(env, mejl):
    # Ändrat (2026-11-22, regel T2, användarens val Alternativ A): EHT ser bara elevärenden och elevhälsans
    # sekretess (23 kap. 2 § OSL / process 3.3); allmänna diarieärenden (som 2026-0005, process 3.1) söks av
    # beslutsfattare/registrator.
    client, db = env
    tid = _begaran(client, db)
    s = _sida(_roll("BESLUTSFATTARE"), tid, "2026-0005")
    assert s.select_one(f"#tjanst-traffar #th-{FRANVARO}")
    s_eht = _sida(_roll("EHT"), tid, "2026-0005")
    assert not s_eht.select_one(f"#tjanst-traffar #th-{FRANVARO}")


def test_sparrad_foreslas_aldrig_och_gar_inte_att_lagga_till(env, mejl):
    client, db = env
    tid = _begaran(client, db)
    _markera(db, UTREDNING, '["OSL 25:1"]')
    _ai(_fake([]))
    s = _sida(_roll("BESLUTSFATTARE"), tid)
    assert UTREDNING not in _ikryssade(s)
    rad = s.select_one(f"#tu-{UTREDNING}")
    assert rad is None or not rad.select_one("input[name=handling_id]")
    eht = _roll("EHT")
    r = eht.post(f"/api/tjanst/{tid}/urval", data={"handling_id": [str(UTREDNING)]}, headers=_h(eht))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "handling_id"


def test_utan_forslag_och_fel_roller(env, mejl):
    """TJ18: utan förslag säger sidan det och sökningen fungerar. Revisorn och huvudmannen får inte röra urvalet."""
    client, db = env
    tid = _begaran(client, db)
    s = _sida(_roll("BESLUTSFATTARE"), tid, "Frånvaroanmälan")
    assert s.select_one("#tjanst-ai-inget") and s.select_one(f"#tjanst-traffar #th-{FRANVARO}")
    _ai(_fake([], fel=True))
    s = _sida(_roll("BESLUTSFATTARE"), tid)
    assert s.select_one("#tjanst-ai-fel")
    for roll in ("REVISOR", "HUVUDMAN"):
        c = _roll(roll)
        assert c.post(f"/api/tjanst/{tid}/urval", data={"handling_id": ["4"]}, headers=_h(c)).status_code == 403, roll
        assert c.post(f"/api/tjanst/{tid}/urval/4", data={}, headers=_h(c)).status_code == 403, roll
    assert _sql(db, "SELECT COUNT(*) AS n FROM tjanstebegaran_urval")[0]["n"] == 0
