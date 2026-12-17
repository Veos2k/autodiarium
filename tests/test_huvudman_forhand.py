"""Tester för förhandsgranskning, ändring, nedåt-omprövning och bekräftelseruta före anmälan till huvudman (beslut av användaren 2026-12-16).

Se plan: docs/plan/2026-12-16_huvudman_forhand.md.
"""
import json

from bs4 import BeautifulSoup
from test_ui_flows import env, logga_in  # noqa: F401


def _skapa_allvarligt_krankningsarende(client, db):
    """Skapa ett kränkningsärende via HTTP där lagen kräver anmälan till huvudman."""
    from test_eht import byt
    from test_eht_huvudman import INFORMERA, nytt_krankningsarende, skicka, uppgift
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    byt(client, "BESLUTSFATTARE")
    return aid


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def test_forhand_visas_kraver_bekraftelse_och_stoder_andringar(env):
    """Rektorn ser exakt förhandsgranskning, måste kryssa i granskning och kan ändra fält före utskick."""
    from diarium.db import connect
    client, db = env
    aid = _skapa_allvarligt_krankningsarende(client, db)

    # T4: Förhandsgranskning, ändringsruta, bekräftelseruta och ingen kringgående direktknapp i tabellen.
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    forhand = s.select_one("#huvudman-forhand")
    assert forhand is not None
    assert "Så här ser anmälan ut för huvudman" in forhand.get_text(" ")
    assert "Upprepad kränkning" in forhand.get_text(" ")
    assert "2026-10-20" in forhand.get_text(" ")
    assert s.select_one("input#huvudman-granskad[name='granskad'][required]") is not None
    assert s.select_one("details#huvudman-andra") is not None
    # Tabellen länkar till granskningsrutan i stället för att skicka blint.
    rad = next(tr for tr in s.select("#eht-uppgifter tbody tr") if "skollagen 6 kap. 10 §" in tr.get_text(" "))
    assert rad.select_one('a[href="#huvudman-ruta"]') is not None
    assert not rad.select('button[hx-post*="/huvudman"]')

    # Servern nekar formulärutskick utan granskningsbekräftelse (400 + X-Fel-Falt).
    r_nej = client.post(
        f"/api/eht/arenden/{aid}/huvudman",
        data={"granska_krav": "1", "datum": "2026-10-21", "allvar": "Upprepad kränkning", "utredning_startad": "Ja"},
        headers=_csrf(client),
    )
    assert r_nej.status_code == 400
    assert r_nej.headers.get("X-Fel-Falt") == "granskad"

    # T1: Med granskningsbekräftelse + ändrade uppgifter skickas de granskade värdena till huvudman.
    r_ok = client.post(
        f"/api/eht/arenden/{aid}/huvudman",
        data={
            "granska_krav": "1",
            "granskad": "1",
            "datum": "2026-10-21",
            "allvar": "Allvarlig kränkning",
            "utredning_startad": "Ja",
        },
        headers=_csrf(client),
    )
    assert r_ok.status_code == 200, r_ok.text

    conn = connect(db)
    try:
        hm = conn.execute("SELECT id, data FROM huvudman_anmalan WHERE arende_id = ? AND sort = 'KRANKNING'", (aid,)).fetchone()
        assert hm is not None
        d = json.loads(hm["data"])
        assert d["datum"] == "2026-10-21"
        assert d["allvar"] == "Allvarlig kränkning"
        assert d["utredning_startad"] == "Ja"
        rid = hm["id"]
    finally:
        conn.close()

    # T4: Huvudmannen ser exakt samma värden på /huvudman/{rid}.
    logga_in(client, "HUVUDMAN")
    s_hm = BeautifulSoup(client.get(f"/huvudman/{rid}").text, "html.parser")
    text_hm = s_hm.select_one("#huvudman-anmalan").get_text(" ")
    assert "2026-10-21" in text_hm
    assert "Allvarlig kränkning" in text_hm

    # T3: EHT får inte skicka anmälan till huvudman.
    logga_in(client, "EHT")
    r_eht = client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granska_krav": "1", "granskad": "1"}, headers=_csrf(client))
    assert r_eht.status_code == 403


def test_rektor_kan_omprova_nedat_om_det_inte_ska_anmalas(env):
    """Om rektorn vid granskning bedömer att händelsen är enstaka/mindre allvarlig kan anmälningskravet tas bort."""
    client, db = env
    aid = _skapa_allvarligt_krankningsarende(client, db)

    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s.select_one("details#huvudman-ej-anmala") is not None

    r = client.post(
        f"/api/eht/arenden/{aid}/allvar",
        data={"allvar": "Eleven upplever sig kränkt", "skal": "Mindre enstaka konflikt som löstes direkt på rasten."},
        headers=_csrf(client),
    )
    assert r.status_code == 200, r.text

    s2 = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert s2.select_one("#huvudman-behovs-inte") is not None
    assert s2.select_one("#huvudman-skicka") is None


def test_tom_post_utan_granskad_nekas_ocksa(env):
    """Ett tomt POST (eller bara orelaterade fält) till /huvudman måste också kräva granskad=1 (granskningen 2026-12-17)."""
    from diarium.db import connect
    client, db = env
    aid = _skapa_allvarligt_krankningsarende(client, db)

    for data in ({}, {"granska_krav": "1"}, {"datum": "2026-10-21"}):
        r = client.post(f"/api/eht/arenden/{aid}/huvudman", data=data, headers=_csrf(client))
        assert r.status_code == 400, (data, r.status_code, r.text[:200])
        assert r.headers.get("X-Fel-Falt") == "granskad"

    conn = connect(db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM huvudman_anmalan WHERE arende_id = ?", (aid,)).fetchone()[0] == 0
    finally:
        conn.close()
