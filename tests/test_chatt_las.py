"""Chatten: lås som håller Fråga AI öppen (G53), i-knapp med popover, Rensa-knapp (G54),
och att pågående chatt stannar kvar över sidbyten och rensas vid utloggning (2026-11-25).

Samlar tidigare test_chatt_las.py och test_chatt_kvar.py. Via HTTP (AGENTS.md T1, T3)."""
import json
import os
import sqlite3
import sys

import httpx
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from diarium import chatt  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

ROT = os.path.join(os.path.dirname(__file__), "..", "src", "diarium")


def _sida(client, vag="/"):
    return BeautifulSoup(client.get(vag).text, "html.parser")


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def _sse_svar(text):
    rader = [
        ": keep-alive\n\n",
        "data: " + json.dumps({"choices": [{"index": 0, "delta": {"role": "assistant", "content": text}}]}) + "\n\n",
        "data: " + json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}) + "\n\n",
        "data: [DONE]\n\n",
    ]
    return "".join(rader).encode()


def test_chatt_las_popover_rensa_app_js_och_utloggad(env):
    """Utloggad har ingen chatt (401 på oppna-delar); inloggad har lås, popover, Rensa och korrekt app.js-sparning."""
    client, _ = env

    # 1. Utloggad och publika sidor har ingen chatt att låsa (T3).
    for vag in ("/oppet", "/hjalp", "/wiki/skollagen-5"):
        assert _sida(client, vag).select_one("details#chatt") is None, vag
    assert client.post("/api/konto/oppna-delar", data={"nyckel": "chatt-las", "oppen": "1"}).status_code == 401

    # 2. Låset sparas på servern och öppnar chatten på alla sidor; beskrivningen ligger i popover; Rensa finns.
    logga_in(client, "ADMIN")
    s0 = _sida(client)
    chatt_el = s0.select_one("details#chatt")
    assert chatt_el.select_one("button#chatt-las") and chatt_el.select_one("button#chatt-om-knapp")
    assert not chatt_el.select_one("button#chatt-las[aria-pressed='true']")
    assert "chatt-last" not in chatt_el["class"] and not chatt_el.has_attr("open")
    ruta = chatt_el.select_one("#chatt-om[popover]")
    assert ruta and ruta.select_one("p.chatt-info") and 'popovertarget="chatt-om"' in str(chatt_el.select_one("button#chatt-om-knapp"))
    assert not chatt_el.select_one(".chatt-inre > p.chatt-info") and chatt_el.select_one("#chatt-rensa")

    assert client.post("/api/konto/oppna-delar", data={"nyckel": "chatt-las", "oppen": "1"}, headers=_csrf(client)).status_code == 204
    for vag in ("/", "/mitt-konto"):
        c_el = _sida(client, vag).select_one("details#chatt")
        assert "chatt-last" in c_el["class"] and c_el.has_attr("open"), vag
        assert c_el.select_one("button#chatt-las")["aria-pressed"] == "true"
    client.post("/api/konto/oppna-delar", data={"nyckel": "chatt-las", "oppen": "0"}, headers=_csrf(client))
    c_off = _sida(client).select_one("details#chatt")
    assert "chatt-last" not in c_off["class"] and c_off.select_one("button#chatt-las")["aria-pressed"] == "false"

    # 3. Mall och app.js-kontroller (G53 + G54 + tidigare test_chatt_kvar.py).
    tpl = open(os.path.join(ROT, "templates", "_chatt.html"), encoding="utf-8").read()
    assert tpl.count('id="chatt-rensa"') == 2
    js = client.get("/static/app.js").text
    k = js.index("const lasKnapp = document.getElementById('chatt-las')")
    block = js[k:k + 2200]
    assert "synkLas" in block and "chatt-last" in block and "/api/konto/oppna-delar" in block
    assert "if (chattEl.open === oppen || (!oppen && arLast())) return;" in js
    assert "if (!chattEl.open && arLast()) { chattEl.dataset.tyst = '1'; chattEl.open = true; return; }" in js
    for bit in ("diarium-chatt-pagar-", "diarium-chatt-oppen-", "aterupptaPagaende",
                "addEventListener('pageshow'", "location.pathname === '/inlogg'",
                "const STEG_URL = chattEl.dataset.steg || '/api/chat/steg';", "STEG_URL + '?id='", "&svar=1"):
        assert bit in js, bit


def test_pagaende_chatt_kan_hamtas_pa_nasta_sida_och_rensas_vid_utloggning(env, monkeypatch):
    """Tidigare test_chatt_kvar.py: strömmad chattfråga isoleras per inloggning, aldrig i DB, rensas vid utloggning."""
    from fastapi.testclient import TestClient
    from diarium.api import app
    client, db = env
    monkeypatch.setattr(
        chatt,
        "LLM_TRANSPORT",
        httpx.MockTransport(
            lambda req: httpx.Response(200, content=_sse_svar("Svaret ligger kvar i chatten."),
                                       headers={"content-type": "text/event-stream"})
        ),
    )
    logga_in(client, "ADMIN")
    steg = "sidbyte-12345678"
    r = client.post(
        "/api/chat",
        data={"fraga": "Hur samlar jag handlingar?", "sida": "/", "steg": steg},
        headers={"Accept": "text/event-stream", "X-CSRF": client.cookies.get("csrf", "")},
    )
    assert r.status_code == 200
    s = client.get(f"/api/chat/steg?id={steg}&svar=1")
    assert s.status_code == 200 and s.json()["status"] == "klar" and "Svaret ligger kvar i chatten." in (s.json()["html"] or "")
    assert client.get(f"/api/chat/steg?id={steg}").json() == {"text": ""}

    annan = TestClient(app)
    logga_in(annan, "BESLUTSFATTARE")
    assert annan.get(f"/api/chat/steg?id={steg}&svar=1").json() == {"status": "saknas"}

    conn = sqlite3.connect(db)
    try:
        loggar = " ".join(str(x) for row in conn.execute("SELECT efter, orsak FROM audit_logg").fetchall() for x in row)
        assert "Svaret ligger kvar i chatten." not in loggar and "Hur samlar jag handlingar?" not in loggar
    finally:
        conn.close()

    assert client.get("/loggut", follow_redirects=False).status_code == 303
    logga_in(client, "ADMIN")
    assert client.get(f"/api/chat/steg?id={steg}&svar=1").json() == {"status": "saknas"}
