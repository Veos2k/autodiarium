"""Tjänsteanteckning i Personalingången och AI-styrt tvåstegsformulär (TA1–TA7, beslut av användaren 2026-12-07).
Allt går via HTTP (AGENTS.md T1, T3, T4)."""
import asyncio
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
from test_elevarende_p0 import cid, env, logga_in  # noqa: E402,F401
from test_en_sida import _utan_ai  # noqa: E402


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


@pytest.fixture
def mejl(monkeypatch):
    return falsk_post(monkeypatch)


def _mock_utkast(svar):
    async def fake_llm(prompt, system, schema, vanta=45):
        fake_llm.prompt = prompt
        fake_llm.schema = schema
        return dict(svar)
    return fake_llm


def test_ta3_anteckning_utkast_komplett_ofullstandig_och_fallback(monkeypatch):
    """TA3: anteckning_utkast fyller i fält som framgår, markerar saknade obligatoriska fält och skyddar rubriken."""
    from diarium import formulera as fm

    idag = date(2026, 12, 7)
    igar = (idag - timedelta(days=1)).isoformat()

    # 1. Komplett anteckning med relativt datum ("igår"), klockslag, deltagare, nästa steg och hälsoinnehåll -> inga saknade.
    monkeypatch.setattr(fm, "_llm", _mock_utkast({
        "typ": "TELEFON",
        "rubrik": "Telefonsamtal med vårdnadshavare om allergi – 4B.",
        "datum": igar,
        "klockslag": "14.15",
        "med_vem": "Karin Lind (vårdnadshavare till elev i 4B)",
        "nasta_steg": "Köket får uppdaterad allergilista inför utflykten på fredag.",
        "process_kod": "3.3",
        "text": "Karin Lind, vårdnadshavare till elev i 4B, ringde kl. 14:15 om nötallergi inför utflykten.",
        "kommentar": "Alla obligatoriska fält kunde fyllas i utifrån anteckningen.",
    }))
    r1 = asyncio.run(fm.anteckning_utkast(
        "Igår kl 14.15 ringde Karin Lind, vårdnadshavare till elev i 4B, om nötallergi inför utflykten. Vi kom överens om att köket får en ny lista.",
        idag=idag.isoformat(),
        processer=[("3.1", "Utbildning"), ("3.3", "Elevhälsa")],
        personalingang=True,
    ))
    assert r1["ai_svarade"] is True
    assert r1["typ"] == "TELEFON"
    assert r1["datum"] == igar
    assert r1["klockslag"] == "14:15"
    assert r1["rubrik"] == "Telefonsamtal med vårdnadshavare om allergi – 4B"
    assert "Karin Lind" in r1["med_vem"]
    assert "allergilista" in r1["nasta_steg"]
    assert r1["process_kod"] == "3.3"
    assert r1["saknade"] == []
    assert "nötallergi" in r1["text"]
    assert any("hälso" in w.lower() or "skolskötersk" in w.lower() for w in r1["varningar"])

    # 2. Ofullständig anteckning utan typ, datum, klockslag, deltagare eller nästa steg -> alla saknade listas (TA10).
    monkeypatch.setattr(fm, "_llm", _mock_utkast({
        "typ": "",
        "rubrik": "Kontakt om extra anpassningar",
        "datum": "",
        "klockslag": "",
        "med_vem": "",
        "nasta_steg": "",
        "process_kod": "",
        "text": "Samtal om extra anpassningar i matematik under våren.",
        "kommentar": "Komplettera saknade basuppgifter innan du sparar.",
    }))
    r2 = asyncio.run(fm.anteckning_utkast(
        "Pratade om extra anpassningar i matte under våren.",
        idag=idag.isoformat(),
    ))
    assert r2["typ"] == ""
    assert r2["datum"] == ""
    assert r2["klockslag"] == ""
    assert r2["med_vem"] == ""
    assert r2["nasta_steg"] == ""
    assert r2["rubrik"] == "Kontakt om extra anpassningar"
    assert r2["saknade"] == ["typ", "datum", "klockslag", "med_vem", "nasta_steg"]

    # 3. Ogiltig rubrik (personnummer) + framtidsdatum + ogiltigt klockslag -> avvisas och hamnar i saknade.
    monkeypatch.setattr(fm, "_llm", _mock_utkast({
        "typ": "MOTE",
        "rubrik": "Möte om elev 20150101-1234",
        "datum": "2099-01-01",
        "klockslag": "25:99",
        "med_vem": "Mentor och rektor",
        "nasta_steg": "Uppföljning nästa vecka.",
        "process_kod": "99.9",
        "text": "Möte med mentor.",
        "kommentar": "",
    }))
    r3 = asyncio.run(fm.anteckning_utkast(
        "Hade ett möte med mentor om schemat.",
        idag=idag.isoformat(),
        processer=[("3.1", "Utbildning")],
    ))
    assert r3["typ"] == "MOTE"
    assert r3["rubrik"] == ""
    assert r3["datum"] == ""
    assert r3["klockslag"] == ""
    assert r3["process_kod"] == ""
    assert set(r3["saknade"]) == {"rubrik", "datum", "klockslag"}

    # 4. AI offline: deterministisk fallback fyller typ, datum och klockslag om de står i texten och markerar resten.
    async def offline(*a, **k):
        raise OSError("ingen lokal modell")
    monkeypatch.setattr(fm, "_llm", offline)
    r4 = asyncio.run(fm.anteckning_utkast(
        "Telefonsamtal 2026-12-03 kl. 09:30 med vårdnadshavare om ledighet.",
        idag=idag.isoformat(),
    ))
    assert r4["ai_svarade"] is False
    assert r4["typ"] == "TELEFON"
    assert r4["datum"] == "2026-12-03"
    assert r4["klockslag"] == "09:30"
    assert r4["rubrik"] == ""
    assert set(r4["saknade"]) == {"rubrik", "med_vem", "nasta_steg"}


def test_ta2_tva_steg_i_alla_fyra_formular(env, mejl):
    """TA2 + T4: Från start syns bara Anteckning i alla fyra tjänsteanteckningsformulär; övriga fält ligger dolda i steg 2."""
    client, db = env

    # 1. /skapa (ADMIN)
    logga_in(client, "ADMIN")
    s_skapa = BeautifulSoup(client.get("/skapa?vad=anteckning").text, "html.parser")
    f_skapa = s_skapa.select_one('form[hx-post="/api/skapa/anteckning"][data-ant-stegvis]')
    assert f_skapa is not None
    assert f_skapa.select_one("#ant-text") is not None
    assert f_skapa.select_one("#ant-text").find_parent(attrs={"data-ant-steg2": True}) is None
    assert f_skapa.select_one("[data-ant-steg1-knapp]") is not None
    steg2 = f_skapa.select_one("[data-ant-steg2]")
    assert steg2 is not None and steg2.has_attr("hidden")
    for sel in ("#ant-typ", "#ant-rubrik", "#ant-datum", "#ant-klockslag", "#ant-med", "#ant-nasta-steg", "#ant-process", 'button[type="submit"]'):
        assert steg2.select_one(sel) is not None, sel

    # 2. /arenden/{id} (ADMIN)
    aid = _db(db).execute("SELECT MIN(id) FROM arende WHERE status = 'OPPEN'").fetchone()[0]
    s_ar = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    f_ar = s_ar.select_one('form[hx-post="/api/skapa/anteckning"][data-ant-stegvis]')
    assert f_ar is not None
    assert f_ar.select_one("[data-ant-steg2]").has_attr("hidden")
    assert f_ar.select_one("#ant-text").find_parent(attrs={"data-ant-steg2": True}) is None

    # 3. /eht/arenden/{id} (EHT — skapa öppet elevärende via HTTP, T1)
    logga_in(client, "EHT")
    r_ny = client.post("/api/arenden", data={"rubrik": "Kränkande behandling – 4B", "typ": "KRANKNING"}, headers=cid(client))
    assert r_ny.status_code in (200, 201), r_ny.text
    eht_aid = r_ny.json()["id"]
    s_eht = BeautifulSoup(client.get(f"/eht/arenden/{eht_aid}").text, "html.parser")
    f_eht = s_eht.select_one(f'form[hx-post="/api/eht/arenden/{eht_aid}/anteckning"][data-ant-stegvis]')
    assert f_eht is not None
    assert f_eht.select_one("[data-ant-steg2]").has_attr("hidden")
    assert f_eht.select_one("#ant-process") is None

    # 4. /lamna-in?val=anteckning (bakom Porten)
    client.cookies.clear()
    porten(client, ANMALAN["epost"])
    s_val = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    kort = s_val.select_one('#li-lamna a#li-val-anteckning[href="/lamna-in?val=anteckning"]')
    assert kort is not None and "Tjänsteanteckning" in kort.get_text()
    assert _utan_ai(s_val)

    s_pa = BeautifulSoup(client.get("/lamna-in?val=anteckning").text, "html.parser")
    f_pa = s_pa.select_one('form#anteckning-form[action="/lamna-in/anteckning"][data-ant-stegvis]')
    assert f_pa is not None
    assert f_pa.select_one("#ant-text").find_parent(attrs={"data-ant-steg2": True}) is None
    assert f_pa.select_one("[data-ant-steg2]").has_attr("hidden")
    assert f_pa.select_one("[data-anmal-granska-del] [data-ant-steg1-knapp]") is not None
    assert _utan_ai(s_pa)


def test_ta5_api_forslag_roller_och_validering(env, monkeypatch):
    """TA5 + T3: /api/skapa/anteckning/forslag tillåts för ADMIN, BESLUTSFATTARE, EHT och stoppas (403) för REVISOR/HUVUDMAN/SYSADMIN."""
    from diarium import formulera as fm

    client, _ = env
    monkeypatch.setattr(fm, "_llm", _mock_utkast({
        "typ": "TELEFON",
        "rubrik": "Samtal med vårdnadshavare om skolskjuts",
        "datum": "2026-12-03",
        "klockslag": "10:15",
        "med_vem": "Vårdnadshavare",
        "nasta_steg": "Skolan kontaktar trafikbolaget.",
        "process_kod": "3.1",
        "text": "Vårdnadshavare ringde om försenad skolbuss den 3 december.",
        "kommentar": "Kontrollera och spara.",
    }))

    # Oinloggad -> 401
    assert client.post("/api/skapa/anteckning/forslag", data={"text": "Ringde vårdnadshavare om bussen."}).status_code == 401

    for roll in ("ADMIN", "BESLUTSFATTARE", "EHT", "SYSADMIN"):
        logga_in(client, roll)
        r_kort = client.post("/api/skapa/anteckning/forslag", data={"text": "hej"}, headers=cid(client))
        assert r_kort.status_code == 400 and r_kort.headers.get("X-Fel-Falt") == "text"
        r = client.post(
            "/api/skapa/anteckning/forslag",
            data={"text": "Ringde vårdnadshavare den 3 dec om bussen.", "med_process": "1" if roll != "EHT" else "0"},
            headers=cid(client),
        )
        assert r.status_code == 200, (roll, r.text)
        data = r.json()
        assert data["typ"] == "TELEFON"
        assert data["rubrik"] == "Samtal med vårdnadshavare om skolskjuts"
        assert data["saknade"] == []
        if roll == "EHT":
            assert data["process_kod"] == ""

    for roll in ("REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        r = client.post(
            "/api/skapa/anteckning/forslag",
            data={"text": "Ringde vårdnadshavare om bussen."},
            headers=cid(client),
        )
        assert r.status_code == 403, (roll, r.status_code)


def test_ta1_ta4_ta6_personalingang_hela_flodet_via_http(env, mejl, monkeypatch):
    """TA1 + TA4 + TA6 + T1 + T3 + T4: Porten, AI-förslag, steg 1 utan JS med saknade fält, sparande, notis, audit och koppling."""
    from diarium import formulera as fm

    client, db = env
    monkeypatch.setattr(fm, "_llm", _mock_utkast({
        "typ": "",
        "rubrik": "Kontakt med vårdnadshavare om anpassning",
        "datum": "",
        "klockslag": "",
        "med_vem": "Vårdnadshavare i 4B",
        "nasta_steg": "",
        "process_kod": "",
        "text": "Vårdnadshavare till elev i 4B kontaktade skolan angående anpassningar vid prov.",
        "kommentar": "Typ, datum, klockslag och nästa steg saknas i anteckningen.",
    }))

    # Utan Porten: GET visar Porten med val=anteckning; POST ger 403.
    r_utan = client.get("/lamna-in?val=anteckning")
    assert r_utan.status_code == 200
    assert BeautifulSoup(r_utan.text, "html.parser").select_one("form#porten input[name=val][value=anteckning]")
    assert client.post("/lamna-in/anteckning/forslag", data={"text": "Kort testanteckning här."}).status_code == 403
    assert client.post("/lamna-in/anteckning", data={"text": "Kort testanteckning här."}).status_code == 403

    # Gå genom Porten med val=anteckning -> hamnar på /lamna-in?val=anteckning.
    assert client.post("/lamna-in/porten", data={"epost": ANMALAN["epost"], "val": "anteckning"}).status_code == 200
    lank = re.search(r"/lamna-in/oppna/[\w-]+", mejl[-1][2]).group(0)
    r_oppna = client.post(lank, follow_redirects=False)
    assert r_oppna.status_code == 303 and r_oppna.headers["location"] == "/lamna-in?val=anteckning"

    # JSON-anrop /lamna-in/anteckning/forslag returnerar AI-förslag + saknade fält.
    r_ai = client.post(
        "/lamna-in/anteckning/forslag",
        data={"text": "Pratade med vårdnadshavare i 4B om anpassningar på provet."},
    )
    assert r_ai.status_code == 200, r_ai.text
    ai_data = r_ai.json()
    assert ai_data["rubrik"] == "Kontakt med vårdnadshavare om anpassning"
    assert ai_data["saknade"] == ["typ", "datum", "klockslag", "nasta_steg"]
    assert "anpassningar vid prov" in ai_data["text"]

    # Steg 1 utan JS (POST /lamna-in/anteckning med steg=1) -> visar steg 2, förslag och tydlig notis om saknade obligatoriska fält.
    r_s1 = client.post(
        "/lamna-in/anteckning",
        data={"steg": "1", "text": "Pratade med vårdnadshavare i 4B om anpassningar på provet."},
    )
    assert r_s1.status_code == 200
    s2 = BeautifulSoup(r_s1.text, "html.parser")
    steg2 = s2.select_one("[data-ant-steg2]")
    assert steg2 is not None and not steg2.has_attr("hidden")
    assert s2.select_one("#ant-rubrik")["value"] == "Kontakt med vårdnadshavare om anpassning"
    assert s2.select_one("[data-ant-saknade-notis]") is not None
    assert "saknas" in s2.select_one("[data-ant-saknade-notis]").get_text().lower()
    assert s2.select_one("#ant-typ").get("aria-invalid") == "true"
    assert s2.select_one("#ant-datum").get("aria-invalid") == "true"
    assert s2.select_one("#ant-klockslag").get("aria-invalid") == "true"
    assert s2.select_one("#ant-nasta-steg").get("aria-invalid") == "true"
    assert "anpassningar vid prov" in s2.select_one("[data-ant-ai-ruta]").get_text()
    assert "Ifyllt av AI" not in s2.get_text(), "Inga små 'Ifyllt av AI — kontrollera.'-notiser under fälten"

    # Steg 2 med saknad typ/klockslag/deltagare/nästa steg -> 400 + X-Fel-Falt (TA10).
    r_fel = client.post("/lamna-in/anteckning", data={
        "steg": "2", "text": "Vårdnadshavare ringde om anpassningar vid prov.",
        "rubrik": "Samtal med vårdnadshavare om anpassning", "typ": "", "datum": "2026-12-07",
        "klockslag": "13:30", "med_vem": "Vårdnadshavare i 4B", "nasta_steg": "Extra tid ordnas.",
    })
    assert r_fel.status_code == 400 and r_fel.headers.get("X-Fel-Falt") == "typ"

    r_fel_kl = client.post("/lamna-in/anteckning", data={
        "steg": "2", "text": "Vårdnadshavare ringde om anpassningar vid prov.",
        "rubrik": "Samtal med vårdnadshavare om anpassning", "typ": "TELEFON", "datum": "2026-12-07",
        "klockslag": "25:99", "med_vem": "Vårdnadshavare i 4B", "nasta_steg": "Extra tid ordnas.",
    })
    assert r_fel_kl.status_code == 400 and r_fel_kl.headers.get("X-Fel-Falt") == "klockslag"

    r_fel_med = client.post("/lamna-in/anteckning", data={
        "steg": "2", "text": "Vårdnadshavare ringde om anpassningar vid prov.",
        "rubrik": "Samtal med vårdnadshavare om anpassning", "typ": "TELEFON", "datum": "2026-12-07",
        "klockslag": "13:30", "med_vem": "", "nasta_steg": "Extra tid ordnas.",
    })
    assert r_fel_med.status_code == 400 and r_fel_med.headers.get("X-Fel-Falt") == "med_vem"

    r_fel_ns = client.post("/lamna-in/anteckning", data={
        "steg": "2", "text": "Vårdnadshavare ringde om anpassningar vid prov.",
        "rubrik": "Samtal med vårdnadshavare om anpassning", "typ": "TELEFON", "datum": "2026-12-07",
        "klockslag": "13:30", "med_vem": "Vårdnadshavare i 4B", "nasta_steg": "",
    })
    assert r_fel_ns.status_code == 400 and r_fel_ns.headers.get("X-Fel-Falt") == "nasta_steg"

    # Försök koppla till annans öppna ärende -> 400 (ingen obehörig koppling!).
    annat_aid = _db(db).execute("SELECT MIN(id) FROM arende WHERE status = 'OPPEN'").fetchone()[0]
    r_obeh = client.post("/lamna-in/anteckning", data={
        "steg": "2", "text": "Vårdnadshavare ringde om anpassningar vid prov.",
        "rubrik": "Samtal med vårdnadshavare om anpassning", "typ": "TELEFON",
        "datum": "2026-12-07", "klockslag": "13:30", "med_vem": "Vårdnadshavare i 4B",
        "nasta_steg": "Extra tid ges på provet.", "arende_id": str(annat_aid),
    })
    assert r_obeh.status_code == 400 and r_obeh.headers.get("X-Fel-Falt") == "arende_id"

    # Steg 2 korrekt -> sparar UPPRATTAD/PERSONALPORTAL PDF med alla 6 basuppgifter, process_kod=NULL, ADMIN-notis, audit utan namn, kvittomejl.
    mejl_fore = len(mejl)
    r_ok = client.post("/lamna-in/anteckning", data={
        "steg": "2",
        "text": "Vårdnadshavare till elev i 4B ringde om anpassningar vid prov.",
        "rubrik": "Telefonsamtal med vårdnadshavare om anpassning",
        "typ": "TELEFON",
        "datum": "2026-12-07",
        "klockslag": "13:45",
        "med_vem": "Vårdnadshavare i 4B, Ola Idrott",
        "nasta_steg": "Eleven får 30 minuter extra tid på provet på fredag.",
    })
    assert r_ok.status_code == 200, r_ok.text
    s_klar = BeautifulSoup(r_ok.text, "html.parser")
    klar_ruta = s_klar.select_one("#anteckning-klar.notis.klar")
    assert klar_ruta is not None and "13:45" in klar_ruta.get_text()
    lopnr = s_klar.select_one("#anteckning-nr").get_text(strip=True)
    assert lopnr

    c = _db(db)
    h = c.execute(
        "SELECT id, riktning, kanal, upprattad_av, avsandare, beskrivning, process_kod, granskad_av, ai_vantar, allman_status "
        "FROM handling WHERE lopnr = ?", (lopnr,),
    ).fetchone()
    assert h is not None
    assert (h["riktning"], h["kanal"], h["avsandare"], h["allman_status"]) == ("UPPRATTAD", "PERSONALPORTAL", None, "ALLMAN")
    assert ANMALAN["epost"] in h["upprattad_av"]
    assert h["beskrivning"] == "Telefonsamtal med vårdnadshavare om anpassning"
    assert h["process_kod"] is None and h["granskad_av"] is None and h["ai_vantar"] == 1
    pdf_txt = " ".join(c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ?", (h["id"],)).fetchone()[0].split())
    assert "2026-12-07" in pdf_txt and "13:45" in pdf_txt
    assert "Antecknad av" in pdf_txt and "Deltagare" in pdf_txt and "Vårdnadshavare i 4B" in pdf_txt
    assert "Överenskommelse" in pdf_txt and "30 minuter extra tid" in pdf_txt

    # ADMIN får notis, audit_logg saknar personnamn/e-post, kvittomejl skickat, syns inte i /oppet.
    assert c.execute(
        "SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND skal = 'anteckning_personal' AND lank = ?",
        (f"/handlingar/{h['id']}",),
    ).fetchone()[0] >= 1
    logg_rader = c.execute(
        "SELECT efter, orsak FROM audit_logg WHERE tabell IN ('handling', 'anteckning_personal') AND rad_id = ?",
        (h["id"],),
    ).fetchall()
    assert logg_rader
    for lr in logg_rader:
        blob = f"{lr['efter'] or ''} {lr['orsak'] or ''}".lower()
        assert "ola" not in blob and ANMALAN["epost"].lower() not in blob
    assert len(mejl) == mejl_fore + 1 and lopnr in mejl[-1][2]
    assert lopnr not in client.get("/oppet").text
    c.close()


def test_ta6_personalingang_koppla_till_eget_oppet_arende_och_las_pa_mina(env, mejl, monkeypatch):
    """TA6 + T1 + PU10: Personal med ett eget öppet ärende kan koppla sin tjänsteanteckning dit och läsa den via /lamna-in/mina."""
    from diarium import formulera as fm

    client, db = env
    monkeypatch.setattr(fm, "_llm", _mock_utkast({
        "rubrik": "Omhändertagande av föremål – 4B",
        "text": "Mobiltelefon omhändertogs under lektion.",
        "grund": "STORANDE",
        "aterlamnande": "SKOLDAGENS_SLUT",
        "kommentar": "OK",
    }))
    porten(client, ANMALAN["epost"])

    # Skapa ett eget öppet ärende via HTTP (/lamna-in/foremal, T1).
    r_f = client.post("/lamna-in/foremal", data={
        "elev_namn": "Test Elev 4B",
        "beskrivning": "Eleven använde mobiltelefon störande under lektionen och den förvaras inlåst.",
        "grund": "STORANDE",
        "aterlamnande": "SKOLDAGENS_SLUT",
        "datum": "2026-12-07",
    })
    assert r_f.status_code == 200
    arende_nr = BeautifulSoup(r_f.text, "html.parser").select_one("#foremal-nr").get_text(strip=True)
    aid = _db(db).execute("SELECT id FROM arende WHERE arende_nr = ?", (arende_nr,)).fetchone()[0]

    # /lamna-in?val=anteckning erbjuder nu det egna öppna ärendet med både ärendenummer och rubrik.
    s = BeautifulSoup(client.get("/lamna-in?val=anteckning").text, "html.parser")
    opt = s.select_one(f'select#ant-arende option[value="{aid}"]')
    assert opt is not None
    opt_text = opt.get_text(" ", strip=True)
    assert arende_nr in opt_text and "Omhändertagande av föremål" in opt_text, opt_text

    # Spara tjänsteanteckning kopplad till det egna ärendet.
    r_ok = client.post("/lamna-in/anteckning", data={
        "steg": "2",
        "text": "Ringde vårdnadshavare efter lektionen och informerade om mobiltelefonen.",
        "rubrik": "Telefonsamtal med vårdnadshavare om omhändertagande",
        "typ": "TELEFON",
        "datum": "2026-12-07",
        "klockslag": "14:20",
        "med_vem": "Vårdnadshavare, Ola Idrott",
        "nasta_steg": "Föremålet återlämnas vid skoldagens slut.",
        "arende_id": str(aid),
    })
    assert r_ok.status_code == 200, r_ok.text
    lopnr = BeautifulSoup(r_ok.text, "html.parser").select_one("#anteckning-nr").get_text(strip=True)
    hid = _db(db).execute("SELECT id FROM handling WHERE lopnr = ? AND arende_id = ?", (lopnr, aid)).fetchone()[0]

    # Syns på Min sida som egen öppen handling och går att öppna (PU10).
    s_mina = BeautifulSoup(client.get("/lamna-in/mina").text, "html.parser")
    assert s_mina.select_one(f'a[href="/lamna-in/mina/handling/{hid}"]') is not None
    assert client.get(f"/lamna-in/mina/handling/{hid}").status_code == 200


def test_ta8_elevsok_pa_steg1_och_skyddade_doljs(env, mejl):
    """TA8 (beslut av användaren 2026-12-07): Sök och bläddra fram elevens namn och klass direkt på steg 1,
    både i Personalingång och på /skapa, utan att avslöja skyddade elever eller tillåta obehöriga roller."""
    client, db = env
    c = _db(db)
    # Hämta en riktig icke-skyddad elev och en skyddad elev (skapa om saknas i seed-DB).
    elev = c.execute("SELECT id, namn, klass FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND COALESCE(skydd, 0) = 0 AND COALESCE(klass, '') != '' LIMIT 1").fetchone()
    if not elev:
        c.execute("INSERT INTO person (typ, kalla, namn, klass, aktiv, skydd) VALUES ('ELEV', 'TEST', 'Maja Testelev', '4B', 1, 0)")
        c.commit()
        elev = c.execute("SELECT id, namn, klass FROM person WHERE namn = 'Maja Testelev'").fetchone()
    skydd_namn = "Klara Skyddad Elev"
    c.execute("INSERT INTO person (typ, kalla, namn, klass, aktiv, skydd) VALUES ('ELEV', 'TEST', ?, ?, 1, 1)", (skydd_namn, elev["klass"]))
    c.commit()
    c.close()

    # 1. Personalingång steg 1 har elevsök & klassknappar (utanför steg 2) och skyddade döljs.
    porten(client, ANMALAN["epost"])
    s_pa = BeautifulSoup(client.get("/lamna-in?val=anteckning").text, "html.parser")
    ruta_pa = s_pa.select_one("details#ant-person-ruta [data-elevval]")
    assert ruta_pa is not None
    assert ruta_pa.find_parent(attrs={"data-ant-steg2": True}) is None, "elevsök ska synas på steg 1"
    assert ruta_pa.get("data-elevval-mal") == "#ant-text"
    assert ruta_pa.select_one('input#ant-person-q[hx-get="/lamna-in/anmal/personer"]') is not None
    assert any(elev["klass"] in b.get_text() for b in ruta_pa.select("button.klassknapp"))
    assert _utan_ai(s_pa)

    # 2. /skapa (ADMIN) har elevsök på steg 1 mot /api/skapa/anteckning/elever.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    s_sk = BeautifulSoup(client.get("/skapa?vad=anteckning").text, "html.parser")
    ruta_sk = s_sk.select_one("#anteckning details#ant-person-ruta [data-elevval]")
    assert ruta_sk is not None and ruta_sk.find_parent(attrs={"data-ant-steg2": True}) is None
    assert ruta_sk.select_one('input#ant-person-q[hx-get="/api/skapa/anteckning/elever"]') is not None

    # Sökning på klass och namn visar vanlig elev men ALDRIG skyddad elev.
    r_klass = client.get("/api/skapa/anteckning/elever", params={"klass": elev["klass"]})
    assert r_klass.status_code == 200
    assert elev["namn"] in r_klass.text and skydd_namn not in r_klass.text
    r_sok = client.get("/api/skapa/anteckning/elever", params={"q": "Skyddad"})
    assert r_sok.status_code == 200 and skydd_namn not in r_sok.text

    # BESLUTSFATTARE får söka via /api/skapa/anteckning/elever; EHT använder sin egen /eht/personer/val?ny=1; REVISOR/HUVUDMAN får 403 (T3).
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/api/skapa/anteckning/elever", params={"klass": elev["klass"]}).status_code == 200
    logga_in(client, "EHT")
    assert client.get("/api/skapa/anteckning/elever", params={"klass": elev["klass"]}).status_code == 403
    assert client.get("/eht/personer/val", params={"ny": "1", "klass": elev["klass"]}).status_code == 200
    for roll in ("REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.get("/api/skapa/anteckning/elever", params={"klass": elev["klass"]}).status_code == 403, roll


def test_ta9_bevara_personnamn_och_vav_in_markerad_elev(env, mejl, monkeypatch):
    """TA9 (beslut av användaren 2026-12-07): AI får aldrig ta bort personnamn ur anteckningens text eller med_vem;
    enbart rubriken ska vara namnfri. Markerade elever skickas med till AI och skrivs in i PDF-handlingen."""
    from diarium import formulera as fm

    client, db = env
    c = _db(db)
    elev = c.execute(
        "SELECT id, namn, klass FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND COALESCE(skydd, 0) = 0 AND COALESCE(klass, '') != '' LIMIT 1"
    ).fetchone()
    if not elev:
        c.execute("INSERT INTO person (typ, kalla, namn, klass, aktiv, skydd) VALUES ('ELEV', 'TEST', 'Alma Asp', '4B', 1, 0)")
        c.commit()
        elev = c.execute("SELECT id, namn, klass FROM person WHERE namn = 'Alma Asp'").fetchone()
    c.close()

    # 1. Deterministisk spärr: om LLM råkar tvätta bort personnamn ur text avvisas omskrivningen (text == ""),
    #    och om LLM råkar läcka elevens namn i rubrik avvisas rubriken (rubrik == "" och hamnar i saknade).
    monkeypatch.setattr(fm, "_llm", _mock_utkast({
        "typ": "TELEFON",
        "rubrik": f"Samtal med vårdnadshavare till {elev['namn']}",
        "datum": "2026-12-07",
        "med_vem": "Vårdnadshavare",
        "process_kod": "",
        "text": "Vårdnadshavare ringde om elevens nötallergi inför utflykten.",
        "kommentar": "OK",
    }))
    r_strip = asyncio.run(fm.anteckning_utkast(
        f"Ringde Karin Lind, vårdnadshavare till {elev['namn']}, om nötallergi inför utflykten.",
        idag="2026-12-07",
        valda_elever=[f"{elev['namn']} ({elev['klass']})"],
    ))
    assert r_strip["text"] == "", "LLM-förslag som tappade 'Karin Lind' / elevnamnet måste avvisas"
    assert r_strip["rubrik"] == "", "Rubrik som innehåller elevens namn måste avvisas"
    assert "rubrik" in r_strip["saknade"]

    # 2. Korrekt AI-svar med bevarade namn + invävd markerad elev går igenom, och prompten får markerade elever.
    monkeypatch.setattr(fm, "_llm", _mock_utkast({
        "typ": "TELEFON",
        "rubrik": f"Telefonsamtal med vårdnadshavare om utflykt – {elev['klass']}",
        "datum": "2026-12-07",
        "med_vem": f"Karin Lind, vårdnadshavare till {elev['namn']}",
        "process_kod": "",
        "text": f"Telefonsamtal med Karin Lind, vårdnadshavare till {elev['namn']} ({elev['klass']}), angående allergi inför utflykten.",
        "kommentar": "OK",
    }))
    r_ok = asyncio.run(fm.anteckning_utkast(
        "Ringde Karin Lind idag om allergi inför utflykten.",
        idag="2026-12-07",
        valda_elever=[f"{elev['namn']} ({elev['klass']})"],
    ))
    assert elev["namn"] in fm._llm.prompt and elev["klass"] in fm._llm.prompt
    assert "Karin Lind" in r_ok["text"] and elev["namn"] in r_ok["text"]
    assert "Karin Lind" in r_ok["med_vem"]
    assert elev["namn"] not in r_ok["rubrik"] and "Karin" not in r_ok["rubrik"]

    # 3. HTTP-flöde Personalingång: person_id skickas med till /lamna-in/anteckning/forslag och hamnar i sparad PDF.
    porten(client, ANMALAN["epost"])
    r_ai = client.post("/lamna-in/anteckning/forslag", data={
        "text": "Ringde Karin Lind idag om allergi inför utflykten.",
        "person_id": str(elev["id"]),
    })
    assert r_ai.status_code == 200
    assert elev["namn"] in fm._llm.prompt

    r_spara = client.post("/lamna-in/anteckning", data={
        "steg": "2",
        "text": "Ringde Karin Lind om allergi inför utflykten.",
        "rubrik": f"Telefonsamtal med vårdnadshavare – {elev['klass']}",
        "typ": "TELEFON",
        "datum": "2026-12-07",
        "klockslag": "11:05",
        "med_vem": "Karin Lind",
        "nasta_steg": "Uppdaterad allergilista lämnas till köket.",
        "person_id": str(elev["id"]),
    })
    assert r_spara.status_code == 200, r_spara.text
    lopnr = BeautifulSoup(r_spara.text, "html.parser").select_one("#anteckning-nr").get_text(strip=True)
    c = _db(db)
    hid = c.execute("SELECT id FROM handling WHERE lopnr = ?", (lopnr,)).fetchone()["id"]
    pdf_txt = " ".join(c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ?", (hid,)).fetchone()[0].split())
    assert elev["namn"] in pdf_txt and elev["klass"] in pdf_txt and "Berörd elev" in pdf_txt
    assert "Karin Lind" in pdf_txt and "11:05" in pdf_txt and "allergilista" in pdf_txt
    c.close()

    # 4. HTTP-flöde /api/skapa/anteckning (ADMIN): person_id, klockslag och nasta_steg hamnar i PDF-handlingen även där.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r_sk = client.post("/api/skapa/anteckning", data={
        "typ": "TELEFON",
        "rubrik": f"Telefonsamtal om utflykt – {elev['klass']}",
        "datum": "2026-12-07",
        "klockslag": "09.45",
        "med_vem": "Karin Lind",
        "nasta_steg": "Mentor informerar köket senast torsdag.",
        "text": "Samtal om utflykt.",
        "person_id": str(elev["id"]),
    }, headers=cid(client), follow_redirects=False)
    assert r_sk.status_code == 200, r_sk.text
    hid2 = r_sk.json()["handling_id"]
    c = _db(db)
    pdf_txt2 = " ".join(c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ?", (hid2,)).fetchone()[0].split())
    assert elev["namn"] in pdf_txt2 and "Berörd elev" in pdf_txt2 and "09:45" in pdf_txt2 and "senast torsdag" in pdf_txt2
    c.close()


