"""Gate (senior): all text in uploaded files becomes searchable. Stdlib + pymupdf only, no new dependencies.
Do not change this file. Make the code right instead.
"""
import io
import zipfile

import pymupdf as fitz
import pytest

from diarium.intake import filtext, gissa_mime, FILTYPER, sokbar


def _zip(filer):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for namn, text in filer.items():
            z.writestr(namn, text)
    return b.getvalue()


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
DOCX = _zip({"[Content_Types].xml": "<Types/>", "word/document.xml":
             f'<w:document {W}><w:body><w:p><w:r><w:t>Protokoll från </w:t></w:r><w:r><w:t>elevrådet</w:t></w:r></w:p>'
             '<w:p><w:r><w:t>Åtgärd: rastvakt</w:t></w:r></w:p></w:body></w:document>'})
S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
XLSX = _zip({"[Content_Types].xml": "<Types/>",
             "xl/sharedStrings.xml": f'<sst {S}><si><t>Elevnamn</t></si><si><t>Frånvaro vecka 12</t></si></sst>',
             "xl/worksheets/sheet1.xml": f'<worksheet {S}><sheetData><row><c t="s"><v>0</v></c><c t="s"><v>1</v></c>'
                                         '<c><v>42</v></c><c t="inlineStr"><is><t>Inline cell</t></is></c></row></sheetData></worksheet>'})
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
PPTX = _zip({"[Content_Types].xml": "<Types/>",
             "ppt/slides/slide1.xml": f'<p:sld xmlns:p="x" {A}><a:p><a:r><a:t>Föräldramöte hösten</a:t></a:r></a:p></p:sld>'})
T = 'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
ODT = _zip({"mimetype": "application/vnd.oasis.opendocument.text",
            "content.xml": f'<office:document-content {T}><office:body><office:text><text:p>Kvalitetsrapport för</text:p>'
                           '<text:p>skolenheten</text:p></office:text></office:body></office:document-content>'})
ODS = _zip({"mimetype": "application/vnd.oasis.opendocument.spreadsheet",
            "content.xml": f'<office:document-content {T}><office:body><text:p>Budget läromedel</text:p></office:body></office:document-content>'})
RTF = rb"{\rtf1\ansi\ansicpg1252 {\fonttbl{\f0 Arial;}}\f0 Anm\'e4lan om kr\'e4nkning \u229?r allvarlig.\par N\'e4sta rad}"
HTML = "<html><head><style>p{color:red}</style><script>var hemlig='nej';</script></head><body><p>Hej rektor,</p><p>Tack f&ouml;r m&ouml;tet.</p></body></html>".encode()


def _pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


@pytest.mark.parametrize("namn,data,maste,far_inte", [
    ("protokoll.docx", DOCX, ["Protokoll från elevrådet", "Åtgärd: rastvakt"], ["w:t", "<"]),
    ("franvaro.xlsx", XLSX, ["Elevnamn", "Frånvaro vecka 12", "42", "Inline cell"], ["<"]),
    ("mote.pptx", PPTX, ["Föräldramöte hösten"], ["<"]),
    ("rapport.odt", ODT, ["Kvalitetsrapport för", "skolenheten"], ["<"]),
    ("budget.ods", ODS, ["Budget läromedel"], ["<"]),
    ("anmalan.rtf", RTF, ["Anmälan om kränkning", "år allvarlig", "Nästa rad"], ["\\par", "fonttbl", "Arial"]),
    ("brev.html", HTML, ["Hej rektor,", "Tack för mötet."], ["color:red", "hemlig", "<p>"]),
    ("anteckning.md", "# Samtal\n\nMamma ringde om **rastvakt**.".encode(), ["Samtal", "rastvakt"], []),
    ("lista.csv", "namn;klass\nElsa;4B\n".encode(), ["Elsa;4B"], []),
    ("data.json", '{"rubrik": "Skolskjuts", "rader": ["Buss 12"]}'.encode(), ["Skolskjuts", "Buss 12"], []),
    ("export.xml", "<rot><post>Inventarielista</post><post>Projektor</post></rot>".encode(), ["Inventarielista", "Projektor"], ["<post>"]),
    ("gammal.txt", "R\xe5d fr\xe5n skolsk\xf6terskan".encode("cp1252"), ["Råd från skolsköterskan"], ["\ufffd"]),
    ("ny.txt", "Rättelse av närvaro".encode("utf-8-sig"), ["Rättelse av närvaro"], ["\ufeff"]),
    ("skannad.pdf", _pdf("Utredning 4B"), ["Utredning 4B"], []),
], ids=lambda v: v if isinstance(v, str) and "." in v and len(v) < 30 else "")  # PDF:ens id är slumpat: xdist såg olika tester
def test_text_ur_alla_format(namn, data, maste, far_inte):
    # Browsers often send application/octet-stream. The file name and the content decide.
    for mime in (gissa_mime(namn, data), "application/octet-stream"):
        t = filtext(data, mime, namn)
        for m in maste:
            assert m in " ".join(t.split()), (namn, mime, m, t[:300])
        for f in far_inte:
            assert f not in t, (namn, mime, f)


def test_gissa_mime():
    assert gissa_mime("x.docx", DOCX) == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert gissa_mime("x.odt", ODT) == "application/vnd.oasis.opendocument.text"
    assert gissa_mime("x.pdf", _pdf("a")) == "application/pdf"
    assert gissa_mime("utan_andelse", _pdf("a")) == "application/pdf", "magic bytes when the name has no extension"
    png = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 4, 4), False).tobytes("png")
    assert gissa_mime("bild.PNG", png) == "image/png"
    assert gissa_mime("foto.jpg", b"\xff\xd8\xff\xe0") == "image/jpeg"
    assert gissa_mime("brev.eml", b"From: a@b\r\n\r\nhej") == "application/eml"


def test_bilder_ger_ingen_text_har_men_blir_sokbara_senare():
    # Images get their text later from the AI-stödet's image reading (another package). They count as searchable.
    png = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 4, 4), False).tobytes("png")
    assert filtext(png, "image/png", "skanning.png") == ""
    for namn in ("a.jpg", "a.jpeg", "a.png", "a.tif", "a.tiff", "a.gif", "a.bmp"):
        assert sokbar(namn), namn


def test_alla_filer_tas_emot_men_alla_ar_inte_sokbara():
    # Every file is saved (the user decided). sokbar() says whether its text can be read; the page shows a note if not.
    for namn in ("virus.exe", "arkiv.zip", "skript.js", "makro.docm", "a.msg", "utan_andelse", "ljud.mp3"):
        assert not sokbar(namn), namn
    for namn in ("a.PDF", "a.eml", "a.docx", "a.xlsx", "a.pptx", "a.odt", "a.ods", "a.odp", "a.rtf", "a.txt",
                 "a.md", "a.csv", "a.html", "a.htm", "a.json", "a.xml"):
        assert sokbar(namn), namn


def test_filtyper_har_svenska_namn_for_sidan():
    # FILTYPER: {".docx": "Word-dokument", ...} - shown on the Registrera page.
    assert FILTYPER[".docx"].startswith("Word")
    assert FILTYPER[".pdf"] == "PDF"
    assert all(k.startswith(".") and v for k, v in FILTYPER.items())
    assert all(sokbar("x" + k) for k in FILTYPER)


def test_zipbomb_och_trasiga_filer_ger_tom_text():
    stor = io.BytesIO()
    with zipfile.ZipFile(stor, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<a>" + "x" * 60_000_000 + "</a>")
    assert filtext(stor.getvalue(), "application/octet-stream", "bomb.docx") == ""
    assert filtext(b"not a zip", "application/octet-stream", "trasig.docx") == ""
    assert filtext(b"\x00\x01", "application/octet-stream", "trasig.pdf") == ""


def test_osokbar_fil_sparas_oforandrad(tmp_path):
    from diarium.db import connect
    from diarium.store import Store
    from diarium.intake import ingest
    conn = connect(str(tmp_path / "d.db"))
    store = Store(str(tmp_path / "obj"))
    data = b"MZ\x90\x00 binary"
    hid = ingest(conn, store, data, "program.exe", "application/octet-stream")
    f = conn.execute("SELECT sha256, extraherad_text FROM fil WHERE handling_id = ?", (hid,)).fetchone()
    assert store.read(f[0]) == data and not f[1]


def test_ingest_sparar_text_och_mime(tmp_path, monkeypatch):
    from diarium.db import connect
    from diarium.store import Store
    from diarium.intake import ingest
    conn = connect(str(tmp_path / "d.db"))
    store = Store(str(tmp_path / "obj"))
    hid = ingest(conn, store, DOCX, "protokoll.docx", "application/octet-stream")
    f = conn.execute("SELECT mime, extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,)).fetchone()
    assert f[0] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert "elevrådet" in f[1]
    assert conn.execute("SELECT rowid FROM fts_handling WHERE fts_handling MATCH 'elevrådet'").fetchone()[0] == hid


def test_zip_safe_read_stanger_fil_vid_saknat_innehall():
    """Om en zip saknar väntad fil ska ZipFile-handtaget ändå stängas."""
    import io
    import zipfile
    from diarium import intake

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("annat.txt", "hej")
    stangda = []
    orig_close = zipfile.ZipFile.close

    def spara_close(self):
        stangda.append(True)
        return orig_close(self)

    zipfile.ZipFile.close = spara_close
    try:
        assert intake._zip_safe_read(buf.getvalue(), ["word/document.xml"]) is None
    finally:
        zipfile.ZipFile.close = orig_close
    assert stangda, "_zip_safe_read måste stänga ZipFile när förväntad fil saknas"
