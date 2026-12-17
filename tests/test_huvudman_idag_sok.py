"""Styrelsens Idag, Sök och anonyma alias (M8–M10, H1–H4, H8).

Samlar tidigare test_huvudman_idag_sok.py och test_huvudman_alias.py med 100 % bevarade kontroller.
Via HTTP (AGENTS.md T1), fel roll (T3) och noll namn i gränssnittet (T4)."""
import os
import re
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import DELTAGARE_VAG, cid, rader  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401
from conftest import godkann_anonym  # noqa: E402

pytestmark = pytest.mark.usefixtures("klagomal_ai")

HUVUDMANNENS_SIDOR = ("/huvudman", "/huvudman/personer", "/elevarenden", "/klagomal")


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _klagomal(client, rubrik="Klagomål på undervisningen i svenska"):
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": "KLAGOMAL", "omrade": "UNDERVISNING"}, headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["id"], r.json()["arende_nr"]


def _html(client, vag):
    r = client.get(vag)
    assert r.status_code == 200, (vag, r.status_code, r.text[:200])
    return BeautifulSoup(r.text, "html.parser")


def _elever(db, antal=2):
    return sqlite3.connect(db).execute(
        "SELECT id, namn, klass FROM person WHERE typ = 'ELEV' AND aktiv = 1 ORDER BY id LIMIT ?", (antal,)).fetchall()


def _nytt_elev(client, typ, pid, rubrik="Elevärende"):
    data = {"typ": typ, "rubrik": rubrik, "person_id": str(pid), **({"allvar": "Upprepad kränkning"} if typ == "KRANKNING" else {})}
    r = client.post("/api/arenden", data=data, headers=cid(client))
    assert r.status_code == 200, r.text[:300]
    return r.json()["id"]


def _nr(db, aid):
    return rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))


def _alias_i(cell):
    return [a.get_text(strip=True) for a in cell.select('a[href^="/huvudman/personer/"]')]


def _rad_for(s, valjare, arende_nr):
    rader_ = [tr for tr in s.select(f"{valjare} tbody tr") if arende_nr in tr.get_text()]
    assert rader_, (valjare, arende_nr)
    return rader_[0]


@pytest.fixture
def ai(monkeypatch):
    from diarium import agent

    async def ask_llm(prompt, system, schema, tank=False):
        return {"strangar": []} if "strangar" in schema["properties"] else {}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)


def test_styrelsens_meny_idag_sok_handbok_och_roller(env):
    """M8–M10: huvudmenyns 5 val, Idags sektioner, fritext/sort i /huvudman/sok, handbok och T3 roller."""
    from test_huvudman_ansvar import anmalt_arende
    client, db = env
    _aid, rid = anmalt_arende(client, db)
    _byt(client, "ADMIN")
    kid, knr = _klagomal(client)
    _byt(client, "HUVUDMAN")

    # M8: menyn och aktivt val på varje sida.
    for sida, aktiv in (("/huvudman", "Idag"), ("/klagomal", "Idag"), ("/skapa", "Skapa"),
                        ("/huvudman/sok", "Sök"), ("/huvudman/personer", "Sök"), ("/huvudman/statistik", "Statistik")):
        meny = _html(client, sida).select_one('nav[aria-label="Huvudmeny"]')
        lankar = [a.get_text(strip=True) for a in meny.find_all("a")]
        assert lankar == ["Idag", "Skapa", "Sök", "Elevärenden", "Statistik"], lankar
        assert meny.select_one('a[aria-current="page"]').get_text(strip=True) == aktiv, sida

    # M9: Idag har Att göra, Anmälningar, Klagomål, Incidenter (fällbara details-kort, beslut av användaren 2026-12-15).
    s_idag = _html(client, "/huvudman")
    assert s_idag.h1.get_text(strip=True) == "Idag"
    assert [x["id"] for x in s_idag.select("main > section.kort[id], main > details.kort[id]")][:4] == ["att-gora", "anmalningar", "klagomal-idag", "incidenter"]
    kl = s_idag.find(id="klagomal-idag")
    assert kl.find("a", href=f"/klagomal/{kid}", string=knr) and "Klagomål till huvudman" in kl.get_text(" ")
    assert "Väntar på styrelsen" not in s_idag.get_text(" ")

    # M10: Sök hittar anmälan och klagomål, sortfilter och tomt svar.
    c = sqlite3.connect(db)
    anr = c.execute("SELECT a.arende_nr FROM huvudman_anmalan h JOIN arende a ON a.id = h.arende_id WHERE h.id = ?",
                    (rid,)).fetchone()[0]
    c.close()
    s = BeautifulSoup(client.get("/huvudman/sok", params={"q": anr}).text, "html.parser")
    traffar = s.select("#sok-traffar tbody tr")
    assert traffar and any(tr.find("a", href=f"/huvudman/{rid}") for tr in traffar)
    s = BeautifulSoup(client.get("/huvudman/sok", params={"q": knr}).text, "html.parser")
    assert s.select_one(f'#sok-traffar a[href="/klagomal/{kid}"]')
    s = BeautifulSoup(client.get("/huvudman/sok", params={"sort": "KLAGOMAL"}).text, "html.parser")
    assert {tr.select_one(".sok-sort").get_text(strip=True) for tr in s.select("#sok-traffar tbody tr")} == {"Klagomål till huvudman"}
    assert s.select_one("#sok-sort option[selected]")["value"] == "KLAGOMAL"
    assert "Inga träffar" in BeautifulSoup(client.get("/huvudman/sok", params={"q": "finnsintenagonstans"}).text,
                                           "html.parser").select_one("#sok-resultat").get_text(" ")

    # Handboken.
    t_hb = _html(client, "/hjalp/handbok/huvudman").get_text(" ")
    assert "Idag" in t_hb and "Sök" in t_hb

    # T3: andra roller får inte söka på /huvudman/sok.
    for roll in ("BESLUTSFATTARE", "REVISOR", "EHT"):
        _byt(client, roll)
        assert client.get("/huvudman/sok").status_code == 403


def test_sok_visar_inga_namn(env):
    """M10: Sök visar inga elev- eller vårdnadshavarnamn och sökning på namn ger inga träffar."""
    from test_huvudman_ansvar import anmalt_arende
    client, db = env
    anmalt_arende(client, db)
    _byt(client, "ADMIN")
    c = sqlite3.connect(db)
    elev = c.execute("SELECT namn FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND length(namn) > 4 ORDER BY id").fetchone()[0]
    vh = c.execute("SELECT namn FROM person WHERE typ = 'VARDNADSHAVARE' AND aktiv = 1 AND length(namn) > 4 ORDER BY id").fetchone()[0]
    c.close()
    kid, _knr = _klagomal(client, rubrik=f"Klagomål från {vh} om bemötandet av {elev}")
    for roll, n in (("ELEV", elev), ("VARDNADSHAVARE", vh)):
        assert client.post(DELTAGARE_VAG.format(aid=kid), data={"roll": roll, "namn": n}, headers=_h(client)).status_code == 200
    _byt(client, "HUVUDMAN")
    s = _html(client, "/huvudman/sok")
    assert len(s.select("#sok-traffar tbody tr")) >= 2
    assert s.select_one(f'#sok-traffar a[href="/klagomal/{kid}"]')
    text = s.select_one("main").get_text(" ")
    c = sqlite3.connect(db)
    namn = [r[0] for r in c.execute("SELECT namn FROM person WHERE length(namn) > 4")]
    namn += [r[0] for r in c.execute("SELECT namn FROM arende_deltagare WHERE namn IS NOT NULL AND length(namn) > 4")]
    c.close()
    assert elev in namn and vh in namn
    for n in namn:
        assert n not in text, n
    assert not BeautifulSoup(client.get("/huvudman/sok", params={"q": elev}).text, "html.parser").select("#sok-traffar tbody tr")


def test_alias_stabilitet_personer_och_anmalan(env):
    """Tidigare test_huvudman_alias.py (H1–H4): stabila alias i alla ärenden, /huvudman/personer, noll namn, och anmälan."""
    client, db = env
    (p1, namn1, klass1), (p2, namn2, _), (p3, _namn3, _) = _elever(db, 3)

    # Skapa först två ärenden (p2, p1), kontrollera aliasen, lägg sedan till p3 + p1 igen → alias ändras aldrig & COUNT == 3.
    logga_in(client, "EHT")
    a_p2 = _nytt_elev(client, "FRANVARO", p2, "Frånvaro under hösten")
    a1 = _nytt_elev(client, "KRANKNING", p1, "Kränkande behandling på rasten")
    logga_in(client, "HUVUDMAN")
    s0 = _html(client, "/elevarenden")
    alias1 = _alias_i(_rad_for(s0, "#ovriga-lista", _nr(db, a1)))
    alias2 = _alias_i(_rad_for(s0, "#ovriga-lista", _nr(db, a_p2)))
    assert len(alias1) == 1 and re.fullmatch(r"Elev \d+", alias1[0]), alias1
    assert len(alias2) == 1 and alias2 != alias1

    logga_in(client, "EHT")
    _nytt_elev(client, "KRANKNING", p3, "Kränkande behandling")
    a2 = _nytt_elev(client, "ELEVHALSA", p1, "Stöd i matematik")
    assert client.post(DELTAGARE_VAG.format(aid=a_p2), data={"roll": "ELEV", "namn": "Okänd Elevsson", "enhet": "7A"},
                       headers=cid(client)).status_code == 200

    logga_in(client, "HUVUDMAN")
    s1 = _html(client, "/elevarenden")
    assert _alias_i(_rad_for(s1, "#ovriga-lista", _nr(db, a1))) == alias1
    assert _alias_i(_rad_for(s1, "#ovriga-lista", _nr(db, a2))) == alias1, "samma person, samma alias"
    assert _alias_i(_rad_for(s1, "#ovriga-lista", _nr(db, a_p2))) == alias2, "oförändrat alias, okänd får inget"

    # Sidan Personer: flest ärenden först, och att titta skriver inga nya alias.
    antal = rader(db, "SELECT COUNT(*) FROM huvudman_alias")
    s_p = _html(client, "/huvudman/personer")
    assert rader(db, "SELECT COUNT(*) FROM huvudman_alias") == antal == 3
    forsta = s_p.select_one("#personer-lista tbody tr")
    assert _alias_i(forsta) == alias1 and "2" in forsta.select_one(".antal").get_text()
    assert "Okänd" not in s_p.get_text() and "Elevsson" not in s_p.get_text()
    lank = forsta.select_one('a[href^="/huvudman/personer/"]')["href"]
    assert re.fullmatch(r"/huvudman/personer/elev-\d+", lank), lank
    lista = _html(client, lank).select_one("#person-arenden").get_text(" ", strip=True)
    assert _nr(db, a1) in lista and _nr(db, a2) in lista and _nr(db, a_p2) not in lista
    assert "Kränkande behandling" in lista and "Elevhälsa" in lista

    # Namnen står inte på någon av huvudmannens sidor + 404/403 på ogiltiga adresser.
    for vag in (*HUVUDMANNENS_SIDOR, lank):
        text = _html(client, vag).select_one("main").get_text(" ", strip=True)
        for hemligt in (namn1, namn2, *namn1.split(), *namn2.split(), "Okänd Elevsson"):
            assert hemligt not in text, (vag, hemligt)
        assert klass1 not in re.findall(r"\b\d{1,2}[A-Z]\b", text), (vag, klass1)
    assert client.get("/huvudman/personer/elev-99999").status_code == 404
    assert client.get("/huvudman/personer/nagot-annat", follow_redirects=False).status_code in (403, 404)

    # Anmälan till huvudmannen visar samma alias och länkar från personens sida.
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{a1}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 200
    rid = rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ?", (a1,))
    logga_in(client, "HUVUDMAN")
    assert _alias_i(_rad_for(_html(client, "/huvudman"), "#huvudman-lista", _nr(db, a1))) == alias1
    s_anm = _html(client, f"/huvudman/{rid}")
    assert _alias_i(s_anm.select_one("#huvudman-anmalan")) == alias1
    assert namn1 not in s_anm.get_text() and namn1.split()[0] not in s_anm.select_one("main").get_text()
    assert _html(client, s_anm.select_one('#huvudman-anmalan a[href^="/huvudman/personer/"]')["href"]).select_one(
        f'#person-arenden a[href="/huvudman/{rid}"]')


def test_det_anonymiserade_arendet_har_alias_for_huvudmannen_och_bokstaver_for_revisorn(env, ai):
    """Tidigare test_huvudman_alias.py (H8): alias i anonymiserad kopia för huvudmannen, bokstäver för revisorn, roller 403."""
    client, db = env
    (p1, namn1, _), = _elever(db, 1)
    fornamn = namn1.split()[0]
    logga_in(client, "EHT")
    aid = _nytt_elev(client, "ELEVHALSA", p1, "Stöd i matematik")
    r = client.post(f"/api/arenden/{aid}/avsluta", headers=cid(client),
                    data={"anteckning": f"{namn1} fick stöd av specialpedagogen. {fornamn} klarar nu matematiken."})
    assert r.status_code == 200, r.text[:300]
    assert rader(db, "SELECT anonymiserad_at FROM arende WHERE id = ?", (aid,))
    # Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 34): kopian syns först när rektorn har godkänt den.
    godkann_anonym(db, aid)
    logga_in(client, "HUVUDMAN")
    alias = _alias_i(_rad_for(_html(client, "/elevarenden"), "#anonyma-lista", _nr(db, aid)))
    assert len(alias) == 1
    text = _html(client, f"/elevarenden/{aid}").select_one("main").get_text(" ", strip=True)
    assert f"{alias[0]} fick stöd" in text and f"{alias[0]} klarar nu" in text and "Elev A" not in text and fornamn not in text
    logga_in(client, "REVISOR")
    text_rev = _html(client, f"/elevarenden/{aid}").select_one("main").get_text(" ", strip=True)
    assert "Elev A fick stöd" in text_rev and alias[0] not in text_rev and fornamn not in text_rev
    s_rev = _html(client, "/elevarenden")
    assert not s_rev.select('a[href^="/huvudman/personer/"]') and alias[0] not in s_rev.get_text()
    assert client.get("/huvudman/personer", follow_redirects=False).status_code in (303, 403)
    for roll in ("ADMIN", "BESLUTSFATTARE", "EHT"):
        logga_in(client, roll)
        assert client.get("/huvudman/personer", follow_redirects=False).status_code in (303, 403), roll
