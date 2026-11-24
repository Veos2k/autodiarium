"""Statistik för styrelsen (docs/plan/2026-11-15_styrelsens_statistik.md och 2026-11-16_styrelsens_sidor.md, ST1–ST12).
Via HTTP (AGENTS.md T1): det som skolan gör syns i styrelsens siffror. Fel roll (T3), och det användaren ser (T4).

Ändrat medvetet (2026-11-16, användaren): perioden är en månad, vecka eller ett år med jämförelse (ST9), delarna går att
fälla ihop (ST12), "Lagens steg i tid" heter "Klart inom tidsfristen" (ST11), och Att göra står på Idag (M9)."""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import json
import os
import sqlite3
import sys
from datetime import date, timedelta

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("klagomal_ai")

SIDA = "/huvudman/statistik"
IDAG = date.today()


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


def _jamfor(s, rubrik):
    """Raden i jämförelsetabellen: [perioden, föregående, året innan]."""
    for tr in s.select("#jamforelse tbody tr"):
        if tr.th.get_text(strip=True) == rubrik:
            return [td.get_text(" ", strip=True) for td in tr.find_all("td")]
    raise AssertionError(f"ingen rad {rubrik}: {[tr.th.get_text(strip=True) for tr in s.select('#jamforelse tbody tr')]}")


def _rad(s, tabell_id, rubrik):
    for tr in s.select(f"#{tabell_id} tbody tr"):
        if tr.th and tr.th.get_text(strip=True) == rubrik:
            return [td.get_text(" ", strip=True) for td in tr.find_all("td")]
    raise AssertionError(f"ingen rad {rubrik} i #{tabell_id}")


def test_delarna_i_ordning_och_att_falla_ihop(env):
    """ST1, ST10, ST12: menyn, delarna det viktigaste först, varje del går att fälla ihop."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    meny = BeautifulSoup(client.get("/huvudman").text, "html.parser").select_one('nav[aria-label="Huvudmeny"]')
    assert meny.find("a", href=SIDA, string="Statistik"), meny
    s = _sida(client)
    assert s.h1.get_text(strip=True) == "Statistik för styrelsen"
    delar = s.select("details.stat-del")
    assert [d["id"] for d in delar] == ["st-oversikt", "st-krankning", "st-klagomal", "st-franvaro", "st-uppfoljning",
                                        "st-incident", "st-handlingar"], [d["id"] for d in delar]
    # Ändrat medvetet (2026-11-24, T2, P3-SLIM-02): bara #st-oversikt är öppen som standard; detaljdelarna är ihopfällda.
    assert delar[0].has_attr("open") and all(not d.has_attr("open") for d in delar[1:])
    for d in delar[1:]:
        assert d.summary.select_one(".stat-del-tal"), d["id"]  # siffran syns också när delen är ihopfälld
        assert d.select_one(".diagram svg"), d["id"]
    text = s.select_one("main").get_text(" ")
    # ST10, ST11: inte Att göra, inte Väntar på styrelsen, inte diariets siffror, inte den gamla rubriken.
    for x in ("Väntar på styrelsen", "Att göra", "Lagens steg i tid", "Väntar på granskning", "Upprättade handlingar"):
        assert x not in text, x
    assert _kpi(s, "Klart inom tidsfristen")
    meningar = [li.get_text(" ", strip=True) for li in s.select("#sammanfattning li")]
    assert meningar and all(m.endswith(".") for m in meningar), meningar


def test_manad_vecka_och_ar_med_jamforelse(env):
    """ST9: månad (standard), vecka och år, med föregående period och samma period året innan."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    s = _sida(client)
    assert s.select_one("#skala option[selected]")["value"] == "manad"
    assert s.select_one("#period")["value"] == IDAG.strftime("%Y-%m")
    kol = [th.get_text(" ", strip=True) for th in s.select("#jamforelse thead th")]
    assert len(kol) == 4 and str(IDAG.year - 1) in kol[3], kol
    # Föregående och nästa månad som länkar.
    assert s.select_one("a.period-fore")["href"].startswith(SIDA + "?skala=manad&period=")
    s = _sida(client, "?skala=manad&period=2026-03")
    kol = [th.get_text(" ", strip=True) for th in s.select("#jamforelse thead th")]
    assert "mars 2026" in kol[1] and "februari 2026" in kol[2] and "mars 2025" in kol[3], kol
    assert "april 2026" in s.select_one("a.period-nasta").get_text()
    s = _sida(client, "?skala=vecka&period=2026-W10")
    kol = [th.get_text(" ", strip=True) for th in s.select("#jamforelse thead th")]
    assert "vecka 10 2026" in kol[1] and "vecka 9 2026" in kol[2] and "vecka 10 2025" in kol[3], kol
    s = _sida(client, "?skala=ar&period=2025")
    kol = [th.get_text(" ", strip=True) for th in s.select("#jamforelse thead th")]
    assert "2025" in kol[1] and "2024" in kol[2], kol
    # Ett felaktigt värde ger den här perioden, inte ett fel.
    s = _sida(client, "?skala=konstig&period=INTE")
    assert s.select_one("#period")["value"] == IDAG.strftime("%Y-%m")


def test_en_anmalan_via_sidorna_syns_och_siffrorna_stammer(env):
    """T1, T4: elevhälsan dokumenterar en kränkning, rektorn anmäler den, styrelsen begär en redovisning. Styrelsens
    siffror räknar den i den här månaden, och antalet är det som står i diariet."""
    from test_eht import byt
    from test_huvudman_ansvar import anmalt_arende, begar
    client, db = env
    logga_in(client, "HUVUDMAN")
    fore = _sida(client)
    n0 = int(_jamfor(fore, "Anmälda kränkningar")[0])
    # Utan något med en tidsfrist visar sidan ingen tabell: då pågår inget.
    r0 = int(_rad(fore, "anmalan-redovisning", "Rektorns redovisningar")[3]) if fore.select_one("#anmalan-redovisning") else 0
    _aid, rid = anmalt_arende(client, db)
    byt(client, "HUVUDMAN")
    assert begar(client, rid).status_code == 200
    s = _sida(client)
    c = sqlite3.connect(db)
    manad = IDAG.strftime("%Y-%m")
    n = c.execute("SELECT COUNT(*) FROM huvudman_anmalan WHERE sort = 'KRANKNING' AND substr(skickad_at, 1, 7) = ?",
                  (manad,)).fetchone()[0]
    larm = c.execute("SELECT COUNT(*) FROM huvudman_anmalan WHERE sort = 'LARM' AND substr(skickad_at, 1, 7) = ?",
                     (manad,)).fetchone()[0]
    c.close()
    assert n == n0 + 1
    assert _jamfor(s, "Anmälda kränkningar")[0] == str(n)
    assert _kpi(s, "Anmälda kränkningar") == str(n)
    # Ändrat medvetet (2026-11-18, granskningen F7): räkningen är exakt igen, och larmen räknas (förut tabellen
    # anmalan-sort, nu raden Larm i jämförelsen). Begäran om redovisning pågår.
    assert _jamfor(s, "Larm")[0] == str(larm)
    assert int(_rad(s, "anmalan-redovisning", "Rektorns redovisningar")[3]) == r0 + 1


def test_ett_klagomal_via_sidorna_syns_i_siffrorna(env):
    """T1: registratorn tar emot ett klagomål till huvudmannen och kvitterar det. Styrelsens siffror räknar det."""
    client, db = env
    logga_in(client, "HUVUDMAN")
    fore = _sida(client)
    n0 = int(_jamfor(fore, "Klagomål till huvudman")[0])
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
    assert int(_jamfor(s, "Klagomål till huvudman")[0]) == n0 + 1
    assert int(_kpi(s, "Klagomål till huvudman")) == n0 + 1
    assert int(_rad(s, "klagomal-kanal", "Brev")[0]) >= 1
    assert f"{n0 + 1} till huvudman" in " ".join(s.select_one("#st-klagomal summary").get_text(" ").split())


def test_inga_namn_eller_rubriker(env):
    """ST6: bara antal. Inga namn och inga rubriker."""
    client, db = env
    logga_in(client, "HUVUDMAN")
    text = _sida(client, "?skala=ar").select_one("main").get_text(" ")
    c = sqlite3.connect(db)
    namn = [r[0] for r in c.execute("SELECT namn FROM person WHERE length(namn) > 4")]
    namn += [r[0] for r in c.execute("SELECT namn FROM arende_deltagare WHERE namn IS NOT NULL AND length(namn) > 4")]
    rubriker = [r[0] for r in c.execute("SELECT rubrik FROM arende WHERE length(rubrik) > 12")]
    c.close()
    assert namn and rubriker
    for x in namn + rubriker:
        assert x not in text, x
    # ST6: ingen uppdelning per klass, kön eller årskurs. Ändrat medvetet (2026-11-18, granskningen F7): kontrollen
    # föll bort i a2b39a0 och är tillbaka, för alla tre.
    s = _sida(client, "?skala=ar")
    rubr = {th.get_text(strip=True) for th in s.select("th")}
    assert not rubr & {"Klass", "Kön", "Årskurs"}, rubr


@pytest.mark.parametrize("roll", ["BESLUTSFATTARE", "REVISOR", "EHT"])
def test_andra_roller_far_403(env, roll):
    """ST1, T3: rektorn, revisorn och elevhälsan ser inte styrelsens statistik, och har inget menyval. Ändrat medvetet
    (2026-11-18, granskningen F7): kontrollen av menyn föll bort i a2b39a0 och är tillbaka."""
    client, _ = env
    logga_in(client, roll)
    assert client.get(SIDA).status_code == 403
    assert client.get(SIDA + "/export?format=xlsx").status_code == 403
    assert f'href="{SIDA}"' not in client.get("/hjalp", follow_redirects=True).text


def test_utan_inloggning_ingen_statistik(env):
    client, _ = env
    assert client.get(SIDA, follow_redirects=False).status_code in (302, 303, 401)


def test_registratorn_ser_sidan(env):
    client, _ = env
    logga_in(client, "ADMIN")
    assert client.get(SIDA).status_code == 200
    assert f'href="{SIDA}"' in client.get("/huvudman").text


@pytest.mark.parametrize("format_,mime", [("pptx", "presentationml"), ("pdf", "pdf"), ("xlsx", "spreadsheetml"),
                                          ("csv", "text/csv"), ("json", "json")])
def test_ladda_ner(env, format_, mime):
    """ST7: allt som sidan visar, som fil."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    s = _sida(client, "?skala=manad&period=2026-03")
    # Ändrat medvetet (Decision #5 / P4-SLIM-07): JSON-knappen är dold i gränssnittet, men export-API:t behålls.
    if format_ == "json":
        assert not any("format=json" in a["href"] for a in s.select(".stat-ladda a"))
        lank = SIDA + "/export?format=json&skala=manad&period=2026-03"
    else:
        lank = next(a["href"] for a in s.select(".stat-ladda a") if f"format={format_}" in a["href"])
        assert "period=2026-03" in lank
    r = client.get(lank)
    assert r.status_code == 200, r.text[:300]
    assert mime in r.headers["content-type"]
    assert "styrelsen-statistik-2026-03" in r.headers["content-disposition"]
    if format_ == "json":
        d = json.loads(r.text)
        rubriker = [x["rubrik"] for x in d["delar"]]
        assert rubriker[:2] == ["Översikt", "Kränkande behandling"], rubriker


def test_okant_format_ger_400(env):
    client, _ = env
    logga_in(client, "HUVUDMAN")
    assert client.get(SIDA + "/export?format=exe").status_code == 400


def test_handboken_har_avsnittet(env):
    client, _ = env
    logga_in(client, "HUVUDMAN")
    t = BeautifulSoup(client.get("/hjalp/handbok/huvudman").text, "html.parser").get_text(" ")
    assert "Statistik för styrelsen" in t and "Klart inom tidsfristen" in t and "förra månaden" in t
