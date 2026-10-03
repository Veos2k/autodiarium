"""Starta ett nytt diarium: databasen, den första systemadministratören och nyckeln för AI-stödets MCP-server.

Körs en gång. Finns det redan användare i databasen, ändras ingenting (annars fick man en andra registrator och
en ny MCP-nyckel utan att märka det). Byt MCP-nyckeln med --ny-mcp-nyckel.
"""
import argparse
import hashlib
import json
import os
import secrets
import sys

from .db import connect, db_sokvag as _db_sokvag, logg


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="diarium-init",
        description="Skapa databasen, den första systemadministratören (rollen SYSADMIN, får göra allt) och MCP-nyckeln. "
                    "Databasen är DIARIUM_DB (standard data/diarium.db).")
    p.add_argument("--namn", default="Admin", help="namnet på den första systemadministratören (standard Admin)")
    p.add_argument("--ny-mcp-nyckel", action="store_true",
                   help="byt bara MCP-nyckeln i ett diarium som redan finns (den gamla slutar gälla)")
    p.add_argument("--ny-kod", metavar="NAMN",
                   help="ge registratorn NAMN en ny inloggningskod, om ingen annan registrator kan göra det på sidan "
                        "Inställningar (den gamla koden slutar gälla och personen loggas ut överallt)")
    a = p.parse_args(argv if argv is not None else
                     (sys.argv[1:] if os.path.basename(sys.argv[0]).startswith("diarium-init") else []))

    db_path = _db_sokvag()
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = connect(db_path)
    try:
        finns = conn.execute("SELECT COUNT(*) FROM anvandare").fetchone()[0]
        mcp_token = secrets.token_hex(16)
        if a.ny_kod:
            rader = conn.execute("SELECT id FROM anvandare WHERE namn = ? AND roll IN ('SYSADMIN', 'ADMIN') AND aktiv = 1",
                                 (a.ny_kod,)).fetchall()
            if len(rader) != 1:
                print(f"Hittar ingen aktiv registrator med namnet {a.ny_kod!r}." if not rader else
                      f"Flera aktiva registratorer heter {a.ny_kod!r}. Ge koden på sidan Inställningar i stället.",
                      file=sys.stderr)
                return 1
            kod = secrets.token_hex(16)
            from .auth import avsluta_alla
            with conn:
                conn.execute("UPDATE anvandare SET token_hash = ? WHERE id = ?",
                             (hashlib.sha256(kod.encode()).hexdigest(), rader[0]["id"]))
                avsluta_alla(conn, rader[0]["id"])
                logg(conn, "SYSTEM", "UPDATE", "anvandare", rader[0]["id"], aktor_id="diarium-init",
                     efter=json.dumps({"kod": "ny kod satt"}), orsak="Ny inloggningskod (diarium-init --ny-kod)")
            print(f"Ny inloggningskod för {a.ny_kod}: {kod}")
            print("Den gamla koden gäller inte längre.")
            return 0
        if a.ny_mcp_nyckel:
            if not finns:
                print("Diariet är inte startat. Kör diarium-init utan --ny-mcp-nyckel först.", file=sys.stderr)
                return 1
            with conn:
                conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('mcp_token', ?)",
                             (hashlib.sha256(mcp_token.encode()).hexdigest(),))
                logg(conn, "SYSTEM", "UPDATE", "installning", "mcp_token", aktor_id="diarium-init",
                     orsak="Ny MCP-nyckel (diarium-init --ny-mcp-nyckel)")
            print(f"Ny MCP-nyckel: {mcp_token}")
            print("Den gamla nyckeln gäller inte längre. Starta om AI-agenten med DIARIUM_MCP_TOKEN=<ny nyckel>.")
            return 0
        if finns:
            print(f"Diariet i {db_path} är redan startat ({finns} användare). Ingenting ändrades.", file=sys.stderr)
            print("Lägg till användare under Inställningar. Byt MCP-nyckeln med: diarium-init --ny-mcp-nyckel",
                  file=sys.stderr)
            return 1
        admin_token = secrets.token_hex(16)
        with conn:
            aid = conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, 'SYSADMIN', ?)",
                               (a.namn, hashlib.sha256(admin_token.encode()).hexdigest())).lastrowid
            logg(conn, "SYSTEM", "CREATE", "anvandare", aid, aktor_id="diarium-init",
                 efter=json.dumps({"namn": a.namn, "roll": "SYSADMIN"}, ensure_ascii=False))
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('mcp_token', ?)",
                         (hashlib.sha256(mcp_token.encode()).hexdigest(),))
            # Huvudmannens storlek (STOR = fler än 450 barn och elever) och antal, för referens.
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('huvudman_storlek', 'STOR')")
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('antal_barn_elever', '0')")
            logg(conn, "SYSTEM", "CREATE", "installning", "mcp_token", aktor_id="diarium-init")
    finally:
        conn.close()

    print(f"Database initialized: {db_path}")
    print(f"SYSADMIN name: {a.namn}")
    print(f"SYSADMIN token: {admin_token}")
    print(f"MCP token: {mcp_token}")
    print("")
    print("Save these tokens! They will not be shown again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
