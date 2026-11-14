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
    assert s.select_one("#planering-rubrik > .del-ikon svg") is not None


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
