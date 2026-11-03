"""Styrdokumentens sida (användaren 2026-11-03): knapparna under Nästa steg: underskrift står på samma rad med
avstånd, och texten redigeras i markdown-redigeraren i stället för en smal textruta. Via HTTP (AGENTS.md T1)."""
import os
import re

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_styrdokument import _h

APP_JS = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js")


def test_registrera_och_ta_bort_pa_samma_rad_och_ta_bort_fungerar(env):
    client, db = env
    logga_in(client, "ADMIN")
    text = BeautifulSoup(client.get("/installningar/styrdokument/beslut_avgifter").text, "html.parser").select_one("#sd-text").get_text()
    r = client.post("/api/styrdokument/beslut_avgifter/utkast", data={"text": text}, headers=_h(client))
    assert r.status_code == 200, r.text[:200]
    sid = r.json()["id"]
    s = BeautifulSoup(client.get("/installningar/styrdokument/beslut_avgifter").text, "html.parser")
    rad = s.select_one("#underskrift .knapprad.underskrift-knappar")
    knappar = rad.find_all("button")
    assert [b.get_text(strip=True) for b in knappar] == ["Registrera det underskrivna dokumentet", "Ta bort utkastet"]
    bort = s.find("form", id=knappar[1]["form"])
    assert bort and bort["hx-post"] == f"/api/styrdokument/{sid}/ta-bort" and bort.get("hx-confirm")
    assert not bort.find("input"), "filen skickas inte med när utkastet tas bort"
    assert client.post(bort["hx-post"], headers=_h(client)).status_code in (200, 204)
    import sqlite3
    assert sqlite3.connect(db).execute("SELECT status FROM styrdokument WHERE id = ?", (sid,)).fetchone()[0] == "BORTTAGET"
    logga_in(client, "REVISOR")
    assert client.post(f"/api/styrdokument/{sid}/ta-bort", headers=_h(client)).status_code in (403, 404)


def test_texten_redigeras_i_markdown_redigeraren(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar/styrdokument/plan_krankande").text, "html.parser")
    ta = s.select_one("#text textarea#sd-text")
    assert ta.has_attr("data-mkd") and ta["name"] == "text", "textrutan finns kvar som fältet; redigeraren tar över den"
    js = open(APP_JS, encoding="utf-8").read()
    assert 'querySelectorAll("textarea[data-mkd]")' in js and "contentEditable" in js
    # Ikoner och allt i markdown (användaren 2026-11-03): stilar, tecken, listor, citat, kod, avdelare, tabeller, länkar.
    for knapp in ("Rubrik", "Mellanrubrik", "Underrubrik", "Fet", "Kursiv", "Genomstruken", "Kod i texten", "Länk", "Punktlista",
                  "Numrerad lista", "Citat", "Kodblock", "Avdelare", "Tabell", "Ny rad under", "Ta bort kolumnen", "Ångra",
                  "Markdown"):
        assert re.search(r'"%s"' % knapp, js), knapp
    assert "<blockquote>" in js and "<pre><code>" in js and "~~" in js and "data-just" in js
