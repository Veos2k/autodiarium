"""Elever och personal ur skolregistret, Elevkortet, vårdnadshavare och ett ärende per elev.

Samlar tidigare test_eht_personer.py och test_eht_per_elev.py med 100 % bevarade kontroller.
Allt via HTTP (AGENTS.md T1); fel roll prövas också (T3)."""
import json
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, skicka_anmalan  # noqa: E402
from test_eht import byt  # noqa: E402
from test_elevarende_p0 import cid, env, logga_in, rader, skapa_elevarende  # noqa: E402,F401


@pytest.fixture(autouse=True)
def _nollstall_anmal(monkeypatch):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    falsk_post(monkeypatch)


def person(db, namn):
    return rader(db, "SELECT id FROM person WHERE namn = ?", (namn,))


def en_elev(db):
    return sqlite3.connect(db).execute(
        "SELECT p.id, p.namn, p.klass, m.namn FROM person p JOIN person_mentor pm ON pm.elev_id = p.id "
        "JOIN person m ON m.id = pm.mentor_id WHERE p.typ = 'ELEV' ORDER BY p.id LIMIT 1").fetchone()


def _elever(db, aid):
    return [r[0] for r in sqlite3.connect(db).execute(
        "SELECT namn FROM arende_deltagare WHERE arende_id = ? AND roll = 'ELEV' ORDER BY id", (aid,))]


def _handelse(db, aid):
    return [r[0] for r in sqlite3.connect(db).execute(
        "SELECT id FROM arende WHERE id = ? OR handelse_id = (SELECT COALESCE(handelse_id, id) FROM arende WHERE id = ?) "
        "ORDER BY id", (aid, aid))]


def test_skolregister_klasser_elevkort_deltagare_vardnadshavare_och_roller(env):
    """Samlar T3-roller, klasser/sökning, Elevkort + loggning, deltagare ur registret och manuell vårdnadshavare."""
    from diarium.db import connect
    from diarium.eht import hitta_personer
    client, db = env
    pid, namn, klass, mentor = en_elev(db)

    # 1. Fel roll ser inga kort (körs först så person-loggen ska vara tom).
    logga_in(client, "EHT")
    aid_t = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling"}, headers=cid(client)).json()["id"]
    for roll in ("ADMIN", "REVISOR", "SYSADMIN"):
        byt(client, roll)
        for vag in ("/eht/personer", f"/eht/personer/{pid}", f"/eht/personer/val?arende={aid_t}&q=ab"):
            assert client.get(vag, follow_redirects=False).status_code in (403, 303), (roll, vag)
        assert client.post(f"/api/eht/arenden/{aid_t}/deltagare-person", data={"person_id": str(pid)},
                           headers=cid(client)).status_code == 403, roll
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'person'") == 0

    # 2. Klasser och sökning (inkl. åäö och %-escape).
    byt(client, "EHT")
    s = BeautifulSoup(client.get("/eht/personer").text, "html.parser")
    klasser = [a.find("strong").get_text() for a in s.find(id="klasser").find_all("a")]
    assert klasser == ["Förskola Ekorren", "Förskola Igelkotten", "FA", "1A", "2A", "3A", "4A", "5A", "6A", "7A", "7B", "8A", "9A"]
    rad = BeautifulSoup(client.get(f"/eht/personer?klass={klass}").text, "html.parser").find(
        id="person-traffar").find("a", href=f"/eht/personer/{pid}").find_parent("tr")
    assert mentor in rad.get_text()
    assert BeautifulSoup(client.get("/eht/personer", params={"q": namn.split()[1][:4]}).text, "html.parser").find(
        id="person-traffar").find("a", href=f"/eht/personer/{pid}")
    assert BeautifulSoup(client.get("/eht/personer", params={"q": "öjvind åkes"}).text, "html.parser").find(
        id="person-traffar").find("a", string="Öjvind Åkesson")
    assert "Ingen i registret" in BeautifulSoup(client.get("/eht/personer", params={"q": "%"}).text, "html.parser").find(
        id="personer").get_text()

    # 3. Elevkortet visar bakgrund och tidigare ärenden, loggar visningen utan namn, och mentorns kort länkar.
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": f"Kränkande behandling, {klass}", "person_id": str(pid)},
                    headers=cid(client))
    assert r.status_code == 200
    aid = r.json()["id"]
    assert rader(db, "SELECT COUNT(*) FROM arende_deltagare WHERE arende_id = ? AND person_id = ? AND roll = 'ELEV' AND enhet = ?",
                 (aid, pid, klass)) == 1
    s = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser")
    assert klass in s.find(id="bakgrund").get_text(" ") and mentor in s.find(id="bakgrund").get_text(" ")
    lista = s.find(id="kort-arendelista")
    assert lista.find("a", href=f"/eht/arenden/{aid}") and "Öppet" in lista.get_text()
    assert "Ärendet öppnades" in s.find(id="historik").get_text()
    assert BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="eht-deltagare").find("a", href=f"/eht/personer/{pid}")
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'person' AND rad_id = ? AND atgard = 'READ'", (str(pid),)) == 1
    alla = " ".join(str(v) for r in sqlite3.connect(db).execute("SELECT * FROM audit_logg") for v in r)
    assert namn not in alla
    mid = person(db, mentor)
    assert BeautifulSoup(client.get(f"/eht/personer/{mid}").text, "html.parser").find(id="mentors-arenden").find(
        "a", href=f"/eht/arenden/{aid}")

    # 4. Lägg till deltagare ur registret (inkl. 409 på dubblett och personal).
    s_val = BeautifulSoup(client.get("/eht/personer/val", params={"arende": aid_t, "q": namn[:5]}).text, "html.parser")
    assert s_val.find("input", attrs={"name": "person_id", "value": str(pid)})
    assert client.post(f"/api/eht/arenden/{aid_t}/deltagare-person", data={"person_id": str(pid)}, headers=cid(client)).status_code == 200
    assert client.post(f"/api/eht/arenden/{aid_t}/deltagare-person", data={"person_id": str(pid)}, headers=cid(client)).status_code == 409
    s_val2 = BeautifulSoup(client.get("/eht/personer/val", params={"arende": aid_t, "q": namn[:5]}).text, "html.parser")
    assert not s_val2.find("input", attrs={"value": str(pid)}) and "Redan med" in s_val2.find(id="personval-lista").get_text()
    assert client.post(f"/api/eht/arenden/{aid_t}/deltagare-person", data={"person_id": str(mid)}, headers=cid(client)).status_code == 200
    assert rader(db, "SELECT roll FROM arende_deltagare WHERE arende_id = ? AND person_id = ?", (aid_t, mid)) == "PERSONAL"

    # 5. Vårdnadshavare för hand på Elevkortet (lägga till, dubblett 409, validering 400, hitta_personer, ta bort, noll namn i logg).
    assert s.find(id="vardnadshavare").find("form", attrs={"hx-post": f"/api/eht/personer/{pid}/vardnadshavare"})
    r_vh = client.post(f"/api/eht/personer/{pid}/vardnadshavare", data={"fornamn": "Anna Lisa", "efternamn": "Testsson Berg",
                       "epost": "anna@exempel.se", "telefon": "070-111"}, headers=cid(client))
    assert r_vh.status_code == 200
    vid = r_vh.json()["id"]
    rad_vh = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser").find(id="vh-lista").find("a", href=f"/eht/personer/{vid}")
    assert rad_vh.get_text() == "Anna Lisa Testsson Berg" and "För hand" in rad_vh.find_parent("tr").get_text()
    assert namn in BeautifulSoup(client.get(f"/eht/personer/{vid}").text, "html.parser").find(id="bakgrund").get_text()
    assert client.post(f"/api/eht/personer/{pid}/vardnadshavare", data={"fornamn": "A", "efternamn": "B", "epost": "ANNA@exempel.se"},
                       headers=cid(client)).status_code == 409
    r_fel = client.post(f"/api/eht/personer/{pid}/vardnadshavare", data={"fornamn": "A", "efternamn": ""}, headers=cid(client))
    assert r_fel.status_code == 400 and r_fel.headers["X-Fel-Falt"] == "vh-efternamn"
    assert [p["namn"] for p in hitta_personer(connect(db), "Lisa Berg ringde i morse")[0]] == ["Anna Lisa Testsson Berg"]
    assert client.post(f"/api/eht/personer/{pid}/vardnadshavare/{vid}/ta-bort", headers=cid(client)).status_code == 200
    assert not BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser").find(id="vardnadshavare").find(
        "a", href=f"/eht/personer/{vid}")
    alla2 = " ".join(str(v) for r in sqlite3.connect(db).execute("SELECT * FROM audit_logg") for v in r)
    assert "Testsson" not in alla2 and "anna@exempel.se" not in alla2

    # Rektorn ser Elevkortet; ADMIN/REVISOR kan inte lägga till vårdnadshavare.
    byt(client, "BESLUTSFATTARE")
    assert client.get(f"/eht/personer/{pid}").status_code == 200
    for roll in ("ADMIN", "REVISOR"):
        byt(client, roll)
        assert client.post(f"/api/eht/personer/{pid}/vardnadshavare", data={"fornamn": "X", "efternamn": "Y"},
                           headers=cid(client)).status_code == 403, roll


def test_per_elev_webbanmalan_tva_elever(env, monkeypatch):
    """Tidigare test_eht_per_elev.py: anmälan om två utsatta elever blir två länkade ärenden med gemensam anmälan."""
    from diarium import eht_ai
    from diarium.eht_statistik import arskurs
    from test_eht_delar import ai_med_delar
    client, db = env
    ai_med_delar(monkeypatch, {"Hanna Holm": "UTSATT", "Vera Vaskadotter": "UTSATT"},
                 formular={"vad": "Hanna Holm knuffade Vera Vaskadotter i korridoren."})
    r = skicka_anmalan(client, {"epost": "ola.idrott@skola.se", "lost": "Ja, det har upphört", "allvar": "VET_INTE",
                                "vad": "Hanna Holm knuffade Vera Vaskadotter i korridoren."})
    assert r.status_code == 200, r.text[:300]
    nr = BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text()
    aid = rader(db, "SELECT id FROM arende WHERE arende_nr = ?", (nr,))
    ids = _handelse(db, aid)
    assert len(ids) == 2
    c = sqlite3.connect(db)
    assert sorted(n for i in ids for n in _elever(db, i)) == ["Hanna Holm", "Vera Vaskadotter"]
    assert all(len(_elever(db, i)) == 1 for i in ids)
    for i in ids:
        rubrik, anm = c.execute("SELECT rubrik, anmalan_data FROM arende WHERE id = ?", (i,)).fetchone()
        klass = c.execute("SELECT enhet FROM arende_deltagare WHERE arende_id = ? AND roll = 'ELEV'", (i,)).fetchone()[0]
        assert rubrik == f"Anmälan om kränkande behandling, åk {arskurs(klass)}", (rubrik, klass)
        assert json.loads(anm)["vad"].startswith("Hanna Holm knuffade")
        assert c.execute("SELECT COUNT(*) FROM arende_deltagare WHERE arende_id = ? AND namn = 'Ola Idrott'", (i,)).fetchone()[0] == 1
    assert c.execute("SELECT arende_id FROM handling WHERE beskrivning = 'Anmälan om kränkande behandling'").fetchall()[-1][0] == aid
    eva = rader(db, "SELECT id FROM anvandare WHERE roll = 'EHT' LIMIT 1")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND skal = 'eht_ny_anmalan'", (eva,)) == 1
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert [a["href"] for a in s.select("#handelse a")] == [f"/eht/arenden/{ids[1]}"] and s.select_one('#handelse li[aria-current="page"]')
    assert "1 handling" in s.select("#handelse li")[0].get_text()
    hid = rader(db, "SELECT id FROM handling WHERE arende_id = ? AND beskrivning = 'Anmälan om kränkande behandling'", (aid,))
    assert rader(db, "SELECT arende_id FROM handling_lank WHERE handling_id = ?", (hid,)) == ids[1]
    rad = BeautifulSoup(client.get(f"/eht/arenden/{ids[1]}").text, "html.parser").select_one("#eht-handlingar tbody tr")
    assert rad.a.get_text() == "Anmälan om kränkande behandling" and f"Samma handling som i {nr}" in rad.get_text()
    assert client.get(rad.a["href"]).status_code == 200
    c2 = sqlite3.connect(db); c2.row_factory = sqlite3.Row
    assert "Hanna Holm knuffade" in eht_ai.underlag(c2, ids[1], 0)
    c2.close()
    assert rader(db, "SELECT COUNT(*) FROM handling_lank l JOIN handling h ON h.id = l.handling_id "
                     "WHERE h.riktning != 'INKOMMEN' AND h.kanal != 'PERSONALPORTAL'") == 0


def test_per_elev_extra_elev_och_dela_gammalt_arende(env):
    """Tidigare test_eht_per_elev.py: extra elev får eget ärende + gammalt flereiärende delas med T3-rollkontroll."""
    client, db = env
    logga_in(client, "EHT")
    vera = person(db, "Vera Vaskadotter")
    hanna = person(db, "Hanna Holm")
    karin = person(db, "Karin Vaskadotter")
    sofia = person(db, "Sofia Holm")

    # 1. En elev till får ett eget ärende; vårdnadshavare hamnar i sitt barns ärende.
    aid = skapa_elevarende(client, "KRANKNING")
    assert client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": vera}, headers=cid(client)).status_code == 200
    r = client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": hanna}, headers=cid(client))
    assert r.status_code == 200
    ny = r.json()["arende_id"]
    assert ny != aid and r.headers["HX-Redirect"] == f"/eht/arenden/{aid}?eget={ny}#handelse"
    assert _elever(db, aid) == ["Vera Vaskadotter"] and _elever(db, ny) == ["Hanna Holm"]
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (ny,)) == 5
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (ny,)) == rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,))
    assert "Hanna Holm har fått ett eget ärende" in BeautifulSoup(
        client.get(f"/eht/arenden/{aid}?eget={ny}").text, "html.parser").select_one("#eget-arende").get_text()
    assert client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": hanna}, headers=cid(client)).status_code == 409
    r_man = client.post(f"/api/arenden/{aid}/deltagare", data={"roll": "ELEV", "namn": "Okänd Elevsson"}, headers=cid(client))
    assert r_man.status_code == 200 and "eget=" in r_man.headers["HX-Redirect"] and len(_handelse(db, aid)) == 3
    client.post(f"/api/eht/arenden/{ny}/deltagare-person", data={"person_id": karin}, headers=cid(client))
    assert rader(db, "SELECT arende_id FROM arende_deltagare WHERE person_id = ?", (karin,)) == aid

    # 2. Ett äldre ärende med flera elever delas på knappen Dela; utomstående roller nekas.
    aid2 = skapa_elevarende(client, "KRANKNING")
    c = sqlite3.connect(db)
    with c:
        for pid, roll, namn in ((vera, "ELEV", "Vera Vaskadotter"), (hanna, "ELEV", "Hanna Holm"),
                                (karin, "VARDNADSHAVARE", "Karin Vaskadotter"), (sofia, "VARDNADSHAVARE", "Sofia Holm")):
            c.execute("INSERT INTO arende_deltagare (arende_id, roll, namn, person_id, tillagd_at) VALUES (?, ?, ?, ?, '2026-10-01')",
                      (aid2, roll, namn, pid))
    assert BeautifulSoup(client.get(f"/eht/arenden/{aid2}").text, "html.parser").select_one(
        f'#dela form[hx-post="/api/eht/arenden/{aid2}/dela"]')
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        assert client.post(f"/api/eht/arenden/{aid2}/dela", headers=cid(client)).status_code in (303, 403), roll
    logga_in(client, "EHT")
    r_d = client.post(f"/api/eht/arenden/{aid2}/dela", headers=cid(client))
    assert r_d.status_code == 200
    ny2 = r_d.json()["nya"][0]
    deltagare = lambda a: sorted(x[0] for x in c.execute("SELECT namn FROM arende_deltagare WHERE arende_id = ?", (a,)))  # noqa: E731
    assert deltagare(aid2) == ["Karin Vaskadotter", "Vera Vaskadotter"] and deltagare(ny2) == ["Hanna Holm", "Sofia Holm"]
    assert client.post(f"/api/eht/arenden/{aid2}/dela", headers=cid(client)).status_code == 409
    assert BeautifulSoup(client.get(f"/eht/arenden/{aid2}").text, "html.parser").select_one("#dela") is None
    c.close()
