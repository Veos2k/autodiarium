"""Klagomål som kom direkt till en ledamot: originalets datum i ett vidarebefordrat mejl blir klagomålets datum, och
registratorn kan ändra det (docs/plan/2026-11-15_huvudmannens_ansvar.md, D1–D5, användaren 2026-11-15).
Via HTTP (AGENTS.md T1), med fel roll (T3)."""
import email.message
import email.utils
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("klagomal_ai")

NU = datetime.now(timezone.utc).replace(microsecond=0)
ORIGINAL = NU - timedelta(days=4)
MANAD = ["januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september", "oktober",
         "november", "december"]


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _mejl(text, fran="ordforande@skolan.example", amne="VB: Klagomål på undervisningen", bifoga=None, mid="<fwd-1@x>"):
    m = email.message.EmailMessage()
    m["From"], m["To"], m["Subject"] = fran, "arkiv@skolan.example", amne
    m["Date"] = email.utils.format_datetime(NU)
    m["Message-ID"] = mid
    m.set_content(text)
    if bifoga is not None:
        m.add_attachment(bifoga)
    return m.as_bytes()


def _outlook():
    o = ORIGINAL.astimezone()
    return (f"Hej, se nedan.\n\nFrån: Klagande <klagande@example.se>\n"
            f"Skickat: den {o.day} {MANAD[o.month - 1]} {o.year} {o:%H:%M}\n"
            f"Till: Ordförande <ordforande@skolan.example>\nÄmne: Klagomål på undervisningen\n\n"
            f"Jag vill klaga på undervisningen i hem- och konsumentkunskap.\n")


def _gmail():
    return ("FYI\n\n---------- Forwarded message ---------\nFrom: Klagande <klagande@example.se>\n"
            f"Date: {email.utils.format_datetime(ORIGINAL)}\nSubject: Klagomål\nTo: <ordforande@skolan.example>\n\n"
            "Jag vill klaga.\n")


def _ladda_upp(client, data, namn="klagomal.eml"):
    r = client.post("/api/upload", files={"file": (namn, data, "message/rfc822")}, headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["handling_id"]


def _rad(db, sql, *p):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        return c.execute(sql, p).fetchone()
    finally:
        c.close()


def _dag(v):
    return datetime.fromisoformat(v).astimezone().date().isoformat()


@pytest.mark.parametrize("text", [_outlook(), _gmail()], ids=["outlook-svenska", "gmail-engelska"])
def test_originalets_datum_i_citerat_huvud(env, text):
    """D1: originalets datum i ett citerat huvud blir handlingens datum, inte dagen då mejlet vidarebefordrades."""
    client, db = env
    logga_in(client, "ADMIN")
    hid = _ladda_upp(client, _mejl(text))
    h = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid)
    assert _dag(h["inkom_at"]) == ORIGINAL.astimezone().date().isoformat(), h["inkom_at"]
    assert h["datum_osaker"] == 0
    # Registratorn ser originalets datum på handlingens sida.
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert s.select_one("#f-datum")["value"].startswith(ORIGINAL.astimezone().date().isoformat())


def test_originalets_datum_i_bifogat_mejl(env):
    client, db = env
    logga_in(client, "ADMIN")
    inre = email.message.EmailMessage()
    inre["From"], inre["To"], inre["Subject"] = "klagande@example.se", "ordforande@skolan.example", "Klagomål"
    inre["Date"] = email.utils.format_datetime(ORIGINAL)
    inre.set_content("Jag vill klaga.")
    hid = _ladda_upp(client, _mejl("Se bifogat mejl.", bifoga=inre))
    h = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid)
    assert _dag(h["inkom_at"]) == ORIGINAL.astimezone().date().isoformat(), h["inkom_at"]
    assert h["datum_osaker"] == 0


def test_vanligt_mejl_behaller_sitt_datum(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _ladda_upp(client, _mejl("Jag vill klaga på undervisningen.", fran="klagande@example.se", amne="Klagomål"))
    h = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid)
    assert _dag(h["inkom_at"]) == NU.astimezone().date().isoformat()
    assert h["datum_osaker"] == 0


def test_olasligt_eller_okand_avsandare_ger_osakert_datum(env):
    """D2: vidarebefordrat utan läsbart datum, eller från någon utanför skolan: registratorn kontrollerar datumet."""
    client, db = env
    logga_in(client, "ADMIN")
    utan = "Se nedan.\n\nFrån: Klagande <klagande@example.se>\nSkickat: i förrgår på morgonen\n\nJag vill klaga.\n"
    hid = _ladda_upp(client, _mejl(utan, mid="<fwd-2@x>"))
    h = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid)
    assert h["datum_osaker"] == 1 and _dag(h["inkom_at"]) == NU.astimezone().date().isoformat()
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert "osäkert datum" in s.get_text(" ")
    hid2 = _ladda_upp(client, _mejl(_outlook(), fran="nagon@gmail.example", mid="<fwd-3@x>"))
    h2 = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid2)
    assert h2["datum_osaker"] == 1 and _dag(h2["inkom_at"]) == ORIGINAL.astimezone().date().isoformat()


def test_framtida_eller_for_gammalt_originaldatum_godtas_inte(env):
    """D1: ett originaldatum efter vidarebefordran, eller mer än ett år före, är fel i mejlet: det används inte."""
    client, db = env
    logga_in(client, "ADMIN")
    gammal = _gmail().replace(email.utils.format_datetime(ORIGINAL),
                              email.utils.format_datetime(NU - timedelta(days=400)))
    hid = _ladda_upp(client, _mejl(gammal, mid="<fwd-4@x>"))
    h = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid)
    assert _dag(h["inkom_at"]) == NU.astimezone().date().isoformat() and h["datum_osaker"] == 1


def _klagomal_med_mejl(client, db):
    hid = _ladda_upp(client, _mejl(_outlook()))
    r = client.post("/api/arenden", data={"rubrik": "Klagomål på undervisningen", "typ": "KLAGOMAL"}, headers=_h(client))
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    nr = _rad(db, "SELECT arende_nr FROM arende WHERE id = ?", aid)[0]
    r = client.post(f"/api/handlingar/{hid}/arende", data={"arende_nr": nr}, headers=_h(client))
    assert r.status_code in (200, 303), r.text
    return aid, hid


def test_klagomalet_far_originalets_datum_och_kanal(env):
    """D3: kopplas mejlet till klagomålet blir klagomålets datum originalets, och kanalen E-post."""
    client, db = env
    logga_in(client, "ADMIN")
    aid, _ = _klagomal_med_mejl(client, db)
    k = _rad(db, "SELECT inkom_at, kanal FROM klagomal WHERE arende_id = ?", aid)
    assert _dag(k["inkom_at"]) == ORIGINAL.astimezone().date().isoformat(), k["inkom_at"]
    assert k["kanal"] == "E-post"
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    falt = s.select_one("#k-inkom")
    assert falt is not None and falt.get("value") == ORIGINAL.astimezone().date().isoformat()


def test_registratorn_andrar_datumet_och_det_star_kvar(env):
    """D4: registratorn sätter datumet för hand. En senare koppling ändrar det inte."""
    client, db = env
    logga_in(client, "ADMIN")
    aid, _ = _klagomal_med_mejl(client, db)
    dag = (date.today() - timedelta(days=2)).isoformat()
    r = client.post(f"/api/klagomal/{aid}/falt", data={"inkom_at": dag}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert (_rad(db, "SELECT inkom_at FROM klagomal WHERE arende_id = ?", aid)[0] or "")[:10] == dag
    # Ett tidigare mejl kopplas senare: datumet som registratorn satte står kvar.
    nr = _rad(db, "SELECT arende_nr FROM arende WHERE id = ?", aid)[0]
    hid2 = _ladda_upp(client, _mejl(_gmail().replace(email.utils.format_datetime(ORIGINAL),
                                                     email.utils.format_datetime(NU - timedelta(days=9))),
                                    mid="<fwd-5@x>"))
    assert client.post(f"/api/handlingar/{hid2}/arende", data={"arende_nr": nr},
                       headers=_h(client)).status_code in (200, 303)
    assert (_rad(db, "SELECT inkom_at FROM klagomal WHERE arende_id = ?", aid)[0] or "")[:10] == dag
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert s.select_one("#k-inkom").get("value") == dag
    # I loggen: ändringen, utan namn.
    rad = _rad(db, "SELECT efter FROM audit_logg WHERE tabell = 'klagomal' AND rad_id = ? AND efter LIKE '%inkom_at%' "
                   "ORDER BY id DESC", str(aid))
    assert rad and dag in rad[0] and "Registrator" not in rad[0]


def test_datum_i_framtiden_ger_400(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid, _ = _klagomal_med_mejl(client, db)
    r = client.post(f"/api/klagomal/{aid}/falt", data={"inkom_at": (date.today() + timedelta(days=1)).isoformat()},
                    headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "inkom_at", r.text
    r = client.post(f"/api/klagomal/{aid}/falt", data={"inkom_at": "igår"}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "inkom_at", r.text


@pytest.mark.parametrize("roll", ["HUVUDMAN", "REVISOR"])
def test_styrelsen_och_revisorn_andrar_inte_datumet(env, roll):
    """D4, T3: styrelsen och revisorn ändrar inte datumet, och ser inte fältet."""
    client, db = env
    logga_in(client, "ADMIN")
    aid, _ = _klagomal_med_mejl(client, db)
    fore = _rad(db, "SELECT inkom_at FROM klagomal WHERE arende_id = ?", aid)[0]
    client.cookies.clear()
    logga_in(client, roll)
    r = client.post(f"/api/klagomal/{aid}/falt", data={"inkom_at": date.today().isoformat()}, headers=_h(client))
    assert r.status_code == 403, r.text
    assert _rad(db, "SELECT inkom_at FROM klagomal WHERE arende_id = ?", aid)[0] == fore
    if roll == "HUVUDMAN":
        s = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser")
        assert s.select_one("#k-inkom") is None


def test_handboken_for_styrelsen_sager_hur(env):
    """D5: avsnittet i styrelsens handbok, som styrelsen läser i appen."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    r = client.get("/hjalp/handbok/huvudman")
    assert r.status_code == 200, r.status_code
    t = BeautifulSoup(r.text, "html.parser").get_text(" ")
    assert "Kom ett klagomål direkt till dig?" in t
    assert "vidarebefordra" in t.lower() and "samma dag" in t
