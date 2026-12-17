"""Tester för delad ?-ikon (hjalp.js på inloggningssidor) och sökbar handling-/protokollväljare på IHP och styrdokument."""
from bs4 import BeautifulSoup
from test_ui_flows import env, logga_in  # noqa: F401
from test_styrdokument_koppla import _godkann, _h, _skapa_policy_handling


def test_hjalp_js_laddas_pa_inlogg_och_base(env):
    client, _ = env
    inlogg_html = client.get("/inlogg").text
    assert "hjalp.js" in inlogg_html
    logga_in(client, "ADMIN")
    idag_html = client.get("/").text
    assert "hjalp.js" in idag_html
    js = client.get("/static/hjalp.js")
    assert js.status_code == 200
    assert "details.hjalp" in js.text and "Escape" in js.text


def test_sok_beslut_hittar_bortom_30_och_forklarar_ej_valbara_utan_elevlackage(env):
    from diarium.db import connect

    client, db = env
    logga_in(client, "ADMIN")
    # Skapa en gammal beslutshandling som inte har ordet "protokoll" i titeln, och sedan 32 nyare handlingar
    # så att den hamnar bortom den gamla 30-gränsen i beslut_kandidater.
    prot_hid = _skapa_policy_handling(
        client,
        namn="Styrelsemote_december_2026.pdf",
        text="Styrelsen beslutade att fastställa skolans informationshanteringsplan i § 7.",
    )
    ogranskad_hid = _skapa_policy_handling(
        client,
        namn="Ogranskat_styrelsemote_nov.pdf",
        text="Styrelsemöte november — inte godkänt ännu.",
    )
    elev_hid = _skapa_policy_handling(
        client,
        namn="Elevanteckning_styrelsemote_hemlig.pdf",
        text="Elevärende i process 3.1 som aldrig får synas.",
    )
    conn = connect(db)
    try:
        with conn:
            conn.execute(
                "UPDATE handling SET process_kod = '1.3', beskrivning = 'Styrelsemöte december 2026', "
                "allman_status = 'ALLMAN', granskad_av = 'Rita Registrator', "
                "granskad_at = '2026-12-10T10:00:00+01:00', upprattad_at = '2026-01-05T10:00:00+01:00' WHERE id = ?",
                (prot_hid,),
            )
            conn.execute(
                "UPDATE handling SET process_kod = '1.1', beskrivning = 'Ogranskat styrelsemöte november', "
                "allman_status = 'ALLMAN', granskad_av = NULL, granskad_at = NULL WHERE id = ?",
                (ogranskad_hid,),
            )
            conn.execute(
                "UPDATE handling SET process_kod = '3.1', beskrivning = 'Elevärende styrelsemöte hemligt', "
                "allman_status = 'ALLMAN', granskad_av = 'Rita Registrator', "
                "granskad_at = '2026-12-10T10:00:00+01:00' WHERE id = ?",
                (elev_hid,),
            )
            for i in range(32):
                conn.execute(
                    "INSERT INTO handling (lopnr, riktning, beskrivning, process_kod, allman_status, granskad_av, "
                    "granskad_at, upprattad_at) VALUES (?, 'UPPRATTAD', ?, '1.1', 'ALLMAN', 'Rita Registrator', "
                    "'2026-12-16T10:00:00+01:00', ?)",
                    (f"2026-{9000 + i:05d}", f"Nyare dokument {i}", f"2026-12-{16 - (i % 10):02d}T12:00:00+01:00"),
                )
    finally:
        conn.close()

    # Sökning hittar det gamla styrelsemötet bortom 30-gränsen.
    r = client.get("/api/styrdokument/sok-beslut", params={"q": "Styrelsemöte december"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert any(x["ref"] == f"h:{prot_hid}" for x in data["valbara"])

    # Ogranskad handling visas under ej_valbara med tydligt skäl och länk, men elevhandling (3.1) läcks aldrig!
    r2 = client.get("/api/styrdokument/sok-beslut", params={"q": "styrelsemöte"})
    assert r2.status_code == 200
    d2 = r2.json()
    ej = {x["id"]: x for x in d2["ej_valbara"]}
    assert ogranskad_hid in ej and "granskning" in ej[ogranskad_hid]["orsak_text"].lower()
    assert ej[ogranskad_hid]["url"] == f"/handlingar/{ogranskad_hid}"
    assert elev_hid not in ej
    assert all(x["ref"] != f"h:{elev_hid}" for x in d2["valbara"])

    # Negativa rollkontroller (T3).
    for roll in ("REVISOR", "EHT"):
        logga_in(client, roll)
        assert client.get("/api/styrdokument/sok-beslut", params={"q": "protokoll"}).status_code == 403
    client.cookies.clear()
    assert client.get("/api/styrdokument/sok-beslut", params={"q": "protokoll"}).status_code == 401


def test_sok_handling_och_ai_sok_for_ihp(env, monkeypatch):
    from diarium import styrdokument as sd
    from diarium.db import connect

    client, db = env
    logga_in(client, "ADMIN")
    ihp_hid = _skapa_policy_handling(
        client,
        namn="Skolans_IHP_2027.pdf",
        text="Informationshanteringsplan och dokumenthanteringsplan för skolan 2027.",
    )
    _godkann(db, ihp_hid, "1.1")
    conn = connect(db)
    try:
        with conn:
            conn.execute("UPDATE handling SET beskrivning = 'Skolans informationshanteringsplan 2027' WHERE id = ?", (ihp_hid,))
    finally:
        conn.close()

    # Sök bland alla handlingar för IHP hittar den.
    r = client.get("/api/styrdokument/sok-handling", params={"nyckel": "ihp", "q": "informationshanteringsplan"})
    assert r.status_code == 200, r.text
    assert any(x["id"] == ihp_hid for x in r.json()["valbara"])

    # AI-sök fungerar nu även för IHP och skickar X-AI-Klar-Text för Fråga Saga.
    monkeypatch.setattr(sd, "SOK_LLM", lambda *a, **k: {"traffar": [{"handling_id": ihp_hid, "skal": "Skolans IHP 2027."}]})
    r_ai = client.post("/api/styrdokument/ihp/sok-handlingar", headers=_h(client))
    assert r_ai.status_code == 200, r_ai.text
    assert "Skolans informationshanteringsplan 2027" in r_ai.text
    assert r_ai.headers.get("X-AI-Klar-Text")
    assert r_ai.headers.get("X-Ingen-Omladdning") == "1"

    # T3: HUVUDMAN får inte söka i alla diariets handlingar via sok-handling.
    logga_in(client, "HUVUDMAN")
    assert client.get("/api/styrdokument/sok-handling", params={"nyckel": "ihp", "q": "plan"}).status_code == 403

    # T4: /installningar/ihp i läge egen_plan visar handling-sök, AI-sök med data-ai-knapp (Fråga Saga),
    # protokoll-sök och ingen synlig legend på fieldset-kanten.
    logga_in(client, "ADMIN")
    assert client.post("/api/ihp/utkast", data={"egen_plan": "1"}, headers=_h(client)).status_code == 200
    soup = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert soup.select_one("#u-egen_plan_ref") is None
    assert soup.select_one("#fragor a[href='#fastsla']") is not None
    assert soup.select_one("#ihp-egen-form [data-sok-valjare='handling']") is not None
    assert soup.select_one("#ihp-egen-form [data-sok-valjare='beslut']") is not None
    ai_btn = soup.select_one("#ihp-sok-ai-knapp")
    assert ai_btn is not None and ai_btn.has_attr("data-ai-knapp")
    for lg in soup.select(".sd-beslut-val > legend"):
        assert "visually-hidden" in (lg.get("class") or [])

    # Handling utan originalfil visas under ej_valbara med tydligt skäl när man söker efter den.
    conn = connect(db)
    try:
        with conn:
            utan_fil = conn.execute(
                "INSERT INTO handling (lopnr, riktning, beskrivning, process_kod, allman_status, granskad_av, "
                "granskad_at, upprattad_at) VALUES ('2026-09801', 'UPPRATTAD', 'IHP utan bifogad fil 2027', "
                "'1.1', 'ALLMAN', 'Rita Registrator', '2026-12-16T10:00:00+01:00', '2026-12-16T10:00:00+01:00')"
            ).lastrowid
    finally:
        conn.close()
    r_utan = client.get("/api/styrdokument/sok-handling", params={"nyckel": "ihp", "q": "IHP utan bifogad fil"})
    assert r_utan.status_code == 200
    ej_u = {x["id"]: x for x in r_utan.json()["ej_valbara"]}
    assert utan_fil in ej_u and "originalfil" in ej_u[utan_fil]["orsak_text"].lower()

    # När egen plan väl aktiverats finns en hopfälld ruta för att byta kopplad plan/protokoll.
    r_akt = client.post("/api/ihp/aktivera-egen", data={"handling_id": str(ihp_hid), "bekraftar": "1"}, headers=_h(client))
    assert r_akt.status_code == 200, r_akt.text
    soup_g = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert soup_g.select_one("#ihp-egen-byt #ihp-egen-form") is not None
