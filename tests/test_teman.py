"""Gate (senior): temana i content/teman.json håller WCAG 2.1 AA-kontrast. De flesta har en bild, och bilderna får röra sig lugnt.
Användaren tog bort Kontorsklassiker, Grafit, Hög kontrast och Papper och lade till 26 bildteman (2026-09-30)."""
import json
import re
from pathlib import Path

import diarium

TEMAN = json.loads((Path(diarium.__file__).parent / "content" / "teman.json").read_text(encoding="utf-8"))
FARGER = {"bg", "surface", "surface_2", "text", "muted", "primary", "on_primary", "accent", "border",
          "border_strong", "danger", "warn", "ok", "nav_bg", "nav_text", "focus"}
# (förgrund, bakgrund, minsta kontrast). Text 4.5:1 (1.4.3), gränssnittsdelar och fokus 3:1 (1.4.11).
PAR = [("text", "bg", 4.5), ("text", "surface", 4.5), ("text", "surface_2", 4.5), ("muted", "surface", 4.5),
       ("muted", "surface_2", 4.5), ("primary", "surface", 4.5), ("primary", "surface_2", 4.5),
       ("on_primary", "primary", 4.5), ("danger", "surface", 4.5), ("danger", "surface_2", 4.5),
       ("warn", "surface", 4.5), ("warn", "surface_2", 4.5), ("ok", "surface", 4.5), ("ok", "surface_2", 4.5),
       ("muted", "bg", 4.5), ("primary", "bg", 4.5), ("nav_text", "nav_bg", 4.5),
       ("focus", "surface", 3), ("focus", "bg", 3), ("focus", "surface_2", 3),
       ("border_strong", "surface", 3), ("border_strong", "bg", 3)]


def lum(h):
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def kontrast(a, b):
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def test_unika_teman_och_standard():
    ids = [t["id"] for t in TEMAN["teman"]]
    assert len(ids) == 46 and len(set(ids)) == 46
    assert not {"kontor", "grafit", "hogkontrast", "papper"} & set(ids), "borttagna 2026-09-30"
    assert TEMAN["standard"] in ids
    assert all(re.fullmatch(r"[a-z]+", i) for i in ids)
    assert sum(t["mork"] for t in TEMAN["teman"]) >= 3, "minst tre mörka teman"


def test_varje_tema_ar_komplett():
    for t in TEMAN["teman"]:
        assert set(t["farger"]) == FARGER, t["id"]
        assert all(re.fullmatch(r"#[0-9a-f]{6}", v) for v in t["farger"].values()), t["id"]
        assert t["namn"] and t["beskrivning"] and t["font"] and t["font_rubrik"], t["id"]
        # Inga webbfonter utifrån: servern har ingen utgående trafik.
        assert "url(" not in json.dumps(t), t["id"]


def test_kontrast_aa():
    fel = []
    for t in TEMAN["teman"]:
        f = t["farger"]
        for a, b, minst in PAR:
            k = kontrast(f[a], f[b])
            if k < minst:
                fel.append(f"{t['id']}: {a} på {b} = {k:.2f} < {minst}")
    assert not fel, fel


def test_text_har_hog_kontrast_i_alla_teman():
    """Utan temat Hög kontrast: brödtexten har minst 7:1 (AAA) mot ytan i varje tema."""
    for t in TEMAN["teman"]:
        f = t["farger"]
        assert kontrast(f["text"], f["surface"]) >= 7, t["id"]


BILDER = Path(diarium.__file__).parent / "static" / "teman"


def test_bildteman_har_en_saker_bild():
    """Bilden är en egen SVG utan skript och utan något som hämtas utifrån. Den tonar bort åt vänster och nedåt,
    så att rubriken och texten alltid står på temats bakgrundsfärg."""
    med_bild = [t for t in TEMAN["teman"] if t.get("bild")]
    assert len(med_bild) >= 38 and sum(t["mork"] for t in med_bild) >= 10
    assert TEMAN["standard"] in {t["id"] for t in med_bild}, "standardtemat ska vara ett av de nya"
    for t in med_bild:
        assert re.fullmatch(r"[a-z]+\.svg", t["bild"]), t["id"]
        svg = (BILDER / t["bild"]).read_text(encoding="utf-8")
        assert svg.startswith("<svg") and "<script" not in svg and "href" not in svg and "http:" not in svg.replace(
            "http://www.w3.org/2000/svg", ""), t["id"]
        assert 'mask="url(#mx)"' in svg and 'mask="url(#my)"' in svg, "bilden ska tona bort"
        if "@keyframes" in svg:
            # Rörelse stängs av för den som har valt minskad rörelse (WCAG 2.3.3).
            assert "prefers-reduced-motion" in svg, t["id"]
            assert "@import" not in svg and "url(" not in re.sub(r"url\(#[a-z0-9]+\)", "", svg), t["id"]


def test_minst_sex_bilder_ror_sig():
    rorliga = [t["id"] for t in TEMAN["teman"] if t.get("bild") and "@keyframes" in (BILDER / t["bild"]).read_text(encoding="utf-8")]
    assert len(rorliga) >= 6, rorliga
