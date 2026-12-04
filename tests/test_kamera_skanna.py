"""Tester för direkt kameraskanning av handlingar i webbläsaren (KS1–KS5, beslut av användaren 2026-12-04).

Prövar att:
- KS1: varje dokument- och bilduppladdning i alla mallar klassas som skanningsbar, medan rena CSV/Excel- och
  backup-importer utesluts, och att alla mallar med filfält ligger under base.html (app.js).
- KS2: app.js använder getUserMedia (aldrig <input capture>), visar svensk integritetstext utan AI-ord (E3) och
  stänger kameraspår samt tömmer sidbufferten vid stängning.
- KS3: klientens rena JS-funktion byggPdfAvJpeg() skapar en giltig flersidig PDF 1.4 som PyMuPDF öppnar och
  ocr._render_pdf() kan rendera för OCR.
- KS4: skannad flersidig PDF och enskild skannad JPEG laddas upp hela vägen via riktiga HTTP-rutter (/api/skapa och
  /lamna-in/klagomal) och sparas i diariet (T1, T4).
"""
import base64
import glob
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys

import pymupdf
import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_eht_anmal import ANMALAN  # noqa: E402
from test_elevarende_p0 import env as elev_env  # noqa: E402,F401
from test_ui_flows import env, logga_in  # noqa: E402,F401

ROT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_JS = os.path.join(ROT, "src", "diarium", "static", "app.js")
APP_CSS = os.path.join(ROT, "src", "diarium", "static", "app.css")
MALLAR = os.path.join(ROT, "src", "diarium", "templates")
NODE = shutil.which("node")


def _kor_node(skript, stdin_data=None):
    assert NODE, "node måste finnas för att verifiera klient-JS för kameraskanning"
    r = subprocess.run(
        [NODE, "-e", skript],
        input=stdin_data,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert r.returncode == 0, f"node fel ({r.returncode}):\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}"
    return r.stdout


def _hamta_kamera_modul_js():
    """Ladda window.diariumKamera ur app.js i Node utan riktig DOM."""
    return f"""
const fs = require('fs');
const vm = require('vm');
const kod = fs.readFileSync({json.dumps(APP_JS)}, 'utf8');
const m = kod.match(/\\/\\/ KAMERA_SKANNA_START[\\s\\S]*?\\/\\/ KAMERA_SKANNA_SLUT/);
if (!m) {{ console.error('Hittade inte KAMERA_SKANNA_START..SLUT i app.js'); process.exit(2); }}
const ctx = {{
    window: {{}},
    document: {{
        readyState: 'complete',
        addEventListener: () => {{}},
        querySelectorAll: () => [],
        getElementById: () => null,
        body: {{ addEventListener: () => {{}}, appendChild: () => {{}} }},
    }},
    navigator: {{}},
    Uint8Array, ArrayBuffer, DataView, TextEncoder, Blob, File: class File {{}},
    Math, Date, Number, String, Array, Object, RegExp, Error, Promise, setTimeout, clearTimeout,
}};
ctx.globalThis = ctx;
ctx.window = ctx;
vm.runInNewContext(m[0], ctx);
if (!ctx.diariumKamera) {{ console.error('window.diariumKamera saknas'); process.exit(3); }}
const K = ctx.diariumKamera;
"""


def _skapa_jpeg(bredd, hojd, farg):
    """Skapa en äkta baseline RGB-JPEG med PyMuPDF."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, bredd, hojd), False)
    pix.set_rect(pix.irect, farg)
    return pix.tobytes("jpeg")


def test_ks1_ks2_ks5_app_js_och_css_kontrakt():
    """KS1 + KS2 + KS5: giltig JS-syntax, getUserMedia (aldrig capture-attribut), integritetstext, ingen AI-text och CSS."""
    if NODE:
        r = subprocess.run([NODE, "--check", APP_JS], capture_output=True, text=True, timeout=15)
        assert r.returncode == 0, r.stderr

    js = open(APP_JS, encoding="utf-8").read()
    m = re.search(r"// KAMERA_SKANNA_START[\s\S]*?// KAMERA_SKANNA_SLUT", js)
    assert m is not None, "Kameraskannern (KAMERA_SKANNA_START..SLUT) saknas i app.js"
    block = m.group(0)

    # KS2: använder getUserMedia med bakre kamera och playsinline — aldrig <input capture> som kan spara i telefonens galleri.
    assert "getUserMedia" in block
    assert "environment" in block
    assert "playsinline" in block.lower()
    assert ".stop()" in block
    assert "sparas inte på telefonen" in block.lower()
    assert "setAttribute(\"capture\"" not in block and "setAttribute('capture'" not in block
    assert ".capture =" not in block

    # KS5 / E3: ingen fast AI-text i kameraskannerns texter.
    for ai_ord in ("AI-stöd", "fråga AI", "artificiell"):
        assert ai_ord.lower() not in block.lower()

    # CSP: inga blob:-URL:er för förhandsgranskning (img-src 'self' data: gäller).
    assert "createObjectURL" not in block

    css = open(APP_CSS, encoding="utf-8").read()
    assert ".filval-kamera" in css
    assert ".kamera-dialog" in css


def test_ks1_alla_filfalt_i_mallar_klassas_ratt():
    """KS1: samtliga 17 dokument-/bilduppladdningar i mallarna får kameraknapp; bara CSV/Excel och backup-export utesluts."""
    hittade = []
    for sokvag in sorted(glob.glob(os.path.join(MALLAR, "*.html"))):
        namn = os.path.basename(sokvag)
        text = open(sokvag, encoding="utf-8").read()
        soup = BeautifulSoup(text, "html.parser")
        for inp in soup.select('input[type="file"]'):
            fid = inp.get("id") or ""
            accept = inp.get("accept") or ""
            # Jinja-uttrycket {{ accept }} i styrdokument_sida.html motsvarar ".pdf,.docx,.odt,.jpg,.jpeg,.png".
            if "{{ accept }}" in accept:
                accept = ".pdf,.docx,.odt,.jpg,.jpeg,.png"
            hittade.append({"mall": namn, "id": fid, "accept": accept, "multiple": inp.has_attr("multiple")})
        # Varje helsidemall (ej partial _*.html) med filfält måste ärva base.html så app.js laddas.
        if soup.select('input[type="file"]') and not namn.startswith("_"):
            assert 'extends "base.html"' in text or "extends 'base.html'" in text, f"{namn} saknar base.html"

    assert len(hittade) >= 20, f"Förväntade minst 20 filfält i mallarna, hittade {len(hittade)}"

    skript = _hamta_kamera_modul_js() + """
const falt = JSON.parse(fs.readFileSync(0, 'utf8'));
const res = falt.map(f => ({
    mall: f.mall,
    id: f.id,
    kanSkanna: K.kanSkanna({ accept: f.accept, dataset: {} }),
    accepterarPdf: K.accepterarPdf({ accept: f.accept }),
}));
process.stdout.write(JSON.stringify(res));
"""
    ut = json.loads(_kor_node(skript, stdin_data=json.dumps(hittade)))

    ej_skanna_ids = {"infomentor-fil", "skolregister-import-fil", "export-fil"}
    bara_bild_ids = {"varumarke_logga"}

    for rad in ut:
        if rad["id"] in ej_skanna_ids:
            assert rad["kanSkanna"] is False, f"{rad['mall']}#{rad['id']} ska INTE ha kameraknapp"
        else:
            assert rad["kanSkanna"] is True, f"{rad['mall']}#{rad['id']} SKA ha kameraknapp"
            if rad["id"] in bara_bild_ids:
                assert rad["accepterarPdf"] is False, "Logotypfältet tar bara emot bilder, inte PDF"
            else:
                assert rad["accepterarPdf"] is True, f"{rad['mall']}#{rad['id']} ska stödja flersidig PDF"


def test_ks3_flersidig_pdf_byggs_i_js_och_lasbar_for_pymupdf_och_ocr():
    """KS3: byggPdfAvJpeg() i app.js ger en giltig 2-sidig PDF (stående + liggande) som PyMuPDF och ocr._render_pdf() läser."""
    from diarium import ocr

    jpg1 = _skapa_jpeg(600, 800, (245, 240, 230))  # stående
    jpg2 = _skapa_jpeg(900, 600, (230, 240, 245))  # liggande
    indata = [
        {"b64": base64.b64encode(jpg1).decode("ascii"), "w": 600, "h": 800},
        {"b64": base64.b64encode(jpg2).decode("ascii"), "w": 900, "h": 600},
    ]

    skript = _hamta_kamera_modul_js() + """
const sidor = JSON.parse(fs.readFileSync(0, 'utf8')).map(s => ({
    bytes: Uint8Array.from(Buffer.from(s.b64, 'base64')),
    w: s.w,
    h: s.h,
}));
const pdf = K.byggPdfAvJpeg(sidor);
process.stdout.write(Buffer.from(pdf).toString('base64'));
"""
    pdf_b64 = _kor_node(skript, stdin_data=json.dumps(indata))
    pdf_bytes = base64.b64decode(pdf_b64)

    assert pdf_bytes.startswith(b"%PDF-1.4\n")
    assert pdf_bytes.rstrip().endswith(b"%%EOF")

    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        assert doc.page_count == 2
        r0, r1 = doc[0].rect, doc[1].rect
        assert r0.height > r0.width, f"Sida 1 ska vara stående, fick {r0}"
        assert r1.width > r1.height, f"Sida 2 ska vara liggande, fick {r1}"
        for sida in doc:
            pix = sida.get_pixmap(dpi=72)
            assert pix.width > 100 and pix.height > 100

    ocr_sidor = ocr._render_pdf(pdf_bytes)
    assert len(ocr_sidor) == 2 and all(p.startswith(b"\x89PNG") for p in ocr_sidor)


def test_ks4_uppladdning_av_skannad_pdf_och_jpeg_genom_http(env):
    """KS4 (T1, T4): både en 2-sidig PDF från byggPdfAvJpeg() och en enskild skannad JPEG laddas upp genom /api/skapa."""
    client, db = env
    logga_in(client, "ADMIN")
    csrf = client.cookies.get("csrf", "")

    jpg1 = _skapa_jpeg(600, 800, (250, 250, 250))
    jpg2 = _skapa_jpeg(600, 800, (235, 240, 245))
    indata = [
        {"b64": base64.b64encode(jpg1).decode("ascii"), "w": 600, "h": 800},
        {"b64": base64.b64encode(jpg2).decode("ascii"), "w": 600, "h": 800},
    ]
    skript = _hamta_kamera_modul_js() + """
const sidor = JSON.parse(fs.readFileSync(0, 'utf8')).map(s => ({
    bytes: Uint8Array.from(Buffer.from(s.b64, 'base64')),
    w: s.w,
    h: s.h,
}));
process.stdout.write(Buffer.from(K.byggPdfAvJpeg(sidor)).toString('base64'));
"""
    pdf_bytes = base64.b64decode(_kor_node(skript, stdin_data=json.dumps(indata)))

    r = client.post(
        "/api/skapa/filer",
        data={"riktning": "INKOMMEN", "kanal": "BREV"},
        files=[
            ("filer", ("skannat_2026-12-04_094500.pdf", pdf_bytes, "application/pdf")),
            ("filer", ("skannat_2026-12-04_094510.jpg", jpg1, "image/jpeg")),
        ],
        headers={"X-CSRF": csrf},
    )
    assert r.status_code == 200, r.text[:400]

    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    rader = c.execute(
        "SELECT ursprungsnamn, mime FROM fil WHERE ursprungsnamn LIKE 'skannat_2026-12-04_%' AND roll = 'ORIGINAL' ORDER BY id"
    ).fetchall()
    c.close()
    assert [(x["ursprungsnamn"], x["mime"]) for x in rader] == [
        ("skannat_2026-12-04_094500.pdf", "application/pdf"),
        ("skannat_2026-12-04_094510.jpg", "image/jpeg"),
    ]


def test_ks4_foga_in_fil_och_filnamn_i_node():
    """KS4: fogaInFil ersätter på enfilsfält, lägger till på övriga multiple-fält, skickar input+change och skapar rätt filnamn."""
    skript = _hamta_kamera_modul_js() + """
ctx.DataTransfer = class DataTransfer {
    constructor() { this.files = []; this.items = { add: (f) => this.files.push(f) }; }
};
ctx.Event = class Event { constructor(type, opts) { this.type = type; this.bubbles = !!(opts && opts.bubbles); } };

const d = new Date(2026, 11, 4, 9, 5, 7);
const nJpg = K.filnamn('jpg', d);
const nPdf = K.filnamn('pdf', d);
if (nJpg !== 'skannat_2026-12-04_090507.jpg') throw new Error('Fel jpg-namn: ' + nJpg);
if (nPdf !== 'skannat_2026-12-04_090507.pdf') throw new Error('Fel pdf-namn: ' + nPdf);

function gorInp(id, multiple, gamla) {
    const ev = [];
    return { id, multiple, files: gamla.slice(), _ev: ev, dispatchEvent(e) { ev.push(e.type + ':' + e.bubbles); } };
}

// 1) Enfilsfält ersätter tidigare fil.
const enkel = gorInp('ov-fil', false, [{ name: 'gammal.pdf' }]);
K.fogaInFil(enkel, { name: 'ny.jpg' });
if (enkel.files.map(f => f.name).join(',') !== 'ny.jpg') throw new Error('Enfilsfält ska ersätta');
if (enkel._ev.join(',') !== 'input:true,change:true') throw new Error('Saknar input/change: ' + enkel._ev);

// 2) Övrigt multiple-fält (t.ex. #anmal-filer) bevarar tidigare valda filer.
const multi = gorInp('anmal-filer', true, [{ name: 'skarmbild.png' }]);
K.fogaInFil(multi, { name: 'skannat.pdf' });
if (multi.files.map(f => f.name).join(',') !== 'skarmbild.png,skannat.pdf') {
    throw new Error('Multiple-fält ska bevara gamla filer: ' + multi.files.map(f => f.name));
}

// 3) #skapa-filer inuti #slapp skickar enbart den nya filen så Skapas change-lyssnare slår ihop utan dubbletter.
ctx.document.getElementById = (id) => (id === 'slapp' ? { id: 'slapp' } : null);
const skapa = gorInp('skapa-filer', true, [{ name: 'redan_vald.pdf' }]);
K.fogaInFil(skapa, { name: 'ny_skanning.pdf' });
if (skapa.files.map(f => f.name).join(',') !== 'ny_skanning.pdf') {
    throw new Error('Skapa-fält ska lämna över nya filen till Skapas lyssnare');
}
process.stdout.write('OK');
"""
    assert _kor_node(skript) == "OK"


def test_ks4_skannad_bilaga_i_personalingang_klagomal(elev_env, monkeypatch):
    """KS4 (T1, T4): verifierad personal kan skicka in en skannad JPEG-bild direkt via /lamna-in/klagomal."""
    falsk_post(monkeypatch)
    client, db = elev_env
    porten(client, ANMALAN["epost"])

    jpg = _skapa_jpeg(640, 480, (240, 245, 250))
    r = client.post(
        "/lamna-in/klagomal",
        data={
            "mottagare": "SKOLA",
            "omrade": "LOKALER",
            "text": "Skannad bild på trasigt skåp i korridoren vid bildsalen.",
        },
        files=[("filer", ("skannat_2026-12-04_095000.jpg", jpg, "image/jpeg"))],
    )
    assert r.status_code == 200, r.text[:400]
    s = BeautifulSoup(r.text, "html.parser")
    assert s.select_one("#klagomal-nr") is not None

    c = sqlite3.connect(db)
    rad = c.execute(
        "SELECT mime FROM fil WHERE ursprungsnamn = 'skannat_2026-12-04_095000.jpg' AND roll = 'ORIGINAL'"
    ).fetchone()
    c.close()
    assert rad is not None and rad[0] == "image/jpeg"
