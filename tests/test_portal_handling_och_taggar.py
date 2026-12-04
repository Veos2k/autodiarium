"""Tester för PT1–PT4 (docs/plan/2026-12-04_portal_handling_och_taggar.md).

PT1: Personer valda i Personalingångens UI skrivs med i själva anmälningshandlingen (PDF:en).
PT2: Sekretessprövningen får indirekt identifierbarhetskontext för elevärenden och rensar gammal TVEKSAM_MARKERING.
PT3: AI-granskning och förslag på saklig formulering i Personalingångens anmälningsformulär (bakom Porten).
PT4: Kompakt tabell 'Nya taggar att godkänna' på Idag (ingen Grupp-kolumn, bredare Får taggen, knappar på samma rad).
"""
import asyncio
import json
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import bekrafta_lank, falsk_post, porten, skicka_anmalan  # noqa: E402
from test_elevarende_p0 import env, logga_in, rader  # noqa: E402,F401

UPPF_DAG = (__import__("datetime").date.today() + __import__("datetime").timedelta(days=14)).isoformat()


@pytest.fixture(autouse=True)
def _nollstall(monkeypatch):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    if hasattr(eht, "_GRANSKA_SENASTE"):
        eht._GRANSKA_SENASTE.clear()
    falsk_post(monkeypatch)


def test_pt1_valda_elever_och_personal_skrivs_in_i_anmalningshandlingen(env):
    """PT1: När anmälaren inte nämner elevens namn i fritexten men väljer eleven i UI:t ska namn, roll och klass
    stå med i själva anmälningshandlingen (PDF:en), aldrig i diariets beskrivning eller öppet diarium."""
    client, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    elev = c.execute("SELECT id, namn, klass FROM person WHERE aktiv = 1 AND typ = 'ELEV' ORDER BY id LIMIT 1").fetchone()
    pers = c.execute("SELECT id, namn, titel FROM person WHERE aktiv = 1 AND typ = 'PERSONAL' ORDER BY id LIMIT 1").fetchone()
    c.close()
    assert elev is not None

    # Beskrivningen saknar avsiktligt elevens namn (exakt som i handling 61).
    anmalan = {
        "epost": "ola.idrott@skola.se",
        "vad": "En elev i årskurs 9 blev upprepade gånger knuffad och kallad öknamn i korridoren efter lunchen.",
        "allvar": "UPPREPAD",
        "lost": "Vet inte",
        "uppfoljning": UPPF_DAG,
    }
    valda_ids = [str(elev["id"])] + ([str(pers["id"])] if pers else [])
    r = skicka_anmalan(client, anmalan, andra={"person_id": valda_ids})
    assert r.status_code == 200, r.text[:300]
    nr = BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text(strip=True)

    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    aid = c.execute("SELECT id FROM arende WHERE arende_nr = ?", (nr,)).fetchone()["id"]
    h = c.execute("SELECT id, beskrivning FROM handling WHERE arende_id = ? AND kanal = 'PERSONALPORTAL'", (aid,)).fetchone()
    pdf_text = c.execute(
        "SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (h["id"],)
    ).fetchone()["extraherad_text"]
    c.close()

    # T4 + PT1: elevens namn och klass finns i den diarieförda handlingen (PDF:en) tillsammans med anmälarens egna ord.
    assert "Berörda personer" in pdf_text, pdf_text
    assert elev["namn"] in pdf_text, f"Elevens namn saknas i PDF:en: {pdf_text}"
    if elev["klass"]:
        assert elev["klass"] in pdf_text
    if pers:
        assert pers["namn"] in pdf_text
    assert "knuffad och kallad öknamn" in " ".join(pdf_text.split())
    # R2: elevens namn får aldrig hamna i diariets beskrivning eller i öppet diarium / för revisor.
    assert elev["namn"] not in (h["beskrivning"] or "")

    # Negativt test (T3): revisorn och /oppet ser inte namnet.
    client.cookies.clear()
    assert elev["namn"] not in client.get("/oppet").text
    logga_in(client, "REVISOR")
    assert elev["namn"] not in client.get("/diarium").text


def test_pt1_valda_elever_skrivs_in_aven_vid_oro_och_olycksfall(env):
    """PT1 gäller alla tre vägarna i anmal_skapa (Kränkning, Oro, Olycksfall)."""
    client, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    elev = c.execute("SELECT id, namn, klass FROM person WHERE aktiv = 1 AND typ = 'ELEV' ORDER BY id LIMIT 1").fetchone()
    c.close()
    assert elev is not None

    for sort_forval, vad in (
        ("ORO", "Tror att elev i år 9 använder alkohol under skoltid och luktade alkohol på lektionen."),
        ("OLYCKA", "En elev föll från klätterställningen på rasten och slog i armen."),
    ):
        anmalan = {
            "epost": "ola.idrott@skola.se",
            "sort_forval": sort_forval,
            "vad": vad,
            "allvar": "ANNAT",
            "lost": "Ja, det har upphört",
        }
        r = skicka_anmalan(client, anmalan, andra={"person_id": [str(elev["id"])]})
        assert r.status_code == 200, (sort_forval, r.text[:300])
        nr = BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text(strip=True)
        pdf_text = rader(
            db,
            "SELECT f.extraherad_text FROM fil f JOIN handling h ON h.id = f.handling_id "
            "JOIN arende a ON a.id = h.arende_id WHERE a.arende_nr = ? AND f.roll = 'ORIGINAL'",
            (nr,),
        )
        assert elev["namn"] in (pdf_text or ""), f"{sort_forval}: elevnamn saknas i PDF: {pdf_text}"


def test_pt2_sekretesskontroll_laser_filtext_och_osl_identifiarbarhet(env, monkeypatch):
    """PT2 (beslut av användaren 2026-12-04): sekretess-kontroll (api.py & chatt.py) skickar dokumentets verkliga
    extraherade text + fullständig katalog med skaderekvisit/galler_inte till granska_sekretessandring, som har
    tydliga regler om identifierbarhet och rakt skaderekvisit (OSL 23:2 st.2) och tillräcklig svarslängd (maxLength>=900).
    Dessutom rensas gammal TVEKSAM_MARKERING när en ny sekretessprövning hittar lagrum."""
    from diarium import agent, service

    client, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    aid = service.arende_skapa(c, "Anmälan om kränkande behandling", typ="KRANKNING")
    from diarium.intake import ingest
    from diarium.store import get_store
    pdf_text = "Två elever brottades i korridoren. Det var tydligt inte på skoj. Andra elever stod runt och hejade på."
    hid = ingest(
        c, get_store(),
        service.pdf_fran_markdown(pdf_text),
        "anmalan_anonym.pdf", "application/pdf", aktor=("SYSTEM", None), kanal="PERSONALPORTAL",
    )
    service.handling_koppla(c, hid, aid)

    # 1. sekretess_kontroll_underlag inkluderar PDF:ens faktiska text samt skaderekvisit och galler_inte.
    underlag, katalog = agent.sekretess_kontroll_underlag(c, hid)
    assert "Två elever brottades i korridoren" in underlag, underlag
    assert "OSL 23:2 st.2 (rakt skaderekvisit)" in katalog
    assert "beslutet är offentligt" in katalog

    # 2. granska_sekretessandring skickar tydlig OSL-regel om identifierbarhet + rakt skaderekvisit och maxLength >= 900.
    sedda = []

    async def falsk_llm(prompt, system, schema, tank=False):
        sedda.append((prompt, system, schema))
        return {"instammer": True, "kommentar": "Inga elever går att identifiera i dokumentets text. Rätt att ta bort markeringen."}

    res = asyncio.run(agent._granska_sekretessandring_riktig(
        underlag,
        {"sekretess_lagrum": ["OSL 23:2 st.2"], "sekretess_falt": []},
        {"sekretess_lagrum": [], "sekretess_falt": []},
        "jag ser ingen personlig information i handlingen",
        katalog,
        llm=falsk_llm,
    ))
    assert res["instammer"] is True
    assert sedda
    prompt, system, schema = sedda[0]
    assert "Två elever brottades i korridoren" in prompt
    assert "identifiera" in system.lower() and "rakt skaderekvisit" in system.lower()
    assert schema["properties"]["kommentar"]["maxLength"] >= 900

    # 3. POST /api/handlingar/{id}/sekretess-kontroll (HTTP, T1) skickar verkligen dokumenttexten vidare.
    sedd_http = []

    async def spion_granska(handling_text, fore, efter, skal, sekretess_text, llm=None):
        sedd_http.append((handling_text, sekretess_text))
        return {"instammer": True, "kommentar": "Ingen elev går att identifiera i texten."}

    monkeypatch.setattr("diarium.agent.granska_sekretessandring", spion_granska)
    logga_in(client, "ADMIN")
    r = client.post(
        f"/api/handlingar/{hid}/sekretess-kontroll",
        data={"skal": "Ingen elev går att identifiera i filen."},
        headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")},
    )
    assert r.status_code == 200 and "AI-stödet instämmer" in r.text
    assert sedd_http and "Två elever brottades i korridoren" in sedd_http[0][0]
    assert "rakt skaderekvisit" in sedd_http[0][1]

    # 4. content/chatt.md (Fråga AI) bär samma tydliga regel om identifierbarhet och rakt skaderekvisit.
    from diarium import chatt
    sp = chatt.systemprompt(c)
    assert "identifierbar enskild" in sp.lower() and "rakt skaderekvisit" in sp.lower()

    # 5. sekretess_forslag_spara rensar gammal TVEKSAM_MARKERING när en ny prövning hittar lagrum.
    service.sekretess_forslag_spara(c, hid, [], [], "Ingen känslig uppgift hittad.", ("AI", None), modell="test")
    skal_fore = json.loads(c.execute("SELECT ai_sakerhet_skal FROM handling WHERE id = ?", (hid,)).fetchone()["ai_sakerhet_skal"] or "[]")
    assert service.TVEKSAM_MARKERING in skal_fore
    service.sekretess_forslag_spara(c, hid, ["OSL 23:2 st.2"], [], "Känslig uppgift om namngiven elev.", ("AI", None), modell="test")
    skal_efter = json.loads(c.execute("SELECT ai_sakerhet_skal FROM handling WHERE id = ?", (hid,)).fetchone()["ai_sakerhet_skal"] or "[]")
    assert service.TVEKSAM_MARKERING not in skal_efter
    assert any("OSL 23:2 st.2" in s for s in skal_efter)
    c.close()


def test_pt5_datum_hjalp_pa_arendesidan_ligger_bakom_fragetecken(env):
    """PT5 (beslut av användaren 2026-12-04): hjälptexten för Datum (tomt = i dag) på ärendesidan ligger bakom
    en ?-ikon till höger om etiketten (i .etikett-rad), inte som en rad under datumväljaren som förskjuter fälten."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = rader(db, "SELECT MIN(id) FROM arende WHERE status = 'OPPEN' AND typ = 'ARENDE'")
    assert aid
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    datum_inp = s.select_one("input#skapa-datum[type=date]")
    assert datum_inp is not None
    rad = datum_inp.find_parent("div", class_="form-row")
    assert rad.find("small") is None, "Ingen hjälptext under datumväljaren — ska ligga bakom ?-ikonen"
    etikett_rad = rad.select_one(".etikett-rad")
    assert etikett_rad is not None
    assert etikett_rad.select_one('label[for="skapa-datum"]') is not None
    hjalp = etikett_rad.select_one("details.hjalp")
    assert hjalp is not None and "fredagens datum" in hjalp.get_text()


def test_pt3_portal_ai_granskning_och_formulering_kraver_porten_och_fungerar(env, monkeypatch):
    """PT3: Personalingångens anmälningsformulär erbjuder AI-granskning och förslag på saklig formulering.
    Utan Porten/utkast-token: 403. Bakom Porten: kontrollerar texten, föreslår formulering och visar knappen i UI."""
    client, _db = env

    # Negativt test (T3): utan Porten eller utkast-token ska /lamna-in/anmal/granska alltid svara 403.
    r_utan = client.post("/lamna-in/anmal/granska", data={"vad": "En elev blev knuffad i korridoren idag.", "sort": "KRANKNING"})
    assert r_utan.status_code == 403

    # Logga in bakom Porten som personal.
    porten(client, "ola.idrott@skola.se")
    s = BeautifulSoup(client.get("/anmal").text, "html.parser")
    btn = s.select_one("#btn-anmal-granska")
    assert btn is not None and "AI" in btn.get_text(), "Knappen för AI-granskning ska synas och vara märkt AI (art. 50.1)"
    assert s.select_one("#anmal-granska-svar") is not None

    # Tom/för kort text -> 400 med X-Fel-Falt: vad.
    r_tom = client.post("/lamna-in/anmal/granska", data={"vad": "kort", "sort": "KRANKNING"})
    assert r_tom.status_code == 400 and r_tom.headers.get("X-Fel-Falt") == "vad"

    # Mocka lokal LLM så testet prövar både deterministiska kontroller och AI-omformulering.
    async def falsk_llm(prompt, system, schema, vanta=35):
        return {
            "bedomning": "VARNING",
            "varningar": ["Ange gärna när och var händelsen inträffade."],
            "kommentar": "Undvik värdeord som 'ljuger'; beskriv i stället vad som hände och sades.",
            "forslag": "Under tisdagen knuffade elev A elev B mot skåpen i korridoren och kallade elev B fula ord. Jag gick emellan och talade med eleverna.",
        }

    monkeypatch.setattr("diarium.formulera._llm", falsk_llm)
    r_ok = client.post(
        "/lamna-in/anmal/granska",
        data={"vad": "Han är jätteelak och ljuger alltid, idag knuffade han en annan elev i korridoren.", "sort": "KRANKNING"},
    )
    assert r_ok.status_code == 200, r_ok.text
    d = r_ok.json()
    assert d["ok"] is False and d["ai_svarade"] is True
    assert d["varningar"] and d["forslag"].startswith("Under tisdagen")

    # Fungerar även med giltig utkast-token på steg 2 (/anmal/bekrafta/{token}) när man klickat Ändra.
    _r1, lank = bekrafta_lank(client, {
        "epost": "ola.idrott@skola.se",
        "vad": "En elev blev knuffad på skolgården under lunchen.",
        "allvar": "ALLVARLIG",
        "lost": "Vet inte",
        "uppfoljning": UPPF_DAG,
    })
    token = lank[1].rsplit("/", 1)[-1]
    client.cookies.clear()
    r_tok = client.post(
        "/lamna-in/anmal/granska",
        data={"vad": "En elev blev knuffad på skolgården under lunchen.", "sort": "KRANKNING", "token": token},
    )
    assert r_tok.status_code == 200


def test_pt4_nya_taggar_pa_idag_utan_grupp_och_knappar_pa_en_rad(env):
    """PT4: Tabellen Nya taggar att godkänna på Idag saknar kolumnen Grupp, ger Får taggen bredd och håller
    Godkänn + Avslå på samma rad."""
    client, _db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    tab = s.select_one("table#taggforslag")
    assert tab is not None, "demon ska ha väntande taggförslag på Idag"
    rubriker = [th.get_text(strip=True) for th in tab.select("thead th")]
    assert "Grupp" not in rubriker, f"Kolumnen Grupp ska vara borttagen: {rubriker}"
    assert rubriker == ["Tagg", "AI:ns motivering", "Får taggen", "Åtgärd"]
    assert not tab.select('td[data-etikett="Grupp"]')
    # Varje rad har en icke-radbrytande knapprad för Godkänn + Avslå.
    for rad in tab.select("tbody tr"):
        knappar = rad.select("td.knapprad .tagg-knappar button")
        assert [b.get_text(strip=True) for b in knappar] == ["Godkänn", "Avslå"]

    css = client.get("/static/app.css").text
    assert "#taggforslag" in css and ".tagg-knappar" in css and "flex-wrap: nowrap" in css
