"""Sekretessprövning direkt vid intaget, kön, identifierbarhet och tveksamma markeringar.

Samlar tidigare separata filer (test_sekretess_direkt, test_sekretess_ensam, test_sekretess_identifierbar,
test_sekretess_tveksam) utan att ta bort någon kontroll.
"""
import asyncio
import json
import os
import sys
from datetime import datetime, timezone

from bs4 import BeautifulSoup

from diarium import agent, service as s
from diarium.db import connect
from diarium.guide import ai_lage
from test_sekretess_natt import _db
from test_ui_flows import env, logga_in  # noqa: F401


def _med_text(conn):
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT h.id FROM handling h JOIN fil f ON f.handling_id = h.id WHERE f.roll = 'ORIGINAL' "
        "AND COALESCE(f.extraherad_text, '') != '' AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL ORDER BY h.id")]


def test_direkt_standard_beslut_ocr_och_ai_lage(tmp_path, seedmall):
    """Direkt som standard, nyast först, BESLUT/OCR prövas av sig själva och ai_lage steg 2."""
    conn = _db(tmp_path, seedmall)
    ids = _med_text(conn)
    conn.execute("UPDATE handling SET sekretess_ai_at = NULL, sekretess_ai_begard_at = NULL")
    dag = datetime(2027, 3, 1, 12)
    assert s.sekretess_direkt(conn)
    assert s.sekretess_att_prova(conn, dag, max_antal=2) == sorted(ids, reverse=True)[:2]

    # BESLUT och OCR prövas av sig själva (2026-10-22).
    conn.execute("UPDATE handling SET sekretess_ai_at = datetime('now'), sekretess_ai_begard_at = NULL")
    nya = []
    for roll in ("BESLUT", "OCR"):
        hid = conn.execute("INSERT INTO handling (riktning, allman_status, upprattad_at, beskrivning, granskad_av) "
                           "VALUES ('UPPRATTAD', 'ALLMAN', '2027-02-01', 'Eget', 'Rita')").lastrowid
        conn.execute("INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at) "
                     "VALUES (?, ?, 'application/pdf', 10, 'a.pdf', ?, 'Text i filen.', '2027-02-01')", (hid, "1" * 64, roll))
        nya.append(hid)
    assert sorted(s.sekretess_att_prova(conn, dag)) == nya

    # ai_lage visar steg 2 medan direktläge väntar och klar i arbetstidsläge.
    hid_l = ids[-1]
    nu = datetime.now(timezone.utc).isoformat()
    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', ?)", (nu,))
    conn.execute("UPDATE handling SET process_kod = COALESCE(process_kod, '1.1'), granskad_av = NULL, sekretess_ai_at = NULL, "
                 "sekretess_ai_begard_at = NULL WHERE id = ?", (hid_l,))
    assert conn.execute("SELECT MIN(skapad_at) FROM fil WHERE handling_id = ?", (hid_l,)).fetchone()[0] > nu[:10]
    h = dict(conn.execute("SELECT * FROM handling WHERE id = ?", (hid_l,)).fetchone())
    lage = ai_lage(conn, h)
    assert lage["kod"] == "arbetar" and lage["steg"] == 2
    h["sekretess_ai_at"] = nu
    assert ai_lage(conn, h)["kod"] == "klar"
    h["sekretess_ai_at"] = None
    conn.execute("INSERT INTO installning (nyckel, varde) VALUES ('sekretess_tid', 'arbetstid')")
    assert not s.sekretess_direkt(conn) and s.sekretess_att_prova(conn, dag) == []
    assert ai_lage(conn, h)["kod"] == "klar"


def test_installningen_sparas(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s_ = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s_.select_one("#ai-arbetstid input[name=sekretess_tid][value=direkt][checked]")
    csrf = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post("/api/installningar/uppgifter", data={"sekretess_tid": "arbetstid"}, headers=csrf).status_code in (200, 204)
    assert BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("#ai-arbetstid input[name=sekretess_tid][value=arbetstid][checked]")
    assert client.post("/api/installningar/uppgifter", data={"sekretess_tid": "x"}, headers=csrf).status_code == 400


def test_ensam_handling_och_en_per_varv(monkeypatch):
    """Tidigare test_sekretess_ensam.py: skalärt MCP-svar och en handling per varv inkl. BESLUT+OCR."""
    anrop = []

    async def call_one(namn, args):
        anrop.append(namn)
        if namn == "sekretess_att_prova":
            return 38
        if namn == "handling_hamta":
            return {"id": 38, "filer": [{"roll": "ORIGINAL", "extraherad_text": "Ett telefonsamtal."}]}
        return {"ok": True}

    hamtade, texter = [], []

    async def call_many(namn, args):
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
    asyncio.run(agent.sekretess_natt_once(call_one, None))
    assert "sekretess_forslag_spara" in anrop
    texter.clear()
    asyncio.run(agent.sekretess_natt_once(call_many, None))
    assert hamtade == [40] and texter == ["Beslut om utlämnande. Rutin."]


def test_identifierbar_person_och_fargmarkering(tmp_path, seedmall):
    """Tidigare test_sekretess_identifierbar.py: identifierbarhetsreglerna samt GUL/ROD vid sekretessförslag."""
    def svar(identifierbar, kategorier, men="VISST"):
        async def llm(prompt, system=None, schema=None):
            assert schema["required"][:2] == ["vem", "identifierbar"]
            assert "inte ämnen" in system
            return {"vem": "en elev", "identifierbar": identifierbar, "men": men, "kategorier": kategorier, "skal": "Feber."}
        return asyncio.run(agent.granska_kanslighet("En elev i årskurs 4 har feber.", llm))

    assert svar("NEJ", ["ELEVHALSA_SKOLSKOTERSKA_SKOLLAKARE"]) == ([], "Feber.")
    assert svar("INGEN_PERSON", ["HALSA"])[0] == []
    assert svar("NEJ", ["HUVUDMANNENS_AFFARER_PAGAENDE_UPPHANDLING", "HALSA"])[0] == ["OSL 19:1"]
    assert svar("JA", ["ELEVHALSA_SKOLSKOTERSKA_SKOLLAKARE"]) == (["OSL 25:1"], "Feber.")
    assert svar("KANSKE", ["ELEVHALSA_SKOLSKOTERSKA_SKOLLAKARE"], men="INGET")[0] == []
    assert svar("JA", ["ELEVHALSA_SKOLSKOTERSKA_SKOLLAKARE"], men="INGET")[0] == ["OSL 25:1"]
    assert svar("JA", ["HALSA"], men="INGET")[0] == []
    lagrum, skal = svar("KANSKE", ["HALSA"])
    assert lagrum == ["OSL 21:1"] and skal.startswith("Osäkert om personen går att identifiera")

    sys.path.insert(0, os.path.dirname(__file__))
    from seed_demo import seed_kopia
    conn = connect(seed_kopia(str(tmp_path), seedmall))
    hid, hid2 = [r[0] for r in conn.execute("SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 2")]
    with conn:
        conn.execute("UPDATE handling SET ai_sakerhet = 'GRON', sekretess_lagrum = NULL, ai_sakerhet_skal = ? "
                     "WHERE id IN (?, ?)", (json.dumps(["AI-stödet var säkert: ingen känslig uppgift, och alla kontroller "
                                                        "kom fram till samma sak."]), hid, hid2))
    assert s.sekretess_forslag_spara(conn, hid, ["OSL 25:1"], [], "Elevens hälsa.", ("AI", None)) == "satt"
    niva, skal_db = conn.execute("SELECT ai_sakerhet, ai_sakerhet_skal FROM handling WHERE id = ?", (hid,)).fetchone()
    assert niva == "GUL" and json.loads(skal_db) == ["Sekretessprövningen föreslår en markering (OSL 25:1): Elevens hälsa."]
    s.sekretess_forslag_spara(conn, hid2, ["OSL 21:1"], [], "Osäkert om personen går att identifiera.", ("AI", None))
    assert conn.execute("SELECT ai_sakerhet FROM handling WHERE id = ?", (hid2,)).fetchone()[0] == "ROD"


def test_tveksam_ai_markering_flaggas_bara_for_ogranskad(env):
    """Tidigare test_sekretess_tveksam.py: ogranskad AI-markering flaggas, granskad och omarkerad förblir orörda."""
    from test_ai_forslag import _anteckning, _db as _ai_db
    client, db = env
    logga_in(client, "ADMIN")
    c = _ai_db(db)

    # 1. Ogranskad AI-markering flaggas en gång och visas på handlingssidan.
    hid1 = _anteckning(client)
    s.klassa(c, hid1, "inkommen_handling", "ALLMAN", "3.2", "INKOMMEN", "2027-02-11", "", "", "Tillbudsrapport – förskolegård",
             sekretess_lagrum=["OSL 23:1"], aktor=("AI", "AI"))
    assert s.sekretess_forslag_spara(c, hid1, [], [], "Ingen känslig uppgift hittad.", ("AI", None)) == "tveksam"
    rad = c.execute("SELECT sekretess_lagrum, ai_sakerhet, ai_sakerhet_skal FROM handling WHERE id = ?", (hid1,)).fetchone()
    assert json.loads(rad["sekretess_lagrum"]) == ["OSL 23:1"] and rad["ai_sakerhet"] in ("GUL", "ROD")
    assert json.loads(rad["ai_sakerhet_skal"]).count(s.TVEKSAM_MARKERING) == 1
    s.sekretess_forslag_spara(c, hid1, [], [], "Ingen känslig uppgift hittad.", ("AI", None))
    assert json.loads(c.execute("SELECT ai_sakerhet_skal FROM handling WHERE id = ?", (hid1,)).fetchone()[0]).count(s.TVEKSAM_MARKERING) == 1
    assert "Sekretessprövningen hittade ingen känslig uppgift" in client.get(f"/handlingar/{hid1}").text

    # 2. Markering som en människa godkänt flaggas inte.
    hid2 = _anteckning(client)
    s.klassa(c, hid2, "inkommen_handling", "ALLMAN", "3.2", "INKOMMEN", "2027-02-11", "", "", "Tillbudsrapport – förskolegård",
             sekretess_lagrum=["OSL 23:1"], aktor=("AI", "AI"))
    c.execute("UPDATE handling SET granskad_av = '1' WHERE id = ?", (hid2,))
    c.commit()
    fore = c.execute("SELECT ai_sakerhet_skal FROM handling WHERE id = ?", (hid2,)).fetchone()[0]
    assert s.sekretess_forslag_spara(c, hid2, [], [], "Ingen känslig uppgift hittad.", ("AI", None)) == "inget"
    assert c.execute("SELECT ai_sakerhet_skal FROM handling WHERE id = ?", (hid2,)).fetchone()[0] == fore

    # 3. Handling utan markering förblir oförändrad.
    hid3 = _anteckning(client)
    assert s.sekretess_forslag_spara(c, hid3, [], [], "Ingen känslig uppgift hittad.", ("AI", None)) == "inget"
