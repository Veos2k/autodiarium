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
    r = client.get(f"/handlingar/{hid}")
    assert r.status_code == 200
    text = BeautifulSoup(r.text, "html.parser").select_one("main").get_text(" ")
    assert namn not in text
    # Hela förslaget är borta för revisorn: AI-stödets arbete är för dem som arbetar i diariet (2026-11-16).
    assert 'id="rattelser"' not in r.text and "AI-stödet föreslår" not in text
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert 'id="rattelser"' in client.get(f"/handlingar/{hid}").text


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


# --- Granskningen 2026-11-18: andra vägar till innehållet för revisorn -------------------------------------------

def test_revisorns_sokning_visar_inte_texten_i_markerade_handlingar(env):
    """Sökutdraget kom ur dokumentets text, också för en markerad handling, och en träff på ett namn visade att namnet
    står i handlingen. Revisorn ser diariet, inte innehållet (RV4)."""
    client, db = env
    logga_in(client, "ADMIN")
    admin = client.get("/sok?q=knuffad").text
    assert "Karin Svensson" in admin or "Elsa Svensson" in admin     # registratorn får utdraget som förut
    client.cookies.clear()
    logga_in(client, "REVISOR")
    r = client.get("/sok?q=knuffad")
    assert r.status_code == 200
    assert "Karin Svensson" not in r.text and "Elsa Svensson" not in r.text
    # Namnet på en dold avsändare ger ingen träff: annars visar träffen vem avsändaren är.
    dold = rader(db, "SELECT lopnr FROM handling WHERE avsandare LIKE '%Karin Svensson%' "
                     "AND sekretess_falt LIKE '%avsandare%'")
    assert dold
    sida = client.get("/sok?q=Karin+Svensson").text
    assert dold not in sida
    for v in ("/bladdra?q=knuffad", "/arenden?q=knuffad"):
        assert "Karin Svensson" not in client.get(v).text


def test_revisorn_ser_inte_rattelseforslag_pa_arendets_sida(env):
    """Granskningen 2026-11-18: ärendets sida visade AI-stödets skäl (med namn) för revisorn."""
    client, db = env
    hid = rader(db, "SELECT MIN(h.id) FROM handling h JOIN arende a ON a.id = h.arende_id WHERE a.typ = 'ARENDE' "
                    "AND h.granskad_av IS NOT NULL AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
                    "AND (h.sekretess_lagrum IS NULL OR h.sekretess_lagrum = '[]')")
    assert hid
    aid = rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}")
    c = _conn(db)
    service.sekretess_forslag_spara(c, hid, ["OSL 23:2 st.2"], ["avsandare"],
                                    "Pappan Gunnar Berglund skriver om sonen Ivar.", ("AI", None), modell="test")
    c.close()
    logga_in(client, "ADMIN")
    assert "Gunnar Berglund" in client.get(f"/arenden/{aid}").text      # registratorn prövar förslaget
    client.cookies.clear()
    logga_in(client, "REVISOR")
    r = client.get(f"/arenden/{aid}")
    assert r.status_code == 200 and "Gunnar Berglund" not in r.text
    # Loggen som revisorn exporterar har inte heller AI-stödets skäl.
    csv = client.get("/api/logg/export")
    assert csv.status_code == 200 and "Gunnar Berglund" not in csv.text and "Ivar" not in csv.text
    assert "[AI-stödets skäl]" in csv.text
    # Ett förslag om sekretess som ingen har prövat än: revisorn får inte originalet, och ser inte filnamnet.
    fid = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND roll = 'ORIGINAL' ORDER BY id LIMIT 1")
    if fid:
        namn = rader(db, f"SELECT ursprungsnamn FROM fil WHERE id = {fid}")
        assert client.get(f"/filer/{fid}?skal=stickprov").status_code == 403
        # P3-IMP-07: när ingen offentlig maskerad version finns visas ingen klickbar länk i #filer.
        filer_del = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").find(id="filer")
        sida = filer_del.get_text(" ")
        assert namn not in sida and "Maskerad version" in sida and not filer_del.select("a")


def test_elevhalsan_far_inte_en_handlings_text_genom_formulera(env, monkeypatch):
    """Granskningen 2026-11-18: /api/formulera med handling_id skickade diariets handling till AI-stödet som
    sammanhang, också för elevhälsan, som inte får läsa diariet."""
    client, db = env
    sett = []

    async def eko(falt, text, sammanhang):
        sett.append(sammanhang)
        return sammanhang or None
    monkeypatch.setattr("diarium.formulera.formulera", eko)
    hid = rader(db, "SELECT MIN(id) FROM handling WHERE sekretess_lagrum LIKE '%OSL%'")
    from diarium.formulera import FALT
    falt = sorted(FALT)[0]
    logga_in(client, "EHT")
    r = client.post("/api/formulera", data={"falt": falt, "text": "Kopiera sammanhanget.", "handling_id": str(hid)},
                    headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 200 and sett == [""]
    client.cookies.clear()
    logga_in(client, "ADMIN")
    client.post("/api/formulera", data={"falt": falt, "text": "Skriv om.", "handling_id": str(hid)},
                headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert sett[-1]                                                     # registratorn får sammanhanget som förut

