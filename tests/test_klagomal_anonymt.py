"""Klagomålet som huvudmannen ser det: tvättad text, alias för personerna, inga filer utom underlaget.

Användaren 2026-11-12, docs/plan/2026-11-12_huvudmannen_anonymt.md, regel H1, H5, H6, H7, H9. Via HTTP (AGENTS.md T1),
med riktiga namn i ärendet och kontroll att de inte står på huvudmannens sidor (T3, T4). AI-stödet är falskt.
"""
import os
import re
import sqlite3
import sys

import pymupdf as fitz
import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import DELTAGARE_VAG  # noqa: E402
from test_klagomal import _h, _klagomal  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401
from conftest import auto_godkann_tvatt, godkann_tvatt  # noqa: E402

VANTAR = "Texten kontrolleras"


@pytest.fixture
def ai(monkeypatch):
    """AI-stödet hittar läraren, som inte finns i registret: koden tar bort namnet. svarar[0] = False: inget svar."""
    from diarium import agent
    svarar = [True]

    async def ask_llm(prompt, system, schema, tank=False):
        if not svarar[0]:
            raise TimeoutError("inget svar")
        return {"strangar": ["Olle Olsson"]} if "strangar" in schema["properties"] else {}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    auto_godkann_tvatt(monkeypatch)  # registratorn godkänner tvätten (pass 03, punkt 39)
    return svarar


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _p(client, aid, vag, **data):
    r = client.post(f"/api/klagomal/{aid}/{vag}", data=data, headers=_h(client))
    assert r.status_code == 200, (vag, r.status_code, r.text[:200])
    return r


def _elev(db):
    return sqlite3.connect(db).execute("SELECT id, namn FROM person WHERE typ = 'ELEV' AND aktiv = 1 ORDER BY id LIMIT 1").fetchone()


def _fyllt_klagomal(client, db):
    """Registratorn för in ett klagomål med namn i alla fält. Returnerar (ärendets id, elevens namn)."""
    pid, namn = _elev(db)
    aid = _klagomal(client, rubrik="Klagomål på bedömningen i slöjd")
    for roll, n in (("ELEV", namn), ("VARDNADSHAVARE", "Anna Andersson")):
        r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": roll, "namn": n}, headers=_h(client))
        assert r.status_code == 200, r.text[:200]
    _p(client, aid, "falt", vad=f"Bedömningen av {namn} i slöjd", enhet="Bergaskolan", arskurs="8",
       kontakt="anna.andersson@example.se")
    _p(client, aid, "jav", namn="Kalle Karlsson", skal=f"Släkt med {namn}")
    _p(client, aid, "fraga", text="Hur bedömde Olle Olsson arbetet?")
    fid = sqlite3.connect(db).execute("SELECT id FROM klagomal_fraga WHERE arende_id = ?", (aid,)).fetchone()[0]
    _p(client, aid, f"fraga/{fid}/svar", svar=f"Olle Olsson bedömde {namn.split()[0]} efter matrisen.")
    _p(client, aid, "handelse", datum="2026-10-23", text="Samtal med Anna Andersson, 070-123 45 67")
    return aid, namn


def _hemligt(namn):
    return (namn, *namn.split(), "Anna", "Andersson", "anna.andersson", "070-123", "Olle", "Olsson")


def _huvudmannens_text(client, vag):
    r = client.get(vag)
    assert r.status_code == 200, (vag, r.status_code)
    return BeautifulSoup(r.text, "html.parser").select_one("main")


def test_huvudmannen_ser_klagomalet_utan_namn_men_med_alias(env, ai):
    client, db = env
    logga_in(client, "ADMIN")
    aid, namn = _fyllt_klagomal(client, db)
    assert sqlite3.connect(db).execute("SELECT person_id FROM arende_deltagare WHERE arende_id = ? AND roll = 'ELEV'",
                                       (aid,)).fetchone()[0], "en deltagare som finns i registret kopplas dit"
    _byt(client, "HUVUDMAN")
    for vag in ("/klagomal", f"/klagomal/{aid}"):
        main = _huvudmannens_text(client, vag)
        text = main.get_text(" ", strip=True)
        for h in _hemligt(namn):
            assert h not in text, (vag, h)
        assert VANTAR not in text, (vag, text[:300])
        alias = [a.get_text(strip=True) for a in main.select('a[href^="/huvudman/personer/"]')]
        assert alias and re.fullmatch(r"Elev \d+", alias[0]), (vag, alias)
    main = _huvudmannens_text(client, f"/klagomal/{aid}")
    text = main.get_text(" ", strip=True)
    assert f"Bedömningen av {alias[0]} i slöjd" in text, "namnet är utbytt mot personens alias"
    assert "[borttaget]" in text, "det AI-stödet hittade är borttaget"
    assert "Kalle Karlsson" in text, "styrelsens egna ledamöter står med namn (regel H7)"
    assert "Bergaskolan" in text
    # Huvudmannen öppnar inga handlingar, och ändrar inte texten som skolan har skrivit.
    assert not main.select('a[href^="/handlingar/"]') and not main.select(f'a[href^="/klagomal/{aid}/fil/"]')
    falt = main.select_one(f'form[hx-post="/api/klagomal/{aid}/falt"]')
    assert falt and falt.select_one("[name=beredare_id]") and not falt.select("[name=vad], [name=kontakt], [name=enhet]")
    r = client.post(f"/api/klagomal/{aid}/falt", data={"vad": "Ny text"}, headers=_h(client))
    assert r.status_code == 403, r.text
    # Personens sida visar klagomålet.
    s = _huvudmannens_text(client, main.select_one('a[href^="/huvudman/personer/"]')["href"])
    assert s.select_one(f'#person-arenden a[href="/klagomal/{aid}"]')
    # Uppgifterna själva är orörda, och registratorn ser dem som förut (regel H9).
    assert namn in sqlite3.connect(db).execute("SELECT vad FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()[0]
    _byt(client, "ADMIN")
    text = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one("#klagomal")
    assert "Olle Olsson" in text.get_text() and text.select_one("[name=kontakt]")["value"] == "anna.andersson@example.se"
    assert not text.select('a[href^="/huvudman/personer/"]'), "alias är bara huvudmannens"


def test_utan_ai_svar_visas_ingen_text(env):
    """Hellre ingen text än en text med namn (regel H1). Också en text utan namn väntar tills den är kontrollerad."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client, rubrik="Klagomål på maten")
    _p(client, aid, "falt", vad="Maten i matsalen")
    _p(client, aid, "handelse", datum="2026-10-23", text="Samtal med Anna Andersson")
    _byt(client, "HUVUDMAN")
    for vag in ("/klagomal", f"/klagomal/{aid}"):
        text = _huvudmannens_text(client, vag).get_text(" ", strip=True)
        assert VANTAR in text, vag
        for h in ("Maten i matsalen", "Klagomål på maten", "Anna", "Andersson"):
            assert h not in text, (vag, h)
    assert "Ta emot och diarieföra" in text, "stegen och datumen visas ändå"
    for falt in _huvudmannens_text(client, f"/klagomal/{aid}").select("textarea, input[type=text]"):
        assert VANTAR not in (falt.get("value") or "") + falt.get_text(), "väntetexten får aldrig stå i ett fält som sparas"
    r = client.post(f"/api/klagomal/{aid}/steg", data={"steg": "underlag"}, headers=_h(client))
    assert r.status_code == 409 and "kontroll" in r.json()["detail"], r.text


def test_andrad_text_vantar_igen_och_resten_star_kvar(env, ai):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client, rubrik="Klagomål på maten")
    _p(client, aid, "falt", vad="Maten i matsalen")
    _p(client, aid, "handelse", datum="2026-10-23", text="Samtal om maten")
    ai[0] = False
    _p(client, aid, "falt", vad="Maten och Olle Olsson i matsalen")
    _byt(client, "HUVUDMAN")
    text = _huvudmannens_text(client, f"/klagomal/{aid}").get_text(" ", strip=True)
    assert "Samtal om maten" in text and VANTAR in text
    assert "Olle" not in text and "Maten i matsalen" not in text, "den gamla tvättade texten visas inte för en ny text"
    ai[0] = True
    text = _huvudmannens_text(client, f"/klagomal/{aid}")  # att titta sätter igång kontrollen i bakgrunden
    text = _huvudmannens_text(client, f"/klagomal/{aid}").get_text(" ", strip=True)
    # Efternamnet finns i skolregistret, så koden har redan bytt det mot [namn]; förnamnet tog AI-stödet.
    assert "Maten och [borttaget] [namn] i matsalen" in text and VANTAR not in text
    assert "Olle" not in text and "Olsson" not in text


def test_underlaget_byggs_av_den_tvattade_texten_och_ar_det_enda_huvudmannen_oppnar(env, ai):
    client, db = env
    logga_in(client, "ADMIN")
    aid, namn = _fyllt_klagomal(client, db)
    d = fitz.open()
    d.new_page().insert_text((72, 72), f"Klagomål från Anna Andersson om {namn}")
    r = client.post(f"/api/arenden/{aid}/bilaga", files={"file": ("klagomal.pdf", d.tobytes(), "application/pdf")},
                    headers=_h(client))
    bilaga_fil = sqlite3.connect(db).execute("SELECT id FROM fil WHERE handling_id = ?", (r.json()["handling_id"],)).fetchone()[0]
    _byt(client, "HUVUDMAN")
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "underlag"}, headers=_h(client)).status_code == 200
    main = _huvudmannens_text(client, f"/klagomal/{aid}")
    lankar = {a["href"] for a in main.select(f'a[href^="/klagomal/{aid}/fil/"]')}
    assert len(lankar) == 1, lankar
    r = client.get(lankar.pop())
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    pdf = " ".join(s.get_text() for s in fitz.open(stream=r.content, filetype="pdf"))
    for h in _hemligt(namn):
        assert h not in pdf, h
    assert re.search(r"Elev \d+", pdf) and "Kalle Karlsson" in pdf and "Underlag till styrelsen" in pdf
    # Bilagan är en handling i klartext: den öppnar huvudmannen inte.
    assert client.get(f"/klagomal/{aid}/fil/{bilaga_fil}").status_code == 404
    # Ändrat medvetet (S4, docs/plan/2026-11-13_sex_beslut.md): grinden förklarar med 403 i stället för att skicka vidare.
    assert client.get(f"/filer/{bilaga_fil}", follow_redirects=False).status_code == 403


def test_deltagare_kopplas_till_registret_bara_nar_namnet_ar_entydigt(env):
    client, db = env
    logga_in(client, "ADMIN")
    pid, namn = _elev(db)
    aid = _klagomal(client)
    c = sqlite3.connect(db)
    for roll, n, vantat in (("ELEV", namn.upper(), pid), ("ELEV", "Finns Inteiregistret", None), ("PERSONAL", namn, None)):
        r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": roll, "namn": n}, headers=_h(client))
        assert r.status_code == 200, r.text[:200]
        assert c.execute("SELECT person_id FROM arende_deltagare WHERE arende_id = ? ORDER BY id DESC LIMIT 1",
                         (aid,)).fetchone()[0] == vantat, (roll, n)
    # Två i registret med samma namn: ingen koppling, för de får aldrig slås ihop (regel H4).
    c.execute("INSERT INTO person (typ, kalla, extern_id, namn) VALUES ('ELEV', 'TEST', 'dubbel', ?)", (namn,))
    c.commit()
    r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": namn}, headers=_h(client))
    assert r.status_code == 200
    assert c.execute("SELECT person_id FROM arende_deltagare WHERE arende_id = ? ORDER BY id DESC LIMIT 1", (aid,)).fetchone()[0] is None


def test_en_aldre_tvatt_skriver_inte_over_en_nyare(env):
    """Varje ändring startar en tvätt i bakgrunden, och AI-stödet svarar långsamt. En tvätt som började före en ny fråga
    blev klar sist och skrev över den nyare kopian: frågan väntade igen, fast den var kontrollerad (demon 2026-11-12)."""
    import asyncio
    from diarium import agent, klagomal
    from diarium.db import connect
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client, rubrik="Klagomål på skolmaten")
    _p(client, aid, "fraga", text="Vem lagar maten?")
    c, c2 = connect(db), connect(db)
    langsam = [True]

    async def ask_llm(prompt, system, schema, tank=False):
        if langsam[0]:
            # Medan den första tvätten väntar på AI-stödet kommer en fråga till, och en annan tvätt blir klar.
            langsam[0] = False
            klagomal.fraga_lagg_till(c2, aid, "Hur många portioner lagas varje dag?")
            assert await klagomal.anonymisera(c2, aid)
        return {"strangar": []}
    agent_ask = agent.ask_llm
    agent.ask_llm = ask_llm
    try:
        asyncio.run(klagomal.anonymisera(c, aid))
    finally:
        agent.ask_llm = agent_ask
    # Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 39): registratorn godkänner texten innan styrelsen ser den.
    godkann_tvatt(c, aid)
    tv, vantar = klagomal.tvattad(c, aid)
    c.close(), c2.close()
    assert not vantar, "båda frågorna är kontrollerade"
    _byt(client, "HUVUDMAN")
    text = _huvudmannens_text(client, f"/klagomal/{aid}").get_text(" ", strip=True)
    assert "Hur många portioner lagas varje dag?" in text and "Vem lagar maten?" in text
    assert VANTAR not in text


def test_hjalptexten_sager_inte_att_styrelsen_ser_kontakten(env):
    """Hjälptexten vid "Hur nås klaganden?" sa "Syns för styrelsen" efter regel H6 (2026-11-12)."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    falt = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one("#k-kontakt").find_parent("div")
    text = falt.get_text(" ", strip=True)
    assert "Aldrig för styrelsen" in text and "Syns för styrelsen" not in text, text


@pytest.fixture
def ai_enhet(monkeypatch):
    """AI-stödet listar både en person och skolenheten (det hände på demon 2026-11-12)."""
    from diarium import agent

    async def ask_llm(prompt, system, schema, tank=False):
        return {"strangar": ["Exempelskolan F–9", "Olle Olsson"]} if "strangar" in schema["properties"] else {}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    auto_godkann_tvatt(monkeypatch)  # registratorn godkänner tvätten (pass 03, punkt 39)


def _pdf_fil(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def test_huvudmannens_enhet_star_kvar_och_handling_utan_beskrivning_vantar_inte(env, ai_enhet):
    """Demon 2026-11-12: AI-stödet tog bort skolenhetens namn ("[borttaget], årskurs 7"), och en handling utan
    beskrivning stod som "Texten kontrolleras innan den visas." i underlaget, fast inget väntade. Huvudmannens egna enheter
    pekar inte ut någon person: styrelsen behöver veta vilken enhet klagomålet gäller."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client, rubrik="Klagomål på tillsynen")
    _p(client, aid, "falt", vad="Tillsynen på rasterna", enhet="Exempelskolan F–9", arskurs="7")
    _p(client, aid, "handelse", datum="2026-11-03", text="Olle Olsson ringde om rasten.")
    _p(client, aid, "jav", namn="Kalle Karlsson", skal="Har ett barn i samma klass.")
    r = client.post(f"/api/arenden/{aid}/bilaga", files={"file": ("brev.pdf", _pdf_fil("Brevet"), "application/pdf")},
                    headers=_h(client))
    assert r.status_code == 200, r.text[:200]
    # Ett uppladdat dokument har ingen beskrivning förrän AI-stödet eller registratorn har fyllt i den.
    assert not sqlite3.connect(db).execute("SELECT beskrivning FROM handling WHERE id = ?",
                                           (r.json()["handling_id"],)).fetchone()[0]
    _byt(client, "HUVUDMAN")
    client.get(f"/klagomal/{aid}")  # tvätten körs i bakgrunden
    text = _huvudmannens_text(client, f"/klagomal/{aid}").get_text(" ", strip=True)
    assert "Exempelskolan F–9" in text, "enheten står kvar"
    assert "Olle" not in text and "Olsson" not in text, "personen tas bort"
    assert VANTAR not in text, "en handling utan beskrivning väntar inte"
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "underlag"}, headers=_h(client)).status_code == 200
    from diarium.db import connect
    from diarium.klagomal import underlag_markdown
    c = connect(db)
    md = underlag_markdown(c, aid)
    c.close()
    assert VANTAR not in md and "Exempelskolan F–9" in md, md
    assert "Har ett barn i samma klass." in md and "klass.." not in md, "en punkt efter skälet, inte två"
