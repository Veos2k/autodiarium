"""En människa som ändrar sekretessen skriver varför, och AI-stödet kontrollerar först (användaren 2026-10-08)."""
import re
import sqlite3
from datetime import timedelta

import pytest

from diarium import service
from test_ui_flows import env, logga_in, rader, sekretess_kontroll  # noqa: F401


def _hid(db):
    return rader(db, "SELECT MIN(id) FROM handling WHERE granskad_av IS NOT NULL AND gallrad_at IS NULL AND makulerad_at IS NULL "
                     "AND (sekretess_lagrum IS NULL OR sekretess_lagrum = '[]')")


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
