"""Diariemappen över HTTP: vakten, /halsa, sidorna, inställningarna och knapparna (03-spec §14, punkt 18–25)."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_diariemapp import dm, lage  # noqa: E402,F401
from test_ui_flows import env, logga_in  # noqa: E402,F401

from diarium import diariemapp, diariemapp_mal  # noqa: E402

LOSEN = "hemligt-app-losen"


def post(client, url, data=None, **kw):
    return client.post(url, data=data or {}, headers={"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}, **kw)


def satt(conn, nyckel, varde):
    with conn:
        if varde is None:
            conn.execute("DELETE FROM installning WHERE nyckel = ?", (nyckel,))
        else:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (nyckel, varde))


def nu_utc(minuter_sedan=0):
    return (datetime.now(timezone.utc) - timedelta(minutes=minuter_sedan)).strftime("%Y-%m-%dT%H:%M:%SZ")


# 18
def test_vakten_svarar_utan_inloggning_for_varje_lage(dm, monkeypatch):
    c = dm.client
    satt(dm.conn, "diariemapp_oppna_timmar", "6")

    def svar():
        r = c.get("/diariemapp/vakt")
        assert r.status_code == 200 and set(r.json()) == {"status", "minuter"} and r.json()["minuter"] == 360
        return r.json()["status"]
    assert svar() == "av"
    lage(dm.conn, "manuell")
    assert svar() == "manuell"
    lage(dm.conn, "pa")
    assert svar() == "fel"  # ingen hel körning än
    satt(dm.conn, "diariemapp_senast", nu_utc(1))
    assert svar() == "ok"
    satt(dm.conn, "diariemapp_varningar", json.dumps([{"typ": "VANTAR", "sokvag": "x", "sedan": nu_utc()}]))
    assert svar() == "manuell"
    satt(dm.conn, "diariemapp_varningar", None)
    satt(dm.conn, "diariemapp_senast", nu_utc(31))
    assert svar() == "fel"  # max(30, 3 × 5) minuter
    satt(dm.conn, "diariemapp_intervall", "20")
    assert svar() == "ok"  # 3 × 20 = 60 minuter
    satt(dm.conn, "diariemapp_senast", nu_utc(1))
    monkeypatch.setattr(diariemapp, "_START", datetime.now(timezone.utc) + timedelta(seconds=5))
    assert svar() == "fel"  # en omstart: inte förrän en hel körning är gjord efter den


def test_vakten_sparar_tiden_hogst_en_gang_i_minuten_och_utan_logg(dm):
    c = dm.client
    fore = dm.conn.execute("SELECT COUNT(*) FROM audit_logg").fetchone()[0]
    c.get("/diariemapp/vakt")
    t1 = dm.conn.execute("SELECT varde FROM installning WHERE nyckel = 'diariemapp_vakt_senast'").fetchone()[0]
    c.get("/diariemapp/vakt")
    assert dm.conn.execute("SELECT varde FROM installning WHERE nyckel = 'diariemapp_vakt_senast'").fetchone()[0] == t1
    tva_min = nu_utc(2)
    satt(dm.conn, "diariemapp_vakt_senast", tva_min)
    c.get("/diariemapp/vakt")
    assert dm.conn.execute("SELECT varde FROM installning WHERE nyckel = 'diariemapp_vakt_senast'").fetchone()[0] > tva_min
    assert dm.conn.execute("SELECT COUNT(*) FROM audit_logg").fetchone()[0] == fore


def test_vakten_503_nar_databasen_inte_svarar(env, monkeypatch, tmp_path):  # noqa: F811
    client, _ = env
    monkeypatch.setenv("DIARIUM_DB", str(tmp_path))  # en mapp, ingen databas
    r = client.get("/diariemapp/vakt")
    assert r.status_code == 503


# 19
def test_halsa_del_per_lage(dm):
    c = dm.client
    assert "diariemapp" not in c.get("/halsa").json()["delar"]
    for v, vantat in (("manuell", "manuell"), ("pa", "fel")):
        lage(dm.conn, v)
        assert c.get("/halsa").json()["delar"]["diariemapp"] == vantat
    satt(dm.conn, "diariemapp_senast", nu_utc(1))
    j = c.get("/halsa").json()
    assert j["delar"]["diariemapp"] == "ok"
    # Bara fel räknas som fel i helheten
    andra = {k: v for k, v in j["delar"].items() if k != "diariemapp"}
    for v in ("ok", "manuell"):
        satt(dm.conn, "diariemapp_varningar", json.dumps([{"typ": "VANTAR", "sokvag": "x", "sedan": nu_utc()}]) if v == "manuell" else None)
        j = dm.client.get("/halsa").json()
        assert j["delar"]["diariemapp"] == v
        assert j["status"] == ("ok" if all(x == "ok" for x in andra.values()) else "fel")
    satt(dm.conn, "diariemapp_senast", None)
    assert dm.client.get("/halsa").json()["status"] == "fel"


# 20
POSTS = ["/api/installningar/diariemapp/lage", "/api/installningar/diariemapp", "/api/diariemapp/testa",
         "/api/diariemapp/uppdatera", "/api/diariemapp/kontroll", "/api/diariemapp/inlasning"]


@pytest.mark.parametrize("roll", ["ADMIN", "REVISOR", "BESLUTSFATTARE"])
def test_bara_systemadministratoren_far_andra(dm, roll):
    lage(dm.conn, "pa")
    for url in POSTS:
        assert post(dm.client, url, {"lage": "av"}).status_code == 401, url
    logga_in(dm.client, roll)
    for url in POSTS:
        assert post(dm.client, url, {"lage": "av", "filserver_url": "https://x.example"}).status_code == 403, url
    assert dm.mal.anrop == []
    assert diariemapp.varde(dm.conn, "diariemapp") == "pa"


def test_registratorn_ser_laget_men_inga_formular(dm):
    lage(dm.conn, "pa")
    satt(dm.conn, "diariemapp_senast", nu_utc(2))
    logga_in(dm.client, "ADMIN")
    r = dm.client.get("/installningar")
    sektion = BeautifulSoup(r.text, "html.parser").find(id="diariemapp")
    assert sektion is not None and sektion.find(id="diariemapp-status")
    assert "Senast uppdaterad" in sektion.text and "Vakten" in sektion.text
    assert not sektion.find("form") and not sektion.find("input")
    sida = dm.client.get("/diariemapp")
    assert sida.status_code == 200 and "Att se över" in sida.text and not BeautifulSoup(sida.text, "html.parser").find(
        "form", attrs={"hx-post": "/api/diariemapp/uppdatera"})
    assert dm.client.get("/diariemapp/inlasning").status_code == 200
    logga_in(dm.client, "REVISOR")
    assert dm.client.get("/diariemapp").status_code == 403


# 21
def test_installningarna_sparas_loggas_och_losenordet_syns_aldrig(dm, monkeypatch, capsys):
    from diarium import chatt_installningar
    satt(dm.conn, "filserver_losenord", None)
    logga_in(dm.client, "SYSADMIN")
    data = {"filserver_typ": "nextcloud", "filserver_url": "https://moln.skolan.example/", "filserver_anvandare": "diarium-spegel",
            "filserver_mapp": "Diarium", "filserver_losenord": "abcd efgh ijkl", "diariemapp_intervall": "7",
            "diariemapp_kontroll_tid": "3.15", "diariemapp_oppna_timmar": "8"}
    r = post(dm.client, "/api/installningar/diariemapp", data)
    assert r.status_code == 200 and "Sparat" in r.text
    v = {k: diariemapp.varde(dm.conn, k) for k in data}
    assert v["filserver_url"] == "https://moln.skolan.example" and v["filserver_losenord"] == "abcdefghijkl"
    assert v["diariemapp_kontroll_tid"] == "03:15" and v["diariemapp_intervall"] == "7"
    loggen = [dict(x) for x in dm.conn.execute("SELECT rad_id, fore, efter FROM audit_logg WHERE tabell = 'installning' "
                                                 "AND rad_id LIKE 'filserver%' OR rad_id LIKE 'diariemapp%'")]
    assert {x["rad_id"] for x in loggen} >= {"filserver_url", "filserver_losenord", "diariemapp_intervall"}
    assert next(x for x in loggen if x["rad_id"] == "filserver_losenord")["efter"] == "satt"
    # Tomt behåller
    post(dm.client, "/api/installningar/diariemapp", {**data, "filserver_losenord": ""})
    assert diariemapp.varde(dm.conn, "filserver_losenord") == "abcdefghijkl"
    # Aldrig på sidan, i GET /api/installningar, i loggen, i chatten eller på stderr
    sidan = dm.client.get("/installningar").text
    assert "abcdefghijkl" not in sidan and "abcd efgh" not in sidan and "Sparat – lämna tomt" in sidan
    assert "filserver_losenord" not in dm.client.get("/api/installningar").json()
    assert "abcdefghijkl" not in json.dumps([list(r) for r in dm.conn.execute("SELECT * FROM audit_logg")])
    user = {"id": 1, "roll": "ADMIN", "sysadmin": True, "rollkod": "SYSADMIN"}
    las = json.dumps(chatt_installningar.las_installningar(dm.conn, user), ensure_ascii=False)
    assert "abcdefghijkl" not in las and '"diariemapp"' in las
    svar, _ = chatt_installningar.bekrafta_installning(dm.conn, user, {"nyckel": "diariemapp", "varde": "av"})
    assert "Inställningar → Diariemapp på filserver" in svar["fel"]
    assert "abcdefghijkl" not in capsys.readouterr().err
    # Kryssrutan tar bort
    post(dm.client, "/api/installningar/diariemapp", {**data, "filserver_losenord": "", "filserver_losenord_ta_bort": "1"})
    assert dm.conn.execute("SELECT 1 FROM installning WHERE nyckel = 'filserver_losenord'").fetchone() is None


def test_sparad_installning_vinner_over_miljovariabeln(dm, monkeypatch):
    monkeypatch.setenv("DIARIUM_FILSERVER_URL", "https://fran-servern.example")
    monkeypatch.setenv("DIARIUM_FILSERVER_MAPP", "Diariet")
    satt(dm.conn, "filserver_url", None)
    assert diariemapp.varde(dm.conn, "filserver_url") == "https://fran-servern.example"
    assert diariemapp.kalla(dm.conn, "filserver_url") == "server"
    satt(dm.conn, "filserver_url", "https://sparad.example")
    assert diariemapp.varde(dm.conn, "filserver_url") == "https://sparad.example"
    assert diariemapp.varde(dm.conn, "filserver_mapp") == "Diariet"
    logga_in(dm.client, "SYSADMIN")
    sidan = BeautifulSoup(dm.client.get("/installningar").text, "html.parser")
    assert sidan.find(id="filserver_mapp")["placeholder"] == "Diariet (från servern)"


# 22
@pytest.mark.parametrize("falt,varde", [("filserver_url", "http://moln.example"), ("filserver_url", "ftp://x"),
                                        ("diariemapp_intervall", "1"), ("diariemapp_intervall", "61"),
                                        ("diariemapp_kontroll_tid", "25:00"), ("diariemapp_kontroll_tid", "kl 2"),
                                        ("diariemapp_oppna_timmar", "0"), ("diariemapp_oppna_timmar", "73"),
                                        ("filserver_typ", "smb")])
def test_fel_varde_ger_400_och_falt(dm, falt, varde):
    logga_in(dm.client, "SYSADMIN")
    r = post(dm.client, "/api/installningar/diariemapp", {"diariemapp_intervall": "9", falt: varde})
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == falt
    assert diariemapp.varde(dm.conn, "diariemapp_intervall") == "5"  # inget sparades


# 23
def test_put_installningar_vagrar_tillstandet_och_installningarna(dm):
    logga_in(dm.client, "SYSADMIN")
    for k in diariemapp.TILLSTAND + ("diariemapp", "filserver_url", "filserver_losenord"):
        r = dm.client.put("/api/installningar", json={k: "x"}, headers={"X-CSRF": dm.client.cookies.get("csrf", "")})
        assert r.status_code == 400, k


# 24
def test_knapparna_anropar_filservern_och_loggas(dm, monkeypatch):
    logga_in(dm.client, "SYSADMIN")
    monkeypatch.setattr(diariemapp_mal, "skapa_mal", lambda *a: dm.mal)
    r = post(dm.client, "/api/diariemapp/testa", {"filserver_url": "", "filserver_losenord": ""})
    assert r.status_code == 200 and "Anslutningen fungerar" in r.text
    dm.mal.nere = True
    r = post(dm.client, "/api/diariemapp/testa", {})
    assert "Filservern svarar inte" in r.text
    dm.mal.nere = False
    assert post(dm.client, "/api/diariemapp/uppdatera").status_code == 409  # läget är av
    r = post(dm.client, "/api/installningar/diariemapp/lage", {"lage": "pa"})
    assert r.status_code == 204 and diariemapp.varde(dm.conn, "diariemapp") == "pa"
    assert "LÄS MIG FÖRST.md" in dm.mal.filer  # en körning startade direkt
    dm.mal.anrop.clear()
    with dm.conn:
        dm.conn.execute("UPDATE arende SET rubrik = 'Frånvaro – åk 9' WHERE id = 5")
    assert post(dm.client, "/api/diariemapp/uppdatera").status_code == 204
    assert any(a[0] == "MOVE" for a in dm.mal.anrop)
    assert post(dm.client, "/api/diariemapp/kontroll").status_code == 204
    assert diariemapp.status(dm.conn)["kontroll"]
    vad = [r[0] for r in dm.conn.execute("SELECT efter FROM audit_logg WHERE tabell = 'diariemapp' AND aktor_typ = 'ANVANDARE' ORDER BY id")]
    assert vad == ["testa", "testa", "uppdatera", "kontroll"]
    assert dm.conn.execute("SELECT efter FROM audit_logg WHERE rad_id = 'diariemapp' AND tabell = 'installning'").fetchone()[0] == "pa"
    # Manuellt: en sista LÄS MIG FÖRST, sedan inget
    r = post(dm.client, "/api/installningar/diariemapp/lage", {"lage": "manuell"})
    assert r.status_code == 204 and "Manuellt sedan" in dm.mal.data("LÄS MIG FÖRST.md").decode()
    assert post(dm.client, "/api/installningar/diariemapp/lage", {"lage": "x"}).status_code == 400


def test_inlasning_over_http(dm):
    from test_diariemapp_inlasning import lagg_hand
    lage(dm.conn, "pa")
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    lagg_hand(dm)
    logga_in(dm.client, "SYSADMIN")
    sida = dm.client.get("/diariemapp/inlasning")
    assert "M-2027-0001" in sida.text and "Flera filer" in sida.text and "Läs in" in sida.text
    r = post(dm.client, "/api/diariemapp/inlasning")
    assert r.status_code == 200 and "M-2027-0001 som 20" in r.text and "Hoppades över" in r.text
    assert dm.conn.execute("SELECT 1 FROM handling WHERE kalla_ref = 'manuell:M-2027-0001'").fetchone()
    logga_in(dm.client, "ADMIN")
    sida = dm.client.get("/diariemapp/inlasning")
    assert "Systemadministratören läser in" in sida.text and "M-2027-0004" in sida.text


# 25
def test_idag_punkterna_kommer_och_gar(dm):
    def punkter(roll):
        logga_in(dm.client, roll)
        soup = BeautifulSoup(dm.client.get("/").text, "html.parser")
        return soup.find(id="att-gora").text
    assert "diariemapp" not in punkter("SYSADMIN").lower()
    lage(dm.conn, "pa")
    satt(dm.conn, "filserver_url", None)
    assert "Diariemappen är på men filservern är inte inställd" in punkter("SYSADMIN")
    satt(dm.conn, "filserver_url", "https://moln.example")
    satt(dm.conn, "diariemapp_fel", "Filservern svarar inte (ConnectError).")
    t = punkter("SYSADMIN")
    assert "Diariemappen på filservern uppdateras inte: Filservern svarar inte (ConnectError). Diariet fungerar som vanligt." in t
    assert "Vakten på filservern hör inte av sig" in t
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    dm.client.get("/diariemapp/vakt")
    t = punkter("SYSADMIN")
    assert "uppdateras inte" not in t and "Vakten" not in t and "väntar på att läsas in" not in t
    assert "väntar på att läsas in" not in punkter("ADMIN")
    dm.mal.lagg("Ärenden/2027/M-2027-0001 2027-01-05 Brev.pdf", b"%PDF")
    dm.mal.lagg("Ärenden/2027/okand.txt", b"x")
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    t = punkter("SYSADMIN")
    assert "1 sak i diariemappen behöver ses över" in t and "Handlingar som förts in för hand väntar på att läsas in" in t
    assert "Handlingar som förts in för hand väntar på att läsas in" in punkter("ADMIN")
    assert "diariemapp" not in punkter("BESLUTSFATTARE").lower()
    lage(dm.conn, "manuell")
    assert "Handlingar som förts in för hand väntar på att läsas in" in punkter("ADMIN")
    lage(dm.conn, "av")
    assert "förts in för hand" not in punkter("ADMIN") and "iariemapp" not in punkter("SYSADMIN")


def test_trasig_forteckning_ger_meddelande_inte_500(dm):
    lage(dm.conn, "pa")
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    dm.mal.lagg(diariemapp.MALL, b"inte en xlsx")
    logga_in(dm.client, "SYSADMIN")
    r = dm.client.get("/diariemapp/inlasning")
    assert r.status_code == 200 and "inte att läsa" in r.text
    r = post(dm.client, "/api/diariemapp/inlasning")
    assert r.status_code == 200 and "inte att läsa" in r.text


def test_manuellt_under_pagaende_korning_skriver_sista_las_mig_senare(dm):
    lage(dm.conn, "pa")
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    logga_in(dm.client, "SYSADMIN")
    assert diariemapp._LAS.acquire(blocking=False)
    try:
        r = post(dm.client, "/api/installningar/diariemapp/lage", {"lage": "manuell"})
        assert r.status_code == 204
        assert diariemapp.varde(dm.conn, "diariemapp") == "manuell"
        rad = dm.conn.execute("SELECT varde FROM installning WHERE nyckel = 'diariemapp_las_mig'").fetchone()
        assert rad and rad[0] == "1"
        assert "Läge: På" in dm.mal.data("LÄS MIG FÖRST.md").decode()
    finally:
        diariemapp._LAS.release()
    assert diariemapp.schema_tick(dm.db, dm.store) == "las_mig"
    assert dm.conn.execute("SELECT 1 FROM installning WHERE nyckel = 'diariemapp_las_mig'").fetchone() is None
    assert "Läge: Manuellt sedan" in dm.mal.data("LÄS MIG FÖRST.md").decode()


def test_synka_med_ogiltiga_miljovarden_ger_fel_utan_att_krascha(env, monkeypatch):  # noqa: F811
    from diarium import diariemapp
    from diarium.db import connect
    from diarium.store import Store
    _, db = env
    conn = connect(db)
    try:
        with conn:
            for k in ("filserver_url", "filserver_anvandare", "filserver_losenord", "filserver_mapp", "filserver_typ"):
                conn.execute("DELETE FROM installning WHERE nyckel = ?", (k,))
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('diariemapp', 'pa')")
        monkeypatch.setenv("DIARIUM_FILSERVER_URL", "http://moln.example")
        monkeypatch.setenv("DIARIUM_FILSERVER_ANVANDARE", "anv")
        monkeypatch.setenv("DIARIUM_FILSERVER_LOSENORD", "losen")
        monkeypatch.delenv("DIARIUM_FILSERVER_MAPP", raising=False)
        monkeypatch.delenv("DIARIUM_FILSERVER_TYP", raising=False)
        res = diariemapp.synka(conn, Store(os.environ["DIARIUM_STORE"]))
        assert "fel" in res and "https" in res["fel"]
        assert diariemapp.status(conn)["fel"] == res["fel"]
    finally:
        conn.close()
