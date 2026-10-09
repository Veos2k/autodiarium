"""AI-stödets maskningsförslag (fel hittat av användaren 2026-10-09): en förklaring är ingen ruta, bara exakta citat
ur dokumentet föreslås, och skälet kommer tillbaka när inget maskas. Prompten skiljer på den som skrev dokumentet och
den som begär."""
import asyncio

from diarium.agent import foresla_maskning

DOK = "Hej! Jag begär utredningen om min dotter Elsa i 4B.\nVänliga hälsningar\nKarin Svensson"


def _kor(svar, sokande=""):
    foreslagna, skal, prompt = [], [], []

    async def call_tool(namn, args):
        if namn == "handling_hamta":
            return {"filer": [{"id": 31, "roll": "PDF", "mime": "application/pdf", "extraherad_text": DOK}]}
        foreslagna.append(args["rutor"][0]["text"])
        return {"ok": True}

    async def llm(p, s, schema):
        prompt.append(p)
        assert "skal" in schema["required"]
        return svar
    antal = asyncio.run(foresla_maskning(call_tool, llm, "elevärenden", 17, "OSL 23:2 st.2", sokande, skal))
    return antal, foreslagna, skal, prompt[0]


def test_bara_exakta_citat():
    antal, foreslagna, _, prompt = _kor({"rutor": [{"text": "Elsa"}, {"text": "Karin  Svensson"}, {"text": "elsa"},
                                                  {"text": "Inga texter behöver maskeras eftersom ..."}], "skal": "x"})
    assert foreslagna == ["Elsa", "Karin  Svensson"] and antal == 2
    assert "okänd" in prompt and "INTE den som begär" in prompt


def test_skalet_nar_inget_maskas():
    antal, foreslagna, skal, prompt = _kor({"rutor": [], "skal": "Inga personuppgifter."}, sokande="Karin Svensson")
    assert antal == 0 and not foreslagna and skal == ["Inga personuppgifter."]
    assert "Den som begär handlingen nu: Karin Svensson" in prompt
