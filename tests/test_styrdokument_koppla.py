"""Tester för koppling av befintlig handling till styrdokument, AI-sök och framtida delegationsbeslut.

Beslut av användaren 2026-12-16. Se plan: docs/plan/2026-12-16_styrdokument_koppla_och_delegation.md (SK1–SK3).
"""
from datetime import date, timedelta
from bs4 import BeautifulSoup
from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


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
