"""Gate (senior): nattlig säkerhetskopia med systemd-timer, provläsning och status under Inställningar.
Beslut av användaren 2026-09-27 (fråga 3: ja). GDPR art. 32.1 c och d: återställning ska gå, och den ska testas regelbundet.
Det ska synas att kopian tas och att den har lästs tillbaka."""
import configparser
import json
import os
import shutil
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401

ROT = os.path.join(os.path.dirname(__file__), "..")


def _logg(db, kanal):
    c = sqlite3.connect(db)
    r = c.execute("SELECT atgard, efter FROM audit_logg WHERE kanal = ? ORDER BY id DESC LIMIT 1", (kanal,)).fetchone()
    c.close()
    return r and (r[0], json.loads(r[1]) if r[1] else None)


def test_provlasning_av_kopia_loggas(env, tmp_path):
    _, db = env
    from diarium.sakerhetskopia import ta_kopia, provlas
    mapp, _ = ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    res = provlas(mapp, db)
    assert res["ok"] is True and res["kedja_ok"] is True
    assert res["antal_handlingar"] == rader(db, "SELECT COUNT(*) FROM handling")
    assert res["antal_filer"] == rader(db, "SELECT COUNT(DISTINCT sha256) FROM fil")
    atgard, efter = _logg(db, "provlasning")
    assert atgard == "KONTROLL" and efter["ok"] is True and efter["kalla"] == os.path.basename(mapp)


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg saknas")
def test_provlasning_av_krypterad_blob(env, tmp_path):
    _, db = env
    from test_sakerhetskopia import _losen
    _losen(tmp_path)
    from diarium.sakerhetskopia import ta_kopia, gor_blob, provlas
    mapp, _ = ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    assert provlas(gor_blob(mapp), db)["ok"] is True


def test_trasig_kopia_ger_misslyckad_provlasning(env, tmp_path):
    _, db = env
    from diarium.sakerhetskopia import ta_kopia, provlas, main
    mapp, _ = ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    fil = next(os.path.join(r, n) for r, _, f in os.walk(os.path.join(mapp, "filer")) for n in f)
    os.chmod(fil, 0o600)
    open(fil, "wb").write(b"trasig")
    res = provlas(mapp, db)
    assert res["ok"] is False and res["fel"]
    assert _logg(db, "provlasning")[1]["ok"] is False
    assert main(["--provlas", mapp]) == 1


def test_provlasning_av_senaste_kopian(env, tmp_path, monkeypatch):
    _, db = env
    from diarium import sakerhetskopia as sk
    from diarium.sakerhetskopia import ta_kopia, main
    mal = tmp_path / "kopior"
    nu = datetime.now(timezone.utc)
    monkeypatch.setattr(sk, "_nu", lambda: nu - timedelta(seconds=5))
    ta_kopia(db, os.environ["DIARIUM_STORE"], str(mal))
    monkeypatch.setattr(sk, "_nu", lambda: nu)
    ny, _ = ta_kopia(db, os.environ["DIARIUM_STORE"], str(mal))
    (mal / "annat").mkdir()
    assert main(["--provlas-senaste", str(mal)]) == 0
    assert _logg(db, "provlasning")[1]["kalla"] == os.path.basename(ny)
    assert main(["--provlas-senaste", str(tmp_path / "tom")]) == 1


def test_uppladdning_och_rensning_loggas(env, tmp_path, monkeypatch):
    _, db = env
    from test_sakerhetskopia import _losen
    import diarium.sakerhetskopia as sk
    if not shutil.which("gpg"):
        pytest.skip("gpg saknas")
    _losen(tmp_path)
    monkeypatch.setattr(sk, "_kor", lambda argv, **kw: None if argv[0] == "rclone" else sk.subprocess.run(argv, check=True, capture_output=True))
    monkeypatch.setenv("DIARIUM_BACKUP_FJARR", "gdrive:diarium")
    mal = tmp_path / "kopior"
    mal.mkdir()
    (mal / "diarium-2020-01-01T020000").mkdir()
    assert sk.main([str(mal), "--ladda-upp", "--rensa"]) == 0
    atgard, efter = _logg(db, "uppladdning")
    assert atgard == "EXPORT" and efter["fjarr"] == "gdrive:diarium" and efter["blob"].endswith(".gpg")
    atgard, efter = _logg(db, "rensning")
    assert "diarium-2020-01-01T020000" in efter["borttagna"]


def test_status(env, tmp_path):
    _, db = env
    from diarium.sakerhetskopia import status, ta_kopia, provlas
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    s = status(c)
    assert s["kopia"] is None and s["provlasning"] is None and s["varningar"]
    c.close()
    mapp, _ = ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    provlas(mapp, db)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    s = status(c)
    assert s["kopia"]["ok"] is True and s["provlasning"]["ok"] is True
    assert s["varningar"] == [] or all("uppladd" in v.lower() for v in s["varningar"])
    # Två dygn senare är kopian för gammal.
    s = status(c, nu=datetime.now(timezone.utc) + timedelta(days=2))
    assert any("dygn" in v for v in s["varningar"])
    # Ett halvår senare behövs en ny provläsning.
    s = status(c, nu=datetime.now(timezone.utc) + timedelta(days=200))
    assert any("provläs" in v.lower() for v in s["varningar"])
    c.close()


def test_status_under_installningar(env, tmp_path):
    client, db = env
    logga_in(client, "SYSADMIN")
    sida = BeautifulSoup(client.get("/installningar").text, "html.parser")
    kort = sida.find(id="sakerhetskopia")
    assert kort is not None and "Ingen säkerhetskopia" in kort.get_text()
    from diarium.sakerhetskopia import ta_kopia, provlas
    mapp, _ = ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    provlas(mapp, db)
    kort = BeautifulSoup(client.get("/installningar").text, "html.parser").find(id="sakerhetskopia")
    text = kort.get_text()
    assert "Senaste säkerhetskopia" in text and "Senaste provläsning" in text and "Ingen säkerhetskopia" not in text


def test_manuell_provlasning_kan_registreras(env):
    """Blobben kan bara läsas upp på en dator med den hemliga nyckeln. Då registrerar administratören provläsningen här."""
    client, db = env
    logga_in(client, "SYSADMIN")
    r = client.post("/api/installningar/provlasning", data={"notering": "Läste tillbaka blobben från 1 mars på testdatorn"},
                    headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)
    assert r.status_code in (200, 204, 303), r.text
    atgard, efter = _logg(db, "provlasning")
    assert efter["manuell"] is True and efter["ok"] is True and "1 mars" in efter["notering"]
    logga_in(client, "REVISOR")
    r = client.post("/api/installningar/provlasning", data={"notering": "x"},
                    headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)
    assert r.status_code == 403


def _unit(namn):
    p = os.path.join(ROT, "deploy", "systemd", namn)
    assert os.path.exists(p), p
    cp = configparser.ConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    cp.read(p, encoding="utf-8")
    return cp


def test_systemd_filer():
    """Schemat styrs av inställningarna i diariet. Webbservern kör det själv. Timern är ett alternativ när
    webbservern inte ska göra det (DIARIUM_SCHEMA=0): den kör --schema var 15:e minut, och --schema gör bara
    det som enligt inställningarna ska göras."""
    s = _unit("diarium-schema.service")
    assert s["Service"]["Type"] == "oneshot" and "EnvironmentFile" in s["Service"]
    assert s["Service"]["ExecStart"].endswith("diarium-sakerhetskopia --schema")
    t = _unit("diarium-schema.timer")
    assert t["Timer"]["OnCalendar"] == "*:0/15" and t["Timer"]["Persistent"] == "true"
    assert t["Install"]["WantedBy"] == "timers.target"
    for gammal in ("diarium-sakerhetskopia.timer", "diarium-provlasning.timer"):
        assert not os.path.exists(os.path.join(ROT, "deploy", "systemd", gammal))


def test_provlasning_valjer_mappen_inte_blobben(tmp_path):
    """Hittat vid den visuella genomgången 2026-09-27: med uppladdning påslagen ligger blobben bredvid kopian med
    samma tid, och provläsningen valde blobben. Servern har bara den publika nyckeln, så provläsningen misslyckades
    varje gång. Den nyaste mappen ska väljas."""
    from diarium.sakerhetskopia import senaste_kopia
    mal = tmp_path / "k"
    mal.mkdir()
    (mal / "diarium-2027-03-01T020000").mkdir()
    (mal / "diarium-2027-03-01T020000.tar.gz.gpg").write_bytes(b"x")
    (mal / "diarium-2027-03-02T020000.tar.gz.gpg").write_bytes(b"x")  # en nyare blob utan mapp
    assert senaste_kopia(str(mal)).endswith("diarium-2027-03-01T020000")
    only = tmp_path / "bara-blob"
    only.mkdir()
    (only / "diarium-2027-03-01T020000.tar.gz.gpg").write_bytes(b"x")
    assert senaste_kopia(str(only)).endswith(".gpg")
