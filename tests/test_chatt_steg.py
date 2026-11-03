"""Chatten visar vad AI-stödet gör medan personen väntar, och ger upp efter en kortare tid (analysen 2026-11-02, 3.1:
"strömma svaret till sidan och visa vad AI-stödet gör ... Sänk också timeouten"). Den riktiga anropa_llm körs mot en
falsk modellserver. Via HTTP (AGENTS.md T1), med fel person (T3)."""
import json
import os
import sys
import time

import httpx

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: F401,E402

from diarium import chatt  # noqa: E402

STEG = "steg-1234abcd"


class FalskServer:
    def __init__(self, *svar):
        self.svar, self.steg, self.timeout, self.uid = list(svar), [], None, None

    async def post(self, client, url, json=None, **kw):
        sid = chatt.STEG_ID.get()
        self.steg.append(chatt.steg_las(sid[0], sid[1]) if sid else None)
        self.uid = sid[1] if sid else None
        self.timeout = client.timeout.read
        svar = self.svar.pop(0)
        if isinstance(svar, Exception):
            raise svar
        return httpx.Response(200, json={"choices": [{"message": svar}]}, request=httpx.Request("POST", url))


def _fraga(client, steg=STEG):
    return client.post("/api/chat", data={"fraga": "Vad säger lagen om allmänna handlingar?", "steg": steg},
                       headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)


def test_chatten_visar_vad_ai_stodet_gor(env, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")
    server = FalskServer(
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "wiki_sok", "arguments": json.dumps({"fraga": "allmän handling"})}}]},
        {"role": "assistant", "content": "Det står i TF 2 kap."})
    monkeypatch.setattr(httpx.AsyncClient, "post", lambda self, url, **kw: server.post(self, url, **kw))
    r = _fraga(client)
    assert r.status_code == 200 and "TF 2 kap" in r.text
    assert server.steg == ["Läser frågan och tänker …", "Har läst i lagtexterna (1 uppslag). Tänker vidare …"]
    assert server.timeout == 240, "kortare än förut (900 s)"
    assert client.get(f"/api/chat/steg?id={STEG}").json() == {"text": ""}, "klar: inget steg kvar"

    # Bara personen som ställde frågan får läsa steget.
    chatt._STEG["egen-12345678"] = (server.uid, "Har sökt i diariet (2 uppslag). Tänker vidare …", time.monotonic())
    r = client.get("/api/chat/steg?id=egen-12345678")
    assert r.json()["text"].startswith("Har sökt i diariet") and r.headers["cache-control"] == "no-store"
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/api/chat/steg?id=egen-12345678").json()["text"] == "", "inte rektorns fråga"
    chatt.steg_klar("egen-12345678")
    client.cookies.clear()
    assert client.get("/api/chat/steg?id=egen-12345678", follow_redirects=False).status_code in (303, 401, 403)


def test_chatten_ger_upp_efter_timeouten(env, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")
    monkeypatch.setenv("DIARIUM_CHATT_TIMEOUT", "30")
    server = FalskServer(httpx.ReadTimeout("för långsam"))
    monkeypatch.setattr(httpx.AsyncClient, "post", lambda self, url, **kw: server.post(self, url, **kw))
    r = _fraga(client)
    assert r.status_code == 504 and "för lång tid" in r.json()["detail"]
    assert server.timeout == 30
    assert client.get(f"/api/chat/steg?id={STEG}").json() == {"text": ""}
