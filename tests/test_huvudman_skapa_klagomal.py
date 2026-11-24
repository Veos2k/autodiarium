"""Huvudman registrerar nytt klagomål till huvudman via Skapa (beslut av användaren 2026-11-22).

Huvudmannen får ett avgränsat /skapa (bara Nytt klagomål till huvudman) och POST /api/klagomal.
Isolering (T3): huvudmannen kommer fortfarande inte åt diariets övriga Skapa-vägar, handlingar eller ärendesidor;
EHT och REVISOR är utestängda från /skapa och POST /api/klagomal.
"""
import os
import sqlite3
import sys
from datetime import date, timedelta

import pymupdf as fitz
import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("klagomal_ai")


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def _pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def _eml(amne, text, datum="Wed, 18 Nov 2026 09:15:00 +0100", msg_id="<klagomal-huvudman-1@example.org>"):
    return (
        f"From: klagande@example.org\r\n"
        f"To: styrelsen@example.org\r\n"
        f"Subject: {amne}\r\n"
        f"Date: {datum}\r\n"
        f"Message-ID: {msg_id}\r\n"
        f"Content-Type: text/plain; charset=utf-8\r\n"
        f"\r\n"
        f"{text}\r\n"
    ).encode("utf-8")


def test_huvudman_ser_skapa_i_menyn_och_pa_klagomalssidorna(env):
    client, db = env
    logga_in(client, "HUVUDMAN")

    # Meny och snabblänkar på Idag (/huvudman) och /klagomal
    for vag in ("/huvudman", "/klagomal"):
        s = BeautifulSoup(client.get(vag, follow_redirects=False).text, "html.parser")
        assert s.select_one('nav[aria-label="Huvudmeny"] a[href="/skapa"]'), vag
        assert s.select_one('main a[href="/skapa"]'), f"Registrera klagomål saknas på {vag}"

    # /skapa visar BARA klagomålsformuläret för HUVUDMAN
    r = client.get("/skapa", follow_redirects=False)
    assert r.status_code == 200, r.text
    s = BeautifulSoup(r.text, "html.parser")
    assert s.select_one('nav[aria-label="Huvudmeny"] a[href="/skapa"][aria-current="page"]')
    form = s.select_one('form[hx-post="/api/klagomal"]')
    assert form is not None
    assert form.get("hx-encoding") == "multipart/form-data"
    assert form.get("hx-disabled-elt")
    assert form.get("data-klagomal-ai") == "/api/klagomal/analysera"
    # Filsläpp som på övriga sidor (#slapp, #skapa-filer, #skapa-fillista) + AI-statusruta
    slapp = form.select_one('label.slapp#slapp[for="skapa-filer"]')
    assert slapp is not None
    fil_inp = form.select_one('input#skapa-filer[type="file"][name="filer"][multiple]')
    assert fil_inp is not None and not fil_inp.has_attr("required")
    assert form.select_one('ul#skapa-fillista.fillista') is not None
    assert form.select_one('#klagomal-ai-status') is not None
    # Inga allmänna Skapa-delar för huvudman
    for stangd in ("/api/skapa/filer", "/api/skapa/anteckning", "/api/arenden", "/api/begaran"):
        assert not s.find(attrs={"hx-post": stangd}), stangd
    assert not s.select_one("#nya-handlingar")
    # Varje synligt fält har en label
    for f in form.select("input, select, textarea"):
        if f.get("type") == "hidden":
            continue
        assert f.get("id") and form.find("label", attrs={"for": f["id"]}), f"Saknar label: {f}"

    # ?nya=1 och ?fanns=1 får aldrig läcka handlingar ur diariet till HUVUDMAN
    c = _db(db)
    hid = c.execute("SELECT id, beskrivning FROM handling WHERE beskrivning IS NOT NULL LIMIT 1").fetchone()
    c.close()
    assert hid is not None
    r_nya = client.get(f"/skapa?nya={hid['id']}&fanns={hid['id']}", follow_redirects=False)
    assert r_nya.status_code == 200
    assert f"/handlingar/{hid['id']}" not in r_nya.text
    assert hid["beskrivning"] not in r_nya.text


def test_huvudman_skapar_klagomal_med_bilagor_hela_flodet(env):
    """T1 + T4: hela flödet via HTTP från /skapa -> POST /api/klagomal -> /klagomal/{id}, med bilagor och notis."""
    client, db = env
    logga_in(client, "HUVUDMAN")
    igar = (date.today() - timedelta(days=1)).isoformat()

    r = client.post(
        "/api/klagomal",
        data={
            "rubrik": "Klagomål på särskilt stöd i årskurs 6",
            "omrade": "STOD",
            "kanal": "E-post",
            "inkom_at": igar,
            "vad": "Vårdnadshavare skriver till ordföranden om bristande stödinsatser för Anna Lind.",
            "kontakt": "anna.lind.vh@example.org",
        },
        files=[
            ("filer", ("klagomal_mejl.eml", _eml("Klagomål stöd", "Hej styrelsen, jag klagar på stödet."), "message/rfc822")),
            ("filer", ("bilaga.pdf", _pdf("Underlag från vårdnadshavare"), "application/pdf")),
        ],
        headers=_h(client),
        follow_redirects=False,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    aid = body["id"]
    nr = body["arende_nr"]
    hids = body["handling_ids"]
    assert len(hids) == 2
    assert r.headers.get("HX-Redirect") == f"/klagomal/{aid}"
    assert r.headers.get("X-Klart")

    c = _db(db)
    try:
        a = c.execute("SELECT typ, omrade, status, rubrik FROM arende WHERE id = ?", (aid,)).fetchone()
        assert (a["typ"], a["omrade"], a["status"]) == ("KLAGOMAL", "STOD", "OPPEN")

        k = c.execute("SELECT vad, kanal, kontakt, inkom_at, inkom_satt_av FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()
        assert k["kanal"] == "E-post"
        assert k["inkom_at"].startswith(igar)
        assert k["inkom_satt_av"] is not None
        assert "bristande stödinsatser" in k["vad"]
        assert k["kontakt"] == "anna.lind.vh@example.org"

        # Handlingarna ligger i ärendet som inkomna handlingar (klagomål har inte elevärendens automatiska
        # sekretessgolv: sekretess prövas vid granskning, och huvudmannen får ändå 404 på råfilerna nedan).
        for hid in hids:
            h = c.execute("SELECT arende_id, riktning, kanal FROM handling WHERE id = ?", (hid,)).fetchone()
            assert h["arende_id"] == aid
            assert h["riktning"] == "INKOMMEN"
            assert h["kanal"] == "MEJL"

        # Inga personnamn eller fritext/kontakt i audit_logg
        loggr = c.execute("SELECT fore, efter, orsak FROM audit_logg WHERE rad_id = ? AND tabell IN ('klagomal', 'arende')",
                          (str(aid),)).fetchall()
        assert loggr
        allt_logg = " ".join(f"{x['fore'] or ''} {x['efter'] or ''} {x['orsak'] or ''}" for x in loggr)
        assert "Anna Lind" not in allt_logg
        assert "anna.lind.vh@example.org" not in allt_logg
        assert "bristande stödinsatser" not in allt_logg

        # Registratorn (ADMIN) får en notis med länk till ärendet
        notiser = c.execute(
            "SELECT roll, skal, lank FROM notis WHERE skal = 'klagomal_fran_huvudman' AND lank = ?",
            (f"/arenden/{aid}",),
        ).fetchall()
        assert notiser and all(n["roll"] == "ADMIN" for n in notiser)

        # H6: råfilen i klagomålet får INTE öppnas direkt av HUVUDMAN via /klagomal/{aid}/fil/{fid}
        fid = c.execute("SELECT id FROM fil WHERE handling_id = ? LIMIT 1", (hids[0],)).fetchone()["id"]
    finally:
        c.close()

    # Huvudman landar på /klagomal/{aid}, ser ärendenumret men aldrig kontaktuppgiften eller råfilen
    sida = client.get(f"/klagomal/{aid}", follow_redirects=False)
    assert sida.status_code == 200
    assert nr in sida.text
    assert "anna.lind.vh@example.org" not in sida.text
    assert client.get(f"/klagomal/{aid}/fil/{fid}", follow_redirects=False).status_code == 404

    # Ärendet syns på huvudmannens Idag (/huvudman)
    idag = BeautifulSoup(client.get("/huvudman").text, "html.parser")
    assert idag.select_one(f'#klagomal-idag a[href="/klagomal/{aid}"]')


def test_huvudman_skapar_klagomal_utan_bilagor_och_med_eml_datum(env):
    """Utan datum tar klagomålet mejlets datum (D3); helt utan bilagor går också bra."""
    client, db = env
    logga_in(client, "HUVUDMAN")

    # 1. Utan filer
    r1 = client.post(
        "/api/klagomal",
        data={"rubrik": "Klagomål via telefon till ordföranden", "kanal": "Telefon"},
        headers=_h(client),
        follow_redirects=False,
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["handling_ids"] == []
    assert r1.headers.get("HX-Redirect") == f"/klagomal/{r1.json()['id']}"

    # 2. Utan inkom_at men med .eml från 2026-11-18 -> inkom_at hämtas från mejlet
    r2 = client.post(
        "/api/klagomal",
        data={"rubrik": "Klagomål som kom med mejl tidigare", "kanal": "E-post"},
        files=[("filer", ("mejl.eml", _eml("Klagomål", "Text i mejlet",
                                           datum="Wed, 18 Nov 2026 08:30:00 +0100",
                                           msg_id="<tidigt-mejl-42@example.org>"), "message/rfc822"))],
        headers=_h(client),
        follow_redirects=False,
    )
    assert r2.status_code == 200, r2.text
    c = _db(db)
    k = c.execute("SELECT inkom_at, inkom_satt_av FROM klagomal WHERE arende_id = ?", (r2.json()["id"],)).fetchone()
    c.close()
    assert k["inkom_at"].startswith("2026-11-18"), k["inkom_at"]
    assert k["inkom_satt_av"] is None


def test_validering_och_inga_halvskapade_arenden(env, monkeypatch):
    import diarium.api as api_mod
    client, db = env
    logga_in(client, "HUVUDMAN")

    c = _db(db)
    fore = c.execute("SELECT COUNT(*) FROM arende").fetchone()[0]
    c.close()

    # Saknad rubrik -> 400 + X-Fel-Falt
    r = client.post("/api/klagomal", data={"rubrik": "   "}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "rubrik"

    # För lång rubrik
    r = client.post("/api/klagomal", data={"rubrik": "a" * 81}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "rubrik"

    # Ogiltigt område
    r = client.post("/api/klagomal", data={"rubrik": "Giltig rubrik", "omrade": "OGILTIGT"}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "omrade"

    # Ogiltig kanal
    r = client.post("/api/klagomal", data={"rubrik": "Giltig rubrik", "kanal": "Brevduva"}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "kanal"

    # Framtida datum
    imorgon = (date.today() + timedelta(days=1)).isoformat()
    r = client.post("/api/klagomal", data={"rubrik": "Giltig rubrik", "inkom_at": imorgon}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "inkom_at"

    # Tom fil -> 400
    r = client.post("/api/klagomal", data={"rubrik": "Giltig rubrik"},
                    files=[("filer", ("tom.txt", b"", "text/plain"))], headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "filer"

    # För stor fil -> 413
    monkeypatch.setattr(api_mod, "MAX_FIL", 32)
    r = client.post("/api/klagomal", data={"rubrik": "Giltig rubrik"},
                    files=[("filer", ("stor.txt", b"x" * 64, "text/plain"))], headers=_h(client))
    assert r.status_code == 413 and r.headers.get("X-Fel-Falt") == "filer"

    # Inget av felen får ha skapat ett tomt ärende
    c = _db(db)
    efter = c.execute("SELECT COUNT(*) FROM arende").fetchone()[0]
    c.close()
    assert efter == fore


def test_isolering_roller_och_ingen_stold_av_diariehandling(env):
    """T3: HUVUDMAN är fortsatt instängd; EHT och REVISOR är utestängda; dubblett-Message-ID flyttar inte en annan handling."""
    client, db = env

    # Förbered en befintlig handling i ett annat ärende med känt Message-ID
    logga_in(client, "ADMIN")
    r_a = client.post("/api/arenden", data={"rubrik": "Annat ärende i diariet"}, headers=_h(client))
    assert r_a.status_code == 200
    annat_aid = r_a.json()["id"]
    dup_eml = _eml("Befintligt mejl", "Hemligt innehåll i annat ärende", msg_id="<redan-i-diariet-99@example.org>")
    r_f = client.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "MEJL", "arende_id": str(annat_aid)},
                      files=[("filer", ("befintligt.eml", dup_eml, "message/rfc822"))], headers=_h(client))
    assert r_f.status_code == 200
    befintlig_hid = r_f.json()["nya"][0]

    # HUVUDMAN får INTE använda diariets övriga Skapa-vägar eller öppna ärende-/handlingssidor
    _byt(client, "HUVUDMAN")
    assert client.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "BREV"},
                       files=[("filer", ("a.txt", b"hej", "text/plain"))], headers=_h(client)).status_code == 403
    assert client.post("/api/skapa/anteckning", data={"typ": "SAMTAL", "rubrik": "x", "text": "y"},
                       headers=_h(client)).status_code == 403
    assert client.post("/api/arenden", data={"rubrik": "x", "typ": "ARENDE"}, headers=_h(client)).status_code == 403
    assert client.post("/api/begaran", data={"text": "x", "kanal": "TELEFON", "typ": "TF"},
                       headers=_h(client)).status_code == 403
    assert client.get(f"/arenden/{annat_aid}", follow_redirects=False).status_code in (303, 403)
    assert client.get(f"/handlingar/{befintlig_hid}", follow_redirects=False).status_code in (303, 403)

    # Ändrat medvetet (2026-11-24, T2, P3-IMP-04): om HUVUDMAN enbart skickar en dubblett-.eml vägras det med 409 så
    # att inget tomt klagomål skapas och den befintliga handlingen får INTE flyttas.
    antal_fore = _db(db).execute("SELECT COUNT(*) FROM arende WHERE typ = 'KLAGOMAL'").fetchone()[0]
    r_dup = client.post(
        "/api/klagomal",
        data={"rubrik": "Klagomål med dubblettmejl", "kanal": "E-post"},
        files=[("filer", ("kopia.eml", dup_eml, "message/rfc822"))],
        headers=_h(client),
    )
    assert r_dup.status_code == 409 and r_dup.headers.get("X-Fel-Falt") == "filer", r_dup.text
    c = _db(db)
    antal_efter = c.execute("SELECT COUNT(*) FROM arende WHERE typ = 'KLAGOMAL'").fetchone()[0]
    kvar = c.execute("SELECT arende_id FROM handling WHERE id = ?", (befintlig_hid,)).fetchone()["arende_id"]
    c.close()
    assert antal_efter == antal_fore, "dubblett ska inte skapa något tomt klagomålsärende"
    assert kvar == annat_aid, "HUVUDMAN får aldrig flytta en handling ur ett annat ärende i diariet"

    # EHT kommer inte åt /skapa eller POST /api/klagomal
    _byt(client, "EHT")
    assert client.get("/skapa", follow_redirects=False).status_code in (303, 403)
    assert client.post("/api/klagomal", data={"rubrik": "Test"}, headers=_h(client)).status_code == 403
    assert not BeautifulSoup(client.get("/eht").text, "html.parser").select_one('nav a[href="/skapa"]')

    # REVISOR kommer inte åt /skapa eller POST /api/klagomal
    _byt(client, "REVISOR")
    assert client.get("/skapa", follow_redirects=False).status_code == 403
    assert client.post("/api/klagomal", data={"rubrik": "Test"}, headers=_h(client)).status_code == 403
    assert not BeautifulSoup(client.get("/").text, "html.parser").select_one('nav a[href="/skapa"]')

    # Oinloggad nekas
    client.cookies.clear()
    assert client.get("/skapa", follow_redirects=False).status_code == 303
    assert client.post("/api/klagomal", data={"rubrik": "Test"}).status_code in (401, 403)

    # ADMIN ser fortfarande hela /skapa och om ADMIN anropar POST /api/klagomal leder det till /arenden/{id}
    _byt(client, "ADMIN")
    s_adm = BeautifulSoup(client.get("/skapa").text, "html.parser")
    assert s_adm.find(attrs={"hx-post": "/api/skapa/filer"})
    r_adm = client.post("/api/klagomal", data={"rubrik": "Klagomål via registratorn"}, headers=_h(client))
    assert r_adm.status_code == 200, r_adm.text
    assert r_adm.headers.get("HX-Redirect") == f"/arenden/{r_adm.json()['id']}"


def test_analysera_filer_fyller_i_forslag_utan_att_spara(env, monkeypatch):
    """POST /api/klagomal/analysera läser insläppta filer med AI och ger förslag utan att skapa ärende eller handling."""
    import diarium.agent as agent_mod
    client, db = env
    logga_in(client, "HUVUDMAN")

    anrop = []

    async def falsk_llm(prompt, system_prompt=None, schema=None, tank=None):
        anrop.append({"prompt": prompt, "tank": tank, "schema": schema})
        return {
            "rubrik": "Klagomål på särskilt stöd i årskurs 6",
            "omrade": "STOD",
            "kanal": "E-post",
            "inkom_at": "2099-01-01",  # ogiltigt framtida datum — mejlets datum ska vinna
            "vad": "Vårdnadshavare klagar på att anpassningar i matematik inte har följts under terminen.",
            "kontakt": "klagande@example.org",
        }

    monkeypatch.setattr(agent_mod, "ask_llm", falsk_llm)

    c = _db(db)
    fore_a = c.execute("SELECT COUNT(*) FROM arende").fetchone()[0]
    fore_h = c.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    c.close()

    r = client.post(
        "/api/klagomal/analysera",
        files=[
            ("filer", ("mejl.eml", _eml("Stöd i matte", "Hej ordföranden, stödet i åk 6 fungerar inte.",
                                        datum="Wed, 18 Nov 2026 09:15:00 +0100",
                                        msg_id="<analysera-1@example.org>"), "message/rfc822")),
            ("filer", ("bilaga.pdf", _pdf("Bilaga med utdrag ur åtgärdsprogram."), "application/pdf")),
        ],
        headers=_h(client),
        follow_redirects=False,
    )
    assert r.status_code == 200, r.text
    assert "X-Klart" not in r.headers
    d = r.json()
    assert d["ai"] is True
    assert d["meddelande"]
    f = d["forslag"]
    assert f["rubrik"] == "Klagomål på särskilt stöd i årskurs 6"
    assert f["omrade"] == "STOD"
    assert f["kanal"] == "E-post"
    # Deterministiskt datum ur .eml vinner över ogiltigt framtida datum från AI
    assert f["inkom_at"] == "2026-11-18"
    assert "anpassningar i matematik" in f["vad"]
    assert f["kontakt"] == "klagande@example.org"
    # Interaktiv analys kör utan lång tanketid och får text från båda filerna
    assert len(anrop) == 1 and anrop[0]["tank"] is False
    assert "stödet i åk 6" in anrop[0]["prompt"] and "åtgärdsprogram" in anrop[0]["prompt"]

    # Inget sparat i databasen än
    c = _db(db)
    assert c.execute("SELECT COUNT(*) FROM arende").fetchone()[0] == fore_a
    assert c.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == fore_h
    c.close()


def test_analysera_filer_faller_tillbaka_nar_ai_inte_svarar_och_kontrollerar_roller(env, monkeypatch):
    """T3 + felhantering: AI-avbrott ger ändå mejlmetadata; ogiltiga filer och otillåtna roller nekas."""
    import diarium.agent as agent_mod
    import diarium.api as api_mod
    client, _ = env
    logga_in(client, "HUVUDMAN")

    async def krasch_llm(*a, **k):
        raise RuntimeError("Strata offline")

    monkeypatch.setattr(agent_mod, "ask_llm", krasch_llm)

    # AI nere, men .eml har kanal, datum och kontakt som hämtas deterministiskt
    r = client.post(
        "/api/klagomal/analysera",
        files=[("filer", ("brev.eml", _eml("Klagomål", "Text om brister",
                                           datum="Tue, 17 Nov 2026 14:00:00 +0100",
                                           msg_id="<offline-1@example.org>"), "message/rfc822"))],
        headers=_h(client),
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ai"] is False
    assert d["forslag"]["kanal"] == "E-post"
    assert d["forslag"]["inkom_at"] == "2026-11-17"
    assert "klagande@example.org" in d["forslag"]["kontakt"]

    # Binärfil utan läsbar text
    r_bin = client.post(
        "/api/klagomal/analysera",
        files=[("filer", ("okand.bin", b"\x00\x01\x02\xff\xfe", "application/octet-stream"))],
        headers=_h(client),
    )
    assert r_bin.status_code == 200 and r_bin.json()["ai"] is False

    # Validering: inga filer -> 400, tom fil -> 400, för stor fil -> 413
    assert client.post("/api/klagomal/analysera", data={}, headers=_h(client)).status_code == 400
    r_tom = client.post("/api/klagomal/analysera", files=[("filer", ("tom.txt", b"", "text/plain"))], headers=_h(client))
    assert r_tom.status_code == 400 and r_tom.headers.get("X-Fel-Falt") == "filer"
    monkeypatch.setattr(api_mod, "MAX_FIL", 32)
    r_stor = client.post("/api/klagomal/analysera", files=[("filer", ("stor.txt", b"x" * 64, "text/plain"))], headers=_h(client))
    assert r_stor.status_code == 413 and r_stor.headers.get("X-Fel-Falt") == "filer"

    # Roller (T3): EHT och REVISOR nekas (403); oinloggad nekas
    for roll in ("EHT", "REVISOR"):
        _byt(client, roll)
        assert client.post("/api/klagomal/analysera",
                           files=[("filer", ("a.txt", b"hej", "text/plain"))], headers=_h(client)).status_code == 403
    client.cookies.clear()
    assert client.post("/api/klagomal/analysera",
                       files=[("filer", ("a.txt", b"hej", "text/plain"))]).status_code in (401, 403)

