"""Intake: mottag bytes/.eml -> filer + oklassificerad handling i inkorg."""
import email
import email.policy
import io
import os
import sqlite3
import json
from datetime import datetime, timezone

from .db import logg
from .store import Store


def ingest(conn, store, data, ursprungsnamn="handling.eml", mime="application/eml"):
    """Motta rådata, skapa filer och en oklassificerad handling.

    Returnerar handling_id.
    """
    # Skapa oklassificerad handling i inkorg
    conn.execute("""
        INSERT INTO handling (
            riktning, allman_status, kanal, inkom_at, beskrivning
        ) VALUES (?, 'ALLMAN', 'INTAKE', ?, '')
    """, ("INKOMMEN", datetime.now(timezone.utc).isoformat()))
    conn.commit()
    handling_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    # Om det är .eml, parsea och spara bilagor
    if mime == "application/eml" or ursprungsnamn.endswith(".eml"):
        msg = email.message_from_bytes(data, policy=email.policy.default)
        # Spara huvudfilen
        sha = store.write(data)
        conn.execute("""
            INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll)
            VALUES (?, ?, ?, ?, ?, 'ORIGINAL')
        """, (handling_id, sha, "application/eml", len(data), ursprungsnamn))
        conn.commit()

        # Parsea bilagor
        for part in msg.walk():
            if part.get_content_disposition() == "attachment":
                bilaga_data = part.get_content()
                if isinstance(bilaga_data, str):
                    bilaga_data = bilaga_data.encode("utf-8")
                bilaga_sha = store.write(bilaga_data)
                conn.execute("""
                    INSERT INTO fil (handling_id, sha256, mime, storlek,
                        ursprungsnamn, roll)
                    VALUES (?, ?, ?, ?, ?, 'BILAGA')
                """, (
                    handling_id, bilaga_sha,
                    part.get_content_type(), len(bilaga_data),
                    part.get_filename() or "bilaga"
                ))
                conn.commit()
    else:
        # Enskild fil
        sha = store.write(data)
        conn.execute("""
            INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll)
            VALUES (?, ?, ?, ?, ?, 'ORIGINAL')
        """, (handling_id, sha, mime, len(data), ursprungsnamn))
        conn.commit()

    logg(conn, "SYSTEM", "CREATE", "handling", handling_id,
         efter=json.dumps({"riktning": "INKOMMEN"}))
    return handling_id


def inkorg_lista(conn):
    """Listar obearbetade intag (ogranskade handlingar)."""
    rows = conn.execute("""
        SELECT h.id, h.inkom_at, h.beskrivning
        FROM handling h
        WHERE h.granskad_av IS NULL AND h.allman_status != 'EJ_ALLMAN'
        ORDER BY h.inkom_at DESC
    """).fetchall()
    return rows
