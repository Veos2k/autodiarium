"""AI-stödet skapar en begäran bara när en andra fråga bekräftar den (fel hittat av användaren 2026-10-09: en
tjänsteanteckning om ett samtal blev en begäran med eget ärende)."""
import asyncio

from diarium.agent import bekrafta_begaran


def _llm(svar):
    async def llm(prompt, system, schema):
        if isinstance(svar, Exception):
            raise svar
        return svar
    return llm


def test_bekrafta_begaran():
    k = lambda svar: asyncio.run(bekrafta_begaran("text", _llm(svar)))
    assert k({"begar": "TF", "citat": "Jag vill ha kopior av protokollen."}) == "TF"
    assert k({"begar": "GDPR", "citat": "Skicka mina personuppgifter."}) == "GDPR"
    assert k({"begar": "INGEN", "citat": ""}) is None
    assert k({"begar": "TF", "citat": " "}) is None, "utan citat: ingen begäran"
    assert k(OSError("ingen modell")) is None
