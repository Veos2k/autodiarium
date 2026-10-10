"""Inlämningsmappar, Bläddra och det öppna diariet (användaren 2026-10-10). Det öppna diariet visar bara det som är
säkert utan inloggning: granskat, allmänt, sekretessen prövad, och med markering bara den maskerade versionen."""
import os
import sqlite3
import time

from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _sql(db, sql, *par):
    c = sqlite3.connect(db)
    with c:
        c.execute(sql, par)
    c.close()


def _publik_handling(db):
    """En handling som är säker att visa: granskad, allmän, prövad, utan markering och utan begäran."""
    hid = rader(db, "SELECT MIN(h.id) FROM handling h WHERE h.id NOT IN (SELECT COALESCE(kalla_handling_id, 0) FROM "
                    "begaran) AND COALESCE(h.arende_id, 0) NOT IN (SELECT id FROM arende WHERE typ LIKE 'BEGARAN%') "
                    "AND EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL')")
    _sql(db, "UPDATE handling SET granskad_av = '1', granskad_at = '2027-01-01', allman_status = 'ALLMAN', "
             "sekretess_lagrum = NULL, sekretess_falt = NULL, sekretess_ai_at = '2027-01-01', gallrad_at = NULL, "
             "makulerad_at = NULL WHERE id = ?", hid)
    return hid


def test_oppet_diarium_visar_bara_det_som_ar_sakert(env):
    client, db = env
    anonym = TestClient(client.app)
    assert anonym.get("/oppet").status_code == 404, "av som standard"
    logga_in(client, "ADMIN")
    h = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"}, headers=h).status_code == 204
    hid = _publik_handling(db)
    r = anonym.get(f"/oppet/handlingar/{hid}")
    assert r.status_code == 200 and "Avsändare och mottagare visas inte" in r.text
    assert rader(db, f"SELECT avsandare FROM handling WHERE id = {hid}") not in r.text.split("<main")[1] \
        if rader(db, f"SELECT avsandare FROM handling WHERE id = {hid}") else True
    sida = anonym.get("/oppet")
    assert sida.status_code == 200 and '>Idag</a>' not in sida.text, "Idag finns inte i det öppna diariet"
    # Ett klick på en öppen process fäller ihop den.
    kod = rader(db, f"SELECT process_kod FROM handling WHERE id = {hid}")
    if kod:
        oppen = anonym.get(f"/oppet?process={kod}").text
        assert f'href="/oppet" aria-expanded="true"' in oppen
    # Originalet (till exempel ett mejl) visas aldrig, bara en PDF som portalen släpper fram.
    orig = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND roll = 'ORIGINAL' AND mime != 'application/pdf'")
    if orig:
        assert anonym.get(f"/oppet/filer/{orig}").status_code == 404
    # Inte prövad, sekretessmarkerad utan maskerad version, inte granskad eller inte allmän: syns inte.
    for sql in ("sekretess_ai_at = NULL", "sekretess_lagrum = '[\"OSL 23:2\"]'", "granskad_av = NULL",
                "allman_status = 'EJ_ALLMAN'", "makulerad_at = '2027-01-02'"):
        hid2 = _publik_handling(db)
        _sql(db, f"UPDATE handling SET {sql} WHERE id = ?", hid2)
        assert anonym.get(f"/oppet/handlingar/{hid2}").status_code == 404, sql
    # En begäran visas aldrig, inte heller när den är granskad.
    kalla = rader(db, "SELECT kalla_handling_id FROM begaran WHERE kalla_handling_id IS NOT NULL LIMIT 1")
    if kalla:
        _sql(db, "UPDATE handling SET granskad_av = '1', allman_status = 'ALLMAN', sekretess_lagrum = NULL, "
                 "sekretess_falt = NULL, sekretess_ai_at = '2027-01-01' WHERE id = ?", kalla)
        assert anonym.get(f"/oppet/handlingar/{kalla}").status_code == 404
    # Av igen: allt försvinner.
    assert client.post("/api/installningar/uppgifter", data={"portal": "av"}, headers=h).status_code == 204
    assert anonym.get(f"/oppet/handlingar/{hid}").status_code == 404


def test_maskerad_version_ur_ett_tf_beslut(env, tmp_path):
    client, db = env
    from diarium import bladdra
    from diarium.db import connect
    conn = connect(db)
    for b in conn.execute("SELECT b.omfattning, a.typ FROM beslut b JOIN arende a ON a.id = b.arende_id"):
        pass
    maskade = bladdra.publika_maskade(conn)
    # Varje maskerad fil i portalen kommer från ett beslut där sekretessen inte lämnades ut till sökanden.
    import json
    for hid, filer in maskade.items():
        for fid in filer:
            assert conn.execute("SELECT roll FROM fil WHERE id = ?", (fid,)).fetchone()[0] == "MASKERAD"
            om = [json.loads(r[0]) for r in conn.execute(
                "SELECT b.omfattning FROM beslut b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF'")]
            assert any(fid in o.get("fil_ids", []) and not o.get("sekretess_utlamnas") for o in om)
    conn.close()


def test_bladdra_kraver_inloggning_och_visar_tradet(env):
    client, db = env
    assert TestClient(client.app).get("/bladdra", follow_redirects=False).status_code in (302, 303, 401)
    logga_in(client, "ADMIN")
    hid = _publik_handling(db)
    kod, ar = rader(db, f"SELECT process_kod FROM handling WHERE id = {hid}"), \
        rader(db, f"SELECT substr(COALESCE(inkom_at, upprattad_at), 1, 4) FROM handling WHERE id = {hid}")
    r = client.get("/bladdra")
    assert r.status_code == 200 and "Bläddra i diariet" in r.text
    if kod and ar:
        r = client.get(f"/bladdra?process={kod}&ar={ar}")
        assert f'href="/handlingar/{hid}"' in r.text


def test_inlamningsmappar(env, tmp_path_factory, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")
    h = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": "/srv/in", "typ": "EGEN"},
                       headers=h).status_code == 403, "en mapp på servern är systemadminens sak"
    client.cookies.clear()
    logga_in(client, "SYSADMIN")
    h = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}
    monkeypatch.setenv("DIARIUM_DB", db)
    # Inte i diariets egen mapp (där databasen ligger).
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": os.path.dirname(db) + "/in", "typ": "EGEN"},
                       headers=h).status_code == 400
    mapp = tmp_path_factory.mktemp("skola") / "inlamning"
    mapp.mkdir()
    r = client.post("/api/installningar/inlamningsmappar", data={"sokvag": "/etc", "typ": "SKANNER"}, headers=h)
    assert r.status_code == 400
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": "relativ/mapp", "typ": "EGEN"},
                       headers=h).status_code == 400
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(mapp), "typ": "EGEN"},
                       headers=h).status_code == 204
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(mapp), "typ": "EGEN"},
                       headers=h).status_code == 400, "redan i listan"
    assert str(mapp) in client.get("/installningar").text
    # diarium-watch hämtar allt, utom filer som skrivs just nu, och registrerar inte samma fil två gånger.
    gammal = time.time() - 60
    for namn, data in (("anteckning.txt", b"Tjanstanteckning om ett samtal."), ("kopia.txt", b"Tjanstanteckning om ett samtal."),
                       ("~$las.docx", b"x"), ("halvfardig.part", b"x")):
        (mapp / namn).write_bytes(data)
        os.utime(mapp / namn, (gammal, gammal))
    fore = rader(db, "SELECT COUNT(*) FROM handling")
    from diarium import watch
    watch.poll_mappar()
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 1
    assert rader(db, "SELECT kanal FROM handling ORDER BY id DESC LIMIT 1") == "EGEN"
    assert sorted(os.listdir(mapp / "done")) == ["anteckning.txt", "kopia.txt"]
    assert (mapp / "~$las.docx").exists() and (mapp / "halvfardig.part").exists()
    assert '"antal": 1' in rader(db, "SELECT varde FROM installning WHERE nyckel = 'inlamningsmappar_lage'")
    # done/ töms efter 30 dagar.
    gammal = time.time() - 31 * 86400
    os.utime(mapp / "done" / "kopia.txt", (gammal, gammal))
    assert watch.rensa_klara(str(mapp / "done")) == 1
    assert client.post("/api/installningar/inlamningsmappar/ta-bort", data={"sokvag": str(mapp)},
                       headers=h).status_code == 204
    assert str(mapp) not in client.get("/installningar").text.split('id="inlamningsmappar"')[1].split("</details>")[0]
