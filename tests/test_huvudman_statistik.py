"""Statistik för styrelsen (docs/plan/2026-11-15_styrelsens_statistik.md och 2026-11-16_styrelsens_sidor.md, ST1–ST12).
Via HTTP (AGENTS.md T1): det som skolan gör syns i styrelsens siffror. Fel roll (T3), och det användaren ser (T4)."""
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
    for tr in s.select("#jamforelse tbody tr"):
        if tr.th.get_text(strip=True) == rubrik:
            return [td.get_text(" ", strip=True) for td in tr.find_all("td")]
    raise AssertionError(f"ingen rad {rubrik}: {[tr.th.get_text(strip=True) for tr in s.select('#jamforelse tbody tr')]}")


def _rad(s, tabell_id, rubrik):
    for tr in s.select(f"#{tabell_id} tbody tr"):
        if tr.th and tr.th.get_text(strip=True) == rubrik:
            return [td.get_text(" ", strip=True) for td in tr.find_all("td")]
    raise AssertionError(f"ingen rad {rubrik} i #{tabell_id}")


def test_delar_perioder_integritet_och_handbok(env):
    """ST1, ST6, ST9–ST12: meny, delar i ordning, månad/vecka/år, inga namn/rubriker och handboken."""
    client, db = env
    logga_in(client, "HUVUDMAN")
    meny = BeautifulSoup(client.get("/huvudman").text, "html.parser").select_one('nav[aria-label="Huvudmeny"]')
    assert meny.find("a", href=SIDA, string="Statistik"), meny

    # ST1, ST10, ST12.
    s = _sida(client)
    assert s.h1.get_text(strip=True) == "Statistik för styrelsen"
    delar = s.select("details.stat-del")
    assert [d["id"] for d in delar] == ["st-oversikt", "st-krankning", "st-klagomal", "st-franvaro", "st-uppfoljning",
                                        "st-incident", "st-handlingar"], [d["id"] for d in delar]
    assert delar[0].has_attr("open") and all(not d.has_attr("open") for d in delar[1:])
    for d in delar[1:]:
        assert d.summary.select_one(".stat-del-tal") and d.select_one(".diagram svg"), d["id"]
    text = s.select_one("main").get_text(" ")
    for x in ("Väntar på styrelsen", "Att göra", "Lagens steg i tid", "Väntar på granskning", "Upprättade handlingar"):
        assert x not in text, x
    assert _kpi(s, "Klart inom tidsfristen")
    meningar = [li.get_text(" ", strip=True) for li in s.select("#sammanfattning li")]
    assert meningar and all(m.endswith(".") for m in meningar), meningar

    # ST9: månad (standard), vecka, år, föregående/nästa och felaktigt värde.
    assert s.select_one("#skala option[selected]")["value"] == "manad"
    assert s.select_one("#period")["value"] == IDAG.strftime("%Y-%m")
    kol = [th.get_text(" ", strip=True) for th in s.select("#jamforelse thead th")]
    assert len(kol) == 4 and str(IDAG.year - 1) in kol[3], kol
    assert s.select_one("a.period-fore")["href"].startswith(SIDA + "?skala=manad&period=")
    sm = _sida(client, "?skala=manad&period=2026-03")
    kol_m = [th.get_text(" ", strip=True) for th in sm.select("#jamforelse thead th")]
    assert "mars 2026" in kol_m[1] and "februari 2026" in kol_m[2] and "mars 2025" in kol_m[3], kol_m
    assert "april 2026" in sm.select_one("a.period-nasta").get_text()
    kol_v = [th.get_text(" ", strip=True) for th in _sida(client, "?skala=vecka&period=2026-W10").select("#jamforelse thead th")]
    assert "vecka 10 2026" in kol_v[1] and "vecka 9 2026" in kol_v[2] and "vecka 10 2025" in kol_v[3], kol_v
    kol_a = [th.get_text(" ", strip=True) for th in _sida(client, "?skala=ar&period=2025").select("#jamforelse thead th")]
    assert "2025" in kol_a[1] and "2024" in kol_a[2], kol_a
    assert _sida(client, "?skala=konstig&period=INTE").select_one("#period")["value"] == IDAG.strftime("%Y-%m")

    # ST6: bara antal — inga namn, rubriker eller klass/kön/årskurs.
    s_ar = _sida(client, "?skala=ar")
    text_ar = s_ar.select_one("main").get_text(" ")
    c = sqlite3.connect(db)
    namn = [r[0] for r in c.execute("SELECT namn FROM person WHERE length(namn) > 4")]
    namn += [r[0] for r in c.execute("SELECT namn FROM arende_deltagare WHERE namn IS NOT NULL AND length(namn) > 4")]
    rubriker = [r[0] for r in c.execute("SELECT rubrik FROM arende WHERE length(rubrik) > 12")]
    c.close()
    assert namn and rubriker
    for x in namn + rubriker:
        assert x not in text_ar, x
    rubr = {th.get_text(strip=True) for th in s_ar.select("th")}
    assert not rubr & {"Klass", "Kön", "Årskurs"}, rubr

    # Handboken.
    hb = BeautifulSoup(client.get("/hjalp/handbok/huvudman").text, "html.parser").get_text(" ")
    assert "Statistik för styrelsen" in hb and "Klart inom tidsfristen" in hb and "förra månaden" in hb


def test_ladda_ner_alla_format_och_okant_format(env):
    """ST7: alla exportformat fungerar (JSON dold i UI men kvar i API) och okänt format ger 400."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    s = _sida(client, "?skala=manad&period=2026-03")
    for format_, mime in [("pptx", "presentationml"), ("pdf", "pdf"), ("xlsx", "spreadsheetml"),
                          ("csv", "text/csv"), ("json", "json")]:
        if format_ == "json":
            assert not any("format=json" in a["href"] for a in s.select(".stat-ladda a"))
            lank = SIDA + "/export?format=json&skala=manad&period=2026-03"
        else:
            lank = next(a["href"] for a in s.select(".stat-ladda a") if f"format={format_}" in a["href"])
            assert "period=2026-03" in lank
        r = client.get(lank)
        assert r.status_code == 200, (format_, r.text[:300])
        assert mime in r.headers["content-type"], format_
        assert "styrelsen-statistik-2026-03" in r.headers["content-disposition"], format_
        if format_ == "json":
            d = json.loads(r.text)
            assert [x["rubrik"] for x in d["delar"]][:2] == ["Översikt", "Kränkande behandling"]
    assert client.get(SIDA + "/export?format=exe").status_code == 400


def test_atkomst_for_roller_och_utloggad(env):
    """ST1, T3: utloggad nekas, rektor/revisor/EHT får 403 och inget menyval, registratorn ser sidan."""
    client, _ = env
    assert client.get(SIDA, follow_redirects=False).status_code in (302, 303, 401)
    for roll in ("BESLUTSFATTARE", "REVISOR", "EHT"):
        client.cookies.clear()
        logga_in(client, roll)
        assert client.get(SIDA).status_code == 403, roll
        assert client.get(SIDA + "/export?format=xlsx").status_code == 403, roll
        assert f'href="{SIDA}"' not in client.get("/hjalp", follow_redirects=True).text, roll
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert client.get(SIDA).status_code == 200
    assert f'href="{SIDA}"' in client.get("/huvudman").text


def test_en_anmalan_via_sidorna_syns_och_siffrorna_stammer(env):
    """T1, T4: elevhälsan dokumenterar en kränkning, rektorn anmäler den, styrelsen begär en redovisning."""
    from test_eht import byt
    from test_huvudman_ansvar import anmalt_arende, begar
    client, db = env
    logga_in(client, "HUVUDMAN")
    fore = _sida(client)
    n0 = int(_jamfor(fore, "Anmälda kränkningar")[0])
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
    assert _jamfor(s, "Larm")[0] == str(larm)
    assert int(_rad(s, "anmalan-redovisning", "Rektorns redovisningar")[3]) == r0 + 1


def test_ett_klagomal_via_sidorna_syns_i_siffrorna(env):
    """T1: registratorn tar emot ett klagomål till huvudmannen och kvitterar det. Styrelsens siffror räknar det."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    n0 = int(_jamfor(_sida(client), "Klagomål till huvudman")[0])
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
