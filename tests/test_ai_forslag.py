"""Gate (senior): AI-stödet föreslår uppgifter i en ny handling av sig självt, också i en tjänsteanteckning som
läggs i ett ärende (fel hittat av användaren 2026-09-27: inga förslag, och ingen syntes att något hände).

- AI-stödet skriver aldrig över det som en människa har fyllt i.
- En granskad handling klassas inte om, och ligger inte kvar i AI-stödets kö.
- Sidan visar att AI-stödet arbetar, och laddar förslagen när de är klara (HX-Trigger: ai-klar)."""
import sqlite3
from datetime import datetime, timezone, timedelta

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def _anteckning(client):
    r = client.post("/api/skapa/anteckning", data={"typ": "TELEFON", "rubrik": "Samtal om skolskjuts",
                    "med_vem": "vårdnadshavare till elev i 4B", "text": "Hen frågade om tiderna.", "datum": "2026-03-02"},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    return r.json()["handling_id"]


def test_anteckningen_vantar_pa_ai_och_ai_skriver_inte_over_fakta(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _anteckning(client)
    from diarium.service import inkorg_lista, klassa
    c = _db(db)
    assert hid in [r["id"] for r in inkorg_lista(c)], "en ny anteckning ska få förslag av AI-stödet"
    klassa(c, hid, "inkommen_handling", "ALLMAN", "9.9", "INKOMMEN", "2027-01-01", "Fel avsändare", "Fel mottagare",
           "Fel beskrivning", aktor=("AI", "AI"))
    h = c.execute("SELECT * FROM handling WHERE id = ?", (hid,)).fetchone()
    assert h["process_kod"] == "9.9", "AI-stödet föreslår det som inte är ifyllt"
    assert h["riktning"] == "UPPRATTAD" and h["beskrivning"] == "Samtal om skolskjuts"
    # Anteckningen har inte skickats: ingen avsändare eller mottagare, och AI-stödet fyller inte i dem (2026-09-28).
    assert not h["mottagare"] and not h["avsandare"]
    assert h["upprattad_at"].startswith("2026-03-02") and h["inkom_at"] is None, "datumet är fakta: upprättad, inte inkommen"
    assert hid not in [r["id"] for r in inkorg_lista(c)]


def test_granskad_handling_lamnar_kon(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _anteckning(client)
    c = _db(db)
    with c:
        c.execute("UPDATE handling SET granskad_av = 'Rita' WHERE id = ?", (hid,))
    from diarium.service import inkorg_lista
    assert hid not in [r["id"] for r in inkorg_lista(c)]


def test_ai_tar_aldrig_bort_taggar_som_en_manniska_satt(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _anteckning(client)
    c = _db(db)
    from diarium.service import tagg_satt
    t1, t2 = [r["slug"] for r in c.execute("SELECT slug FROM tagg WHERE godkand = 1 AND slug IS NOT NULL LIMIT 2")]
    tagg_satt(c, hid, [t1], aktor=("ANVANDARE", "1"))
    tagg_satt(c, hid, [t2], aktor=("AI", "AI"))
    slugs = {r[0] for r in c.execute("SELECT t.slug FROM handling_tagg ht JOIN tagg t ON t.id = ht.tagg_id WHERE ht.handling_id = ?", (hid,))}
    assert slugs == {t1, t2}


def test_sidan_visar_att_ai_stodet_arbetar_och_sager_till_nar_det_ar_klart(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _anteckning(client)
    c = _db(db)
    # AI-stödet är inte igång: sidan säger det.
    assert "AI-stödet är inte igång" in client.get(f"/handlingar/{hid}").text
    # AI-stödet frågar efter arbete (puls): sidan visar att det läser, och frågar igen.
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', ?)",
                  (datetime.now(timezone.utc).isoformat(),))
    # Ändrat medvetet (beslut av användaren 2026-12-02, docs/plan/2026-12-02_ai_status_i_fraga_ai.md):
    # AI-läget visas nu i Fråga AI via data-ai-jobb och /api/ai/aktivitet i stället för en toppbanner med hx-get.
    html = client.get(f"/handlingar/{hid}").text
    assert "AI-stödet läser handlingen" in html and f"handling:{hid}" in html and "data-ai-jobb=" in html
    assert f"handling:{hid}" in client.get(f"/skapa?nya={hid}").text
    r_akt = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}")
    assert r_akt.status_code == 200 and r_akt.json()["jobb"][0]["status"] == "pagar"
    r = client.get(f"/handlingar/{hid}/ai-lage", headers={"HX-Request": "true"})
    assert r.status_code == 200 and "HX-Trigger" not in r.headers
    # Klart steg 1 -> steg 2 (sekretessprövning) när sekretess_direkt är på; helt klar när sekretess_ai_at är satt.
    with c:
        c.execute("UPDATE handling SET process_kod = '9.9' WHERE id = ?", (hid,))
    r = client.get(f"/handlingar/{hid}/ai-lage", headers={"HX-Request": "true"})
    assert r.headers.get("HX-Trigger") == "ai-klar" and "klart=" in r.headers.get("set-cookie", "")
    st2 = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()["jobb"][0]
    assert st2["status"] == "pagar" and st2["steg"] == 2
    with c:
        c.execute("UPDATE handling SET sekretess_ai_at = ? WHERE id = ?",
                  (datetime.now(timezone.utc).isoformat(), hid))
    assert client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()["jobb"][0]["status"] == "klar"
    assert "ai-lage-klar" not in client.get(f"/handlingar/{hid}").text, "märket AI:ns förslag räcker sedan"
    # En gammal puls betyder att AI-stödet har stannat.
    with c:
        c.execute("UPDATE handling SET process_kod = NULL WHERE id = ?", (hid,))
        c.execute("UPDATE installning SET varde = ? WHERE nyckel = 'ai_puls'",
                  ((datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(),))
    assert "AI-stödet är inte igång" in client.get(f"/handlingar/{hid}").text


def test_ai_stodet_som_arbetar_lange_ar_igang_och_bara_registratorn_fyller_i(env):
    """Användaren 2026-10-22: en ny tjänsteanteckning sa "inte igång" och "Fyll i uppgifterna själv" medan AI-stödet
    prövade andra handlingar, och beslutsfattaren kan inte fylla i något på sidan."""
    client, db = env
    logga_in(client, "ADMIN")
    hid = _anteckning(client)
    c = _db(db)
    # Ett anrop till språkmodellen kan ta mer än en minut: två minuter utan puls är fortfarande igång.
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', ?)",
                  ((datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat(),))
    assert "AI-stödet läser handlingen" in client.get(f"/handlingar/{hid}").text
    with c:
        c.execute("UPDATE installning SET varde = ? WHERE nyckel = 'ai_puls'",
                  ((datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(),))
    assert "Fyll i uppgifterna själv" in client.get(f"/handlingar/{hid}").text
    logga_in(client, "BESLUTSFATTARE")
    html = client.get(f"/handlingar/{hid}").text
    assert "Registratorn fyller i uppgifterna" in html and "Fyll i uppgifterna själv" not in html
    r = client.get(f"/handlingar/{hid}/ai-lage", headers={"HX-Request": "true"})
    assert "Registratorn fyller i uppgifterna" in r.text


def test_tom_ko_fyller_inte_loggen(env):
    """AI-stödet frågar var 5:e sekund. En tom fråga ska inte ge en rad i loggen, bara en puls."""
    _, db = env
    import os
    os.environ["DIARIUM_DB"] = db
    from diarium import mcp_server
    c = _db(db)
    with c:
        c.execute("UPDATE handling SET process_kod = COALESCE(process_kod, '9.9')")
    fore = c.execute("SELECT COUNT(*) FROM audit_logg").fetchone()[0]
    assert mcp_server.tool_inkorg_lista() == []
    assert c.execute("SELECT COUNT(*) FROM audit_logg").fetchone()[0] == fore
    assert c.execute("SELECT varde FROM installning WHERE nyckel = 'ai_puls'").fetchone()
