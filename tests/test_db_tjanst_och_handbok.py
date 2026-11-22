"""Tester för PR #11: brave_api_key i HEMLIGA_INSTALLNINGAR, PRAGMA busy_timeout,
stängda PyMuPDF-handtag i tjanst.py och handbokstexter."""
from pathlib import Path

import pymupdf

from test_ui_flows import env, logga_in  # noqa: F401


def test_db_connect_satter_busy_timeout_och_brave_api_key_ar_hemlig(env):
    """db.connect ska sätta busy_timeout > 0 och brave_api_key ska döljas både i audit_logg och /api/installningar."""
    from diarium import db as db_mod

    client, db_path = env
    assert "brave_api_key" in db_mod.HEMLIGA_INSTALLNINGAR

    conn = db_mod.connect(db_path)
    try:
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] >= 5000
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('brave_api_key', 'BSA-superhemlig-nyckel')"
            )
            db_mod.logg(
                conn, "ANVANDARE", "UPDATE", "installning", "brave_api_key",
                efter="BSA-superhemlig-nyckel", aktor_id="1",
            )
        rad = conn.execute(
            "SELECT efter FROM audit_logg WHERE tabell = 'installning' AND rad_id = 'brave_api_key' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert rad["efter"] == "satt"
        assert "BSA-superhemlig-nyckel" not in (rad["efter"] or "")
    finally:
        conn.close()

    logga_in(client, "SYSADMIN")
    r = client.get("/api/installningar")
    assert r.status_code == 200
    assert "brave_api_key" not in r.json()
    assert "BSA-superhemlig-nyckel" not in r.text


def test_tjanst_stanger_pymupdf_handtag(monkeypatch):
    """_antal_sidor och sida_som_bild i tjanst.py ska stänga öppnade PyMuPDF-dokument via with-block."""
    from diarium import tjanst

    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 72), "Hej")
    pdf_bytes = doc.tobytes()
    doc.close()

    stangda = []
    orig_open = pymupdf.open

    class _Wrapped:
        def __init__(self, inner):
            self._inner = inner

        def __enter__(self):
            return self._inner

        def __exit__(self, *exc):
            stangda.append(True)
            self._inner.close()

    monkeypatch.setattr(pymupdf, "open", lambda *a, **kw: _Wrapped(orig_open(*a, **kw)))
    assert tjanst._antal_sidor(pdf_bytes, "application/pdf") == 1
    png = tjanst.sida_som_bild(pdf_bytes, "application/pdf", 1)
    assert png and png.startswith(b"\x89PNG")
    assert tjanst.sida_som_bild(pdf_bytes, "application/pdf", 99) is None
    assert len(stangda) == 3


def test_handbocker_uppdaterade_roller_och_bekraftelse():
    """Handböckerna ska beskriva alla sex roller och stämma med webbläsarens bekräftelseruta och aktuell terminologi."""
    rot = Path(__file__).resolve().parent.parent / "src" / "diarium" / "content" / "handbok"
    admin = (rot / "admin.md").read_text(encoding="utf-8")
    bf = (rot / "beslutsfattare.md").read_text(encoding="utf-8")

    assert "Det finns sex roller:" in admin
    assert "Elevhälsoteamet" in admin and "Huvudman" in admin
    assert "lämnade ut" not in admin
    assert "i sin lista Att göra" not in admin
    assert "bekräftar varje beslut med sin inloggningskod" not in admin
    assert "bekräfta med din inloggningskod" not in bf
    assert "skriv på om ni har letat" not in bf
    assert "ärenden och begäran för att svara" not in admin
    assert "ärenden och begäran för att svara" not in bf
