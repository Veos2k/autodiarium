"""Fel från genomgången 2026-12-05 (docs/plan/2026-12-05_genomgang_fel.md), området begäran: G18–G23."""
from urllib.parse import unquote

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _post(client, url, data=None, **kw):
    return client.post(url, data=data or {}, headers={"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"},
                       **kw)


def html(client, url):
    r = client.get(url)
    assert r.status_code == 200, r.text
    return BeautifulSoup(r.text, "html.parser")


def test_g18_kvittot_efter_godkann_markerade_raknar_handlingarna(env):
    """G18: "Godkänn markerade (8)" gav kvittot "Handlingen är granskad och godkänd" (en handling)."""
    client, _ = env
    logga_in(client, "ADMIN")
    form = html(client, "/").find("form", id="granska-form")
    ids = [i["value"] for i in form.find_all("input", attrs={"name": "handling_ids"}) if i.has_attr("checked")]
    assert len(ids) > 1
    r = _post(client, form["hx-post"], {"handling_ids": ids})
    assert r.status_code == 200, r.text
    assert unquote(r.headers["x-klart"]) == f"Klart. {len(ids)} handlingar är granskade och godkända."
    # En enda handling har kvar sitt kvitto i singular.
    form = html(client, "/").find("form", id="granska-form")
    en = form.find("input", attrs={"name": "handling_ids"})["value"]
    r = _post(client, form["hx-post"], {"handling_ids": [en]})
    assert r.status_code == 200, r.text
    assert unquote(r.headers["x-klart"]) == "Klart. Handlingen är granskad och godkänd."


# --- G19: registerutdrag, AI-stödet söker igen när namn och e-post fylls i --------------------------------------------
import asyncio  # noqa: E402
import json  # noqa: E402


async def _mcp(namn, args):
    from diarium.mcp_server import mcp
    return json.loads(json.dumps(mcp._tool_manager._tools[namn].fn(**args), default=str))


def _sokningar(lista):
    """Skriptad modell (ingen riktig AI): ger inga egna sökord och väljer inget, och sparar varje begärd sökning."""
    async def llm(prompt, system_prompt=None, schema=None, **kw):
        props = (schema or {}).get("properties", {})
        if "sokord" in props:
            return {"sokord": [], "onskad_form": "", "sokande": "", "anteckning": "", "klar": True}
        if "val" in props:
            return {"val": []}
        return {}

    async def call_tool(namn, args):
        if namn == "begaran_sok":
            lista.append(args["fraga"])
        return await _mcp(namn, args)
    return llm, call_tool


def test_g19_registerutdrag_soker_igen_nar_namn_och_e_post_fylls_i(env, monkeypatch):
    """G19: AI-stödet sökte innan namn och e-post fanns och sökte sedan aldrig igen. Nu söker det igen med uppgifterna."""
    from diarium import mcp_server
    from diarium.agent import begaran_forslag_once
    monkeypatch.setattr(mcp_server, "_check_rate", lambda: None)
    client, _ = env
    logga_in(client, "ADMIN")
    r = _post(client, "/api/begaran", {"text": "Vill ha alla uppgifter ni har om mig.", "kanal": "TELEFON", "typ": "GDPR"})
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    sokt, sokt_igen = [], []
    asyncio.run(begaran_forslag_once(*_sokningar(sokt)[::-1]))
    assert sokt == []
    assert html(client, f"/begaran/{bid}").find(id="ai-inga-sokord"), "inget att söka på ännu"

    r = _post(client, f"/api/begaran/{bid}/uppgifter", {"sokande": "Nils Nilsson", "kontakt": "nils.n@example.se"})
    assert r.status_code == 200, r.text
    asyncio.run(begaran_forslag_once(*_sokningar(sokt_igen)[::-1]))
    assert set(sokt_igen) >= {"nils.n@example.se", "Nils Nilsson"}
    ruta = html(client, f"/begaran/{bid}").select_one(".ai-ruta")
    assert {"nils.n@example.se", "Nils Nilsson"} <= {x.get_text(strip=True) for x in ruta.select(".sokord")}, ruta

    # Samma uppgifter igen (till exempel autospara) ger ingen ny sökning.
    r = _post(client, f"/api/begaran/{bid}/uppgifter", {"sokande": "Nils Nilsson", "kontakt": "nils.n@example.se"})
    sokt_tredje = []
    asyncio.run(begaran_forslag_once(*_sokningar(sokt_tredje)[::-1]))
    assert sokt_tredje == []


def test_g19_demons_registerutdrag_visar_vad_ai_stodet_sokte_pa(env):
    """G19 i demon: begäran 2026-0002 sade "hade inget namn och ingen e-postadress", fast mejlet har båda. AI-stödet
    söker alltid på avsändarens adress (BV9), så demon visar nu det som AI-stödet faktiskt gör."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = html(client, "/begaran/2")
    assert not s.find(id="ai-inga-sokord")
    assert "anders.berg@example.se" in [x.get_text(strip=True) for x in s.select(".ai-ruta .sokord")]


# --- G20, G23: Statistik för begäranden ---------------------------------------------------------------------------
from datetime import datetime, timedelta  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402


def _begaran_fakta(client):
    sek = html(client, "/statistik").select_one("section[aria-labelledby='st-begaran']")
    return {dt.get_text(strip=True): dt.find_next_sibling("dd").get_text(" ", strip=True) for dt in sek.select("dt")}


def test_g20_g23_inga_handlingar_ar_klar_i_tid_och_pagaende_raknas_inte(env):
    """G20: en begäran som avslutades med "Inga handlingar finns" räknades inte som klar, och de som pågår (inte sena)
    räknades som sena. Utfallet saknade raden. G23: "median 1 dagar"."""
    client, _ = env
    logga_in(client, "ADMIN")
    fore = _begaran_fakta(client)
    assert fore["Klara inom tidsmålet"] == "– ingen är klar eller försenad", fore  # seedens tre pågår, i tid
    r = _post(client, "/api/begaran", {"text": "Protokollen från 1990.", "kanal": "TELEFON", "typ": "TF"})
    bid = r.json()["id"]
    igar = (datetime.now(ZoneInfo("Europe/Stockholm")) - timedelta(days=1, minutes=5)).strftime("%Y-%m-%d %H:%M")
    r = _post(client, f"/api/begaran/{bid}/registrering", {"text": "Protokollen från 1990.", "kanal": "TELEFON",
                                                          "typ": "TF", "mottagen_at": igar})
    assert r.status_code == 200, r.text
    svar = "Vi har inga protokoll från 1990."
    assert _post(client, f"/api/begaran/{bid}/inga-handlingar", {"sokta": "Diariet", "svar": svar}).status_code == 200
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": svar}).status_code == 200
    f = _begaran_fakta(client)
    assert f["Klara inom tidsmålet"] == "100 % 1 av 1 som är klara eller försenade", f
    assert "Inga handlingar fanns: 1" in f["Utfall"], f
    assert f["Handläggningstid, median"] == "1 dag", f


# --- G21: Från före 2027 syns på begäran och beslutssidan ----------------------------------------------------------
def test_g21_fore_2027_syns_pa_begaran_och_beslut(env):
    """G21 (bo-B9): handlingen var "Från före 2027 (inte allmän)" men beslutssidan sa bara "Offentlig – kan lämnas ut"."""
    client, db = env
    import sqlite3
    hid = sqlite3.connect(db).execute("SELECT bh.handling_id FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
                                      "WHERE bh.begaran_id = 1 AND h.allman_status = 'FORE_2027'").fetchone()[0]
    logga_in(client, "BESLUTSFATTARE")
    s = html(client, "/beslut/1")
    rad = s.select_one(f"#h1-{hid}")
    assert "Från före 2027 (inte allmän)" in rad.select_one("summary").get_text(" ")
    assert "Handlingen är från före 2027 och är inte allmän." in rad.select_one(".fore-2027").get_text(" ")
    b = html(client, "/begaran/1")
    assert "Från före 2027 (inte allmän)" in b.select_one("table.kortlista").get_text(" ")


# --- G22: Sök, Bläddra och Statistik räknar samma handlingar, eller säger vad de räknar -----------------------------
def _sok_antal(client):
    import re as _re
    return int(_re.search(r"(\d+)", html(client, "/sok").select_one("#sok-antal, .sok-antal").get_text()).group(1))


def test_g22_bladdra_raknar_handlingar_utan_process_och_visar_diarienumret(env):
    """G22 (bo-B10): Bläddra räknade bara handlingar med process och visade löpnumret i stället för diarienumret."""
    client, db = env
    import sqlite3
    c = sqlite3.connect(db)
    synliga = c.execute("SELECT COUNT(*) FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL").fetchone()[0]
    logga_in(client, "ADMIN")
    # En ny handling har ingen process förrän AI-stödet eller registratorn sätter en (rita: "saknar process").
    r = client.post("/api/upload", files={"file": ("brev.txt", "Hej, en fråga om skolskjutsen.".encode(), "text/plain")},
                    headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 200, r.text
    synliga += 1
    utan = sqlite3.connect(db).execute("SELECT COUNT(*) FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL "
                                      "AND process_kod IS NULL").fetchone()[0]
    assert utan
    s = html(client, "/bladdra")
    fakta = s.select_one(".bladdra-fakta").get_text(" ", strip=True)
    assert fakta.startswith(f"{synliga} handlingar"), fakta
    assert f"{utan} handling" in s.select_one(".bladdra-hero-text").get_text(" ") and "finns bara i Sök" in s.text
    rad = s.select_one(".bladdra-handlingar small").get_text(strip=True)
    import re as _re
    assert _re.fullmatch(r"\d{4}-\d{4}-\d{5}|\d{4}-\d{5}", rad), rad


def test_g22_statistik_kranking_raknar_inte_hela_elevhalsan(env):
    """G22: Statistik räknade alla handlingar i process 3.3 Elevhälsa som kränkande behandling."""
    client, db = env
    import sqlite3
    from diarium.statistik import krankande_per_period
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    hid = c.execute("SELECT id FROM handling WHERE gallrad_at IS NULL AND arende_id IS NULL ORDER BY id").fetchone()[0]
    fore = sum(krankande_per_period(c, "2000-01-01", "2100-01-01", "ar")["values"])
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/handlingar/{hid}", {"process_kod": "3.3"}).status_code == 200
    c2 = sqlite3.connect(db)
    c2.row_factory = sqlite3.Row
    assert c2.execute("SELECT process_kod FROM handling WHERE id = ?", (hid,)).fetchone()[0] == "3.3"
    assert sum(krankande_per_period(c2, "2000-01-01", "2100-01-01", "ar")["values"]) == fore
    sek = html(client, "/statistik").select_one("section[aria-labelledby='st-krankning']")
    assert "Handlingar i ärenden om kränkande behandling" in sek.get_text(" ")
