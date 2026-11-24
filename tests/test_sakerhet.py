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


def test_fel_visas_pa_svenska_utan_detaljer(env, monkeypatch):
    from fastapi.testclient import TestClient
    from diarium.api import app
    client, _ = env
    logga_in(client, "ADMIN")
    r = client.get("/handlingar/abc", headers={"Accept": "text/html"})
    assert r.status_code == 422 and "fel form" in r.text and "<html" in r.text.lower()
    r = client.get("/api/arenden/abc")
    assert r.status_code == 422 and "fel form" in r.json()["detail"]

    import diarium.soklista as sl
    def boom(*a, **k):
        raise RuntimeError("hemlig intern detalj")
    monkeypatch.setattr(sl, "sok_lista", boom)
    c2 = TestClient(app, raise_server_exceptions=False)
    logga_in(c2, "ADMIN")
    r = c2.get("/sok", headers={"Accept": "text/html"})
    assert r.status_code == 500 and "Något gick fel" in r.text and "hemlig" not in r.text
    assert r.headers.get("x-content-type-options") == "nosniff"


def test_avslag_lamnar_aldrig_ut_handlingarna(env):
    """Ett avslag skickas med länk, men länken får bara ge beslutet: aldrig de handlingar som inte lämnas ut."""
    import io
    import zipfile
    from test_ui_flows import KOD
    from test_flode import _med_handlingar, _post
    client, db = env
    bid = _med_handlingar(db)
    # Ett avslag ska ange lagrum (2026-10-03): här kommer det från sekretessmarkeringen på handlingarna.
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE handling SET sekretess_lagrum = '[\"OSL 23:2 st.2\"]' WHERE id IN "
                  "(SELECT handling_id FROM begaran_handling WHERE begaran_id = ?)", (bid,))
    c.close()
    logga_in(client, "BESLUTSFATTARE")
    r = _post(client, f"/api/begaran/{bid}/beslut", {
        "typ": "AVSLAG", "motivering": "Sekretess.", "andra_system": "1", "lagrum_varje_ruta": "1",
        "resten_lamnas_ut": "1", "step_up": KOD["BESLUTSFATTARE"][1]})
    assert r.status_code == 200, r.text
    assert r.json()["avgift_kr"] == 0, "ingen avgift för handlingar som inte lämnas ut"
    assert '"fil_ids": []' in rader(db, "SELECT omfattning FROM beslut ORDER BY id DESC LIMIT 1")
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r = _post(client, f"/api/begaran/{bid}/skicka", {"text": "Beslut. [länken läggs in här]", "max_antal": "1"})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    r = client.post("/hamta/" + r.json()["lank"].rsplit("/", 1)[1])
    # Ändrat medvetet (P1-IMP-10): en ensam PDF (här avslagets beslut.pdf) hämtas direkt som PDF utan zip-omslag.
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")


def test_bearer_kod_kan_inte_gissas(env):
    """Felaktiga Bearer-koder räknas i samma spärr som inloggningen. En lyckad inloggning nollställer den inte."""
    from diarium.auth import FORSOK
    from test_ui_flows import KOD
    client, _ = env
    for i in range(FORSOK):
        assert client.get("/api/idag", headers={"Authorization": f"Bearer gissning-{i}"}).status_code == 401
    r = client.get("/api/idag", headers={"Authorization": "Bearer " + KOD["ADMIN"][1]})
    assert r.status_code == 401, "även rätt kod nekas under spärren"
    r = client.post("/inlogg", data={"token": KOD["ADMIN"][1]}, follow_redirects=False)
    assert r.status_code == 429


def test_step_up_kod_kan_inte_gissas(env):
    from diarium.auth import FORSOK
    from test_ui_flows import KOD
    from test_flode import _med_handlingar, _post
    client, db = env
    bid = _med_handlingar(db)
    logga_in(client, "BESLUTSFATTARE")
    falt = {"typ": "UTLAMNANDE", "andra_system": "1", "lagrum_varje_ruta": "1", "resten_lamnas_ut": "1"}
    from urllib.parse import urlencode
    steg = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true",
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": "Bearer " + KOD["BESLUTSFATTARE"][1]}          # ett program, ingen ruta
    for i in range(FORSOK):
        r = client.post(f"/api/begaran/{bid}/beslut", content=urlencode({**falt, "step_up": f"fel-{i}"}),
                        headers={**steg, "X-Step-Up": f"fel-{i}"}, follow_redirects=False)
        assert r.status_code == 403
    r = client.post(f"/api/begaran/{bid}/beslut", content=urlencode({**falt, "step_up": KOD["BESLUTSFATTARE"][1]}),
                    headers={**steg, "X-Step-Up": KOD["BESLUTSFATTARE"][1]}, follow_redirects=False)
    assert r.status_code == 403, "spärrad efter för många fel"


def test_beslut_bara_om_filer_i_begaran(env):
    """En API-klient kan inte lämna ut filer som inte hör till begäran."""
    from test_ui_flows import KOD
    from test_flode import _med_handlingar
    client, db = env
    bid = _med_handlingar(db)
    utanfor = rader(db, f"SELECT MIN(f.id) FROM fil f WHERE f.handling_id NOT IN "
                        f"(SELECT handling_id FROM begaran_handling WHERE begaran_id = {bid})")
    r = client.post(f"/api/begaran/{bid}/beslut", headers={
        "Authorization": "Bearer " + KOD["BESLUTSFATTARE"][1], "X-Step-Up": KOD["BESLUTSFATTARE"][1]},
        json={"typ": "UTLAMNANDE", "fil_ids": [utanfor], "maskning_ids": [], "checklista": {
            "andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}})
    assert r.status_code == 400 and "hör inte till" in r.text


def test_markdown_utan_skriptlankar_och_handelseattribut():
    from diarium.ui import render_markdown
    html = render_markdown("[a](javascript:alert(1)) [b]( JaVaScRiPt:x)\n\nText\n{: onclick=\"x()\" style=\"x\" #ok }",
                           attr_list=True)
    assert "javascript" not in html.lower() and "onclick" not in html and "style=" not in html
    assert 'id="ok"' in html
    assert "href" not in render_markdown("[x](/\t/evil.example)", bara_interna_lankar=True)


def test_installningar_put_skyddar_nycklar(env):
    from test_ui_flows import KOD
    client, db = env
    h = {"Authorization": "Bearer " + KOD["SYSADMIN"][1]}
    assert client.put("/api/installningar", json={"mcp_token": "0" * 64}, headers=h).status_code == 400
    assert client.put("/api/installningar", json={"backup_fjarr": "--config=x:y"}, headers=h).status_code == 400
    assert client.put("/api/installningar", json={"backup_mapp": "relativ"}, headers=h).status_code == 400
    # Det diariet sköter själv (AI-stödets puls, schemat) kan inte skrivas över via API:t
    assert client.put("/api/installningar", json={"ai_puls": "2099-01-01T00:00:00+00:00"}, headers=h).status_code == 400
    assert client.put("/api/installningar", json={"schema_senast": "2099-01-01T00:00:00Z"}, headers=h).status_code == 400
    assert client.put("/api/installningar", json={"huvudman_storlek": "mindre"}, headers=h).status_code == 400
    assert client.put("/api/installningar", json={"huvudman_storlek": "MINDRE"}, headers=h).status_code == 200


def test_filer_cachas_inte(env):
    client, db = env
    logga_in(client, "ADMIN")
    fid = rader(db, "SELECT MIN(id) FROM fil")
    assert client.get(f"/filer/{fid}").headers.get("cache-control") == "no-store"


def test_epost_kontrollerar_certifikatet(monkeypatch):
    import smtplib
    from diarium import epost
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
    assert ctx is not None and ctx.check_hostname and ctx.verify_mode == __import__("ssl").CERT_REQUIRED
    assert anrop["login"] and anrop["skickat"]


def test_sokordet_kan_inte_bli_skript(env):
    """Rapport från penetrationstest 2026-09-29: /sok?q=javascript:alert(1). Sökordet visas bara som text, som värde i
    sökrutan och URL-kodat i länkar som börjar med /sok, så det kan aldrig köras. Testet håller det så."""
    from bs4 import BeautifulSoup
    client, _ = env
    logga_in(client, "ADMIN")
    for q in ("javascript:alert(1)", '"><img src=x onerror=alert(1)>', "' onmouseover='alert(1)"):
        for url in ("/sok", "/sok?visa=arenden", "/wiki"):
            r = client.get(url, params={"q": q})
            s = BeautifulSoup(r.text, "html.parser")
            assert not s.select("img[onerror]") and not s.select("[onmouseover]"), (url, q)
            for el in s.select("[href], [src], [action]"):
                v = el.get("href") or el.get("src") or el.get("action")
                assert not v.strip().lower().startswith("javascript:"), (url, q, v)


def test_rubriker_ocksa_pa_json(env):
    client, _ = env
    logga_in(client, "ADMIN")
    r = client.get("/api/idag")
    assert r.headers["content-type"].startswith("application/json")
    assert r.headers.get("content-security-policy") == "default-src 'none'; frame-ancestors 'none'"
    assert r.headers.get("x-xss-protection") == "0" and r.headers.get("x-content-type-options") == "nosniff"


def test_csrf_binar_kropp_utan_header_ger_403_inte_500(env):
    """En binär POST utan X-CSRF som råkar innehålla bytesen 'csrf=' ska ge 403, aldrig UnicodeDecodeError (500)."""
    from fastapi.testclient import TestClient
    from diarium.api import app
    _, _ = env
    c = TestClient(app, raise_server_exceptions=False)
    logga_in(c, "ADMIN")
    r = c.post("/api/upload", content=b"\xff\xfe\x00csrf=\x80\x81",
               headers={"content-type": "application/octet-stream"})
    assert r.status_code == 403


def test_eht_grind_nollstaller_contextvars_for_andra_roller(env):
    """eht_grind ska återställa UTAN_ELEVARENDEN och SKYDDA_INNEHALL när en annan roll anropar efter REVISOR."""
    from types import SimpleNamespace
    from diarium.auth import eht_grind
    from diarium.soklista import SKYDDA_INNEHALL, UTAN_ELEVARENDEN

    req = SimpleNamespace(scope={"path": "/sok"})
    eht_grind({"roll": "REVISOR"}, req)
    assert UTAN_ELEVARENDEN.get() is True and SKYDDA_INNEHALL.get() is True
    eht_grind({"roll": "ADMIN"}, req)
    assert UTAN_ELEVARENDEN.get() is False and SKYDDA_INNEHALL.get() is False
