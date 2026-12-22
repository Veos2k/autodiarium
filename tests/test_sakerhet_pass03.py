"""Rättelser efter säkerhetsgranskningen pass 03 (2026-12-10). Varje test visar en sak som inte får gå."""
import json
import re
import sqlite3

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def _elev(db):
    """Ett elevärende med en handling och en fil. Skapas med SQL som i test_sakerhet_isolering: testet gäller en
    spärr, inte flödet som skapar ärendet (det finns i test_elevarende_*)."""
    c = sqlite3.connect(db)
    with c:
        aid = c.execute("INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) VALUES "
                        "('2027-9950', 'ELEVRUBRIK_HEMLIG', 'KRANKNING', 'OPPEN', '2026-06-01T10:00:00Z')").lastrowid
        hid = c.execute("INSERT INTO handling (arende_id, lopnr, riktning, allman_status, inkom_at, beskrivning, process_kod) "
                        "VALUES (?, '2027-9950-1', 'INKOMMEN', 'ALLMAN', '2026-06-01T10:00:00Z', 'ELEVHANDLING_HEMLIG', '3.3')",
                        (aid,)).lastrowid
        fid = c.execute("INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, skapad_at) VALUES "
                        "(?, 'ab' || hex(randomblob(31)), 'text/plain', 3, 'elev.txt', '2026-06-01T10:00:00Z')", (hid,)).lastrowid
    c.close()
    return aid, hid, fid


@pytest.mark.parametrize("form", ["{}", "%2B{}", "{}%20", "0{}"])
def test_revisorn_kommer_inte_runt_elevarendesparren_med_ett_annat_skrivsatt_nummer(env, form):
    client, db = env
    aid, hid, fid = _elev(db)
    logga_in(client, "REVISOR")
    for vag, id_ in (("/arenden/", aid), ("/handlingar/", hid), ("/filer/", fid)):
        r = client.get(vag + form.format(id_), follow_redirects=False)
        assert r.status_code in (303, 404, 422), (vag, form, r.status_code)
        assert "HEMLIG" not in r.text
        if r.status_code == 303:
            assert r.headers["location"].startswith("/elevarenden")


def _sluten(db, aid):
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE arende SET status = 'AVSLUTAD', avslutad_at = '2026-06-02T10:00:00Z' WHERE id = ?", (aid,))
    c.close()


def test_registratorn_flyttar_inte_handlingar_in_i_eller_ut_ur_ett_elevarende(env):
    client, db = env
    aid, hid, _ = _elev(db)
    nr = rader(db, f"SELECT arende_nr FROM arende WHERE id = {aid}")
    vanlig = rader(db, "SELECT id FROM handling WHERE arende_id IS NULL AND gallrad_at IS NULL AND makulerad_at IS NULL "
                       "ORDER BY id LIMIT 1")
    vanligt_nr = rader(db, "SELECT arende_nr FROM arende WHERE typ = 'ARENDE' AND status != 'AVSLUTAD' ORDER BY id LIMIT 1")
    logga_in(client, "ADMIN")
    assert client.post(f"/api/handlingar/{vanlig}/arende", data={"arende_nr": nr}, headers=_h(client)).status_code == 403
    assert client.post(f"/api/handlingar/{hid}/arende", data={"arende_nr": vanligt_nr}, headers=_h(client)).status_code == 403
    assert client.post(f"/api/arenden/{aid}/ta-bort-handling", data={"handling_id": hid},
                       headers=_h(client)).status_code == 403
    assert client.post(f"/api/arenden/{aid}/uppgifter", data={"typ": "ARENDE"}, headers=_h(client)).status_code == 403
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") == aid
    assert rader(db, f"SELECT typ FROM arende WHERE id = {aid}") == "KRANKNING"
    _sluten(db, aid)
    assert client.post(f"/api/arenden/{aid}/oppna", headers=_h(client)).status_code == 403
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "AVSLUTAD"


def test_rektorn_byter_inte_ett_elevarende_till_ett_vanligt_arende(env):
    client, db = env
    aid, _, _ = _elev(db)
    vanligt = rader(db, "SELECT id FROM arende WHERE typ = 'ARENDE' AND status != 'AVSLUTAD' ORDER BY id LIMIT 1")
    logga_in(client, "BESLUTSFATTARE")
    # Ändrat medvetet (2026-12-10, F1 i docs/plan/2026-12-10_skannade_sidor_och_felregistrerat_arende.md): typen byts
    # fortfarande aldrig över spärren, men svaret är 409 med en förklaring. Med krysset gör diariet ett nytt ärende.
    r = client.post(f"/api/arenden/{aid}/uppgifter", data={"typ": "ARENDE"}, headers=_h(client))
    assert r.status_code == 409 and r.headers["x-fel-falt"] == "bekrafta"
    r = client.post(f"/api/arenden/{vanligt}/uppgifter", data={"typ": "KRANKNING"}, headers=_h(client))
    assert r.status_code == 409 and r.headers["x-fel-falt"] == "bekrafta"
    assert rader(db, f"SELECT typ FROM arende WHERE id = {aid}") == "KRANKNING"
    assert rader(db, f"SELECT typ FROM arende WHERE id = {vanligt}") == "ARENDE"


def test_en_annan_beslutsfattare_skickar_inte_rattelse_och_expedierar_inte(env):
    """Bara registratorn och den som fattade beslutet skickar svaret (_far_skicka), också rättelsen och expedieringen."""
    client, db = env
    c = sqlite3.connect(db)
    with c:
        bid, aid = c.execute("SELECT id, arende_id FROM begaran WHERE status = 'NY' ORDER BY id LIMIT 1").fetchone()
        c.execute("UPDATE begaran SET status = 'BESLUTAD', svar_utkast = 'Svaret' WHERE id = ?", (bid,))
        c.execute("INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) VALUES (?, 'UTLAMNANDE', '999', "
                  "'2026-10-19T10:00:00')", (aid,))
    c.close()
    logga_in(client, "BESLUTSFATTARE")
    r = client.post(f"/api/begaran/{bid}/expediera", headers=_h(client))
    assert r.status_code == 403, r.text
    r = client.post(f"/api/begaran/{bid}/rattelse", data={"text": "Rättelse av svaret."}, headers=_h(client))
    assert r.status_code == 403, r.text
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "BESLUTAD"


def test_revisorn_ser_inte_elevarenden_i_sedan_sist(env):
    client, db = env
    aid, hid, _ = _elev(db)
    rektor = rader(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1")
    c = sqlite3.connect(db)
    with c:
        for tabell, rid in (("arende", aid), ("handling", hid)):
            c.execute("INSERT INTO audit_logg (ts, aktor_typ, aktor_id, tabell, rad_id, atgard, prev_hash, hash) "
                      "VALUES ('2099-01-01T10:00:00Z', 'ANVANDARE', ?, ?, ?, 'UPDATE', 'x', 'y')", (str(rektor), tabell, rid))
    c.close()
    from diarium.db import connect
    from diarium.handelser import andras_handelser
    c = connect(db)
    for roll, syns in (("REVISOR", False), ("HUVUDMAN", False), ("ADMIN", True)):
        ut = " ".join(n["skal"] + str(n["lank"]) for n in andras_handelser(c, {"id": -1, "roll": roll}, "2098-01-01T00:00:00Z"))
        assert ("ELEVRUBRIK_HEMLIG" in ut) is syns, roll
        assert (f"/handlingar/{hid}" in ut) is syns, roll
    c.close()


def test_revisorn_far_inte_dold_beskrivning_och_begaranstext_pa_arendesidan_eller_i_sok(env):
    client, db = env
    c = sqlite3.connect(db)
    with c:
        aid, bid = c.execute("SELECT arende_id, id FROM begaran WHERE begaran_text IS NOT NULL AND begaran_text != '' "
                             "ORDER BY id LIMIT 1").fetchone()
        text = c.execute("SELECT begaran_text FROM begaran WHERE id = ?", (bid,)).fetchone()[0]
        c.execute("INSERT INTO handling (arende_id, lopnr, riktning, allman_status, inkom_at, beskrivning, sekretess_falt, "
                  "process_kod) VALUES (?, '2027-9960', 'INKOMMEN', 'ALLMAN', '2026-06-01T10:00:00Z', 'ZQXDOLDBESK', "
                  "'[\"beskrivning\"]', '9.9')", (aid,))
        nyh = c.execute("SELECT max(id) FROM handling").fetchone()[0]
    c.close()
    logga_in(client, "REVISOR")
    sida = client.get(f"/arenden/{aid}").text
    assert "ZQXDOLDBESK" not in sida and "[sekretess]" in sida
    assert text[:40] not in sida
    for url in ("/sok?q=zqxdoldbesk", "/sok?visa=arenden&q=zqxdoldbesk", "/sok.csv?q=zqxdoldbesk"):
        svar = client.get(url).text
        assert not re.search(rf'/handlingar/{nyh}\b', svar) and "9960" not in svar, url
    logga_in(client, "ADMIN")
    assert "ZQXDOLDBESK" in client.get(f"/arenden/{aid}").text
    assert re.search(rf'/handlingar/{nyh}\b', client.get("/sok?q=zqxdoldbesk").text)


def test_csv_och_excel_skyddar_mot_formler():
    from diarium.soklista import csv_cell
    for v in ("=1+1", " =HYPERLINK(1)", "\n=1", "\t1", "@a", "-2"):
        assert csv_cell(v).startswith("'"), v
    assert csv_cell("Vanlig text") == "Vanlig text"
    import io as _io, zipfile as _zip
    from diarium.statistik_rapport import till_xlsx
    xl = till_xlsx({"rubrik": "R", "period": "2026", "nyckeltal": [], "delar": [
        {"rubrik": "Del", "fakta": [], "tabeller": [{"rubrik": "T", "kolumner": ["Klass"], "rader": [["=1+1"]]}]}]})
    blad = "".join(_zip.ZipFile(_io.BytesIO(xl)).read(n).decode() for n in _zip.ZipFile(_io.BytesIO(xl)).namelist()
                   if n.startswith("xl/"))
    assert "<f>" not in blad and "=1+1" in blad


def test_atkomstloggen_skriver_inte_lankarnas_nycklar():
    import logging
    from diarium.loggtid import UtanNyckel
    for vag in ("/hamta/HEMLIGNYCKEL", "/komplettera/HEMLIGNYCKEL/x", "/samtal/HEMLIGNYCKEL", "/aktivering/HEMLIGNYCKEL",
                "/lamna-in/oppna/HEMLIGNYCKEL", "/anmal/bekrafta/HEMLIGNYCKEL", "/x?token=HEMLIGNYCKEL&a=1"):
        rec = logging.LogRecord("uvicorn.access", 20, "", 0, '%s - "%s %s HTTP/%s" %d',
                                ("1.2.3.4", "GET", vag, "1.1", 200), None)
        UtanNyckel().filter(rec)
        assert "HEMLIGNYCKEL" not in rec.getMessage() and vag.split("/")[1].split("?")[0] in rec.getMessage()


def test_inlamningsmappen_laser_inte_symboliska_lankar_och_inte_systemmappar(tmp_path):
    from diarium.kallor import kontrollera_sokvag
    for fel in ("/etc/diarium", "//etc", "/proc/1", "/home/someone", "/usr/share"):
        with pytest.raises(ValueError):
            kontrollera_sokvag(fel)
    (tmp_path / "lank").symlink_to("/etc")
    with pytest.raises(ValueError):
        kontrollera_sokvag(str(tmp_path / "lank"))
    assert kontrollera_sokvag(str(tmp_path / "in")) == str(tmp_path / "in")


def test_xml_med_doctype_och_zipbomb_lases_inte():
    import io as _io, zipfile as _zip
    from diarium import intake
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><w:document>&a;</w:document>'
    with pytest.raises(ValueError):
        intake._xml(bomb)
    buf = _io.BytesIO()
    with _zip.ZipFile(buf, "w", _zip.ZIP_DEFLATED) as z:
        z.writestr("mimetype", b"0" * 5_000_000)
    assert intake.gissa_mime("x.bin", buf.getvalue()) != "application/vnd.oasis.opendocument.text"
    buf = _io.BytesIO()
    with _zip.ZipFile(buf, "w", _zip.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"<a>" + b"0" * (intake.ZIP_MAX_OKOMPRIMERAT + 10) + b"</a>")
    from diarium import pdfkopia
    import shutil
    anrop = []
    orig = pdfkopia.subprocess.run
    pdfkopia.subprocess.run = lambda *a, **k: anrop.append(a)
    gammal = shutil.which
    try:
        pdfkopia.shutil.which = lambda n: "/usr/bin/soffice"
        assert pdfkopia._kontor_till_pdf(buf.getvalue(), "x.docx") is None and anrop == []
    finally:
        pdfkopia.subprocess.run, pdfkopia.shutil.which = orig, gammal


def test_hamtningen_av_skolans_sida_folj_inte_en_omdirigering_till_internt_natet(monkeypatch):
    import asyncio
    import httpx
    from diarium import huvudman_hamta as hh
    monkeypatch.setattr(hh, "_publik", lambda url: "127.0.0.1" not in url)
    sedda = []

    def svar(req):
        sedda.append(str(req.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1:8099/hemligt"})
    riktig = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **k: riktig(transport=httpx.MockTransport(svar), **k))
    assert asyncio.run(hh._sidtext("https://skola.example")) is None
    assert sedda == ["https://skola.example"]


def test_bevakningen_hoppar_over_symboliska_lankar_och_for_stora_mejl(env, tmp_path, monkeypatch):
    client, db = env
    from diarium import watch
    from diarium.store import Store
    from test_imap_vakt import FalskImap
    monkeypatch.setenv("DIARIUM_DB", db)
    monkeypatch.setattr(watch, "VILA", 0)
    hemligt = tmp_path / "hemligt.txt"
    hemligt.write_text("HEMLIG_KONFIG=1")
    mapp = tmp_path / "in"
    mapp.mkdir()
    (mapp / "skannat.pdf").symlink_to(hemligt)
    fore = rader(db, "SELECT COUNT(*) FROM handling")
    assert watch.poll_folder(str(mapp)) == 0
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore

    class Stor(FalskImap):
        def uid(self, kommando, *arg):
            if kommando == "fetch" and arg[1] == "(RFC822.SIZE)":
                return "OK", [b"%s (UID %s RFC822.SIZE %d)" % (arg[0].encode(), arg[0].encode(), watch.MAX_FIL + 1)]
            if kommando == "fetch":
                raise AssertionError("mejlet ska inte hämtas")
            return super().uid(kommando, *arg)
    conn = watch.connect(db)
    b = Stor([7], uidnext=8)
    assert watch._imap_hamta(conn, Store(str(tmp_path / "obj")), b, 6) == (7, 0) and b.sett == []
    assert "imap_hoppade" in [r[0] for r in conn.execute("SELECT nyckel FROM installning")]
    conn.close()


def _konto_webb(tmp_path, monkeypatch):
    from test_konto import _ny_anvandare, _webb
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    r = client.post(f"/aktivering/{lank}")
    losen = BeautifulSoup(r.text, "html.parser").find("code").text
    c.commit()
    return client, db, c, aid, losen


def _steg2_kod(klient, losen, epost="vera@skola.se"):
    r = klient.post("/inlogg", data={"epost": epost, "losenord": losen}, follow_redirects=False)
    m = re.search(r"Koden är <strong>(\d{6})", r.text)
    assert m, (r.status_code, r.text[:300])
    return m.group(1)


def test_aterstallning_och_avstangning_stanger_gamla_lankar_och_paborjade_inloggningar(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from diarium import konto
    from diarium.api import app
    client, db, c, aid, losen = _konto_webb(tmp_path, monkeypatch)
    # 1. Systemadministratören återställer kontot: en kod som mejlades före återställningen loggar inte in.
    angripare = TestClient(app)
    kod = _steg2_kod(angripare, losen)
    with c:
        ny = konto.starta(c, aid, "SYSTEM")
    r = angripare.post("/inlogg/kod", data={"kod": kod}, follow_redirects=False)
    assert r.status_code != 303 and "token" not in angripare.cookies
    # 2. Ägaren byter lösenord med en glömt-länk: den påbörjade inloggningen med det gamla gäller inte.
    losen = BeautifulSoup(client.post(f"/aktivering/{ny}").text, "html.parser").find("code").text
    kod = _steg2_kod(angripare, losen)
    with c:
        gl = konto.glomt_lank(c, aid)
    assert client.post(f"/aktivering/{gl}").status_code == 200
    r = angripare.post("/inlogg/kod", data={"kod": kod}, follow_redirects=False)
    assert r.status_code != 303 and "token" not in angripare.cookies
    # 3. Avstängning: en glömt-länk från före avstängningen ger inget lösenord, inte heller efter återaktiveringen.
    with c:
        gammal = konto.glomt_lank(c, aid)
    client.cookies.clear()
    logga_in(client, "SYSADMIN")
    h = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post(f"/api/anvandare/{aid}/inaktivera", headers=h).status_code == 200
    assert konto.hitta_lank(c, gammal) is None
    assert client.post(f"/api/anvandare/{aid}/aktivera", headers=h).status_code == 200
    assert client.post(f"/aktivering/{gammal}").status_code == 410


def test_glomt_lanken_gar_inte_till_reservadressen_for_ett_ofardigt_konto_och_lamnar_plats_at_systemadmin(
        tmp_path, monkeypatch):
    from diarium import konto
    from test_konto import _ny_anvandare, _webb
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, _ = _ny_anvandare(db)
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    with c:
        c.execute("UPDATE anvandare SET aterhall_epost = 'reserv@example.se', aterhall_verifierad_at = ? WHERE id = ?",
                  (konto.st_format(konto.nu()), aid))
    with konto.utkorg() as ut, c:
        konto.glomt_lank(c, aid)
    assert [b[0] for b in ut.brev] == ["vera@skola.se"]
    with konto.utkorg(), c:
        while konto.glomt_lank(c, aid):
            pass
    assert konto.antal_sista_dygnet(c, aid) < konto.MAX_PER_DAG
    with konto.utkorg(), c:
        assert konto.starta(c, aid, "SYSTEM")


def test_kodgissning_begransas_per_konto_och_totalt(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from diarium import auth
    from diarium.api import app
    client, db, c, aid, losen = _konto_webb(tmp_path, monkeypatch)
    angripare = TestClient(app)
    for _ in range(2):
        _steg2_kod(angripare, losen)
        for _ in range(5):
            assert angripare.post("/inlogg/kod", data={"kod": "000000"}).status_code in (400, 401, 410)
        auth.SPARR._fel.clear()  # en ny adress för varje varv
    r = angripare.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert r.status_code == 429 and "Koden är" not in r.text
    # Fel inloggningskoder från många adresser stänger koderna för alla en stund, även en rätt kod.
    for i in range(auth.KODER_TOTALT):
        auth.kod_fel(f"10.0.{i // 250}.{i % 250}")
    assert auth.kod_sparrad("192.0.2.1")
    assert client.get("/api/idag", headers={"Authorization": "Bearer " + "x" * 12}).status_code in (401, 403)


def test_glomt_sparrar_inte_inloggningen_och_koden_visas_bara_i_demon(tmp_path, monkeypatch):
    client, db, c, aid, losen = _konto_webb(tmp_path, monkeypatch)
    for _ in range(12):
        client.post("/glomt", data={"epost": "ingen@skola.se"})
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": "fel-ord"}, follow_redirects=False)
    assert r.status_code == 401
    monkeypatch.delenv("DIARIUM_DEMO")
    from fastapi.testclient import TestClient
    from diarium.api import app
    r = TestClient(app).post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert r.status_code == 503 and "Koden är" not in r.text and "ingen e-postserver" in r.text
    monkeypatch.setenv("DIARIUM_DEMO", "1")
    monkeypatch.setenv("DIARIUM_DEMO_SYSADMIN", "1")  # demo på den egna datorn
    assert client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen},
                       follow_redirects=False).headers["location"] == "/epost-verifiera"
    monkeypatch.delenv("DIARIUM_DEMO")
    r = client.post("/epost-verifiera/skicka", data={"vilken": "ATERHALL", "aterhall_epost": "vera@hemma.se"},
                    headers=_h(client))
    assert r.status_code == 200 and "Koden är" not in r.text and "vera@hemma.se" in r.text


def test_en_annan_webbplats_kan_inte_skicka_inloggningen():
    from fastapi.testclient import TestClient
    from diarium.api import app
    k = TestClient(app)
    for vag in ("/inlogg", "/inlogg/kod", "/glomt", "/aktivering/x"):
        r = k.post(vag, data={"token": "x" * 10}, headers={"Sec-Fetch-Site": "cross-site"}, follow_redirects=False)
        assert r.status_code == 403 and "egen sida" in r.text, vag
    assert k.post("/inlogg", data={"token": "x" * 10}, headers={"Sec-Fetch-Site": "same-origin"}).status_code == 401


def test_en_avsandare_kan_inte_markera_sitt_mejl_som_diariets_eget():
    from email.message import EmailMessage
    from diarium import epost
    m = EmailMessage()
    m["From"] = "Karin <karin@example.se>"
    m["Message-ID"] = "<x1@example.se>"
    m[epost.UTSKICK_RUBRIK] = "1"
    assert not epost.eget_utskick(m)
    m.replace_header(epost.UTSKICK_RUBRIK, epost.utskick_markering("<annat@example.se>"))
    assert not epost.eget_utskick(m)


def test_elevhalsan_ser_inte_andra_utlamnade_handlingar_pa_tjanstebegaran(env):
    """SQL-uppsättning: testet gäller en spärr på sidan, inte flödet som lämnar ut (det finns i test_tjanst.py)."""
    client, db = env
    aid, hid, _ = _elev(db)
    c = sqlite3.connect(db)
    with c:
        annan = c.execute("INSERT INTO handling (lopnr, riktning, allman_status, inkom_at, beskrivning) VALUES "
                          "('2027-9951-1', 'INKOMMEN', 'ALLMAN', '2026-06-01T10:00:00Z', 'PERSONALHANDLING_X')").lastrowid
        tid = c.execute("INSERT INTO tjanstebegaran (epost, uppdrag, vad, varfor, status, skapad_at) VALUES "
                        "('larare@skola.se', 'MENTOR', 'x', 'y', 'KLAR', '2026-06-02T10:00:00Z')").lastrowid
        for h in (hid, annan):
            c.execute("INSERT INTO tjanstebegaran_handling (tjanstebegaran_id, handling_id, niva, status) "
                      "VALUES (?, ?, 'VANLIG', 'UTLAMNAD')", (tid, h))
    c.close()
    logga_in(client, "EHT")
    sida = client.get(f"/tjanst/{tid}").text
    assert "ELEVHANDLING_HEMLIG" in sida and "PERSONALHANDLING_X" not in sida
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert "PERSONALHANDLING_X" in client.get(f"/tjanst/{tid}").text


def test_sidhjalpen_och_chatten_lacker_inte_det_rollen_inte_far_se(env, monkeypatch):
    client, db = env
    bid = rader(db, "SELECT MIN(id) FROM begaran")
    logga_in(client, "ADMIN")
    assert client.get("/api/sidhjalp", params={"sida": f"/begaran/{bid}"}).json()["sida"]
    client.cookies.clear()
    logga_in(client, "REVISOR")
    assert not client.get("/api/sidhjalp", params={"sida": f"/begaran/{bid}"}).json()["sida"]


def test_revisorn_kan_inte_bedoma_en_handling_i_ett_elevarende(env):
    client, db = env
    aid, hid, _ = _elev(db)
    logga_in(client, "REVISOR")
    for h, s in ((hid, 404), ("1 OR 1", 400), (999999, 404)):
        r = client.post("/granskning/spara", data={"handling_id": h, "seed": "7", "check_1": "OK"}, headers=_h(client),
                        follow_redirects=False)
        assert r.status_code == s, h
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'BEDOMNING'") == 0


def test_personalingangens_lank_och_visning_gar_inte_att_utlosa_fran_en_annan_webbplats(env, monkeypatch):
    client, db = env
    from anmal_hjalp import falsk_post
    import test_tjanst as tt
    falsk_post(monkeypatch)
    # Länkens sida visar adressen, och knappen fungerar inte från en annan webbplats.
    from diarium import porten as p
    lankar = []
    monkeypatch.setattr(p, "_mejla", lambda till, amne, text: lankar.append(re.search(r"/lamna-in/oppna/[\w-]+", text).group(0)))
    from fastapi.testclient import TestClient
    from diarium.api import app
    offer = TestClient(app)
    offer.post("/lamna-in/porten", data={"epost": "angripare@skolan.se"})
    assert lankar, "porten skickade ingen länk"
    s = BeautifulSoup(offer.get(lankar[-1]).text, "html.parser")
    assert "angripare@skolan.se" in s.select_one("#li-oppna-epost").get_text()
    r = offer.post(lankar[-1], headers={"Sec-Fetch-Site": "cross-site"}, follow_redirects=False)
    assert r.status_code == 403 and "lamna_in" not in offer.cookies
    # Visningen: en länk från en annan webbplats sätter inte att personen har öppnat handlingen.
    tid = tt._ny(client, db)
    nr, hid = tt._arende(db, None)
    assert tt._lamna(tt._roll("BESLUTSFATTARE"), tid, hid).status_code in (200, 204, 303)
    oppnad = lambda: rader(db, f"SELECT oppnad_at FROM tjanstebegaran_handling WHERE tjanstebegaran_id = {tid} "
                               f"AND handling_id = {hid}")
    assert client.get(f"/lamna-in/mina/visa/{tid}/{hid}", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200
    assert oppnad() is None
    assert client.get(f"/lamna-in/mina/visa/{tid}/{hid}", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200
    assert oppnad()


def test_lankar_som_gatt_ut_galler_inte_vid_omstallningen_till_vintertid():
    """Texten har tidszonen sist: 02:30+01:00 är senare än 02:45+02:00, fast texten säger motsatsen."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from diarium.service import utgangen
    nu = datetime(2026, 10, 25, 2, 30, tzinfo=ZoneInfo("Europe/Stockholm"), fold=1)  # andra gången klockan är 02:30
    assert utgangen("2026-10-25T02:45:00+02:00", nu)
    assert not utgangen("2026-10-25T02:45:00+01:00", nu)
    assert utgangen("", nu) and utgangen(None, nu)
    import sqlite3
    c = sqlite3.connect(":memory:")
    assert c.execute("SELECT julianday('2026-10-25T02:45:00+02:00') > julianday(?)", (nu.isoformat(),)).fetchone()[0] == 0


def test_begransad_behandling_gar_inte_till_ai_stodet(env, monkeypatch):
    """SQL-uppsättning: begränsningen sätts med SQL som i test_sakerhet_isolering; testet gäller spärren i AI-vägarna."""
    client, db = env
    from diarium import chatt, mcp_server, ocr
    from diarium.db import connect
    hid, fid = sqlite3.connect(db).execute(
        "SELECT f.handling_id, f.id FROM fil f JOIN handling h ON h.id = f.handling_id WHERE f.roll = 'ORIGINAL' "
        "AND f.extraherad_text != '' AND f.mime = 'application/pdf' AND h.gallrad_at IS NULL LIMIT 1").fetchone()
    conn = connect(db)
    import json as _json
    text = lambda: _json.loads(chatt.handling_text(conn, hid)).get("text_ur_filen")  # noqa: E731
    assert text()
    with conn:
        conn.execute("UPDATE handling SET begransad_at = '2026-12-10T10:00:00+01:00' WHERE id = ?", (hid,))
    assert not text()
    # OCR: en bild utan text väntar på OCR tills behandlingen begränsas.
    from diarium.store import get_store
    import fitz
    bild = fitz.open()
    bild.new_page().draw_rect(fitz.Rect(10, 10, 100, 100), fill=(0, 0, 0))
    png = bild[0].get_pixmap().tobytes("png")
    sha = get_store().write(png)
    with conn:
        h2 = conn.execute("INSERT INTO handling (lopnr, riktning, allman_status, inkom_at, beskrivning) VALUES "
                          "('2027-9952-1', 'INKOMMEN', 'ALLMAN', '2026-06-01T10:00:00Z', 'skannad')").lastrowid
        f2 = conn.execute("INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, skapad_at, roll) VALUES "
                          "(?, ?, 'image/png', ?, 's.png', '2026-06-01T10:00:00Z', 'ORIGINAL')", (h2, sha, len(png))).lastrowid
    oid = {"id": f2, "handling_id": h2}
    vantar = lambda: {x["fil_id"] for x in ocr.vantande(conn, get_store(), max_filer=1000, max_sidor=1)}  # noqa: E731
    assert oid["id"] in vantar()
    with conn:
        conn.execute("UPDATE handling SET begransad_at = '2026-12-10T10:00:00+01:00' WHERE id = ?", (oid["handling_id"],))
    assert oid["id"] not in vantar()
    with pytest.raises(ValueError, match="artikel 18"):
        ocr.spara(conn, get_store(), oid["id"], "text")
    conn.close()
    monkeypatch.setattr(mcp_server, "_get_db_path", lambda: db)
    monkeypatch.setattr(mcp_server, "_check_rate", lambda: None)
    with pytest.raises(ValueError, match="artikel 18"):
        mcp_server.tool_maskning_foresla(fid, [{"text": "x", "lagrum": "OSL 21:1"}])


def test_oppna_styrdokument_visar_inte_ett_dokument_som_inte_ar_allmant(env):
    """SQL-uppsättning: markeringen sätts med SQL; registratorn sätter den på handlingens sida (testet gäller sidan)."""
    client, db = env
    from diarium import styrdokument as sd
    from diarium.db import connect
    conn = connect(db)
    alla = sd.gallande_alla(conn)
    assert alla, "demon har styrdokument som gäller"
    d = alla[0]
    with conn:
        conn.execute("UPDATE handling SET sekretess_lagrum = '[\"OSL 18:8\"]' WHERE id = ?", (d["handling_id"],))
    assert d["nyckel"] not in {x["nyckel"] for x in sd.gallande_alla(conn)}
    conn.close()
    assert client.get(f"/styrdokument/{d['nyckel']}").status_code == 404


def test_styrdokument_registreras_inte_om_utkastet_togs_bort_och_ett_makulerat_galler_inte(env, monkeypatch):
    client, db = env
    from bs4 import BeautifulSoup as _BS
    from test_styrdokument import _h as _sh
    from test_styrdokument_publicering import _registrera
    from diarium import intake, styrdokument as sd
    from diarium.db import connect
    logga_in(client, "ADMIN")
    # Utkastet tas bort medan filen laddas upp: det blir inte gällande.
    text = _BS(client.get("/installningar/styrdokument/beslut_gallring").text, "html.parser").select_one("#sd-text").get_text()
    text = re.sub(r"\{\{\s*\w+\s*\}\}", "ifyllt", text)
    sid = client.post("/api/styrdokument/beslut_gallring/utkast", data={"text": text}, headers=_sh(client)).json()["id"]
    orig = intake.ingest

    def ingest_och_ta_bort(conn, *a, **k):
        hid = orig(conn, *a, **k)
        with conn:
            conn.execute("UPDATE styrdokument SET status = 'BORTTAGET' WHERE id = ?", (sid,))
        return hid
    monkeypatch.setattr(intake, "ingest", ingest_och_ta_bort)
    r = client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": ("a.jpg", b"\xff\xd8x", "image/jpeg")},
                    data={"bekraftar": "1"}, headers=_sh(client))
    assert r.status_code == 400 and rader(db, f"SELECT status FROM styrdokument WHERE id = {sid}") == "BORTTAGET"
    monkeypatch.setattr(intake, "ingest", orig)
    # Ett registrerat beslut gäller, men inte när handlingen är makulerad (SQL: makuleringen prövas i test_makulera).
    hid = _registrera(client, "beslut_gallring")
    conn = connect(db)
    assert sd.gallande(conn, "beslut_gallring")
    with conn:
        conn.execute("UPDATE handling SET makulerad_at = '2026-12-10T10:00:00+01:00' WHERE id = ?", (hid,))
    assert sd.gallande(conn, "beslut_gallring") is None
    conn.close()


def test_rattelse_kan_inte_ta_bort_sekretess_eller_satta_okanda_varden(env):
    client, db = env
    from diarium import service
    from diarium.db import connect
    conn = connect(db)
    hid = conn.execute("SELECT id FROM handling WHERE sekretess_lagrum LIKE '[\"%' AND gallrad_at IS NULL LIMIT 1").fetchone()[0]
    for falt, varde in (("sekretess_lagrum", "[]"), ("sekretess_lagrum", '["Påhittad 1:1"]'), ("allman_status", "OKAND")):
        with pytest.raises(ValueError):
            service.rattelse_godkann(conn, hid, falt, varde, None, "Rita", aktor=("ANVANDARE", "1"))
    conn.close()


def test_sakerhetskopians_nyckel_godkanns_bara_en_i_taget(tmp_path):
    import subprocess
    from diarium import godkannande
    hem = tmp_path / "gpg"
    hem.mkdir(mode=0o700)
    texter = []
    for namn in ("Ett", "Tva"):
        subprocess.run(["gpg", "--homedir", str(hem), "--batch", "--passphrase", "", "--quick-gen-key", f"{namn} <{namn}@x.se>",
                        "ed25519", "sign", "never"], check=True, capture_output=True)
        texter.append(subprocess.run(["gpg", "--homedir", str(hem), "--armor", "--export", f"{namn}@x.se"],
                                     check=True, capture_output=True, text=True).stdout)
    from diarium.db import connect
    conn = connect(str(tmp_path / "d.db"))
    with pytest.raises(ValueError, match="en nyckel i taget"):
        godkannande.begar(conn, "NYCKEL", {"text": texter[0] + texter[1]}, "test")
    assert godkannande.begar(conn, "NYCKEL", {"text": texter[0]}, "test")


def test_stora_kroppar_lases_inte_in_fore_kontrollen(env, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/gallring", content=b"a=" + b"x" * 2_000_000,
                    headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 413
    # Utan CSRF-kod och utan ett litet formulär: nekas utan att kroppen läses.
    r = client.post("/api/gallring", files={"f": ("a.bin", b"x" * 10)})
    assert r.status_code == 403
    # /anmal läser inte formuläret innan porten är öppnad.
    from starlette.requests import Request
    from fastapi.testclient import TestClient
    from diarium.api import app
    from diarium import eht

    async def inget_formular(self, *a, **k):
        raise AssertionError("formuläret lästes")
    monkeypatch.setattr(eht, "anmal_pa", lambda conn: True)
    monkeypatch.setattr(Request, "form", inget_formular)
    r = TestClient(app).post("/anmal", files={"filer": ("a.pdf", b"x" * 1000, "application/pdf")})
    assert r.status_code == 403


def test_loggen_visar_provningar_och_lasningar_som_tidigare_saknades(env, monkeypatch):
    """Pröva igen, klagomålssidan och den ansvariga i ett elevärende lämnar en rad i loggen (säkerhetsgranskningen pass 03)."""
    client, db = env
    from diarium import service
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT id FROM handling WHERE process_kod IS NOT NULL AND gallrad_at IS NULL AND makulerad_at IS NULL LIMIT 1")
    fore = rader(db, f"SELECT count(*) FROM audit_logg WHERE tabell = 'handling' AND rad_id = '{hid}' AND fore LIKE '%process_kod%'")
    client.post(f"/api/handlingar/{hid}/sekretess-forslag", headers=_h(client))
    assert rader(db, f"SELECT count(*) FROM audit_logg WHERE tabell = 'handling' AND rad_id = '{hid}' "
                     "AND fore LIKE '%process_kod%'") == fore + 1
    from test_klagomal import _klagomal
    kid = _klagomal(client)
    n = rader(db, f"SELECT count(*) FROM audit_logg WHERE atgard = 'READ' AND tabell = 'arende' AND rad_id = '{kid}'")
    assert client.get(f"/klagomal/{kid}").status_code == 200
    assert rader(db, f"SELECT count(*) FROM audit_logg WHERE atgard = 'READ' AND tabell = 'arende' AND rad_id = '{kid}'") > n
    # Ombudets huvudman försvinner ur exporten som andra namn.
    assert "ombud_foretrader" in service.LOGG_NAMNFALT


def test_ai_stodet_tar_inte_bort_sekretess_som_en_manniska_satt(env):
    client, db = env
    from diarium import service
    from diarium.db import connect
    conn = connect(db)
    hid = conn.execute("SELECT id FROM handling WHERE granskad_av IS NULL AND gallrad_at IS NULL AND makulerad_at IS NULL "
                       "AND riktning = 'INKOMMEN' LIMIT 1").fetchone()[0]
    with conn:  # SQL: människans markering och dess loggrad, som handling_andra skriver dem
        conn.execute("UPDATE handling SET granskad_av = NULL, sekretess_lagrum = '[\"OSL 21:3\"]', "
                     "sekretess_falt = '[\"avsandare\"]' WHERE id = ?", (hid,))
        service.logg(conn, "ANVANDARE", "UPDATE", "handling", hid, aktor_id="1",
                     fore=json.dumps({"sekretess_lagrum": []}), efter=json.dumps({"sekretess_lagrum": ["OSL 21:3"],
                                                                                    "sekretess_falt": ["avsandare"]}))
    assert {"sekretess_lagrum", "sekretess_falt"} <= service.person_satta_falt(conn, hid)
    service.sekretess_forslag_spara(conn, hid, ["OSL 23:1"], [], "Förslag", aktor=("AI", "AI"))
    r = conn.execute("SELECT sekretess_lagrum, sekretess_falt FROM handling WHERE id = ?", (hid,)).fetchone()
    assert "OSL 21:3" in json.loads(r[0]) and "avsandare" in json.loads(r[1])
    conn.close()


def test_personalingangens_ai_analys_har_ett_tak(env, monkeypatch):
    from diarium import anteckning_portal as ap
    monkeypatch.setattr(ap, "_FORSLAG_PER_TIMME", 0)
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        ap._rakna_forslag("a@skola.se")
    assert e.value.status_code == 429


def test_en_person_som_slutat_ser_inte_sina_uppgifter_och_porten_stangs(env):
    """SQL: uppgiften läggs direkt på personen; vägen dit prövas i test_personal_uppgift (säkerhetsgranskningen pass 03)."""
    client, db = env
    from diarium import personal_uppgift as pu, skolregister_import as si
    from diarium.db import connect
    conn = connect(db)
    p = conn.execute("SELECT id, epost FROM person WHERE typ = 'PERSONAL' AND aktiv = 1 AND COALESCE(TRIM(epost), '') != '' "
                     "ORDER BY id LIMIT 1").fetchone()
    aid = conn.execute("SELECT id FROM arende WHERE status = 'OPPEN' LIMIT 1").fetchone()[0]
    with conn:
        uid = conn.execute("INSERT INTO arende_uppgift (arende_id, text, skapad_at, ansvarig_epost, ansvarig_person_id) "
                           "VALUES (?, 'Följ upp', '2026-12-10T10:00:00+01:00', ?, ?)", (aid, p["epost"], p["id"])).lastrowid
        conn.execute("INSERT INTO porten (epost, sess_hash, sess_till, skapad_at) VALUES (?, 'x', '2099-01-01T00:00:00+00:00', "
                     "'2026-12-10T10:00:00+01:00')", (p["epost"],))
    assert uid in [u["id"] for u in pu.mina_uppgifter(conn, p["epost"])["oppna"]]
    si.satt_person_aktiv(conn, p["id"], False, aktor=("ANVANDARE", "1"))
    assert uid not in [u["id"] for u in pu.mina_uppgifter(conn, p["epost"])["oppna"]]
    assert not conn.execute("SELECT 1 FROM porten WHERE lower(epost) = lower(?)", (p["epost"],)).fetchone()
    with pytest.raises(LookupError):
        pu.klarmarkera(conn, None, uid, p["epost"], svar_text="Klart")
    conn.close()


def test_aterstallning_tar_inte_tillbaka_en_bytt_mcp_nyckel(env, tmp_path, monkeypatch):
    _, db = env
    from datetime import datetime, timedelta, timezone
    from diarium import sakerhetskopia as sk
    from test_backup_jobb import _conn, _kor, _mapp
    _mapp(db, tmp_path, backup_skicka="0")
    c = _conn(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('mcp_token', 'gammal')")
    c.commit()
    c.close()
    nu = datetime.now(timezone.utc)
    monkeypatch.setattr(sk, "_nu", lambda: nu - timedelta(seconds=10))
    kopia = _kor(db, "KOPIA")["resultat"]["kopia"]
    monkeypatch.setattr(sk, "_nu", lambda: nu)
    c = _conn(db)
    c.execute("UPDATE installning SET varde = 'ny' WHERE nyckel = 'mcp_token'")
    c.commit()
    c.close()
    assert _kor(db, "ATERSTALL", {"kopia": kopia})["status"] == "KLAR"
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'mcp_token'") == "ny"


def test_chattens_sekretessprovning_kraver_ett_ja(env):
    client, db = env
    from diarium import chatt
    from diarium.db import connect
    conn = connect(db)
    hids = [r[0] for r in conn.execute("SELECT id FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL "
                                       "AND sekretess_ai_begard_at IS NULL LIMIT 2")]
    for roll, action in (("ADMIN", "/api/handlingar/massa"), ("BESLUTSFATTARE", None)):
        uid = conn.execute("SELECT id FROM anvandare WHERE roll = ? LIMIT 1", (roll,)).fetchone()[0]
        res, fraga = chatt.bekrafta(conn, {"id": uid, "roll": roll}, "/", "sekretess_foresla", {"handling_ids": hids})
        assert (fraga or {}).get("action") == action, (roll, res, fraga)
    assert not conn.execute(f"SELECT 1 FROM handling WHERE sekretess_ai_begard_at IS NOT NULL AND id IN ({hids[0]}, {hids[1]})").fetchone()
    # Med ett Ja: massåtgärden beställer prövningen.
    logga_in(client, "ADMIN")
    r = client.post("/api/handlingar/massa", data={"atgard": "sekretess", "handling_ids": hids, "via": "chatten"}, headers=_h(client))
    assert r.status_code == 200, r.text
    conn.close()


def test_bilagor_till_ett_klagomal_far_sekretessgolvet(env):
    import fitz
    client, db = env
    logga_in(client, "ADMIN")
    d = fitz.open()
    d.new_page().insert_text((50, 80), "Brev från en förälder om undervisningen, pass 03")
    r = client.post("/api/klagomal", data={"rubrik": "Klagomål på undervisningen", "kanal": "Brev"},
                    files={"filer": ("brev.pdf", d.tobytes(), "application/pdf")}, headers=_h(client))
    assert r.status_code in (200, 201), r.text
    aid = rader(db, "SELECT MAX(id) FROM arende")
    assert rader(db, f"SELECT sekretess_lagrum FROM handling WHERE arende_id = {aid}") == '["OSL 23:2 st.3"]'


def test_listan_over_elevarenden_tvattar_rubriken_mot_arendets_deltagare(env):
    client, db = env
    from test_anonyma_elevarenden import DELTAGARE_VAG, cid, html
    logga_in(client, "EHT")
    r = client.post("/api/arenden", data={"typ": "ELEVHALSA", "rubrik": "Oro för Zelda Quistrom"}, headers=cid(client))
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    assert client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "VARDNADSHAVARE", "namn": "Zelda Quistrom"},
                       headers=cid(client)).status_code == 200
    for roll in ("REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        text = html(client, "/elevarenden").select_one("#ovriga-lista").get_text(" ", strip=True)
        assert "Quistrom" not in text and "Zelda" not in text and "Oro för V" in text, (roll, text)


def test_portalen_visar_inte_ett_dokument_med_en_sida_utan_text(env):
    import os
    import pymupdf
    from diarium import bladdra
    from diarium.store import Store
    store = Store(os.environ["DIARIUM_STORE"])
    d = pymupdf.open()
    d.new_page().insert_text((50, 80), "Protokoll från mötet")
    skann = pymupdf.open()
    skann.new_page().insert_text((50, 80), "Brev från Lina Berg")
    pix = skann[0].get_pixmap(dpi=72)
    d.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), stream=pix.tobytes("png"))
    sha = store.write(d.tobytes())
    bladdra._svarta.cache_clear()
    assert bladdra._svarta(sha, sha, (), ()) is None


def test_aterstallning_fran_en_export_gor_om_gallringen_efter_exporten(env, tmp_path, monkeypatch):
    _, db = env
    from test_backup_jobb import _kor, _mapp
    import os
    from test_gallringsjournal import _forbered, _gallra
    monkeypatch.setenv("DIARIUM_GALLRINGSJOURNAL", str(tmp_path / "gallringsjournal.jsonl"))
    _mapp(db, tmp_path, backup_skicka="0")
    hid, _, bid = _forbered(db)
    j = _kor(db, "EXPORT", {"krypterad": False})
    assert j["status"] == "KLAR", j
    _gallra(db, hid, bid)
    j = _kor(db, "ATERSTALL", {"export": os.path.basename(j["resultat"]["sokvag"])})
    assert j["status"] == "KLAR", j
    assert j["resultat"]["gallrat_igen"] == [hid]
    assert rader(db, f"SELECT gallrad_at IS NOT NULL FROM handling WHERE id = {hid}") == 1
