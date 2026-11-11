"""Två fel användaren såg 2026-11-09: Rubrik-fältet i kalendariet blev en liten ruta, och Välj mapp … i
Styrdokument gjorde ingenting. Via HTTP (AGENTS.md T1), med fel roll (T3)."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_kalendarium_bevarande import _h  # noqa: F401
from test_ui_flows import env, logga_in  # noqa: E402,F401


def test_rubrikfaltet_i_kalendariet_ar_ett_vanligt_textfalt(env):
    """Utan type-attribut träffade fältet ingen av app.css regler, och blev en liten ruta i stället för ett fält."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/kalendarium").text, "html.parser")
    falt = s.select_one("#ny-handelse input#k-titel")
    assert falt, "Rubrik-fältet"
    assert falt.get("type") == "text"
    css = client.get("/static/app.css").text
    assert "input:not([type])" in css, "app.css ska ge fält utan type samma bredd som textfält"


def test_valj_mapp_dialogen_ligger_utanfor_details(env):
    """Välj mapp … i Styrdokument (Diariet och handlingarna) gjorde ingenting (användaren 2026-11-09): dialogen låg
    inuti en stängd <details>, och då får den ingen yta när den öppnas. Den ska ligga direkt på sidan."""
    client, _ = env
    logga_in(client, "SYSADMIN")
    for sida in ("/installningar", "/sakerhetskopia"):
        s = BeautifulSoup(client.get(sida).text, "html.parser")
        dlg = s.select_one("dialog#mappvaljare")
        assert dlg, sida
        assert not dlg.find_parent("details"), f"{sida}: dialogen får inte ligga i en <details>"
        knappar = {b["data-valj-mapp"] for b in s.select("[data-valj-mapp]")}
        assert knappar, sida
        for namn in knappar:
            assert s.select_one(f"input#{namn}"), (sida, namn)
    # Dialogen är bara för systemadminen.
    logga_in(client, "ADMIN")
    assert not BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("dialog#mappvaljare")
