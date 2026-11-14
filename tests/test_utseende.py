"""Utseende: ikonplattor, ton på öppna delar och tomma lägen (docs/plan/2026-11-14_utseende.md, regler F1–F6).

Användaren 2026-11-14: färgerna får inte förvirra. Samma färg betyder samma sak (samma steg i arbetet).
"""
import os
import re
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

CSS = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.css"), encoding="utf-8").read()
STEGFARG = {"fas-in", "fas-samla", "fas-prova", "fas-skicka", "fas-klar"}


def _sida(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, url
    return BeautifulSoup(r.text, "html.parser")


def _ikonrader(s):
    return [d for d in s.select("details") if d.select_one(":scope > summary > .del-ikon")]


def test_alla_delar_i_installningar_och_mitt_konto_har_en_ikon(env):
    """U1: varje utfällbar del i Inställningar och Mitt konto har en ikon (en svg) i rubrikraden, och ingen stegfärg (F2)."""
    client, _ = env
    logga_in(client, "ADMIN")
    for url in ("/installningar", "/mitt-konto"):
        s = _sida(client, url)
        delar = s.select("details.installning")
        assert delar, url
        for d in delar:
            ikon = d.select_one(":scope > summary > .del-ikon svg.ikon-svg")
            assert ikon is not None, (url, d.summary.get_text(" ", strip=True)[:40])
            assert not STEGFARG & set(d.get("class", [])), (url, d.get("class"))


def test_skapa_delarna_har_stegets_farg(env):
    """F1: på Skapa är filer, anteckning och begäran blå (Ta emot) och Nytt ärende lila (Samla). Ingen egen färg per del."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/skapa")
    farg = {d["id"]: STEGFARG & set(d["class"]) for d in s.select("details.skapa-del")}
    assert farg == {"steg1": {"fas-in"}, "anteckning": {"fas-in"}, "nytt-arende": {"fas-samla"}, "ny-begaran": {"fas-in"}}
    assert len(_ikonrader(s)) == 4
    assert not s.select('[class*="ton-"]')
    assert s.select_one("#steg1 .slapp .slapp-ikon svg") is not None
    assert s.select_one("p.skapa-under").get_text(strip=True).startswith("Välj det som passar.")


def test_tonen_kommer_bara_fran_steget_eller_texten():
    """F1–F4: delens färg (--ton) är stegets färg, annars textens färg. Aldrig temats huvudfärg eller en statusfärg."""
    m = re.search(r"details, section, \.slapp, \.del-ikon, \.slapp-ikon \{ --ton: ([^;]+);", CSS)
    assert m and m.group(1) == "var(--fas-farg, var(--text))"
    sista = CSS[CSS.index("/* Utseende på hela webbplatsen"):]
    assert "--ton:" not in sista.replace(m.group(0), "")      # ingen del får en egen färg
    for fel in ("var(--ok)", "var(--warn)", "var(--danger)", "var(--primary)"):
        assert fel not in sista, fel


def test_idag_pagaende_har_ingen_stegfarg_men_en_ikon(env):
    """F2: Allt som pågår blandar steg, så delen är grå. Korten på Idag har en ikon i rubriken (U5)."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/")
    pag = s.find(id="pagaende")
    assert pag is not None and pag.select_one("summary > .del-ikon") is not None
    assert not STEGFARG & set(pag.get("class", []))
    assert s.select_one("#att-gora-rubrik > .del-ikon svg") is not None
    assert s.select_one("#planering > summary > .del-ikon svg") is not None


def test_tomt_lage_star_i_en_gra_ruta(env):
    """U3: ett tomt läge står i en grå ruta (tom-ruta), inte i grönt (F4)."""
    client, _ = env
    logga_in(client, "EHT")
    s = _sida(client, "/eht/sok?q=finnsintealls")
    tomma = s.select("p.tom-ruta")
    assert any("matchar sökningen" in p.get_text() for p in tomma)
    css_tom = re.search(r"\.tom-ruta \{[^}]+\}", CSS).group(0)
    assert "--text" in css_tom and "--ok" not in css_tom


def test_revisorn_far_inte_installningarna(env):
    """T3: ikonerna ändrar inte vem som får se en sida. Revisorn får fortfarande inte öppna Inställningar."""
    client, _ = env
    logga_in(client, "REVISOR")
    r = client.get("/installningar", follow_redirects=False)
    assert r.status_code in (302, 303, 403)
    assert "del-ikon" not in r.text


def test_kalendarium_och_att_granska_ar_hopfallda_med_laget_i_rubriken(env):
    """U6 (användaren 2026-11-14): Kalendarium och Att granska är hopfällda från början. Rubrikraden visar antalet
    försenade och kommande, och antalet gröna, gula och röda. Att granska behåller stegets färg (Ta emot)."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/")
    kal, gr = s.find(id="planering"), s.find(id="granska-kort")
    assert kal.name == "details" and not kal.has_attr("open")
    assert gr.name == "details" and not gr.has_attr("open")
    assert "fas-in" in gr["class"] and gr.select_one("summary > .fas.fas-in").get_text(strip=True) == "Ta emot"
    rader = kal.select("#kalender-snart tbody tr")
    sena = len([tr for tr in rader if "sen" in tr.get("class", [])])
    lage = kal.select_one("#planering-lage").get_text(" ", strip=True)
    if sena:
        assert re.search(rf"\b{sena} försenad(e)?\b", lage), lage
    if len(rader) - sena:
        assert f"{len(rader) - sena} på gång" in lage, lage
    # Antalet per färg i rubriken är detsamma som i tabellen.
    tabell = [sp["class"][1] for sp in gr.select("#att-granska td.k-sakerhet .sakerhet")]
    assert tabell, "demon har handlingar att granska"
    lage = {sp["class"][1]: int(sp.get_text().split()[0]) for sp in gr.select("#granska-lage .sakerhet")}
    assert lage == {k: tabell.count(k) for k in set(tabell)}
    # Ingen knapp i rubrikraden (ogiltig HTML i en summary): hjälpen står i innehållet.
    assert not gr.select("summary details.hjalp") and gr.select_one(".sektion-om details.hjalp")


def test_revisorn_ser_inte_att_granska(env):
    """T3: revisorn har inget att granska och ser inte kortet."""
    client, _ = env
    logga_in(client, "REVISOR")
    s = _sida(client, "/")
    assert s.find(id="granska-kort") is None


def test_rubrikerna_pa_arbetssidorna_har_ikoner(env):
    """U7: korten på arbetssidorna har en ikon i rubriken. Samma sak har samma ikon (F6)."""
    client, _ = env
    logga_in(client, "ADMIN")
    for url in ("/kalendarium", "/gallring", "/arenden/1"):
        s = _sida(client, url)
        rubriker = s.select("section.kort > h2")
        assert rubriker and all(h.select_one(":scope > .del-ikon svg") for h in rubriker), \
            (url, [h.get_text(strip=True) for h in rubriker if not h.select_one(".del-ikon")])


def test_sok_utan_rad_for_riktning_och_med_ikoner(env):
    """U8 (användaren 2026-11-14): Inkommen/Upprättad står inte i datumkolumnen (en egen rad som inte hjälper).
    Sökrutan står i en egen ruta, snabbvalen har ikoner och ärendenumret står i en liten ruta med ärendets färg."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/sok")
    celler = s.select("table.traffar td.datumcell")
    assert celler
    for c in celler:
        text = c.get_text(" ", strip=True)
        assert "Inkommen" not in text and "Upprättad" not in text, text
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?", text), text
    assert s.select_one("form.sokform.sok-panel")
    chips = s.select(".snabbval a.chip")
    assert chips and all(c.select_one("svg.ikon-svg") for c in chips)
    assert s.select_one("td.nrcell a.arende-chip[href^='/arenden/'] svg")
    # Riktningen går fortfarande att välja i filtret.
    assert s.select_one("select[name=riktning]")
    tom = _sida(client, "/sok?q=xyzzyfinnsinte")
    assert tom.select_one("#resultat p.tom-ruta").get_text(strip=True).startswith("Inga handlingar matchar")


def test_revisorn_far_inte_diarieutdraget_i_sok(env):
    """T3: knappen för diarieutdraget är bara registratorns, också med det nya utseendet."""
    client, _ = env
    logga_in(client, "REVISOR")
    s = _sida(client, "/sok")
    assert s.select_one(".ladda-rad a.knapp") and "Diarieutdrag" not in s.select_one(".ladda-rad").get_text()
