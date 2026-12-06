"""Anmälarens uppföljning (eht_komplettera.py, användaren 2026-10-26): anmälan säger alltid om kränkningen har
upphört. Har den det behövs inget steg Följ upp. Annars väljer anmälaren en dag; kvittot har ärendets nummer och en
säker länk, anmälaren får en påminnelse dagen före och dagen efter, och svaret förifyller steget Följ upp.

Allt via HTTP (AGENTS.md T1) utom agentens påminnelser (paminn), med fel roll (T3), avgränsat till sin del av sidan
(T4). AI-stödet och e-posten är falska.
"""
import os
import re
import sqlite3
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht_anmal import ANMALAN, _skicka, falsk_ai, nollstall  # noqa: E402,F401
from test_eht_formular import stegen_fore_gjorda  # noqa: E402
from anmal_hjalp import skicka_anmalan  # noqa: E402

# Ändrat medvetet (genomgång 2026-12-05, G2): Följ upp är aldrig före Åtgärder (10 arbetsdagar), så anmälarens dag
# ligger efter den. Förut 10 dagar, som nu flyttas till Åtgärdernas dag.
DAG = (date.today() + timedelta(days=30)).isoformat()


@pytest.fixture
def mejl(monkeypatch):
    skickat = []
    monkeypatch.setattr("diarium.epost.installd", lambda: True)
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, avsandare=None: skickat.append((till, amne, text)))
    return skickat


def _lankar(mejl):
    return [re.search(r"/komplettera/[\w-]+", m[2]).group(0) for m in mejl if "/komplettera/" in m[2]]


def _ta(client, db, aid):
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    return dict(sqlite3.connect(db).execute("SELECT mall, tidsmal_at FROM arende_uppgift WHERE arende_id = ?", (aid,)).fetchall())


def test_har_det_upphort_behovs_ingen_uppfoljning(env, monkeypatch, mejl):
    client, db = env
    falsk_ai(monkeypatch)
    aid = _skicka(client, db, {**ANMALAN, "lost": "Ja, det har upphört", "uppfoljning": DAG})
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    kvitto = [m for m in mejl if m[1].startswith("Kvitto")]
    assert len(kvitto) == 1 and kvitto[0][0] == "ola.idrott@skola.se" and nr in kvitto[0][1] and nr in kvitto[0][2]
    assert "Vera" not in kvitto[0][2] and "omklädningsrummet" not in kvitto[0][2], "inga namn eller detaljer i mejlet"
    assert not _lankar(mejl) and rader(db, "SELECT COUNT(*) FROM anmal_komplettering") == 0
    steg = _ta(client, db, aid)
    assert "FOLJ_UPP" not in steg and {"INFORMERA_REKTOR", "UTRED", "ATGARDER"} <= set(steg), "inget steg Följ upp"


def test_uppfoljningen_med_lank_svar_och_forifyllt_steg(env, monkeypatch, mejl):
    client, db = env
    falsk_ai(monkeypatch)
    r = skicka_anmalan(client, {**ANMALAN, "uppfoljning": DAG})
    assert r.status_code == 200
    klar = BeautifulSoup(r.text, "html.parser")
    nr = klar.find(id="anmal-nr").get_text()
    assert DAG in klar.find(id="anmal-uppf").get_text() and "ola.idrott@skola.se" in klar.find(id="anmal-kvitto").get_text()
    aid = rader(db, "SELECT id FROM arende WHERE arende_nr = ?", (nr,))
    kvitto = [m for m in mejl if m[1].startswith("Kvitto")][0]
    assert nr in kvitto[2] and DAG in kvitto[2]
    (lank,) = _lankar(mejl)
    k = sqlite3.connect(db).execute("SELECT sort, planerad, status, skapad_av FROM anmal_komplettering").fetchall()
    assert k == [("UPPFOLJNING", DAG, "VANTAR", "SYSTEM")]
    assert lank.rsplit("/", 1)[1] not in rader(db, "SELECT token_hash FROM anmal_komplettering"), "bara kodens hash sparas"
    steg = _ta(client, db, aid)
    assert steg["FOLJ_UPP"] == DAG, "Följ upp är klart senast den dag anmälaren valde"
    # Ärendesidan visar uppföljningen.
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert DAG in s.select_one("#komplettering .anmal-uppf-rad").get_text()
    # Anmälaren svarar utan inloggning: bara frågan, inte anmälan.
    client.cookies.clear()
    r = client.get(lank)
    assert r.status_code == 200 and r.headers["Referrer-Policy"] == "no-referrer"
    form = BeautifulSoup(r.text, "html.parser").find(id="kompl-form")
    assert "Har kränkningen upphört" in form.find("legend").get_text()
    assert [x["value"] for x in form.select("input[name=fungerar]")] == ["Ja, det har slutat", "Delvis", "Nej, det fortsätter"]
    assert "Vaskadotter" not in r.text and "omklädningsrummet" not in r.text
    assert client.post(lank, data={"val": "svara", "fungerar": "Kanske"}).status_code == 400
    r = client.post(lank, data={"val": "svara", "fungerar": "Delvis", "ovrigt": "Det är lugnare, men hon är fortfarande ledsen."})
    assert r.status_code == 200 and "Delvis" in BeautifulSoup(r.text, "html.parser").find(id="kompl-klar").get_text()
    assert client.get(lank).status_code == 404, "länken gäller bara en gång"
    c = sqlite3.connect(db)
    hid = c.execute("SELECT handling_id FROM anmal_komplettering").fetchone()[0]
    # Ändrat medvetet (beslut av användaren 2026-11-23): personalens uppföljning via Personalportalen är UPPRATTAD.
    assert c.execute("SELECT riktning, beskrivning, arende_id, kanal FROM handling WHERE id = ?", (hid,)).fetchone() == (
        "UPPRATTAD", "Uppföljning från anmälaren", aid, "PERSONALPORTAL")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_uppfoljning_svar'") >= 1
    # Steget Följ upp är förifyllt av koden med anmälarens svar.
    logga_in(client, "EHT")
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'FOLJ_UPP'", (aid,))
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}/uppgifter/{uid}").text, "html.parser")
    form = s.find("form", attrs={"hx-post": f"/api/eht/arenden/{aid}/uppgifter/{uid}"})
    assert form.find("select", attrs={"name": "fungerar"}).find("option", selected=True).get_text() == "Delvis"
    assert "fortfarande ledsen" in form.find("textarea", attrs={"name": "eleven"}).get_text()
    # Fel roll: revisorn ser inte elevärendet.
    logga_in(client, "REVISOR")
    assert client.get(f"/eht/arenden/{aid}").status_code in (403, 404)


def test_flera_elever_ger_ett_nummer_i_kvittot(env, monkeypatch, mejl):
    # Ändrat medvetet (användaren 2026-11-02): eleverna står först i samma ärende, utan del; AI-stödet delar upp
    # händelsen efteråt om flera blev utsatta. Anmälaren får ett nummer för sin anmälan.
    client, db = env
    falsk_ai(monkeypatch, formular={"vad": "Hanna Holm knuffade Vera Vaskadotter i korridoren."})
    r = skicka_anmalan(client, {**ANMALAN, "vad": "Hanna Holm knuffade Vera Vaskadotter i korridoren."})
    assert r.status_code == 200
    klar = BeautifulSoup(r.text, "html.parser")
    nummer = klar.find(id="anmal-nr").get_text()
    assert not klar.select(".anmal-nr-fler")
    kvitto = [m for m in mejl if m[1].startswith("Kvitto")][0]
    assert nummer in kvitto[2]


def test_paminnelser_dagen_fore_och_efter(env, monkeypatch, mejl):
    from diarium import eht_komplettera
    from diarium.db import connect
    client, db = env
    falsk_ai(monkeypatch)
    aid = _skicka(client, db, {**ANMALAN, "uppfoljning": DAG})
    (forsta,) = _lankar(mejl)
    tz = ZoneInfo("Europe/Stockholm")
    dag = date.fromisoformat(DAG)
    c = connect(db)
    try:
        assert eht_komplettera.paminn(c, datetime.combine(dag - timedelta(days=3), datetime.min.time(), tz), tvinga=True) == 0
        assert eht_komplettera.paminn(c, datetime.combine(dag - timedelta(days=1), datetime.min.time(), tz), tvinga=True) == 1
        assert eht_komplettera.paminn(c, datetime.combine(dag, datetime.min.time(), tz), tvinga=True) == 0, "bara en gång"
    finally:
        c.close()
    andra = _lankar(mejl)[-1]
    assert "Påminnelse" in mejl[-1][1] and andra != forsta
    client.cookies.clear()
    assert client.get(forsta).status_code == 404, "påminnelsens länk ersätter kvittots"
    assert client.get(andra).status_code == 200
    c = connect(db)
    try:
        assert eht_komplettera.paminn(c, datetime.combine(dag + timedelta(days=1), datetime.min.time(), tz), tvinga=True) == 1
        assert "inte gjord" in mejl[-1][1]
        assert eht_komplettera.paminn(c, datetime.combine(dag + timedelta(days=2), datetime.min.time(), tz), tvinga=True) == 0
    finally:
        c.close()
    assert "Vera" not in " ".join(m[2] for m in mejl), "inga namn i mejlen"


def test_ingen_paminnelse_nar_elevhalsan_har_foljt_upp(env, monkeypatch, mejl):
    from diarium import eht_komplettera
    from diarium.db import connect
    client, db = env
    falsk_ai(monkeypatch)
    aid = _skicka(client, db, {**ANMALAN, "uppfoljning": DAG})
    _ta(client, db, aid)
    stegen_fore_gjorda(db, aid, "FOLJ_UPP")
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'FOLJ_UPP'", (aid,))
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", headers=cid(client), data={
        "fungerar": "Ja, det har slutat", "eleven": "Vera säger att det har slutat.", "nasta": "Avsluta ärendet"})
    assert r.status_code in (200, 204), r.text[:300]
    assert rader(db, "SELECT status FROM anmal_komplettering") == "STANGD"
    c = connect(db)
    try:
        dag = date.fromisoformat(DAG)
        nu = datetime.combine(dag + timedelta(days=1), datetime.min.time(), ZoneInfo("Europe/Stockholm"))
        assert eht_komplettera.paminn(c, nu, tvinga=True) == 0
    finally:
        c.close()
