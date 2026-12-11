"""K13 och K14 (docs/plan/2026-11-16_styrelsens_sidor.md, granskningen 2026-11-18, F5 och F4).

K13: klassnamn ur skolregistret (person.klass, till exempel "Förskola Ekorren") byts mot [klass] i all anonymisering:
klagomålets rubrik på styrelsens Idag och Sök, och det anonymiserade elevärendet. Via HTTP (T1), med rollen som ska se
originalet (T3), och det användaren ser (T4). AI-stödet är falskt och hittar inget: bara kodens tvätt står mellan
klassnamnet och styrelsen.

K14: "Klart inom tidsfristen" räknar bara uppgifter i öppna ärenden och gjorda uppgifter."""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import DELTAGARE_VAG  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401
from conftest import godkann_anonym  # noqa: E402

pytestmark = pytest.mark.usefixtures("klagomal_ai")
KLASS = "Förskola Ekorren"


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _main(client, vag, params=None):
    r = client.get(vag, params=params)
    assert r.status_code == 200, (vag, r.status_code)
    return BeautifulSoup(r.text, "html.parser").select_one("main")


def _registret(db):
    c = sqlite3.connect(db)
    try:
        klasser = {r[0] for r in c.execute("SELECT DISTINCT klass FROM person WHERE klass IS NOT NULL")}
        elev = c.execute("SELECT namn FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND klass = ? ORDER BY id",
                         (KLASS,)).fetchone()[0]
        vh = c.execute("SELECT namn FROM person WHERE typ = 'VARDNADSHAVARE' AND aktiv = 1 ORDER BY id").fetchone()[0]
    finally:
        c.close()
    assert KLASS in klasser, "klassen finns i skolregistret"
    return elev, vh


def test_k13_klassnamn_ur_registret_syns_inte_for_styrelsen_i_klagomalets_rubrik(env):
    client, db = env
    elev, vh = _registret(db)
    logga_in(client, "ADMIN")
    rubrik = f"Klagomål från {vh} om {elev} i {KLASS}"
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": "KLAGOMAL", "omrade": "BEMOTANDE"}, headers=_h(client))
    assert r.status_code == 200, r.text
    kid = r.json()["id"]
    for roll, n in (("ELEV", elev), ("VARDNADSHAVARE", vh)):
        assert client.post(DELTAGARE_VAG.format(aid=kid), data={"roll": roll, "namn": n},
                           headers=_h(client)).status_code == 200
    # Registratorn ser originalet (regel H9): tvätten gäller bara det styrelsen ser.
    assert rubrik in _main(client, f"/arenden/{kid}").get_text(" ")
    _byt(client, "HUVUDMAN")
    for vag, params in (("/huvudman", None), ("/huvudman/sok", None), (f"/klagomal/{kid}", None)):
        main = _main(client, vag, params)
        assert main.select_one(f'a[href="/klagomal/{kid}"]') or vag.startswith("/klagomal/"), vag
        text = main.get_text(" ")
        assert KLASS not in text and "Ekorren" not in text, (vag, text[:600])
    rad = next(tr for tr in _main(client, "/huvudman/sok").select("#sok-traffar tbody tr")
               if tr.find("a", href=f"/klagomal/{kid}"))
    # Ändrat medvetet (genomgång 2026-12-05, G29): "[klass]" i en rubrik visas som "klass dold".
    assert "klass dold" in rad.get_text(" "), rad.get_text(" ")
    # Att söka på klassnamnet ger ingen träff.
    s = _main(client, "/huvudman/sok", {"q": KLASS})
    assert not s.select(f'#sok-traffar a[href="/klagomal/{kid}"]'), s.get_text(" ")[:600]


AVSLUT = f"Eleven i {KLASS} fick stöd. Samtal med vårdnadshavaren. Klart."


def test_k13_klassnamn_ur_registret_syns_inte_i_det_anonymiserade_elevarendet(env):
    from test_elevarende_p0 import cid, rader
    client, db = env
    _registret(db)
    logga_in(client, "EHT")
    r = client.post("/api/arenden", data={"typ": "ELEVHALSA", "rubrik": f"Elevärende, {KLASS}"}, headers=cid(client))
    aid = r.json()["id"]
    assert client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": "Vera Vaskadotter"},
                       headers=cid(client)).status_code == 200
    # Innan ärendet är anonymiserat: listan för huvudmannen och revisorn visar bara den tvättade rubriken.
    for roll in ("REVISOR", "HUVUDMAN"):
        _byt(client, roll)
        rad = _main(client, "/elevarenden").select_one("#ovriga-lista tbody tr")
        # Ändrat medvetet (genomgång 2026-12-05, G29): "[klass]" i en rubrik visas som "klass dold".
        assert "klass dold" in rad.get_text(" ") and "Ekorren" not in rad.get_text(" "), (roll, rad.get_text(" "))
    _byt(client, "EHT")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": AVSLUT}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    assert rader(db, "SELECT anonymiserad_at FROM arende WHERE id = ?", (aid,)), "AI-stödet svarade: kopian finns"
    # Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 34): kopian syns först när rektorn har godkänt den.
    godkann_anonym(db, aid)
    for roll in ("REVISOR", "HUVUDMAN"):
        _byt(client, roll)
        assert _main(client, "/elevarenden").select_one(f'#anonyma-lista a[href="/elevarenden/{aid}"]'), roll
        text = _main(client, f"/elevarenden/{aid}").get_text(" ")
        assert "Ekorren" not in text and "Vera" not in text, (roll, text[:600])
        assert "Eleven i [klass] fick stöd" in text, (roll, text[:600])


def _tidrad(s, rubrik):
    """[klart i tid, klart för sent, försenat, pågår] för raden i "Klart inom tidsfristen" om klagomål. Raden finns inte
    när inget räknas."""
    for tr in s.select("#klagomal-tid tbody tr"):
        if tr.th.get_text(strip=True) == rubrik:
            return [int(td.get_text(strip=True)) for td in tr.find_all("td")[:4]]
    return [0, 0, 0, 0]


BEKRAFTAT, SVARAT = "Klagomål till skolan: bekräftat", "Klagomål till skolan: utrett och besvarat"


def test_k14_oppen_uppgift_i_avslutat_klagomal_till_skolan_raknas_inte(env):
    """Ett klagomål till skolan som avslutades med en uppgift kvar (före K12 gick det). Route-vägen ger nu 409, så
    tillståndet görs med service.arende_avsluta, samma funktion som /api/arenden/{id}/avsluta anropade då (regel T1:
    det är ett läge som en användare kunde nå). Allt annat går via sidorna."""
    from diarium import db as dbm
    from diarium import service
    client, db = env
    logga_in(client, "HUVUDMAN")
    fore = BeautifulSoup(client.get("/huvudman/statistik").text, "html.parser")
    b0, s0 = _tidrad(fore, BEKRAFTAT), _tidrad(fore, SVARAT)
    _byt(client, "ADMIN")
    ids = []
    for rubrik in ("Klagomål på maten", "Klagomål på skolskjutsen"):
        r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": "KLAGOMAL_SKOLA", "omrade": "MALTIDER"},
                        headers=_h(client))
        assert r.status_code == 200, r.text
        ids.append(r.json()["id"])
    avslutat, oppet = ids
    c = sqlite3.connect(db)
    uppg = {m: i for i, m in c.execute("SELECT id, mall FROM arende_uppgift WHERE arende_id = ?", (avslutat,))}
    c.close()
    assert set(uppg) == {"SKOLA_BEKRAFTA", "SKOLA_SVARA"}, uppg
    _byt(client, "BESLUTSFATTARE")
    r = client.post(f"/api/arenden/{avslutat}/uppgift/{uppg['SKOLA_BEKRAFTA']}/klar", headers=_h(client))
    assert r.status_code == 200, r.text
    r = client.post(f"/api/arenden/{avslutat}/avsluta", data={}, headers=_h(client))
    assert r.status_code == 409, "K12: route-vägen avslutar inte med en uppgift kvar"
    conn = dbm.connect(db)
    try:
        service.arende_avsluta(conn, avslutat, None, aktor=("ANVANDARE", "1"))
        conn.commit()
    finally:
        conn.close()
    _byt(client, "HUVUDMAN")
    s = BeautifulSoup(client.get("/huvudman/statistik").text, "html.parser")
    # Bekräftat: den gjorda uppgiften i det avslutade ärendet räknas (klart i tid), den öppna i det öppna pågår.
    assert _tidrad(s, BEKRAFTAT) == [b0[0] + 1, b0[1], b0[2], b0[3] + 1], (b0, _tidrad(s, BEKRAFTAT))
    # Besvarat: bara det öppna ärendets uppgift pågår. Den öppna uppgiften i det avslutade ärendet räknas inte.
    assert _tidrad(s, SVARAT) == [s0[0], s0[1], s0[2], s0[3] + 1], (s0, _tidrad(s, SVARAT))
    # Inga sparade uppgifter skrivs om.
    c = sqlite3.connect(db)
    assert c.execute("SELECT klar_at FROM arende_uppgift WHERE id = ?", (uppg["SKOLA_SVARA"],)).fetchone()[0] is None
    assert c.execute("SELECT status FROM arende WHERE id = ?", (avslutat,)).fetchone()[0] == "AVSLUTAD"
    c.close()
    # T3: revisorn ser inte styrelsens statistik.
    _byt(client, "REVISOR")
    assert client.get("/huvudman/statistik").status_code == 403


def test_k13_klass_i_styrelsens_text_blir_inte_ett_klassnamn_for_skolan(env):
    """Styrelsens begäran till rektorn: alias blir namn (H9), men [klass] står kvar. Förut gjordes varje märke utom
    [namn] om till ett namn, och [klass] blev då ett klassnamn ur registret (fel klass). Via HTTP (T1), rektorn ser
    texten (T4), och styrelsen ser inget klassnamn (T3)."""
    from test_eht_formular import uppgift
    from test_huvudman_ansvar import anmalt_arende, begar
    client, db = env
    aid, rid = anmalt_arende(client, db)
    _byt(client, "HUVUDMAN")
    r = begar(client, rid, text="Hur mår Elev A i [klass] nu?")
    assert r.status_code == 200, r.text[:300]
    uid = uppgift(db, aid, "SVAR_HUVUDMAN")
    c = sqlite3.connect(db)
    klasser = [k for (k,) in c.execute("SELECT DISTINCT klass FROM person WHERE klass IS NOT NULL")]
    c.close()
    assert KLASS in klasser
    _byt(client, "BESLUTSFATTARE")
    fraga = _main(client, f"/eht/arenden/{aid}/uppgifter/{uid}").select_one("#huvudmannens-fraga").get_text(" ", strip=True)
    assert "i [klass] nu?" in fraga, fraga
    for k in klasser:
        assert f"i {k} nu?" not in fraga, (k, fraga)


def test_k13_en_tvatt_fran_fore_k13_doljs_inte_och_klassen_byts_utan_ai(env, monkeypatch):
    """En tvätt sparad före K13 kan ha kvar ett klassnamn. Den ska inte vänta på AI-stödet (styrelsen såg då "Texten
    kontrolleras" tills AI-stödet hann): klassnamnet byts när texten visas (granskningen 2026-11-18)."""
    from diarium import klagomal
    from diarium.db import connect
    client, db = env
    elev, vh = _registret(db)
    logga_in(client, "ADMIN")
    rubrik = f"Klagomål om bemötandet i {KLASS}"
    kid = client.post("/api/arenden", data={"rubrik": rubrik, "typ": "KLAGOMAL", "omrade": "BEMOTANDE"},
                      headers=_h(client)).json()["id"]
    # Tvätten före K13 hade kvar klassnamnet. Raden skrivs som anonymisera() skrev den då (samma nyckel och summa):
    # det läget finns i varje databas från före K13, och ingen sida kan skapa det nu (regel T1, förklarat).
    import json as _json
    c = connect(db)
    c.row_factory = sqlite3.Row
    from diarium import eht_anonym
    klagomal.oppna(c, kid, aktor=("SYSTEM", None))
    _k, ks = klagomal._karta(c, kid)
    # Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 39): registratorn har godkänt texten ("g"). Utan det
    # visas den inte alls för styrelsen.
    kopia = {n: {"h": klagomal._summa(text, ks), "t": text, "g": 1} for n, _e, text in klagomal._kallor(c, kid)}
    with c:
        c.execute("UPDATE klagomal SET anonym = ? WHERE arende_id = ?", (_json.dumps(kopia, ensure_ascii=False), kid))
    assert KLASS in c.execute("SELECT anonym FROM klagomal WHERE arende_id = ?", (kid,)).fetchone()[0]

    async def ingen_ai(*a, **k):
        return None
    monkeypatch.setattr(eht_anonym, "tvatta_texter", ingen_ai)   # AI-stödet svarar inte
    ut, vantar = klagomal.tvattad(c, kid)
    c.close()
    assert not vantar and all(v and KLASS not in v for v in ut.values()), ut
    _byt(client, "HUVUDMAN")
    text = _main(client, f"/klagomal/{kid}").get_text(" ")
    assert KLASS not in text and "kontrolleras" not in text, text[:600]
    rad = next(tr for tr in _main(client, "/huvudman/sok").select("#sok-traffar tbody tr")
               if tr.find("a", href=f"/klagomal/{kid}"))
    # Ändrat medvetet (genomgång 2026-12-05, G29): "[klass]" i en rubrik visas som "klass dold".
    assert "Klagomål om bemötandet i klass dold" in rad.get_text(" "), rad.get_text(" ")


def test_k13_ett_anonymiserat_elevarende_fran_fore_k13_visar_inte_klassnamnet(env):
    """En kopia sparad före K13 kan ha kvar ett klassnamn. Den skrivs inte om; klassnamnet byts när den visas."""
    import json as _json
    from test_elevarende_p0 import cid
    client, db = env
    _registret(db)
    logga_in(client, "EHT")
    aid = client.post("/api/arenden", data={"typ": "ELEVHALSA", "rubrik": "Elevärende"}, headers=cid(client)).json()["id"]
    assert client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Samtal. Klart."},
                       headers=cid(client)).status_code == 200
    # Kopian före K13: raden ser ut som eht_anonym skrev den då, med klassnamnet kvar (regel T1: läget finns i varje
    # databas från före K13 och kan inte skapas genom sidorna nu).
    c = sqlite3.connect(db)
    kopia = _json.loads(c.execute("SELECT anonym FROM arende WHERE id = ?", (aid,)).fetchone()[0])
    kopia["rubrik"] = f"Elevärende, {KLASS}"
    with c:
        c.execute("UPDATE arende SET anonym = ? WHERE id = ?", (_json.dumps(kopia, ensure_ascii=False), aid))
    c.close()
    # Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 34): kopian syns först när rektorn har godkänt den.
    godkann_anonym(db, aid)
    for roll in ("REVISOR", "HUVUDMAN"):
        _byt(client, roll)
        for vag in ("/elevarenden", f"/elevarenden/{aid}"):
            text = _main(client, vag).get_text(" ")
            assert KLASS not in text and "Ekorren" not in text, (roll, vag, text[:400])
        # Ändrat medvetet (genomgång 2026-12-05, G29): "[klass]" i en rubrik visas som "klass dold".
        assert "Elevärende, klass dold" in _main(client, "/elevarenden").get_text(" ")
