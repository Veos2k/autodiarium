"""Lagwikin har samma form som resten av sidan (användaren 2026-10-15): en rubrik i sidhuvudet,
texten i ett kort, ämnena som kort i ett rutnät och hjälpsidorna lika breda som andra sidor."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def test_wikins_sidor_har_samma_form_som_hjalpen(env):
    client, _ = env
    logga_in(client, "ADMIN")
    lista = BeautifulSoup(client.get("/wiki").text, "html.parser")
    assert len(lista.select(".hjalp-sektioner > section.kort")) >= 3
    assert lista.select_one("section.kort form.wikisok")
    sida = BeautifulSoup(client.get("/wiki/osl-4").text, "html.parser")
    assert len(sida.select("h1")) == 1 and "4 kap. OSL" in sida.h1.get_text()
    assert sida.select_one("article.kort.hjalp-innehall") and not sida.select("article h1")
    assert sida.select_one("article footer.wiki-kalla a[href^='https://']")
    sok = BeautifulSoup(client.get("/wiki?q=sekretess").text, "html.parser")
    assert sok.select("section.kort .wiki-traffar li.traff a")


def test_hjalpsidan_ar_lika_bred_som_andra_sidor():
    css = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.css")).read()
    assert ".prosa.hjalp-innehall, .prosa.hjalp-innehall:has(table) { max-width: none; }" in css
