"""Rättelserna efter slutgranskningen 2026-10-17 (docs/test/2026-10-17_slutgranskning.md).

Ett test per fynd som går att pröva utan webbläsare. Numren (H1, M5 ...) är rapportens.
"""
import email.utils
import os
import sqlite3
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _db(env):
    from diarium.db import connect
    return connect(env[1])


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf")}


def test_h1_mejllosenordet_hamnar_aldrig_i_loggen(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    r = client.put("/api/installningar", json={"smtp_pass": "hemligt-123"}, headers=_csrf(client))
    assert r.status_code == 400
    from diarium.db import logg
    conn = _db(env)
    with conn:
        logg(conn, "ANVANDARE", "UPDATE", "installning", "smtp_pass", fore="gammalt-456", efter="hemligt-789")
    alla = " ".join(str(v) for rad in conn.execute("SELECT fore, efter FROM audit_logg") for v in rad)
    assert "hemligt" not in alla and "gammalt-456" not in alla


def test_h1_trasig_json_ger_400(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    r = client.put("/api/installningar", content=b"{inte json", headers={**_csrf(client), "Content-Type": "application/json"})
    assert r.status_code == 400


def test_h2_sista_dagen_kommer_med_i_statistiken(env):
    from diarium.statistik import handlingar_per_period
    conn = _db(env)
    with conn:
        conn.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning) "
                     "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2031-03-10T15:00:00+01:00', 'Prov')")
    m = handlingar_per_period(conn, "2031-03-10", "2031-03-10", "manad")
    assert sum(m["serier"][0][1]) == 1


def test_h3_tom_bevarandetid_bevaras_for_alltid(env):
    from diarium.service import berakna_bevaras_till, plus_ar
    conn = _db(env)
    kod = conn.execute("SELECT kod FROM process LIMIT 1").fetchone()[0]
    with conn:
        conn.execute("UPDATE process SET bevarandetid_ar = NULL WHERE kod = ?", (kod,))
    assert berakna_bevaras_till(conn, kod, "2027-05-01T10:00:00+02:00") is None
    # M6: 29 februari plus sju år blir 28 februari, inget fel.
    assert plus_ar(datetime(2028, 2, 29), 7) == datetime(2035, 2, 28)


def test_m3_systemadminen_ser_statistiken(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    assert client.get("/statistik", follow_redirects=False).status_code == 200


@pytest.mark.parametrize("url", ["/statistik?fran=INTE-ETT-DATUM", "/statistik?till=2027-13-45",
                                 "/granskning?antal=x&seed=y", "/sok?q=" + "(" * 1000 + "a" + ")" * 1000,
                                 "/sok?q=a&sida=99999999999999999999999"])
def test_m9_m10_konstiga_parametrar_ger_ingen_500(env, url):
    client, _ = env
    logga_in(client, "BESLUTSFATTARE")
    assert client.get(url, follow_redirects=False).status_code < 500


def test_m19_api_dokumentationen_ar_inte_oppen(env):
    client, _ = env
    for url in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(url, follow_redirects=False).status_code != 200


def test_m5_granska_en_handling_som_inte_finns(env):
    client, _ = env
    logga_in(client, "ADMIN")
    r = client.post("/api/granska", json={"handling_ids": [999999]}, headers=_csrf(client))
    assert r.status_code == 400


def test_m7_datum_i_framtiden_och_samma_minut(env):
    from diarium.service import handling_andra
    conn = _db(env)
    hid, datum = conn.execute("SELECT id, COALESCE(inkom_at, upprattad_at) FROM handling "
                              "WHERE gallrad_at IS NULL AND inkom_at LIKE '%:%:%' LIMIT 1").fetchone()
    with pytest.raises(ValueError, match="framtiden"):
        handling_andra(conn, hid, {"datum": "2999-01-01T10:00"})
    # M13: formuläret visar bara minuter. Samma minut är ingen ändring av datumet.
    andrat = handling_andra(conn, hid, {"datum": datetime.fromisoformat(datum).astimezone(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%dT%H:%M")}, spara=False)
    assert "datum" not in andrat


def test_m29_samma_mejl_blir_en_handling(env):
    from diarium.intake import ingest
    from diarium.store import get_store
    conn = _db(env)
    mejl = (f"From: a@example.se\r\nTo: skolan@example.se\r\nSubject: Prov\r\n"
            f"Message-ID: <prov-{os.getpid()}@example.se>\r\nDate: {email.utils.formatdate()}\r\n\r\nHej\r\n").encode()
    a = ingest(conn, get_store(), mejl, "a.eml", "application/eml")
    assert ingest(conn, get_store(), mejl, "a.eml", "application/eml") == a
    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            conn.execute("INSERT INTO handling (riktning, allman_status, kanal, beskrivning, kalla_ref) "
                         "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '', ?)", (f"<prov-{os.getpid()}@example.se>",))


def test_engangslanken_kan_bara_anvandas_en_gang(env):
    from diarium import konto
    conn = _db(env)
    with conn:
        conn.execute("INSERT INTO aktivering (anvandare_id, typ, epost, hash, gjord_for, skapad_at, foresl_at) "
                     "VALUES (1, 'LANK', 'a@example.se', 'x', 'LOSEN', '2027-01-01 00:00:00', '2027-01-01 00:00:00')")
    rad = conn.execute("SELECT * FROM aktivering WHERE hash = 'x'").fetchone()
    assert konto.forbrauka(conn, rad) is True
    assert konto.forbrauka(conn, rad) is False


def test_diagrammets_text_ar_skyddad_och_syns_i_morka_teman():
    from diarium.diagram import stapel
    svg = stapel([("<b>", [1, 2])], ["<i>", "x"], "<script>")
    assert "<script>" not in svg and "<b>" not in svg and "&lt;i&gt;" in svg
    assert 'fill="currentColor"' in svg
