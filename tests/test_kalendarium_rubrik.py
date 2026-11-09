"""Två fel användaren såg 2026-11-09: Rubrik-fältet i kalendariet blev en liten ruta, och Välj mapp … i
Styrdokument gjorde ingenting. Via HTTP (AGENTS.md T1), med fel roll (T3)."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_kalendarium_bevarande import _h  # noqa: F401
from test_ui_flows import env, logga_in  # noqa: E402,F401


def test_rubrikfaltet_i_kalendariet_ar_ett_vanligt_textfalt(env):
    """Utan type-attribut träffade fältet ingen av app.css regler, och blev en liten ruta i stället för ett fält."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/kalendarium").text, "html.parser")
    falt = s.select_one("#ny-handelse input#k-titel")
    assert falt, "Rubrik-fältet"
    assert falt.get("type") == "text"
    css = client.get("/static/app.css").text
    assert "input:not([type])" in css, "app.css ska ge fält utan type samma bredd som textfält"


def test_valj_mapp_dialogen_ligger_utanfor_details(env):
    """Välj mapp … i Styrdokument (Diariet och handlingarna) gjorde ingenting (användaren 2026-11-09): dialogen låg
    inuti en stängd <details>, och då får den ingen yta när den öppnas. Den ska ligga direkt på sidan."""
    client, _ = env
    logga_in(client, "SYSADMIN")
    for sida in ("/installningar", "/sakerhetskopia"):
        s = BeautifulSoup(client.get(sida).text, "html.parser")
        dlg = s.select_one("dialog#mappvaljare")
        assert dlg, sida
        assert not dlg.find_parent("details"), f"{sida}: dialogen får inte ligga i en <details>"
        knappar = {b["data-valj-mapp"] for b in s.select("[data-valj-mapp]")}
        assert knappar, sida
        for namn in knappar:
            assert s.select_one(f"input#{namn}"), (sida, namn)
    # Dialogen är bara för systemadminen.
    logga_in(client, "ADMIN")
    assert not BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("dialog#mappvaljare")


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
    """AI-stödet har varit tyst länge: rutan får en knapp som stänger den."""
    client, db = env
    logga_in(client, "ADMIN")
    from diarium.db import connect
    from datetime import datetime, timezone, timedelta
    c = connect(db)
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning) "
              "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Tyst')")
    hid = c.execute("SELECT MAX(id) FROM handling").fetchone()[0]
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', ?)",
              ((datetime.now(timezone.utc) - timedelta(minutes=120)).isoformat(),))
    c.commit(); c.close()
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    knapp = s.select_one("[data-dolj-narmaste]")
    assert knapp and "Fyll i själv" in knapp.get_text(), "knappen Fyll i själv"
