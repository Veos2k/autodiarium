"""Gate (senior): säkerhetskopians steg körs som jobb som kan startas från webbsidan, av schemat eller av AI:n,
och schemat (när kopian tas och provläses) styrs av inställningarna i diariet. Beslut av användaren 2026-09-27."""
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


def _mapp(db, tmp_path, **inst):
    from diarium import backup
    c = _conn(db)
    backup.spara(c, "backup_mapp", str(tmp_path / "kopior"), aktor_id="1")
    for k, v in inst.items():
        backup.spara(c, k, v, aktor_id="1")
    c.close()
    return tmp_path / "kopior"


def _kor(db, typ, args=None, **kw):
    from diarium import backup
    jid = backup.starta_jobb(db, os.environ["DIARIUM_STORE"], typ, args or {}, startad_av="1", vanta=True, **kw)
    c = _conn(db)
    j = backup.jobb(c, jid)
    c.close()
    return j


def test_kopia_som_jobb(env, tmp_path):
    _, db = env
    from diarium import backup
    _mapp(db, tmp_path, backup_skicka="0")
    j = _kor(db, "KOPIA")
    assert j["status"] == "KLAR", j
    assert j["resultat"]["kopia"].startswith("diarium-") and j["startad_av"] == "1" and j["klar_at"]
    c = _conn(db)
    assert [k["typ"] for k in backup.kopior(c)] == ["KOPIA"]
    c.close()


def test_utan_mapp_blir_det_ett_begripligt_fel(env):
    _, db = env
    j = _kor(db, "KOPIA")
    assert j["status"] == "FEL" and "Välj" in j["fel"]


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg saknas")
def test_kopia_krypteras_och_skickas_till_molnet(env, tmp_path, monkeypatch):
    _, db = env
    import diarium.sakerhetskopia as sk
    fp = _nyckel(tmp_path)
    riktig = sk._kor
    rclone = []
    monkeypatch.setattr(sk, "_kor", lambda argv, **kw: rclone.append(argv) if argv[0] == "rclone" else riktig(argv, **kw))
    _mapp(db, tmp_path, backup_fjarr="gdrive-krypterad:diarium", backup_mottagare=fp, backup_skicka="1")
    j = _kor(db, "KOPIA")
    assert j["status"] == "KLAR", j
    assert j["resultat"]["blob"].endswith(".tar.gz.gpg") and j["resultat"]["skickad_till"] == "gdrive-krypterad:diarium"
    assert rclone[0][:2] == ["rclone", "copy"] and rclone[-1][:2] == ["rclone", "delete"]
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE kanal = 'uppladdning'") == 1
    # Blobben går att läsa med den hemliga nyckeln (som finns i testets nyckelknippe).
    c = _conn(db)
    from diarium import backup
    assert {k["typ"] for k in backup.kopior(c)} == {"KOPIA", "BLOB"}
    c.close()


def test_provlasning_export_och_arkivpaket_som_jobb(env, tmp_path):
    _, db = env
    from diarium import backup
    _mapp(db, tmp_path, backup_skicka="0")
    assert _kor(db, "KOPIA")["status"] == "KLAR"
    j = _kor(db, "PROVLAS")
    assert j["status"] == "KLAR" and j["resultat"]["ok"] is True
    namn = _kor(db, "KOPIA")["resultat"]["kopia"]
    j = _kor(db, "PROVLAS", {"kopia": namn})
    assert j["status"] == "KLAR" and j["resultat"]["kalla"] == namn
    assert _kor(db, "PROVLAS", {"kopia": "../../etc"})["status"] == "FEL"
    j = _kor(db, "EXPORT", {"krypterad": False})
    assert j["status"] == "KLAR" and os.path.isdir(j["resultat"]["sokvag"])
    j = _kor(db, "EARKIV", {"ar": None, "pdfa": False})
    assert j["status"] == "KLAR" and os.path.isdir(j["resultat"]["sokvag"])
    assert "officiell" in j["resultat"]
    c = _conn(db)
    typer = sorted(e["typ"] for e in backup.exporter(c))
    assert typer == ["EARKIV", "EXPORT"]
    c.close()


def test_samma_jobb_startas_inte_tva_ganger(env, tmp_path):
    _, db = env
    from diarium import backup
    _mapp(db, tmp_path)
    c = _conn(db)
    c.execute("INSERT INTO jobb (typ, status, skapad_at, startad_av, args) VALUES ('KOPIA', 'KOR', ?, '1', '{}')",
              (datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),))
    c.commit()
    pagaende = c.execute("SELECT MAX(id) FROM jobb").fetchone()[0]
    assert backup.aktivt_jobb(c)["id"] == pagaende
    c.close()
    assert backup.starta_jobb(db, os.environ["DIARIUM_STORE"], "KOPIA", {}, startad_av="1") == pagaende


def test_okand_jobbtyp(env):
    _, db = env
    from diarium import backup
    with pytest.raises(ValueError):
        backup.starta_jobb(db, os.environ["DIARIUM_STORE"], "RADERA_ALLT", {}, startad_av="1")


def test_schemat_foljer_installningarna(env, tmp_path):
    _, db = env
    from diarium import backup
    _mapp(db, tmp_path, backup_tid="02:00", provlas_dag="6", provlas_tid="03:30", backup_skicka="0")
    mandag = datetime(2027, 3, 1, 14, 0, tzinfo=SE)  # måndag
    startade = backup.schema_tick(db, os.environ["DIARIUM_STORE"], nu=mandag, vanta=True)
    c = _conn(db)
    typer = [c.execute("SELECT typ FROM jobb WHERE id = ?", (i,)).fetchone()[0] for i in startade]
    assert typer == ["KOPIA", "PROVLAS"]  # kopian först, sedan söndagens provläsning som inte är gjord
    assert c.execute("SELECT varde FROM installning WHERE nyckel = 'schema_senast'").fetchone()
    c.close()
    assert backup.schema_tick(db, os.environ["DIARIUM_STORE"], nu=mandag + timedelta(minutes=1), vanta=True) == []
    # Natten efter: ny kopia, men ingen ny provläsning (nästa är på söndag).
    tisdag = datetime(2027, 3, 2, 2, 5, tzinfo=SE)
    startade = backup.schema_tick(db, os.environ["DIARIUM_STORE"], nu=tisdag, vanta=True)
    c = _conn(db)
    assert [c.execute("SELECT typ FROM jobb WHERE id = ?", (i,)).fetchone()[0] for i in startade] == ["KOPIA"]
    c.close()
    # Avstängt schema: inget händer.
    c = _conn(db)
    backup.spara(c, "backup_pa", "0", aktor_id="1")
    backup.spara(c, "provlas_pa", "0", aktor_id="1")
    c.close()
    assert backup.schema_tick(db, os.environ["DIARIUM_STORE"], nu=tisdag + timedelta(days=7), vanta=True) == []


def test_nasta_tider(env, tmp_path):
    _, db = env
    from diarium import backup
    _mapp(db, tmp_path, backup_tid="02:00", provlas_dag="6", provlas_tid="03:30")
    c = _conn(db)
    nasta = backup.nasta_tider(c, nu=datetime(2027, 3, 1, 14, 0, tzinfo=SE))
    assert nasta["kopia"] == datetime(2027, 3, 2, 2, 0, tzinfo=SE)
    assert nasta["provlas"] == datetime(2027, 3, 7, 3, 30, tzinfo=SE)
    backup.spara(c, "backup_pa", "0", aktor_id="1")
    assert backup.nasta_tider(c, nu=datetime(2027, 3, 1, 14, 0, tzinfo=SE))["kopia"] is None
    c.close()


def test_oversikten(env, tmp_path):
    _, db = env
    from diarium import backup
    c = _conn(db)
    o = backup.oversikt(c)
    assert any("Välj var" in v for v in o["varningar"])
    c.close()
    _mapp(db, tmp_path)  # samma disk som databasen i testet
    c = _conn(db)
    o = backup.oversikt(c)
    assert any("samma disk" in v for v in o["varningar"])
    assert any("chemat" in v for v in o["varningar"])  # schemat har aldrig körts
    assert o["nasta"]["kopia"] is not None and o["aktivt_jobb"] is None
    assert set(o) >= {"kopia", "uppladdning", "provlasning", "varningar", "nasta", "aktivt_jobb", "senaste_jobb",
                      "installningar", "schema_igang"}
    c.close()


def test_storlek_cachas_utan_ny_os_walk(env, tmp_path, monkeypatch):
    """Analysen 2026-11-02 (3.3): storleken på kopior, exporter och arkivpaket sparas när jobbet är klart, så att
    /sakerhetskopia inte går igenom alla filer vid varje sidvisning."""
    _, db = env
    from diarium import backup
    _mapp(db, tmp_path, backup_skicka="0")
    assert _kor(db, "KOPIA")["status"] == "KLAR"
    assert _kor(db, "EXPORT", {"krypterad": False})["status"] == "KLAR"
    assert _kor(db, "EARKIV", {"ar": None, "pdfa": False})["status"] == "KLAR"

    c = _conn(db)
    kopior_fore = backup.kopior(c)
    exp_fore = backup.exporter(c)
    assert len(kopior_fore) == 1 and kopior_fore[0]["storlek"] > 0
    assert len(exp_fore) == 2 and all(e["storlek"] > 0 for e in exp_fore)

    # Töm minnescachen (som efter en omstart): storleken ska fortfarande komma ur databasen utan os.walk.
    backup._STORLEK_CACHE.clear()
    def forbjuden_walk(*a, **kw):
        raise AssertionError("os.walk ska inte anropas för redan sparade paketstorlekar")
    monkeypatch.setattr(backup.os, "walk", forbjuden_walk)

    kopior_efter = backup.kopior(c)
    exp_efter = backup.exporter(c)
    c.close()
    assert kopior_efter[0]["storlek"] == kopior_fore[0]["storlek"]
    assert {e["namn"]: e["storlek"] for e in exp_efter} == {e["namn"]: e["storlek"] for e in exp_fore}



def test_aterstall_diariet_fran_en_kopia(env, tmp_path):
    """Återställning från webbsidan: först tas en ny kopia av diariet som det är nu (så att det går att ångra),
    sedan läses den valda kopian in i det levande diariet. Loggkedjan är hel efteråt."""
    _, db = env
    from diarium import backup
    from diarium.db import verifiera_kedja
    _mapp(db, tmp_path, backup_skicka="0")
    j = _kor(db, "KOPIA")
    kopia = j["resultat"]["kopia"]
    import time
    time.sleep(1.1)
    c = _conn(db)
    c.execute("INSERT INTO arende (arende_nr, rubrik, oppnad_at) VALUES ('2099-0001', 'Efter kopian', '2099-01-01')")
    c.commit()
    backup.spara(c, "backup_dagar", "60", aktor_id="1")  # ändrad efter kopian
    c.close()
    j = _kor(db, "ATERSTALL", {"kopia": kopia})
    assert j["status"] == "KLAR", j
    assert j["resultat"]["sakerhetskopia_fore"].startswith("diarium-") and j["resultat"]["sakerhetskopia_fore"] != kopia
    assert rader(db, "SELECT COUNT(*) FROM arende WHERE arende_nr = '2099-0001'") == 0
    # Hittat i den visuella genomgången: säkerhetskopians inställningar gällde systemet och backade med innehållet.
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'backup_dagar'") == "60"
    # ... och läget visade den gamla kopians tider. Nu är den senaste kopian säkerhetskopian före återställningen.
    c2 = _conn(db)
    o = backup.oversikt(c2)
    c2.close()
    fore = j["resultat"]["sakerhetskopia_fore"]
    tid = datetime.strptime(fore[len("diarium-"):], "%Y-%m-%dT%H%M%S").replace(tzinfo=timezone.utc)
    assert abs((datetime.strptime(o["kopia"]["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) - tid).total_seconds()) < 5
    c = _conn(db)
    assert verifiera_kedja(c)[0]
    assert c.execute("SELECT kanal FROM audit_logg ORDER BY id DESC LIMIT 1").fetchone()[0] == "aterstallning"
    assert c.execute("SELECT COUNT(*) FROM jobb").fetchone()[0] >= 1  # jobbtabellen finns kvar efter återställningen
    assert len([k for k in backup.kopior(c) if k["typ"] == "KOPIA"]) == 2
    c.close()


def test_aterstall_kraver_en_kopia_i_mappen(env, tmp_path):
    _, db = env
    _mapp(db, tmp_path)
    j = _kor(db, "ATERSTALL", {"kopia": "../../etc"})
    assert j["status"] == "FEL"


def test_kommandot_schema(env, tmp_path, monkeypatch):
    _, db = env
    from diarium.sakerhetskopia import main
    _mapp(db, tmp_path, backup_skicka="0")
    monkeypatch.setenv("DIARIUM_DB", db)
    anrop = []
    from diarium import lagkallor
    monkeypatch.setattr(lagkallor, "schema_tick", lambda db_path, vanta=False: anrop.append(vanta))
    assert main(["--schema"]) == 0
    assert rader(db, "SELECT COUNT(*) FROM jobb WHERE typ = 'KOPIA' AND status = 'KLAR' AND startad_av = 'SCHEMA'") == 1
    assert anrop == [True], "timern (DIARIUM_SCHEMA=0) kör också lagwikins kontroll, och väntar på den"
