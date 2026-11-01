"""Elever och personal ur skolregistret: sökningen, Elevkortet och deltagare ur registret (användaren 2026-10-21).
Allt via HTTP (AGENTS.md T1); fel roll prövas också (T3)."""
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht import byt  # noqa: E402


def person(db, namn):
    return rader(db, "SELECT id FROM person WHERE namn = ?", (namn,))


def en_elev(db):
    return sqlite3.connect(db).execute(
        "SELECT p.id, p.namn, p.klass, m.namn FROM person p JOIN person_mentor pm ON pm.elev_id = p.id "
        "JOIN person m ON m.id = pm.mentor_id WHERE p.typ = 'ELEV' ORDER BY p.id LIMIT 1").fetchone()


def test_klasser_och_sokning(env):
    client, db = env
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get("/eht/personer").text, "html.parser")
    klasser = [a.find("strong").get_text() for a in s.find(id="klasser").find_all("a")]
    # Ändrat medvetet (användaren 2026-11-01): demons register går från förskolan till årskurs 9, i den ordningen.
    assert klasser == ["Förskola Ekorren", "Förskola Igelkotten", "FA", "1A", "2A", "3A", "4A", "5A", "6A", "7A", "7B",
                       "8A", "9A"]
    pid, namn, klass, mentor = en_elev(db)
    s = BeautifulSoup(client.get(f"/eht/personer?klass={klass}").text, "html.parser")
    rad = s.find(id="person-traffar").find("a", href=f"/eht/personer/{pid}").find_parent("tr")
    assert mentor in rad.get_text(), "Mentorn står i listan"
    s = BeautifulSoup(client.get("/eht/personer", params={"q": namn.split()[1][:4]}).text, "html.parser")
    assert s.find(id="person-traffar").find("a", href=f"/eht/personer/{pid}")
    s = BeautifulSoup(client.get("/eht/personer", params={"q": "öjvind åkes"}).text, "html.parser")
    assert s.find(id="person-traffar").find("a", string="Öjvind Åkesson"), "Små å, ä och ö hittar stora"
    s = BeautifulSoup(client.get("/eht/personer", params={"q": "%"}).text, "html.parser")
    assert "Ingen i registret" in s.find(id="personer").get_text(), "Ett %-tecken söker inte på allt"


def test_elevkortet_visar_bakgrund_och_tidigare_arenden_och_loggar_visningen(env):
    client, db = env
    logga_in(client, "EHT")
    pid, namn, klass, mentor = en_elev(db)
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": f"Kränkande behandling, {klass}", "person_id": str(pid)},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    assert rader(db, "SELECT COUNT(*) FROM arende_deltagare WHERE arende_id = ? AND person_id = ? AND roll = 'ELEV' AND enhet = ?",
                 (aid, pid, klass)) == 1, "Eleven blev deltagare med sin klass"
    s = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser")
    fakta = s.find(id="bakgrund").get_text(" ")
    assert klass in fakta and mentor in fakta
    lista = s.find(id="kort-arendelista")
    assert lista.find("a", href=f"/eht/arenden/{aid}") and "Öppet" in lista.get_text()
    assert "Ärendet öppnades" in s.find(id="historik").get_text()
    # Ärendesidan länkar deltagaren till kortet.
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s.find(id="eht-deltagare").find("a", href=f"/eht/personer/{pid}")
    logg = rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'person' AND rad_id = ? AND atgard = 'READ'", (str(pid),))
    assert logg == 1, "Visningen av Elevkortet loggas"
    alla = " ".join(str(v) for r in sqlite3.connect(db).execute("SELECT * FROM audit_logg") for v in r)
    assert namn not in alla, "Loggen har inga namn"
    # Mentorns personalkort visar elevens öppna ärende.
    mid = person(db, mentor)
    s = BeautifulSoup(client.get(f"/eht/personer/{mid}").text, "html.parser")
    assert s.find(id="mentors-arenden").find("a", href=f"/eht/arenden/{aid}")


def test_lagg_till_deltagare_ur_registret(env):
    client, db = env
    logga_in(client, "EHT")
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling"}, headers=cid(client))
    aid = r.json()["id"]
    pid, namn, klass, mentor = en_elev(db)
    s = BeautifulSoup(client.get("/eht/personer/val", params={"arende": aid, "q": namn[:5]}).text, "html.parser")
    knapp = s.find("input", attrs={"name": "person_id", "value": str(pid)})
    assert knapp, "Eleven finns bland träffarna"
    r = client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": str(pid)}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    assert client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": str(pid)},
                       headers=cid(client)).status_code == 409, "Samma person två gånger går inte"
    s = BeautifulSoup(client.get("/eht/personer/val", params={"arende": aid, "q": namn[:5]}).text, "html.parser")
    assert not s.find("input", attrs={"value": str(pid)}) and "Redan med" in s.find(id="personval-lista").get_text(), \
        "En som redan är med kan inte läggas till igen"
    mid = person(db, mentor)
    r = client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": str(mid)}, headers=cid(client))
    assert r.status_code == 200
    assert rader(db, "SELECT roll FROM arende_deltagare WHERE arende_id = ? AND person_id = ?", (aid, mid)) == "PERSONAL"


def test_fel_roll_ser_inga_kort(env):
    client, db = env
    pid = en_elev(db)[0]
    logga_in(client, "EHT")
    aid = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling"}, headers=cid(client)).json()["id"]
    for roll in ("ADMIN", "REVISOR", "SYSADMIN"):
        byt(client, roll)
        for vag in ("/eht/personer", f"/eht/personer/{pid}", f"/eht/personer/val?arende={aid}&q=ab"):
            assert client.get(vag, follow_redirects=False).status_code in (403, 303), (roll, vag)
        assert client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": str(pid)},
                           headers=cid(client)).status_code == 403, roll
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'person'") == 0, "Ingen visning skedde"
    byt(client, "BESLUTSFATTARE")
    assert client.get(f"/eht/personer/{pid}").status_code == 200, "Rektorn ser Elevkortet"


def test_vardnadshavare_for_hand_pa_elevkortet(env):
    client, db = env
    logga_in(client, "EHT")
    pid, namn, klass, mentor = en_elev(db)
    lista = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser").find(id="vardnadshavare")
    assert lista.find("form", attrs={"hx-post": f"/api/eht/personer/{pid}/vardnadshavare"})
    r = client.post(f"/api/eht/personer/{pid}/vardnadshavare", data={"fornamn": "Anna Lisa", "efternamn": "Testsson Berg",
                    "epost": "anna@exempel.se", "telefon": "070-111"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    vid = r.json()["id"]
    rad = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser").find(id="vh-lista").find("a", href=f"/eht/personer/{vid}")
    assert rad.get_text() == "Anna Lisa Testsson Berg" and "För hand" in rad.find_parent("tr").get_text()
    # Vårdnadshavarens kort visar barnet.
    assert namn in BeautifulSoup(client.get(f"/eht/personer/{vid}").text, "html.parser").find(id="bakgrund").get_text()
    # Samma e-post en gång till på samma elev: 409. Fel: 400 med fältet.
    assert client.post(f"/api/eht/personer/{pid}/vardnadshavare", data={"fornamn": "A", "efternamn": "B", "epost": "ANNA@exempel.se"},
                       headers=cid(client)).status_code == 409
    r = client.post(f"/api/eht/personer/{pid}/vardnadshavare", data={"fornamn": "A", "efternamn": ""}, headers=cid(client))
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "vh-efternamn"
    # Namnet i en anmälan hittar vårdnadshavaren (ett förnamn och ett efternamn).
    from diarium.db import connect
    from diarium.eht import hitta_personer
    assert [p["namn"] for p in hitta_personer(connect(db), "Lisa Berg ringde i morse")[0]] == ["Anna Lisa Testsson Berg"]
    assert client.post(f"/api/eht/personer/{pid}/vardnadshavare/{vid}/ta-bort", headers=cid(client)).status_code == 200
    assert not BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser").find(id="vardnadshavare").find(
        "a", href=f"/eht/personer/{vid}"), "Kopplingen är borta"
    alla = " ".join(str(v) for r in sqlite3.connect(db).execute("SELECT * FROM audit_logg") for v in r)
    assert "Testsson" not in alla and "anna@exempel.se" not in alla, "Inga namn eller adresser i loggen"
    for roll in ("ADMIN", "REVISOR"):
        byt(client, roll)
        assert client.post(f"/api/eht/personer/{pid}/vardnadshavare", data={"fornamn": "X", "efternamn": "Y"},
                           headers=cid(client)).status_code == 403, roll
