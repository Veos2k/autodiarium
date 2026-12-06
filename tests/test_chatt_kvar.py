"""Chatten stannar kvar under hela inloggningen – även när användaren klickar vidare medan AI:n svarar –
och nollställs först vid utloggning (beslut av användaren 2026-11-25)."""
import json
import sqlite3

import httpx

from diarium import chatt
from test_ui_flows import env, logga_in  # noqa: F401


def _sse_svar(text):
    rader = [
        ": keep-alive\n\n",
        "data: " + json.dumps({"choices": [{"index": 0, "delta": {"role": "assistant", "content": text}}]}) + "\n\n",
        "data: " + json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}) + "\n\n",
        "data: [DONE]\n\n",
    ]
    return "".join(rader).encode()


def test_pagaende_chatt_kan_hamtas_pa_nasta_sida_och_rensas_vid_utloggning(env, monkeypatch):
    """En strömmad chattfråga med steg-id finns i minnet för samma inloggning, isoleras från andra användare
    och rensas direkt vid utloggning (aldrig i databasen)."""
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

    # Samma inloggning kan hämta det färdiga svaret på nästa sida via ?svar=1
    s = client.get(f"/api/chat/steg?id={steg}&svar=1")
    assert s.status_code == 200
    data = s.json()
    assert data["status"] == "klar"
    assert "Svaret ligger kvar i chatten." in (data["html"] or "")

    # Vanliga /api/chat/steg (utan svar=1) är oförändrad för bakåtkompatibilitet
    assert client.get(f"/api/chat/steg?id={steg}").json() == {"text": ""}

    # Annan användare ser aldrig svaret
    from fastapi.testclient import TestClient
    from diarium.api import app
    annan = TestClient(app)
    logga_in(annan, "BESLUTSFATTARE")
    assert annan.get(f"/api/chat/steg?id={steg}&svar=1").json() == {"status": "saknas"}

    # Chattext sparas aldrig i databasen (audit_logg)
    conn = sqlite3.connect(db)
    try:
        loggar = " ".join(str(x) for row in conn.execute("SELECT efter, orsak FROM audit_logg").fetchall() for x in row)
        assert "Svaret ligger kvar i chatten." not in loggar
        assert "Hur samlar jag handlingar?" not in loggar
    finally:
        conn.close()

    # Vid utloggning rensas det sparade svaret ur minnet direkt
    r_ut = client.get("/loggut", follow_redirects=False)
    assert r_ut.status_code == 303
    logga_in(client, "ADMIN")
    assert client.get(f"/api/chat/steg?id={steg}&svar=1").json() == {"status": "saknas"}


def test_app_js_sparar_chatt_direkt_och_rensar_inte_pa_publika_sidor(env):
    """app.js sparar fråga och pågående-status innan fetch, återupptar på pageshow, och rensar bara vid
    utloggning eller annan inloggning (aldrig på publika sidor utan data-inlogg)."""
    client, _db = env
    logga_in(client, "ADMIN")
    js = client.get("/static/app.js").text
    assert "diarium-chatt-pagar-" in js
    assert "diarium-chatt-oppen-" in js
    assert "aterupptaPagaende" in js
    assert "addEventListener('pageshow'" in js
    assert "location.pathname === '/inlogg'" in js
    # Ändrat medvetet (G54, beslut av användaren 2026-12-06): samma ström och samma steg för Personalingångens chatt;
    # adressen kommer från formulärets data-steg, med /api/chat/steg som standard.
    assert "const STEG_URL = chattEl.dataset.steg || '/api/chat/steg';" in js
    assert "STEG_URL + '?id='" in js and "&svar=1" in js
