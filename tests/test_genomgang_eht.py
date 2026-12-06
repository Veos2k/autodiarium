"""Genomgången 2026-12-05 (docs/plan/2026-12-05_genomgang_fel.md), elevärenden: G1–G8.

Allt via HTTP (AGENTS.md T1), med fel roll (T3), avgränsat till sin del av sidan (T4). AI-stödet och e-posten är falska.
"""
import json
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht_anmal import ANMALAN  # noqa: E402
from test_eht_delar import ai_med_delar  # noqa: E402
from anmal_hjalp import falsk_post, porten, skicka_anmalan  # noqa: E402


@pytest.fixture(autouse=True)
def mejl(monkeypatch):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    return falsk_post(monkeypatch)


def _aid(db, r):
    assert r.status_code == 200, r.text[:300]
    nr = BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text()
    return rader(db, "SELECT id FROM arende WHERE arende_nr = ?", (nr,))


def _elevens_arende(db, aid, namn):
    return rader(db, "SELECT a.id FROM arende a JOIN arende_deltagare d ON d.arende_id = a.id WHERE d.roll = 'ELEV' "
                 "AND d.namn = ? AND COALESCE(a.handelse_id, a.id) = (SELECT COALESCE(handelse_id, id) FROM arende "
                 "WHERE id = ?)", (namn, aid))


def _sida(client, url):
    r = client.get(url)
    assert r.status_code == 200, r.text[:300]
    return BeautifulSoup(r.text, "html.parser")


def _tva_utsatta(client, db, monkeypatch):
    """En anmälan där Hanna Holm och Vera Vaskadotter båda blev utsatta: två ärenden i samma händelse."""
    ai_med_delar(monkeypatch, {"Hanna Holm": "UTSATT", "Vera Vaskadotter": "UTSATT"},
                 formular={"vad": "Hanna Holm och Vera Vaskadotter bråkade i korridoren."})
    aid = _aid(db, skicka_anmalan(client, {**ANMALAN, "allvar": "VET_INTE",
                                           "vad": "Hanna Holm och Vera Vaskadotter bråkade i korridoren."}))
    return _elevens_arende(db, aid, "Hanna Holm"), _elevens_arende(db, aid, "Vera Vaskadotter")


def test_g1_upprepning_galler_bara_arendets_egen_elev(env, monkeypatch):
    """G1: Vera finns i en tidigare anmälan. Bara Veras ärende varnar för upprepning, inte Hannas i samma händelse."""
    client, db = env
    ai_med_delar(monkeypatch, {"Vera Vaskadotter": "UTSATT"})
    forsta = _aid(db, skicka_anmalan(client, ANMALAN))
    forsta_nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (forsta,))
    hanna, vera = _tva_utsatta(client, db, monkeypatch)
    assert hanna and vera and hanna != vera
    logga_in(client, "EHT")
    varning = _sida(client, f"/eht/arenden/{vera}").find(id="upprepning-varning")
    assert varning and forsta_nr in varning.get_text()
    assert _sida(client, f"/eht/arenden/{hanna}").find(id="upprepning-varning") is None, \
        "Hanna finns inte i någon annan anmälan"


def _ta(client, db, aid):
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    return rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,))


def test_g7_delen_fran_ett_annat_arende_foljer_inte_med(env, monkeypatch):
    """G7: Vera är utsatt i sitt eget ärende. I Hannas ärende står Vera med, men inte som "Utsatt"."""
    client, db = env
    hanna, vera = _tva_utsatta(client, db, monkeypatch)
    uid = _ta(client, db, hanna)
    inbl = _sida(client, f"/eht/arenden/{hanna}/uppgifter/{uid}").find(id="inblandade-inblandade")
    rader_ = {li.select_one(".inblandad-namn").get_text(): [b.get_text() for b in li.select(".del-bricka")]
              for li in inbl.select("li")}
    assert rader_ == {"Hanna Holm": ["Utsatt"], "Vera Vaskadotter": []}


def test_g2_folj_upp_ar_aldrig_fore_atgarder(env, monkeypatch):
    """G2: anmälaren valde en dag för uppföljningen som ligger före Åtgärdernas tidsmål. Följ upp får Åtgärdernas dag."""
    from datetime import date, timedelta
    client, db = env
    ai_med_delar(monkeypatch, {"Vera Vaskadotter": "UTSATT"})
    tidigt = (date.today() + timedelta(days=3)).isoformat()
    aid = _aid(db, skicka_anmalan(client, {**ANMALAN, "uppfoljning": tidigt}))
    _ta(client, db, aid)
    s = _sida(client, f"/eht/arenden/{aid}")
    tider = {r[0]: r[1] for r in sqlite3.connect(db).execute(
        "SELECT mall, tidsmal_at FROM arende_uppgift WHERE arende_id = ?", (aid,))}
    assert tider["FOLJ_UPP"] == tider["ATGARDER"] > tidigt
    assert all(tider["FOLJ_UPP"] >= t for t in tider.values() if t)
    rad = next(tr for tr in s.find(id="eht-uppgifter").select("tr") if "Följ upp" in tr.get_text())
    assert tider["FOLJ_UPP"] in rad.get_text()


def _atgarder_steg(client, db):
    from test_eht_formular import nytt_krankningsarende, stegen_fore_gjorda, uppgift
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    stegen_fore_gjorda(db, aid, "ATGARDER")
    return aid, uppgift(db, aid, "ATGARDER")


def _namn(db, roll):
    return rader(db, "SELECT namn FROM anvandare WHERE roll = ? AND aktiv = 1 ORDER BY id LIMIT 1", (roll,))


def _ansvarig(db, aid, text):
    return rader(db, "SELECT a.roll FROM arende_uppgift u JOIN anvandare a ON a.id = u.ansvarig WHERE u.arende_id = ? "
                     "AND u.text LIKE ?", (aid, f"%{text}%"))


def test_g4_atgardens_ansvarig_far_uppgiften(env):
    """G4: Ansvarig i en åtgärd är rektorn: uppgiften blir rektorns och syns på rektorns Idag. En ansvarig utan
    konto, eller revisorn (får inte arbeta i elevärenden), ger uppgiften till ärendets ansvariga, och kvittot säger det."""
    client, db = env
    aid, uid = _atgarder_steg(client, db)
    rektor = _namn(db, "BESLUTSFATTARE")
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", headers=cid(client), data={
        "atgarder-0-atgard": "Egen åtgärd", "atgarder-0-egen": "Samtal med vårdnadshavarna",
        "atgarder-0-vem": f"  {rektor.upper()} ", "atgarder-0-senast": "2027-01-10",
        "atgarder-1-atgard": "Egen åtgärd", "atgarder-1-egen": "Ny bänkplacering", "atgarder-1-vem": "Ola Idrott",
        "atgarder-1-senast": "2027-01-12",
        "atgarder-2-atgard": "Egen åtgärd", "atgarder-2-egen": "Rastvakt vid skåpen", "atgarder-2-vem": _namn(db, "REVISOR"),
        "atgarder-2-senast": "2027-01-12"})
    assert r.status_code == 200, r.text[:300]
    assert "ansvariga kan inte få uppgifter" in r.text
    assert _ansvarig(db, aid, "Samtal med vårdnadshavarna") == "BESLUTSFATTARE"
    assert _ansvarig(db, aid, "Ny bänkplacering") == "EHT"
    assert _ansvarig(db, aid, "Rastvakt vid skåpen") == "EHT"
    logga_in(client, "BESLUTSFATTARE")
    att_gora = _sida(client, "/").find(id="att-gora").get_text()
    assert "Samtal med vårdnadshavarna" in att_gora and "Ny bänkplacering" not in att_gora


def test_g5_redan_gjord_far_sitt_datum(env):
    """G5: en åtgärd som redan är gjord sparas som gjord den dag som står i formuläret. Ett datum framåt går inte."""
    from datetime import date, timedelta
    client, db = env
    aid, uid = _atgarder_steg(client, db)
    rad = {"atgarder-0-atgard": "Egen åtgärd", "atgarder-0-egen": "Tillsägelse direkt", "atgarder-0-gjord": "Redan gjord"}
    fram = (date.today() + timedelta(days=2)).isoformat()
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", headers=cid(client), data={**rad, "atgarder-0-senast": fram})
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "atgarder-0-senast"
    gjord = (date.today() - timedelta(days=5)).isoformat()
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", headers=cid(client), data={**rad, "atgarder-0-senast": gjord})
    assert r.status_code == 200, r.text[:300]
    tr = next(tr for tr in _sida(client, f"/eht/arenden/{aid}").find(id="eht-uppgifter").select("tr")
              if "Tillsägelse direkt" in tr.get_text())
    assert f"Gjord {gjord}" in tr.get_text(" ", strip=True)


def test_g8_anteckning_i_dag_far_klockslaget(env, monkeypatch):
    """G8: en anteckning som skrivs i dag får klockslaget då den skrevs, inte 12:00. En annan dag har inget klockslag
    och står mitt på dagen som förut."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from test_eht_formular import nytt_krankningsarende
    client, db = env
    nu = datetime.now(ZoneInfo("Europe/Stockholm")).replace(hour=9, minute=41, second=7, microsecond=0)
    monkeypatch.setattr("diarium.skapa._nu", lambda: nu)
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    for rubrik, datum in (("Samtal med eleven i dag", nu.date()), ("Samtal med eleven förut", nu.date() - timedelta(days=3))):
        r = client.post(f"/api/eht/arenden/{aid}/anteckning", headers=cid(client),
                        data={"rubrik": rubrik, "text": "Eleven berättade.", "datum": datum.isoformat(), "typ": "MOTE"})
        assert r.status_code == 200, r.text[:300]
    tider = dict(sqlite3.connect(db).execute("SELECT beskrivning, upprattad_at FROM handling WHERE beskrivning LIKE 'Samtal med eleven%'"))
    assert tider["Samtal med eleven i dag"] == nu.isoformat()
    assert tider["Samtal med eleven förut"] == (nu.date() - timedelta(days=3)).isoformat() + "T12:00:00"
    logga_in(client, "BESLUTSFATTARE")
    rad = next(tr for tr in _sida(client, "/sok?q=Samtal").select("tbody tr") if "i dag" in tr.get_text())
    assert "09:41" in rad.get_text() and "12:00" not in rad.get_text()


def _knappar_stangs(s):
    """Varje element som gör en egen förfrågan stänger en knapp som finns: hx-disabled-elt ärvs inte ner till barn som
    gör egna förfrågningar, där "find button[type=submit]" inte hittar något (G6)."""
    fel = []
    for el in s.select("[hx-get], [hx-post]"):
        forfader = el if el.has_attr("hx-disabled-elt") else next(
            (p for p in el.parents if p.has_attr("hx-disabled-elt") and "hx-disabled-elt" not in p.get("hx-disinherit", "")), None)
        if not forfader:
            continue
        val = forfader["hx-disabled-elt"]
        if val.startswith("find ") and not el.select_one(val[5:]):
            fel.append(f"{el.name} {el.get('hx-get') or el.get('hx-post')}")
    return fel


def test_g6_knappen_stangs_medan_det_sparas(env):
    """G6: på Nytt elevärende (/eht) och på stegets sida (Spara utkast) pekade hx-disabled-elt på en knapp som inte
    fanns, så knappen gick att trycka två gånger."""
    client, db = env
    aid, uid = _atgarder_steg(client, db)
    eht = _sida(client, "/eht")
    steg = _sida(client, f"/eht/arenden/{aid}/uppgifter/{uid}")
    assert eht.find("input", attrs={"name": "q", "hx-get": True}), "elevsökningen finns i formuläret"
    assert _knappar_stangs(eht) == [] and _knappar_stangs(steg) == [] and _knappar_stangs(_sida(client, f"/eht/arenden/{aid}")) == []
    utkast = next(b for b in steg.select("button") if b.get_text(strip=True) == "Spara utkast")
    assert utkast.get("hx-disabled-elt") == "this"


def test_g3_utredningen_visar_att_det_ar_upprepat(env):
    """G3: steget Dokumentera sa "Eleven upplever sig kränkt", utredningen visar att det är upprepat. Ärendets
    ansvariga anger det i rutan Anmälan till huvudman; steget Anmäl till huvudman kommer, rektorn får en notis, och
    anmälan säger Upprepad kränkning. Revisorn får inte; skälet står i ärendet men inte i loggen."""
    from test_eht_formular import DELTAGARE_VAG, INFORMERA, skicka
    client, db = env
    logga_in(client, "EHT")
    r = client.post("/api/arenden", headers=cid(client), data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7",
                                                              "allvar": "Eleven upplever sig kränkt"})
    aid = r.json()["id"]
    client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": "Vera Vaskadotter", "enhet": "7A"},
                headers=cid(client))
    uid = _ta(client, db, aid)
    assert skicka(client, aid, uid, {**INFORMERA, "allvar": "Eleven upplever sig kränkt"}).status_code == 200
    ruta = _sida(client, f"/eht/arenden/{aid}").find(id="huvudman-ruta")
    assert ruta.find(id="huvudman-behovs-inte") and ruta.find("form", attrs={"hx-post": f"/api/eht/arenden/{aid}/allvar"})
    assert "skriv det i steget Dokumentera" not in ruta.get_text(), "det steget är gjort och går inte att ändra"
    vag = f"/api/eht/arenden/{aid}/allvar"
    skal = "Vera har blivit kallad samma ord tre veckor i rad."
    r = client.post(vag, headers=cid(client), data={"allvar": "Eleven upplever sig kränkt", "skal": skal})
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "allvar"
    r = client.post(vag, headers=cid(client), data={"allvar": "Upprepad kränkning", "skal": " "})
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "skal"
    logga_in(client, "REVISOR")
    assert client.post(vag, headers=cid(client), data={"allvar": "Upprepad kränkning", "skal": skal}).status_code == 403
    logga_in(client, "EHT")
    r = client.post(vag, headers=cid(client), data={"allvar": "Upprepad kränkning", "skal": skal})
    assert r.status_code == 200, r.text[:300]
    assert client.post(vag, headers=cid(client), data={"allvar": "Upprepad kränkning", "skal": skal}).status_code == 409
    s = _sida(client, f"/eht/arenden/{aid}")
    assert "Anmäl till huvudman" in s.find(id="eht-uppgifter").get_text()
    assert "Upprepad kränkning" in s.find(id="allvar-omprovad").get_text() and skal in s.find(id="allvar-omprovad").get_text()
    assert not s.find(id="allvar-omprova")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_krankning' AND lank = ?", (f"/eht/arenden/{aid}",)) >= 1
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE efter LIKE ? OR orsak LIKE ?", (f"%{skal}%", f"%{skal}%")) == 0
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", headers=cid(client)).status_code == 200
    data = json.loads(rader(db, "SELECT data FROM huvudman_anmalan WHERE arende_id = ?", (aid,)))
    assert data["allvar"] == "Upprepad kränkning"
