"""OCR: text in images and scanned PDF pages.

The AI-stödet reads text with the local vision model through MCP.
Results are stored as a new, derived fil row (roll OCR). The original fil row is never changed.
"""
import base64
import json
import sys
from datetime import datetime, timezone

import pymupdf as fitz



def _render_bild(data):
    """Render an image file to a single PNG page (RGB)."""
    pix = fitz.Pixmap(data)
    if pix.alpha or pix.n < 3 or pix.colorspace.name not in ("DeviceRGB",):
        # Convert to RGB
        pix = fitz.Pixmap(fitz.csRGB, pix)
    return [pix.tobytes("png")]


def _render_pdf(data, max_sidor=20):
    """Render pages of a PDF that have no text layer (scanned pages)."""
    sidor = []
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        for page_num in range(min(doc.page_count, max_sidor)):
            page = doc[page_num]
            # Only render pages with no text (scanned pages)
            if page.get_text().strip():
                continue
            pix = page.get_pixmap(dpi=150)
            sidor.append(pix.tobytes("png"))
    finally:
        doc.close()
    return sidor


def vantande(conn, store, max_filer=10, max_sidor=20):
    """Return fil rows that need OCR: image or scanned PDF, not deleted,
    no extracted text yet, no OCR row yet. Oldest first.

    Returns list of dicts: {fil_id, handling_id, ursprungsnamn, sidor: [base64 PNG, ...]}
    """
    # Find candidates: ORIGINAL or BILAGA, not gallrad, no text, image or PDF, no OCR row
    rows = conn.execute("""
        SELECT f.id, f.handling_id, f.ursprungsnamn, f.mime, f.sha256
        FROM fil f
        JOIN handling h ON h.id = f.handling_id
        WHERE f.roll IN ('ORIGINAL', 'BILAGA')
          AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND h.begransad_at IS NULL
          AND (f.extraherad_text IS NULL OR f.extraherad_text = '')
          AND (f.mime LIKE 'image/%' OR f.mime = 'application/pdf')
          AND NOT EXISTS (
              SELECT 1 FROM fil f2
              WHERE f2.harledd_fran = f.id AND f2.roll = 'OCR'
          )
        ORDER BY f.id ASC
    """).fetchall()

    resultat = []
    for row in rows:
        fil_id = row[0]
        handling_id = row[1]
        ursprungsnamn = row[2]
        mime = row[3]
        sha256 = row[4]

        try:
            data = store.read(sha256)
        except Exception as e:
            # Trasig fil: hoppa över den, men skriv till stderr så att felet inte försvinner tyst.
            print(f"ocr: filen kunde inte läsas (fil_id {fil_id}), hoppas över: {type(e).__name__}: {e}",
                  file=sys.stderr)
            continue

        try:
            if mime == "application/pdf":
                sidor = _render_pdf(data, max_sidor=max_sidor)
            else:
                # Image
                sidor = _render_bild(data)
        except Exception as e:
            # Trasig bild eller PDF: hoppa över den, men skriv till stderr så att felet inte försvinner tyst.
            print(f"ocr: filen kunde inte tolkas (fil_id {fil_id}), hoppas över: {type(e).__name__}: {e}",
                  file=sys.stderr)
            continue

        if not sidor:
            # PDF with only text pages - nothing to OCR
            continue

        # Encode pages as base64
        sidor_b64 = [base64.b64encode(sida).decode("ascii") for sida in sidor]

        resultat.append({
            "fil_id": fil_id,
            "handling_id": handling_id,
            "ursprungsnamn": ursprungsnamn,
            "sidor": sidor_b64,
        })
        if len(resultat) >= max_filer:
            break  # rendera inte fler sidor än som behövs

    return resultat


def spara(conn, store, fil_id, text, konfidens=None):
    """Store OCR result as a new derived fil row (roll OCR).

    - Validates fil exists, is image/pdf, and has no OCR row yet.
    - Stores text in the content-addressed store with a unique prefix.
    - Inserts a new fil row (append-only, never modifies original).
    - Rebuilds FTS for the handling.
    - Logs to audit_logg.
    """
    # Validate fil exists
    row = conn.execute("SELECT id, handling_id, sha256, mime, ursprungsnamn FROM fil WHERE id = ?",
                       (fil_id,)).fetchone()
    if row is None:
        raise ValueError(f"fil {fil_id} finns inte")

    mime = row[3]
    if not (mime and (mime.startswith("image/") or mime == "application/pdf")):
        raise ValueError(f"fil {fil_id} är inte en bild eller PDF")

    # Check no OCR row already exists
    ocr_row = conn.execute("SELECT id FROM fil WHERE harledd_fran = ? AND roll = 'OCR'",
                          (fil_id,)).fetchone()
    if ocr_row is not None:
        raise ValueError(f"fil {fil_id} har redan en OCR-rad")

    handling_id = row[1]
    if conn.execute("SELECT 1 FROM handling WHERE id = ? AND begransad_at IS NOT NULL", (handling_id,)).fetchone():
        raise ValueError(f"handling {handling_id} har begränsad behandling (artikel 18): AI-stödet använder den inte")
    ursprungsnamn = row[4] or "okand"

    # Make stored bytes unique per source file
    prefix = f"Text läst av AI-stödet ur fil {fil_id} ({ursprungsnamn}). Texten kan innehålla fel.\n\n"
    unique_text = prefix + text
    stored_bytes = unique_text.encode("utf-8")
    sha = store.write(stored_bytes)

    # Insert new fil row
    skapad_at = datetime.now(timezone.utc).isoformat()
    conn.execute("""
        INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll,
                        harledd_fran, extraherad_text, ocr_konfidens, skapad_at)
        VALUES (?, ?, ?, ?, ?, 'OCR', ?, ?, ?, ?)
    """, (
        handling_id, sha, "text/plain; charset=utf-8", len(stored_bytes),
        ursprungsnamn + ".txt", fil_id, text, konfidens, skapad_at
    ))

    # Rebuild FTS for the handling
    from .service import fts_uppdatera
    fts_uppdatera(conn, handling_id)

    # Log
    from .db import logg
    logg(conn, "AI", "OCR", "fil", fil_id, efter=json.dumps({"tecken": len(text)}))

    # Commit
    conn.commit()
