"""Godkännande av en handling: varningen utan process, kravet på ett ställningstagande till sekretessen när AI-stödet
har larmat (användaren 2026-11-09), kön till AI-stödet och rutan som går att stänga.

Granskningen 2026-11-11 (F14, F17): kravet gällde bara knappen på handlingssidan. Godkänn markerade på Idag och
automatiskt godkännande gick förbi. De nya testerna längst ned går genom sidorna, och AI-stödets del görs som AI-stödet
gör den (service.klassa med aktören AI, samma anrop som MCP-verktyget). Testerna överst låg förut i
test_kalendarium_rubrik.py; de lägger in handlingar med SQL och är kvar som de var.
"""
import os
import sqlite3
import sys

import pymupdf as fitz
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_kalendarium_bevarande import _h  # noqa: E402,F401
from test_ui_flows import env, logga_in  # noqa: E402,F401

def _klocka_i_2027(monkeypatch):
    """Testet sparar ett datum i 2027, som demodatan. Ett datum före 2027 blir FORE_2027 och ett datum efter
    i dag nekas (M7). Klockan i service ställs därför till mitten av 2027, så att testet inte beror på dagens datum."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from diarium import service
    monkeypatch.setattr(service, "stockholm_now", lambda: datetime(2027, 6, 1, 12, 0, tzinfo=ZoneInfo("Europe/Stockholm")))



def test_godkann_utan_process_varnar_och_kraver_ett_val(env):
    """Utan process räknas ingen bevarandetid fram. Godkännandet ska varna och kräva ett eget val (användaren 2026-11-09)."""
    client, db = env
    logga_in(client, "ADMIN")
    from diarium.db import connect
    c = connect(db)
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning) "
              "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Provhandling')")
    hid = c.execute("SELECT MAX(id) FROM handling").fetchone()[0]
    c.commit(); c.close()
    falt = {"beskrivning": "Provhandling", "datum": "2027-03-01T10:00", "riktning": "INKOMMEN",
            "allman_status": "ALLMAN", "kanal": "MEJL", "process_kod": "", "handlingstyp": ""}
    # Utan val: uppgifterna sparas, men handlingen godkänns inte.
    r = client.post(f"/api/handlingar/{hid}?godkann=1", data=falt,
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 200, r.text
    c = connect(db)
    h = c.execute("SELECT granskad_av, process_kod FROM handling WHERE id = ?", (hid,)).fetchone()
    assert h["granskad_av"] is None, "utan val ska handlingen inte godkännas"
    c.close()
    # Sidan visar varningen och knappen.
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert s.select_one("#process-saknas"), "varningen"
    knapp = [b for b in s.select("button[name=utan_process]")]
    assert knapp, "knappen Godkänn utan process"
    # Med valet: godkänd, och valet står i loggen.
    r = client.post(f"/api/handlingar/{hid}?godkann=1", data={**falt, "utan_process": "1"},
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 200, r.text
    c = connect(db)
    h = c.execute("SELECT granskad_av FROM handling WHERE id = ?", (hid,)).fetchone()
    assert h["granskad_av"], "med valet ska handlingen godkännas"
    rad = c.execute("SELECT orsak FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND orsak LIKE '%utan process%'",
                    (str(hid),)).fetchone()
    assert rad, "valet ska loggas"
    c.close()


def test_godkann_med_larm_kraver_stallningstagande_till_sekretessen(env):
    """AI:n har larmat men inte prövat sekretessen: godkännandet ska kräva ett eget ställningstagande, som loggas
    (användaren 2026-11-09). Larmet självt sköts av rektorn, som förut."""
    client, db = env
    logga_in(client, "ADMIN")
    from diarium.db import connect
    c = connect(db)
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, process_kod, ai_larm) "
              "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Oro för en elev', '9.9', 'oro')")
    hid = c.execute("SELECT MAX(id) FROM handling").fetchone()[0]
    c.commit(); c.close()
    falt = {"beskrivning": "Oro för en elev", "datum": "2027-03-01T10:00", "riktning": "INKOMMEN",
            "allman_status": "ALLMAN", "kanal": "MEJL", "process_kod": "9.9", "handlingstyp": ""}
    hdr = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}
    # Utan ställningstagande: sparat, men inte godkänt.
    r = client.post(f"/api/handlingar/{hid}?godkann=1", data=falt, headers=hdr)
    assert r.status_code == 200, r.text
    c = connect(db)
    assert c.execute("SELECT granskad_av FROM handling WHERE id = ?", (hid,)).fetchone()["granskad_av"] is None
    c.close()
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert s.select_one("#sekretess-vantar"), "varningen om larmet"
    assert s.select_one("button[name=jag_har_provat]"), "knappen"
    # Med ställningstagandet: godkänd, och valet står i loggen.
    r = client.post(f"/api/handlingar/{hid}?godkann=1", data={**falt, "jag_har_provat": "1"}, headers=hdr)
    assert r.status_code == 200, r.text
    c = connect(db)
    assert c.execute("SELECT granskad_av FROM handling WHERE id = ?", (hid,)).fetchone()["granskad_av"]
    rad = c.execute("SELECT orsak FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND orsak LIKE '%sekretessen%'",
                    (str(hid),)).fetchone()
    assert rad, "ställningstagandet ska loggas"
    c.close()


def test_utan_larm_kravs_inget_stallningstagande(env):
    """En handling utan larm, som AI:n har prövat sekretessen för, godkänns som förut."""
    client, db = env
    logga_in(client, "ADMIN")
    from diarium.db import connect
    c = connect(db)
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, process_kod, sekretess_ai_at) "
              "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Protokoll', '9.9', '2027-03-01T11:00:00+01:00')")
    hid = c.execute("SELECT MAX(id) FROM handling").fetchone()[0]
    c.commit(); c.close()
    r = client.post(f"/api/handlingar/{hid}?godkann=1",
                    data={"beskrivning": "Protokoll", "datum": "2027-03-01T10:00", "riktning": "INKOMMEN",
                          "allman_status": "ALLMAN", "kanal": "MEJL", "process_kod": "9.9", "handlingstyp": ""},
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 200, r.text
    c = connect(db)
    assert c.execute("SELECT granskad_av FROM handling WHERE id = ?", (hid,)).fetchone()["granskad_av"]
    c.close()


def test_idag_visar_kon_som_vantar_pa_ai_stodet(env):
    """Ett stopp i AI-stödet ska synas direkt: kön av handlingar utan process och utan godkännande (2026-11-09)."""
    client, db = env
    logga_in(client, "ADMIN")
    from diarium.db import connect
    c = connect(db)
    # Två handlingar i kön, med känd ålder.
    for beskrivning in ("Väntar ett", "Väntar två"):
        c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning) "
                  "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', ?)", (beskrivning,))
    c.commit(); c.close()
    s = BeautifulSoup(client.get("/").text, "html.parser")
    ko = s.select_one("#ai-ko")
    assert ko, "raden om kön på Idag"
    assert "2 handlingar väntar" in ko.get_text(" ", strip=True), ko.get_text(" ", strip=True)
    # AI-stödet har inte hört av sig: raden varnar.
    assert "varning" in ko.get("class"), ko.get("class")


def test_halsa_sager_om_ai_stodet_har_hort_av_sig(env):
    """/halsa ska visa ai_agent, så att en övervakning ser att AI-stödet står stilla (2026-11-09)."""
    client, db = env
    import json
    from diarium.db import connect
    from datetime import datetime, timezone, timedelta
    c = connect(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', ?)",
              ((datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat(),))
    c.commit(); c.close()
    svar = client.get("/halsa").json()
    assert svar["delar"]["ai_agent"] == "fel", svar
    c = connect(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', ?)",
              (datetime.now(timezone.utc).isoformat(),))
    c.commit(); c.close()
    svar = client.get("/halsa").json()
    assert svar["delar"]["ai_agent"] == "ok", svar


def test_ai_rutan_gar_att_stanga_nar_ai_stodet_ar_nere(env):
    """AI-stödet har varit tyst länge: sidan visar ingen blockerande banner utan meddelar via Fråga AI (beslut 2026-12-02)."""
    client, db = env
    logga_in(client, "ADMIN")
    from diarium.db import connect
    from datetime import datetime, timezone, timedelta
    import json
    c = connect(db)
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning) "
              "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Tyst')")
    hid = c.execute("SELECT MAX(id) FROM handling").fetchone()[0]
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', ?)",
              ((datetime.now(timezone.utc) - timedelta(minutes=120)).isoformat(),))
    c.commit(); c.close()
    # Ändrat medvetet (T2, docs/plan/2026-12-02_ai_status_i_fraga_ai.md): ingen synlig .ai-lage-ruta överst på sidan;
    # av-läget skickas till Fråga AI via data-ai-jobb så att personen kan fylla i själv utan en fastnad banner.
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert s.select_one(".ai-lage") is None
    krok = s.select_one(f"#ai-lage-{hid}[data-ai-jobb]")
    assert krok is not None
    jobb = json.loads(krok["data-ai-jobb"])[0]
    assert jobb["status"] == "av" and "Fyll i uppgifterna själv" in jobb["text"]


# --- Genom sidorna (granskningen 2026-11-11, F14, F17) ---------------------------------------------------------------

def _hx(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _ny(client, text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    r = client.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "BREV"},
                    files=[("filer", ("brev.pdf", d.tobytes(), "application/pdf"))], headers=_hx(client))
    assert r.status_code == 200, r.text
    return r.json()["nya"][0]


def _ai_klassar(db, hid, beskrivning, larm=None, process="9.9"):
    """Som AI-stödet: samma funktion som MCP-verktyget klassa anropar."""
    from diarium.db import connect
    from diarium.service import klassa
    c = connect(db)
    try:
        klassa(c, hid, "inkommen_handling", "ALLMAN", process, "INKOMMEN", "2027-03-01T10:00:00+01:00",
               "Kommunen", "Skolan", beskrivning, aktor=("AI", "AI"), larm=larm)
    finally:
        c.close()


def _granskad(db, hid):
    return sqlite3.connect(db).execute("SELECT granskad_av FROM handling WHERE id = ?", (hid,)).fetchone()[0]


def _rad_pa_idag(client, hid):
    s = BeautifulSoup(client.get("/").text, "html.parser")
    lank = s.select_one(f'#att-granska a[href="/handlingar/{hid}"]')
    assert lank, "handlingen ska stå under Att granska"
    return lank.find_parent("tr")


def test_godkann_markerade_gar_inte_forbi_larmet(env, monkeypatch):
    _klocka_i_2027(monkeypatch)
    client, db = env
    logga_in(client, "ADMIN")
    larm, vanlig = _ny(client, "Brev med oro för en elev"), _ny(client, "Brev om lokalerna")
    _ai_klassar(db, larm, "Brev – oro för en elev", larm="oro")
    _ai_klassar(db, vanlig, "Brev – lokalerna")
    # Idag: ingen kryssruta för handlingen med larm, och raden säger varför.
    rad = _rad_pa_idag(client, larm)
    assert rad.select_one("input[name=handling_ids]") is None, "handlingen med larm ska öppnas, inte kryssas"
    assert "pröva sekretessen" in rad.get_text(" ", strip=True).lower()
    assert _rad_pa_idag(client, vanlig).select_one("input[name=handling_ids]") is not None
    # Vägen själv släpper inte heller igenom den.
    r = client.post("/api/granska", data={"handling_ids": str(larm)}, headers=_hx(client))
    assert r.status_code == 409, r.text
    assert "sekretess" in r.json()["detail"].lower()
    assert _granskad(db, larm) is None
    # Tillsammans med en vanlig handling: den vanliga godkänns, och svaret säger att en står kvar.
    r = client.post("/api/granska", data={"handling_ids": [str(larm), str(vanlig)]}, headers=_hx(client))
    assert r.status_code == 200, r.text
    assert r.json() == {"granskade": 1, "kvar": 1}
    assert _granskad(db, vanlig) and _granskad(db, larm) is None
    # På handlingssidan går det, med ställningstagandet, och det står i loggen.
    r = client.post(f"/api/handlingar/{larm}?godkann=1", headers=_hx(client),
                    data={"beskrivning": "Brev – oro för en elev", "datum": "2027-03-01T10:00", "riktning": "INKOMMEN",
                          "allman_status": "ALLMAN", "kanal": "BREV", "process_kod": "9.9", "handlingstyp": "",
                          "jag_har_provat": "1"})
    assert r.status_code == 200, r.text
    assert _granskad(db, larm)


def test_godkann_markerade_gar_inte_forbi_att_processen_saknas(env, monkeypatch):
    _klocka_i_2027(monkeypatch)
    client, db = env
    logga_in(client, "ADMIN")
    hid = _ny(client, "Brev om lokalerna")
    # Registratorn skriver en beskrivning men väljer ingen process, och sparar utan att godkänna.
    r = client.post(f"/api/handlingar/{hid}", headers=_hx(client),
                    data={"beskrivning": "Brev – lokalerna", "datum": "2027-03-01T10:00", "riktning": "INKOMMEN",
                          "allman_status": "ALLMAN", "kanal": "BREV", "process_kod": "", "handlingstyp": ""})
    assert r.status_code == 200, r.text
    rad = _rad_pa_idag(client, hid)
    assert rad.select_one("input[name=handling_ids]") is None
    assert "saknar process" in rad.get_text(" ", strip=True).lower()
    r = client.post("/api/granska", data={"handling_ids": str(hid)}, headers=_hx(client))
    assert r.status_code == 409, r.text
    assert "process" in r.json()["detail"].lower()
    assert _granskad(db, hid) is None


def test_automatiskt_godkannande_gar_inte_forbi_larmet(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/installningar/uppgifter", data={"auto_godkann": "pa"}, headers=_hx(client))
    assert r.status_code == 200, r.text
    larm, vanlig = _ny(client, "Brev med hot"), _ny(client, "Brev om lokalerna")
    _ai_klassar(db, larm, "Brev – hot mot personal", larm="hot")
    _ai_klassar(db, vanlig, "Brev – lokalerna")
    assert _granskad(db, vanlig), "utan larm godkänns förslaget automatiskt, som förut"
    assert _granskad(db, larm) is None, "med larm väntar handlingen på en människa"


def test_handling_med_larm_och_utan_process_gar_att_godkanna(env, monkeypatch):
    _klocka_i_2027(monkeypatch)
    """Förut: varje knapp skickade bara sitt eget val, och det andra stoppade. Enda vägen var att välja en process."""
    client, db = env
    logga_in(client, "ADMIN")
    hid = _ny(client, "Brev med oro för en elev")
    _ai_klassar(db, hid, "Brev – oro för en elev", larm="oro")
    falt = {"beskrivning": "Brev – oro för en elev", "datum": "2027-03-01T10:00", "riktning": "INKOMMEN",
            "allman_status": "ALLMAN", "kanal": "BREV", "process_kod": "", "handlingstyp": ""}
    assert client.post(f"/api/handlingar/{hid}", data=falt, headers=_hx(client)).status_code == 200  # tar bort processen
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert s.select_one("#process-saknas") and s.select_one("#sekretess-vantar")
    knappar = s.select("button[name=bekrafta]")
    assert [k["value"] for k in knappar] == ["utan_process,jag_har_provat"], "en knapp som gör båda valen"
    assert not s.select("button[name=utan_process]") and not s.select("button[name=jag_har_provat]")
    # Bara det ena valet räcker inte.
    for ett in ({"utan_process": "1"}, {"jag_har_provat": "1"}):
        assert client.post(f"/api/handlingar/{hid}?godkann=1", data={**falt, **ett}, headers=_hx(client)).status_code == 200
        assert _granskad(db, hid) is None
    r = client.post(f"/api/handlingar/{hid}?godkann=1", data={**falt, "bekrafta": knappar[0]["value"]}, headers=_hx(client))
    assert r.status_code == 200, r.text
    assert _granskad(db, hid)
    orsaker = [x[0] or "" for x in sqlite3.connect(db).execute(
        "SELECT orsak FROM audit_logg WHERE tabell = 'handling' AND rad_id = ?", (str(hid),))]
    assert any("utan process" in o for o in orsaker) and any("sekretessen" in o for o in orsaker), orsaker
