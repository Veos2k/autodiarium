"""Statistiken som en rapport, för sidan och för Ladda ner (användaren 2026-11-02: "Ladda ner visar bara det första
diagrammet. Den ska visa alla diagram och siffror som finns i den aktuella vyn").

En rapport är en dict: rubrik, period, urval, nyckeltal och delar. Varje del har en rubrik och kan ha en ingress, fakta
(etikett och värde), ett diagram (SVG från diagram.py) och tabeller. /statistik och /eht/statistik bygger rapporten ur
samma siffror som sidan visar, och här blir den en fil: Excel, CSV, PDF, PowerPoint, JSON, SVG eller PNG.
Bara antal och andelar: inga namn (statistiken visar aldrig personuppgifter).
"""
import csv
import io
import json
import re

FORMAT = {  # format: (namn på sidan, MIME-typ)
    "xlsx": ("Excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "csv": ("CSV", "text/csv; charset=utf-8"),
    "pdf": ("PDF", "application/pdf"),
    "pptx": ("PowerPoint", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    "json": ("JSON", "application/json"),
    "svg": ("Diagram (SVG)", "image/svg+xml"),
    "png": ("Diagram (PNG)", "image/png"),
}
SIDAN = ["xlsx", "csv", "pdf", "pptx"]  # länkarna under Ladda ner (Decision #5 / P4-SLIM-07: JSON/SVG/PNG dolda i UI, finns kvar i API)
TEXTFARG = "#1f2937"


def tabell(rubrik, kolumner, rader):
    return {"rubrik": rubrik, "kolumner": [str(k) for k in kolumner],
            "rader": [["" if c is None else c for c in r] for r in rader]}


def del_(rubrik, text=None, diagram=None, tabeller=(), fakta=()):
    return {"rubrik": rubrik, "text": text, "diagram": diagram, "tabeller": [t for t in tabeller if t],
            "fakta": [(str(e), "" if v is None else v) for e, v in fakta]}


def rapport(rubrik, period, urval, nyckeltal, delar):
    """nyckeltal: [(etikett, tal, text)]."""
    return {"rubrik": rubrik, "period": period, "urval": urval,
            "nyckeltal": [(str(e), "" if t is None else t, x or "") for e, t, x in nyckeltal], "delar": list(delar)}


# --- Diagrammen som fasta bilder ------------------------------------------------------------------------------------
def _matt(svg):
    m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg or "")
    return (float(m[1]), float(m[2])) if m else (600.0, 280.0)


def svg_fast(svg):
    """Diagrammet med fast storlek och fast textfärg (på sidan ärver det färgen och bredden)."""
    b, h = _matt(svg)
    svg = svg.replace('width="100%"', f'width="{b:g}" height="{h:g}"', 1)
    return _platt(svg.replace("currentColor", TEXTFARG))


def _platt(svg):
    """MuPDF ritar en <tspan> i en högerställd text ovanpå texten: utan tspan blir det rätt."""
    return re.sub(r"<tspan[^>]*>(.*?)</tspan>", r"\1", svg)


def png(svg, skala=2.0):
    import pymupdf
    doc = pymupdf.open(stream=svg_fast(svg).encode("utf-8"), filetype="svg")
    return doc[0].get_pixmap(matrix=pymupdf.Matrix(skala, skala), alpha=False).tobytes("png")


def alla_diagram_svg(rapp):
    """Alla diagram i en bild, under varandra med sina rubriker."""
    from html import escape
    delar = [d for d in rapp["delar"] if d.get("diagram")]
    bredd = max([_matt(d["diagram"])[0] for d in delar] or [600])
    y, inre = 34, []
    inre.append(f'<text x="0" y="20" font-size="16" font-weight="bold">{escape(rapp["rubrik"])}, {escape(rapp["period"])}</text>')
    for d in delar:
        b, h = _matt(d["diagram"])
        y += 22
        inre.append(f'<text x="0" y="{y}" font-size="13" font-weight="bold">{escape(d["rubrik"])}</text>')
        y += 6
        # En grupp som flyttas ned (MuPDF bryr sig inte om x och y på en inre <svg>).
        kropp = re.sub(r'^\s*<svg[^>]*>', f'<g transform="translate(0 {y:g})">', d["diagram"], count=1)
        kropp = kropp[:kropp.rfind("</svg>")] + "</g>"
        inre.append(kropp)
        y += h + 8
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{bredd:g}" height="{y:g}" viewBox="0 0 {bredd:g} {y:g}" '
            f'fill="{TEXTFARG}" font-family="sans-serif"><rect width="100%" height="100%" fill="#ffffff"/>'
            + _platt("".join(inre).replace("currentColor", TEXTFARG)) + "</svg>")


# --- Formaten ---------------------------------------------------------------------------------------------------------
def till_json(rapp, extra=None):
    ut = {k: v for k, v in rapp.items() if k != "delar"}
    ut["delar"] = [{k: v for k, v in d.items() if k != "diagram"} for d in rapp["delar"]]
    if extra:
        ut.update(extra)
    return json.dumps(ut, ensure_ascii=False, indent=1, default=str).encode("utf-8")


def _rader_ut(rapp):
    """Rapporten som rader (för CSV): rubriker, nyckeltal, fakta och tabeller i sidans ordning."""
    yield [rapp["rubrik"]]
    yield ["Period", rapp["period"]]
    if rapp.get("urval"):
        yield ["Urval", rapp["urval"]]
    yield []
    yield ["Nyckeltal"]
    yield ["Mått", "Värde", "Förklaring"]
    for e, t, x in rapp["nyckeltal"]:
        yield [e, t, x]
    for d in rapp["delar"]:
        yield []
        yield [d["rubrik"]]
        if d.get("text"):
            yield [d["text"]]
        for e, v in d["fakta"]:
            yield [e, v]
        for t in d["tabeller"]:
            if t["rubrik"] and t["rubrik"] != d["rubrik"]:
                yield [t["rubrik"]]
            yield t["kolumner"]
            yield from t["rader"]


def till_csv(rapp):
    from .soklista import csv_cell
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    for r in _rader_ut(rapp):
        w.writerow([csv_cell(c) if isinstance(c, str) else c for c in r])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _bladnamn(namn, sedda):
    n = re.sub(r"[\[\]:*?/\\]", "", namn)[:28].strip() or "Del"
    ut, i = n, 2
    while ut.lower() in sedda:
        ut, i = f"{n[:25]} {i}", i + 1
    sedda.add(ut.lower())
    return ut


def till_xlsx(rapp):
    import xlsxwriter
    buf = io.BytesIO()
    # Text blir aldrig en formel eller länk: en klass eller ett namn kan komma utifrån (säkerhetsgranskningen pass 03).
    wb = xlsxwriter.Workbook(buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    fet = wb.add_format({"bold": True})
    stor = wb.add_format({"bold": True, "font_size": 14})
    huvud = wb.add_format({"bold": True, "bg_color": "#e5e7eb", "border": 1})
    cell = wb.add_format({"border": 1})
    sedda = set()

    def skriv_tabell(ws, rad, t):
        if t["rubrik"]:
            ws.write(rad, 0, t["rubrik"], fet)
            rad += 1
        for j, k in enumerate(t["kolumner"]):
            ws.write(rad, j, k, huvud)
        for r in t["rader"]:
            rad += 1
            for j, c in enumerate(r):
                ws.write(rad, j, c, cell)
        return rad + 2

    ov = wb.add_worksheet(_bladnamn("Översikt", sedda))
    ov.set_column(0, 0, 38)
    ov.set_column(1, 2, 24)
    ov.write(0, 0, rapp["rubrik"], stor)
    ov.write(1, 0, "Period", fet)
    ov.write(1, 1, rapp["period"])
    rad = 2
    if rapp.get("urval"):
        ov.write(2, 0, "Urval", fet)
        ov.write(2, 1, rapp["urval"])
        rad = 3
    rad = skriv_tabell(ov, rad + 1, tabell("Nyckeltal", ["Mått", "Värde", "Förklaring"], rapp["nyckeltal"]))
    ov.write(rad, 0, "Delar (ett blad var)", fet)
    for d in rapp["delar"]:
        rad += 1
        ov.write(rad, 0, d["rubrik"])
    for d in rapp["delar"]:
        ws = wb.add_worksheet(_bladnamn(d["rubrik"], sedda))
        ws.set_column(0, 0, 32)
        ws.set_column(1, 8, 14)
        ws.write(0, 0, d["rubrik"], stor)
        rad = 1
        if d.get("text"):
            ws.write(rad, 0, d["text"])
            rad += 1
        for e, v in d["fakta"]:
            ws.write(rad, 0, e, fet)
            ws.write(rad, 1, v)
            rad += 1
        rad += 1
        bredast = 1
        for t in d["tabeller"]:
            rad = skriv_tabell(ws, rad, t)
            bredast = max(bredast, len(t["kolumner"]))
        if d.get("diagram"):
            ws.insert_image(1, bredast + 1, f"{d['rubrik']}.png",
                            {"image_data": io.BytesIO(png(d["diagram"], 1.5)), "x_scale": 0.67, "y_scale": 0.67})
    wb.close()
    return buf.getvalue()


# PDF:ens inbyggda Helvetica har bara Latin-1. Tecken utöver det ritades som en punkt: "1·5 dec" i stället för
# "1–5 dec" (hugo-V4, G32 i genomgången 2026-12-05).
_LATIN = str.maketrans({"–": "-", "—": "-", "…": "...", "−": "-", "’": "'", "“": '"', "”": '"'})


def _latin(t):
    return str(t).translate(_LATIN)


def till_pdf(rapp):
    import pymupdf
    doc = pymupdf.open()
    B, H = pymupdf.paper_size("a4")
    M = 48
    sida = None
    y = 0

    def ny_sida():
        nonlocal sida, y
        sida = doc.new_page(width=B, height=H)
        y = M

    def plats(h):
        if sida is None or y + h > H - M:
            ny_sida()

    def text(t, storlek=10, fet=False, x=M, bredd=None):
        nonlocal y
        font = "hebo" if fet else "helv"
        bredd = bredd or (B - 2 * M)
        ord_, rad = _latin(t).split(), ""
        rader = []
        for o in ord_:
            prov = (rad + " " + o).strip()
            if pymupdf.get_text_length(prov, fontname=font, fontsize=storlek) > bredd and rad:
                rader.append(rad)
                rad = o
            else:
                rad = prov
        rader.append(rad)
        for r in rader:
            plats(storlek * 1.5)
            sida.insert_text((x, y + storlek), _latin(r), fontname=font, fontsize=storlek)
            y += storlek * 1.45

    def kort(t, bredd, font="helv", storlek=9):
        t = _latin(t)
        while t and pymupdf.get_text_length(t, fontname=font, fontsize=storlek) > bredd - 8:
            t = t[:-4] + "..." if len(t) > 4 else ""
        return t

    def langd(t, font="helv"):
        return pymupdf.get_text_length(_latin(t), fontname=font, fontsize=9)

    def tva_rader(t):
        """Delar en lång kolumnrubrik vid mellanslaget närmast mitten, så att den inte tar plats från kolumnen före."""
        t = str(t)
        mellan = [k for k, ch in enumerate(t) if ch == " "]
        if not mellan:
            return [t]
        k = min(mellan, key=lambda k: abs(k - len(t) / 2))
        return [t[:k], t[k + 1:]]

    def rita_tabell(t):
        nonlocal y
        n = len(t["kolumner"])
        # Bredden efter det längsta i varje kolumn (minst 50 pt). En rubrik som är längre än värdena under den står på
        # två rader. Förut tog de långa periodrubrikerna så mycket plats att etiketten i första kolumnen gick in i
        # värdet bredvid (hugo-V4, G32 i genomgången 2026-12-05).
        huvud, behov = [], []
        for j in range(n):
            data = max([langd(r[j]) for r in t["rader"] if j < len(r)] or [0])
            h_ = [str(t["kolumner"][j])]
            if langd(h_[0], "hebo") > max(data, 80):
                h_ = tva_rader(h_[0])
            huvud.append(h_)
            behov.append(max(50, data, *(langd(x, "hebo") for x in h_)) + 16)
        skala = (B - 2 * M) / sum(behov)
        bredder = [b * skala for b in behov] if skala < 1 else behov[:-1] + [behov[-1] + (B - 2 * M) - sum(behov)]
        xs = [M + sum(bredder[:j]) for j in range(n)]
        if t["rubrik"]:
            text(t["rubrik"], 10, True)
        hrader = max(len(h_) for h_ in huvud)
        plats(15 + 11 * hrader)
        sida.draw_rect(pymupdf.Rect(M, y - 2, B - M, y + 1 + 11 * hrader), color=None, fill=(0.9, 0.91, 0.93))
        for x, b, h_ in zip(xs, bredder, huvud):
            for k, rad in enumerate(h_):
                sida.insert_text((x + 2, y + 9 + 11 * k), kort(rad, b, "hebo"), fontname="hebo", fontsize=9)
        y += 3 + 11 * hrader
        for r in t["rader"]:
            plats(15)
            for x, b, c in zip(xs, bredder, r):
                sida.insert_text((x + 2, y + 9), kort(c, b), fontname="helv", fontsize=9)
            y += 14
        y += 8

    ny_sida()
    text(rapp["rubrik"], 18, True)
    text(f"Period: {rapp['period']}", 10)
    if rapp.get("urval"):
        text(f"Urval: {rapp['urval']}", 10)
    y += 8
    rita_tabell(tabell("Nyckeltal", ["Mått", "Värde", "Förklaring"], rapp["nyckeltal"]))
    for d in rapp["delar"]:
        plats(60)
        y += 6
        text(d["rubrik"], 13, True)
        if d.get("text"):
            text(d["text"], 10)
        for e, v in d["fakta"]:
            text(f"{e}: {v}", 10)
        if d.get("diagram"):
            b, h = _matt(d["diagram"])
            bredd = min(B - 2 * M, b * 0.85)
            hojd = bredd * h / b
            plats(hojd + 6)
            sida.insert_image(pymupdf.Rect(M, y, M + bredd, y + hojd), stream=png(d["diagram"], 2))
            y += hojd + 6
        for t in d["tabeller"]:
            rita_tabell(t)
    return doc.tobytes(garbage=3, deflate=True)


def till_pptx(rapp):
    """PowerPoint i 16:9 med egen design (användaren 2026-11-03: "make the powerpoint export template way better
    looking"): titelbild, nyckeltal som kort, en bild per del med rubrikrad, diagram och tabell sida vid sida,
    tabeller i appens färger och sidfot med sidnummer."""
    from .service import stockholm_now
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Emu, Inches, Pt

    FARG = {"primar": "1D4ED8", "mork": "1E3A8A", "text": "1F2937", "dov": "64748B", "ljus": "EFF6FF",
            "rand": "F8FAFC", "linje": "E2E8F0", "vit": "FFFFFF"}
    rgb = lambda k: RGBColor.from_string(FARG.get(k, k))  # noqa: E731
    B, H = Inches(13.333), Inches(7.5)
    M = Inches(0.6)
    prs = Presentation()
    prs.slide_width, prs.slide_height = B, H
    tom = prs.slide_layouts[6]
    nr = [0]

    def ruta(s, x, y, w, h, farg, form=MSO_SHAPE.RECTANGLE, kant=None):
        r = s.shapes.add_shape(form, x, y, w, h)
        r.fill.solid()
        r.fill.fore_color.rgb = rgb(farg)
        if kant:
            r.line.color.rgb = rgb(kant)
            r.line.width = Pt(0.75)
        else:
            r.line.fill.background()
        r.shadow.inherit = False
        if form == MSO_SHAPE.ROUNDED_RECTANGLE:
            r.adjustments[0] = 0.08
        return r

    def text(s, x, y, w, h, rader, storlek=14, fet=False, farg="text", jus=PP_ALIGN.LEFT, ankare=MSO_ANCHOR.TOP):
        tf = s.shapes.add_textbox(x, y, w, h).text_frame
        tf.word_wrap = True
        tf.vertical_anchor = ankare
        tf.margin_left = tf.margin_right = Inches(0.05)
        for i, rad in enumerate([rader] if isinstance(rader, str) else rader):
            if isinstance(rad, str):
                rad = (rad, storlek, fet, farg)
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = jus
            run = p.add_run()
            run.text = str(rad[0])
            run.font.size, run.font.bold = Pt(rad[1]), rad[2]
            run.font.color.rgb = rgb(rad[3])
            run.font.name = "Calibri"
        return tf

    def bild(rubrik, under=None):
        nr[0] += 1
        s = prs.slides.add_slide(tom)
        ruta(s, 0, 0, Inches(0.18), H, "primar")
        text(s, M, Inches(0.35), B - 2 * M, Inches(0.7), rubrik, 28 if len(rubrik) <= 45 else 22, True, "text",
             ankare=MSO_ANCHOR.MIDDLE)
        if under:
            text(s, M, Inches(1.0), B - 2 * M, Inches(0.4), under, 14, False, "dov")
        ruta(s, M, Inches(1.45), B - 2 * M, Emu(12700), "linje")
        text(s, M, H - Inches(0.5), Inches(9), Inches(0.3), f"{rapp['rubrik']} · {rapp['period']}", 10, False, "dov")
        text(s, B - M - Inches(1), H - Inches(0.5), Inches(1), Inches(0.3), str(nr[0] + 1), 10, False, "dov",
             PP_ALIGN.RIGHT)
        return s

    def tal(c):
        return isinstance(c, (int, float)) or bool(re.fullmatch(r"[\d\s.,–-]+ ?%?", str(c)))

    def tabell_(s, t, x, y, w, rader):
        kol, n = t["kolumner"], len(t["kolumner"])
        hojd = Inches(0.3)
        tb = s.shapes.add_table(len(rader) + 1, n, x, y, w, hojd * (len(rader) + 1)).table
        tb.first_row = True
        forsta = 0.46 if n > 2 else 0.6
        tb.columns[0].width = int(w * forsta)
        for j in range(1, n):
            tb.columns[j].width = int(w * (1 - forsta) / (n - 1))
        for i, rad in enumerate([kol] + rader):
            for j in range(n):
                c = tb.cell(i, j)
                c.text = "" if j >= len(rad) else str(rad[j])
                c.fill.solid()
                c.fill.fore_color.rgb = rgb("primar" if i == 0 else ("rand" if i % 2 == 0 else "vit"))
                c.margin_left = c.margin_right = Inches(0.1)
                c.vertical_anchor = MSO_ANCHOR.MIDDLE
                for p in c.text_frame.paragraphs:
                    p.alignment = PP_ALIGN.RIGHT if j and i and tal(rad[j] if j < len(rad) else "") else PP_ALIGN.LEFT
                    for r in p.runs:
                        r.font.size = Pt(11)
                        r.font.bold = i == 0
                        r.font.name = "Calibri"
                        r.font.color.rgb = rgb("vit" if i == 0 else "text")
        return tb

    def kort(s, poster, y, hojd=Inches(1.55)):
        """Nyckeltal som kort: (etikett, tal, text)."""
        per = min(len(poster), 4) or 1
        gap = Inches(0.25)
        bredd = int((B - 2 * M - gap * (per - 1)) / per)
        for i, (etikett, v, forkl) in enumerate(poster):
            rad, kol = divmod(i, per)
            x, yy = M + kol * (bredd + gap), y + rad * (hojd + gap)
            ruta(s, x, yy, bredd, hojd, "ljus", MSO_SHAPE.ROUNDED_RECTANGLE)
            ruta(s, x, yy + Inches(0.2), Inches(0.07), hojd - Inches(0.4), "primar")
            text(s, x + Inches(0.25), yy + Inches(0.12), bredd - Inches(0.4), hojd - Inches(0.2),
                 [(v, 32 if len(str(v)) < 12 else 20, True, "primar"), (etikett, 14, True, "text"), (forkl, 11, False, "dov")])
        return y + ((len(poster) - 1) // per + 1) * (hojd + gap)

    # Titelbild
    s = prs.slides.add_slide(tom)
    ruta(s, 0, 0, B, H, "mork")
    ruta(s, 0, Inches(5.2), B, Inches(0.12), "primar")
    text(s, Inches(0.9), Inches(2.0), B - Inches(1.8), Inches(1.2), rapp["rubrik"], 44, True, "vit")
    text(s, Inches(0.9), Inches(3.2), B - Inches(1.8), Inches(1.5),
         [(rapp["period"], 20, False, "vit")] + ([(rapp["urval"], 16, False, "BFDBFE")] if rapp.get("urval") else []))
    text(s, Inches(0.9), Inches(5.6), B - Inches(1.8), Inches(0.5),
         f"Autodiarium · skapad {stockholm_now().date().isoformat()} · bara antal, inga namn", 12, False, "BFDBFE")

    # Nyckeltal
    s = bild("Nyckeltal", rapp["period"])
    kort(s, rapp["nyckeltal"], Inches(1.8))

    PER = 15  # tabellrader per bild (en period på ett år per månad är 13)

    def dela(rader):
        """Lika stora delar om högst PER rader: aldrig en bild med en enda rad kvar."""
        n = max(1, -(-len(rader) // PER))
        steg = -(-len(rader) // n) if rader else 1
        return [rader[i:i + steg] for i in range(0, max(len(rader), 1), steg)]
    for d in rapp["delar"]:
        s = bild(d["rubrik"], d.get("text"))
        y = Inches(1.7)
        if d["fakta"]:
            y = kort(s, [(e, v, "") for e, v in d["fakta"]], y, Inches(1.15))
        tabeller = list(d["tabeller"])
        plats = H - Inches(0.7) - y
        tomt = bool(d.get("diagram")) and "inga data" in d["diagram"]
        if tomt:
            text(s, M, y, B - 2 * M, Inches(0.5), "Inga uppgifter under perioden.", 16, False, "dov")
            y += Inches(0.6)
        if d.get("diagram") and not tomt:
            bb, hh = _matt(d["diagram"])
            liten = tabeller and len(tabeller[0]["rader"]) <= PER and len(tabeller[0]["kolumner"]) <= 4
            if bb / hh > 2.6:
                # Ett brett och lågt diagram: hela bredden överst, tabellen under om den får plats.
                bredd = B - 2 * M
                hojd = min(int(plats * 0.6), int(bredd * hh / bb))
                bredd = int(hojd * bb / hh)
                s.shapes.add_picture(io.BytesIO(png(d["diagram"], 2)), M, y, width=bredd, height=hojd)
                kvar = plats - hojd - Inches(0.3)
                if tabeller and (len(tabeller[0]["rader"]) + 1) * Inches(0.3) <= kvar:
                    t = tabeller.pop(0)
                    tabell_(s, t, M, y + hojd + Inches(0.3), B - 2 * M, t["rader"])
            else:
                bredd = Inches(7.6) if liten else B - 2 * M
                hojd = min(plats, int(bredd * hh / bb))
                bredd = int(hojd * bb / hh)
                s.shapes.add_picture(io.BytesIO(png(d["diagram"], 2)), M, y, width=bredd, height=hojd)
                if liten:
                    t = tabeller.pop(0)
                    tabell_(s, t, M + bredd + Inches(0.35), y, B - 2 * M - bredd - Inches(0.35), t["rader"])
        elif tabeller:
            # Utan diagram: upp till två små tabeller bredvid varandra, annars en bred.
            sma = [t for t in tabeller[:2] if len(t["rader"]) <= PER]
            if len(tabeller) >= 2 and len(sma) == 2:
                w = int((B - 2 * M - Inches(0.4)) / 2)
                for i, t in enumerate(sma):
                    x = M + i * (w + Inches(0.4))
                    text(s, x, y, w, Inches(0.4), t["rubrik"], 14, True)
                    tabell_(s, t, x, y + Inches(0.45), w, t["rader"])
                tabeller = tabeller[2:]
            elif len(tabeller[0]["rader"]) <= PER:
                t = tabeller.pop(0)
                if t["rubrik"] and t["rubrik"] != d["rubrik"]:
                    text(s, M, y, B - 2 * M, Inches(0.4), t["rubrik"], 14, True)
                    y += Inches(0.45)
                tabell_(s, t, M, y, B - 2 * M, t["rader"])
        for t in tabeller:
            if tomt and not any(any(c not in (0, "0", "") for c in r[1:]) for r in t["rader"]):
                continue  # bara nollor: texten ovan räcker
            for k, rader in enumerate(dela(t["rader"])):
                s = bild(f"{d['rubrik']}" + (" (forts.)" if k else ""), t["rubrik"] if t["rubrik"] != d["rubrik"] else None)
                tabell_(s, t, M, Inches(1.7), B - 2 * M, rader)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def fil(rapp, format_, extra_json=None):
    """(innehåll, MIME-typ). ValueError för ett okänt format."""
    if format_ not in FORMAT:
        raise ValueError(f"Okänt format: {format_}")
    mime = FORMAT[format_][1]
    if format_ == "json":
        return till_json(rapp, extra_json), mime
    if format_ == "csv":
        return till_csv(rapp), mime
    if format_ == "xlsx":
        return till_xlsx(rapp), mime
    if format_ == "pdf":
        return till_pdf(rapp), mime
    if format_ == "pptx":
        return till_pptx(rapp), mime
    svg = alla_diagram_svg(rapp)
    if format_ == "svg":
        return svg.encode("utf-8"), mime
    import pymupdf
    with pymupdf.open(stream=svg.encode("utf-8"), filetype="svg") as doc:
        return doc[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False).tobytes("png"), mime
