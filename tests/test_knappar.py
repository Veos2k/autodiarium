"""Gate (senior): knapparna följer ett system på hela webbplatsen (beslut 2026-09-27, se app.css "Knappar").

Fylld knapp = huvudsteget, högst en per formulär. Vit (sekundar) = allt annat. Röd (fara) = tar bort, stänger
eller skriver över något. Papperskorg = ta bort en rad i en lista. Kopiera-knappar byter inte text.

Obs: sidkrypningen som kontrollerar knappklasserna på alla sidor (ADMIN, BESLUTSFATTARE, REVISOR) körs i
test_klickbarhet.py::test_alla_lankar_ger_riktiga_sidor_och_alla_falt_har_etikett (SP5) för att slippa dubbla
fullkrypningar av hela webbplatsen."""
import os


def test_knapparnas_js_och_css_regler():
    """Kopiera-knappar ger kvitto utan textbyte, samma hörn för knappar/fält, och grå knappar förblir grå efter htmx."""
    rot = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static")
    js = open(os.path.join(rot, "app.js"), encoding="utf-8").read()
    css = open(os.path.join(rot, "app.css"), encoding="utf-8").read()

    # Kopiera byter inte text och ger kvitto
    i = js.index("[data-kopiera]")
    del_ = js[i:i + 900]
    assert "textContent = 'Kopierat'" not in del_ and "meddela(" in del_

    # Samma hörn för knappar och fält
    assert "--radie-kontroll" in css
    sista = css[css.rindex("--radie-kontroll: "):]
    assert "button, .knapp, input" in sista and "border: 1px solid var(--primary)" in sista

    # Grå knapp förblir grå efter ett htmx-anrop (fel hittat 2026-09-28)
    assert "b.dataset.last = '1'" in js and "htmx:afterRequest', () => setTimeout(lasKnappar" in js
