"""Personalens anmälningar via Personalportalen (/lamna-in?val=elev -> /anmal):
- Registreras som UPPRATTAD (2 kap. 10–11 §§ TF) med upprattad_av = anmälaren och kanal = PERSONALPORTAL ("Personalportal (webben)"),
  inte INKOMMEN / "Öppet diarium (webben)" (beslut av användaren 2026-11-23).
- Olyckshändelser sorteras till ärendetypen OLYCKA och får inte tvångsmässigt elevärendets sekretessgolv OSL 23:2 st.2,
  så att sekretessmarkeringen följer handlingens faktiska innehåll (inget, OSL 21:1, 23:1, 23:3, 25:1 osv.).
"""
import json
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_eht_anmal import ANMALAN, _skicka, falsk_ai, nollstall  # noqa: E402,F401
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401


def _conn(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def test_personalanmalan_blir_upprattad_med_personalportal_och_visas_ratt(env, monkeypatch):
    from diarium import service
    client, db = env
    falsk_ai(monkeypatch)
    aid = _skicka(client, db)

    c = _conn(db)
    h = c.execute("SELECT * FROM handling WHERE arende_id = ?", (aid,)).fetchone()
    assert h["riktning"] == "UPPRATTAD"
    assert h["upprattad_at"] and h["inkom_at"] is None
    assert h["upprattad_av"] == "Ola Idrott"
    assert h["avsandare"] is None
    assert h["kanal"] == "PERSONALPORTAL"
    # Inget personnamn i audit_logg
    loggar = c.execute("SELECT efter FROM audit_logg WHERE tabell = 'handling' AND rad_id = ?", (str(h["id"]),)).fetchall()
    assert all("Ola Idrott" not in (r["efter"] or "") for r in loggar)

    # AI-klassning får inte ändra riktning till INKOMMEN eller skriva över upprattad_av
    kod = c.execute("SELECT kod FROM process LIMIT 1").fetchone()[0]
    service.klassa(c, h["id"], "inkommen_handling", "ALLMAN", kod, "INKOMMEN", "2026-11-23",
                   "Diarium", "Skolan", "Anmälan om kränkande behandling", aktor=("AI", "AI"))
    h2 = c.execute("SELECT riktning, avsandare, upprattad_av, inkom_at, upprattad_at FROM handling WHERE id = ?",
                   (h["id"],)).fetchone()
    assert h2["riktning"] == "UPPRATTAD"
    assert h2["avsandare"] is None
    assert h2["upprattad_av"] == "Ola Idrott"
    assert h2["inkom_at"] is None and h2["upprattad_at"]
    c.close()

    # Handlingssidan visar Personalportal (webben), aldrig Öppet diarium (webben), och registratorn kan spara den
    logga_in(client, "ADMIN")
    sida = client.get(f"/handlingar/{h['id']}")
    assert sida.status_code == 200
    assert "Personalportal (webben)" in sida.text
    assert "Öppet diarium (webben)" not in sida.text
    s = BeautifulSoup(sida.text, "html.parser")
    vald_kanal = s.select_one("#f-kanal option[selected]")
    assert vald_kanal and vald_kanal["value"] == "PERSONALPORTAL"
    r_spara = client.post(
        f"/api/handlingar/{h['id']}",
        data={
            "beskrivning": h["beskrivning"],
            "datum": h["upprattad_at"][:10],
            "riktning": "UPPRATTAD",
            "upprattad_av": "Ola Idrott",
            "allman_status": "ALLMAN",
            "process_kod": kod,
            "sekretess_lagrum": "OSL 23:2 st.2",
            "kanal": "PERSONALPORTAL",
        },
        headers=cid(client),
        follow_redirects=False,
    )
    assert r_spara.status_code == 200, r_spara.text


def test_olyckshandelse_sorteras_till_olycka_utan_tvangssekretess_och_foljer_innehall(env, monkeypatch):
    """En vanlig olycka via /lamna-in?val=elev blir OLYCKA och tvingas inte till OSL 23:2 st.2; känsliga olyckor får rätt lagrum."""
    from diarium import eht_ai, service
    client, db = env

    async def falsk_olycka_llm(prompt, system, schema):
        if "sort" in schema["properties"]:
            return {
                "sort": "OLYCKA",
                "sort_text": "",
                "sammanfattning": "Anmälaren berättar att en elev i 7A ramlade på skolgården och fick ett skrubbsår på knät.",
                "personer": [{"namn": "Vera Vaskadotter", "roll": "ELEV", "klass": "7A", "del": "UTSATT"}],
                "saknas": [],
            }
        return {"andringar": []}

    monkeypatch.setattr(eht_ai, "_test_llm", None, raising=False)
    monkeypatch.setattr("diarium.agent.ask_llm", lambda p, s, sc, tank=False: falsk_olycka_llm(p, s, sc))

    olycka_form = {
        **ANMALAN,
        "allvar": "ANNAT",
        "vad": "Vera Vaskadotter i 7A snubblade på skolgården på rasten och fick ett litet skrubbsår på knät.",
    }
    aid = _skicka(client, db, data=olycka_form)

    c = _conn(db)
    a = c.execute("SELECT typ, rubrik FROM arende WHERE id = ?", (aid,)).fetchone()
    assert a["typ"] == "OLYCKA"
    assert a["rubrik"].startswith("Anmälan om olycka eller tillbud")

    h = c.execute("SELECT id, beskrivning, riktning, kanal, upprattad_av, sekretess_lagrum FROM handling WHERE arende_id = ?",
                  (aid,)).fetchone()
    assert h["beskrivning"] == "Anmälan om olycka eller tillbud"
    assert h["riktning"] == "UPPRATTAD"
    assert h["kanal"] == "PERSONALPORTAL"
    assert h["upprattad_av"] == "Ola Idrott"
    # Det automatiska elevärendegolvet (OSL 23:2 st.2) är borttaget för OLYCKA
    assert json.loads(h["sekretess_lagrum"] or "[]") == []

    # PDF-texten har inte vilseledande rubriken "Anmälan till elevhälsan" för ANNAT
    pdf_text = c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'",
                         (h["id"],)).fetchone()["extraherad_text"]
    assert "Anmälan till elevhälsan" not in pdf_text
    assert "Personalportalen" in pdf_text

    # Olästa EHT-notiser för det omsorterade olycksärendet är markerade lästa
    assert c.execute("SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan' AND lank = ? AND lest = 0",
                     (f"/eht/arenden/{aid}",)).fetchone()[0] == 0

    # AI-klassning utan känsliga uppgifter (vanligt skrubbsår) ger tom sekretess — INTE tvångsmässigt OSL 23:2 st.2
    kod = c.execute("SELECT kod FROM process LIMIT 1").fetchone()[0]
    service.klassa(c, h["id"], "inkommen_handling", "ALLMAN", kod, "UPPRATTAD", "2026-11-23",
                   "", "", "Anmälan om olycka eller tillbud", sekretess_lagrum=[], aktor=("AI", "AI"))
    assert json.loads(c.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (h["id"],)).fetchone()[0] or "[]") == []

    # AI-klassning av en olycka på fritidshem eller med allvarlig hälsouppgift behåller exakt rätt lagrum
    service.klassa(c, h["id"], "inkommen_handling", "ALLMAN", kod, "UPPRATTAD", "2026-11-23",
                   "", "", "Anmälan om olycka på fritidshem", sekretess_lagrum=["OSL 23:3"], aktor=("AI", "AI"))
    assert json.loads(c.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (h["id"],)).fetchone()[0] or "[]") == ["OSL 23:3"]
    c.close()


def test_manniskas_sekretessmarkering_ror_inte_sortering_till_olycka(env, monkeypatch):
    """T3: Om en människa manuellt satt sekretessmarkering får AI-sortering till OLYCKA aldrig ta bort den."""
    from diarium import eht, service
    client, db = env
    # Skapa anmälan utan AI-sortering först
    monkeypatch.setattr("diarium.eht_ai.sortera_anmalan", lambda *a, **k: None)
    aid = _skicka(client, db, data={**ANMALAN, "allvar": "ANNAT", "vad": "Elev svimmade på skolgården, har epilepsi."})
    c = _conn(db)
    hid = c.execute("SELECT id FROM handling WHERE arende_id = ?", (aid,)).fetchone()["id"]
    uid = str(c.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1").fetchone()["id"])
    kid = service.sekretess_kontroll_skapa(c, hid, uid, ["OSL 21:1"], [], "Känslig diagnos i olycksanmälan.",
                                           {"instammer": True, "kommentar": "OK"})["id"]
    service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 21:1"]}, aktor=("ANVANDARE", uid), sekretess_kontroll_id=kid)
    # Nu sorterar AI till OLYCKA -> människans OSL 21:1 står kvar orörd
    eht.anmal_sortering_spara(c, aid, "OLYCKA", {"sammanfattning": "Elev svimmade."}, {"gjord": True, "andringar": []})
    assert json.loads(c.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (hid,)).fetchone()[0]) == ["OSL 21:1"]
    c.close()
