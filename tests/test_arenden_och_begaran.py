"""Varje begäran är också ett ärende. Idag och Sök ska säga samma sak med samma ord (beslut av användaren 2026-10-07):
Idag räknar öppna ärenden och öppna begäran var för sig, och fliken Ärenden i Sök visar med knappar vad listan innehåller."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _antal(db, villkor):
    c = sqlite3.connect(db)
    try:
        return c.execute(f"SELECT COUNT(*) FROM arende WHERE {villkor}").fetchone()[0]
    finally:
        c.close()


def test_idag_raknar_arenden_och_begaran_var_for_sig(env):
    client, db = env
    logga_in(client, "ADMIN")
    arenden = _antal(db, "status = 'OPPEN' AND typ = 'ARENDE'")
    begaran = _antal(db, "status = 'OPPEN' AND typ LIKE 'BEGARAN%'")
    assert arenden and begaran
    s = BeautifulSoup(client.get("/", headers={"Accept": "text/html"}).text, "html.parser")
    a = s.select_one('a[href="/sok?visa=arenden&status=OPPEN&typ=arende"]')
    b = s.select_one('a[href="/sok?visa=arenden&status=OPPEN&typ=begaran"]')
    assert a and a.get_text(strip=True).startswith(f"{arenden} ")
    assert b and b.get_text(strip=True).startswith(f"{begaran} ") and "begäran" in b.get_text()
    # Länkarna ger listor med lika många rader som siffran säger.
    for lank, n in ((a["href"], arenden), (b["href"], begaran)):
        sida = BeautifulSoup(client.get(lank, headers={"Accept": "text/html"}).text, "html.parser")
        assert len(sida.select("table.arenden tbody tr")) == n, lank


def test_fliken_arenden_visar_knappar_med_antal_och_rubriken_foljer_valet(env):
    client, db = env
    logga_in(client, "ADMIN")
    alla, arenden = _antal(db, "1"), _antal(db, "typ = 'ARENDE'")
    begaran = alla - arenden
    s = BeautifulSoup(client.get("/sok?visa=arenden", headers={"Accept": "text/html"}).text, "html.parser")
    knappar = {k.get_text(" ", strip=True).rsplit(" ", 1)[0]: int(k.select_one(".antal").get_text()) for k in s.select(".typval a.chip")}
    assert knappar == {"Alla": alla, "Ärenden": arenden, "Begäran": begaran}
    assert s.select_one(".typval a.aktiv").get_text(" ", strip=True).startswith("Alla")
    assert s.select_one("#resultat h2").get_text(strip=True) == f"Alla ärenden ({alla}), varav {begaran} begäran"
    s = BeautifulSoup(client.get("/sok?visa=arenden&typ=begaran", headers={"Accept": "text/html"}).text, "html.parser")
    assert s.select_one("#resultat h2").get_text(strip=True) == f"Alla begäran ({begaran})"
    assert s.select_one('input[type=hidden][name=typ]')["value"] == "begaran", "status och process ska behålla valet"
    s = BeautifulSoup(client.get("/sok?visa=arenden&typ=arende", headers={"Accept": "text/html"}).text, "html.parser")
    assert s.select_one("#resultat h2").get_text(strip=True) == f"{arenden} ärenden"
