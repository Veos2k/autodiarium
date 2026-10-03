"""Gate (senior): AI:n kan svara på frågor om säkerhetskopian och utföra stegen själv.
Beslut av användaren 2026-09-27: hjälpsidor och information för "Fråga AI", och stegen ska finnas i MCP.

- Chatten (registratorn): läser läget, startar jobb och ändrar inställningar. Allt som gör något får frågan Ja/Nej,
  och Ja skickas till samma funktion som knappen på sidan. Återställning görs bara på sidan.
- MCP (AI-agenten): läser läget och startar kopia, provläsning, export, arkivpaket och molntest direkt. Ändringar
  (inställningar, nycklar, borttagning, rensning) och återställning blir en begäran som registratorn godkänner först
  (beslut av användaren 2026-09-27, se test_godkannande.py). En handling som kommer in kan innehålla text som försöker
  styra AI:n; därför gör AI:n aldrig en ändring själv."""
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

from test_chatt import FalskModell, anrop, svar, verktygsnamn  # noqa: E402

from diarium import chatt  # noqa: E402


def _mapp(db, tmp_path):
    from diarium import backup
    c = _conn(db)
    backup.spara(c, "backup_mapp", str(tmp_path / "kopior"), aktor_id="1")
    backup.spara(c, "backup_skicka", "0", aktor_id="1")
    c.close()


# --- MCP -----------------------------------------------------------------------------------------

def test_mcp_har_verktygen(env):
    """Sedan 2026-09-27 finns allt i MCP. Ändringar och återställning blir en begäran som en människa godkänner
    (se test_godkannande.py)."""
    from diarium.mcp_server import mcp
    namn = {t.name for t in asyncio.run(mcp.list_tools())}
    assert {"sakerhetskopia_status", "sakerhetskopia_starta", "sakerhetskopia_jobb"} <= namn


def test_mcp_status_och_jobb(env, tmp_path, monkeypatch):
    _, db = env
    from diarium import mcp_server
    monkeypatch.setenv("DIARIUM_DB", db)
    _mapp(db, tmp_path)
    s = mcp_server.tool_sakerhetskopia_status()
    json.dumps(s)  # går att skicka som JSON
    assert "varningar" in s and "nasta" in s and s["sida"] == "/sakerhetskopia"
    res = mcp_server.tool_sakerhetskopia_starta("KOPIA")
    assert res["status"] == "KLAR" and res["jobb_id"]
    assert rader(db, f"SELECT startad_av FROM jobb WHERE id = {res['jobb_id']}") == "AI"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE kanal = 'mcp:sakerhetskopia_starta' AND aktor_typ = 'AI'") == 1
    j = mcp_server.tool_sakerhetskopia_jobb(res["jobb_id"])
    assert j["status"] == "KLAR" and j["resultat"]["kopia"].startswith("diarium-")
    for farligt in ("ATERSTALL", "RADERA"):  # återställning har ett eget verktyg med godkännande
        with pytest.raises(ValueError):
            mcp_server.tool_sakerhetskopia_starta(farligt)


# --- chatten -------------------------------------------------------------------------------------

def test_chatten_laser_laget(env, tmp_path):
    _, db = env
    _mapp(db, tmp_path)
    c = _conn(db)
    res = json.loads(chatt.run_verktyg(c, "sakerhetskopia_status", {}))
    c.close()
    assert "varningar" in res and res["sida"] == "/sakerhetskopia"


def test_chatten_foreslar_jobb_med_ja_och_nej(env, tmp_path):
    _, db = env
    _mapp(db, tmp_path)
    c = _conn(db)
    user = {"id": 4, "roll": "ADMIN", "rollkod": "SYSADMIN", "sysadmin": True, "namn": "Sam Systemadministratör"}
    res, fraga = chatt.bekrafta(c, user, "/", "sakerhetskopia_starta", {"typ": "KOPIA"})
    assert fraga["action"] == "/api/sakerhetskopia/jobb" and fraga["falt"] == {"typ": "KOPIA"} and "kopia" in fraga["fraga"].lower()
    res, fraga = chatt.bekrafta(c, user, "/", "sakerhetskopia_starta", {"typ": "EXPORT", "krypterad": False})
    assert fraga["falt"] == {"typ": "EXPORT", "krypterad": "0"}
    res, fraga = chatt.bekrafta(c, user, "/", "sakerhetskopia_starta", {"typ": "EARKIV", "ar": 2027})
    assert fraga["falt"]["typ"] == "EARKIV" and fraga["falt"]["ar"] == "2027"
    res, fraga = chatt.bekrafta(c, user, "/", "sakerhetskopia_starta", {"typ": "ATERSTALL", "kopia": "x"})
    assert fraga is None and "/sakerhetskopia" in res["fel"]
    res, fraga = chatt.bekrafta(c, {"id": 2, "roll": "BESLUTSFATTARE"}, "/", "sakerhetskopia_starta", {"typ": "KOPIA"})
    assert fraga is None and "fel" in res
    c.close()


def test_chatten_andrar_installningar_med_ja_och_nej(env, tmp_path):
    _, db = env
    _mapp(db, tmp_path)
    c = _conn(db)
    user = {"id": 4, "roll": "ADMIN", "rollkod": "SYSADMIN", "sysadmin": True, "namn": "Sam Systemadministratör"}
    res, fraga = chatt.bekrafta(c, user, "/", "sakerhetskopia_installning", {"nyckel": "backup_tid", "varde": "03:00"})
    assert fraga["action"] == "/api/sakerhetskopia/installning" and fraga["falt"] == {"backup_tid": "03:00"}
    assert "02:00" in fraga["fraga"] and "03:00" in fraga["fraga"]
    res, fraga = chatt.bekrafta(c, user, "/", "sakerhetskopia_installning", {"nyckel": "backup_tid", "varde": "sent"})
    assert fraga is None and "TT:MM" in res["fel"]
    res, fraga = chatt.bekrafta(c, user, "/", "sakerhetskopia_installning", {"nyckel": "mcp_token", "varde": "x"})
    assert fraga is None
    c.close()


def test_hela_vagen_genom_chatten(env, tmp_path, monkeypatch):
    """Registratorn ber chatten ta en kopia. Chatten visar Ja/Nej. Ja skickas till samma funktion som knappen."""
    client, db = env
    _mapp(db, tmp_path)
    logga_in(client, "SYSADMIN")
    modell = FalskModell(anrop("sakerhetskopia_starta", typ="KOPIA"), svar("Klicka Ja så tar jag en kopia."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = client.post("/api/chat", data={"fraga": "Ta en säkerhetskopia nu", "sida": "/sakerhetskopia"},
                    headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 200 and 'action="/api/sakerhetskopia/jobb"' in r.text and 'value="KOPIA"' in r.text
    assert rader(db, "SELECT COUNT(*) FROM jobb") == 0  # inget görs förrän personen klickar Ja
    r = client.post("/api/sakerhetskopia/jobb", data={"typ": "KOPIA", "via": "chatten"},
                    headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}, follow_redirects=False)
    assert r.status_code in (200, 204)
    assert rader(db, "SELECT status FROM jobb") == "KLAR"


def test_hjalpsidan_finns_och_hittas():
    from diarium.chatt import hjalp_sok
    from diarium.katalog import CONTENT_DIR
    p = os.path.join(CONTENT_DIR, "handbok", "sakerhetskopia.md")
    text = open(p, encoding="utf-8").read()
    for ord_ in ("provläs", "återställ", "export", "arkivpaket", "molntjänst", "nyckel", "gallringsjournal", "Fråga AI"):
        assert ord_.lower() in text.lower(), ord_
    for fraga in ("säkerhetskopia", "hur återställer jag diariet", "provläsning", "arkivpaket e-ark"):
        traffar = hjalp_sok(fraga)
        assert traffar and "sakerhetskopia" in json.dumps(traffar[:3], ensure_ascii=False), fraga
    instruktion = open(os.path.join(CONTENT_DIR, "chatt.md"), encoding="utf-8").read()
    assert "sakerhetskopia_starta" in instruktion and "/sakerhetskopia" in instruktion


def test_hjalpsidan_visas(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    r = client.get("/hjalp/handbok/sakerhetskopia")
    assert r.status_code == 200 and "Säkerhetskopia" in r.text


def test_tiderna_till_ai_ar_svensk_tid(env, tmp_path):
    """AI:n fick tider i UTC och sa fel klockslag (13.35 i stället för 15.35). Allt till AI:n är svensk tid."""
    _, db = env
    _mapp(db, tmp_path)
    from diarium import backup
    from diarium.sakerhetskopia import ta_kopia
    ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    c = _conn(db)
    ts = c.execute("SELECT ts FROM audit_logg WHERE kanal = 'sakerhetskopia' ORDER BY id DESC LIMIT 1").fetchone()[0]
    o = backup.oversikt_json(c)
    c.close()
    lokal = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(SE).strftime("%Y-%m-%d %H:%M")
    assert o["kopia"]["ts"] == lokal
    assert "Z" not in json.dumps(o)
