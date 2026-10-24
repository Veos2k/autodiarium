"""Skolregistret i Inställningar (Google Workspace) och nattjobbet i agenten (användaren 2026-10-21).

Inställningarna sparas via HTTP av en systemadmin, läses tillbaka på sidan Inställningar och visas
utan att nyckeln syns. "Hämta nu" hämtar registret och visar antalen. Fel roll prövas på båda vägarna
(AGENTS.md T3). Nattjobbet i agenten körs högst en gång per dygn, efter kl. 02.00.
"""
import asyncio
import json
import os
import sqlite3
import sys
from datetime import datetime

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_eht import byt  # noqa: E402,F401
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401

VAG = "/api/installningar/skolregister"
HAMTA = "/api/installningar/skolregister/hamta"

# En nyckel som ser ut som en nyckel för ett tjänstekonto (skolregister.las_nyckel godkänner den).
NYCKEL = json.dumps({
    "type": "service_account",
    "client_email": "diarium@projekt.iam.gserviceaccount.com",
    "private_key": "-----BEGIN PRIVATE KEY-----\nhemlighet\n-----END PRIVATE KEY-----\n",
})


def _sektion(client):
    """Sektionen Skolregister på sidan Inställningar."""
    html = client.get("/installningar", follow_redirects=False).text
    soup = BeautifulSoup(html, "html.parser")
    sektion = soup.find(id="skolregister")
    assert sektion is not None, "sidan ska ha sektionen Skolregister"
    return sektion


def _alla_loggrader(db):
    """Alla kolumner i alla rader i loggen, som text."""
    c = sqlite3.connect(db)
    try:
        return " ".join(str(v) for rad in c.execute("SELECT * FROM audit_logg") for v in tuple(rad))
    finally:
        c.close()


def _spara(client, **extra):
    data = {"google_admin": "admin@skolan.se", "google_elev_ou": "/Elever", "google_personal_ou": "/Personal",
            "google_mentor_prefix": "mentor", "eht_huvudman_epost": "huvudman@skolan.se"}
    data.update(extra)
    return client.post(VAG, data=data, headers=cid(client))


def test_installningarna_sparas_av_systemadmin_och_lases_tillbaka(env):
    client, db = env
    byt(client, "SYSADMIN")
    r = _spara(client, google_nyckel=NYCKEL)
    assert r.status_code in (200, 204), r.text
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'google_admin'") == "admin@skolan.se"
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'google_elev_ou'") == "/Elever"
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'google_personal_ou'") == "/Personal"
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'google_mentor_prefix'") == "mentor"
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'eht_huvudman_epost'") == "huvudman@skolan.se"
    # Sidan visar samma värden igen.
    byt(client, "ADMIN")
    sektion = _sektion(client)
    assert sektion.find(id="google_admin")["value"] == "admin@skolan.se"
    assert sektion.find(id="google_elev_ou")["value"] == "/Elever"
    assert sektion.find(id="google_personal_ou")["value"] == "/Personal"
    assert sektion.find(id="google_mentor_prefix")["value"] == "mentor"
    # Adressen står i en egen del, Anmälningar till huvudmannen (användaren 2026-10-24 kväll).
    soup = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert soup.select_one("#huvudman-anmalan #eht_huvudman_epost")["value"] == "huvudman@skolan.se"
    # Knappen "Hämta nu" finns och skickar till rätt väg.
    form = sektion.find("form", attrs={"hx-post": HAMTA})
    assert form is not None and "Hämta" in form.get_text()


def test_nyckeln_visas_aldrig_och_star_aldrig_i_loggen(env):
    client, db = env
    byt(client, "SYSADMIN")
    assert _spara(client, google_nyckel=NYCKEL).status_code in (200, 204)
    byt(client, "ADMIN")
    html = client.get("/installningar", follow_redirects=False).text
    assert "hemlighet" not in html, "nyckeln får inte finnas på sidan"
    assert "PRIVATE KEY" not in html
    assert "En nyckel är sparad" in html, "sidan ska säga att en nyckel finns"
    sektion = _sektion(client)
    assert not sektion.find(id="google_nyckel").text.strip(), "nyckelfältet ska vara tomt"
    assert sektion.find("input", attrs={"name": "google_nyckel_ta_bort"}) is not None
    # Loggen: nyckeln får inte finnas i någon kolumn.
    loggen = _alla_loggrader(db)
    assert "hemlighet" not in loggen and "PRIVATE KEY" not in loggen
    # Men loggen ska visa att nyckeln sattes.
    assert "google_nyckel" in loggen


def test_tom_nyckel_behaller_den_sparade_och_kryssrutan_tar_bort_den(env):
    client, db = env
    byt(client, "SYSADMIN")
    assert _spara(client, google_nyckel=NYCKEL).status_code in (200, 204)
    # Tomt nyckelfält: den sparade nyckeln behålls.
    r = client.post(VAG, data={"google_admin": "admin@skolan.se", "google_nyckel": ""}, headers=cid(client))
    assert r.status_code in (200, 204), r.text
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'google_nyckel'") == NYCKEL
    # Kryssrutan: nyckeln tas bort.
    r = client.post(VAG, data={"google_nyckel_ta_bort": "1"}, headers=cid(client))
    assert r.status_code in (200, 204), r.text
    assert rader(db, "SELECT COUNT(*) FROM installning WHERE nyckel = 'google_nyckel'") == 0
    byt(client, "ADMIN")
    sektion = _sektion(client)
    assert "En nyckel är sparad" not in sektion.get_text()
    assert sektion.find("input", attrs={"name": "google_nyckel_ta_bort"}) is None


def test_felaktiga_falt_ger_400_och_sager_vilket_falt(env):
    client, _ = env
    byt(client, "SYSADMIN")
    r = client.post(VAG, data={"google_nyckel": "inte json"}, headers=cid(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "google_nyckel"
    r = client.post(VAG, data={"google_nyckel": json.dumps({"type": "authorized_user"})}, headers=cid(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "google_nyckel"
    r = client.post(VAG, data={"google_admin": "inte en adress"}, headers=cid(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "google_admin"
    r = client.post(VAG, data={"eht_huvudman_epost": "huvudman@skolan.se"}, headers=cid(client))
    assert r.status_code == 200 or r.status_code == 204, "en riktig adress ska gå att spara"
    r = client.post(VAG, data={"google_elev_ou": "Elever"}, headers=cid(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "google_elev_ou"


def test_hamta_utan_installningar_ger_409(env):
    client, _ = env
    byt(client, "SYSADMIN")
    r = client.post(HAMTA, headers=cid(client))
    assert r.status_code == 409, r.text


def test_hamta_visar_antalen_och_senaste_hamtning_pa_sidan(env, monkeypatch):
    client, db = env
    byt(client, "SYSADMIN")
    from diarium import skolregister

    def fejk(conn):
        # Samma som skolregister.synka: registret hämtas och antalen sparas.
        antal = {"elever": 12, "personal": 3, "mentorspar": 20, "inaktiva": 0, "at": "2026-10-21T02:00:00+00:00"}
        with conn:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('skolregister_senast', ?)",
                         (json.dumps(antal),))
        return antal

    monkeypatch.setattr(skolregister, "synka", fejk)
    r = client.post(HAMTA, headers=cid(client))
    assert r.status_code == 200, r.text
    assert "12 elever" in r.text and "3 i personalen" in r.text and "20 mentorskopplingar" in r.text
    assert "hemlighet" not in r.text
    byt(client, "ADMIN")
    sektion = _sektion(client)
    text = " ".join(sektion.get_text(" ").split())
    assert "12 elever" in text and "3 i personalen" in text and "20 mentorskopplingar" in text


@pytest.mark.parametrize("roll", ["REVISOR", "EHT"])
def test_fel_roll_far_inte_andra_skolregistret(env, roll):
    client, _ = env
    byt(client, roll)
    assert client.post(VAG, data={"google_admin": "admin@skolan.se"}, headers=cid(client)).status_code == 403
    assert client.post(HAMTA, headers=cid(client)).status_code == 403


def test_eht_natt_steg_kor_r_en_gang_efter_tv_och_inte_for_dan(env, monkeypatch):
    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    from diarium import agent, eht_ai

    synkar, kallade = [], []

    async def fyll_alla(llm=None, max_antal=20):
        kallade.append(llm)
        return 0

    def synk(conn):
        synkar.append(conn)
        return {"elever": 1, "personal": 0, "mentorspar": 0}

    monkeypatch.setattr(eht_ai, "fyll_alla", fyll_alla)
    # Före kl. 02.00 körs ingenting.
    assert asyncio.run(agent.eht_natt_steg(nu=datetime(2026, 10, 21, 1, 30), synk=synk)) is False
    assert not synkar and not kallade
    # Efter kl. 02.00 körs steget.
    assert asyncio.run(agent.eht_natt_steg(nu=datetime(2026, 10, 21, 2, 30), synk=synk)) is True
    assert len(synkar) == 1 and len(kallade) == 1
    # Inte två gånger samma dag.
    assert asyncio.run(agent.eht_natt_steg(nu=datetime(2026, 10, 21, 3, 0), synk=synk)) is False
    assert len(synkar) == 1 and len(kallade) == 1
    # Nästa dag igen.
    assert asyncio.run(agent.eht_natt_steg(nu=datetime(2026, 10, 22, 2, 30), synk=synk)) is True
    assert len(synkar) == 2 and len(kallade) == 2
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'eht_natt_senast'") == "2026-10-22"


def test_synk_fel_stoppar_inte_ai_utkastet(env, monkeypatch, capsys):
    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    from diarium import agent, eht_ai

    kallade = []

    async def fyll_alla(llm=None, max_antal=20):
        kallade.append(llm)
        return 0

    def synk(conn):
        raise RuntimeError("Google svarade inte")

    monkeypatch.setattr(eht_ai, "fyll_alla", fyll_alla)
    assert asyncio.run(agent.eht_natt_steg(nu=datetime(2026, 10, 21, 2, 30), synk=synk)) is True
    assert kallade, "AI-stödet ska fylla i utkasten även om hämtningen från Google gick fel"
    fel = capsys.readouterr().err
    assert "RuntimeError" in fel and "Google svarade inte" in fel
