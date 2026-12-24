"""Verkstad för demons filer: brev med brevhuvud, tabeller, skanningar, mobilfoton, Word, Excel och mejl."""
import html
import io
import re
import zipfile
from email.message import EmailMessage
from email.utils import format_datetime
from xml.sax.saxutils import escape

import pymupdf

CSS = """body{font-family:sans-serif;font-size:10.5pt;line-height:1.35} h1{font-size:15pt;margin:0 0 8pt 0}
h2{font-size:12pt;margin:10pt 0 3pt 0} p{margin:0 0 7pt 0} .huvud{font-size:9pt;color:#444;margin-bottom:16pt}
.firma{font-size:14pt;font-weight:bold;color:%s} table{width:100%%} td,th{padding:3pt 5pt;text-align:left;border-bottom:0.5pt solid #999}
.h{text-align:right}"""


def _html(text):
    """Enkel text till HTML: # och ## är rubriker, | delar en tabellrad, tomrad delar stycken."""
    ut = []
    # En tabell direkt under en rubrik eller en textrad är ett eget stycke.
    text = re.sub(r"(?m)^([^|\n]+)\n(?=[^\n]*\|)", r"\1\n\n", text.strip())
    for block in text.split("\n\n"):
        rader = block.split("\n")
        if all("|" in r for r in rader):
            ut.append("<table>" + "".join("<tr>" + "".join(
                f"<{'th' if i == 0 else 'td'}>{html.escape(c.strip())}</{'th' if i == 0 else 'td'}>" for c in r.split("|")) + "</tr>"
                for i, r in enumerate(rader)) + "</table><p></p>")
        elif rader[0].startswith("# "):
            ut.append(f"<h1>{html.escape(rader[0][2:])}</h1>" + (f"<p>{'<br/>'.join(map(html.escape, rader[1:]))}</p>" if rader[1:] else ""))
        elif rader[0].startswith("## "):
            ut.append(f"<h2>{html.escape(rader[0][3:])}</h2>" + (f"<p>{'<br/>'.join(map(html.escape, rader[1:]))}</p>" if rader[1:] else ""))
        else:
            ut.append(f"<p>{'<br/>'.join(map(html.escape, rader))}</p>")
    return "".join(ut)


def pdf(text, firma=None, uppgifter="", farg="#1f4e79"):
    """A4-PDF med brevhuvud (firma och kontaktuppgifter)."""
    huvud = f"<div class='huvud'><span class='firma'>{html.escape(firma)}</span><br/>{html.escape(uppgifter)}</div>" if firma else ""
    story, buf = pymupdf.Story(html=huvud + _html(text), user_css=CSS % farg), io.BytesIO()
    skriv, sida, mer = pymupdf.DocumentWriter(buf), pymupdf.paper_rect("a4"), 1
    while mer:
        enhet = skriv.begin_page(sida)
        mer, _ = story.place(sida + (57, 50, -57, -50))
        story.draw(enhet)
        skriv.end_page()
    skriv.close()
    doc = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
    doc.subset_fonts()
    return doc.tobytes(garbage=3, deflate=True)


def _bild(pdf_bytes, dpi=170):
    from PIL import Image
    p = pymupdf.open(stream=pdf_bytes, filetype="pdf")[0].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    return Image.frombytes("L", (p.width, p.height), p.samples)


def handskrivet(rader, storlek=46):
    """En sida som ser handskriven ut, som bild."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("L", (1405, 1987), 250)
    rita, font = ImageDraw.Draw(im), ImageFont.truetype("/usr/share/fonts/opentype/urw-base35/Z003-MediumItalic.otf", storlek)
    for i, rad in enumerate(rader):
        rita.text((130 + (i * 7) % 11, 170 + i * int(storlek * 1.55)), rad, font=font, fill=45)
    return im


def skanna(sidor, vrid=0, lutning=0.6, som="pdf"):
    """Skannade sidor: bilder med lite brus och lutning, utan text. vrid: grader medurs som papperet låg fel.
    sidor: PDF-bytes eller en lista med bilder. som: pdf, png eller jpg (bara första sidan)."""
    from PIL import Image, ImageFilter
    bilder = [_bild(sidor)] if isinstance(sidor, bytes) else list(sidor)
    if isinstance(sidor, bytes):
        doc = pymupdf.open(stream=sidor, filetype="pdf")
        bilder = []
        for s in doc:
            p = s.get_pixmap(dpi=170, colorspace=pymupdf.csGRAY)
            bilder.append(Image.frombytes("L", (p.width, p.height), p.samples))
    klara = []
    for i, b in enumerate(bilder):
        b = b.rotate(lutning * (-1) ** i, fillcolor=250, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.6))
        b = Image.blend(b, Image.effect_noise(b.size, 18), 0.06)
        klara.append(b.rotate(-vrid, expand=True))
    buf = io.BytesIO()
    if som != "pdf":
        klara[0].save(buf, {"png": "PNG", "jpg": "JPEG"}[som], dpi=(170, 170))
        return buf.getvalue()
    ut = pymupdf.open()
    for b in klara:
        buf = io.BytesIO()
        b.save(buf, "JPEG", quality=70, dpi=(170, 170))
        s = ut.new_page(width=b.width * 72 / 170, height=b.height * 72 / 170)
        s.insert_image(s.rect, stream=buf.getvalue())
    return ut.tobytes(deflate=True)


def mobilfoto(pdf_bytes_eller_bild, vrid=0):
    """Ett papper fotograferat på ett bord med mobilen: skugga, lutning och mörk bakgrund. JPEG."""
    from PIL import Image, ImageChops, ImageFilter
    im = _bild(pdf_bytes_eller_bild, 190) if isinstance(pdf_bytes_eller_bild, bytes) else pdf_bytes_eller_bild
    bord = Image.new("L", (im.width + 420, im.height + 420), 92)
    bord.paste(im.point(lambda v: int(v * .84) + 18).rotate(1.8, expand=True, fillcolor=92, resample=Image.BICUBIC), (170, 150))
    skugga = Image.linear_gradient("L").resize(bord.size).point(lambda v: 165 + int(v * .35))
    bord = ImageChops.multiply(bord, skugga).filter(ImageFilter.GaussianBlur(0.9)).rotate(-vrid, expand=True)
    buf = io.BytesIO()
    bord.convert("RGB").save(buf, "JPEG", quality=78)
    return buf.getvalue()


def docx(text):
    """Ett Word-dokument med rubriker och stycken."""
    def stycke(r):
        fet = r.startswith("# ")
        r = r[2:] if fet else r
        return (f'<w:p><w:r>{"<w:rPr><w:b/><w:sz w:val=%s32%s/></w:rPr>" % (chr(34), chr(34)) if fet else ""}'
                f'<w:t xml:space="preserve">{escape(r)}</w:t></w:r></w:p>')
    pk, od = "http://schemas.openxmlformats.org/package/2006", "http://schemas.openxmlformats.org/officeDocument/2006"
    return _zip({
        "[Content_Types].xml": f'<Types xmlns="{pk}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{pk}/relationships"><Relationship Id="rId1" Type="{od}/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                             + "".join(map(stycke, text.strip().split("\n"))) + "</w:body></w:document>"})


def xlsx(rader):
    """Ett Excel-blad."""
    pk, od = "http://schemas.openxmlformats.org/package/2006", "http://schemas.openxmlformats.org/officeDocument/2006"
    ss = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    blad = "".join(f'<row r="{r}">' + "".join(f'<c r="{chr(65 + k)}{r}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>'
                                             for k, v in enumerate(rad)) + "</row>" for r, rad in enumerate(rader, 1))
    typ = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    return _zip({
        "[Content_Types].xml": f'<Types xmlns="{pk}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="{typ}.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{typ}.worksheet+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{pk}/relationships"><Relationship Id="rId1" Type="{od}/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook xmlns="{ss}" xmlns:r="{od}/relationships"><sheets><sheet name="Blad1" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{pk}/relationships"><Relationship Id="rId1" Type="{od}/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{ss}"><sheetData>{blad}</sheetData></worksheet>'})


def _zip(filer):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for namn, data in filer.items():
            z.writestr(namn, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + data)
    return b.getvalue()


MIME = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "eml": "application/eml", "txt": "text/plain",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def mime(namn):
    return MIME[namn.rsplit(".", 1)[1].lower()]


def eml(fran, amne, text, nar, till, bilagor=()):
    """Ett mejl som i verkligheten: text och HTML, och bilagor som (namn, data)."""
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = fran, till, amne, format_datetime(nar)
    m["Message-ID"] = f"<{re.sub(r'[^a-z0-9]', '', (amne + fran).lower())[:40]}.{int(nar.timestamp())}@post.example>"
    m.set_content(text.strip() + "\n")
    m.add_alternative("<html><body>" + "".join(f"<p>{html.escape(s).replace(chr(10), '<br>')}</p>" for s in text.strip().split("\n\n"))
                      + "</body></html>", subtype="html")
    for namn, data in bilagor:
        hu, un = mime(namn).split("/")
        m.add_attachment(data, maintype=hu, subtype=un, filename=namn)
    return m.as_bytes()


def med_skannad_underskrift(pdf_bytes, namn=("Hugo Huvudman", "Lena Ledamot")):
    """Dokumentet som skrevs ut och skrevs under: sista sidan är skannad, med namnteckningar."""
    from PIL import ImageDraw, ImageFont
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    p = doc[-1].get_pixmap(dpi=170, colorspace=pymupdf.csGRAY)
    from PIL import Image
    im = Image.frombytes("L", (p.width, p.height), p.samples)
    font = ImageFont.truetype("/usr/share/fonts/opentype/urw-base35/Z003-MediumItalic.otf", 64)
    for i, n in enumerate(namn):
        ImageDraw.Draw(im).text((170 + i * 560, p.height - 300), n, font=font, fill=60)
    doc.delete_page(-1)
    doc.insert_pdf(pymupdf.open(stream=skanna([im]), filetype="pdf"))
    return doc.tobytes(garbage=3, deflate=True)
