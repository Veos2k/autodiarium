"""Översikten på /eht (användaren 2026-11-02): hopfällda listor, ui_minne per person, "Jag tar ärendet" stannar
på sidan, idempotens, och konsekvent räkning av ärenden utan ansvarig. Via HTTP (AGENTS.md T1, T3, T4)."""
import json
import os
import re
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_eht import byt  # noqa: E402
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401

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


def test_chattens_svar_ligger_inte_over_varandra_och_knappen_har_luft():
    """CSS-kontroll för #chatt-logg och .ta-kort .ta-form."""
    css = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.css"), encoding="utf-8").read()
    logg = re.search(r"#chatt-logg \{([^}]*)\}", css).group(1)
    assert "grid-auto-rows: max-content" in logg
    ta = re.search(r"\.ta-kort \.ta-form \{([^}]*)\}", css).group(1)
    assert "padding" in ta and "margin: 0" in ta


def test_listor_hopfallda_ta_arende_idempotens_och_ui_minne(env):
    """Hopfällda listor, ta?stanna=1, idempotent ta + eht_chatt + 409 för annan, och ui_minne per användare."""
    from diarium import eht_chatt
    client, db = env

    # 1. Listorna är hopfällda från början och visar det viktigaste; sökning öppnar arenden.
    aid = _otaget(client)
    s = _eht(client)
    for del_id in ("vantar", "utan-del", "arenden"):
        d = s.find("details", id=del_id)
        assert d is not None and not d.has_attr("open"), f"{del_id} är hopfälld från början"
    assert s.select_one("#utan-del > summary .eht-fall-antal").get_text() == "1 ärende"
    assert s.select_one("#arenden > summary").find(string=lambda t: t and "utan ansvarig" in t)
    assert s.select_one("#vantar > summary .eht-fall-antal").get_text() == "0 uppgifter"
    kort = s.select_one(f"#utan-del article.vantar-grupp.ta-kort#kort-{aid}")
    assert kort and not kort.select(".vantar-uppgifter")
    assert kort.find("form", attrs={"hx-post": f"/api/eht/arenden/{aid}/ta?stanna=1", "data-ta-kort": str(aid)})
    assert BeautifulSoup(client.get("/eht?q=otaget").text, "html.parser").find("details", id="arenden").has_attr("open")

    # 2. Jag tar ärendet (?stanna=1) stannar på sidan och kortet flyttar upp till Väntar på dig.
    r = client.post(f"/api/eht/arenden/{aid}/ta?stanna=1", headers=cid(client))
    assert r.status_code == 200 and r.headers.get("HX-Refresh") == "true" and "HX-Redirect" not in r.headers
    s2 = _eht(client)
    assert s2.select_one(f"#vantar article#kort-{aid} .vantar-uppgifter") and not s2.find(id="utan-del")

    # 3. Ta ett ärende som redan är ditt ändrar/loggar inget; annan får 409; chatten frågar inte igen.
    rader_fore = rader(db, "SELECT COUNT(*) FROM audit_logg")
    r_igen = client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client))
    assert r_igen.status_code == 200 and r_igen.headers.get("HX-Redirect") == f"/eht/arenden/{aid}"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg") == rader_fore
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    svar, fraga = eht_chatt.bekrafta(c, {"id": id_for_roll(db, "EHT"), "roll": "EHT"}, f"/eht/arenden/{aid}", "ta_arende", {})
    c.close()
    assert fraga is None and "Du ansvarar redan" in svar["fel"]
    js = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    assert "Klart. Det är redan gjort." in js

    # Från ärendesidan går ta med HX-Redirect; annan användare får 409 på redan taget.
    aid2 = _otaget(client, "Ett till")
    assert client.post(f"/api/eht/arenden/{aid2}/ta", headers=cid(client)).headers.get("HX-Redirect") == f"/eht/arenden/{aid2}"

    # 4. Systemet minns om listan är öppen per person + validering + 403/401.
    assert client.post(VAG, data={"nyckel": "eht-vantar", "oppen": "1"}, headers=cid(client)).status_code == 204
    assert _eht(client).find("details", id="vantar").has_attr("open")
    client.cookies.clear()
    logga_in(client, "EHT")
    assert _eht(client).find("details", id="vantar").has_attr("open")
    assert client.post(VAG, data={"nyckel": "eht-vantar", "oppen": "0"}, headers=cid(client)).status_code == 204
    assert not _eht(client).find("details", id="vantar").has_attr("open")
    assert rader(db, "SELECT COUNT(*) FROM ui_minne WHERE anvandare_id = ?", (id_for_roll(db, "EHT"),)) == 1
    for fel in ({"nyckel": "eht vantar", "oppen": "1"}, {"nyckel": "eht-vantar", "oppen": "ja"}, {"nyckel": "x" * 61, "oppen": "1"}):
        assert client.post(VAG, data=fel, headers=cid(client)).status_code == 400
    byt(client, "BESLUTSFATTARE")
    # Ändrat medvetet (D2, docs/plan/2026-12-22_granskning_design.md): listan är öppen från början när något väntar. Rektorn har
    # uppgifter och har inte valt själv, så elevhälsans hopfällda lista påverkar inte rektorns.
    s_bo = _eht(client).find("details", id="vantar")
    assert s_bo.select("li.vantar-uppgift") and s_bo.has_attr("open")
    r_ann = client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client))
    assert r_ann.status_code == 409 and "Någon annan" in r_ann.json()["detail"]
    assert client.post(VAG, data={"nyckel": "eht-vantar", "oppen": "1"}).status_code == 403
    client.cookies.clear()
    assert client.post(VAG, data={"nyckel": "eht-vantar", "oppen": "1"}).status_code == 401


def test_utan_ansvarig_ar_samma_arenden_som_ingen_har_tagit(env):
    """Ett ärende som anmälaren hanterar själv räknas inte som 'utan ansvarig'."""
    client, db = env
    _otaget(client)
    vanlig = _otaget(client, "Anmälaren hanterar den")
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende SET anmalan_data = ? WHERE id = ?", (json.dumps({"spar": "ANMALAREN"}), vanlig))
    s = _eht(client)
    assert s.select_one("#utan-del > summary .eht-fall-antal").get_text() == "1 ärende"
    assert s.select_one("#arenden > summary .bricka.info").get_text() == "1 utan ansvarig"
    rad = s.find(id="eht-arenden").find("a", href=f"/eht/arenden/{vanlig}").find_parent("tr")
    assert rad.find(attrs={"data-etikett": "Ansvarig"}).get_text().strip() == "Anmälaren"
