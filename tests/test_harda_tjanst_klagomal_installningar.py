"""Tester för säkerhets- och buggrättningar på tjänstebegäran, huvudmans klagomålsformulär och inställningar."""
import asyncio
import sqlite3

import pymupdf
import pytest
from bs4 import BeautifulSoup

from test_tjanst import BEGARAN, _h, _lamna, _markera, _ny, _roll, _sql, mejl  # noqa: F401
from test_ui_flows import env, logga_in  # noqa: F401


def test_eht_kan_inte_oppna_godtyckliga_diariefiler_eller_allmanna_arenden(env, mejl):
    """Alternativ A (2026-11-22): EHT får aldrig läsa godtyckliga fil-id:n eller allmänna diariehandlingar
    utanför elevärenden / 23 kap. 2 § OSL / process 3.3, och godtyckliga fil-id:n utan urval/signatur ger 404."""
    client, db = env
    tid = _ny(client, db)

    # Skapa en allmän HR-/diariehandling (process 3.4, typ ARENDE, ingen 23 kap. 2 § OSL)
    reg = _roll("ADMIN")
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Hemlig HR-lönelista för personalen")
    pdf = doc.tobytes()
    doc.close()
    r = reg.post(
        "/api/skapa/filer",
        files={"filer": ("lonelista.pdf", pdf, "application/pdf")},
        data={"riktning": "UPPRATTAD", "upprattad_av": "HR", "kanal": "EGEN"},
        headers=_h(reg),
    )
    assert r.status_code == 200
    hr_hid = r.json()["nya"][0]
    _sql(db, "UPDATE handling SET process_kod = '3.4', beskrivning = 'Lönelista personal' WHERE id = ?", (hr_hid,))
    hr_fid = _sql(db, "SELECT id FROM fil WHERE handling_id = ? LIMIT 1", (hr_hid,))[0]["id"]

    # 1. Direkt fil-id-gissning ska ge 404 för både EHT och ADMIN när filen inte är i urvalet
    eht = _roll("EHT")
    assert eht.get(f"/tjanst/{tid}/fil/{hr_fid}").status_code == 404
    assert reg.get(f"/tjanst/{tid}/fil/{hr_fid}").status_code == 404

    # 2. EHT ser inte HR-handlingen i sökningen eller ?utan_arende=1, och nekas (403) vid urval/beslut
    assert f"th-{hr_hid}" not in eht.get(f"/tjanst/{tid}?q=L%C3%B6nelista").text
    assert f"th-{hr_hid}" not in eht.get(f"/tjanst/{tid}?utan_arende=1").text
    assert eht.post(f"/api/tjanst/{tid}/urval", data={"handling_id": str(hr_hid)}, headers=_h(eht)).status_code == 403
    assert _lamna(eht, tid, hr_hid).status_code == 403

    # 3. Även om ADMIN lägger HR-handlingen i urvalet ska EHT fortfarande inte få öppna dess fil (404)
    assert reg.post(f"/api/tjanst/{tid}/urval", data={"handling_id": str(hr_hid)}, headers=_h(reg)).status_code == 200
    assert reg.get(f"/tjanst/{tid}/fil/{hr_fid}").status_code == 200
    assert eht.get(f"/tjanst/{tid}/fil/{hr_fid}").status_code == 404

    # 4. En handling i ett elevärende får EHT däremot söka, läsa (via signerad länk) och lägga till
    eht_a = _sql(db, "SELECT a.arende_nr, h.id AS hid, f.id AS fid FROM handling h "
                     "JOIN arende a ON a.id = h.arende_id JOIN fil f ON f.handling_id = h.id "
                     "WHERE a.typ IN ('ELEVHALSA','KRANKNING','FRANVARO','SKADA') AND h.gallrad_at IS NULL LIMIT 1")
    if not eht_a:
        _sql(db, "UPDATE handling SET sekretess_lagrum = '[\"OSL 23:2\"]' WHERE id = 1")
        eht_a = _sql(db, "SELECT a.arende_nr, h.id AS hid, f.id AS fid FROM handling h "
                         "JOIN arende a ON a.id = h.arende_id JOIN fil f ON f.handling_id = h.id WHERE h.id = 1 LIMIT 1")
    nr, ehid, efid = eht_a[0]["arende_nr"], eht_a[0]["hid"], eht_a[0]["fid"]
    # Utan urval och utan signatur: 404
    assert eht.get(f"/tjanst/{tid}/fil/{efid}").status_code == 404
    # Via sökningen (signerad länk): 200
    s = BeautifulSoup(eht.get(f"/tjanst/{tid}?q={nr}").text, "html.parser")
    las = s.select_one(f"#th-{ehid} a.tjanst-las")
    assert las and "?k=" in las["href"]
    assert eht.get(las["href"]).status_code == 200


def test_begransad_handling_gdpr_art18_blockeras_i_tjanst(env, mejl):
    """Handling med begransad_at (GDPR art. 18) ska varken visas i sökning, läggas i urval, läsas eller lämnas ut."""
    client, db = env
    tid = _ny(client, db)
    reg = _roll("ADMIN")
    rad = _sql(db, "SELECT h.id AS hid, a.arende_nr, f.id AS fid FROM handling h "
                   "JOIN arende a ON a.id = h.arende_id JOIN fil f ON f.handling_id = h.id "
                   "WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL LIMIT 1")[0]
    hid, nr, fid = rad["hid"], rad["arende_nr"], rad["fid"]
    _sql(db, "UPDATE handling SET begransad_at = '2026-11-20T10:00:00Z', begransad_skal = 'Tvist' WHERE id = ?", (hid,))

    assert f"th-{hid}" not in reg.get(f"/tjanst/{tid}?q={nr}").text
    r_u = reg.post(f"/api/tjanst/{tid}/urval", data={"handling_id": str(hid)}, headers=_h(reg))
    assert r_u.status_code == 400 and r_u.headers.get("X-Fel-Falt") == "handling_id"
    r_b = _lamna(reg, tid, hid)
    assert r_b.status_code == 400 and r_b.headers.get("X-Fel-Falt") == "handling_id"
    assert reg.get(f"/tjanst/{tid}/fil/{fid}").status_code == 404


def test_sparrad_25_kap_text_skickas_aldrig_i_kandidater(env, mejl):
    """tjanst.kandidater får aldrig skicka text eller utdrag från en 25 kap. OSL-handling till AI/MCP."""
    from diarium import tjanst
    from diarium.db import connect

    client, db = env
    _sql(db, "UPDATE handling SET sekretess_lagrum = '[\"OSL 25:1\"]' WHERE id = 1")
    tid = _ny(client, db, {**BEGARAN, "arende_nr": "2026-0004"})
    conn = connect(db)
    try:
        k = tjanst.kandidater(conn, tid)
    finally:
        conn.close()
    sp = [c for c in k["kandidater"] if c["id"] == 1]
    assert sp and sp[0]["sparrad"] is True
    assert sp[0]["text"] == "" and sp[0]["utdrag"] == ""


def test_klagomal_rubrik_med_epost_eller_pnr_ger_400_och_dubletter_fangas(env):
    """POST /api/klagomal ska ge 400 med X-Fel-Falt=rubrik (inte 500) på e-post/personnummer och fånga dubblettfiler."""
    client, db = env
    logga_in(client, "HUVUDMAN")
    hdr = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}

    for rubrik in ("Klagomål från anna@example.org", "Klagomål om 20120101-1234"):
        r = client.post("/api/klagomal", data={"rubrik": rubrik, "kanal": "E-post"}, headers=hdr)
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "rubrik", (rubrik, r.status_code)

    # Samma fil två gånger i samma inskick: bara en handling skapas och dubletter == 1
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Unikt klagomålsunderlag 2026-11-22")
    pdf = doc.tobytes()
    doc.close()
    r = client.post(
        "/api/klagomal",
        data={"rubrik": "Klagomål på undervisningen i matte", "kanal": "Brev"},
        files=[
            ("filer", ("underlag1.pdf", pdf, "application/pdf")),
            ("filer", ("underlag2.pdf", pdf, "application/pdf")),
        ],
        headers=hdr,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["handling_ids"]) == 1
    assert body["dubletter"] == 1
    from urllib.parse import unquote
    assert "fanns redan" in unquote(r.headers.get("X-Klart") or "")


def test_klagomal_analysera_strippar_namn_ur_eml_och_har_timeout(env, monkeypatch):
    """_las_eml_for_analys ska ta bort visningsnamn ur From/Reply-To och analysera_filer ska timeouta snabbt."""
    import diarium.agent as agent_mod
    from diarium import klagomal

    client, _ = env
    logga_in(client, "HUVUDMAN")
    hdr = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}

    eml = (
        "From: Anna Andersson <anna.a@example.org>\r\n"
        "To: styrelsen@example.org\r\n"
        "Subject: Klagomål på rastvakter\r\n"
        "Date: Wed, 18 Nov 2026 09:15:00 +0100\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n\r\n"
        "Det saknas vuxna på skolgården.\r\n"
    ).encode("utf-8")

    # Simulera seg LLM -> ska falla tillbaka på mejlmetadata inom ANALYS_TIMEOUT (satt kort i testet)
    monkeypatch.setattr(klagomal, "ANALYS_TIMEOUT", 0.1)

    async def seg_llm(*a, **k):
        await asyncio.sleep(5)
        return {}

    monkeypatch.setattr(agent_mod, "ask_llm", seg_llm)

    r = client.post(
        "/api/klagomal/analysera",
        files=[("filer", ("mejl.eml", eml, "message/rfc822"))],
        headers=hdr,
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ai"] is False
    assert d["forslag"]["kontakt"] == "anna.a@example.org"
    assert "Anna Andersson" not in d["forslag"]["kontakt"]


def test_put_installningar_nekar_api_nycklar(env):
    """PUT /api/installningar får inte låta någon sätta google_nyckel eller brave_api_key direkt."""
    client, _ = env
    logga_in(client, "SYSADMIN")
    hdr = {"X-CSRF": client.cookies.get("csrf", "")}
    for nyckel in ("google_nyckel", "brave_api_key"):
        r = client.put("/api/installningar", json={nyckel: "hemlig"}, headers=hdr)
        assert r.status_code == 400, (nyckel, r.status_code)
