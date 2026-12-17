"""Genomgången 2026-12-05 (docs/plan/2026-12-05_genomgang_fel.md), elevärenden: G1–G8.

Allt via HTTP (AGENTS.md T1), med fel roll (T3), avgränsat till sin del av sidan (T4). AI-stödet och e-posten är falska."""
import json
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, skicka_anmalan  # noqa: E402
from test_eht_anmal import ANMALAN  # noqa: E402
from test_eht_delar import ai_med_delar  # noqa: E402
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401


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
    ai_med_delar(monkeypatch, {"Hanna Holm": "UTSATT", "Vera Vaskadotter": "UTSATT"},
                 formular={"vad": "Hanna Holm och Vera Vaskadotter bråkade i korridoren."})
    aid = _aid(db, skicka_anmalan(client, {**ANMALAN, "allvar": "VET_INTE",
                                           "vad": "Hanna Holm och Vera Vaskadotter bråkade i korridoren."}))
    return _elevens_arende(db, aid, "Hanna Holm"), _elevens_arende(db, aid, "Vera Vaskadotter")


def _ta(client, db, aid):
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    return rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,))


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


def _knappar_stangs(s):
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


def test_g1_g2_g7_upprepning_delar_och_folj_upp_tidsmal(env, monkeypatch):
    """G1 (upprepning bara för egen elev), G7 (delen följer inte med till annat ärende) och G2 (Följ upp >= Åtgärder)."""
    client, db = env
    ai_med_delar(monkeypatch, {"Vera Vaskadotter": "UTSATT"})
    forsta = _aid(db, skicka_anmalan(client, ANMALAN))
    forsta_nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (forsta,))

    hanna, vera = _tva_utsatta(client, db, monkeypatch)
    assert hanna and vera and hanna != vera
    logga_in(client, "EHT")
    varning = _sida(client, f"/eht/arenden/{vera}").find(id="upprepning-varning")
    assert varning and forsta_nr in varning.get_text()
    assert _sida(client, f"/eht/arenden/{hanna}").find(id="upprepning-varning") is None

    # G7: Vera står inte som Utsatt i Hannas ärende.
    uid_h = _ta(client, db, hanna)
    inbl = _sida(client, f"/eht/arenden/{hanna}/uppgifter/{uid_h}").find(id="inblandade-inblandade")
    rader_ = {li.select_one(".inblandad-namn").get_text(): [b.get_text() for b in li.select(".del-bricka")]
              for li in inbl.select("li")}
    assert rader_ == {"Hanna Holm": ["Utsatt"], "Vera Vaskadotter": []}

    # G2: Följ upp är aldrig före Åtgärder.
    ai_med_delar(monkeypatch, {"Vera Vaskadotter": "UTSATT"})
    tidigt = (date.today() + timedelta(days=3)).isoformat()
    aid_g2 = _aid(db, skicka_anmalan(client, {**ANMALAN, "uppfoljning": tidigt}))
    _ta(client, db, aid_g2)
    s_g2 = _sida(client, f"/eht/arenden/{aid_g2}")
    tider = {r[0]: r[1] for r in sqlite3.connect(db).execute("SELECT mall, tidsmal_at FROM arende_uppgift WHERE arende_id = ?", (aid_g2,))}
    assert tider["FOLJ_UPP"] == tider["ATGARDER"] > tidigt and all(tider["FOLJ_UPP"] >= t for t in tider.values() if t)
    rad = next(tr for tr in s_g2.find(id="eht-uppgifter").select("tr") if "Följ upp" in tr.get_text())
    assert tider["FOLJ_UPP"] in rad.get_text()


def test_g4_g5_g6_g8_atgarder_knappar_och_klockslag(env, monkeypatch):
    """G6 (hx-disabled-elt), G4 (ansvarig på åtgärd), G5 (redan gjord får sitt datum) och G8 (anteckning i dag får klockslag)."""
    from test_eht_formular import nytt_krankningsarende
    client, db = env

    # G6 + G4: knappar stängs under sparning; åtgärdens ansvarig får uppgiften.
    aid1, uid1 = _atgarder_steg(client, db)
    eht = _sida(client, "/eht")
    steg = _sida(client, f"/eht/arenden/{aid1}/uppgifter/{uid1}")
    assert eht.find("input", attrs={"name": "q", "hx-get": True})
    assert _knappar_stangs(eht) == [] and _knappar_stangs(steg) == [] and _knappar_stangs(_sida(client, f"/eht/arenden/{aid1}")) == []
    utkast = next(b for b in steg.select("button") if b.get_text(strip=True) == "Spara utkast")
    assert utkast.get("hx-disabled-elt") == "this"

    rektor = _namn(db, "BESLUTSFATTARE")
    r = client.post(f"/api/eht/arenden/{aid1}/uppgifter/{uid1}", headers=cid(client), data={
        "atgarder-0-atgard": "Egen åtgärd", "atgarder-0-egen": "Samtal med vårdnadshavarna",
        "atgarder-0-vem": f"  {rektor.upper()} ", "atgarder-0-senast": "2027-01-10",
        "atgarder-1-atgard": "Egen åtgärd", "atgarder-1-egen": "Ny bänkplacering", "atgarder-1-vem": "Ola Idrott",
        "atgarder-1-senast": "2027-01-12",
        "atgarder-2-atgard": "Egen åtgärd", "atgarder-2-egen": "Rastvakt vid skåpen", "atgarder-2-vem": _namn(db, "REVISOR"),
        "atgarder-2-senast": "2027-01-12"})
    assert r.status_code == 200 and "ansvariga kan inte få uppgifter" in r.text
    assert _ansvarig(db, aid1, "Samtal med vårdnadshavarna") == "BESLUTSFATTARE"
    assert _ansvarig(db, aid1, "Ny bänkplacering") == "EHT" and _ansvarig(db, aid1, "Rastvakt vid skåpen") == "EHT"

    # G5: redan gjord åtgärd avvisar framtida datum (400) och sparar angivet historiskt datum.
    aid2, uid2 = _atgarder_steg(client, db)
    rad_g5 = {"atgarder-0-atgard": "Egen åtgärd", "atgarder-0-egen": "Tillsägelse direkt", "atgarder-0-gjord": "Redan gjord"}
    fram = (date.today() + timedelta(days=2)).isoformat()
    r_fram = client.post(f"/api/eht/arenden/{aid2}/uppgifter/{uid2}", headers=cid(client), data={**rad_g5, "atgarder-0-senast": fram})
    assert r_fram.status_code == 400 and r_fram.headers.get("X-Fel-Falt") == "atgarder-0-senast"
    gjord = (date.today() - timedelta(days=5)).isoformat()
    assert client.post(f"/api/eht/arenden/{aid2}/uppgifter/{uid2}", headers=cid(client), data={**rad_g5, "atgarder-0-senast": gjord}).status_code == 200
    tr = next(tr for tr in _sida(client, f"/eht/arenden/{aid2}").find(id="eht-uppgifter").select("tr") if "Tillsägelse direkt" in tr.get_text())
    assert f"Gjord {gjord}" in tr.get_text(" ", strip=True)

    # G8: anteckning i dag får klockslag, tidigare dag får 12:00.
    nu = datetime.now(ZoneInfo("Europe/Stockholm")).replace(hour=9, minute=41, second=7, microsecond=0)
    monkeypatch.setattr("diarium.skapa._nu", lambda: nu)
    aid3 = nytt_krankningsarende(client)
    for rubrik, datum in (("Samtal med eleven i dag", nu.date()), ("Samtal med eleven förut", nu.date() - timedelta(days=3))):
        assert client.post(f"/api/eht/arenden/{aid3}/anteckning", headers=cid(client),
                           data={"rubrik": rubrik, "text": "Eleven berättade.", "datum": datum.isoformat(), "typ": "MOTE"}).status_code == 200
    tider = dict(sqlite3.connect(db).execute("SELECT beskrivning, upprattad_at FROM handling WHERE beskrivning LIKE 'Samtal med eleven%'"))
    assert tider["Samtal med eleven i dag"] == nu.isoformat()
    assert tider["Samtal med eleven förut"] == (nu.date() - timedelta(days=3)).isoformat() + "T12:00:00"

    # BESLUTSFATTARE ser både G4-uppgiften på Idag och G8-klockslaget i Sök.
    logga_in(client, "BESLUTSFATTARE")
    att_gora = _sida(client, "/").find(id="att-gora").get_text()
    assert "Samtal med vårdnadshavarna" in att_gora and "Ny bänkplacering" not in att_gora
    rad_sok = next(tr for tr in _sida(client, "/sok?q=Samtal").select("tbody tr") if "i dag" in tr.get_text())
    assert "09:41" in rad_sok.get_text() and "12:00" not in rad_sok.get_text()


def test_g3_utredningen_visar_att_det_ar_upprepat(env):
    """G3: omprövning av allvar i huvudman-rutan, validering 400, T3 REVISOR 403, notis, noll fritext i logg, anmälan."""
    from test_eht_formular import DELTAGARE_VAG, INFORMERA, skicka
    client, db = env
    logga_in(client, "EHT")
    aid = client.post("/api/arenden", headers=cid(client), data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7",
                                                                 "allvar": "Eleven upplever sig kränkt"}).json()["id"]
    client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": "Vera Vaskadotter", "enhet": "7A"}, headers=cid(client))
    uid = _ta(client, db, aid)
    assert skicka(client, aid, uid, {**INFORMERA, "allvar": "Eleven upplever sig kränkt"}).status_code == 200
    ruta = _sida(client, f"/eht/arenden/{aid}").find(id="huvudman-ruta")
    assert ruta.find(id="huvudman-behovs-inte") and ruta.find("form", attrs={"hx-post": f"/api/eht/arenden/{aid}/allvar"})
    assert "skriv det i steget Dokumentera" not in ruta.get_text()
    vag = f"/api/eht/arenden/{aid}/allvar"
    skal = "Vera har blivit kallad samma ord tre veckor i rad."
    r1 = client.post(vag, headers=cid(client), data={"allvar": "Eleven upplever sig kränkt", "skal": skal})
    assert r1.status_code == 400 and r1.headers.get("X-Fel-Falt") == "allvar"
    r2 = client.post(vag, headers=cid(client), data={"allvar": "Upprepad kränkning", "skal": " "})
    assert r2.status_code == 400 and r2.headers.get("X-Fel-Falt") == "skal"
    logga_in(client, "REVISOR")
    assert client.post(vag, headers=cid(client), data={"allvar": "Upprepad kränkning", "skal": skal}).status_code == 403
    logga_in(client, "EHT")
    assert client.post(vag, headers=cid(client), data={"allvar": "Upprepad kränkning", "skal": skal}).status_code == 200
    assert client.post(vag, headers=cid(client), data={"allvar": "Upprepad kränkning", "skal": skal}).status_code == 409
    s = _sida(client, f"/eht/arenden/{aid}")
    assert "Anmäl till huvudman" in s.find(id="eht-uppgifter").get_text()
    assert "Upprepad kränkning" in s.find(id="allvar-omprovad").get_text() and skal in s.find(id="allvar-omprovad").get_text()
    assert not s.find(id="allvar-omprova")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_krankning' AND lank = ?", (f"/eht/arenden/{aid}",)) >= 1
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE efter LIKE ? OR orsak LIKE ?", (f"%{skal}%", f"%{skal}%")) == 0
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 200
    assert json.loads(rader(db, "SELECT data FROM huvudman_anmalan WHERE arende_id = ?", (aid,)))["allvar"] == "Upprepad kränkning"
