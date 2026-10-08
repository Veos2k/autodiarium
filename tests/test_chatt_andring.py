"""Chatten föreslår ändringar i en handling, personen bestämmer (beslut av användaren 2026-09-29).

Inget sparas förrän personen klickar Ja under chattens svar. Frågan visar vad som ändras. Ja sparar ändringen i
personens namn och loggar den "via chatten". Har handlingen ändrats sedan frågan visades, sparas inget."""
import json
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_chatt import FalskModell, _chatta_pa, _klicka_ja, anrop, svar

from diarium import chatt, service


def _fraga(client, monkeypatch, hid, **args):
    monkeypatch.setattr(chatt, "anropa_llm", FalskModell(anrop("andra_handling", **args), svar("Vill du det?")))
    r = _chatta_pa(client, "Ändra", f"/handlingar/{hid}")
    assert r.status_code == 200, r.text
    return r


def _godkand(db):
    return rader(db, "SELECT MIN(id) FROM handling WHERE granskad_av IS NOT NULL AND gallrad_at IS NULL "
                     "AND makulerad_at IS NULL")


def test_godkand_handling_andras_forst_efter_ja(env, monkeypatch):
    client, db = env
    hid = _godkand(db)
    granskad = rader(db, f"SELECT granskad_av FROM handling WHERE id = {hid}")
    logga_in(client, "ADMIN")
    r = _fraga(client, monkeypatch, hid, beskrivning="Ny beskrivning från chatten")
    text = BeautifulSoup(r.text, "html.parser").select_one("form.chatt-bekrafta").get_text(" ", strip=True)
    assert "till ”Ny beskrivning från chatten”" in text and "redan godkänd" in text
    assert rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}") != "Ny beskrivning från chatten"
    ja = _klicka_ja(client, r.text)
    assert ja.status_code == 200, ja.text
    assert rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}") == "Ny beskrivning från chatten"
    assert rader(db, f"SELECT granskad_av FROM handling WHERE id = {hid}") == granskad
    assert "via chatten" in rader(db, f"SELECT kanal FROM audit_logg WHERE tabell = 'handling' AND rad_id = '{hid}' "
                                      "AND atgard = 'UPDATE' ORDER BY id DESC LIMIT 1")
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE atgard = 'VIA_CHATT' AND rad_id = '{hid}'") == 1


def test_inget_sparas_om_handlingen_har_andrats_sedan_fragan(env, monkeypatch):
    client, db = env
    hid = _godkand(db)
    logga_in(client, "ADMIN")
    r = _fraga(client, monkeypatch, hid, beskrivning="Chattens förslag")
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    service.handling_andra(c, hid, {"beskrivning": "Någon annan ändrade den"}, aktor=("ANVANDARE", "1"))
    c.close()
    ja = _klicka_ja(client, r.text)
    assert ja.status_code == 409 and "ändrats sedan" in ja.text
    assert rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}") == "Någon annan ändrade den"


def test_chatten_foreslar_sekretessmarkering_och_dolt_falt(env, monkeypatch):
    """Registratorn bad chatten markera en handling med sekretess (2026-09-30). Chatten kan föreslå samma uppgifter
    som AI-stödet sätter vid intaget, också markeringen och vad som döljs i diariet. Inget sparas före Ja."""
    client, db = env
    hid = rader(db, "SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL "
                    "AND (sekretess_lagrum IS NULL OR sekretess_lagrum = '[]') AND avsandare IS NOT NULL AND avsandare != ''")
    logga_in(client, "ADMIN")
    r = _fraga(client, monkeypatch, hid, sekretess_lagrum_lagg_till=["OSL 23:2 st.2"], dolj_lagg_till=["avsandare"],
               skal="Handlingen rör en elevs hälsa.")
    text = BeautifulSoup(r.text, "html.parser").select_one("form.chatt-bekrafta").get_text(" ", strip=True)
    assert "till ”OSL 23:2 st.2”" in text and "till ”avsändare”" in text
    assert "tar bort ett skydd" not in text
    assert rader(db, f"SELECT sekretess_lagrum FROM handling WHERE id = {hid}") in (None, "[]")
    ja = _klicka_ja(client, r.text)
    assert ja.status_code == 200, ja.text
    from urllib.parse import unquote
    kvitto = unquote(ja.headers.get("X-Klart", ""))
    granskad = rader(db, f"SELECT granskad_av FROM handling WHERE id = {hid}")
    # Att spara är inte att godkänna: kvittot säger det (användaren trodde att handlingen blev godkänd)
    assert kvitto.startswith("Ändringen är sparad") and ("inte godkänd" in kvitto or granskad), kvitto
    assert json.loads(rader(db, f"SELECT sekretess_lagrum FROM handling WHERE id = {hid}")) == ["OSL 23:2 st.2"]
    assert json.loads(rader(db, f"SELECT sekretess_falt FROM handling WHERE id = {hid}")) == ["avsandare"]
    # Att ta bort markeringen igen säger tydligt att ett skydd tas bort.
    # Utan skäl frågar chatten inget: en människas sekretessändring kontrolleras först av AI-stödet (2026-10-08).
    r = _fraga(client, monkeypatch, hid, sekretess_lagrum_ta_bort=["OSL 23:2 st.2"], dolj_ta_bort=["avsandare"])
    assert BeautifulSoup(r.text, "html.parser").select_one("form.chatt-bekrafta") is None
    r = _fraga(client, monkeypatch, hid, sekretess_lagrum_ta_bort=["OSL 23:2 st.2"], dolj_ta_bort=["avsandare"],
               skal="Fel handling markerades.")
    text = BeautifulSoup(r.text, "html.parser").select_one("form.chatt-bekrafta").get_text(" ", strip=True)
    assert "tar bort ett skydd" in text and "AI-stödet instämmer" in text
    assert rader(db, "SELECT skal FROM sekretess_kontroll ORDER BY id DESC LIMIT 1") == "Fel handling markerades."


def test_chatten_kan_inte_dolja_utan_lagrum_eller_hitta_pa_lagrum(env, monkeypatch):
    client, db = env
    hid = _godkand(db)
    logga_in(client, "ADMIN")
    with client:
        for args in ({"dolj_lagg_till": ["avsandare"], "sekretess_lagrum_ta_bort": ["OSL 23:1", "OSL 23:2", "OSL 23:2 st.2",
                      "OSL 23:3", "OSL 25:1", "OSL 21:1", "OSL 21:3", "OSL 21:7", "OSL 39:1", "OSL 39:2", "OSL 39:3", "OSL 19:1"]},):
            r = _fraga(client, monkeypatch, hid, **args)
            assert BeautifulSoup(r.text, "html.parser").select_one("form.chatt-bekrafta") is None
    # Ja-knappen kan bara ändra handlingens uppgifter, inget annat
    r = client.post(f"/api/handlingar/{hid}/chatt-andring", headers={"X-CSRF": client.cookies.get("csrf")},
                    data={"andringar": json.dumps({"gallrad_at": "2027-01-01"}), "fore": "{}", "via": "chatten"})
    assert r.status_code == 400
    r = client.post(f"/api/handlingar/{hid}/chatt-andring", headers={"X-CSRF": client.cookies.get("csrf")},
                    data={"andringar": json.dumps({"sekretess_lagrum": ["OSL 99:9"]}), "fore": "{}", "via": "chatten"})
    assert r.status_code == 400


def test_bara_registratorn_kan_klicka_ja_pa_en_andring(env):
    client, db = env
    hid = _godkand(db)
    logga_in(client, "BESLUTSFATTARE")
    r = client.post(f"/api/handlingar/{hid}/chatt-andring", headers={"X-CSRF": client.cookies.get("csrf")},
                    data={"andringar": json.dumps({"beskrivning": "x y z"}), "fore": "{}"})
    assert r.status_code == 403


def test_ingen_fraga_nar_inget_andras(env, monkeypatch):
    client, db = env
    hid = _godkand(db)
    logga_in(client, "ADMIN")
    nu = rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}")
    monkeypatch.setattr(chatt, "anropa_llm", modell := FalskModell(anrop("andra_handling", beskrivning=nu), svar("Ok.")))
    r = _chatta_pa(client, "Ändra", f"/handlingar/{hid}")
    assert "redan så" in json.loads(modell.verktygssvar()[0])["fel"]
    assert not BeautifulSoup(r.text, "html.parser").select_one("form.chatt-bekrafta")
