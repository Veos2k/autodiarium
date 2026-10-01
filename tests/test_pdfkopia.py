"""Gate (senior): PDF-kopia för utlämning och maskning (önskemål från användaren 2026-09-30).

Originalet ändras aldrig (det är den allmänna handlingen). En fil som inte är PDF får en PDF-kopia när den kommer in.
Maskning görs i kopian, och personen får den maskade kopian."""
import io
import json
import sqlite3
import zipfile

import pytest


@pytest.fixture
def miljo(tmp_path, monkeypatch):
    monkeypatch.setenv("DIARIUM_DB", str(tmp_path / "d.db"))
    monkeypatch.setenv("DIARIUM_STORE", str(tmp_path / "obj"))
    from diarium.db import connect, init_db
    from diarium.store import get_store
    c = connect(str(tmp_path / "d.db"))
    init_db(c)
    c.row_factory = sqlite3.Row
    return c, get_store()


def _txt(c, store, text, namn="anteckning.txt", mime="text/plain"):
    from diarium.intake import ingest
    return ingest(c, store, text.encode("utf-8"), namn, mime, kanal="UPLOAD")


def test_kopia_vid_intaget_och_originalet_ar_kvar(miljo):
    c, store = miljo
    hid = _txt(c, store, "Elias Lindström i 4B har blivit knuffad – åäö.")
    filer = c.execute("SELECT id, roll, mime, harledd_fran, extraherad_text FROM fil WHERE handling_id = ? ORDER BY id", (hid,)).fetchall()
    assert [f["roll"] for f in filer] == ["ORIGINAL", "PDF"]
    assert filer[1]["mime"] == "application/pdf" and filer[1]["harledd_fran"] == filer[0]["id"]
    assert "Elias Lindström" in filer[1]["extraherad_text"]
    from diarium.intake import handling_text
    assert handling_text(c, hid).count("Elias") == 1, "kopian räknas inte två gånger i sökningen"


def test_mejl_och_bild_far_kopia_pdf_far_ingen(miljo):
    c, store = miljo
    from diarium.intake import ingest
    import pymupdf
    mejl = (b"From: Anna <anna@example.se>\r\nTo: registrator@skolan.example\r\nSubject: Om Elias\r\n"
            b"Message-ID: <x1@example.se>\r\nDate: Mon, 1 Mar 2027 10:00:00 +0100\r\n\r\nElias i 5A blir retad.\r\n")
    h1 = ingest(c, store, mejl, "m.eml", "application/eml")
    k = c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'PDF'", (h1,)).fetchone()
    assert k and "Från: Anna" in k[0] and "Elias i 5A" in k[0]
    d = pymupdf.open(); d.new_page().insert_text((50, 50), "Protokoll")
    h2 = ingest(c, store, d.tobytes(), "p.pdf", "application/pdf", kanal="UPLOAD")
    assert c.execute("SELECT COUNT(*) FROM fil WHERE handling_id = ? AND roll = 'PDF'", (h2,)).fetchone()[0] == 0
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 30), 0)
    h3 = ingest(c, store, pix.tobytes("png"), "foto.png", "image/png", kanal="UPLOAD")
    assert c.execute("SELECT COUNT(*) FROM fil WHERE handling_id = ? AND roll = 'PDF'", (h3,)).fetchone()[0] == 1


def test_maskning_i_kopian_lamnas_ut_maskad(miljo):
    c, store = miljo
    from diarium import service as s
    hid = _txt(c, store, "Elias Lindström och Noah Berg bråkade på rasten.")
    c.execute("UPDATE handling SET beskrivning = 'Anteckning – rast', process_kod = '3.3' WHERE id = ?", (hid,))
    c.commit()
    original = c.execute("SELECT id, sha256 FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,)).fetchone()
    kopia = c.execute("SELECT id FROM fil WHERE handling_id = ? AND roll = 'PDF'", (hid,)).fetchone()[0]
    s.maskning_foresla(c, kopia, [{"text": "Noah Berg", "lagrum": "OSL 23:2 st.2"}], store=store)
    mid = c.execute("SELECT id FROM maskning WHERE fil_id = ?", (kopia,)).fetchone()[0]
    with c:
        c.execute("UPDATE maskning SET status = 'GODKAND' WHERE id = ?", (mid,))
    bid, aid = s.begaran_skapa(c, text="Anteckningen om rasten", kanal="TELEFON", typ="TF", handling_ids=[hid])
    user = {"id": 1, "namn": "Bo", "roll": "BESLUTSFATTARE", "kan_besluta": True}
    beslut_id, _ = s.beslut_fatta(c, store, bid, "DELVIS_AVSLAG", [original["id"]], [mid], ["OSL 23:2 st.2"], "Annan elev.",
                                  user, "EPOST", {"checklista": {"andra_system": 1, "lagrum_varje_ruta": 1, "resten_lamnas_ut": 1}})
    beslut = c.execute("SELECT * FROM beslut WHERE id = ?", (beslut_id,)).fetchone()
    utlamnad = json.loads(beslut["omfattning"])["fil_ids"]
    f = c.execute("SELECT roll, mime, harledd_fran, sha256 FROM fil WHERE id = ?", (utlamnad[0],)).fetchone()
    assert f["roll"] == "MASKERAD" and f["mime"] == "application/pdf" and f["harledd_fran"] == original["id"]
    import pymupdf
    text = "".join(p.get_text() for p in pymupdf.open(stream=store.read(f["sha256"]), filetype="pdf"))
    assert "Noah Berg" not in text  # maskade sidor rastreras: ingen text finns kvar under rutan
    assert store.read(original["sha256"]).decode().startswith("Elias Lindström och Noah Berg"), "originalet är orört"
    from diarium.utlamning import paket_zip
    z = zipfile.ZipFile(io.BytesIO(paket_zip(c, store, beslut)))
    assert any(n.endswith(".txt") or n.endswith(".pdf") for n in z.namelist())


def _docx(text):
    import zipfile as z
    b = io.BytesIO()
    with z.ZipFile(b, "w") as f:
        f.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        f.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        f.writestr("word/document.xml", '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>' + text + '</w:t></w:r></w:p></w:body></w:document>')
    return b.getvalue()


@pytest.mark.skipif(not __import__("shutil").which("soffice"), reason="LibreOffice saknas")
def test_kontorsdokument_med_libreoffice():
    """Ett Word-dokument blir en PDF med layouten kvar (LibreOffice)."""
    from diarium import pdfkopia
    pdf = pdfkopia._kontor_riktig(_docx("Protokoll från elevrådet"), "protokoll.docx")
    assert pdf and pdf.startswith(b"%PDF")
    import pymupdf
    assert "elevrådet" in "".join(s.get_text() for s in pymupdf.open(stream=pdf, filetype="pdf"))
