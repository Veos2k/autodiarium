"""Säkerhets- och isoleringsgranskning 2026-11-22:
- Spärrade (25 kap. OSL) och makulerade handlingar får aldrig läsas eller lämnas ut via /tjanst.
- Gallrade, makulerade eller i efterhand 25 kap.-märkta handlingar stängs omedelbart även inom 7-dagarsfönstret.
- Roll- och IDOR-isolering över tjänstebegäran, klagomål (KR1–KR5) och strömmad chatt.
- Inga e-postadresser eller personnamn i loggrador för tjänstebegäran.
"""
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def _skapa_tjanst(db, epost="larare@skolan.example"):
    c = sqlite3.connect(db)
    with c:
        tid = c.execute(
            "INSERT INTO tjanstebegaran (epost, uppdrag, vad, varfor, status, skapad_at) "
            "VALUES (?, 'MENTOR', 'Behöver underlag', 'För samtal', 'NY', '2026-11-20T10:00:00+01:00')",
            (epost,),
        ).lastrowid
    c.close()
    return tid


def _porten_cookie(db, epost):
    from diarium import porten
    from diarium.db import connect
    conn = connect(db)
    try:
        _, kod = porten.skicka_lank(conn, epost, "127.0.0.1", mejla=False)
        sess, _ = porten.oppna(conn, kod)
        return sess
    finally:
        conn.close()


def _en_fil_handling(db):
    c = sqlite3.connect(db)
    r = c.execute(
        "SELECT h.id, f.id FROM handling h JOIN fil f ON f.handling_id = h.id "
        "WHERE f.roll != 'OCR' AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
        "ORDER BY h.id LIMIT 1"
    ).fetchone()
    c.close()
    assert r
    return r


def test_sparrad_25_kap_och_makulerad_stoppas_i_tjanst(env):
    """Spärrade (OSL 25 kap.) och makulerade handlingar får varken läsas via /tjanst/{tid}/fil/{fid} eller lämnas ut."""
    client, db = env
    from diarium import tjanst
    assert tjanst.niva('["OSL 25:1"]') == tjanst.SPARRAD
    assert tjanst.niva('["OSL 25 kap. 1 §"]') == tjanst.SPARRAD

    tid = _skapa_tjanst(db)
    hid, fid = _en_fil_handling(db)

    # Märk handlingen med 25 kap. OSL: även direkt URL-anrop till /tjanst/{tid}/fil/{fid} ska ge 404.
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE handling SET sekretess_lagrum = '[\"OSL 25:1\"]' WHERE id = ?", (hid,))
    c.close()
    for roll in ("EHT", "ADMIN", "BESLUTSFATTARE"):
        logga_in(client, roll)
        assert client.get(f"/tjanst/{tid}/fil/{fid}").status_code == 404, roll

    # Märk handlingen makulerad i stället (utan 25 kap.): ska varken kunna läsas eller lämnas ut.
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE handling SET sekretess_lagrum = NULL, makulerad_at = '2026-11-21T08:00:00Z' WHERE id = ?", (hid,))
    c.close()
    logga_in(client, "ADMIN")
    assert client.get(f"/tjanst/{tid}/fil/{fid}").status_code == 404
    r_beslut = client.post(
        f"/api/tjanst/{tid}/beslut",
        data={"atgard": "lamna", "handling_id": str(hid), "behov": "1"},
        headers=_csrf(client),
    )
    assert r_beslut.status_code == 404


def test_tjanst_atkomst_stangs_vid_gallring_makulering_och_25kap(env):
    """En utlämnad handling i /lamna-in/mina stängs direkt om den gallras, makuleras eller märks 25 kap. OSL."""
    client, db = env
    tid = _skapa_tjanst(db, "anna@skolan.example")
    hid, fid = _en_fil_handling(db)

    # Ge ut handlingen via ordinarie beslut.
    logga_in(client, "ADMIN")
    r = client.post(
        f"/api/tjanst/{tid}/beslut",
        data={"atgard": "lamna", "handling_id": str(hid), "behov": "1"},
        headers=_csrf(client),
    )
    assert r.status_code == 200, r.text

    # Anställd A ser handlingen; Anställd B får 404 (IDOR-skydd).
    sess_a = _porten_cookie(db, "anna@skolan.example")
    sess_b = _porten_cookie(db, "bert@skolan.example")
    client.cookies.clear()
    client.cookies.set("lamna_in", sess_b)
    assert client.get(f"/lamna-in/mina/visa/{tid}/{hid}").status_code == 404
    assert client.get(f"/lamna-in/mina/sida/{tid}/{fid}/1.png").status_code == 404

    client.cookies.set("lamna_in", sess_a)
    assert client.get(f"/lamna-in/mina/visa/{tid}/{hid}").status_code == 200

    # Efter makulering -> omedelbart 404.
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE handling SET makulerad_at = '2026-11-21T10:00:00Z' WHERE id = ?", (hid,))
    c.close()
    assert client.get(f"/lamna-in/mina/visa/{tid}/{hid}").status_code == 404
    assert client.get(f"/lamna-in/mina/sida/{tid}/{fid}/1.png").status_code == 404

    # Återställ makulering, märk gallrad -> 404.
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE handling SET makulerad_at = NULL, gallrad_at = '2026-11-21T10:00:00Z' WHERE id = ?", (hid,))
    c.close()
    assert client.get(f"/lamna-in/mina/visa/{tid}/{hid}").status_code == 404

    # Återställ gallring, märk 25 kap. OSL -> 404.
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE handling SET gallrad_at = NULL, sekretess_lagrum = '[\"OSL 25:1\"]' WHERE id = ?", (hid,))
    c.close()
    assert client.get(f"/lamna-in/mina/visa/{tid}/{hid}").status_code == 404
    assert client.get(f"/lamna-in/mina/sida/{tid}/{fid}/1.png").status_code == 404

    # Loggen för tjänstebegäran får aldrig innehålla e-postadressen.
    c = sqlite3.connect(db)
    rader = c.execute("SELECT fore, efter, orsak FROM audit_logg WHERE tabell = 'tjanstebegaran'").fetchall()
    c.close()
    assert rader and all("anna@skolan.example" not in " ".join(x or "" for x in r) for r in rader)


def test_rollisolering_tjanst_klagomal_och_chatt(env):
    """Rollgränser över /tjanst, /api/klagomal (KR1–KR5) och /api/chat."""
    client, db = env
    tid = _skapa_tjanst(db)
    hid, fid = _en_fil_handling(db)

    # REVISOR och HUVUDMAN (samt oinloggad) kommer inte åt /tjanst eller dess API.
    client.cookies.clear()
    assert client.get("/tjanst", follow_redirects=False).status_code in (303, 401, 403)
    for roll in ("REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.get("/tjanst").status_code == 403, roll
        assert client.get(f"/tjanst/{tid}").status_code == 403, roll
        assert client.get(f"/tjanst/{tid}/fil/{fid}").status_code == 403, roll
        assert client.post(f"/api/tjanst/{tid}/urval", data={"handling_id": str(hid)}, headers=_csrf(client)).status_code == 403, roll
        assert client.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "avsla", "skal": "nej"}, headers=_csrf(client)).status_code == 403, roll

    # HUVUDMAN får aldrig använda /api/chat (varken vanlig eller strömmad).
    logga_in(client, "HUVUDMAN")
    assert client.post("/api/chat", data={"fraga": "hej"}, headers=_csrf(client)).status_code == 403
    assert client.post("/api/chat", data={"fraga": "hej"},
                       headers={**_csrf(client), "Accept": "text/event-stream"}).status_code == 403

    # Klagomål: HUVUDMAN får inte återrapportera åt rektorn (KR2) och BESLUTSFATTARE får inte avsluta (KR3).
    c = sqlite3.connect(db)
    kl_row = c.execute("SELECT arende_id FROM klagomal LIMIT 1").fetchone()
    c.close()
    if kl_row:
        aid = kl_row[0]
        logga_in(client, "HUVUDMAN")
        assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "atgardad", "atgard_text": "klart"},
                           headers=_csrf(client)).status_code == 403
        logga_in(client, "BESLUTSFATTARE")
        assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "avsluta"},
                           headers=_csrf(client)).status_code == 403
        for roll in ("REVISOR", "EHT"):
            logga_in(client, roll)
            assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "kvittera"},
                               headers=_csrf(client)).status_code == 403, roll
