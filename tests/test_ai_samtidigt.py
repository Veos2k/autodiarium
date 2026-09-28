"""Gate (senior): om AI-stödet fyller i förslag medan man arbetar i handlingen (fråga från användaren 2026-09-28).

Det man själv ändrade sparas, resten är AI-stödets förslag, och inget godkänns utan att man har sett förslagen.
Hinner man godkänna först, ändrar AI-stödet inget (klassa vägrar en granskad handling)."""
import time
from urllib.parse import unquote

import pymupdf as fitz
import pytest

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def test_ai_forslag_under_tiden_skrivs_inte_over_och_godkanns_inte_blint(env):
    client, db = env
    logga_in(client, "ADMIN")
    d = fitz.open(); d.new_page().insert_text((72, 72), "Faktura")
    hid = client.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "BREV"},
                      files=[("filer", ("f.pdf", d.tobytes(), "application/pdf"))], headers=_h(client)).json()["nya"][0]
    laddad = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 5))
    import sqlite3
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    from diarium.service import klassa
    klassa(c, hid, "inkommen_handling", "ALLMAN", "3.5", "INKOMMEN", "2026-09-01", "Leverantören AB", "Skolan",
           "Faktura – läromedel", aktor=("AI", "AI"))
    # Sidan visades före AI-stödets förslag. Personen ändrade bara beskrivningen, men formuläret skickar alla fält.
    r = client.post(f"/api/handlingar/{hid}?godkann=1", data={
        "beskrivning": "Faktura – läromedel i matematik", "process_kod": "", "avsandare": "", "mottagare": "",
        "riktning": "INKOMMEN", "allman_status": "ALLMAN", "kanal": "BREV", "datum": "2026-09-01T10:00",
        "laddad": laddad, "andrade": "beskrivning"}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    h = c.execute("SELECT * FROM handling WHERE id = ?", (hid,)).fetchone()
    assert h["beskrivning"] == "Faktura – läromedel i matematik", "det man själv ändrade sparas"
    assert h["process_kod"] == "3.5" and h["avsandare"] == "Leverantören AB", "AI-stödets förslag skrivs inte över"
    assert h["granskad_av"] is None, "inget godkänns utan att man har sett förslagen"
    assert "AI-stödet fyllde i förslag" in unquote(r.headers["X-Klart"]) and r.headers["HX-Redirect"] == f"/handlingar/{hid}"
    # Godkänner man sedan, efter att ha sett förslagen, går det.
    r = client.post(f"/api/handlingar/{hid}?godkann=1", data={
        "beskrivning": h["beskrivning"], "process_kod": "3.5", "avsandare": "Leverantören AB", "mottagare": "Skolan",
        "riktning": "INKOMMEN", "allman_status": "ALLMAN", "kanal": "BREV", "datum": "2026-09-01T10:00",
        "laddad": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 2))}, headers=_h(client), follow_redirects=False)
    assert rader(db, f"SELECT granskad_av FROM handling WHERE id = {hid}")
    # Nu ändrar AI-stödet inget.
    with pytest.raises(ValueError, match="redan granskad"):
        klassa(c, hid, "inkommen_handling", "ALLMAN", "9.9", "INKOMMEN", "2026-09-01", "X", "Y", "Z", aktor=("AI", "AI"))
