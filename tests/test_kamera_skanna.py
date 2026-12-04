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
    Uint8Array, Uint8ClampedArray, Uint16Array, Int32Array, Float32Array, ArrayBuffer, DataView, TextEncoder, Blob, File: class File {{}},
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


def _punkt_i_quad(px, py, quad):
    """Sant om (px, py) ligger inuti en medurs konvex 4-hörning [(x,y) x 4]."""
    for i in range(4):
        x1, y1 = quad[i]
        x2, y2 = quad[(i + 1) % 4]
        if (x2 - x1) * (py - y1) - (y2 - y1) * (px - x1) < 0:
            return False
    return True


def _syntetiskt_snett_dokument(w=240, h=320):
    """Skapa en realistisk RGBA-bild: snett papper med textrader och skugggradient mot mörkt träbord."""
    horn = [(0.18, 0.14), (0.82, 0.10), (0.88, 0.86), (0.12, 0.90)]
    qpx = [(x * w, y * h) for x, y in horn]
    buf = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            idx = (y * w + x) * 4
            if _punkt_i_quad(x, y, qpx):
                # Ojämn varm belysning / skugga mot nedre högra hörnet.
                skugga = 1.0 - 0.28 * (x / w) - 0.14 * (y / h)
                r = int(246 * skugga)
                g = int(238 * skugga)
                b = int(220 * skugga)
                # Simulerade textrader inuti pappret (får inte lura kantdetekteringen).
                if 0.26 * h < y < 0.74 * h and 0.28 * w < x < 0.72 * w and (y % 12) < 3:
                    r, g, b = 36, 36, 36
            else:
                # Mörkt träbord med lätt ådring.
                adra = ((x * 3 + y) % 11) - 5
                r, g, b = max(0, 78 + adra), max(0, 56 + adra), max(0, 38 + adra)
            buf[idx] = r
            buf[idx + 1] = g
            buf[idx + 2] = b
            buf[idx + 3] = 255
    return bytes(buf), horn


def test_ks6_kantdetektering_hittar_snett_papper_och_ignorerar_tom_yta():
    """KS6: hittaDokumentHorn() hittar alla 4 hörn på ett snett skuggat dokument med text och ger null på jämn yta."""
    w, h = 240, 320
    rgba, sanna_horn = _syntetiskt_snett_dokument(w, h)
    platt = bytes([128, 128, 128, 255] * (w * h))

    skript = _hamta_kamera_modul_js() + """
const indata = JSON.parse(fs.readFileSync(0, 'utf8'));
const docBuf = new Uint8ClampedArray(Buffer.from(indata.doc, 'base64'));
const flatBuf = new Uint8ClampedArray(Buffer.from(indata.flat, 'base64'));
const res = {
    doc: K.hittaDokumentHorn(docBuf, indata.w, indata.h),
    flat: K.hittaDokumentHorn(flatBuf, indata.w, indata.h),
};
process.stdout.write(JSON.stringify(res));
"""
    ut = json.loads(_kor_node(skript, stdin_data=json.dumps({
        "w": w, "h": h,
        "doc": base64.b64encode(rgba).decode("ascii"),
        "flat": base64.b64encode(platt).decode("ascii"),
    })))

    assert ut["flat"] is None, f"Jämn yta ska ge null, fick {ut['flat']}"
    assert ut["doc"] is not None and len(ut["doc"]) == 4, f"Hittade inte dokumenthörn: {ut['doc']}"
    for i, ((sx, sy), hittad) in enumerate(zip(sanna_horn, ut["doc"])):
        avst = ((hittad["x"] - sx) ** 2 + (hittad["y"] - sy) ** 2) ** 0.5
        assert avst <= 0.045, f"Hörn {i} avvek för mycket: sant=({sx:.3f},{sy:.3f}), hittat={hittad}, avst={avst:.3f}"


def test_ks7_perspektivbeskarning_ratar_upp_snett_dokument():
    """KS7: perspektivBeskar() rätar upp en sned 4-hörning exakt utan att träbord läcker in i hörnen."""
    w, h = 240, 320
    horn = [{"x": 0.20, "y": 0.15}, {"x": 0.80, "y": 0.10}, {"x": 0.88, "y": 0.88}, {"x": 0.12, "y": 0.85}]
    # Bygg källbild genom att rita distinkta färgmarkeringar vid tre hörn inuti quad:en.
    qpx = [(p["x"] * w, p["y"] * h) for p in horn]
    buf = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            idx = (y * w + x) * 4
            if _punkt_i_quad(x, y, qpx):
                # Övre vänstra delen röd, övre högra blå, nedre högra grön, resten vitt papper.
                if x < w * 0.42 and y < h * 0.38:
                    r, g, b = 220, 30, 30
                elif x > w * 0.58 and y < h * 0.35:
                    r, g, b = 30, 60, 220
                elif x > w * 0.62 and y > h * 0.65:
                    r, g, b = 30, 170, 50
                else:
                    r, g, b = 245, 245, 245
            else:
                r, g, b = 60, 40, 25
            buf[idx:idx + 4] = bytes((r, g, b, 255))

    skript = _hamta_kamera_modul_js() + """
const inp = JSON.parse(fs.readFileSync(0, 'utf8'));
const src = new Uint8ClampedArray(Buffer.from(inp.src, 'base64'));
const ut = K.perspektivBeskar(src, inp.w, inp.h, inp.horn, 600);
function px(x, y) {
    const i = (y * ut.w + x) * 4;
    return [ut.data[i], ut.data[i + 1], ut.data[i + 2]];
}
process.stdout.write(JSON.stringify({
    w: ut.w,
    h: ut.h,
    tl: px(8, 8),
    tr: px(ut.w - 9, 8),
    br: px(ut.w - 9, ut.h - 9),
    bl: px(8, ut.h - 9),
    mitt: px(Math.floor(ut.w / 2), Math.floor(ut.h / 2)),
}));
"""
    ut = json.loads(_kor_node(skript, stdin_data=json.dumps({
        "w": w, "h": h, "horn": horn, "src": base64.b64encode(bytes(buf)).decode("ascii"),
    })))

    assert ut["h"] > ut["w"] >= 100
    assert ut["tl"][0] > 180 and ut["tl"][1] < 80, f"Övre vänster ska vara röd: {ut['tl']}"
    assert ut["tr"][2] > 180 and ut["tr"][0] < 80, f"Övre höger ska vara blå: {ut['tr']}"
    assert ut["br"][1] > 130 and ut["br"][0] < 80, f"Nedre höger ska vara grön: {ut['br']}"
    assert all(c > 210 for c in ut["bl"]), f"Nedre vänster ska vara vitt papper (ej bord): {ut['bl']}"
    assert all(c > 220 for c in ut["mitt"]), f"Mitten ska vara vitt papper: {ut['mitt']}"


def test_ks8_efterbehandling_tar_bort_skugga_och_bevarar_farg_och_svartvit():
    """KS8: forbattraDokument() jämnar ut kraftig skugga till vitt papper i Dokument/Svartvit och bevarar bläckfärg."""
    w, h = 200, 260
    buf = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            idx = (y * w + x) * 4
            # Kraftig skugga från 235 (övre vänster) ned till 130 (nedre höger) med varm gul ton.
            f = 1.0 - 0.30 * (x / w) - 0.18 * (y / h)
            r, g, b = int(238 * f), int(226 * f), int(198 * f)
            # Mörk textruta i den skuggade nedre högra delen.
            if 150 <= x <= 180 and 195 <= y <= 203:
                r, g, b = 30, 28, 25
            # Blå bläcksignatur i mitten.
            if 85 <= x <= 115 and 120 <= y <= 130:
                r, g, b = 22, 55, 145
            buf[idx:idx + 4] = bytes((r, g, b, 255))

    skript = _hamta_kamera_modul_js() + """
const inp = JSON.parse(fs.readFileSync(0, 'utf8'));
const src = new Uint8ClampedArray(Buffer.from(inp.src, 'base64'));
function prov(data) {
    function px(x, y) { const i = (y * inp.w + x) * 4; return [data[i], data[i+1], data[i+2]]; }
    return { ljust: px(15, 15), skugga: px(175, 240), text: px(165, 199), blatt: px(100, 125) };
}
process.stdout.write(JSON.stringify({
    dok: prov(K.forbattraDokument(src, inp.w, inp.h, 'dokument')),
    sv: prov(K.forbattraDokument(src, inp.w, inp.h, 'svartvit')),
    orig: prov(K.forbattraDokument(src, inp.w, inp.h, 'original')),
}));
"""
    ut = json.loads(_kor_node(skript, stdin_data=json.dumps({
        "w": w, "h": h, "src": base64.b64encode(bytes(buf)).decode("ascii"),
    })))

    # Dokument: både ljus och skuggad pappersyta blir ren vit, text mörk, blå signatur förblir blå.
    assert all(c >= 235 for c in ut["dok"]["ljust"]), f"Ljust papper i Dokument: {ut['dok']['ljust']}"
    assert all(c >= 235 for c in ut["dok"]["skugga"]), f"Skuggat papper i Dokument: {ut['dok']['skugga']}"
    assert max(ut["dok"]["text"]) <= 85, f"Text i skugga ska förbli mörk: {ut['dok']['text']}"
    assert ut["dok"]["blatt"][2] - ut["dok"]["blatt"][0] >= 60, f"Blått bläck ska behålla färg: {ut['dok']['blatt']}"

    # Svartvit: gråskala, rent vitt papper, kolsvart text.
    for nyckel, rgb in ut["sv"].items():
        assert rgb[0] == rgb[1] == rgb[2], f"Svartvit ska vara gråskala ({nyckel}): {rgb}"
    assert ut["sv"]["ljust"][0] >= 240 and ut["sv"]["skugga"][0] >= 240
    assert ut["sv"]["text"][0] <= 35

    # Original: skuggad del behåller sitt lägre ursprungsvärde (< 170).
    assert ut["orig"]["skugga"][0] < 170


def test_ks6_ks7_ks8_ui_och_kontrakt():
    """KS6–KS8: granskningsvy, filterval, hörnjustering, live-overlay och inga externa WASM/CDN-beroenden."""
    js = open(APP_JS, encoding="utf-8").read()
    m = re.search(r"// KAMERA_SKANNA_START[\s\S]*?// KAMERA_SKANNA_SLUT", js)
    assert m is not None
    block = m.group(0)
    for krav in ("hittaDokumentHorn", "perspektivBeskar", "forbattraDokument",
                 "Justera hörn", "Hela bilden", "Dokument", "Svartvit", "Original", "kamera-overlay"):
        assert krav in block, f"Saknar {krav!r} i kameraskannern"
    assert "WebAssembly" not in block
    assert "createObjectURL" not in block

    css = open(APP_CSS, encoding="utf-8").read()
    for sel in (".kamera-overlay", ".kamera-granska", ".kamera-filter", ".kamera-handtag"):
        assert sel in css, f"Saknar CSS-regel {sel}"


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
