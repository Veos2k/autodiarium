"""Token som modellen inte får skriva (DIARIUM_LLM_SPARRA_TOKEN, tools/sparra_token.py): Swift-Qwen4 skrev ibland
kinesiska tecken i ett svenskt svar."""
import asyncio
import importlib.util
import json
import os

import httpx

VERKTYG = os.path.join(os.path.dirname(__file__), "..", "tools", "sparra_token.py")


def _verktyg():
    spec = importlib.util.spec_from_file_location("sparra_token", VERKTYG)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_bara_cjk_och_helbreda_tecken_sparras():
    m = _verktyg()
    for text in ("你好", "の", "한", "，", "ｱ"):
        assert m.sparrad(text.encode()), text
    for text in ("åäö ÅÄÖ é", "–", "“citat”", "…", "€", "§ 3"):
        assert not m.sparrad(text.encode()), text


def test_byte_kartan_ar_gpt2s():
    karta = _verktyg().byte_karta()
    assert len(karta) == 256 and karta["Ġ"] == 0x20 and karta["Ã"] == 0xC3


def test_fragan_till_modellen_har_logit_bias_bara_med_fil(tmp_path, monkeypatch):
    from diarium import agent
    bodies = []

    async def post(self, url, headers=None, json=None):
        bodies.append(json)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    monkeypatch.delenv("DIARIUM_LLM_SPARRA_TOKEN", raising=False)
    asyncio.run(agent.ask_llm("fråga", tank=False))
    assert "logit_bias" not in bodies[-1]
    fil = tmp_path / "sparr.json"
    fil.write_text(json.dumps([5, 7]))
    monkeypatch.setenv("DIARIUM_LLM_SPARRA_TOKEN", str(fil))
    asyncio.run(agent.ask_llm("fråga", tank=False))
    assert bodies[-1]["logit_bias"] == [[5, -100], [7, -100]], "en lista med id, inte ett objekt (llama.cpp: 5 s)"
