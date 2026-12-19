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


def test_fore_2027_styrdokument_och_protokoll_valbara_och_publika(env, monkeypatch):
    """T1 + T3 + T4 (beslut av användaren 2026-12-17): Godkända handlingar märkta FORE_2027 ska kunna
    sökas fram, väljas i rullistorna (med tydlig markering 'Från före 2027'), kopplas som styrdokument,
    IHP eller beslutsprotokoll, och vara öppet publicerade på /styrdokument redan före 2027.
    EJ_ALLMAN fortsätter att nekas."""
    from diarium import styrdokument as sd
    from diarium.db import connect

    client, db = env
    logga_in(client, "ADMIN")

    pol_hid = _skapa_policy_handling(
        client,
        namn="Policy_offentlighet_2026.pdf",
        text="Policy för offentlighet och meddelarskydd antagen december 2026.",
    )
    ihp_hid = _skapa_policy_handling(
        client,
        namn="IHP_2026.pdf",
        text="Informationshanteringsplan antagen december 2026.",
    )
    prot_hid = _skapa_policy_handling(
        client,
        namn="Styrelseprotokoll_2026-12-14.pdf",
        text="Styrelseprotokoll 2026-12-14 beslut om policy och informationshanteringsplan.",
    )
    ej_hid = _skapa_policy_handling(
        client,
        namn="Arbetsutkast_ej_allman.pdf",
        text="Internt arbetsmaterial ej allmän handling.",
    )

    conn = connect(db)
    try:
        with conn:
            for hid, beskr in (
                (pol_hid, "Policy för offentlighet antagen 2026"),
                (ihp_hid, "Informationshanteringsplan antagen 2026"),
                (prot_hid, "Styrelseprotokoll 2026-12-14"),
            ):
                conn.execute(
                    "UPDATE handling SET beskrivning = ?, process_kod = '1.1', allman_status = 'FORE_2027', "
                    "granskad_av = 'Rita Registrator', granskad_at = '2026-12-16T10:00:00+01:00' WHERE id = ?",
                    (beskr, hid),
                )
            conn.execute(
                "UPDATE handling SET beskrivning = 'Arbetsutkast intern', process_kod = '1.1', allman_status = 'EJ_ALLMAN', "
                "granskad_av = 'Rita Registrator', granskad_at = '2026-12-16T10:00:00+01:00' WHERE id = ?",
                (ej_hid,),
            )
    finally:
        conn.close()

    # 1. Sök-API:n returnerar FORE_2027 under valbara med fore_2027=True, men aldrig EJ_ALLMAN.
    r_sh = client.get("/api/styrdokument/sok-handling", params={"nyckel": "policy_offentlighet", "q": "antagen 2026"})
    assert r_sh.status_code == 200, r_sh.text
    val_h = {x["id"]: x for x in r_sh.json()["valbara"]}
    assert pol_hid in val_h and val_h[pol_hid]["fore_2027"] is True
    assert ej_hid not in val_h

    r_sb = client.get("/api/styrdokument/sok-beslut", params={"q": "2026-12-14"})
    assert r_sb.status_code == 200, r_sb.text
    val_b = {x["ref"]: x for x in r_sb.json()["valbara"]}
    assert f"h:{prot_hid}" in val_b and val_b[f"h:{prot_hid}"]["fore_2027"] is True

    # 2. Rullistorna på styrdokumentsidan och IHP visar FORE_2027-handlingarna med "Från före 2027" (aldrig råkod FORE_2027).
    s_pol = client.get("/installningar/styrdokument/policy_offentlighet").text
    assert "FORE_2027" not in s_pol
    soup_pol = BeautifulSoup(s_pol, "html.parser")
    opt_h = soup_pol.select_one(f"#sd-koppla-handling option[value='{pol_hid}']")
    assert opt_h is not None and "Från före 2027" in opt_h.get_text()
    opt_b = soup_pol.select_one(f"#sd-koppla-beslut option[value='h:{prot_hid}']")
    assert opt_b is not None and "Från före 2027" in opt_b.get_text()

    # 3. AI-sök inkluderar FORE_2027 och märker träffen med "Från före 2027".
    monkeypatch.setattr(sd, "SOK_LLM", lambda *a, **k: {"traffar": [{"handling_id": ihp_hid, "skal": "Skolans IHP 2026."}]})
    r_ai = client.post("/api/styrdokument/ihp/sok-handlingar", headers=_h(client))
    assert r_ai.status_code == 200, r_ai.text
    assert "Informationshanteringsplan antagen 2026" in r_ai.text
    assert "Från före 2027" in r_ai.text

    # 4. EJ_ALLMAN nekas fortfarande (400).
    assert client.post(
        "/api/styrdokument/policy_offentlighet/koppla-handling",
        data={"handling_id": str(ej_hid), "bekraftar": "1"},
        headers=_h(client),
    ).status_code == 400

    # 5. Koppla FORE_2027-policy + FORE_2027-protokoll samt aktivera FORE_2027-IHP.
    r_kp = client.post(
        "/api/styrdokument/policy_offentlighet/koppla-handling",
        data={"handling_id": str(pol_hid), "beslut_ref": f"h:{prot_hid}", "beslut_paragraf": "§ 4"},
        headers=_h(client),
    )
    assert r_kp.status_code == 200, r_kp.text
    assert client.post("/api/ihp/utkast", data={"egen_plan": "1"}, headers=_h(client)).status_code == 200
    r_ki = client.post(
        "/api/ihp/aktivera-egen",
        data={"handling_id": str(ihp_hid), "beslut_ref": f"h:{prot_hid}", "beslut_paragraf": "§ 5"},
        headers=_h(client),
    )
    assert r_ki.status_code == 200, r_ki.text

    # 6. T3/T4: Oinloggad besökare ser båda styrdokumenten öppet på /styrdokument redan före 2027 och kan öppna filerna!
    client.cookies.clear()
    r_opp = client.get("/styrdokument")
    assert r_opp.status_code == 200
    soup_opp = BeautifulSoup(r_opp.text, "html.parser")
    nycklar = {tr.get("data-nyckel") for tr in soup_opp.select("tr[data-nyckel]")}
    assert "policy_offentlighet" in nycklar
    assert "ihp" in nycklar
    assert client.get("/styrdokument/policy_offentlighet/fil").status_code == 200
    assert client.get("/styrdokument/ihp/fil").status_code == 200


def test_sok_sekretess_orakel_och_elevarende_null_process_sparras(env):
    """T3 (säkerhetsgranskning 2026-12-19):
    - sok-beslut och sok-handling får inte läcka sekretessmarkerad filtext/omaskerad beskrivning som sökorakel.
    - En handling med process_kod IS NULL inne i ett 3.x-elevärende får inte läcka in i styrdokumentsök.
    - Ogiltig nyckel eller 'delegation' på sok-handling ger 404.
    - Tom/NULL allman_status nekas (fail-closed) i _handling_ogiltig_orsak."""
    from diarium import styrdokument as sd
    from diarium.db import connect

    client, db = env
    logga_in(client, "ADMIN")

    hr_hid = _skapa_policy_handling(
        client,
        namn="HR_rehab_2027.txt",
        text="Konfidentiell rehabilitering hemligt-lonetillagg-xyz99 för medarbetare.",
    )
    elev_null_hid = _skapa_policy_handling(
        client,
        namn="Bilaga_elev_nullproc.txt",
        text="Känslig bilaga elevhemlighet-nullproc-q77 i elevärende utan processkod på handlingen.",
    )

    conn = connect(db)
    try:
        from diarium.service import ELEVARENDE_TYPER
        plats = ",".join("?" * len(ELEVARENDE_TYPER))
        rad_elev = conn.execute(
            f"SELECT id FROM arende WHERE process_kod LIKE '3.%' OR typ IN ({plats}) LIMIT 1",
            tuple(ELEVARENDE_TYPER),
        ).fetchone()
        if rad_elev:
            elev_aid = rad_elev["id"]
        else:
            with conn:
                elev_aid = conn.execute(
                    "INSERT INTO arende (arende_nr, rubrik, typ, process_kod, status, oppnad_at) "
                    "VALUES ('2026-9901', 'Elevärende test', 'KRANKNING', '3.3', 'OPPEN', '2026-12-16T10:00:00+01:00')"
                ).lastrowid
        with conn:
            conn.execute(
                "UPDATE handling SET beskrivning = 'Hemlig HR-handling rehab', process_kod = '2.1', "
                "allman_status = 'ALLMAN', sekretess_lagrum = '[\"OSL 39:1\"]', sekretess_falt = '[\"beskrivning\"]', "
                "granskad_av = 'Rita Registrator', granskad_at = '2026-12-16T10:00:00+01:00' WHERE id = ?",
                (hr_hid,),
            )
            conn.execute(
                "UPDATE handling SET arende_id = ?, process_kod = NULL, beskrivning = 'Bilaga i elevärende', "
                "allman_status = 'ALLMAN', granskad_av = 'Rita Registrator', granskad_at = '2026-12-16T10:00:00+01:00' "
                "WHERE id = ?",
                (elev_aid, elev_null_hid),
            )
    finally:
        conn.close()

    # 1. Fail-closed på tom/NULL allman_status.
    assert sd._handling_ogiltig_orsak({"allman_status": None, "granskad_av": "Rita"}) == "ej_allman"
    assert sd._handling_ogiltig_orsak({"allman_status": "", "granskad_av": "Rita"}) == "ej_allman"

    # 2. BESLUTSFATTARE och ADMIN får inget fulltext-sökorakel på sekretessmarkerad text och ingen läcka av 3.x-bilaga med NULL process_kod.
    for roll, nyckel in (("BESLUTSFATTARE", "plan_krankande"), ("ADMIN", "policy_offentlighet")):
        logga_in(client, roll)
        r_b = client.get("/api/styrdokument/sok-beslut", params={"q": "hemligt-lonetillagg-xyz99"})
        assert r_b.status_code == 200
        d_b = r_b.json()
        assert not any(x.get("ref") == f"h:{hr_hid}" for x in d_b["valbara"])
        assert not any(x.get("id") == hr_hid for x in d_b["ej_valbara"]), "Sekretessmarkerad filtext får inte fungera som sökorakel"

        r_e = client.get("/api/styrdokument/sok-handling", params={"nyckel": nyckel, "q": "elevhemlighet-nullproc-q77"})
        assert r_e.status_code == 200
        d_e = r_e.json()
        assert not any(x.get("id") == elev_null_hid for x in d_e["valbara"])
        assert not any(x.get("id") == elev_null_hid for x in d_e["ej_valbara"]), "Handling med NULL process_kod i 3.x-elevärende får aldrig läcka"

        r_eb = client.get("/api/styrdokument/sok-beslut", params={"q": "elevhemlighet-nullproc-q77"})
        assert r_eb.status_code == 200
        assert not any(x.get("id") == elev_null_hid for x in r_eb.json()["ej_valbara"])
        assert not any(x.get("ref") == f"h:{elev_null_hid}" for x in r_eb.json()["valbara"])

    # 3. Ogiltig nyckel / delegation på sok-handling ger 404.
    logga_in(client, "ADMIN")
    assert client.get("/api/styrdokument/sok-handling", params={"nyckel": "delegation", "q": "a"}).status_code == 404
    assert client.get("/api/styrdokument/sok-handling", params={"nyckel": "finns_inte", "q": "a"}).status_code == 404
