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


def test_en_handling_per_varv_sa_att_nya_handlingar_gar_fore(monkeypatch):
    """Nio handlingar i kön fick en ny tjänsteanteckning att vänta, och sidan sa att AI-stödet inte var igång
    (användaren 2026-10-22). Agenten prövar en handling per varv och läser inkorgen mellan varven.
    Text i ett beslut (BESLUT) och i maskinläst text (OCR) prövas också."""
    hamtade, texter = [], []

    async def call_tool(namn, args):
        if namn == "sekretess_att_prova":
            return [40, 41, 42]
        if namn == "handling_hamta":
            hamtade.append(args["id"])
            return {"id": args["id"], "filer": [{"roll": "BESLUT", "extraherad_text": "Beslut om utlämnande."},
                                                {"roll": "OCR", "extraherad_text": " Rutin."}]}
        return {"ok": True}

    async def kanslighet(text, llm):
        texter.append(text)
        return [], "Inget känsligt."
    monkeypatch.setattr(agent, "granska_kanslighet", kanslighet)
    asyncio.run(agent.sekretess_natt_once(call_tool, None))
    assert hamtade == [40]
    assert texter == ["Beslut om utlämnande. Rutin."]
