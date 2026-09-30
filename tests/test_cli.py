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
    token = [r.split(": ")[1] for r in ut.splitlines() if r.startswith("ADMIN token")][0]
    c = sqlite3.connect(db)
    assert c.execute("SELECT namn, roll, token_hash FROM anvandare").fetchall() == [("Rita", "ADMIN", hashlib.sha256(token.encode()).hexdigest())]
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


@pytest.mark.parametrize("kommando", ["diarium-init", "diarium-verifiera", "diarium-watch", "diarium-mcp", "diarium-agent",
                                      "diarium-sakerhetskopia", "diarium-export", "diarium-import", "diarium-earkiv"])
def test_help(kommando):
    r = subprocess.run([kommando, "--help"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "usage:" in r.stdout, (kommando, r.stdout, r.stderr)
