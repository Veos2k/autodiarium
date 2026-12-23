"""SK1–SK3 (beslut av användaren 2026-12-23, docs/plan/2026-12-23_elevregister_lasar_och_gallring.md): en återläst kopia
får inte öppna stängda konton, ta bort skyddade personuppgifter eller öppna återkallade länkar. Exporter sparas inte för evigt."""
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from test_backup_jobb import _conn, _kor, _mapp
from test_ui_flows import env, logga_in, rader  # noqa: F401


def _post(client, vag, **data):
    r = client.post(vag, data=data, headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code < 300, (vag, r.status_code, r.text)


@pytest.fixture
def andrat(env, tmp_path, monkeypatch):  # noqa: F811
    """En kopia, och efter den, på sidorna: ett konto stängs, ett blir revisor och en elev får skyddade personuppgifter."""
    from diarium import sakerhetskopia as sk
    client, db = env
    monkeypatch.setenv("DIARIUM_GALLRINGSJOURNAL", str(tmp_path / "journal.jsonl"))
    _mapp(db, tmp_path, backup_skicka="0")
    c = _conn(db)
    stangs = c.execute("INSERT INTO anvandare (namn, roll, aktiv, far_besluta) VALUES ('Slutar Snart', 'BESLUTSFATTARE', 1, 1)").lastrowid
    byter = c.execute("INSERT INTO anvandare (namn, roll, aktiv) VALUES ('Byter Roll', 'ADMIN', 1)").lastrowid
    elev = c.execute("INSERT INTO person (typ, kalla, extern_id, namn, klass) VALUES ('ELEV', 'IMPORT', 'sk1', 'Alma Asp', '7A')").lastrowid
    c.execute("INSERT INTO betrodd_webblasare (id_hash, anvandare_id, skapad_at, senast_anvand_at) VALUES ('gammal', ?, 'x', 'x')", (stangs,))
    c.commit()
    c.close()
    nu = datetime.now(timezone.utc)
    monkeypatch.setattr(sk, "_nu", lambda: nu - timedelta(seconds=10))
    kopia = _kor(db, "KOPIA")["resultat"]["kopia"]
    monkeypatch.setattr(sk, "_nu", lambda: datetime.now(timezone.utc))
    logga_in(client, "SYSADMIN")
    _post(client, f"/api/anvandare/{stangs}/inaktivera")
    _post(client, f"/api/anvandare/{byter}/roll", roll="REVISOR")
    client.cookies.clear()
    logga_in(client, "EHT")
    _post(client, f"/api/eht/personer/{elev}/skydd", skydd="1")
    return db, tmp_path, kopia, stangs, byter, elev


def _kontrollera(db, stangs, byter, elev):
    c = sqlite3.connect(db)
    assert c.execute("SELECT aktiv, far_besluta FROM anvandare WHERE id = ?", (stangs,)).fetchone() == (0, 0)
    assert c.execute("SELECT roll FROM anvandare WHERE id = ?", (byter,)).fetchone()[0] == "REVISOR"
    assert c.execute("SELECT skydd FROM person WHERE id = ?", (elev,)).fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM betrodd_webblasare WHERE id_hash = 'gammal'").fetchone()[0] == 0
    c.close()


def test_aterstallning_pa_sidan_behaller_konton_och_skydd(andrat):
    db, _, kopia, stangs, byter, elev = andrat
    c = _conn(db)
    ny = c.execute("INSERT INTO anvandare (namn, roll, aktiv, far_besluta) VALUES ('Ny Efter Kopian', 'EHT', 1, 1)").lastrowid
    c.commit()
    c.close()
    j = _kor(db, "ATERSTALL", {"kopia": kopia})
    assert j["status"] == "KLAR", j
    _kontrollera(db, stangs, byter, elev)
    assert rader(db, f"SELECT aktiv || ':' || far_besluta FROM anvandare WHERE id = {ny}") == "1:0"


def test_aterlasning_pa_en_ny_server_foljer_journalen(andrat):
    from diarium.sakerhetskopia import aterlas
    db, tmp, kopia, stangs, byter, elev = andrat
    journal = (tmp / "journal.jsonl").read_text(encoding="utf-8")
    assert "Alma" not in journal and "Slutar" not in journal
    ny = str(tmp / "ny.db")
    aterlas(str(tmp / "kopior" / kopia), ny, str(tmp / "nyobj"), nyckel_db=db)
    _kontrollera(ny, stangs, byter, elev)
    assert rader(ny, "SELECT COUNT(*) FROM session") == 0


def test_en_annan_servers_journal_andrar_inte_kontona(andrat):
    """Flytt till en ny server: den nya serverns journal gäller andra konton och andra handlingar."""
    from diarium.sakerhetskopia import aterlas
    db, tmp, kopia, stangs, *_ = andrat
    j = tmp / "annan.jsonl"
    j.write_text(json.dumps({"ts": "2099-01-01T00:00:00Z", "diarium": "annat", "handling_ids": [1],
                             "lage": {"konton": [], "skydd": []}}) + "\n", encoding="utf-8")
    ny = str(tmp / "ny.db")
    assert aterlas(str(tmp / "kopior" / kopia), ny, str(tmp / "nyobj"), journal=str(j), nyckel_db=db)["gallrat_igen"] == []
    assert rader(ny, f"SELECT aktiv FROM anvandare WHERE id = {stangs}") == 1


def test_flytt_med_export_behaller_exportens_konton(andrat):
    from diarium import backup
    db, *_ = andrat
    c = _conn(db)
    nu = {**backup._las_atkomst(c), "diarium": "en annan server", "anvandare": [], "session": []}
    fore = c.execute("SELECT COUNT(*) FROM anvandare WHERE aktiv = 1").fetchone()[0]
    with c:
        backup._satt_atkomst(c, nu)
    assert c.execute("SELECT COUNT(*) FROM anvandare WHERE aktiv = 1").fetchone()[0] == fore
    c.close()


def test_gamla_exporter_tas_bort_med_kopiorna(env, tmp_path):  # noqa: F811
    _, db = env
    _mapp(db, tmp_path, backup_dagar="30", backup_skicka="0")
    mapp = tmp_path / "kopior" / "export"
    mapp.mkdir(parents=True, exist_ok=True)
    for namn, dagar in (("export-gammal", 31), ("export-ny", 1), ("utdrag-gammalt.zip", 31), ("rektorns-egen-fil.txt", 400)):
        p = mapp / namn
        p.mkdir() if namn.startswith("export") else p.write_text("x")
        tid = (datetime.now() - timedelta(days=dagar)).timestamp()
        os.utime(p, (tid, tid))
    assert set(_kor(db, "RENSA")["resultat"]["borttagna"]) >= {"export-gammal", "utdrag-gammalt.zip"}
    assert sorted(p.name for p in mapp.iterdir()) == ["export-ny", "rektorns-egen-fil.txt"]
