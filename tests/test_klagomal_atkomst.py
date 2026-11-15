"""Klagomålet: vem som kommer åt vad, och vad som står i loggen.

Granskningen 2026-11-11 (docs/plan/2026-11-11_granskning_sondag_till_onsdag.md), F9, F10, F11, F18, F19, beslut B6.
Via HTTP (AGENTS.md T1), med rollerna som inte får (T3) och det användaren ser (T4).
"""
import os
import sqlite3
import sys
from datetime import date, timedelta

import pymupdf as fitz
import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import skapa_elevarende  # noqa: E402
from test_klagomal import _h, _klagomal  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

# Ändrat medvetet (2026-11-12): huvudmannen ser klagomålets text först när AI-stödet har kontrollerat den, och underlaget
# till styrelsen byggs av den kontrollerade texten (docs/plan/2026-11-12_huvudmannen_anonymt.md). Testerna här har därför
# ett AI-stöd som svarar (conftest.klagomal_ai). Vad som händer utan svar prövas i test_klagomal_anonymt.py.
pytestmark = pytest.mark.usefixtures("klagomal_ai")


def _pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _ny_handling(client, text="Brev om lokalerna", arende_id=None):
    data = {"riktning": "INKOMMEN", "kanal": "BREV", **({"arende_id": str(arende_id)} if arende_id else {})}
    r = client.post("/api/skapa/filer", data=data, files=[("filer", ("brev.pdf", _pdf(text), "application/pdf"))],
                    headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["nya"][0]


def _rad(db, sql, par=()):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, par).fetchone()
    finally:
        c.close()


def _dnr(db, hid):
    """Handlingens diarienummer, som det står på sidorna."""
    lopnr, anr = _rad(db, "SELECT h.lopnr, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                          "WHERE h.id = ?", (hid,))
    return f"{anr or lopnr[:4] + '-0000'}-{lopnr[5:]}"


def test_huvudmannen_kan_inte_dra_in_en_handling_ur_diariet(env):
    """Förut: huvudmannen kunde flytta vilken handling som helst till ett klagomål med dess nummer, och sedan läsa
    beskrivningen på sin sida. Att koppla en handling som redan finns gör registratorn eller rektorn (beslut B6)."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    annat = client.post("/api/arenden", data={"rubrik": "Ledningsgruppens protokoll"}, headers=_h(client)).json()["id"]
    hid = _ny_handling(client, "Hemligt brev", arende_id=annat)
    _byt(client, "HUVUDMAN")
    for nyckel in (str(hid), _dnr(db, hid), _dnr(db, hid)[-5:]):
        r = client.post(f"/api/arenden/{aid}/koppla-handling", data={"handling": nyckel}, headers=_h(client))
        assert r.status_code == 403, (nyckel, r.status_code, r.text)
    assert _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (hid,))[0] == annat
    s = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser")
    assert not s.select_one(f'form[hx-post="/api/arenden/{aid}/koppla-handling"]'), "formuläret ska inte visas"
    assert s.select_one(f'form[hx-post="/api/arenden/{aid}/bilaga"] input[type=file]'), "ladda upp får huvudmannen"


def test_huvudmannen_laddar_bara_upp_i_klagomal(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    annat = client.post("/api/arenden", data={"rubrik": "Ledningsgruppens protokoll"}, headers=_h(client)).json()["id"]
    elev = skapa_elevarende(client, "KRANKNING")
    _byt(client, "HUVUDMAN")
    fil = {"file": ("svar.pdf", _pdf("Svar"), "application/pdf")}
    for fel in (annat, elev):
        r = client.post(f"/api/arenden/{fel}/bilaga", files=fil, headers=_h(client))
        assert r.status_code == 409, (fel, r.status_code, r.text)
        assert _rad(db, "SELECT COUNT(*) FROM handling WHERE arende_id = ?", (fel,))[0] == 0
    r = client.post(f"/api/arenden/{aid}/bilaga", files=fil, headers=_h(client))
    assert r.status_code == 200, r.text
    assert _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (r.json()["handling_id"],))[0] == aid
    # Också registratorn: vägen är klagomålets, andra ärenden har sin egen (Lägg till på ärendesidan).
    _byt(client, "ADMIN")
    assert client.post(f"/api/arenden/{annat}/bilaga", files=fil, headers=_h(client)).status_code == 409
    # Fel i formuläret pekar ut fältet.
    r = client.post(f"/api/arenden/{aid}/bilaga", files={"file": ("tom.pdf", b"", "application/pdf")}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "file", (r.status_code, dict(r.headers))


def test_registratorn_kopplar_med_diarienummer(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    annat = client.post("/api/arenden", data={"rubrik": "Ledningsgruppens protokoll"}, headers=_h(client)).json()["id"]
    hid = _ny_handling(client, "Brev om lokalerna", arende_id=annat)
    post = lambda nyckel, mal=aid: client.post(f"/api/arenden/{mal}/koppla-handling", data={"handling": nyckel},  # noqa: E731
                                              headers=_h(client))
    # Ett kort tal är inget diarienummer. Förut togs det som handlingens id.
    r = post(str(hid))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "handling", r.text
    # Bara i klagomål.
    assert post(_dnr(db, hid), annat).status_code == 409
    # Hela diarienumret, eller de fem sista siffrorna.
    r = post(_dnr(db, hid))
    assert r.status_code == 200, r.text
    assert _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (hid,))[0] == aid
    assert "avslutat" not in r.text
    andra = _ny_handling(client, "Brev om schemat")
    assert post(_dnr(db, andra)[-5:]).status_code == 200
    assert _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (andra,))[0] == aid
    # En makulerad handling går inte att koppla.
    borta = _ny_handling(client, "Fel fil")
    nr = _dnr(db, borta)
    r = client.post(f"/api/handlingar/{borta}/makulera", data={"skal": "FEL_FIL", "text": "Fel fil laddades upp."},
                    headers=_h(client))
    assert r.status_code == 200, r.text
    assert post(nr).status_code == 400
    assert _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (borta,))[0] is None


def test_handling_i_ett_elevarende_flyttas_inte_till_klagomalet(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    elev = skapa_elevarende(client, "KRANKNING")
    r = client.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "BREV", "arende_id": str(elev)},
                    files=[("filer", ("brev.pdf", _pdf("Utredning"), "application/pdf"))], headers=_h(client))
    assert r.status_code == 200, r.text
    hid = r.json()["nya"][0]
    assert _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (hid,))[0] == elev
    aid = _klagomal(client)
    r = client.post(f"/api/arenden/{aid}/koppla-handling", data={"handling": _dnr(db, hid)}, headers=_h(client))
    assert r.status_code == 409, r.text
    assert "elevärende" in r.json()["detail"]
    assert _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (hid,))[0] == elev


def test_huvudmannen_laser_underlaget_men_inga_handlingar_i_klartext(env):
    """Förut (före 2026-11-11) gick länkarna till /handlingar/{id}, som huvudmannen inte får öppna: inte ens underlaget
    till styrelsen gick att läsa.

    Ändrat medvetet (2026-11-12): testet hette test_huvudmannen_kan_lasa_dokumenten_i_klagomalet och krävde att
    huvudmannen kunde öppna varje fil i klagomålet. Användaren bestämde 2026-11-12 att allt huvudmannen ser ska vara
    anonymt. Handlingarna är i klartext, så huvudmannen öppnar nu bara underlaget, som byggs av tvättad text
    (docs/plan/2026-11-12_huvudmannen_anonymt.md, regel H6). Innehållet i underlaget prövas i test_klagomal_anonymt.py."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    r = client.post(f"/api/arenden/{aid}/bilaga", files={"file": ("klagomal.pdf", _pdf("Klagomålet"), "application/pdf")},
                    headers=_h(client))
    hid = r.json()["handling_id"]
    bilaga_fil = _rad(db, "SELECT id FROM fil WHERE handling_id = ? ORDER BY id LIMIT 1", (hid,))[0]
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "underlag"}, headers=_h(client)).status_code == 200
    underlag = _rad(db, "SELECT underlag_handling_id FROM klagomal WHERE arende_id = ?", (aid,))[0]
    annan = _ny_handling(client, "Hör inte hit")
    annan_fil = _rad(db, "SELECT id FROM fil WHERE handling_id = ? ORDER BY id LIMIT 1", (annan,))[0]
    _byt(client, "HUVUDMAN")
    s = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser")
    lankar = [a["href"] for a in s.select("#klagomal a[href]")]
    assert not [l for l in lankar if l.startswith("/handlingar/")], "huvudmannen får inte länkar som inte går att öppna"
    fil_lankar = sorted({l for l in lankar if l.startswith(f"/klagomal/{aid}/fil/")})
    assert len(fil_lankar) == 1, lankar  # bara underlaget
    r = client.get(fil_lankar[0])
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    fil_id = int(fil_lankar[0].rsplit("/", 1)[1])
    assert _rad(db, "SELECT handling_id FROM fil WHERE id = ?", (fil_id,))[0] == underlag
    # Läsningen står i loggen, med huvudmannen som aktör.
    hm = _rad(db, "SELECT id FROM anvandare WHERE roll = 'HUVUDMAN'")[0]
    assert _rad(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'fil' AND rad_id = ? AND atgard = 'READ' AND aktor_id = ?",
                (str(fil_id), str(hm)))[0] >= 1
    # Bilagan ligger i klagomålet men är i klartext: den öppnar huvudmannen inte. Inte heller något annat i diariet.
    assert client.get(f"/klagomal/{aid}/fil/{bilaga_fil}").status_code == 404
    assert client.get(f"/klagomal/{aid}/fil/{annan_fil}").status_code == 404
    # Ändrat medvetet (S4, docs/plan/2026-11-13_sex_beslut.md): grinden förklarar med 403 i stället för att skicka vidare.
    assert client.get(f"/filer/{annan_fil}", follow_redirects=False).status_code == 403
    assert client.get(f"/handlingar/{hid}", follow_redirects=False).status_code == 403  # Ändrat medvetet (S4)
    # Andra roller har inte den vägen.
    # Ändrat medvetet (S4, docs/plan/2026-11-13_sex_beslut.md): EHT får 403 med en förklaring, inte en omdirigering.
    for roll, kod in (("REVISOR", 403), ("EHT", 403)):
        _byt(client, roll)
        assert client.get(fil_lankar[0], follow_redirects=False).status_code == kod, roll


def test_loggen_har_inga_namn_och_ingen_fritext(env):
    """Loggen går inte att ändra, och revisorn läser den (AGENTS.md avsnitt 5: inga personnamn i loggraden). Förut stod
    ledamotens namn, skälet till jävet, hur klaganden nås, motiveringen, frågorna och svaren där."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    P = lambda vag, **d: client.post(f"/api/klagomal/{aid}/{vag}", data=d, headers=_h(client))  # noqa: E731
    assert P("falt", vad="Bedömning i slöjd för Tindra", kontakt="anna.andersson@example.se", enhet="Bergaskolan").status_code == 200
    assert P("jav", namn="Kalle Karlsson", skal="har barn i klassen").status_code == 200
    assert P("fraga", text="Hur bedömdes Tindra?").status_code == 200
    fid = _rad(db, "SELECT id FROM klagomal_fraga WHERE arende_id = ?", (aid,))[0]
    assert P(f"fraga/{fid}/svar", svar="Läraren Olle Olsson bedömde.").status_code == 200
    assert P("handelse", datum="2026-10-23", text="Samtal med Anna Andersson").status_code == 200
    # Ändrat medvetet (K3, K4 i docs/plan/2026-11-15_huvudmannens_ansvar.md): beslutsform och datum för återrapporten krävs.
    assert P("steg", steg="beslut", beslut_typ="BRIST", beslut_motivering="Olle Olsson bedömde utan underlag.",
             beslutsform="SAMMANTRADE", atgard_senast=(date.today() + timedelta(days=30)).isoformat()).status_code == 200
    c = sqlite3.connect(db)
    rader = c.execute("SELECT atgard, tabell, COALESCE(fore, '') || ' ' || COALESCE(efter, '') || ' ' || COALESCE(orsak, '') "
                      "FROM audit_logg WHERE tabell LIKE 'klagomal%'").fetchall()
    assert len(rader) >= 7, rader
    for ord_ in ("Tindra", "anna.andersson", "Kalle", "Karlsson", "barn i klassen", "Olle", "Olsson", "Anna Andersson"):
        assert not [r for r in rader if ord_ in r[2]], (ord_, [r for r in rader if ord_ in r[2]])
    # Det som inte är namn eller fritext står kvar, så att loggen går att följa.
    text = " ".join(r[2] for r in rader)
    assert "BRIST" in text and "Bergaskolan" in text and "2026-10-23" in text
    # Uppgifterna själva finns kvar i klagomålet.
    assert _rad(db, "SELECT kontakt FROM klagomal WHERE arende_id = ?", (aid,))[0] == "anna.andersson@example.se"
