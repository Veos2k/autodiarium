"""BV11: valet av handlingar i en begäran (docs/plan/2026-12-02_begaran_ai_soker_i_varv.md).

Kandidaterna står utan nummer (modellen valde förut positionen i listan i stället för id), med sökordet som hittade
dem, och valet kan gå till en egen modell som tänker. Modellen är ett manus, som i tests/test_begaran_varv.py.
"""
import asyncio

from test_begaran_varv import _alkoholfallet, _manus, call_tool, demo  # noqa: F401


def _sok(hid):
    return [
        {"sokord": ["alkohol"], "onskad_form": "", "sokande": "", "anteckning": "", "klar": False},
        {"sokord": [], "nasta_sida": [], "las": [], "troliga": [hid], "anteckning": "", "klar": True},
    ]


def test_valet_ser_id_och_sokordet_inte_en_numrerad_lista(demo):
    from diarium.agent import begaran_forslag_once
    bid, hid = _alkoholfallet(demo)
    llm, fragor = _manus(_sok(hid))
    asyncio.run(begaran_forslag_once(call_tool, llm))
    val_prompt = fragor["val"][0][0]
    rad = next(r for r in val_prompt.splitlines() if f"[{hid}]" in r)
    assert rad.startswith(f"- [{hid}]"), "ingen position före id"
    assert 'hittad med sökningen "alkohol"' in rad
    assert not any(r[:3] in ("1. ", "2. ") for r in val_prompt.splitlines()), "inga nummer framför kandidaterna"
    assert "handling_id är talet inom hakparentes" in val_prompt


def test_samma_handling_vald_tva_ganger_blir_en_rad(demo):
    from diarium.agent import begaran_forslag_once
    bid, hid = _alkoholfallet(demo)
    ett_val = {"handling_id": hid, "status": "DELVIS", "lagrum": "OSL 23:2 st.2", "skal": "Anmälan om alkohol.",
               "motivering": "Elevens uppgifter maskas."}
    llm, _ = _manus(_sok(hid), val=[ett_val, {**ett_val, "skal": "Igen."}])
    asyncio.run(begaran_forslag_once(call_tool, llm))
    demo.commit()
    rader = demo.execute("SELECT handling_id FROM begaran_handling WHERE begaran_id = ?", (bid,)).fetchall()
    assert [r[0] for r in rader] == [hid]


def test_modellen_faller_bort_i_sekretessprovningen_inget_foreslas_som_offentligt(demo):
    """Förut föreslogs handlingen som OFFENTLIG fast ingen hade läst den (GPU:n stannade 2026-12-25)."""
    from diarium.agent import begaran_forslag_once
    bid, hid = _alkoholfallet(demo)
    demo.execute("UPDATE handling SET sekretess_lagrum = NULL WHERE id = ?", (hid,))
    demo.commit()
    manus, fragor = _manus(_sok(hid), val=[
        {"handling_id": hid, "status": "OFFENTLIG", "lagrum": "", "skal": "Anmälan om alkohol.", "motivering": ""}])

    async def llm(prompt, system_prompt=None, schema=None):
        if "kategorier" in (schema or {}).get("properties", {}):
            raise RuntimeError("503 Service Unavailable")
        return await manus(prompt, system_prompt, schema)
    asyncio.run(begaran_forslag_once(call_tool, llm))
    demo.commit()
    assert fragor["val"], "felet ska komma i sekretessprövningen, inte tidigare"
    assert demo.execute("SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = ?", (bid,)).fetchone()[0] == 0
    assert "503" in demo.execute("SELECT ai_fel FROM begaran WHERE id = ?", (bid,)).fetchone()[0]


def test_valet_gar_till_val_llm(demo, monkeypatch):
    from diarium import agent
    bid, hid = _alkoholfallet(demo)
    llm, fragor = _manus(_sok(hid))
    val_llm, val_fragor = _manus([])
    asyncio.run(agent.begaran_forslag_once(call_tool, llm, val_llm=val_llm))
    assert not fragor["val"] and len(val_fragor["val"]) == 1, "valet frågar val_llm, sökningen llm"
    assert agent.begaran_val_llm() is agent.ask_llm, "valet tänker som standard"
    monkeypatch.setenv("DIARIUM_BEGARAN_VAL_TANKE", "0")
    assert agent.begaran_val_llm() is agent.ASK_LLM_UTAN_TANKE
