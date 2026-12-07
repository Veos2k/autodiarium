"""HTTP-tester för Omhändertagande av föremål i Personalingången (5 kap. 22–24 §§ skollagen, OF1–OF5,
beslut av användaren 2026-12-06). Allt via HTTP (AGENTS.md T1, T3, T4)."""
import json
import os
import re
import sqlite3
import sys
from datetime import date, timedelta

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_eht_anmal import ANMALAN  # noqa: E402
from test_elevarende_p0 import env, logga_in  # noqa: E402,F401
from test_en_sida import _utan_ai  # noqa: E402


@pytest.fixture(autouse=True)
def _rensa():
    from diarium import foremal
    foremal._SENASTE.clear()
    foremal._FORSLAG_SENASTE.clear()
    yield
    foremal._SENASTE.clear()
    foremal._FORSLAG_SENASTE.clear()


@pytest.fixture
def mejl(monkeypatch):
    return falsk_post(monkeypatch)


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def test_of1_foremal_kraver_porten_och_lankas_fran_personalingang(env, mejl):
    """OF1 + T3: /lamna-in?val=foremal kräver Porten; POST utan Porten ger 403 och skapar inget."""
    client, db = env

    # Utan Porten: GET visar Porten med val=foremal; båda POST-rutterna ger 403.
    r_utan = client.get("/lamna-in?val=foremal")
    assert r_utan.status_code == 200
    assert BeautifulSoup(r_utan.text, "html.parser").select_one("form#porten input[name=val][value=foremal]")

    r_post_utan = client.post("/lamna-in/foremal", data={
        "elev_namn": "Test Elev 8B",
        "foremal": "Vape",
        "beskrivning": "Omhändertog en vape i korridoren efter rasten.",
        "grund": "STORANDE",
        "aterlamnande": "VARDNADSHAVARE",
    })
    assert r_post_utan.status_code == 403

    r_ai_utan = client.post("/lamna-in/foremal/forslag", data={
        "foremal": "Vape",
        "beskrivning": "Omhändertog en vape i korridoren efter rasten.",
    })
    assert r_ai_utan.status_code == 403

    c = _db(db)
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'foremal_personal'").fetchone()[0] == 0
    c.close()

    # Genom Porten med val=foremal -> landar direkt på /lamna-in?val=foremal.
    assert client.post("/lamna-in/porten", data={"epost": ANMALAN["epost"], "val": "foremal"}).status_code == 200
    lank = re.search(r"/lamna-in/oppna/[\w-]+", mejl[-1][2]).group(0)
    r_oppna = client.post(lank, follow_redirects=False)
    assert r_oppna.status_code == 303 and r_oppna.headers["location"] == "/lamna-in?val=foremal"

    # Valsidan visar kortet Omhändertaget föremål under Registrera uppgifter.
    s_val = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    kort = s_val.select_one('#li-lamna a#li-val-foremal[href="/lamna-in?val=foremal"]')
    assert kort is not None and "Omhändertaget föremål" in kort.get_text()

    # Formuläret är avskalat (beslut 2026-12-07: inga snabbchips eller separat föremålsruta), visar verifierad personal,
    # elevval, enhetlig AI-knapp, 5 kap. 22–23 §§, generell rektorskryssruta och följer E3 (_utan_ai).
    s = BeautifulSoup(client.get("/lamna-in?val=foremal").text, "html.parser")
    form = s.select_one('form#foremal-form[action="/lamna-in/foremal"]')
    assert form is not None
    assert "Ola Idrott" in s.get_text() and ANMALAN["epost"] in s.get_text()
    assert form.select_one('input#anmal-person-q[hx-get="/lamna-in/anmal/personer"]') is not None
    assert form.select("[data-foremal-chip]") == [], "Snabbknappar för föremål ska vara borttagna (beslut 2026-12-07)"
    assert form.select_one('input[name="foremal"]') is None, "Separat öppen föremålsruta ska vara borttagen (beslut 2026-12-07)"
    assert [r["value"] for r in form.select('input[name="grund"]')] == ["STORANDE", "KRANKANDE", "FARA"]
    assert [r["value"] for r in form.select('input[name="aterlamnande"]')] == ["SKOLDAGENS_SLUT", "VARDNADSHAVARE", "POLIS"]
    ai_btn = form.select_one("#btn-foremal-ai")
    assert ai_btn is not None and ai_btn.get_text(strip=True) == "Kontrollera och föreslå formulering (AI)"
    rektor_lbl = form.select_one("#foremal-rektor-rad")
    assert rektor_lbl is not None and rektor_lbl.get_text(" ", strip=True) == "Lämna över hantering och återlämnande till rektor"
    assert "vid vårdnadshavarkontakt" not in form.get_text().lower()
    assert _utan_ai(s)


def test_of3_ai_forslag_snyggar_till_rubrik_body_och_varnar_vid_narkotika_eller_vape(env, monkeypatch):
    """OF3: POST /lamna-in/foremal/forslag använder lokal AI för neutral rubrik (utan elevnamn), saklig body,
    föreslagen 5 kap. 22–23 §-grund samt deterministisk lagvarning för vape/snus och misstänkt narkotika."""
    client, db = env
    porten(client, ANMALAN["epost"])

    # För kort text -> 400 + X-Fel-Falt: beskrivning.
    r_kort = client.post("/lamna-in/foremal/forslag", data={"foremal": "Vape", "beskrivning": "kort"})
    assert r_kort.status_code == 400 and r_kort.headers.get("X-Fel-Falt") == "beskrivning"

    c = _db(db)
    elev = c.execute("SELECT id, namn, klass FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 ORDER BY id LIMIT 1").fetchone()
    c.close()

    # Mocka lokal LLM och kontrollera även att ett ev. elevnamn i AI-rubrik alltid rensas bort (PII-skydd).
    async def falsk_llm(prompt, system, schema, vanta=35):
        return {
            "rubrik": f"Omhändertagande av föremål ({elev['namn']}) – {elev['klass'] or 'åk 8'}",
            "text": f"Efter lunchrasten använde {elev['namn']} en vape i korridoren på ett sätt som störde undervisningen. Föremålet omhändertogs enligt 5 kap. 22 § skollagen.",
            "grund": "STORANDE",
            "aterlamnande": "VARDNADSHAVARE",
            "kommentar": "Texten är renskriven sakligt och grunden Störande för utbildningen föreslås.",
        }

    monkeypatch.setattr("diarium.formulera._llm", falsk_llm)
    r = client.post("/lamna-in/foremal/forslag", data={
        "person_id": str(elev["id"]),
        "foremal": "Vape",
        "beskrivning": "tog en vape i korridoren efter lunch, störde lektionen",
    })
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ai_svarade"] is True
    assert d["grund"] == "STORANDE" and d["aterlamnande"] == "VARDNADSHAVARE"
    assert elev["namn"].split()[0] not in d["rubrik"], f"Elevnamn får aldrig läcka in i diarierubriken: {d['rubrik']}"
    assert "Omhändertagande" in d["rubrik"]
    assert "5 kap. 22 §" in d["text"]
    assert any("4" in v or "vårdnadshavare" in v.lower() for v in d["varningar"])

    # Misstänkt THC-vape / narkotika -> deterministisk polisvarning och POLIS-rekommendation (5 kap. 23 § 2 st.).
    r_thc = client.post("/lamna-in/foremal/forslag", data={
        "person_id": str(elev["id"]),
        "foremal": "Vape",
        "beskrivning": "Omhändertog en vape som luktar cannabis och misstänks innehålla THC på toaletten.",
    })
    assert r_thc.status_code == 200
    d_thc = r_thc.json()
    assert d_thc["aterlamnande"] == "POLIS"
    assert any("polismyndigheten" in v.lower() or "polis" in v.lower() for v in d_thc["varningar"])


def test_of2_of4_hela_flodet_vape_4_dagar_och_polis_och_negativ_atkomst(env, mejl, monkeypatch):
    """OF2 + OF4 (T1, T3, T4):
    1) Vape/snus med vald elev + VARDNADSHAVARE -> OMHANDERTAGANDE-ärende, neutral rubrik, UPPRATTAD/PERSONALPORTAL PDF
       med OSL 23:2 st.2, exakt 4-dagarsfrist i PDF och på rektorns uppgift, noll PII i audit_logg, kvittomejl.
    2) POLIS + bifogad fil -> skyndsam polisuppgift i dag + foremal_polis-notis till BESLUTSFATTARE.
    3) T3: offentligt /oppet läcker inget elevnamn; ogiltig inmatning ger 400 med X-Fel-Falt."""
    client, db = env
    porten(client, ANMALAN["epost"])

    c = _db(db)
    elev = c.execute("SELECT id, namn, klass FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 ORDER BY id LIMIT 1").fetchone()
    c.close()

    # Saknar elev -> 400 + X-Fel-Falt: elev.
    r_utan_elev = client.post("/lamna-in/foremal", data={
        "foremal": "Snus",
        "beskrivning": "Omhändertog en snusdosa under matematiklektionen efter upprepade tillsägelser.",
        "grund": "STORANDE",
        "aterlamnande": "VARDNADSHAVARE",
    })
    assert r_utan_elev.status_code == 400 and r_utan_elev.headers.get("X-Fel-Falt") == "elev"

    # Mocka lokal AI för automatisk rapportpolering vid inlämning.
    async def falsk_llm(prompt, system, schema, vanta=35):
        return {
            "rubrik": f"Omhändertagande av föremål – {elev['klass'] or 'grundskola'}",
            "text": "Under rasten i korridoren använde eleven en e-cigarett (vape) i strid med skolans ordningsregler. Föremålet omhändertogs och förvaras låst på expeditionen.",
            "grund": "STORANDE",
            "aterlamnande": "VARDNADSHAVARE",
            "kommentar": "Renskriven.",
        }

    monkeypatch.setattr("diarium.formulera._llm", falsk_llm)
    idag = date.today()
    dag4 = (idag + timedelta(days=4)).isoformat()

    r1 = client.post("/lamna-in/foremal", data={
        "person_id": str(elev["id"]),
        "foremal": "Vape",
        "beskrivning": "tog en vape i korridoren på rasten, lade in i låst skåp",
        "grund": "STORANDE",
        "aterlamnande": "VARDNADSHAVARE",
    })
    assert r1.status_code == 200, r1.text[:400]
    s1 = BeautifulSoup(r1.text, "html.parser")
    nr1 = s1.select_one("#foremal-nr").get_text(strip=True)
    assert nr1 and dag4 in s1.get_text() and "Ola Idrott" in s1.get_text()

    c = _db(db)
    a1 = c.execute("SELECT id, typ, rubrik, tilldelad_id, tidsmal_at FROM arende WHERE arende_nr = ?", (nr1,)).fetchone()
    assert a1["typ"] == "OMHANDERTAGANDE"
    # Ändrat medvetet (PU2, beslut av användaren 2026-12-07, docs/plan/2026-12-07_personal_uppgifter_och_foremal.md):
    # VARDNADSHAVARE utan kryssrutan lamna_till_rektor stannar hos den rapporterande läraren (tilldelad_id NULL,
    # uppgifterna på lärarens e-post med automatisk eskalering till rektor dag 3–4); POLIS går alltid direkt till rektor.
    assert a1["tilldelad_id"] is None, "Standard VARDNADSHAVARE ska stanna hos rapporterande läraren"
    assert elev["namn"].split()[0] not in a1["rubrik"] and "Ola" not in a1["rubrik"]

    # Eleven och rapporterande läraren kopplade som deltagare.
    deltagare = c.execute("SELECT person_id, roll FROM arende_deltagare WHERE arende_id = ?", (a1["id"],)).fetchall()
    assert any(d["person_id"] == elev["id"] and d["roll"] == "ELEV" for d in deltagare)
    assert any(d["roll"] == "PERSONAL" for d in deltagare)

    # Ändrat medvetet (K5, beslut av användaren 2026-12-06, docs/plan/2026-12-06_komplett_ihp_klassa.md):
    # Alla ogranskade handlingar ska klassas av bakgrunds-AI:n: process_kod lämnas NULL så handlingen hamnar i inkorg_lista()
    # (med OSL 23:2 st.2 som skyddsgolv och neutral rubrik bevarad).
    from diarium.service import inkorg_lista
    h1 = c.execute(
        "SELECT id, allman_status, process_kod, handlingstyp, bevaras_till, riktning, kanal, avsandare, upprattad_av, "
        "beskrivning, sekretess_lagrum, granskad_av FROM handling WHERE arende_id = ?",
        (a1["id"],),
    ).fetchone()
    assert h1["allman_status"] == "ALLMAN" and h1["process_kod"] is None
    assert h1["id"] in {r["id"] for r in inkorg_lista(c)}
    assert h1["riktning"] == "UPPRATTAD" and h1["kanal"] == "PERSONALPORTAL"
    assert h1["avsandare"] is None and "Ola Idrott" in (h1["upprattad_av"] or "")
    assert h1["granskad_av"] is None
    assert json.loads(h1["sekretess_lagrum"]) == ["OSL 23:2 st.2"]
    assert elev["namn"].split()[0] not in h1["beskrivning"]

    pdf1 = c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (h1["id"],)).fetchone()["extraherad_text"]
    assert elev["namn"] in pdf1 and "Ola Idrott" in pdf1 and "5 kap." in pdf1 and dag4 in pdf1
    assert "e-cigarett (vape)" in pdf1 and "tog en vape i korridoren" in pdf1

    # Läraren har uppgifter för vårdnadshavarkontakt + återlämnande senast dag 4.
    uppg1 = c.execute("SELECT text, tidsmal_at, mall, ansvarig, ansvarig_epost FROM arende_uppgift WHERE arende_id = ? ORDER BY id", (a1["id"],)).fetchall()
    mallar1 = {u["mall"]: u["tidsmal_at"] for u in uppg1}
    assert "FOREMAL_VH" in mallar1 and mallar1.get("FOREMAL_ATERLAMNA") == dag4
    assert all(u["ansvarig"] is None and u["ansvarig_epost"] == ANMALAN["epost"].lower() for u in uppg1)

    # 2) POLIS-fallet med bilaga -> direkt till rektor + skyndsam polisuppgift + foremal_polis-notis + bilaga i ärendet.
    r2 = client.post(
        "/lamna-in/foremal",
        data={
            "person_id": str(elev["id"]),
            "foremal": "Vape",
            "beskrivning": "Omhändertog en vape på elevtoaletten som misstänks innehålla narkotikaklassat innehåll (THC).",
            "grund": "FARA",
            "aterlamnande": "POLIS",
            "vh_informerad": "1",
        },
        files=[("filer", ("foto.txt", b"Bilaga omhandertagande", "text/plain"))],
    )
    assert r2.status_code == 200, r2.text[:400]
    nr2 = BeautifulSoup(r2.text, "html.parser").select_one("#foremal-nr").get_text(strip=True)
    a2 = c.execute("SELECT id, tilldelad_id FROM arende WHERE arende_nr = ?", (nr2,)).fetchone()
    assert a2["tilldelad_id"] is not None, "POLIS ska alltid tilldelas rektor direkt"
    h2_rader = c.execute("SELECT beskrivning FROM handling WHERE arende_id = ? ORDER BY id", (a2["id"],)).fetchall()
    assert len(h2_rader) == 2 and h2_rader[1]["beskrivning"] == "Fil bifogad till omhändertagande av föremål"
    uppg2 = {u["mall"]: u["tidsmal_at"] for u in c.execute("SELECT mall, tidsmal_at FROM arende_uppgift WHERE arende_id = ?", (a2["id"],)).fetchall()}
    assert uppg2.get("FOREMAL_POLIS") == idag.isoformat()
    assert "FOREMAL_VH" not in uppg2, "Vårdnadshavare redan informerad"
    assert c.execute("SELECT 1 FROM notis WHERE skal = 'foremal_polis' AND lank = ?", (f"/arenden/{a2['id']}",)).fetchone()

    # Noll PII i audit_logg.
    for rad in c.execute("SELECT fore, efter, orsak FROM audit_logg WHERE tabell = 'foremal_personal'").fetchall():
        allt = " ".join(str(x or "") for x in (rad["fore"], rad["efter"], rad["orsak"]))
        assert elev["namn"].split()[0] not in allt and "Ola" not in allt and "vape" not in allt.lower()
    c.close()

    # Kvitto-mejl skickades.
    assert any(m[0] == ANMALAN["epost"] and nr1 in m[2] for m in mejl)

    # T3: offentligt /oppet visar aldrig elevens namn.
    oppet = client.get("/oppet").text
    assert elev["namn"] not in oppet


def test_of6_personalingang_ai_ser_aktuell_sida_och_lagwikin_skollagen_5(env, mejl, monkeypatch):
    """OF6 (beslut av användaren 2026-12-06), G54: 1) Publika lagwikin har /wiki/skollagen-5 (5 kap. 22–24 §§,
    6 a kap. 5–10 §§, kroppsvisitation/fickor, vapes). 2) Personalingångens AI (/lamna-in/chat) vet vilken väg
    personen är på och får relevanta utdrag ur den publika lagwikin — utan att någonsin se enskilda ärenden, filer
    eller elevnamn (T3)."""
    client, db = env

    # 1. Publika lagwikin /wiki/skollagen-5 finns utan inloggning.
    r_wiki = client.get("/wiki/skollagen-5")
    assert r_wiki.status_code == 200
    wtxt = r_wiki.text.lower()
    assert "5 kap. 22" in wtxt and "5 kap. 23" in wtxt and "5 kap. 24" in wtxt
    assert "kroppsvisitation" in wtxt and "fick" in wtxt
    assert "vape" in wtxt or "e-cigarett" in wtxt

    # 2. Personalingångens AI får sidkontext + lagwikiutdrag, men aldrig elevnamn eller ärendedata.
    from diarium import chatt
    porten(client, ANMALAN["epost"])
    sedda = []

    async def falsk_llm(messages, tools):
        sedda.append((messages[-1]["content"], messages[0]["content"]))
        return {"content": "Enligt 5 kap. 22–23 §§ skollagen och lagwikin (/wiki/skollagen-5) får personal inte "
                           "kroppsvisitera fickor.", "tool_calls": None}

    monkeypatch.setattr(chatt, "anropa_llm", falsk_llm)
    c = _db(db)
    elev = c.execute("SELECT namn FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND namn LIKE '% %' LIMIT 1").fetchone()
    c.close()

    r = client.post(
        "/lamna-in/chat",
        data={"fraga": f"Kan jag kräva att {elev['namn']} tömmer fickan på en olaglig vape med för mycket nikotin?",
              "sida": "https://exempel.se/lamna-in?val=foremal"},
    )
    assert r.status_code == 200 and sedda
    prompt, system = sedda[-1]
    assert "Omhändertaget föremål" in system and "/lamna-in?val=foremal" in system
    assert "/wiki/skollagen-5" in system and "kroppsvisitation" in system.lower()
    assert elev["namn"] not in prompt and elev["namn"] not in system and elev["namn"] not in r.text
    assert "/wiki/skollagen-5" in r.text


def test_of6b_personalingang_ai_har_sidguide_personalfloden_hjalp_och_lagwiki(env, mejl, monkeypatch):
    """OF6b (beslut av användaren 2026-12-06), G54: Personalingångens AI får även detaljerad sidguide för den
    aktuella vägen, utdrag ur personalhandboken och relevanta hjälpsidor — men aldrig ärenden, filer,
    formulärinnehåll eller elevnamn (T3), och aldrig råa {{...}}-platshållare."""
    client, db = env
    from diarium import chatt
    porten(client, ANMALAN["epost"])
    sedda = []

    async def falsk_llm(messages, tools):
        sedda.append((messages[-1]["content"], messages[0]["content"]))
        return {"content": "Se personalhandboken (/hjalp/handbok/anstallda) och lagwikin (/wiki/skollagen-5).",
                "tool_calls": None}

    monkeypatch.setattr(chatt, "anropa_llm", falsk_llm)

    # 1. På /lamna-in?val=foremal ser AI:n fält/knappar på sidan, personalhandboken och lagwikin.
    r1 = client.post(
        "/lamna-in/chat",
        data={"fraga": "Hur fyller jag i sidan för omhändertaget föremål och hur fungerar tjänstebegäran i 7 dagar?",
              "sida": "https://exempel.se/lamna-in?val=foremal"},
    )
    assert r1.status_code == 200 and sedda
    _, sys1 = sedda[-1]
    # Ändrat medvetet (T2, beslut av användaren 2026-12-07): AI-knappen på Omhändertaget föremål heter nu
    # 'Kontrollera och föreslå formulering (AI)' precis som på övriga formulär i Personalingången.
    assert "Kontrollera och föreslå formulering (AI)" in sys1
    assert "Handbok för alla anställda" in sys1
    assert "/hjalp/handbok/anstallda" not in sys1  # kräver inloggning i diariet — länka inte dit från Personalingången
    assert "7 dagar" in sys1
    assert "/wiki/skollagen-5" in sys1
    assert "{{" not in sys1

    # 2. På /lamna-in?val=klagomal ser AI:n sidguiden för klagomål och klagomålshjälpen.
    r2 = client.post(
        "/lamna-in/chat",
        data={"fraga": "Hur handläggs ett klagomål mot utbildningen och vart vänder man sig om man fortfarande är missnöjd?",
              "sida": "https://exempel.se/lamna-in?val=klagomal"},
    )
    assert r2.status_code == 200
    _, sys2 = sedda[-1]
    assert "/lamna-in?val=klagomal" in sys2
    assert "/hjalp/externa/klagomal_och_synpunkter" in sys2
    assert "Skolinspektionen" in sys2
    assert "{{" not in sys2
    # Personalhandboken nämner även de nya personalflödena (för inloggade som läser handboken).
    logga_in(client, "ADMIN")
    r_hb = client.get("/hjalp/handbok/anstallda")
    assert r_hb.status_code == 200 and "Omhändertaget föremål" in r_hb.text and "Klagomål" in r_hb.text


def test_of7_personalingang_chatt_ar_diariets_chatt(env, mejl):
    """OF7, G54 (beslut av användaren 2026-12-06): Personalingångens chatt är samma fönster och samma skript som
    diariets, med samma Aurora-indikator (.chatt-tanker) medan AI:n tänker. Den gamla htmx-vägen finns inte kvar."""
    client, _ = env
    porten(client, ANMALAN["epost"])
    s = BeautifulSoup(client.get("/lamna-in?val=foremal").text, "html.parser")
    chatt = s.select_one("details#chatt")
    assert chatt["data-porten"]
    assert chatt.select_one("#chatt-logg") and chatt.select_one("#li-fraga-exempel")
    assert chatt.select_one('form#chatt-form[action="/lamna-in/chat"]')
    assert not chatt.select_one("form[hx-post]"), "ingen egen htmx-väg längre"
    info = chatt.select_one("#li-fraga-hjalp").get_text(" ", strip=True).lower()
    assert "lagwiki" in info and ("hjälp" in info or "handbok" in info)

    rot = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static")
    js = open(os.path.join(rot, "app.js"), encoding="utf-8").read()
    # Samma skript: frågan går till formulärets action, och tänker-indikatorn finns i samma chatt.
    k = js.index("const chattEl = document.getElementById('chatt')")
    slut = js.index("document.getElementById('chatt-rensa')", k)
    block = js[k:slut]
    assert "byggAuroraVisir" in block and "chatt-tanker" in block and "Tänker" in block
    assert "form.getAttribute('action') || '/api/chat'" in js
    assert "const STEG_URL = chattEl.dataset.steg || '/api/chat/steg';" in js


def test_of8_foremal_och_anmal_ai_knappar_anmaler_status_till_chatten():
    """OF8 (buggrapport 2026-12-06): När man klickar AI-knappen på Omhändertaget föremål (#btn-foremal-ai)
    eller Kränkning/Oro/Olycksfall (#btn-anmal-granska) ska window.diariumAiChatt.starta/klar/fel anropas så att
    Fråga AI öppnas (G51) och visar att AI:n arbetar med texten."""
    js = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"), encoding="utf-8").read()

    # 1. Omhändertaget föremål (#btn-foremal-ai)
    f_start = js.index("const form = document.getElementById('foremal-form');")
    f_slut = js.index("// Bekräftelseruta", f_start)
    f_block = js[f_start:f_slut]
    assert "window.diariumAiChatt" in f_block
    assert ".starta(" in f_block and ".klar(" in f_block and ".fel(" in f_block

    # 2. Kränkning/Oro/Olycksfall (#btn-anmal-granska)
    a_start = js.index("const knapp = document.getElementById('btn-anmal-granska');")
    a_slut = js.index("// Omhändertagande av föremål", a_start)
    a_block = js[a_start:a_slut]
    assert "window.diariumAiChatt" in a_block
    assert ".starta(" in a_block and ".klar(" in a_block and ".fel(" in a_block


def test_of9_foremal_och_anmal_langre_kovanta_och_forsok_igen_knapp(env, mejl, monkeypatch):
    """OF9 (beslut av användaren 2026-12-06): Längre köväntan (75 s) på interaktiva AI-knappar i Personalingången
    och tydlig 'Försök igen'-knapp i både Fråga AI och under fältet när AI:n stod i kö eller inte svarade."""
    import asyncio
    import inspect
    from diarium import formulera

    assert inspect.signature(formulera.foremal_utkast).parameters["vanta"].default >= 60

    sedda_vanta = []

    async def timeout_llm(prompt, system, schema, vanta=formulera.VANTA):
        sedda_vanta.append(vanta)
        raise asyncio.TimeoutError()

    monkeypatch.setattr(formulera, "_llm", timeout_llm)
    client, _ = env
    porten(client, ANMALAN["epost"])

    r = client.post(
        "/lamna-in/foremal/forslag",
        data={"beskrivning": "Efter lunch använde eleven en engångsvape i korridoren och den låstes in på expeditionen."},
    )
    assert r.status_code == 200
    d = r.json()
    assert d["ai_svarade"] is False
    assert d.get("ai_fel") == "timeout"
    assert "kö" in d["kommentar"].lower() or "prova igen" in d["kommentar"].lower()
    assert sedda_vanta and sedda_vanta[-1] >= 60

    # Även anmalan_granska ska ha >= 60 s köväntan och returnera ai_fel='timeout'.
    ut = asyncio.run(formulera.anmalan_granska("I tisdags efter lunch i korridoren knuffade en elev en annan elev hårt."))
    assert ut["ai_svarade"] is False and ut.get("ai_fel") == "timeout"
    assert sedda_vanta[-1] >= 60

    js = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    assert "forsokIgen" in js and "Försök igen" in js
    f_start = js.index("const form = document.getElementById('foremal-form');")
    f_slut = js.index("// Bekräftelseruta", f_start)
    assert "forsokIgen" in js[f_start:f_slut] and "Försök igen" in js[f_start:f_slut]
    a_start = js.index("const knapp = document.getElementById('btn-anmal-granska');")
    a_slut = js.index("// Omhändertagande av föremål", a_start)
    assert "forsokIgen" in js[a_start:a_slut] and "Försök igen" in js[a_start:a_slut]




