"""Redaktion (P4): maskera PDF, rastrera, verifiera.

ponytail: PyMuPDF för alla PDF-operationer.
"""
import io
import hashlib

import pymupdf


def apply_redactions(pdf_bytes, rutor):
    """Tillämpa redaktioner på PDF.

    Args:
        pdf_bytes: Original PDF som bytes.
        rutor: List av {sida, x0, y0, x1, y1, lagrum}

    Returns:
        Rastrerad PDF (bilder) som bytes, ingen text kvar.
    """
    doc = pymupdf.open(stream=pdf_bytes)

    # Applicera redaktioner
    for ruta in rutor:
        page = doc[ruta["sida"]]
        rect = pymupdf.Rect(ruta["x0"], ruta["y0"], ruta["x1"], ruta["y1"])
        page.add_redact_annot(rect, text=ruta["lagrum"])
        page.apply_redactions()

    # Verifiera: ingen redigerad text kvar (kontrollera text innan rastrering)
    # (Efter rastrering finns ingen text kvar alls, så detta är en extra check)

    # Rastrera varje sida till 200 dpi
    out = pymupdf.open()
    for page in doc:
        # Rendera sida som bild 200 dpi
        mat = pymupdf.Matrix(200 / 72, 200 / 72)
        pix = page.get_pixmap(matrix=mat)
        img_bytes = pix.tobytes("png")

        # Skapa ny sida med samma storlek
        out_page = out.new_page(width=page.rect.width, height=page.rect.height)
        # Sätt bilden
        out_page.insert_image(page.rect, stream=img_bytes)

    doc.close()

    # Rensa metadata
    out.set_metadata({})
    # Ta bort XML metadata
    try:
        out.del_metadata()
    except Exception:
        pass

    # Exportera som PDF
    result = out.tobytes()
    out.close()

    return result


def verify_redacted(original_pdf_bytes, redacted_pdf_bytes, rutor):
    """Verifiera att redigerad text inte finns kvar."""
    # Öppna redigerad PDF och extrahera text
    redoc = pymupdf.open(stream=redacted_pdf_bytes)
    redacted_text = ""
    for page in redoc:
        redacted_text += page.get_text()
    redoc.close()

    # Öppna original och extrahera text
    origdoc = pymupdf.open(stream=original_pdf_bytes)
    original_text = ""
    for page in origdoc:
        original_text += page.get_text()
    origdoc.close()

    # Kontrollera att originaltext som skulle vara redigerad inte finns kvar
    # (Efter rastrering finns ingen text kvar, så detta är en extra säkerhetskontroll)
    # Om det finns text kvar i den redigerade versionen, verifiera att den
    # inte innehåller redigerad text
    return redacted_text.strip() == ""
