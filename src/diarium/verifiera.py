"""Verify audit log hash chain."""
import os
import json
import sqlite3

def main():
    db_path = os.environ.get("DIARIUM_DB")
    if not db_path or not os.path.exists(db_path):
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
