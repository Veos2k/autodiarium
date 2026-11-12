"""Rättelser att godkänna hör till registratorn, inte till den som får besluta (användaren 2026-11-12).

Plan: docs/plan/2026-11-12_kalendarium_och_begaran.md, regel K3.
"""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _rattelse(db):
    from diarium.db import connect
    from diarium.service import rattelse_foresla
    c = connect(db)
    try:
        hid = c.execute("SELECT id FROM handling WHERE granskad_av IS NOT NULL ORDER BY id LIMIT 1").fetchone()[0]
        with c:
            rattelse_foresla(c, hid, "sekretess_lagrum", '["OSL 23:2 st.2"]', "test", aktor=("AI", "AI"))
    finally:
        c.close()


def test_rattelser_att_godkanna_visas_inte_for_beslutsfattaren(env):
    client, db = env
    _rattelse(db)
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert s.select_one("section[aria-labelledby=rattelser]"), "registratorn godkänner rättelserna och ska se dem"
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert not s.select_one("section[aria-labelledby=rattelser]"), "beslutsfattaren kan inte godkänna dem"
    assert "Rättelser att godkänna" not in s.get_text()
