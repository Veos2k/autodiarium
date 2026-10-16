"""Gate (senior): sajten har en ikon som syns i flikarna (beslut av användaren 2026-09-27).
Ett vitt D på blå-violett botten med en gul gnista (ny logga 2026-10-16), samma bild som märket i menyn."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def test_ikonen_finns_och_visas_utan_inloggning(env):
    client, _ = env
    r = client.get("/favicon.ico")
    assert r.status_code == 200 and r.headers["content-type"] == "image/x-icon" and r.content[:4] == b"\x00\x00\x01\x00"
    for fil, typ in (("favicon.svg", "image/svg+xml"), ("favicon-32.png", "image/png"), ("apple-touch-icon.png", "image/png")):
        r = client.get(f"/static/{fil}")
        assert r.status_code == 200 and r.headers["content-type"].startswith(typ), fil


def test_varje_sida_lankar_till_ikonen(env):
    client, _ = env
    sida = BeautifulSoup(client.get("/inlogg").text, "html.parser")
    assert sida.find("link", rel="icon", href=lambda h: h and "favicon.svg" in h)
    logga_in(client, "SYSADMIN")
    for url in ("/", "/sakerhetskopia", "/installningar", "/hjalp"):
        sida = BeautifulSoup(client.get(url).text, "html.parser")
        assert sida.find("link", rel="icon", href=lambda h: h and "favicon.svg" in h), url
        assert sida.find("link", rel="apple-touch-icon"), url
