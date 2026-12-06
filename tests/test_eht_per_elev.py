"""Ett elevärende per elev (användaren 2026-10-24: "om det sker något som eht behöver behandla så måste det finns
ett ärende per inblandad elev och inte ett gemensamt ärende. detta av sekretesskäl"). Allt via HTTP (AGENTS.md T1)."""
import json
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader, skapa_elevarende  # noqa: E402,F401
from anmal_hjalp import falsk_post, skicka_anmalan  # noqa: E402


@pytest.fixture(autouse=True)
def nollstall(monkeypatch):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    falsk_post(monkeypatch)


def _elever(db, aid):
    return [r[0] for r in sqlite3.connect(db).execute(
        "SELECT namn FROM arende_deltagare WHERE arende_id = ? AND roll = 'ELEV' ORDER BY id", (aid,))]


def _handelse(db, aid):
    return [r[0] for r in sqlite3.connect(db).execute(
        "SELECT id FROM arende WHERE id = ? OR handelse_id = (SELECT COALESCE(handelse_id, id) FROM arende WHERE id = ?) "
        "ORDER BY id", (aid, aid))]


def test_anmalan_om_tva_elever_blir_tva_arenden(env, monkeypatch):
    # Ändrat medvetet (användaren 2026-11-02): bara en utsatt elev får ett eget ärende, och AI-stödet avgör delen när
    # det sorterar anmälan. Här säger AI-stödet att båda blev utsatta ("om två bråkar kommer båda att anse sig utsatta").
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
    assert len(ids) == 2, "en elev per ärende"
    c = sqlite3.connect(db)
    assert sorted(n for i in ids for n in _elever(db, i)) == ["Hanna Holm", "Vera Vaskadotter"]
    assert all(len(_elever(db, i)) == 1 for i in ids)
    for i in ids:
        rubrik, anm = c.execute("SELECT rubrik, anmalan_data FROM arende WHERE id = ?", (i,)).fetchone()
        klass = c.execute("SELECT enhet FROM arende_deltagare WHERE arende_id = ? AND roll = 'ELEV'", (i,)).fetchone()[0]
        # Ändrat medvetet (genomgång 2026-12-05, G29): rubriken har elevens årskurs, inte klassen. Varje ärende har
        # fortfarande sin egen elevs årskurs.
        from diarium.eht_statistik import arskurs
        assert rubrik == f"Anmälan om kränkande behandling, åk {arskurs(klass)}", (rubrik, klass)
        assert json.loads(anm)["vad"].startswith("Hanna Holm knuffade"), "det som anmälan sa förifyller båda"
        assert c.execute("SELECT COUNT(*) FROM arende_deltagare WHERE arende_id = ? AND namn = 'Ola Idrott'", (i,)).fetchone()[0] == 1, \
            "personalen som anmälde är med i båda"
    assert c.execute("SELECT arende_id FROM handling WHERE beskrivning = 'Anmälan om kränkande behandling'").fetchall()[-1][0] == aid
    eva = rader(db, "SELECT id FROM anvandare WHERE roll = 'EHT' LIMIT 1")
    # Ändrat medvetet (användaren 2026-11-02): eleverna står först i ett ärende, och AI-stödet delar upp händelsen efteråt.
    # Elevhälsan får en notis om anmälan; ärendet visar det andra ärendet under Samma händelse.
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND skal = 'eht_ny_anmalan'", (eva,)) == 1
    # Ärendesidan visar händelsen och länkar till den andra elevens ärende.
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    lankar = [a["href"] for a in s.select("#handelse a")]
    assert lankar == [f"/eht/arenden/{ids[1]}"] and s.select_one('#handelse li[aria-current="page"]')
    assert "1 handling" in s.select("#handelse li")[0].get_text()
    # Användaren 2026-10-24: anmälan länkas in i varje elevs ärende, så att man kan följa allt från vilken elev som helst.
    hid = rader(db, "SELECT id FROM handling WHERE arende_id = ? AND beskrivning = 'Anmälan om kränkande behandling'", (aid,))
    assert rader(db, "SELECT arende_id FROM handling_lank WHERE handling_id = ?", (hid,)) == ids[1]
    s2 = BeautifulSoup(client.get(f"/eht/arenden/{ids[1]}").text, "html.parser")
    rad = s2.select_one("#eht-handlingar tbody tr")
    assert rad.a.get_text() == "Anmälan om kränkande behandling" and f"Samma handling som i {nr}" in rad.get_text()
    assert client.get(rad.a["href"]).status_code == 200, "filen går att öppna från den andra elevens ärende"
    from diarium import eht_ai
    c2 = sqlite3.connect(db); c2.row_factory = sqlite3.Row
    assert "Hanna Holm knuffade" in eht_ai.underlag(c2, ids[1], 0), "AI-stödet läser anmälan också i det andra ärendet"
    # Skolans egna handlingar (formulären, kanal EGEN) länkas inte: de gäller en elev.
    # Ändrat medvetet (beslut av användaren 2026-11-23): anmälan via Personalportalen är UPPRATTAD med kanal PERSONALPORTAL.
    assert rader(db, "SELECT COUNT(*) FROM handling_lank l JOIN handling h ON h.id = l.handling_id "
                     "WHERE h.riktning != 'INKOMMEN' AND h.kanal != 'PERSONALPORTAL'") == 0


def test_en_elev_till_far_ett_eget_arende(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    vera = rader(db, "SELECT id FROM person WHERE namn = 'Vera Vaskadotter'")
    hanna = rader(db, "SELECT id FROM person WHERE namn = 'Hanna Holm'")
    assert client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": vera}, headers=cid(client)).status_code == 200
    r = client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": hanna}, headers=cid(client))
    assert r.status_code == 200
    ny = r.json()["arende_id"]
    assert ny != aid and r.headers["HX-Redirect"] == f"/eht/arenden/{aid}?eget={ny}#handelse"
    assert _elever(db, aid) == ["Vera Vaskadotter"] and _elever(db, ny) == ["Hanna Holm"]
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (ny,)) == 5, "samma ansvariga och lagens steg"
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (ny,)) == rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,))
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}?eget={ny}").text, "html.parser")
    assert "Hanna Holm har fått ett eget ärende" in s.select_one("#eget-arende").get_text()
    # Samma elev igen: inget nytt ärende.
    assert client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": hanna}, headers=cid(client)).status_code == 409
    # En elev för hand (utan registret) får också ett eget ärende.
    r = client.post(f"/api/arenden/{aid}/deltagare", data={"roll": "ELEV", "namn": "Okänd Elevsson"}, headers=cid(client))
    assert r.status_code == 200 and "eget=" in r.headers["HX-Redirect"]
    assert len(_handelse(db, aid)) == 3
    # Vårdnadshavaren hamnar i sitt barns ärende, också om den läggs till från ett annat ärende i händelsen.
    karin = rader(db, "SELECT id FROM person WHERE namn = 'Karin Vaskadotter'")
    client.post(f"/api/eht/arenden/{ny}/deltagare-person", data={"person_id": karin}, headers=cid(client))
    assert rader(db, "SELECT arende_id FROM arende_deltagare WHERE person_id = ?", (karin,)) == aid


def test_ett_gammalt_arende_med_flera_elever_delas(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    c = sqlite3.connect(db)
    vera, hanna, karin, sofia = (c.execute("SELECT id FROM person WHERE namn = ?", (n,)).fetchone()[0]
                                 for n in ("Vera Vaskadotter", "Hanna Holm", "Karin Vaskadotter", "Sofia Holm"))
    with c:  # som ett ärende från före 2026-10-24: två elever och deras vårdnadshavare i samma ärende
        for pid, roll, namn in ((vera, "ELEV", "Vera Vaskadotter"), (hanna, "ELEV", "Hanna Holm"),
                                (karin, "VARDNADSHAVARE", "Karin Vaskadotter"), (sofia, "VARDNADSHAVARE", "Sofia Holm")):
            c.execute("INSERT INTO arende_deltagare (arende_id, roll, namn, person_id, tillagd_at) VALUES (?, ?, ?, ?, '2026-10-01')",
                      (aid, roll, namn, pid))
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s.select_one(f'#dela form[hx-post="/api/eht/arenden/{aid}/dela"]')
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        assert client.post(f"/api/eht/arenden/{aid}/dela", headers=cid(client)).status_code in (303, 403), roll
    logga_in(client, "EHT")
    r = client.post(f"/api/eht/arenden/{aid}/dela", headers=cid(client))
    assert r.status_code == 200
    ny = r.json()["nya"][0]
    deltagare = lambda a: sorted(x[0] for x in c.execute("SELECT namn FROM arende_deltagare WHERE arende_id = ?", (a,)))  # noqa: E731
    assert deltagare(aid) == ["Karin Vaskadotter", "Vera Vaskadotter"] and deltagare(ny) == ["Hanna Holm", "Sofia Holm"]
    assert client.post(f"/api/eht/arenden/{aid}/dela", headers=cid(client)).status_code == 409
    assert BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").select_one("#dela") is None
