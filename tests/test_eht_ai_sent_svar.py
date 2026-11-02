"""Ett sent svar från AI-stödet skriver inte över det som en människa har sparat (fel 2026-11-02, ärende 2026-0022).

Två förslag till Åtgärder kördes samtidigt: ett i bakgrunden (ett steg blev gjort) och ett från knappen. Människan
skickade formuläret mellan dem, och det sista förslaget skrev över det inskickade (värdena försvann ur uppgiften;
handlingen i ärendet var rätt). Nu läser AI-stödet uppgiften igen i samma transaktion som det skriver, och knappen
väntar på förslaget som redan pågår. Via HTTP (AGENTS.md T1), med fel roll (T3)."""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht_formular import INFORMERA, nytt_krankningsarende, sida, skicka, uppgift  # noqa: E402

AI_TEXT = "AI-stödets text om något helt annat."


def _data(db, uid):
    import sqlite3
    c = sqlite3.connect(db)
    try:
        r = c.execute("SELECT data, klar_at FROM arende_uppgift WHERE id = ?", (uid,)).fetchone()
        return json.loads(r[0] or "{}"), r[1]
    finally:
        c.close()


def _llm_som_mellan(gor):
    """AI-stöd som svarar sent: medan det tänker gör människan något (gor), sedan kommer svaret."""
    async def llm(prompt, system, schema):
        if "pastaenden" in schema["properties"]:
            return {"pastaenden": [], "andringar": []}
        gor()
        return {k: AI_TEXT if k in ("vad", "direkt") else v for k, v in INFORMERA.items() if k in schema["properties"]}
    return llm


def _tyst_bakgrund(monkeypatch):
    from diarium import eht_ai

    async def fyll_arende(arende_id, llm=None, max_antal=3, bara_tomma=False):
        return 0
    monkeypatch.setattr(eht_ai, "fyll_arende", fyll_arende)


def test_sent_forslag_skriver_inte_over_inskickat_formular(env, monkeypatch):
    from diarium import eht_ai
    client, db = env
    _tyst_bakgrund(monkeypatch)
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "INFORMERA_REKTOR")
    os.environ["DIARIUM_DB"] = db

    def skicka_in():
        assert skicka(client, aid, uid, INFORMERA).status_code == 200
    assert asyncio.run(eht_ai.fyll_uppgift(uid, _llm_som_mellan(skicka_in), ifyllt={})) is False
    data, klar = _data(db, uid)
    assert klar and data["varden"]["vad"] == INFORMERA["vad"] and data.get("handling_id"), data
    assert data.get("utkast_av") != "AI", "det sena förslaget sparades inte"
    s = sida(client, aid, uid)
    assert INFORMERA["vad"] in s.select_one("#eht-formular").get_text() and AI_TEXT not in s.get_text()


def test_sent_forslag_skriver_inte_over_manniskans_utkast(env, monkeypatch):
    from diarium import eht_ai
    client, db = env
    _tyst_bakgrund(monkeypatch)
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "INFORMERA_REKTOR")
    os.environ["DIARIUM_DB"] = db
    eget = {**INFORMERA, "utkast": "1"}

    def spara_utkast():
        r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", data=eget, headers=cid(client))
        assert r.status_code == 204, r.text[:300]
    # Både bakgrunden (ifyllt None) och knappen (ifyllt) ger efter för människans utkast.
    for ifyllt in (None, {}):
        eget["vad"] = f"Det här skrev jag själv medan AI-stödet tänkte ({ifyllt})."
        assert asyncio.run(eht_ai.fyll_uppgift(uid, _llm_som_mellan(spara_utkast), ifyllt=ifyllt)) is False
        data, klar = _data(db, uid)
        assert not klar and data["utkast_av"] == "ANVANDARE" and data["utkast"]["vad"] == eget["vad"], data


def test_knappen_vantar_pa_forslaget_som_pagar(env, monkeypatch):
    from diarium import eht_ai
    client, db = env
    _tyst_bakgrund(monkeypatch)
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "INFORMERA_REKTOR")
    fragat = []

    async def fyll_uppgift(*a, **kw):
        fragat.append(a)
        return True
    monkeypatch.setattr(eht_ai, "fyll_uppgift", fyll_uppgift)
    eht_ai.PAGAR.add(uid)
    try:
        r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai", data={}, headers=cid(client))
        assert r.status_code == 409 and "fyller redan i" in r.text and not fragat, r.text[:300]
    finally:
        eht_ai.PAGAR.discard(uid)
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai", data={}, headers=cid(client))
    assert r.status_code == 204 and len(fragat) == 1 and uid not in eht_ai.PAGAR, r.text[:300]
    # Fel roll (T3): registratorn når inte elevärendets formulär.
    logga_in(client, "ADMIN")
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai", data={}, headers=cid(client))
    assert r.status_code in (403, 404) and len(fragat) == 1, r.status_code
