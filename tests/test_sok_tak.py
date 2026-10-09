"""Långa listor med 10 000–100 000 handlingar (användaren 2026-10-09). Nästa sida laddas av sig själv bara för de
första 200 raderna, sedan med knappen. Högst 500 rader på sidan: sedan ska sökningen bli smalare, eller listan
laddas ner (CSV)."""
from bs4 import BeautifulSoup

from test_sok_lang_lista import _fyll, _rader
from test_ui_flows import env, logga_in  # noqa: F401


def test_tak_for_listan(env):
    client, db = env
    logga_in(client, "ADMIN")
    _fyll(db, antal_h=620, antal_a=0)
    s = BeautifulSoup(client.get("/sok?visade=200").text, "html.parser")
    assert len(_rader(s)) == 200
    knapp = s.select_one("tr.fler-rad button")
    assert "revealed" not in knapp["hx-trigger"], "efter 200 rader laddas inget av sig självt"
    s = BeautifulSoup(client.get("/sok?visade=500").text, "html.parser")
    assert len(_rader(s)) == 500
    stopp = s.select_one("tr.fler-stopp")
    assert stopp and not s.select_one("tr.fler-rad button") and "Lägg till ett ord eller ett filter" in stopp.get_text()
    assert stopp.select_one("a[href^='/sok.csv']")
    # Med en sökning: en ruta överst säger att det är för många.
    s = BeautifulSoup(client.get("/sok?q=Testhandling").text, "html.parser")
    assert s.select_one(".manga-traffar")
