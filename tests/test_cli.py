"""Gate (senior): diarium-init körs en gång. En andra körning ändrar ingenting. --ny-mcp-nyckel byter bara nyckeln.
--ny-kod ger ny kod och loggar ut sessioner. Alla kommandon har --help. CLI använder sidans inställningar."""
import hashlib
import sqlite3
import subprocess


def test_init_en_gang_ny_nyckel_och_ny_kod(tmp_path, monkeypatch, capsys):
    """diarium-init en gång, --ny-mcp-nyckel, kedjeverifiering samt --ny-kod loggar ut sessioner."""
    from diarium.db import verifiera_kedja
    from diarium.init import main

    db = tmp_path / "d.db"
    monkeypatch.setenv("DIARIUM_DB", str(db))
    assert main(["--namn", "Rita"]) == 0
    ut = capsys.readouterr().out
    token = [r.split(": ")[1] for r in ut.splitlines() if r.startswith("SYSADMIN token")][0]
    c = sqlite3.connect(db)
    assert c.execute("SELECT namn, roll, token_hash FROM anvandare").fetchall() == [
        ("Rita", "SYSADMIN", hashlib.sha256(token.encode()).hexdigest())]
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
    c.row_factory = sqlite3.Row
    assert verifiera_kedja(c)[0]

    # --ny-kod för registratorn: okänd ger 1, känd byter kod och loggar ut alla sessioner.
    with c:
        c.execute("INSERT INTO session (id_hash, anvandare_id, skapad_at, senast_at) VALUES ('x', 1, '2027-01-01T00:00:00Z', '2027-01-01T00:00:00Z')")
    assert main(["--ny-kod", "Okänd"]) == 1
    capsys.readouterr()
    assert main(["--ny-kod", "Rita"]) == 0
    kod = capsys.readouterr().out.splitlines()[0].split(": ")[1]
    assert c.execute("SELECT token_hash FROM anvandare WHERE namn = 'Rita'").fetchone()[0] == hashlib.sha256(kod.encode()).hexdigest()
    assert c.execute("SELECT COUNT(*) FROM session").fetchone()[0] == 0
    c.close()


def test_help():
    """Alla 9 CLI-kommandon har --help (startas parallellt för låg väggtid)."""
    kommandon = ["diarium-init", "diarium-verifiera", "diarium-watch", "diarium-mcp", "diarium-agent",
                 "diarium-sakerhetskopia", "diarium-export", "diarium-import", "diarium-earkiv"]
    procs = [(k, subprocess.Popen([k, "--help"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
             for k in kommandon]
    for k, p in procs:
        out, err = p.communicate(timeout=60)
        assert p.returncode == 0 and "usage:" in out, (k, out, err)


def test_sakerhetskopia_och_export_anvander_sidans_installningar(tmp_path, monkeypatch, capsys):
    """diarium-sakerhetskopia och diarium-export --krypterad läser inställningar/nyckel från DB när env saknas."""
    from diarium import export, sakerhetskopia as sk
    from diarium.init import main as init

    db = tmp_path / "d.db"
    monkeypatch.setenv("DIARIUM_DB", str(db))
    monkeypatch.setenv("DIARIUM_STORE", str(tmp_path / "obj"))
    for k in ("DIARIUM_BACKUP_MOTTAGARE", "DIARIUM_BACKUP_FJARR", "DIARIUM_BACKUP_MAPP", "DIARIUM_BACKUP_DAGAR"):
        monkeypatch.delenv(k, raising=False)
    assert init([]) == 0
    c = sqlite3.connect(db)
    with c:
        for k, v in (("backup_mapp", str(tmp_path / "kopior")), ("backup_mottagare", "ABCDEF0123456789"),
                     ("backup_fjarr", "moln:diarium"), ("backup_dagar", "30")):
            c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (k, v))
    c.close()

    anrop_sk = {}
    monkeypatch.setattr(sk, "gor_blob", lambda mapp, ut=None, mottagare=None: anrop_sk.setdefault("mottagare", mottagare) and mapp + ".tar.gz.gpg")
    monkeypatch.setattr(sk, "ladda_upp", lambda fil, fjarr=None: anrop_sk.setdefault("fjarr", fjarr))
    monkeypatch.setattr(sk, "rensa", lambda mal, dagar=None, fjarr=None: anrop_sk.setdefault("rensa", (mal, dagar, fjarr)) and [])
    assert sk.main(["--blob", "--ladda-upp", "--rensa"]) == 0
    assert anrop_sk == {"mottagare": "ABCDEF0123456789", "fjarr": "moln:diarium",
                        "rensa": (str(tmp_path / "kopior"), 30, "moln:diarium")}

    anrop_ex = {}
    monkeypatch.setattr(export, "exportera", lambda db_, filer, mal, krypterad=False, mottagare=None:
                        anrop_ex.update(krypterad=krypterad, mottagare=mottagare) or str(tmp_path / "x.gpg"))
    assert export.main_export([str(tmp_path / "ut"), "--db", str(db), "--krypterad"]) == 0
    assert anrop_ex == {"krypterad": True, "mottagare": "ABCDEF0123456789"}
