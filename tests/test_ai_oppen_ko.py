"""Sidor utan inloggning delar en liten kö till den lokala modellen (säkerhetsgranskningen pass 03, punkt 30;
beslut av användaren 2026-12-11, docs/plan/2026-12-11_del_c_rekommendationer.md)."""
import asyncio
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post  # noqa: E402
from test_eht_anmal import ANMALAN  # noqa: E402
from test_elevarende_p0 import env  # noqa: E402,F401

from diarium import agent  # noqa: E402


def test_kon_en_i_taget_en_vantar_och_fler_far_upptaget():
    async def kor():
        ut, sl = [], asyncio.Event()

        async def fraga(namn):
            async with agent.oppen_plats():
                ut.append(namn)
                await sl.wait()

        agent.OPPEN.set(True)
        a = asyncio.create_task(fraga("a"))
        b = asyncio.create_task(fraga("b"))
        await asyncio.sleep(0)
        assert ut == ["a"], "en fråga i taget till modellen"
        with pytest.raises(agent.AiUpptagen):
            async with agent.oppen_plats():
                pass
        agent.OPPEN.set(False)
        async with agent.oppen_plats():
            ut.append("personal")
        assert ut == ["a", "personal"], "inloggad personal och bakgrundsjobb står inte i kön"
        sl.set()
        await asyncio.gather(a, b)
        assert ut == ["a", "personal", "b"] and agent._oppen_upptagna == 0
    asyncio.run(kor())


def test_full_ko_ger_formularet_utan_ai_och_personalen_ar_inte_i_kon(env, monkeypatch):
    """Personalingången: när kön är full svarar formuläret som när AI-stödet inte hinner. Inget går till modellen."""
    client, _ = env
    mejl = falsk_post(monkeypatch)
    skickat = []

    class Stopp:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            skickat.append(1)
            raise OSError("ingen modell i testet")

        async def __aexit__(self, *a):
            return False
    import httpx
    monkeypatch.setattr(httpx, "AsyncClient", Stopp)
    monkeypatch.setattr(agent, "_oppen_upptagna", agent.OPPEN_PLATSER)
    assert client.post("/lamna-in/porten", data={"epost": ANMALAN["epost"], "val": "anteckning"}).status_code == 200
    client.post(re.search(r"/lamna-in/oppna/[\w-]+", mejl[-1][2]).group(0), follow_redirects=False)
    r = client.post("/lamna-in/anteckning/forslag", data={"text": "Telefonsamtal med vårdnadshavare om ledighet."})
    assert r.status_code == 200, r.text
    assert r.json()["ai_svarade"] is False and r.json()["ai_fel"] == "timeout"
    assert skickat == [], "frågan gick aldrig till modellen"
    assert agent._oppen_upptagna == agent.OPPEN_PLATSER, "platserna räknas tillbaka bara av den som tog dem"
