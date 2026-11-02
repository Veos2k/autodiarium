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


def test_utan_ansvarig_ar_samma_arenden_som_ingen_har_tagit(env):
    """Användaren 2026-11-02: "Ingen har tagit de här ärendena" sa 1 ärende och Öppna elevärenden "3 utan ansvarig".
    Ett ärende som anmälaren hanterar själv har en ansvarig: anmälaren."""
    import json
    import sqlite3
    client, db = env
    _otaget(client)
    vanlig = _otaget(client, "Anmälaren hanterar den")
    with sqlite3.connect(db) as c:  # förutsättning: en enstaka kränkning som anmälaren hanterar själv (eht_vanlig)
        c.execute("UPDATE arende SET anmalan_data = ? WHERE id = ?", (json.dumps({"spar": "ANMALAREN"}), vanlig))
    s = _eht(client)
    assert s.select_one("#utan-del > summary .eht-fall-antal").get_text() == "1 ärende"
    # Ändrat medvetet (användaren 2026-11-02): "utan ansvarig" är blå (info), inte samma bruna färg som "Senast i dag".
    assert s.select_one("#arenden > summary .bricka.info").get_text() == "1 utan ansvarig"
    rad = s.find(id="eht-arenden").find("a", href=f"/eht/arenden/{vanlig}").find_parent("tr")
    assert rad.find(attrs={"data-etikett": "Ansvarig"}).get_text().strip() == "Anmälaren"


def test_ta_ett_arende_som_redan_ar_ditt_andrar_inget(env):
    """Användaren 2026-11-02: chatten frågade två gånger om personen ville ta ärendet. Andra Ja gav "Någon annan
    ansvarar redan för ärendet", fast det var hen själv."""
    client, db = env
    aid = _otaget(client)
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    rader_fore = rader(db, "SELECT COUNT(*) FROM audit_logg")
    r = client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client))
    assert r.status_code == 200 and r.headers.get("HX-Redirect") == f"/eht/arenden/{aid}"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg") == rader_fore, "inget ändras, inget loggas"
    byt(client, "BESLUTSFATTARE")
    r = client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client))
    assert r.status_code == 409 and "Någon annan" in r.json()["detail"], "någon annan får fortfarande nej"
    # Chatten frågar inte den som redan ansvarar.
    import sqlite3
    from diarium import eht_chatt
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    eva = {"id": id_for_roll(db, "EHT"), "roll": "EHT"}
    svar, fraga = eht_chatt.bekrafta(c, eva, f"/eht/arenden/{aid}", "ta_arende", {})
    assert fraga is None and "Du ansvarar redan" in svar["fel"]
    # Två likadana frågor i samtalet: ett Ja gör båda klara (app.js).
    js = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    assert "Klart. Det är redan gjort." in js


def test_chattens_svar_ligger_inte_over_varandra_och_knappen_har_luft():
    """Användaren 2026-11-02 (skärmbilder): i Fråga AI låg ett långt svar över nästa fråga, och hörnet på knappen Jag
    tar ärendet klipptes. Raderna i chattens logg ska vara så höga som sitt innehåll (grid-auto-rows: max-content), och
    knappen ska ha luft inne i kortet, som har overflow: hidden."""
    import re
    css = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.css"), encoding="utf-8").read()
    logg = re.search(r"#chatt-logg \{([^}]*)\}", css).group(1)
    assert "grid-auto-rows: max-content" in logg
    ta = re.search(r"\.ta-kort \.ta-form \{([^}]*)\}", css).group(1)
    assert "padding" in ta and "margin: 0" in ta
