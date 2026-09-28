"""Gate (senior): makulera en felregistrering, och kvittot när en fil redan fanns (användaren 2026-09-28).

Makulering är bara för fel i registreringen. Numret står kvar i diariet, märkt makulerad, med skälet. Filen och
personuppgifterna tas bort, händelsen loggas och skrivs i gallringsjournalen. En handling som har prövats i en
begäran, eller som är själva begäran, går inte att makulera."""
import json
import os
from urllib.parse import unquote

import pymupdf as fitz
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def _ny(client, text, data=None):
    r = client.post("/api/skapa/filer", data={"riktning": "UPPRATTAD"},
                    files=[("filer", ("x.pdf", data or _pdf(text), "application/pdf"))], headers=_h(client), follow_redirects=False)
    return r


def test_makulera_dubbelregistrering(env, tmp_path, monkeypatch):
    client, db = env
    monkeypatch.setenv("DIARIUM_GALLRINGSJOURNAL", str(tmp_path / "j.jsonl"))
    logga_in(client, "ADMIN")
    a = _ny(client, "Protokoll ett").json()["nya"][0]
    b = _ny(client, "Protokoll ett, skannat igen").json()["nya"][0]
    s = BeautifulSoup(client.get(f"/handlingar/{b}").text, "html.parser")
    form = s.select_one("#makulera form")
    assert form and form.select_one("button.fara") and len(form.select("input[name=skal]")) == 3
    # Skäl och förklaring krävs, och vid dubbel: numret på den som står kvar.
    r = client.post(f"/api/handlingar/{b}/makulera", data={"skal": "DUBBEL", "text": "Skannades två gånger."}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "ersatt_av"
    r = client.post(f"/api/handlingar/{b}/makulera", data={"skal": "DUBBEL", "text": "kort", "ersatt_av": str(a)}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "text"
    r = client.post(f"/api/handlingar/{b}/makulera", data={"skal": "DUBBEL", "text": "Skannades två gånger.", "ersatt_av": str(a)},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    assert "makulerad" in unquote(r.headers["X-Klart"])
    assert rader(db, f"SELECT makulerad_at IS NOT NULL AND gallrad_at IS NOT NULL FROM handling WHERE id = {b}") == 1
    assert json.loads(rader(db, f"SELECT makulerad_orsak FROM handling WHERE id = {b}"))["ersatt_av"] == a
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'handling' AND rad_id = '{b}' AND kanal = 'makulering'") == 1
    rad = json.loads(open(tmp_path / "j.jsonl").read().splitlines()[-1])
    assert rad["handling_ids"] == [b] and rad["makulering"]["skal"] == "DUBBEL"
    # Sidan säger att den är makulerad och pekar på den som står kvar. Den kan inte makuleras igen.
    s = BeautifulSoup(client.get(f"/handlingar/{b}").text, "html.parser")
    assert "Registreringen är makulerad" in s.select_one("#makulerad").get_text() and s.select_one(f"#makulerad a[href='/handlingar/{a}']")
    assert not s.select_one("#makulera")
    # Den försvinner ur sökningen och ur listan att granska. Den andra står kvar.
    ids = [int(x.get_text(strip=True)) for x in BeautifulSoup(client.get("/sok").text, "html.parser").select("table.traffar tbody td:first-child > a")]
    assert b not in ids and a in ids


def test_prövad_handling_och_begaran_makuleras_inte(env):
    client, db = env
    logga_in(client, "ADMIN")
    kalla = rader(db, "SELECT MIN(kalla_handling_id) FROM begaran WHERE kalla_handling_id IS NOT NULL")
    assert kalla, "testdatan ska ha en begäran som kom in som en handling"
    r = client.post(f"/api/handlingar/{kalla}/makulera", data={"skal": "FEL_FIL", "text": "Fel fil registrerades."}, headers=_h(client))
    assert r.status_code == 400 and "begäran" in r.json()["detail"]
    provad = rader(db, "SELECT MIN(bh.handling_id) FROM begaran_handling bh JOIN begaran b ON b.id = bh.begaran_id WHERE b.status != 'NY'")
    if provad:
        r = client.post(f"/api/handlingar/{provad}/makulera", data={"skal": "FEL_FIL", "text": "Fel fil registrerades."}, headers=_h(client))
        assert r.status_code == 400
    # Bara registratorn makulerar.
    logga_in(client, "BESLUTSFATTARE")
    hid = rader(db, "SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL")
    assert client.post(f"/api/handlingar/{hid}/makulera", data={"skal": "FEL_FIL", "text": "Fel fil registrerades."},
                       headers=_h(client)).status_code == 403


def test_kvittot_nar_filen_redan_fanns(env):
    client, db = env
    logga_in(client, "ADMIN")
    fil = _pdf("Unik fil för kvittot")
    r = _ny(client, "", fil)
    assert "registrerad" in unquote(r.headers["X-Klart"])
    r = _ny(client, "", fil)
    assert r.json()["nya"] == [] and r.json()["fanns"]
    assert "X-Klart" not in r.headers and "klart=" not in r.headers.get("set-cookie", "")
