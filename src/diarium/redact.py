"""Redaktion (P4): maskera PDF, rastrera, verifiera.

ponytail: PyMuPDF för alla PDF-operationer.
"""
import unicodedata

import pymupdf

from .skanning import maskinlast


RASTER_DPI_PRODUKTION = 200
RASTER_DPI = RASTER_DPI_PRODUKTION


def _text_inuti(page, rc):
    """Texten vars tecken har sin mittpunkt i rutan, med ett mellanslag mellan orden."""
    rx0, ry0, rx1, ry1 = rc.x0, rc.y0, rc.x1, rc.y1
    tecken = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                for ch in span["chars"]:
                    x0, y0, x1, y1 = ch["bbox"]
                    mx, my = (x0 + x1) * 0.5, (y0 + y1) * 0.5
                    if rx0 <= mx <= rx1 and ry0 <= my <= ry1:
                        tecken.append(ch["c"])
                    elif tecken and tecken[-1] != " ":
                        tecken.append(" ")
            if tecken and tecken[-1] != " ":
                tecken.append(" ")
    return " ".join("".join(tecken).split())


def _tecken(page):
    """Sidans text med ett mellanslag mellan ord och rader, och rutan för varje tecken (None för mellanslagen).
    Ligaturer (ﬀ, ﬁ) delas upp, så att "knuffad" hittas också när PDF:en har ett ﬀ-tecken."""
    text, rutor = [], []
    for b, block in enumerate(page.get_text("rawdict")["blocks"]):
        for r, line in enumerate(block.get("lines", [])):
            for span in line["spans"]:
                for ch in span["chars"]:
                    for c in unicodedata.normalize("NFKC", ch["c"]):
                        if c.isspace():
                            if text and text[-1] != " ":
                                text.append(" ")
                                rutor.append(None)
                        else:
                            text.append(c)
                            rutor.append((pymupdf.Rect(ch["bbox"]), (b, r)))
            if text and text[-1] != " ":
                text.append(" ")
                rutor.append(None)
    return "".join(text), rutor


def _sma(text):
    """Små bokstäver tecken för tecken, så att positionerna stämmer med originalet."""
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in text)


def hitta(page, text, hela_ord=True):
    """Var texten står på sidan (regel MN1–MN2 i docs/plan/2026-12-02_maskning_noggrann.md). Stor eller liten bokstav
    spelar ingen roll. hela_ord: bara träffar som är hela ord; annars också en del av ett ord, ned till ett tecken.
    Svarar med en lista: (en ruta per rad som träffen står på, orden runt omkring)."""
    sida, rutor = _tecken(page)
    hela, sok = _sma(sida), _sma(" ".join(unicodedata.normalize("NFKC", text).split()))
    ut = []
    i = hela.find(sok) if sok else -1
    while i >= 0:
        j = i + len(sok)
        if not hela_ord or ((i == 0 or not hela[i - 1].isalnum()) and (j == len(hela) or not hela[j].isalnum())):
            rader = {}
            for rc, rad in filter(None, rutor[i:j]):
                rader[rad] = rader[rad] | rc if rad in rader else rc
            a, b = sida.rfind(" ", 0, max(0, i - 40)) + 1, sida.find(" ", j + 40)
            ut.append((list(rader.values()), sida[a:b if b >= 0 else None].strip()))
        i = hela.find(sok, i + 1)
    return ut


def visa(pdf_bytes, rutor, dpi=100, max_bilder=4):
    """Hur maskningen blir, utan att något sparas (MN4). rutor: {text, hela_ord, sida} eller {sida, x0, y0, x1, y1}.
    Svarar med numrerade träffar (sida, text, orden runt omkring och koordinaterna), texter som inte hittades,
    texten som går att läsa efter maskningen, och en PNG (base64) per sida med rutor: svarta rutor med numret i vitt."""
    import base64
    doc = pymupdf.open(stream=pdf_bytes)
    try:
        traffar, saknas = [], []
        for ruta in rutor:
            if "text" in ruta:
                sidor = [ruta["sida"]] if ruta.get("sida") is not None else range(len(doc))
                fore = len(traffar)
                for s in sidor:
                    if 0 <= s < len(doc):
                        for rcs, sammanhang in hitta(doc[s], ruta["text"], ruta.get("hela_ord", True)):
                            traffar += [(s, rc, ruta["text"], sammanhang) for rc in rcs]
                if len(traffar) == fore:
                    saknas.append(ruta["text"])
            elif 0 <= ruta.get("sida", -1) < len(doc):
                rc = pymupdf.Rect(ruta["x0"], ruta["y0"], ruta["x1"], ruta["y1"])
                traffar.append((ruta["sida"], rc, _text_inuti(doc[ruta["sida"]], rc), ""))
        ut = []
        for s, rc, text, sammanhang in traffar:
            if not any(t["sida"] == s and pymupdf.Rect(t["x0"], t["y0"], t["x1"], t["y1"]) == rc for t in ut):
                ut.append({"nr": len(ut) + 1, "sida": s, "text": _text_inuti(doc[s], rc) or text,
                           "sammanhang": sammanhang, "x0": rc.x0, "y0": rc.y0, "x1": rc.x1, "y1": rc.y1})
        kvar = []
        for s, page in enumerate(doc):
            pa_sidan = [pymupdf.Rect(t["x0"], t["y0"], t["x1"], t["y1"]) for t in ut if t["sida"] == s]
            sida, tecken = _tecken(page)
            kvar.append(" ".join("".join(c if not r or not any(m.contains((r[0].tl + r[0].br) / 2) for m in pa_sidan)
                                         else " " for c, r in zip(sida, tecken)).split()))
        bilder = []
        for s in sorted({t["sida"] for t in ut})[:max_bilder]:
            page = doc[s]
            for t in ut:
                if t["sida"] == s:
                    rc = pymupdf.Rect(t["x0"], t["y0"], t["x1"], t["y1"])
                    page.draw_rect(rc, color=(0, 0, 0), fill=(0, 0, 0))
                    page.insert_text((rc.x0 + 1, rc.y1 - 2), str(t["nr"]), fontsize=min(9, max(5, rc.height * 0.7)),
                                     color=(1, 1, 1))
            bilder.append({"sida": s, "png": base64.b64encode(page.get_pixmap(dpi=dpi).tobytes("png")).decode()})
        return {"traffar": ut, "saknas": saknas, "kvar": "\n".join(kvar), "bilder": bilder}
    finally:
        doc.close()


def apply_redactions(pdf_bytes, rutor):
    """Tillämpa redaktioner på PDF.

    Args:
        pdf_bytes: Original PDF som bytes.
        rutor: List av {sida, x0, y0, x1, y1, lagrum}

    Returns:
        Rastrerad PDF (bilder) som bytes, ingen text kvar.
    """
    doc = pymupdf.open(stream=pdf_bytes)
    out = None
    try:
        # Gruppera rutor per sida
        rutor_per_sida = {}
        for ruta in rutor:
            sida = ruta["sida"]
            rutor_per_sida.setdefault(sida, []).append(ruta)

        rects = {s: [pymupdf.Rect(r["x0"], r["y0"], r["x1"], r["y1"]) for r in rl]
                 for s, rl in rutor_per_sida.items()}
        # Originaltext under varje ruta och antal förekomster på sidan före redaktion, för verifiering
        orig = {s: [_text_inuti(doc[s], rc) for rc in rl] for s, rl in rects.items()}
        fore_text = {s: " ".join(doc[s].get_text().split()) for s in rects}

        for s, rl in rutor_per_sida.items():
            page = doc[s]
            # Osynlig OCR-text följer inte bokstäverna exakt: rutan görs större i stället för mindre.
            ocr = maskinlast(page)
            for ruta, rc, o in zip(rl, rects[s], orig[s]):
                if ocr:
                    page.add_redact_annot(rc + (-1.5, -1.5, 1.5, 1.5), fill=(0, 0, 0))
                    continue
                # En ruta över en rad text kan nudda raden över/under (några punkters radöverlapp, hittat 2026-10-10).
                # Krymp därför högst 3 pt när det faktiskt finns textlager under rutan. På skannade/bildbaserade PDF:er
                # (inget textlager under rutan) eller höga flerradiga rutor får rutan aldrig krympas med 40 %.
                m = min(3.0, rc.height * 0.2) if (o and rc.height > 6) else 0.0
                page.add_redact_annot(pymupdf.Rect(rc.x0, rc.y0 + m, rc.x1, rc.y1 - m), fill=(0, 0, 0))
            page.apply_redactions()  # en gång per sida

        # Verifiera före rastrering: inget kvar under rutorna och antalet förekomster på sidan har minskat
        # (samma ord på ett annat ställe på sidan som inte ska maskas får inte ge falskt larm).
        for s, rl in rects.items():
            page_text = " ".join(doc[s].get_text().split())
            for ruta, rc, o in zip(rutor_per_sida[s], rl, orig[s]):
                if _text_inuti(doc[s], rc):
                    raise ValueError(f"text kvar under maskning sida {s}")
                if o and fore_text[s].count(o) > 0 and page_text.count(o) >= fore_text[s].count(o):
                    raise ValueError(f"maskerad text finns kvar sida {s}")

        # Lagrumsetiketten skrivs i rutan först efter kontrollen, så att rutor som överlappar inte ger falskt larm.
        for s, rl in rects.items():
            for ruta, rc in zip(rutor_per_sida[s], rl):
                if ruta.get("lagrum"):
                    doc[s].insert_textbox(rc, ruta["lagrum"], fontsize=min(9, max(4, rc.height * 0.6)),
                                          color=(1, 1, 1), align=1)

        # Rastrera varje sida (200 dpi i drift; pixmap direkt utan omväg via PNG-kodning/-avkodning)
        out = pymupdf.open()
        mat = pymupdf.Matrix(RASTER_DPI / 72, RASTER_DPI / 72)
        for page in doc:
            pix = page.get_pixmap(matrix=mat)
            out_page = out.new_page(width=page.rect.width, height=page.rect.height)
            out_page.insert_image(page.rect, pixmap=pix)

        # Rensa metadata
        out.set_metadata({})
        out.del_xml_metadata()

        # Exportera som PDF
        # Komprimera bilderna: annars blir en sida över 10 MB.
        return out.tobytes(garbage=3, deflate=True, deflate_images=True)
    finally:
        doc.close()
        if out is not None:
            out.close()
