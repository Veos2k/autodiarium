"""L1: kalendariet länkar till det som ska göras. Plan: docs/plan/2026-11-12_lankar_och_begaran_vy.md."""
import os
import re
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _soup(client, vag):
    r = client.get(vag)
    assert r.status_code == 200, (vag, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def _rad(db, sql, *args):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, args).fetchone()
    finally:
        c.close()


SYSTEMRADER = ("ska finnas", "Ska finnas", "Se över", "Skriv under", "Lagwikin", "gallras", "arkivpaketet", "Nya regler")


def test_idag_varje_rad_lankar_och_varje_saknat_dokument_lankar_till_sin_sida(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = _soup(client, "/")
    rader = s.select("#kalender-snart tbody tr")
    assert rader
    for tr in rader:
        vad = tr.select_one("td.planering-vad")
        if any(t in vad.get_text() for t in SYSTEMRADER):
            assert vad.select_one("a.planering-titel[href]"), vad.get_text(" ", strip=True)
    namn = s.select("#kalender-snart ul.planering-namn li")
    assert namn, "seed saknar styrdokument"
    for li in namn:
        a = li.select_one("a[href]")
        assert a and re.match(r"^/installningar(/styrdokument/\w+|/ihp|#beslutsratt)$", a["href"]), li
    # Beslutsfattaren: samma rader, men inga länkar till registratorns sidor (T3).
    logga_in(client, "BESLUTSFATTARE")
    s = _soup(client, "/")
    assert s.select("#kalender-snart tbody tr")
    assert not s.select("#planering a[href^='/installningar']")


def test_kalendariet_listar_saknade_dokument_med_lankar(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = _soup(client, "/kalendarium")
    namn = s.select("#kalender-lista ul.planering-namn li a[href^='/installningar/styrdokument/']")
    assert namn, "varje saknat dokument länkar till sidan där det görs"
    sida = client.get(namn[0]["href"])
    assert sida.status_code == 200 and "Mallen är ett förslag" in sida.text, "sidan har mallen"
    logga_in(client, "BESLUTSFATTARE")
    assert not _soup(client, "/kalendarium").select("a[href^='/installningar']")
