"""Kalendariet: ihopfällt, med nästa åtgärd i en bricka, och länkat till dokumenten (användaren 2026-11-12).

Plan: docs/plan/2026-11-12_kalendarium_och_begaran.md, reglerna K1 och K2.
"""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _sida(client):
    r = client.get("/kalendarium")
    assert r.status_code == 200, r.status_code
    return BeautifulSoup(r.text, "html.parser")


def test_kalendariet_ar_en_stangd_ruta_med_tiden_till_nasta_atgard(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client)
    ruta = s.select_one("details#kalender-lista")
    assert ruta is not None, "månadslistorna ska ligga i en ruta som går att fälla ihop"
    assert "fallbar" in (ruta.get("class") or []), "rutan ska fällas ihop som de andra korten"
    assert not ruta.has_attr("open"), "rutan ska vara stängd när man kommer till sidan"
    # Brickans text: samma datum som första raden, och tiden dit.
    forsta = ruta.select_one(".kalender-manad li")
    assert forsta is not None, "månadslistorna ligger kvar i rutan"
    datum = forsta.select_one("strong").get_text(strip=True)
    bricka = ruta.select_one("summary .del-status .badge")
    assert bricka is not None, "en färgad bricka i sammanfattningen visar nästa åtgärd"
    text = bricka.get_text(" ", strip=True)
    assert datum in text, (datum, text)
    assert any(ord_ in text for ord_ in ("kvar", "i dag", "i morgon", "försenat")), text
    assert ruta.select(".kalender-manad"), "månaderna står kvar i rutan"


def test_raden_lankar_till_dokumentet_självt(env):
    """K1: raden om ett styrdokument länkar till handlingen i diariet, inte bara till inställningssidan.
    Beslutsfattaren får inte öppna registratorns sidor, så för henne är dokumentlänken den enda vägen."""
    client, db = env
    from diarium.db import connect
    from diarium import styrdokument
    c = connect(db)
    try:
        d = next(x for x in styrdokument.oversikt(c) if x.get("handling_id"))
    finally:
        c.close()
    for roll in ("ADMIN", "BESLUTSFATTARE"):
        logga_in(client, roll)
        s = _sida(client)
        rader = [li for li in s.select("#kalender-lista li") if d["titel"] in li.get_text()]
        assert rader, f"{d['titel']} ska stå i kalendariet"
        lank = rader[0].select_one("a[href]")
        assert lank is not None, "raden ska vara en länk"
        assert lank["href"] == f"/handlingar/{d['handling_id']}", (roll, lank["href"])
