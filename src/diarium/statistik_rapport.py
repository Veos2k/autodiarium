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
SIDAN = ["xlsx", "csv", "pdf", "pptx", "json"]  # länkarna under Ladda ner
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
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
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
        ord_, rad = str(t).split(), ""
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
            sida.insert_text((x, y + storlek), r, fontname=font, fontsize=storlek)
            y += storlek * 1.45

    def kort(t, bredd, font="helv", storlek=9):
        t = str(t)
        while t and pymupdf.get_text_length(t, fontname=font, fontsize=storlek) > bredd - 4:
            t = t[:-2] + "…" if len(t) > 2 else ""
        return t

    def rita_tabell(t):
        nonlocal y
        n = len(t["kolumner"])
        # Bredden efter det längsta i varje kolumn (minst 50 pt), så att rubrikerna får plats.
        behov = [max([pymupdf.get_text_length(str(t["kolumner"][j]), fontname="hebo", fontsize=9)]
                     + [pymupdf.get_text_length(str(r[j]), fontname="helv", fontsize=9) for r in t["rader"] if j < len(r)]) + 10
                 for j in range(n)]
        behov = [max(50, b) for b in behov]
        skala = (B - 2 * M) / sum(behov)
        bredder = [b * skala for b in behov] if skala < 1 else behov[:-1] + [behov[-1] + (B - 2 * M) - sum(behov)]
        xs = [M + sum(bredder[:j]) for j in range(n)]
        if t["rubrik"]:
            text(t["rubrik"], 10, True)
        for i, r in enumerate([t["kolumner"]] + t["rader"]):
            plats(15)
            if i == 0:
                sida.draw_rect(pymupdf.Rect(M, y - 2, B - M, y + 12), color=None, fill=(0.9, 0.91, 0.93))
            for x, b, c in zip(xs, bredder, r):
                sida.insert_text((x + 2, y + 9), kort(c, b, "hebo" if i == 0 else "helv"),
                                 fontname="hebo" if i == 0 else "helv", fontsize=9)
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
    from pptx import Presentation
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    tom = prs.slide_layouts[5]  # bara rubrik
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = rapp["rubrik"]
    s.placeholders[1].text = rapp["period"] + (f"\n{rapp['urval']}" if rapp.get("urval") else "")

    def bild(rubrik):
        b = prs.slides.add_slide(tom)
        b.shapes.title.text = rubrik
        b.shapes.title.text_frame.paragraphs[0].font.size = Pt(28)
        return b

    def lagg_tabell(b, kolumner, rader, x, y, bredd):
        t = b.shapes.add_table(len(rader) + 1, len(kolumner), x, y, bredd, Inches(0.3) * (len(rader) + 1)).table
        for j, k in enumerate(kolumner):
            t.cell(0, j).text = str(k)
        for i, r in enumerate(rader, 1):
            for j, c in enumerate(r):
                t.cell(i, j).text = str(c)
        for r in t.rows:
            for c in r.cells:
                for p in c.text_frame.paragraphs:
                    p.font.size = Pt(11)

    b = bild("Nyckeltal")
    lagg_tabell(b, ["Mått", "Värde", "Förklaring"], rapp["nyckeltal"], Inches(0.6), Inches(1.5), Inches(12))
    PER = 14
    for d in rapp["delar"]:
        b = bild(d["rubrik"])
        y = Inches(1.4)
        rader_text = ([d["text"]] if d.get("text") else []) + [f"{e}: {v}" for e, v in d["fakta"]]
        if rader_text:
            tf = b.shapes.add_textbox(Inches(0.6), y, Inches(12), Inches(0.4 * len(rader_text))).text_frame
            tf.word_wrap = True
            for i, r in enumerate(rader_text):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.text = r
                p.font.size = Pt(14)
            y += Inches(0.4 * len(rader_text) + 0.1)
        tabeller = list(d["tabeller"])
        if d.get("diagram"):
            bb, hh = _matt(d["diagram"])
            bredd = Inches(7.2) if tabeller else Inches(10)
            b.shapes.add_picture(io.BytesIO(png(d["diagram"], 2)), Inches(0.6), y, width=bredd)
            # Tabellen bredvid diagrammet om den är liten, annars på egna bilder.
            if tabeller and len(tabeller[0]["rader"]) <= 12 and len(tabeller[0]["kolumner"]) <= 4:
                t = tabeller.pop(0)
                lagg_tabell(b, t["kolumner"], t["rader"], Inches(8.1), y, Inches(4.8))
        elif tabeller and len(tabeller[0]["rader"]) <= PER:
            t = tabeller.pop(0)
            lagg_tabell(b, t["kolumner"], t["rader"], Inches(0.6), y, Inches(12))
        for t in tabeller:
            for i in range(0, max(len(t["rader"]), 1), PER):
                b = bild(t["rubrik"] or d["rubrik"])
                lagg_tabell(b, t["kolumner"], t["rader"][i:i + PER], Inches(0.6), Inches(1.4), Inches(12))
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
    return pymupdf.open(stream=svg.encode("utf-8"), filetype="svg")[0].get_pixmap(
        matrix=pymupdf.Matrix(2, 2), alpha=False).tobytes("png"), mime
