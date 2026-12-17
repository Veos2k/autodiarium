"""Tester för koppling av befintlig handling till styrdokument, AI-sök och framtida delegationsbeslut.

Beslut av användaren 2026-12-16. Se plan: docs/plan/2026-12-16_styrdokument_koppla_och_delegation.md (SK1–SK3).
"""
from datetime import date, timedelta
from bs4 import BeautifulSoup
from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def _godkann(db, hid, process_kod="1.1"):
    """Samma läge som efter att registratorn granskat och godkänt handlingen i diariet."""
    from diarium.db import connect
    conn = connect(db)
    try:
        with conn:
            conn.execute(
                "UPDATE handling SET process_kod = COALESCE(process_kod, ?), allman_status = 'ALLMAN', "
                "granskad_av = 'Rita Registrator', granskad_at = '2026-12-16T10:00:00+01:00' WHERE id = ?",
                (process_kod, hid),
            )
    finally:
        conn.close()


def _skapa_policy_handling(client, namn="Rutin_utlamnande_2027.pdf", text="Rutin för utlämnande av allmänna handlingar fastställd av styrelsen."):
    r = client.post(
        "/api/skapa/filer",
        files=[("filer", (namn, text.encode("utf-8"), "text/plain"))],
        data={"riktning": "UPPRATTAD"},
        headers=_h(client),
    )
    assert r.status_code == 200, r.text
    return r.json()["nya"][0]


def test_sk1_sk2_koppla_befintlig_handling_och_ai_sok(env, monkeypatch):
    """T1 + T3 + T4 + SK1 + SK2: Ladda upp befintlig policy som handling -> AI-sök föreslår den ->
    koppla som gällande styrdokument utan att skapa dubblett; sekretessmarkerad handling nekas;
    otillåtna roller (REVISOR, HUVUDMAN, EHT, oinloggad) nekas."""
    from diarium import styrdokument as sd
    from diarium.db import connect

    client, db = env
    logga_in(client, "ADMIN")
    hid = _skapa_policy_handling(
        client,
        namn="Rutin_utlamnande_allmanna_handlingar.txt",
        text="Rutin för utlämnande av allmänna handlingar och prövning enligt 2 kap. TF och OSL.",
    )
    # Skapa även en sekretessmarkerad elevhandling som aldrig får kopplas eller läckas i AI-sök.
    sekr_hid = _skapa_policy_handling(
        client,
        namn="Elevjournal_hemlig.txt",
        text="Känslig uppgift om elev i klass 4A.",
    )
    conn = connect(db)
    try:
        with conn:
            conn.execute(
                "UPDATE handling SET process_kod = '1.1', beskrivning = 'Rutin för utlämnande av allmänna handlingar 2027', "
                "granskad_av = 'Rita Registrator', granskad_at = '2026-12-16T10:00:00+01:00' WHERE id = ?",
                (hid,),
            )
            conn.execute(
                "UPDATE handling SET process_kod = '3.1', beskrivning = 'Elevärende med sekretess', "
                "sekretess_lagrum = '[\"OSL 23:2 st.2\"]' WHERE id = ?",
                (sekr_hid,),
            )
        fore_antal = conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    finally:
        conn.close()

    # T4: Styrdokumentet säger Saknas före koppling, och sidan har formulär + AI-sökknapp.
    sida_fore = BeautifulSoup(client.get("/installningar/styrdokument/rutin_begaran").text, "html.parser")
    assert "Saknas" in sida_fore.select_one("#lage").get_text()
    assert sida_fore.select_one("#sd-koppla-form") is not None
    assert sida_fore.select_one("#sd-sok-ai-knapp") is not None

    # SK2: Mocka AI-svaret och kontrollera att AI-sök returnerar matchningen + aldrig sekretesshandlingen.
    def fake_llm(system, prompt, schema, tanke_tak=1024):
        assert "Elevjournal_hemlig" not in prompt
        return {"traffar": [
            {"handling_id": hid, "skal": "Innehåller skolans rutin för utlämnande av allmänna handlingar."},
            {"handling_id": sekr_hid, "skal": "Ska filtreras bort av servern."},
        ]}

    monkeypatch.setattr(sd, "SOK_LLM", fake_llm)
    r_sok = client.post("/api/styrdokument/rutin_begaran/sok-handlingar", headers=_h(client))
    assert r_sok.status_code == 200, r_sok.text
    assert "sqlite3.Row" not in r_sok.text and "2026-" in r_sok.text
    assert "Rutin för utlämnande av allmänna handlingar 2027" in r_sok.text
    assert "Innehåller skolans rutin" in r_sok.text
    assert "Elevärende med sekretess" not in r_sok.text

    # SK2 fallback: när AI kastar fel ska nyckelordssökning ändå hitta handlingen.
    monkeypatch.setattr(sd, "SOK_LLM", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("AI nere")))
    r_fb = client.post("/api/styrdokument/rutin_begaran/sok-handlingar", headers=_h(client))
    assert r_fb.status_code == 200, r_fb.text
    assert "Rutin för utlämnande av allmänna handlingar 2027" in r_fb.text

    # SK1: Utan bekraftar=1 på osignerad fil -> 400.
    r_ej_bekr = client.post(
        "/api/styrdokument/rutin_begaran/koppla-handling",
        data={"handling_id": str(hid)},
        headers=_h(client),
    )
    assert r_ej_bekr.status_code == 400

    # SK1: Sekretessmarkerad handling nekas (400).
    r_sekr = client.post(
        "/api/styrdokument/rutin_begaran/koppla-handling",
        data={"handling_id": str(sekr_hid), "bekraftar": "1"},
        headers=_h(client),
    )
    assert r_sekr.status_code == 400

    # T3: Oinloggad och otillåtna roller nekas.
    for roll in ("REVISOR", "HUVUDMAN", "EHT", "BESLUTSFATTARE"):
        logga_in(client, roll)
        assert client.post("/api/styrdokument/rutin_begaran/sok-handlingar", headers=_h(client)).status_code == 403
        assert client.post(
            "/api/styrdokument/rutin_begaran/koppla-handling",
            data={"handling_id": str(hid), "bekraftar": "1"},
            headers=_h(client),
        ).status_code == 403
    client.cookies.clear()
    assert client.post("/api/styrdokument/rutin_begaran/sok-handlingar").status_code == 401

    # SK1: ADMIN kopplar befintlig handling som gällande — inga dubbletter!
    logga_in(client, "ADMIN")
    r_ok = client.post(
        "/api/styrdokument/rutin_begaran/koppla-handling",
        data={"handling_id": str(hid), "bekraftar": "1"},
        headers=_h(client),
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["handling_id"] == hid

    conn = connect(db)
    try:
        # Exakt samma antal handlingar (ingen dubblett skapad!).
        assert conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == fore_antal
        g = sd.gallande(conn, "rutin_begaran")
        assert g is not None and g["handling_id"] == hid
    finally:
        conn.close()

    # T4: Översikten och dokumentets sida visar nu Gäller!
    sida_efter = BeautifulSoup(client.get("/installningar/styrdokument/rutin_begaran").text, "html.parser")
    assert "Gäller" in sida_efter.select_one("#lage").get_text()
    oversikt = BeautifulSoup(client.get("/installningar/styrdokument").text, "html.parser")
    rad = next(tr for tr in oversikt.select("table.styrdokument tbody tr") if "begäran om allmän handling" in tr.get_text().lower())
    assert rad["data-lage"] == "GALLER"


def test_sk3_framtida_delegation_visas_inte_som_saknas(env):
    """SK3: Ett underskrivet delegationsbeslut med framtida 'gäller från'-datum (status VANTAR)
    visas som 'Gäller från <datum>' i Styrdokument i stället för 'Saknas'."""
    from diarium import styrdokument as sd
    from diarium.db import connect

    client, db = env
    logga_in(client, "ADMIN")
    framtid = (date.today() + timedelta(days=30)).isoformat()

    # Registrera ett underskrivet delegationsbeslut med framtida startdatum via HTTP (T1).
    conn = connect(db)
    try:
        with conn:
            conn.execute("UPDATE delegation SET status = 'ERSATT' WHERE status = 'GALLER'")
        bo_id = conn.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' LIMIT 1").fetchone()["id"]
    finally:
        conn.close()

    r_u = client.post("/api/delegation", data={"person_ids": str(bo_id), "galler_fran": framtid}, headers=_h(client))
    assert r_u.status_code in (200, 201), r_u.text
    did = r_u.json()["id"]
    r_reg = client.post(
        f"/api/delegation/{did}/underskriven",
        files={"file": ("delegation_2027.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n", "application/pdf")},
        data={"bekraftar": "1"},
        headers=_h(client),
    )
    assert r_reg.status_code == 200, r_reg.text

    conn = connect(db)
    try:
        lage = sd.lage(conn, "delegation")
        assert lage["kod"] == "GALLER", lage
        assert lage["vantar_datum"] == framtid, lage
        assert f"Gäller från {framtid}" in lage["text"]
    finally:
        conn.close()

    # T4: Översikten visar "Gäller från ..." och INTE "Saknas".
    s = BeautifulSoup(client.get("/installningar/styrdokument").text, "html.parser")
    rad = next(tr for tr in s.select("table.styrdokument tbody tr") if "Delegationsbeslut" in tr.get_text())
    assert rad["data-lage"] == "GALLER"
    assert "Gäller från" in rad.get_text()
    assert "Saknas" not in rad.get_text()


def test_sk4_faststall_genom_protokoll_handling_och_arende(env):
    """T1 + T4 + SK4: Koppla/ladda upp styrdokument med ett signerat protokoll (handling) eller ärende som
    beslutsunderlag — kräver inte separat underskriftskryssruta på själva policyn, visar klickbar länk under Läget,
    kopplar styrelse_protokoll_beslut automatiskt och förväljer senaste protokollet på nästa styrdokument."""
    from diarium import styrdokument as sd
    from diarium.db import connect

    client, db = env
    logga_in(client, "ADMIN")

    # 1. Skapa en befintlig policyhandling och ett signerat styrelseprotokoll (via HTTP T1).
    pol_hid = _skapa_policy_handling(
        client,
        namn="Policy_offentlighet_2027.txt",
        text="Policy för offentlighet och meddelarskydd antagen vid styrelsemöte.",
    )
    _godkann(db, pol_hid)
    r_prot = client.post(
        "/api/styrelsen/protokoll",
        files={"file": ("Styrelseprotokoll_2026-12-14.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n", "application/pdf")},
        data={"sammantrade": "2026-12-14", "bekraftar": "1"},
        headers=_h(client),
    )
    assert r_prot.status_code in (200, 201), r_prot.text

    conn = connect(db)
    try:
        prot = conn.execute("SELECT id, handling_id FROM styrelse_protokoll ORDER BY id DESC LIMIT 1").fetchone()
        prot_pid, prot_hid = prot["id"], prot["handling_id"]
        prot_aid = conn.execute("SELECT arende_id FROM handling WHERE id = ?", (prot_hid,)).fetchone()["arende_id"]
        elev_aid = conn.execute("SELECT id FROM arende WHERE typ = 'KRANKNING' LIMIT 1").fetchone()
        elev_aid = elev_aid["id"] if elev_aid else None
    finally:
        conn.close()
    _godkann(db, prot_hid)

    # 2. Koppla policy_offentlighet med beslut_ref=h:<prot_hid> och paragraf § 7 UTAN bekraftar=1!
    r_koppla = client.post(
        "/api/styrdokument/policy_offentlighet/koppla-handling",
        data={"handling_id": str(pol_hid), "beslut_ref": f"h:{prot_hid}", "beslut_paragraf": "§ 7"},
        headers=_h(client),
    )
    assert r_koppla.status_code == 200, r_koppla.text

    conn = connect(db)
    try:
        g = sd.gallande(conn, "policy_offentlighet")
        assert g is not None and g["handling_id"] == pol_hid
        assert g["signering"] == "PROTOKOLL"
        assert g["beslut_handling_id"] == prot_hid
        assert g["beslut_paragraf"] == "§ 7"
        # Auto-kopplad i styrelse_protokoll_beslut!
        pb = conn.execute(
            "SELECT paragraf FROM styrelse_protokoll_beslut WHERE protokoll_id = ? AND styrdokument_id = ?",
            (prot_pid, g["id"]),
        ).fetchone()
        assert pb is not None and pb["paragraf"] == "§ 7"
    finally:
        conn.close()

    # T4: Sidan visar beslutslänken till protokollet, och översikten visar "fastställt i protokoll".
    s_pol = BeautifulSoup(client.get("/installningar/styrdokument/policy_offentlighet").text, "html.parser")
    lage_txt = s_pol.select_one("#lage").get_text(" ", strip=True)
    assert "Gäller" in lage_txt and "§ 7" in lage_txt
    assert s_pol.select_one(f'#lage a[href="/handlingar/{prot_hid}"]') is not None
    ov = BeautifulSoup(client.get("/installningar/styrdokument").text, "html.parser")
    rad_pol = next(tr for tr in ov.select("table.styrdokument tbody tr") if "meddelarskydd" in tr.get_text().lower())
    assert "fastställt i protokoll" in rad_pol.get_text().lower()

    # 3. Nästa styrdokument förväljer senaste protokollet i beslut_ref-listan.
    s_nasta = BeautifulSoup(client.get("/installningar/styrdokument/riktlinje_personal").text, "html.parser")
    opt = s_nasta.select_one(f'#sd-koppla-beslut option[value="h:{prot_hid}"]')
    assert opt is not None and opt.has_attr("selected")

    # 4. Ladda upp färdigt dokument kopplat till ärende (a:<prot_aid>) UTAN bekraftar=1!
    r_fard = client.post(
        "/api/styrdokument/riktlinje_personal/fardigt",
        files={"file": ("Riktlinje_personal.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n", "application/pdf")},
        data={"beslut_ref": f"a:{prot_aid}", "beslut_paragraf": "§ 8"},
        headers=_h(client),
    )
    assert r_fard.status_code == 200, r_fard.text
    s_rikt = BeautifulSoup(client.get("/installningar/styrdokument/riktlinje_personal").text, "html.parser")
    assert s_rikt.select_one(f'#lage a[href="/arenden/{prot_aid}"]') is not None

    # 5. Elevärende nekas som beslut_ref (400).
    if elev_aid:
        r_elev = client.post(
            "/api/styrdokument/beslut_avgifter/koppla-handling",
            data={"handling_id": str(pol_hid), "beslut_ref": f"a:{elev_aid}"},
            headers=_h(client),
        )
        assert r_elev.status_code == 400


def test_sk5_sk6_dag1_framtida_delegation_och_egen_ihp_aktivera_direkt(env):
    """T1 + T3 + T4 + SK5 + SK6:
    - Dag 1 steg 3 är Klart även när delegationsbeslutet börjar gälla i framtiden (VANTAR).
    - Dag 1 steg 2 visar tydligt vad som saknas och kräver inga inlämningsmappar när e-post finns.
    - Egen IHP (egen_plan=1) startar inte tvingande AI-granskning och kan aktiveras direkt med uppladdad
      IHP-handling + signerat styrelseprotokoll (beslut_ref), utan ny styrelseunderskrift -> Dag 1 steg 4 blir Klart."""
    from diarium import ihp, styrdokument as sd
    from diarium.db import connect

    client, db = env
    logga_in(client, "ADMIN")
    framtid = (date.today() + timedelta(days=30)).isoformat()

    # 1. SK5: Framtida delegationsbeslut (VANTAR) räcker för Dag 1 steg 3.
    conn = connect(db)
    try:
        with conn:
            conn.execute("UPDATE delegation SET status = 'ERSATT' WHERE status = 'GALLER'")
            # Ta bort eht_anmal_doman för att se tydlig saknas-text i steg 2.
            conn.execute("DELETE FROM installning WHERE nyckel = 'eht_anmal_doman'")
        bo_id = conn.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' LIMIT 1").fetchone()["id"]
    finally:
        conn.close()

    r_u = client.post("/api/delegation", data={"person_ids": str(bo_id), "galler_fran": framtid}, headers=_h(client))
    assert r_u.status_code in (200, 201), r_u.text
    did = r_u.json()["id"]
    r_reg = client.post(
        f"/api/delegation/{did}/underskriven",
        files={"file": ("delegation_2027.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n", "application/pdf")},
        data={"bekraftar": "1"},
        headers=_h(client),
    )
    assert r_reg.status_code == 200, r_reg.text

    s_idag = BeautifulSoup(client.get("/").text, "html.parser")
    steg = [li.get_text(" ", strip=True) for li in s_idag.select("#dag1-checklista li.dag1-steg")]
    assert any("Användare och beslutsrätt" in t and "Klart" in t for t in steg), steg
    assert any("E-post och Personalingång" in t and "Saknas:" in t and "e-postdomän" in t.lower() for t in steg), steg
    steg2_a = s_idag.select_one("#dag1-checklista a[href='/installningar#eht_anmal_doman']")
    assert steg2_a is not None, "Saknad e-postdomän ska länka direkt till #eht_anmal_doman så rätt sektion öppnas"

    # 2. SK6: Ladda upp skolans egen IHP + signerat styrelseprotokoll, spara egen_plan=1 -> ingen AI-granskning krävs!
    ihp_hid = _skapa_policy_handling(
        client,
        namn="Informationshanteringsplan_2027.txt",
        text="Skolans fastställda informationshanteringsplan 2027.",
    )
    _godkann(db, ihp_hid)
    r_prot = client.post(
        "/api/styrelsen/protokoll",
        files={"file": ("Styrelseprotokoll_ihp.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n", "application/pdf")},
        data={"sammantrade": "2026-12-14", "bekraftar": "1"},
        headers=_h(client),
    )
    assert r_prot.status_code in (200, 201), r_prot.text
    conn = connect(db)
    try:
        prot_hid = conn.execute("SELECT handling_id FROM styrelse_protokoll ORDER BY id DESC LIMIT 1").fetchone()["handling_id"]
        ai_fore = conn.execute("SELECT COUNT(*) FROM ihp_ai").fetchone()[0]
    finally:
        conn.close()
    _godkann(db, prot_hid)

    r_spara = client.post(
        "/api/ihp/utkast",
        data={"egen_plan": "1", "egen_plan_ref": f"Handling #{ihp_hid}", "p_3.5_bevarandetid": "11"},
        headers=_h(client),
    )
    assert r_spara.status_code == 200, r_spara.text
    conn = connect(db)
    try:
        # Inget automatiskt GRANSKA-jobb startades för egen_plan=1!
        assert conn.execute("SELECT COUNT(*) FROM ihp_ai").fetchone()[0] == ai_fore
    finally:
        conn.close()

    # T4: /installningar/ihp visar direktaktiveringsformuläret för egen plan (#ihp-egen-form).
    s_ihp = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert s_ihp.select_one("#ihp-egen-form") is not None

    # T3: Icke-ADMIN nekas.
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(
        "/api/ihp/aktivera-egen",
        data={"handling_id": str(ihp_hid), "beslut_ref": f"h:{prot_hid}"},
        headers=_h(client),
    ).status_code == 403

    # SK6: ADMIN aktiverar den egna planen direkt med uppladdad IHP-handling + styrelseprotokoll (utan bekraftar=1 och utan AI-granskning!).
    logga_in(client, "ADMIN")
    r_akt = client.post(
        "/api/ihp/aktivera-egen",
        data={"handling_id": str(ihp_hid), "beslut_ref": f"h:{prot_hid}", "beslut_paragraf": "§ 5"},
        headers=_h(client),
    )
    assert r_akt.status_code == 200, r_akt.text

    conn = connect(db)
    try:
        g_ihp = ihp.gallande(conn)
        assert g_ihp is not None and g_ihp["handling_id"] == ihp_hid
        assert conn.execute("SELECT bevarandetid_ar FROM process WHERE kod = '3.5'").fetchone()[0] == 11
        g_sd = sd.gallande(conn, "ihp")
        assert g_sd is not None and g_sd["handling_id"] == ihp_hid and g_sd["signering"] == "PROTOKOLL"
        assert g_sd["beslut_handling_id"] == prot_hid and g_sd["beslut_paragraf"] == "§ 5"
    finally:
        conn.close()

    # T4: Dag 1 steg 4 (IHP) är nu Klart och /installningar/ihp visar länk till protokollet!
    s_idag2 = BeautifulSoup(client.get("/").text, "html.parser")
    steg2 = [li.get_text(" ", strip=True) for li in s_idag2.select("#dag1-checklista li.dag1-steg")]
    assert any("Informationshanteringsplan" in t and "Klart" in t for t in steg2), steg2
    s_ihp2 = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert s_ihp2.select_one(f'#lage a[href="/handlingar/{prot_hid}"]') is not None


def test_sk7_underskrift_utkast_genom_protokoll_utan_fil(env):
    """T1 + T4 + SK7: När ett IHP-utkast väntar på underskrift (_underskrift.html) kan registratorn
    peka direkt på det signerade styrelseprotokollet (handling) utan att ladda upp någon ny fil ->
    IHP blir gällande, kopplas till protokollet och bevarandetiderna aktiveras."""
    from diarium import ihp, styrdokument as sd
    from diarium.db import connect

    client, db = env
    logga_in(client, "ADMIN")

    # 1. Registrera ett signerat styrelseprotokoll.
    r_prot = client.post(
        "/api/styrelsen/protokoll",
        files={"file": ("Styrelseprotokoll_beslut.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n", "application/pdf")},
        data={"sammantrade": "2026-12-15", "bekraftar": "1"},
        headers=_h(client),
    )
    assert r_prot.status_code in (200, 201), r_prot.text
    conn = connect(db)
    try:
        prot = conn.execute("SELECT id, handling_id FROM styrelse_protokoll ORDER BY id DESC LIMIT 1").fetchone()
        prot_pid, prot_hid = prot["id"], prot["handling_id"]
    finally:
        conn.close()
    _godkann(db, prot_hid)

    # 2. Skapa ett IHP-utkast för underskrift via HTTP (så _underskrift.html visas på /installningar/ihp).
    assert client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "12"}, headers=_h(client)).status_code == 200
    r_u = client.post("/api/ihp/underskrift", headers=_h(client))
    assert r_u.status_code == 200, r_u.text
    sid = r_u.json()["id"]

    # T4: /installningar/ihp visar #underskrift med fält för att välja signerat styrelseprotokoll/ärende!
    s_ihp = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    sel = s_ihp.select_one(f"#underskrift select[name='beslut_ref']")
    assert sel is not None, "Fältet för att välja styrelseprotokoll saknas i #underskrift"
    assert sel.select_one(f"option[value='h:{prot_hid}']") is not None
    # Filfältet får inte ha HTML required när man ska kunna registrera via enbart protokoll.
    fil_inp = s_ihp.select_one("#underskrift input[type='file']")
    assert fil_inp is not None and not fil_inp.has_attr("required")

    # 3. Registrera genom att BARA peka på protokollet (ingen uppladdad fil, ingen bekraftar-kryssruta!).
    r_ok = client.post(
        f"/api/styrdokument/{sid}/underskriven",
        data={"beslut_ref": f"h:{prot_hid}", "beslut_paragraf": "§ 9"},
        headers=_h(client),
    )
    assert r_ok.status_code == 200, r_ok.text
    hid = r_ok.json()["handling_id"]

    conn = connect(db)
    try:
        g_ihp = ihp.gallande(conn)
        assert g_ihp is not None and g_ihp["handling_id"] == hid
        assert conn.execute("SELECT bevarandetid_ar FROM process WHERE kod = '3.5'").fetchone()[0] == 12
        g_sd = sd.gallande(conn, "ihp")
        assert g_sd is not None and g_sd["signering"] == "PROTOKOLL"
        assert g_sd["beslut_handling_id"] == prot_hid and g_sd["beslut_paragraf"] == "§ 9"
        pb = conn.execute(
            "SELECT paragraf FROM styrelse_protokoll_beslut WHERE protokoll_id = ? AND styrdokument_id = ?",
            (prot_pid, g_sd["id"]),
        ).fetchone()
        assert pb is not None and pb["paragraf"] == "§ 9"
    finally:
        conn.close()





def test_sk1_negativ_behorighet_sekretess_falt_elev_ogranskad_och_visning(env):
    """T3 + T4 + SK1: Gemensam behörighetskontroll för styrdokument (granskningen 2026-12-17): en handling med
    sekretess bara i sekretess_falt, en elevhandling (3.x), en icke-allmän eller en ogranskad handling får varken
    föreslås, kopplas eller användas som beslut, och länkning uppgraderar aldrig statusen tyst. Gällande lista och
    öppna sidan döljer en handling som senare blivit sekretessmarkerad, elevhandling, icke-allmän eller ogranskad."""
    from diarium import styrdokument as sd
    from diarium.db import connect

    client, db = env
    logga_in(client, "ADMIN")

    def ny_handling(namn):
        return _skapa_policy_handling(client, namn=namn, text=f"Innehåll i {namn}.")

    sekr = ny_handling("Sekretess_falt_2027.txt")
    elev = ny_handling("Elevhandling_2027.txt")
    ej_allman = ny_handling("Ej_allman_2027.txt")
    ogranskad = ny_handling("Ogranskad_2027.txt")
    giltig = ny_handling("Giltig_policy_2027.txt")

    conn = connect(db)
    try:
        with conn:
            conn.execute("UPDATE handling SET process_kod = '1.1', allman_status = 'ALLMAN', granskad_av = "
                         "'Rita Registrator', granskad_at = '2026-12-16T10:00:00+01:00', sekretess_falt = ? WHERE id = ?",
                         ('["beskrivning"]', sekr))
            conn.execute("UPDATE handling SET process_kod = '3.1', allman_status = 'ALLMAN', granskad_av = "
                         "'Rita Registrator', granskad_at = '2026-12-16T10:00:00+01:00' WHERE id = ?", (elev,))
            conn.execute("UPDATE handling SET process_kod = '1.1', allman_status = 'EJ_ALLMAN', granskad_av = "
                         "'Rita Registrator', granskad_at = '2026-12-16T10:00:00+01:00' WHERE id = ?", (ej_allman,))
            conn.execute("UPDATE handling SET process_kod = '1.1', allman_status = 'ALLMAN', granskad_av = NULL, "
                         "granskad_at = NULL WHERE id = ?", (ogranskad,))
            conn.execute("UPDATE handling SET process_kod = '1.1', allman_status = 'ALLMAN', granskad_av = "
                         "'Rita Registrator', granskad_at = '2026-12-16T10:00:00+01:00' WHERE id = ?", (giltig,))
        kand = {k["id"] for k in sd.kandidat_handlingar(conn, "rutin_begaran", limit=100)}
        assert giltig in kand
        for hid in (sekr, elev, ej_allman, ogranskad):
            assert hid not in kand, hid
        # plan_krankande har ingen egen elevhandlings-undantag längre.
        assert elev not in {k["id"] for k in sd.kandidat_handlingar(conn, "plan_krankande", limit=100)}
        beslut_refs = {k["ref"] for k in sd.beslut_kandidater(conn)["handlingar"]}
        for hid in (sekr, elev, ej_allman, ogranskad):
            assert f"h:{hid}" not in beslut_refs, hid
    finally:
        conn.close()

    # Koppling av varje otillåten handling nekas (400) och ändrar inget.
    for hid in (sekr, elev, ej_allman, ogranskad):
        r = client.post("/api/styrdokument/rutin_begaran/koppla-handling",
                        data={"handling_id": str(hid), "bekraftar": "1"}, headers=_h(client))
        assert r.status_code == 400, (hid, r.status_code, r.text[:200])

    logga_in(client, "BESLUTSFATTARE")
    r_plan = client.post("/api/styrdokument/plan_krankande/koppla-handling",
                         data={"handling_id": str(elev), "bekraftar": "1"}, headers=_h(client))
    assert r_plan.status_code == 400
    logga_in(client, "ADMIN")

    conn = connect(db)
    try:
        og = conn.execute("SELECT granskad_av FROM handling WHERE id = ?", (ogranskad,)).fetchone()
        ej = conn.execute("SELECT allman_status FROM handling WHERE id = ?", (ej_allman,)).fetchone()
        assert og["granskad_av"] is None, "länkning får inte sätta granskad_av"
        assert ej["allman_status"] == "EJ_ALLMAN", "länkning får inte sätta ALLMAN"
    finally:
        conn.close()

    # Beslutshandling (protokoll) med sekretess_falt eller 3.x nekas och listas inte heller.
    for hid in (sekr, elev, ogranskad):
        r_b = client.post("/api/styrdokument/rutin_begaran/koppla-handling",
                          data={"handling_id": str(giltig), "bekraftar": "1", "beslut_ref": f"h:{hid}"},
                          headers=_h(client))
        assert r_b.status_code == 400, (hid, r_b.status_code, r_b.text[:200])

    # En giltig koppling kan göras, men den visade handlingen måste själv vara behörig hela vägen ut.
    r_ok = client.post("/api/styrdokument/rutin_begaran/koppla-handling",
                       data={"handling_id": str(giltig), "bekraftar": "1"}, headers=_h(client))
    assert r_ok.status_code == 200, r_ok.text

    def syns():
        conn = connect(db)
        try:
            return "rutin_begaran" in {d["nyckel"] for d in sd.gallande_alla(conn)}
        finally:
            conn.close()

    assert syns()
    assert client.get("/styrdokument/rutin_begaran").status_code == 200
    for sql, params in (
        ("UPDATE handling SET sekretess_falt = ? WHERE id = ?", ('["beskrivning"]', giltig)),
        ("UPDATE handling SET sekretess_falt = '[]', process_kod = '3.1' WHERE id = ?", (giltig,)),
        ("UPDATE handling SET process_kod = '1.1', allman_status = 'EJ_ALLMAN' WHERE id = ?", (giltig,)),
        ("UPDATE handling SET allman_status = 'ALLMAN', granskad_av = NULL WHERE id = ?", (giltig,)),
    ):
        conn = connect(db)
        try:
            with conn:
                conn.execute(sql, params)
        finally:
            conn.close()
        assert not syns(), sql
        assert client.get("/styrdokument/rutin_begaran").status_code == 404, sql

    # Egen IHP: samma avvisning för elevhandling, sekretess_falt och ogranskad handling.
    assert client.post("/api/ihp/utkast", data={"egen_plan": "1", "p_3.5_bevarandetid": "11"},
                       headers=_h(client)).status_code == 200
    for hid in (sekr, elev, ogranskad):
        r_ihp = client.post("/api/ihp/aktivera-egen",
                            data={"handling_id": str(hid), "bekraftar": "1"}, headers=_h(client))
        assert r_ihp.status_code == 400, (hid, r_ihp.status_code, r_ihp.text[:200])
