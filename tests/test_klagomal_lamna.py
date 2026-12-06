"""HTTP-tester för publikt klagomålsformulär /klagomal/lamna (P1-EXT-01).
Prövar steg 1-kontroll, honeypot, IP-gräns, triage till registrator, noll PII i rubrik/logg/klagomal.vad,
CSRF-undantag samt länkar från /hjalp och klagomålsguiden (AGENTS.md T1, T3, T4)."""
import json
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


@pytest.fixture(autouse=True)
def _rensa_rate_limit():
    from diarium import klagomal_rutter
    klagomal_rutter._KLAGOMAL_SENASTE.clear()
    yield
    klagomal_rutter._KLAGOMAL_SENASTE.clear()


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def test_klagomal_lamna_form_och_lankar_fran_hjalp(env):
    client, _ = env
    anonym = TestClient(client.app)

    r_hjalp = anonym.get("/hjalp")
    assert r_hjalp.status_code == 200
    assert 'href="/klagomal/lamna"' in r_hjalp.text

    r_guide = anonym.get("/hjalp/externa/klagomal_och_synpunkter")
    assert r_guide.status_code == 200
    assert 'href="/klagomal/lamna"' in r_guide.text

    r = anonym.get("/klagomal/lamna")
    assert r.status_code == 200
    s = BeautifulSoup(r.text, "html.parser")
    assert s.select_one('form#klagomal-lamna-form[action="/klagomal/lamna"]') is not None
    assert s.select_one('input[name="webbplats"]') is not None
    assert [x["value"] for x in s.select('input[name="steg1"]')] == ["PRATAT", "BRADSKANDE", "NEJ"]
    assert [x["value"] for x in s.select('input[name="mottagare"]')] == ["SKOLA", "HUVUDMAN"]


def test_klagomal_lamna_validering_steg1_och_honeypot(env):
    client, db = env
    anonym = TestClient(client.app)

    # Steg 1 = NEJ eller saknas avvisas lugnt med 400 + X-Fel-Falt: steg1
    for steg1 in ("", "NEJ"):
        r = anonym.post("/klagomal/lamna", data={
            "steg1": steg1,
            "mottagare": "SKOLA",
            "omrade": "BEMOTANDE",
            "text": "Vi har synpunkter på kommunikationen kring utflykterna.",
        })
        assert r.status_code == 400
        assert r.headers.get("X-Fel-Falt") == "steg1"
        assert "prata med" in r.text.lower()

    # Honeypot fylld avvisas med 400
    r_bot = anonym.post("/klagomal/lamna", data={
        "steg1": "PRATAT",
        "mottagare": "SKOLA",
        "omrade": "BEMOTANDE",
        "text": "Automatiserad text som försöker skicka skräp.",
        "webbplats": "https://spam.example",
    })
    assert r_bot.status_code == 400

    # För kort text avvisas med X-Fel-Falt: text
    r_kort = anonym.post("/klagomal/lamna", data={
        "steg1": "PRATAT",
        "mottagare": "SKOLA",
        "omrade": "BEMOTANDE",
        "text": "Kort",
    })
    assert r_kort.status_code == 400
    assert r_kort.headers.get("X-Fel-Falt") == "text"

    # Inget ärende skapades av misslyckade försök
    c = _db(db)
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'klagomal_webb'").fetchone()[0] == 0
    c.close()


def test_klagomal_lamna_skola_och_huvudman_noll_pii_och_triage(env):
    client, db = env
    anonym = TestClient(client.app)

    hemlig_text = "Mitt barn Klara Kvast på Förskolan Solen fick inte särskilt stöd efter mötet med rektorn."
    r_huv = anonym.post("/klagomal/lamna", data={
        "steg1": "BRADSKANDE",
        "mottagare": "HUVUDMAN",
        "enhet": "Förskolan Solen",
        "omrade": "STOD",
        "text": hemlig_text,
        "namn": "Kalle Kvast",
        "kontakt": "kalle.kvast@example.se",
    })
    assert r_huv.status_code == 200, r_huv.text[:300]
    s = BeautifulSoup(r_huv.text, "html.parser")
    nr = s.select_one("#klagomal-nr").get_text(strip=True)
    assert nr

    c = _db(db)
    a = c.execute("SELECT id, typ, rubrik, omrade FROM arende WHERE arende_nr = ?", (nr,)).fetchone()
    assert a["typ"] == "KLAGOMAL"
    assert a["omrade"] == "STOD"
    # Noll PII i rubriken
    for pii in ("Klara", "Kvast", "Kalle", "example.se", "särskilt stöd"):
        assert pii.lower() not in a["rubrik"].lower()
    assert "stöd och elevhälsa" in a["rubrik"].lower()

    # Handlingen landar ogranskad i registratorns triage med OSL 23:1 (förskola) och sekretessfält på avsändare
    h = c.execute(
        "SELECT id, allman_status, process_kod, riktning, kanal, beskrivning, sekretess_lagrum, sekretess_falt, granskad_av "
        "FROM handling WHERE arende_id = ?", (a["id"],)
    ).fetchone()
    assert h["allman_status"] == "ALLMAN"
    # Ändrat medvetet (K5, beslut av användaren 2026-12-06, docs/plan/2026-12-06_komplett_ihp_klassa.md):
    # '1.4' var en ogiltig processkod som inte fanns i IHP och smet förbi AI-klassaren; nu NULL -> inkorg_lista().
    assert h["process_kod"] is None
    from diarium.service import inkorg_lista
    assert h["id"] in {r["id"] for r in inkorg_lista(c)}
    assert h["riktning"] == "INKOMMEN"
    assert h["kanal"] == "WEBB"
    assert h["granskad_av"] is None
    assert json.loads(h["sekretess_lagrum"]) == ["OSL 23:1"]
    assert json.loads(h["sekretess_falt"]) == ["avsandare"]
    assert "Kvast" not in h["beskrivning"]

    # klagomal.vad får ALDRIG innehålla rå fritext (HUVUDMAN läser fältet)
    k = c.execute("SELECT vad, kanal, enhet, kontakt FROM klagomal WHERE arende_id = ?", (a["id"],)).fetchone()
    assert k is not None
    assert k["vad"] == "Stöd och elevhälsa"
    assert "Klara" not in k["vad"] and "Kvast" not in k["vad"]
    assert k["kanal"] == "Webbformulär"
    assert k["enhet"] == "Förskolan Solen"

    # Noll PII i audit_logg
    loggar = c.execute("SELECT fore, efter, orsak FROM audit_logg WHERE tabell = 'klagomal_webb'").fetchall()
    assert len(loggar) == 1
    for rad in loggar:
        allt = " ".join(str(x or "") for x in (rad["fore"], rad["efter"], rad["orsak"]))
        for pii in ("Klara", "Kvast", "Kalle", "example.se"):
            assert pii not in allt

    # Aktiv ADMIN har fått notis
    notis = c.execute("SELECT skal, lank FROM notis WHERE skal = 'klagomal_webb' ORDER BY id DESC LIMIT 1").fetchone()
    assert notis is not None and notis["lank"] == f"/handlingar/{h['id']}"

    # Skola-rutt + anonymt (utan namn/kontakt) -> KLAGOMAL_SKOLA och OSL 23:2 st.3
    r_skola = anonym.post("/klagomal/lamna", data={
        "steg1": "PRATAT",
        "mottagare": "SKOLA",
        "enhet": "Grundskola",
        "omrade": "LOKALER",
        "text": "Ventilationen i klassrummet fungerar dåligt på eftermiddagarna.",
    })
    assert r_skola.status_code == 200
    nr2 = BeautifulSoup(r_skola.text, "html.parser").select_one("#klagomal-nr").get_text(strip=True)
    a2 = c.execute("SELECT id, typ FROM arende WHERE arende_nr = ?", (nr2,)).fetchone()
    assert a2["typ"] == "KLAGOMAL_SKOLA"
    h2 = c.execute("SELECT avsandare, sekretess_lagrum, sekretess_falt, granskad_av FROM handling WHERE arende_id = ?", (a2["id"],)).fetchone()
    assert h2["avsandare"] == "Anonym"
    assert h2["granskad_av"] is None
    assert json.loads(h2["sekretess_lagrum"]) == ["OSL 23:2 st.3"]
    assert h2["sekretess_falt"] is None
    c.close()


def test_klagomal_lamna_ip_grans_och_csrf_undantag(env):
    client, _ = env
    # Även inloggad användare utan X-CSRF-header kan skicka publikt formulär (CSRF-undantag)
    logga_in(client, "ADMIN")
    payload = {
        "steg1": "PRATAT",
        "mottagare": "SKOLA",
        "omrade": "MALTIDER",
        "text": "Maten tar slut innan sista gruppen hinner äta på tisdagar.",
    }
    for _ in range(5):
        r = client.post("/klagomal/lamna", data=payload)
        assert r.status_code == 200
    r_sjatte = client.post("/klagomal/lamna", data=payload)
    assert r_sjatte.status_code == 400
    assert "många klagomål" in r_sjatte.text.lower()
