"""Samlad AI-närvaro i Fråga AI (docs/plan/2026-12-02_ai_status_i_fraga_ai.md, A1–A8).

Testar:
- GET /api/ai/aktivitet för handling, begäran, EHT-uppgift, IHP, lagwiki, klagomål och huvudmansvar
- Strikt rollfiltrering (REVISOR, EHT, HUVUDMAN, ADMIN, BESLUTSFATTARE, oinloggad, /oppet)
- Inga personnamn i svaren
- HUVUDMAN får chattrutan i bara-status-läge (utan frågeformulär)
- X-Ai-Jobb på AI-startande POST-vägar
- app.js / app.css kontrakt (aiChatt, låst fält med meddelande, ingen pulserande .ai-yta-animation)
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401

STATIC = Path(__file__).resolve().parent.parent / "src" / "diarium" / "static"


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _db(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


def _satt_puls(db):
    c = _db(db)
    with c:
        c.execute(
            "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', ?)",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"),),
        )
    c.close()


def test_aktivitet_kraver_inloggning_och_filtrerar_roller(env):
    """T3: Oinloggad får 401; REVISOR får tom jobblista; EHT och HUVUDMAN ser aldrig diariets jobb."""
    client, db = env
    assert client.get("/api/ai/aktivitet?bevaka=handling:1").status_code == 401

    _satt_puls(db)
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL")
    bid = rader(db, "SELECT MIN(id) FROM begaran")

    # REVISOR får aldrig jobb från handling/begäran/EHT
    logga_in(client, "REVISOR")
    r = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid},begaran:{bid},lagwiki:1")
    assert r.status_code == 200
    data = r.json()
    assert data["jobb"] == [] and data["ko_steg"] == ""

    # EHT kommer åt vägen men får aldrig diariets handling/begäran/lagwiki
    logga_in(client, "EHT")
    r = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid},begaran:{bid},lagwiki:1")
    assert r.status_code == 200
    assert r.json()["jobb"] == []

    # HUVUDMAN kommer åt vägen men får aldrig diariets handling/begäran/lagwiki
    logga_in(client, "HUVUDMAN")
    r = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid},begaran:{bid},lagwiki:1")
    assert r.status_code == 200
    assert r.json()["jobb"] == []


def test_aktivitet_handling_och_begaran_hela_flodet(env):
    """T1 + T4: Skapa handling och begäran via HTTP -> aktivitet visar pagar -> klar med länk och utan personnamn."""
    client, db = env
    _satt_puls(db)
    logga_in(client, "ADMIN")

    # Skapa en tjänsteanteckning via HTTP
    r = client.post(
        "/api/skapa/anteckning",
        data={"typ": "TELEFON", "rubrik": "Samtal om skolskjuts", "med_vem": "vårdnadshavare",
              "text": "Kort tjänsteanteckning om skolskjuts för bedömning.", "datum": "2026-03-02"},
        headers=_csrf(client),
    )
    assert r.status_code in (200, 201), r.text
    hid = rader(db, "SELECT MAX(id) FROM handling")

    # Handlingens sida har data-ai-jobb-kroken (inte en toppbanner med snurra)
    html = client.get(f"/handlingar/{hid}").text
    soup = BeautifulSoup(html, "html.parser")
    krok = soup.select_one("[data-ai-jobb]")
    assert krok is not None
    assert f"handling:{hid}" in krok["data-ai-jobb"]

    # Aktivitet: pågår steg 1
    res = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()
    assert res["ai_igang"] is True
    assert len(res["jobb"]) == 1
    j = res["jobb"][0]
    assert j["id"] == f"handling:{hid}" and j["status"] == "pagar" and j["tid"] == "lang"
    assert "annat" in j["text"].lower() or "under tiden" in j["text"].lower()
    assert j["url"] == f"/handlingar/{hid}"

    # Klar: process satt och ingen väntande sekretess
    c = _db(db)
    with c:
        c.execute("UPDATE handling SET process_kod = '9.9', sekretess_ai_at = ? WHERE id = ?",
                  (datetime.now(timezone.utc).isoformat(timespec="seconds"), hid))
    c.close()
    res2 = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()
    assert res2["jobb"][0]["status"] == "klar"

    # Skapa begäran via HTTP -> X-Ai-Jobb finns och aktivitet visar pagar -> klar
    rb = client.post(
        "/api/begaran",
        data={"text": "Protokollen från januari", "kanal": "BREV", "typ": "TF"},
        headers=_csrf(client),
    )
    assert rb.status_code in (200, 201), rb.text
    assert "X-Ai-Jobb" in rb.headers
    bid = rader(db, "SELECT MAX(id) FROM begaran")

    c = _db(db)
    with c:
        c.execute("UPDATE begaran SET ai_forslag_at = NULL, ai_fel = NULL WHERE id = ?", (bid,))
    c.close()
    res_b = client.get(f"/api/ai/aktivitet?bevaka=begaran:{bid}").json()
    assert res_b["jobb"][0]["id"] == f"begaran:{bid}" and res_b["jobb"][0]["status"] == "pagar"

    c = _db(db)
    with c:
        c.execute("UPDATE begaran SET ai_forslag_at = ? WHERE id = ?",
                  (datetime.now(timezone.utc).isoformat(timespec="seconds"), bid))
    c.close()
    res_b2 = client.get(f"/api/ai/aktivitet?bevaka=begaran:{bid}").json()
    assert res_b2["jobb"][0]["status"] == "klar"
    assert res_b2["jobb"][0]["url"] == f"/begaran/{bid}"


def test_aktivitet_eht_uppgift_och_rollisolering(env):
    """EHT ser eget elevärendejobb men ADMIN får inte se EHT-jobb."""
    from diarium import eht_ai
    client, db = env
    logga_in(client, "EHT")
    r = client.post(
        "/api/arenden",
        data={"typ": "KRANKNING", "rubrik": "Händelse på skolgården"},
        headers=_csrf(client),
    )
    assert r.status_code in (200, 201), r.text
    aid = rader(db, "SELECT MAX(id) FROM arende")
    uid = rader(db, f"SELECT id FROM arende_uppgift WHERE arende_id = {aid} ORDER BY id LIMIT 1")

    eht_ai.PAGAR.add(uid)
    try:
        res = client.get(f"/api/ai/aktivitet?bevaka=eht-u:{aid}:{uid}").json()
        assert len(res["jobb"]) == 1
        assert res["jobb"][0]["status"] == "pagar"
        assert res["jobb"][0]["url"] == f"/eht/arenden/{aid}/uppgifter/{uid}"

        # ADMIN får inte se EHT-uppgiftsjobb
        logga_in(client, "ADMIN")
        assert client.get(f"/api/ai/aktivitet?bevaka=eht-u:{aid}:{uid}").json()["jobb"] == []
    finally:
        eht_ai.PAGAR.discard(uid)

    logga_in(client, "EHT")
    res2 = client.get(f"/api/ai/aktivitet?bevaka=eht-u:{aid}:{uid}").json()
    assert res2["jobb"][0]["status"] == "klar"


def test_huvudman_far_chatt_i_bara_status_lage(env):
    """Beslut 2026-12-02: HUVUDMAN har #chatt nere till höger i bara-status-läge utan fritt frågeformulär."""
    client, _db_path = env
    logga_in(client, "HUVUDMAN")
    s = BeautifulSoup(client.get("/huvudman").text, "html.parser")
    chatt = s.select_one("details#chatt[data-bara-status='1']")
    assert chatt is not None, "HUVUDMAN ska ha #chatt i bara-status-läge"
    assert chatt.select_one("#chatt-logg") is not None
    assert chatt.select_one("#chatt-form") is None, "HUVUDMAN får inte ha frågeformuläret"
    assert chatt.select_one("#chatt-sidhjalp") is None
    # HUVUDMAN får fortfarande 403 på /api/chat
    r = client.post("/api/chat", data={"fraga": "Hej"}, headers=_csrf(client))
    assert r.status_code == 403


def test_publik_sida_har_aldrig_ai_chatt(env):
    """T3: Publika /oppet och /inlogg visar aldrig interna AI-chatten."""
    client, _db_path = env
    for url in ("/inlogg", "/hjalp"):
        s = BeautifulSoup(client.get(url).text, "html.parser")
        assert s.select_one("details#chatt") is None, url


def test_js_och_css_kontrakt_for_enhetlig_ai_narvaro():
    """Inga pulserande gradient-overlays kvar; aiChatt berättar om låst fält och bevakar jobb över sidor."""
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert "diarium-chatt-jobb-" in js
    assert "/api/ai/aktivitet" in js
    assert "X-Ai-Jobb" in js
    assert "låser" in js.lower() or "låst" in js.lower()
    assert "@keyframes ai-drift" not in css and "@keyframes ai-andas" not in css
    assert ".chatt-aktiv-prick" in css and ".chatt-status" in css
    # Enhetlig, tema-anpassad Aurora Glass Hairline tänk-indikator utan steps(1)-hopp (beslut av användaren 2026-12-03)
    assert "@keyframes aiAurora" in css and "@keyframes aiFlare" in css and "translateX(" in css
    assert ".ai-aurora-wrap" in css and "var(--primary)" in css and "var(--accent)" in css
    assert "@keyframes chatt-sida" not in css and "steps(1)" not in css
    assert "uppdateraStatusNod" in js and "statusLika" in js and "byggAuroraVisir" in js


def test_aktivitet_ihp_lagwiki_och_huvudman_jav_samt_inga_personnamn(env):
    """T3 + A6: IHP och lagwiki bara för ADMIN; HUVUDMAN ser eget klagomål men inte vid jäv; inga personnamn i JSON."""
    client, db = env
    _satt_puls(db)
    logga_in(client, "ADMIN")
    from diarium import ihp
    c = _db(db)
    ihp.forbered(c)
    u = ihp.utkast(c)
    with c:
        cur = c.execute(
            "INSERT INTO ihp_ai (version_id, typ, status, fraga, plan_hash, skapad_at) VALUES (?, 'GRANSKA', 'KOR', '', 'h', '2026-12-02T10:00:00+01:00')",
            (u["id"],),
        )
        jid = cur.lastrowid
    c.close()

    # ADMIN ser IHP-jobbet och lagwiki
    r = client.get(f"/api/ai/aktivitet?bevaka=ihp:{jid},lagwiki:1").json()
    ids = {j["id"]: j["status"] for j in r["jobb"]}
    assert ids[f"ihp:{jid}"] == "pagar" and ids["lagwiki:1"] == "klar"

    # BESLUTSFATTARE ser inte IHP/lagwiki
    logga_in(client, "BESLUTSFATTARE")
    assert client.get(f"/api/ai/aktivitet?bevaka=ihp:{jid},lagwiki:1").json()["jobb"] == []

    # HUVUDMAN skapar klagomål via HTTP -> ser klagomal:{aid} utan personnamn, men INTE efter själv-jäv
    logga_in(client, "HUVUDMAN")
    rk = client.post(
        "/api/klagomal",
        data={"rubrik": "Klagomål på undervisning", "omrade": "STOD", "kanal": "E-post", "vad": "Rektor Anna Andersson svarade sent."},
        headers=_csrf(client),
    )
    assert rk.status_code in (200, 201), rk.text
    aid = rader(db, "SELECT MAX(id) FROM arende")
    res_k = client.get(f"/api/ai/aktivitet?bevaka=klagomal:{aid}").json()
    assert len(res_k["jobb"]) == 1 and res_k["jobb"][0]["id"] == f"klagomal:{aid}"
    assert "Anna Andersson" not in json.dumps(res_k)

    # Efter själv-jäv ska klagomålet inte längre synas i /api/ai/aktivitet
    rj = client.post(f"/api/klagomal/{aid}/sjalv-jav", data={"bekrafta": "1"}, headers=_csrf(client))
    assert rj.status_code in (200, 204), rj.text
    assert client.get(f"/api/ai/aktivitet?bevaka=klagomal:{aid}").json()["jobb"] == []


def test_ai_sok_skickar_x_ai_jobb_med_tyst_kvitto(env):
    """A8: Ren AI-start-väg skickar X-Ai-Jobb med tyst_kvitto=true så ingen dubbel toppnotis visas."""
    client, db = env
    _satt_puls(db)
    logga_in(client, "ADMIN")
    bid = rader(db, "SELECT MIN(id) FROM begaran WHERE status = 'NY'")
    r = client.post(f"/api/begaran/{bid}/ai-sok", headers=_csrf(client))
    assert r.status_code == 200, r.text
    assert "X-Ai-Jobb" in r.headers
    jobb = json.loads(r.headers["X-Ai-Jobb"])
    assert jobb[0]["id"] == f"begaran:{bid}" and jobb[0].get("tyst_kvitto") is True


def test_prova_om_handling_ger_aldrig_omladdningsloop(env):
    """Regressionstest (hittat live på /handlingar/17 2026-12-03): när en redan prövad handling
    (sekretess_ai_at satt) prövas om via /sekretess-forslag måste sidan och /api/ai/aktivitet
    vara helt överens genom steg 1 -> steg 2 -> klar (aldrig 'pagar' på sidan och 'klar' i API:t),
    och app.js måste ha spärr mot snabba upprepade auto-omladdningar."""
    client, db = env
    _satt_puls(db)
    logga_in(client, "ADMIN")

    # Hitta en ogranskad handling med extraherad text och simulera att den redan prövats en gång tidigare.
    c = _db(db)
    hid = c.execute(
        "SELECT h.id FROM handling h JOIN fil f ON f.handling_id = h.id "
        "WHERE h.granskad_av IS NULL AND h.gallrad_at IS NULL AND COALESCE(f.extraherad_text, '') != '' "
        "ORDER BY h.id LIMIT 1"
    ).fetchone()[0]
    with c:
        c.execute(
            "UPDATE handling SET process_kod = '9.9', sekretess_ai_at = '2026-12-02T10:00:00+01:00', "
            "sekretess_ai_begard_at = NULL WHERE id = ?",
            (hid,),
        )
    c.close()

    # Användaren klickar "Pröva om (klassa och pröva sekretess)" via HTTP (T1).
    r = client.post(f"/api/handlingar/{hid}/sekretess-forslag", headers=_csrf(client))
    assert r.status_code == 204, r.text

    # Steg 1 (process_kod IS NULL, sekretess_ai_begard_at satt, gammal sekretess_ai_at kvar):
    # Sidan får bara ha EN krok för handling:{hid} (steg 1, inte krockande steg 2), och API:t säger pagar steg 1.
    s1 = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    krokar1 = [json.loads(el["data-ai-jobb"]) for el in s1.select("[data-ai-jobb]")]
    flat1 = [j for sub in krokar1 for j in (sub if isinstance(sub, list) else [sub]) if j.get("id") == f"handling:{hid}"]
    assert len(flat1) == 1 and flat1[0]["status"] == "pagar" and flat1[0].get("steg") == 1, flat1
    api1 = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()["jobb"][0]
    assert api1["status"] == "pagar" and api1.get("steg") == 1, api1

    # Steg 2 (agenten har satt process_kod men sekretessprövningen pågår fortfarande med sekretess_ai_begard_at satt
    # och gamla sekretess_ai_at fortfarande icke-NULL): BÅDE sidan och API:t måste säga pagar steg 2!
    c = _db(db)
    with c:
        c.execute("UPDATE handling SET process_kod = '9.9' WHERE id = ?", (hid,))
    c.close()
    s2 = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    krokar2 = [json.loads(el["data-ai-jobb"]) for el in s2.select("[data-ai-jobb]")]
    flat2 = [j for sub in krokar2 for j in (sub if isinstance(sub, list) else [sub]) if j.get("id") == f"handling:{hid}"]
    assert len(flat2) == 1 and flat2[0]["status"] == "pagar" and flat2[0].get("steg") == 2, flat2
    api2 = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()["jobb"][0]
    assert api2["status"] == "pagar" and api2.get("steg") == 2, f"omladdningsloop! sidan=pagar men API={api2}"

    # Klar (agenten rensar sekretess_ai_begard_at och sätter ny sekretess_ai_at):
    # Sidan har noll krokar för handling:{hid} och API:t säger klar.
    c = _db(db)
    with c:
        c.execute(
            "UPDATE handling SET sekretess_ai_begard_at = NULL, sekretess_ai_at = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"), hid),
        )
    c.close()
    s3 = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    krokar3 = [json.loads(el["data-ai-jobb"]) for el in s3.select("[data-ai-jobb]")]
    flat3 = [j for sub in krokar3 for j in (sub if isinstance(sub, list) else [sub]) if j.get("id") == f"handling:{hid}"]
    assert flat3 == [], flat3
    api3 = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()["jobb"][0]
    assert api3["status"] == "klar", api3

    # Redan godkänd handling som prövas om: sidan (sekr_jobb) och API:t är överens (pagar steg 2).
    c = _db(db)
    with c:
        c.execute(
            "UPDATE handling SET granskad_av = '1', granskad_at = '2026-12-02T11:00:00+01:00', "
            "sekretess_ai_begard_at = '2026-12-03T12:00:00+01:00' WHERE id = ?",
            (hid,),
        )
    c.close()
    s4 = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    krokar4 = [json.loads(el["data-ai-jobb"]) for el in s4.select("[data-ai-jobb]")]
    flat4 = [j for sub in krokar4 for j in (sub if isinstance(sub, list) else [sub]) if j.get("id") == f"handling:{hid}"]
    assert len(flat4) == 1 and flat4[0]["status"] == "pagar" and flat4[0].get("steg") == 2, flat4
    api4 = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()["jobb"][0]
    assert api4["status"] == "pagar" and api4.get("steg") == 2, api4

    # Klientens skydd mot omladdningsloop finns i app.js.
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "farLaddaOm" in js


