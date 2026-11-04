"""Öppna frågor från genomgången 2026-11-04 (användaren 2026-11-04: "Genomför alla öppna frågor enligt dina förslag"):
gallringssidan, förlängd tid för en GDPR-begäran, begränsad behandling (artikel 18) och 72-timmarsklockan för en
personuppgiftsincident. Via HTTP (AGENTS.md T1), med fel roll (T3), och assertions inom rätt del av sidan (T4)."""
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import env, exekvera, logga_in, rader  # noqa: E402,F401

GAMMAL = "2010-03-01T10:00:00"  # mer än sju år sedan, och bevarandetiden har gått ut


def _handling(db, beskrivning="Gammal handling", bevaras="2015-01-01"):
    """En handling som kom in för länge sedan. Löpnumret sätts av triggern."""
    c = sqlite3.connect(db)
    try:
        with c:
            cur = c.execute("INSERT INTO handling (inkom_at, bevaras_till, beskrivning, riktning) VALUES (?, ?, ?, 'IN')",
                            (GAMMAL, bevaras, beskrivning))
        return cur.lastrowid
    finally:
        c.close()


def _post(client, url, data=None, **kw):
    """POST som sidan gör den, med CSRF-rubriken."""
    return client.post(url, data=data, headers={"X-CSRF": client.cookies.get("csrf", "")}, **kw)


def _lopnr(db, hid):
    return rader(db, "SELECT lopnr FROM handling WHERE id = ?", (hid,))


def _styrelsens_beslut_galler(db):
    c = sqlite3.connect(db)
    try:
        with c:
            c.execute("CREATE TABLE IF NOT EXISTS styrdokument (id INTEGER PRIMARY KEY, nyckel TEXT NOT NULL, status TEXT NOT NULL, "
                      "text_md TEXT NOT NULL, ref_id INTEGER, skapad_at TEXT, skapad_av TEXT, utkast_sha TEXT, handling_id INTEGER, "
                      "signering TEXT, registrerad_at TEXT, registrerad_av TEXT)")
            c.execute("UPDATE styrdokument SET status = 'ERSATT' WHERE nyckel = 'beslut_gallring' AND status = 'GALLER'")
            c.execute("INSERT INTO styrdokument (nyckel, status, text_md, skapad_at) VALUES ('beslut_gallring', 'GALLER', 'Beslut', '2026-11-01')")
    finally:
        c.close()


def _ge_delegation(db, roll):
    exekvera(db, "UPDATE anvandare SET far_besluta = 1 WHERE roll = ?", (roll,))


# --- Gallring -----------------------------------------------------------------------------------------------------

def test_gallringssidan_visar_bara_det_som_far_gallras_och_fel_roll_nekas(env):
    client, db = env
    ok = _handling(db, "Gammal ledig handling")
    ung = _handling(db, "Bevaras länge till", bevaras="2099-01-01")
    begr = _handling(db, "Begränsad handling")
    exekvera(db, "UPDATE handling SET begransad_at = '2026-11-01', begransad_skal = 'GDPR-begäran' WHERE id = ?", (begr,))
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/gallring").text, "html.parser")
    lankar = {a["href"] for a in s.select("#kan-gallras a")}
    assert f"/handlingar/{ok}" in lankar, lankar
    assert f"/handlingar/{ung}" not in lankar and f"/handlingar/{begr}" not in lankar
    for roll in ("REVISOR", "EHT", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.get("/gallring", follow_redirects=False).status_code in (303, 403), roll
        assert _post(client, "/api/gallring", data={"handling_id": ok, "bekraftar": "1"},
                           follow_redirects=False).status_code in (303, 403), roll
    assert rader(db, "SELECT gallrad_at FROM handling WHERE id = ?", (ok,)) is None


def test_gallring_kraver_styrelsens_beslut_delegation_och_bekraftelse(env):
    client, db = env
    hid = _handling(db, "Ska gallras")
    nr = _lopnr(db, hid)
    _styrelsens_beslut_galler(db)
    exekvera(db, "UPDATE styrdokument SET status = 'ERSATT' WHERE nyckel = 'beslut_gallring'")
    exekvera(db, "UPDATE anvandare SET far_besluta = 0 WHERE roll = 'ADMIN'")
    logga_in(client, "ADMIN")
    r = _post(client, "/api/gallring", data={"handling_id": hid, "bekraftar": "1"})
    assert r.status_code == 403, r.text  # ingen delegation
    _ge_delegation(db, "BESLUTSFATTARE")
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get("/gallring").text, "html.parser")
    assert s.select_one("#inget-beslut") and not s.select_one("#kan-gallras form")
    assert _post(client, "/api/gallring", data={"handling_id": hid, "bekraftar": "1"}).status_code == 409
    _styrelsens_beslut_galler(db)
    s = BeautifulSoup(client.get("/gallring").text, "html.parser")
    assert not s.select_one("#inget-beslut") and s.select_one("#kan-gallras form[hx-post='/api/gallring']")
    r = _post(client, "/api/gallring", data={"handling_id": hid})
    assert r.status_code == 400 and r.headers.get("x-fel-falt") == "bekraftar"
    r = _post(client, "/api/gallring", data={"handling_id": hid, "bekraftar": "1"})
    assert r.status_code == 200, r.text
    bid = r.json()["beslut_id"]
    assert rader(db, "SELECT gallrad_at FROM handling WHERE id = ?", (hid,))
    assert rader(db, "SELECT typ FROM beslut WHERE id = ?", (bid,)) == "GALLRING"
    omf = json.loads(rader(db, "SELECT omfattning FROM beslut WHERE id = ?", (bid,)))
    assert omf == [{"id": hid, "lopnr": nr, "process": None, "typ": None}]
    gjorda = BeautifulSoup(client.get("/gallring").text, "html.parser").select_one("#gjorda").get_text(" ", strip=True)
    assert nr in gjorda and "Bo Beslutsfattare" in gjorda
    # En gallrad handling kan inte gallras igen.
    assert _post(client, "/api/gallring", data={"handling_id": hid, "bekraftar": "1"}).status_code == 400


# --- GDPR: förlängd tid -------------------------------------------------------------------------------------------

def _begaran(client, typ):
    r = _post(client, "/api/begaran", data={"text": "Jag vill ha ett utdrag om mig", "kanal": "TELEFON", "typ": typ},
                    follow_redirects=False)
    assert r.status_code in (200, 201, 204, 303), r.text
    return None


def _senaste_begaran(db, typ):
    return rader(db, "SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = ? ORDER BY b.id DESC LIMIT 1",
                 (typ,))


def test_gdpr_begaran_kan_forlangas_en_gang_med_skal(env):
    client, db = env
    logga_in(client, "ADMIN")
    _begaran(client, "GDPR")
    bid = _senaste_begaran(db, "BEGARAN_GDPR")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert s.select_one(f"#gdpr-forlang form[hx-post='/api/begaran/{bid}/gdpr-forlang']")
    for roll in ("REVISOR", "EHT"):
        logga_in(client, roll)
        assert _post(client, f"/api/begaran/{bid}/gdpr-forlang", data={"skal": "Begäran är mycket omfattande"},
                           follow_redirects=False).status_code in (303, 403)
    logga_in(client, "ADMIN")
    r = _post(client, f"/api/begaran/{bid}/gdpr-forlang", data={"skal": "kort"})
    assert r.status_code == 400 and r.headers.get("x-fel-falt") == "skal"
    r = _post(client, f"/api/begaran/{bid}/gdpr-forlang", data={"skal": "Begäran gäller handlingar under flera år"})
    assert r.status_code == 204, r.text
    mottagen = datetime.fromisoformat(rader(db, "SELECT mottagen_at FROM begaran WHERE id = ?", (bid,)))
    ny = datetime.fromisoformat(rader(db, "SELECT tidsmal_at FROM begaran WHERE id = ?", (bid,)))
    assert (ny.year * 12 + ny.month) - (mottagen.year * 12 + mottagen.month) == 3
    assert rader(db, "SELECT forlangd_skal FROM begaran WHERE id = ?", (bid,)) == "Begäran gäller handlingar under flera år"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'begaran' AND rad_id = ? AND orsak = 'GDPR artikel 12.3'",
                 (str(bid),)) == 1
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert "Begäran gäller handlingar under flera år" in s.select_one("#gdpr-forlangd").get_text()
    assert not s.select_one("#gdpr-forlang")
    assert _post(client, f"/api/begaran/{bid}/gdpr-forlang", data={"skal": "En gång till, det går inte"}).status_code == 400


def test_begaran_om_allman_handling_kan_inte_forlangas_sa(env):
    client, db = env
    logga_in(client, "ADMIN")
    _begaran(client, "TF")
    bid = _senaste_begaran(db, "BEGARAN_TF")
    assert not BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("#gdpr-forlang")
    assert _post(client, f"/api/begaran/{bid}/gdpr-forlang", data={"skal": "Begäran är mycket omfattande"}).status_code == 400


def test_gdpr_forlangning_nekas_efter_forsta_manaden(env):
    client, db = env
    logga_in(client, "ADMIN")
    _begaran(client, "GDPR")
    bid = _senaste_begaran(db, "BEGARAN_GDPR")
    gammal = (datetime.now() - timedelta(days=40)).isoformat(timespec="seconds")
    exekvera(db, "UPDATE begaran SET mottagen_at = ? WHERE id = ?", (gammal, bid))
    r = _post(client, f"/api/begaran/{bid}/gdpr-forlang", data={"skal": "Begäran är mycket omfattande"})
    assert r.status_code == 400 and "första månaden" in r.text


# --- Artikel 18: begränsad behandling -----------------------------------------------------------------------------

def test_begransad_behandling_satts_visas_och_upphor(env):
    client, db = env
    hid = _handling(db, "Uppgiften kontrolleras", bevaras="2099-01-01")
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert s.select_one(f"#begransa form[hx-post='/api/handlingar/{hid}/begransa']") and not s.select_one("#begransad")
    for roll in ("REVISOR", "EHT"):
        logga_in(client, roll)
        assert _post(client, f"/api/handlingar/{hid}/begransa", data={"skal": "GDPR-begäran 2027-0001"},
                           follow_redirects=False).status_code in (303, 403)
    assert rader(db, "SELECT begransad_at FROM handling WHERE id = ?", (hid,)) is None
    logga_in(client, "BESLUTSFATTARE")
    assert _post(client, f"/api/handlingar/{hid}/begransa", data={"skal": ""}).status_code == 400
    assert _post(client, f"/api/handlingar/{hid}/begransa", data={"skal": "GDPR-begäran 2027-0001"}).status_code == 204
    assert rader(db, "SELECT begransad_skal FROM handling WHERE id = ?", (hid,)) == "GDPR-begäran 2027-0001"
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert "GDPR-begäran 2027-0001" in s.select_one("#begransad").get_text()
    assert _post(client, f"/api/handlingar/{hid}/begransa", data={"skal": "En gång till"}).status_code == 400
    assert _post(client, f"/api/handlingar/{hid}/begransa", data={"upphor": "1"}).status_code == 204
    assert rader(db, "SELECT begransad_at FROM handling WHERE id = ?", (hid,)) is None
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND orsak LIKE 'GDPR artikel 18%'",
                 (str(hid),)) == 2


def test_begransad_handling_gallras_inte_och_ai_stodet_hittar_den_inte(env):
    _client, db = env
    from diarium.db import connect
    from diarium.service import gallra, handling_begransa, prejudikat_sok
    hid = _handling(db, "Zylofonprotokoll från skolrådet")
    exekvera(db, "UPDATE handling SET granskad_av = 'Rita', granskad_at = '2026-01-01' WHERE id = ?", (hid,))
    conn = connect(db)
    try:
        assert any(r["id"] == hid for r in prejudikat_sok(conn, text="zylofonprotokoll"))
        handling_begransa(conn, hid, "GDPR-begäran 2027-0002", 1)
        assert not any(r["id"] == hid for r in prejudikat_sok(conn, text="zylofonprotokoll"))
        bid = conn.execute("INSERT INTO beslut (typ, beslutsfattare, beslutat_at) VALUES ('GALLRING', '2', '2026-11-04')").lastrowid
        conn.commit()
        try:
            gallra(conn, [hid], bid)
            raise AssertionError("gallrades")
        except ValueError as e:
            assert "artikel 18" in str(e)
    finally:
        conn.close()


# --- Personuppgiftsincident: 72 timmar ----------------------------------------------------------------------------

def test_incident_far_72_timmar_fran_kannedom_och_syns_pa_idag(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/skapa").text, "html.parser")
    assert s.select_one("#nytt-arende select[name=typ] option[value=PU_INCIDENT]")
    assert s.select_one("#nytt-arende [data-bara-for-typ=PU_INCIDENT] input[name=kannedom_at]")
    kannedom = (datetime.now() - timedelta(hours=10)).replace(second=0, microsecond=0)
    r = _post(client, "/api/arenden", data={"rubrik": "Mejl med elevlista skickades till fel mottagare", "typ": "PU_INCIDENT",
                                          "kannedom_at": kannedom.strftime("%Y-%m-%d %H:%M")})
    assert r.status_code in (200, 201, 204, 303), r.text
    aid = rader(db, "SELECT id FROM arende WHERE typ = 'PU_INCIDENT' ORDER BY id DESC LIMIT 1")
    slut = datetime.fromisoformat(rader(db, "SELECT tidsmal_at FROM arende WHERE id = ?", (aid,)))
    assert slut.replace(tzinfo=None) == kannedom + timedelta(hours=72)
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND mall = 'IMY_72H'", (aid,)) == 1
    vantar = BeautifulSoup(client.get("/").text, "html.parser").select_one("#att-gora")
    assert vantar is not None
    txt = vantar.get_text(" ", strip=True)
    assert "Personuppgiftsincident" in txt and "timmar kvar" in txt, txt[:800]
    # Revisorn och elevhälsan registrerar inga incidenter.
    for roll in ("REVISOR", "EHT"):
        logga_in(client, roll)
        assert _post(client, "/api/arenden", data={"rubrik": "Incident", "typ": "PU_INCIDENT"},
                           follow_redirects=False).status_code in (303, 403)


def test_incident_tid_i_framtiden_eller_fel_format_nekas(env):
    client, db = env
    logga_in(client, "ADMIN")
    for varde in ((datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M"), "i går"):
        r = _post(client, "/api/arenden", data={"rubrik": "Incident med fel tid", "typ": "PU_INCIDENT", "kannedom_at": varde})
        assert r.status_code == 400 and r.headers.get("x-fel-falt") == "kannedom_at", varde
    assert rader(db, "SELECT COUNT(*) FROM arende WHERE rubrik = 'Incident med fel tid'") == 0


def test_ai_stodets_verktyg_ror_inte_en_begransad_handling(env, monkeypatch):
    """MCP: handling_hamta och handling_klassa nekar, sok visar den inte, gallring_foresla nekar (artikel 18)."""
    import pytest
    _client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    from diarium import mcp_server
    from diarium.db import connect
    from diarium.service import gallring_foresla, handling_begransa
    hid = _handling(db, "Xenonmätning i aulan")
    conn = connect(db)
    try:
        from diarium.service import fts_uppdatera
        fts_uppdatera(conn, hid)
        conn.commit()
        assert mcp_server.tool_handling_hamta(hid)["id"] == hid
        assert any(x.get("id") == hid for x in mcp_server.tool_sok("Xenonmätning"))
        handling_begransa(conn, hid, "GDPR-begäran 2027-0003", 1)
        with pytest.raises(ValueError, match="artikel 18"):
            gallring_foresla(conn, [hid])
    finally:
        conn.close()
    with pytest.raises(ValueError, match="artikel 18"):
        mcp_server.tool_handling_hamta(hid)
    with pytest.raises(ValueError, match="artikel 18"):
        mcp_server.tool_handling_klassa(hid, "x", "ALLMAN", "", "IN", "2010-03-01", "", "", "Xenonmätning")
    assert all(x.get("id") != hid for x in mcp_server.tool_sok("Xenonmätning"))


def test_gallring_och_styrdokument_gar_att_hitta(env):
    """Användaren 2026-11-04: varifrån länkas /gallring och /styrdokument? Gallring från Kalendariet och
    Inställningar, de öppna styrdokumenten från inloggningssidan och den öppna hjälpen."""
    client, _db = env
    for sida in ("/inlogg", "/hjalp"):
        s = BeautifulSoup(client.get(sida).text, "html.parser")
        assert s.select_one("main a[href='/styrdokument']"), sida
    logga_in(client, "BESLUTSFATTARE")
    assert BeautifulSoup(client.get("/kalendarium").text, "html.parser").select_one("main a[href='/gallring']")
    logga_in(client, "ADMIN")
    assert BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("#ihp a[href='/gallring']")
