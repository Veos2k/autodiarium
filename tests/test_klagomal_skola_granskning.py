"""Klagomål till skolan efter granskningen 2026-11-18 (docs/plan/2026-11-16_styrelsens_sidor.md, K9, K10, K12).

Byte av typ, loggen, rektorns Väntar på dig och avslutet. Via HTTP (AGENTS.md T1), med rollen som inte ska se eller göra
något (T3), och det användaren ser (T4)."""
import json
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("klagomal_ai")

BEKRAFTA = "Bekräfta till den som klagade"
SVARA = "Utred klagomålet och svara den som klagade"


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _q(db, sql, args=()):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(sql, args)]
    finally:
        c.close()


def _skapa(client, typ="KLAGOMAL_SKOLA", omrade="MALTIDER", rubrik="Klagomål på maten i matsalen"):
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": typ, "omrade": omrade}, headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["id"], r.json()["arende_nr"]


def _byt_typ(client, aid, typ, rubrik="Klagomål på maten i matsalen", omrade="MALTIDER"):
    return client.post(f"/api/arenden/{aid}/uppgifter", data={"rubrik": rubrik, "typ": typ, "omrade": omrade},
                       headers=_h(client))


def _rektor(db):
    return _q(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1 ORDER BY id")[0]["id"]


def _vantar(client, aid):
    """Raderna i Väntar på dig som leder till ärendet: [(länk, text)]."""
    ag = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    if ag is None:
        return []
    return [(a["href"], a.get_text(" ", strip=True)) for a in ag.find_all("a", href=True)
            if a["href"].split("#")[0] == f"/arenden/{aid}"]


def test_lyft_till_huvudmannen_tar_bort_rektorns_uppgifter(env):
    """F1, K10: lyfter rektorn klagomålet till huvudmannen, tar styrelsens process över. Rektorns två uppgifter tas bort
    (med en rad i loggen var), och rektorn är inte längre ansvarig. Rektorns Väntar på dig visar inte klagomålet."""
    client, db = env
    logga_in(client, "ADMIN")
    aid, nr = _skapa(client, omrade="UNDERVISNING", rubrik="Klagomål på undervisningen i matematik")
    _byt(client, "BESLUTSFATTARE")
    assert _vantar(client, aid)
    uids = [str(u["id"]) for u in _q(db, "SELECT id FROM arende_uppgift WHERE arende_id = ?", (aid,))]
    assert len(uids) == 2
    r = _byt_typ(client, aid, "KLAGOMAL", rubrik="Klagomål på undervisningen i matematik", omrade="UNDERVISNING")
    assert r.status_code == 200, r.text
    assert _q(db, "SELECT mall FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL", (aid,)) == []
    assert _q(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,))[0]["tilldelad_id"] is None
    bort = _q(db, "SELECT fore, orsak FROM audit_logg WHERE atgard = 'DELETE' AND tabell = 'arende_uppgift' "
                  "AND rad_id IN (?, ?)", tuple(uids))
    assert sorted(json.loads(b["fore"])["mall"] for b in bort) == ["SKOLA_BEKRAFTA", "SKOLA_SVARA"], bort
    assert all(b["orsak"] for b in bort)
    agare = [json.loads(x["efter"]) for x in _q(db, "SELECT efter FROM audit_logg WHERE tabell = 'arende' AND rad_id = ? "
                                                  "AND atgard = 'UPDATE' AND efter LIKE '%tilldelad_id%'", (str(aid),))]
    assert agare[-1] == {"tilldelad_id": None}, agare
    text = " ".join(t for _l, t in _vantar(client, aid))
    assert BEKRAFTA not in text and SVARA not in text and nr not in text, text
    _byt(client, "HUVUDMAN")
    assert client.get(f"/klagomal/{aid}").status_code == 200


def test_byte_till_skolan_tar_bort_styrelsens_notis_och_tillbaka_ger_ny(env):
    """F1, K10: ett klagomål till huvudmannen som inte har börjat byter till skolan. Styrelsens notis om det nya
    klagomålet räknas som läst (länken ger 404 för styrelsen). Byts det tillbaka får styrelsen en ny notis."""
    client, db = env
    logga_in(client, "ADMIN")
    aid, nr = _skapa(client, typ="KLAGOMAL", omrade="LOKALER", rubrik="Klagomål på lokalerna i skolan")
    lank = f"/klagomal/{aid}"
    assert _q(db, "SELECT COUNT(*) n FROM notis WHERE skal = 'klagomal_nytt' AND lank = ? AND lest = 0", (lank,))[0]["n"] >= 1
    r = _byt_typ(client, aid, "KLAGOMAL_SKOLA", rubrik="Klagomål på lokalerna i skolan", omrade="LOKALER")
    assert r.status_code == 200, r.text
    assert _q(db, "SELECT COUNT(*) n FROM notis WHERE skal = 'klagomal_nytt' AND lank = ? AND lest = 0", (lank,))[0]["n"] == 0
    _byt(client, "HUVUDMAN")
    assert client.get(lank).status_code == 404
    assert nr not in client.get("/huvudman").text
    # Rektorn har nu klagomålet, med uppgiften.
    _byt(client, "BESLUTSFATTARE")
    assert BEKRAFTA in " ".join(t for _l, t in _vantar(client, aid))
    # Tillbaka till huvudmannen: styrelsen får veta det igen, och rektorns uppgifter går bort.
    r = _byt_typ(client, aid, "KLAGOMAL", rubrik="Klagomål på lokalerna i skolan", omrade="LOKALER")
    assert r.status_code == 200, r.text
    assert _q(db, "SELECT COUNT(*) n FROM notis WHERE skal = 'klagomal_nytt' AND lank = ? AND lest = 0", (lank,))[0]["n"] >= 1
    assert _q(db, "SELECT COUNT(*) n FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL", (aid,))[0]["n"] == 0
    _byt(client, "HUVUDMAN")
    assert client.get(lank).status_code == 200


def test_agaren_och_omradet_star_i_loggen(env):
    """F2: att rektorn blir ansvarig är en ändring och står i loggen, och området står i raden när ärendet skapas.
    Inga namn i loggen, bara id."""
    client, db = env
    logga_in(client, "ADMIN")
    aid, _nr = _skapa(client)
    rektor = _rektor(db)
    skapad = _q(db, "SELECT efter FROM audit_logg WHERE atgard = 'CREATE' AND tabell = 'arende' AND rad_id = ?", (str(aid),))
    assert json.loads(skapad[0]["efter"])["omrade"] == "MALTIDER", skapad
    agare = _q(db, "SELECT fore, efter, kanal FROM audit_logg WHERE atgard = 'UPDATE' AND tabell = 'arende' AND rad_id = ? "
                   "AND efter LIKE '%tilldelad_id%'", (str(aid),))
    assert [(json.loads(x["fore"]), json.loads(x["efter"]), x["kanal"]) for x in agare] == [
        ({"tilldelad_id": None}, {"tilldelad_id": rektor}, "klagomal_skola")], agare
    # Samma sak när ett klagomål till huvudmannen byter till skolan.
    kid, _ = _skapa(client, typ="KLAGOMAL", omrade="LOKALER", rubrik="Klagomål på lokalerna i skolan")
    assert _byt_typ(client, kid, "KLAGOMAL_SKOLA", rubrik="Klagomål på lokalerna i skolan", omrade="LOKALER").status_code == 200
    agare = _q(db, "SELECT efter FROM audit_logg WHERE atgard = 'UPDATE' AND tabell = 'arende' AND rad_id = ? "
                   "AND kanal = 'klagomal_skola'", (str(kid),))
    assert [json.loads(x["efter"]) for x in agare] == [{"tilldelad_id": rektor}], agare
    namn = [r["namn"] for r in _q(db, "SELECT namn FROM anvandare WHERE id = ?", (rektor,))]
    rader = " ".join(r["efter"] or "" for r in _q(db, "SELECT efter FROM audit_logg WHERE rad_id IN (?, ?)", (str(aid), str(kid))))
    assert namn and namn[0] not in rader


def test_rektorn_ser_klagomalet_en_gang(env):
    """F3: ett klagomål till skolan står en gång i rektorns Väntar på dig: som nästa uppgift, inte också som ärendet.
    När uppgiften är gjord står nästa uppgift där. Registratorn, som inte är ansvarig, ser det inte där (T3)."""
    client, db = env
    logga_in(client, "ADMIN")
    aid, _nr = _skapa(client)
    assert _vantar(client, aid) == []
    _byt(client, "BESLUTSFATTARE")
    rader = _vantar(client, aid)
    assert len(rader) == 1, rader
    # Länken går till rutan Gör det här nu, överst (användaren 2026-12-22, NS1), inte till listan längre ner.
    assert BEKRAFTA in rader[0][1] and rader[0][0] == f"/arenden/{aid}#gor-nu", rader
    uid = _q(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'SKOLA_BEKRAFTA'", (aid,))[0]["id"]
    assert client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=_h(client)).status_code == 200
    rader = _vantar(client, aid)
    assert len(rader) == 1 and SVARA in rader[0][1], rader


def test_avsluta_med_uppgifter_som_inte_ar_gjorda_ger_409(env):
    """F4, K12: ett klagomål till skolan avslutas inte medan rektorns uppgifter är öppna. När båda är gjorda går det."""
    client, db = env
    logga_in(client, "ADMIN")
    aid, _nr = _skapa(client)
    for roll in ("ADMIN", "BESLUTSFATTARE"):
        _byt(client, roll)
        r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Utrett och besvarat."}, headers=_h(client))
        assert r.status_code == 409, (roll, r.status_code, r.text)
        assert "uppgifter som inte är gjorda" in r.json()["detail"]
    assert _q(db, "SELECT status FROM arende WHERE id = ?", (aid,))[0]["status"] == "OPPEN"
    for u in _q(db, "SELECT id FROM arende_uppgift WHERE arende_id = ?", (aid,)):
        assert client.post(f"/api/arenden/{aid}/uppgift/{u['id']}/klar", headers=_h(client)).status_code == 200
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Utrett och besvarat."}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert _q(db, "SELECT status FROM arende WHERE id = ?", (aid,))[0]["status"] == "AVSLUTAD"


def test_byte_till_ett_vanligt_arende_tar_bort_omradet_och_uppgifterna(env):
    """F10, F1: ett klagomål till skolan som byter till ett vanligt ärende har inget område kvar och inga öppna
    uppgifter från K9. Ändringen står i loggen."""
    client, db = env
    logga_in(client, "ADMIN")
    aid, _nr = _skapa(client)
    r = _byt_typ(client, aid, "ARENDE")
    assert r.status_code == 200, r.text
    assert "omrade" in r.json()["andrade_falt"]
    assert _q(db, "SELECT omrade FROM arende WHERE id = ?", (aid,))[0]["omrade"] is None
    assert _q(db, "SELECT COUNT(*) n FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL", (aid,))[0]["n"] == 0
    rad = _q(db, "SELECT fore, efter FROM audit_logg WHERE tabell = 'arende' AND rad_id = ? AND kanal = 'arende_andra'",
             (str(aid),))[-1]
    assert json.loads(rad["fore"]) == {"typ": "KLAGOMAL_SKOLA", "omrade": "MALTIDER"}
    assert json.loads(rad["efter"]) == {"typ": "ARENDE", "omrade": None}
