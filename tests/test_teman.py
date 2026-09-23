"""Gate (senior): de 20 temana i content/teman.json håller WCAG 2.1 AA-kontrast."""
import json
import re
from pathlib import Path

import diarium

TEMAN = json.loads((Path(diarium.__file__).parent / "content" / "teman.json").read_text(encoding="utf-8"))
FARGER = {"bg", "surface", "surface_2", "text", "muted", "primary", "on_primary", "accent", "border",
          "border_strong", "danger", "warn", "ok", "nav_bg", "nav_text", "focus"}
# (förgrund, bakgrund, minsta kontrast). Text 4.5:1 (1.4.3), gränssnittsdelar och fokus 3:1 (1.4.11).
PAR = [("text", "bg", 4.5), ("text", "surface", 4.5), ("text", "surface_2", 4.5), ("muted", "surface", 4.5),
       ("primary", "surface", 4.5), ("on_primary", "primary", 4.5), ("danger", "surface", 4.5),
       ("warn", "surface", 4.5), ("ok", "surface", 4.5), ("nav_text", "nav_bg", 4.5),
       ("focus", "surface", 3), ("border_strong", "surface", 3)]


def lum(h):
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def kontrast(a, b):
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def test_tjugo_unika_teman_och_standard():
    ids = [t["id"] for t in TEMAN["teman"]]
    assert len(ids) == 20 and len(set(ids)) == 20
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


def test_hog_kontrast_ar_aaa():
    f = next(t for t in TEMAN["teman"] if t["id"] == "hogkontrast")["farger"]
    for a, b in (("text", "surface"), ("muted", "surface"), ("primary", "surface"), ("nav_text", "nav_bg")):
        assert kontrast(f[a], f[b]) >= 7, (a, b)
