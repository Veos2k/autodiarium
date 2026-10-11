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
    assert form and form.select_one("button.fara") and len(form.select("input[name=skal]")) == 6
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
    # En egen sida: att den är makulerad, när och av vem, skälet, den som står kvar och vad som finns kvar.
    # Inget formulär: den går inte att ändra eller makulera igen.
    s = BeautifulSoup(client.get(f"/handlingar/{b}").text, "html.parser")
    text = s.get_text(" ", strip=True)
    dnr = rader(db, f"SELECT lopnr FROM handling WHERE id = {b}")
    assert f"Handling {dnr[:4]}-0000-{dnr[5:]} är makulerad" in text and "Samma handling är registrerad två gånger" in text
    assert "Skannades två gånger." in text and "Vad finns kvar?" in text
    assert s.select_one(f"a[href='/handlingar/{a}']")
    assert not s.select_one("#makulera") and not s.select_one("form#uppgifter")
    r = client.post(f"/api/handlingar/{b}/makulera", data={"skal": "TEST", "text": "Försöker igen här."}, headers=_h(client))
    assert r.status_code == 400
    # Den står kvar i sökningen, märkt Makulerad (användaren 2026-10-02: åtgärden ska synas i diariet).
    ids = [int(x["href"].rsplit("/", 1)[1]) for x in BeautifulSoup(client.get("/sok?sort=nr").text, "html.parser").select("table.traffar tbody td:first-child > a")]
    assert b in ids and a in ids


def test_prövad_handling_och_begaran_makuleras_inte(env):
    client, db = env
    logga_in(client, "ADMIN")
    kalla = rader(db, "SELECT MIN(kalla_handling_id) FROM begaran WHERE kalla_handling_id IS NOT NULL")
    assert kalla, "testdatan ska ha en begäran som kom in som en handling"
    r = client.post(f"/api/handlingar/{kalla}/makulera", data={"skal": "FEL_FIL", "text": "Fel fil registrerades."}, headers=_h(client))
    assert r.status_code == 400 and "begäran" in r.json()["detail"] and "X-Fel-Falt" not in r.headers
    # Sidan visar varför, i stället för ett formulär som inte går att använda (fel hittat av användaren 2026-09-28).
    s = BeautifulSoup(client.get(f"/handlingar/{kalla}").text, "html.parser")
    assert s.select_one("#makulera") and not s.select_one("#makulera form") and "går inte att makulera" in s.select_one("#makulera").get_text()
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
