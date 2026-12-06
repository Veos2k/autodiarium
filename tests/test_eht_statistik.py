"""Statistik för elevhälsan (användaren 2026-10-24, 2026-11-02, 2026-11-04, granskningen 2026-11-18).

Samlar tidigare separata filer (test_eht_statistik_datum, test_eht_statistik_sma_tal) med 100 % bevarade kontroller."""
import json
import os
import sqlite3
import sys
from datetime import date

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader, skapa_elevarende  # noqa: E402,F401


def _arende_for(client, db, namn):
    pid = rader(db, "SELECT id FROM person WHERE namn = ? AND typ = 'ELEV'", (namn,))
    r = client.post("/api/arenden", data={"rubrik": "Oro för en elev", "typ": "ELEVHALSA", "person_id": pid}, headers=cid(client))
    assert r.status_code == 200, r.text[:300]
    return pid


def _nya(client, fraga):
    s = BeautifulSoup(client.get("/eht/statistik" + fraga).text, "html.parser")
    kpi = {k.select_one(".kpi-etikett").get_text(): k.select_one(".kpi-tal").get_text() for k in s.select(".kpi-kort")}
    return int(kpi["Nya elevärenden"]), s


def _tabell(s, rubrik_id):
    t = s.select_one(f"table[aria-labelledby={rubrik_id}]")
    return {tr.th.get_text(strip=True): tr.td.get_text(strip=True) for tr in t.select("tbody tr") if tr.th}


def test_lasaret_och_kon_tolkning():
    """Enhetstester för läsårsberäkning och könstolkning (Google/InfoMentor)."""
    from diarium.eht_statistik import lasar_for, lasar_text
    from diarium.skolregister import tolka_kon, _kon_google
    assert lasar_for(date(2026, 6, 30)) == 2025 and lasar_for(date(2026, 7, 1)) == 2026 and lasar_text(2026) == "2026/27"
    assert _kon_google({"gender": {"type": "female"}}) == "FLICKA" and _kon_google({}) is None
    assert tolka_kon("Pojke") == "POJKE" and tolka_kon("K") == "FLICKA" and tolka_kon("vet ej") is None


def test_statistiken_viktigast_forst_datumgrans_elevkort_och_roller(env):
    """Översikt, försenade uppgifter, datum före 2000 (2026-11-18), kön på elevkortet och T3 för ADMIN/REVISOR."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE arende_uppgift SET tidsmal_at = date('now', '-1 day') WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,))
    c.close()
    r = client.get("/eht/statistik")
    assert r.status_code == 200
    s = BeautifulSoup(r.text, "html.parser")
    assert [h["id"] for h in s.select("main section.stat-sektion > h2")] == ["st-nu", "st-lag", "st-typ", "st-period", "st-var", "st-klass"]
    kpi = {k.select_one(".kpi-etikett").get_text(): k.select_one(".kpi-tal").get_text() for k in s.select("#st-nu ~ .kpi-rad .kpi-kort")}
    assert int(kpi["Öppna elevärenden"]) >= 1 and int(kpi["Försenade uppgifter"]) >= 1
    rad = {tr.th.get_text(): [td.get_text(strip=True) for td in tr.select("td")] for tr in s.select("table.eht-lag tbody tr")}
    assert rad["Dokumentera vad som hände"][2] == "1", rad
    assert s.select_one('.nav a[href="/eht/statistik"][aria-current="page"]')
    assert "Kränkande behandling" in s.select_one("#st-typ").parent.get_text()

    # Tidigare test_eht_statistik_datum.py: datum före 2000 ger ingen krasch.
    r_tidig = client.get("/eht/statistik?fran=0001-01-01&till=0001-01-05")
    assert r_tidig.status_code == 200 and "<h1" in r_tidig.text
    assert client.get("/eht/statistik/export?format=csv&fran=0001-01-01&till=0001-01-05").status_code == 200

    # Kön på elevkortet.
    pid = rader(db, "SELECT id FROM person WHERE namn = 'Vera Vaskadotter'")
    sp = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser")
    assert sp.select_one(f'form[hx-post="/api/eht/personer/{pid}/kon"] select[name=kon] option[selected]')["value"] == "FLICKA"
    assert client.post(f"/api/eht/personer/{pid}/kon", data={"kon": "ANNAT"}, headers=cid(client)).status_code == 200
    assert rader(db, "SELECT kon FROM person WHERE id = ?", (pid,)) == "ANNAT"
    assert client.post(f"/api/eht/personer/{pid}/kon", data={"kon": "X"}, headers=cid(client)).status_code == 400

    # Behörighet: rektor får se; ADMIN och REVISOR får 303/403 på både statistik och könsändring (T3).
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/eht/statistik").status_code == 200
    assert BeautifulSoup(client.get("/eht").text, "html.parser").select_one('.eht-lankar a[href="/eht/statistik"]')
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        assert client.get("/eht/statistik", follow_redirects=False).status_code in (303, 403), roll
        assert client.post(f"/api/eht/personer/{pid}/kon", data={"kon": ""}, headers=cid(client)).status_code in (303, 403), roll
    assert rader(db, "SELECT kon FROM person WHERE id = ?", (pid,)) == "ANNAT"


def test_urval_och_sma_tal_per_arskurs_klass_och_kon(env):
    """Urval på klass/kön/årskurs samt att små tal (1–4) visas exakt på sidan och i exportfiler (T1, T3)."""
    client, db = env
    logga_in(client, "EHT")
    s0 = BeautifulSoup(client.get("/eht/statistik").text, "html.parser")
    fore = _tabell(s0, "stc-3") if s0.select_one("table[aria-labelledby=stc-3]") else {}
    _arende_for(client, db, "Vera Vaskadotter")   # 7A, flicka
    _arende_for(client, db, "Rasmus Rask")        # 8A, pojke
    _arende_for(client, db, "Selma Sjö")          # 8A, flicka
    alla, s = _nya(client, "")
    assert alla >= 3
    val = {i["name"] + "=" + i["value"] for i in s.select("form.eht-urval input[type=checkbox]")}
    assert {"ak=7", "ak=8", "klass=7A", "klass=8A", "kon=FLICKA", "kon=POJKE"} <= val
    assert _nya(client, "?ak=8")[0] == 2
    assert _nya(client, "?ak=8&kon=FLICKA")[0] == 1
    assert _nya(client, "?kon=FLICKA")[0] == 2
    assert _nya(client, "?klass=7A&klass=8A&kon=POJKE")[0] == 1
    _, s_f = _nya(client, "?ak=8&kon=FLICKA")
    assert "årskurs 8, flickor" in s_f.select_one(".urval-text").get_text() and s_f.select_one('.urval-text a[href^="/eht/statistik?skala="]')
    assert "Få ärenden" not in s_f.get_text()
    assert "Få ärenden" not in client.get("/eht/statistik/export?format=csv&ak=8&kon=FLICKA").content.decode("utf-8-sig")
    assert [c["value"] for c in s_f.select("input[name=klass]")] == ["8A"]
    assert _nya(client, "?kon=OKANT")[0] == alla

    # Små tal visas exakt i tabeller och export (tidigare test_eht_statistik_sma_tal.py).
    for _ in range(4):
        _arende_for(client, db, "Vera Vaskadotter")  # totalt 5 ärenden för 7A / flickor
    s_ex = BeautifulSoup(client.get("/eht/statistik").text, "html.parser")
    klass, kon = _tabell(s_ex, "stc-3"), _tabell(s_ex, "stc-5")
    assert klass["8A"] == str(int(fore.get("8A", "0")) + 2), klass
    assert int(klass["7A"]) >= 5 and kon["Pojkar"].isdigit() and int(kon["Flickor"]) >= 5
    assert "färre än 5" not in s_ex.get_text(" ", strip=True)
    data = json.loads(client.get("/eht/statistik/export?format=json").content)
    tabeller = {t["rubrik"]: {r[0]: r[1] for r in t["rader"]} for d in data["delar"] for t in d["tabeller"]}
    assert str(tabeller["Elevärenden per klass"]["8A"]) == klass["8A"]
    assert str(tabeller["Elevärenden per kön"]["Pojkar"]) == kon["Pojkar"]
    csv_text = client.get("/eht/statistik/export?format=csv").content.decode("utf-8-sig")
    assert f"8A;{klass['8A']}" in csv_text or f"8A,{klass['8A']}" in csv_text
    assert "färre än" not in csv_text
    logga_in(client, "ADMIN")
    assert client.get("/eht/statistik/export?format=json", follow_redirects=False).status_code in (303, 403)


def test_visa_per_och_period_som_diariets_statistik(env):
    from diarium.eht_statistik import lasar_for
    client, db = env
    logga_in(client, "EHT")
    nu = lasar_for(date.today())
    ett, _tva = skapa_elevarende(client, "KRANKNING"), skapa_elevarende(client, "KRANKNING")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE arende SET oppnad_at = ? WHERE id = ?", (f"{nu - 1}-10-01T10:00:00+02:00", ett))
    c.close()
    s = BeautifulSoup(client.get("/eht/statistik").text, "html.parser")
    form = s.select_one("form.eht-urval")
    assert form.select_one("select[name=skala] option[selected]")["value"] == "manad"
    assert form.select_one("input[name=fran]")["value"] == f"{nu}-07-01" and not form.select('input[name="lasar"]')
    kpi = {k.select_one(".kpi-etikett").get_text(): k for k in s.select(".kpi-kort")}
    assert kpi["Nya elevärenden"].select_one(".kpi-tal").get_text() == "1"
    s2 = BeautifulSoup(client.get(f"/eht/statistik?skala=lasar&fran={nu - 1}-07-01&till={nu + 1}-06-30").text, "html.parser")
    assert s2.select_one("#st-period").get_text(strip=True) == "Nya elevärenden per läsår"
    rader_ = {tr.select("td")[0].get_text(): tr.select("td")[-1].get_text() for tr in s2.select("#siffror-period tbody tr")}
    assert rader_ == {f"{nu - 1}/{nu}": "1", f"{nu}/{nu + 1}": "1"}, rader_
    kpi2 = {k.select_one(".kpi-etikett").get_text(): k for k in s2.select(".kpi-kort")}
    assert kpi2["Nya elevärenden"].select_one(".kpi-tal").get_text() == "2"
    huvud = [th.get_text(" ", strip=True) for th in s2.select("#per-sort thead th")]
    assert huvud[:2] == ["Sort", "Perioden"] and huvud[2].startswith("Ett år tidigare")
    assert [a.get_text() for a in s2.select(".stat-snabb a")] == ["Det här läsåret", "Förra läsåret", "Senaste 12 månaderna"]
    assert client.get("/eht/statistik?skala=x&fran=nej&till=2026-13-40").status_code == 200
