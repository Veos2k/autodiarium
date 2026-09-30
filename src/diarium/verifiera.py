"""Verify audit log hash chain."""
import os
import sys
import json
import sqlite3

def main(argv=None):
    import argparse
    argparse.ArgumentParser(prog="diarium-verifiera",
                            description="Kontrollera loggens hashkedja (att ingen rad har ändrats eller tagits bort). "
                                        "Databasen är DIARIUM_DB. Slutkod 0: kedjan är hel, 1: brott, 2: ingen databas."
                            ).parse_args(argv if argv is not None else
                                         (sys.argv[1:] if os.path.basename(sys.argv[0]).startswith("diarium-verifiera") else []))
    db_path = os.environ.get("DIARIUM_DB", "data/diarium.db")
    if not os.path.exists(db_path):
        print("Ange databasen: DIARIUM_DB=/sökväg/diarium.db diarium-verifiera")
        return 2
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    from diarium.db import verifiera_kedja
    ok, brott = verifiera_kedja(conn)
    antal_rader = conn.execute("SELECT COUNT(*) FROM audit_logg").fetchone()[0]
    conn.close()
    
    result = {"ok": ok, "antal_rader": antal_rader, "brott": brott}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    import sys
    sys.exit(main())
