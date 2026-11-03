"""Små tal i elevhälsans statistik (analysen 2026-11-02, 1.2): 1–4 elevärenden i en klass eller för ett kön står som
"färre än 5", på sidan och i filen, så att talen inte pekar ut en elev. Via HTTP (AGENTS.md T1), med fel roll (T3)."""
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


def test_sma_tal_per_klass_och_kon_star_som_farre_an_5(env):
    client, db = env
    logga_in(client, "EHT")
    for _ in range(5):
        _arende_for(client, db, "Vera Vaskadotter")  # 7A, flicka: fem ärenden
    _arende_for(client, db, "Rasmus Rask")           # 8A, pojke: ett ärende
    s = BeautifulSoup(client.get("/eht/statistik").text, "html.parser")
    klass, kon = _tabell(s, "stc-3"), _tabell(s, "stc-5")
    assert klass["8A"] == "färre än 5" and int(klass["7A"]) >= 5, klass
    assert kon["Pojkar"] == "färre än 5" and int(kon["Flickor"]) >= 5, kon
    data = json.loads(client.get("/eht/statistik/export?format=json").content)
    tabeller = {t["rubrik"]: {r[0]: r[1] for r in t["rader"]} for d in data["delar"] for t in d["tabeller"]}
    assert tabeller["Elevärenden per klass"]["8A"] == "färre än 5"
    assert tabeller["Elevärenden per kön"]["Pojkar"] == "färre än 5"
    csv = client.get("/eht/statistik/export?format=csv").content.decode("utf-8-sig")
    assert "8A;färre än 5" in csv or "8A,färre än 5" in csv, csv[-600:]
    logga_in(client, "ADMIN")
    assert client.get("/eht/statistik/export?format=json", follow_redirects=False).status_code in (303, 403)
