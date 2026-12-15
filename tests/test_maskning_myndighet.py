"""MN12: en tjänsteperson på en annan myndighet är inte en privatperson. Namn och tjänstekontakt maskas inte
(2026-12-15; kammarrätten: offentliganställdas namn och kontaktuppgifter är offentliga som utgångspunkt)."""
import asyncio

from diarium import agent


def test_fragan_om_personal_tar_med_annan_myndighet():
    fragor = []

    async def kontroll(prompt, system, schema, bilder=None):
        fragor.append(prompt)
        return {"personal": ["Linda Ahlström", "010-123 40 56"], "skal": "socialsekreterare"}

    kvar = asyncio.run(agent._utan_personal(kontroll, "fråga", "Linda Ahlström, socialsekreterare",
                                           [{"text": "Linda Ahlström"}, {"text": "010-123 40 56"}, {"text": "Elev Namn"}]))
    assert "annan myndighet" in fragor[0] and "socialsekreterare" in fragor[0]
    assert [c["text"] for c in kvar] == ["Elev Namn"]
