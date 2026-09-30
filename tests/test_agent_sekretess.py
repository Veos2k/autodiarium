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
