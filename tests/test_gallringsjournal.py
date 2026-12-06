"""Gate (senior): F2 i docs/research/juridik_backup.md. En återläst kopia får inte ta tillbaka handlingar som har
gallrats efter att kopian togs. Gallringen skrivs därför också i en journal utanför databasen, och återläsningen
gör om gallringen för allt i journalen som är nyare än kopian. Beslut av användaren 2026-09-27."""
import json
import os
import sqlite3
import time

import pytest

from test_ui_flows import env, rader  # noqa: F401


def _forbered(db):
    """En handling med en egen fil, så gammal att den får gallras, och ett gallringsbeslut."""
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    h = c.execute("SELECT h.id, f.sha256 FROM handling h JOIN fil f ON f.handling_id = h.id "
                  "WHERE (SELECT COUNT(*) FROM fil f2 WHERE f2.sha256 = f.sha256) = 1 ORDER BY h.id LIMIT 1").fetchone()
    c.execute("UPDATE handling SET inkom_at = '2018-01-15T10:00:00+01:00', bevaras_till = '2025-01-01' WHERE id = ?", (h["id"],))
    c.execute("INSERT INTO beslut (typ, beslutsfattare, beslutat_at) VALUES ('GALLRING', 'Bo Beslutsfattare', '2026-09-27T10:00:00+02:00')")
    bid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    c.commit()
    c.close()
    return h["id"], h["sha256"], bid


def _gallra(db, hid, bid):
    from diarium.db import connect
    from diarium.service import gallra
    from diarium.store import Store
    c = connect(db)
    gallra(c, [hid], bid, store=Store(os.environ["DIARIUM_STORE"]))
    c.close()


def test_gallring_skrivs_i_journalen(env, tmp_path, monkeypatch):
    _, db = env
    journal = tmp_path / "journal" / "gallringsjournal.jsonl"
    monkeypatch.setenv("DIARIUM_GALLRINGSJOURNAL", str(journal))
    hid, _, bid = _forbered(db)
    _gallra(db, hid, bid)
    rader_ = journal.read_text(encoding="utf-8").splitlines()
    assert len(rader_) == 1
    post = json.loads(rader_[0])
    assert post["handling_ids"] == [hid] and post["beslut_id"] == bid and post["ts"]
    assert post["beslut"]["typ"] == "GALLRING" and post["beslut"]["beslutsfattare"] == "Bo Beslutsfattare"
    assert oct(journal.stat().st_mode & 0o777) == oct(0o600)


def test_journalen_har_standardplats_bredvid_databasen(env, monkeypatch):
    _, db = env
    monkeypatch.delenv("DIARIUM_GALLRINGSJOURNAL", raising=False)
    from diarium.service import gallringsjournal_sokvag
    monkeypatch.setenv("DIARIUM_DB", db)
    assert gallringsjournal_sokvag() == os.path.join(os.path.dirname(os.path.abspath(db)), "gallringsjournal.jsonl")


def test_aterlasning_gor_om_gallringen(env, tmp_path, monkeypatch):
    _, db = env
    from datetime import datetime, timedelta, timezone
    from diarium import sakerhetskopia as sk
    from diarium.db import verifiera_kedja
    from diarium.sakerhetskopia import ta_kopia, aterlas, main
    journal = tmp_path / "gallringsjournal.jsonl"
    monkeypatch.setenv("DIARIUM_GALLRINGSJOURNAL", str(journal))
    hid, sha, bid = _forbered(db)
    # Kopian tas 5 sekunder före gallringen (deterministiskt utan time.sleep)
    monkeypatch.setattr(sk, "_nu", lambda: datetime.now(timezone.utc) - timedelta(seconds=5))
    mapp, _ = ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    monkeypatch.undo()
    monkeypatch.setenv("DIARIUM_GALLRINGSJOURNAL", str(journal))
    _gallra(db, hid, bid)  # efter kopian

    ny_db, ny_store = str(tmp_path / "ny.db"), str(tmp_path / "nyobj")
    res = aterlas(mapp, ny_db, ny_store)
    assert res["gallrat_igen"] == [hid]
    c = sqlite3.connect(ny_db)
    c.row_factory = sqlite3.Row
    h = c.execute("SELECT gallrad_at, avsandare, mottagare FROM handling WHERE id = ?", (hid,)).fetchone()
    assert h["gallrad_at"] and h["avsandare"] is None and h["mottagare"] is None
    assert tuple(c.execute("SELECT ursprungsnamn, extraherad_text FROM fil WHERE handling_id = ?", (hid,)).fetchone()) == (None, None)
    assert not os.path.exists(os.path.join(ny_store, sha[:2], sha))
    assert c.execute("SELECT COUNT(*) FROM fts_handling WHERE rowid = ?", (hid,)).fetchone()[0] == 0
    rad = c.execute("SELECT atgard, orsak FROM audit_logg WHERE tabell = 'handling' ORDER BY id DESC LIMIT 1").fetchone()
    assert rad["atgard"] == "DELETE" and "journal" in rad["orsak"] and str(bid) in rad["orsak"]
    assert verifiera_kedja(c)[0]
    c.close()

    # En gång till: inget att göra, och inget fel.
    res2 = aterlas(mapp, ny_db, ny_store, skriv_over=True)
    assert res2["gallrat_igen"] == [hid]
    # Via kommandot, med journalen angiven.
    monkeypatch.delenv("DIARIUM_GALLRINGSJOURNAL")
    assert main(["--aterlas", mapp, "--db", str(tmp_path / "c.db"), "--filer", str(tmp_path / "cobj"),
                 "--journal", str(journal)]) == 0
    assert rader(str(tmp_path / "c.db"), f"SELECT gallrad_at IS NOT NULL FROM handling WHERE id = {hid}") == 1


def test_gammal_gallring_i_journalen_rors_inte(env, tmp_path, monkeypatch):
    """Poster som är äldre än kopian finns redan i kopian och görs inte om."""
    _, db = env
    from datetime import datetime, timedelta, timezone
    from diarium import sakerhetskopia as sk
    from diarium.sakerhetskopia import ta_kopia, aterlas
    journal = tmp_path / "gallringsjournal.jsonl"
    monkeypatch.setenv("DIARIUM_GALLRINGSJOURNAL", str(journal))
    hid, _, bid = _forbered(db)
    _gallra(db, hid, bid)
    # Kopian tas 5 sekunder efter gallringen (deterministiskt utan time.sleep)
    monkeypatch.setattr(sk, "_nu", lambda: datetime.now(timezone.utc) + timedelta(seconds=5))
    mapp, _ = ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    res = aterlas(mapp, str(tmp_path / "ny.db"), str(tmp_path / "nyobj"))
    assert res["gallrat_igen"] == []
    assert rader(str(tmp_path / "ny.db"), "SELECT COUNT(*) FROM audit_logg WHERE orsak LIKE '%journal%'") == 0


def test_utan_journal_varnar_aterlasningen(env, tmp_path, monkeypatch):
    _, db = env
    from diarium.sakerhetskopia import ta_kopia, aterlas
    monkeypatch.delenv("DIARIUM_GALLRINGSJOURNAL", raising=False)
    mapp, _ = ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    res = aterlas(mapp, str(tmp_path / "ny.db"), str(tmp_path / "nyobj"), journal=str(tmp_path / "finns-inte.jsonl"))
    assert res["gallrat_igen"] == []
    assert "gallringsjournal" in res["varning"].lower()


def test_kopia_efter_gallring_ar_hel(env, tmp_path, monkeypatch):
    """Gallrade filer är borttagna ur förrådet. En kopia som tas efter en gallring ska ändå räknas som hel."""
    _, db = env
    from diarium.sakerhetskopia import ta_kopia
    monkeypatch.setenv("DIARIUM_GALLRINGSJOURNAL", str(tmp_path / "j.jsonl"))
    hid, _, bid = _forbered(db)
    _gallra(db, hid, bid)
    _, res = ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    assert res["ok"], res["fel"]
