"""Gate (senior): allt om säkerhetskopian finns i MCP, men varje ändring och varje kritiskt beslut som AI:n föreslår
måste godkännas av en människa (human in the loop) innan det görs. Beslut av användaren 2026-09-27."""
import asyncio
import json
import os
import shutil
import sqlite3
import subprocess
from urllib.parse import urlencode

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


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
    _gpg_hem(tmp_path)
    kor = lambda *a: subprocess.run(["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase", "", *a],
                                    check=True, capture_output=True, text=True)
    kor("--quick-generate-key", "Backup <backup@skolan.example>", "ed25519", "cert", "never")
    fp = [l.split(":")[9] for l in kor("--list-keys", "--with-colons").stdout.splitlines() if l.startswith("fpr")][0]
    kor("--quick-add-key", fp, "cv25519", "encr", "never")
    return fp


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"), "Content-Type": "application/x-www-form-urlencoded"}


def _post(client, url, data=None):
    return client.post(url, content=urlencode(data or {}, doseq=True), headers=_h(client), follow_redirects=False)


@pytest.fixture
def mcp_db(env, tmp_path, monkeypatch):
    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    from diarium import backup, mcp_server
    c = _conn(db)
    backup.spara(c, "backup_mapp", str(tmp_path / "kopior"), aktor_id="1")
    backup.spara(c, "backup_skicka", "0", aktor_id="1")
    c.close()
    return client, db, mcp_server


def _varde(db, nyckel):
    from diarium import backup
    c = _conn(db)
    try:
        return backup.varde(c, nyckel)
    finally:
        c.close()


def test_mcp_verktyg_validering_godkann_avslag_roller_xss_och_tak(mcp_db):
    """MCP-verktyg, lista, validering, roller/chatt-spärr, godkännande, avslag, XSS-skydd, utgångna förslag och tak."""
    client, db, m = mcp_db

    # 1. Verktyg, lista och felaktiga förslag stoppas direkt.
    namn = {t.name for t in asyncio.run(m.mcp.list_tools())}
    assert {"sakerhetskopia_status", "sakerhetskopia_starta", "sakerhetskopia_jobb", "sakerhetskopia_lista",
            "sakerhetskopia_andra_installning", "sakerhetskopia_lagg_till_nyckel", "sakerhetskopia_aterstall",
            "sakerhetskopia_ta_bort_paket", "sakerhetskopia_godkannande"} <= namn
    lista = m.tool_sakerhetskopia_lista()
    json.dumps(lista)
    assert set(lista) >= {"kopior", "exporter", "nycklar", "molnmal", "installningar"}
    assert lista["installningar"]["backup_tid"]["varde"] == "02:00" and lista["installningar"]["backup_tid"]["etikett"]
    for nyckel, varde in (("backup_tid", "25:00"), ("mcp_token", "x"), ("backup_dagar", "90")):
        with pytest.raises(ValueError):
            m.tool_sakerhetskopia_andra_installning(nyckel, varde, "skäl")
    for fn, args in ((m.tool_sakerhetskopia_aterstall, ("../../etc", "skäl")),
                     (m.tool_sakerhetskopia_ta_bort_paket, ("finns-inte", "skäl")),
                     (m.tool_sakerhetskopia_andra_installning, ("backup_tid", "03:00", ""))):
        with pytest.raises(ValueError):
            fn(*args)
    with pytest.raises(ValueError, match="hemlig"):
        m.tool_sakerhetskopia_lagg_till_nyckel("-----BEGIN PGP PRIVATE KEY BLOCK-----\\nx", "skäl")

    # 2. Inställning ändras först efter mänskligt godkännande; roller (T3) och chatten nekas; två gånger ger 400/409.
    fore_audit = rader(db, "SELECT COUNT(*) FROM audit_logg WHERE aktor_typ = 'AI' AND kanal = 'mcp:sakerhetskopia_andra_installning'")
    svar = m.tool_sakerhetskopia_andra_installning("backup_tid", "03:00", "Nattjobbet krockar med skolans uppdateringar kl. 02.")
    gid = svar["godkannande_id"]
    assert svar["status"] == "VANTAR" and gid and "02:00" in svar["beskrivning"] and "03:00" in svar["beskrivning"]
    assert _varde(db, "backup_tid") == "02:00"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE roll = 'SYSADMIN' AND lank LIKE '/sakerhetskopia%'") == 1
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE aktor_typ = 'AI' AND kanal = 'mcp:sakerhetskopia_andra_installning'") == fore_audit + 1
    for roll in ("BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        assert _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann").status_code == 403
    logga_in(client, "SYSADMIN")
    assert _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann", {"via": "chatten"}).status_code == 400
    assert _varde(db, "backup_tid") == "02:00"
    del_ = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser").find(id="del-godkannanden")
    assert del_ is not None and del_.has_attr("open") and "krockar med skolans uppdateringar" in del_.get_text() and "03:00" in del_.get_text()
    assert _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann").status_code in (200, 204)
    assert _varde(db, "backup_tid") == "03:00" and m.tool_sakerhetskopia_godkannande(gid)["status"] == "UTFORD"
    admin = str(rader(db, "SELECT MIN(id) FROM anvandare WHERE roll = 'SYSADMIN'"))
    assert rader(db, "SELECT aktor_id FROM audit_logg WHERE tabell = 'installning' AND rad_id = 'backup_tid' ORDER BY id DESC LIMIT 1") == admin
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE atgard = 'GODKANN' AND tabell = 'godkannande' AND rad_id = '{gid}'") == 1
    assert _post(client, f"/api/sakerhetskopia/godkannande/{gid}/godkann").status_code in (400, 409)

    # 3. Avslag ändrar ingenting; AI-skäl escapas mot XSS.
    gid_av = m.tool_sakerhetskopia_andra_installning("backup_dagar", "30", "<script>alert(1)</script>")["godkannande_id"]
    html = client.get("/sakerhetskopia").text
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
    assert _post(client, f"/api/sakerhetskopia/godkannande/{gid_av}/avsla", {"orsak": "Vi behåller 90 dagar."}).status_code in (200, 204)
    assert _varde(db, "backup_dagar") == "90"
    g_av = m.tool_sakerhetskopia_godkannande(gid_av)
    assert g_av["status"] == "AVSLAGEN" and "90 dagar" in (g_av.get("orsak") or "")

    # 4. Gamla förslag går ut och det finns ett tak på 10 väntande.
    gid_ut = m.tool_sakerhetskopia_andra_installning("backup_tid", "05:00", "x")["godkannande_id"]
    c = sqlite3.connect(db)
    c.execute("UPDATE godkannande SET skapad_at = '2020-01-01T00:00:00Z' WHERE id = ?", (gid_ut,))
    c.commit(); c.close()
    r_ut = _post(client, f"/api/sakerhetskopia/godkannande/{gid_ut}/godkann")
    assert r_ut.status_code in (400, 409) and "gått ut" in r_ut.text
    assert m.tool_sakerhetskopia_godkannande(gid_ut)["status"] == "UTGANGEN" and _varde(db, "backup_tid") == "03:00"
    for i in range(10):
        m.tool_sakerhetskopia_andra_installning("backup_dagar", str(40 + i), f"förslag {i}")
    with pytest.raises(ValueError, match="väntar"):
        m.tool_sakerhetskopia_andra_installning("backup_dagar", "99", "ett för mycket")


def test_rensning_borttagning_och_aterstallning_kraver_godkannande(mcp_db):
    """RENSA, ta bort exportpaket och ATERSTALL (som dessutom kräver ordet ÅTERSTÄLL)."""
    from diarium import backup
    client, db, m = mcp_db

    # 1. RENSA och borttagning av exportpaket.
    svar_r = m.tool_sakerhetskopia_starta("RENSA")
    assert svar_r.get("godkannande_id") and rader(db, "SELECT COUNT(*) FROM jobb WHERE typ = 'RENSA'") == 0
    m.tool_sakerhetskopia_starta("EXPORT", krypterad=False)
    namn = rader(db, "SELECT json_extract(resultat, '$.namn') FROM jobb WHERE typ = 'EXPORT'")
    gid_e = m.tool_sakerhetskopia_ta_bort_paket(namn, "Exporten behövs inte längre.")["godkannande_id"]
    c = _conn(db)
    sokvag = next(e["sokvag"] for e in backup.exporter(c) if e["namn"] == namn)
    c.close()
    assert os.path.exists(sokvag)
    logga_in(client, "SYSADMIN")
    assert _post(client, f"/api/sakerhetskopia/godkannande/{gid_e}/godkann").status_code in (200, 204)
    assert not os.path.exists(sokvag)

    # 2. Återställning kräver godkännande och bekräftelseordet ÅTERSTÄLL.
    assert m.tool_sakerhetskopia_starta("KOPIA")["status"] == "KLAR"
    kopia = rader(db, "SELECT json_extract(resultat, '$.kopia') FROM jobb WHERE typ = 'KOPIA'")
    svar_a = m.tool_sakerhetskopia_aterstall(kopia, "Handlingar försvann efter en felaktig massändring i dag.")
    gid_a = svar_a["godkannande_id"]
    assert svar_a["status"] == "VANTAR" and rader(db, "SELECT COUNT(*) FROM jobb WHERE typ = 'ATERSTALL'") == 0
    form = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser").find(id="del-godkannanden").find(
        "form", attrs={"hx-post": f"/api/sakerhetskopia/godkannande/{gid_a}/godkann"})
    assert form.find("input", attrs={"name": "bekraftelse"}) is not None
    r_utan = _post(client, f"/api/sakerhetskopia/godkannande/{gid_a}/godkann")
    assert r_utan.status_code == 400 and "ÅTERSTÄLL" in r_utan.text
    assert _post(client, f"/api/sakerhetskopia/godkannande/{gid_a}/godkann", {"bekraftelse": "ÅTERSTÄLL"}).status_code in (200, 204)
    g_a = m.tool_sakerhetskopia_godkannande(gid_a)
    assert g_a["status"] in ("GODKAND", "UTFORD") and g_a["resultat"]["jobb_id"]
    assert rader(db, "SELECT status FROM jobb WHERE typ = 'ATERSTALL'") == "KLAR"


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg saknas")
def test_nyckel_laggs_in_forst_efter_godkannande(mcp_db, tmp_path):
    client, db, m = mcp_db
    fp = _nyckel(tmp_path)
    publik = subprocess.run(["gpg", "--armor", "--export", fp], check=True, capture_output=True, text=True).stdout
    _gpg_hem(tmp_path, "server")
    from diarium import backup
    svar = m.tool_sakerhetskopia_lagg_till_nyckel(publik, "Skolans nya nyckel för kopiorna.")
    assert fp[-16:] in svar["beskrivning"] and backup.gpg_nycklar() == []
    logga_in(client, "SYSADMIN")
    assert _post(client, f"/api/sakerhetskopia/godkannande/{svar['godkannande_id']}/godkann").status_code in (200, 204)
    assert [n["fingeravtryck"] for n in backup.gpg_nycklar()] == [fp]


def test_beslutet_finns_kvar_efter_aterstallningen_aven_nar_jobbet_kor_senare(mcp_db, monkeypatch):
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
