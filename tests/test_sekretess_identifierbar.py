"""Sekretess skyddar en person som går att identifiera, inte ett ämne (användaren 2026-10-09: en anmälan om "en elev i
årskurs 4" med feber fick OSL 25:1 och en grön tagg med texten "ingen känslig uppgift")."""
import asyncio
import json
import os
import sys

from diarium import agent
from diarium import service as s
from diarium.db import connect


def _svar(identifierbar, kategorier, men="VISST"):
    async def llm(prompt, system=None, schema=None):
        assert schema["required"][:2] == ["vem", "identifierbar"], "modellen svarar vem det gäller först"
        assert "inte ämnen" in system
        return {"vem": "en elev", "identifierbar": identifierbar, "men": men, "kategorier": kategorier, "skal": "Feber."}
    return asyncio.run(agent.granska_kanslighet("En elev i årskurs 4 har feber.", llm))


def test_ingen_identifierbar_person_ingen_markering():
    assert _svar("NEJ", ["ELEVHALSA_SKOLSKOTERSKA_SKOLLAKARE"]) == ([], "Feber.")
    assert _svar("INGEN_PERSON", ["HALSA"])[0] == []
    # Skolans affärer skyddas utan att någon person finns.
    assert _svar("NEJ", ["HUVUDMANNENS_AFFARER_PAGAENDE_UPPHANDLING", "HALSA"])[0] == ["OSL 19:1"]
    assert _svar("JA", ["ELEVHALSA_SKOLSKOTERSKA_SKOLLAKARE"]) == (["OSL 25:1"], "Feber.")
    # Kanske identifierbar men ingen skada (feber utan namn): ingen markering. Med namn markeras det ändå, utom hälsa
    # enligt 21:1: den kräver att betydande men måste antas, så inget men ger ingen markering (ändrat med avsikt,
    # beslut av användaren 2026-10-23, se test_agent_sekretess.test_halsa_utan_men_markeras_inte).
    assert _svar("KANSKE", ["ELEVHALSA_SKOLSKOTERSKA_SKOLLAKARE"], men="INGET")[0] == []
    assert _svar("JA", ["ELEVHALSA_SKOLSKOTERSKA_SKOLLAKARE"], men="INGET")[0] == ["OSL 25:1"]
    assert _svar("JA", ["HALSA"], men="INGET")[0] == []
    lagrum, skal = _svar("KANSKE", ["HALSA"])
    assert lagrum == ["OSL 21:1"] and skal.startswith("Osäkert om personen går att identifiera")


def test_en_markering_gor_handlingen_gul_eller_rod(tmp_path, seedmall):
    sys.path.insert(0, os.path.dirname(__file__))
    from seed_demo import seed_kopia
    conn = connect(seed_kopia(str(tmp_path), seedmall))
    hid, hid2 = [r[0] for r in conn.execute("SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 2")]
    with conn:
        conn.execute("UPDATE handling SET ai_sakerhet = 'GRON', sekretess_lagrum = NULL, ai_sakerhet_skal = ? "
                     "WHERE id IN (?, ?)", (json.dumps(["AI-stödet var säkert: ingen känslig uppgift, och alla kontroller "
                                                        "kom fram till samma sak."]), hid, hid2))
    assert s.sekretess_forslag_spara(conn, hid, ["OSL 25:1"], [], "Elevens hälsa.", ("AI", None)) == "satt"
    niva, skal = conn.execute("SELECT ai_sakerhet, ai_sakerhet_skal FROM handling WHERE id = ?", (hid,)).fetchone()
    assert niva == "GUL" and json.loads(skal) == ["Sekretessprövningen föreslår en markering (OSL 25:1): Elevens hälsa."]
    s.sekretess_forslag_spara(conn, hid2, ["OSL 21:1"], [], "Osäkert om personen går att identifiera.", ("AI", None))
    assert conn.execute("SELECT ai_sakerhet FROM handling WHERE id = ?", (hid2,)).fetchone()[0] == "ROD"
