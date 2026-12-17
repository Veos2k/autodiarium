"""Gate (senior): diarium-export och diarium-import (nivå 1 i docs/research/standarder_export.md).
Beslut av användaren 2026-09-27: en hel export i öppna format (JSON, CSV, originalfilerna, MANIFEST) som
också ska kunna läsas tillbaka in i systemet, till exempel efter ett haveri. Exporten ska kunna krypteras."""
import csv
import hashlib
import io
import json
import os
import shutil
import sqlite3

import pytest

from test_ui_flows import env, logga_in, rader  # noqa: F401

# Ändrat medvetet (2026-12-17, T2): betrodd_webblasare lagrar 2FA-kakor och följer liksom session aldrig med i export
# (docs/plan/2026-12-17_inlogg_vecka_och_betrodd_webblasare.md, R7).
HOPPAS_OVER = {"session", "betrodd_webblasare"}  # inloggningar och 2FA-kakor följer aldrig med


def _tabeller(db):
    c = sqlite3.connect(db)
    namn = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND sql NOT LIKE 'CREATE VIRTUAL%'")
            if not r[0].startswith(("sqlite_", "fts_"))]
    c.close()
    return [n for n in namn if n not in HOPPAS_OVER]


def _rader(db, tabell, max_id=None):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    sql = f"SELECT * FROM {tabell}"
    if max_id is not None:
        sql += f" WHERE id <= {int(max_id)}"
    rows = [dict(r) for r in c.execute(sql + " ORDER BY rowid")]
    c.close()
    return rows


def _manifest_ok(mapp):
    rader_ = open(os.path.join(mapp, "MANIFEST.sha256"), encoding="utf-8").read().splitlines()
    sett = set()
    for rad in rader_:
        sha, rel = rad.split("  ", 1)
        with open(os.path.join(mapp, rel), "rb") as f:
            assert hashlib.sha256(f.read()).hexdigest() == sha, rel
        sett.add(rel)
    alla = set()
    for rot, _, filer in os.walk(mapp):
        for n in filer:
            rel = os.path.relpath(os.path.join(rot, n), mapp)
            # Ändrat medvetet (2026-12-11): SIGNATUR signerar mappen och står därför inte i manifestet
            # (docs/plan/2026-12-11_signerade_sakerhetskopior.md, S2).
            if rel not in ("MANIFEST.sha256", "SIGNATUR"):
                alla.add(rel)
    assert sett == alla
    return len(sett)


def test_exporten_ar_hel_och_i_oppna_format(env, tmp_path):
    _, db = env
    from diarium.export import exportera
    mapp = exportera(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut"))
    assert os.path.basename(mapp).startswith("export-")
    meta = json.load(open(os.path.join(mapp, "export.json"), encoding="utf-8"))
    assert meta["format"] == "autodiarium-export" and meta["version"] == 1
    for t in _tabeller(db):
        rows = json.load(open(os.path.join(mapp, "tabeller", f"{t}.json"), encoding="utf-8"))
        # Exporten loggas efter ögonblicksbilden, så den sista loggraden finns inte i exporten.
        max_id = rader(db, "SELECT MAX(id) FROM audit_logg") - 1 if t == "audit_logg" else None
        assert rows == _rader(db, t, max_id=max_id), t
        assert meta["antal"][t] == len(rows)
    assert not os.path.exists(os.path.join(mapp, "tabeller", "session.json"))
    assert not os.path.exists(os.path.join(mapp, "tabeller", "betrodd_webblasare.json"))
    # Alla filer som databasen pekar på följer med, under sitt sha256-namn.
    c = sqlite3.connect(db)
    shas = {r[0] for r in c.execute("SELECT DISTINCT sha256 FROM fil")}
    c.close()
    for sha in shas:
        assert os.path.exists(os.path.join(mapp, "filer", sha[:2], sha))
    assert _manifest_ok(mapp) > len(shas)
    assert os.path.exists(os.path.join(mapp, "README.md"))
    readme = open(os.path.join(mapp, "README.md"), encoding="utf-8").read()
    assert "handling" in readme and "MANIFEST.sha256" in readme and "diarium-import" in readme


def test_csv_for_manniskor(env, tmp_path):
    _, db = env
    c = sqlite3.connect(db)
    c.execute("UPDATE handling SET avsandare = '=cmd|calc' WHERE id = (SELECT MIN(id) FROM handling)")
    c.commit()
    c.close()
    from diarium.export import exportera
    mapp = exportera(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut"))
    for namn, antal in (("arenden.csv", "SELECT COUNT(*) FROM arende"), ("handlingar.csv", "SELECT COUNT(*) FROM handling")):
        text = open(os.path.join(mapp, "csv", namn), encoding="utf-8").read()
        assert text.startswith("\ufeff")
        rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";"))
        assert len(rows) - 1 == rader(db, antal), namn
    assert "'=cmd|calc" in open(os.path.join(mapp, "csv", "handlingar.csv"), encoding="utf-8").read()


def test_exporten_loggas(env, tmp_path):
    _, db = env
    from diarium.export import exportera
    exportera(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut"))
    c = sqlite3.connect(db)
    rad = c.execute("SELECT aktor_typ, atgard FROM audit_logg WHERE kanal = 'export'").fetchone()
    c.close()
    assert rad == ("SYSTEM", "EXPORT")


def test_tur_och_retur(env, tmp_path, monkeypatch):
    """Efter ett haveri: exporten läses in i en tom databas. Allt ska vara som förut, loggkedjan hel,
    filerna läsbara, sökningen fungerar och användarna kan logga in igen."""
    client, db = env
    from diarium.db import verifiera_kedja
    from diarium.export import exportera, importera
    from diarium.store import Store
    mapp = exportera(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut"))
    ny_db, ny_store = str(tmp_path / "ny" / "d.db"), str(tmp_path / "ny" / "obj")
    # Ändrat medvetet (2026-12-11): på en ny server ligger diariets kopia-nyckel bredvid databasen, annars vägras
    # exporten (docs/plan/2026-12-11_signerade_sakerhetskopior.md, S5).
    os.makedirs(os.path.dirname(ny_db))
    # Ändrat medvetet (2026-12-12, plan 2026-12-11_nyckelstatus_och_namngivna_elever 1.2–1.3): den gamla serverns
    # publika nyckel läggs i betrodda-nycklar i stället för att den hemliga kopia-nyckel kopieras.
    from test_signerade_kopior import _lita_pa
    _lita_pa(db, os.path.dirname(ny_db))
    res = importera(mapp, ny_db, ny_store)
    assert res["ok"] is True
    antal_logg = json.load(open(os.path.join(mapp, "export.json"), encoding="utf-8"))["antal"]["audit_logg"]
    for t in _tabeller(db):
        if t == "audit_logg":
            assert _rader(ny_db, t, max_id=antal_logg) == _rader(db, t, max_id=antal_logg)
        else:
            assert _rader(ny_db, t) == _rader(db, t), t
    c = sqlite3.connect(ny_db)
    assert verifiera_kedja(c)[0]
    assert c.execute("SELECT atgard FROM audit_logg ORDER BY id DESC LIMIT 1").fetchone()[0] == "IMPORT"
    # Sökindexet är byggt igen.
    gammal = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM fts_handling").fetchone()[0] == \
        gammal.execute("SELECT COUNT(*) FROM fts_handling").fetchone()[0] > 0
    for (sha,) in c.execute("SELECT DISTINCT sha256 FROM fil"):
        assert Store(ny_store).read(sha)
    c.close()
    gammal.close()
    # Systemet går att använda på den inlästa databasen.
    monkeypatch.setenv("DIARIUM_DB", ny_db)
    monkeypatch.setenv("DIARIUM_STORE", ny_store)
    logga_in(client, "ADMIN")
    arende_nr = rader(ny_db, "SELECT arende_nr FROM arende ORDER BY id LIMIT 1")
    assert arende_nr in client.get("/sok").text


def test_andrad_eller_saknad_fil_stoppar_importen(env, tmp_path):
    _, db = env
    from diarium.export import exportera, importera
    mapp = exportera(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut"))
    p = os.path.join(mapp, "tabeller", "handling.json")
    rows = json.load(open(p, encoding="utf-8"))
    rows[0]["beskrivning"] = "ändrad i efterhand"
    json.dump(rows, open(p, "w", encoding="utf-8"))
    with pytest.raises(OSError, match="MANIFEST"):
        importera(mapp, str(tmp_path / "a.db"), str(tmp_path / "aobj"))
    assert not os.path.exists(tmp_path / "a.db")

    mapp2 = exportera(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut2"))
    fil = next(os.path.join(r, n) for r, _, f in os.walk(os.path.join(mapp2, "filer")) for n in f)
    os.chmod(fil, 0o600)
    os.remove(fil)
    with pytest.raises(OSError, match="MANIFEST"):
        importera(mapp2, str(tmp_path / "b.db"), str(tmp_path / "bobj"))


def test_skriver_inte_over_utan_att_du_sager_till(env, tmp_path):
    _, db = env
    from diarium.export import exportera, importera
    mapp = exportera(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut"))
    finns = tmp_path / "finns.db"
    finns.write_bytes(b"")
    with pytest.raises(OSError, match="skriv-over"):
        importera(mapp, str(finns), str(tmp_path / "obj"))
    (tmp_path / "finns.db-wal").write_bytes(b"gammal wal som inte hor till den nya databasen")
    assert importera(mapp, str(finns), str(tmp_path / "obj"), skriv_over=True)["ok"]
    assert not (tmp_path / "finns.db-wal").exists()
    assert rader(str(finns), "SELECT COUNT(*) FROM handling") == rader(db, "SELECT COUNT(*) FROM handling")


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg saknas")
def test_krypterad_export(env, tmp_path):
    _, db = env
    from test_sakerhetskopia import _losen
    _losen(tmp_path)
    from diarium.export import exportera, importera
    blob = exportera(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut"), krypterad=True)
    assert blob.endswith(".tar.gz.gpg") and os.path.isfile(blob)
    assert not [d for d in os.listdir(tmp_path / "ut") if not d.endswith(".gpg")]  # ingen okrypterad kvar
    assert b"handling" not in open(blob, "rb").read()
    res = importera(blob, str(tmp_path / "n.db"), str(tmp_path / "nobj"))
    assert res["ok"] and rader(str(tmp_path / "n.db"), "SELECT COUNT(*) FROM handling") == rader(db, "SELECT COUNT(*) FROM handling")


def test_kommandona(env, tmp_path):
    _, db = env
    from diarium.export import main_export, main_import
    ut = tmp_path / "ut"
    assert main_export([str(ut)]) == 0
    mapp = str(ut / os.listdir(ut)[0])
    assert main_export(["--kontrollera", mapp]) == 0
    assert main_import([mapp, "--db", str(tmp_path / "n.db"), "--filer", str(tmp_path / "nobj")]) == 0
    assert main_import([mapp, "--db", str(tmp_path / "n.db"), "--filer", str(tmp_path / "nobj")]) == 1  # finns redan
    open(os.path.join(mapp, "csv", "arenden.csv"), "a").write("x")
    assert main_export(["--kontrollera", mapp]) == 1


def test_manifest_med_sokvag_ut_eller_trasig_rad_avvisas(env, tmp_path):
    """Ett manipulerat MANIFEST.sha256 får varken läsa filer utanför mappen eller krascha kontrollen."""
    _, db = env
    from diarium.export import exportera, kontrollera_export
    hemlig = tmp_path / "utanfor.txt"
    hemlig.write_text("hemlig", encoding="utf-8")
    hemlig_sha = hashlib.sha256(hemlig.read_bytes()).hexdigest()

    mapp = exportera(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut"))
    manifest = os.path.join(mapp, "MANIFEST.sha256")
    with open(manifest, "a", encoding="utf-8") as f:
        f.write(f"{hemlig_sha}  ../utanfor.txt\n")
        f.write(f"{hemlig_sha}  {hemlig}\n")
        f.write("trasig-rad-utan-mellanslag\n")
    res = kontrollera_export(mapp)
    assert res["ok"] is False
    assert any("ogiltig sökväg" in fel for fel in res["fel"]), res["fel"]
    assert any("felaktig rad" in fel for fel in res["fel"]), res["fel"]


def test_import_avvisar_ogiltigt_filnamn_i_filer(env, tmp_path):
    """Filer under filer/ måste ha ett riktigt 64-teckens sha256-namn innan de skrivs till filförrådet."""
    _, db = env
    from diarium.export import _skriv_manifest, exportera, importera
    mapp = exportera(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut"))
    fel_fil = os.path.join(mapp, "filer", "xx", "inte-en-sha")
    os.makedirs(os.path.dirname(fel_fil), exist_ok=True)
    with open(fel_fil, "wb") as f:
        f.write(b"data")
    _skriv_manifest(mapp)
    # Ändrat medvetet (2026-12-11): signaturen stoppar en ändrad export först. Signera om, så att testet fortfarande
    # prövar kontrollen av filnamnen (den finns kvar som ett andra skydd).
    from diarium import signatur
    signatur.signera(mapp, db)
    with pytest.raises(OSError, match="ogiltigt filnamn"):
        importera(mapp, str(tmp_path / "ny.db"), str(tmp_path / "ny_obj"))


def test_uppladdad_zip_export_stoppar_zipbomb_och_symlink(env, tmp_path, monkeypatch):
    """ta_emot_export ska stoppa zip-bomber och symboliska länkar innan filerna hamnar i exportmappen."""
    import stat
    import zipfile
    from diarium import backup
    from diarium.db import connect

    _, db = env
    conn = connect(db)
    try:
        backup.spara(conn, "backup_mapp", str(tmp_path / "kopior"), aktor_id=1)

        # 1. Zip-bomb (överskrider max okomprimerad storlek)
        bomb = tmp_path / "export-2027-01-01T000000.zip"
        with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("export-2027-01-01T000000/stor.txt", b"A" * 5000)
        monkeypatch.setattr(backup, "EXPORT_ZIP_MAX_OKOMPRIMERAT", 1024)
        with pytest.raises(ValueError, match="för stor"):
            backup.ta_emot_export(conn, bomb.name, str(bomb), aktor_id=1)

        # 2. Symbolisk länk inne i zip-filen
        sym = tmp_path / "export-2027-01-02T000000.zip"
        with zipfile.ZipFile(sym, "w") as z:
            info = zipfile.ZipInfo("export-2027-01-02T000000/lank")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, "/etc/passwd")
        monkeypatch.setattr(backup, "EXPORT_ZIP_MAX_OKOMPRIMERAT", 10_000_000)
        with pytest.raises(ValueError, match="otillåten"):
            backup.ta_emot_export(conn, sym.name, str(sym), aktor_id=1)
    finally:
        conn.close()
