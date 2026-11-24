"""Tester för P3-EXT-03: per-användare självanmält jäv för HUVUDMAN på klagomål och huvudmansanmälan."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from diarium.auth import kod_hash


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _val(db, sql, params=()):
    c = sqlite3.connect(db)
    try:
        r = c.execute(sql, params).fetchone()
        return r[0] if r else None
    finally:
        c.close()


def _logga_in_kod(client, namn, kod):
    client.cookies.clear()
    r = client.post("/inlogg", data={"namn": namn, "token": kod}, follow_redirects=False)
    assert r.status_code == 303, r.text


def test_huvudman_sjalv_jav_klagomal_och_anmalan(env):
    client, db = env
    # Lägg till en andra aktiv HUVUDMAN-ledamot (ej jävig) så vi kan verifiera per-användare-maskning.
    c = sqlite3.connect(db)
    c.execute(
        "INSERT INTO anvandare (namn, epost, roll, aktiv, token_hash) VALUES (?, ?, 'HUVUDMAN', 1, ?)",
        ("Hanna Huvudman", "hanna@exempel.se", kod_hash("hanna-hm-token")),
    )
    c.commit()
    c.close()

    # Registrera ett klagomål till huvudman via HTTP.
    logga_in(client, "ADMIN")
    r_kl = client.post(
        "/api/klagomal",
        data={
            "rubrik": "Klagomål om schema i musik",
            "omrade": "UNDERVISNING",
            "kanal": "E-post",
            "vad": "Hemlig klagomålsdetalj som jävig ledamot inte ska se",
        },
        headers=_csrf(client),
    )
    assert r_kl.status_code == 200, r_kl.text
    kl_aid = r_kl.json()["id"]

    # Hämta eller skapa en huvudmansanmälan via HTTP.
    anm_id = _val(db, "SELECT id FROM huvudman_anmalan ORDER BY id LIMIT 1")
    if not anm_id:
        logga_in(client, "BESLUTSFATTARE")
        kr_aid = _val(db, "SELECT id FROM arende WHERE typ = 'KRANKNING' ORDER BY id LIMIT 1")
        if not kr_aid:
            from diarium.eht_mallar import ALLVAR
            r_kr = client.post(
                "/api/arenden",
                data={"typ": "KRANKNING", "rubrik": "Kränkning på skolgården", "allvar": next(iter(ALLVAR))},
                headers=_csrf(client),
            )
            assert r_kr.status_code in (200, 201), r_kr.text
            kr_aid = r_kr.json()["id"]
        r_hm = client.post(f"/api/eht/arenden/{kr_aid}/huvudman", headers=_csrf(client))
        assert r_hm.status_code in (200, 204), r_hm.text
        anm_id = _val(db, "SELECT id FROM huvudman_anmalan ORDER BY id LIMIT 1")
    assert anm_id is not None

    # Hugo (HUVUDMAN 1) anmäler eget jäv på klagomålet och på anmälan.
    logga_in(client, "HUVUDMAN")
    s_fore = client.get(f"/klagomal/{kl_aid}")
    assert s_fore.status_code == 200 and "sjalv-jav-ruta" in s_fore.text

    r_j1 = client.post(f"/api/klagomal/{kl_aid}/sjalv-jav", headers=_csrf(client))
    assert r_j1.status_code == 200, r_j1.text
    r_j2 = client.post(f"/api/huvudman/{anm_id}/sjalv-jav", headers=_csrf(client))
    assert r_j2.status_code == 200, r_j2.text

    # Hugo ser nu maskad vy på både /klagomal/{id} och /huvudman/{id}, samt dolt på /huvudman och /huvudman/sok.
    s_kl = BeautifulSoup(client.get(f"/klagomal/{kl_aid}").text, "html.parser")
    assert s_kl.find(id="eget-jav-dold") is not None
    assert "Hemlig klagomålsdetalj" not in s_kl.get_text()
    assert "Klagomål om schema i musik" not in s_kl.get_text()

    s_anm = BeautifulSoup(client.get(f"/huvudman/{anm_id}").text, "html.parser")
    assert s_anm.find(id="eget-jav-dold") is not None
    assert s_anm.find(id="uppfoljning") is None

    s_hem = client.get("/huvudman").text
    assert "Dolt (eget jäv anmält)" in s_hem
    assert "Klagomål om schema i musik" not in s_hem
    assert "Klagomål om schema i musik" not in client.get("/huvudman/sok?q=musik").text

    # Hugo kan inte längre ändra klagomålet eller anmälan (403).
    assert client.post(f"/api/klagomal/{kl_aid}/steg", data={"steg": "kvittera"}, headers=_csrf(client)).status_code == 403
    assert client.post(f"/api/huvudman/{anm_id}/last", headers=_csrf(client)).status_code == 403

    # Loggraden för huvudman_jav innehåller inga elevnamn eller personnamn.
    c = sqlite3.connect(db)
    logg_rader = c.execute(
        "SELECT efter, orsak FROM audit_logg WHERE tabell = 'huvudman_jav' ORDER BY id DESC LIMIT 2"
    ).fetchall()
    c.close()
    assert len(logg_rader) == 2
    for efter, orsak in logg_rader:
        assert "Hugo" not in (efter or "") and "Hemlig" not in (efter or "")

    # Hanna (HUVUDMAN 2, ej jävig) ser fortfarande hela klagomålet och hela anmälan!
    _logga_in_kod(client, "Hanna Huvudman", "hanna-hm-token")
    s_kl_hanna = BeautifulSoup(client.get(f"/klagomal/{kl_aid}").text, "html.parser")
    assert s_kl_hanna.find(id="eget-jav-dold") is None
    assert s_kl_hanna.find(id="klagomal") is not None
    assert "Hugo Huvudman" in s_kl_hanna.get_text(" ", strip=True)  # antecknat i jävslistan

    s_anm_hanna = BeautifulSoup(client.get(f"/huvudman/{anm_id}").text, "html.parser")
    assert s_anm_hanna.find(id="eget-jav-dold") is None
    assert s_anm_hanna.find(id="uppfoljning") is not None

    # Andra roller (ADMIN, BESLUTSFATTARE, REVISOR) får 403 på sjalv-jav.
    for roll in ("ADMIN", "BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        assert client.post(f"/api/klagomal/{kl_aid}/sjalv-jav", headers=_csrf(client)).status_code == 403
        assert client.post(f"/api/huvudman/{anm_id}/sjalv-jav", headers=_csrf(client)).status_code == 403
