"""Gate (senior): knapparna följer ett system på hela webbplatsen (beslut 2026-09-27, se app.css "Knappar").

Fylld knapp = huvudsteget, högst en per formulär. Vit (sekundar) = allt annat. Röd (fara) = tar bort, stänger
eller skriver över något. Papperskorg = ta bort en rad i en lista. Kopiera-knappar byter inte text."""
import os
import re

import pytest
from bs4 import BeautifulSoup

from test_klickbarhet import kryp
from test_ui_flows import env, logga_in  # noqa: F401

FARLIGA = re.compile(r"^(Ta bort|Stäng av|Stäng länk|Återställ|Rensa samtalet|Logga ut på alla)", re.I)


def _fylld(b):
    klass = b.get("class") or []
    return not ({"sekundar", "fara", "ikonknapp", "tagg", "tagg-ta-bort", "chip"} & set(klass)) and b.get("type") != "button"


@pytest.mark.parametrize("roll", ["ADMIN", "BESLUTSFATTARE"])
def test_hogst_en_fylld_knapp_per_formular_och_roda_for_det_som_tar_bort(env, roll):
    client, _ = env
    logga_in(client, roll)
    fel = []
    for url, html in kryp(client).items():
        if url.startswith(("/wiki", "/hjalp")):
            continue
        soup = BeautifulSoup(html, "html.parser")
        for form in soup.find_all("form"):
            fyllda = [b.get_text(" ", strip=True) for b in form.find_all("button") if _fylld(b)]
            if len(fyllda) > 1:
                fel.append(f"{url}: flera fyllda knappar i ett formulär: {fyllda}")
        for b in soup.find_all(["button", "a"]):
            text = b.get_text(" ", strip=True)
            if FARLIGA.match(text) and not ({"fara", "tabort"} & set(b.get("class") or [])):
                fel.append(f"{url}: {text!r} ska vara röd (fara)")
    assert not fel, "\n".join(fel)


def test_kopiera_byter_inte_text_och_ger_kvitto():
    js = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    i = js.index("[data-kopiera]")
    del_ = js[i:i + 900]
    assert "textContent = 'Kopierat'" not in del_ and "meddela(" in del_


def test_samma_horn_for_knappar_och_falt():
    css = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.css"), encoding="utf-8").read()
    assert "--radie-kontroll" in css
    sista = css[css.rindex("--radie-kontroll: "):]
    assert "button, .knapp, input" in sista and "border: 1px solid var(--primary)" in sista



def test_gra_knapp_forblir_gra_efter_ett_anrop():
    """htmx tar bort disabled från alla knappar efter ett anrop. Knappar som var grå från början ska förbli grå
    (fel hittat 2026-09-28: Lägg i ärendet blev klickbar medan AI-stödet arbetade)."""
    js = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    assert "b.dataset.last = '1'" in js and "htmx:afterRequest', () => setTimeout(lasKnappar" in js
