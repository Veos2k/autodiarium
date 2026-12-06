"""Gate (senior): säkerhetsrubriker, inga skript i sidorna, filer från avsändare kan inte köra skript,
inloggningsspärrar, CSRF, TLS-certifikat och utlämnandegränser."""
import os
import re
import smtplib
import sqlite3
import ssl
from types import SimpleNamespace
from urllib.parse import urlencode

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in, rader  # noqa: F401

T = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "templates")


def _ny_fil(db, mime, namn, data):
    from diarium.store import Store
    sha = Store(os.environ["DIARIUM_STORE"]).write(data)
    c = sqlite3.connect(db)
    hid = c.execute("SELECT id FROM handling ORDER BY id LIMIT 1").fetchone()[0]
    c.execute("INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, skapad_at) "
              "VALUES (?, ?, ?, ?, ?, 'BILAGA', '2027-01-01T00:00:00Z')", (hid, sha, mime, len(data), namn))
    fid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    c.commit(); c.close()
    return fid


def test_sakerhet_mallar_markdown_epost_och_grind(monkeypatch):
    """Inga inline-skript i mallarna, XSS-fri markdown, TLS-certifikat i epost och contextvar-återställning i eht_grind."""
    from diarium import epost
    from diarium.auth import eht_grind
    from diarium.soklista import SKYDDA_INNEHALL, UTAN_ELEVARENDEN
    from diarium.ui import render_markdown

    for f in os.listdir(T):
        s = open(os.path.join(T, f), encoding="utf-8").read()
        assert not re.search(r"<script(?![^>]*\bsrc=)", s), f
        assert not re.search(r"\son[a-z]+=\"", s), f
        assert "hx-on" not in s, f

    html = render_markdown("[a](javascript:alert(1)) [b]( JaVaScRiPt:x)\n\nText\n{: onclick=\"x()\" style=\"x\" #ok }", attr_list=True)
    assert "javascript" not in html.lower() and "onclick" not in html and "style=" not in html and 'id="ok"' in html
    assert "href" not in render_markdown("[x](/\t/evil.example)", bara_interna_lankar=True)

    anrop = {}

    class Fejk:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def ehlo(self): pass
        def has_extn(self, n): return True
        def starttls(self, context=None): anrop["context"] = context
        def login(self, *a): anrop["login"] = True
        def send_message(self, m): anrop["skickat"] = True

    monkeypatch.setattr(smtplib, "SMTP", Fejk)
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example.se")
    monkeypatch.setenv("DIARIUM_SMTP_USER", "u")
    epost.skicka("a@example.se", "Ämne", "Text")
    ctx = anrop["context"]
    assert ctx is not None and ctx.check_hostname and ctx.verify_mode == ssl.CERT_REQUIRED
    assert anrop["login"] and anrop["skickat"]

    req = SimpleNamespace(scope={"path": "/sok"})
    eht_grind({"roll": "REVISOR"}, req)
    assert UTAN_ELEVARENDEN.get() is True and SKYDDA_INNEHALL.get() is True
    eht_grind({"roll": "ADMIN"}, req)
    assert UTAN_ELEVARENDEN.get() is False and SKYDDA_INNEHALL.get() is False


def test_sakerhet_rubriker_filer_upload_fel_xss_csrf_och_installningar(env, monkeypatch):
    """Rubriker (HTML/JSON), HTML/SVG-sandbox, PDF inline, no-store, maxstorlek, 422/500, XSS i sök, CSRF binär, PUT nycklar."""
    import diarium.api as api
    import diarium.soklista as sl
    from test_ui_flows import KOD
    client, db = env
    logga_in(client, "ADMIN")

    # Säkerhetsrubriker på HTML och JSON.
    for url in ("/", "/inlogg", "/sok", "/finnsinte"):
        r = client.get(url, follow_redirects=False, headers={"Accept": "text/html"})
        assert r.headers.get("x-content-type-options") == "nosniff" and r.headers.get("x-frame-options") == "DENY", url
        csp = r.headers.get("content-security-policy", "")
        assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp, url
    r_json = client.get("/api/idag")
    assert r_json.headers["content-type"].startswith("application/json")
    assert r_json.headers.get("content-security-policy") == "default-src 'none'; frame-ancestors 'none'"
    assert r_json.headers.get("x-xss-protection") == "0" and r_json.headers.get("x-content-type-options") == "nosniff"

    # HTML/SVG-filer neutraliseras med sandbox; PDF inline; filer cachas inte.
    for mime, namn in (("text/html", "x.html"), ("image/svg+xml", "x.svg"), ("application/xhtml+xml", "x.xhtml")):
        fid = _ny_fil(db, mime, namn, b"<script>alert(1)</script>" + namn.encode())
        r = client.get(f"/filer/{fid}", follow_redirects=False)
        assert r.status_code == 200 and "text/html" not in r.headers["content-type"] and "svg" not in r.headers["content-type"]
        assert r.headers["content-disposition"].startswith(("attachment", "inline"))
        assert r.headers["content-disposition"].startswith("attachment") or r.headers["content-type"].startswith("text/plain")
        assert "sandbox" in r.headers.get("content-security-policy", "")
    pdf_fid = rader(db, "SELECT id FROM fil WHERE mime = 'application/pdf' ORDER BY id LIMIT 1")
    r_pdf = client.get(f"/filer/{pdf_fid}", follow_redirects=False)
    assert r_pdf.headers["content-type"] == "application/pdf" and r_pdf.headers["content-disposition"].startswith("inline")
    assert r_pdf.headers.get("cache-control") == "no-store"

    # Sökord kan inte bli skript.
    for q in ("javascript:alert(1)", '"><img src=x onerror=alert(1)>', "' onmouseover='alert(1)"):
        for url in ("/sok", "/sok?visa=arenden", "/wiki"):
            s = BeautifulSoup(client.get(url, params={"q": q}).text, "html.parser")
            assert not s.select("img[onerror]") and not s.select("[onmouseover]"), (url, q)
            for el in s.select("[href], [src], [action]"):
                v = el.get("href") or el.get("src") or el.get("action")
                assert not v.strip().lower().startswith("javascript:"), (url, q, v)

    # PUT /api/installningar skyddar nycklar.
    h_sys = {"Authorization": "Bearer " + KOD["SYSADMIN"][1]}
    for bad in ({"mcp_token": "0" * 64}, {"backup_fjarr": "--config=x:y"}, {"backup_mapp": "relativ"},
                {"ai_puls": "2099-01-01T00:00:00+00:00"}, {"schema_senast": "2099-01-01T00:00:00Z"},
                {"huvudman_storlek": "mindre"}):
        assert client.put("/api/installningar", json=bad, headers=h_sys).status_code == 400, bad
    assert client.put("/api/installningar", json={"huvudman_storlek": "MINDRE"}, headers=h_sys).status_code == 200

    # För stor / tom fil nekas; binär CSRF ger 403 (inte 500); 422 och 500 på svenska utan detaljer.
    monkeypatch.setattr(api, "MAX_FIL", 10)
    r_stor = client.post("/api/upload", files={"file": ("stor.pdf", b"%PDF-1.4 " + b"x" * 100, "application/pdf")},
                         headers={"X-CSRF": client.cookies.get("csrf")})
    assert r_stor.status_code == 413 and "för stor" in r_stor.json()["detail"]
    assert client.post("/api/upload", files={"file": ("tom.pdf", b"", "application/pdf")},
                       headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 400

    r422_h = client.get("/handlingar/abc", headers={"Accept": "text/html"})
    assert r422_h.status_code == 422 and "fel form" in r422_h.text and "<html" in r422_h.text.lower()
    r422_j = client.get("/api/arenden/abc")
    assert r422_j.status_code == 422 and "fel form" in r422_j.json()["detail"]

    c2 = TestClient(api.app, raise_server_exceptions=False)
    logga_in(c2, "ADMIN")
    assert c2.post("/api/upload", content=b"\xff\xfe\x00csrf=\x80\x81",
                   headers={"content-type": "application/octet-stream"}).status_code == 403
    monkeypatch.setattr(sl, "sok_lista", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("hemlig intern detalj")))
    r500 = c2.get("/sok", headers={"Accept": "text/html"})
    assert r500.status_code == 500 and "Något gick fel" in r500.text and "hemlig" not in r500.text
    assert r500.headers.get("x-content-type-options") == "nosniff"


def test_beslut_bara_om_filer_i_begaran_och_avslag_lamnar_aldrig_ut(env):
    """API-klient kan inte lämna ut främmande filer (400); avslagets hämtlänk ger bara beslut.pdf (fil_ids == [])."""
    from test_flode import _med_handlingar, _post
    from test_ui_flows import KOD
    client, db = env
    bid = _med_handlingar(db)
    utanfor = rader(db, f"SELECT MIN(f.id) FROM fil f WHERE f.handling_id NOT IN "
                        f"(SELECT handling_id FROM begaran_handling WHERE begaran_id = {bid})")
    r_fel = client.post(f"/api/begaran/{bid}/beslut", headers={
        "Authorization": "Bearer " + KOD["BESLUTSFATTARE"][1], "X-Step-Up": KOD["BESLUTSFATTARE"][1]},
        json={"typ": "UTLAMNANDE", "fil_ids": [utanfor], "maskning_ids": [], "checklista": {
            "andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}})
    assert r_fel.status_code == 400 and "hör inte till" in r_fel.text

    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE handling SET sekretess_lagrum = '[\"OSL 23:2 st.2\"]' WHERE id IN "
                  "(SELECT handling_id FROM begaran_handling WHERE begaran_id = ?)", (bid,))
    c.close()
    logga_in(client, "BESLUTSFATTARE")
    r_av = _post(client, f"/api/begaran/{bid}/beslut", {
        "typ": "AVSLAG", "motivering": "Sekretess.", "andra_system": "1", "lagrum_varje_ruta": "1",
        "resten_lamnas_ut": "1", "step_up": KOD["BESLUTSFATTARE"][1]})
    assert r_av.status_code == 200 and r_av.json()["avgift_kr"] == 0
    assert '"fil_ids": []' in rader(db, "SELECT omfattning FROM beslut ORDER BY id DESC LIMIT 1")
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r_sk = _post(client, f"/api/begaran/{bid}/skicka", {"text": "Beslut. [länken läggs in här]", "max_antal": "1"})
    assert r_sk.status_code == 200
    client.cookies.clear()
    r_h = client.post("/hamta/" + r_sk.json()["lank"].rsplit("/", 1)[1])
    assert r_h.status_code == 200 and r_h.headers["content-type"] == "application/pdf" and r_h.content.startswith(b"%PDF")


def test_bearer_kod_kan_inte_gissas(env):
    from diarium.auth import FORSOK
    from test_ui_flows import KOD
    client, _ = env
    for i in range(FORSOK):
        assert client.get("/api/idag", headers={"Authorization": f"Bearer gissning-{i}"}).status_code == 401
    assert client.get("/api/idag", headers={"Authorization": "Bearer " + KOD["ADMIN"][1]}).status_code == 401
    assert client.post("/inlogg", data={"token": KOD["ADMIN"][1]}, follow_redirects=False).status_code == 429


def test_step_up_kod_kan_inte_gissas(env):
    from diarium.auth import FORSOK
    from test_flode import _med_handlingar
    from test_ui_flows import KOD
    client, db = env
    bid = _med_handlingar(db)
    logga_in(client, "BESLUTSFATTARE")
    falt = {"typ": "UTLAMNANDE", "andra_system": "1", "lagrum_varje_ruta": "1", "resten_lamnas_ut": "1"}
    steg = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true",
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": "Bearer " + KOD["BESLUTSFATTARE"][1]}
    for i in range(FORSOK):
        assert client.post(f"/api/begaran/{bid}/beslut", content=urlencode({**falt, "step_up": f"fel-{i}"}),
                           headers={**steg, "X-Step-Up": f"fel-{i}"}, follow_redirects=False).status_code == 403
    assert client.post(f"/api/begaran/{bid}/beslut", content=urlencode({**falt, "step_up": KOD["BESLUTSFATTARE"][1]}),
                       headers={**steg, "X-Step-Up": KOD["BESLUTSFATTARE"][1]}, follow_redirects=False).status_code == 403


def test_granskning_2026_11_22_tjanst_25kap_makulering_idor_och_rollisolering(env):
    """Spärrade (25 kap. OSL), makulerade & gallrade handlingar stoppas i /tjanst & /lamna-in/mina; IDOR- och rollisolering."""
    from diarium import porten, tjanst
    from diarium.db import connect
    client, db = env
    assert tjanst.niva('["OSL 25:1"]') == tjanst.SPARRAD and tjanst.niva('["OSL 25 kap. 1 §"]') == tjanst.SPARRAD

    def _skapa_tjanst(epost="larare@skolan.example"):
        c = sqlite3.connect(db)
        with c:
            tid = c.execute("INSERT INTO tjanstebegaran (epost, uppdrag, vad, varfor, status, skapad_at) "
                            "VALUES (?, 'MENTOR', 'Behöver underlag', 'För samtal', 'NY', '2026-11-20T10:00:00+01:00')", (epost,)).lastrowid
        c.close()
        return tid

    def _porten_cookie(epost):
        conn = connect(db)
        try:
            _, kod = porten.skicka_lank(conn, epost, "127.0.0.1", mejla=False)
            return porten.oppna(conn, kod)[0]
        finally:
            conn.close()

    c = sqlite3.connect(db)
    hid, fid = c.execute("SELECT h.id, f.id FROM handling h JOIN fil f ON f.handling_id = h.id "
                         "WHERE f.roll != 'OCR' AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL ORDER BY h.id LIMIT 1").fetchone()
    kl_row = c.execute("SELECT arende_id FROM klagomal LIMIT 1").fetchone()
    c.close()
    tid = _skapa_tjanst("anna@skolan.example")
    csrf = lambda: {"X-CSRF": client.cookies.get("csrf", "")}

    # 1. Rollisolering över /tjanst, /api/chat och /api/klagomal (T3).
    client.cookies.clear()
    assert client.get("/tjanst", follow_redirects=False).status_code in (303, 401, 403)
    for roll in ("REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.get("/tjanst").status_code == 403 and client.get(f"/tjanst/{tid}").status_code == 403
        assert client.get(f"/tjanst/{tid}/fil/{fid}").status_code == 403
        assert client.post(f"/api/tjanst/{tid}/urval", data={"handling_id": str(hid)}, headers=csrf()).status_code == 403
        assert client.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "avsla", "skal": "nej"}, headers=csrf()).status_code == 403
    logga_in(client, "HUVUDMAN")
    assert client.post("/api/chat", data={"fraga": "hej"}, headers=csrf()).status_code == 403
    assert client.post("/api/chat", data={"fraga": "hej"}, headers={**csrf(), "Accept": "text/event-stream"}).status_code == 403
    if kl_row:
        kaid = kl_row[0]
        assert client.post(f"/api/klagomal/{kaid}/steg", data={"steg": "atgardad", "atgard_text": "klart"}, headers=csrf()).status_code == 403
        logga_in(client, "BESLUTSFATTARE")
        assert client.post(f"/api/klagomal/{kaid}/steg", data={"steg": "avsluta"}, headers=csrf()).status_code == 403
        for roll in ("REVISOR", "EHT"):
            logga_in(client, roll)
            assert client.post(f"/api/klagomal/{kaid}/steg", data={"steg": "kvittera"}, headers=csrf()).status_code == 403

    # 2. Spärrad 25 kap. och makulerad handling stoppas i /tjanst och /api/tjanst/{tid}/beslut.
    with sqlite3.connect(db) as c_sql:
        c_sql.execute("UPDATE handling SET sekretess_lagrum = '[\"OSL 25:1\"]' WHERE id = ?", (hid,))
    for roll in ("EHT", "ADMIN", "BESLUTSFATTARE"):
        logga_in(client, roll)
        assert client.get(f"/tjanst/{tid}/fil/{fid}").status_code == 404, roll
    with sqlite3.connect(db) as c_sql:
        c_sql.execute("UPDATE handling SET sekretess_lagrum = NULL, makulerad_at = '2026-11-21T08:00:00Z' WHERE id = ?", (hid,))
    logga_in(client, "ADMIN")
    assert client.get(f"/tjanst/{tid}/fil/{fid}").status_code == 404
    assert client.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "lamna", "handling_id": str(hid), "behov": "1"}, headers=csrf()).status_code == 404

    # 3. Återställ -> lämna ut -> IDOR-skydd + direkt stängning vid makulering, gallring eller 25 kap.; ingen e-post i loggen.
    with sqlite3.connect(db) as c_sql:
        c_sql.execute("UPDATE handling SET makulerad_at = NULL WHERE id = ?", (hid,))
    assert client.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "lamna", "handling_id": str(hid), "behov": "1"}, headers=csrf()).status_code == 200
    sess_a, sess_b = _porten_cookie("anna@skolan.example"), _porten_cookie("bert@skolan.example")
    client.cookies.clear()
    client.cookies.set("lamna_in", sess_b)
    assert client.get(f"/lamna-in/mina/visa/{tid}/{hid}").status_code == 404 and client.get(f"/lamna-in/mina/sida/{tid}/{fid}/1.png").status_code == 404
    client.cookies.set("lamna_in", sess_a)
    assert client.get(f"/lamna-in/mina/visa/{tid}/{hid}").status_code == 200
    for sql_upd in ("UPDATE handling SET makulerad_at = '2026-11-21T10:00:00Z' WHERE id = ?",
                    "UPDATE handling SET makulerad_at = NULL, gallrad_at = '2026-11-21T10:00:00Z' WHERE id = ?",
                    "UPDATE handling SET gallrad_at = NULL, sekretess_lagrum = '[\"OSL 25:1\"]' WHERE id = ?"):
        with sqlite3.connect(db) as c_sql:
            c_sql.execute(sql_upd, (hid,))
        assert client.get(f"/lamna-in/mina/visa/{tid}/{hid}").status_code == 404
        assert client.get(f"/lamna-in/mina/sida/{tid}/{fid}/1.png").status_code == 404
    rader_logg = sqlite3.connect(db).execute("SELECT fore, efter, orsak FROM audit_logg WHERE tabell = 'tjanstebegaran'").fetchall()
    assert rader_logg and all("anna@skolan.example" not in " ".join(x or "" for x in r) for r in rader_logg)


def test_logg_verifiera_api_roller_och_cli(tmp_path, monkeypatch, capsys):
    """Hashkedjeverifiering via /api/logg/verifiera (bara REVISOR) och CLI diarium-verifiera (0/2)."""
    import hashlib, os
    from fastapi.testclient import TestClient
    from diarium.api import app
    from diarium.db import connect, init_db, logg
    from diarium.verifiera import main as verifiera_main

    path = str(tmp_path / "test.db")
    monkeypatch.setenv("DIARIUM_DB", path)
    monkeypatch.setenv("DIARIUM_STORE", str(tmp_path / "objects"))
    conn = connect(path)
    init_db(conn)
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES ('Test Admin', 'ADMIN', ?)",
                 (hashlib.sha256(b"testadmin").hexdigest(),))
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES ('Test Revisor', 'REVISOR', ?)",
                 (hashlib.sha256(b"testrevisor").hexdigest(),))
    logg(conn, "SYSTEM", "CREATE", "test", 1, efter='{"test": true}')
    logg(conn, "SYSTEM", "UPDATE", "test", 1, efter='{"test": false}')
    conn.commit()
    conn.close()

    client = TestClient(app)
    assert client.post("/inlogg", data={"namn": "Test Revisor", "token": "testrevisor"}, follow_redirects=False).status_code == 303
    r_ok = client.get("/api/logg/verifiera", headers={"Authorization": "Bearer testrevisor"})
    assert r_ok.status_code == 200 and r_ok.json()["ok"] is True and r_ok.json()["antal_rader"] == 3 and r_ok.json()["brott"] == []
    assert client.post("/inlogg", data={"namn": "Test Admin", "token": "testadmin"}, follow_redirects=False).status_code == 303
    assert client.get("/api/logg/verifiera", headers={"Authorization": "Bearer testadmin"}).status_code == 403

    assert verifiera_main() == 0 and '"ok": true' in capsys.readouterr().out
    monkeypatch.setenv("DIARIUM_DB", path + ".saknas")
    assert verifiera_main() == 2
