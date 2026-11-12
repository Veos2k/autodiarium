"""Begäran i nivåer: bara det som behövs nu, resten ett klick bort.

Användaren 2026-11-12: "Samla handlingar" är fortfarande rörigt. Plan: docs/plan/2026-11-12_begaran_i_niva.md, regel N1–N6.
Allt via sidorna (AGENTS.md T1, T4).
"""
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _sida(client, bid):
    r = client.get(f"/begaran/{bid}")
    assert r.status_code == 200, r.status_code
    return BeautifulSoup(r.text, "html.parser")


def _nya(db):
    c = sqlite3.connect(db)
    ids = [r[0] for r in c.execute("SELECT id FROM begaran WHERE status = 'NY' ORDER BY id")]
    c.close()
    return ids


def _karin(db):
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN handling h ON h.id = b.kalla_handling_id "
                    "WHERE h.avsandare LIKE '%karin.s@%' ORDER BY b.id LIMIT 1").fetchone()[0]
    c.close()
    return bid


def test_n1_instruktionerna_ligger_bakom_fragetecknet(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = _sida(client, _nya(db)[0])
    assert s.find(id="instruktion") is None, "ingen rad med instruktioner över sidan"
    ikon = s.select_one(".rubrik-med-hjalp details.hjalp")
    assert ikon and "Begäran" in s.select_one(".rubrik-med-hjalp h1").get_text()
    assert ikon.select_one("a[href='/hjalp/dokument/rutin_begaran']"), "rutinen finns kvar ett klick bort"
    # Andra sidor har kvar raden.
    assert BeautifulSoup(client.get("/skapa").text, "html.parser").select_one("#instruktion")


def test_n2_faktaraden_ar_kort_och_typen_star_under_rubriken(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = _sida(client, _nya(db)[0])
    dt = [x.get_text(strip=True) for x in s.select("dl#fakta dt")]
    assert dt == ["Kom in", "Klart senast", "Ansvarig"], dt
    under = s.select_one("p.under-rubrik#typ-rad")
    assert under, "typen och ärendet står i en liten rad under rubriken"
    assert under.select_one("a[href^='/arenden/']"), "länken till ärendet finns kvar"
    typ = under.get_text().lower()
    assert "allmän handling" in typ or "registerutdrag" in typ or "personuppgifter" in typ, typ


def test_n3_kolumnen_arende_bara_nar_den_har_nagot(env):
    client, db = env
    logga_in(client, "ADMIN")
    sett = set()
    for bid in _nya(db):
        s = _sida(client, bid)
        tab = s.select_one("#valda table")
        if not tab:
            continue
        rubriker = [th.get_text(strip=True) for th in tab.select("thead th")]
        celler = [tr.select("td")[2].get_text(strip=True) for tr in tab.select("tbody tr")] if "Ärende" in rubriker else []
        if "Ärende" in rubriker:
            assert any(c not in ("", "–") for c in celler), (bid, celler)
            sett.add("med")
        else:
            sett.add("utan")
    assert sett, "demon har minst en begäran med handlingar"


def test_n4_nasta_steg_har_fargad_kant_och_kryssrutor_pa_en_rad(env):
    client, db = env
    logga_in(client, "ADMIN")
    for bid in _nya(db):
        s = _sida(client, bid)
        if s.select_one("form#sok-intyg fieldset"):
            break
    else:
        raise AssertionError("ingen begäran i Samla handlingar med en lista")
    nu = s.select_one("section#nu")
    assert "fas-ram" in nu["class"], nu["class"]
    rad = nu.select_one("form#sok-intyg .kryss-rad")
    assert rad and len(rad.select("input[type=checkbox][name=sokt_i]")) == 3
    senare = nu.select_one("p.fortsatt-senare a[href='/']")
    assert senare and senare.get_text(strip=True) == "Fortsätt senare"


def test_n5_hjalp_for_sokningen_ar_hopfalld_med_antal(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = _sida(client, _karin(db))
    bak = s.select_one("details#bakgrund")
    assert bak is not None and not bak.has_attr("open"), "tidigare kontakt är hopfälld"
    antal = len(bak.select("tbody tr"))
    assert antal and str(antal) in bak.select_one("summary").get_text(), bak.select_one("summary").get_text()
    assert "kränkande behandling" in bak.get_text().lower(), "innehållet finns kvar"
    funnen = False
    for bid in _nya(db):
        k = _sida(client, bid).select_one("#kontroll")
        if k is None:
            continue
        funnen = True
        assert k.name == "details" and not k.has_attr("open"), "Finns allt med? är hopfälld"
        assert str(len(k.select("tbody tr"))) in k.select_one("summary").get_text()
    assert funnen, "demon har en begäran där något i samma ärende saknas"


def test_n6_kommentarer_syns_formularet_ar_hopfallt(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _nya(db)[0]
    r = client.post(f"/api/begaran/{bid}/kommentar", data={"text": "Jag har letat i pärmen."}, headers=_h(client))
    assert r.status_code == 200, r.text[:200]
    s = _sida(client, bid)
    k = s.select_one("#kommentarer")
    assert "Jag har letat i pärmen." in k.select_one("article.kommentar").get_text()
    ny = k.select_one("details#ny-kommentar")
    assert ny is not None and not ny.has_attr("open")
    assert ny.select_one("summary").get_text(strip=True) == "Skriv en kommentar"
    assert ny.select_one("form textarea#k-text") and ny.select_one("button#k-spara")


def test_revisorn_ser_fortfarande_inte_begaran(env):
    client, db = env
    logga_in(client, "REVISOR")
    assert client.get(f"/begaran/{_nya(db)[0]}").status_code == 403
