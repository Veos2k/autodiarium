"""Begäran i steget Samla handlingar: tydligt vad man gör nu, och vilken text som är vad.

Användaren 2026-11-12 (rektorns vy): "Den behöver vara tydligare vad som ska göras nu, vilken text som tillhör vad och vad
texterna beskriver samt hur beskrivande texter visas." Plan: docs/plan/2026-11-12_samla_handlingar_ux.md, regel U1–U6.
Allt via sidorna (AGENTS.md T1, T4).
"""
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


@pytest.fixture
def tom_begaran(env):
    """En begäran om allmän handling där AI-stödet har sökt, och listan är tom. Registratorn tar bort AI-stödets förslag
    på sidan, som en användare gör när förslagen inte hör hit (T1: ingen SQL för läget)."""
    client, db = env
    c = sqlite3.connect(db)
    rad = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                    "AND b.status = 'NY' AND b.ai_forslag_at IS NOT NULL ORDER BY b.id").fetchone()
    assert rad, "seed har en begäran som AI-stödet har sökt i"
    bid = rad[0]
    valda = [r[0] for r in c.execute("SELECT handling_id FROM begaran_handling WHERE begaran_id = ?", (bid,))]
    c.close()
    logga_in(client, "ADMIN")
    for hid in valda:
        r = client.post(f"/api/begaran/{bid}/ta-bort", data={"handling_id": str(hid)}, headers=_h(client))
        assert r.status_code == 200, r.text[:200]
    client.cookies.clear()
    return client, db, bid


def _sida(client, bid):
    r = client.get(f"/begaran/{bid}")
    assert r.status_code == 200, r.status_code
    return BeautifulSoup(r.text, "html.parser")


def _ordning(s, *ids):
    alla = [e.get("id") for e in s.select("[id]")]
    return [alla.index(i) for i in ids]


def test_rubriken_och_fakta_star_overst(tom_begaran):
    client, db, bid = tom_begaran
    logga_in(client, "BESLUTSFATTARE")
    s = _sida(client, bid)
    assert s.select_one("h1").get_text(strip=True).startswith("Begäran "), s.select_one("h1").get_text()
    fakta = s.select_one("dl#fakta")
    assert fakta and "Klart senast" in fakta.get_text() and "Ansvarig" in fakta.get_text()
    a, b = _ordning(s, "fakta", "begaran-text")
    assert a < b, "tidsgränsen och vem som är ansvarig står före allt annat"


def test_listan_och_sokningen_kommer_fore_nasta_steg_aven_nar_listan_ar_tom(tom_begaran):
    client, db, bid = tom_begaran
    logga_in(client, "BESLUTSFATTARE")
    s = _sida(client, bid)
    t, v, n = _ordning(s, "begaran-text", "valda", "nu")
    assert t < v < n
    assert s.select_one("#valda #sok input[name=q]"), "sökningen står i listan"
    assert not s.select_one('#nu a[href="#sok"]'), "ingen knapp som hoppar långt ned till sökningen"


def test_ai_stodets_sokning_star_en_gang_i_en_markt_ruta(tom_begaran):
    client, db, bid = tom_begaran
    logga_in(client, "BESLUTSFATTARE")
    s = _sida(client, bid)
    rutor = s.select(".ai-ruta")
    assert len(rutor) == 1, [r.get_text(" ", strip=True)[:80] for r in rutor]
    ruta = rutor[0]
    assert ruta.find_parent(id="valda"), "rutan står vid listan"
    assert ruta.select_one(".ai-etikett").get_text(strip=True) == "AI-stödet"
    text = ruta.get_text(" ", strip=True)
    assert "Hittade inga handlingar." in text and "AI-stödet sökte på" in text and "Sökorden står inte där" in text  # G37: sökorden står inte i svaret
    assert ruta.select("a[href*='?q=']"), "sökorden går att klicka på"
    hela = s.select_one("main").get_text(" ", strip=True)
    assert "AI-stödet har letat" not in hela, "samma sak sägs inte två gånger"


def test_texten_om_begaran_star_en_gang_och_kallas_inte_ai_stodets(tom_begaran):
    """Texten i Vad begär personen? är brevet, registratorns anteckning eller AI-stödets sammanfattning. Förut stod den en
    gång till som "AI:ns sammanfattning", också när den var brevet."""
    client, db, bid = tom_begaran
    logga_in(client, "BESLUTSFATTARE")
    s = _sida(client, bid)
    vad = s.select_one("#begaran-text")
    assert "AI:ns sammanfattning" not in vad.get_text()


def test_inga_handlingar_ar_en_knapp_tills_man_valjer_den(tom_begaran):
    """Ändrat 2026-11-12: förut var rutan öppen så fort AI-stödet hade sökt. Då såg undantaget ut som huvudvägen."""
    client, db, bid = tom_begaran
    logga_in(client, "BESLUTSFATTARE")
    s = _sida(client, bid)
    ruta = s.select_one("#nu details#inga-handlingar")
    assert ruta and not ruta.has_attr("open")
    assert ruta.select_one("summary").get_text(strip=True) == "Inga handlingar finns"
    assert "diariet" in ruta.select_one("textarea#inga-sokta").get_text(), "fältet är ändå förifyllt"
    # Ett fält för var man har letat: svaret och beslutet använder samma.
    assert len(s.select("textarea[name=sokta]")) == 1
    beslut = s.select_one('form[hx-post$="/inga-handlingar"] input[name=beslut]').find_parent("form")
    # Ändrat medvetet (beslut av användaren 2026-11-12, regel M7 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md):
    # för den som får besluta är beslutet nu det enda formuläret, och fältet ligger i det. Förut pekade hx-include på
    # fältet i svarsformuläret. Kravet är detsamma: beslutet skickar det enda fältet.
    assert beslut.select_one("textarea#inga-sokta[name=sokta]") is s.select_one("textarea[name=sokta]")


def test_beslutet_utan_handlingar_far_platserna_fran_det_enda_faltet(tom_begaran):
    """Det htmx skickar när man klickar beslutet: beslut=1 och fältet som hx-include pekar på."""
    client, db, bid = tom_begaran
    logga_in(client, "BESLUTSFATTARE")
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"beslut": "1", "sokta": "diariet och rektors e-post",
                                                                 "step_up": "beslutsfattare-token"}, headers=_h(client))
    assert r.status_code == 200, r.text[:300]
    text = _sida(client, bid).select_one("main").get_text(" ", strip=True)
    assert "rektors e-post" in text


def test_uppgifterna_om_personen_ar_stangda_nar_man_samlar(tom_begaran):
    client, db, bid = tom_begaran
    logga_in(client, "BESLUTSFATTARE")
    s = _sida(client, bid)
    d = s.select_one("details#sokande")
    assert d and not d.has_attr("open")
    namn = sqlite3.connect(db).execute("SELECT sokande FROM begaran WHERE id = ?", (bid,)).fetchone()[0]
    if namn:
        assert namn in d.select_one("summary").get_text(" ", strip=True), "sammanfattningen visar vem"


def test_kollegans_meddelande_star_overst_men_inte_ens_eget(tom_begaran):
    client, db, bid = tom_begaran
    logga_in(client, "ADMIN")
    bo = sqlite3.connect(db).execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id").fetchone()[0]
    r = client.post(f"/api/begaran/{bid}/kommentar", data={"text": "Jag har letat i rektors e-post. Kan du pröva?",
                                                            "tilldela": str(bo)}, headers=_h(client))
    assert r.status_code == 200, r.text[:200]
    assert not _sida(client, bid).select_one("#senaste-kommentar"), "den som skrev ser inte sitt eget meddelande överst"
    _byt(client, "BESLUTSFATTARE")
    s = _sida(client, bid)
    m = s.select_one("#senaste-kommentar")
    assert m and "Jag har letat i rektors e-post. Kan du pröva?" in m.get_text() and "Rita Registrator" in m.get_text()
    a, b = _ordning(s, "senaste-kommentar", "valda")
    assert a < b
    # Begäran är kvar i Samla handlingar, så ingen länk tillbaka dit.
    assert "Tillbaka till Samla handlingar" not in s.select_one("main").get_text()
    assert s.select_one("details#registrering"), "tillbaka till Ta emot finns"
    n, t = _ordning(s, "nu", "registrering")
    assert n < t, "ovanliga vägar står efter Nästa steg"
