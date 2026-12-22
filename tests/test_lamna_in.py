"""Lämna in en handling (/lamna-in), docs/plan/2026-11-19_lamna_in.md (L1–L11). Hela vägen genom sidorna (T1),
och de roller som inte får se inlämningarna (T3)."""
import asyncio
import re
import sqlite3

import pytest
from bs4 import BeautifulSoup

from anmal_hjalp import porten
from test_ui_flows import env, logga_in  # noqa: F401

TEXT = b"Hej! Jag vill klaga formellt pa hur betygen i svenska har satts i klass 9B. Med vanlig halsning, en vardnadshavare."


@pytest.fixture(autouse=True)
def _ny_dator():
    from diarium import inlamning_rutter
    inlamning_rutter._SENASTE.clear()


@pytest.fixture(autouse=True)
def _genom_porten(request):
    if "env" in request.fixturenames:
        porten(request.getfixturevalue("env")[0], "a.b@skolan.se")


@pytest.fixture
def mejl(monkeypatch):
    from diarium import epost
    skickat = []
    monkeypatch.setattr(epost, "installd", lambda: True)
    monkeypatch.setattr(epost, "skicka", lambda till, amne, text, **k: skickat.append((till, amne, text)))
    return skickat


def ai(monkeypatch, forslag, skal="Skälet."):
    from diarium import agent
    fragor = []

    async def ask_llm(prompt, system, schema, tank=False):
        if "forslag" in (schema or {}).get("properties", {}):
            fragor.append(prompt)
            return {"forslag": forslag, "skal": skal}
        return {}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    return fragor


def lamna_in(client, mejl, data=TEXT, namn="klagomal.txt", epost="lisa.larare@skolan.se", vad="Ett klagomål från en förälder",
             riktning="INKOMMEN", filer=None, **falt):
    porten(client, epost)
    antal = len(mejl)
    r = client.post("/lamna-in", data={"epost": epost, "vad": vad, "riktning": riktning, "kanal": "MEJL", **falt},
                    files=filer or [("filer", (namn, data, "text/plain"))], follow_redirects=False)
    assert r.status_code == 303, r.text[:500]
    lank = r.headers["location"]
    assert re.fullmatch(r"/lamna-in/bekrafta/[\w%-]+", lank) and len(mejl) == antal
    s = BeautifulSoup(client.get(lank).text, "html.parser")
    assert (filer or [(0, (namn,))])[0][1][0] in s.select_one("#li-filer").get_text()
    assert epost in s.select_one("#li-verifierad").get_text()
    return client.post(lank)


def rader(db, sql, args=()):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(sql, args)]
    finally:
        c.close()


def test_ai_stodet_far_lathunden():
    from diarium import inlamning
    t = inlamning.system_text()
    assert inlamning.lathund_md().strip() in t and "SPARA_INTE" in t


def test_sidan_validering_installningar_beskrivning_och_doman(env, mejl):
    """Öppen sida & lathund, validering/för många filer, beskrivning_16e, stäng/öppna i Inställningar, och skolans domän."""
    from diarium import inlamning, styrdokument
    from diarium.db import connect
    client, db = env

    # 1. Beskrivning 16e har beståndstabell och länk till /lamna-in.
    c = connect(db)
    t16 = styrdokument.mall_text(c, "beskrivning_16e")
    c.close()
    assert "## Vilka allmänna handlingar vi har och hur de är ordnade" in t16
    assert "| Process |" in t16 and "{{handlingsbestand}}" not in t16 and "/lamna-in" in t16

    # 2. Sidan, chattens AI-markering, formulär och lathund (inkl. PDF).
    s = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    assert s.select_one('a#li-val-elev[href="/lamna-in?val=elev"]') and s.select_one('a#li-val-fil[href="/lamna-in?val=fil"]')
    assert "AI" in s.select_one("main details#chatt").extract().select_one("summary").get_text()
    assert "AI" not in s.select_one("main").get_text()
    s_fil = BeautifulSoup(client.get("/lamna-in?val=fil").text, "html.parser")
    assert "AI" not in s_fil.select_one("section.lamna-in").get_text() and s_fil.select_one('#li-anmal a[href="/lamna-in?val=elev"]')
    assert s_fil.select_one("label.slapp#slapp input#skapa-filer[type=file][name=filer][multiple]")
    assert s_fil.select_one("ul#skapa-fillista") and s_fil.select_one(".efter-filer select#skapa-kanal")
    assert not s_fil.select_one("input[name=epost]") and s_fil.select_one("input#skapa-datum[type=date]")
    assert "registratorn tar hand om dem" not in s_fil.get_text() and "AI-stödet bedömer först" not in s_fil.get_text()
    lat = s_fil.select_one("details#lathund")
    assert lat and not lat.has_attr("open")
    text_l = lat.get_text(" ")
    for ord_ in ("Grönt", "Rött", "Registratorn bedömer.", "protokoll", "avtal", "skannade", "sms"):
        assert ord_ in text_l, ord_
    assert "AI-stödet och registratorn" not in text_l and "<h2>" not in text_l and lat.select("li")
    assert [h.get_text() for h in lat.select("h2")][:3] == ["Grönt: lämna inte in", "Gult: du är osäker, lämna in", "Rött: lämna in"]
    assert lat.select_one('a[href="/lamna-in/lathund.pdf"]')
    pdf = client.get("/lamna-in/lathund.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert BeautifulSoup(client.get("/lamna-in?lathund=1").text, "html.parser").select_one("details#lathund").has_attr("open")

    # 3. Validering: saknade fält, framtida datum, saknad fil, för många filer sparar inget.
    for data, falt in (({"epost": "a.b@skolan.se", "riktning": "INKOMMEN", "kanal": "MEJL"}, "vad"),
                       ({"epost": "a.b@skolan.se", "vad": "x"}, "riktning"),
                       ({"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN"}, "kanal"),
                       ({"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN", "kanal": "MEJL", "datum": "2999-01-01"}, "datum")):
        r = client.post("/lamna-in", data=data, files=[("filer", ("a.txt", TEXT, "text/plain"))])
        s_fel = BeautifulSoup(r.text, "html.parser")
        assert r.status_code == 400 and s_fel.select_one(f"#fel-{falt}")
        assert "li-dolj" not in s_fel.select_one("form.li-form")["class"] and s_fel.select_one("#li-valj-igen")
    r_ut = client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN"})
    assert r_ut.status_code == 400 and "Välj en fil" in r_ut.text
    filer_for_manga = [("filer", (f"{i}.txt", bytes([65 + i % 20]) * 3, "text/plain")) for i in range(inlamning.MAX_FILER + 1)]
    r_fm = client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN", "kanal": "MEJL"}, files=filer_for_manga)
    assert r_fm.status_code == 400 and f"Högst {inlamning.MAX_FILER} filer" in r_fm.text
    assert rader(db, "SELECT id FROM inlamning") == [] and mejl == []

    # 4. Registratorn stänger/öppnar sidan i Inställningar; REVISOR får 403.
    logga_in(client, "ADMIN")
    assert BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("#kallor select#lamna_in")
    assert "Lämna in (personalen)" in BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("#kallor").get_text()
    h = {"X-CSRF": client.cookies.get("csrf", "")}
    assert client.post("/api/installningar/skolregister", data={"lamna_in": "kanske"}, headers=h).status_code == 400
    assert client.post("/api/installningar/skolregister", data={"lamna_in": "av"}, headers=h).status_code < 300
    assert client.get("/lamna-in?val=fil").status_code == 404 and client.get("/lamna-in/lathund.pdf").status_code == 404
    assert "Stängd" in BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("#kallor").get_text()
    assert client.post("/api/installningar/skolregister", data={"lamna_in": "pa"}, headers=h).status_code < 300
    assert client.get("/lamna-in").status_code == 200
    logga_in(client, "REVISOR")
    assert client.post("/api/installningar/skolregister", data={"lamna_in": "av"},
                       headers={"X-CSRF": client.cookies.get("csrf", "")}).status_code == 403
    assert client.get("/lamna-in").status_code == 200

    # 5. Skolans domän i porten och avstängd filväg visar anmälan direkt.
    c_sql = sqlite3.connect(db)
    c_sql.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('eht_anmal_doman', 'skolan.se')")
    c_sql.commit()
    r_dom = client.post("/lamna-in/porten", data={"epost": "a.b@gmail.com"})
    assert r_dom.status_code == 400 and "@skolan.se" in r_dom.text
    r_ok = client.post("/lamna-in", data={"epost": "a.b@gmail.com", "vad": "x", "riktning": "INKOMMEN", "kanal": "MEJL"},
                       files=[("filer", ("a.txt", TEXT, "text/plain"))], follow_redirects=False)
    assert r_ok.status_code == 303 and rader(db, "SELECT epost FROM inlamning") == [{"epost": "a.b@skolan.se"}]
    c_sql.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('lamna_in', 'av')")
    c_sql.commit(); c_sql.close()
    assert client.get("/lamna-in?val=fil").status_code == 404
    s_av = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    assert s_av.select_one('form[action="/anmal"]') and not s_av.select_one("#li-val-fil") and not s_av.select_one("#anmal-byt")
    assert client.post("/lamna-in", data={"epost": "a.b@skolan.se"}).status_code == 404


def test_ai_spara_dubblett_manga_filer_och_utkast_rensa(env, mejl, monkeypatch):
    """AI säger SPARA -> handling + kvitto + noll PII i logg, dubblett blir FANNS, 12 filer samtidigt, och engångslänk/rensa."""
    from diarium import inlamning, inlamning_rutter
    from diarium.db import connect
    client, db = env

    # 1. SPARA + dubblett.
    fragor = ai(monkeypatch, "SPARA", "Ett formellt klagomål på undervisningen ska sparas.")
    fore = rader(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"]
    r = lamna_in(client, mejl)
    s = BeautifulSoup(r.text, "html.parser")
    assert r.status_code == 200 and "Registratorn ser till" in s.select_one("#li-tack").get_text()
    assert "AI" not in s.select_one("section.lamna-in").get_text()
    till, amne, text = mejl[-1]
    assert till == "lisa.larare@skolan.se" and amne.startswith("Kvitto") and "klagomal.txt" in text and "AI" not in text
    assert "Ett kvitto är skickat" in s.select_one("#li-kvitto").get_text()
    assert "Ett klagomål från en förälder" in fragor[0] and "klaga formellt" in fragor[0]
    i0 = rader(db, "SELECT * FROM inlamning")[0]
    assert i0["status"] == "REGISTRERAD" and i0["data"] is None and i0["beslut_av"] == "AI" and i0["handling_id"]
    h0 = rader(db, "SELECT * FROM handling WHERE id = ?", (i0["handling_id"],))[0]
    assert h0["kanal"] == "MEJL" and h0["riktning"] == "INKOMMEN" and h0["granskad_av"] is None
    assert rader(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"] == fore + 1
    logga_in(client, "ADMIN")
    s_h = BeautifulSoup(client.get(f"/handlingar/{h0['id']}").text, "html.parser")
    assert "Lisa Larare" in s_h.select_one("#inlamnad").get_text() and "AI-stödet bedömde" in s_h.select_one("#inlamnad").get_text()
    for r_ in rader(db, "SELECT * FROM audit_logg WHERE tabell = 'inlamning'"):
        assert "Lisa" not in str(r_) and "lisa.larare" not in str(r_)

    lamna_in(client, mejl)
    r2 = rader(db, "SELECT status, handling_id FROM inlamning ORDER BY id")
    assert [x["status"] for x in r2] == ["REGISTRERAD", "FANNS"] and r2[0]["handling_id"] == r2[1]["handling_id"]

    # 2. Många filer (12 st) på en gång med kanal och datum.
    inlamning_rutter._SENASTE.clear()
    filer12 = [("filer", (f"brev{i}.txt", TEXT + f" nr {i}".encode(), "text/plain")) for i in range(12)]
    r12 = lamna_in(client, mejl, filer=filer12, kanal="BREV", datum="2026-11-02", vad="Brev från Skolinspektionen")
    assert r12.status_code == 200 and "Tack, filerna har kommit in" in r12.text
    rad12 = rader(db, "SELECT status, handling_id FROM inlamning ORDER BY id")[-12:]
    assert len(rad12) == 12 and {x["status"] for x in rad12} == {"REGISTRERAD"}
    h12 = rader(db, "SELECT kanal, inkom_at, inlamning FROM handling WHERE id = ?", (rad12[0]["handling_id"],))[0]
    assert h12["kanal"] == "BREV" and h12["inkom_at"].startswith("2026-11-02") and "Brev från Skolinspektionen" in h12["inlamning"]

    # 3. Länken gäller en gång och utgånget utkast tas bort av rensa().
    inlamning_rutter._SENASTE.clear()
    lank = client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN", "kanal": "MEJL"},
                       files=[("filer", ("engang.txt", b"engangstext", "text/plain"))], follow_redirects=False).headers["location"]
    assert client.post(lank).status_code == 200
    assert client.post(lank).status_code == 404 and client.get(lank).status_code == 404
    assert client.get("/lamna-in/bekrafta/fel-kod").status_code == 404
    client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN", "kanal": "MEJL"},
                files=[("filer", ("utgar.txt", b"annat", "text/plain"))])
    c = connect(db)
    try:
        c.execute("UPDATE inlamning SET giltig_till = '2020-01-01T00:00:00' WHERE status = 'UTKAST'")
        c.commit()
        assert inlamning.rensa(c) == 1
    finally:
        c.close()
    assert "utgar.txt" not in [x["filnamn"] for x in rader(db, "SELECT filnamn FROM inlamning")]
    assert "engang.txt" in [x["filnamn"] for x in rader(db, "SELECT filnamn FROM inlamning")]


def test_ai_spara_inte_osaker_roller_sandbox_och_tvatt(env, mejl, monkeypatch):
    """SPARA_INTE + rollspärr T3 + utloggad + avvisa, OSAKER + diariför, HTML/SVG-sandbox och namntvätt i audit_logg."""
    client, db = env

    # 1. SPARA_INTE -> väntar på registratorn; utloggad och andra roller (REVISOR/EHT/HUVUDMAN) nekas.
    ai(monkeypatch, "SPARA_INTE", "Det är en fråga om läxor, som är vardag och inte behöver sparas.")
    fore = rader(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"]
    lamna_in(client, mejl, data=b"Vilken laxa har vi till fredag?", namn="laxa.txt")
    iid = rader(db, "SELECT id FROM inlamning")[0]["id"]
    assert rader(db, "SELECT status FROM inlamning WHERE id = ?", (iid,))[0]["status"] == "BEDOMD"
    assert rader(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"] == fore

    client.cookies.clear()
    assert client.get("/inlamningar", follow_redirects=False).status_code in (303, 401, 403)
    assert client.get(f"/inlamningar/{iid}/fil", follow_redirects=False).status_code in (303, 401, 403)
    assert client.post(f"/api/inlamningar/{iid}/avvisa", data={"skal": "x"}).status_code in (401, 403)
    for roll in ("REVISOR", "EHT", "HUVUDMAN"):
        logga_in(client, roll)
        hr = {"X-CSRF": client.cookies.get("csrf", "")}
        assert client.get("/inlamningar").status_code == 403 and client.get(f"/inlamningar/{iid}/fil").status_code == 403
        assert client.post(f"/api/inlamningar/{iid}/diarifor", headers=hr).status_code == 403
        assert client.post(f"/api/inlamningar/{iid}/avvisa", data={"skal": "x"}, headers=hr).status_code == 403
    assert rader(db, "SELECT status FROM inlamning WHERE id = ?", (iid,))[0]["status"] == "BEDOMD"

    logga_in(client, "ADMIN")
    idag = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    assert idag.select_one('a[href="/inlamningar"]') and "1 inlämnad fil" in idag.get_text()
    rad = BeautifulSoup(client.get("/inlamningar").text, "html.parser").select_one(f"#inlamning-{iid}")
    assert "AI-stödet föreslår att filen inte sparas i diariet. Stämmer det?" in rad.get_text()
    assert "vardag och inte behöver sparas" in rad.select_one("textarea[name=skal]").get_text()
    assert client.get(f"/inlamningar/{iid}/fil").content == b"Vilken laxa har vi till fredag?"
    h = {"X-CSRF": client.cookies.get("csrf", "")}
    r_tom = client.post(f"/api/inlamningar/{iid}/avvisa", data={"skal": " "}, headers=h)
    assert r_tom.status_code == 400 and r_tom.headers["X-Fel-Falt"] == "skal"
    r_av = client.post(f"/api/inlamningar/{iid}/avvisa", data={"skal": "En fråga om läxor behöver inte sparas."}, headers=h)
    assert r_av.status_code == 200 and r_av.json()["mejlat"]
    till, amne, text = mejl[-1]
    assert till == "lisa.larare@skolan.se" and amne == "Filen sparas inte i diariet"
    assert "laxa.txt" in text and "En fråga om läxor behöver inte sparas." in text and "/lamna-in?lathund=1#lathund" in text
    assert "Vilken laxa" not in text
    i_av = rader(db, "SELECT * FROM inlamning WHERE id = ?", (iid,))[0]
    assert i_av["status"] == "AVVISAD" and i_av["data"] is None and i_av["vad"] is None
    assert rader(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"] == fore
    assert client.post(f"/api/inlamningar/{iid}/avvisa", data={"skal": "igen"}, headers=h).status_code == 409
    assert client.get(f"/inlamningar/{iid}/fil").status_code == 404
    s_in = BeautifulSoup(client.get("/inlamningar").text, "html.parser")
    assert s_in.select_one("#li-inget") and "Sparas inte" in s_in.select_one("#li-beslutade").get_text()
    assert BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora").select_one('a[href="/inlamningar"]') is None

    # 2. OSAKER och beslutsfattaren diarieför ändå.
    ai(monkeypatch, "OSAKER", "Det är oklart om mejlet är ett formellt klagomål.")
    lamna_in(client, mejl, riktning="UPPRATTAD")
    iid_os = rader(db, "SELECT MAX(id) AS id FROM inlamning")[0]["id"]
    logga_in(client, "BESLUTSFATTARE")
    assert "AI-stödet är osäkert. Ska filen sparas i diariet?" in BeautifulSoup(
        client.get("/inlamningar").text, "html.parser").select_one(f"#inlamning-{iid_os}").get_text()
    r_d = client.post(f"/api/inlamningar/{iid_os}/diarifor", headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r_d.status_code == 200 and not r_d.json()["fanns"]
    i_os = rader(db, "SELECT * FROM inlamning WHERE id = ?", (iid_os,))[0]
    assert i_os["status"] == "REGISTRERAD" and i_os["beslut_av"] != "AI"
    assert rader(db, "SELECT riktning FROM handling WHERE id = ?", (i_os["handling_id"],))[0]["riktning"] == "UPPRATTAD"

    # 3. HTML/SVG neutraliseras med sandbox + personnamn i AI-skäl tvättas före audit_logg.
    ai(monkeypatch, "SPARA_INTE", "Det här gäller eleven Vera Vaskadotter och hennes läxor.")
    lamna_in(client, mejl, filer=[
        ("filer", ("sida.html", b"<script>alert(1)</script>", "text/html")),
        ("filer", ("bild.svg", b"<svg onload=alert(1)/>", "image/svg+xml")),
    ])
    logga_in(client, "ADMIN")
    nya_rader = rader(db, "SELECT id, ai_skal FROM inlamning WHERE id > ? ORDER BY id", (iid_os,))
    assert len(nya_rader) == 2
    for row in nya_rader:
        r_f = client.get(f"/inlamningar/{row['id']}/fil")
        assert r_f.status_code == 200 and "text/html" not in r_f.headers["content-type"] and "svg" not in r_f.headers["content-type"]
        assert r_f.headers["content-disposition"].startswith("attachment") and "sandbox" in r_f.headers.get("content-security-policy", "")
        assert "Vaskadotter" not in (row["ai_skal"] or "") and "[namn]" in (row["ai_skal"] or "")
    for row in rader(db, "SELECT orsak, efter FROM audit_logg WHERE tabell = 'inlamning'"):
        assert "Vera" not in str(row) and "Vaskadotter" not in str(row)


def test_ai_svarar_inte_och_det_gors_senare(env, mejl, monkeypatch):
    from diarium import inlamning
    from diarium.db import connect
    client, db = env
    lamna_in(client, mejl)
    assert rader(db, "SELECT status FROM inlamning")[0]["status"] == "VANTAR_AI"
    c = connect(db)
    try:
        assert inlamning.att_besluta(c) == []
        c.execute("UPDATE inlamning SET inlamnad_at = '2020-01-01T00:00:00'")
        c.commit()
        assert [x["status"] for x in inlamning.att_besluta(c)] == ["VANTAR_AI"]
        ai(monkeypatch, "SPARA_INTE")
        assert asyncio.run(inlamning.vantande(c)) == 1
    finally:
        c.close()
    assert rader(db, "SELECT status FROM inlamning")[0]["status"] == "BEDOMD"


def test_hogst_tio_per_timme(env, mejl):
    client, db = env
    for i in range(11):
        r = client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN", "kanal": "MEJL"},
                        files=[("filer", (f"{i}.txt", TEXT + bytes([i]), "text/plain"))])
    assert r.status_code == 400 and "många gånger" in r.text
    assert len(rader(db, "SELECT id FROM inlamning")) == 10


def test_lamna_in_hubb_filer_filsamtal_eht_fragor_frontline_och_latt_svenska(env, mejl):
    """P1-EXT-02/04/06 + P1-SLIM-03/06 + P1-IMP-01/04/07: /lamna-in/mina, filsamtal/EHT-frågor bakom porten (T3),
    förskola/fritids-copy, chips på olycka och 'Kort på lätt svenska' på externa hjälpsidor."""
    import os, re, sqlite3
    from datetime import timedelta
    from fastapi.testclient import TestClient
    from diarium import eht_mallar, samtal
    from diarium.service import stockholm_now
    from test_en_sida import _utan_ai

    client, db = env
    lisa, annan_epost = "lisa.larare@skolan.se", "olle.annan@skolan.se"
    porten(client, lisa)

    # 1. Lämna in fil + öppna filsamtal + skicka kränkningsanmälan med elevnamn + EHT begär komplettering.
    r1 = client.post("/lamna-in", data={"vad": "Protokoll från avdelningsmöte på Ekorren", "riktning": "UPPRATTAD"},
                     files=[("filer", ("ekorren_protokoll.txt", b"Anteckningar fran mote.", "text/plain"))], follow_redirects=False)
    assert r1.status_code == 303 and client.post(r1.headers["location"]).status_code == 200
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    iid = c.execute("SELECT id FROM inlamning WHERE lower(epost) = ? ORDER BY id DESC LIMIT 1", (lisa,)).fetchone()["id"]
    samtal.fragor_om_fil(c, iid, "Är detta ett beslut eller ett utkast?", False)
    sid = c.execute("SELECT samtal_id FROM inlamning WHERE id = ?", (iid,)).fetchone()["samtal_id"]
    assert sid is not None
    fil_kod = re.search(r"/samtal/([\w-]+)", [m[2] for m in mejl if "/samtal/" in m[2]][-1]).group(1)

    uppf_dag = (stockholm_now() + timedelta(days=14)).strftime("%Y-%m-%d")
    anm_payload = {"vad": "Alma Asp blev knuffad upprepade gånger på gården vid Ekorren.", "allvar": "UPPREPAD",
                   "lost": "Nej, det behöver följas upp", "uppfoljning": uppf_dag}
    r_a1 = client.post("/anmal", data=anm_payload, follow_redirects=False)
    assert r_a1.status_code == 303
    r_a2 = client.post(r_a1.headers["location"], data=anm_payload)
    assert r_a2.status_code == 200
    arende_nr = BeautifulSoup(r_a2.text, "html.parser").find(id="anmal-nr").get_text(strip=True)
    aid = c.execute("SELECT id FROM arende WHERE arende_nr = ?", (arende_nr,)).fetchone()["id"]
    uppf_kid = c.execute("SELECT id FROM anmal_komplettering WHERE arende_id = ? AND sort = 'UPPFOLJNING'", (aid,)).fetchone()["id"]
    eht_c = TestClient(client.app)
    logga_in(eht_c, "EHT")
    assert eht_c.post(f"/api/eht/arenden/{aid}/komplettering", data={"fragor": "Vilken tid på dagen hände det?"},
                      headers={"X-CSRF": eht_c.cookies.get("csrf", "")}).status_code == 204
    kompl_kid = c.execute("SELECT id FROM anmal_komplettering WHERE arende_id = ? AND sort = 'KOMPLETTERING' ORDER BY id DESC LIMIT 1", (aid,)).fetchone()["id"]
    c.close()

    # 2. /lamna-in startkort + /lamna-in/mina utan elevnamn och utan 'AI'.
    s_start = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    assert _utan_ai(s_start)
    kort_txt = s_start.select_one('a#li-val-mina[href="/lamna-in?val=mina"]').get_text(" ", strip=True)
    # Ändrat medvetet (PU5, beslut av användaren 2026-12-07): kortet #li-val-mina heter nu "Min sida — uppgifter och ärenden".
    assert kort_txt.startswith("Min sida") and ("frågor väntar" in kort_txt or "fråga väntar" in kort_txt) and "inlämnad fil" in kort_txt
    s_mina = BeautifulSoup(client.get("/lamna-in/mina").text, "html.parser")
    assert _utan_ai(s_mina) and "Alma" not in s_mina.select_one("main").get_text() and "Asp" not in s_mina.select_one("main").get_text()
    assert "Mottagen – väntar på registrator" in s_mina.select_one(f"#mina-fil-{iid}").get_text()
    assert s_mina.select_one(f'a[href="/lamna-in/mina/samtal/{sid}"]') and s_mina.select_one(f'a[href="/lamna-in/mina/komplettera/{kompl_kid}"]')
    assert s_mina.select_one(f'a[href="/lamna-in/mina/komplettera/{uppf_kid}"]') and s_mina.select_one("#tjanst-mina")

    # 3. Negativt (T3): utan porten -> 403; annan adress -> 404.
    utan = TestClient(client.app)
    for url in (f"/lamna-in/mina/samtal/{sid}", f"/lamna-in/mina/komplettera/{kompl_kid}"):
        assert utan.get(url).status_code == 403 and utan.post(url, data={"val": "klar"}).status_code == 403
    annan = TestClient(client.app)
    porten(annan, annan_epost)
    for url in (f"/lamna-in/mina/samtal/{sid}", f"/lamna-in/mina/komplettera/{kompl_kid}"):
        assert annan.get(url).status_code == 404 and annan.post(url, data={"val": "klar"}).status_code == 404
    assert annan.post(f"/lamna-in/mina/komplettera/{uppf_kid}", data={"fungerar": "Ja, det har slutat"}).status_code == 404

    # 4. Svara på filsamtal, uppföljning och komplettering via sessionsrutt -> stänger även mejllänken.
    assert f'action="/lamna-in/mina/samtal/{sid}"' in client.get(f"/lamna-in/mina/samtal/{sid}").text
    assert client.post(f"/lamna-in/mina/samtal/{sid}", data={"meddelande": "Det var ett beslutat protokoll.", "val": "klar"}).status_code == 200
    assert client.get(f"/samtal/{fil_kod}").status_code == 404 and client.get(f"/lamna-in/mina/samtal/{sid}").status_code == 404
    assert f'action="/lamna-in/mina/komplettera/{uppf_kid}"' in client.get(f"/lamna-in/mina/komplettera/{uppf_kid}").text
    assert client.post(f"/lamna-in/mina/komplettera/{uppf_kid}", data={"fungerar": eht_mallar.FUNGERAR[0], "ovrigt": "Lugnt nu."}).status_code == 200
    assert client.get(f"/lamna-in/mina/komplettera/{uppf_kid}").status_code == 404
    assert f'action="/lamna-in/mina/komplettera/{kompl_kid}"' in client.get(f"/lamna-in/mina/komplettera/{kompl_kid}").text
    assert client.post(f"/lamna-in/mina/komplettera/{kompl_kid}", data={"meddelande": "Det hände vid tiotiden.", "val": "klar"}).status_code == 200
    assert client.get(f"/lamna-in/mina/komplettera/{kompl_kid}").status_code == 404

    # 5. Frontline förskola/fritids-copy, chips på olycka, CSS/JS-kontrakt och externa hjälpsidor på lätt svenska.
    s_elev = BeautifulSoup(client.get("/lamna-in?val=elev").text, "html.parser")
    assert _utan_ai(s_elev) and [r["value"] for r in s_elev.select("fieldset#anmal-allvar input[type=radio][name=allvar]")] == ["ALLVARLIG", "UPPREPAD", "PERSONAL", "ENSTAKA"]
    assert s_elev.select_one('fieldset#anmal-allvar a[href="/lamna-in?val=oro"]') and not s_elev.select_one("fieldset#anmal-allvar details#allvar-hjalp")
    assert "förskola" in s_elev.select_one("#anmal-forskola-not").get_text().lower() and "Ekorren" in s_elev.select_one("textarea#anmal-vad")["placeholder"]
    s_ol = BeautifulSoup(client.get("/lamna-in?val=olycka").text, "html.parser")
    assert _utan_ai(s_ol) and {"Förskolegård / avdelning", "Fritidshem", "Rast / skolgård"} <= {b.get_text(strip=True) for b in s_ol.select("#olycka-chips button.chip")}
    rot = os.path.join(os.path.dirname(__file__), "..", "src", "diarium")
    assert "main .chatt:not([open])" in open(os.path.join(rot, "static", "app.css"), encoding="utf-8").read()
    assert "body:has(> .chatt) main.container" in open(os.path.join(rot, "static", "app.css"), encoding="utf-8").read()
    js = open(os.path.join(rot, "static", "app.js"), encoding="utf-8").read()
    assert "förskola/fritids" in js and "data-fyll-text" in js
    assert "_allvar_hjalp.html" in open(os.path.join(rot, "templates", "komplettera.html"), encoding="utf-8").read()
    for namn in ("begara_handlingar", "vardnadshavare", "klagomal_och_synpunkter", "personuppgifter", "myndigheter"):
        r_ex = utan.get(f"/hjalp/externa/{namn}")
        assert r_ex.status_code == 200 and "Kort på lätt svenska" in BeautifulSoup(r_ex.text, "html.parser").select_one("main blockquote").get_text(), namn
