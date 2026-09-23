"""Initialize diarium: create DB, first admin, MCP token."""
import os
import hashlib
import secrets

from .db import connect


def main():
    db_path = os.environ.get("DIARIUM_DB", "data/diarium.db")
    if not os.path.isabs(db_path):
        db_path = os.path.join(os.getcwd(), db_path)
    os.makedirs(os.path.dirname(db_path), exist_ok=True)

    conn = connect(db_path)

    # Generate tokens
    admin_token = secrets.token_hex(16)
    mcp_token = secrets.token_hex(16)

    with conn:
        # Create first admin
        conn.execute("""
            INSERT OR IGNORE INTO anvandare (namn, roll, token_hash)
            VALUES (?, ?, ?)
        """, ("Admin", "ADMIN", hashlib.sha256(admin_token.encode()).hexdigest()))

        # Store MCP token
        conn.execute("""
            INSERT OR REPLACE INTO installning (nyckel, varde)
            VALUES (?, ?)
        """, ("mcp_token", hashlib.sha256(mcp_token.encode()).hexdigest()))

        # Huvudmannens storlek (STOR = >450 barn/elever, MINDRE = <=450)
        conn.execute("""
            INSERT OR REPLACE INTO installning (nyckel, varde)
            VALUES (?, ?)
        """, ("huvudman_storlek", "STOR"))

        # Antal barn och elever (för referens)
        conn.execute("""
            INSERT OR REPLACE INTO installning (nyckel, varde)
            VALUES (?, ?)
        """, ("antal_barn_elever", "0"))

    conn.close()

    print(f"Database initialized: {db_path}")
    print(f"ADMIN token: {admin_token}")
    print(f"MCP token: {mcp_token}")
    print("")
    print("Save these tokens! They will not be shown again.")


if __name__ == "__main__":
    main()
