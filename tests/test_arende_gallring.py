"""Ärendet har ingen egen process: tiden kommer från handlingarna (användaren 2026-11-10).

Ett ärende är en struktur. Den längsta bevarandetiden bland handlingarna gäller, och utan handlingar den minsta tiden,
7 år. Ärendet går att ta bort, och då ligger handlingarna kvar i diariet. Via HTTP (AGENTS.md T1), med fel roll (T3).
"""
import os
import sqlite3
import sys

import pymupdf as fitz
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _nytt_arende(client, db, rubrik="Klagomål på verksamheten", typ="KLAGOMAL"):
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": typ}, headers=_h(client))
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    assert r.headers["HX-Redirect"].endswith("#uppgifter"), r.headers["HX-Redirect"]
    return aid


def test_nytt_arende_utan_handling_sager_att_det_ar_en_struktur(env):
    """Kvittot ska inte säga att en handling ligger i ärendet när ingen gör det."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db)
    r = client.post("/api/arenden", data={"rubrik": "Ännu ett klagomål", "typ": "KLAGOMAL"}, headers=_h(client))
    assert "klart=ny-arende-tom" in r.headers["HX-Redirect"], r.headers["HX-Redirect"]
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    # Förklaringen ligger bakom ?-ikonen, inte som liten text under datumet (användaren 2026-11-10).
    cell = s.select_one("#a-bevaras")
    forklaring = cell.select_one("details.hjalp .hjalp-text")
    assert forklaring and "7 år" in forklaring.get_text(" ", strip=True), cell
    # Ingen liten förklaringstext kvar direkt i cellen.
    assert not [b for b in cell.find_all("small", recursive=False)], "förklaringen ska bara stå i ?-ikonen"
    # Rubriken står i huvudet, tillsammans med typ, status och öppnat (användaren 2026-11-10).
    rubriker = [d.get_text(strip=True) for d in s.select("dl.uppgifter dt")]
    assert "Bevaras till" in rubriker, rubriker


def test_processvalet_ar_borta_men_tiden_star_kvar(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db)
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert s.select_one("#a-process") is None, "processvalet ska borta"
    assert s.select_one("#a-bevaras"), "bevarandetiden ska stå där"


def test_tiden_kommer_fran_den_handling_som_sparas_langst(env):
    """En handling i ärendet med lång tid ska förlänga ärendets tid. (Att tiden blir kortare igen när handlingen
    lämnar ärendet prövas genom sidorna i test_handling_som_flyttas_ur_arendet_raknas_inte_langre.)"""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db)
    c = sqlite3.connect(db)
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, arende_id, process_kod, "
              "bevaras_till) VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Klagomålet', ?, "
              "'7.1', '2030-03-01')", (aid,))
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, arende_id, process_kod, "
              "bevaras_till) VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Läkarutlåtande', ?, "
              "'3.3', '2037-03-01')", (aid,))
    c.commit(); c.close()
    from diarium.db import connect
    from diarium.service import arende_gallringstid
    cc = connect(db)
    datum, kalla = arende_gallringstid(cc, aid)
    assert (datum, kalla) == ("2037-03-01", "handlingar"), (datum, kalla)
    cc.close()
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert "2037-03-01" in s.select_one("#a-bevaras").get_text(), s.select_one("#a-bevaras").get_text()


def test_arende_kan_tas_bort_och_handlingarna_ligger_kvar(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db)
    c = sqlite3.connect(db)
    c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, arende_id, process_kod, "
              "bevaras_till) VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Klagomålet', ?, "
              "'7.1', '2030-03-01')", (aid,))
    c.commit()
    hid = c.execute("SELECT MAX(id) FROM handling").fetchone()[0]
    lopnr = c.execute("SELECT lopnr FROM handling WHERE id = ?", (hid,)).fetchone()[0]
    c.close()
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    knapp = s.select_one(f'button[hx-post="/api/arenden/{aid}/ta-bort"]')
    assert knapp, "knappen Ta bort ärendet"
    assert "ligger kvar i diariet" in knapp["hx-confirm"]
    r = client.post(f"/api/arenden/{aid}/ta-bort", headers=_h(client))
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM arende WHERE id = ?", (aid,)).fetchone()[0] == 0, "ärendet ska borta"
    rad = c.execute("SELECT arende_id, lopnr, bevaras_till FROM handling WHERE id = ?", (hid,)).fetchone()
    assert rad[0] is None, "handlingen ska ligga kvar, utan ärende"
    assert rad[1] == lopnr, "diarienumret ska stå kvar"
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende' AND rad_id = ? AND atgard = 'DELETE'",
                     (str(aid),)).fetchone()[0] == 1, "borttagningen ska stå i loggen"
    c.close()


def test_begaran_tas_inte_bort_som_arende(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = sqlite3.connect(db).execute("SELECT id FROM arende WHERE typ IN ('BEGARAN_TF', 'BEGARAN_GDPR') LIMIT 1").fetchone()[0]
    r = client.post(f"/api/arenden/{bid}/ta-bort", headers=_h(client))
    assert r.status_code == 409, r.text
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM arende WHERE id = ?", (bid,)).fetchone()[0] == 1


def test_bara_admin_och_systemadmin_tar_bort_arende(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    aid = sqlite3.connect(db).execute("SELECT id FROM arende WHERE typ = 'KLAGOMAL' LIMIT 1").fetchone()
    if aid:
        r = client.post(f"/api/arenden/{aid[0]}/ta-bort", headers=_h(client))
        assert r.status_code == 403, r.text


# --- Genom sidorna (AGENTS.md T1; granskningen 2026-11-11, F4, F6, F7, F30) ------------------------------------------
# Testerna ovan lägger in handlingar med SQL. De här går samma väg som registratorn: ladda upp filen i ärendet, välj
# process och typ på handlingssidan, och läs ärendets tid på ärendesidan.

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
    for d in cell.select("details"):  # förklaringen bakom ?-ikonen hör inte till värdet
        d.decompose()
    return cell.get_text(" ", strip=True)


def _sju_ar(db, aid):
    oppnad = sqlite3.connect(db).execute("SELECT oppnad_at FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    return f"{int(oppnad[:4]) + 7}{oppnad[4:10]}"


def test_arendets_tid_foljer_handlingen_genom_sidorna(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db, rubrik="Ledningsgruppens protokoll", typ="ARENDE")
    assert _bevaras(client, aid) == _sju_ar(db, aid), "utan handlingar: 7 år från att ärendet öppnades"
    hid = _ny_handling(client, aid)
    # 10 år för typen, räknat från handlingens datum: längre än ärendets 7 år.
    _klassa(client, hid, "3.1", "Individuell utvecklingsplan (IUP) med omdömen")
    assert _bevaras(client, aid) == "2036-09-01"
    # 7 år från handlingens datum är kortare än 7 år från att ärendet öppnades: ärendet får aldrig kortare tid än så.
    _klassa(client, hid, "9.9", "Korrespondens av tillfällig betydelse")
    assert _bevaras(client, aid) == _sju_ar(db, aid)
    # Utan typ gäller den längsta tiden i processen, och i 9.9 finns typer som bevaras. Då bevaras ärendet också.
    # (Förut: 7 år, eftersom kontrollen "för alltid" bara kördes när någon annan handling hade ett datum.)
    _klassa(client, hid, "9.9")
    assert _bevaras(client, aid) == "för alltid"
    assert sqlite3.connect(db).execute("SELECT bevaras_till FROM arende WHERE id = ?", (aid,)).fetchone()[0] is None


def test_handling_som_flyttas_ur_arendet_raknas_inte_langre(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db, rubrik="Ledningsgruppens protokoll", typ="ARENDE")
    hid = _ny_handling(client, aid)
    _klassa(client, hid, "9.9")
    assert _bevaras(client, aid) == "för alltid"
    r = client.post(f"/api/arenden/{aid}/ta-bort-handling", data={"handling_id": str(hid)}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert _bevaras(client, aid) == _sju_ar(db, aid)


def test_begaran_far_inte_tid_fran_handlingarna_som_begars_ut(env):
    """De begärda handlingarna hör till andra ärenden och sparas där (beslut B7 2026-11-11). Begäran har sökandens namn
    och adress, och ska inte bevaras för alltid för att en begärd handling gör det."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db, rubrik="Ledningsgruppens protokoll", typ="ARENDE")
    hid = _ny_handling(client, aid)
    _klassa(client, hid, "9.9")  # bevaras för alltid
    r = client.post("/api/begaran", data={"text": "Jag vill ha protokollet.", "kanal": "TELEFON", "typ": "TF",
                                          "handling_ids": str(hid)}, headers=_h(client), follow_redirects=False)
    assert r.status_code in (200, 303), r.text
    c = sqlite3.connect(db)
    bid, b_aid = c.execute("SELECT id, arende_id FROM begaran ORDER BY id DESC LIMIT 1").fetchone()
    assert c.execute("SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = ? AND handling_id = ?",
                     (bid, hid)).fetchone()[0] == 1, "handlingen ska ligga i begäran"
    assert _bevaras(client, b_aid) == _sju_ar(db, b_aid)


def test_arende_med_sparad_process_far_aldrig_kortare_tid_an_processen(env):
    """Ärenden som fick en process före 2026-11-10 har den kvar som golv (beslut B1 2026-11-11). Processen går inte
    längre att välja på sidan, så raden sätts med SQL här: läget finns i riktiga databaser, men ingen sida skapar det."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db, rubrik="Betyg och omdömen", typ="ARENDE")
    c = sqlite3.connect(db)
    c.execute("UPDATE arende SET process_kod = '3.3' WHERE id = ?", (aid,))
    c.commit(); c.close()
    from diarium.db import connect
    from diarium.service import arende_bevaras_till, arende_gallringstid
    cc = connect(db)
    oppnad = cc.execute("SELECT oppnad_at FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    golv = arende_bevaras_till(cc, "3.3", oppnad)
    assert arende_gallringstid(cc, aid) == (golv, "golv")
    cc.close()
    assert _bevaras(client, aid) == (golv or "för alltid")
    # En handling med kort tid ändrar inte golvet.
    hid = _ny_handling(client, aid)
    _klassa(client, hid, "9.9", "Korrespondens av tillfällig betydelse")
    assert _bevaras(client, aid) == (golv or "för alltid")


def test_arkivpaketet_har_samma_tid_som_arendesidan(env, tmp_path):
    """E-arkivet räknade ärendets tid med en egen kopia av regeln (granskningen 2026-11-11, F28)."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db, rubrik="Ledningsgruppens protokoll", typ="ARENDE")
    hid = _ny_handling(client, aid)
    _klassa(client, hid, "3.1", "Individuell utvecklingsplan (IUP) med omdömen")
    assert _bevaras(client, aid) == "2036-09-01"
    from diarium.earkiv import skapa_sip
    ut = skapa_sip(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut"), pdfa=False)
    import glob
    erms = "".join(open(f, encoding="utf-8").read() for f in glob.glob(str(tmp_path / "ut" / "**" / "*.xml"), recursive=True))
    nr = sqlite3.connect(db).execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    i = erms.find(f"autodiarium:arende:{aid}\"")
    assert i > 0, ut
    assert "2036-09-01" in erms[i:i + 3000], erms[i:i + 1500]


def test_sok_arenden_visar_handlingarnas_processer(env):
    """Ärendet har ingen egen process. Kolumnen och filtret Process på Sök, fliken Ärenden, gäller handlingarna i
    ärendet (granskningen 2026-11-11, F29: nya ärenden hittades aldrig med filtret)."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client, db, rubrik="Ledningsgruppens protokoll", typ="ARENDE")
    hid = _ny_handling(client, aid)
    _klassa(client, hid, "3.1", "Individuell utvecklingsplan (IUP) med omdömen")
    nr = sqlite3.connect(db).execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    s = BeautifulSoup(client.get("/sok?visa=arenden&process=3.1").text, "html.parser")
    rad = [tr for tr in s.select("table.arenden tbody tr") if tr.select_one(".nrcell") and nr in tr.select_one(".nrcell").get_text()]
    assert rad, "ärendet ska hittas på processen som dess handling har"
    assert "3.1" in rad[0].select_one(".processcell").get_text()
    s = BeautifulSoup(client.get("/sok?visa=arenden&process=7.7").text, "html.parser")
    assert nr not in s.select_one("#resultat").get_text()
