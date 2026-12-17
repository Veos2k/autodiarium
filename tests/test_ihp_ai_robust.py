"""Tester för snabb och robust AI-granskning av informationshanteringsplanen (beslut av användaren 2026-12-16).

Se plan: docs/plan/2026-12-16_ihp_ai_snabb_och_robust.md.
"""
import json
import sqlite3
from datetime import timedelta

import httpx
import pytest
from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def test_kompakt_granskning_krymper_prompten_utan_att_tappa_fakta(env):
    """Kompakt sammanfattning för GRANSKA är mycket mindre än rå JSON men behåller lagstöd, tider och avsnitt."""
    from diarium import ihp
    from diarium.db import connect

    _client, db = env
    conn = connect(db)
    try:
        plan = ihp.mall(conn)
    finally:
        conn.close()

    ra = json.dumps(plan, ensure_ascii=False)
    kompakt = ihp._kompakt_for_granskning(plan)
    assert len(kompakt) < len(ra) * 0.65, (len(kompakt), len(ra))
    assert "3.5" in kompakt and "Bevaras" in kompakt
    assert "Syfte och omfattning" in kompakt


def test_llm_har_tanketak_och_forsoker_igen_utan_tanke(monkeypatch):
    """ihp._llm sätter max_tokens + reasoning_budget_tokens och försöker igen utan tänkande vid timeout/502/tomt svar."""
    from diarium import ihp

    anrop = []

    class FakeResp:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self._payload = payload or {}

        def raise_for_status(self):
            if self.status_code >= 400:
                req = httpx.Request("POST", "http://local/v1/chat/completions")
                raise httpx.HTTPStatusError("err", request=req, response=httpx.Response(self.status_code, request=req))

        def json(self):
            return self._payload

    # Fall 1: första anropet med tänkande ger ReadTimeout -> omförsök med thinking low -> omförsök med thinking false.
    def fake_post_timeout(url, json=None, headers=None, timeout=None):
        anrop.append({"body": dict(json), "timeout": timeout})
        if len(anrop) < 3:
            raise httpx.ReadTimeout("timed out")
        return FakeResp(200, {"choices": [{"message": {"content": '{"foljer_lagen": true, "brister": [], "fragor": []}'}}]})

    monkeypatch.setattr(httpx, "post", fake_post_timeout)
    monkeypatch.delenv("DIARIUM_AI_TANK", raising=False)
    monkeypatch.delenv("DIARIUM_AI_NIVA", raising=False)
    res = ihp._llm("sys", "prompt", ihp.GRANSKA_SCHEMA)
    assert res["foljer_lagen"] is True
    assert len(anrop) == 3
    assert anrop[0]["body"]["max_tokens"] == 8192
    assert anrop[0]["body"]["reasoning_budget_tokens"] <= 4096
    assert anrop[0]["body"]["chat_template_kwargs"]["enable_thinking"] is True
    assert "strata_checkpoint" not in anrop[0]["body"]
    # Steg 2: thinking low med mindre budget.
    assert anrop[1]["body"]["chat_template_kwargs"]["enable_thinking"] is True
    assert anrop[1]["body"]["reasoning_effort"] == "low"
    assert anrop[1]["body"]["reasoning_budget_tokens"] == 1024
    # Steg 3: thinking false först när även low misslyckas.
    assert anrop[2]["body"]["chat_template_kwargs"]["enable_thinking"] is False
    assert "reasoning_budget_tokens" not in anrop[2]["body"]
    assert "reasoning_effort" not in anrop[2]["body"]

    # Fall 2: första anropet ger tomt svar -> steg 2 (thinking low) lyckas direkt utan att behöva thinking false.
    anrop.clear()

    def fake_post_low_ok(url, json=None, headers=None, timeout=None):
        anrop.append(dict(json))
        if len(anrop) == 1:
            return FakeResp(200, {"choices": [{"message": {"content": ""}}]})
        return FakeResp(200, {"choices": [{"message": {"content": '{"foljer_lagen": false, "brister": [], "fragor": []}'}}]})

    monkeypatch.setattr(httpx, "post", fake_post_low_ok)
    res2 = ihp._llm("sys", "prompt", ihp.GRANSKA_SCHEMA)
    assert res2["foljer_lagen"] is False
    assert len(anrop) == 2
    assert anrop[1]["chat_template_kwargs"]["enable_thinking"] is True
    assert anrop[1]["reasoning_effort"] == "low"


def test_ny_sparning_avbryter_foraldrat_jobb_och_tydligt_timeoutfel(env, monkeypatch):
    """En ny sparning ersätter ett pågående granskningsjobb för ett gammalt utkast i stället för 30 min låsning."""
    from diarium import ai_narvaro, ihp
    from diarium.service import stockholm_now

    client, db = env
    logga_in(client, "ADMIN")
    # Skapa utkast först så versionen finns.
    assert client.get("/installningar/ihp").status_code == 200
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    vid = c.execute("SELECT id FROM ihp_version WHERE status = 'UTKAST' ORDER BY id DESC LIMIT 1").fetchone()["id"]
    # Simulera ett pågående jobb för ett äldre plan_hash.
    gammalt_id = c.execute(
        "INSERT INTO ihp_ai (version_id, typ, status, fraga, plan_hash, skapad_at) VALUES (?, 'GRANSKA', 'KOR', '', 'gammalhash', ?)",
        (vid, stockholm_now().isoformat()),
    ).lastrowid
    # Och ett fastnat jobb äldre än 10 minuter.
    fastnat_id = c.execute(
        "INSERT INTO ihp_ai (version_id, typ, status, fraga, plan_hash, skapad_at) VALUES (?, 'GRANSKA', 'KOR', '', 'fastnat', ?)",
        (vid, (stockholm_now() - timedelta(minutes=15)).isoformat()),
    ).lastrowid
    c.commit()
    c.close()

    # Spara nytt utkast: ska INTE blockeras utan markera det gamla som AVBRUTEN och det fastnade som FEL.
    r = client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "12"}, headers=_h(client))
    assert r.status_code == 200, r.text

    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    assert c.execute("SELECT status FROM ihp_ai WHERE id = ?", (gammalt_id,)).fetchone()["status"] == "AVBRUTEN"
    assert c.execute("SELECT status FROM ihp_ai WHERE id = ?", (fastnat_id,)).fetchone()["status"] == "FEL"
    assert ai_narvaro.jobb_ihp(c, gammalt_id, "ADMIN") is None

    # Vid ReadTimeout sparas ett begripligt svenskt felmeddelande (aldrig tom sträng).
    monkeypatch.setattr(ihp, "LLM", lambda *a: (_ for _ in ()).throw(httpx.ReadTimeout("")))
    r2 = client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "13"}, headers=_h(client))
    assert r2.status_code == 200
    senaste = c.execute("SELECT id, status, resultat_json FROM ihp_ai ORDER BY id DESC LIMIT 1").fetchone()
    assert senaste["status"] == "FEL"
    fel_txt = json.loads(senaste["resultat_json"])["fel"]
    assert "tidsgräns" in fel_txt.lower() or "tid" in fel_txt.lower()
    j_info = ai_narvaro.jobb_ihp(c, senaste["id"], "ADMIN")
    assert j_info["status"] == "fel" and fel_txt in j_info["text"]
    c.close()


def test_ai_ko_vantar_pa_sekretessprovning_och_tappar_inte_bulkfiler_efter_30_min(env):
    """ai-ko:1 säger INTE 'Klart!' medan nyligen klassade handlingar fortfarande väntar på sekretessprövning (steg 2),
    och en handling som väntat > 30 minuter i en stor batch tappar inte sin steg 2-status."""
    from datetime import datetime, timezone
    from diarium import ai_narvaro, guide
    from diarium.db import connect

    client, db = env
    logga_in(client, "ADMIN")
    c = connect(db)
    try:
        nu = datetime.now(timezone.utc)
        with c:
            c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', ?)", (nu.isoformat(),))
            # Markera seedade handlingar som redan prövade så bara vår testbatch är öppen.
            c.execute("UPDATE handling SET sekretess_ai_at = ? WHERE sekretess_ai_at IS NULL", (nu.isoformat(),))
            # Skapa en ny handling som är klar med steg 1 (process_kod satt) men väntar på steg 2 (sekretess_ai_at IS NULL),
            # uppladdad för 45 minuter sedan (större än gamla 30-minutersgränsen).
            hid = c.execute(
                "INSERT INTO handling (riktning, allman_status, kanal, inkom_at, process_kod, beskrivning, ai_vantar) "
                "VALUES ('INKOMMEN', 'ALLMAN', 'UPLOAD', ?, '3.1', 'Bulkfil 1', 0)",
                ((nu - timedelta(minutes=45)).isoformat(),),
            ).lastrowid
            c.execute(
                "INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at) "
                "VALUES (?, 'abc123bulk', 'text/plain', 40, 'bulk1.txt', 'ORIGINAL', 'Text i bulkfilen.', ?)",
                (hid, (nu - timedelta(minutes=45)).isoformat()),
            )
        h = dict(c.execute("SELECT * FROM handling WHERE id = ?", (hid,)).fetchone())
        assert guide._sekretess_pagar(c, h) is True, "45 min gammal bulkfil ska fortfarande räknas som väntande i steg 2"
        j_ko = ai_narvaro.jobb_ai_ko(c, "ADMIN")
        assert j_ko is not None and j_ko["status"] == "pagar", j_ko
        assert "sekretess" in j_ko["text"].lower()

        # Först när sekretess_ai_at sätts blir ai-ko:1 klar!
        with c:
            c.execute("UPDATE handling SET sekretess_ai_at = ? WHERE id = ?", (nu.isoformat(), hid))
        j_klar = ai_narvaro.jobb_ai_ko(c, "ADMIN")
        assert j_klar["status"] == "klar"
    finally:
        c.close()

    # T1: Uppladdning av > 5 filer via /api/skapa/filer tar också med ai-ko:1 i X-AI-Jobb.
    filer = [("filer", (f"fil_{i}.txt", f"Innehåll i dokument nummer {i}.".encode("utf-8"), "text/plain")) for i in range(6)]
    r = client.post("/api/skapa/filer", files=filer, data={"riktning": "INKOMMEN"}, headers=_h(client))
    assert r.status_code == 200, r.text
    jobb_ids = [j["id"] for j in json.loads(r.headers.get("X-AI-Jobb") or "[]")]
    assert "ai-ko:1" in jobb_ids, jobb_ids


def test_ihp_fastnat_grans_och_atomisk_start(env, monkeypatch):
    """IHP AI-jobb: gränsen för fastnade jobb är över hela omförsöksbudgeten, ett 11 minuter gammalt jobb avbryts
    inte, och två samtidiga starter ger bara ett jobb (granskningen 2026-12-17)."""
    import threading
    from diarium import ihp
    from diarium.db import connect
    from diarium.service import stockholm_now

    assert ihp._STUCK_MINUTER * 60 > 240 + 180 + 180, "måste vara längre än alla omförsök i _llm"

    client, db = env
    logga_in(client, "ADMIN")
    assert client.get("/installningar/ihp").status_code == 200
    conn = connect(db)
    try:
        v = conn.execute("SELECT id, plan_json FROM ihp_version WHERE status = 'UTKAST' ORDER BY id DESC LIMIT 1").fetchone()
        vid = v["id"]
        ph = ihp.plan_hash(json.loads(v["plan_json"]))
        with conn:
            conn.execute("UPDATE ihp_ai SET status = 'FEL' WHERE status = 'KOR'")
            jobb_id = conn.execute(
                "INSERT INTO ihp_ai (version_id, typ, status, fraga, plan_hash, skapad_at) VALUES (?, 'GRANSKA', 'KOR', '', ?, ?)",
                (vid, ph, (stockholm_now() - timedelta(minutes=11)).isoformat()),
            ).lastrowid
        with pytest.raises(ValueError, match="arbetar redan"):
            ihp.starta_ai(db, vid, "GRANSKA")
        assert conn.execute("SELECT status FROM ihp_ai WHERE id = ?", (jobb_id,)).fetchone()["status"] == "KOR"
        with conn:
            conn.execute("UPDATE ihp_ai SET status = 'FEL' WHERE status = 'KOR'")
    finally:
        conn.close()

    # Två samtidiga starter: bara en tråd släpps igenom, den andra får ValueError.
    started = []
    monkeypatch.setattr(ihp, "_kor_ai", lambda *a: started.append(a))
    orig_nu = ihp._nu

    def langsammare_nu():
        import time
        time.sleep(0.05)
        return orig_nu()

    monkeypatch.setattr(ihp, "_nu", langsammare_nu)
    bar = threading.Barrier(2)
    fel = []

    def starta():
        bar.wait()
        try:
            ihp.starta_ai(db, vid, "GRANSKA")
        except Exception as e:  # noqa: BLE001
            fel.append(e)

    tr = [threading.Thread(target=starta) for _ in range(2)]
    for x in tr:
        x.start()
    for x in tr:
        x.join()
    assert len(started) == 1, f"{len(started)} jobb startade; fel={fel}"
    assert len(fel) == 1 and isinstance(fel[0], ValueError), fel
