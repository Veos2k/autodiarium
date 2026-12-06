"""Skyddade personuppgifter och "visa som" (användaren 2026-10-23).
HTTP-tester (AGENTS.md T1) med negativa roller (T3), och kontroller i rätt avsnitt av sidan (T4)."""
import sqlite3

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from test_bladdra import _publik_handling
from test_ui_flows import env, logga_in, rader  # noqa: F401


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
    aid = rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}")
    if not aid:
        aid = rader(db, "SELECT MIN(id) FROM arende WHERE typ NOT LIKE 'BEGARAN%'")
        _sql(db, "UPDATE handling SET arende_id = ? WHERE id = ?", aid, hid)
    _sql(db, "INSERT INTO arende_deltagare (arende_id, roll, namn, person_id) VALUES (?, 'ELEV', 'Elev', ?)", aid, pid)
    _sql(db, "UPDATE person SET skydd = 1 WHERE id = ?", pid)


def _begaran_med_handling(db):
    return rader(db, "SELECT MIN(b.id) FROM begaran b WHERE b.status = 'NY' AND EXISTS "
                     "(SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")


def test_skyddade_personuppgifter_elevkort_eht_forslag_och_403(env):
    """Elevkortets reglage + tyst logg, EHT-ärende, inga vårdnadshavarförslag, och förklarande 403-svar."""
    from diarium.db import connect
    from diarium.eht import deltagar_forslag
    client, db = env
    pid = _elev(db)

    # 1. T3: REVISOR och ADMIN kan inte sätta skydd; 403 förklarar vem som får och vilken roll man har.
    for roll in ("REVISOR", "ADMIN"):
        logga_in(client, roll)
        r = client.post(f"/api/eht/personer/{pid}/skydd", data={"skydd": "1"}, headers=_h(client))
        assert r.status_code == 403 and "elevhälsoteamet" in r.json()["detail"], (roll, r.text)
    assert rader(db, f"SELECT skydd FROM person WHERE id = {pid}") == 0

    logga_in(client, "REVISOR")
    r_vs = client.post("/api/visa-som", data={"anvandare_id": "1"}, headers=_h(client))
    assert r_vs.status_code == 403 and "systemadministratören" in r_vs.json()["detail"]
    r_sk = client.post(f"/api/eht/personer/{pid}/skydd", data={"skydd": "1"}, headers=_h(client))
    assert r_sk.json()["detail"] == "Det här gör elevhälsoteamet och rektorn (beslutsfattaren). Du är inloggad som revisor."
    sida_403 = client.get("/installningar", headers={"Accept": "text/html"})
    if sida_403.status_code == 403:
        t403 = BeautifulSoup(sida_403.text, "html.parser").get_text(" ", strip=True)
        assert "Bara registratorn" in t403 and "Fråga registratorn" in t403
    r_csrf = client.post("/api/visa-som", data={"anvandare_id": "1"}, headers={"HX-Request": "true", "X-CSRF": "fel"})
    assert r_csrf.status_code == 403 and "Ladda om sidan" in r_csrf.json()["detail"]

    # 2. EHT: skapar elevärende utan skydd, slår sedan på skydd på Elevkortet (tyst logg) och ser markören på EHT-ärendet.
    logga_in(client, "EHT")
    r_ar = client.post("/api/arenden", data={"typ": "ELEVHALSA", "rubrik": "Elevärende", "person_id": str(pid)}, headers=_h(client))
    assert r_ar.status_code in (200, 201, 204)
    aid_eht = rader(db, "SELECT MAX(id) FROM arende")
    s_ar0 = BeautifulSoup(client.get(f"/eht/arenden/{aid_eht}").text, "html.parser")
    assert s_ar0.select_one("#skydd-notis") is None and s_ar0.select_one("#eht-deltagare .skydd-markor") is None

    s0 = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser")
    reglage = s0.select_one("#skydd input[role=switch][name=skydd]")
    assert reglage is not None and not reglage.has_attr("checked")
    assert s0.select_one("#skydd").get_text(" ", strip=True) == "Nej" and s0.select_one("#skydd-notis") is None
    assert client.post(f"/api/eht/personer/{pid}/skydd", data={"skydd": "1"}, headers=_h(client)).status_code == 200
    s1 = BeautifulSoup(client.get(f"/eht/personer/{pid}").text, "html.parser")
    assert s1.select_one("#skydd input[role=switch]").has_attr("checked") and s1.select_one("#skydd").get_text(" ", strip=True) == "Ja"
    notis = s1.select_one("#skydd-notis").get_text(" ", strip=True)
    assert "Inga vårdnadshavare föreslås" in notis and "Tänk på" in notis
    c = sqlite3.connect(db)
    rad = c.execute("SELECT fore, efter, orsak FROM audit_logg WHERE tabell = 'person' AND rad_id = ? AND atgard = 'UPDATE'", (str(pid),)).fetchone()
    c.close()
    assert rad and "skydd" not in " ".join(str(x) for x in rad).lower()

    s_ar1 = BeautifulSoup(client.get(f"/eht/arenden/{aid_eht}").text, "html.parser")
    assert "Inga vårdnadshavare föreslås" in s_ar1.select_one("#skydd-notis").get_text(" ", strip=True)
    assert s_ar1.select_one("#eht-deltagare .skydd-markor").find_parent("tr").select_one(f'a[href="/eht/personer/{pid}"]')

    # Rektorn kan slå av flaggan.
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/personer/{pid}/skydd", data={}, headers=_h(client)).status_code == 200
    assert rader(db, f"SELECT skydd FROM person WHERE id = {pid}") == 0

    # 3. Inga vårdnadshavare föreslås för en elev med skydd.
    elev_vh = rader(db, "SELECT MIN(elev_id) FROM person_vardnadshavare")
    aid_vh = rader(db, "SELECT MIN(id) FROM arende WHERE typ NOT LIKE 'BEGARAN%'")
    _sql(db, "INSERT INTO arende_deltagare (arende_id, roll, namn, person_id) VALUES (?, 'ELEV', 'Elev', ?)", aid_vh, elev_vh)
    conn = connect(db)
    try:
        assert deltagar_forslag(conn, {"id": aid_vh, "oklara_namn": None})[1]
        conn.execute("UPDATE person SET skydd = 1 WHERE id = ?", (elev_vh,))
        conn.commit()
        assert deltagar_forslag(conn, {"id": aid_vh, "oklara_namn": None})[1] == []
    finally:
        conn.close()


def test_skyddade_personuppgifter_begaran_oppet_ai_och_handling(env):
    """Begäran varnar + delegation krävs, öppet diarium döljer handlingen, AI får bara bool, handling/ärende döljer namn."""
    from diarium.db import connect
    from diarium.service import handling_hamta
    client, db = env
    pid = _elev(db)
    namn = rader(db, f"SELECT namn FROM person WHERE id = {pid}")

    # 1. Publik handling synlig i öppet diarium + utan skydd i handling_hamta; sedan skyddad -> dold, bool True, varning utan namn.
    anonym = TestClient(client.app)
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"},
                       headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 204
    hid_pub = _publik_handling(db)
    assert anonym.get(f"/oppet/handlingar/{hid_pub}").status_code == 200
    conn = connect(db)
    assert "skyddade_personuppgifter" not in handling_hamta(conn, hid_pub)
    conn.close()

    _skydda_handling(db, hid_pub, pid)
    assert anonym.get(f"/oppet/handlingar/{hid_pub}").status_code == 404
    assert f"/oppet/handlingar/{hid_pub}" not in anonym.get("/oppet").text
    conn = connect(db)
    h_ai = handling_hamta(conn, hid_pub)
    conn.close()
    assert h_ai["skyddade_personuppgifter"] is True and namn not in str(h_ai)

    aid_pub = rader(db, f"SELECT arende_id FROM handling WHERE id = {hid_pub}")
    for roll in ("ADMIN", "BESLUTSFATTARE"):
        logga_in(client, roll)
        for url in (f"/handlingar/{hid_pub}", f"/arenden/{aid_pub}"):
            t_notis = BeautifulSoup(client.get(url).text, "html.parser").select_one("main #skydd-notis").get_text(" ", strip=True)
            assert "öppna diariet" in t_notis and "Tänk på" in t_notis and namn not in t_notis, (roll, url)
    logga_in(client, "REVISOR")
    assert BeautifulSoup(client.get(f"/handlingar/{hid_pub}").text, "html.parser").select_one("#skydd-notis") is None

    # 2. Begäran: ingen varning först, sedan skydd på dess handling -> varning utan namn, ADMIN 403, BESLUTSFATTARE ser, REVISOR 403.
    bid = _begaran_med_handling(db)
    hid_b = rader(db, f"SELECT MIN(handling_id) FROM begaran_handling WHERE begaran_id = {bid}")
    logga_in(client, "ADMIN")
    assert BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("#skydd-notis") is None
    _skydda_handling(db, hid_b, pid)
    t_b = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("#skydd-notis").get_text(" ", strip=True)
    assert "skyddade personuppgifter" in t_b and "21 kap. 3" in t_b and namn not in t_b
    r_403 = client.post(f"/api/begaran/{bid}/beslut", data={"typ": "UTLAMNANDE"}, headers=_h(client))
    assert r_403.status_code == 403 and "skyddade personuppgifter" in r_403.text
    logga_in(client, "BESLUTSFATTARE")
    assert "skyddade personuppgifter" in BeautifulSoup(client.get(f"/beslut/{bid}").text, "html.parser").select_one("#skydd-notis").get_text(" ", strip=True)
    logga_in(client, "REVISOR")
    assert client.get(f"/begaran/{bid}", follow_redirects=False).status_code == 403


def test_visa_som_systemadmin_eht_logg_och_roller(env):
    """SYSADMIN visar som Bo och Eva (läsning loggas på SYSADMIN, skrivning 403); andra roller har vanlig länk och 403."""
    client, db = env
    bo, eva, sam = _id(db, "Bo Beslutsfattare"), _id(db, "Eva Elevhälsa"), _id(db, "Sam Systemadmin")
    pid = _elev(db)

    # 1. Andra roller har vanlig länk till Mitt konto och får 403 på /api/visa-som (T3).
    for roll in ("ADMIN", "BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        sida = BeautifulSoup(client.get("/").text, "html.parser")
        assert sida.select_one("header details.kontomeny") is None and sida.select_one('header a.anvandare[href="/mitt-konto"]'), roll
        r_no = client.post("/api/visa-som", data={"anvandare_id": str(bo)}, headers=_h(client))
        assert r_no.status_code == 403 and "Bara systemadministratören" in r_no.text, roll

    # 2. SYSADMIN visar som Bo Beslutsfattare, kan inte ändra, går tillbaka; session loggas.
    logga_in(client, "SYSADMIN")
    meny = BeautifulSoup(client.get("/").text, "html.parser").select_one("header details.kontomeny")
    assert meny.select_one("summary.anvandare").get_text(" ", strip=True) == "SS Sam Systemadmin"
    assert meny.select_one('a[href="/mitt-konto"]')
    val = {b.get_text(" ", strip=True): b for b in meny.select("button.kontomeny-val")}
    assert "Bo Beslutsfattare beslutsfattare" in val and not any(k.startswith("Sam ") for k in val)
    assert val["Bo Beslutsfattare beslutsfattare"]["hx-post"] == "/api/visa-som"
    r = client.post("/api/visa-som", data={"anvandare_id": str(bo)}, headers=_h(client))
    assert r.status_code == 204 and r.headers["HX-Redirect"] == "/"
    s_bo = BeautifulSoup(client.get("/").text, "html.parser")
    assert s_bo.body.get("data-visa-som") == "Bo Beslutsfattare" and "visa-som" in s_bo.body["class"]
    m_bo = s_bo.select_one("header details.kontomeny.visar-som")
    assert m_bo.select_one("summary").get_text(" ", strip=True) == "BB Visar som Bo Beslutsfattare"
    assert "inget kan ändras" in m_bo.select_one(".kontomeny-info").get_text()
    assert m_bo.select_one("button.kontomeny-tillbaka").get_text(strip=True) == "Tillbaka till Sam Systemadmin"
    assert s_bo.select_one('nav[aria-label="Huvudmeny"] a[href="/eht"]')
    r_skr = client.post("/api/konto/tema", data={"tema": ""}, headers=_h(client))
    assert r_skr.status_code == 403 and "Inget kan ändras" in r_skr.json()["detail"]
    assert client.post("/api/visa-som", data={"anvandare_id": ""}, headers=_h(client)).status_code == 204
    s_sam = BeautifulSoup(client.get("/").text, "html.parser")
    assert s_sam.body.get("data-visa-som") is None and s_sam.select_one(".kontomeny.visar-som") is None
    c = sqlite3.connect(db)
    rader_s = c.execute("SELECT aktor_id, efter FROM audit_logg WHERE tabell = 'session' ORDER BY id").fetchall()
    assert [r[0] for r in rader_s[-2:]] == [str(sam), str(sam)]

    # 3. SYSADMIN visar som Eva Elevhälsa: läsningen loggas på SYSADMIN, skrivning nekas.
    assert client.post("/api/visa-som", data={"anvandare_id": str(eva)}, headers=_h(client)).status_code == 204
    assert client.get("/", follow_redirects=False).headers["location"] == "/eht"
    assert client.get(f"/eht/personer/{pid}").status_code == 200
    rad = c.execute("SELECT aktor_id, kanal FROM audit_logg WHERE tabell = 'person' AND rad_id = ? AND atgard = 'READ' "
                    "ORDER BY id DESC", (str(pid),)).fetchone()
    c.close()
    assert rad[0] == str(sam) and rad[1].startswith("visa som")
    assert client.post(f"/api/eht/personer/{pid}/skydd", data={"skydd": "1"}, headers=_h(client)).status_code == 403
    assert client.post("/api/visa-som", data={"anvandare_id": ""}, headers=_h(client)).status_code == 204
