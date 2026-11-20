"""Residenter i inlämningsmapparna (användaren 2026-10-19): en fil i varje mapp vars namn säger om diariet
bevakar den, en indexfil i roten för den som inte har ett konto, dygnsstatistik i listan, och att ett borttag
syns direkt. Filerna hämtas aldrig in i diariet: tar någon bort dem skrivs de igen."""
import json
import os
import shutil
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401

KLOCKAD = datetime(2027, 3, 1, 8, 30, tzinfo=ZoneInfo("Europe/Stockholm"))   # efter klockan 08.00 i testet


def _sys(client):
    client.cookies.clear()
    logga_in(client, "SYSADMIN")
    return {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}


def _gammal(p):
    t = time.time() - 60
    os.utime(p, (t, t))


def _lage(db, mapp):
    return json.loads(rader(db, "SELECT varde FROM installning WHERE nyckel = 'inlamningsmappar_lage'"))[str(mapp)]


def test_skyltfil_och_indexfil(env, monkeypatch):
    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    h = _sys(client)
    from diarium.kallor import INDEX
    rot = Path(os.environ["DIARIUM_DEMO_INLAMNING"])   # den gemensamma roten för testets mappar (satt i conftest); indexfilen ligger här
    shutil.rmtree(rot / "brev", ignore_errors=True)   # städar från ett tidigare varv i samma rot
    (rot / INDEX).unlink(missing_ok=True)             # indexfilen minns vad som redan hämtats, annars hoppar poll över filen
    mapp = rot / "brev"
    mapp.mkdir(exist_ok=True)
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(mapp), "beskrivning":
                    "Skannade brev till rektorn", "tid": "08:00"}, headers=h).status_code == 201
    from diarium import watch
    from diarium.kallor import SKYLT_PA, SKYLT_AV, INDEX
    fore = rader(db, "SELECT COUNT(*) FROM handling")
    (mapp / "brev.txt").write_bytes(b"Ett skannat brev till rektorn.")
    _gammal(mapp / "brev.txt")
    watch.poll_mappar(nu=KLOCKAD)
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 1
    # Filen i mappen heter något med "bevakar" och innehåller tiden, statistiken och vad som läggs där.
    skylt = (mapp / SKYLT_PA).read_text(encoding="utf-8-sig")
    assert "BEVAKAR" in skylt and "08.00" in skylt and "Skannade brev till rektorn" in skylt
    assert "Inlästa i dag: 1" in skylt and "Senast kontrollerad" in skylt
    # Indexfilen i roten beskriver mappen och de andra vägarna in.
    index = (rot / INDEX).read_text(encoding="utf-8-sig")
    assert "brev/" in index and "Skannade brev till rektorn" in index and "08.00" in index
    assert "ANDRA SÄTT ATT LÄMNA HANDLINGAR" in index
    assert "Ladda upp filen i Autodiarium" in index and "IT-ansvarig" in index
    assert "\n- Post:" not in index, "postvägen ska vara bortagen"
    # Nästa varv: inget nytt hämtas, filerna står kvar och skrivs bara om när de ändras.
    (mapp / SKYLT_PA).unlink()
    (rot / INDEX).unlink()
    watch.poll_mappar(nu=KLOCKAD)
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 1, "residenterna får inte hämtas in"
    assert (mapp / SKYLT_PA).exists() and (rot / INDEX).exists(), "skapas igen om någon tar bort dem"
    # Pausad: filen byts mot den som säger att mappen inte bevakas.
    assert client.post("/api/installningar/inlamningsmappar/andra", data={"sokvag": str(mapp)}, headers=h).status_code == 200
    watch.poll_mappar(nu=KLOCKAD)
    assert not (mapp / SKYLT_PA).exists() and (mapp / SKYLT_AV).exists()
    assert "BEVAKAR INTE" in (mapp / SKYLT_AV).read_text(encoding="utf-8-sig")
    assert "PAUSAD" in (rot / INDEX).read_text(encoding="utf-8-sig")
    # Bortagen ur listan: mappen får fortfarande en fil, och indexfilen nämner den.
    r = client.post("/api/installningar/inlamningsmappar/ta-bort", data={"sokvag": str(mapp)}, headers=h,
                    follow_redirects=False)
    assert r.status_code == 204 and r.headers.get("hx-refresh") == "true", "listan ska uppdateras utan omladdning"
    watch.poll_mappar(nu=KLOCKAD)
    assert not (mapp / SKYLT_PA).exists() and (mapp / SKYLT_AV).exists()
    assert "BEVAKAS INTE" in (rot / INDEX).read_text(encoding="utf-8-sig")


def test_dygnsstatistik_i_listan(env, monkeypatch):
    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    h = _sys(client)
    rot = Path(os.environ["DIARIUM_DEMO_INLAMNING"])   # den gemensamma roten för testets mappar (satt i conftest)
    for rest in ("scann", "scann-bort", "scann-hamtat"):   # städar från ett tidigare varv i samma rot
        shutil.rmtree(rot / rest, ignore_errors=True)
    mapp = rot / "scann"
    mapp.mkdir(exist_ok=True)
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(mapp), "beskrivning": "Brev"},
                       headers=h).status_code == 201
    from diarium import watch
    from diarium.kallor import SKYLT_PA
    fore = rader(db, "SELECT COUNT(*) FROM handling")
    (mapp / "a.txt").write_bytes(b"En fil som ska in.")
    _gammal(mapp / "a.txt")
    watch.poll_mappar()
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 1
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert "I dag: 1 inläst" in s.select_one("#inlamningsmappar summary .del-status").get_text(" ", strip=True)
    kort = [x for x in s.select("details.mappkort") if str(mapp) in x.get_text()][0]
    assert "i dag 1 inläst" in kort.select_one(".mappkort-kort").get_text(" ", strip=True)
    # En mapp som försvinner skapas igen, och det syns som en notis i dagens statistik.
    from diarium.kallor import SKYLT_PA
    os.remove(mapp / SKYLT_PA)
    os.rename(mapp / "hamtat", mapp.parent / "scann-hamtat")
    os.rename(mapp, mapp.parent / "scann-bort")
    watch.poll_mappar()
    assert mapp.is_dir(), "mappen skapas igen"
    d = _lage(db, mapp)["idag"]
    assert any("skapades igen" in h["text"] for h in d["notiser"]), d
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert "skapades igen" in [x for x in s.select("details.mappkort") if str(mapp) in x.get_text()][0].get_text()
    (mapp / "b.txt").write_bytes(b"En ny fil i mappen som byggdes om.")
    _gammal(mapp / "b.txt")
    watch.poll_mappar()
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 2
    d = _lage(db, mapp)["idag"]
    assert d["inlasta"] == 2 and any("skapades igen" in h["text"] for h in d["notiser"])
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert "I dag: 2 inlästa" in s.select_one("#inlamningsmappar summary .del-status").get_text(" ", strip=True)


def test_lank_till_delegationsbeslutet(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    hid = rader(db, "SELECT id FROM handling ORDER BY id LIMIT 1")
    r = client.post("/api/anvandare", data={"namn": "Elsa Beslutar", "roll": "BESLUTSFATTARE", "token": "test-token-1",
                                            "delegation_ref": f"(handling {hid})"},
                    headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"})
    assert r.status_code < 300, r.text
    html = client.get("/installningar").text
    s = BeautifulSoup(html, "html.parser")
    rad = next(r for r in s.select("table tr") if "Elsa Beslutar" in r.get_text())
    assert f'href="/handlingar/{hid}"' in str(rad), "länk till beslutet i användarlistan"
    assert 'href="/installningar#vem-far-besluta"' in str(rad), "länk till inställningen"
