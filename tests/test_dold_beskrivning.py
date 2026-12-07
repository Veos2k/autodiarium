"""Beskrivningen kan inte döljas i diariet (beslut 2026-10-05): den skrivs alltid neutral, 5 kap. 2 § OSL.

Äldre handlingar kan ha "beskrivning" i sekretess_falt. De förblir dolda i det offentliga diariet tills registratorn
sparar formuläret. Inget annat (AI, chatt, MCP, andra sparningar) tar bort den gamla markeringen."""
import json
import sqlite3
from urllib.parse import urlencode

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, falt, logga_in, rader, sekretess_kontroll# noqa: F401
from test_chatt import FalskModell, _chatta_pa, _klicka_ja, anrop, svar

from diarium import chatt, service
from diarium.agent import _dolda_falt, klassa_schema

LAGRUM = "OSL 23:2 st.2"


def _hid(db):
    """En godkänd, allmän handling utan dolda fält."""
    return rader(db, "SELECT MIN(id) FROM handling WHERE granskad_av IS NOT NULL AND allman_status = 'ALLMAN' "
                     "AND sekretess_falt IS NULL AND gallrad_at IS NULL AND makulerad_at IS NULL")


def _satt(db, hid, falt_json='["beskrivning"]', lagrum=f'["{LAGRUM}"]', beskr="Ärende hos rektor"):
    c = sqlite3.connect(db)
    c.execute("UPDATE handling SET sekretess_falt = ?, sekretess_lagrum = ?, beskrivning = ? WHERE id = ?",
              (falt_json, lagrum, beskr, hid))
    c.commit()
    c.close()


def _falt(db, hid):
    return json.loads(rader(db, f"SELECT COALESCE(sekretess_falt, '[]') FROM handling WHERE id = {hid}"))


def _sida(client, hid):
    return BeautifulSoup(client.get(f"/handlingar/{hid}", headers={"Accept": "text/html"}).text, "html.parser")


def _utdrag(client):
    return client.get("/diarieutdrag.csv").content.decode("utf-8-sig")


def _spara(client, hid, extra=()):
    """Som webbläsaren: formuläret skickas med sina fält, plus eventuella extra."""
    html = client.get(f"/handlingar/{hid}", headers={"Accept": "text/html"}).text
    form = BeautifulSoup(html, "html.parser").select_one("form#uppgifter")
    data = falt(form) + list(extra)
    return client.post(form["hx-post"], content=urlencode(data), follow_redirects=False,
                       headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"),
                                "Content-Type": "application/x-www-form-urlencoded"})


# --- formuläret ---------------------------------------------------------------------------------------------------

def test_formularet_har_ingen_ruta_for_att_dolja_beskrivningen(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = _sida(client, _hid(db))
    assert s.select_one('input[name=sekretess_falt][value=beskrivning]') is None
    assert [l.get_text(" ", strip=True) for l in s.select("label.dolj")] == [
        "Dölj avsändaren i diariet", "Dölj mottagaren i diariet"]
    assert s.select_one("#dold-beskrivning") is None, "ingen varning när beskrivningen inte är dold"
    assert "Dölj beskrivningen" not in s.get_text()


def test_inskickat_beskrivning_i_sekretess_falt_doljer_inget(env):
    client, db = env
    hid = _hid(db)
    logga_in(client, "ADMIN")
    kid = sekretess_kontroll(client, hid, [LAGRUM])
    r = _spara(client, hid, [("sekretess_falt", "beskrivning"), ("sekretess_lagrum", LAGRUM), ("sekretess_kontroll_id", kid)])
    assert r.status_code == 200, r.text
    assert "beskrivning" not in _falt(db, hid)


# --- AI, MCP och chatt --------------------------------------------------------------------------------------------

def test_ai_schemat_och_agenten_tillater_inte_beskrivning():
    # Registreringen döljer inga fält längre (användaren 2026-10-08). Gamla svar filtreras ändå.
    s = klassa_schema(["3.1"])
    assert "sekretess_falt" not in s["properties"] and "sekretess_lagrum" not in s["properties"]
    assert _dolda_falt(["avsandare", "beskrivning", "mottagare"]) == ["avsandare", "mottagare"]
    assert _dolda_falt(None) == []


def test_klassa_och_kontrollen_for_mcp_avvisar_beskrivning(env):
    """MCP-verktygen handling_klassa och klassa_kontrollera anropar dessa funktioner direkt."""
    _, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    hid = rader(db, "SELECT MIN(id) FROM handling WHERE granskad_av IS NULL AND gallrad_at IS NULL")
    args = (hid, "inkommen_handling", "ALLMAN", "3.5", "INKOMMEN", "2026-09-01", "Anna", "Skolan", "Faktura – läromedel")
    with pytest.raises(ValueError, match="beskrivning"):
        service.klassa(c, hid, *args[1:], [LAGRUM], ["beskrivning"], aktor=("AI", "AI"))
    fel = service.klassa_kontrollera(c, *args, [LAGRUM], ["avsandare", "beskrivning"])
    assert any("Beskrivningen kan inte döljas" in f for f in fel)
    assert service.klassa_kontrollera(c, *args, [LAGRUM], ["avsandare"]) == []
    c.close()


def test_chatten_kan_inte_dolja_beskrivningen(env, monkeypatch):
    client, db = env
    hid = _hid(db)
    _satt(db, hid, falt_json=None)
    logga_in(client, "ADMIN")
    t = next(v for v in chatt.verktyg_for("ADMIN") if v["function"]["name"] == "andra_handling")
    assert "beskrivning" not in t["function"]["parameters"]["properties"]["dolj_lagg_till"]["items"]["enum"]
    monkeypatch.setattr(chatt, "anropa_llm", FalskModell(anrop("andra_handling", dolj_lagg_till=["beskrivning"]), svar("Nej.")))
    r = _chatta_pa(client, "Dölj beskrivningen", f"/handlingar/{hid}")
    assert BeautifulSoup(r.text, "html.parser").select_one("form.chatt-bekrafta") is None
    assert _falt(db, hid) == []


def test_handling_andra_och_rattelse_avvisar_att_beskrivningen_doljs(env):
    _, db = env
    hid = _hid(db)
    _satt(db, hid, falt_json=None)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    with pytest.raises(ValueError, match="kan inte döljas"):
        service.handling_andra(c, hid, {"sekretess_falt": ["beskrivning"]})
    with pytest.raises(ValueError, match="kan inte döljas"):
        service.rattelse_godkann(c, hid, "sekretess_falt", '["beskrivning"]', None, "admin")
    c.close()
    assert _falt(db, hid) == []


# --- äldre handling där beskrivningen redan är dold ----------------------------------------------------------------

def test_dold_beskrivning_sedan_tidigare_visas_varning_och_forblir_dold_i_diariet(env):
    client, db = env
    hid = _hid(db)
    _satt(db, hid, beskr="Unik beskrivning Zebra")
    logga_in(client, "ADMIN")
    notis = _sida(client, hid).select_one("#dold-beskrivning")
    assert notis is not None
    assert "Beskrivningen är dold i diariet sedan tidigare." in notis.get_text()
    assert "När du sparar en ny beskrivning visas den i diariet." in notis.get_text()
    assert "Zebra" not in _utdrag(client), "den dolda beskrivningen ska inte bli offentlig"
    assert rader(db, f"SELECT beskrivning FROM v_diarium WHERE id = {hid}") == "[sekretess]"


SYS = ("SYSTEM", None)  # tjänsten utan människa: sekretesskontrollen (2026-10-08) gäller inte


def test_annat_an_formularet_tar_inte_bort_markeringen(env, monkeypatch):
    client, db = env
    hid = _hid(db)
    _satt(db, hid, falt_json='["beskrivning"]')
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    # Annan sparning i tjänsten (till exempel en ändring av avsändaren eller att dölja avsändaren)
    service.handling_andra(c, hid, {"avsandare": "Någon AB", "sekretess_falt": ["avsandare"]}, aktor=SYS)
    assert _falt(db, hid) == ["avsandare", "beskrivning"]
    service.handling_andra(c, hid, {"sekretess_falt": []}, aktor=SYS)
    assert _falt(db, hid) == ["beskrivning"], "att sluta dölja avsändaren rör inte beskrivningen"
    service.handling_andra(c, hid, {"sekretess_falt": [], "sekretess_lagrum": []}, aktor=SYS)
    assert _falt(db, hid) == ["beskrivning"], "inte heller när lagrummet tas bort"
    # rättelse
    service.rattelse_godkann(c, hid, "sekretess_falt", '["mottagare"]', None, "admin")
    assert _falt(db, hid) == ["beskrivning", "mottagare"]
    c.close()
    # chatten: Ja på en ändring av annat, och dolj_ta_bort av beskrivning
    logga_in(client, "ADMIN")
    monkeypatch.setattr(chatt, "anropa_llm", FalskModell(
        anrop("andra_handling", dolj_ta_bort=["mottagare", "beskrivning"], kanal="MEJL", skal="Mottagaren är en myndighet."), svar("Vill du?")))
    r = _chatta_pa(client, "Ändra", f"/handlingar/{hid}")
    _klicka_ja(client, r.text)
    assert "beskrivning" in _falt(db, hid) and "mottagare" not in _falt(db, hid)
    # AI-klassning av en ogranskad handling
    ny = rader(db, "SELECT MIN(id) FROM handling WHERE granskad_av IS NULL AND gallrad_at IS NULL")
    _satt(db, ny)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    service.klassa(c, ny, "inkommen_handling", "ALLMAN", "3.5", "INKOMMEN", "2026-09-01", "Anna", "Skolan",
                   "Faktura – läromedel", [LAGRUM], ["avsandare"], aktor=("AI", "AI"))
    assert _falt(db, ny) == ["avsandare", "beskrivning"]
    service.klassa(c, ny, "inkommen_handling", "ALLMAN", "3.5", "INKOMMEN", "2026-09-01", "Anna", "Skolan",
                   "Faktura – läromedel", [], [], aktor=("AI", "AI"))
    # En ny klassning tar inte bort det som redan döljs (V4, docs/plan/2026-12-07_videouppfoljning.md). Förut
    # slutade den dölja avsändaren här; beskrivningen döljs fortfarande, vilket är vad testet gäller.
    assert _falt(db, ny) == ["avsandare", "beskrivning"]
    c.close()


def test_registratorn_sparar_och_beskrivningen_blir_synlig_och_loggas(env):
    client, db = env
    hid = _hid(db)
    _satt(db, hid, beskr="Unik beskrivning Zebra")
    logga_in(client, "ADMIN")
    assert "Zebra" not in _utdrag(client)
    html = client.get(f"/handlingar/{hid}", headers={"Accept": "text/html"}).text
    form = BeautifulSoup(html, "html.parser").select_one("form#uppgifter")
    data = [(n, "Utredning enligt skollagen – elevärende" if n == "beskrivning" else v) for n, v in falt(form)]
    r = client.post(form["hx-post"], content=urlencode(data), follow_redirects=False,
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"),
                             "Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 200, r.text
    assert _falt(db, hid) == []
    assert "Utredning enligt skollagen – elevärende" in _utdrag(client)
    assert _sida(client, hid).select_one("#dold-beskrivning") is None
    logg = json.loads(rader(db, "SELECT fore FROM audit_logg WHERE tabell = 'handling' AND atgard = 'UPDATE' "
                                f"AND rad_id = '{hid}' ORDER BY id DESC LIMIT 1"))
    assert logg["sekretess_falt"] == ["beskrivning"]
    ny = json.loads(rader(db, "SELECT efter FROM audit_logg WHERE tabell = 'handling' AND atgard = 'UPDATE' "
                              f"AND rad_id = '{hid}' ORDER BY id DESC LIMIT 1"))
    assert ny["sekretess_falt"] == [] and "elevärende" in ny["beskrivning"]


def test_spara_formularet_med_oforandrad_beskrivning_lamnar_den_dold(env):
    """Formuläret skickar alltid med beskrivningen. Är den oförändrad ska den äldre markeringen ligga kvar."""
    client, db = env
    hid = _hid(db)
    _satt(db, hid, beskr="Unik beskrivning Zebra")
    logga_in(client, "ADMIN")
    r = _spara(client, hid)
    assert r.status_code == 200, r.text
    assert _falt(db, hid) == ["beskrivning"]
    assert "Zebra" not in _utdrag(client)
    assert rader(db, f"SELECT beskrivning FROM v_diarium WHERE id = {hid}") == "[sekretess]"
    assert _sida(client, hid).select_one("#dold-beskrivning") is not None
    # bara blanksteg runt texten är inte en ändring
    html = client.get(f"/handlingar/{hid}", headers={"Accept": "text/html"}).text
    form = BeautifulSoup(html, "html.parser").select_one("form#uppgifter")
    data = [(n, "  Unik beskrivning Zebra  " if n == "beskrivning" else v) for n, v in falt(form)]
    r = client.post(form["hx-post"], content=urlencode(data), follow_redirects=False,
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"),
                             "Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 200, r.text
    assert _falt(db, hid) == ["beskrivning"]
