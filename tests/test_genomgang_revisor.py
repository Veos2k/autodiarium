"""Genomgången 2026-12-05 (docs/plan/2026-12-05_genomgang_fel.md): fel som revisorn (Rut) hittade, G13–G17.
Regel: revisorn ser bara det maskade diariet och loggen, och inget av AI-stödets arbete."""
import csv
import io
import json
import sqlite3

from bs4 import BeautifulSoup

from diarium import service
from test_ui_flows import env, logga_in, rader  # noqa: F401


def _conn(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def _loggrader(client):
    r = client.get("/api/logg/export")
    assert r.status_code == 200
    return r.text, list(csv.DictReader(io.StringIO(r.text.lstrip("\ufeff")), delimiter=";"))


def test_g13_loggexporten_visar_inget_ai_arbete(env):
    """G13: AI-stödets kommentar, sökord, felmeddelande och taggar stod i klartext i revisorns loggexport."""
    client, db = env
    c = _conn(db)
    bh = c.execute("SELECT bh.begaran_id, bh.handling_id FROM begaran_handling bh JOIN begaran b ON b.id = bh.begaran_id "
                   "WHERE b.status = 'NY' ORDER BY bh.begaran_id LIMIT 1").fetchone()
    bid, hid = bh["begaran_id"], bh["handling_id"]
    tagg = c.execute("SELECT slug FROM tagg WHERE godkand = 1 AND aktiv = 1 AND slug IS NOT NULL ORDER BY id LIMIT 1").fetchone()[0]
    # Det AI-stödet gör genom sina verktyg (MCP).
    service.begaran_handling_granskad(c, bid, hid, "NEJ", kommentar="Handlingen gäller kränkning av en elev i årskurs 8.")
    service.begaran_ai_klar(c, bid, sokord=["utredning kränkande behandling 4B"], fel="Kunde inte läsa bilagan om 4B",
                            ai_sokplatser="diariets uppgifter och i dokumentens text")
    service.tagg_satt(c, hid, [tagg], aktor=("AI", None))
    c.close()

    logga_in(client, "REVISOR")
    text, rows = _loggrader(client)
    for hemligt in ("årskurs 8", "kränkande behandling 4B", "bilagan om 4B", "dokumentens text"):
        assert hemligt not in text, hemligt
    begaran_rader = [json.loads(r["efter"]) for r in rows if r["tabell"] == "begaran" and r["rad_id"] == str(bid)
                     and r["efter"].startswith("{")]
    granskad = [e for e in begaran_rader if "ai_kommentar" in e][-1]
    assert granskad["ai_kommentar"] == "ändrad" and granskad["handling_id"] == hid
    klar = [e for e in begaran_rader if "sokord" in e][-1]
    assert klar["sokord"] == "ändrad" and klar["fel"] == "ändrad" and klar["ai_sokplatser"] == "ändrad"
    taggrad = [json.loads(r["efter"]) for r in rows if r["tabell"] == "handling" and r["rad_id"] == str(hid)
               and r["kanal"] == "tagg_satt"]
    assert taggrad and all(e["taggar"] == "ändrad" for e in taggrad)


def test_g14_dold_avsandare_pa_begaran_blir_dold_mottagare_pa_svaret(env):
    """G14: den som begärde syntes som mottagare på svaret, fast hen var dold på begäran. Svaret fick "mottagare" dold
    när det skapades, men AI-stödets sekretessprövning av svaret tog sedan bort den."""
    from test_flode import _post
    from test_ui_flows import KOD, htmx_post
    client, db = env
    bid = rader(db, "SELECT MIN(b.id) FROM begaran b JOIN handling k ON k.id = b.kalla_handling_id WHERE b.status = 'NY' "
                    "AND k.sekretess_falt LIKE '%avsandare%' AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")
    assert bid
    sokande = rader(db, f"SELECT sokande FROM begaran WHERE id = {bid}")
    assert sokande
    logga_in(client, "BESLUTSFATTARE")
    html = client.get(f"/beslut/{bid}").text
    el = BeautifulSoup(html, "html.parser").find(attrs={"hx-post": f"/api/begaran/{bid}/beslut"})
    # Sekretess: beslutsfattaren väljer att handlingarna hämtas mot legitimation (som i demon).
    val = (el if el.name == "form" else el.find_parent("form")).find("select", attrs={"name": "onskad_form"})
    for o in val.find_all("option"):
        if o.get("value") == "HAMTAS":
            o["selected"] = "selected"
        else:
            o.attrs.pop("selected", None)
    r = htmx_post(client, html, el, kod=KOD["BESLUTSFATTARE"][1])
    assert r.status_code == 200, r.text
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r = _post(client, f"/api/begaran/{bid}/skicka", {"text": "Hej! Här är svaret på din begäran."})
    assert r.status_code == 200, r.text
    svar = rader(db, f"SELECT svar_handling_id FROM begaran WHERE id = {bid}")
    assert json.loads(rader(db, f"SELECT sekretess_falt FROM handling WHERE id = {svar}")) == ["mottagare"]
    # AI-stödets prövning av det nya svaret hittar ingen uppgift att dölja (som i demon, logg 849).
    c = _conn(db)
    service.sekretess_forslag_spara(c, svar, ["OSL 23:2 st.2"], [], "Osäkert om personen går att identifiera.",
                                    ("AI", None))
    c.close()
    client.cookies.clear()
    logga_in(client, "REVISOR")
    sida = client.get(f"/handlingar/{svar}")
    assert sida.status_code == 200
    assert sokande not in sida.text and "dold" in sida.text
    sok = client.get("/sok")
    assert sok.status_code == 200 and sokande not in sok.text


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def _granskning_item(client, hid, process):
    """Stickprovet med alla handlingar i processen; returnerar avsnittet för handlingen hid."""
    bas = f"/granskning?fran=2020-01-01&till=2030-12-31&antal=1000&seed=5&process={process}"
    s = BeautifulSoup(client.get(bas).text, "html.parser")
    for i in range(1, len(s.select("#stickprov-lista tbody tr")) + 1):
        item = BeautifulSoup(client.get(f"{bas}&nr={i}").text, "html.parser").select_one("section.granskning-item")
        if item.select_one(f"input[name=handling_id][value='{hid}']"):
            return item
    raise AssertionError("handlingen finns inte i stickprovet")


def test_g15_registrerad_efter_raknas_i_arbetsdagar(env):
    """G15: brickan "Registrerad … efter" räknade 24-timmarsblock och blandade UTC och svensk tid. Normen är samma
    eller nästa arbetsdag, så brickan räknar arbetsdagar i svensk tid."""
    import fitz
    from datetime import date, timedelta
    client, db = env
    logga_in(client, "ADMIN")
    d = fitz.open(); d.new_page().insert_text((72, 72), "Brev om skolskjuts")
    hid = client.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "BREV"},
                      files=[("filer", ("b.pdf", d.tobytes(), "application/pdf"))], headers=_h(client)).json()["nya"][0]
    idag = service.stockholm_now().date()
    kom = idag - timedelta(days=7)
    r = client.post(f"/api/handlingar/{hid}?godkann=1", headers=_h(client), follow_redirects=False, data={
        "beskrivning": "Brev om skolskjuts", "process_kod": "3.5", "avsandare": "Leverantören AB", "mottagare": "Skolan",
        "riktning": "INKOMMEN", "allman_status": "ALLMAN", "kanal": "BREV", "datum": f"{kom.isoformat()}T10:00"})
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT granskad_av FROM handling WHERE id = {hid}")
    client.cookies.clear()
    logga_in(client, "REVISOR")
    item = _granskning_item(client, hid, "3.5")
    rad = next(tr for tr in item.select("tr") if tr.th and tr.th.get_text(strip=True) == "Registrerad")
    arbetsdagar = sum(1 for i in range(1, 8) if service.ar_arbetsdag(kom + timedelta(days=i)))
    assert f"{arbetsdagar} arbetsdagar efter" in rad.get_text(" ", strip=True), rad.get_text(" ", strip=True)


def test_g16_tom_bedomning_sparas_inte(env):
    """G16: Spara bedömningen utan något val sparades som "Bedömd"."""
    client, db = env
    logga_in(client, "REVISOR")
    form = BeautifulSoup(client.get("/granskning?antal=3&seed=7").text, "html.parser").select_one("form.granskning-checklista")
    falt = {i["name"]: i.get("value", "") for i in form.select("input[type=hidden]")}
    hx = {**_h(client), "HX-Request": "true"}
    r = client.post("/granskning/spara", data={**falt, "kommentar": ""}, headers=hx, follow_redirects=False)
    assert r.status_code == 400 and "minst en kontroll" in r.text and r.headers["X-Fel-Falt"] == "check_1"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'BEDOMNING'") == 0
    sida = BeautifulSoup(client.get("/granskning?antal=3&seed=7&nr=1").text, "html.parser")
    assert "Bedömd" not in sida.select_one("#stickprov-lista tbody").get_text(" ", strip=True)
    # Ett val räcker.
    r = client.post("/granskning/spara", data={**falt, "check_3": "Avvikelse", "kommentar": ""}, headers=hx,
                    follow_redirects=False)
    assert r.status_code == 204, r.text
    # Negativt (T3): registratorn får inte spara en bedömning.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r = client.post("/granskning/spara", data={**falt, "check_1": "OK"}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 403


def test_g17_rapporten_har_senaste_bedomningen_per_handling(env):
    """G17: en ny bedömning av samma handling gav en rad till i granskningsrapporten och i räkningen på Idag."""
    client, db = env
    logga_in(client, "REVISOR")
    form = BeautifulSoup(client.get("/granskning?antal=3&seed=7").text, "html.parser").select_one("form.granskning-checklista")
    falt = {i["name"]: i.get("value", "") for i in form.select("input[type=hidden]")}
    # Rapporten har samma nummer som Sök, med ärendets nummer (G47, rut-sam-U5); förut bara löpnumret.
    lopnr = service.diarienummer(*_conn(db).execute(
        "SELECT h.lopnr, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = ?",
        (falt["handling_id"],)).fetchone())
    hx = {**_h(client), "HX-Request": "true"}
    for val, kommentar in (("OK", "Första"), ("Avvikelse", "Andra")):
        r = client.post("/granskning/spara", data={**falt, "check_1": val, "kommentar": kommentar}, headers=hx,
                        follow_redirects=False)
        assert r.status_code == 204, r.text
    rapport = client.get("/granskning/export?seed=7").text.lstrip("\ufeff")
    rader_ = [r for r in csv.reader(io.StringIO(rapport), delimiter=";")][1:]
    assert len(rader_) == 1, rader_
    assert rader_[0][0] == lopnr and rader_[0][1] == "Avvikelse" and "Andra" in rader_[0]
    idag = BeautifulSoup(client.get("/").text, "html.parser").get_text(" ", strip=True)
    assert "Stickprovsbedömningar i år: 1 " in idag
