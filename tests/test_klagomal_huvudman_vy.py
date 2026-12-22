"""Acceptanstester för omdesignad klagomålssida för huvudman, synlig tvättad klagomålstext och skriftligt besked
(beslut av användaren 2026-12-16).

Se plan: docs/plan/2026-12-16_klagomal_huvudman_vy.md.
T1: Hela flödet via HTTP. T3: Rollkontroll och noll namn/e-post till HUVUDMAN + REVISOR. T4: Användarsynlig HTML.
"""
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_klagomal import _h  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("klagomal_ai")


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _skapa_klagomal_via_webb(client, db, text, namn="Karin Klagande", kontakt="karin.klagande@example.se"):
    """Skapa ett klagomål riktat direkt till huvudman via webbformuläret (/klagomal/lamna), som skapar en PDF-handling."""
    _byt(client, "ADMIN")
    r = client.post(
        "/klagomal/lamna",
        data={
            "steg1": "BRADSKANDE",
            "mottagare": "HUVUDMAN",
            "enhet": "Grundskola",
            "omrade": "LOKALER",
            "text": text,
            "namn": namn,
            "kontakt": kontakt,
        },
        headers=_h(client),
    )
    assert r.status_code == 200, r.text[:400]
    aid = sqlite3.connect(db).execute("SELECT MAX(arende_id) FROM klagomal").fetchone()[0]
    assert aid is not None
    return aid


def test_huvudman_ser_sjalva_klagomalstexten_och_beslutsfokuserad_layout(env):
    """Huvudmannen ser direkt fokus-kort, själva klagomålstexten (utan namn/e-post), rektorns yttrande öppet och
    kan besluta samt skicka besked via e-post utan att klagandens adress visas."""
    from diarium import epost

    client, db = env
    klagomal_text = "Belysningen på gångvägen från busshållplatsen har varit trasig i fem veckor. Det är beckmörkt."
    aid = _skapa_klagomal_via_webb(client, db, klagomal_text)

    # Styrelsen begär yttrande, rektorn svarar, styrelsen tar fram underlag.
    _byt(client, "HUVUDMAN")
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "kvittera"}, headers=_h(client)).status_code == 200
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "jav_kontrollera"}, headers=_h(client)).status_code == 200
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "begar_yttrande", "yttrande_senast": "2027-06-01"},
                       headers=_h(client)).status_code == 200

    _byt(client, "BESLUTSFATTARE")
    yttrande = "Skolan har felanmält belysningen till kommunen två gånger och satt upp tillfällig lampa vid entrén."
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "yttrande", "yttrande_text": yttrande},
                       headers=_h(client)).status_code == 200

    # Huvudmannen öppnar /klagomal/{aid}: ska direkt se fokus, klagomålstext och yttrande — inga namn/e-post.
    _byt(client, "HUVUDMAN")
    s = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser")
    main = s.select_one("main")
    hela = main.get_text(" ", strip=True)

    # T4: Fokuskort överst, själva klagomålstexten synlig direkt, rektorns yttrande direkt synligt.
    assert main.select_one("#klagomal-fokus") is not None
    text_ruta = main.select_one("#klagomal-text")
    assert text_ruta is not None
    assert "Belysningen på gångvägen" in text_ruta.get_text(" ")
    # Ändrat medvetet (P4, docs/plan/2026-12-22_granskning_design.md): stegen är en enda synlig lista med formuläret i
    # samma rad, i stället för fyra delar och en hopfälld lista. Den står efter klagomålet, så texten knuffas inte ned.
    assert "tillfällig lampa vid entrén" in main.select_one("#steg-svar").get_text(" ")
    assert main.select("ol.klagomal-steg.steg-tidslinje > li")
    assert str(main).index('id="klagomal-text"') < str(main).index('id="klagomal-stegen"')

    # T3: Klagandens namn och e-post visas ALDRIG för huvudmannen (regel H1/H6).
    assert "Karin Klagande" not in hela
    assert "karin.klagande@example.se" not in hela

    # Underlaget innehåller också själva klagomålstexten.
    from diarium import klagomal as _kl
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    md = _kl.underlag_markdown(c, aid)
    assert "Belysningen på gångvägen" in md
    assert "karin.klagande@example.se" not in md
    c.close()

    # Styrelsen fattar beslut.
    r_bes = client.post(
        f"/api/klagomal/{aid}/steg",
        data={
            "steg": "beslut",
            "beslut_typ": "INGA_BRISTER",
            "beslut_motivering": "Skolan har agerat skyndsamt mot fastighetsägaren och satt upp tillfällig belysning.",
            "beslutsform": "SAMMANTRADE",
            "protokoll": "Protokoll 2026:9 § 4",
        },
        headers=_h(client),
    )
    assert r_bes.status_code == 200, r_bes.text

    # Efter beslut syns besked-formuläret med förifylld beskedstext, och klagandens e-post visas fortfarande inte.
    s2 = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser")
    besked_form = s2.select_one("#klagomal-besked-form")
    assert besked_form is not None
    assert "karin.klagande@example.se" not in s2.select_one("main").get_text(" ")
    ta = besked_form.select_one("textarea[name='besked_text']")
    assert ta is not None and "Inga brister" in ta.get_text()

    # T3: Revisorn ser varken klagomålstext eller beskedstext.
    _byt(client, "REVISOR")
    s_rev = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").get_text(" ")
    assert "Belysningen på gångvägen" not in s_rev
    assert "tillfällig lampa vid entrén" not in s_rev

    # Styrelsen skickar besked via e-post automatiskt.
    _byt(client, "HUVUDMAN")
    skickat = []
    orig_inst = epost.installd
    orig_skicka = epost.skicka
    epost.installd = lambda: True
    epost.skicka = lambda till, amne, text, **k: skickat.append((till, amne, text)) or ""
    try:
        r_sk = client.post(
            f"/api/klagomal/{aid}/steg",
            data={
                "steg": "aterkoppling",
                "besked_satt": "EPOST",
                "besked_text": "Styrelsen har prövat klagomålet och bedömer att skolan hanterat ärendet korrekt.",
            },
            headers=_h(client),
        )
    finally:
        epost.installd = orig_inst
        epost.skicka = orig_skicka

    assert r_sk.status_code == 200, r_sk.text
    assert len(skickat) == 1
    assert skickat[0][0] == "karin.klagande@example.se"
    assert "prövat klagomålet" in skickat[0][2]

    # Beskedets status och text visas på sidan och e-postadressen läcker inte i loggen.
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    rad = c.execute("SELECT besked_satt, besked_text, aterkoppling_at FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()
    assert rad["besked_satt"] == "EPOST"
    assert "prövat klagomålet" in (rad["besked_text"] or "")
    assert rad["aterkoppling_at"] is not None
    logg_traff = c.execute("SELECT COUNT(*) FROM audit_logg WHERE efter LIKE '%karin.klagande%' OR efter LIKE '%prövat klagomålet%'").fetchone()[0]
    assert logg_traff == 0
    c.close()


def test_besked_utan_epost_notifierar_registratorn(env):
    """När klaganden saknar e-postadress sparas beskedet och registratorn (ADMIN) får en notis att skicka det."""
    client, db = env
    aid = _skapa_klagomal_via_webb(client, db, "Ljudnivån i matsalen är alldeles för hög under lunchen.", namn="", kontakt="")

    _byt(client, "HUVUDMAN")
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "begar_yttrande"}, headers=_h(client)).status_code == 200
    _byt(client, "BESLUTSFATTARE")
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "yttrande", "yttrande_text": "Ljuddämpande plattor beställda."},
                       headers=_h(client)).status_code == 200
    _byt(client, "HUVUDMAN")
    assert client.post(
        f"/api/klagomal/{aid}/steg",
        data={"steg": "beslut", "beslut_typ": "INGA_BRISTER", "beslutsform": "SAMMANTRADE"},
        headers=_h(client),
    ).status_code == 200

    # Begäran om EPOST utan klagande-e-post faller mjukt tillbaka på REGISTRATOR och notifierar ADMIN.
    r = client.post(
        f"/api/klagomal/{aid}/steg",
        data={
            "steg": "aterkoppling",
            "besked_satt": "REGISTRATOR",
            "besked_text": "Tack för ditt klagomål. Skolan har beställt ljuddämpning till matsalen.",
        },
        headers=_h(client),
    )
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    rad = c.execute("SELECT besked_satt, besked_text FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()
    assert rad["besked_satt"] == "REGISTRATOR"
    assert "ljuddämpning" in (rad["besked_text"] or "")
    notis = c.execute("SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND skal = 'klagomal_besked_skicka' AND lank LIKE ?",
                      (f"/arenden/{aid}%",)).fetchone()[0]
    assert notis >= 1
    c.close()


def test_varje_formular_star_i_sitt_steg_och_javet_kommer_fore_beredaren(env):
    """P4 (2026-12-22): en lista, det som är nu är öppet, och knappen överst leder till det steget."""
    client, db = env
    aid = _skapa_klagomal_via_webb(client, db, "Ventilationen i slöjdsalen fungerar inte.")
    _byt(client, "HUVUDMAN")
    for steg, falt in (("kvittera", {}), ("jav_kontrollera", {})):
        s = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser")
        nu = s.select("#klagomal-stegen li.nu")
        assert len(nu) == 1 and nu[0].select_one(f"input[name=steg][value={steg}]"), steg
        assert not nu[0].select_one(f"input[value={steg}]").find_parent("details"), "steget som är nu är inte hopfällt"
        assert s.select_one("#klagomal-fokus a.knapp")["href"] == "#" + nu[0]["id"]
        assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": steg, **falt}, headers=_h(client)).status_code == 200
    s = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser")
    assert s.select_one("#klagomal-stegen li.nu")["id"] == "steg-beredare"
    assert s.select_one("#steg-beslut details form.klagomal-beslut"), "ett senare steg går att göra i förväg, hopfällt"


def test_ett_klagomal_som_inte_gar_att_lasa_har_ett_besked_och_inga_formular(env):
    """P4 (2026-12-22): förut stod väntetexten fem gånger, och styrelsen kunde kvittera ett klagomål som ingen läst."""
    import asyncio
    from diarium import klagomal
    client, db = env
    aid = _skapa_klagomal_via_webb(client, db, "Ventilationen i slöjdsalen fungerar inte.")
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    c.execute("UPDATE klagomal SET anonym = NULL WHERE arende_id = ?", (aid,))  # som innan AI-stödet har svarat
    c.execute("DELETE FROM notis WHERE skal = 'klagomal_lasbart'")
    c.commit()
    _byt(client, "HUVUDMAN")
    main = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser").select_one("main")
    text = main.get_text(" ", strip=True)
    assert "Klagomålet går inte att läsa än" in text and "Du får ett meddelande när du kan läsa den" in text
    assert main.select_one("#klagomal-innehall") is None and main.select_one("#klagomal-fokus a.knapp") is None
    assert not main.select("#klagomal-stegen form") and "Ventilationen" not in text
    assert klagomal.VANTAR not in text
    # Meddelandet som sidan lovar kommer när texten är klar, och bara en gång.
    antal = lambda: c.execute("SELECT COUNT(*) FROM notis WHERE skal = 'klagomal_lasbart' AND lank = ?",  # noqa: E731
                              (f"/klagomal/{aid}",)).fetchone()[0]
    c.execute("UPDATE klagomal SET anonym = NULL WHERE arende_id = ?", (aid,))  # sidan ovan bad AI-stödet om texten
    c.execute("DELETE FROM notis WHERE skal = 'klagomal_lasbart'")
    c.commit()
    klagomal.notifiera_styrelsen_om_klar(c, aid)
    assert antal() == 0
    asyncio.run(klagomal.anonymisera(c, aid))
    klagomal.notifiera_styrelsen_om_klar(c, aid)
    n = antal()
    assert n >= 1
    klagomal.notifiera_styrelsen_om_klar(c, aid)
    assert antal() == n
    c.close()
