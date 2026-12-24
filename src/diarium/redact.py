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
    """PDF:en med rutorna svarta. Varje sida blir en bild: ingen text finns kvar att kopiera.

    rutor: [{sida, x0, y0, x1, y1, lagrum}] i sidans koordinater före vridning, som texten har.

    Det svarta målas på bilden av sidan. Därför försvinner aldrig något utan att det syns (användaren 2026-12-24: en
    ritad ruta som gick in lite på nästa rad tog bort hela den raden). Ett tecken med mittpunkten i rutan täcks helt,
    samma regel som _text_inuti."""
    doc = pymupdf.open(stream=pdf_bytes)
    out = None
    try:
        per_sida = {}
        for r in rutor:
            per_sida.setdefault(r["sida"], []).append((pymupdf.Rect(r["x0"], r["y0"], r["x1"], r["y1"]), r.get("lagrum")))

        out = pymupdf.open()
        mat = pymupdf.Matrix(RASTER_DPI / 72, RASTER_DPI / 72)
        for s, page in enumerate(doc):
            ytor = _svarta_ytor(page, per_sida[s]) if s in per_sida else []
            pix = page.get_pixmap(matrix=mat)
            if ytor:
                # En svart sida med lagrummen i vitt. Rutornas delar av den kopieras in i bilden.
                with pymupdf.open() as mall:
                    svart = mall.new_page(width=page.rect.width, height=page.rect.height)
                    svart.draw_rect(svart.rect, color=(0, 0, 0), fill=(0, 0, 0))
                    for yta, lagrum in ytor:
                        if lagrum:
                            svart.insert_textbox(yta, lagrum, fontsize=min(9, max(4, yta.height * 0.6)),
                                                 color=(1, 1, 1), align=1)
                    svart_pix = svart.get_pixmap(matrix=mat)
                for yta, _ in ytor:
                    pix.copy(svart_pix, (yta * mat).irect & pix.irect)
            out_page = out.new_page(width=page.rect.width, height=page.rect.height)
            out_page.insert_image(out_page.rect, pixmap=pix)

        # Rensa metadata
        out.set_metadata({})
        out.del_xml_metadata()

        # Komprimera bilderna: annars blir en sida över 10 MB.
        return out.tobytes(garbage=3, deflate=True, deflate_images=True)
    finally:
        doc.close()
        if out is not None:
            out.close()


def _svarta_ytor(page, rutor):
    """Tar bort tecknen under rutorna. Svarar med [(ytan som ska bli svart, lagrum)] som sidan visas (efter vridning)."""
    tecken = [t for t in _tecken(page)[1] if t]
    # Osynlig OCR-text följer inte bokstäverna exakt: rutan görs lite större.
    kant = 1.5 if maskinlast(page) else 0
    ut = []
    for ruta, lagrum in rutor:
        yta = ruta + (-kant, -kant, kant, kant)
        rader = {}
        for t, rad in tecken:
            mitt = (t.tl + t.br) / 2
            if ruta.contains(mitt):
                yta |= t
                rader.setdefault(rad, []).append(mitt)
        # Tecknen tas också bort: i en del typsnitt sticker bokstaven ut utanför sin egen ruta. Ett smalt streck genom
        # radens mitt räcker, och når inte raderna runt omkring.
        for mitt in rader.values():
            xs, ys = [m.x for m in mitt], [m.y for m in mitt]
            streck = pymupdf.Rect(min(xs), min(ys), max(xs), max(ys))
            for r in [streck] if min(streck.width, streck.height) < 1 else [pymupdf.Rect(m, m) for m in mitt]:
                page.add_redact_annot(r + (-0.2, -0.2, 0.2, 0.2), fill=False)
        ut.append((yta * page.rotation_matrix, lagrum))
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    return ut
