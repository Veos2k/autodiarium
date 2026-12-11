"""Revisorns funktioner, tillsyn, maskerade filer, skrivspärr och genomgång G13–G17.

Samlar tidigare test_revisor.py, test_revisor_maskerad.py, test_revisor_tillsyn.py och test_genomgang_revisor.py
med 100 % bevarade kontroller (AGENTS.md T1, T3, T4)."""
import csv
import io
import json
import os
import re
import sqlite3
from datetime import timedelta

import fitz
import pymupdf
from bs4 import BeautifulSoup

from diarium import bladdra, eht_statistik, service
from diarium.db import connect
from test_api import admin_headers, besluts_stepup_headers, client, db_path  # noqa: F401
from test_ui_flows import env, logga_in, rader  # noqa: F401

REVISOR_HEADERS = {"Authorization": "Bearer testrevisor"}

def _klocka_i_2027(monkeypatch):
    """Testet sparar ett datum i 2027, som demodatan. Ett datum före 2027 blir FORE_2027 och ett datum efter
    i dag nekas (M7). Klockan i service ställs därför till mitten av 2027, så att testet inte beror på dagens datum."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from diarium import service
    monkeypatch.setattr(service, "stockholm_now", lambda: datetime(2027, 6, 1, 12, 0, tzinfo=ZoneInfo("Europe/Stockholm")))



def _conn(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def _h(client_):
    return {"X-CSRF": client_.cookies.get("csrf", "")}


def _loggrader(client_):
    r = client_.get("/api/logg/export")
    assert r.status_code == 200
    return r.text, list(csv.DictReader(io.StringIO(r.text.lstrip("\ufeff")), delimiter=";"))


def _granskning_item(client_, hid, process):
    bas = f"/granskning?fran=2020-01-01&till=2030-12-31&antal=1000&seed=5&process={process}"
    s = BeautifulSoup(client_.get(bas).text, "html.parser")
    for i in range(1, len(s.select("#stickprov-lista tbody tr")) + 1):
        item = BeautifulSoup(client_.get(f"{bas}&nr={i}").text, "html.parser").select_one("section.granskning-item")
        if item.select_one(f"input[name=handling_id][value='{hid}']"):
            return item
    raise AssertionError("handlingen finns inte i stickprovet")


def _maskerat_beslut(api_client, sekretess_utlamnas):
    from diarium.intake import ingest
    from diarium.service import klassa, maskning_foresla
    from diarium.store import get_store
    store = get_store()
    conn = connect(os.environ["DIARIUM_DB"])
    doc = pymupdf.open()
    sida = doc.new_page()
    sida.insert_text((100, 100), "Elsa Andersson 3B", fontsize=12)
    sida.insert_text((100, 300), "Diagnos: utredd av BUP", fontsize=12)
    pdf = doc.tobytes()
    doc.close()
    hid = ingest(conn, store, pdf, "Utredning Elsa A.pdf", "application/pdf")
    klassa(conn, hid, "inkommen_handling", "ALLMAN", "3.1", "INKOMMEN", "2027-01-15T10:00:00", "Avsändare", "Rektor",
           "Utredning", ["OSL 23:2"], ["avsandare"])
    fid = conn.execute("SELECT id FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,)).fetchone()["id"]
    maskning_foresla(conn, fid, [{"sida": 0, "x0": 95, "y0": 85, "x1": 400, "y1": 105, "lagrum": "OSL 23:2"},
                                 {"sida": 0, "x0": 95, "y0": 285, "x1": 400, "y1": 305, "lagrum": "OSL 23:2"}],
                     aktor=("AI", "test"))
    mid = [r["id"] for r in conn.execute("SELECT id FROM maskning WHERE fil_id = ? ORDER BY id", (fid,))]
    for m in mid:
        assert api_client.post(f"/api/maskningar/{m}/godkann", headers=besluts_stepup_headers()).status_code == 200
    beg = api_client.post("/api/begaran", headers=admin_headers(), json={"text": "Begäran", "kanal": "TELEFON"}).json()
    assert api_client.post(f"/api/begaran/{beg['id']}/handlingar", headers=admin_headers(),
                           data={"handling_ids": [hid]}).status_code == 200
    data = {"typ": "DELVIS_AVSLAG", "fil_ids": [fid], "maskning_ids": mid, "lagrum": ["OSL 23:2"],
            "motivering": "Uppgifterna om eleven omfattas av sekretess.", "onskad_form": "HAMTAS",
            "onskad_form_vald": True,
            "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True},
            "sekretess_utlamnas": "1" if sekretess_utlamnas else "nej"}
    r = api_client.post(f"/api/begaran/{beg['id']}/beslut", headers=besluts_stepup_headers(), json=data)
    assert r.status_code == 200, r.text[:300]
    conn.close()
    return hid, fid


def test_revisor_lasratt_tillsyn_eht_plan_och_maskerad_forhand(env):
    """Samlar läsande kontroller för REVISOR, tillsynskort, /granskning/sida PNG och EHT-statistik -> plan_krankande."""
    client_, db = env
    conn = connect(db)
    try:
        pub_fid = None
        for (hid,) in conn.execute("SELECT id FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL ORDER BY id").fetchall():
            for f in bladdra.publika_filer(conn, hid):
                # Ändrat medvetet (pass 03, punkt 10): publik_pdf kräver nu registratorns godkännande. Revisorns
                # förhandsvisning (/granskning) använder den svärtade kopian utan godkännande, svart_kopia.
                if bladdra.svart_kopia(conn, f["id"]):
                    pub_fid = f["id"]
                    break
            if pub_fid:
                break
        hemlig_row = conn.execute(
            "SELECT f.id FROM fil f JOIN handling h ON h.id = f.handling_id "
            "WHERE f.roll = 'ORIGINAL' AND h.sekretess_lagrum IS NOT NULL AND h.sekretess_lagrum != '[]' "
            "AND NOT EXISTS (SELECT 1 FROM fil m WHERE m.handling_id = h.id AND m.roll = 'MASKERAD') LIMIT 1"
        ).fetchone()
        hemlig_fid = hemlig_row[0] if hemlig_row else None
        sma_klasser = [
            r[0] for r in conn.execute(
                "SELECT COALESCE(pe.klass, d.enhet) AS kl, COUNT(DISTINCT d.arende_id) AS n "
                "FROM arende_deltagare d LEFT JOIN person pe ON pe.id = d.person_id "
                "WHERE d.roll = 'ELEV' AND COALESCE(pe.klass, d.enhet) IS NOT NULL GROUP BY kl HAVING n < 5"
            ).fetchall()
        ]
        sam = eht_statistik.plan_sammanfattning(conn, min_antal=5)
        assert all(n >= 5 for _, n in sam["klasser"])
        assert all(n >= 5 for _, n in sam["platser"])
        assert all(n >= 5 for _, n in sam["former"])
    finally:
        conn.close()
    assert pub_fid is not None

    # 1. REVISOR: läsrätt, filkrav skäl, sekretess 403, skriv-API 403, tillsynskort, granskning/sida PNG, IHP.
    logga_in(client_, "REVISOR")
    assert client_.get("/sok").status_code == 200
    assert client_.get("/handlingar/1").status_code == 200
    c = sqlite3.connect(db)
    aid = c.execute("INSERT INTO arende (arende_nr, rubrik, typ, oppnad_at) VALUES ('TEST-1', 'Test ärende', 'ANMALAN', datetime('now'))").lastrowid
    c.commit(); c.close()
    assert client_.get(f"/arenden/{aid}").status_code == 200

    fil_id = rader(db, "SELECT f.id FROM fil f JOIN handling h ON h.id = f.handling_id "
                       "WHERE (h.sekretess_lagrum IS NULL OR h.sekretess_lagrum = '[]') LIMIT 1")
    r_utan = client_.get(f"/filer/{fil_id}")
    assert r_utan.status_code == 200 and "skäl" in r_utan.text.lower()
    assert client_.get(f"/filer/{fil_id}?skal=teststickprov").status_code == 200
    markerad = rader(db, "SELECT f.id FROM fil f JOIN handling h ON h.id = f.handling_id "
                         "WHERE h.sekretess_lagrum IS NOT NULL AND h.sekretess_lagrum <> '[]' LIMIT 1")
    assert markerad and client_.get(f"/filer/{markerad}?skal=teststickprov").status_code == 403
    assert client_.post("/api/handlingar/1", json={"beskrivning": "ändrad"},
                        headers=_h(client_), follow_redirects=False).status_code == 403

    kort = BeautifulSoup(client_.get("/").text, "html.parser").find(id="revisor-tillsyn")
    assert kort is not None
    kort_txt = kort.get_text(" ", strip=True)
    for ord_ in ("Regelefterlevnad och tillsyn", "Rader i hashkedjan", "Försenade begäranden",
                 "Redo för gallring", "Gällande styrdokument", "AI-beslut: 0"):
        assert ord_ in kort_txt, ord_
    kort_v = BeautifulSoup(client_.get("/logg/verifiera").text, "html.parser").find(id="revisor-tillsyn")
    assert kort_v is not None and "Hel" in kort_v.get_text(" ", strip=True)

    assert "Informationshanteringsplan" in client_.get("/ihp").text
    assert client_.get("/granskning?fran=2026-01-01&till=2026-12-31&antal=5").status_code == 200
    r_seed = client_.get("/granskning?fran=2026-01-01&till=2026-12-31&antal=5&seed=42")
    assert "stickprov" in r_seed.text.lower() and "42" in r_seed.text
    t_reg = client_.get("/granskning?fran=2020-01-01&till=2030-12-31&antal=2&seed=1").text
    assert "Registrerad" in t_reg and "Ej relevant" in t_reg and 'href="/ihp"' in t_reg
    assert BeautifulSoup(client_.get("/granskning?fran=2026-01-01&till=2026-12-31&antal=25&seed=7").text,
                         "html.parser").find(id="granskning-forhand") is not None
    r_png = client_.get(f"/granskning/sida/{pub_fid}/1.png?seed=7")
    assert r_png.status_code == 200 and r_png.headers.get("content-type", "").startswith("image/png")
    assert r_png.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert client_.get(f"/filer/{pub_fid}/sida/1.png").status_code == 403
    if hemlig_fid is not None:
        assert client_.get(f"/granskning/sida/{hemlig_fid}/1.png").status_code == 403

    # 2. ADMIN: 403 på /granskning och /granskning/sida/.
    logga_in(client_, "ADMIN")
    assert client_.get("/granskning").status_code == 403
    assert client_.get(f"/granskning/sida/{pub_fid}/1.png").status_code == 403

    # 3. BESLUTSFATTARE & EHT: EHT-statistik kopplad till plan_krankande utan små klasser.
    logga_in(client_, "BESLUTSFATTARE")
    kort_p = BeautifulSoup(client_.get("/installningar/styrdokument/plan_krankande").text, "html.parser").find(id="eht-plan-underlag")
    assert kort_p is not None and "Kränkningsärenden" in kort_p.get_text(" ", strip=True) and kort_p.find("a", href="/eht/statistik")
    for kl in sma_klasser:
        assert f"{kl}:" not in kort_p.get_text(" ", strip=True)
    assert BeautifulSoup(client_.get("/eht/statistik").text, "html.parser").find("a", href="/installningar/styrdokument/plan_krankande")
    logga_in(client_, "EHT")
    assert BeautifulSoup(client_.get("/eht/statistik").text, "html.parser").find("a", href="/plan-mot-krankande-behandling")


def test_revisor_skriver_inte_alla_rutter(env):
    """REVISOR får 403 på alla skriv-rutter (POST/PUT/PATCH/DELETE)."""
    from diarium.api import app
    client_, db = env
    logga_in(client_, "REVISOR")
    csrf = client_.cookies.get("csrf")
    skip_paths = {"/inlogg", "/utlogg", "/granskning/spara", "/granskning/export", "/oppet/begar",
                  "/api/konto/tema", "/api/konto/rorelse", "/api/konto/loggut-overallt", "/api/notiser/lasta",
                  "/glomt", "/aktivering/{varde}", "/api/tur/klar", "/lamna-in/byt", "/klagomal/lamna"}
    not_blocked = []
    c = sqlite3.connect(db)
    tables = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    id_cache = {}
    for t in ("handling", "arende", "begaran", "tagg", "rattelse", "delegation", "overklagande", "beslut"):
        if t in tables:
            row = c.execute(f"SELECT id FROM {t} LIMIT 1").fetchone()
            id_cache[t] = str(row[0]) if row else "1"
    c.close()
    for route in app.routes:
        if not hasattr(route, "methods") or not hasattr(route, "path"):
            continue
        path = route.path
        write_methods = route.methods & {"POST", "PUT", "PATCH", "DELETE"}
        if not write_methods or path in skip_paths:
            continue
        id_match = re.search(r"\{([^}]+)\}", path)
        if id_match:
            param_name = id_match.group(1)
            test_id = "1"
            for key, tbl in (("handling", "handling"), ("arende", "arende"), ("begaran", "begaran"), ("tagg", "tagg"),
                             ("rattelse", "rattelse"), ("delegation", "delegation"), ("overklagand", "overklagande"),
                             ("beslut", "beslut")):
                if key in path:
                    test_id = id_cache.get(tbl, "1")
                    break
            test_path = path.replace(f"{{{param_name}}}", test_id)
        else:
            test_path = path
        for method in write_methods:
            try:
                r = getattr(client_, method.lower())(test_path, headers={"X-CSRF": csrf}, data={}, follow_redirects=False)
                if r.status_code < 400:
                    not_blocked.append(f"{method} {path} -> {r.status_code}")
            except Exception as e:
                not_blocked.append(f"{method} {path} -> exception: {str(e)[:50]}")
    assert not not_blocked, f"REVISOR could write to: {not_blocked}"


def test_revisor_granskning_spara_tom_senaste_och_arbetsdagar(env):
    """Samlar G16 (tom bedömning 400), G17 (senaste bedömningen + diarienummer i rapport), formulärsvar 303/återbesök och G15."""
    client_, db = env
    logga_in(client_, "REVISOR")
    sida = BeautifulSoup(client_.get("/granskning?antal=3&seed=7").text, "html.parser")
    form = sida.select_one("form.granskning-checklista")
    assert form is not None and form.get("hx-post") == "/granskning/spara"
    falt = {i["name"]: i.get("value", "") for i in form.select("input[type=hidden]")}
    hid = falt["handling_id"]
    lopnr = service.diarienummer(*_conn(db).execute(
        "SELECT h.lopnr, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = ?",
        (hid,)).fetchone())
    hx = {**_h(client_), "HX-Request": "true"}

    # G16: tom bedömning ger 400 och skapar ingen BEDOMNING-rad.
    r_tom = client_.post("/granskning/spara", data={**falt, "kommentar": ""}, headers=hx, follow_redirects=False)
    assert r_tom.status_code == 400 and "minst en kontroll" in r_tom.text and r_tom.headers["X-Fel-Falt"] == "check_1"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'BEDOMNING'") == 0
    assert "Bedömd" not in BeautifulSoup(client_.get("/granskning?antal=3&seed=7&nr=1").text,
                                         "html.parser").select_one("#stickprov-lista tbody").get_text(" ", strip=True)

    # G17: två bedömningar på samma handling (först OK, sedan Avvikelse) ger 1 rad i rapporten med senaste och 1 på Idag.
    assert client_.post("/granskning/spara", data={**falt, "check_1": "OK", "kommentar": "Första"}, headers=hx, follow_redirects=False).status_code == 204
    assert client_.post("/granskning/spara", data={**falt, "check_1": "Avvikelse", "kommentar": "Andra"}, headers=hx, follow_redirects=False).status_code == 204
    rapport_r = client_.get("/granskning/export?seed=7")
    assert rapport_r.status_code == 200 and "Registrerad utan dröjsmål" in rapport_r.text and "Kommentar" in rapport_r.text
    rader_csv = [r for r in csv.reader(io.StringIO(rapport_r.text.lstrip("\ufeff")), delimiter=";")][1:]
    assert len(rader_csv) == 1 and rader_csv[0][0] == lopnr and rader_csv[0][1] == "Avvikelse" and "Andra" in rader_csv[0]
    assert "Stickprovsbedömningar i år: 1 " in BeautifulSoup(client_.get("/").text, "html.parser").get_text(" ", strip=True)

    # Formulärsvar utan HX-Request ger 303 + återbesök visar sparade val och ?seed=7 / skal=Stickprov.
    r_303 = client_.post("/granskning/spara", data={"handling_id": hid, "seed": "7", "check_1": "OK", "kommentar": "Bra"},
                         headers=_h(client_), follow_redirects=False)
    assert r_303.status_code == 303 and r_303.headers["location"].startswith("/granskning?")
    sida2 = BeautifulSoup(client_.get("/granskning?antal=3&seed=7&nr=1").text, "html.parser")
    if sida2.select_one("form.granskning-checklista input[name=handling_id]")["value"] == hid:
        assert sida2.select_one('form.granskning-checklista input[name="check_1"][value="OK"][checked]')
        assert sida2.select_one("form.granskning-checklista textarea[name=kommentar]").text == "Bra"
        assert sida2.select_one(f'a[href="/handlingar/{hid}?seed=7"]') is not None
        fil_a = BeautifulSoup(client_.get(f"/handlingar/{hid}?seed=7").text, "html.parser").select_one("#filer a[href*='/filer/']")
        if fil_a:
            assert "skal=Stickprov" in fil_a["href"]

    # T3: registratorn får inte spara bedömning; G15: registrerad efter räknas i arbetsdagar.
    logga_in(client_, "ADMIN")
    assert client_.post("/granskning/spara", data={**falt, "check_1": "OK"}, headers=_h(client_), follow_redirects=False).status_code == 403
    d = fitz.open(); d.new_page().insert_text((72, 72), "Brev om skolskjuts")
    hid_ny = client_.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "BREV"},
                          files=[("filer", ("b.pdf", d.tobytes(), "application/pdf"))], headers=_h(client_)).json()["nya"][0]
    idag = service.stockholm_now().date()
    kom = idag - timedelta(days=7)
    assert client_.post(f"/api/handlingar/{hid_ny}?godkann=1", headers=_h(client_), follow_redirects=False, data={
        "beskrivning": "Brev om skolskjuts", "process_kod": "3.5", "avsandare": "Leverantören AB", "mottagare": "Skolan",
        "riktning": "INKOMMEN", "allman_status": "ALLMAN", "kanal": "BREV", "datum": f"{kom.isoformat()}T10:00"}).status_code == 200
    assert rader(db, f"SELECT granskad_av FROM handling WHERE id = {hid_ny}")
    client_.cookies.clear()
    logga_in(client_, "REVISOR")
    item = _granskning_item(client_, hid_ny, "3.5")
    rad = next(tr for tr in item.select("tr") if tr.th and tr.th.get_text(strip=True) == "Registrerad")
    arbetsdagar = sum(1 for i in range(1, 8) if service.ar_arbetsdag(kom + timedelta(days=i)))
    assert f"{arbetsdagar} arbetsdagar efter" in rad.get_text(" ", strip=True)


def test_revisor_g13_loggexport_och_g14_dold_mottagare(env):
    """Tidigare test_genomgang_revisor.py (G13–G14): loggexporten saknar AI-fritext och dold avsändare blir dold mottagare."""
    from test_flode import _post
    from test_ui_flows import KOD, htmx_post
    client_, db = env

    # G13: AI-arbete maskas i revisorns loggexport.
    c = _conn(db)
    bh = c.execute("SELECT bh.begaran_id, bh.handling_id FROM begaran_handling bh JOIN begaran b ON b.id = bh.begaran_id "
                   "WHERE b.status = 'NY' ORDER BY bh.begaran_id LIMIT 1").fetchone()
    bid13, hid13 = bh["begaran_id"], bh["handling_id"]
    tagg = c.execute("SELECT slug FROM tagg WHERE godkand = 1 AND aktiv = 1 AND slug IS NOT NULL ORDER BY id LIMIT 1").fetchone()[0]
    service.begaran_handling_granskad(c, bid13, hid13, "NEJ", kommentar="Handlingen gäller kränkning av en elev i årskurs 8.")
    service.begaran_ai_klar(c, bid13, sokord=["utredning kränkande behandling 4B"], fel="Kunde inte läsa bilagan om 4B",
                            ai_sokplatser="diariets uppgifter och i dokumentens text")
    service.tagg_satt(c, hid13, [tagg], aktor=("AI", None))
    c.close()
    logga_in(client_, "REVISOR")
    text, rows = _loggrader(client_)
    for hemligt in ("årskurs 8", "kränkande behandling 4B", "bilagan om 4B", "dokumentens text"):
        assert hemligt not in text, hemligt
    begaran_rader = [json.loads(r["efter"]) for r in rows if r["tabell"] == "begaran" and r["rad_id"] == str(bid13)
                     and r["efter"].startswith("{")]
    assert [e for e in begaran_rader if "ai_kommentar" in e][-1]["ai_kommentar"] == "ändrad"
    klar = [e for e in begaran_rader if "sokord" in e][-1]
    assert klar["sokord"] == "ändrad" and klar["fel"] == "ändrad" and klar["ai_sokplatser"] == "ändrad"
    taggrad = [json.loads(r["efter"]) for r in rows if r["tabell"] == "handling" and r["rad_id"] == str(hid13)
               and r["kanal"] == "tagg_satt"]
    assert taggrad and all(e["taggar"] == "ändrad" for e in taggrad)

    # G14: dold avsändare på begäran blir dold mottagare på svaret och kvarstår efter AI-sekretessförslag.
    bid = rader(db, "SELECT MIN(b.id) FROM begaran b JOIN handling k ON k.id = b.kalla_handling_id WHERE b.status = 'NY' "
                    "AND k.sekretess_falt LIKE '%avsandare%' AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")
    sokande = rader(db, f"SELECT sokande FROM begaran WHERE id = {bid}")
    assert bid and sokande
    client_.cookies.clear()
    logga_in(client_, "BESLUTSFATTARE")
    html = client_.get(f"/beslut/{bid}").text
    el = BeautifulSoup(html, "html.parser").find(attrs={"hx-post": f"/api/begaran/{bid}/beslut"})
    val = (el if el.name == "form" else el.find_parent("form")).find("select", attrs={"name": "onskad_form"})
    for o in val.find_all("option"):
        if o.get("value") == "HAMTAS":
            o["selected"] = "selected"
        else:
            o.attrs.pop("selected", None)
    assert htmx_post(client_, html, el, kod=KOD["BESLUTSFATTARE"][1]).status_code == 200
    client_.cookies.clear()
    logga_in(client_, "ADMIN")
    assert _post(client_, f"/api/begaran/{bid}/skicka", {"text": "Hej! Här är svaret på din begäran."}).status_code == 200
    svar = rader(db, f"SELECT svar_handling_id FROM begaran WHERE id = {bid}")
    assert json.loads(rader(db, f"SELECT sekretess_falt FROM handling WHERE id = {svar}")) == ["mottagare"]
    c = _conn(db)
    service.sekretess_forslag_spara(c, svar, ["OSL 23:2 st.2"], [], "Osäkert om personen går att identifiera.", ("AI", None))
    c.close()
    client_.cookies.clear()
    logga_in(client_, "REVISOR")
    sida = client_.get(f"/handlingar/{svar}")
    assert sida.status_code == 200 and sokande not in sida.text and "dold" in sida.text
    sok = client_.get("/sok")
    assert sok.status_code == 200 and sokande not in sok.text


def test_revisor_maskerad_version_och_partsmaskning(client):
    """Tidigare test_revisor_maskerad.py (RV2): revisorn får allmänt maskerad version, men 403 på partsmaskerad."""
    hid1, fid1 = _maskerat_beslut(client, sekretess_utlamnas=False)
    r = client.get(f"/filer/{fid1}?skal=stickprov", headers=REVISOR_HEADERS)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/pdf")
    text = pymupdf.open(stream=r.content)[0].get_text()
    assert "Elsa Andersson" not in text and "BUP" not in text and "Elsa" not in r.headers.get("content-disposition", "")
    sida = client.get(f"/handlingar/{hid1}", headers=REVISOR_HEADERS).text
    assert "Utredning Elsa" not in sida and "Maskerad version" in sida
    r_adm = client.get(f"/filer/{fid1}", headers=admin_headers())
    assert r_adm.status_code == 200 and "Elsa Andersson" in pymupdf.open(stream=r_adm.content)[0].get_text()

    hid2, fid2 = _maskerat_beslut(client, sekretess_utlamnas=True)
    assert client.get(f"/filer/{fid2}?skal=stickprov", headers=REVISOR_HEADERS).status_code == 403
    filer_del = BeautifulSoup(client.get(f"/handlingar/{hid2}", headers=REVISOR_HEADERS).text, "html.parser").find(id="filer")
    assert not filer_del.select("a")


def test_revisor_granskning_specifik_oppet_anledning_slumpat_seed_och_forhandsvisning(env, monkeypatch):
    _klocka_i_2027(monkeypatch)
    """Beslut av användaren 2026-12-07:
    1) Under 'Dra ett stickprov' heter fältet enbart 'Seed' och är alltid förifyllt med ett slumpat heltal.
    2) Under 'I Öppet diarium' visas den exakta, specifika anledningen när en handling inte visas (t.ex. avstängt
       Öppet diarium, inte granskad, ringa betydelse, sekretessmarkerad utan maskerad version, ej prövad sekretess).
    3) För icke-sekretesskyddade handlingar kan revisorn se förhandsgranskning/filinnehåll direkt under /granskning
       även när Öppet diarium är avstängt eller handlingen ännu inte publicerats där; för sekretesskyddade handlingar
       utan maskerad version förklaras OSL-begränsningen tydligt och råfilen förblir 403 (T3)."""
    client_, db = env
    logga_in(client_, "REVISOR")

    # 1. Seed-rubrik och alltid slumpat seed i formuläret.
    r1 = client_.get("/granskning?fran=2020-01-01&till=2030-12-31&antal=5&seed=42")
    assert r1.status_code == 200
    s1 = BeautifulSoup(r1.text, "html.parser")
    lbl = s1.select_one('label[for="seed"]')
    inp = s1.select_one('input#seed[name="seed"]')
    assert lbl is not None and lbl.get_text(strip=True) == "Seed"
    assert inp is not None and inp.get("value", "").isdecimal() and int(inp["value"]) >= 1
    assert int(inp["value"]) != 42, "Slumpat förifyllt seed ska dra ett nytt stickprov, inte samma som visas nu"

    # 2. Specifika anledningar i bladdra.publik_hinder och på /granskning (både med Öppet diarium av och på).
    c = _conn(db)
    # Hitta en icke-sekretesskyddad PDF-handling (ej elevärende) och en sekretessmarkerad handling utan maskerad version.
    h_oppen = c.execute(
        "SELECT h.id, h.process_kod FROM handling h JOIN fil f ON f.handling_id = h.id "
        "WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND f.mime = 'application/pdf' AND f.roll != 'OCR' "
        "AND (h.sekretess_lagrum IS NULL OR h.sekretess_lagrum = '[]') "
        "AND (h.sekretess_falt IS NULL OR h.sekretess_falt = '[]') "
        "AND COALESCE(h.arende_id, 0) NOT IN (SELECT id FROM arende WHERE typ IN ('KRANKNING', 'ELEVHALSA', 'FRANVARO')) "
        "ORDER BY h.id LIMIT 1"
    ).fetchone()
    h_sekr = c.execute(
        "SELECT h.id, h.process_kod FROM handling h "
        "WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
        "AND h.sekretess_lagrum IS NOT NULL AND h.sekretess_lagrum != '[]' "
        "AND NOT EXISTS (SELECT 1 FROM fil m WHERE m.handling_id = h.id AND m.roll = 'MASKERAD') "
        "AND COALESCE(h.arende_id, 0) NOT IN (SELECT id FROM arende WHERE typ IN ('KRANKNING', 'ELEVHALSA', 'FRANVARO')) "
        "ORDER BY h.id LIMIT 1"
    ).fetchone()
    assert h_oppen is not None and h_sekr is not None

    # Stäng av Öppet diarium: revisorn ska se exakt att Öppet diarium är avstängt (INTE den generiska or-meningen),
    # OCH ska ändå kunna förhandsgranska den icke-sekretesskyddade handlingen direkt under /granskning!
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'av')")
    c.execute("UPDATE handling SET granskad_av = 'Rita', granskad_at = datetime('now'), allman_status = 'ALLMAN', sekretess_ai_at = NULL WHERE id = ?", (h_oppen["id"],))
    c.commit()
    c.close()

    item_av = _granskning_item(client_, h_oppen["id"], h_oppen["process_kod"] or "")
    oppet_txt_av = item_av.get_text(" ", strip=True)
    assert "Den är inte granskad, inte allmän, eller har sekretess som inte är prövad" not in oppet_txt_av
    assert "avstängt" in oppet_txt_av.lower()
    forhand_av = item_av.select_one("#granskning-forhand")
    assert forhand_av is not None
    img = forhand_av.select_one('img[src^="/granskning/sida/"]')
    assert img is not None, "Icke-sekretesskyddad PDF ska kunna förhandsgranskas även när Öppet diarium är avstängt"
    r_img = client_.get(img["src"])
    assert r_img.status_code == 200 and r_img.headers["content-type"] == "image/png" and r_img.content[:4] == b"\x89PNG"

    # Slå på Öppet diarium: nu ska h_oppen (granskad, ALLMAN, men sekretess_ai_at=NULL) ge den EXAKTA anledningen
    # att sekretessen inte är prövad än — inte att den inte är granskad eller inte allmän!
    c = _conn(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'pa')")
    c.commit()
    c.close()
    item_pa = _granskning_item(client_, h_oppen["id"], h_oppen["process_kod"] or "")
    oppet_box = item_pa.select_one(".granskning-oppet")
    assert oppet_box is not None
    txt_pa = oppet_box.get_text(" ", strip=True)
    assert "sekretessen är inte prövad" in txt_pa.lower()
    assert "inte granskad" not in txt_pa.lower() and "inte allmän" not in txt_pa.lower()

    # Sekretessmarkerad handling utan maskerad version: exakt anledning under I Öppet diarium + tydlig OSL-förklaring
    # i förhandsgranskningen (aldrig någon omaskerad bild!).
    item_sekr = _granskning_item(client_, h_sekr["id"], h_sekr["process_kod"] or "")
    sekr_oppet = item_sekr.select_one(".granskning-oppet").get_text(" ", strip=True)
    assert "sekretessmarkerad" in sekr_oppet.lower() and "maskerad version" in sekr_oppet.lower()
    forhand_sekr = item_sekr.select_one("#granskning-forhand")
    assert forhand_sekr.select_one("img") is None
    assert "Ej relevant" in forhand_sekr.get_text(" ", strip=True)

    # 3. Klicka 'Dra ett nytt stickprov' med förifyllt slumpat seed + ny=1 -> loggar STICKPROV_DRA så /granskning fortsätter det.
    nytt = inp["value"]
    r_ny = client_.get(f"/granskning?fran=2020-01-01&till=2030-12-31&antal=3&seed={nytt}&ny=1")
    assert r_ny.status_code == 200
    s_forts = BeautifulSoup(client_.get("/granskning").text, "html.parser")
    assert s_forts.select_one("#fortsatter") is not None
    assert s_forts.select_one(".resultathuvud strong").get_text(strip=True) == nytt

    # 4. RINGA_BETYDELSE-handling och icke-sekretesskyddad textfil (utan PDF): exakt anledning + loggad textförhandsvisning.
    logga_in(client_, "ADMIN")
    r_txt = client_.post(
        "/api/skapa/filer",
        data={"riktning": "INKOMMEN", "kanal": "MEJL"},
        files=[("filer", ("notis.txt", b"Information om skolans matsedel vecka 45.", "text/plain"))],
        headers=_h(client_),
    )
    assert r_txt.status_code == 200
    hid_txt = r_txt.json()["nya"][0]
    assert client_.post(
        f"/api/handlingar/{hid_txt}?godkann=1",
        data={
            "beskrivning": "Matsedel vecka 45", "process_kod": "3.1", "avsandare": "Skolköket",
            "mottagare": "Skolan", "riktning": "INKOMMEN", "allman_status": "RINGA_BETYDELSE",
            "kanal": "MEJL", "datum": "2027-02-10T10:00",
        },
        headers=_h(client_),
    ).status_code == 200
    client_.cookies.clear()
    logga_in(client_, "REVISOR")
    item_txt = _granskning_item(client_, hid_txt, "3.1")
    assert "ringa betydelse" in item_txt.select_one(".granskning-oppet").get_text(" ", strip=True).lower()
    forhand_txt = item_txt.select_one("#granskning-forhand")
    assert forhand_txt is not None
    assert forhand_txt.select_one('img[src^="/granskning/sida/"]') is not None or (
        forhand_txt.select_one("pre.granskning-filtext") is not None
        and "matsedel vecka 45" in forhand_txt.select_one("pre.granskning-filtext").get_text()
    )
    # T3: AI-sekretessförslag (även innan godkännande) gör handlingen revisor_skyddad -> ingen förhandsvisning!
    c = _conn(db)
    service.sekretess_forslag_spara(c, hid_txt, ["OSL 23:2 st.2"], [], "Känslig uppgift.", ("AI", None))
    c.close()
    item_skydd = _granskning_item(client_, hid_txt, "3.1")
    assert item_skydd.select_one("#granskning-forhand img") is None
    assert item_skydd.select_one("#granskning-forhand pre.granskning-filtext") is None
    assert "Ej relevant" in item_skydd.select_one("#granskning-forhand").get_text(" ", strip=True)
