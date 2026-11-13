"""Huvudmannen ser allt anonymt, men känner igen samma person i flera ärenden (användaren 2026-11-12).

Plan: docs/plan/2026-11-12_huvudmannen_anonymt.md, regel H1–H4 och H8. Varje person i skolregistret har ett alias för
huvudmannen (Elev 17). Samma alias på alla huvudmannens sidor, och sidan Personer visar ärendena per alias.
Via HTTP (AGENTS.md T1), med revisorn som inte får aliasen (T3), och med kontroll att namnen inte står någonstans (T4).
AI-stödet är falskt: testerna når aldrig modellen.
"""
import os
import re
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import DELTAGARE_VAG, cid, env, logga_in, rader  # noqa: E402,F401

HUVUDMANNENS_SIDOR = ("/huvudman", "/huvudman/personer", "/elevarenden", "/klagomal")


def html(client, vag):
    r = client.get(vag)
    assert r.status_code == 200, (vag, r.status_code, r.text[:200])
    return BeautifulSoup(r.text, "html.parser")


def elever(db, antal=2):
    """Elever i skolregistret: (id, namn, klass)."""
    return sqlite3.connect(db).execute(
        "SELECT id, namn, klass FROM person WHERE typ = 'ELEV' AND aktiv = 1 ORDER BY id LIMIT ?", (antal,)).fetchall()


def nytt(client, typ, pid, rubrik="Elevärende"):
    data = {"typ": typ, "rubrik": rubrik, "person_id": str(pid), **({"allvar": "Upprepad kränkning"} if typ == "KRANKNING" else {})}
    r = client.post("/api/arenden", data=data, headers=cid(client))
    assert r.status_code == 200, r.text[:300]
    return r.json()["id"]


def nr(db, aid):
    return rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))


def alias_i(cell):
    return [a.get_text(strip=True) for a in cell.select('a[href^="/huvudman/personer/"]')]


def rad_for(s, valjare, arende_nr):
    rader_ = [tr for tr in s.select(f"{valjare} tbody tr") if arende_nr in tr.get_text()]
    assert rader_, (valjare, arende_nr)
    return rader_[0]


@pytest.fixture
def ai(monkeypatch):
    from diarium import agent

    async def ask_llm(prompt, system, schema, tank=False):
        return {"strangar": []} if "strangar" in schema["properties"] else {}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)


def test_samma_person_har_samma_alias_i_alla_arenden(env):
    client, db = env
    (p1, namn1, klass1), (p2, namn2, _) = elever(db)
    logga_in(client, "EHT")
    a1 = nytt(client, "KRANKNING", p1, "Kränkande behandling på rasten")
    a2 = nytt(client, "ELEVHALSA", p1, "Stöd i matematik")
    a3 = nytt(client, "FRANVARO", p2, "Frånvaro under hösten")
    # En deltagare utan koppling till skolregistret har ingen säker identitet: inget alias (regel H4).
    assert client.post(DELTAGARE_VAG.format(aid=a3), data={"roll": "ELEV", "namn": "Okänd Elevsson", "enhet": "7A"},
                       headers=cid(client)).status_code == 200
    logga_in(client, "HUVUDMAN")
    s = html(client, "/elevarenden")
    alias1 = alias_i(rad_for(s, "#ovriga-lista", nr(db, a1)))
    assert len(alias1) == 1 and re.fullmatch(r"Elev \d+", alias1[0]), alias1
    assert alias_i(rad_for(s, "#ovriga-lista", nr(db, a2))) == alias1, "samma person, samma alias"
    alias2 = alias_i(rad_for(s, "#ovriga-lista", nr(db, a3)))
    assert len(alias2) == 1 and alias2 != alias1, "en annan person har ett annat alias, och den okända har inget"
    # Sidan Personer: den som finns i flest ärenden står först.
    s = html(client, "/huvudman/personer")
    forsta = s.select_one("#personer-lista tbody tr")
    assert alias_i(forsta) == alias1 and "2" in forsta.select_one(".antal").get_text()
    assert "Okänd" not in s.get_text() and "Elevsson" not in s.get_text()
    # Personens sida: båda ärendena, med sort och personens del. Inget namn och ingen klass.
    lank = forsta.select_one('a[href^="/huvudman/personer/"]')["href"]
    assert re.fullmatch(r"/huvudman/personer/elev-\d+", lank), lank
    s = html(client, lank)
    lista = s.select_one("#person-arenden").get_text(" ", strip=True)
    assert nr(db, a1) in lista and nr(db, a2) in lista and nr(db, a3) not in lista
    assert "Kränkande behandling" in lista and "Elevhälsa" in lista
    # Namnen står inte på någon av huvudmannens sidor.
    for vag in (*HUVUDMANNENS_SIDOR, lank):
        text = html(client, vag).select_one("main").get_text(" ", strip=True)
        for hemligt in (namn1, namn2, *namn1.split(), *namn2.split(), "Okänd Elevsson"):
            assert hemligt not in text, (vag, hemligt)
        assert klass1 not in re.findall(r"\b\d{1,2}[A-Z]\b", text), (vag, klass1)
    assert client.get("/huvudman/personer/elev-99999").status_code == 404
    # Ändrat medvetet (S4): en väg utanför huvudmannens sidor ger en förklaring (403), inte en omdirigering (303).
    assert client.get("/huvudman/personer/nagot-annat", follow_redirects=False).status_code in (403, 404)


def test_aliaset_andras_aldrig(env):
    client, db = env
    (p1, _, _), (p2, _, _) = elever(db)
    logga_in(client, "EHT")
    a2 = nytt(client, "ELEVHALSA", p2)
    a1 = nytt(client, "ELEVHALSA", p1)
    logga_in(client, "HUVUDMAN")
    s = html(client, "/elevarenden")
    fore = (alias_i(rad_for(s, "#ovriga-lista", nr(db, a1))), alias_i(rad_for(s, "#ovriga-lista", nr(db, a2))))
    logga_in(client, "EHT")
    (p3, _, _) = elever(db, 3)[2]
    nytt(client, "KRANKNING", p3)
    nytt(client, "KRANKNING", p1)
    logga_in(client, "HUVUDMAN")
    s = html(client, "/elevarenden")
    assert (alias_i(rad_for(s, "#ovriga-lista", nr(db, a1))), alias_i(rad_for(s, "#ovriga-lista", nr(db, a2)))) == fore
    # Aliaset skapas när personen läggs i ärendet, inte när huvudmannen tittar: att titta skriver ingenting.
    antal = rader(db, "SELECT COUNT(*) FROM huvudman_alias")
    html(client, "/huvudman/personer")
    assert rader(db, "SELECT COUNT(*) FROM huvudman_alias") == antal == 3


def test_anmalan_till_huvudmannen_visar_alias(env):
    client, db = env
    (p1, namn1, _), = elever(db, 1)
    logga_in(client, "EHT")
    aid = nytt(client, "KRANKNING", p1, "Kränkande behandling på rasten")
    logga_in(client, "BESLUTSFATTARE")
    r = client.post(f"/api/eht/arenden/{aid}/huvudman", headers=cid(client))
    assert r.status_code == 200, r.text[:300]
    rid = rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ?", (aid,))
    logga_in(client, "HUVUDMAN")
    s = html(client, "/huvudman")
    alias = alias_i(rad_for(s, "#huvudman-lista", nr(db, aid)))
    assert len(alias) == 1
    s = html(client, f"/huvudman/{rid}")
    assert alias_i(s.select_one("#huvudman-anmalan")) == alias
    assert namn1 not in s.get_text() and namn1.split()[0] not in s.select_one("main").get_text()
    # Personens sida länkar till anmälan.
    s = html(client, s.select_one('#huvudman-anmalan a[href^="/huvudman/personer/"]')["href"])
    assert s.select_one(f'#person-arenden a[href="/huvudman/{rid}"]')


def test_det_anonymiserade_arendet_har_alias_for_huvudmannen_och_bokstaver_for_revisorn(env, ai):
    client, db = env
    (p1, namn1, _), = elever(db, 1)
    fornamn = namn1.split()[0]
    logga_in(client, "EHT")
    aid = nytt(client, "ELEVHALSA", p1, "Stöd i matematik")
    r = client.post(f"/api/arenden/{aid}/avsluta", headers=cid(client),
                    data={"anteckning": f"{namn1} fick stöd av specialpedagogen. {fornamn} klarar nu matematiken."})
    assert r.status_code == 200, r.text[:300]
    assert rader(db, "SELECT anonymiserad_at FROM arende WHERE id = ?", (aid,)), "kopian ska vara gjord"
    logga_in(client, "HUVUDMAN")
    alias = alias_i(rad_for(html(client, "/elevarenden"), "#anonyma-lista", nr(db, aid)))
    assert len(alias) == 1
    text = html(client, f"/elevarenden/{aid}").select_one("main").get_text(" ", strip=True)
    assert f"{alias[0]} fick stöd" in text and f"{alias[0]} klarar nu" in text, text[-400:]
    assert "Elev A" not in text and fornamn not in text
    # Revisorn: samma kopia med bokstäver, inga alias och ingen sida Personer (regel H8).
    logga_in(client, "REVISOR")
    s = html(client, f"/elevarenden/{aid}")
    text = s.select_one("main").get_text(" ", strip=True)
    assert "Elev A fick stöd" in text and alias[0] not in text and fornamn not in text
    s = html(client, "/elevarenden")
    assert not s.select('a[href^="/huvudman/personer/"]') and alias[0] not in s.get_text()
    assert client.get("/huvudman/personer", follow_redirects=False).status_code in (303, 403)
    for roll in ("ADMIN", "BESLUTSFATTARE", "EHT"):
        logga_in(client, roll)
        assert client.get("/huvudman/personer", follow_redirects=False).status_code in (303, 403), roll
