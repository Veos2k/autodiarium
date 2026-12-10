"""Text i skannade sidor, läst på servern med Tesseract (beslut: docs/plan/2026-12-10_skannade_sidor_och_felregistrerat_arende.md).

En skannad sida är en bild utan text. Då går det inte att söka i den, AI-stödet kan inte läsa den och text kan inte
maskas. Servern läser texten med Tesseract, ett OCR-program som körs lokalt (inget skickas ut, och det fungerar när
AI-stödet är nere). Orden läggs som osynlig text ovanpå bilden i en kopia, där de står. Bilden ändras inte.

Texten är maskinläst och kan vara fel. Den som maskar ska läsa sidan själv; portalen visar aldrig maskinläst text
(bladdra.publik_pdf), eftersom ingen människa har kontrollerat den.
"""
import os
import shutil

import pymupdf

SPRAK = "swe"  # svenska (paketet tesseract-ocr-swe); engelska ord läses också hyggligt
HELV = pymupdf.Font("helv")
MINSTA = 300  # bildpunkter: en A4 i 72 dpi är 595 × 842


def _sidbild(sida):
    """(xref, ruta) för en bild som täcker nästan hela sidan, som när ett papper skannas. Annars None.
    En liten bild (en ikon) läses inte: där hittar Tesseract på bokstäver i bruset."""
    for xref, _, bredd, hojd, *_ in sida.get_images():
        if min(bredd, hojd) < MINSTA:
            continue
        for ruta in sida.get_image_rects(xref):
            if ruta.width > sida.rect.width * 0.8 and ruta.height > sida.rect.height * 0.5:
                return xref, ruta
    return None


def _dpi(sida):
    """Bildens egen upplösning när sidan är en skannad bild. Förstoras bilden läser Tesseract bruset som tecken."""
    xref, ruta = _sidbild(sida)
    bild = pymupdf.Pixmap(sida.parent, xref)
    return max(150, min(400, round(bild.width / ruta.width * 72)))


def finns():
    """Är Tesseract och den svenska språkfilen installerade?"""
    if not shutil.which("tesseract"):
        return False
    try:
        return os.path.exists(os.path.join(pymupdf.get_tessdata(), SPRAK + ".traineddata"))  # kastar utan tessdata
    except Exception:
        return False


def sidor_utan_text(doc):
    """Skannade sidor: ingen text, och en bild som täcker sidan (en liten logga eller ett foto läses inte)."""
    return [s.number for s in doc if not s.get_text().strip() and _sidbild(s)]


def maskinlast(page):
    """Är sidans text osynlig text ovanpå en bild (från OCR, här eller i skannern)?"""
    spar = page.get_texttrace()
    return bool(spar) and all(s["type"] == 3 or s.get("opacity", 1) == 0 for s in spar)


def lagg_till_text(pdf):
    """(PDF-bytes med osynlig text på de skannade sidorna, texten) eller None när inget behövs eller Tesseract saknas."""
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    try:
        tomma = sidor_utan_text(doc)
        if not tomma or not finns():
            return None
        for nr in tomma:
            sida = doc[nr]
            sida.remove_rotation()  # orden får samma koordinater som sidan visas med
            tp = sida.get_textpage_ocr(language=SPRAK, dpi=_dpi(sida), full=True)
            for x0, y0, x1, y1, ordet, *_ in sida.get_text("words", textpage=tp):
                hojd = y1 - y0
                if hojd <= 0 or x1 <= x0:
                    continue
                storlek = hojd / 1.15  # helv: ett ords ruta är ungefär 1,15 gånger teckenstorleken
                bredd = HELV.text_length(ordet, fontsize=storlek)  # get_text_length räknar fel på å, ä och ö
                if bredd <= 0:
                    continue
                bas = pymupdf.Point(x0, y1 - hojd * 0.2)
                # Mellanslaget efter ordet: annars läses orden på raden ihop till ett ord.
                sida.insert_text(bas, ordet + " ", fontname="helv", fontsize=storlek, render_mode=3,
                                 morph=(bas, pymupdf.Matrix((x1 - x0) / bredd, 1)))
        text = "\n".join(s.get_text() for s in doc).strip()
        return doc.tobytes(garbage=3, deflate=True), text
    finally:
        doc.close()
