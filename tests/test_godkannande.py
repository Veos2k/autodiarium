"""Gate (senior): allt om säkerhetskopian finns i MCP, men varje ändring och varje kritiskt beslut som AI:n föreslår
måste godkännas av en människa (human in the loop) innan det görs. Beslut av användaren 2026-09-27.

AI:n (MCP) gör en begäran. Registratorn ser den på sidan Säkerhetskopia (och får en notis), läser AI:ns skäl,
och godkänner eller avslår. Först vid Godkänn görs ändringen, i registratorns namn. Återställning kräver dessutom
att registratorn skriver ÅTERSTÄLL. Chatten kan inte godkänna (AI godkänner aldrig AI)."""
import json
import os
import shutil
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from test_ui_flows import env, logga_in, rader  # noqa: F401

SE = ZoneInfo("Europe/Stockholm")


def _conn(db):
    from diarium.db import connect
    return connect(db)


def _gpg_hem(tmp_path, namn="gnupg"):
    hem = tmp_path / namn
    hem.mkdir(mode=0o700)
    os.environ["GNUPGHOME"] = str(hem)
    os.environ.pop("DIARIUM_BACKUP_LOSENFIL", None)
    os.environ.pop("DIARIUM_BACKUP_MOTTAGARE", None)
    return hem


def _nyckel(tmp_path):
    """En riktig gpg-nyckel utan lösenord, i ett eget nyckelknippe (rör aldrig användarens ~/.gnupg)."""
    _gpg_hem(tmp_path)
    kor = lambda *a: subprocess.run(["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase", "", *a],
                                    check=True, capture_output=True, text=True)
    kor("--quick-generate-key", "Backup <backup@skolan.example>", "ed25519", "cert", "never")
    fp = [l.split(":")[9] for l in kor("--list-keys", "--with-colons").stdout.splitlines() if l.startswith("fpr")][0]
    kor("--quick-add-key", fp, "cv25519", "encr", "never")
    return fp

import asyncio
from urllib.parse import urlencode

from bs4 import BeautifulSoup


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"), "Content-Type": "application/x-www-form-urlencoded"}


def _post(client, url, data=None):
    return client.post(url, content=urlencode(data or {}, doseq=True), headers=_h(client), follow_redirects=False)


@pytest.fixture
def mcp_db(env, tmp_path, monkeypatch):
    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    from diarium import backup
    c = _conn(db)
    backup.spara(c, "backup_mapp", str(tmp_path / "kopior"), aktor_id="1")
    backup.spara(c, "backup_skicka", "0", aktor_id="1")
    c.close()
    from diarium import mcp_server
    return client, db, mcp_server


def _varde(db, nyckel):
    from diarium import backup
    c = _conn(db)
    try:
        return backup.varde(c, nyckel)
    finally:
        c.close()


def test_alla_verktyg_finns_i_mcp(mcp_db):
    _, _, m = mcp_db
    namn = {t.name for t in asyncio.run(m.mcp.list_tools())}
    assert {"sakerhetskopia_status", "sakerhetskopia_starta", "sakerhetskopia_jobb", "sakerhetskopia_lista",
            "sakerhetskopia_andra_installning", "sakerhetskopia_lagg_till_nyckel", "sakerhetskopia_aterstall",
            "sakerhetskopia_ta_bort_paket", "sakerhetskopia_godkannande"} <= namn


def test_lista_ger_det_ai_behover_for_att_valja(mcp_db):
    _, _, m = mcp_db
    lista = m.tool_sakerhetskopia_lista()
    json.dumps(lista)
    assert set(lista) >= {"kopior", "exporter", "nycklar", "molnmal", "installningar"}
    assert lista["installningar"]["backup_tid"]["varde"] == "02:00" and lista["installningar"]["backup_tid"]["etikett"]


def test_installning_andras_forst_nar_manniskan_godkanner(mcp_db):
    client, db, m = mcp_db
    svar = m.tool_sakerhetskopia_andra_installning("backup_tid", "03:00", "Nattjobbet krockar med skolans uppdateringar kl. 02.")
    assert svar["status"] == "VANTAR" and svar["godkannande_id"] and "02:00" in svar["beskrivning"] and "03:00" in svar["beskrivning"]
    assert _varde(db, "backup_tid") == "02:00", "inget ändras innan en människa har godkänt"
    gid = svar["godkannande_id"]
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE roll = 'SYSADMIN' AND lank LIKE '/sakerhetskopia%'") == 1
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE aktor_typ = 'AI' AND kanal = 'mcp:sakerhetskopia_andra_installning'") == 1
    # Systemadministratören ser begäran och AI:ns skäl.
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    del_ = s.find(id="del-godkannanden")
    assert del_ is not None and del_.has_attr("open"), "det som väntar på godkännande syns direkt"
    assert "krockar med skolans uppdateringar" in del_.get_text() and "03:00" in del_.get_text()
    # Godkänn.
    r = _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann")
    assert r.status_code in (200, 204), r.text
    assert _varde(db, "backup_tid") == "03:00"
    assert m.tool_sakerhetskopia_godkannande(gid)["status"] == "UTFORD"
    admin = str(rader(db, "SELECT MIN(id) FROM anvandare WHERE roll = 'SYSADMIN'"))
    assert rader(db, "SELECT aktor_id FROM audit_logg WHERE tabell = 'installning' AND rad_id = 'backup_tid' ORDER BY id DESC LIMIT 1") == admin
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE atgard = 'GODKANN' AND tabell = 'godkannande' AND rad_id = '{gid}'") == 1
    # Två gånger går inte.
    assert _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann").status_code in (400, 409)


def test_avslag_andrar_ingenting(mcp_db):
    client, db, m = mcp_db
    gid = m.tool_sakerhetskopia_andra_installning("backup_dagar", "30", "Spara mindre.")["godkannande_id"]
    logga_in(client, "SYSADMIN")
    assert _post(client, f"/api/sakerhetskopia/godkannande/{gid}/avsla", {"orsak": "Vi behåller 90 dagar."}).status_code in (200, 204)
    assert _varde(db, "backup_dagar") == "90"
    g = m.tool_sakerhetskopia_godkannande(gid)
    assert g["status"] == "AVSLAGEN" and "90 dagar" in (g.get("orsak") or "")


def test_bara_registratorn_och_aldrig_via_chatten(mcp_db):
    client, db, m = mcp_db
    gid = m.tool_sakerhetskopia_andra_installning("backup_tid", "04:00", "x")["godkannande_id"]
    for roll in ("BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        assert _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann").status_code == 403
    logga_in(client, "SYSADMIN")
    assert _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann", {"via": "chatten"}).status_code == 400
    assert _varde(db, "backup_tid") == "02:00"


def test_felaktiga_forslag_stoppas_direkt(mcp_db):
    _, _, m = mcp_db
    for nyckel, varde in (("backup_tid", "25:00"), ("mcp_token", "x"), ("backup_dagar", "90")):  # 90 är redan värdet
        with pytest.raises(ValueError):
            m.tool_sakerhetskopia_andra_installning(nyckel, varde, "skäl")
    with pytest.raises(ValueError):
        m.tool_sakerhetskopia_aterstall("../../etc", "skäl")
    with pytest.raises(ValueError):
        m.tool_sakerhetskopia_ta_bort_paket("finns-inte", "skäl")
    with pytest.raises(ValueError, match="hemlig"):
        m.tool_sakerhetskopia_lagg_till_nyckel("-----BEGIN PGP PRIVATE KEY BLOCK-----\\nx", "skäl")
    with pytest.raises(ValueError):
        m.tool_sakerhetskopia_andra_installning("backup_tid", "03:00", "")  # AI:n måste ge ett skäl


def test_aterstallning_kraver_godkannande_och_ordet(mcp_db):
    client, db, m = mcp_db
    assert m.tool_sakerhetskopia_starta("KOPIA")["status"] == "KLAR"
    kopia = rader(db, "SELECT json_extract(resultat, '$.kopia') FROM jobb WHERE typ = 'KOPIA'")
    svar = m.tool_sakerhetskopia_aterstall(kopia, "Handlingar försvann efter en felaktig massändring i dag.")
    gid = svar["godkannande_id"]
    assert svar["status"] == "VANTAR" and rader(db, "SELECT COUNT(*) FROM jobb WHERE typ = 'ATERSTALL'") == 0
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    form = s.find(id="del-godkannanden").find("form", attrs={"hx-post": f"/api/sakerhetskopia/godkannande/{gid}/godkann"})
    assert form.find("input", attrs={"name": "bekraftelse"}) is not None
    r = _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann")
    assert r.status_code == 400 and "ÅTERSTÄLL" in r.text
    r = _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann", {"bekraftelse": "ÅTERSTÄLL"})
    assert r.status_code in (200, 204), r.text
    g = m.tool_sakerhetskopia_godkannande(gid)
    assert g["status"] in ("GODKAND", "UTFORD") and g["resultat"]["jobb_id"]
    assert rader(db, "SELECT status FROM jobb WHERE typ = 'ATERSTALL'") == "KLAR"


def test_rensning_och_borttagning_kraver_godkannande(mcp_db):
    client, db, m = mcp_db
    svar = m.tool_sakerhetskopia_starta("RENSA")
    assert svar.get("godkannande_id") and rader(db, "SELECT COUNT(*) FROM jobb WHERE typ = 'RENSA'") == 0
    m.tool_sakerhetskopia_starta("EXPORT", krypterad=False)
    namn = rader(db, "SELECT json_extract(resultat, '$.namn') FROM jobb WHERE typ = 'EXPORT'")
    gid = m.tool_sakerhetskopia_ta_bort_paket(namn, "Exporten behövs inte längre.")["godkannande_id"]
    from diarium import backup
    c = _conn(db)
    sokvag = next(e["sokvag"] for e in backup.exporter(c) if e["namn"] == namn)
    c.close()
    assert os.path.exists(sokvag)
    logga_in(client, "SYSADMIN")
    assert _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann").status_code in (200, 204)
    assert not os.path.exists(sokvag)


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg saknas")
def test_nyckel_laggs_in_forst_efter_godkannande(mcp_db, tmp_path):
    client, db, m = mcp_db
    fp = _nyckel(tmp_path)
    publik = subprocess.run(["gpg", "--armor", "--export", fp], check=True, capture_output=True, text=True).stdout
    _gpg_hem(tmp_path, "server")
    from diarium import backup
    svar = m.tool_sakerhetskopia_lagg_till_nyckel(publik, "Skolans nya nyckel för kopiorna.")
    assert fp[-16:] in svar["beskrivning"]
    assert backup.gpg_nycklar() == []
    logga_in(client, "SYSADMIN")
    assert _post(client, f"/api/sakerhetskopia/godkannande/{svar['godkannande_id']}/godkann").status_code in (200, 204)
    assert [n["fingeravtryck"] for n in backup.gpg_nycklar()] == [fp]


def test_gamla_forslag_gar_ut_och_det_finns_ett_tak(mcp_db):
    client, db, m = mcp_db
    gid = m.tool_sakerhetskopia_andra_installning("backup_tid", "05:00", "x")["godkannande_id"]
    c = sqlite3.connect(db)
    c.execute("UPDATE godkannande SET skapad_at = '2020-01-01T00:00:00Z' WHERE id = ?", (gid,))
    c.commit()
    c.close()
    logga_in(client, "SYSADMIN")
    r = _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann")
    assert r.status_code in (400, 409) and "gått ut" in r.text
    assert m.tool_sakerhetskopia_godkannande(gid)["status"] == "UTGANGEN"
    assert _varde(db, "backup_tid") == "02:00"
    for i in range(10):
        m.tool_sakerhetskopia_andra_installning("backup_dagar", str(40 + i), f"förslag {i}")
    with pytest.raises(ValueError, match="väntar"):
        m.tool_sakerhetskopia_andra_installning("backup_dagar", "99", "ett för mycket")


def test_ai_skal_visas_som_text(mcp_db):
    client, db, m = mcp_db
    m.tool_sakerhetskopia_andra_installning("backup_tid", "03:00", "<script>alert(1)</script>")
    logga_in(client, "SYSADMIN")
    html = client.get("/sakerhetskopia").text
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html


def test_beslutet_finns_kvar_efter_aterstallningen_aven_nar_jobbet_kor_senare(mcp_db, monkeypatch):
    """I verkligheten körs återställningen i bakgrunden, efter att beslutet är sparat. Beslutet ska finnas kvar."""
    client, db, m = mcp_db
    m.tool_sakerhetskopia_starta("KOPIA")
    kopia = rader(db, "SELECT json_extract(resultat, '$.kopia') FROM jobb WHERE typ = 'KOPIA'")
    gid = m.tool_sakerhetskopia_aterstall(kopia, "Test.")["godkannande_id"]
    monkeypatch.setenv("DIARIUM_JOBB_SYNKRONT", "0")
    from diarium import backup
    startade = []
    monkeypatch.setattr(backup, "starta_jobb", lambda *a, **k: startade.append((a, k)) or 999)
    logga_in(client, "SYSADMIN")
    assert _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann", {"bekraftelse": "ÅTERSTÄLL"}).status_code in (200, 204)
    monkeypatch.undo()
    monkeypatch.setenv("DIARIUM_DB", db)
    a, k = startade[0]
    jid = backup.starta_jobb(a[0], a[1], "ATERSTALL", a[3], startad_av=k["startad_av"], vanta=True)
    assert rader(db, f"SELECT status FROM jobb WHERE id = {jid}") == "KLAR"
    assert rader(db, f"SELECT status FROM godkannande WHERE id = {gid}") == "GODKAND"
