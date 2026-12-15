"""SQ1: även bildfrågan (ask_vision) ska ha logit_bias mot kinesiska tecken när filen är satt."""
import asyncio
import json

import httpx


def test_vision_fragan_har_logit_bias(tmp_path, monkeypatch):
    from diarium import agent
    bodies = []

    async def post(self, url, headers=None, json=None):
        bodies.append(json)
        return httpx.Response(200, json={"choices": [{"message": {"content": "bild"}}]}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    fil = tmp_path / "sparr.json"
    fil.write_text(json.dumps([5]))
    monkeypatch.setenv("DIARIUM_LLM_SPARRA_TOKEN", str(fil))
    asyncio.run(agent.ask_vision("AAAA", "Vad visar bilden?"))
    assert bodies[-1]["logit_bias"] == [[5, -100]]
