"""Rektorn och huvudmannen får notiser bara när lagen kräver det, och alltid vid larm (användaren 2026-10-25).
Inkluderar även rektorns steg Anmäl till huvudman, AI-utredning vid mottagande (2026-10-24) och automatiskt
godkännande av formulärshandlingar (2026-10-28).

Skollagen 6 kap. 10 § från 1 augusti 2026 (prop. 2025/26:196): personalen informerar rektorn om allvarlig eller upprepad
kränkning mellan elever och om all kränkning från personalen; rektorn anmäler den till huvudmannen.
Allt via HTTP (AGENTS.md T1), utom mejlkrokens MCP-verktyg, som inte har någon HTTP-väg."""
import asyncio
import json
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401
from test_eht import byt  # noqa: E402,F401
from test_eht_anmal import FORMULAR, _skicka, falsk_ai, nollstall  # noqa: E402,F401
from test_eht_formular import INFORMERA, nytt_krankningsarende, sida, skicka, uppgift  # noqa: E402
from test_eht_rektor_notis import _rektorns, mejl  # noqa: E402,F401

HUVUDMAN = {"datum": "2026-10-20", "allvar": "Upprepad kränkning", "sammanfattning": "Eleven blev hånad.",
            "utredning_startad": "Ja"}


def _ny(client, **extra):
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7", **extra},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    return r.json()["id"]


def _ruta(client, aid):
    return BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").select_one("#huvudman-ruta")


def _anmal_steg(db, aid):
    return rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN'", (aid,))


def _ai_klassar(db, hid):
    from diarium.db import connect
    from diarium.service import klassa
    c = connect(db)
    try:
        klassa(c, hid, "inkommen_handling", "FORE_2027", "3.3", "UPPRATTAD", "2026-10-20", "", "", "AI-stödets rubrik",
               aktor=("AI", "AI"))
    finally:
        c.close()


def _att_granska(client):
    return BeautifulSoup(client.get("/").text, "html.parser").find(id="granska-kort")


def test_registreringen_och_notis_efter_lagkrav(env, mejl):
    """Allvarsval vid registrering, migrering av äldre stegnamn, och notis först när lagen kräver det."""
    from diarium.db import connect, init_db
    client, db = env
    logga_in(client, "EHT")
    # Registreringsformuläret frågar vad kränkningen gäller och avvisar ogiltigt val.
    ny = BeautifulSoup(client.get("/eht").text, "html.parser").select_one("#ny form")
    rad = ny.select_one("[data-bara-typ=KRANKNING]")
    assert rad and rad.has_attr("hidden"), "syns bara när typen är kränkning (app.js)"
    assert [o.get_text() for o in rad.select("select[name=allvar] option") if o.get("value") != ""][:2] == \
        ["Eleven upplever sig kränkt", "Allvarlig kränkning"]
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7", "allvar": "Påhittat"},
                    headers=cid(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "allvar"

    # Utan svar står det att det inte är sagt, och äldre stegnamn byts vid init_db.
    aid_oklar = _ny(client)
    assert _rektorns(db, mejl) == [] and _anmal_steg(db, aid_oklar) == 0
    assert _ruta(client, aid_oklar).select_one("#huvudman-oklart")
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET text = 'Informera rektorn (skollagen 6 kap. 10 §)' WHERE arende_id = ? "
                  "AND mall = 'INFORMERA_REKTOR'", (aid_oklar,))
    c = connect(db)
    init_db(c)
    c.close()
    assert rader(db, "SELECT text FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid_oklar,)) == \
        "Dokumentera vad som hände"
    logga_in(client, "BESLUTSFATTARE")
    assert not _ruta(client, aid_oklar).select_one("#huvudman-skicka"), "inget att skicka förrän det står vad den gäller"

    # Inte allvarlig vid registreringen → ingen notis än; Dokumentera visar upprepad → notis och steg kommer.
    logga_in(client, "EHT")
    aid = _ny(client, allvar="Eleven upplever sig kränkt")
    assert _rektorns(db, mejl) == [], "en kränkning som inte är allvarlig eller upprepad: ingen notis"
    assert _anmal_steg(db, aid) == 0, "och inget steg Anmäl till huvudmannen"
    assert _ruta(client, aid).select_one("#huvudman-behovs-inte")
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    assert [m[1] for m in _rektorns(db, mejl)] == ["En kränkning har anmälts"]
    assert _anmal_steg(db, aid) == 1
    assert rader(db, "SELECT ansvarig FROM arende_uppgift WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN'", (aid,)) == \
        id_for_roll(db, "BESLUTSFATTARE")
    assert _ruta(client, aid).select_one("#huvudman-vantar")
    logga_in(client, "BESLUTSFATTARE")
    assert _ruta(client, aid).select_one("#huvudman-skicka")
    assert "Anmäl till huvudman" in BeautifulSoup(client.get("/").text, "html.parser").select_one(f"#fas-ovrigt #kort-{aid}").get_text()  # NS9, beslut av användaren 2026-12-22

    # Kränkning av personal ger alltid notis och anmälningssteg.
    mejl.clear()
    logga_in(client, "EHT")
    aid_pers = _ny(client, allvar="Kränkning av någon i personalen")
    assert [m[1] for m in _rektorns(db, mejl)] == ["En kränkning har anmälts"]
    assert _anmal_steg(db, aid_pers) == 1


def test_larm_webb_och_mejl_notiser(env, monkeypatch, mejl):
    """Webbanmälan utan allvar ger ingen notis; manuellt larm ger larmnotis; larmat mejl ger rektorsnotis utan huvudmansanmälan."""
    from diarium import mcp_server
    from diarium.api import get_store
    from diarium.db import connect
    from diarium.intake import ingest
    client, db = env
    # 1. Webbanmälan som inte är allvarlig: ingen notis och inget anmälningssteg.
    falsk_ai(monkeypatch, formular={**FORMULAR, "allvar": "Eleven upplever sig kränkt"})
    aid_webb = _skicka(client, db)
    assert rader(db, "SELECT typ FROM arende WHERE id = ?", (aid_webb,)) == "KRANKNING"
    assert _rektorns(db, mejl) == []
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid_webb}/ta", headers=cid(client)).status_code == 200
    assert _anmal_steg(db, aid_webb) == 0

    # 2. Larm vid registreringen: rektorn får larmets notis (inte två), och anmälan till huvudmannen behövs.
    aid_larm = _ny(client, allvar="Eleven upplever sig kränkt", larm="Våld, hot eller brott")
    rek = _rektorns(db, mejl)
    assert [m[1] for m in rek] == ["Larm: en kränkning har anmälts"], rek
    assert _anmal_steg(db, aid_larm) == 1
    rektor = id_for_roll(db, "BESLUTSFATTARE")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND skal IN ('eht_larm', 'eht_krankning')",
                 (rektor,)) == 1
    ruta = _ruta(client, aid_larm)
    assert ruta.select_one("#larm-markering") and ruta.select_one("#huvudman-vantar")

    # 3. Larmat mejl om kränkning ger rektorn notisen men skapar ingen huvudmansanmälan.
    mejl.clear()
    fore_hm = sqlite3.connect(db).execute("SELECT COUNT(*) FROM huvudman_anmalan").fetchone()[0]
    monkeypatch.setenv("DIARIUM_DB", db)
    hid = ingest(connect(db), get_store(), "Hej! En elev i 7A blev knuffad på rasten. /Maja".encode(), "mejl.txt", "text/plain")
    svar = mcp_server.tool_handling_klassa(
        id=hid, avsikt="inkommen_handling", allman_status="ALLMAN", process_kod="3.3", riktning="INKOMMEN",
        datum="2026-10-21T08:14:00+02:00", avsandare="Mentor", mottagare="Skolan",
        beskrivning="Mejl om kränkande behandling av elev", larm="krankning")
    assert svar["elevarende_id"]
    assert [m[1] for m in _rektorns(db, mejl)] == ["En kränkning har anmälts"]
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM huvudman_anmalan").fetchone()[0] == fore_hm, \
        "AI-stödets larm är inget larm till huvudmannen; det väljer en människa vid registreringen"


def test_steget_forsvinner_eller_star_kvar_vid_utkast(env, mejl):
    """Steget Anmäl till huvudmannen försvinner om lagen inte kräver det, men står kvar om rektorn börjat på ett utkast."""
    client, db = env
    logga_in(client, "EHT")
    aid = _ny(client, allvar="Upprepad kränkning")
    assert _anmal_steg(db, aid) == 1
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"),
                  {**INFORMERA, "allvar": "Eleven upplever sig kränkt"}).status_code == 200
    assert _anmal_steg(db, aid) == 0, "steget är borta"
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert "Anmäl till huvudmannen" not in s.select_one("#uppgifter").get_text()
    assert s.select_one("#huvudman-behovs-inte")
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende_uppgift' AND atgard = 'DELETE'") == 1
    logga_in(client, "BESLUTSFATTARE")
    assert "Anmäl till huvudman" not in BeautifulSoup(client.get("/").text, "html.parser").select_one("#att-gora").get_text()

    # Om rektorn har påbörjat ett äldre mänskligt utkast tas steget inte bort.
    logga_in(client, "EHT")
    aid2 = _ny(client, allvar="Allvarlig kränkning")
    steg = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN'", (aid2,))
    byt_utkast = '{"utkast": {"sammanfattning": "Påbörjad"}, "utkast_av": "ANVANDARE"}'
    logga_in(client, "BESLUTSFATTARE")
    # Ändrat medvetet (2026-11-24, T2, P3-SLIM-04): gamla 5-fältsformuläret ger 409, men skyddet i ta_bort_onodig_anmalan ska hålla.
    assert client.post(f"/api/eht/arenden/{aid2}/uppgifter/{steg}", data={"utkast": "1", "sammanfattning": "Påbörjad"},
                       headers=cid(client)).status_code == 409
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET data = ? WHERE id = ?", (byt_utkast, steg))
    logga_in(client, "EHT")
    assert skicka(client, aid2, uppgift(db, aid2, "INFORMERA_REKTOR"),
                  {**INFORMERA, "allvar": "Eleven upplever sig kränkt"}).status_code == 200
    assert _anmal_steg(db, aid2) == 1, "rektorn hade börjat skriva: steget tas inte bort under hen"


def test_bara_rektorn_skickar_anmalan_till_huvudmannen(env):
    """Rektorns steg: EHT ser badge och får 403 på POST/AI; rektorn anmäler via 1-klicksvägen."""
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "ANMAL_HUVUDMAN")
    vag = f"/api/eht/arenden/{aid}/uppgifter/{uid}"
    tabell = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="eht-uppgifter")
    rad = next(r for r in tabell.select("tbody tr") if "Anmäl till huvudman (" in r.get_text())
    assert rad.select_one(".badge").get_text(strip=True) == "Rektorn gör den" and not rad.select_one("a.knapp")
    r_get = client.get(f"/eht/arenden/{aid}/uppgifter/{uid}", follow_redirects=False)
    assert r_get.status_code == 303 and r_get.headers["location"].endswith("#huvudman-ruta")
    for data in (HUVUDMAN, {**HUVUDMAN, "utkast": "1"}):
        r = client.post(vag, data=data, headers=cid(client))
        assert r.status_code == 403 and "rektorn" in r.json()["detail"]
    assert client.post(vag + "/ai", headers=cid(client)).status_code == 403
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is None
    byt(client, "BESLUTSFATTARE")
    assert client.get(f"/eht/arenden/{aid}/uppgifter/{uid}", follow_redirects=False).status_code == 303
    assert client.post(vag, data=HUVUDMAN, headers=cid(client)).status_code == 409
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 200
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is not None


def test_utredningen_fylls_i_direkt_och_skriver_inte_over_utkast(env, monkeypatch):
    """AI fyller i utredningen och första formuläret när en webbanmälan tas, men skriver aldrig över ett mänskligt utkast."""
    from diarium import agent, eht_ai
    client, db = env
    anrop = []
    falsk_ai(monkeypatch, anrop=anrop)
    aid = _skicka(client, db)
    logga_in(client, "EHT")
    fore = len(anrop)
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    utred = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'UTRED'", (aid,))
    data = json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (utred,)))
    assert data["utkast_av"] == "AI" and data["utkast"]["vad"], "Vad har hänt är ifyllt"
    assert not any(r.get("fraga") for r in data["utkast"].get("fragor") or []), "inga frågor förrän man väljer dem"
    scheman = [set(s["properties"]) for typ, s, _ in anrop[fore:] if typ == "formular"]
    assert scheman[0] == {"samtal", "plats", "former", "grund", "vad", "bedomning", "motivering"}, "utredningen först"
    forsta = rader(db, "SELECT MIN(id) FROM arende_uppgift WHERE arende_id = ?", (aid,))
    assert json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (forsta,)))["utkast_av"] == "AI"
    assert "AI-stödet har fyllt i ett förslag" in sida(client, aid, utred).get_text()

    # Ett utkast som människan sparat skrivs inte över av fyll_arende.
    aid2 = nytt_krankningsarende(client)
    uid2 = uppgift(db, aid2, "UTRED")
    assert client.post(f"/api/eht/arenden/{aid2}/uppgifter/{uid2}", data={"vad": "Min egen text.", "utkast": "1"},
                       headers=cid(client)).status_code == 204

    async def ask_llm(prompt, system, schema, tank=False):
        return {"vad": "AI-text.", "bedomning": "", "motivering": "", "plats": "", "former": [], "grund": ""}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    monkeypatch.setenv("DIARIUM_DB", db)
    asyncio.run(eht_ai.fyll_arende(aid2))
    assert json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (uid2,)))["utkast"]["vad"] == "Min egen text."


def test_formularets_handling_godkanns_automatiskt_men_inte_anmalan(env, monkeypatch):
    """Formulärshandlingar i elevärende auto-godkänns även med auto_godkann av; webbanmälan granskas av människa."""
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "INFORMERA_REKTOR")
    assert skicka(client, aid, uid, INFORMERA).status_code in (200, 204)
    hid = json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (uid,)))["handling_id"]
    assert rader(db, "SELECT COUNT(*) FROM installning WHERE nyckel = 'auto_godkann' AND varde = 'pa'") == 0, "inställningen är av"
    logga_in(client, "ADMIN")
    assert _att_granska(client).find("a", href=f"/handlingar/{hid}"), "innan AI-stödet har klassat den väntar den"
    _ai_klassar(db, hid)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    h = c.execute("SELECT granskad_av, auto_godkand_at, beskrivning FROM handling WHERE id = ?", (hid,)).fetchone()
    assert h["granskad_av"] == "AI-stödet (automatiskt)" and h["auto_godkand_at"]
    assert h["beskrivning"] == "Dokumentation av kränkande behandling", "AI-stödet skriver inte över formulärets rubrik"
    orsak = c.execute("SELECT orsak FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND efter LIKE '%automatiskt%'",
                      (str(hid),)).fetchone()[0]
    c.close()
    assert "Formulär i elevärende" in orsak
    assert not _att_granska(client).find("a", href=f"/handlingar/{hid}")

    # Anmälan på webben granskas som förut av en människa.
    falsk_ai(monkeypatch)
    aid_webb = _skicka(client, db)
    hid_webb = rader(db, "SELECT id FROM handling WHERE arende_id = ?", (aid_webb,))
    _ai_klassar(db, hid_webb)
    assert rader(db, "SELECT granskad_av FROM handling WHERE id = ?", (hid_webb,)) is None, "anmälan på webben granskas av en människa"
    assert _att_granska(client).find("a", href=f"/handlingar/{hid_webb}")
