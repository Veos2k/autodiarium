"""Statistik för elevhälsan (användaren 2026-10-24): det viktigaste först, bara antal, för EHT och rektorn."""
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import env, logga_in, skapa_elevarende  # noqa: E402,F401


def test_statistiken_viktigast_forst(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    c = sqlite3.connect(db)
    with c:  # en uppgift med tidsmål i går är försenad
        c.execute("UPDATE arende_uppgift SET tidsmal_at = date('now', '-1 day') WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,))
    r = client.get("/eht/statistik")
    assert r.status_code == 200
    s = BeautifulSoup(r.text, "html.parser")
    assert [h["id"] for h in s.select("main section.stat-sektion > h2")] == ["st-nu", "st-lag", "st-typ", "st-manad", "st-var", "st-klass"]
    kpi = {k.select_one(".kpi-etikett").get_text(): k.select_one(".kpi-tal").get_text() for k in s.select("#st-nu ~ .kpi-rad .kpi-kort")}
    assert int(kpi["Öppna elevärenden"]) >= 1 and int(kpi["Försenade uppgifter"]) >= 1
    rad = {tr.th.get_text(): [td.get_text(strip=True) for td in tr.select("td")] for tr in s.select("table.eht-lag tbody tr")}
    assert rad["Informera rektorn eller dokumentera"][2] == "1", rad
    assert s.select_one('.nav a[href="/eht/statistik"][aria-current="page"]')
    assert "Kränkande behandling" in s.select_one("#st-typ").parent.get_text()


def test_bara_eht_och_rektorn(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/eht/statistik").status_code == 200
    assert BeautifulSoup(client.get("/eht").text, "html.parser").select_one('.eht-lankar a[href="/eht/statistik"]')
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        r = client.get("/eht/statistik", follow_redirects=False)
        assert r.status_code in (303, 403), (roll, r.status_code)


def test_lasaret():
    from datetime import date
    from diarium.eht_statistik import lasar_for, lasar_text
    assert lasar_for(date(2026, 6, 30)) == 2025 and lasar_for(date(2026, 7, 1)) == 2026 and lasar_text(2026) == "2026/27"
