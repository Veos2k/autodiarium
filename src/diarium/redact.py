"""Redaktion (P4): maskera PDF, rastrera, verifiera.

ponytail: PyMuPDF för alla PDF-operationer.
"""
import io

import pymupdf


def _text_inuti(page, rc):
    """Texten vars tecken har sin mittpunkt i rutan, med ett mellanslag mellan orden."""
    tecken = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                for ch in span["chars"]:
                    x0, y0, x1, y1 = ch["bbox"]
                    if rc.contains(pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)):
                        tecken.append(ch["c"])
                    elif tecken and tecken[-1] != " ":
                        tecken.append(" ")
            if tecken and tecken[-1] != " ":
                tecken.append(" ")
    return " ".join("".join(tecken).split())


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

    rects = {s: [pymupdf.Rect(r["x0"], r["y0"], r["x1"], r["y1"]) for r in rl]
             for s, rl in rutor_per_sida.items()}
    # Originaltext under varje ruta, för verifiering efter redaktion
    orig = {s: [_text_inuti(doc[s], rc) for rc in rl] for s, rl in rects.items()}

    for s, rl in rutor_per_sida.items():
        page = doc[s]
        for ruta, rc in zip(rl, rects[s]):
            # En ruta över ett ord är radhög, och rader överlappar några punkter. Tecken som rutan bara nuddar tas
            # också bort, så utan marginal försvann början av raden under ("arkiv@skolan.example" blev "rkiv@...",
            # hittat 2026-10-10): det som skulle lämnas ut maskades. Krymp därför på höjden.
            m = rc.height * 0.2 if rc.height > 6 else 0
            page.add_redact_annot(pymupdf.Rect(rc.x0, rc.y0 + m, rc.x1, rc.y1 - m), fill=(0, 0, 0))
        page.apply_redactions()  # en gång per sida

    # Verifiera före rastrering: inget kvar under rutorna, originaltexten borta från sidan
    # Ett tecken räknas som under rutan när dess mittpunkt ligger i rutan. Det är samma regel som redaktionen använder.
    # Raden ovanför eller nedanför får nudda rutans kant: den syns och ska synas (falskt larm före 2026-10-01).
    for s, rl in rects.items():
        page_text = " ".join(doc[s].get_text().split())
        for ruta, rc, o in zip(rutor_per_sida[s], rl, orig[s]):
            if _text_inuti(doc[s], rc):
                raise ValueError(f"text kvar under maskning sida {s}")
            if o and o in page_text:
                raise ValueError(f"maskerad text finns kvar sida {s}")

    # Lagrumsetiketten skrivs i rutan först efter kontrollen, så att rutor som överlappar inte ger falskt larm.
    for s, rl in rects.items():
        for ruta, rc in zip(rutor_per_sida[s], rl):
            if ruta.get("lagrum"):
                doc[s].insert_textbox(rc, ruta["lagrum"], fontsize=min(9, max(4, rc.height * 0.6)),
                                      color=(1, 1, 1), align=1)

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
    # Komprimera bilderna: annars blir en sida över 10 MB.
    result = out.tobytes(garbage=3, deflate=True, deflate_images=True)
    out.close()

    return result
