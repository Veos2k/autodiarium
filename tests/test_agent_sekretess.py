"""Gate (senior): AI-stödets tredje pass, som letar efter känsliga uppgifter som klassningen missade
(användaren 2026-09-30: hälsa hos en namngiven elev fick ingen markering)."""
import asyncio

from diarium import agent


def test_kategorier_blir_lagrum():
    f = agent.lagrum_for_kategorier
    assert f(["HALSA"]) == ["OSL 21:1"]
    assert f(["KRANKNING_DISCIPLIN_ELEVSTOD", "HALSA"]) == ["OSL 23:2 st.2"], "21:1 bara när inget mer precist passar"
    assert f(["FORSKOLEBARN_PERSONLIGT", "SOCIALTJANST_ORO_FOR_BARN"]) == ["OSL 23:1"], "förskolan: 23:1, inte skolans 23:2"
    assert f(["FRITIDSHEM_PERSONLIGT", "KRANKNING_DISCIPLIN_ELEVSTOD"]) == ["OSL 23:3"]
    assert f(["ANSTALLDS_HALSA_REHAB_OMPLACERING", "HALSA"]) == ["OSL 39:2"]
    assert f(["PAHITTAD"]) == [] and f([]) == [] and f(None) == []


def test_granskningen_kan_bara_lagga_till():
    async def llm(prompt, system=None, schema=None):
        assert "kategorier" in schema["properties"]
        return {"kategorier": ["HALSA"], "skal": "Eleven bröt handleden."}
    lagrum, skal = asyncio.run(agent.granska_kanslighet("Adam bröt handleden på idrotten.", llm))
    assert lagrum == ["OSL 21:1"] and "handleden" in skal

    async def trasig(prompt, system=None, schema=None):
        raise TimeoutError()
    assert asyncio.run(agent.granska_kanslighet("text", trasig)) == ([], "")


def test_svaret_har_ett_tak():
    assert 1000 < agent.MAX_TOKENS <= 16384


def test_fastnar_modellen_i_tanken_fragar_agenten_utan_tanke(monkeypatch):
    """Når modellen taket utan att svara (bara tanke), frågar agenten en gång till utan tanke (2026-09-30)."""
    import httpx
    anrop = []

    class Svar:
        status_code = 200

        def __init__(self, body):
            self.body = body
        def raise_for_status(self):
            pass
        def json(self):
            if self.body.get("chat_template_kwargs", {}).get("enable_thinking"):
                return {"choices": [{"message": {"content": ""}, "finish_reason": "length"}]}
            return {"choices": [{"message": {"content": '{"ok": 1}'}, "finish_reason": "stop"}]}

    class Klient:
        def __init__(self, *a, **k):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            pass
        async def post(self, url, headers=None, json=None):
            anrop.append(dict(json))
            return Svar(json)

    monkeypatch.setattr(httpx, "AsyncClient", Klient)
    assert asyncio.run(agent.ask_llm("fråga", "system", {"type": "object"}, tank=True)) == {"ok": 1}
    assert [a["chat_template_kwargs"]["enable_thinking"] for a in anrop] == [True, False]
    assert all(a["max_tokens"] == agent.MAX_TOKENS for a in anrop)


def test_tanken_har_en_grans_och_502_fragar_utan_tanke(monkeypatch):
    """Strata svarar 502 när modellen tänkt till taket utan svar (demon 2026-10-16). Tanken får en gräns som lämnar
    plats åt svaret, och ett 502 med tanke ger en ny fråga utan tanke."""
    import httpx
    anrop = []

    class Svar:
        def __init__(self, body):
            self.body = body
            self.status_code = 502 if body.get("chat_template_kwargs", {}).get("enable_thinking") else 200
        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("502", request=None, response=None)
        def json(self):
            return {"choices": [{"message": {"content": '{"ok": 2}'}, "finish_reason": "stop"}]}

    class Klient:
        def __init__(self, *a, **k):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            pass
        async def post(self, url, headers=None, json=None):
            anrop.append(dict(json))
            return Svar(json)

    monkeypatch.setattr(httpx, "AsyncClient", Klient)
    assert asyncio.run(agent.ask_llm("fråga", "system", {"type": "object"}, tank=True)) == {"ok": 2}
    assert anrop[0]["reasoning_budget_tokens"] == agent.TANKE_TAK < agent.MAX_TOKENS
    assert "reasoning_budget_tokens" not in anrop[1]


def test_utan_tanke_sags_till_servern(monkeypatch):
    """Strata-modellen tänker på high om ingen säger något. Utan tanke (tank=False eller DIARIUM_AI_NIVA=none)
    måste frågan själv stänga av tanken (provbänken 2026-10-16)."""
    import httpx
    anrop = []

    class Svar:
        status_code = 200
        def raise_for_status(self):
            pass
        def json(self):
            return {"choices": [{"message": {"content": '{"ok": 3}'}, "finish_reason": "stop"}]}

    class Klient:
        def __init__(self, *a, **k):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            pass
        async def post(self, url, headers=None, json=None):
            anrop.append(dict(json))
            return Svar()

    monkeypatch.setattr(httpx, "AsyncClient", Klient)
    assert asyncio.run(agent.ask_llm("fråga", "system", {"type": "object"}, tank=False)) == {"ok": 3}
    monkeypatch.setenv("DIARIUM_AI_NIVA", "none")
    assert asyncio.run(agent.ask_llm("fråga", "system", {"type": "object"}, tank=True)) == {"ok": 3}
    monkeypatch.setenv("DIARIUM_AI_NIVA", "medium")
    asyncio.run(agent.ask_llm("fråga", "system", {"type": "object"}, tank=True))
    assert [a["chat_template_kwargs"]["enable_thinking"] for a in anrop] == [False, False, True]
    assert anrop[2]["reasoning_effort"] == "medium" and "reasoning_budget_tokens" not in anrop[0]


def test_varje_larm_har_en_notismall():
    """larm.md nämner tillsyn och delgivning, och notismallarna fanns, men AI-stödet kunde inte välja dem: en
    inspektion fick larmet våld (provbänken 2026-10-16). Varje larm i schemat ska ha en notis med rubrik."""
    from diarium.service import notis_text
    larm = agent.klassa_schema(["9.9"])["properties"]["larm"]["anyOf"][0]["enum"]
    assert {"tillsyn", "delgivning"} <= set(larm)
    for x in larm:
        assert notis_text(x) != x, x
        assert x in agent.bygg_systemprompt("", "", "")


def test_lang_systemprompt_halls_kvar_hos_strata(monkeypatch):
    """Klassningens systemprompt (ca 10 000 token) lästes om för varje handling, 60-70 s (2026-10-16). Den långa
    början hålls nu kvar hos Strata (strata_prefix), och ingen fråga sparar en mellanpunkt efter sig."""
    import httpx
    anrop = []

    class Svar:
        status_code = 200
        def raise_for_status(self):
            pass
        def json(self):
            return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}

    class Klient:
        def __init__(self, *a, **k):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            pass
        async def post(self, url, headers=None, json=None):
            anrop.append(dict(json))
            return Svar()

    monkeypatch.setattr(httpx, "AsyncClient", Klient)
    asyncio.run(agent.ask_llm("fråga", "x" * 15000, tank=False))
    asyncio.run(agent.ask_llm("fråga", "kort", tank=False))
    assert anrop[0]["strata_prefix"] == {"tokens": 3000}
    assert "strata_prefix" not in anrop[1]
    assert all(a["strata_checkpoint"] is False for a in anrop)


def test_paahittat_larm_tas_bort():
    """Strata höll inte schemats uppräkning: AI:n svarade "larm-personuppgiftsincident" (provbänken 2026-10-16)."""
    from diarium.agent import rensa_larm
    assert rensa_larm({"larm": "larm-personuppgiftsincident"})["larm"] is None
    assert rensa_larm({"larm": "tillsyn"})["larm"] == "tillsyn"
    assert rensa_larm({"larm": None})["larm"] is None


def test_halsa_utan_men_markeras_inte():
    """21:1 kräver att betydande men måste antas (användaren 2026-10-23: en stukning efter en halkolycka markerades).
    Svarar modellen att inget men finns, blir det ingen 21:1, också med namn. En svår diagnos markeras som förut."""
    def svar(men, kat):
        async def llm(prompt, system=None, schema=None):
            return {"vem": "Adam i 6B", "identifierbar": "JA", "men": men, "kategorier": kat, "skal": "s"}
        return llm
    assert asyncio.run(agent.granska_kanslighet("Adam i 6B stukade knät.", svar("INGET", ["HALSA"])))[0] == []
    assert asyncio.run(agent.granska_kanslighet("Adam i 6B har diabetes.", svar("VISST", ["HALSA"])))[0] == ["OSL 21:1"]
    # bara hälsan faller bort: en kränkning med namn markeras också när modellen säger att inget men finns
    assert asyncio.run(agent.granska_kanslighet("t", svar("INGET", ["HALSA", "KRANKNING_DISCIPLIN_ELEVSTOD"])))[0] == [
        "OSL 23:2 st.2"]
    assert "betydande skada" in agent.GRANSKNING_SYSTEM.split("- HALSA:")[1].split("\n- ")[0]


def test_skalet_klipps_vid_en_mening():
    """AI-stödets skäl slutade mitt i ett ord (användaren 2026-10-23): det kortas vid slutet av en mening."""
    from diarium.service import klipp_vid_mening
    text = "Första meningen är kort. Andra meningen är längre och fortsätter ganska länge utan att sluta här"
    assert klipp_vid_mening(text, 500) == text
    assert klipp_vid_mening(text, 60) == "Första meningen är kort."
    assert klipp_vid_mening("ett " * 40, 30).endswith("…") and len(klipp_vid_mening("ett " * 40, 30)) <= 30


def test_en_arskurs_ensam_pekar_inte_ut_nagon():
    """Socialtjänstens begäran om "en elev i åk 3" fick en markering och blev röd (användaren 2026-10-23)."""
    assert "En årskurs eller en klass ensam" in agent.GRANSKNING_SYSTEM
    assert "redan vet vem det gäller" in agent.GRANSKNING_SYSTEM


def test_tom_svar_efter_tanken_fragar_agenten_utan_tanke(monkeypatch):
    """llamAmpere kan avsluta tanken utan att svara: tomt svar och finish_reason stop (provbänken 2026-12-02,
    begäran i varv). Också då frågar agenten en gång till utan tanke."""
    import httpx
    anrop = []

    class Svar:
        status_code = 200

        def __init__(self, body):
            self.body = body
        def raise_for_status(self):
            pass
        def json(self):
            if self.body.get("chat_template_kwargs", {}).get("enable_thinking"):
                return {"choices": [{"message": {"content": "", "reasoning_content": "jag tänker"},
                                     "finish_reason": "stop"}]}
            return {"choices": [{"message": {"content": '{"ok": 4}'}, "finish_reason": "stop"}]}

    class Klient:
        def __init__(self, *a, **k):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            pass
        async def post(self, url, headers=None, json=None):
            anrop.append(dict(json))
            return Svar(json)

    monkeypatch.setattr(httpx, "AsyncClient", Klient)
    assert asyncio.run(agent.ask_llm("fråga", "system", {"type": "object"}, tank=True)) == {"ok": 4}
    assert [a["chat_template_kwargs"]["enable_thinking"] for a in anrop] == [True, False]
