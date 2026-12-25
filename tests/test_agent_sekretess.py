"""Gate (senior): AI-stödets tredje pass, känslighetsgranskning, tanke-fallback, prefix-cache och larm."""
import asyncio

import httpx

import pytest

from diarium import agent
from diarium.agent import rensa_larm
from diarium.service import klipp_vid_mening, notis_text


def test_kategorier_kanslighet_men_larm_och_klipp():
    """Kategorier -> lagrum, granska_kanslighet (+ men-krav och timeout), larmmallar, rensa_larm och klipp_vid_mening."""
    f = agent.lagrum_for_kategorier
    assert f(["HALSA"]) == ["OSL 21:1"]
    assert f(["KRANKNING_DISCIPLIN_ELEVSTOD", "HALSA"]) == ["OSL 23:2 st.2"]
    assert f(["FORSKOLEBARN_PERSONLIGT", "SOCIALTJANST_ORO_FOR_BARN"]) == ["OSL 23:1"]
    assert f(["FRITIDSHEM_PERSONLIGT", "KRANKNING_DISCIPLIN_ELEVSTOD"]) == ["OSL 23:3"]
    assert f(["ANSTALLDS_HALSA_REHAB_OMPLACERING", "HALSA"]) == ["OSL 39:2"]
    assert f(["PAHITTAD"]) == [] and f([]) == [] and f(None) == []

    async def llm_ok(prompt, system=None, schema=None):
        assert "kategorier" in schema["properties"]
        return {"kategorier": ["HALSA"], "skal": "Eleven bröt handleden."}
    lagrum, skal = asyncio.run(agent.granska_kanslighet("Adam bröt handleden på idrotten.", llm_ok))
    assert lagrum == ["OSL 21:1"] and "handleden" in skal

    async def trasig(prompt, system=None, schema=None):
        raise TimeoutError()
    # Ändrat medvetet (användaren 2026-12-25): förut blev felet ([], ""), och handlingen sparades som prövad utan att modellen hade läst den.
    with pytest.raises(TimeoutError):
        asyncio.run(agent.granska_kanslighet("text", trasig))

    anrop = []

    async def call_tool(namn, args):
        anrop.append(namn)
        return {"sekretess_att_prova": [9001], "handling_hamta": {
            "id": 9001, "filer": [{"roll": "ORIGINAL", "extraherad_text": "Melvin har dyslexi."}]}}.get(namn, {"ok": True})
    asyncio.run(agent.sekretess_natt_once(call_tool, trasig))
    assert "sekretess_forslag_spara" not in anrop and agent._SEKR_MISSLYCKADE.pop(9001)

    def svar(men, kat):
        async def _llm(prompt, system=None, schema=None):
            return {"vem": "Adam i 6B", "identifierbar": "JA", "men": men, "kategorier": kat, "skal": "s"}
        return _llm
    assert asyncio.run(agent.granska_kanslighet("Adam i 6B stukade knät.", svar("INGET", ["HALSA"])))[0] == []
    assert asyncio.run(agent.granska_kanslighet("Adam i 6B har diabetes.", svar("VISST", ["HALSA"])))[0] == ["OSL 21:1"]
    assert asyncio.run(agent.granska_kanslighet("t", svar("INGET", ["HALSA", "KRANKNING_DISCIPLIN_ELEVSTOD"])))[0] == ["OSL 23:2 st.2"]
    assert "betydande skada" in agent.GRANSKNING_SYSTEM.split("- HALSA:")[1].split("\n- ")[0]
    assert "En årskurs eller en klass ensam" in agent.GRANSKNING_SYSTEM and "redan vet vem det gäller" in agent.GRANSKNING_SYSTEM

    assert 1000 < agent.MAX_TOKENS <= 16384
    larm = agent.klassa_schema(["9.9"])["properties"]["larm"]["anyOf"][0]["enum"]
    assert {"tillsyn", "delgivning"} <= set(larm)
    prompt = agent.bygg_systemprompt("", "", "")
    for x in larm:
        assert notis_text(x) != x and x in prompt, x
    assert rensa_larm({"larm": "larm-personuppgiftsincident"})["larm"] is None
    assert rensa_larm({"larm": "tillsyn"})["larm"] == "tillsyn" and rensa_larm({"larm": None})["larm"] is None

    text = "Första meningen är kort. Andra meningen är längre och fortsätter ganska länge utan att sluta här"
    assert klipp_vid_mening(text, 500) == text and klipp_vid_mening(text, 60) == "Första meningen är kort."
    assert klipp_vid_mening("ett " * 40, 30).endswith("…") and len(klipp_vid_mening("ett " * 40, 30)) <= 30


def _mock_klient(monkeypatch, svar_fn):
    anrop = []

    class Klient:
        def __init__(self, *a, **k):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            pass
        async def post(self, url, headers=None, json=None):
            anrop.append(dict(json))
            return svar_fn(json)

    monkeypatch.setattr(httpx, "AsyncClient", Klient)
    return anrop


def test_ask_llm_tanke_fallbacks_och_502(monkeypatch):
    """Tomt svar (length eller stop) eller 502 med tanke -> steg 2 med thinking low -> steg 3 utan tanke (beslut av användaren 2026-12-16)."""
    class Svar:
        def __init__(self, status, data):
            self.status_code, self._data = status, data
        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError(str(self.status_code), request=None, response=None)
        def json(self):
            return self._data

    # 1. length utan svar -> thinking low -> fallback utan tanke (beslut av användaren 2026-12-16).
    a1 = _mock_klient(monkeypatch, lambda b: Svar(200, {"choices": [{"message": {"content": ""}, "finish_reason": "length"}]}
                                                  if b.get("chat_template_kwargs", {}).get("enable_thinking")
                                                  else {"choices": [{"message": {"content": '{"ok": 1}'}, "finish_reason": "stop"}]}))
    assert asyncio.run(agent.ask_llm("fråga", "system", {"type": "object"}, tank=True)) == {"ok": 1}
    assert [a["chat_template_kwargs"]["enable_thinking"] for a in a1] == [True, True, False]
    assert a1[1]["reasoning_effort"] == "low" and a1[1]["reasoning_budget_tokens"] == 1024
    assert "reasoning_effort" not in a1[2] and "reasoning_budget_tokens" not in a1[2]
    assert all(a["max_tokens"] == agent.MAX_TOKENS for a in a1)

    # 2. 502 med tanke -> thinking low -> fallback utan tanke; reasoning_budget_tokens sätts bara när tanke är på.
    a2 = _mock_klient(monkeypatch, lambda b: Svar(502 if b.get("chat_template_kwargs", {}).get("enable_thinking") else 200,
                                                  {"choices": [{"message": {"content": '{"ok": 2}'}, "finish_reason": "stop"}]}))
    assert asyncio.run(agent.ask_llm("fråga", "system", {"type": "object"}, tank=True)) == {"ok": 2}
    assert a2[0]["reasoning_budget_tokens"] == agent.TANKE_TAK < agent.MAX_TOKENS
    assert a2[1]["reasoning_effort"] == "low" and "reasoning_budget_tokens" not in a2[2]

    # 3. Tomt content med finish_reason=stop efter reasoning_content -> omförsök med thinking low lyckas direkt.
    agent.UTAN_TANKE = False
    a3 = _mock_klient(monkeypatch, lambda b: Svar(200, {"choices": [{"message": {"content": "", "reasoning_content": "jag tänker"}, "finish_reason": "stop"}]}
                                                  if b.get("reasoning_effort") != "low"
                                                  else {"choices": [{"message": {"content": '{"ok": 4}'}, "finish_reason": "stop"}]}))
    assert asyncio.run(agent.ask_llm("fråga", "system", {"type": "object"}, tank=True)) == {"ok": 4}
    assert [a["chat_template_kwargs"]["enable_thinking"] for a in a3] == [True, True]
    assert a3[1]["reasoning_effort"] == "low" and agent.UTAN_TANKE is False


def test_ask_llm_ai_niva_och_strata_prefix(monkeypatch):
    """tank=False, DIARIUM_AI_NIVA=none/medium och strata_prefix på lång systemprompt utan checkpoint."""
    class OkSvar:
        status_code = 200
        def raise_for_status(self):
            pass
        def json(self):
            return {"choices": [{"message": {"content": '{"ok": 3}'}, "finish_reason": "stop"}]}

    a1 = _mock_klient(monkeypatch, lambda b: OkSvar())
    assert asyncio.run(agent.ask_llm("fråga", "system", {"type": "object"}, tank=False)) == {"ok": 3}
    monkeypatch.setenv("DIARIUM_AI_NIVA", "none")
    assert asyncio.run(agent.ask_llm("fråga", "system", {"type": "object"}, tank=True)) == {"ok": 3}
    monkeypatch.setenv("DIARIUM_AI_NIVA", "medium")
    asyncio.run(agent.ask_llm("fråga", "system", {"type": "object"}, tank=True))
    assert [a["chat_template_kwargs"]["enable_thinking"] for a in a1] == [False, False, True]
    assert a1[2]["reasoning_effort"] == "medium" and "reasoning_budget_tokens" not in a1[0]

    monkeypatch.delenv("DIARIUM_AI_NIVA", raising=False)
    a2 = _mock_klient(monkeypatch, lambda b: OkSvar())
    asyncio.run(agent.ask_llm("fråga", "x" * 15000, tank=False))
    asyncio.run(agent.ask_llm("fråga", "kort", tank=False))
    assert a2[0]["strata_prefix"] == {"tokens": 3000} and "strata_prefix" not in a2[1]
    assert all(a["strata_checkpoint"] is False for a in a2)


def test_skolformssparr_metadata_och_flera_lagrum_i_sekretessprovning(monkeypatch):
    """Klassning/sekretessprövning (2026-12-07):
    1) FORSKOLEBARN_PERSONLIGT (OSL 23:1) avvisas deterministiskt för tydliga grundskolehandlingar utan förskola.
    2) sekretess_natt_once skickar med avsandare/mottagare/beskrivning så indirekt identifiering fångas.
    3) sekretess_natt_once behåller ALLA validerade lagrum, inte bara det första."""
    async def fel_forskola(prompt, system=None, schema=None):
        return {
            "vem": "Gustav Gran (7A)", "identifierbar": "JA", "men": "VISST",
            "kategorier": ["FORSKOLEBARN_PERSONLIGT"],
            "skal": "Samtal om resultat på nationella prov i matematik i 7A.",
        }

    lagrum_7a, _ = asyncio.run(agent.granska_kanslighet(
        "Berörd elev: Gustav Gran (7A)\nSamtal med vårdnadshavare om nationella prov i matematik.", fel_forskola
    ))
    assert lagrum_7a == [], f"Grundskolehandling i 7A får aldrig få OSL 23:1: {lagrum_7a}"

    # På en riktig förskolehandling ska FORSKOLEBARN_PERSONLIGT (OSL 23:1) naturligtvis gå igenom!
    lagrum_fsk, _ = asyncio.run(agent.granska_kanslighet(
        "Berörd elev: Alma Asp (Förskola Ekorren)\nTillbud på förskolegården.", fel_forskola
    ))
    assert lagrum_fsk == ["OSL 23:1"]

    # sekretess_natt_once: metadata (avsandare/beskrivning) skickas med och flera lagrum sparas (inte bara [0]).
    sedda_texter = []
    sparat = []

    async def call_tool(namn, args):
        if namn == "sekretess_att_prova":
            return [77]
        if namn == "handling_hamta":
            return {
                "id": 77,
                "beskrivning": "Skolskjuts – skyddade uppgifter",
                "avsandare": "Karin Svensson <karin@example.se>",
                "mottagare": "Skolan",
                "filer": [{"roll": "ORIGINAL", "extraherad_text": "Min dotter Elsa bor på hemlig adress i byn."}],
            }
        if namn == "sekretess_forslag_spara":
            sparat.append(args)
        return {"ok": True}

    async def fake_kanslighet(text, llm):
        sedda_texter.append(text)
        return ["OSL 21:3", "OSL 21:3 a"], "Skyddad folkbokföring och bostadsadress."

    async def fake_kontroll(sekretess_text, handling_text, lagrum, motivering, llm=None):
        return lagrum, False, "Stämmer."

    async def fake_dolj(prompt, system=None, schema=None):
        return {"dolj_avsandare": True, "skal": "Förälderns namn pekar ut barnet."}

    monkeypatch.setattr(agent, "granska_kanslighet", fake_kanslighet)
    monkeypatch.setattr(agent, "kontrollera_lagrum", fake_kontroll)
    asyncio.run(agent.sekretess_natt_once(call_tool, fake_dolj, "katalog"))

    assert sedda_texter and "Karin Svensson" in sedda_texter[0] and "Skolskjuts" in sedda_texter[0]
    assert sparat and sparat[0]["lagrum"] == ["OSL 21:3", "OSL 21:3 a"], sparat
    assert sparat[0]["falt"] == ["avsandare"]
