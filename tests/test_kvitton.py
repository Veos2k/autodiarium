"""Gate (senior): kvitto efter varje åtgärd och fel som syns direkt, vid rätt fält (beslut av användaren 2026-09-27).
Servern lägger kvittot i svaret (X-Klart och kakan klart); sidans skript visar det överst, också efter att sidan har
laddats om. Fel pekar ut fältet (X-Fel-Falt) när servern vet vilket det är."""
import re
from urllib.parse import unquote

from test_ui_flows import env, logga_in, rader  # noqa: F401

UTAN_KVITTO = {"/api/chat", "/api/installningar/tema", "/api/konto/tema", "/inlogg", "/inlogg/demo", "/hamta/{token}"}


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
    r = client.post(f"/api/begaran/{bid}/beslut", data={"typ": "UTLAMNANDE", "andra_system": "1", "lagrum_varje_ruta": "1",
                                                        "resten_lamnas_ut": "1", "step_up": "fel-kod"},
                    headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}, follow_redirects=False)
    assert r.status_code == 403 and r.headers.get("X-Fel-Falt") == "step_up"


def test_sidans_skript_visar_kvitton_och_fel():
    import os
    js = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    for bit in ("X-Fel-Falt", "lasKaka('klart')", "role', typ === 'ok' ? 'status' : 'alert'", "aria-invalid", "fel-hel-rad", "glomMeddelanden()"):
        assert bit in js, bit
