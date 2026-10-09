"""En ensam handling i sekretesskön prövas (fel hittat av användaren 2026-10-09). FastMCP ger en lista med ett
element som ett enda värde, och agenten hoppade då över kön."""
import asyncio

from diarium import agent


def test_en_ensam_handling_provas(monkeypatch):
    anrop = []

    async def call_tool(namn, args):
        anrop.append(namn)
        if namn == "sekretess_att_prova":
            return 38  # så kommer [38] över MCP
        if namn == "handling_hamta":
            return {"id": 38, "filer": [{"roll": "ORIGINAL", "extraherad_text": "Ett telefonsamtal."}]}
        return {"ok": True}

    async def kanslighet(text, llm):
        return [], "Inget känsligt."
    monkeypatch.setattr(agent, "granska_kanslighet", kanslighet)
    asyncio.run(agent.sekretess_natt_once(call_tool, None))
    assert "sekretess_forslag_spara" in anrop
