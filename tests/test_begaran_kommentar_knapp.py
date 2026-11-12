"""Kommentarerna på en begäran: knappen sparar både kommentaren och att begäran flyttas (användaren 2026-11-12).

Plan: docs/plan/2026-11-12_kalendarium_och_begaran.md, reglerna K4 och K6.
"""
import os
import re
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

ROT = os.path.join(os.path.dirname(__file__), "..")


def _oppen_begaran(db):
    import sqlite3
    c = sqlite3.connect(db)
    try:
        return c.execute("SELECT id FROM begaran WHERE status = 'NY' ORDER BY id LIMIT 1").fetchone()[0]
    finally:
        c.close()


def test_knappen_vid_kommentarerna_sager_att_den_ocksa_flyttar_begaran(env):
    client, db = env
    bid = _oppen_begaran(db)
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    form = s.select_one("#kommentarer form")
    assert form is not None
    knapp = form.select_one("button[type=submit]")
    assert "kommentar" in knapp.get_text(" ", strip=True).lower()
    # Hjälptexten säger vad som händer med begäran, också utan JavaScript.
    hjalp = form.select_one(".hjalptext")
    assert hjalp is not None, "en hjälptext under valet"
    assert "flyttas" in hjalp.get_text(" ", strip=True).lower()
    # Skriptet byter text på knappen när man väljer en person. Ingen inline-JS (CSP).
    js = open(os.path.join(ROT, "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    mall = open(os.path.join(ROT, "src", "diarium", "templates", "begaran.html"), encoding="utf-8").read()
    assert "k-tilldela" in mall and "data-tilldela-knapp" in mall
    assert "ta hand om begäran" in js, "knappen ska säga att begäran flyttas"
    assert "<script" not in mall, "ingen inline-JS i mallen"


def test_pilen_framfor_vad_begar_personen_har_luft_mot_rubriken(env):
    client, _ = env
    css = client.get("/static/app.css").text
    m = re.search(r"details\.kort\.fallbar\.begaran-vad > summary::before\s*\{([^}]*)\}", css)
    assert m is not None, "regeln för pilen finns"
    assert "margin-right" in m.group(1), "pilens avstånd till rubriken ställs där"
