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

    # Fall 1: första anropet med tänkande ger ReadTimeout -> automatiskt omförsök med enable_thinking=False.
    def fake_post_timeout(url, json=None, headers=None, timeout=None):
        anrop.append({"body": json, "timeout": timeout})
        if len(anrop) == 1:
            raise httpx.ReadTimeout("timed out")
        return FakeResp(200, {"choices": [{"message": {"content": '{"foljer_lagen": true, "brister": [], "fragor": []}'}}]})

    monkeypatch.setattr(httpx, "post", fake_post_timeout)
    monkeypatch.delenv("DIARIUM_AI_TANK", raising=False)
    monkeypatch.delenv("DIARIUM_AI_NIVA", raising=False)
    res = ihp._llm("sys", "prompt", ihp.GRANSKA_SCHEMA)
    assert res["foljer_lagen"] is True
    assert len(anrop) == 2
    assert anrop[0]["body"]["max_tokens"] == 8192
    assert anrop[0]["body"]["reasoning_budget_tokens"] <= 4096
    assert anrop[0]["body"]["chat_template_kwargs"]["enable_thinking"] is True
    assert "strata_checkpoint" not in anrop[0]["body"]
    assert anrop[1]["body"]["chat_template_kwargs"]["enable_thinking"] is False
    assert "reasoning_budget_tokens" not in anrop[1]["body"]

    # Fall 2: första anropet ger tomt svar (llamAmpere avslutade tanken utan svar) -> omförsök utan tänkande.
    anrop.clear()

    def fake_post_tom(url, json=None, headers=None, timeout=None):
        anrop.append(json)
        if len(anrop) == 1:
            return FakeResp(200, {"choices": [{"message": {"content": ""}}]})
        return FakeResp(200, {"choices": [{"message": {"content": '{"foljer_lagen": false, "brister": [], "fragor": []}'}}]})

    monkeypatch.setattr(httpx, "post", fake_post_tom)
    res2 = ihp._llm("sys", "prompt", ihp.GRANSKA_SCHEMA)
    assert res2["foljer_lagen"] is False
    assert len(anrop) == 2 and anrop[1]["chat_template_kwargs"]["enable_thinking"] is False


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
