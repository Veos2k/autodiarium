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
    # Ändrat medvetet (plan 2026-12-11_nyckelstatus_och_namngivna_elever, D1): personerna står nu sist som en bilaga.
    assert "Bilaga: berörda personer" in pdf_text, pdf_text
    assert pdf_text.index("Bilaga: berörda personer") > pdf_text.index("Anmälarens egna ord"), pdf_text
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
    # PT4 (beslut av användaren 2026-12-04): AI:ns motivering är bredaste kolumnen, Får taggen smalare.
    import re as _re
    m_mot = _re.search(r"#taggforslag\s+th:nth-child\(2\)[^\{]*\{[^}]*width:\s*(\d+)%", css)
    m_far = _re.search(r"#taggforslag\s+th:nth-child\(3\)[^\{]*\{[^}]*width:\s*(\d+)%", css)
    assert m_mot and m_far and int(m_mot.group(1)) > int(m_far.group(1)), (m_mot, m_far)


def test_pt6_anmalan_granska_kraver_inte_exakt_klockslag_och_far_valda_elever(monkeypatch):
    """PT6 (beslut av användaren 2026-12-04): ungefärlig tid ('3 dec efter lunch') och angiven plats räcker;
    kräv aldrig exakt klockslag, och ta hänsyn till redan valda elever."""
    from diarium import formulera

    sedda = []

    async def falsk_llm(prompt, system, schema, vanta=35):
        sedda.append((prompt, system))
        return {"bedomning": "OK", "varningar": [], "kommentar": "Ser bra ut.", "forslag": ""}

    monkeypatch.setattr("diarium.formulera._llm", falsk_llm)
    res = asyncio.run(formulera.anmalan_granska(
        "Den 3 dec efter lunch knuffades två elever i korridoren på högstadiet. Jag pratade med dem vid händelsen och efteråt.",
        sort="KRANKNING",
        valda_namn=["Elsa Engström (9A)", "Liam Lind (9A)"],
    ))
    assert res["ok"] is True and sedda
    prompt, system = sedda[0]
    assert "klockslag" in prompt.lower() or "klockslag" in system.lower()
    assert "Elsa Engström (9A)" in prompt and "Liam Lind (9A)" in prompt


def test_pt8_personval_pa_steg1_bakom_porten_ai_matchning_och_skydd_1_dolt(env, monkeypatch):
    """PT8 (beslut av användaren 2026-12-04): personval ur skolregistret finns direkt på steg 1 bakom Porten,
    skydd=1 visas aldrig vare sig i sökning eller AI-matchning, och valda personer följer med till steg 2 och PDF:en."""
    client, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    elever = c.execute("SELECT id, namn, klass FROM person WHERE aktiv = 1 AND typ = 'ELEV' ORDER BY id LIMIT 2").fetchall()
    assert len(elever) == 2
    vanlig, skyddad = elever[0], elever[1]
    c.execute("UPDATE person SET skydd = 1 WHERE id = ?", (skyddad["id"],))
    c.commit()
    c.close()

    # T3: utan Porten ger /lamna-in/anmal/personer 403.
    assert client.get(f"/lamna-in/anmal/personer?q={vanlig['namn'][:3]}").status_code == 403

    # Bakom Porten: steg 1 har personvalsrutan direkt i Vad har hänt?
    porten(client, "ola.idrott@skola.se")
    s = BeautifulSoup(client.get("/anmal").text, "html.parser")
    steg_vad = s.select_one('[data-steg="vad"]')
    assert steg_vad is not None
    assert steg_vad.select_one("#anmal-person-ruta") is not None
    assert steg_vad.select_one('input#anmal-person-q[hx-get="/lamna-in/anmal/personer"]') is not None
    assert steg_vad.select_one("#anmal-valda") is not None

    # Sökning bakom Porten hittar vanlig elev men döljer skydd=1 (både på namn och på klass).
    r_sok = client.get(f"/lamna-in/anmal/personer?q={vanlig['namn'].split()[0]}")
    assert r_sok.status_code == 200 and vanlig["namn"] in r_sok.text
    r_skydd = client.get(f"/lamna-in/anmal/personer?q={skyddad['namn'].split()[0]}")
    assert r_skydd.status_code == 200 and skyddad["namn"] not in r_skydd.text
    if skyddad["klass"]:
        r_kl = client.get(f"/lamna-in/anmal/personer?klass={skyddad['klass']}")
        assert r_kl.status_code == 200 and skyddad["namn"] not in r_kl.text

    # AI-granskning matchar vanlig elev som nämns i texten, men aldrig skydd=1, och sätter saknar_personer.
    async def falsk_llm(prompt, system, schema, vanta=35):
        return {"bedomning": "OK", "varningar": [], "kommentar": "Sakligt.", "forslag": ""}

    monkeypatch.setattr("diarium.formulera._llm", falsk_llm)
    r_m = client.post(
        "/lamna-in/anmal/granska",
        data={"vad": f"Efter lunch i korridoren blev {vanlig['namn']} och {skyddad['namn']} inblandade i en knuff.", "sort": "KRANKNING"},
    )
    assert r_m.status_code == 200, r_m.text
    dm = r_m.json()
    match_ids = [p["id"] for p in dm.get("matchade_personer") or []]
    assert vanlig["id"] in match_ids and skyddad["id"] not in match_ids
    assert dm.get("saknar_personer") is False

    r_tom = client.post(
        "/lamna-in/anmal/granska",
        data={"vad": "Efter lunch i korridoren på högstadiet knuffades två elever framför skåpen.", "sort": "KRANKNING"},
    )
    assert r_tom.status_code == 200
    dt = r_tom.json()
    assert dt.get("matchade_personer") == [] and dt.get("saknar_personer") is True

    # T1 + T4: valda person_id från steg 1 följer med till steg 2 förifyllda och in i PDF-handlingen!
    anmalan = {
        "epost": "ola.idrott@skola.se",
        "vad": "Den 3 dec efter lunch knuffades en elev i korridoren på högstadiet.",
        "allvar": "ALLVARLIG",
        "lost": "Vet inte",
        "uppfoljning": UPPF_DAG,
        "person_id": [str(vanlig["id"])],
    }
    r1 = client.post("/anmal", data=anmalan, follow_redirects=False)
    assert r1.status_code == 303, r1.text[:300]
    steg2_url = r1.headers["location"]
    s2 = BeautifulSoup(client.get(steg2_url).text, "html.parser")
    assert s2.select_one(f'#anmal-valda input[name="person_id"][value="{vanlig["id"]}"]') is not None
    r2 = client.post(steg2_url, data=anmalan)
    assert r2.status_code == 200, r2.text[:300]
    nr = BeautifulSoup(r2.text, "html.parser").find(id="anmal-nr").get_text(strip=True)
    pdf_text = rader(
        db,
        "SELECT f.extraherad_text FROM fil f JOIN handling h ON h.id = f.handling_id "
        "JOIN arende a ON a.id = h.arende_id WHERE a.arende_nr = ? AND f.roll = 'ORIGINAL'",
        (nr,),
    )
    assert vanlig["namn"] in (pdf_text or "")


def test_pt7_inaktuellt_forslag_och_infoga_namn_i_app_js(env):
    """PT7 + PT8: gränssnittet och app.js spärrar inaktuella AI-förslag direkt vid redigering, frågar snällt vid
    stegbyte (utan sidlåsande blur-popup) och låter användaren infoga valda elevnamn direkt i beskrivningen."""
    client, _db = env
    porten(client, "ola.idrott@skola.se")
    s = BeautifulSoup(client.get("/anmal").text, "html.parser")
    notis = s.select_one("#anmal-andrad-notis")
    fraga = s.select_one("#anmal-steg-fraga")
    assert notis is not None and notis.has_attr("hidden")
    assert "Kontrollera din ändrade text (AI)" in notis.get_text()
    assert fraga is not None and fraga.has_attr("hidden")
    assert "Gå vidare ändå" in fraga.get_text() and "Kontrollera igen (AI)" in fraga.get_text()
    logga_in(client, "ADMIN")
    js = client.get("/static/app.js").text
    assert "anmal-andrad-notis" in js and "inaktuell" in js
    assert "anmal-steg-fraga" in js and "btn-anmal-fraga-vidare" in js
    assert "infoga-namn" in js and "matchade_personer" in js


def test_pt2b_granska_sekretessandring_kontrollerar_indirekt_identifierbarhet_begaran_och_motstridiga_skal(env):
    """PT2b (beslut av användaren 2026-12-06 efter fynd på handling 17):
    1) JSON-schemat tvingar faktautdrag (identifierande uppgifter, känsligt innehåll, skäl stämmer) FÖRE instammer.
    2) Systemprompten täcker indirekt identifierbarhet (förnamn + klass / vårdnadshavare), att även en begäran som
       själv avslöjar en kränkningsutredning omfattas av OSL 23:2 st.2, samt 5 kap. 2 § OSL för avsändare.
    3) Deterministisk skyddsspärr: om AI:n själv konstaterar identifierbar person + känsligt innehåll + falskt skäl
       när all sekretess tas bort kan instammer aldrig bli True."""
    from diarium import agent

    sys_low = agent.SEKRETESS_ANDRING_SYSTEM.lower()
    assert "vårdnadshavare" in sys_low or "förälder" in sys_low
    assert "begäran" in sys_low
    assert "5 kap. 2" in sys_low

    sedda = []

    async def falsk_llm_motstridig(prompt, system, schema):
        sedda.append((prompt, system, schema))
        # Simulera ett inkonsekvent LLM-svar som råkar sätta instammer=True trots att fakta motbevisar skälet.
        return {
            "identifierande_uppgifter": "Elsa i 4B, dotter till Karin Svensson <karin.s@example.se>",
            "identifierbar_person": True,
            "kansligt_innehall": "Utredning om kränkande behandling (knuffad på rasterna).",
            "har_kansligt_innehall": True,
            "skal_stammer_med_handlingen": False,
            "instammer": True,
            "kommentar": "Elsa i 4B kan identifieras via Karin Svensson och mejlet avslöjar en kränkningsutredning.",
        }

    handling_17_text = (
        "Beskrivning: Begäran om allmän handling – utredning kränkande behandling – åk 4B\n"
        "Avsändare: Karin Svensson <karin.s@example.se>\n"
        "Dokumentets text:\n"
        "Jag begär att få ta del av utredningen om min dotter Elsa i 4B efter min anmälan om att hon blev knuffad på rasterna."
    )
    res = asyncio.run(agent._granska_sekretessandring_riktig(
        handling_17_text,
        {"sekretess_lagrum": ["OSL 23:2 st.2"], "sekretess_falt": ["avsandare"]},
        {"sekretess_lagrum": [], "sekretess_falt": []},
        "man vet inte vilken elsa det gäller",
        "- OSL 23:2 st.2 (rakt skaderekvisit): kränkande behandling och särskilt elevstöd.",
        llm=falsk_llm_motstridig,
    ))
    assert sedda
    props = list(sedda[0][2]["properties"].keys())
    # Faktautdraget måste ligga FÖRE instammer i JSON-schemat så modellen analyserar före omdöme.
    for f in ("identifierande_uppgifter", "identifierbar_person", "kansligt_innehall", "har_kansligt_innehall", "skal_stammer_med_handlingen"):
        assert f in props and props.index(f) < props.index("instammer"), (f, props)
    assert res["instammer"] is False, "Deterministisk spärr ska hindra instammer=True när fakta motbevisar borttagning av sekretess"


