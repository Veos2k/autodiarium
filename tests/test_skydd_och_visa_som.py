"""Skyddade personuppgifter och "visa som" (användaren 2026-10-23).

Skydd: en tyst flagga på personen (ja eller nej). Den syns på Elevkortet och när något ska lämnas ut, och gör att
systemet agerar själv. Visa som: systemadministratören ser Autodiarium som en annan användare, utan att kunna ändra något.
HTTP-tester (AGENTS.md T1) med negativa roller (T3), och kontroller i rätt avsnitt av sidan (T4).
"""
import sqlite3

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_bladdra import _publik_handling


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _sql(db, sql, *par):
    c = sqlite3.connect(db)
    with c:
        c.execute(sql, par)
    c.close()


def _id(db, namn):
    return rader(db, f"SELECT id FROM anvandare WHERE namn = '{namn}'")


def _elev(db):
    return rader(db, "SELECT MIN(id) FROM person WHERE typ = 'ELEV' AND aktiv = 1")


def _skydda_handling(db, hid, pid):
    """Handlingen hör till ett ärende där eleven är deltagare (förutsättning, inte det som prövas)."""
    aid = rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}")
    if not aid:
        aid = rader(db, "SELECT MIN(id) FROM arende WHERE typ NOT LIKE 'BEGARAN%'")
        _sql(db, "UPDATE handling SET arende_id = ? WHERE id = ?", aid, hid)
    _sql(db, "INSERT INTO arende_deltagare (arende_id, roll, namn, person_id) VALUES (?, 'ELEV', 'Elev', ?)", aid, pid)
    _sql(db, "UPDATE person SET skydd = 1 WHERE id = ?", pid)


def _begaran_med_handling(db):
    return rader(db, "SELECT MIN(b.id) FROM begaran b WHERE b.status = 'NY' AND EXISTS "
                     "(SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")


# ---------- Skyddade personuppgifter ----------

def test_elevkortet_satter_flaggan_och_loggen_sager_inte_vilken(env):
    client, db = env
    pid = _elev(db)
    logga_in(client, "EHT")
    kort = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser").select_one("#skydd")
    assert kort.get_text(" ", strip=True).startswith("Nej")
    r = client.post(f"/api/eht/personer/{pid}/skydd", data={"skydd": "1"}, headers=_h(client))
    assert r.status_code == 200, r.text
    kort = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser").select_one("#skydd")
    assert kort.get_text(" ", strip=True).startswith("Ja")
    assert kort.select_one("input[name=skydd]")["value"] == "0", "knappen tar bort flaggan"
    c = sqlite3.connect(db)
    rad = c.execute("SELECT fore, efter, orsak FROM audit_logg WHERE tabell = 'person' AND rad_id = ? AND atgard = 'UPDATE'",
                    (str(pid),)).fetchone()
    c.close()
    assert rad and "skydd" not in " ".join(str(x) for x in rad).lower(), rad
    # Rektorn kan också ändra flaggan.
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/personer/{pid}/skydd", data={"skydd": "0"}, headers=_h(client)).status_code == 200
    assert rader(db, f"SELECT skydd FROM person WHERE id = {pid}") == 0


def test_revisorn_och_registratorn_kan_inte_satta_flaggan(env):
    client, db = env
    pid = _elev(db)
    for roll in ("REVISOR", "ADMIN"):
        logga_in(client, roll)
        r = client.post(f"/api/eht/personer/{pid}/skydd", data={"skydd": "1"}, headers=_h(client))
        assert r.status_code == 403, (roll, r.status_code)
    assert rader(db, f"SELECT skydd FROM person WHERE id = {pid}") == 0


def test_begaran_varnar_och_bara_den_med_delegation_beslutar(env):
    client, db = env
    bid = _begaran_med_handling(db)
    hid = rader(db, f"SELECT MIN(handling_id) FROM begaran_handling WHERE begaran_id = {bid}")
    logga_in(client, "ADMIN")
    sida = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert sida.select_one("#skydd-notis") is None, "ingen varning utan skydd"
    _skydda_handling(db, hid, _elev(db))
    sida = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    text = sida.select_one("#skydd-notis").get_text(" ", strip=True)
    assert "skyddade personuppgifter" in text and "21 kap. 3" in text
    # Varningen säger inte vem.
    assert rader(db, f"SELECT namn FROM person WHERE id = {_elev(db)}") not in text
    # Registratorn (utan delegation) får inte lämna ut, inte ens utan maskning.
    r = client.post(f"/api/begaran/{bid}/beslut", data={"typ": "UTLAMNANDE"}, headers=_h(client))
    assert r.status_code == 403 and "skyddade personuppgifter" in r.text
    # Rektorn ser varningen på beslutssidan.
    logga_in(client, "BESLUTSFATTARE")
    sida = BeautifulSoup(client.get(f"/beslut/{bid}").text, "html.parser")
    assert "skyddade personuppgifter" in sida.select_one("#skydd-notis").get_text(" ", strip=True)
    # Revisorn ser varken begäran eller varningen.
    logga_in(client, "REVISOR")
    assert client.get(f"/begaran/{bid}", follow_redirects=False).status_code == 403


def test_oppet_diarium_visar_inte_handlingen(env):
    client, db = env
    anonym = TestClient(client.app)
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"},
                       headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 204
    hid = _publik_handling(db)
    assert anonym.get(f"/oppet/handlingar/{hid}").status_code == 200
    _skydda_handling(db, hid, _elev(db))
    assert anonym.get(f"/oppet/handlingar/{hid}").status_code == 404
    assert f"/oppet/handlingar/{hid}" not in anonym.get("/oppet").text


def test_inga_vardnadshavare_foreslas_for_en_elev_med_skydd(env):
    client, db = env
    from diarium.db import connect
    from diarium.eht import deltagar_forslag
    elev = rader(db, "SELECT MIN(elev_id) FROM person_vardnadshavare")
    aid = rader(db, "SELECT MIN(id) FROM arende WHERE typ NOT LIKE 'BEGARAN%'")
    _sql(db, "INSERT INTO arende_deltagare (arende_id, roll, namn, person_id) VALUES (?, 'ELEV', 'Elev', ?)", aid, elev)
    conn = connect(db)
    try:
        assert deltagar_forslag(conn, {"id": aid, "oklara_namn": None})[1], "utan skydd föreslås vårdnadshavarna"
        conn.execute("UPDATE person SET skydd = 1 WHERE id = ?", (elev,))
        conn.commit()
        assert deltagar_forslag(conn, {"id": aid, "oklara_namn": None})[1] == []
    finally:
        conn.close()


def test_ai_stodet_far_bara_veta_att_skydd_finns(env):
    client, db = env
    from diarium.db import connect
    from diarium.service import handling_hamta
    hid = _publik_handling(db)
    conn = connect(db)
    try:
        assert "skyddade_personuppgifter" not in handling_hamta(conn, hid)
    finally:
        conn.close()
    pid = _elev(db)
    _skydda_handling(db, hid, pid)
    conn = connect(db)
    try:
        h = handling_hamta(conn, hid)
    finally:
        conn.close()
    assert h["skyddade_personuppgifter"] is True
    assert rader(db, f"SELECT namn FROM person WHERE id = {pid}") not in str(h)


# ---------- Visa som ----------

def test_systemadministratoren_ser_sidan_som_bo_men_kan_inte_andra(env):
    client, db = env
    bo, sam = _id(db, "Bo Beslutsfattare"), _id(db, "Sam Systemadmin")
    logga_in(client, "SYSADMIN")
    sida = BeautifulSoup(client.get("/").text, "html.parser")
    val = sida.select_one("header form.visa-som select[name=anvandare_id]")
    assert val.select_one(f'option[value="{bo}"]').get_text(strip=True) == "Bo Beslutsfattare (beslutsfattare)"
    assert val.select_one(f'option[value="{sam}"]') is None, "inte sig själv"
    r = client.post("/api/visa-som", data={"anvandare_id": str(bo)}, headers=_h(client))
    assert r.status_code == 204 and r.headers["HX-Redirect"] == "/"
    sida = BeautifulSoup(client.get("/").text, "html.parser")
    assert "Bo Beslutsfattare" in sida.select_one("#visa-som-notis").get_text(" ", strip=True)
    assert sida.select_one("header a.anvandare").get_text(strip=True) == "Bo Beslutsfattare"
    assert sida.select_one('nav[aria-label="Huvudmeny"] a[href="/eht"]'), "Bos meny (EHT)"
    # Inget kan ändras medan man ser sidan som Bo.
    r = client.post("/api/konto/tema", data={"tema": ""}, headers=_h(client))
    assert r.status_code == 403 and "Inget kan ändras" in r.text
    # Tillbaka till sig själv.
    assert client.post("/api/visa-som", data={"anvandare_id": ""}, headers=_h(client)).status_code == 204
    sida = BeautifulSoup(client.get("/").text, "html.parser")
    assert sida.select_one("#visa-som-notis") is None
    assert sida.select_one("header a.anvandare").get_text(strip=True) == "Sam Systemadmin"
    # Loggen: en rad när det började och en när det slutade, med systemadministratören som den som gjorde det.
    c = sqlite3.connect(db)
    rader_ = c.execute("SELECT aktor_id, efter FROM audit_logg WHERE tabell = 'session' ORDER BY id").fetchall()
    c.close()
    assert [r[0] for r in rader_[-2:]] == [str(sam), str(sam)]


def test_som_elevhalsan_loggas_lasningen_pa_systemadministratoren(env):
    client, db = env
    eva, sam = _id(db, "Eva Elevhälsa"), _id(db, "Sam Systemadmin")
    pid = _elev(db)
    logga_in(client, "SYSADMIN")
    assert client.post("/api/visa-som", data={"anvandare_id": str(eva)}, headers=_h(client)).status_code == 204
    assert client.get("/", follow_redirects=False).headers["location"] == "/eht", "Evas vy: bara EHT"
    assert client.get(f"/eht/personer/{pid}").status_code == 200
    c = sqlite3.connect(db)
    rad = c.execute("SELECT aktor_id, kanal FROM audit_logg WHERE tabell = 'person' AND rad_id = ? AND atgard = 'READ' "
                    "ORDER BY id DESC", (str(pid),)).fetchone()
    c.close()
    assert rad[0] == str(sam) and rad[1].startswith("visa som"), rad
    # Inte heller som Eva går det att ändra något.
    assert client.post(f"/api/eht/personer/{pid}/skydd", data={"skydd": "1"}, headers=_h(client)).status_code == 403
    assert client.post("/api/visa-som", data={"anvandare_id": ""}, headers=_h(client)).status_code == 204


def test_bara_systemadministratoren_kan_visa_som(env):
    client, db = env
    bo = _id(db, "Bo Beslutsfattare")
    for roll in ("ADMIN", "BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        assert BeautifulSoup(client.get("/").text, "html.parser").select_one("form.visa-som") is None, roll
        r = client.post("/api/visa-som", data={"anvandare_id": str(bo)}, headers=_h(client))
        assert r.status_code == 403 and "Bara systemadministratören" in r.text, (roll, r.status_code)
