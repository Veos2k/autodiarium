"""Ritverktyget för maskningsrutor hittar sitt formulär (nattestet 2026-10-03).

app.js letar upp formuläret Maska mer från sidbilden med closest(). När handlingarna blev hopfällbara
sektioner (details.handling) slutade det fungera tyst: rutan gick inte att rita.
"""
from pathlib import Path

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, beslut_alla  # noqa: F401

APP_JS = Path(__file__).resolve().parents[1] / "src" / "diarium" / "static" / "app.js"


def test_sidbilden_och_maskningsformularet_ligger_i_samma_handling(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(beslut_alla(client, db), "html.parser")
    figurer = s.select("figure.sidram[data-w]")
    assert figurer, "testdatan ska ha minst en sidbild på /beslut"
    for fig in figurer:
        sektion = fig.find_parent("details", class_="handling")
        assert sektion is not None
        assert sektion.select_one("form.maska-form") is not None
    # Skriptet ska leta upp just den sektionen.
    assert "closest('details.handling" in APP_JS.read_text(encoding="utf-8")
