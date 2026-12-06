"""Fliken i webbläsaren (G52, beslut av användaren 2026-12-06): ikonen är alltid Autodiariums logga och titeln börjar
alltid med "Autodiarium", följd av sidans namn. Personen letar efter loggan och ordet bland många öppna flikar, så de
får inte bytas mot skolans logga eller namn när skolan har satt dem."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401
from test_varumarke_och_inloggning import _h, _png_bytes


def _flik(client, url):
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code)
    s = BeautifulSoup(r.text, "html.parser")
    ikoner = [l["href"] for l in s.find_all("link", rel=lambda v: v and ("icon" in v or "apple-touch-icon" in v))]
    return s.title.get_text(strip=True), ikoner


def _skolans_logga_och_namn(client):
    logga_in(client, "SYSADMIN")
    r = client.post("/api/installningar/varumarke", data={"varumarke_namn": "Solbacka Friskola"},
                    files={"logga": ("s.png", _png_bytes(), "image/png")}, headers=_h(client))
    assert r.status_code == 200, r.text


def test_fliken_har_autodiariums_logga_och_namn_forst_aven_med_skolans_logga(env):
    client, db = env
    _skolans_logga_och_namn(client)
    c = sqlite3.connect(db)
    aid = c.execute("SELECT MIN(id) FROM arende").fetchone()[0]
    sidor = {"ADMIN": ["/", "/sok", "/begaran/3", f"/arenden/{aid}", "/installningar", "/hjalp"],
             "EHT": ["/eht"], "HUVUDMAN": ["/huvudman"], "REVISOR": ["/logg/verifiera"]}
    for roll, urls in sidor.items():
        logga_in(client, roll)
        for url in urls:
            titel, ikoner = _flik(client, url)
            assert titel.startswith("Autodiarium - "), (roll, url, titel)
            assert "Solbacka" not in titel, (roll, url, titel)
            assert ikoner and all(i.startswith("/static/") for i in ikoner), (roll, url, ikoner)
    logga_in(client, "ADMIN")
    assert _flik(client, "/")[0] == "Autodiarium - Idag"
    # Skolans logga och namn står kvar i sidhuvudet: det är bara fliken som alltid är Autodiarium.
    assert "/varumarke/logga?v=" in client.get("/").text


def test_fliken_pa_sidor_utan_inloggning(env):
    client, _ = env
    _skolans_logga_och_namn(client)
    client.cookies.clear()
    for url in ("/inlogg", "/glomt", "/styrdokument", "/hjalp", "/lamna-in"):
        titel, ikoner = _flik(client, url)
        assert titel.startswith("Autodiarium - ") and "Solbacka" not in titel, (url, titel)
        assert ikoner and all(i.startswith("/static/") for i in ikoner), (url, ikoner)
    assert _flik(client, "/lamna-in")[0] == "Autodiarium - Personalingång"
    assert _flik(client, "/inlogg")[0] == "Autodiarium - Logga in"
