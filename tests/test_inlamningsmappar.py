"""Inlämningsmappar (användaren 2026-10-19): välj mapp i en dialog, beskrivning i stället för typ, så många mappar
som behövs, tid för hämtningen, behåll eller flytta filerna (hamtat/ i en vecka), aldrig samma fil två gånger,
aktiv eller pausad, och när mappen senast kontrollerades och hur många filer som hämtades då."""
import json
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _sys(client):
    client.cookies.clear()
    logga_in(client, "SYSADMIN")
    return {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}


def _gammal(p):
    t = time.time() - 60
    os.utime(p, (t, t))


def _lage(db, mapp):
    return json.loads(rader(db, "SELECT varde FROM installning WHERE nyckel = 'inlamningsmappar_lage'"))[str(mapp)]


def test_mapp_med_beskrivning_tid_behall_och_paus(env, tmp_path_factory, monkeypatch):
    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    h = _sys(client)
    rot = tmp_path_factory.mktemp("server")
    # Dialogen: bläddra och skapa en ny mapp.
    d = client.get(f"/api/installningar/inlamningsmappar/bladdra?sokvag={rot}").json()
    assert d["sokvag"] == str(rot) and d["mappar"] == []
    r = client.post("/api/installningar/inlamningsmappar/ny-mapp", data={"foralder": str(rot), "namn": "anteckningar"}, headers=h)
    assert r.status_code == 200, r.text
    mapp = rot / "anteckningar"
    assert mapp.is_dir() and client.get(f"/api/installningar/inlamningsmappar/bladdra?sokvag={rot}").json()["mappar"] == ["anteckningar"]
    assert client.post("/api/installningar/inlamningsmappar/ny-mapp", data={"foralder": str(rot), "namn": "../x"},
                       headers=h).status_code == 400
    # Beskrivningen krävs, och tiden är tt:mm.
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(mapp)}, headers=h).status_code == 400
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(mapp), "beskrivning": "x", "tid": "25:00"},
                       headers=h).status_code == 400
    r = client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(mapp), "beskrivning":
                    "Tjänsteanteckningar som personalen skriver", "behall": "1"}, headers=h)
    assert r.status_code == 201, r.text
    # Så många mappar som behövs.
    for i in range(12):
        (rot / f"m{i}").mkdir()
        assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(rot / f"m{i}"), "beskrivning": "Brev"},
                           headers=h).status_code == 201
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert not s.select("#inlamningsmappar select"), "ingen lista att välja typ i"
    assert s.select_one("#inlamningsmappar [data-valj-mapp]") and s.select_one("#mappvaljare")
    assert len(s.select("#inlamningsmappar details.mappkort form")) == 15, "12 egna + 2 demo + den skapade"
    assert "15 aktiva" in s.select_one("#inlamningsmappar summary .del-status").get_text()
    # Behåll: filen ligger kvar, registreras en gång, och läses inte igen.
    (mapp / "a.txt").write_bytes(b"Anteckning om ett samtal med en elev.")
    _gammal(mapp / "a.txt")
    fore = rader(db, "SELECT COUNT(*) FROM handling")
    from diarium import watch
    watch.poll_mappar()
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 1 and (mapp / "a.txt").exists()
    assert not (mapp / "hamtat").exists()
    assert rader(db, "SELECT inlamning FROM handling ORDER BY id DESC LIMIT 1") == "Tjänsteanteckningar som personalen skriver"
    assert _lage(db, mapp)["antal"] == 1
    watch.poll_mappar()
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 1 and _lage(db, mapp)["antal"] == 0
    assert _lage(db, mapp)["senast_nya_antal"] == 1
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    kort = [x for x in s.select("#inlamningsmappar details.mappkort") if str(mapp) in x.get_text()][0]
    notis = kort.select_one(".mappkort-lage").get_text(" ", strip=True)
    assert "Senast kontrollerad" in notis and "0 nya filer" in notis and "senast något hämtades" in notis
    # Samma innehåll under ett annat namn registreras inte.
    (mapp / "kopia.txt").write_bytes(b"Anteckning om ett samtal med en elev.")
    _gammal(mapp / "kopia.txt")
    watch.poll_mappar()
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 1
    # Pausa: inget hämtas.
    r = client.post("/api/installningar/inlamningsmappar/andra", data={"sokvag": str(mapp), "behall": "1"}, headers=h)
    assert r.status_code == 200 and "pausad" in r.text
    (mapp / "b.txt").write_bytes(b"En annan anteckning.")
    _gammal(mapp / "b.txt")
    watch.poll_mappar()
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 1
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert "Pausad" in [x for x in s.select("#inlamningsmappar details.mappkort") if str(mapp) in x.get_text()][0].get_text()
    assert "1 pausad" in s.select_one("#inlamningsmappar summary .del-status").get_text()
    # Aktiv igen, med tid: hämtas en gång om dagen vid tiden.
    assert client.post("/api/installningar/inlamningsmappar/andra", data={"sokvag": str(mapp), "aktiv": "1",
                       "behall": "1", "tid": "18:00"}, headers=h).status_code == 200
    sthlm = ZoneInfo("Europe/Stockholm")
    watch.poll_mappar(nu=datetime(2027, 3, 1, 17, 0, tzinfo=sthlm))
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 1, "inte före tiden"
    watch.poll_mappar(nu=datetime(2027, 3, 1, 18, 5, tzinfo=sthlm))
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 2
    (mapp / "c.txt").write_bytes(b"Tredje anteckningen.")
    _gammal(mapp / "c.txt")
    watch.poll_mappar(nu=datetime(2027, 3, 1, 19, 0, tzinfo=sthlm))
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 2, "en gång om dagen"
    watch.poll_mappar(nu=datetime(2027, 3, 2, 18, 0, tzinfo=sthlm))
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 3


def test_ta_bort_efter_hamtning_flyttar_till_hamtat_en_vecka(env, tmp_path_factory, monkeypatch):
    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    h = _sys(client)
    mapp = tmp_path_factory.mktemp("server") / "brev"
    mapp.mkdir()
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(mapp), "beskrivning": "Skannade brev"},
                       headers=h).status_code == 201
    (mapp / "brev.txt").write_bytes(b"Ett brev till skolan.")
    _gammal(mapp / "brev.txt")
    from diarium import watch
    watch.poll_mappar()
    assert not (mapp / "brev.txt").exists() and (mapp / "hamtat" / "brev.txt").exists()
    # Samma fil igen: registreras inte, flyttas.
    (mapp / "brev2.txt").write_bytes(b"Ett brev till skolan.")
    _gammal(mapp / "brev2.txt")
    fore = rader(db, "SELECT COUNT(*) FROM handling")
    watch.poll_mappar()
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore and (mapp / "hamtat" / "brev2.txt").exists()
    t = time.time() - 8 * 86400
    os.utime(mapp / "hamtat" / "brev.txt", (t, t))
    watch.poll_mappar()
    assert not (mapp / "hamtat" / "brev.txt").exists() and (mapp / "hamtat" / "brev2.txt").exists()


def test_residenter_skyltfil_indexfil_dygnsstatistik_och_delegationslank(env, monkeypatch):
    """Skyltfil + indexfil i inlämningsmappar, paus/borttag, återskapad mapp med dygnsstatistik samt delegationslänk i /installningar."""
    import json, os, shutil, time
    from datetime import datetime
    from pathlib import Path
    from zoneinfo import ZoneInfo
    from bs4 import BeautifulSoup
    from diarium import watch
    from diarium.kallor import INDEX, SKYLT_AV, SKYLT_PA
    from test_ui_flows import rader

    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    logga_in(client, "SYSADMIN")
    h = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}
    klockad = datetime(2027, 3, 1, 8, 30, tzinfo=ZoneInfo("Europe/Stockholm"))
    gammal = lambda p: os.utime(p, (time.time() - 60, time.time() - 60))
    lage = lambda m: json.loads(rader(db, "SELECT varde FROM installning WHERE nyckel = 'inlamningsmappar_lage'"))[str(m)]

    # 1. Skyltfil, indexfil, residenter hämtas ej, paus och borttag.
    rot = Path(os.environ["DIARIUM_DEMO_INLAMNING"])
    for rest in ("brev", "scann", "scann-bort", "scann-hamtat"):
        shutil.rmtree(rot / rest, ignore_errors=True)
    (rot / INDEX).unlink(missing_ok=True)
    mapp = rot / "brev"; mapp.mkdir(exist_ok=True)
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(mapp), "beskrivning": "Skannade brev till rektorn", "tid": "08:00"}, headers=h).status_code == 201
    fore = rader(db, "SELECT COUNT(*) FROM handling")
    (mapp / "brev.txt").write_bytes(b"Ett skannat brev till rektorn."); gammal(mapp / "brev.txt")
    watch.poll_mappar(nu=klockad)
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 1
    skylt = (mapp / SKYLT_PA).read_text(encoding="utf-8-sig")
    assert all(w in skylt for w in ("BEVAKAR", "08.00", "Skannade brev till rektorn", "Inlästa i dag: 1", "Senast kontrollerad"))
    index = (rot / INDEX).read_text(encoding="utf-8-sig")
    assert all(w in index for w in ("brev/", "Skannade brev till rektorn", "08.00", "ANDRA SÄTT ATT LÄMNA HANDLINGAR", "Ladda upp filen i Autodiarium", "IT-ansvarig")) and "\n- Post:" not in index
    (mapp / SKYLT_PA).unlink(); (rot / INDEX).unlink()
    watch.poll_mappar(nu=klockad)
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 1 and (mapp / SKYLT_PA).exists() and (rot / INDEX).exists()
    assert client.post("/api/installningar/inlamningsmappar/andra", data={"sokvag": str(mapp)}, headers=h).status_code == 200
    watch.poll_mappar(nu=klockad)
    assert not (mapp / SKYLT_PA).exists() and "BEVAKAR INTE" in (mapp / SKYLT_AV).read_text(encoding="utf-8-sig") and "PAUSAD" in (rot / INDEX).read_text(encoding="utf-8-sig")
    r_tb = client.post("/api/installningar/inlamningsmappar/ta-bort", data={"sokvag": str(mapp)}, headers=h, follow_redirects=False)
    assert r_tb.status_code == 204 and r_tb.headers.get("hx-refresh") == "true"
    watch.poll_mappar(nu=klockad)
    assert not (mapp / SKYLT_PA).exists() and (mapp / SKYLT_AV).exists() and "BEVAKAS INTE" in (rot / INDEX).read_text(encoding="utf-8-sig")

    # 2. Dygnsstatistik i listan och borttagen mapp som skapas igen.
    m2 = rot / "scann"; m2.mkdir(exist_ok=True)
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(m2), "beskrivning": "Brev"}, headers=h).status_code == 201
    fore2 = rader(db, "SELECT COUNT(*) FROM handling")
    (m2 / "a.txt").write_bytes(b"En fil som ska in."); gammal(m2 / "a.txt")
    watch.poll_mappar()
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore2 + 1
    s1 = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert "I dag: 1 inläst" in s1.select_one("#inlamningsmappar summary .del-status").get_text(" ", strip=True)
    assert "i dag 1 inläst" in [x for x in s1.select("details.mappkort") if str(m2) in x.get_text()][0].select_one(".mappkort-kort").get_text(" ", strip=True)
    os.remove(m2 / SKYLT_PA); os.rename(m2 / "hamtat", m2.parent / "scann-hamtat"); os.rename(m2, m2.parent / "scann-bort")
    watch.poll_mappar()
    assert m2.is_dir() and any("skapades igen" in x["text"] for x in lage(m2)["idag"]["notiser"])
    (m2 / "b.txt").write_bytes(b"En ny fil i mappen som byggdes om."); gammal(m2 / "b.txt")
    watch.poll_mappar()
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore2 + 2 and lage(m2)["idag"]["inlasta"] == 2
    s2 = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert "I dag: 2 inlästa" in s2.select_one("#inlamningsmappar summary .del-status").get_text(" ", strip=True)
    assert "skapades igen" in [x for x in s2.select("details.mappkort") if str(m2) in x.get_text()][0].get_text()

    # 3. Länk till delegationsbeslutet i användarlistan.
    hid = rader(db, "SELECT id FROM handling ORDER BY id LIMIT 1")
    assert client.post("/api/anvandare", data={"namn": "Elsa Beslutar", "roll": "BESLUTSFATTARE", "token": "test-token-1",
                                               "delegation_ref": f"(handling {hid})"}, headers=h).status_code < 300
    rad = next(r for r in BeautifulSoup(client.get("/installningar").text, "html.parser").select("table tr") if "Elsa Beslutar" in r.get_text())
    assert f'href="/handlingar/{hid}"' in str(rad) and 'href="/installningar#vem-far-besluta"' in str(rad)
