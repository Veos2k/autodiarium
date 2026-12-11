"""Säkerhetsgranskningen pass 03, punkt 39: styrelsen ser klagomålets tvättade text först när registratorn har läst
och godkänt den. AI-stödets lista kan vara tom eller fel, så en människa läser texten innan den lämnar skolan.

Via HTTP (AGENTS.md T1), med fel roll (T3), på det användaren ser (T4). AI-stödet är falskt.
"""
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_klagomal import _h, _klagomal  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

VANTAR = "Texten kontrolleras"


@pytest.fixture
def ai(monkeypatch):
    """AI-stödet hittar läraren men missar platsen "Ekbacken"."""
    from diarium import agent

    async def ask_llm(prompt, system, schema, tank=False):
        return {"strangar": ["Olle Olsson"]} if "strangar" in schema["properties"] else {}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _sida(client, vag):
    r = client.get(vag)
    assert r.status_code == 200, (vag, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def _post(client, aid, **data):
    return client.post(f"/api/klagomal/{aid}/tvatt", data=data, headers=_h(client))


def test_styrelsen_ser_texten_forst_nar_registratorn_har_godkant_den(env, ai):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client, rubrik="Klagomål på rasterna")
    r = client.post(f"/api/klagomal/{aid}/falt", data={"vad": "Olle Olsson skrek på rasten vid Ekbacken"},
                    headers=_h(client))
    assert r.status_code == 200, r.text[:200]
    _byt(client, "HUVUDMAN")
    client.get(f"/klagomal/{aid}")  # tvätten körs i bakgrunden
    text = _sida(client, f"/klagomal/{aid}").select_one("main").get_text(" ", strip=True)
    assert VANTAR in text and "Ekbacken" not in text and "skrek" not in text, "AI-stödet är klart, men ingen har läst"
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "underlag"}, headers=_h(client)).status_code == 409
    # Bara registratorn godkänner: inte styrelsen, inte rektorn, inte revisorn.
    for roll in ("HUVUDMAN", "BESLUTSFATTARE", "REVISOR"):
        _byt(client, roll)
        assert _post(client, aid, summa="x").status_code == 403, roll
    _byt(client, "ADMIN")
    idag = _sida(client, "/").select_one("#att-gora")
    assert idag.select_one(f'a[href="/arenden/{aid}#klagomal-tvatt"]'), idag.get_text(" ")[:400]
    ruta = _sida(client, f"/arenden/{aid}").select_one("#klagomal-tvatt")
    rad = next(tr for tr in ruta.select("tbody tr") if "Olle Olsson skrek" in tr.get_text(" "))
    tvattad = rad.select("td")[0].get_text(" ")
    assert "[borttaget]" in tvattad and "skrek på rasten vid Ekbacken" in tvattad and "Olle" not in tvattad, \
        "det styrelsen ser, bredvid originalet"
    summa = ruta.select_one("#klagomal-tvatt-godkann input[name=summa]")["value"]
    # Registratorn ser platsen och tar bort den: texten ändras och är inte godkänd än.
    assert _post(client, aid, summa=summa, dolj=" ").status_code == 400
    r = _post(client, aid, summa=summa, dolj="Ekbacken")
    assert r.status_code == 200 and r.json()["godkand"] is False, r.text[:200]
    from urllib.parse import unquote
    assert "Läs texten igen" in unquote(r.headers["X-Klart"])
    assert _post(client, aid, summa=summa).status_code == 409, "den gamla summan gäller inte texten som den är nu"
    ruta = _sida(client, f"/arenden/{aid}").select_one("#klagomal-tvatt")
    assert "Ekbacken" not in " ".join(tr.select("td")[0].get_text() for tr in ruta.select("tbody tr"))
    r = _post(client, aid, summa=ruta.select_one("#klagomal-tvatt-godkann input[name=summa]")["value"])
    assert r.status_code == 200 and r.json()["godkand"] is True, r.text[:200]
    assert not _sida(client, f"/arenden/{aid}").select_one("#klagomal-tvatt")
    assert not _sida(client, "/").select_one(f'#att-gora a[href="/arenden/{aid}#klagomal-tvatt"]')
    logg = sqlite3.connect(db).execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'klagomal' AND rad_id = ? "
                                       "AND kanal = 'anonym' AND aktor_typ = 'ANVANDARE'", (str(aid),)).fetchone()[0]
    assert logg == 2, "båda stegen loggas"
    _byt(client, "HUVUDMAN")
    text = _sida(client, f"/klagomal/{aid}").select_one("main").get_text(" ", strip=True)
    assert VANTAR not in text and "skrek på rasten vid [borttaget]" in text and "Olle" not in text
    # Ändras texten, ska den läsas igen.
    _byt(client, "ADMIN")
    client.post(f"/api/klagomal/{aid}/falt", data={"vad": "Olle Olsson skrek igen"}, headers=_h(client))
    _byt(client, "HUVUDMAN")
    client.get(f"/klagomal/{aid}")
    text = _sida(client, f"/klagomal/{aid}").select_one("main").get_text(" ", strip=True)
    assert VANTAR in text and "igen" not in text
