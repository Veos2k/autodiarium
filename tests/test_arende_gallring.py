"""Ärendet har ingen egen process: bevarandetiden kommer från handlingarna (minst 7 år), ärendet kan tas bort med
handlingarna kvar (ej begäran, T3 rollspärr), via sidorna (T1), i e-arkivet och i ärendesök."""
import glob
import os
import sqlite3
import sys

import pymupdf as fitz
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _nytt_arende(client, rubrik="Klagomål på verksamheten", typ="KLAGOMAL"):
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": typ}, headers=_h(client))
    assert r.status_code == 200 and r.headers["HX-Redirect"].endswith("#uppgifter"), r.text
    return r.json()["id"]


def _pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def _ny_handling(client, aid, text="Protokoll ledningsgruppen"):
    r = client.post("/api/skapa/filer", data={"riktning": "UPPRATTAD", "arende_id": str(aid)},
                    files=[("filer", ("p.pdf", _pdf(text), "application/pdf"))], headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["nya"][0]


def _klassa(client, hid, process, typ=""):
    r = client.post(f"/api/handlingar/{hid}?godkann=1", headers=_h(client), follow_redirects=False,
                    data={"beskrivning": "Protokoll – ledningsgruppen", "riktning": "UPPRATTAD", "allman_status": "ALLMAN",
                          "process_kod": process, "handlingstyp": typ, "kanal": "EGEN", "datum": "2026-09-01T10:00"})
    assert r.status_code == 200, r.text


def _bevaras(client, aid):
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    cell = s.select_one("#a-bevaras")
    for d in cell.select("details"):
        d.decompose()
    return cell.get_text(" ", strip=True)


def _sju_ar(db, aid):
    oppnad = sqlite3.connect(db).execute("SELECT oppnad_at FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    return f"{int(oppnad[:4]) + 7}{oppnad[4:10]}"


def test_tomt_arende_bevaras_tider_borttagning_begaran_och_roller(env):
    """Tomt ärende (struktur + 7 år, inget processval), längsta handlingstid, ta bort ärende med handlingar kvar, spärr för begäran & roll (T3)."""
    from diarium.db import connect
    from diarium.service import arende_gallringstid
    client, db = env
    logga_in(client, "ADMIN")

    aid = _nytt_arende(client)
    r2 = client.post("/api/arenden", data={"rubrik": "Ännu ett klagomål", "typ": "KLAGOMAL"}, headers=_h(client))
    assert "klart=ny-arende-tom" in r2.headers["HX-Redirect"]
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    cell = s.select_one("#a-bevaras")
    assert cell and cell.select_one("details.hjalp .hjalp-text") and "7 år" in cell.select_one("details.hjalp .hjalp-text").get_text(" ", strip=True)
    assert not cell.find_all("small", recursive=False) and "Bevaras till" in [d.get_text(strip=True) for d in s.select("dl.uppgifter dt")]
    assert s.select_one("#a-process") is None

    # Längsta handlingstiden vinner.
    c = sqlite3.connect(db)
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, arende_id, process_kod, bevaras_till) "
              "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Klagomålet', ?, '7.1', '2030-03-01')", (aid,))
    hid_k = c.execute("SELECT MAX(id) FROM handling").fetchone()[0]
    lopnr = c.execute("SELECT lopnr FROM handling WHERE id = ?", (hid_k,)).fetchone()[0]
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, arende_id, process_kod, bevaras_till) "
              "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Läkarutlåtande', ?, '3.3', '2037-03-01')", (aid,))
    c.commit()
    cc = connect(db)
    assert arende_gallringstid(cc, aid) == ("2037-03-01", "handlingar")
    cc.close()
    assert "2037-03-01" in BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one("#a-bevaras").get_text()

    # Begäran kan aldrig tas bort; BESLUTSFATTARE får 403 (T3).
    bid = c.execute("SELECT id FROM arende WHERE typ IN ('BEGARAN_TF', 'BEGARAN_GDPR') LIMIT 1").fetchone()[0]
    assert client.post(f"/api/arenden/{bid}/ta-bort", headers=_h(client)).status_code == 409
    assert c.execute("SELECT COUNT(*) FROM arende WHERE id = ?", (bid,)).fetchone()[0] == 1
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/arenden/{aid}/ta-bort", headers=_h(client)).status_code == 403

    # Registratorn tar bort ärendet -> handlingen ligger kvar med sitt diarienummer; borttagningen loggas.
    logga_in(client, "ADMIN")
    knapp = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one(f'button[hx-post="/api/arenden/{aid}/ta-bort"]')
    assert knapp and "ligger kvar i diariet" in knapp["hx-confirm"]
    assert client.post(f"/api/arenden/{aid}/ta-bort", headers=_h(client)).status_code == 200
    assert c.execute("SELECT COUNT(*) FROM arende WHERE id = ?", (aid,)).fetchone()[0] == 0
    rad = c.execute("SELECT arende_id, lopnr FROM handling WHERE id = ?", (hid_k,)).fetchone()
    assert rad[0] is None and rad[1] == lopnr
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende' AND rad_id = ? AND atgard = 'DELETE'", (str(aid),)).fetchone()[0] == 1
    c.close()


def test_tid_genom_sidorna_flytt_begaran_och_sok_arenden(env):
    """Genom sidorna (T1): 7 år -> 10 år -> kortare handling -> för alltid -> flytt ur ärende; begäran ärver ej tid; /sok?visa=arenden."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, rubrik="Ledningsgruppens protokoll", typ="ARENDE")
    assert _bevaras(client, aid) == _sju_ar(db, aid)
    hid = _ny_handling(client, aid)
    _klassa(client, hid, "3.1", "Individuell utvecklingsplan (IUP) med omdömen")
    assert _bevaras(client, aid) == "2036-09-01"

    # /sok?visa=arenden visar och filtrerar på handlingarnas processer.
    nr = sqlite3.connect(db).execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    s_sok = BeautifulSoup(client.get("/sok?visa=arenden&process=3.1").text, "html.parser")
    rad = [tr for tr in s_sok.select("table.arenden tbody tr") if tr.select_one(".nrcell") and nr in tr.select_one(".nrcell").get_text()]
    assert rad and "3.1" in rad[0].select_one(".processcell").get_text()
    assert nr not in BeautifulSoup(client.get("/sok?visa=arenden&process=7.7").text, "html.parser").select_one("#resultat").get_text()

    _klassa(client, hid, "9.9", "Korrespondens av tillfällig betydelse")
    assert _bevaras(client, aid) == _sju_ar(db, aid)
    _klassa(client, hid, "9.9")
    assert _bevaras(client, aid) == "för alltid"
    assert sqlite3.connect(db).execute("SELECT bevaras_till FROM arende WHERE id = ?", (aid,)).fetchone()[0] is None

    # Begäran som pekar på handlingen ärver INTE "för alltid".
    r_b = client.post("/api/begaran", data={"text": "Jag vill ha protokollet.", "kanal": "TELEFON", "typ": "TF", "handling_ids": str(hid)},
                      headers=_h(client), follow_redirects=False)
    assert r_b.status_code in (200, 303)
    c = sqlite3.connect(db)
    bid, b_aid = c.execute("SELECT id, arende_id FROM begaran ORDER BY id DESC LIMIT 1").fetchone()
    assert c.execute("SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = ? AND handling_id = ?", (bid, hid)).fetchone()[0] == 1
    c.close()
    assert _bevaras(client, b_aid) == _sju_ar(db, b_aid)

    # Flyttas handlingen ur ärendet återgår ärendet till 7 år.
    assert client.post(f"/api/arenden/{aid}/ta-bort-handling", data={"handling_id": str(hid)}, headers=_h(client)).status_code == 200
    assert _bevaras(client, aid) == _sju_ar(db, aid)


def test_golv_fran_sparad_process_och_arkivpaketets_tid(env, tmp_path):
    """Ärende med äldre process_kod håller den som golv; e-arkivpaketet skriver samma bevaras_till som ärendesidan."""
    from diarium.db import connect
    from diarium.earkiv import skapa_sip
    from diarium.service import arende_bevaras_till, arende_gallringstid
    client, db = env
    logga_in(client, "ADMIN")

    # 1. Golv från äldre process_kod.
    aid_g = _nytt_arende(client, rubrik="Betyg och omdömen", typ="ARENDE")
    with sqlite3.connect(db) as c_sql:
        c_sql.execute("UPDATE arende SET process_kod = '3.3' WHERE id = ?", (aid_g,))
    cc = connect(db)
    oppnad = cc.execute("SELECT oppnad_at FROM arende WHERE id = ?", (aid_g,)).fetchone()[0]
    golv = arende_bevaras_till(cc, "3.3", oppnad)
    assert arende_gallringstid(cc, aid_g) == (golv, "golv")
    cc.close()
    assert _bevaras(client, aid_g) == (golv or "för alltid")
    hid_k = _ny_handling(client, aid_g)
    _klassa(client, hid_k, "9.9", "Korrespondens av tillfällig betydelse")
    assert _bevaras(client, aid_g) == (golv or "för alltid")

    # 2. E-arkivpaketet har samma bevaras_till som ärendesidan.
    aid = _nytt_arende(client, rubrik="Ledningsgruppens protokoll", typ="ARENDE")
    hid = _ny_handling(client, aid)
    _klassa(client, hid, "3.1", "Individuell utvecklingsplan (IUP) med omdömen")
    assert _bevaras(client, aid) == "2036-09-01"
    ut = skapa_sip(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut"), pdfa=False)
    erms = "".join(open(f, encoding="utf-8").read() for f in glob.glob(str(tmp_path / "ut" / "**" / "*.xml"), recursive=True))
    i = erms.find(f'autodiarium:arende:{aid}"')
    assert i > 0 and "2036-09-01" in erms[i:i + 3000], ut
