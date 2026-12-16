"""Tester för AI-analys av elevärenden skapade från inkomna mejl/handlingar (beslut av användaren 2026-12-16).

Se plan: docs/plan/2026-12-16_eht_mejl_ai_analys.md.
"""
import asyncio
import json
import sqlite3

from bs4 import BeautifulSoup
from test_ui_flows import env, logga_in  # noqa: F401


def _skapa_mejlhandling(db, text, avsandare="Sara Lindqvist <sara.lindqvist@example.se>"):
    """Skapa en inkommen mejlhandling via service/intake-lagret som agenten tar emot."""
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.store import get_store
    conn = connect(db)
    try:
        hid = ingest(conn, get_store(), text.encode("utf-8"), "mejl_anmalan.txt", "text/plain",
                     aktor=("SYSTEM", None), kanal="MEJL")
        with conn:
            conn.execute(
                "UPDATE handling SET riktning = 'INKOMMEN', avsandare = ?, beskrivning = ?, "
                "ai_larm = 'krankning', inkom_at = '2026-12-13T09:30:00+01:00' WHERE id = ?",
                (avsandare, "Anmälan – kränkande behandling – åk 5", hid),
            )
        return hid
    finally:
        conn.close()


def test_elevarende_fran_larm_fyller_anmalan_data_och_blockerar_komplettering(env):
    """Ett mejl med larm='krankning' ger anmalan_data utan intern kompletterings-epost."""
    from diarium.db import connect
    from diarium import eht, eht_komplettera
    _client, db = env
    text = (
        "Hej,\n\nJag skriver om min son Leo i 5A. De senaste tre veckorna har två klasskamrater "
        "stängt ute honom och i fredags slog en av dem honom hårt i ryggen.\n\n"
        "Med vänlig hälsning\nSara Lindqvist\n070-318 22 47"
    )
    hid = _skapa_mejlhandling(db, text)
    conn = connect(db)
    try:
        aid = eht.elevarende_fran_larm(conn, hid)
        assert aid is not None
        row = conn.execute("SELECT anmalan_data FROM arende WHERE id = ?", (aid,)).fetchone()
        anm = json.loads(row["anmalan_data"] or "{}")
        assert anm.get("original") and "Leo i 5A" in anm["original"]
        assert anm.get("kalla") == "MEJL"
        assert anm.get("avsandare") == "Sara Lindqvist <sara.lindqvist@example.se>"
        assert anm.get("anmalare") == "Sara Lindqvist"
        assert anm.get("handling_id") == hid
        # Externa mejl får aldrig skicka interna personal-kompletteringslänkar.
        assert not anm.get("epost")
        epost, hinder = eht_komplettera.kan_fraga(conn, aid)
        assert epost is None and hinder
    finally:
        conn.close()


def test_sortera_anmalan_for_mejlarende_hittar_okopplade_och_aktiverar_huvudman(env):
    """sortera_anmalan på ett mejlärende sparar allvar, sammanfattning, okopplade namn (verifierade) och UI-knapp."""
    from diarium.db import connect
    from diarium import eht, eht_ai
    client, db = env
    text = (
        "Hej,\n\nJag skriver om min son Leo i 5A. De senaste tre veckorna har två klasskamrater "
        "stängt ute honom från leken. I fredags slog en av dem honom hårt i ryggen.\n\n"
        "Med vänlig hälsning\nSara Lindqvist"
    )
    hid = _skapa_mejlhandling(db, text)
    conn = connect(db)
    try:
        aid = eht.elevarende_fran_larm(conn, hid)
    finally:
        conn.close()

    # Fake LLM svarar på pass 1 (sort + personer inkl. en påhittad som ska filtreras bort), pass 2 (formulär), pass 3 (kontroll).
    svar_lista = [
        {
            "sort": "KRANKNING",
            "sort_text": "",
            "sammanfattning": "Anmälaren berättar att hennes son Leo i 5A blivit utfryst i tre veckor och slagen i ryggen.",
            "personer": [
                {"namn": "Leo", "roll": "ELEV", "klass": "5A", "del": "UTSATT"},
                {"namn": "Sara Lindqvist", "roll": "VARDNADSHAVARE", "klass": "", "del": "ANNAN"},
                {"namn": "Påhittad Elev", "roll": "ELEV", "klass": "9Z", "del": "UTOVARE"},
            ],
        },
        {
            "allvar": "Upprepad kränkning",
            "nar": "2026-12-11",
            "var": "Skolgården",
            "vad": "Uteslutning under tre veckor samt ett slag i ryggen vid cykelstället.",
        },
        {"andringar": []},
    ]

    async def fake_llm(prompt, system, schema=None):
        return svar_lista.pop(0)

    conn = connect(db)
    try:
        ok = asyncio.run(eht_ai.sortera_anmalan(aid, llm=fake_llm, conn=conn))
        assert ok is True
        a = dict(conn.execute("SELECT * FROM arende WHERE id = ?", (aid,)).fetchone())
        anm = json.loads(a["anmalan_data"])
        assert anm["sorterad"]["av"] == "AI"
        assert anm["allvar"] == "Upprepad kränkning"
        assert eht.lagen_kraver(conn, aid) is True
        okopplade = anm.get("ai_okopplade") or []
        namn_okopplade = [x["namn"] for x in okopplade]
        assert "Leo" in namn_okopplade
        assert "Sara Lindqvist" in namn_okopplade
        # Påhittat namn som inte står i mejlet ska filtreras bort.
        assert "Påhittad Elev" not in namn_okopplade
    finally:
        conn.close()

    # Kontrollera UI som BESLUTSFATTARE (T4): Anmälan via e-post, Inskickad av, huvudman-knapp och 1-klicks deltagare.
    logga_in(client, "BESLUTSFATTARE")
    r = client.get(f"/eht/arenden/{aid}")
    assert r.status_code == 200
    s = BeautifulSoup(r.text, "html.parser")
    assert "Anmälan via e-post" in s.select_one("#anmalan-rubrik").get_text()
    assert "Sara Lindqvist" in s.select_one("#anmal-sortering").get_text()
    assert s.select_one("#huvudman-skicka") is not None
    okopp_box = s.select_one("#ai-okopplade")
    assert okopp_box is not None
    assert "Leo" in okopp_box.get_text()

    # T1: Lägg till Leo via 1-klicksformuläret i #ai-okopplade; efteråt ska Leo finnas i #eht-deltagare och inte i #ai-okopplade.
    leo_form = next(f for f in okopp_box.find_all("form") if f.find("input", {"name": "namn", "value": "Leo"}))
    data = {i["name"]: i.get("value", "") for i in leo_form.find_all("input") if i.get("name")}
    r_add = client.post(leo_form["hx-post"], data=data, headers={"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"})
    assert r_add.status_code == 200, r_add.text

    s2 = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert "Leo" in s2.select_one("#eht-deltagare").get_text()
    okopp2 = s2.select_one("#ai-okopplade")
    assert okopp2 is None or "Leo" not in [i.get("value") for i in okopp2.find_all("input", {"name": "namn"})]

    # T3: REVISOR och ADMIN får inte köra /api/eht/arenden/{id}/sortera.
    for roll in ("REVISOR", "ADMIN"):
        logga_in(client, roll)
        r_forb = client.post(f"/api/eht/arenden/{aid}/sortera", headers={"X-CSRF": client.cookies.get("csrf", "")})
        assert r_forb.status_code == 403, (roll, r_forb.status_code)


def test_forbered_anmalan_fran_handling_aterhamtar_befintligt_mejlarende(env):
    """Redan skapade mejlärenden utan anmalan_data (som 2026-0023) fångas upp automatiskt av sortera_alla."""
    from diarium.db import connect
    from diarium import eht, eht_ai
    _client, db = env
    text = "Hej, min son Leo i 5A har blivit utfryst på rasterna i tre veckor. Hälsningar Sara Lindqvist."
    hid = _skapa_mejlhandling(db, text)
    conn = connect(db)
    try:
        aid = eht.elevarende_fran_larm(conn, hid)
        # Simulera ett äldre ärende skapat före denna ändring (anmalan_data = NULL).
        with conn:
            conn.execute("UPDATE arende SET anmalan_data = NULL WHERE id = ?", (aid,))
        assert eht.forbered_anmalan_fran_handling(conn, aid) is True
        anm = json.loads(conn.execute("SELECT anmalan_data FROM arende WHERE id = ?", (aid,)).fetchone()[0])
        assert anm["kalla"] == "MEJL" and "Leo i 5A" in anm["original"]
    finally:
        conn.close()
