"""Genomgången 2026-12-05 (docs/plan/2026-12-05_genomgang_fel.md): G9–G12, huvudmannens sidor.

Via HTTP (AGENTS.md T1), med rollen som inte får se namnen (T3), och på det användaren ser (T4).
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import DELTAGARE_VAG, ELEV, cid, env, rader  # noqa: E402,F401
from test_eht import byt  # noqa: E402
from test_eht_formular import INFORMERA, skicka, uppgift  # noqa: E402
from test_huvudman_ansvar import anmalt_arende, begar, html  # noqa: E402

PERSONAL_ANNAN = "Karin Kuratorsson"
PERSONAL_UTOVARE = "Ola Idrottsson"
STAFF_ALLVAR = "Kränkning av någon i personalen"


def _rektorn_svarar(client, db, aid, svar, atgarder="Samtal med eleverna. Uppföljning om två veckor."):
    byt(client, "BESLUTSFATTARE")
    r = skicka(client, aid, uppgift(db, aid, "SVAR_HUVUDMAN"), {"svar": svar, "atgarder": atgarder})
    assert r.status_code == 200, r.text[:300]
    return r


def _uppfoljning(client, rid):
    byt(client, "HUVUDMAN")
    html(client, f"/huvudman/{rid}")  # första gången kan texten vänta på tvätten
    return html(client, f"/huvudman/{rid}").select_one("#uppfoljning").get_text(" ", strip=True)


# --- G9 ------------------------------------------------------------------------------------------------------------
def test_g9_klassnamn_byts_bara_som_helt_ord(env, klagomal_ai):
    """hugo-B2: klassen "FA" i registret gjorde "knuffade" till "knuf[klass]de" i rektorns svar till styrelsen."""
    client, db = env
    byt(client, "EHT")
    r = client.post("/api/eht/personer", data={"typ": "ELEV", "namn": "Fia Faksson", "klass": "FA"}, headers=cid(client))
    assert r.status_code in (200, 303), r.text[:200]
    aid, rid = anmalt_arende(client, db)
    byt(client, "HUVUDMAN")
    assert begar(client, rid).status_code == 200
    _rektorn_svarar(client, db, aid, "Båda eleverna knuffade varandra i kön. Klassen FA har pratat om det.")
    upp = _uppfoljning(client, rid)
    assert "Båda eleverna knuffade varandra" in upp, upp
    assert "[klass]" in upp and " FA " not in upp, "klassen ska fortfarande bytas när den står som ett eget ord"


# --- G10 -----------------------------------------------------------------------------------------------------------
def _personal_med_del(client, db, aid):
    byt(client, "EHT")
    for namn in (PERSONAL_ANNAN, PERSONAL_UTOVARE):
        r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "PERSONAL", "namn": namn, "enhet": "Skolan"},
                        headers=cid(client))
        assert r.status_code == 200, r.text[:200]
    did = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ? AND namn = ?", (aid, PERSONAL_UTOVARE))
    r = client.post(f"/api/eht/arenden/{aid}/deltagare/{did}/del", data={"del_roll": "UTOVARE"}, headers=cid(client))
    assert r.status_code == 204, r.text[:200]


def _visa(client, rid):
    r = client.post(f"/api/huvudman/{rid}/visa-personal", data={"skal": "Styrelsen är arbetsgivare och behöver veta vem."},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:300]
    from bs4 import BeautifulSoup
    return BeautifulSoup(r.text, "html.parser")


def test_g10_visa_namnet_sager_personalens_del(env, klagomal_ai):
    """hugo-B1: styrelsen fick kuratorns namn utan att se att kuratorn inte var den som utsatte eleven."""
    client, db = env
    aid, rid = anmalt_arende(client, db)
    _personal_med_del(client, db, aid)
    byt(client, "HUVUDMAN")
    s = _visa(client, rid)
    rader_ = {li.select_one("strong").get_text(): li.get_text(" ", strip=True) for li in s.select("#personal-lista li")}
    assert "Utsatte en elev" in rader_[PERSONAL_UTOVARE], rader_
    assert "Utsatte" not in rader_[PERSONAL_ANNAN] and "ingen del" in rader_[PERSONAL_ANNAN].lower(), rader_
    assert ELEV not in s.get_text() and "Vaskadotter" not in s.get_text(), "elevens namn visas aldrig (R7)"


def test_g10_krankning_av_personal_utan_den_som_utsatte(env, klagomal_ai):
    """Vid kränkning av personal ska den som utsatte kunna anges: skolan ser att det fattas, styrelsen ser att skolan inte
    har angett det."""
    client, db = env
    byt(client, "EHT")
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7", "allvar": STAFF_ALLVAR},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    for roll, namn in (("ELEV", ELEV), ("PERSONAL", PERSONAL_ANNAN)):
        r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": roll, "namn": namn, "enhet": "7A"}, headers=cid(client))
        assert r.status_code == 200, r.text[:200]
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), {**INFORMERA, "allvar": STAFF_ALLVAR}).status_code == 200
    varning = html(client, f"/eht/arenden/{aid}").find(id="personal-utovare-saknas")
    assert varning and "Utsatte en elev" in varning.get_text(), "skolan ska se att den i personalen som utsatte fattas"
    byt(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 200
    rid = rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ?", (aid,))
    byt(client, "HUVUDMAN")
    s = _visa(client, rid)
    assert "inte angett vem i personalen" in s.get_text(), s.get_text()
    # När skolan anger personen försvinner varningen, och styrelsen ser vem det är.
    byt(client, "EHT")
    r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "PERSONAL", "namn": PERSONAL_UTOVARE, "enhet": "Idrott"},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    did = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ? AND namn = ?", (aid, PERSONAL_UTOVARE))
    assert client.post(f"/api/eht/arenden/{aid}/deltagare/{did}/del", data={"del_roll": "UTOVARE"},
                       headers=cid(client)).status_code == 204
    assert not html(client, f"/eht/arenden/{aid}").find(id="personal-utovare-saknas")
    byt(client, "HUVUDMAN")
    s = _visa(client, rid)
    assert "inte angett vem i personalen" not in s.get_text()
    assert any(PERSONAL_UTOVARE in li.get_text() and "Utsatte en elev" in li.get_text() for li in s.select("#personal-lista li"))


# --- G11 -----------------------------------------------------------------------------------------------------------
def test_g11_handlingen_med_namn_nas_aldrig_av_styrelsen(env, klagomal_ai):
    """bo-B2: styrelsens alias blir personens namn i handlingen. Det är beslutat (plan 2026-11-15, R3). Regeln som
    gäller: inga elev- eller vårdnadshavarnamn till HUVUDMAN. Styrelsen ser sin egen text, och når inte handlingen."""
    client, db = env
    aid, rid = anmalt_arende(client, db)
    byt(client, "HUVUDMAN")
    assert begar(client, rid, text="Hur mår Elev A nu?").status_code == 200
    hid = rader(db, "SELECT handling_id FROM huvudman_steg WHERE anmalan_id = ? AND sort = 'BEGARAN'", (rid,))
    fid = rader(db, "SELECT id FROM fil WHERE handling_id = ? ORDER BY id", (hid,))
    c = sqlite3.connect(db)
    text = c.execute("SELECT GROUP_CONCAT(extraherad_text, ' ') FROM fil WHERE handling_id = ?", (hid,)).fetchone()[0] or ""
    c.close()
    assert ELEV in text, "R3: rektorn och handlingen har namnet"
    for vag in (f"/handlingar/{hid}", f"/filer/{fid}", f"/filer/{fid}/sida/1.png", f"/klagomal/{aid}/fil/{fid}"):
        r = client.get(vag, follow_redirects=False)
        assert r.status_code != 200 and ELEV not in r.text, (vag, r.status_code)
    s = html(client, f"/huvudman/{rid}")
    assert "Hur mår Elev A nu?" in s.get_text() and ELEV not in s.get_text()


# --- G12 -----------------------------------------------------------------------------------------------------------
def test_g12_kvittot_efter_svar_till_huvudman(env, klagomal_ai):
    """bo-B4: efter Skicka svaret till huvudman sa rutan "Anmälan till huvudman är skickad"."""
    client, db = env
    aid, rid = anmalt_arende(client, db)  # rektorn har anmält; ärendet är elevhälsans
    byt(client, "HUVUDMAN")
    assert begar(client, rid).status_code == 200
    r = _rektorn_svarar(client, db, aid, "Det har slutat. Vi följer upp.")
    mal = r.headers.get("HX-Redirect", "")
    assert "klart=din-del" in mal, mal
    klar = html(client, mal).select_one("#din-del-klar").get_text(" ", strip=True)
    assert "Svaret till huvudman är skickat." in klar and "Anmälan till huvudman är skickad" not in klar, klar
