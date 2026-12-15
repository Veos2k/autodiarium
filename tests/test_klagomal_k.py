"""Klagomålet efter genomgången 2026-11-15: K1–K6 i docs/plan/2026-11-15_huvudmannens_ansvar.md.

K1 Rektorns yttrande har en text, som styrelsen läser tvättad. K2 Återrapporten har en text, och styrelsen kan säga att
åtgärden inte räcker. K3 Beslutet Brist har ett datum för återrapporten. K4 Beslutshandlingen säger hur styrelsen
beslutade, och "Införd av" bara när någon annan förde in beslutet. K5 Klagandens namn döljs i diarieutdraget.
K6 Listan Klagomål säger att ett ärende är avslutat, och tabellen i begäran staplas på mobil.
Allt via HTTP (AGENTS.md T1), med rollerna som inte får (T3) och det användaren ser (T4)."""
import os
import sqlite3
import sys
from datetime import date, timedelta

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_klagomal import _h, _klagomal  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("klagomal_ai")
SENAST = (date.today() + timedelta(days=30)).isoformat()


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _p(client, aid, vag, **data):
    return client.post(f"/api/klagomal/{aid}/{vag}", data=data, headers=_h(client))


def _steg(client, aid, steg, **data):
    return _p(client, aid, "steg", steg=steg, **data)


def _k(db, aid, kol):
    return sqlite3.connect(db).execute(f"SELECT {kol} FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()[0]


def _text(client, vag):
    return BeautifulSoup(client.get(vag).text, "html.parser").get_text(" ", strip=True)


def _till_yttrande(client):
    """Ett klagomål där styrelsen har begärt rektorns yttrande. Registratorn skapar det."""
    _byt(client, "ADMIN")
    aid = _klagomal(client)
    assert _steg(client, aid, "kvittera").status_code == 200
    _byt(client, "HUVUDMAN")
    assert _steg(client, aid, "begar_yttrande", yttrande_senast=SENAST).status_code == 200
    return aid


def _beslut(client, aid, typ="BRIST", **extra):
    data = {"beslut_typ": typ, "beslutsform": "SAMMANTRADE", "protokoll": "Protokoll 2026:4 § 7"}
    if typ == "BRIST":
        data.update(beslut_motivering="Undervisningstiden räckte inte.", atgard_senast=SENAST)
    data.update(extra)
    return _steg(client, aid, "beslut", **data)


def test_k1_styrelsen_laser_rektorns_yttrande(env):
    """C8: förut var yttrandet en knapp och en fil som styrelsen inte fick öppna. Styrelsen beslutade utan att ha läst det."""
    client, db = env
    aid = _till_yttrande(client)
    # Styrelsen skriver inte rektorns skriftliga yttrande (R8). Muntligt yttrande finns i egen fällbar ruta
    # #klagomal-muntligt-yttrande med muntligt=1 (beslut av användaren 2026-12-15).
    assert _steg(client, aid, "yttrande", yttrande_text="Styrelsen skriver åt rektorn.").status_code == 403
    hm_sida = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser")
    for ta in hm_sida.select("textarea[name=yttrande_text]"):
        form = ta.find_parent("form")
        assert form is not None and form.select_one("input[name=muntligt][value='1']") is not None
    _byt(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert s.select_one("#klagomal-fragor textarea[name=yttrande_text]"), "rektorn skriver yttrandet i sitt kort"
    r = _steg(client, aid, "yttrande")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "yttrande_text", r.text
    assert _k(db, aid, "yttrande_at") is None
    r = _steg(client, aid, "yttrande", yttrande_text="Eleverna i 7B fick 20 timmar för lite. Schemat är ändrat från v. 45.")
    assert r.status_code == 200, r.text
    _byt(client, "HUVUDMAN")
    sida = _text(client, f"/klagomal/{aid}")
    assert "Schemat är ändrat från v. 45" in sida, "styrelsen läser yttrandet"
    assert _steg(client, aid, "underlag").status_code == 200
    md = __import__("diarium.klagomal", fromlist=["x"])
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    text = md.underlag_markdown(c, aid)
    assert "Schemat är ändrat från v. 45" in text, "yttrandet står i underlaget"
    assert "Nästa steg: Ta fram underlag" not in text, "underlaget säger inte att det självt är nästa steg"
    # Revisorn läser inte fritexten (B5 2026-11-11).
    _byt(client, "REVISOR")
    assert "Schemat är ändrat" not in _text(client, f"/arenden/{aid}")


def test_k1_svar_pa_fragorna_racker_som_yttrande(env):
    client, db = env
    aid = _till_yttrande(client)
    assert _p(client, aid, "fraga", text="Hur många timmar fick klassen?").status_code == 200
    fid = sqlite3.connect(db).execute("SELECT id FROM klagomal_fraga WHERE arende_id = ?", (aid,)).fetchone()[0]
    _byt(client, "BESLUTSFATTARE")
    assert _p(client, aid, f"fraga/{fid}/svar", svar="98 timmar.").status_code == 200
    assert _steg(client, aid, "yttrande").status_code == 200


def test_k2_k3_aterrapport_med_text_och_racker_inte(env):
    """C9: återrapporten var bara en knapp, och styrelsen kunde bara säga att åtgärden räckte."""
    client, db = env
    aid = _till_yttrande(client)
    _byt(client, "BESLUTSFATTARE")
    assert _steg(client, aid, "yttrande", yttrande_text="Vi har ändrat schemat.").status_code == 200
    _byt(client, "HUVUDMAN")
    r = _beslut(client, aid, atgard_senast="")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "atgard_senast", r.text
    r = _beslut(client, aid, beslutsform="")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "beslutsform", r.text
    assert _k(db, aid, "beslut_typ") is None
    assert _beslut(client, aid).status_code == 200
    assert _steg(client, aid, "aterkoppling").status_code == 200
    _byt(client, "BESLUTSFATTARE")
    assert SENAST[:4] in _text(client, "/"), "datumet står i rektorns Väntar på dig"
    r = _steg(client, aid, "atgardad")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "atgard_text", r.text
    assert _steg(client, aid, "atgardad", atgard_text="Klassen får 20 timmar extra under vt.").status_code == 200
    _byt(client, "HUVUDMAN")
    sida = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser")
    assert "20 timmar extra" in sida.get_text(" ", strip=True), "styrelsen läser återrapporten"
    form = sida.select_one("#klagomal-atgard-bedomd")
    assert form and {i["value"] for i in form.select("input[name=bedomning]")} == {"RACKER", "RACKER_INTE"}
    r = _steg(client, aid, "atgard_bedomd", bedomning="RACKER_INTE")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "atgard_kommentar", r.text
    assert _steg(client, aid, "atgard_bedomd", bedomning="RACKER_INTE",
                 atgard_kommentar="Planen saknar datum för de extra timmarna.").status_code == 200
    assert _k(db, aid, "atgardad_at") is None and _k(db, aid, "atgard_bedomd_at") is None
    _byt(client, "BESLUTSFATTARE")
    assert "Planen saknar datum" in _text(client, f"/arenden/{aid}"), "rektorn ser varför det inte räcker"
    assert "åtgärden inte räcker" in _text(client, "/"), "steget är tillbaka i rektorns Väntar på dig"
    assert _steg(client, aid, "atgard_bedomd", bedomning="RACKER").status_code == 403, "rektorn bedömer inte sin åtgärd"
    assert _steg(client, aid, "atgardad", atgard_text="De extra timmarna ligger v. 3–8.").status_code == 200
    _byt(client, "HUVUDMAN")
    assert _steg(client, aid, "atgard_bedomd", bedomning="RACKER").status_code == 200
    assert _k(db, aid, "atgard_bedomd_at")


def _beslutstext(db, aid):
    c = sqlite3.connect(db)
    hid = c.execute("SELECT beslut_handling_id FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()[0]
    return c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,)).fetchone()[0] or ""


@pytest.mark.parametrize("roll, inford", [("HUVUDMAN", False), ("ADMIN", True)])
def test_k4_beslutet_sager_hur_styrelsen_beslutade(env, roll, inford):
    """C10: handlingen sade bara "Registrerat av" registratorn, inte att styrelsen beslutade eller hur."""
    client, db = env
    aid = _till_yttrande(client)
    _byt(client, "BESLUTSFATTARE")
    assert _steg(client, aid, "yttrande", yttrande_text="Vi har ändrat schemat.").status_code == 200
    _byt(client, roll)
    assert _beslut(client, aid).status_code == 200
    assert _steg(client, aid, "aterkoppling").status_code == 200
    text = _beslutstext(db, aid)
    assert "Styrelsen beslutade på ett sammanträde, Protokoll 2026:4 § 7" in text, text
    assert "hem- och konsumentkunskap" in text, "vad klagomålet gäller"
    assert "återrapporterar senast" in text
    assert ("Införd av" in text) is inford, text
    assert "Registrerat av" not in text


def test_k5_klagandens_namn_doljs_i_diarieutdraget(env):
    """B5: i utdraget stod klagandens namn bredvid "Klagomål – kränkande behandling – årskurs 7" (OSL 23:2 st.3, 5:2)."""
    client, db = env
    _byt(client, "ADMIN")
    aid = _klagomal(client, rubrik="Klagomål – kränkande behandling – årskurs 7")
    r = client.post(f"/api/arenden/{aid}/bilaga", files={"file": ("klagomal.txt", b"Mitt barn blev kallat saker.", "text/plain")},
                    headers=_h(client))
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    hid = c.execute("SELECT MAX(id) FROM handling WHERE arende_id = ?", (aid,)).fetchone()[0]
    r = client.post(f"/api/handlingar/{hid}", data={"avsandare": "Maria Klagandesson", "riktning": "INKOMMEN",
                                                   "beskrivning": "Klagomål – kränkande behandling – årskurs 7"},
                    headers=_h(client))
    assert r.status_code == 200, r.text
    namn = ["Maria Klagandesson"]
    text = client.get("/diarieutdrag.csv").text
    for n in namn:
        assert n not in text, n
    rader = [x.split(";") for x in text.lstrip("\ufeff").splitlines()]
    assert any(x[-1].startswith("Klagomål") and x[4] == "[sekretess]" for x in rader), "raden finns, namnet är dolt"
    # Negativt: andra ärenden visar avsändaren som förut.
    assert any(x[4] not in ("", "[sekretess]") for x in rader[1:])
    # Beslutsfattaren kan pröva att visa dem (L1).
    from diarium.service import diarieutdrag_bygg
    c.row_factory = sqlite3.Row
    visad, _ = diarieutdrag_bygg(c, visa_parter=True)
    assert any(n in visad for n in namn)


def test_k6_listan_sager_avslutat_och_tabellen_staplas(env):
    client, db = env
    aid = _till_yttrande(client)
    _byt(client, "BESLUTSFATTARE")
    assert _steg(client, aid, "yttrande", yttrande_text="Inget att anmärka.").status_code == 200
    _byt(client, "HUVUDMAN")
    assert _beslut(client, aid, typ="INGA_BRISTER").status_code == 200
    assert _steg(client, aid, "aterkoppling").status_code == 200
    _byt(client, "ADMIN")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=_h(client))
    assert r.status_code == 200, r.text
    _byt(client, "HUVUDMAN")
    s = BeautifulSoup(client.get("/klagomal").text, "html.parser")
    rad = next(tr for tr in s.select("table tbody tr") if tr.find("a", href=f"/klagomal/{aid}"))
    assert "Avslutat" in rad.get_text(" ", strip=True)
    _byt(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get("/begaran/1").text, "html.parser")
    tab = s.select_one("#valda table")
    assert tab is None or "staplad" in tab.get("class", [])


def test_k1_for_och_efternamn_blir_ett_namn():
    from diarium.eht_anonym import tvatta
    assert tvatta("Läraren Nils Persson har planerat.", {"Nils": "[namn]", "Persson": "[namn]"}) == "Läraren [namn] har planerat."
