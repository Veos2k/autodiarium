"""Gate (senior): inställningarna för säkerhetskopian sparas i diariet och kan ändras på webbsidan.
Beslut av användaren 2026-09-27: allt om säkerhetskopian ska gå att sköta i webbläsaren, inte i filer."""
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


def test_standard_miljo_och_installning(env, monkeypatch):
    _, db = env
    from diarium import backup
    monkeypatch.delenv("DIARIUM_BACKUP_DAGAR", raising=False)
    c = _conn(db)
    inst = backup.installningar(c)
    assert set(backup.NYCKLAR) <= set(inst)
    assert inst["backup_dagar"] == {"varde": "90", "kalla": "standard"}
    assert inst["backup_tid"]["varde"] == "02:00" and inst["provlas_dag"]["varde"] == "6"
    monkeypatch.setenv("DIARIUM_BACKUP_DAGAR", "30")
    assert backup.installningar(c)["backup_dagar"] == {"varde": "30", "kalla": "miljo"}
    assert backup.spara(c, "backup_dagar", " 60 ", aktor_id="1") == "60"
    assert backup.installningar(c)["backup_dagar"] == {"varde": "60", "kalla": "installning"}
    assert backup.varde(c, "backup_dagar") == "60"
    rad = c.execute("SELECT atgard, rad_id, fore, efter, aktor_id FROM audit_logg WHERE tabell = 'installning' "
                    "ORDER BY id DESC LIMIT 1").fetchone()
    assert tuple(rad) == ("UPDATE", "backup_dagar", None, "60", "1")
    c.close()


@pytest.mark.parametrize("nyckel,varde", [
    ("backup_tid", "25:00"), ("backup_tid", "2"), ("provlas_tid", "12:60"), ("backup_dagar", "3"),
    ("backup_dagar", "tio"), ("provlas_dag", "7"), ("backup_pa", "ja"), ("backup_mapp", "relativ/mapp"),
    ("backup_fjarr", "inte ett mål"), ("export_mapp", "../ut"), ("okand_nyckel", "1"),
])
def test_ogiltiga_varden_sparas_inte(env, nyckel, varde):
    _, db = env
    from diarium import backup
    c = _conn(db)
    with pytest.raises(ValueError) as e:
        backup.spara(c, nyckel, varde, aktor_id="1")
    assert str(e.value)  # ett begripligt fel på svenska
    assert c.execute("SELECT COUNT(*) FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()[0] == 0
    c.close()


def test_mappen_skapas_och_maste_ga_att_skriva_i(env, tmp_path):
    _, db = env
    from diarium import backup
    c = _conn(db)
    ny = tmp_path / "disk2" / "kopior"
    assert backup.spara(c, "backup_mapp", str(ny), aktor_id="1") == str(ny)
    assert ny.is_dir()
    if os.geteuid() != 0:
        las = tmp_path / "las"
        las.mkdir()
        las.chmod(0o500)
        with pytest.raises(ValueError, match="skriva"):
            backup.spara(c, "backup_mapp", str(las / "x"), aktor_id="1")
        las.chmod(0o700)
    c.close()


def test_harledda_platser(env, tmp_path, monkeypatch):
    """Exporter och gallringsjournalen hamnar bredvid kopiorna om inget annat är valt."""
    _, db = env
    from diarium import backup, service
    monkeypatch.delenv("DIARIUM_GALLRINGSJOURNAL", raising=False)
    monkeypatch.delenv("DIARIUM_EXPORT_MAPP", raising=False)
    c = _conn(db)
    assert backup.export_mapp(c) is None
    backup.spara(c, "backup_mapp", str(tmp_path / "k"), aktor_id="1")
    assert backup.export_mapp(c) == str(tmp_path / "k" / "export")
    assert service.gallringsjournal_sokvag(c) == str(tmp_path / "k" / "gallringsjournal.jsonl")
    backup.spara(c, "gallringsjournal", str(tmp_path / "j" / "journal.jsonl"), aktor_id="1")
    assert service.gallringsjournal_sokvag(c) == str(tmp_path / "j" / "journal.jsonl")
    c.close()
    # Utan anslutning läses inställningen ur databasen i DIARIUM_DB.
    monkeypatch.setenv("DIARIUM_DB", db)
    assert service.gallringsjournal_sokvag() == str(tmp_path / "j" / "journal.jsonl")


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg saknas")
def test_publik_nyckel_kan_laggas_till_och_valjas(env, tmp_path):
    _, db = env
    from diarium import backup
    fp = _nyckel(tmp_path)
    publik = subprocess.run(["gpg", "--armor", "--export", fp], check=True, capture_output=True, text=True).stdout
    hemlig = subprocess.run(["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase", "", "--armor",
                             "--export-secret-keys", fp], check=True, capture_output=True, text=True).stdout
    _gpg_hem(tmp_path, "server")  # servern har bara den publika nyckeln
    c = _conn(db)
    with pytest.raises(ValueError, match="finns inte"):
        backup.spara(c, "backup_mottagare", fp, aktor_id="1")
    with pytest.raises(ValueError, match="hemlig"):
        backup.importera_nyckel(hemlig)
    assert backup.importera_nyckel(publik) == fp
    nycklar = backup.gpg_nycklar()
    assert [n["fingeravtryck"] for n in nycklar] == [fp] and "backup@skolan.example" in nycklar[0]["namn"]
    assert backup.spara(c, "backup_mottagare", fp, aktor_id="1") == fp
    c.close()


def test_molnmal_listas_och_testas(env, monkeypatch):
    from diarium import backup
    anrop = []

    def falsk(args, timeout=60):
        anrop.append(args)
        if args[0] == "listremotes":
            return 0, "gdrive:\ngdrive-krypterad:\n"
        return 0, "kopior/\n"
    monkeypatch.setattr(backup, "_rclone", falsk)
    assert backup.rclone_mal() == ["gdrive:", "gdrive-krypterad:"]
    res = backup.testa_molnet("gdrive-krypterad:diarium")
    assert res["ok"] is True and anrop[-1][-1] == "gdrive-krypterad:diarium"
    assert anrop[-2] == ["mkdir", "--", "gdrive-krypterad:diarium"], "mappen skapas, så att testet går före den första kopian"
    monkeypatch.setattr(backup, "_rclone", lambda args, timeout=60: (1, "Failed to create file system: didn't find section"))
    res = backup.testa_molnet("fel:diarium")
    assert res["ok"] is False and "section" in res["text"]
    monkeypatch.setattr(backup, "_rclone", lambda args, timeout=60: (None, "rclone saknas"))
    assert backup.rclone_mal() == []


def test_kopior_listas(env, tmp_path):
    _, db = env
    from diarium import backup
    from diarium.sakerhetskopia import ta_kopia
    c = _conn(db)
    mapp = tmp_path / "k"
    backup.spara(c, "backup_mapp", str(mapp), aktor_id="1")
    assert backup.kopior(c) == []
    kopia, _ = ta_kopia(db, os.environ["DIARIUM_STORE"], str(mapp))
    (mapp / (os.path.basename(kopia) + ".tar.gz.gpg")).write_bytes(b"krypterat")
    (mapp / "annat.txt").write_text("x")
    lista = backup.kopior(c)
    assert [k["typ"] for k in lista] == ["KOPIA", "BLOB"] or [k["typ"] for k in lista] == ["BLOB", "KOPIA"]
    k = next(x for x in lista if x["typ"] == "KOPIA")
    assert k["namn"] == os.path.basename(kopia) and k["ok"] is True and k["storlek"] > 0 and k["tid"]
    c.close()


@pytest.mark.parametrize("nyckel,varde", [
    ("backup_tid", "02:00"), ("backup_tid", "23:59"), ("provlas_tid", "00:00"), ("backup_dagar", "7"),
    ("provlas_dag", "0"), ("backup_pa", "0"), ("backup_fjarr", "gdrive-krypterad:diarium"), ("backup_fjarr", "s3:bucket/sökväg"),
    ("backup_fjarr", ""),
])
def test_giltiga_varden_sparas(env, nyckel, varde):
    _, db = env
    from diarium import backup
    c = _conn(db)
    assert backup.spara(c, nyckel, varde, aktor_id="1") == varde
    c.close()
