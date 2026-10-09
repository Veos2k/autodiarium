"""Det här är ingen begäran (användaren 2026-10-09): AI-stödet tog en tjänsteanteckning för en begäran. Begäran
makuleras, ärendet avslutas och handlingen blir en vanlig handling igen, som går att makulera eller lägga i ett ärende."""
import sqlite3

from bs4 import BeautifulSoup

from diarium.db import connect
from diarium.service import begaran_skapa, makulera_hinder
from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_ingen_begaran(env):
    client, db = env
    logga_in(client, "ADMIN")
    csrf = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}
    c = connect(db)
    hid = c.execute("INSERT INTO handling (riktning, allman_status, upprattad_at, beskrivning) VALUES "
                    "('UPPRATTAD', 'ALLMAN', '2027-02-01T10:00:00+01:00', 'Samtal med vårdnadshavare')").lastrowid
    c.commit()
    bid, aid = begaran_skapa(c, kalla_handling_id=hid, text="Tjänsteanteckning", kanal="TELEFON", typ="TF")
    assert makulera_hinder(c, hid)
    # Handlingssidan pekar till begäran, och begäran har valet.
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert s.select_one(f"a[href='/begaran/{bid}#ingen-begaran']")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert s.select_one("details#ingen-begaran form button.fara")
    assert client.post(f"/api/begaran/{bid}/ingen-begaran", data={"skal": ""}, headers=csrf).status_code == 400
    r = client.post(f"/api/begaran/{bid}/ingen-begaran", data={"skal": "Ett samtal, ingen begäran"}, headers=csrf)
    assert r.status_code == 200 and r.headers["HX-Redirect"] == f"/handlingar/{hid}"
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "MAKULERAD"
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "AVSLUTAD"
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") is None
    c2 = connect(db)
    assert makulera_hinder(c2, hid) is None, "handlingen går att makulera nu"
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert s.select_one("#ingen-begaran-klar") and not s.select_one("details#ingen-begaran")
    assert client.post(f"/api/begaran/{bid}/ingen-begaran", data={"skal": "igen igen"}, headers=csrf).status_code == 400
