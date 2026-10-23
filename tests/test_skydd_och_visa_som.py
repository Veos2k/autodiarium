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
    sida = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser")
    reglage = sida.select_one("#skydd input[role=switch][name=skydd]")
    assert reglage is not None and not reglage.has_attr("checked")
    assert sida.select_one("#skydd").get_text(" ", strip=True) == "Nej"
    assert sida.select_one("#skydd-notis") is None
    # Reglaget skickar skydd=1 när det slås på (och inget fält när det slås av).
    r = client.post(f"/api/eht/personer/{pid}/skydd", data={"skydd": "1"}, headers=_h(client))
    assert r.status_code == 200, r.text
    sida = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser")
    assert sida.select_one("#skydd input[role=switch]").has_attr("checked")
    assert sida.select_one("#skydd").get_text(" ", strip=True) == "Ja"
    # Kortet förklarar vad det betyder och vad man ska tänka på.
    notis = sida.select_one("#skydd-notis").get_text(" ", strip=True)
    assert "Inga vårdnadshavare föreslås" in notis and "Tänk på" in notis
    c = sqlite3.connect(db)
    rad = c.execute("SELECT fore, efter, orsak FROM audit_logg WHERE tabell = 'person' AND rad_id = ? AND atgard = 'UPDATE'",
                    (str(pid),)).fetchone()
    c.close()
    assert rad and "skydd" not in " ".join(str(x) for x in rad).lower(), rad
    # Rektorn kan också ändra flaggan.
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/personer/{pid}/skydd", data={}, headers=_h(client)).status_code == 200
    assert rader(db, f"SELECT skydd FROM person WHERE id = {pid}") == 0


def test_revisorn_och_registratorn_kan_inte_satta_flaggan(env):
    client, db = env
    pid = _elev(db)
    for roll in ("REVISOR", "ADMIN"):
        logga_in(client, roll)
        r = client.post(f"/api/eht/personer/{pid}/skydd", data={"skydd": "1"}, headers=_h(client))
        # Ett 403 säger varför och vem som får (användaren 2026-10-23).
        assert r.status_code == 403 and "elevhälsoteamet" in r.json()["detail"], (roll, r.text)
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


def test_handlingen_och_arendet_forklarar_varfor_men_inte_vem(env):
    client, db = env
    hid = _publik_handling(db)
    pid = _elev(db)
    _skydda_handling(db, hid, pid)
    aid = rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}")
    namn = rader(db, f"SELECT namn FROM person WHERE id = {pid}")
    for roll in ("ADMIN", "BESLUTSFATTARE"):
        logga_in(client, roll)
        for url in (f"/handlingar/{hid}", f"/arenden/{aid}"):
            notis = BeautifulSoup(client.get(url).text, "html.parser").select_one("main #skydd-notis")
            text = notis.get_text(" ", strip=True)
            assert "öppna diariet" in text and "Tänk på" in text, (roll, url)
            assert namn not in text
    logga_in(client, "REVISOR")
    assert BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").select_one("#skydd-notis") is None


def test_eht_arendet_visar_vem_for_elevhalsan(env):
    client, db = env
    pid = _elev(db)
    logga_in(client, "EHT")
    r = client.post("/api/arenden", data={"typ": "ELEVHALSA", "rubrik": "Elevärende", "person_id": str(pid)},
                    headers=_h(client))
    assert r.status_code in (200, 201, 204), r.text
    aid = rader(db, "SELECT MAX(id) FROM arende")
    sida = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert sida.select_one("#skydd-notis") is None and sida.select_one("#eht-deltagare .skydd-markor") is None
    _sql(db, "UPDATE person SET skydd = 1 WHERE id = ?", pid)
    sida = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert "Inga vårdnadshavare föreslås" in sida.select_one("#skydd-notis").get_text(" ", strip=True)
    rad = sida.select_one("#eht-deltagare .skydd-markor").find_parent("tr")
    assert rad.select_one(f'a[href="/eht/personer/{pid}"]')


def test_ett_403_sager_varfor(env):
    """Användaren 2026-10-23: "ett 403 säger inget". Felet säger vem som får och vilken roll man har."""
    client, db = env
    logga_in(client, "REVISOR")
    r = client.post("/api/visa-som", data={"anvandare_id": "1"}, headers=_h(client))
    assert r.status_code == 403 and "systemadministratören" in r.json()["detail"]
    # require_role: vem som får, och vilken roll man själv har.
    r = client.post(f"/api/eht/personer/{_elev(db)}/skydd", data={"skydd": "1"}, headers=_h(client))
    assert r.json()["detail"] == ("Det här gör elevhälsoteamet och rektorn (beslutsfattaren). "
                                  "Du är inloggad som revisor."), r.text
    sida = client.get("/installningar", headers={"Accept": "text/html"})
    if sida.status_code == 403:
        text = BeautifulSoup(sida.text, "html.parser").get_text(" ", strip=True)
        assert "Bara registratorn" in text and "Fråga registratorn" in text, text
    # Fel CSRF-kod: en mening att förstå, inte "CSRF mismatch".
    r = client.post("/api/visa-som", data={"anvandare_id": "1"}, headers={"HX-Request": "true", "X-CSRF": "fel"})
    assert r.status_code == 403 and "Ladda om sidan" in r.json()["detail"]


# ---------- Visa som ----------

def _meny(client):
    return BeautifulSoup(client.get("/").text, "html.parser").select_one("header details.kontomeny")


def test_systemadministratoren_ser_sidan_som_bo_men_kan_inte_andra(env):
    client, db = env
    bo, sam = _id(db, "Bo Beslutsfattare"), _id(db, "Sam Systemadmin")
    logga_in(client, "SYSADMIN")
    meny = _meny(client)
    # Namnet öppnar menyn: Mitt konto och Visa som, med rollen efter varje namn.
    assert meny.select_one("summary.anvandare").get_text(" ", strip=True) == "SS Sam Systemadmin"  # initialerna i en rund bricka
    assert meny.select_one('a[href="/mitt-konto"]')
    val = {b.get_text(" ", strip=True): b for b in meny.select("button.kontomeny-val")}
    assert "Bo Beslutsfattare beslutsfattare" in val and not any(k.startswith("Sam ") for k in val)
    assert val["Bo Beslutsfattare beslutsfattare"]["hx-post"] == "/api/visa-som"
    r = client.post("/api/visa-som", data={"anvandare_id": str(bo)}, headers=_h(client))
    assert r.status_code == 204 and r.headers["HX-Redirect"] == "/"
    sida = BeautifulSoup(client.get("/").text, "html.parser")
    assert sida.body.get("data-visa-som") == "Bo Beslutsfattare" and "visa-som" in sida.body["class"]
    meny = sida.select_one("header details.kontomeny.visar-som")
    assert meny.select_one("summary").get_text(" ", strip=True) == "BB Visar som Bo Beslutsfattare"
    assert "inget kan ändras" in meny.select_one(".kontomeny-info").get_text()
    assert meny.select_one("button.kontomeny-tillbaka").get_text(strip=True) == "Tillbaka till Sam Systemadmin"
    assert sida.select_one('nav[aria-label="Huvudmeny"] a[href="/eht"]'), "Bos meny (EHT)"
    # Inget kan ändras: servern säger varför om sidan ändå skickar något.
    r = client.post("/api/konto/tema", data={"tema": ""}, headers=_h(client))
    assert r.status_code == 403 and "Inget kan ändras" in r.json()["detail"]
    # Tillbaka till sig själv.
    assert client.post("/api/visa-som", data={"anvandare_id": ""}, headers=_h(client)).status_code == 204
    sida = BeautifulSoup(client.get("/").text, "html.parser")
    assert sida.body.get("data-visa-som") is None and sida.select_one(".kontomeny.visar-som") is None
    # Loggen: en rad när det började och en när det slutade, med systemadministratören som den som gjorde det.
    c = sqlite3.connect(db)
    rader_ = c.execute("SELECT aktor_id, efter FROM audit_logg WHERE tabell = 'session' ORDER BY id").fetchall()
    c.close()
    assert [r[0] for r in rader_[-2:]] == [str(sam), str(sam)]


def test_andra_roller_har_vanlig_lank_till_mitt_konto(env):
    client, db = env
    for roll in ("ADMIN", "BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        sida = BeautifulSoup(client.get("/").text, "html.parser")
        assert sida.select_one("header details.kontomeny") is None, roll
        assert sida.select_one('header a.anvandare[href="/mitt-konto"]'), roll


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
        r = client.post("/api/visa-som", data={"anvandare_id": str(bo)}, headers=_h(client))
        assert r.status_code == 403 and "Bara systemadministratören" in r.text, (roll, r.status_code)
