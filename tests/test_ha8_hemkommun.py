"""HA8: Frånvaro — underrätta hemkommunen (skollagen 7 kap. 22 §, plan: docs/plan/2026-11-15_huvudmannens_ansvar.md).

Hela flödet går via HTTP (T1), negativa rolltester ingår (T3) och synlig text för rektor, EHT och styrelse
kontrolleras (T4) utan personnamn för styrelsen (R7/H1).
"""
import json
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _uppgift_id(db, aid, mall):
    c = sqlite3.connect(db)
    try:
        r = c.execute("SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = ?", (aid, mall)).fetchone()
        return r[0] if r else None
    finally:
        c.close()


def test_ha8_franvaro_skapar_hemkommunsteg_som_rektorn_gor_och_styrelsen_foljer(env):
    client, db = env
    # Sätt kommun i inställningar så förifyllning testas.
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('huvudman_kommun', 'Ekerö kommun')")
    c.close()

    _byt(client, "EHT")
    r = client.post(
        "/api/arenden",
        data={"typ": "FRANVARO", "rubrik": "Frånvaro – åk 7"},
        headers=cid(client),
    )
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    assert client.post(
        f"/api/arenden/{aid}/deltagare",
        data={"roll": "ELEV", "namn": "Oskar Frånvarosson", "enhet": "7A"},
        headers=cid(client),
    ).status_code == 200

    uid = _uppgift_id(db, aid, "UNDERRATTA_HEMKOMMUN")
    assert uid is not None, "FRANVARO-ärende ska få steget UNDERRATTA_HEMKOMMUN (7 kap. 22 § skollagen)"
    assert rader(db, "SELECT ansvarig FROM arende_uppgift WHERE id = ?", (uid,)) == id_for_roll(db, "BESLUTSFATTARE")

    # T3: EHT får inte spara rektorns steg.
    r_eht = client.post(
        f"/api/eht/arenden/{aid}/uppgifter/{uid}",
        data={"hemkommun": "Ekerö kommun", "datum": "2026-11-30", "satt": "E-tjänst"},
        headers=cid(client),
    )
    assert r_eht.status_code == 403

    # Rektorn anmäler frånvaron till huvudman (7 kap. 19 a §) via det riktiga formuläret.
    _byt(client, "BESLUTSFATTARE")
    anm_uid = _uppgift_id(db, aid, "ANMAL_HUVUDMAN_FRANVARO")
    r_anm = client.post(
        f"/api/eht/arenden/{aid}/uppgifter/{anm_uid}",
        data={"omfattning": "Över 20 procent", "sammanfattning": "Utredning om längre frånvaro har inletts."},
        headers=cid(client),
    )
    assert r_anm.status_code == 200, r_anm.text[:200]
    rid = rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ? AND sort = 'FRANVARO'", (aid,))
    assert rid is not None

    # Styrelsen ser på /huvudman/{rid} att hemkommunen ännu inte är underrättad.
    _byt(client, "HUVUDMAN")
    h_fore = BeautifulSoup(client.get(f"/huvudman/{rid}").text, "html.parser")
    status_fore = h_fore.find(id="hemkommun-status")
    assert status_fore is not None and "inte underrättad" in status_fore.get_text(" ", strip=True).lower()
    steg_fore = h_fore.find(id="huvudman-steg").get_text(" ", strip=True)
    assert "Underrätta hemkommunen" in steg_fore

    # T3: Huvudman och revisor får inte spara underrättelseformuläret.
    for roll in ("HUVUDMAN", "REVISOR"):
        _byt(client, roll)
        assert client.post(
            f"/api/eht/arenden/{aid}/uppgifter/{uid}",
            data={"hemkommun": "Ekerö kommun", "datum": "2026-11-30", "satt": "E-tjänst"},
            headers=cid(client),
        ).status_code in (403, 404)

    # Rektorn ser uppgiften på Idag och öppnar formuläret (hemkommun förifylld).
    _byt(client, "BESLUTSFATTARE")
    att = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    assert att is not None and "hemkommun" in att.get_text(" ", strip=True).lower()

    form_sida = BeautifulSoup(client.get(f"/eht/arenden/{aid}/uppgifter/{uid}").text, "html.parser")
    inp = form_sida.find("input", attrs={"name": "hemkommun"})
    assert inp is not None and inp.get("value") == "Ekerö kommun"

    # Saknade fält ger 400 med X-Fel-Falt.
    r_fel = client.post(
        f"/api/eht/arenden/{aid}/uppgifter/{uid}",
        data={"hemkommun": "", "datum": "2026-11-30", "satt": "E-tjänst"},
        headers=cid(client),
    )
    assert r_fel.status_code == 400 and r_fel.headers.get("X-Fel-Falt") == "hemkommun"

    # Rektorn sparar underrättelsen (utan att behöva vänta på UTRED_FRANVARO: 7 kap. 22 § säger "snarast").
    r_ok = client.post(
        f"/api/eht/arenden/{aid}/uppgifter/{uid}",
        data={
            "hemkommun": "Upplands-Bro kommun",
            "datum": "2026-11-30",
            "satt": "Rekommenderat brev",
            "referens": "Dnr UBN-2026-99",
            "anteckning": "Underrättelse om inledd frånvaroutredning skickad enligt 7 kap. 22 §.",
        },
        headers=cid(client),
    )
    assert r_ok.status_code == 200, r_ok.text[:200]
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE id = ?", (uid,)) is not None

    # En handling har sparats i ärendet med elevärendets sekretessgolv (OSL 23:2 st.2).
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    h = c.execute(
        "SELECT beskrivning, sekretess_lagrum FROM handling WHERE arende_id = ? AND beskrivning LIKE '%hemkommun%'",
        (aid,),
    ).fetchone()
    c.close()
    assert h is not None, "Underrättelsen ska sparas som en handling i ärendet"
    assert "OSL 23:2 st.2" in json.loads(h["sekretess_lagrum"] or "[]")

    # Styrelsen ser nu att hemkommunen är underrättad — utan elevens namn eller fritext/kommun.
    _byt(client, "HUVUDMAN")
    h_sida = client.get(f"/huvudman/{rid}").text
    h_efter = BeautifulSoup(h_sida, "html.parser")
    status_efter = h_efter.find(id="hemkommun-status").get_text(" ", strip=True)
    assert "underrättad" in status_efter.lower() and "inte underrättad" not in status_efter.lower(), status_efter
    assert "Oskar" not in h_sida and "Frånvarosson" not in h_sida and "Upplands-Bro" not in h_sida and "UBN-2026-99" not in h_sida


def test_ha8_forskola_franvaro_far_inte_hemkommunsteg(env):
    """7 kap. 22 § skollagen gäller bara skolpliktig elev, inte barn i förskolan."""
    client, db = env
    _byt(client, "EHT")
    # Lägg till ett förskolebarn via den riktiga vägen (/api/eht/personer) och skapa ärendet för barnet.
    rp = client.post(
        "/api/eht/personer",
        data={"typ": "ELEV", "namn": "Lille Förskolebarn", "klass": "Avdelning Solen", "enhet": "Förskolan"},
        headers=cid(client),
    )
    assert rp.status_code in (200, 204), rp.text[:200]
    pid = rader(db, "SELECT id FROM person WHERE namn = 'Lille Förskolebarn' ORDER BY id DESC LIMIT 1", ())
    r = client.post(
        "/api/arenden",
        data={"typ": "FRANVARO", "rubrik": "Frånvaro – förskolan", "person_id": str(pid)},
        headers=cid(client),
    )
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    assert _uppgift_id(db, aid, "UNDERRATTA_HEMKOMMUN") is None
