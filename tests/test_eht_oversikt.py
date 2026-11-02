"""Översikten på /eht (användaren 2026-11-02): listorna är hopfällda från början och visar det viktigaste i rubriken,
systemet minns för varje person om en lista är öppen (också nästa gång hen loggar in), och "Jag tar ärendet" stannar
på sidan så att kortet flyttar upp till Väntar på dig.

Allt via HTTP (AGENTS.md T1), med fel roll (T3), avgränsat till sin del av sidan (T4).
"""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401
from test_eht import byt  # noqa: E402

VAG = "/api/konto/oppna-delar"


def _eht(client):
    return BeautifulSoup(client.get("/eht").text, "html.parser")


def _otaget(client, rubrik="Ett otaget elevärende"):
    byt(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": "KRANKNING", "allvar": "Allvarlig kränkning"},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    byt(client, "EHT")
    return r.json()["id"]


def test_listorna_ar_hopfallda_och_visar_det_viktigaste(env):
    client, db = env
    aid = _otaget(client)
    s = _eht(client)
    for del_id in ("vantar", "utan-del", "arenden"):
        d = s.find("details", id=del_id)
        assert d is not None and not d.has_attr("open"), f"{del_id} är hopfälld från början"
    assert s.select_one("#utan-del > summary .eht-fall-antal").get_text() == "1 ärende"
    assert s.select_one("#arenden > summary").find(string=lambda t: t and "utan ansvarig" in t)
    assert s.select_one("#vantar > summary .eht-fall-antal").get_text() == "0 uppgifter"
    # Kortet för ett otaget ärende ser ut som de egna, utan uppgifter, med knappen.
    kort = s.select_one(f"#utan-del article.vantar-grupp.ta-kort#kort-{aid}")
    assert kort and not kort.select(".vantar-uppgifter")
    assert kort.find("form", attrs={"hx-post": f"/api/eht/arenden/{aid}/ta?stanna=1", "data-ta-kort": str(aid)})
    # En sökning visar alltid träffarna.
    assert BeautifulSoup(client.get("/eht?q=otaget").text, "html.parser").find("details", id="arenden").has_attr("open")


def test_jag_tar_arendet_stannar_pa_sidan_och_kortet_flyttar_upp(env):
    client, db = env
    aid = _otaget(client)
    r = client.post(f"/api/eht/arenden/{aid}/ta?stanna=1", headers=cid(client))
    assert r.status_code == 200 and r.headers.get("HX-Refresh") == "true" and "HX-Redirect" not in r.headers
    s = _eht(client)
    assert s.select_one(f"#vantar article#kort-{aid} .vantar-uppgifter"), "nu med uppgifterna, under Väntar på dig"
    assert not s.find(id="utan-del"), "ingen otagen kvar"
    # Från ärendets sida går man till ärendet som förut.
    aid2 = _otaget(client, "Ett till")
    r = client.post(f"/api/eht/arenden/{aid2}/ta", headers=cid(client))
    assert r.headers.get("HX-Redirect") == f"/eht/arenden/{aid2}"


def test_systemet_minns_om_listan_ar_oppen_for_personen(env):
    client, db = env
    logga_in(client, "EHT")
    assert client.post(VAG, data={"nyckel": "eht-vantar", "oppen": "1"}, headers=cid(client)).status_code == 204
    assert _eht(client).find("details", id="vantar").has_attr("open")
    # Nästa inloggning: fortfarande öppen.
    client.cookies.clear()
    logga_in(client, "EHT")
    assert _eht(client).find("details", id="vantar").has_attr("open")
    assert client.post(VAG, data={"nyckel": "eht-vantar", "oppen": "0"}, headers=cid(client)).status_code == 204
    assert not _eht(client).find("details", id="vantar").has_attr("open")
    assert rader(db, "SELECT COUNT(*) FROM ui_minne WHERE anvandare_id = ?", (id_for_roll(db, "EHT"),)) == 1
    # Fel värden.
    for fel in ({"nyckel": "eht vantar", "oppen": "1"}, {"nyckel": "eht-vantar", "oppen": "ja"}, {"nyckel": "x" * 61, "oppen": "1"}):
        assert client.post(VAG, data=fel, headers=cid(client)).status_code == 400
    # Bara ens egen: rektorn har inte valt, så listan är hopfälld för hen.
    byt(client, "BESLUTSFATTARE")
    assert not _eht(client).find("details", id="vantar").has_attr("open")
    # Utan inloggning: 401. Utan CSRF-kod: 403.
    assert client.post(VAG, data={"nyckel": "eht-vantar", "oppen": "1"}).status_code == 403
    client.cookies.clear()
    assert client.post(VAG, data={"nyckel": "eht-vantar", "oppen": "1"}).status_code == 401
