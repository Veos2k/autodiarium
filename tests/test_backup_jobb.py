"""Gate (senior): säkerhetskopians steg körs som jobb som kan startas från webbsidan, av schemat eller av AI:n,
och schemat (när kopian tas och provläses) styrs av inställningarna i diariet. Beslut av användaren 2026-09-27."""
import os
import shutil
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


def test_kopia_oversikt_sparrar_och_nasta_tider(env, tmp_path):
    """Utan mapp -> fel + varning; okänd jobbtyp; översikt + nästa tider; spärr mot dubbelstart och traversal-återställning."""
    _, db = env
    from diarium import backup

    # Utan mapp: begripligt fel och varning i översikten.
    j_fel = _kor(db, "KOPIA")
    assert j_fel["status"] == "FEL" and "Välj" in j_fel["fel"]
    with pytest.raises(ValueError):
        backup.starta_jobb(db, os.environ["DIARIUM_STORE"], "RADERA_ALLT", {}, startad_av="1")
    c = _conn(db)
    assert any("Välj var" in v for v in backup.oversikt(c)["varningar"])
    c.close()

    # Med mapp: översiktsvarningar, nästa tider, path-traversal i återställning och dedup av aktivt jobb.
    _mapp(db, tmp_path, backup_tid="02:00", provlas_dag="6", provlas_tid="03:30", backup_skicka="0")
    c = _conn(db)
    o = backup.oversikt(c)
    assert any("samma disk" in v for v in o["varningar"]) and any("chemat" in v for v in o["varningar"])
    assert o["nasta"]["kopia"] is not None and o["aktivt_jobb"] is None
    assert set(o) >= {"kopia", "uppladdning", "provlasning", "varningar", "nasta", "aktivt_jobb", "senaste_jobb", "installningar", "schema_igang"}
    nasta = backup.nasta_tider(c, nu=datetime(2027, 3, 1, 14, 0, tzinfo=SE))
    assert nasta["kopia"] == datetime(2027, 3, 2, 2, 0, tzinfo=SE) and nasta["provlas"] == datetime(2027, 3, 7, 3, 30, tzinfo=SE)
    backup.spara(c, "backup_pa", "0", aktor_id="1")
    assert backup.nasta_tider(c, nu=datetime(2027, 3, 1, 14, 0, tzinfo=SE))["kopia"] is None
    c.close()

    assert _kor(db, "ATERSTALL", {"kopia": "../../etc"})["status"] == "FEL"

    c = _conn(db)
    c.execute("INSERT INTO jobb (typ, status, skapad_at, startad_av, args) VALUES ('KOPIA', 'KOR', ?, '1', '{}')",
              (datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),))
    c.commit()
    pagaende = c.execute("SELECT MAX(id) FROM jobb").fetchone()[0]
    assert backup.aktivt_jobb(c)["id"] == pagaende
    c.close()
    assert backup.starta_jobb(db, os.environ["DIARIUM_STORE"], "KOPIA", {}, startad_av="1") == pagaende


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg saknas")
def test_kopia_krypteras_och_skickas_till_molnet(env, tmp_path, monkeypatch):
    _, db = env
    from diarium import backup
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
    c = _conn(db)
    assert {k["typ"] for k in backup.kopior(c)} == {"KOPIA", "BLOB"}
    c.close()


def test_provlasning_export_arkivpaket_och_cachad_storlek_utan_os_walk(env, tmp_path, monkeypatch):
    """KOPIA, PROVLAS (senaste + specifik + traversal), EXPORT, EARKIV och DB-cachad paketstorlek utan ny os.walk."""
    _, db = env
    from diarium import backup
    _mapp(db, tmp_path, backup_skicka="0")
    j_k = _kor(db, "KOPIA")
    assert j_k["status"] == "KLAR" and j_k["resultat"]["kopia"].startswith("diarium-") and j_k["startad_av"] == "1" and j_k["klar_at"]
    namn = j_k["resultat"]["kopia"]

    j_p1 = _kor(db, "PROVLAS")
    assert j_p1["status"] == "KLAR" and j_p1["resultat"]["ok"] is True
    j_p2 = _kor(db, "PROVLAS", {"kopia": namn})
    assert j_p2["status"] == "KLAR" and j_p2["resultat"]["kalla"] == namn
    assert _kor(db, "PROVLAS", {"kopia": "../../etc"})["status"] == "FEL"

    j_ex = _kor(db, "EXPORT", {"krypterad": False})
    assert j_ex["status"] == "KLAR" and os.path.isdir(j_ex["resultat"]["sokvag"])
    j_ea = _kor(db, "EARKIV", {"ar": None, "pdfa": False})
    assert j_ea["status"] == "KLAR" and os.path.isdir(j_ea["resultat"]["sokvag"]) and "officiell" in j_ea["resultat"]

    c = _conn(db)
    kopior_fore = backup.kopior(c)
    exp_fore = backup.exporter(c)
    assert [k["typ"] for k in kopior_fore] == ["KOPIA"] and kopior_fore[0]["storlek"] > 0
    assert sorted(e["typ"] for e in exp_fore) == ["EARKIV", "EXPORT"] and all(e["storlek"] > 0 for e in exp_fore)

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


def test_schemat_foljer_installningarna_och_kommandot_schema(env, tmp_path, monkeypatch):
    """schema_tick (KOPIA + PROVLAS, ej dubbelt, nästa natt bara KOPIA, avstängt) samt CLI --schema med lagkallor."""
    _, db = env
    from diarium import backup, lagkallor
    from diarium.sakerhetskopia import main
    _mapp(db, tmp_path, backup_tid="02:00", provlas_dag="6", provlas_tid="03:30", backup_skicka="0")

    mandag = datetime(2027, 3, 1, 14, 0, tzinfo=SE)
    startade = backup.schema_tick(db, os.environ["DIARIUM_STORE"], nu=mandag, vanta=True)
    c = _conn(db)
    assert [c.execute("SELECT typ FROM jobb WHERE id = ?", (i,)).fetchone()[0] for i in startade] == ["KOPIA", "PROVLAS"]
    assert c.execute("SELECT varde FROM installning WHERE nyckel = 'schema_senast'").fetchone()
    c.close()
    assert backup.schema_tick(db, os.environ["DIARIUM_STORE"], nu=mandag + timedelta(minutes=1), vanta=True) == []

    tisdag = datetime(2027, 3, 2, 2, 5, tzinfo=SE)
    startade2 = backup.schema_tick(db, os.environ["DIARIUM_STORE"], nu=tisdag, vanta=True)
    c = _conn(db)
    assert [c.execute("SELECT typ FROM jobb WHERE id = ?", (i,)).fetchone()[0] for i in startade2] == ["KOPIA"]
    backup.spara(c, "backup_pa", "0", aktor_id="1")
    backup.spara(c, "provlas_pa", "0", aktor_id="1")
    c.close()
    assert backup.schema_tick(db, os.environ["DIARIUM_STORE"], nu=tisdag + timedelta(days=7), vanta=True) == []

    # Kommandot --schema (timern) kör både backup.schema_tick och lagkallor.schema_tick med vanta=True.
    c = _conn(db)
    backup.spara(c, "backup_pa", "1", aktor_id="1")
    c.execute("DELETE FROM jobb")
    c.commit()
    c.close()
    monkeypatch.setenv("DIARIUM_DB", db)
    anrop = []
    monkeypatch.setattr(lagkallor, "schema_tick", lambda db_path, vanta=False: anrop.append(vanta))
    assert main(["--schema"]) == 0
    assert rader(db, "SELECT COUNT(*) FROM jobb WHERE typ = 'KOPIA' AND status = 'KLAR' AND startad_av = 'SCHEMA'") == 1
    assert anrop == [True]


def test_aterstall_diariet_fran_en_kopia(env, tmp_path, monkeypatch):
    """Återställning från webbsidan: säkerhetskopia före, innehåll backar men inställningar/jobb bevaras och kedjan är hel."""
    _, db = env
    from diarium import backup, sakerhetskopia as sk
    from diarium.db import verifiera_kedja
    _mapp(db, tmp_path, backup_skicka="0")
    nu = datetime.now(timezone.utc)
    monkeypatch.setattr(sk, "_nu", lambda: nu - timedelta(seconds=10))
    kopia = _kor(db, "KOPIA")["resultat"]["kopia"]
    monkeypatch.setattr(sk, "_nu", lambda: nu)
    c = _conn(db)
    c.execute("INSERT INTO arende (arende_nr, rubrik, oppnad_at) VALUES ('2099-0001', 'Efter kopian', '2099-01-01')")
    c.commit()
    backup.spara(c, "backup_dagar", "60", aktor_id="1")
    c.close()
    j = _kor(db, "ATERSTALL", {"kopia": kopia})
    assert j["status"] == "KLAR", j
    fore = j["resultat"]["sakerhetskopia_fore"]
    assert fore.startswith("diarium-") and fore != kopia
    assert rader(db, "SELECT COUNT(*) FROM arende WHERE arende_nr = '2099-0001'") == 0
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'backup_dagar'") == "60"
    c = _conn(db)
    o = backup.oversikt(c)
    tid = datetime.strptime(fore[len("diarium-"):], "%Y-%m-%dT%H%M%S").replace(tzinfo=timezone.utc)
    assert abs((datetime.strptime(o["kopia"]["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) - tid).total_seconds()) < 5
    assert verifiera_kedja(c)[0]
    assert c.execute("SELECT kanal FROM audit_logg ORDER BY id DESC LIMIT 1").fetchone()[0] == "aterstallning"
    assert c.execute("SELECT COUNT(*) FROM jobb").fetchone()[0] >= 1
    assert len([k for k in backup.kopior(c) if k["typ"] == "KOPIA"]) == 2
    c.close()


def test_export_utan_och_med_krypteringsnyckel(env, tmp_path, monkeypatch):
    """Utan krypteringsnyckel erbjuds ingen krypterad export och felet nämner aldrig DIARIUM_*; med nyckel visas kryssrutan."""
    from bs4 import BeautifulSoup
    from diarium import export
    client, _ = env
    logga_in(client, "SYSADMIN")
    monkeypatch.delenv("DIARIUM_BACKUP_MOTTAGARE", raising=False)
    monkeypatch.delenv("DIARIUM_BACKUP_LOSENFIL", raising=False)
    s0 = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    assert s0.select_one("input#krypterad") is None and "ingen krypteringsnyckel är inställd" in s0.get_text()
    with pytest.raises(OSError) as fel:
        export.exportera(str(tmp_path / "d.db"), None, str(tmp_path), krypterad=True)
    assert "DIARIUM_" not in str(fel.value) and "krypteringsnyckel" in str(fel.value)
    monkeypatch.setenv("DIARIUM_BACKUP_LOSENFIL", "/finns/inte")
    assert BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser").select_one("input#krypterad[checked]") is not None
