"""G53 (beslut av användaren 2026-12-06): låset som håller Fråga AI öppen, och i-knappen som visar beskrivningen.
Allt via HTTP (AGENTS.md T1), också det som inte ska hända (T3): en utloggad får ingen chatt, och låset finns bara i
den inloggades chatt."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

ROT = os.path.join(os.path.dirname(__file__), "..", "src", "diarium")


def _sida(client, vag="/"):
    return BeautifulSoup(client.get(vag).text, "html.parser")


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def test_laset_sparas_pa_servern_och_oppnar_chatten_nasta_gang(env):
    client, _ = env
    logga_in(client, "ADMIN")
    chatt = _sida(client).select_one("details#chatt")
    assert chatt.select_one("button#chatt-las") and chatt.select_one("button#chatt-om-knapp")
    assert not chatt.select_one("button#chatt-las[aria-pressed='true']")
    assert "chatt-last" not in chatt["class"] and not chatt.has_attr("open")
    r = client.post("/api/konto/oppna-delar", data={"nyckel": "chatt-las", "oppen": "1"}, headers=_csrf(client))
    assert r.status_code == 204
    s = _sida(client)
    chatt = s.select_one("details#chatt")
    assert "chatt-last" in chatt["class"] and chatt.has_attr("open")
    assert chatt.select_one("button#chatt-las")["aria-pressed"] == "true"
    # Låset gäller varje sida, inte bara startsidan.
    chatt = _sida(client, "/mitt-konto").select_one("details#chatt")
    assert "chatt-last" in chatt["class"] and chatt.has_attr("open")
    client.post("/api/konto/oppna-delar", data={"nyckel": "chatt-las", "oppen": "0"}, headers=_csrf(client))
    chatt = _sida(client).select_one("details#chatt")
    assert "chatt-last" not in chatt["class"]
    assert chatt.select_one("button#chatt-las")["aria-pressed"] == "false"


def test_utloggad_och_publik_sida_har_ingen_chatt_att_lasa(env):
    client, _ = env
    for vag in ("/oppet", "/hjalp", "/wiki/skollagen-5"):
        assert _sida(client, vag).select_one("details#chatt") is None, vag
    r = client.post("/api/konto/oppna-delar", data={"nyckel": "chatt-las", "oppen": "1"})
    assert r.status_code == 401


def test_beskrivningen_ligger_i_en_ruta_och_rensa_finns_i_bada_chattarna(env):
    """G53: beskrivningen tar inte längre plats överst i chatten; den ligger i en popover som i-knappen öppnar.
    Rensa-knappen finns i både diariets chatt och Personalingångens (G54)."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client)
    chatt = s.select_one("details#chatt")
    ruta = chatt.select_one("#chatt-om[popover]")
    assert ruta and ruta.select_one("p.chatt-info") and "popovertarget=\"chatt-om\"" in str(
        chatt.select_one("button#chatt-om-knapp"))
    assert not chatt.select_one(".chatt-inre > p.chatt-info"), "ingen beskrivning överst längre"
    assert chatt.select_one("#chatt-rensa")
    tpl = open(os.path.join(ROT, "templates", "_chatt.html"), encoding="utf-8").read()
    assert tpl.count('id="chatt-rensa"') == 2, "Rensa finns i både fråge- och statusläget"
    js = open(os.path.join(ROT, "static", "app.js"), encoding="utf-8").read()
    # Låst chatt fälls inte ihop av misstag (summary, Escape, G51:s ihopfällning eller synk av öppet/stängt).
    k = js.index("const lasKnapp = document.getElementById('chatt-las')")
    block = js[k:k + 2200]
    assert "synkLas" in block and "chatt-last" in block and "/api/konto/oppna-delar" in block
    assert "if (chattEl.open === oppen || (!oppen && arLast())) return;" in js
    assert "if (!chattEl.open && arLast()) { chattEl.dataset.tyst = '1'; chattEl.open = true; return; }" in js
