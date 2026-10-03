"""Gate (senior): diarium-init körs en gång. En andra körning ändrar ingenting (tidigare: en andra registrator och en
ny MCP-nyckel utan varning). --ny-mcp-nyckel byter bara nyckeln. Alla kommandon har --help."""
import hashlib
import sqlite3
import subprocess

import pytest


def test_init_en_gang_och_ny_nyckel(tmp_path, monkeypatch, capsys):
    db = tmp_path / "d.db"
    monkeypatch.setenv("DIARIUM_DB", str(db))
    from diarium.init import main
    assert main(["--namn", "Rita"]) == 0
    ut = capsys.readouterr().out
    token = [r.split(": ")[1] for r in ut.splitlines() if r.startswith("SYSADMIN token")][0]
    c = sqlite3.connect(db)
    assert c.execute("SELECT namn, roll, token_hash FROM anvandare").fetchall() == [("Rita", "SYSADMIN", hashlib.sha256(token.encode()).hexdigest())]
    nyckel = c.execute("SELECT varde FROM installning WHERE nyckel = 'mcp_token'").fetchone()[0]
    logg = c.execute("SELECT tabell, atgard, aktor_id FROM audit_logg ORDER BY id").fetchall()
    assert ("anvandare", "CREATE", "diarium-init") in logg and ("installning", "CREATE", "diarium-init") in logg
    assert main([]) == 1, "andra gången: ingenting ändras"
    assert c.execute("SELECT COUNT(*) FROM anvandare").fetchone()[0] == 1
    assert c.execute("SELECT varde FROM installning WHERE nyckel = 'mcp_token'").fetchone()[0] == nyckel
    assert main(["--ny-mcp-nyckel"]) == 0
    ny = [r.split(": ")[1] for r in capsys.readouterr().out.splitlines() if r.startswith("Ny MCP-nyckel")][0]
    assert c.execute("SELECT varde FROM installning WHERE nyckel = 'mcp_token'").fetchone()[0] == hashlib.sha256(ny.encode()).hexdigest()
    assert c.execute("SELECT atgard FROM audit_logg ORDER BY id DESC LIMIT 1").fetchone()[0] == "UPDATE"
    from diarium.db import verifiera_kedja
    c.row_factory = sqlite3.Row
    assert verifiera_kedja(c)[0]


def test_ny_kod_for_registratorn(tmp_path, monkeypatch, capsys):
    """Har den enda registratorn tappat sin kod, går det att ge en ny på servern."""
    db = tmp_path / "d.db"
    monkeypatch.setenv("DIARIUM_DB", str(db))
    from diarium.init import main
    assert main(["--namn", "Rita"]) == 0
    capsys.readouterr()
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT INTO session (id_hash, anvandare_id, skapad_at, senast_at) VALUES ('x', 1, '2027-01-01T00:00:00Z', '2027-01-01T00:00:00Z')")
    assert main(["--ny-kod", "Okänd"]) == 1
    assert main(["--ny-kod", "Rita"]) == 0
    kod = capsys.readouterr().out.splitlines()[0].split(": ")[1]
    assert c.execute("SELECT token_hash FROM anvandare WHERE namn = 'Rita'").fetchone()[0] == hashlib.sha256(kod.encode()).hexdigest()
    assert c.execute("SELECT COUNT(*) FROM session").fetchone()[0] == 0, "utloggad överallt"


@pytest.mark.parametrize("kommando", ["diarium-init", "diarium-verifiera", "diarium-watch", "diarium-mcp", "diarium-agent",
                                      "diarium-sakerhetskopia", "diarium-export", "diarium-import", "diarium-earkiv"])
def test_help(kommando):
    r = subprocess.run([kommando, "--help"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "usage:" in r.stdout, (kommando, r.stdout, r.stderr)


def test_sakerhetskopia_anvander_sidans_installningar(tmp_path, monkeypatch, capsys):
    """diarium-sakerhetskopia utan argument tar samma mapp, nyckel, molntjänst och antal dagar som sidan
    Säkerhetskopia (förut bara miljövariablerna, så --blob sa "Ingen nyckel" fast sidan hade en)."""
    db = tmp_path / "d.db"
    monkeypatch.setenv("DIARIUM_DB", str(db))
    monkeypatch.setenv("DIARIUM_STORE", str(tmp_path / "obj"))
    for k in ("DIARIUM_BACKUP_MOTTAGARE", "DIARIUM_BACKUP_FJARR", "DIARIUM_BACKUP_MAPP", "DIARIUM_BACKUP_DAGAR"):
        monkeypatch.delenv(k, raising=False)
    from diarium.init import main as init
    assert init([]) == 0
    c = sqlite3.connect(db)
    with c:
        for k, v in (("backup_mapp", str(tmp_path / "kopior")), ("backup_mottagare", "ABCDEF0123456789"),
                     ("backup_fjarr", "moln:diarium"), ("backup_dagar", "30")):
            c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (k, v))
    from diarium import sakerhetskopia as sk
    anrop = {}
    monkeypatch.setattr(sk, "gor_blob", lambda mapp, ut=None, mottagare=None: anrop.setdefault("mottagare", mottagare) and mapp + ".tar.gz.gpg")
    monkeypatch.setattr(sk, "ladda_upp", lambda fil, fjarr=None: anrop.setdefault("fjarr", fjarr))
    monkeypatch.setattr(sk, "rensa", lambda mal, dagar=None, fjarr=None: anrop.setdefault("rensa", (mal, dagar, fjarr)) and [])
    assert sk.main(["--blob", "--ladda-upp", "--rensa"]) == 0
    assert anrop == {"mottagare": "ABCDEF0123456789", "fjarr": "moln:diarium",
                     "rensa": (str(tmp_path / "kopior"), 30, "moln:diarium")}


def test_export_krypterad_anvander_sidans_nyckel(tmp_path, monkeypatch):
    """diarium-export --krypterad tar nyckeln från sidan Säkerhetskopia (förut bara från miljövariabeln)."""
    db = tmp_path / "d.db"
    monkeypatch.setenv("DIARIUM_DB", str(db))
    monkeypatch.delenv("DIARIUM_BACKUP_MOTTAGARE", raising=False)
    from diarium.init import main as init
    assert init([]) == 0
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('backup_mottagare', 'ABCDEF0123456789')")
    from diarium import export
    anrop = {}
    monkeypatch.setattr(export, "exportera", lambda db, filer, mal, krypterad=False, mottagare=None:
                        anrop.update(krypterad=krypterad, mottagare=mottagare) or str(tmp_path / "x.gpg"))
    assert export.main_export([str(tmp_path / "ut"), "--db", str(db), "--krypterad"]) == 0
    assert anrop == {"krypterad": True, "mottagare": "ABCDEF0123456789"}
