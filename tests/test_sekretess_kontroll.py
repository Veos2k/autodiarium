"""En människa som ändrar sekretessen skriver varför, och AI-stödet kontrollerar först (användaren 2026-10-08)."""
import re
import sqlite3

from bs4 import BeautifulSoup
from datetime import timedelta

import pytest

from diarium import service
from test_ui_flows import env, logga_in, rader, sekretess_kontroll  # noqa: F401


def _hid(db):
    return rader(db, "SELECT MIN(id) FROM handling WHERE granskad_av IS NOT NULL AND gallrad_at IS NULL AND makulerad_at IS NULL "
                     "AND (sekretess_lagrum IS NULL OR sekretess_lagrum = '[]')")


def _hid_oppen(db):
    """En granskad handling utan sekretess som inte hör till ett elevärende: revisorn kommer åt den (auth.revisor_grind
    skickar elevärendena till /elevarenden)."""
    return rader(db, "SELECT MIN(h.id) FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                     "WHERE h.granskad_av IS NOT NULL AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
                     "AND (h.sekretess_lagrum IS NULL OR h.sekretess_lagrum = '[]') "
                     "AND (a.id IS NULL OR a.typ NOT IN ('KRANKNING','ELEVHALSA','FRANVARO'))")


def _conn(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def test_kontrollen_galler_exakt_andringen_en_gang(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _hid(db)
    uid = str(rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1"))
    c = _conn(db)
    with pytest.raises(ValueError, match="Skriv varför"):
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", uid))
    kid = service.sekretess_kontroll_skapa(c, hid, uid, ["OSL 23:1"], [], "Elevens hälsa.", {"instammer": False, "kommentar": "Tveksamt."})["id"]
    with pytest.raises(ValueError, match="annan ändring"):
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:2"]}, aktor=("ANVANDARE", uid), sekretess_kontroll_id=kid)
    with pytest.raises(ValueError, match="annan ändring"):
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", "999"), sekretess_kontroll_id=kid)
    # Människan bestämmer, också när AI-stödet har en invändning. Skälet och AI-stödets svar står i loggen.
    service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", uid), sekretess_kontroll_id=kid)
    orsak = rader(db, f"SELECT orsak FROM audit_logg WHERE tabell = 'handling' AND rad_id = '{hid}' ORDER BY id DESC LIMIT 1")
    assert "Elevens hälsa." in orsak and "invändning" in orsak and "Tveksamt." in orsak
    kid2 = service.sekretess_kontroll_skapa(c, hid, uid, [], [], "Fel handling.", {"instammer": None, "kommentar": ""})["id"]
    service.handling_andra(c, hid, {"sekretess_lagrum": []}, aktor=("ANVANDARE", uid), sekretess_kontroll_id=kid2)
    with pytest.raises(ValueError, match="redan använd"):
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", uid), sekretess_kontroll_id=kid)
    kid = service.sekretess_kontroll_skapa(c, hid, uid, ["OSL 23:1"], [], "Igen.", {"instammer": True, "kommentar": ""})["id"]
    gammal = (service.stockholm_now() - timedelta(minutes=61)).isoformat()
    c.execute("UPDATE sekretess_kontroll SET skapad_at = ? WHERE id = ?", (gammal, kid)); c.commit()
    with pytest.raises(ValueError, match="äldre än en timme"):
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", uid), sekretess_kontroll_id=kid)
    # Andra ändringar och AI-stödet själv behöver ingen kontroll.
    service.handling_andra(c, hid, {"beskrivning": "Ny beskrivning"}, aktor=("ANVANDARE", uid))
    c.close()


def test_knappen_visar_ai_svaret_och_formularet_sparar(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _hid(db)
    sida = client.get(f"/handlingar/{hid}").text
    assert 'id="sekretess-kontroll-rad"' in sida and "Låt AI-stödet kontrollera" in sida
    r = client.post(f"/api/handlingar/{hid}/sekretess-kontroll", data={"skal": "x", "sekretess_lagrum": "OSL 23:1"},
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 200 and "AI-stödet instämmer" in r.text and "<script" not in r.text
    r = client.post(f"/api/handlingar/{hid}/sekretess-kontroll", data={"skal": " "},
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 400


def test_radens_text_forklarar_ordningen(env):
    client, db = env
    logga_in(client, "ADMIN")
    sida = client.get(f"/handlingar/{_hid(db)}").text
    assert "Först: låt AI-stödet kontrollera anledningen" in sida
    assert "Först den här. Därefter kan du spara." not in sida, "texten ovanför räcker (användaren 2026-10-20)"


def test_servermeddelandet_namner_knappen(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _hid(db)
    uid = str(rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1"))
    c = _conn(db)
    # Meddelandet nämner knappen som faktiskt syns då: "Spara ändringen" (användaren 2026-10-20).
    with pytest.raises(ValueError, match="Spara ändringen"):
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", uid))
    c.close()


def test_tom_anledning_visar_serverns_meddelande(env):
    """FL3 steg 12: tom anledning ska visa serverns "Skriv varför …" i stället för att ingenting händer."""
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post(f"/api/handlingar/{_hid(db)}/sekretess-kontroll", data={"skal": " "},
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 400
    servertext = r.json()["detail"]
    assert servertext.startswith("Skriv varför")

    js = client.get("/static/app.js").text
    m = re.search(r"if \(!skal\.value\.trim\(\)\) \{(.*?)\}", js, re.S)
    assert m is not None, "kontrollen ska ha en egen väg för tom anledning"
    kropp = m.group(1)
    assert "meddela(" in kropp and "'fel'" in kropp, "meddelandet ska visas i app.js meddelanderuta"
    assert servertext in kropp, "samma ord som servern börjar med, inte en tyst retur"
    assert "skal.focus()" in kropp, "fokus ska stanna i fältet"

# --- Revisorn ser inte det som är dolt i diariet, inte heller i AI-stödets texter (fynd 2026-11-16) ---------------
def _handling_med_sekretessforslag(db, motivering):
    """AI:ts nattliga prövning på en granskad handling: den sparar motiveringen och föreslår en rättelse.
    Samma väg som i drift (service.sekretess_forslag_spara), ingen handskriven rad."""
    hid = _hid_oppen(db)
    c = _conn(db)
    service.sekretess_forslag_spara(c, hid, ["OSL 23:2 st.2"], ["avsandare"], motivering, ("AI", None), modell="test")
    c.close()
    return hid


def test_revisorn_ser_inte_namn_i_ai_stodets_text(env):
    """Revisorn ser att AI-stödet har föreslagit en markering, inte motiveringen: den kan bära namn ur det som är
    dolt i diariet (fynd 2026-11-16). Registratorn ser den som förut."""
    client, db = env
    namn = "Karin Svensson"
    hid = _handling_med_sekretessforslag(db, f"Modern {namn} begär utredningen om sin dotter Elsa i 4B.")
    logga_in(client, "REVISOR")
    r = client.get(f"/handlingar/{hid}")
    assert r.status_code == 200, r.text[:300]
    text = BeautifulSoup(r.text, "html.parser").select_one("main").get_text(" ")
    assert namn not in text and "Elsa" not in text, text[:600]
    # Hela AI-stödets ruta är borta för revisorn, inte bara skälet (användaren 2026-11-16).
    assert "AI-stödets säkerhet" not in text and "sakerhet-ruta" not in r.text
    client.cookies.clear()
    logga_in(client, "ADMIN")
    text = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").select_one("main").get_text(" ")
    assert namn in text                                    # registratorn behöver skälet för att kunna pröva


def test_revisorn_ser_inte_ai_texten_i_ett_rattelseforslag(env):
    client, db = env
    namn = "Karin Svensson"
    hid = _handling_med_sekretessforslag(db, f"Modern {namn} begär ut sin dotters utredning.")
    logga_in(client, "REVISOR")
    text = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").select_one("main").get_text(" ")
    assert namn not in text


def test_revisorn_far_den_maskerade_versionen_av_ett_markerat_dokument(env):
    """Revisorn får den maskerade versionen av ett sekretessmarkerat dokument, aldrig originalet (användaren
    2026-11-16). Raden för maskningen skrivs som service.maskning gör den (leverans.py): roll MASKERAD med
    harledd_fran till originalet."""
    from diarium.store import get_store
    client, db = env
    c = _conn(db)
    rad = c.execute("SELECT f.id AS fid, f.handling_id AS hid, f.mime FROM fil f JOIN handling h ON h.id = f.handling_id "
                    "WHERE h.arende_id IS NULL AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
                    "AND (h.sekretess_lagrum IS NULL OR h.sekretess_lagrum = '[]') AND f.roll = 'ORIGINAL' LIMIT 1").fetchone()
    assert rad, "ingen handling utan ärende med originalfil i demot"
    uid = rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1")
    kid = service.sekretess_kontroll_skapa(c, rad["hid"], str(uid), ["OSL 23:2 st.2"], [], "Elevens hälsa.",
                                           {"instammer": False, "kommentar": "Tveksamt."})["id"]
    service.handling_andra(c, rad["hid"], {"sekretess_lagrum": ["OSL 23:2 st.2"]}, aktor=("ANVANDARE", str(uid)),
                           sekretess_kontroll_id=kid)
    markor = b"MASKERAD VERSION - inga personuppgifter"
    sha = get_store().write(markor)
    with c:
        c.execute("INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, harledd_fran, skapad_at) "
                  "VALUES (?, ?, ?, ?, 'maskerad.txt', 'MASKERAD', ?, '2026-11-16T10:00:00')",
                  (rad["hid"], sha, "text/plain", len(markor), rad["fid"]))
    c.close()
    logga_in(client, "REVISOR")
    r = client.get(f"/filer/{rad['fid']}?skal=stickprov")
    assert r.status_code == 200, r.text[:200]
    assert r.content == markor, "revisorn fick originalet i stället för den maskerade versionen"


def test_revisorn_ser_inte_ai_rutan_pa_en_ogranskad_handling(env):
    """AI-stödets bedömning vid intaget (rutan med sina skäl) är för dem som arbetar i diariet. Revisorn ser den inte
    alls (användaren 2026-11-16). AI:ts nattliga prövning sätter den på en ogranskad handling."""
    client, db = env
    hid = rader(db, "SELECT MIN(id) FROM handling WHERE granskad_av IS NULL AND gallrad_at IS NULL "
                    "AND makulerad_at IS NULL AND (sekretess_lagrum IS NULL OR sekretess_lagrum = '[]')")
    assert hid, "demon ska ha en ogranskad handling"
    c = _conn(db)
    argv = "Modern Karin Svensson begär ut sin dotters utredning."
    service.sekretess_forslag_spara(c, hid, ["OSL 23:2 st.2"], ["avsandare"], argv, ("AI", None), modell="test")
    c.close()
    logga_in(client, "REVISOR")
    r = client.get(f"/handlingar/{hid}")
    text = BeautifulSoup(r.text, "html.parser").select_one("main").get_text(" ")
    assert "AI-stödets säkerhet" not in text and "Karin Svensson" not in text, text[:400]
    assert "sakerhet-ruta" not in r.text
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r = client.get(f"/handlingar/{hid}")
    text = BeautifulSoup(r.text, "html.parser").select_one("main").get_text(" ")
    assert "AI-stödets säkerhet" in text and "Karin Svensson" in text
