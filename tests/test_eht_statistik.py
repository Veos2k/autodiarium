"""Statistik för elevhälsan (användaren 2026-10-24): det viktigaste först, bara antal, för EHT och rektorn."""
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader, skapa_elevarende  # noqa: E402,F401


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
    # Ändrat medvetet (användaren 2026-11-02): "När under läsåret" är nu "Nya elevärenden per <Visa per>" (st-period).
    assert [h["id"] for h in s.select("main section.stat-sektion > h2")] == ["st-nu", "st-lag", "st-typ", "st-period", "st-var", "st-klass"]
    kpi = {k.select_one(".kpi-etikett").get_text(): k.select_one(".kpi-tal").get_text() for k in s.select("#st-nu ~ .kpi-rad .kpi-kort")}
    assert int(kpi["Öppna elevärenden"]) >= 1 and int(kpi["Försenade uppgifter"]) >= 1
    rad = {tr.th.get_text(): [td.get_text(strip=True) for td in tr.select("td")] for tr in s.select("table.eht-lag tbody tr")}
    assert rad["Dokumentera vad som hände"][2] == "1", rad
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


def _arende_for(client, db, namn):
    pid = rader(db, "SELECT id FROM person WHERE namn = ? AND typ = 'ELEV'", (namn,))
    r = client.post("/api/arenden", data={"rubrik": "Oro för en elev", "typ": "ELEVHALSA", "person_id": pid}, headers=cid(client))
    assert r.status_code == 200, r.text[:300]
    return pid


def _nya(client, fraga):
    s = BeautifulSoup(client.get("/eht/statistik" + fraga).text, "html.parser")
    kpi = {k.select_one(".kpi-etikett").get_text(): k.select_one(".kpi-tal").get_text() for k in s.select(".kpi-kort")}
    return int(kpi["Nya elevärenden"]), s


def test_urval_pa_arskurs_klass_och_kon_i_kombination(env):
    """Användaren 2026-10-24: urval på klass, kön och årskurs utöver läsår, i olika kombinationer."""
    client, db = env
    logga_in(client, "EHT")
    _arende_for(client, db, "Vera Vaskadotter")   # 7A, flicka
    _arende_for(client, db, "Rasmus Rask")        # 8A, pojke
    _arende_for(client, db, "Selma Sjö")          # 8A, flicka
    alla, s = _nya(client, "")
    assert alla >= 3
    val = {i["name"] + "=" + i["value"] for i in s.select("form.eht-urval input[type=checkbox]")}
    assert {"ak=7", "ak=8", "klass=7A", "klass=8A", "kon=FLICKA", "kon=POJKE"} <= val
    assert _nya(client, "?ak=8")[0] == 2
    assert _nya(client, "?ak=8&kon=FLICKA")[0] == 1, "årskurs 8 och flickor"
    assert _nya(client, "?kon=FLICKA")[0] == 2
    assert _nya(client, "?klass=7A&klass=8A&kon=POJKE")[0] == 1, "flera klasser är eller, kön och klass är och"
    n, s = _nya(client, "?ak=8&kon=FLICKA")
    # Ändrat medvetet (användaren 2026-11-02): länken behåller perioden (skala, fran, till) i stället för läsåren.
    assert "årskurs 8, flickor" in s.select_one(".urval-text").get_text() and s.select_one('.urval-text a[href^="/eht/statistik?skala="]')
    # Ändrat medvetet (användaren 2026-11-04, "Ta bort varningen också"): ett litet urval gav förut varningen
    # "Få ärenden i urvalet" på sidan och i filen. Små tal visas exakt sedan samma dag, och varningen är borttagen.
    assert "Få ärenden" not in s.get_text()
    assert "Få ärenden" not in client.get("/eht/statistik/export?format=csv&ak=8&kon=FLICKA").content.decode("utf-8-sig")
    assert [c["value"] for c in s.select("input[name=klass]")] == ["8A"], "bara klasserna i vald årskurs"
    assert _nya(client, "?kon=OKANT")[0] == alla, "ett okänt val räknas inte"


def test_konet_pa_elevkortet(env):
    client, db = env
    logga_in(client, "EHT")
    pid = rader(db, "SELECT id FROM person WHERE namn = 'Vera Vaskadotter'")
    s = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser")
    assert s.select_one(f'form[hx-post="/api/eht/personer/{pid}/kon"] select[name=kon] option[selected]')["value"] == "FLICKA"
    assert client.post(f"/api/eht/personer/{pid}/kon", data={"kon": "ANNAT"}, headers=cid(client)).status_code == 200
    assert rader(db, "SELECT kon FROM person WHERE id = ?", (pid,)) == "ANNAT"
    assert client.post(f"/api/eht/personer/{pid}/kon", data={"kon": "X"}, headers=cid(client)).status_code == 400
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        assert client.post(f"/api/eht/personer/{pid}/kon", data={"kon": ""}, headers=cid(client)).status_code in (303, 403)
    assert rader(db, "SELECT kon FROM person WHERE id = ?", (pid,)) == "ANNAT"


def test_kon_fran_google_och_infomentor():
    from diarium.skolregister import tolka_kon, _kon_google
    assert _kon_google({"gender": {"type": "female"}}) == "FLICKA" and _kon_google({}) is None
    assert tolka_kon("Pojke") == "POJKE" and tolka_kon("K") == "FLICKA" and tolka_kon("vet ej") is None


def test_visa_per_och_period_som_diariets_statistik(env):
    """Ändrat medvetet (användaren 2026-11-02): "Visa per" och "Från–Till" som diariets statistik, i stället för
    kryssrutor för läsår ("ett eller flera läsår", 2026-10-24, går nu med Visa per Läsår och en längre period)."""
    from datetime import date
    from diarium.eht_statistik import lasar_for
    client, db = env
    logga_in(client, "EHT")
    nu = lasar_for(date.today())
    ett, tva = skapa_elevarende(client, "KRANKNING"), skapa_elevarende(client, "KRANKNING")
    c = sqlite3.connect(db)
    with c:  # ett av ärendena kom in förra läsåret
        c.execute("UPDATE arende SET oppnad_at = ? WHERE id = ?", (f"{nu - 1}-10-01T10:00:00+02:00", ett))
    s = BeautifulSoup(client.get("/eht/statistik").text, "html.parser")
    form = s.select_one("form.eht-urval")
    assert form.select_one("select[name=skala] option[selected]")["value"] == "manad"
    assert form.select_one("input[name=fran]")["value"] == f"{nu}-07-01", "standard: det här läsåret"
    assert not form.select('input[name="lasar"]')
    kpi = {k.select_one(".kpi-etikett").get_text(): k for k in s.select(".kpi-kort")}
    assert kpi["Nya elevärenden"].select_one(".kpi-tal").get_text() == "1"
    # Två läsår, per läsår: en stapel per läsår och en rad per läsår i siffrorna.
    s = BeautifulSoup(client.get(f"/eht/statistik?skala=lasar&fran={nu - 1}-07-01&till={nu + 1}-06-30").text, "html.parser")
    assert s.select_one("#st-period").get_text(strip=True) == "Nya elevärenden per läsår"
    rader_ = {tr.select("td")[0].get_text(): tr.select("td")[-1].get_text() for tr in s.select("#siffror-period tbody tr")}
    assert rader_ == {f"{nu - 1}/{nu}": "1", f"{nu}/{nu + 1}": "1"}, rader_
    kpi = {k.select_one(".kpi-etikett").get_text(): k for k in s.select(".kpi-kort")}
    assert kpi["Nya elevärenden"].select_one(".kpi-tal").get_text() == "2"
    huvud = [th.get_text(" ", strip=True) for th in s.select("#per-sort thead th")]
    assert huvud[:2] == ["Sort", "Perioden"] and huvud[2].startswith("Ett år tidigare")
    assert [a.get_text() for a in s.select(".stat-snabb a")] == ["Det här läsåret", "Förra läsåret", "Senaste 12 månaderna"]
    assert client.get("/eht/statistik?skala=x&fran=nej&till=2026-13-40").status_code == 200, "okända värden räknas inte"
