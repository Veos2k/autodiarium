"""MN8: kontrollen med bilder får inte ta bort rutan över ett helt namn som AI:n själv valde att maska. Provet
2026-12-15 (Swift-Qwen4): kontrollen tog bort alla rutor och lade bara tillbaka förnamnet, så efternamnet gick att läsa."""
import asyncio
import re

from diarium import agent, redact
from test_maskning_noggrann import _forslag, _pdf, _verktyg


def test_helt_namn_finns_kvar_fast_kontrollen_tar_bort_allt():
    sparade = []

    async def kontroll(prompt, system, schema, bilder=None):
        if "personal" in schema["properties"]:
            return {"personal": [], "skal": ""}
        nummer = [int(n) for n in re.findall(r"^\[(\d+)\]", prompt, re.M)]
        if "Gran" in prompt.split("går att läsa")[1]:
            return {"ok": True, "ta_bort": [], "lagg_till": [], "skal": ""}
        return {"ok": False, "ta_bort": nummer, "lagg_till": [{"text": "Gustav", "hela_ord": True}], "skal": "x"}

    asyncio.run(agent.foresla_maskning(_verktyg(sparade), _forslag([{"text": "Gustav Gran"}, {"text": "Hon"}]),
                                       "utredningen", 17, "OSL 23:2 st.2", kontroll_llm=kontroll))
    (args,), = [sparade]
    kvar = redact.visa(_pdf(), args["rutor"])["kvar"]
    assert "Gran" not in kvar and "Gustav" not in kvar
    assert "Hon tog" in kvar, "ett vanligt ord får kontrollen fortfarande ta bort"
