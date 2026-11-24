"""Rektorn och huvudmannen får notiser bara när lagen kräver det, och alltid vid larm (användaren 2026-10-25: "Ja,
enbart när lagen kräver det behöver rektorn få en notis. Om detsamma gäller för huvudmannen så ska huvudmannen också
bara få dessa särskilda notiser. Både rektor och huvudman ska få dem om Larm har markerats vid registreringen.").

Skollagen 6 kap. 10 § från 1 augusti 2026 (prop. 2025/26:196): personalen informerar rektorn om allvarlig eller upprepad
kränkning mellan elever och om all kränkning från personalen; rektorn anmäler den till huvudmannen.
Allt via HTTP (AGENTS.md T1), utom mejlkrokens MCP-verktyg, som inte har någon HTTP-väg."""
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401
from test_eht_anmal import FORMULAR, _skicka, falsk_ai  # noqa: E402
from test_eht_formular import INFORMERA, skicka, uppgift  # noqa: E402
from test_eht_rektor_notis import _rektorns, mejl  # noqa: E402,F401


def _ny(client, **extra):
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7", **extra},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    return r.json()["id"]


def _ruta(client, aid):
    return BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").select_one("#huvudman-ruta")


def _anmal_steg(db, aid):
    return rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN'", (aid,))


def test_registreringen_fragar_vad_krankningen_galler(env):
    client, db = env
    logga_in(client, "EHT")
    ny = BeautifulSoup(client.get("/eht").text, "html.parser").select_one("#ny form")
    rad = ny.select_one("[data-bara-typ=KRANKNING]")
    assert rad and rad.has_attr("hidden"), "syns bara när typen är kränkning (app.js)"
    assert [o.get_text() for o in rad.select("select[name=allvar] option") if o.get("value") != ""][:2] == \
        ["Eleven upplever sig kränkt", "Allvarlig kränkning"]
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7", "allvar": "Påhittat"},
                    headers=cid(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "allvar"


def test_ingen_notis_nar_lagen_inte_kraver_det_men_val_senare(env, mejl):
    client, db = env
    logga_in(client, "EHT")
    aid = _ny(client, allvar="Eleven upplever sig kränkt")
    assert _rektorns(db, mejl) == [], "en kränkning som inte är allvarlig eller upprepad: ingen notis"
    assert _anmal_steg(db, aid) == 0, "och inget steg Anmäl till huvudmannen"
    assert _ruta(client, aid).select_one("#huvudman-behovs-inte")
    # Dokumentera vad som hände visar att den är upprepad: nu får rektorn notisen, och steget kommer.
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    assert [m[1] for m in _rektorns(db, mejl)] == ["En kränkning har anmälts"]
    assert _anmal_steg(db, aid) == 1
    assert rader(db, "SELECT ansvarig FROM arende_uppgift WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN'", (aid,)) == \
        id_for_roll(db, "BESLUTSFATTARE")
    assert _ruta(client, aid).select_one("#huvudman-vantar")
    logga_in(client, "BESLUTSFATTARE")
    assert _ruta(client, aid).select_one("#huvudman-skicka")
    assert "1 kränkning att anmäla" in BeautifulSoup(client.get("/").text, "html.parser").select_one("#huvudman-kort").get_text()


def test_kraenkning_av_personal_ger_alltid_notis(env, mejl):
    client, db = env
    logga_in(client, "EHT")
    aid = _ny(client, allvar="Kränkning av någon i personalen")
    assert [m[1] for m in _rektorns(db, mejl)] == ["En kränkning har anmälts"]
    assert _anmal_steg(db, aid) == 1


def test_utan_svar_star_det_att_det_inte_ar_sagt(env, mejl):
    client, db = env
    logga_in(client, "EHT")
    aid = _ny(client)
    assert _rektorns(db, mejl) == [] and _anmal_steg(db, aid) == 0
    assert _ruta(client, aid).select_one("#huvudman-oklart")
    logga_in(client, "BESLUTSFATTARE")
    assert not _ruta(client, aid).select_one("#huvudman-skicka"), "inget att skicka förrän det står vad den gäller"


def test_anmal_pa_webben_som_inte_ar_allvarlig_ger_ingen_notis(env, monkeypatch, mejl):
    client, db = env
    falsk_ai(monkeypatch, formular={**FORMULAR, "allvar": "Eleven upplever sig kränkt"})
    aid = _skicka(client, db)
    assert rader(db, "SELECT typ FROM arende WHERE id = ?", (aid,)) == "KRANKNING"
    assert _rektorns(db, mejl) == []
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    assert _anmal_steg(db, aid) == 0


def test_larm_ger_notis_och_steget_aven_utan_allvar(env, mejl):
    """Ett larm vid registreringen: rektorn får larmets notis (inte två), och anmälan till huvudmannen behövs."""
    client, db = env
    logga_in(client, "EHT")
    aid = _ny(client, allvar="Eleven upplever sig kränkt", larm="Våld, hot eller brott")
    rek = _rektorns(db, mejl)
    assert [m[1] for m in rek] == ["Larm: en kränkning har anmälts"], rek
    assert _anmal_steg(db, aid) == 1
    rektor = id_for_roll(db, "BESLUTSFATTARE")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND skal IN ('eht_larm', 'eht_krankning')",
                 (rektor,)) == 1
    ruta = _ruta(client, aid)
    assert ruta.select_one("#larm-markering") and ruta.select_one("#huvudman-vantar")


def test_larmat_mejl_om_krankning_ger_rektorn_notisen(env, monkeypatch, mejl):
    """Användarens svar 7 (2026-10-25): en kränkning som skapas från ett larmat mejl ger rektorn notisen."""
    from diarium import mcp_server
    from diarium.api import get_store
    from diarium.db import connect
    from diarium.intake import ingest
    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    hid = ingest(connect(db), get_store(), "Hej! En elev i 7A blev knuffad på rasten. /Maja".encode(), "mejl.txt", "text/plain")
    svar = mcp_server.tool_handling_klassa(
        id=hid, avsikt="inkommen_handling", allman_status="ALLMAN", process_kod="3.3", riktning="INKOMMEN",
        datum="2026-10-21T08:14:00+02:00", avsandare="Mentor", mottagare="Skolan",
        beskrivning="Mejl om kränkande behandling av elev", larm="krankning")
    assert svar["elevarende_id"]
    assert [m[1] for m in _rektorns(db, mejl)] == ["En kränkning har anmälts"]
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM huvudman_anmalan").fetchone()[0] == 0, \
        "AI-stödets larm är inget larm till huvudmannen; det väljer en människa vid registreringen"


def test_steget_forsvinner_nar_lagen_inte_kraver_anmalan(env, mejl):
    """Användaren 2026-10-25: "När ett ärende inte behöver anmälas till huvudmannen eller rektorn så ska det alternativet
    försvinna från listan med uppgifter." Registrerad som upprepad, men Dokumentera visar att den inte är det."""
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
    kort = BeautifulSoup(client.get("/").text, "html.parser").select_one("#huvudman-kort")
    assert kort is None or "Inget att anmäla just nu" in kort.get_text()


def test_steget_star_kvar_om_rektorn_har_borjat_pa_anmalan(env, mejl):
    client, db = env
    logga_in(client, "EHT")
    aid = _ny(client, allvar="Allvarlig kränkning")
    steg = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN'", (aid,))
    byt_utkast = '{"utkast": {"sammanfattning": "Påbörjad"}, "utkast_av": "ANVANDARE"}'
    logga_in(client, "BESLUTSFATTARE")
    # Ändrat medvetet (2026-11-24, T2, P3-SLIM-04): det äldre 5-fältsformuläret för ANMAL_HUVUDMAN är avvecklat (POST ger 409),
    # men skyddet mot att radera ett påbörjat mänskligt utkast i ta_bort_onodig_anmalan ska fortfarande hålla för äldre utkast.
    assert client.post(f"/api/eht/arenden/{aid}/uppgifter/{steg}", data={"utkast": "1", "sammanfattning": "Påbörjad"},
                       headers=cid(client)).status_code == 409
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET data = ? WHERE id = ?", (byt_utkast, steg))
    logga_in(client, "EHT")
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"),
                  {**INFORMERA, "allvar": "Eleven upplever sig kränkt"}).status_code == 200
    assert _anmal_steg(db, aid) == 1, "rektorn hade börjat skriva: steget tas inte bort under hen"


def test_aldre_steg_informera_rektorn_far_nytt_namn(env):
    """Steget hette Informera rektorn till 2026-10-24, men det skickar inget till rektorn."""
    client, db = env
    logga_in(client, "EHT")
    aid = _ny(client)
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET text = 'Informera rektorn (skollagen 6 kap. 10 §)' WHERE arende_id = ? "
                  "AND mall = 'INFORMERA_REKTOR'", (aid,))
    from diarium.db import connect, init_db
    c = connect(db)
    init_db(c)  # som när servern startar
    c.close()
    assert rader(db, "SELECT text FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,)) == \
        "Dokumentera vad som hände"
