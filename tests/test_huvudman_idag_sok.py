"""Styrelsens Idag och Sök (docs/plan/2026-11-16_styrelsens_sidor.md, M8–M10, användaren 2026-11-16). Via HTTP (T1),
fel roll (T3) och det användaren ser (T4)."""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("klagomal_ai")


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _klagomal(client, rubrik="Klagomål på undervisningen i svenska"):
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": "KLAGOMAL", "omrade": "UNDERVISNING"}, headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["id"], r.json()["arende_nr"]


def test_menyn(env):
    """M8: Idag, Skapa, Sök, Personer, Elevärenden, Statistik. Klagomålen står på Idag, inte i menyn."""
    # Ändrat medvetet (P3-SLIM-03 / P4-SLIM-09): Huvudmans huvudmeny bantad till 5 val för 390 px mobil;
    # Personer nås som flik under Sök (/huvudman/sok) och Elevärenden.
    client, _ = env
    logga_in(client, "HUVUDMAN")
    for sida, aktiv in (("/huvudman", "Idag"), ("/klagomal", "Idag"), ("/skapa", "Skapa"),
                        ("/huvudman/sok", "Sök"), ("/huvudman/personer", "Sök"), ("/huvudman/statistik", "Statistik")):
        meny = BeautifulSoup(client.get(sida).text, "html.parser").select_one('nav[aria-label="Huvudmeny"]')
        lankar = [a.get_text(strip=True) for a in meny.find_all("a")]
        assert lankar == ["Idag", "Skapa", "Sök", "Elevärenden", "Statistik"], lankar
        assert meny.select_one('a[aria-current="page"]').get_text(strip=True) == aktiv, sida


def test_idag_har_att_gora_anmalningar_och_klagomal(env):
    """M9: Att göra först, sedan Anmälningar och larm, sedan Klagomål. Ett klagomål som registratorn tar emot står där."""
    client, _ = env
    logga_in(client, "ADMIN")
    aid, nr = _klagomal(client)
    _byt(client, "HUVUDMAN")
    s = BeautifulSoup(client.get("/huvudman").text, "html.parser")
    assert s.h1.get_text(strip=True) == "Idag"
    ids = [x["id"] for x in s.select("main section[id]")]
    assert ids[:4] == ["att-gora", "anmalningar", "klagomal-idag", "incidenter"], ids
    kl = s.find(id="klagomal-idag")
    assert kl.find("a", href=f"/klagomal/{aid}", string=nr), kl
    assert "Klagomål till huvudman" in kl.get_text(" ")
    assert "Väntar på styrelsen" not in s.get_text(" ")


def test_sok_hittar_det_styrelsen_ser(env):
    """M10: fritext och sort. En anmälan och ett klagomål hittas, med länk till styrelsens sida."""
    from test_huvudman_ansvar import anmalt_arende
    client, db = env
    _aid, rid = anmalt_arende(client, db)
    _byt(client, "ADMIN")
    kid, knr = _klagomal(client)
    _byt(client, "HUVUDMAN")
    c = sqlite3.connect(db)
    anr = c.execute("SELECT a.arende_nr FROM huvudman_anmalan h JOIN arende a ON a.id = h.arende_id WHERE h.id = ?",
                    (rid,)).fetchone()[0]
    c.close()
    s = BeautifulSoup(client.get("/huvudman/sok", params={"q": anr}).text, "html.parser")
    traffar = s.select("#sok-traffar tbody tr")
    assert traffar and any(tr.find("a", href=f"/huvudman/{rid}") for tr in traffar), s.get_text(" ")[:800]
    s = BeautifulSoup(client.get("/huvudman/sok", params={"q": knr}).text, "html.parser")
    assert s.select_one(f'#sok-traffar a[href="/klagomal/{kid}"]')
    # Bara klagomål.
    s = BeautifulSoup(client.get("/huvudman/sok", params={"sort": "KLAGOMAL"}).text, "html.parser")
    sorter = {tr.select_one(".sok-sort").get_text(strip=True) for tr in s.select("#sok-traffar tbody tr")}
    assert sorter == {"Klagomål till huvudman"}, sorter
    assert s.select_one("#sok-sort option[selected]")["value"] == "KLAGOMAL"
    # Ingen träff säger det.
    s = BeautifulSoup(client.get("/huvudman/sok", params={"q": "finnsintenagonstans"}).text, "html.parser")
    assert "Inga träffar" in s.select_one("#sok-resultat").get_text(" ")


def test_sok_visar_inga_namn(env):
    """M10: Sök visar inga namn. Ändrat medvetet (2026-11-18, granskningen F6): förut fanns inga träffar i testet, så
    det kunde inte bli fel. Nu finns en anmälan och ett klagomål med en elevs och en vårdnadshavares namn i rubriken
    och som deltagare, och testet kräver träffar innan det letar efter namnen."""
    from test_elevarende_p0 import DELTAGARE_VAG
    from test_huvudman_ansvar import anmalt_arende
    client, db = env
    _aid, _rid = anmalt_arende(client, db)
    _byt(client, "ADMIN")
    c = sqlite3.connect(db)
    elev = c.execute("SELECT namn FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND length(namn) > 4 ORDER BY id").fetchone()[0]
    vh = c.execute("SELECT namn FROM person WHERE typ = 'VARDNADSHAVARE' AND aktiv = 1 AND length(namn) > 4 "
                   "ORDER BY id").fetchone()[0]
    c.close()
    kid, _knr = _klagomal(client, rubrik=f"Klagomål från {vh} om bemötandet av {elev}")
    for roll, n in (("ELEV", elev), ("VARDNADSHAVARE", vh)):
        r = client.post(DELTAGARE_VAG.format(aid=kid), data={"roll": roll, "namn": n}, headers=_h(client))
        assert r.status_code == 200, r.text[:200]
    _byt(client, "HUVUDMAN")
    s = BeautifulSoup(client.get("/huvudman/sok").text, "html.parser")
    rader = s.select("#sok-traffar tbody tr")
    assert len(rader) >= 2, s.get_text(" ")[:800]
    assert s.select_one(f'#sok-traffar a[href="/klagomal/{kid}"]')
    text = s.select_one("main").get_text(" ")
    c = sqlite3.connect(db)
    namn = [r[0] for r in c.execute("SELECT namn FROM person WHERE length(namn) > 4")]
    namn += [r[0] for r in c.execute("SELECT namn FROM arende_deltagare WHERE namn IS NOT NULL AND length(namn) > 4")]
    c.close()
    assert elev in namn and vh in namn
    for n in namn:
        assert n not in text, n
    # Att söka på namnet ger ingen träff.
    s = BeautifulSoup(client.get("/huvudman/sok", params={"q": elev}).text, "html.parser")
    assert not s.select("#sok-traffar tbody tr")


@pytest.mark.parametrize("roll", ["BESLUTSFATTARE", "REVISOR", "EHT"])
def test_andra_roller_far_inte_soka(env, roll):
    client, _ = env
    logga_in(client, roll)
    assert client.get("/huvudman/sok").status_code == 403


def test_handboken(env):
    client, _ = env
    logga_in(client, "HUVUDMAN")
    t = BeautifulSoup(client.get("/hjalp/handbok/huvudman").text, "html.parser").get_text(" ")
    assert "Idag" in t and "Sök" in t
