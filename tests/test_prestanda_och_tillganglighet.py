"""Acceptanstester för Pass 04 (backend-prestanda) och Pass 05 (UI & WCAG 2.1 AA-tillgänglighet).

Plan: docs/plan/2026-12-14_prestanda_och_tillganglighet.md (P4-1 till P4-11, U5-1 till U5-6).
"""
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E401,E402

ROT = Path(__file__).resolve().parent.parent


def _spara_sql(monkeypatch):
    """Samla alla SQL-frågor och antal anslutningar under ett HTTP-anrop."""
    from diarium import db as db_mod
    orig_connect = db_mod.connect
    logg = {"anslutningar": 0, "sql": []}

    def wrappad(*a, **kw):
        conn = orig_connect(*a, **kw)
        logg["anslutningar"] += 1
        conn.set_trace_callback(logg["sql"].append)
        return conn

    monkeypatch.setattr(db_mod, "connect", wrappad)
    return logg


def _lum(h):
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _kontrast(a, b):
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


# --- Del A: Backend-prestanda (Pass 04) ---------------------------------------------------------

def test_p4_index_inga_ddl_och_fa_anslutningar(env, monkeypatch):
    client, db_path = env

    # 1. Saknade index finns i schemat (P4-2 / F19).
    c = sqlite3.connect(db_path)
    try:
        index = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        aid = c.execute("SELECT MIN(id) FROM arende WHERE typ = 'ARENDE'").fetchone()[0]
    finally:
        c.close()
    assert "idx_beslut_arende" in index, index
    assert "idx_styrdokument_nyckel" in index, index

    # 2. GET / (ADMIN): inga DDL på styrdokument, få styrdokument-SELECT (P4-1 / F6).
    logga_in(client, "ADMIN")
    logg = _spara_sql(monkeypatch)
    r = client.get("/")
    assert r.status_code == 200
    ddl_sd = [q for q in logg["sql"] if "CREATE TABLE" in q.upper() and "styrdokument" in q.lower()]
    sel_sd = [q for q in logg["sql"] if "FROM styrdokument" in q]
    assert len(ddl_sd) == 0, f"oväntad DDL på /: {len(ddl_sd)}"
    assert len(sel_sd) <= 12, f"för många styrdokument-SELECT på /: {len(sel_sd)}"

    # 3. GET /installningar (SYSADMIN): backup.varde gör inte 187 SELECT på installning (P4-3 / F8).
    logga_in(client, "SYSADMIN")
    logg["anslutningar"] = 0
    logg["sql"].clear()
    r = client.get("/installningar")
    assert r.status_code == 200
    inst_sel = [q for q in logg["sql"] if "FROM installning WHERE nyckel" in q]
    assert len(inst_sel) <= 45, f"för många enskilda installning-SELECT på /installningar: {len(inst_sel)}"

    # 4. GET /arenden/{id} (ADMIN): _diarienr_filter öppnar inte nya anslutningar per rad (P4-4 / F7).
    logga_in(client, "ADMIN")
    logg["anslutningar"] = 0
    logg["sql"].clear()
    r = client.get(f"/arenden/{aid}")
    assert r.status_code == 200
    assert logg["anslutningar"] <= 6, f"för många DB-anslutningar på /arenden/{aid}: {logg['anslutningar']}"


def test_p4_sok_arenden_granskning_gallring_publik_pdf_och_gzip(env, monkeypatch):
    client, db_path = env

    # 1. /sok?visa=arenden: inga 18 separata COUNT(*) FROM arende (P4-5 / F2).
    logga_in(client, "ADMIN")
    logg = _spara_sql(monkeypatch)
    r = client.get("/sok?visa=arenden&q=protokoll")
    assert r.status_code == 200
    arende_cnt = [q for q in logg["sql"] if "COUNT(*)" in q and "FROM arende" in q]
    assert len(arende_cnt) <= 2, f"för många arende-COUNT på /sok?visa=arenden: {len(arende_cnt)}"

    # 2. /granskning (REVISOR): publika_maskade läser beslut bara en gång per begäran, inte 51 gånger (P4-6 / F9).
    logga_in(client, "REVISOR")
    logg["sql"].clear()
    r = client.get("/granskning?seed=42&antal=10")
    assert r.status_code == 200
    beslut_scans = [q for q in logg["sql"] if "FROM beslut b" in q and "b.omfattning" in q]
    assert len(beslut_scans) <= 2, f"publika_maskade kördes för ofta på /granskning: {len(beslut_scans)}"

    # 3. bladdra.publik_handling får INTE rasterisera hela PDF:en (_svarta) bara för att se om filen kan visas (P4-9 / F3).
    from diarium import bladdra
    svarta_anrop = []
    orig_svarta = bladdra._svarta

    def spara_svarta(*a, **kw):
        svarta_anrop.append(True)
        return orig_svarta(*a, **kw)

    monkeypatch.setattr(bladdra, "_svarta", spara_svarta)
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    try:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'pa')")
        c.commit()
        hids = [r["id"] for r in c.execute("SELECT id FROM handling WHERE gallrad_at IS NULL LIMIT 10")]
        for hid in hids:
            bladdra.publik_handling(c, hid)
    finally:
        c.close()
    assert not svarta_anrop, "publik_handling ska inte rasterisera hela PDF:er för synlighetskontroll"

    # 4. gallring.kandidater_och_stoppade kör _mogna_rader en gång (P4-8 / F11).
    from diarium import gallring
    assert hasattr(gallring, "kandidater_och_stoppade")
    mogna_anrop = []
    orig_mogna = gallring._mogna_rader

    def spara_mogna(*a, **kw):
        mogna_anrop.append(True)
        return orig_mogna(*a, **kw)

    monkeypatch.setattr(gallring, "_mogna_rader", spara_mogna)
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/gallring").status_code == 200
    assert len(mogna_anrop) == 1, f"_mogna_rader kördes {len(mogna_anrop)} gånger på /gallring"

    # 5. GZip-komprimering på stora statiska filer (P4-11 / F10-UI).
    r_js = client.get("/static/app.js", headers={"Accept-Encoding": "gzip"})
    assert r_js.status_code == 200
    assert r_js.headers.get("content-encoding") == "gzip", r_js.headers

    # 6. guide.py hänvisar inte längre till borttagna HMAC-filen kopia-nyckel (P4-11).
    guide_src = (ROT / "src/diarium/guide.py").read_text(encoding="utf-8")
    assert "filen kopia-nyckel" not in guide_src and "betrodda-nycklar" in guide_src


# --- Del B: UI & WCAG 2.1 AA-tillgänglighet (Pass 05) -------------------------------------------

def test_u5_teman_kontrast_fokus_och_placeholder():
    teman = json.loads((ROT / "src/diarium/content/teman.json").read_text(encoding="utf-8"))["teman"]
    fel = []
    for t in teman:
        f = t["farger"]
        for fg, bg in (("border_strong", "bg"), ("border_strong", "surface"),
                       ("focus", "bg"), ("focus", "surface"), ("focus", "surface_2")):
            k = _kontrast(f[fg], f[bg])
            if k < 3.0:
                fel.append(f"{t['id']}: {fg} på {bg} = {k:.2f} < 3.0")
    assert not fel, "\n".join(fel)

    css = (ROT / "src/diarium/static/app.css").read_text(encoding="utf-8")
    # F3: sökfältets placeholder ska inte ha opacity: .72 (ger 3.74:1).
    assert "input[type=search]::placeholder { color: var(--muted); opacity: .72;" not in css
    # F4: toppmenyn (mörk nav_bg) har högkontrastfokus med var(--nav-text).
    assert "var(--nav-text)" in css and ":focus-visible" in css
    assert re.search(r"\.topp\b[^{]*:focus-visible[^{]*\{[^}]*var\(--nav-text\)", css), \
        "Toppmenyn ska ha :focus-visible med var(--nav-text) för minst 4.5:1 på mörk nav_bg"


def test_u5_tabellram_serverfel_och_tabellnamn(env):
    client, db_path = env

    # F6: app.js gör rullbara .tabellram/.tabellrull tangentbordsfokuserbara regioner (inkl. 1px-overflow och direkt vid laddning).
    js = (ROT / "src/diarium/static/app.js").read_text(encoding="utf-8")
    k = js.index("querySelectorAll('.tabellram, .tabellrull')")
    block = js[k - 1000:k + 500]
    assert "tabIndex = 0" in block and "'role', 'region'" in block and "aria-label" in block, block
    assert "r.scrollWidth > r.clientWidth;" in block and "kolla(r);" in js[k:k + 120], block

    # F8: serverfel i oppet_begar och klagomal_lamna kopplas med aria-describedby till ogiltiga fält.
    logga_in(client, "ADMIN")
    csrf = {"X-CSRF": client.cookies.get("csrf", "")}
    r_beg = client.post("/oppet/begar", data={"text": ""}, headers=csrf)
    assert r_beg.status_code == 400
    s_beg = BeautifulSoup(r_beg.text, "html.parser")
    fel_beg = s_beg.select_one("p.fel[role='alert']")
    assert fel_beg and fel_beg.get("id"), "oppet_begar.html fel ska ha ett id"
    text_el = s_beg.find(attrs={"name": "text"})
    assert text_el and fel_beg["id"] in (text_el.get("aria-describedby") or ""), text_el

    r_kl = client.post("/klagomal/lamna", data={"omrade": "", "text": ""}, headers=csrf)
    assert r_kl.status_code == 400
    s_kl = BeautifulSoup(r_kl.text, "html.parser")
    fel_kl = s_kl.select_one("p.fel[role='alert']")
    assert fel_kl and fel_kl.get("id")
    ogiltiga = s_kl.select("[aria-invalid='true']")
    assert ogiltiga and all(fel_kl["id"] in (el.get("aria-describedby") or "") for el in ogiltiga), ogiltiga

    # F9: alla 5 tidigare namnlösa datatabeller har nu tillgängligt namn (caption / aria-label / aria-labelledby).
    # 1. idag.html #taggforslag (kräver ett taggförslag i DB för att synas)
    c = sqlite3.connect(db_path)
    c.execute("INSERT OR IGNORE INTO tagg (slug, namn, facett, beskrivning, godkand, aktiv) VALUES "
              "('test-tagg-f9', 'Testtagg F9', 'amne', 'Motivering', 0, 1)")
    c.commit()
    c.close()
    s_idag = BeautifulSoup(client.get("/").text, "html.parser")
    tf = s_idag.select_one("table#taggforslag")
    assert tf and (tf.find("caption") or tf.get("aria-label") or tf.get("aria-labelledby")), tf

    # 2. installningar.html tabeller
    logga_in(client, "SYSADMIN")
    s_inst = BeautifulSoup(client.get("/installningar").text, "html.parser")
    namnlosa_inst = [t for t in s_inst.find_all("table")
                     if not (t.find("caption") or t.get("aria-label") or t.get("aria-labelledby"))]
    assert not namnlosa_inst, f"Namnlösa tabeller på /installningar: {len(namnlosa_inst)}"

    # 3. granskning.html table.fakta
    logga_in(client, "REVISOR")
    s_gr = BeautifulSoup(client.get("/granskning?seed=7&antal=3").text, "html.parser")
    namnlosa_gr = [t for t in s_gr.select("table.fakta")
                   if not (t.find("caption") or t.get("aria-label") or t.get("aria-labelledby"))]
    assert not namnlosa_gr, f"Namnlösa table.fakta på /granskning: {len(namnlosa_gr)}"
