"""Användaren 2026-10-23: "ett 403 säger inget ... rensa bort funktionen från UI där det går".

Varje knapp eller formulär som en roll SER ska den rollen också få använda. Testet öppnar sidorna som varje roll når,
samlar alla hx-post/hx-delete/form-post och skickar dem med ett tomt formulär. Behörigheten prövas före indata
(AGENTS.md), så ett 403 betyder att knappen syns för fel roll.
"""
import re

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401

HOPPA = ("/api/logga-ut", "/api/logout", "/logga-ut", "/api/visa-som")


def _sidor(db):
    def f(sql):
        try:
            return rader(db, sql)
        except Exception:
            return None
    hid, bid, aid = f("SELECT MIN(id) FROM handling"), f("SELECT MIN(id) FROM begaran"), f("SELECT MIN(id) FROM arende")
    pid = f("SELECT MIN(id) FROM person WHERE typ = 'ELEV'")
    s = ["/", "/sok", "/bladdra", "/skapa", "/installningar", "/kalendarium", "/statistik", "/mitt-konto", "/eht",
         "/eht/personer", "/sakerhetskopia", "/styrdokument", "/logg", "/delegation"]
    s += [f"/handlingar/{hid}", f"/begaran/{bid}", f"/arenden/{aid}", f"/eht/personer/{pid}"]
    return s


def _knappar(html):
    soup = BeautifulSoup(html, "html.parser")
    ut = set()
    for el in soup.select("[hx-post], [hx-delete], [hx-put]"):
        for a in ("hx-post", "hx-delete", "hx-put"):
            if el.get(a):
                ut.add((a[3:].upper(), el[a], el.name + ("#" + el["id"] if el.get("id") else "")))
    for f in soup.select("form[method=post][action], form[method=POST][action]"):
        ut.add(("POST", f["action"], "form" + ("#" + f["id"] if f.get("id") else "")))
    return {k for k in ut if k[1].startswith("/") and "{" not in k[1] and not k[1].startswith(HOPPA)}


@pytest.mark.parametrize("roll", ["ADMIN", "SYSADMIN", "BESLUTSFATTARE", "REVISOR", "EHT"])
def test_ingen_synlig_knapp_ger_403(env, roll):
    client, db = env
    logga_in(client, roll)
    fel = []
    for url in _sidor(db):
        r = client.get(url, headers={"Accept": "text/html"}, follow_redirects=False)
        if r.status_code != 200:
            continue
        for metod, vag, el in sorted(_knappar(r.text)):
            csrf = client.cookies.get("csrf") or ""
            svar = client.request(metod, vag, data={}, headers={"HX-Request": "true", "X-CSRF": csrf,
                                                                 "X-CSRF-Token": csrf})
            if svar.status_code == 403:
                fel.append(f"{url} {el} {metod} {vag}: {svar.text[:120]}")
    assert not fel, "\n".join(fel)

