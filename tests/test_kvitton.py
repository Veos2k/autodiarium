"""Gate (senior): kvitto efter varje åtgärd och fel som syns direkt, vid rätt fält (beslut av användaren 2026-09-27).
Servern lägger kvittot i svaret (X-Klart och kakan klart); sidans skript visar det överst, också efter att sidan har
laddats om. Fel pekar ut fältet (X-Fel-Falt) när servern vet vilket det är."""
import re
from urllib.parse import unquote

from test_ui_flows import env, logga_in, rader  # noqa: F401

# Sekretesskontrollen sparar inget i handlingen: AI-stödets svar visas direkt i formuläret och är kvittot.
# /api/konto/oppna-delar sparar bara tyst om chatten eller en hopfällbar del är öppen (beslut av användaren 2026-12-03).
UTAN_KVITTO = {"/api/handlingar/{id}/sekretess-kontroll", "/api/chat", "/lamna-in/chat", "/api/installningar/tema", "/api/konto/tema",
               "/api/konto/oppna-delar", "/inlogg", "/inlogg/demo", "/hamta/{token}",
               "/api/formulera", "/api/begaran/{id}/overvaganden",
               "/oppet/begar", "/anmal"}  # öppna sidor: kvittot är sidan med ärendenumret (anmal_klar.html)  # förslaget läggs i fältet; inget sparas


def test_varje_andring_har_ett_kvitto():
    from diarium.api import app
    from diarium.guide import klart_text
    saknas = []
    for r in app.routes:
        metoder = getattr(r, "methods", None) or set()
        for m in metoder & {"POST", "PUT", "DELETE", "PATCH"}:
            if r.path in UTAN_KVITTO:
                continue
            exempel = re.sub(r"\{[^}]+\}", "1", r.path)
            if not klart_text(m, exempel):
                saknas.append(f"{m} {r.path}")
    assert not saknas, "åtgärder utan kvitto: " + ", ".join(saknas)


def test_kvittot_foljer_med_svaret(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": "Test av kvitto"},
                    headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}, follow_redirects=False)
    assert r.status_code < 400, r.text
    assert unquote(r.headers["X-Klart"]) == "Klart. Ärendet är skapat."
    assert "klart=" in r.headers.get("set-cookie", "")
    # Ett misslyckat anrop får inget kvitto.
    r = client.post("/api/arenden", data={"rubrik": ""},
                    headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}, follow_redirects=False)
    assert r.status_code == 400 and "X-Klart" not in r.headers


def test_fel_kod_vid_beslut_pekar_ut_faltet(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    bid = rader(db, "SELECT MIN(begaran_id) FROM begaran_handling")
    from test_ui_flows import KOD
    r = client.post(f"/api/begaran/{bid}/beslut", data={"typ": "UTLAMNANDE", "andra_system": "1", "lagrum_varje_ruta": "1",
                                                        "resten_lamnas_ut": "1", "step_up": "fel-kod"},
                    headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true",
                             "Authorization": "Bearer " + KOD["BESLUTSFATTARE"][1]}, follow_redirects=False)
    assert r.status_code == 403 and r.headers.get("X-Fel-Falt") == "step_up"


def test_sidans_skript_visar_kvitton_och_fel():
    import os
    js = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    # Ändrat medvetet (Modern Web Guidance, accessible-error-announcement, 2026-11-14): förut fick ett kvitto
    # role=status. Nu är meddelanderutan en artig live-region från början (eller ariaNotify), och bara ett fel får
    # role=alert. Ett kvitto läses alltså fortfarande upp. Se också tests/test_modern_webb.py.
    for bit in ("X-Fel-Falt", "lasKaka('klart')", "if (typ !== 'ok') m.setAttribute('role', 'alert')",
                "setAttribute('aria-live', 'polite')", "aria-invalid", "fel-hel-rad", "glomMeddelanden()"):
        assert bit in js, bit


def test_jag_tar_den_far_ratt_kvitto(env):
    """Fel hittat av användaren 2026-09-27: "Jag tar den" använder samma åtgärd som Kommentera och visade
    "Kommentaren är sparad". Kvittot ska säga vad som hände."""
    client, db = env
    logga_in(client, "ADMIN")
    bid = rader(db, "SELECT MIN(id) FROM begaran")
    uid = rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1")
    h = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}
    r = client.post(f"/api/begaran/{bid}/kommentar", data={"tilldela": str(uid)}, headers=h)
    assert r.status_code == 200, r.text
    assert unquote(r.headers["X-Klart"]) == "Klart. Du är ansvarig för begäran nu."
    assert "klart=" in r.headers.get("set-cookie", "")
    r = client.post(f"/api/begaran/{bid}/kommentar", data={"text": "En kommentar"}, headers=h)
    assert unquote(r.headers["X-Klart"]) == "Klart. Kommentaren är sparad."
    assert r.headers.get_list("X-Klart") == [r.headers["X-Klart"]], "bara ett kvitto per svar"


def test_ingen_kvitto_nar_inget_andras(env):
    """"Listan är klar – pröva nu" när sökningen redan är intygad öppnar bara sidan Beslut. Inget ändras, så inget kvitto."""
    client, db = env
    logga_in(client, "ADMIN")
    bid = rader(db, "SELECT MIN(begaran_id) FROM begaran_handling b JOIN begaran g ON g.id = b.begaran_id WHERE g.status = 'NY'")
    assert bid is not None, "testdatan ska ha en öppen begäran med handlingar"
    import sqlite3 as _sq
    with _sq.connect(db) as c:
        c.execute("UPDATE begaran SET sokning_intygad_at = '2026-10-01T10:00:00+02:00', sokning_platser = '[\"E-post\"]' WHERE id = ?", (bid,))
    r = client.post(f"/api/begaran/{bid}/till-provning", headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"})
    assert r.status_code == 200, r.text
    assert "X-Klart" not in r.headers and "klart=" not in r.headers.get("set-cookie", "")


def test_oppna_delar_ger_inget_kvitto(env):
    """Öppna/stänga chatten eller hopfällbara delar ska inte sätta någon klart-kaka eller popup (användaren 2026-12-03)."""
    client, _ = env
    logga_in(client, "ADMIN")
    r = client.post(
        "/api/konto/oppna-delar",
        data={"nyckel": "chatt", "oppen": "1"},
        headers={"X-CSRF": client.cookies.get("csrf")},
    )
    assert r.status_code == 204
    assert "X-Klart" not in r.headers and "klart=" not in r.headers.get("set-cookie", "")
