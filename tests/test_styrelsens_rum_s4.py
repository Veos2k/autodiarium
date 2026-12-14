"""Styrelsens rum S4 (docs/plan/2026-12-14_styrelsens_rum.md): ladda upp en ny version (docx, odt, pdf, md eller txt).
Texten hämtas ur filen och blir en ny version; originalfilen sparas med versionen. Uppladdningen kräver lås (B2)."""
import io
import zipfile

import pymupdf
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_styrelsens_rum_s1 import _h, logga_in_ledamot
from test_styrelsens_rum_s2 import SIDA, _soup, checka_ut

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _docx(*stycken):
    xml = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
           '2006/main"><w:body>' + "".join(f"<w:p><w:r><w:t>{s}</w:t></w:r></w:p>" for s in stycken) + "</w:body></w:document>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def _pdf(text):
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def ladda_upp(client, namn, data, mime, andring="Ny version från Word"):
    return client.post("/api/styrdokument/rutin_begaran/ladda-upp", files={"file": (namn, data, mime)},
                       data={"andring": andring}, headers=_h(client))


def test_ladda_upp_en_ny_version_fran_word_pdf_och_markdown(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    assert checka_ut(client).status_code == 200
    form = _soup(client, SIDA + "/redigera").select_one("form[hx-post='/api/styrdokument/rutin_begaran/ladda-upp']")
    assert form is not None and form["hx-encoding"] == "multipart/form-data"
    assert ".docx" in form.select_one("input[type=file]")["accept"]

    r = ladda_upp(client, "rutin.docx", _docx("Rutin: begäran", "Styrelsen skrev det här i Word."), DOCX)
    assert r.status_code == 200, r.text
    assert rader(db, "SELECT COUNT(*) FROM styrdok_las") == 1  # hen har kvar dokumentet
    text = _soup(client, SIDA + "/redigera").select_one("form[hx-post$='/checka-in'] textarea").get_text()
    assert "Styrelsen skrev det här i Word." in text and "Rutin: begäran\n\nStyrelsen" in text

    assert ladda_upp(client, "rutin.pdf", _pdf("Text ur en PDF."), "application/pdf", "PDF från mötet").status_code == 200
    assert ladda_upp(client, "rutin.md", "# Rutin\n\n- Punkt ett\n".encode(), "text/markdown", "Markdown").status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM styrdok_version WHERE nyckel = 'rutin_begaran'") == 3

    # Versionslistan länkar till originalfilen.
    v = _soup(client, SIDA + "/versioner")
    lank = v.select_one(".version[data-nr='1'] a[href$='/versioner/1/fil']")
    assert lank is not None and "rutin.docx" in lank.get_text()
    f = client.get(SIDA + "/versioner/1/fil")
    assert f.status_code == 200 and f.content[:2] == b"PK" and "attachment" in f.headers["content-disposition"]
    assert client.get(SIDA + "/versioner/3/fil").status_code == 200
    # Checka in utan ändringar efter uppladdningen.
    r = client.post("/api/styrdokument/rutin_begaran/checka-in", data={"text": "# Rutin\n\n- Punkt ett\n"}, headers=_h(client))
    assert r.status_code == 200 and rader(db, "SELECT COUNT(*) FROM styrdok_las") == 0


def test_uppladdning_kraver_las_och_en_fil_med_text(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    assert ladda_upp(client, "r.docx", _docx("x"), DOCX).status_code == 409  # inte utcheckat
    assert checka_ut(client).status_code == 200
    r = ladda_upp(client, "bild.jpg", b"\xff\xd8\xff", "image/jpeg")
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "file"
    r = ladda_upp(client, "tom.pdf", _pdf(""), "application/pdf")
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "file"
    r = ladda_upp(client, "r.docx", _docx("Text"), DOCX, andring="")
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "andring"
    logga_in_ledamot(client)
    assert ladda_upp(client, "r.docx", _docx("Annan text"), DOCX).status_code == 409
    for roll in ("REVISOR", "EHT", "BESLUTSFATTARE"):
        logga_in(client, roll)
        assert ladda_upp(client, "r.docx", _docx("x"), DOCX).status_code == 403, roll
        assert client.get(SIDA + "/versioner/1/fil", follow_redirects=False).status_code in (403, 303), roll
    assert rader(db, "SELECT COUNT(*) FROM styrdok_version") == 0
