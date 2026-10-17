"""Server-side SVG-diagram. Inget JS.

Funktioner returnerar SVG-sträng. Använd CSS-vars för färger på sidan,
eller ange palette=dict för export (verkliga hex-färger).
Texten ärver färgen från sidan (fill="currentColor"), så att den syns i mörka teman.
Alla texter escapas.
"""

from html import escape

# Okabe-Ito färgpalett (färgblindvänlig)
OKABE_ITO = [
    "#E69F00",  # aprikos
    "#56B4E9",  # himmelblå
    "#009E73",  # teal
    "#F0E442",  # citron
    "#D55E00",  # vermillion
    "#CC79A7",  # purpur
    "#000000",  # svart
]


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


def stapel(serier, labels, titel, staplad=False, liggande=False, palette=None, rubrik=True):
    """Stapeldiagram.

    serier: list of (namn, [v1, v2, ...])
    labels: [l1, l2, ...] (x-axis labels)
    rubrik=False: ingen rubrik i bilden (sidan har redan en h2).
    """
    colors = palette or OKABE_ITO
    serier, labels, titel = _esc(serier, labels, titel)
    if not serier:
        return f'<svg fill="currentColor" viewBox="0 0 600 200"><text x="300" y="100" text-anchor="middle">{titel}: inga data</text></svg>'

    n_labels = len(labels)
    n_serier = len(serier)

    # Dimensions
    width = 600
    height = 300
    margin = {"top": 40, "right": 20, "bottom": 60, "left": 50}
    plot_w = width - margin["left"] - margin["right"]
    plot_h = height - margin["top"] - margin["bottom"]

    # Max value
    if staplad:
        max_val = max((sum(s[i] for _, s in serier) for i in range(n_labels)), default=0) if n_labels > 0 else 0
    else:
        max_val = max((max(s) for _, s in serier if s), default=0) if n_serier > 0 else 0
    if max_val == 0:
        max_val = 1

    ticks = _nice_ticks(max_val)

    # Bar dimensions
    if n_labels == 0:
        return f'<svg fill="currentColor" viewBox="0 0 {width} {height}" width="100%" role="img"><title>{titel}</title><text x="{width/2}" y="150" text-anchor="middle">{titel}: inga data</text></svg>'
    if not staplad:
        bar_w = plot_w / (n_labels * (n_serier + 1))
    else:
        bar_w = plot_w / (n_labels * 1.5)

    svg = [f'<svg fill="currentColor" viewBox="0 0 {width} {height}" width="100%" role="img">']
    svg.append(f'<title>{titel}</title>')
    svg.append(f'<desc>{titel}. Diagram med {n_serier} serier.</desc>')

    # Grid lines
    for t in ticks:
        y = margin["top"] + plot_h * (1 - t / max_val)
        svg.append(f'<line x1="{margin["left"]}" y1="{y}" x2="{width - margin["right"]}" y2="{y}" stroke="#ddd" stroke-width="0.5"/>')
        svg.append(f'<text x="{margin["left"] - 5}" y="{y + 4}" text-anchor="end" font-size="10">{t}</text>')

    # Bars
    for i, lbl in enumerate(labels):
        x = margin["left"] + i * (plot_w / n_labels) + bar_w * 0.2
        if staplad:
            y_acc = plot_h
            for j, (namn, values) in enumerate(serier):
                v = values[i] if i < len(values) else 0
                h = plot_h * v / max_val
                y = margin["top"] + y_acc - h
                color = colors[j % len(colors)]
                svg.append(f'<rect x="{x}" y="{y}" width="{bar_w}" height="{h}" fill="{color}"><title>{namn}: {v}</title></rect>')
                y_acc -= h
        else:
            for j, (namn, values) in enumerate(serier):
                v = values[i] if i < len(values) else 0
                h = plot_h * v / max_val
                y = margin["top"] + plot_h - h
                bx = x + j * (bar_w + 2)
                color = colors[j % len(colors)]
                svg.append(f'<rect x="{bx}" y="{y}" width="{bar_w}" height="{h}" fill="{color}"><title>{namn}: {v}</title></rect>')

    # X-axis labels
    step = max(1, n_labels // 10)  # Skip labels if too many
    for i, lbl in enumerate(labels):
        if i % step == 0:
            x = margin["left"] + i * (plot_w / n_labels) + bar_w
            svg.append(f'<text x="{x}" y="{height - margin["bottom"] + 15}" text-anchor="middle" font-size="10">{lbl}</text>')

    if rubrik:
        svg.append(f'<text x="{width / 2}" y="20" text-anchor="middle" font-size="14" font-weight="bold">{titel}</text>')

    svg.append('</svg>')
    return "".join(svg)


def linje(serier, labels, titel, palette=None, rubrik=True):
    """Linjediagram.

    serier: list of (namn, [v1, v2, ...])
    labels: [l1, l2, ...]
    """
    colors = palette or OKABE_ITO
    serier, labels, titel = _esc(serier, labels, titel)
    if not serier:
        return f'<svg fill="currentColor" viewBox="0 0 600 200"><text x="300" y="100" text-anchor="middle">{titel}: inga data</text></svg>'

    n_labels = len(labels)
    width = 600
    height = 300
    margin = {"top": 40, "right": 20, "bottom": 60, "left": 50}
    plot_w = width - margin["left"] - margin["right"]
    plot_h = height - margin["top"] - margin["bottom"]

    max_val = max((max(s) for _, s in serier if s), default=0) if serier else 0
    if max_val == 0:
        max_val = 1
    ticks = _nice_ticks(max_val)

    svg = [f'<svg fill="currentColor" viewBox="0 0 {width} {height}" width="100%" role="img">']
    svg.append(f'<title>{titel}</title>')
    svg.append(f'<desc>{titel}. Linjediagram.</desc>')

    # Grid
    for t in ticks:
        y = margin["top"] + plot_h * (1 - t / max_val)
        svg.append(f'<line x1="{margin["left"]}" y1="{y}" x2="{width - margin["right"]}" y2="{y}" stroke="#ddd" stroke-width="0.5"/>')
        svg.append(f'<text x="{margin["left"] - 5}" y="{y + 4}" text-anchor="end" font-size="10">{t}</text>')

    # Lines
    for j, (namn, values) in enumerate(serier):
        color = colors[j % len(colors)]
        points = []
        for i, v in enumerate(values):
            x = margin["left"] + i * (plot_w / max(n_labels - 1, 1))
            y = margin["top"] + plot_h * (1 - v / max_val)
            points.append(f"{x},{y}")
        svg.append(f'<polyline points="{" ".join(points)}" fill="none" stroke="{color}" stroke-width="2"><title>{namn}</title></polyline>')
        # Points
        for i, v in enumerate(values):
            x = margin["left"] + i * (plot_w / max(n_labels - 1, 1))
            y = margin["top"] + plot_h * (1 - v / max_val)
            svg.append(f'<circle cx="{x}" cy="{y}" r="3" fill="{color}"><title>{namn}: {v}</title></circle>')

    # X labels
    step = max(1, n_labels // 10)
    for i, lbl in enumerate(labels):
        if i % step == 0:
            x = margin["left"] + i * (plot_w / max(n_labels - 1, 1))
            svg.append(f'<text x="{x}" y="{height - margin["bottom"] + 15}" text-anchor="middle" font-size="10">{lbl}</text>')

    if rubrik:
        svg.append(f'<text x="{width / 2}" y="20" text-anchor="middle" font-size="14" font-weight="bold">{titel}</text>')
    svg.append('</svg>')
    return "".join(svg)


def ring(delar, titel, palette=None):
    """Ringdiagram (donut). Max 6 delar.

    delar: list of (namn, value)
    """
    colors = palette or OKABE_ITO
    delar = [(escape(str(n)), v) for n, v in delar]
    titel = escape(str(titel))
    if not delar:
        return f'<svg fill="currentColor" viewBox="0 0 300 300"><text x="150" y="150" text-anchor="middle">{titel}: inga data</text></svg>'

    delar = delar[:6]  # Max 6
    total = sum(v for _, v in delar)
    if total == 0:
        return f'<svg fill="currentColor" viewBox="0 0 300 300"><text x="150" y="150" text-anchor="middle">0</text></svg>'

    cx, cy, r = 150, 150, 100
    svg = [f'<svg fill="currentColor" viewBox="0 0 300 300" width="100%" role="img">']
    svg.append(f'<title>{titel}</title>')

    import math
    angle = 0
    for j, (namn, v) in enumerate(delar):
        pct = v / total
        sweep = pct * 360
        color = colors[j % len(colors)]

        # Arc
        start_rad = math.radians(angle - 90)
        end_rad = math.radians(angle + sweep - 90)
        x1 = cx + r * math.cos(start_rad)
        y1 = cy + r * math.sin(start_rad)
        x2 = cx + r * math.cos(end_rad)
        y2 = cy + r * math.sin(end_rad)
        large_arc = 1 if sweep > 180 else 0

        svg.append(f'<path d="M {cx} {cy} L {x1} {y1} A {r} {r} 0 {large_arc} 1 {x2} {y2} Z" fill="{color}">'
                   f'<title>{namn}: {v} ({pct * 100:.0f}%)</title></path>')
        angle += sweep

    svg.append(f'<text x="{cx}" y="{cy - 5}" text-anchor="middle" font-size="10">{titel}</text>')
    svg.append(f'<text x="{cx}" y="{cy + 15}" text-anchor="middle" font-size="20">{total}</text>')
    svg.append('</svg>')
    return "".join(svg)
