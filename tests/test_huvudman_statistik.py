"""Statistik för styrelsen (docs/plan/2026-11-15_styrelsens_statistik.md, ST1–ST8, användaren 2026-11-15).
Via HTTP (AGENTS.md T1): ett klagomål som registratorn tar emot och kvitterar syns i styrelsens siffror. Fel roll (T3),
och det användaren ser (T4)."""
import io
import json
import os
import sqlite3
import sys
from datetime import date

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("klagomal_ai")

SIDA = "/huvudman/statistik"


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _sida(client, qs=""):
    r = client.get(SIDA + qs)
    assert r.status_code == 200, r.text[:300]
    return BeautifulSoup(r.text, "html.parser")


def _kpi(s, etikett):
    for k in s.select(".kpi-kort"):
        if k.select_one(".kpi-etikett").get_text(strip=True) == etikett:
            return k.select_one(".kpi-tal").get_text(strip=True)
    raise AssertionError(f"inget nyckeltal {etikett}: {[x.get_text(' ', strip=True) for x in s.select('.kpi-kort')]}")


def _rad(s, tabell_id, rubrik):
    for tr in s.select(f"#{tabell_id} tbody tr"):
        if tr.th and tr.th.get_text(strip=True) == rubrik:
            return [td.get_text(" ", strip=True) for td in tr.find_all("td")]
    raise AssertionError(f"ingen rad {rubrik} i #{tabell_id}")


def test_styrelsen_har_statistik_i_menyn_och_alla_delar(env):
    """ST1, ST5: styrelsen når sidan från menyn, och sidan har delarna i ordning, det viktigaste först."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    meny = BeautifulSoup(client.get("/huvudman").text, "html.parser").select_one('nav[aria-label="Huvudmeny"]')
    assert meny.find("a", href=SIDA, string="Statistik"), meny
    s = _sida(client)
    assert s.select_one(f'nav[aria-label="Huvudmeny"] a[href="{SIDA}"][aria-current="page"]')
    assert s.h1.get_text(strip=True) == "Statistik för styrelsen"
    ids = [x["id"] for x in s.select("section.stat-sektion")]
    assert ids == ["st-sammanfattning", "st-gora", "st-anmalan", "st-krankning", "st-klagomal", "st-handlingar",
                   "st-diariet"], ids
    # ST3: sammanfattningen är meningar.
    meningar = [li.get_text(" ", strip=True) for li in s.select("#st-sammanfattning li")]
    assert meningar and all(m.endswith(".") for m in meningar), meningar
    assert any("kränkande behandling" in m for m in meningar)


def test_en_anmalan_via_sidorna_syns_och_siffrorna_stammer(env):
    """T1, T4: elevhälsan dokumenterar en kränkning, rektorn anmäler den till huvudmannen och styrelsen begär en
    redovisning. Styrelsens siffror räknar anmälan och begäran, och antalet är det som står i diariet."""
    from test_eht import byt
    from test_huvudman_ansvar import anmalt_arende, begar
    client, db = env
    logga_in(client, "HUVUDMAN")
    qs = f"?fran=2020-01-01&till={date.today().isoformat()}&skala=ar"
    fore = _sida(client, qs)
    n0 = int(_kpi(fore, "Anmälningar om kränkande behandling"))
    r0 = int(_rad(fore, "anmalan-redovisning", "Rektorns redovisningar")[3])
    _aid, rid = anmalt_arende(client, db)
    byt(client, "HUVUDMAN")
    assert begar(client, rid).status_code == 200
    s = _sida(client, qs)
    c = sqlite3.connect(db)
    n = c.execute("SELECT COUNT(*) FROM huvudman_anmalan WHERE sort = 'KRANKNING'").fetchone()[0]
    larm = c.execute("SELECT COUNT(*) FROM huvudman_anmalan WHERE sort = 'LARM'").fetchone()[0]
    c.close()
    assert n == n0 + 1
    assert _kpi(s, "Anmälningar om kränkande behandling") == str(n)
    assert _rad(s, "anmalan-sort", "Kränkande behandling")[0] == str(n)
    assert _rad(s, "anmalan-sort", "Larm")[0] == str(larm)
    # Begäran om redovisning pågår (rektorn har inte svarat, och sista dagen har inte kommit).
    assert int(_rad(s, "anmalan-redovisning", "Rektorns redovisningar")[3]) == r0 + 1
    assert any("kränkande behandling" in li.get_text() for li in s.select("#st-sammanfattning li"))


def test_ett_klagomal_via_sidorna_syns_i_siffrorna(env):
    """T1: registratorn tar emot ett klagomål och kvitterar det. Styrelsens siffror räknar det."""
    client, db = env
    logga_in(client, "HUVUDMAN")
    fore = _sida(client)
    n0 = int(_kpi(fore, "Klagomål"))
    kv0 = int(_rad(fore, "klagomal-fakta", "Har fått ett kvitto")[0])
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": "Klagomål på undervisningen", "typ": "KLAGOMAL"}, headers=_h(client))
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    assert client.post(f"/api/klagomal/{aid}/falt", data={"vad": "Undervisningen", "kanal": "Brev"},
                       headers=_h(client)).status_code == 200
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "kvittera"}, headers=_h(client)).status_code == 200
    client.cookies.clear()
    logga_in(client, "HUVUDMAN")
    s = _sida(client)
    assert int(_kpi(s, "Klagomål")) == n0 + 1
    assert int(_rad(s, "klagomal-fakta", "Har fått ett kvitto")[0]) == kv0 + 1
    assert int(_rad(s, "klagomal-kanal", "Brev")[0]) >= 1
    # Styrelsen har nästa steg i det nya klagomålet (utse den som bereder): det står under Att göra, med länk.
    gora = s.select_one("#st-gora")
    assert gora.find("a", href="/klagomal"), gora


def test_inga_namn_eller_rubriker(env):
    """ST6: bara antal. Inga namn på elever, vårdnadshavare eller personal, och inga rubriker."""
    client, db = env
    logga_in(client, "HUVUDMAN")
    s = _sida(client, f"?fran=2020-01-01&till={date.today().isoformat()}")
    text = s.select_one("main").get_text(" ")
    c = sqlite3.connect(db)
    namn = [r[0] for r in c.execute("SELECT namn FROM person WHERE length(namn) > 4")]
    namn += [r[0] for r in c.execute("SELECT namn FROM arende_deltagare WHERE namn IS NOT NULL AND length(namn) > 4")]
    rubriker = [r[0] for r in c.execute("SELECT rubrik FROM arende WHERE length(rubrik) > 12")]
    c.close()
    assert namn and rubriker
    for x in namn + rubriker:
        assert x not in text, x
    assert "Klass" not in [th.get_text(strip=True) for th in s.select("th")]


@pytest.mark.parametrize("roll", ["BESLUTSFATTARE", "REVISOR", "EHT"])
def test_andra_roller_far_403(env, roll):
    """ST1, T3: rektorn, revisorn och elevhälsan ser inte styrelsens statistik, och har inget menyval."""
    client, _ = env
    logga_in(client, roll)
    assert client.get(SIDA).status_code == 403
    assert client.get(SIDA + "/export?format=xlsx").status_code == 403
    assert f'href="{SIDA}"' not in client.get("/hjalp", follow_redirects=True).text


def test_utan_inloggning_ingen_statistik(env):
    client, _ = env
    r = client.get(SIDA, follow_redirects=False)
    assert r.status_code in (302, 303, 401), r.status_code


def test_registratorn_ser_sidan(env):
    """ST1: samma roller som /huvudman (registratorn för in styrelsens beslut)."""
    client, _ = env
    logga_in(client, "ADMIN")
    assert client.get(SIDA).status_code == 200
    assert f'href="{SIDA}"' in client.get("/huvudman").text


def test_urvalet_och_ett_felaktigt_datum(env):
    """ST2: Visa per, Från och Till; ett felaktigt datum ger standardperioden, inte ett fel."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    s = _sida(client, "?fran=INTE-ETT-DATUM&till=2027-13-40&skala=konstig")
    assert s.select_one("#fran")["value"] and s.select_one("#till")["value"]
    assert s.select_one("#skala option[selected]")["value"] == "manad"
    s = _sida(client, "?fran=2026-12-31&till=2026-01-01&skala=kvartal")
    assert s.select_one("#fran")["value"] == "2026-01-01" and s.select_one("#till")["value"] == "2026-12-31"
    snabb = [a.get_text(strip=True) for a in s.select(".stat-snabb a")]
    assert snabb == ["Det här läsåret", "Förra läsåret", "Det här året", "Förra året", "Senaste 12 månaderna"], snabb


@pytest.mark.parametrize("format_,mime", [("pptx", "presentationml"), ("pdf", "pdf"), ("xlsx", "spreadsheetml"),
                                          ("csv", "text/csv"), ("json", "json")])
def test_ladda_ner(env, format_, mime):
    """ST7: allt som sidan visar, som fil. PowerPoint till styrelsemötet."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    s = _sida(client)
    lankar = [a["href"] for a in s.select(".stat-ladda a")]
    lank = next(h for h in lankar if f"format={format_}" in h)
    r = client.get(lank)
    assert r.status_code == 200, r.text[:300]
    assert mime in r.headers["content-type"]
    assert "styrelsen-statistik" in r.headers["content-disposition"]
    if format_ == "json":
        d = json.loads(r.text)
        rubriker = [x["rubrik"] for x in d["delar"]]
        assert rubriker[0] == "Sammanfattning" and "Klagomål" in rubriker, rubriker
        etiketter = [x[0] if isinstance(x, list) else x.get("etikett") for x in d["nyckeltal"]]
        assert "Klagomål" in etiketter, etiketter


def test_okant_format_ger_400(env):
    client, _ = env
    logga_in(client, "HUVUDMAN")
    assert client.get(SIDA + "/export?format=exe").status_code == 400


def test_handboken_har_avsnittet(env):
    """ST8."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    t = BeautifulSoup(client.get("/hjalp/handbok/huvudman").text, "html.parser").get_text(" ")
    assert "Statistik för styrelsen" in t and "PowerPoint" in t
