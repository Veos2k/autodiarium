"""Server-side SVG-diagram. Inget JS.

Funktioner returnerar SVG-sträng. Använd CSS-vars för färger på sidan,
eller ange palette=dict för export (verkliga hex-färger).
Texten ärver färgen från sidan (fill="currentColor"), så att den syns i mörka teman.
Alla texter escapas.

X-axeln (användaren 2026-10-25: "svårt att följa vissa grafer när texten på x axeln flyter ihop", "veckor förkortat W
istället för v."): perioder visas kort på svenska (okt, v. 42, K3) med året på en rad under när det byter, och bara så
många etiketter som får plats. Kategorier (processer, sorter) radbryts på två rader och kortas med … (hela texten i
verktygstipset). Flera serier får en förklaring överst.
"""

import hashlib
import math
import re
from html import escape

# Okabe-Ito färgpalett (färgblindvänlig, kontrastanpassad för både ljusa och mörka teman)
OKABE_ITO = [
    "#E69F00",  # aprikos
    "#56B4E9",  # himmelblå
    "#009E73",  # teal
    "#0072B2",  # djupblå
    "#D55E00",  # vermillion
    "#CC79A7",  # purpur
    "#7570B3",  # skifferlila
]
MANADER = ("jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec")
TECKEN = 6.2  # ungefärlig bredd per tecken vid font-size 11 (viewBox-enheter)
FONT = 11


def _nice_ticks(max_val, n=5):
    """Räcka y-ticks med 1-2-5 steg."""
    if max_val == 0:
        return [0]
    step = 1
    while step * n < max_val:
        step *= 10
    while step * n > max_val * 2:
        if step <= 1:
            break
        step //= 10
    if step == 0:
        step = 1
    # Round to 1, 2, or 5
    for f in (1, 2, 5):
        if f * step * n >= max_val:
            step = f * step
            break
    return list(range(0, max_val + step, step))


def _esc(serier, labels, titel):
    return ([(escape(str(n)), v) for n, v in serier], [escape(str(lbl)) for lbl in labels], escape(str(titel)))


def period_kort(lbl):
    """Periodens etikett kort: (text, år eller None). 2026-10 -> (okt, 2026), 2026 v. 42 -> (v. 42, 2026),
    2026 K3 -> (K3, 2026). Allt annat (kategorier, läsår, år) -> (lbl, None)."""
    s = str(lbl)
    m = re.fullmatch(r"(\d{4})-(\d{2})", s)
    if m and 1 <= int(m[2]) <= 12:
        return MANADER[int(m[2]) - 1], m[1]
    m = re.fullmatch(r"(\d{4}) (v\. \d{1,2}|K\d)", s) or re.fullmatch(r"(\d{4})-W(\d{2})", s)
    if m:
        return (m[2] if not m[2].isdigit() else f"v. {int(m[2])}"), m[1]
    return s, None


def _rader(text, bredd):
    """En kategori på högst två rader som får plats i bredd; resten kortas med …"""
    max_t = max(3, int(bredd / TECKEN))
    if len(text) <= max_t:
        return [text]
    ord_, rad1 = text.split(), ""
    while ord_ and len((rad1 + " " + ord_[0]).strip()) <= max_t:
        rad1 = (rad1 + " " + ord_.pop(0)).strip()
    if not rad1:
        return [text[:max_t - 1] + "…"]
    rest = " ".join(ord_)
    return [rad1] + ([rest if len(rest) <= max_t else rest[:max_t - 1] + "…"] if rest else [])


def _x_axel(svg, labels_raw, x_for, slot, y0):
    """Etiketterna under x-axeln. labels_raw: de oescapade etiketterna."""
    korta = [period_kort(lbl) for lbl in labels_raw]
    tid = any(ar for _, ar in korta)
    if tid:
        bredast = max((len(t) for t, _ in korta), default=1) * TECKEN + 10
        steg = max(1, math.ceil(bredast / max(slot, 1)))
        forra_ar = None
        for i, (t, ar) in enumerate(korta):
            if i % steg:
                continue
            x = x_for(i)
            svg.append(f'<text x="{x:.1f}" y="{y0 + 14}" text-anchor="middle" font-size="{FONT}">{escape(t)}</text>')
            if ar and ar != forra_ar:
                svg.append(f'<text x="{x:.1f}" y="{y0 + 28}" text-anchor="middle" font-size="{FONT - 1}" '
                           f'fill-opacity=".65">{escape(ar)}</text>')
                forra_ar = ar
        return
    for i, (t, _) in enumerate(korta):
        rader = _rader(t, slot - 4)
        x = x_for(i)
        rubrik = f"<title>{escape(t)}</title>" if len(rader) > 1 or rader[0] != t else ""
        # Mellanslag mellan raderna: annars blir texten "Utanprocess" när den läses upp eller kopieras (G32).
        tspans = " ".join(f'<tspan x="{x:.1f}" dy="{0 if j == 0 else 13}">{escape(r)}</tspan>' for j, r in enumerate(rader))
        svg.append(f'<text x="{x:.1f}" y="{y0 + 14}" text-anchor="middle" font-size="{FONT}">{rubrik}{tspans}</text>')


def _y_axel(svg, ticks, top, width, margin, plot_h):
    for t in ticks:
        y = margin["top"] + plot_h * (1 - t / top)
        svg.append(f'<line x1="{margin["left"]}" y1="{y:.1f}" x2="{width - margin["right"]}" y2="{y:.1f}" '
                   f'stroke="currentColor" stroke-opacity="{.35 if t == 0 else .12}" stroke-width="1"/>')
        svg.append(f'<text x="{margin["left"] - 8}" y="{y + 4:.1f}" text-anchor="end" font-size="{FONT}" '
                   f'fill-opacity=".75">{t}</text>')


def _forklaring(svg, serier, colors, x0, y):
    """Förklaringen för flera serier: en färgruta och namnet."""
    x = x0
    for j, (namn, _) in enumerate(serier):
        svg.append(f'<rect x="{x}" y="{y - 9}" width="10" height="10" rx="2" fill="{colors[j % len(colors)]}"/>')
        svg.append(f'<text x="{x + 14}" y="{y}" font-size="{FONT}">{namn}</text>')
        x += 14 + len(namn) * TECKEN + 18


def _svg_id(prefix, text):
    return f"{prefix}-{hashlib.sha1(text.encode('utf-8')).hexdigest()[:8]}"


def _ram(width, height, titel, desc):
    klass = "diagram-svg diagram-bred" if width >= 500 else "diagram-svg"
    tid = _svg_id("dia-t", f"{titel}:{desc}")
    did = _svg_id("dia-d", f"{titel}:{desc}")
    return [f'<svg fill="currentColor" viewBox="0 0 {width} {height}" width="100%" role="img" '
            f'aria-labelledby="{tid}" aria-describedby="{did}" class="{klass}">',
            f'<title id="{tid}">{titel}</title>', f'<desc id="{did}">{desc}</desc>']


def _tom(titel, width=600, height=160):
    tid = _svg_id("dia-tom", titel)
    return (f'<svg fill="currentColor" viewBox="0 0 {width} {height}" width="100%" role="img" '
            f'aria-labelledby="{tid}" class="diagram-svg">'
            f'<title id="{tid}">{titel}</title><text x="{width / 2}" y="{height / 2}" text-anchor="middle" font-size="13" '
            f'fill-opacity=".7">{titel}: inga data under perioden</text></svg>')


def stapel(serier, labels, titel, staplad=False, liggande=False, palette=None, rubrik=True, bredd=600):
    """Stapeldiagram.

    serier: list of (namn, [v1, v2, ...])
    labels: [l1, l2, ...] (x-axis labels)
    rubrik=False: ingen rubrik i bilden (sidan har redan en h2).
    bredd: bildens bredd. Ett smalare diagram (halva sidan) får bredd=380, så att texten blir lika stor som i de breda.
    """
    colors = palette or OKABE_ITO
    labels_raw = [str(x) for x in labels]
    serier, labels, titel = _esc(serier, labels, titel)
    if not serier or not labels or not any(any(v) for _, v in serier):
        return _tom(titel, bredd)
    n_labels, n_serier = len(labels), len(serier)
    width, height = bredd, 280 if bredd >= 500 else 240
    over = (24 if rubrik else 0) + (22 if n_serier > 1 else 6)
    margin = {"top": over + 8, "right": 16, "bottom": 40, "left": 44}
    plot_w = width - margin["left"] - margin["right"]
    plot_h = height - margin["top"] - margin["bottom"]
    if staplad:
        max_val = max((sum(s[i] if i < len(s) else 0 for _, s in serier) for i in range(n_labels)), default=0)
    else:
        max_val = max((max(s) for _, s in serier if s), default=0)
    ticks = _nice_ticks(max(max_val, 1))
    top = ticks[-1] or 1
    slot = plot_w / n_labels
    grupp = slot * (0.72 if n_labels > 1 else 0.4)
    # Högst 56 punkter per stapel: i ett brett diagram med få grupper blev staplarna klumpiga (2026-11-03).
    grupp = min(grupp, 56 if staplad else 56 * n_serier)
    bar_w = grupp if staplad else grupp / n_serier

    svg = _ram(width, height, titel, f"{titel}. Stapeldiagram med {n_serier} {'serie' if n_serier == 1 else 'serier'}.")
    if rubrik:
        svg.append(f'<text x="{width / 2}" y="18" text-anchor="middle" font-size="14" font-weight="bold">{titel}</text>')
    if n_serier > 1:
        _forklaring(svg, serier, colors, margin["left"], over - 6 + (0 if not rubrik else 4))
    _y_axel(svg, ticks, top, width, margin, plot_h)
    bas = margin["top"] + plot_h
    for i, lbl in enumerate(labels):
        x0 = margin["left"] + i * slot + (slot - grupp) / 2
        y_acc = bas
        for j, (namn, values) in enumerate(serier):
            v = values[i] if i < len(values) else 0
            if not v:
                continue
            h = plot_h * v / top
            color = colors[j % len(colors)]
            if staplad:
                y_acc -= h
                svg.append(f'<rect x="{x0:.1f}" y="{y_acc:.1f}" width="{bar_w:.1f}" height="{h:.1f}" fill="{color}">'
                           f'<title>{lbl}, {namn}: {v}</title></rect>')
            else:
                bx = x0 + j * bar_w
                svg.append(f'<rect x="{bx + 1:.1f}" y="{bas - h:.1f}" width="{max(bar_w - 2, 1):.1f}" height="{h:.1f}" '
                           f'rx="2" fill="{color}"><title>{lbl}, {namn}: {v}</title></rect>')
    _x_axel(svg, labels_raw, lambda i: margin["left"] + (i + 0.5) * slot, slot, bas)
    svg.append('</svg>')
    return "".join(svg)


def linje(serier, labels, titel, palette=None, rubrik=True, bredd=600):
    """Linjediagram.

    serier: list of (namn, [v1, v2, ...])
    labels: [l1, l2, ...]
    """
    colors = palette or OKABE_ITO
    labels_raw = [str(x) for x in labels]
    serier, labels, titel = _esc(serier, labels, titel)
    if not serier or not labels or not any(any(v) for _, v in serier):
        return _tom(titel, bredd)
    n_labels, n_serier = len(labels), len(serier)
    width, height = bredd, 260 if bredd >= 500 else 230
    over = (24 if rubrik else 0) + (22 if n_serier > 1 else 6)
    margin = {"top": over + 8, "right": 20, "bottom": 40, "left": 44}
    plot_w = width - margin["left"] - margin["right"]
    plot_h = height - margin["top"] - margin["bottom"]
    ticks = _nice_ticks(max(max((max(s) for _, s in serier if s), default=0), 1))
    top = ticks[-1] or 1
    slot = plot_w / max(n_labels, 1)

    def x_for(i):
        return margin["left"] + (i + 0.5) * slot

    svg = _ram(width, height, titel, f"{titel}. Linjediagram.")
    if rubrik:
        svg.append(f'<text x="{width / 2}" y="18" text-anchor="middle" font-size="14" font-weight="bold">{titel}</text>')
    if n_serier > 1:
        _forklaring(svg, serier, colors, margin["left"], over - 6 + (0 if not rubrik else 4))
    _y_axel(svg, ticks, top, width, margin, plot_h)
    for j, (namn, values) in enumerate(serier):
        color = colors[j % len(colors)]
        pts = [(x_for(i), margin["top"] + plot_h * (1 - v / top)) for i, v in enumerate(values)]
        svg.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="none" stroke="{color}" '
                   f'stroke-width="2.5" stroke-linejoin="round"><title>{namn}</title></polyline>')
        for (x, y), v, lbl in zip(pts, values, labels):
            svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{3.5 if v else 2}" fill="{color}"><title>{lbl}, {namn}: {v}'
                       f'</title></circle>')
    _x_axel(svg, labels_raw, x_for, slot, margin["top"] + plot_h)
    svg.append('</svg>')
    return "".join(svg)


def ring(delar, titel, palette=None):
    """Ringdiagram (donut) med förklaring bredvid. Max 6 delar.

    delar: list of (namn, value)
    """
    colors = palette or OKABE_ITO
    alla = [(escape(str(n)), v) for n, v in delar if v]
    titel = escape(str(titel))
    total = sum(v for _, v in alla)
    if not alla or not total:
        return _tom(titel, 480, 120)
    if len(alla) > 6:
        rest = sum(v for _, v in alla[5:])
        delar = alla[:5] + [("Övrigt", rest)]
    else:
        delar = alla
    width, height = 480, 200
    cx, cy, r, inre = 100, 100, 86, 52
    svg = _ram(width, height, titel, f"{titel}. Ringdiagram, totalt {total}.")
    vinkel = 0.0
    for j, (namn, v) in enumerate(delar):
        andel = v / total
        color = colors[j % len(colors)]
        if andel >= 0.9999:
            svg.append(f'<circle cx="{cx}" cy="{cy}" r="{(r + inre) / 2}" fill="none" stroke="{color}" '
                       f'stroke-width="{r - inre}"><title>{namn}: {v} (100 %)</title></circle>')
            break
        a1, a2 = math.radians(vinkel - 90), math.radians(vinkel + andel * 360 - 90)
        stor = 1 if andel > 0.5 else 0
        p = [(cx + r * math.cos(a1), cy + r * math.sin(a1)), (cx + r * math.cos(a2), cy + r * math.sin(a2)),
             (cx + inre * math.cos(a2), cy + inre * math.sin(a2)), (cx + inre * math.cos(a1), cy + inre * math.sin(a1))]
        svg.append(f'<path d="M {p[0][0]:.1f} {p[0][1]:.1f} A {r} {r} 0 {stor} 1 {p[1][0]:.1f} {p[1][1]:.1f} '
                   f'L {p[2][0]:.1f} {p[2][1]:.1f} A {inre} {inre} 0 {stor} 0 {p[3][0]:.1f} {p[3][1]:.1f} Z" '
                   f'fill="{color}" stroke="var(--surface, #fff)" stroke-width="1.5">'
                   f'<title>{namn}: {v} ({andel * 100:.0f} %)</title></path>')
        vinkel += andel * 360
    svg.append(f'<text x="{cx}" y="{cy + 7}" text-anchor="middle" font-size="22" font-weight="bold">{total}</text>')
    svg.append(f'<text x="{cx}" y="{cy + 22}" text-anchor="middle" font-size="10" fill-opacity=".7">totalt</text>')
    y = cy - (len(delar) - 1) * 14
    for j, (namn, v) in enumerate(delar):
        svg.append(f'<rect x="210" y="{y - 10}" width="12" height="12" rx="2" fill="{colors[j % len(colors)]}"/>')
        svg.append(f'<text x="230" y="{y}" font-size="13">{namn}</text>')
        svg.append(f'<text x="{width - 8}" y="{y}" text-anchor="end" font-size="13" font-weight="bold">{v} '
                   f'<tspan font-weight="normal" fill-opacity=".7">({v / total * 100:.0f} %)</tspan></text>')
        y += 28
    svg.append('</svg>')
    return "".join(svg)
