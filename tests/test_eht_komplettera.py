"""Komplettering av en anmälan med en säker länk (eht_komplettera.py). Användaren 2026-10-26: "Skulle man kunna göra
så att AI, om den tycker det saknas information, skickar en länk till lärarens e-post så att läraren kan gå till systemet
för att komplettera eller avslå begäran, men på ett säkert sätt?"

Allt via HTTP (AGENTS.md T1), med fel roll (T3), avgränsat till sin del av sidan (T4). AI-stödet och e-posten är falska.
"""
import json
import os
import re
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht_anmal import ANMALAN as _ANMALAN, FORMULAR, _skicka as _skicka_anmal, nollstall  # noqa: E402,F401

# Anmälan där kränkningen har upphört: kvittot har då ingen länk för uppföljningen (användaren 2026-10-26), så att
# länken i mejlet här bara är kompletteringen. Uppföljningen prövas i test_eht_uppfoljning.py.
ANMALAN = {**_ANMALAN, "lost": "Ja, det har upphört", "uppfoljning": ""}


def _skicka(client, db, data=None):
    return _skicka_anmal(client, db, data or ANMALAN)

FRAGOR = ["Vad sa Vera Vaskadotter när du pratade med henne?", "Har det hänt förut?"]


@pytest.fixture
def mejl(monkeypatch):
    skickat = []
    monkeypatch.setattr("diarium.epost.installd", lambda: True)
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, avsandare=None: skickat.append((till, amne, text)))
    return skickat


def _ai(monkeypatch, saknas=FRAGOR):
    from diarium import agent

    async def ask_llm(prompt, system, schema, tank=False):
        p = schema["properties"]
        if "sort" in p:
            return {"sort": "KRANKNING", "sort_text": "", "sammanfattning": "Anmälaren berättar att en elev blev retad.",
                    "personer": [], **({"saknas": list(saknas)} if "saknas" in p else {})}
        if "pastaenden" in p:
            return {"pastaenden": [], "andringar": []}
        return {k: v for k, v in FORMULAR.items() if k in p}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)


def _lank(mejl):
    texter = [m for m in mejl if "/komplettera/" in m[2]]
    assert len(texter) == 1, mejl
    return re.search(r"/komplettera/[\w-]+", texter[0][2]).group(0)


def test_ai_stodet_fragar_anmalaren_med_en_saker_lank(env, monkeypatch, mejl):
    client, db = env
    _ai(monkeypatch)
    aid = _skicka(client, db)
    till, amne, text = [m for m in mejl if "/komplettera/" in m[2]][0]
    # Ändrat medvetet (2026-11-19, E8 i docs/plan/2026-11-19_en_sida_samtal_notiser.md): AI-assistentens fråga kommer
    # från assistenten, märkt och undertecknad, inte i elevhälsans namn.
    assert till == "ola.idrott@skola.se" and amne.startswith("En fråga om din anmälan")
    assert text.rstrip().endswith("AI-assistenten i Autodiarium")
    assert "Vera" not in text and "fula ord" not in text, "mejlet har bara länken"
    lank = _lank(mejl)
    token = lank.rsplit("/", 1)[1]
    assert len(token) >= 40
    c = sqlite3.connect(db)
    rad = c.execute("SELECT token_hash, fragor, skapad_av, status FROM anmal_komplettering").fetchall()
    assert len(rad) == 1 and rad[0][2:] == ("AI", "VANTAR")
    assert token not in rad[0][0], "bara kodens SHA-256 sparas"
    assert json.loads(rad[0][1])[0] == "Vad sa [namn] när du pratade med henne?", "namn ur registret byts ut"
    # Sidan utan inloggning: bara frågorna, aldrig anmälan.
    client.cookies.clear()
    r = client.get(lank)
    assert r.status_code == 200 and r.headers["Referrer-Policy"] == "no-referrer" and "noindex" in r.headers["X-Robots-Tag"]
    # Ändrat medvetet (2026-11-19, E5 i docs/plan/2026-11-19_en_sida_samtal_notiser.md): frågan är ett samtal. Frågorna
    # står i assistentens första meddelande. Svar per fråga (svar-0 …) tas fortfarande emot från sidor som redan är öppna.
    s = BeautifulSoup(r.text, "html.parser")
    forsta = s.select_one("#samtal-logg li.chatt-svar")
    assert "- Vad sa [namn] när du pratade med henne?\n- Har det hänt förut?" in forsta.select_one(".samtal-text").get_text()
    assert forsta.select_one(".samtal-vem").get_text() == "AI-assistenten"
    assert s.select_one("form#samtal-form textarea[name=meddelande]") and s.select_one("button#samtal-klar")
    assert "Vaskadotter" not in r.text and "omklädningsrummet" not in r.text
    # Ett tomt svar vägras; sedan svaret.
    assert client.post(lank, data={"val": "svara"}).status_code == 400
    r = client.post(lank, data={"val": "svara", "svar-0": "Hon sa att det har pågått en vecka.", "svar-1": "Ja."})
    assert r.status_code == 200 and BeautifulSoup(r.text, "html.parser").find(id="kompl-klar")
    hid, status = c.execute("SELECT handling_id, status FROM anmal_komplettering").fetchone()
    assert status == "BESVARAD"
    # Ändrat medvetet (beslut av användaren 2026-11-23): personalens komplettering via Personalportalen är UPPRATTAD.
    assert c.execute("SELECT riktning, beskrivning, arende_id, kanal FROM handling WHERE id = ?", (hid,)).fetchone() == (
        "UPPRATTAD", "Komplettering av anmälan", aid, "PERSONALPORTAL")
    text = c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,)).fetchone()[0]
    assert "pågått en vecka" in text
    assert c.execute("SELECT COUNT(*) FROM notis WHERE skal = 'eht_komplettering'").fetchone()[0] >= 1
    # Bara en gång.
    assert client.get(lank).status_code == 404
    assert client.post(lank, data={"val": "svara", "svar-0": "Igen."}).status_code == 404
    assert c.execute("SELECT COUNT(*) FROM handling WHERE beskrivning = 'Komplettering av anmälan'").fetchone()[0] == 1
    # Elevhälsan ser frågorna och läget i ärendet.
    logga_in(client, "EHT")
    del_ = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").select_one("#komplettering")
    assert "AI-stödet frågade" in del_.get_text() and "anmälaren svarade" in del_.get_text()


def test_anmalaren_har_inget_mer_att_lagga_till(env, monkeypatch, mejl):
    client, db = env
    _ai(monkeypatch)
    _skicka(client, db)
    lank = _lank(mejl)
    client.cookies.clear()
    r = client.post(lank, data={"val": "nej"})
    assert r.status_code == 200 and "inte har mer att lägga till" in r.text
    assert rader(db, "SELECT status FROM anmal_komplettering") == "AVBOJD"
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE beskrivning = 'Komplettering av anmälan'") == 0
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_komplettering_nej'") >= 1
    assert client.get(lank).status_code == 404


def test_ingen_fraga_nar_anmalan_racker(env, monkeypatch, mejl):
    # Ändrat medvetet (användaren 2026-10-26): bara personalen anmäler, alltid med e-post, så fallet "anmälaren är
    # inte personal" finns inte längre i formuläret.
    client, db = env
    _ai(monkeypatch, saknas=[])
    _skicka(client, db)
    assert not [m for m in mejl if "/komplettera/" in m[2]]
    assert rader(db, "SELECT COUNT(*) FROM anmal_komplettering") == 0


def test_fel_kod_gammal_lank_och_avslutat_arende(env, monkeypatch, mejl):
    client, db = env
    _ai(monkeypatch)
    aid = _skicka(client, db)
    lank = _lank(mejl)
    client.cookies.clear()
    assert client.get("/komplettera/" + "x" * 43).status_code == 404
    assert client.post("/komplettera/" + "x" * 43, data={"val": "nej"}).status_code == 404
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anmal_komplettering SET giltig_till = '2020-01-01T00:00:00+01:00'")
    assert client.get(lank).status_code == 404, "länken gäller i 14 dagar"
    with c:
        c.execute("UPDATE anmal_komplettering SET giltig_till = '2999-01-01T00:00:00+01:00'")
    assert client.get(lank).status_code == 200
    # Ändrat medvetet (användaren 2026-11-03, val A): frågorna tar emot svar också när ärendet är avslutat, i 14 dagar
    # till; svaret diarieförs i det avslutade ärendet (test_eht_komplettera_snabb.py). En annan sorts länk gör det inte.
    with c:
        c.execute("UPDATE arende SET status = 'AVSLUTAD' WHERE id = ?", (aid,))
    assert client.get(lank).status_code == 200, "frågorna tar emot svar efter avslutet"
    with c:
        c.execute("UPDATE anmal_komplettering SET sort = 'UPPREPAD'")
    assert client.get(lank).status_code == 404, "frågan om upprepning gäller bara medan ärendet är öppet"


def test_elevhalsan_ber_om_mer_och_fel_roll_far_inte(env, monkeypatch, mejl):
    client, db = env
    _ai(monkeypatch, saknas=[])
    aid = _skicka(client, db)
    vag = f"/api/eht/arenden/{aid}/komplettering"
    for roll in ("ADMIN", "REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.post(vag, data={"fragor": "Vad hände?"}, headers=cid(client)).status_code in (403, 404), roll
    assert not [m for m in mejl if "/komplettera/" in m[2]]
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s.select_one("#komplettering details.anmal-kompl-ny form")
    assert client.post(vag, data={"fragor": ""}, headers=cid(client)).status_code == 400
    r = client.post(vag, data={"fragor": "Vad hände före lektionen?\nVem mer var där?"}, headers=cid(client))
    assert r.status_code == 204, r.text[:200]
    assert rader(db, "SELECT skapad_av FROM anmal_komplettering") == str(rader(db, "SELECT id FROM anvandare WHERE roll = 'EHT'"))
    assert len([m for m in mejl if "/komplettera/" in m[2]]) == 1
    r = client.post(vag, data={"fragor": "En till?"}, headers=cid(client))
    assert r.status_code == 400 and "väntar på svar" in r.json()["detail"]
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert not s.select_one("#komplettering form") and "väntar på svar" in s.select_one("#komplettering").get_text()


def test_avslutat_arende_stanger_lanken(env, monkeypatch, mejl):
    client, db = env
    _ai(monkeypatch)
    aid = _skicka(client, db)
    from diarium import eht_komplettera
    from diarium.db import connect
    c = connect(db)
    eht_komplettera.stang(c, aid)
    c.close()
    assert rader(db, "SELECT status FROM anmal_komplettering") == "STANGD"


def test_ai_stodet_fragar_ocksa_nar_kvittot_har_en_lank_for_uppfoljningen(env, monkeypatch, mejl):
    """Fel 2026-11-01: anmälan som inte hade upphört fick en länk för uppföljningen i kvittot, och då frågade AI-stödet
    aldrig anmälaren (lista räknade uppföljningen som en fråga). Inget mejl kom fram."""
    client, db = env
    _ai(monkeypatch)
    _skicka(client, db, _ANMALAN)  # Vet inte, med en dag för uppföljningen
    sorter = sqlite3.connect(db).execute("SELECT sort, status FROM anmal_komplettering ORDER BY id").fetchall()
    assert sorter == [("UPPFOLJNING", "VANTAR"), ("KOMPLETTERING", "VANTAR")]
    # Ändrat medvetet (2026-11-19, E8): AI-assistentens fråga har ämnet "En fråga om din anmälan".
    fragor = [m for m in mejl if m[1].startswith("En fråga om din anmälan")]
    assert len(fragor) == 1 and fragor[0][0] == "ola.idrott@skola.se" and "/komplettera/" in fragor[0][2]
