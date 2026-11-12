"""L6: den som får besluta ser en begäran när det är dags för hen (beslut av användaren 2026-11-12).

Bo ska inte ha en ny begäran som ingen ansvarar för i Väntar på dig. Han får den när någon flyttar den till honom, eller
när listan är klar för prövning. Registratorn ser alla. Plan: docs/plan/2026-11-12_lankar_och_begaran_vy.md.
"""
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


def _vantar(client, bid):
    ruta = _soup(client, "/").select_one("#att-gora")
    assert ruta is not None
    return any(re.match(rf"^/(begaran|beslut)/{bid}(#|$)", a.get("href", "")) for a in ruta.select("a[href]"))


def test_ny_begaran_utan_ansvarig_star_bara_hos_registratorn(env):
    client, db = env
    utan = _rad(db, "SELECT b.id FROM begaran b WHERE b.status = 'NY' AND b.tilldelad_id IS NULL AND b.ingar_av IS NULL "
                    "AND b.sokning_intygad_at IS NULL AND NOT EXISTS (SELECT 1 FROM begaran_handling bh "
                    "WHERE bh.begaran_id = b.id) ORDER BY b.id")
    med = _rad(db, "SELECT b.id FROM begaran b WHERE b.status = 'NY' AND b.tilldelad_id IS NULL AND b.ingar_av IS NULL "
                   "AND b.sokning_intygad_at IS NULL AND EXISTS (SELECT 1 FROM begaran_handling bh "
                   "WHERE bh.begaran_id = b.id) ORDER BY b.id")
    assert utan and med, "seed har nya begäranden utan ansvarig, med och utan handlingar"
    utan, med = utan[0], med[0]
    logga_in(client, "BESLUTSFATTARE")
    assert not _vantar(client, utan), "en tom ny begäran utan ansvarig väntar inte på beslutsfattaren"
    assert not _vantar(client, med), "en lista som samlas väntar inte på beslutsfattaren"
    logga_in(client, "ADMIN")
    assert _vantar(client, utan) and _vantar(client, med), "registratorn ser dem"
    # Registratorn flyttar den tomma till Bo: nu är den hans.
    bo = _rad(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id")[0]
    assert client.post(f"/api/begaran/{utan}/kommentar", data={"text": "Kan du titta?", "tilldela": str(bo)},
                       headers=_h(client)).status_code == 200
    # Registratorn intygar sökningen för den andra: nu är den klar för prövning.
    r = client.post(f"/api/begaran/{med}/till-provning", data={"sokt_i": "E-post", "sokning_intyg": "1", "beslutsfattare": ""},
                    headers=_h(client))
    assert r.status_code == 200, r.text[:300]
    logga_in(client, "BESLUTSFATTARE")
    assert _vantar(client, utan), "flyttad till Bo"
    # Ändrat medvetet (beslut av användaren 2026-11-12, regel M3 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): förut stod en intygad lista hos beslutsfattaren. Är allt offentligt lämnar registratorn ut själv.
    assert not _vantar(client, med), "allt är offentligt: registratorn lämnar ut själv"
    # Revisorn har ingen Väntar på dig med begäranden (T3).
    logga_in(client, "REVISOR")
    s = _soup(client, "/")
    assert not s.select("#att-gora a[href^='/begaran/'], #att-gora a[href^='/beslut/']")
