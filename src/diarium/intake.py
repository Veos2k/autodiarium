"""Intake: mottag bytes/.eml -> filer + oklassificerad handling i inkorg."""
import email
import email.utils
import email.policy
import io
import os
import sqlite3
import json
from datetime import datetime, timezone

from .db import logg
from .store import Store


def filtext(data, mime, namn=""):
    """Sökbar text ur en uppladdad fil: PDF-text eller vanlig text. Bilder ger ingen text (ingen OCR här)."""
    try:
        if mime == "application/pdf" or namn.lower().endswith(".pdf"):
            import pymupdf
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                return "".join(page.get_text() for page in doc)
        if (mime or "").startswith("text/") or namn.lower().endswith((".txt", ".csv")):
            return data.decode("utf-8", errors="replace")
    except Exception:
        return ""
    return ""


def handling_text(conn, handling_id):
    """All sökbar text i en handlings filer. Äldre uppladdningar saknar sparad text (fil är append-only),
    så den läses då ur filen i lagret."""
    import os
    delar = []
    for f in conn.execute("SELECT sha256, mime, ursprungsnamn, extraherad_text FROM fil WHERE handling_id = ? ORDER BY id",
                          (handling_id,)):
        text = f[3] or ""
        if not text and f[0]:
            try:
                from .store import Store
                text = filtext(Store(os.environ.get("DIARIUM_STORE", "obj")).read(f[0]), f[1], f[2] or "")
            except Exception:
                text = ""
        delar.append(text)
    return " ".join(d for d in delar if d)


def ingest(conn, store, data, ursprungsnamn="handling.eml", mime="application/eml",
           aktor=("SYSTEM", None)):
    """Motta rådata, skapa filer och en oklassificerad handling.

    Idempotent på Message-ID. Returnerar handling_id.
    """
    datum_osaker = 0

    # Om det är .eml, parsea
    message_id = None
    if mime == "application/eml" or ursprungsnamn.lower().endswith(".eml"):
        msg = email.message_from_bytes(data, policy=email.policy.default)
        message_id = msg.get("Message-ID")

        # Kontrollera om vi redan har behandlat detta mejl
        if message_id:
            existing = conn.execute(
                "SELECT id FROM handling WHERE kalla_ref = ?", (message_id,)
            ).fetchone()
            if existing:
                return existing["id"]

        # Använd Date-header som inkom_at
        date_hdr = msg.get("Date")
        if date_hdr:
            try:
                # RFC 2822 (fromisoformat klarar inte mejldatum)
                inkom_at = email.utils.parsedate_to_datetime(str(date_hdr)).isoformat()
            except (ValueError, TypeError):
                inkom_at = datetime.now(timezone.utc).isoformat()
                datum_osaker = 1
        else:
            inkom_at = datetime.now(timezone.utc).isoformat()
            datum_osaker = 1
    else:
        inkom_at = datetime.now(timezone.utc).isoformat()
        date_hdr = None

    body_text = ""
    with conn:
        # Skapa oklassificerad handling i inkorg (process_kod NULL)
        conn.execute("""
            INSERT INTO handling (
                riktning, allman_status, kanal, inkom_at, beskrivning,
                kalla_ref, datum_osaker
            ) VALUES (?, 'ALLMAN', 'INTAKE', ?, '', ?, ?)
        """, ("INKOMMEN", inkom_at, message_id, datum_osaker))
        handling_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

        # Om det är .eml, parsea och spara bilagor
        if mime == "application/eml" or ursprungsnamn.lower().endswith(".eml"):
            # Spara huvudfilen
            sha = store.write(data)
            # Extrahera text
            body_text = ""
            for part in msg.walk():
                if part.get_content_type() == "text/plain" and not part.get_filename():
                    try:
                        body_text = part.get_content()
                        break
                    except Exception:
                        pass
            if not body_text:
                # Mejl med bara HTML-text: gör den läsbar och sökbar.
                from .ui import las_epost
                body_text = las_epost(data)["text"]

            conn.execute("""
                INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at)
                VALUES (?, ?, ?, ?, ?, 'ORIGINAL', ?, ?)
            """, (handling_id, sha, "application/eml", len(data), ursprungsnamn, body_text, inkom_at))

            # Parsea bilagor
            for part in msg.walk():
                if part.get_content_disposition() == "attachment":
                    bilaga_data = part.get_content()
                    if isinstance(bilaga_data, str):
                        bilaga_data = bilaga_data.encode("utf-8")
                    bilaga_sha = store.write(bilaga_data)

                    # Extrahera text från PDF
                    bilaga_text = ""
                    if part.get_content_type() == "application/pdf":
                        try:
                            import pymupdf
                            doc = pymupdf.open(stream=bilaga_data)
                            for page in doc:
                                bilaga_text += page.get_text()
                            doc.close()
                        except Exception:
                            pass

                    conn.execute("""
                        INSERT INTO fil (handling_id, sha256, mime, storlek,
                            ursprungsnamn, roll, extraherad_text, skapad_at)
                        VALUES (?, ?, ?, ?, ?, 'BILAGA', ?, ?)
                    """, (
                        handling_id, bilaga_sha,
                        part.get_content_type(), len(bilaga_data),
                        part.get_filename() or "bilaga",
                        bilaga_text, inkom_at
                    ))
        else:
            # Enskild fil
            sha = store.write(data)
            body_text = filtext(data, mime, ursprungsnamn)
            conn.execute("""
                INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at)
                VALUES (?, ?, ?, ?, ?, 'ORIGINAL', ?, ?)
            """, (handling_id, sha, mime, len(data), ursprungsnamn, body_text, inkom_at))

        logg(conn, aktor[0], "CREATE", "handling", handling_id,
             efter=json.dumps({"riktning": "INKOMMEN"}),
             aktor_id=aktor[1])

        # Uppdatera FTS-index
        conn.execute(
            "INSERT INTO fts_handling(rowid, beskrivning, extraherad_text) VALUES (?, ?, ?)",
            (handling_id, "", body_text)
        )
    return handling_id


def inkorg_lista(conn):
    """Listar obearbetade intag (process_kod NULL)."""
    rows = conn.execute("""
        SELECT h.id, h.inkom_at, h.beskrivning
        FROM handling h
        WHERE h.process_kod IS NULL
        ORDER BY h.inkom_at DESC
    """).fetchall()
    return rows
