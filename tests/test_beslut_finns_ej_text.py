"""Beslutet om avslag när handlingen inte finns: texten som personen får (granskning av användaren 2026-11-12).

Fel som hittades: platserna stod två gånger ("diariet, … och diariet, … (sökord: …)"), Skäl och Skolans överväganden
sa samma sak, och hänvisningen till delegationsbeslutet var databasens id ("(handling 18)"), inte diarienumret.
Sökorden hör inte till beslutet: AI-stödets sökord kan innehålla en elevs namn och klass (jämför
test_beslut_dokument: "Elsa" står aldrig i ett beslut). Allt via sidorna (AGENTS.md T1, T4).
"""
import os
import re
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _rad(db, sql, *args):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, args).fetchone()
    finally:
        c.close()


def _beslut_utan_handlingar(client, db):
    """Registratorn tömmer listan i en begäran med sökord; den som får besluta fattar beslutet med det förifyllda fältet."""
    bid = _rad(db, "SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                   "AND b.status = 'NY' AND (COALESCE(b.ai_sokord, '') NOT IN ('', '[]') OR COALESCE(b.sokord, '') "
                   "NOT IN ('', '[]')) ORDER BY b.id DESC")[0]
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    for hid in [x["value"] for x in s.select("#valda form input[name=handling_id]")]:
        assert client.post(f"/api/begaran/{bid}/ta-bort", data={"handling_id": hid}, headers=_h(client)).status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    sokta = s.select_one("details#inga-handlingar textarea#inga-sokta").get_text().strip()
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"beslut": "1", "sokta": sokta}, headers=_h(client))
    assert r.status_code == 200, r.text[:300]
    text = _rad(db, "SELECT f.extraherad_text FROM beslut b JOIN fil f ON f.id = b.dokument_fil_id "
                    "WHERE b.arende_id = (SELECT arende_id FROM begaran WHERE id = ?) ORDER BY b.id DESC", bid)[0]
    return bid, sokta, text


def test_faltet_har_inte_sokorden(env):
    client, db = env
    bid, sokta, _ = _beslut_utan_handlingar(client, db)
    assert sokta.startswith("diariet") and "sökord" not in sokta, sokta


def test_platserna_star_en_gang_och_utan_sokord(env):
    client, db = env
    _, sokta, t = _beslut_utan_handlingar(client, db)
    skal = t.split("## Skäl", 1)[1].split("##", 1)[0]
    assert skal.count("diariet") == 1, skal
    assert "sökord" not in t and "Elsa" not in t and "4B" not in t
    assert "Vi har sökt efter den begärda handlingen där den skulle kunna finnas: " + sokta + "." in skal


def test_overvagandena_upprepar_inte_skalen(env):
    client, db = env
    _, _, t = _beslut_utan_handlingar(client, db)
    assert t.count("Handlingen finns inte hos oss.") == 1, t
    over = t.split("## Skolans överväganden", 1)[1].split("Beslutet har fattats", 1)[0].strip()
    assert over == "Begäran gäller en handling som vi inte har. Därför finns det ingen sekretess att pröva."


def test_delegationsbeslutet_anges_med_diarienummer(env):
    client, db = env
    _, _, t = _beslut_utan_handlingar(client, db)
    lopnr = _rad(db, "SELECT h.lopnr FROM delegation d JOIN handling h ON h.id = d.handling_id WHERE d.status = 'GALLER'")[0]
    assert lopnr and f"med stöd av delegationsbeslut {lopnr}." in t, t
    assert not re.search(r"\(handling \d+\)", t)
