"""Små tal i elevhälsans statistik visas exakt, på sidan och i filen. Via HTTP (AGENTS.md T1), med fel roll (T3).

Ändrat medvetet (användaren 2026-11-04): förut stod 1–4 elevärenden i en klass eller för ett kön som "färre än 5"
(analysen 2026-11-02, 1.2), och testet kontrollerade det. Användaren: risken att knyta en elev till en händelse är
liten, och värdet av att se de exakta talen väger tyngre. Testet kontrollerar nu att talen är exakta överallt."""
import json
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_eht_statistik import _arende_for  # noqa: E402
from test_elevarende_p0 import env, logga_in  # noqa: E402,F401


def _tabell(s, rubrik_id):
    t = s.select_one(f"table[aria-labelledby={rubrik_id}]")
    return {tr.th.get_text(strip=True): tr.td.get_text(strip=True) for tr in t.select("tbody tr") if tr.th}


def test_sma_tal_per_klass_och_kon_visas_exakt(env):
    client, db = env
    logga_in(client, "EHT")
    s0 = BeautifulSoup(client.get("/eht/statistik").text, "html.parser")
    fore = _tabell(s0, "stc-3") if s0.select_one("table[aria-labelledby=stc-3]") else {}
    for _ in range(5):
        _arende_for(client, db, "Vera Vaskadotter")  # 7A, flicka: fem ärenden
    _arende_for(client, db, "Rasmus Rask")           # 8A, pojke: ett ärende
    s = BeautifulSoup(client.get("/eht/statistik").text, "html.parser")
    klass, kon = _tabell(s, "stc-3"), _tabell(s, "stc-5")
    assert klass["8A"] == str(int(fore.get("8A", "0")) + 1), klass
    assert int(klass["7A"]) >= 5, klass
    assert kon["Pojkar"].isdigit() and int(kon["Flickor"]) >= 5, kon
    sida = s.get_text(" ", strip=True)
    assert "färre än 5" not in sida
    data = json.loads(client.get("/eht/statistik/export?format=json").content)
    tabeller = {t["rubrik"]: {r[0]: r[1] for r in t["rader"]} for d in data["delar"] for t in d["tabeller"]}
    assert str(tabeller["Elevärenden per klass"]["8A"]) == klass["8A"]
    assert str(tabeller["Elevärenden per kön"]["Pojkar"]) == kon["Pojkar"]
    csv = client.get("/eht/statistik/export?format=csv").content.decode("utf-8-sig")
    assert f"8A;{klass['8A']}" in csv or f"8A,{klass['8A']}" in csv, csv[-600:]
    assert "färre än" not in csv
    logga_in(client, "ADMIN")
    assert client.get("/eht/statistik/export?format=json", follow_redirects=False).status_code in (303, 403)
