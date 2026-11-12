"""L2, L4, L5, L7: begäransidan. Plan: docs/plan/2026-11-12_lankar_och_begaran_vy.md."""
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


def _forsta_nya(db):
    return _rad(db, "SELECT id FROM begaran WHERE status = 'NY' ORDER BY id")[0]


def test_l2_faktaraden_ar_tre_rutor_med_etikett_och_varde(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = _soup(client, f"/begaran/{_forsta_nya(db)}")
    rutor = s.select("dl#fakta > div.fakta-ruta")
    assert [r.select_one("dt").get_text(strip=True) for r in rutor] == ["Kom in", "Klart senast", "Ansvarig"]
    assert all(r.select_one("dd") for r in rutor)
    assert rutor[2].select_one("button") is not None or "Rita" in rutor[2].get_text(), "Jag tar den står i rutan Ansvarig"


def test_l2_gdpr_forlang_star_under_rutorna(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _rad(db, "SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' "
                   "AND b.status = 'NY' ORDER BY b.id")
    assert bid, "seed har en GDPR-begäran"
    s = _soup(client, f"/begaran/{bid[0]}")
    assert s.select_one("#gdpr-forlang") and not s.select_one("dl#fakta #gdpr-forlang")


def test_l4_l5_ovanliga_vagar_och_personen_ar_hopfallda_kort(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = _soup(client, f"/begaran/{_forsta_nya(db)}")
    for id_, rubrik in (("registrering", "Ändra registreringen"), ("ingen-begaran", "Det här är ingen begäran"),
                        ("sokande", "Uppgifter om den som begär")):
        d = s.select_one(f"details#{id_}")
        assert d is not None and "kort" in d["class"] and "fallbar" in d["class"], (id_, d and d.get("class"))
        assert not d.has_attr("open")
        assert d.select_one("summary h2").get_text(strip=True) == rubrik
        assert d.select_one("summary .kort-om").get_text(strip=True), id_
    assert s.select_one("#sokande-kort details#sokande")


def test_l7_inga_handlingar_ar_en_fylld_knapp_nar_ai_stodet_inte_hittade_nagot(env):
    client, db = env
    bid = _rad(db, "SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                   "AND b.status = 'NY' AND b.ai_forslag_at IS NOT NULL ORDER BY b.id")[0]
    logga_in(client, "ADMIN")
    s = _soup(client, f"/begaran/{bid}")
    # Med handlingar i listan finns ingen sådan knapp.
    assert not s.select_one("#inga-handlingar summary.huvudknapp")
    for hid in [r["value"] for r in s.select("#valda form input[name=handling_id]")]:
        assert client.post(f"/api/begaran/{bid}/ta-bort", data={"handling_id": hid}, headers=_h(client)).status_code == 200
    s = _soup(client, f"/begaran/{bid}")
    knapp = s.select_one("#inga-handlingar > summary")
    assert knapp and "huvudknapp" in knapp["class"] and "sekundar" not in knapp["class"], knapp


def test_revisorn_far_inte_se_begaran(env):
    client, db = env
    logga_in(client, "REVISOR")
    assert client.get(f"/begaran/{_forsta_nya(db)}").status_code == 403
