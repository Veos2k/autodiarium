"""Gate (senior): text in images and scanned PDF pages. The AI-stödet reads it with the local vision model,
through MCP only (the agent never opens the database or the file store itself).
The result is stored as a new, derived fil row (roll OCR). The original fil row is never changed (append-only).
Do not change this file. Make the code right instead.
"""
import asyncio
import base64
import sqlite3

import pymupdf as fitz
import pytest

from diarium.db import init_db
from diarium.store import Store
from diarium.intake import ingest
from diarium import ocr


@pytest.fixture
def env(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "d.db"))
    conn.row_factory = sqlite3.Row
    init_db(conn)
    return conn, Store(str(tmp_path / "obj"))


def _png(w=40, h=20):
    return fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, w, h), False).tobytes("png")


def _skannad_pdf(sidor=2):
    """A PDF with only images (no text layer), like a scanner makes."""
    d = fitz.open()
    for _ in range(sidor):
        p = d.new_page()
        p.insert_image(fitz.Rect(50, 50, 250, 150), stream=_png())
    return d.tobytes()


def _text_pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def test_vantande_hittar_bilder_och_skannade_pdf_men_inte_text(env):
    conn, store = env
    bild = ingest(conn, store, _png(), "foto.png", "image/png")
    skann = ingest(conn, store, _skannad_pdf(3), "skanning.pdf", "application/pdf")
    ingest(conn, store, _text_pdf("Har redan text"), "brev.pdf", "application/pdf")
    ingest(conn, store, b"vanlig text", "a.txt", "text/plain")
    ingest(conn, store, b"MZ binary", "x.exe", "application/octet-stream")
    v = ocr.vantande(conn, store, max_filer=10)
    assert {x["handling_id"] for x in v} == {bild, skann}
    s = {x["handling_id"]: x for x in v}
    assert len(s[skann]["sidor"]) == 3 and len(s[bild]["sidor"]) == 1
    for x in v:
        for sida in x["sidor"]:
            assert base64.b64decode(sida)[:8] == b"\x89PNG\r\n\x1a\n", "every page is sent as PNG"
        assert set(x) >= {"fil_id", "handling_id", "ursprungsnamn", "sidor"}
    assert len(ocr.vantande(conn, store, max_filer=1)) == 1


def test_max_sidor(env):
    conn, store = env
    ingest(conn, store, _skannad_pdf(4), "lang.pdf", "application/pdf")
    assert len(ocr.vantande(conn, store, max_sidor=2)[0]["sidor"]) == 2


def test_spara_gor_texten_sokbar_utan_att_andra_originalet(env):
    conn, store = env
    hid = ingest(conn, store, _skannad_pdf(1), "skanning.pdf", "application/pdf")
    fid = ocr.vantande(conn, store)[0]["fil_id"]
    fore = dict(conn.execute("SELECT * FROM fil WHERE id = ?", (fid,)).fetchone())
    ocr.spara(conn, store, fid, "Anmälan om kränkande behandling i klass 4B")
    assert dict(conn.execute("SELECT * FROM fil WHERE id = ?", (fid,)).fetchone()) == fore
    ny = conn.execute("SELECT * FROM fil WHERE harledd_fran = ?", (fid,)).fetchone()
    assert ny["roll"] == "OCR" and ny["handling_id"] == hid and ny["mime"].startswith("text/plain")
    assert "kränkande behandling" in ny["extraherad_text"]
    assert "kränkande behandling" in store.read(ny["sha256"]).decode("utf-8")
    assert conn.execute("SELECT rowid FROM fts_handling WHERE fts_handling MATCH 'kränkande'").fetchone()[0] == hid
    assert conn.execute("SELECT COUNT(*) FROM audit_logg WHERE atgard = 'OCR'").fetchone()[0] == 1
    assert ocr.vantande(conn, store) == [], "a file is read only once"
    with pytest.raises(ValueError):
        ocr.spara(conn, store, fid, "igen")


def test_ingen_text_eller_samma_text_tva_ganger(env):
    conn, store = env
    # Two blank scanned pages in the same email-like handling must not collide (UNIQUE(handling_id, sha256)).
    a = ingest(conn, store, _png(40, 20), "a.png", "image/png")
    b = ingest(conn, store, _png(41, 20), "b.png", "image/png")
    for x in ocr.vantande(conn, store):
        ocr.spara(conn, store, x["fil_id"], "")
    assert ocr.vantande(conn, store) == [], "an image without text is not read again"
    assert conn.execute("SELECT COUNT(*) FROM fil WHERE roll = 'OCR'").fetchone()[0] == 2
    c = ingest(conn, store, _png(42, 20), "c.png", "image/png")
    d = ingest(conn, store, _png(43, 20), "d.png", "image/png")
    for x in ocr.vantande(conn, store):
        ocr.spara(conn, store, x["fil_id"], "Samma text")
    assert conn.execute("SELECT COUNT(*) FROM fil WHERE roll = 'OCR'").fetchone()[0] == 4


def test_spara_vagrar_fel_fil(env):
    conn, store = env
    ingest(conn, store, b"vanlig text", "a.txt", "text/plain")
    # Själva textfilen. En PDF-kopia kan också finnas, och den får OCR (testet var förut slumpvis rött).
    fid = conn.execute("SELECT id FROM fil WHERE mime = 'text/plain'").fetchone()[0]
    with pytest.raises(ValueError):
        ocr.spara(conn, store, fid, "x")
    with pytest.raises(ValueError):
        ocr.spara(conn, store, 9999, "x")


def test_trasig_bild_hoppas_over(env):
    conn, store = env
    ingest(conn, store, b"not really a png", "trasig.png", "image/png")
    ok = ingest(conn, store, _png(), "hel.png", "image/png")
    assert [x["handling_id"] for x in ocr.vantande(conn, store)] == [ok]


def test_mcp_har_verktygen():
    from diarium.mcp_server import mcp
    namn = {t.name for t in asyncio.run(mcp.list_tools())}
    assert {"ocr_vantande", "ocr_spara"} <= namn


def test_agenten_skriver_av_varje_sida_med_falsk_modell():
    from diarium.agent import skriv_av
    anrop = []

    async def falsk(bild_b64, prompt):
        anrop.append((bild_b64, prompt))
        return f"Sida {len(anrop)}"
    text = asyncio.run(skriv_av(["AAA", "BBB"], falsk))
    assert [a[0] for a in anrop] == ["AAA", "BBB"]
    assert "exakt" in anrop[0][1].lower(), "the prompt asks for an exact transcription"
    assert text == "Sida 1\n\nSida 2"
