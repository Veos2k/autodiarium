"""Varje begäran är också ett ärende. Idag och Sök ska säga samma sak med samma ord (beslut av användaren 2026-10-07):
Idag listar öppna ärenden och öppna begäranden var för sig, och fliken Ärenden i Sök visar med knappar vad listan innehåller."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _antal(db, villkor):
    c = sqlite3.connect(db)
    try:
        return c.execute(f"SELECT COUNT(*) FROM arende WHERE {villkor}").fetchone()[0]
    finally:
        c.close()


def test_idag_pagaende_processer_listar_oppna_begaranden_och_arenden(env):
    """Pågående processer på Idag (användaren 2026-10-07): egna grupper med antal, en rad per öppen begäran och
    ett öppet ärende med länk, och förklaringen i ett eget stycke (stod förut på samma rad som antalen)."""
    client, db = env
    logga_in(client, "ADMIN")
    arenden = _antal(db, "status = 'OPPEN'")  # alla öppna ärenden, också de med typ (2026-10-21)
    c = sqlite3.connect(db)
    begaranden = c.execute("SELECT COUNT(*) FROM begaran WHERE status IN ('NY', 'BESLUTAD')").fetchone()[0]
    c.close()
    assert arenden and begaranden
    s = BeautifulSoup(client.get("/", headers={"Accept": "text/html"}).text, "html.parser")
    sek = s.select_one("#pagaende")
    rubriker = [h.get_text(strip=True) for h in sek.select("h3")]
    assert rubriker == [f"Begäranden ({begaranden})", f"Öppna ärenden ({arenden})"]
    listor = sek.select("ul.pagaende-lista")
    assert len(listor[0].select("li")) == min(begaranden, 10) and len(listor[1].select("li")) == min(arenden, 10)
    assert all(li.select_one("a[href^='/begaran/']") and li.select_one(".fas") for li in listor[0].select("li"))
    assert all(li.select_one("a[href^='/arenden/']") for li in listor[1].select("li"))
    assert "Varje begäran är också ett ärende" in sek.select_one("p.ledtext").get_text()
    # Ordningen: Att göra nu, Pågående processer, sedan Sedan sist.
    ids = [x["id"] for x in s.select("section.kort[id], details.kort[id]")]
    assert ids.index("att-gora") < ids.index("pagaende")
    for lank in ("/sok?visa=arenden&status=OPPEN&typ=arende", "/sok?visa=arenden&status=OPPEN&typ=begaran"):
        assert client.get(lank, headers={"Accept": "text/html"}).status_code == 200


def test_pagaende_processer_hogst_tio_med_visa_alla(env):
    client, db = env
    c = sqlite3.connect(db)
    for i in range(12):
        c.execute("INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) VALUES (?, ?, 'ARENDE', 'OPPEN', ?)",
                  (f"2099-{i:04d}", f"Testärende {i}", f"2026-01-{i + 1:02d}T10:00:00+01:00"))
    c.commit()
    arenden = c.execute("SELECT COUNT(*) FROM arende WHERE status = 'OPPEN'").fetchone()[0]
    c.close()
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/", headers={"Accept": "text/html"}).text, "html.parser")
    listor = s.select("#pagaende ul.pagaende-lista")
    assert len(listor[-1].select("li")) == 10
    visa = s.select_one('#pagaende a[href="/sok?visa=arenden&status=OPPEN"]')
    assert visa and visa.get_text(strip=True) == f"Visa alla {arenden} ärenden"


def test_fliken_arenden_visar_knappar_med_antal_och_rubriken_foljer_valet(env):
    client, db = env
    logga_in(client, "ADMIN")
    alla, arenden = _antal(db, "1"), _antal(db, "typ = 'ARENDE'")
    begaran = alla - arenden
    s = BeautifulSoup(client.get("/sok?visa=arenden", headers={"Accept": "text/html"}).text, "html.parser")
    knappar = {k.get_text(" ", strip=True).rsplit(" ", 1)[0]: int(k.select_one(".antal").get_text()) for k in s.select(".typval a.chip")}
    # Visa typ (användaren 2026-10-09): ärenden utan särskild typ heter Allmän.
    assert knappar == {"Alla": alla, "Allmän": arenden, "Begäran": begaran}
    assert s.select_one(".typval a.aktiv").get_text(" ", strip=True).startswith("Alla")
    assert s.select_one("#resultat h2").get_text(strip=True) == f"Alla ärenden ({alla}), varav {begaran} {'begäran' if begaran == 1 else 'begäranden'}"
    s = BeautifulSoup(client.get("/sok?visa=arenden&typ=begaran", headers={"Accept": "text/html"}).text, "html.parser")
    assert s.select_one("#resultat h2").get_text(strip=True) == f"Alla begäranden ({begaran})"
    assert s.select_one('input[type=hidden][name=typ]')["value"] == "begaran", "status och process ska behålla valet"
    s = BeautifulSoup(client.get("/sok?visa=arenden&typ=arende", headers={"Accept": "text/html"}).text, "html.parser")
    assert s.select_one("#resultat h2").get_text(strip=True) == f"{arenden} ärenden"


def test_idag_oppna_arenden_visar_steg_och_alder(tmp_path, monkeypatch):
    """Öppna ärenden har steget (Samla och besluta), antal handlingar och hur länge de varit öppna (2026-10-15)."""
    from diarium.idag import _dagar_sedan
    from datetime import datetime
    from zoneinfo import ZoneInfo
    nu = datetime(2026, 10, 15, 12, tzinfo=ZoneInfo("Europe/Stockholm"))
    assert _dagar_sedan("2026-10-15T08:00:00+02:00", nu) == 0
    assert _dagar_sedan("2026-10-12T23:30:00Z", nu) == 2
    assert _dagar_sedan("trams", nu) is None


def test_typiserat_elevarende_syns_pa_idag(env):
    """Ett ärende med egen typ (KRANKNING) hör hemma under Allt som pågår. Snyts det därifrån finns det
    inte i någons medvetande (plan: docs/plan/2026-10-21_elevarende.md, P0.1)."""
    client, db = env
    c = sqlite3.connect(db)
    c.execute("INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) VALUES (?, ?, 'KRANKNING', 'OPPEN', ?)",
              ("2099-0099", "Kränkning i korridoren", "2099-01-05T10:00:00+01:00"))
    c.commit()
    aid = c.execute("SELECT id FROM arende WHERE arende_nr = '2099-0099'").fetchone()[0]
    c.close()
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/", headers={"Accept": "text/html"}).text, "html.parser")
    rad = s.select_one(f'#pagaende a[href="/arenden/{aid}"]')
    assert rad and "Kränkning i korridoren" in rad.get_text()
