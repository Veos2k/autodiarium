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
def mcp_server(tmp_path, monkeypatch, seedmall):
    import seed_demo
    db = seed_demo.seed_kopia(str(tmp_path / "demo"), seedmall)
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


def test_modellen_faller_bort_i_bekraftelsen_registratorn_far_anda_fragan(mcp_server):
    """Första passet sa begäran och den andra frågan fick inget svar: handlingen ska inte gå att godkänna i klump."""
    from diarium.agent import process_inkorg_once
    from diarium.intake import ingest
    from diarium.store import Store
    c = sqlite3.connect(mcp_server)
    store = Store(os.environ["DIARIUM_STORE"])
    hid = {typ: ingest(c, store, text.encode(), f"{typ}.txt", "text/plain") for typ, text in
           (("TF", "Jag vill ta del av protokollen."), ("GDPR", "Jag vill ha mina personuppgifter."))}
    c.commit()

    async def llm(prompt, system_prompt=None, schema=None):
        if "begar" in (schema or {}).get("properties", {}):
            raise RuntimeError("503 Service Unavailable")
        return {"avsikt": "gdpr_begaran" if "personuppgifter." in prompt else "tf_begaran", "allman_status": "ALLMAN",
                "process_kod": "1.2", "riktning": "INKOMMEN", "datum": "2026-09-10", "avsandare": "Anna", "mottagare": "",
                "beskrivning": "Begäran", "sekretess_lagrum": [], "sekretess_falt": [], "motivering": "En begäran.",
                "larm": None, "taggar": []}

    asyncio.run(process_inkorg_once("demo-mcp-token", llm_func=llm))
    for typ, h in hid.items():
        assert c.execute("SELECT process_kod, ai_begaran FROM handling WHERE id = ?", (h,)).fetchone() == ("1.2", typ)


def test_en_enda_vantande_begaran_far_forslag(mcp_server):
    """En lista med ett element kommer som ett block. Agenten ska ändå se begäran."""
    db = mcp_server
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    from diarium.agent import begaran_forslag_once, mcp_call_tool
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    c.execute("UPDATE begaran SET ai_forslag_at = '2026-09-01T00:00:00+02:00'")
    c.execute("UPDATE begaran SET ai_forslag_at = NULL WHERE id = 1")
    c.commit()

    async def fake_llm(prompt, system_prompt=None, schema=None):
        return {"sokord": ["zzzz-finns-inte"]}

    async def kor():
        async with httpx.AsyncClient(headers={"Authorization": "Bearer demo-mcp-token"}) as hc:
            async with streamable_http_client(os.environ["MCP_SERVER_URL"], http_client=hc) as (r, w, _):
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
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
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
        async with httpx.AsyncClient(headers={"Authorization": "Bearer demo-mcp-token"}) as hc:
            async with streamable_http_client(os.environ["MCP_SERVER_URL"], http_client=hc) as (r, w, _):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    await begaran_forslag_once(mcp_call_tool(s), fake_llm)

    asyncio.run(kor())
    assert c.execute("SELECT onskad_form FROM begaran WHERE id = 1").fetchone()[0] == "PAPPER"
    assert c.execute("SELECT onskad_form FROM begaran WHERE id = 2").fetchone()[0] == "PA_STALLET", "människans val gäller"



def test_ai_laser_vem_som_begar(mcp_server):
    """Fel i demon 2026-10-16: begäran 4 fick bara e-postadressen som sökande, fast mejlet var undertecknat Karin Lund.
    AI:n läser namnet ur texten. Har en människa redan skrivit ett namn, gäller det."""
    db = mcp_server
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    from diarium.agent import begaran_forslag_once, mcp_call_tool
    from diarium.service import begaran_uppgifter
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    c.execute("UPDATE begaran SET ai_forslag_at = '2026-09-01T00:00:00+02:00'")
    c.execute("UPDATE begaran SET ai_forslag_at = NULL, status = 'NY', sokande = NULL WHERE id IN (1, 2)")
    c.commit()
    begaran_uppgifter(c, 2, sokande="Anna", aktor=("ANVANDARE", "1"))
    fragor = []

    async def fake_llm(prompt, system_prompt=None, schema=None):
        fragor.append(schema)
        return {"sokord": ["zzzz-finns-inte"], "onskad_form": "", "sokande": "Karin Lund"}

    async def kor():
        async with httpx.AsyncClient(headers={"Authorization": "Bearer demo-mcp-token"}) as hc:
            async with streamable_http_client(os.environ["MCP_SERVER_URL"], http_client=hc) as (r, w, _):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    await begaran_forslag_once(mcp_call_tool(s), fake_llm)

    asyncio.run(kor())
    assert "sokande" in fragor[0]["required"]
    assert c.execute("SELECT sokande FROM begaran WHERE id = 1").fetchone()[0] == "Karin Lund"
    assert c.execute("SELECT sokande FROM begaran WHERE id = 2").fetchone()[0] == "Anna", "människans namn gäller"


# --- Andra passet: AI:n prövar sin egen sekretessmarkering (beslut av användaren 2026-09-27) ---

def _kontroll(svar):
    """Fejkad LLM som svarar med ett givet ord."""
    async def llm(prompt, system_prompt=None, schema=None):
        assert "galler_inte" in prompt or "Sekretesskatalog" in prompt
        assert schema["properties"]["battre_lagrum"]["enum"][0] == "INGET", "modellen ska välja ur katalogen"
        return svar
    return llm


def test_ai_provar_sin_egen_sekretessmarkering():
    """Handling 9 fick OSL 23:1 (förskola) fast mejlet gällde en elev i grundskolan.
    Andra passet ska rätta grannparagrafen, och aldrig ta bort markeringen."""
    import asyncio
    from diarium.agent import kontrollera_lagrum
    kor = lambda svar, lagrum="OSL 23:1": asyncio.run(  # noqa: E731
        kontrollera_lagrum("katalog", "Mejl om en elevs närvaro", lagrum, "motivering", _kontroll(svar)))

    # Passar: markeringen står kvar.
    assert kor({"passar": "JA", "battre_lagrum": "INGET", "skal": "stämmer"}) == ("OSL 23:1", False, "stämmer")

    # Fel grannparagraf: rättas till den som AI:n väljer ur katalogen.
    assert kor({"passar": "NEJ", "battre_lagrum": "OSL 23:2 st.2", "skal": "gäller skola"}) == \
        ("OSL 23:2 st.2", False, "gäller skola")

    # Ingen paragraf passar, eller AI:n är osäker: markeringen står kvar, men flaggas.
    for svar in ({"passar": "NEJ", "battre_lagrum": "INGET", "skal": "ingen passar"},
                 {"passar": "OSAKER", "battre_lagrum": "INGET", "skal": "vet ej"}):
        lagrum, osaker, _ = kor(svar)
        assert (lagrum, osaker) == ("OSL 23:1", True), "markeringen tas aldrig bort av AI:n"

    # Utan markering görs ingen kontroll, och ett fel i LLM:en flaggas som osäkert.
    assert kontrollera_lagrum.__doc__ and asyncio.run(kontrollera_lagrum("k", "t", "", "m", _kontroll({}))) == ("", False, "")

    async def trasig(*a, **kw):
        raise RuntimeError("nere")
    assert asyncio.run(kontrollera_lagrum("k", "t", "OSL 23:1", "m", trasig))[1] is True


def test_ai_tanker_innan_den_svarar(monkeypatch):
    """Användaren 2026-09-27: modellen ska resonera innan den klassar. Går att stänga av."""
    import asyncio
    import diarium.agent as agent
    skickat = {}

    class FejkSvar:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"choices": [{"message": {"content": "{}"}}]}

    class FejkKlient:
        def __init__(self, **kw): skickat["timeout"] = kw.get("timeout")
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, headers=None, json=None):
            skickat["body"] = json
            return FejkSvar()

    import httpx
    monkeypatch.setattr(httpx, "AsyncClient", FejkKlient)
    asyncio.run(agent.ask_llm("fråga"))
    assert skickat["body"]["chat_template_kwargs"] == {"enable_thinking": True}
    assert skickat["timeout"] >= 900, "tänkandet tar längre tid"

    monkeypatch.setenv("DIARIUM_AI_TANK", "0")
    asyncio.run(agent.ask_llm("fråga"))
    # Avstängt måste sägas till servern: Strata-modellen tänker annars på high (provbänken 2026-10-16).
    assert skickat["body"]["chat_template_kwargs"] == {"enable_thinking": False}
