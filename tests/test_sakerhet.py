"""Gate (senior): säkerhetsrubriker, inga skript i sidorna, filer från avsändare kan inte köra skript."""
import os
import re
import sqlite3

from test_ui_flows import env, logga_in, rader  # noqa: F401

T = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "templates")


def test_sidor_har_sakerhetsrubriker(env):
    client, _ = env
    logga_in(client, "ADMIN")
    for url in ("/", "/inlogg", "/sok", "/finnsinte"):
        r = client.get(url, follow_redirects=False, headers={"Accept": "text/html"})
        assert r.headers.get("x-content-type-options") == "nosniff", url
        assert r.headers.get("x-frame-options") == "DENY", url
        csp = r.headers.get("content-security-policy", "")
        assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp, url


def test_inga_inline_skript_i_mallarna():
    """CSP tillåter bara skript från servern. Inline-skript och on*-attribut skulle sluta fungera."""
    for f in os.listdir(T):
        s = open(os.path.join(T, f), encoding="utf-8").read()
        assert not re.search(r"<script(?![^>]*\bsrc=)", s), f
        assert not re.search(r"\son[a-z]+=\"", s), f
        assert "hx-on" not in s, f


def _ny_fil(db, mime, namn, data):
    from diarium.store import Store
    sha = Store(os.environ["DIARIUM_STORE"]).write(data)
    c = sqlite3.connect(db)
    hid = c.execute("SELECT id FROM handling ORDER BY id LIMIT 1").fetchone()[0]
    c.execute("INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, skapad_at) "
              "VALUES (?, ?, ?, ?, ?, 'BILAGA', '2027-01-01T00:00:00Z')", (hid, sha, mime, len(data), namn))
    fid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    c.commit()
    c.close()
    return fid


def test_html_och_svg_fran_avsandare_laddas_ner(env):
    client, db = env
    logga_in(client, "ADMIN")
    for mime, namn in (("text/html", "x.html"), ("image/svg+xml", "x.svg"), ("application/xhtml+xml", "x.xhtml")):
        fid = _ny_fil(db, mime, namn, b"<script>alert(1)</script>" + namn.encode())
        r = client.get(f"/filer/{fid}", follow_redirects=False)
        assert r.status_code == 200
        assert "text/html" not in r.headers["content-type"] and "svg" not in r.headers["content-type"], mime
        assert r.headers["content-disposition"].startswith(("attachment", "inline")), mime
        if "html" in mime or "svg" in mime:
            assert r.headers["content-disposition"].startswith("attachment") or \
                r.headers["content-type"].startswith("text/plain"), mime
        assert "sandbox" in r.headers.get("content-security-policy", ""), mime


def test_pdf_visas_i_webblasaren(env):
    client, db = env
    logga_in(client, "ADMIN")
    fid = rader(db, "SELECT id FROM fil WHERE mime = 'application/pdf' ORDER BY id LIMIT 1")
    r = client.get(f"/filer/{fid}", follow_redirects=False)
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("inline")


def test_for_stor_fil_nekas(env, monkeypatch):
    client, _ = env
    logga_in(client, "ADMIN")
    import diarium.api as api
    monkeypatch.setattr(api, "MAX_FIL", 10)
    r = client.post("/api/upload", files={"file": ("stor.pdf", b"%PDF-1.4 " + b"x" * 100, "application/pdf")},
                    headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 413 and "för stor" in r.json()["detail"]
    r = client.post("/api/upload", files={"file": ("tom.pdf", b"", "application/pdf")},
                    headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 400
