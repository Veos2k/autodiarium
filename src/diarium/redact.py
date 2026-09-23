"""Redaktion (P4): maskera PDF, rastrera, verifiera.

ponytail: PyMuPDF för alla PDF-operationer.
"""
import io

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

    # Gruppera rutor per sida
    rutor_per_sida = {}
    for ruta in rutor:
        sida = ruta["sida"]
        rutor_per_sida.setdefault(sida, []).append(ruta)

    # Spara originaltext för varje ruta för verifiering
    original_text_per_ruta = []
    for sida, rutor_list in rutor_per_sida.items():
        page = doc[sida]
        for ruta in rutor_list:
            rect = pymupdf.Rect(ruta["x0"], ruta["y0"], ruta["x1"], ruta["y1"])
            original_text_per_ruta.append(page.get_textbox(rect))

    # Applicera redaktioner per sida
    for sida, rutor_list in rutor_per_sida.items():
        page = doc[sida]
        for ruta in rutor_list:
            rect = pymupdf.Rect(ruta["x0"], ruta["y0"], ruta["x1"], ruta["y1"])
            page.add_redact_annot(rect, text=ruta["lagrum"])
        # Apply once per page after all annots
        page.apply_redactions()

    # Verifiera: originaltext ska vara borta
    for (sida, rutor_list), orig_texts in zip(rutor_per_sida.items(), original_text_per_ruta):
        page = doc[sida]
        for ruta, orig_text in zip(rutor_list, orig_texts):
            rect = pymupdf.Rect(ruta["x0"], ruta["y0"], ruta["x1"], ruta["y1"])
            # Text under rect ska vara tom efter redaktion
            new_text = page.get_textbox(rect)
            if orig_text.strip() and new_text.strip():
                # Kontrollera att originalet inte finns kvar i sidans text
                page_text = page.get_text()
                if orig_text.strip() in page_text:
                    raise ValueError(f"redacted text still present: {orig_text[:50]}")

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
    out.del_xml_metadata()

    # Exportera som PDF
    result = out.tobytes()
    out.close()

    return result
