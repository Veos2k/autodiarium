"""Tester för P2-EXT-03: massåtgärder på /sok och POST /api/handlingar/massa."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _val(db, sql, params=()):
    c = sqlite3.connect(db)
    try:
        r = c.execute(sql, params).fetchone()
        return r[0] if r else None
    finally:
        c.close()


def _handling_ids(db, antal=3):
    c = sqlite3.connect(db)
    try:
        return [
            r[0]
            for r in c.execute(
                "SELECT id FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL ORDER BY id LIMIT ?",
                (antal,),
            ).fetchall()
        ]
    finally:
        c.close()


def test_sok_visar_massverktyg_bara_for_admin_och_sysadmin(env):
    client, _db = env
    for roll in ("ADMIN", "SYSADMIN"):
        logga_in(client, roll)
        soup = BeautifulSoup(client.get("/sok").text, "html.parser")
        assert soup.find(id="massa-rad") is not None, roll
        assert soup.select("input.massa-check"), roll

    for roll in ("BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        soup = BeautifulSoup(client.get("/sok").text, "html.parser")
        assert soup.find(id="massa-rad") is None, roll
        assert not soup.select("input.massa-check"), roll


def test_massa_process_arende_och_sekretess_med_loggning(env):
    client, db = env
    logga_in(client, "ADMIN")
    hids = _handling_ids(db, 2)
    assert len(hids) == 2

    # 1. Massätt process_kod.
    from diarium.katalog import IHP
    kod = next(iter(IHP))
    logg_fore = rader(db, "SELECT COUNT(*) FROM audit_logg WHERE kanal = 'massa'")
    r = client.post(
        "/api/handlingar/massa",
        json={"handling_ids": hids, "atgard": "process", "process_kod": kod},
        headers=_csrf(client),
    )
    assert r.status_code == 200, r.text
    assert r.json()["uppdaterade"] == 2
    for hid in hids:
        assert _val(db, "SELECT process_kod FROM handling WHERE id = ?", (hid,)) == kod
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE kanal = 'massa'") == logg_fore + 2

    # 2. Masskoppla till ett öppet ärende.
    r_ar = client.post("/api/arenden", data={"rubrik": "Masskopplingstest"}, headers=_csrf(client))
    assert r_ar.status_code in (200, 201), r_ar.text
    aid = r_ar.json()["id"]
    r2 = client.post(
        "/api/handlingar/massa",
        json={"handling_ids": hids, "atgard": "arende", "arende_id": aid},
        headers=_csrf(client),
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["uppdaterade"] == 2
    for hid in hids:
        assert _val(db, "SELECT arende_id FROM handling WHERE id = ?", (hid,)) == aid

    # 3. Massbeställ sekretessförslag.
    r3 = client.post(
        "/api/handlingar/massa",
        json={"handling_ids": hids, "atgard": "sekretess"},
        headers=_csrf(client),
    )
    assert r3.status_code == 200, r3.text
    assert r3.json()["uppdaterade"] >= 1
    for hid in hids:
        assert _val(db, "SELECT sekretess_ai_begard_at FROM handling WHERE id = ?", (hid,)) is not None


def test_massa_validering_maxgrans_och_negativa_roller(env):
    client, db = env
    logga_in(client, "ADMIN")
    hids = _handling_ids(db, 1)

    # Tom lista -> 400 + X-Fel-Falt.
    r_tom = client.post(
        "/api/handlingar/massa",
        json={"handling_ids": [], "atgard": "process", "process_kod": "1.1"},
        headers=_csrf(client),
    )
    assert r_tom.status_code == 400 and r_tom.headers.get("X-Fel-Falt") == "handling_ids"

    # Fler än 50 -> 400 + X-Fel-Falt.
    r_max = client.post(
        "/api/handlingar/massa",
        json={"handling_ids": list(range(1, 55)), "atgard": "sekretess"},
        headers=_csrf(client),
    )
    assert r_max.status_code == 400 and r_max.headers.get("X-Fel-Falt") == "handling_ids"

    # Ogiltig process_kod -> 400 + X-Fel-Falt.
    r_proc = client.post(
        "/api/handlingar/massa",
        json={"handling_ids": hids, "atgard": "process", "process_kod": "99.99"},
        headers=_csrf(client),
    )
    assert r_proc.status_code == 400 and r_proc.headers.get("X-Fel-Falt") == "process_kod"

    # Övriga roller får 403.
    for roll in ("BESLUTSFATTARE", "REVISOR", "EHT", "HUVUDMAN"):
        logga_in(client, roll)
        r = client.post(
            "/api/handlingar/massa",
            json={"handling_ids": hids, "atgard": "sekretess"},
            headers=_csrf(client),
        )
        assert r.status_code == 403, (roll, r.status_code)
