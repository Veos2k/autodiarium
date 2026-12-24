"""Text i skannade sidor, läst på servern med Tesseract (beslut: docs/plan/2026-12-10_skannade_sidor_och_felregistrerat_arende.md).

En skannad sida är en bild utan text. Då går det inte att söka i den, AI-stödet kan inte läsa den och text kan inte
maskas. Servern läser texten med Tesseract, ett OCR-program som körs lokalt (inget skickas ut, och det fungerar när
AI-stödet är nere). Orden läggs som osynlig text ovanpå bilden i en kopia, där de står. Bilden ändras inte.

Ligger sidan på sidan eller upp och ned vrids den rätt i kopian (användaren 2026-12-24), så att texten går att läsa, söka
och maska.

Texten är maskinläst och kan vara fel. Den som maskar ska läsa sidan själv; portalen visar aldrig maskinläst text
(bladdra.publik_pdf), eftersom ingen människa har kontrollerat den.
"""
import os
import shutil
import subprocess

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
            ruta = ruta * sida.rotation_matrix  # som sidan visas
            if ruta.width > sida.rect.width * 0.8 and ruta.height > sida.rect.height * 0.5:
                return xref, ruta
    return None


def _dpi(sida):
    """Bildens egen upplösning när sidan är en skannad bild. Förstoras bilden läser Tesseract bruset som tecken."""
    xref, ruta = _sidbild(sida)
    bild = pymupdf.Pixmap(sida.parent, xref)
    # Längsta sidan mot längsta sidan: på en vriden sida är bildens bredd sidans höjd.
    return max(150, min(400, round(max(bild.width, bild.height) / max(ruta.width, ruta.height) * 72)))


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


def _tesseract(sida, *val):
    """Tesseracts svar på sidan som den visas nu. Tomt när det inte gick att läsa sidan."""
    png = sida.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY).tobytes("png")
    return subprocess.run(["tesseract", "-", "-", *val], input=png, capture_output=True).stdout.decode("utf-8", "replace")


def _lasbart(sida):
    """Hur många tecken som står i säkra ord på vågräta rader (--psm 6 läser inte lodrät text)."""
    ord_ = [r.split("\t") for r in _tesseract(sida, "-l", SPRAK, "--psm", "6", "tsv").splitlines()[1:]]
    return sum(len(o[11]) for o in ord_ if len(o) > 11 and float(o[10]) >= 60 and sum(t.isalnum() for t in o[11]) >= 3)


def _vridning(sida):
    """Grader medurs som sidan ska vridas för att texten ska stå rätt: 0, 90, 180 eller 270. Är det osäkert: 0."""
    osd = dict(r.split(": ", 1) for r in _tesseract(sida, "-l", "osd", "--psm", "0").splitlines() if ": " in r)
    saker = float(osd.get("Orientation confidence", 0)) >= 2
    if saker and osd["Rotate"] == "0":
        return 0
    # Sidan vrids bara när den blir tydligt lättare att läsa. Med lite text vet Tesseract inte vad som är upp: prova alla.
    grund, poang = sida.rotation, {}
    for grader in [0, int(osd["Rotate"])] if saker else [0, 90, 180, 270]:
        sida.set_rotation((grund + grader) % 360)
        poang[grader] = _lasbart(sida)
    sida.set_rotation(grund)
    bast = max(poang, key=poang.get)
    return bast if poang[bast] >= max(10, 2 * poang[0]) else 0


def maskinlast(page):
    """Är sidans text osynlig text ovanpå en bild (från OCR, här eller i skannern)?"""
    spar = page.get_texttrace()
    return bool(spar) and all(s["type"] == 3 or s.get("opacity", 1) == 0 for s in spar)


def lagg_till_text(pdf, ny=True):
    """(PDF-bytes där de skannade sidorna är rättvända och har osynlig text, den lästa texten) eller None när inget
    behövs eller Tesseract saknas. Texten är tom när sidorna redan hade text och bara vreds. ny: filen kommer in nu. Annars
    provas bara sidor utan text, så att en rättvänd skanning med text inte provas varje gång någon öppnar den."""
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    try:
        tomma, vridna = sidor_utan_text(doc), []
        skannade = [s.number for s in doc if _sidbild(s)] if ny else tomma
        if not skannade or not finns():
            return None
        for nr in skannade:
            if grader := _vridning(doc[nr]):
                doc[nr].set_rotation((doc[nr].rotation + grader) % 360)
                doc[nr].remove_rotation()
                vridna.append(nr)
        if not tomma and not vridna:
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
        text = "\n".join(s.get_text() for s in doc).strip() if tomma else ""
        return doc.tobytes(garbage=3, deflate=True), text
    finally:
        doc.close()
