"""Fel från genomgången 2026-12-05 (docs/plan/2026-12-05_genomgang_fel.md), området begäran: G18–G26."""
import asyncio
import io
import json
import re as _re
import sqlite3
import zipfile
from datetime import datetime, timedelta
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import pymupdf
from bs4 import BeautifulSoup

from test_ui_flows import KOD, env, htmx_post, logga_in  # noqa: F401

BF = {"Authorization": "Bearer beslutsfattare-token", "X-Step-Up": "beslutsfattare-token"}
CHECK = {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}


def _post(client, url, data=None, **kw):
    return client.post(url, data=data or {}, headers={"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}, **kw)


def html(client, url):
    r = client.get(url)
    assert r.status_code == 200, r.text
    return BeautifulSoup(r.text, "html.parser")


def _fatta_json(client, beg, typ, **extra):
    return client.post(f"/api/begaran/{beg}/beslut", headers=BF, json={"typ": typ, "checklista": CHECK, **extra})


def _gdpr_begaran(db):
    return sqlite3.connect(db).execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id "
                                       "WHERE a.typ = 'BEGARAN_GDPR' AND b.status = 'NY' ORDER BY b.id").fetchone()[0]


def _beslut_pdf(client, bid):
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/beslut/{bid}/paket", headers=BF).content))
    return " ".join("".join(p.get_text() for p in pymupdf.open(stream=z.read("beslut.pdf"))).split())


def _filer(db, beg):
    return [r[0] for r in sqlite3.connect(db).execute(
        "SELECT f.id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id "
        "WHERE bh.begaran_id = ? AND f.roll = 'ORIGINAL'", (beg,))]


async def _mcp(namn, args):
    from diarium.mcp_server import mcp
    return json.loads(json.dumps(mcp._tool_manager._tools[namn].fn(**args), default=str))


def _sokningar(lista):
    async def llm(prompt, system_prompt=None, schema=None, **kw):
        props = (schema or {}).get("properties", {})
        if "sokord" in props:
            return {"sokord": [], "onskad_form": "", "sokande": "", "anteckning": "", "klar": True}
        if "val" in props:
            return {"val": []}
        return {}

    async def call_tool(namn, args):
        if namn == "begaran_sok":
            lista.append(args["fraga"])
        return await _mcp(namn, args)
    return llm, call_tool


def _begaran_fakta(client):
    sek = html(client, "/statistik").select_one("section[aria-labelledby='st-begaran']")
    return {dt.get_text(strip=True): dt.find_next_sibling("dd").get_text(" ", strip=True) for dt in sek.select("dt")}


def test_g18_g19_g21_g22_granska_registerutdrag_fore_2027_bladdra_och_statistik(env, monkeypatch):
    """Samlar G18 (kvitto plural/singular), G19 (registerutdrag söker igen + demon), G21 (FORE_2027) och G22 (Bläddra & statistik)."""
    from diarium import mcp_server
    from diarium.agent import begaran_forslag_once
    from diarium.statistik import krankande_per_period
    monkeypatch.setattr(mcp_server, "_check_rate", lambda: None)
    client, db = env

    # G21: FORE_2027 syns tydligt på begäran och beslutssidan.
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    hid_f = c.execute("SELECT bh.handling_id FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
                      "WHERE bh.begaran_id = 1 AND h.allman_status = 'FORE_2027'").fetchone()[0]
    logga_in(client, "BESLUTSFATTARE")
    rad_f = html(client, "/beslut/1").select_one(f"#h1-{hid_f}")
    assert "Från före 2027 (inte allmän)" in rad_f.select_one("summary").get_text(" ")
    assert "Handlingen är från före 2027 och är inte allmän." in rad_f.select_one(".fore-2027").get_text(" ")
    assert "Från före 2027 (inte allmän)" in html(client, "/begaran/1").select_one("table.kortlista").get_text(" ")

    # G19 demon: begäran 2 visar sökordet från avsändarens e-post.
    logga_in(client, "ADMIN")
    s2 = html(client, "/begaran/2")
    assert not s2.find(id="ai-inga-sokord")
    assert "anders.berg@example.se" in [x.get_text(strip=True) for x in s2.select(".ai-ruta .sokord")]

    # G22: Bläddra räknar handlingar utan process och visar diarienummer; statistik kränkning räknar inte hela 3.3.
    synliga = c.execute("SELECT COUNT(*) FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL").fetchone()[0]
    r_up = client.post("/api/upload", files={"file": ("brev.txt", "Hej, en fråga om skolskjutsen.".encode(), "text/plain")},
                       headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r_up.status_code == 200
    synliga += 1
    utan = c.execute("SELECT COUNT(*) FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL AND process_kod IS NULL").fetchone()[0]
    assert utan
    s_bl = html(client, "/bladdra")
    assert s_bl.select_one(".bladdra-fakta").get_text(" ", strip=True).startswith(f"{synliga} handlingar")
    assert f"{utan} handling" in s_bl.select_one(".bladdra-hero-text").get_text(" ") and "finns bara i Sök" in str(s_bl)
    assert _re.fullmatch(r"\d{4}-\d{4}-\d{5}|\d{4}-\d{5}", s_bl.select_one(".bladdra-handlingar small").get_text(strip=True))

    hid_33 = c.execute("SELECT id FROM handling WHERE gallrad_at IS NULL AND arende_id IS NULL ORDER BY id").fetchone()[0]
    fore_kr = sum(krankande_per_period(c, "2000-01-01", "2100-01-01", "ar")["values"])
    assert _post(client, f"/api/handlingar/{hid_33}", {"process_kod": "3.3"}).status_code == 200
    assert c.execute("SELECT process_kod FROM handling WHERE id = ?", (hid_33,)).fetchone()[0] == "3.3"
    assert sum(krankande_per_period(c, "2000-01-01", "2100-01-01", "ar")["values"]) == fore_kr
    assert "Handlingar i ärenden om kränkande behandling" in html(client, "/statistik").select_one("section[aria-labelledby='st-krankning']").get_text(" ")
    c.close()

    # G18: kvittot efter Godkänn markerade räknar plural och singular.
    form = html(client, "/").find("form", id="granska-form")
    ids = [i["value"] for i in form.find_all("input", attrs={"name": "handling_ids"}) if i.has_attr("checked")]
    assert len(ids) > 1
    r_m = _post(client, form["hx-post"], {"handling_ids": ids})
    assert r_m.status_code == 200 and unquote(r_m.headers["x-klart"]) == f"Klart. {len(ids)} handlingar är granskade och godkända."
    en = html(client, "/").find("form", id="granska-form").find("input", attrs={"name": "handling_ids"})["value"]
    r_1 = _post(client, form["hx-post"], {"handling_ids": [en]})
    assert r_1.status_code == 200 and unquote(r_1.headers["x-klart"]) == "Klart. Handlingen är granskad och godkänd."

    # G19: ny GDPR-begäran utan namn/e-post söker igen först när de fylls i (men inte vid oförändrade uppgifter).
    bid_g = _post(client, "/api/begaran", {"text": "Vill ha alla uppgifter ni har om mig.", "kanal": "TELEFON", "typ": "GDPR"}).json()["id"]
    sokt, sokt_igen, sokt_tredje = [], [], []
    asyncio.run(begaran_forslag_once(*_sokningar(sokt)[::-1]))
    assert sokt == [] and html(client, f"/begaran/{bid_g}").find(id="ai-inga-sokord")
    assert _post(client, f"/api/begaran/{bid_g}/uppgifter", {"sokande": "Nils Nilsson", "kontakt": "nils.n@example.se"}).status_code == 200
    asyncio.run(begaran_forslag_once(*_sokningar(sokt_igen)[::-1]))
    assert set(sokt_igen) >= {"nils.n@example.se", "Nils Nilsson"}
    assert {"nils.n@example.se", "Nils Nilsson"} <= {x.get_text(strip=True) for x in html(client, f"/begaran/{bid_g}").select(".ai-ruta .sokord")}
    _post(client, f"/api/begaran/{bid_g}/uppgifter", {"sokande": "Nils Nilsson", "kontakt": "nils.n@example.se"})
    asyncio.run(begaran_forslag_once(*_sokningar(sokt_tredje)[::-1]))
    assert sokt_tredje == []


def test_g20_g23_inga_handlingar_ar_klar_i_tid_och_pagaende_raknas_inte(env):
    client, _ = env
    logga_in(client, "ADMIN")
    assert _begaran_fakta(client)["Klara inom tidsmålet"] == "– ingen är klar eller försenad"
    bid = _post(client, "/api/begaran", {"text": "Protokollen från 1990.", "kanal": "TELEFON", "typ": "TF"}).json()["id"]
    igar = (datetime.now(ZoneInfo("Europe/Stockholm")) - timedelta(days=1, minutes=5)).strftime("%Y-%m-%d %H:%M")
    assert _post(client, f"/api/begaran/{bid}/registrering", {"text": "Protokollen från 1990.", "kanal": "TELEFON",
                                                              "typ": "TF", "mottagen_at": igar}).status_code == 200
    svar = "Vi har inga protokoll från 1990."
    assert _post(client, f"/api/begaran/{bid}/inga-handlingar", {"sokta": "Diariet", "svar": svar}).status_code == 200
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": svar}).status_code == 200
    f = _begaran_fakta(client)
    assert f["Klara inom tidsmålet"] == "100 % 1 av 1 som är klara eller försenade"
    assert "Inga handlingar fanns: 1" in f["Utfall"] and f["Handläggningstid, median"] == "1 dag"


def test_g24_delvis_avslag_och_ai_invandning(env):
    """G24: utlämnande med maskning blir DELVIS_AVSLAG med överväganden; AI-invändning kräver kryssruta."""
    client, db = env
    c = sqlite3.connect(db)
    mid = c.execute("SELECT id FROM maskning WHERE status = 'FORSLAG' ORDER BY id").fetchone()[0]
    fil = _filer(db, 3)
    r_bad = _fatta_json(client, 3, "UTLAMNANDE", fil_ids=fil, maskning_ids=[mid], lagrum=["OSL 23:2 st.2"])
    assert r_bad.status_code == 400 and r_bad.headers.get("X-Fel-Falt") == "motivering"
    r_ok = _fatta_json(client, 3, "UTLAMNANDE", fil_ids=fil, maskning_ids=[mid], lagrum=["OSL 23:2 st.2"],
                       motivering="Uppgifterna om eleven kan skada eleven om de lämnas ut.")
    assert r_ok.status_code == 200
    bid3 = r_ok.json()["beslut_id"]
    assert c.execute("SELECT typ FROM beslut WHERE id = ?", (bid3,)).fetchone()[0] == "DELVIS_AVSLAG"
    t3 = _beslut_pdf(client, bid3)
    assert "i sin helhet" not in t3 and "Lämnas inte ut (maskerat)" in t3 and "23 kap. 2 §" in t3 and "Så överklagar du" in t3

    # AI-invändning på ny begäran.
    logga_in(client, "ADMIN")
    assert _post(client, "/api/begaran", {"text": "Utredningen om min dotter", "kanal": "TELEFON", "typ": "TF"}).status_code == 200
    bid = c.execute("SELECT MAX(id) FROM begaran").fetchone()[0]
    hid = c.execute("SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL").fetchone()[0]
    assert _post(client, f"/api/begaran/{bid}/lagg-till", {"handling_ids": hid, "skal": "Sökning"}).status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    assert not html(client, f"/beslut/{bid}").select_one("[role=alert].ai-invandning")
    with c:
        c.execute("UPDATE begaran_handling SET ai_granskad_at = '2026-12-05T08:00:00+01:00', ai_passar = 'NEJ', "
                  "ai_kommentar = 'Den gäller en annan elev.' WHERE begaran_id = ?", (bid,))
    varning = html(client, f"/beslut/{bid}").select_one(f"form.beslut[hx-post='/api/begaran/{bid}/beslut'] [role=alert].ai-invandning")
    assert varning and "Hör handlingen till begäran?" in varning.get_text() and "ta bort den ur begäran" in varning.get_text()
    assert varning.select_one("input[type=checkbox][required]")
    falt = {"typ": "UTLAMNANDE", "andra_system": "1", "lagrum_varje_ruta": "1", "resten_lamnas_ut": "1", "step_up": KOD["BESLUTSFATTARE"][1]}
    r_utan = _post(client, f"/api/begaran/{bid}/beslut", falt)
    assert r_utan.status_code == 400 and r_utan.headers["X-Fel-Falt"] == "ai_invandning_last" and "hör till begäran" in r_utan.text
    assert not c.execute("SELECT 1 FROM beslut b JOIN begaran g ON g.arende_id = b.arende_id WHERE g.id = ?", (bid,)).fetchone()
    assert _post(client, f"/api/begaran/{bid}/beslut", {**falt, "ai_invandning_last": "on"}).status_code == 200
    c.close()


def test_g25_registerutdrag_artikel_15_svar_och_tf(env):
    """G25: GDPR-registerutdrag får artikel 15-beslut och -svar; vanlig TF-begäran får TF-beslut."""
    client, db = env
    beg = _gdpr_begaran(db)
    c = sqlite3.connect(db)
    hid, beskr = c.execute("SELECT h.id, h.beskrivning FROM handling h JOIN process p ON p.kod = h.process_kod "
                           "WHERE h.gallrad_at IS NULL AND COALESCE(h.sekretess_lagrum, '[]') = '[]' ORDER BY h.id").fetchone()
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/begaran/{beg}/lagg-till", {"handling_ids": hid, "skal": "Namnet"}).status_code == 200
    r = _fatta_json(client, beg, "UTLAMNANDE", fil_ids=_filer(db, beg))
    assert r.status_code == 200
    t = _beslut_pdf(client, r.json()["beslut_id"])
    assert "Beslut om registerutdrag enligt artikel 15 i dataskyddsförordningen" in t
    assert _re.search(_re.escape(beskr) + r": [^,]+, (sparas till \d{4}-\d{2}-\d{2}|bevaras för alltid \(arkivlagen\))\.", t)
    for maste in ("Ändamål", "Vilka slags uppgifter", "Vilka som kan få uppgifterna", "sparas", "Länder utanför EU",
                  "rättas", "raderade", "begränsa", "Integritetsskyddsmyndigheten (IMY)", "Varifrån uppgifterna kommer",
                  "artikel 22", "dataskyddsombud"):
        assert maste in t, maste
    assert "allmänna handlingar och" not in t and "kan inte överklagas" not in t and "{{" not in t and "Så överklagar du" not in t
    assert c.execute("SELECT h.beskrivning FROM beslut b JOIN fil f ON f.id = b.dokument_fil_id JOIN handling h ON h.id = f.handling_id "
                     "WHERE b.id = ?", (r.json()["beslut_id"],)).fetchone()[0] == "Beslut – registerutdrag"

    # Svaret i steg 4 för alla tre leveransformer har artikel 15-text (inte TF-text).
    for form, satt in (("EPOST", "[länken läggs automatiskt in här]"), ("PA_STALLET", "Ta med giltig legitimation"),
                       ("REKOMMENDERAT", "rekommenderat brev")):
        with c:
            c.execute("UPDATE begaran SET onskad_form = ? WHERE id = ?", (form, beg))
        t_svar = html(client, f"/begaran/{beg}").select_one("#svar-text").get_text()
        assert t_svar.startswith("Hej") and "registerutdrag" in t_svar and "artikel 15" in t_svar
        assert "Integritetsskyddsmyndigheten" in t_svar and "dataskyddsombud" in t_svar
        assert satt in t_svar and f"Handlingar med uppgifter om dig: {beskr}" in t_svar
        for tf in ("handlingarna du begärde", "Handlingarna:", "inte visa legitimation", "berätta vem du är", "{{"):
            assert tf not in t_svar, (form, tf)
    c.close()

    # Vanlig TF-begäran (id 1) får fortfarande TF-beslutet.
    r_tf = _fatta_json(client, 1, "UTLAMNANDE", fil_ids=_filer(db, 1))
    assert r_tf.status_code == 200
    t_tf = _beslut_pdf(client, r_tf.json()["beslut_id"])
    assert "i sin helhet" in t_tf and "artikel 15" not in t_tf


def test_g25_delvis_registerutdrag_och_g26_vantar_pa_dig(env):
    """G25 delvis avslag på registerutdrag + G26 efter beslutet säger sidan rätt om Väntar på dig för BF vs ADMIN."""
    client, db = env
    beg = _gdpr_begaran(db)
    r = _fatta_json(client, beg, "DELVIS_AVSLAG", fil_ids=_filer(db, beg), lagrum=["OSL 23:2 st.2"],
                    motivering="Uppgifter om en annan elev kan skada eleven.")
    assert r.status_code == 200
    t = _beslut_pdf(client, r.json()["beslut_id"])
    assert "utom de uppgifter som har maskerats" in t and "23 kap. 2 §" in t and "5 kap. 1 §" in t
    assert "Om du inte är nöjd med beslutet" in t and "Integritetsskyddsmyndigheten" in t

    # G26: på begäran 1 ser BF "borta från Väntar på dig", medan ADMIN har den kvar på sin lista.
    bid = sqlite3.connect(db).execute(
        "SELECT b.id FROM begaran b WHERE b.status = 'NY' AND b.tilldelad_id IS NULL "
        "AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) ORDER BY b.id").fetchone()[0]
    logga_in(client, "BESLUTSFATTARE")
    sida = client.get(f"/beslut/{bid}").text
    el = BeautifulSoup(sida, "html.parser").find(attrs={"hx-post": f"/api/begaran/{bid}/beslut"})
    r_b = htmx_post(client, sida, el, kod=KOD["BESLUTSFATTARE"][1])
    assert r_b.status_code == 200
    text = html(client, r_b.headers["HX-Redirect"]).get_text(" ", strip=True)
    assert "borta från Väntar på dig" in text and "står kvar under Väntar på dig" not in text
    assert f"/begaran/{bid}" not in html(client, "/").select_one("#att-gora").decode()
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert "står kvar under Väntar på dig" in html(client, f"/begaran/{bid}").select_one(".fortsatt-senare").get_text()
    assert html(client, "/").select_one(f'#att-gora a[href="/begaran/{bid}"]')
