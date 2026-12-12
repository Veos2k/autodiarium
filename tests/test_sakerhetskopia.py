"""Gate (senior): säkerhetskopian är hel, kan kontrolleras och upptäcker saknade eller ändrade filer.
Beslut av användaren 2026-09-26: kopian i huset är okrypterad, kopian som lämnar huset är krypterad,
och det ska gå att läsa tillbaka den. Bara krypterade filer får skickas till molnet."""
import json
import os
import shutil
import sqlite3
import time

import pytest

from test_ui_flows import env, rader  # noqa: F401


def test_kopia_och_kontroll(env, tmp_path, monkeypatch):
    _, db = env
    from datetime import datetime, timedelta, timezone
    from diarium import sakerhetskopia as sk
    from diarium.sakerhetskopia import ta_kopia, kontrollera, main
    store = os.environ["DIARIUM_STORE"]
    nu = datetime.now(timezone.utc)
    monkeypatch.setattr(sk, "_nu", lambda: nu)
    mapp, res = ta_kopia(db, store, str(tmp_path))
    assert res["ok"], res
    assert res["antal_filer"] == rader(db, "SELECT COUNT(DISTINCT sha256) FROM fil") > 0
    assert os.path.exists(os.path.join(mapp, "KONTROLL.json"))
    c = sqlite3.connect(os.path.join(mapp, "diarium.db"))
    assert c.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == rader(db, "SELECT COUNT(*) FROM handling")
    c.close()

    # En andra kopia återanvänder filerna (hårda länkar) och är också hel.
    monkeypatch.setattr(sk, "_nu", lambda: nu + timedelta(seconds=5))
    mapp2, res2 = ta_kopia(db, store, str(tmp_path))
    assert mapp2 != mapp and res2["ok"]

    # Ändrad och saknad fil upptäcks.
    c = sqlite3.connect(os.path.join(mapp, "diarium.db"))
    a, b = [r[0] for r in c.execute("SELECT DISTINCT sha256 FROM fil LIMIT 2")]
    c.close()
    pa = os.path.join(mapp, "filer", a[:2], a)
    os.remove(pa)
    open(pa, "wb").write(b"manipulerad")
    os.remove(os.path.join(mapp, "filer", b[:2], b))
    res = kontrollera(mapp)
    assert not res["ok"] and res["antal_fel"] == 2
    assert main(["--kontrollera", mapp]) == 1
    assert main(["--kontrollera", mapp2]) == 0


def _losen(tmp_path):
    """gpg med lösenord: inget nyckelknippe behövs, och testet rör inte användarens ~/.gnupg."""
    fil = tmp_path / "losen.txt"
    fil.write_text("ett långt lösenord som bara systemadminen har\n")
    fil.chmod(0o600)
    os.environ["GNUPGHOME"] = str(tmp_path / "gnupg")
    os.makedirs(os.environ["GNUPGHOME"], mode=0o700, exist_ok=True)
    os.environ["DIARIUM_BACKUP_LOSENFIL"] = str(fil)
    os.environ.pop("DIARIUM_BACKUP_MOTTAGARE", None)
    return str(fil)


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg saknas")
def test_krypterad_blob_och_aterlasning(env, tmp_path):
    """Hela vägen: kopia -> krypterad blob -> tillbaka till en ny databas som går att läsa."""
    _, db = env
    from diarium.sakerhetskopia import aterlas, gor_blob, ta_kopia
    store = os.environ["DIARIUM_STORE"]
    _losen(tmp_path)
    mapp, res = ta_kopia(db, store, str(tmp_path / "kopior"))
    blob = gor_blob(mapp)

    assert blob.endswith(".gpg") and os.path.getsize(blob) > 0
    assert oct(os.stat(blob).st_mode)[-3:] == "600"
    rått = open(blob, "rb").read()
    assert b"Exempelskolan" not in rått and b"SQLite format" not in rått, "blobben får inte gå att läsa"

    ny_db, nya_filer = str(tmp_path / "ny" / "diarium.db"), str(tmp_path / "ny" / "objects")
    # Ändrat medvetet (2026-12-11): på en ny server ligger diariets kopia-nyckel bredvid databasen, annars vägras
    # kopian (docs/plan/2026-12-11_signerade_sakerhetskopior.md, S5).
    os.makedirs(tmp_path / "ny")
    # Ändrat medvetet (2026-12-12, plan 2026-12-11_nyckelstatus_och_namngivna_elever 1.2–1.3): den gamla serverns
    # publika nyckel läggs i betrodda-nycklar i stället för att den hemliga kopia-nyckel kopieras.
    from test_signerade_kopior import _lita_pa
    _lita_pa(db, tmp_path / "ny")
    svar = aterlas(blob, ny_db, nya_filer)
    assert svar["ok"] and svar["antal_filer"] == res["antal_filer"]
    c = sqlite3.connect(ny_db)
    assert c.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == rader(db, "SELECT COUNT(*) FROM handling")
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE kanal = 'aterlasning'").fetchone()[0] == 1
    c.close()
    sha = rader(db, "SELECT sha256 FROM fil LIMIT 1")
    assert os.path.exists(os.path.join(nya_filer, sha[:2], sha)), "filen finns med rätt namn"

    # Skriver inte över en databas som finns, om man inte säger till.
    with pytest.raises(OSError, match="finns redan"):
        aterlas(blob, ny_db, nya_filer)
    assert aterlas(blob, ny_db, nya_filer, skriv_over=True)["ok"]


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg saknas")
def test_trasig_blob_lases_inte_tillbaka(env, tmp_path):
    """En kopia som någon har ändrat i ska inte gå att läsa tillbaka."""
    _, db = env
    from diarium.sakerhetskopia import aterlas, gor_blob, kontrollera, ta_kopia
    _losen(tmp_path)
    mapp, _ = ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    sha = rader(db, "SELECT sha256 FROM fil LIMIT 1")
    p = os.path.join(mapp, "filer", sha[:2], sha)
    os.chmod(p, 0o600)  # filerna är skrivskyddade
    open(p, "wb").write("annat innehåll".encode())
    assert not kontrollera(mapp)["ok"]
    with pytest.raises(OSError, match="inte hel"):
        aterlas(gor_blob(mapp), str(tmp_path / "x.db"), str(tmp_path / "xobj"))


def test_bara_krypterat_far_lamna_huset(env, tmp_path):
    """Okrypterade kopior får aldrig skickas till molnet."""
    from diarium.sakerhetskopia import ladda_upp
    with pytest.raises(OSError, match="Bara krypterade"):
        ladda_upp(str(tmp_path / "kopia.tar.gz"), "gdrive:diarium")


def test_gamla_kopior_rensas(env, tmp_path):
    """Gallring och radering ska få effekt även i kopiorna: äldre än så här många dagar tas bort."""
    from diarium.sakerhetskopia import rensa
    mal = tmp_path / "kopior"
    mal.mkdir()
    (mal / "diarium-2020-01-01T020000").mkdir()
    (mal / "diarium-2020-01-02T020000.tar.gz.gpg").write_bytes(b"x")
    ny = mal / f"diarium-{time.strftime('%Y-%m-%dT%H%M%S')}"
    ny.mkdir()
    (mal / "annat").mkdir()
    os.environ.pop("DIARIUM_BACKUP_FJARR", None)
    bort = rensa(str(mal), dagar=90)
    assert sorted(bort) == ["diarium-2020-01-01T020000", "diarium-2020-01-02T020000.tar.gz.gpg"]
    assert ny.exists() and (mal / "annat").exists()


def test_kopian_star_i_loggen(env, tmp_path):
    """Varje säkerhetskopia loggas, så att revisorn kan se att de tas."""
    _, db = env
    from diarium.sakerhetskopia import ta_kopia
    ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    c = sqlite3.connect(db)
    rad = c.execute("SELECT aktor_typ, atgard, efter FROM audit_logg WHERE kanal = 'sakerhetskopia'").fetchone()
    c.close()
    assert rad[0] == "SYSTEM" and rad[1] == "EXPORT" and json.loads(rad[2])["ok"] is True


def test_rensa_i_molnet_hoppar_over_papperskorgen(env, tmp_path, monkeypatch):
    """F1 (juridik_backup.md): Google Drive lägger borttagna filer i papperskorgen i cirka 30 dagar.
    Då lever kopiorna i 120 dagar, inte 90 som registerförteckningen säger. Rensningen ska ta bort på riktigt."""
    import diarium.sakerhetskopia as sk
    anrop = []
    monkeypatch.setattr(sk, "_kor", lambda argv, **kw: anrop.append(argv))
    mal = tmp_path / "kopior"
    mal.mkdir()
    sk.rensa(str(mal), dagar=90, fjarr="gdrive:diarium")
    assert anrop == [["rclone", "delete", "--drive-use-trash=false", "--min-age", "90d", "--", "gdrive:diarium"]]


def test_kor_har_timeout_och_ger_begripligt_fel(monkeypatch):
    """Ett hängande externt program (gpg/rclone) ska avbrytas efter timeout och ge OSError."""
    import subprocess
    import diarium.sakerhetskopia as sk

    anrop = {}

    def fejk_run(argv, **kw):
        anrop["timeout"] = kw.get("timeout")
        raise subprocess.TimeoutExpired(argv, kw.get("timeout"))

    monkeypatch.setattr(sk.subprocess, "run", fejk_run)
    with pytest.raises(OSError, match="svarade inte"):
        sk._kor(["rclone", "version"])
    assert anrop["timeout"] and anrop["timeout"] > 0


def test_molnet_far_ta_timmar(env, tmp_path, monkeypatch):
    """En stor kopia på en långsam lina kan ta mer än 10 minuter att skicka. Uppladdningen och rensningen i molnet får
    därför längre tid än gpg (seniorn 2026-11-20, efter granskningen av timeouten)."""
    import diarium.sakerhetskopia as sk
    tider = []
    monkeypatch.setattr(sk, "_kor", lambda argv, **kw: tider.append((argv[1], kw.get("timeout"))))
    mal = tmp_path / "kopior"
    mal.mkdir()
    sk.rensa(str(mal), dagar=90, fjarr="gdrive:diarium")
    fil = tmp_path / "kopia.tar.gz.gpg"
    fil.write_bytes(b"x")
    sk.ladda_upp(str(fil), "gdrive:diarium")
    assert {t for _, t in tider} == {sk.MOLN_TIMEOUT} and sk.MOLN_TIMEOUT >= 3600
