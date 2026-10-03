"""Gate (senior): säkerhetskopian sköts på en egen sida, /sakerhetskopia. Man ser läget, startar stegen med knappar,
ändrar var och när kopiorna tas, lägger till nyckeln, laddar ner exporter och återställer diariet från en kopia.
Beslut av användaren 2026-09-27: det ska vara lätt att förstå och sköta säkerhetskopian i webbläsaren."""
import json
import os
import shutil
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from test_ui_flows import env, logga_in, rader  # noqa: F401

SE = ZoneInfo("Europe/Stockholm")


def _conn(db):
    from diarium.db import connect
    return connect(db)


def _gpg_hem(tmp_path, namn="gnupg"):
    hem = tmp_path / namn
    hem.mkdir(mode=0o700)
    os.environ["GNUPGHOME"] = str(hem)
    os.environ.pop("DIARIUM_BACKUP_LOSENFIL", None)
    os.environ.pop("DIARIUM_BACKUP_MOTTAGARE", None)
    return hem


def _nyckel(tmp_path):
    """En riktig gpg-nyckel utan lösenord, i ett eget nyckelknippe (rör aldrig användarens ~/.gnupg)."""
    _gpg_hem(tmp_path)
    kor = lambda *a: subprocess.run(["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase", "", *a],
                                    check=True, capture_output=True, text=True)
    kor("--quick-generate-key", "Backup <backup@skolan.example>", "ed25519", "cert", "never")
    fp = [l.split(":")[9] for l in kor("--list-keys", "--with-colons").stdout.splitlines() if l.startswith("fpr")][0]
    kor("--quick-add-key", fp, "cv25519", "encr", "never")
    return fp

import tarfile
from urllib.parse import urlencode

from bs4 import BeautifulSoup


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"), "Content-Type": "application/x-www-form-urlencoded"}


def _post(client, url, data=None):
    return client.post(url, content=urlencode(data or {}, doseq=True), headers=_h(client), follow_redirects=False)


def _sida(client):
    r = client.get("/sakerhetskopia", follow_redirects=False)
    assert r.status_code == 200, r.status_code
    return BeautifulSoup(r.text, "html.parser")


def _mapp(client, tmp_path):
    r = _post(client, "/api/sakerhetskopia/installning", {"backup_mapp": str(tmp_path / "kopior")})
    assert r.status_code == 200, r.text
    _post(client, "/api/sakerhetskopia/installning", {"backup_skicka": "0"})
    return tmp_path / "kopior"


def test_bara_registratorn(env):
    client, _ = env
    for roll in ("BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        assert client.get("/sakerhetskopia", follow_redirects=False).status_code == 403
        assert _post(client, "/api/sakerhetskopia/jobb", {"typ": "KOPIA"}).status_code == 403
        assert _post(client, "/api/sakerhetskopia/installning", {"backup_tid": "03:00"}).status_code == 403


def test_sidan_visar_laget_och_vad_man_ska_gora(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    s = _sida(client)
    for id_ in ("laget", "gor-nu", "kopior", "exporter", "backup-installningar"):
        assert s.find(id=id_) is not None, id_
    assert "Välj var" in s.find(id="laget").get_text()
    assert s.find("a", href="/hjalp/handbok/sakerhetskopia") is not None
    assert s.find("input", attrs={"name": "backup_mapp"}) is not None
    # Från Inställningar kommer man hit.
    inst = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert inst.find("a", href="/sakerhetskopia") is not None


def test_installningarna_sparas_direkt(env, tmp_path):
    client, db = env
    logga_in(client, "SYSADMIN")
    s = _sida(client)
    form = s.find("form", attrs={"hx-post": "/api/sakerhetskopia/installning"})
    assert form is not None and form.has_attr("data-autospara") and "change" in form.get("hx-trigger", "")
    assert "delay:" in form.get("hx-trigger", "")
    assert form.select_one("[role=status]") is not None or s.select_one(form.get("hx-target", "#saknas")) is not None
    for namn in ("backup_mapp", "backup_tid", "backup_dagar", "backup_pa", "backup_skicka", "backup_fjarr",
                 "backup_mottagare", "provlas_pa", "provlas_dag", "provlas_tid", "export_mapp"):
        assert form.find(attrs={"name": namn}) is not None, namn
    assert not [b for b in s.select("main button") if b.get_text(strip=True).lower().startswith("spara")]
    r = _post(client, "/api/sakerhetskopia/installning", {"backup_tid": "03:15"})
    assert r.status_code == 200 and "Sparat" in r.text and "HX-Redirect" not in r.headers
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'backup_tid'") == "03:15"
    # En kryssruta som tas ur skickar både det dolda "0" och inget mer; en ikryssad skickar "0" och "1".
    from diarium import backup

    def effektivt(nyckel):
        c = _conn(db)
        try:
            return backup.varde(c, nyckel)
        finally:
            c.close()
    assert _post(client, "/api/sakerhetskopia/installning", [("backup_pa", "0")]).status_code == 200
    assert effektivt("backup_pa") == "0"
    assert _post(client, "/api/sakerhetskopia/installning", [("backup_pa", "0"), ("backup_pa", "1")]).status_code == 200
    assert effektivt("backup_pa") == "1"
    # Formuläret skickar alla fält, men bara det som ändras sparas och loggas.
    fore = rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'installning'")
    assert _post(client, "/api/sakerhetskopia/installning", {"backup_mapp": "", "backup_tid": "03:15", "backup_dagar": "90",
                                                              "provlas_dag": "6"}).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'installning'") == fore
    assert rader(db, "SELECT COUNT(*) FROM installning WHERE nyckel IN ('backup_dagar', 'provlas_dag', 'backup_mapp')") == 0
    r = _post(client, "/api/sakerhetskopia/installning", {"backup_tid": "25:00"})
    assert r.status_code == 400 and "TT:MM" in r.text
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'backup_tid'") == "03:15"


def test_knappar_startar_jobb_och_resultatet_visas(env, tmp_path):
    client, db = env
    logga_in(client, "SYSADMIN")
    _mapp(client, tmp_path)
    s = _sida(client)
    typer = {f.find("input", attrs={"name": "typ"})["value"] for f in s.find(id="gor-nu").find_all("form")}
    assert typer >= {"KOPIA", "PROVLAS", "EXPORT", "EARKIV", "TESTA_MOLN"}
    r = _post(client, "/api/sakerhetskopia/jobb", {"typ": "KOPIA"})
    assert r.status_code in (200, 204) and r.headers.get("HX-Redirect", "").startswith("/sakerhetskopia")
    jid = rader(db, "SELECT MAX(id) FROM jobb")
    assert rader(db, f"SELECT status FROM jobb WHERE id = {jid}") == "KLAR"
    assert rader(db, f"SELECT startad_av FROM jobb WHERE id = {jid}") == str(rader(db, "SELECT MIN(id) FROM anvandare WHERE roll = 'SYSADMIN'"))
    frag = client.get(f"/sakerhetskopia/jobb/{jid}").text
    assert "Klart" in frag and "every" not in frag
    # Hittat vid den visuella genomgången: sidan laddades om vid varje fråga om läget. Nu bara när jobbet är klart.
    assert client.get(f"/sakerhetskopia/jobb/{jid}", headers={"HX-Request": "true"}).headers.get("HX-Refresh") == "true"
    kopior = _sida(client).find(id="kopior")
    assert "diarium-" in kopior.get_text()
    assert {f.find("input", attrs={"name": "typ"})["value"] for f in kopior.find_all("form")
            if f.find("input", attrs={"name": "typ"})} >= {"PROVLAS", "ATERSTALL"}
    # Provläsning gjord för hand registreras också här (flyttad från Inställningar vid den visuella genomgången).
    assert kopior.find("form", attrs={"hx-post": "/api/installningar/provlasning"}) is not None
    # Ett jobb som pågår visas och sidan frågar igen efter en stund.
    c = sqlite3.connect(db)
    c.execute("INSERT INTO jobb (typ, status, skapad_at, startad_av, steg) VALUES ('EXPORT', 'KOR', '2026-01-01T00:00:00Z', '1', 'Packar filerna')")
    c.commit()
    pag = c.execute("SELECT MAX(id) FROM jobb").fetchone()[0]
    c.close()
    frag = client.get(f"/sakerhetskopia/jobb/{pag}", headers={"HX-Request": "true"})
    assert "Packar filerna" in frag.text and "every 2s" in frag.text and "HX-Refresh" not in frag.headers
    assert _post(client, "/api/sakerhetskopia/jobb", {"typ": "OKAND"}).status_code == 400


def test_via_chatten_loggas(env, tmp_path):
    client, db = env
    logga_in(client, "SYSADMIN")
    _mapp(client, tmp_path)
    r = _post(client, "/api/sakerhetskopia/jobb", {"typ": "KOPIA", "via": "chatten"})
    assert r.status_code in (200, 204)
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'VIA_CHATT' AND tabell = 'jobb'") == 1


def test_aterstallning_kraver_att_man_skriver_ordet(env, tmp_path):
    client, db = env
    logga_in(client, "SYSADMIN")
    _mapp(client, tmp_path)
    _post(client, "/api/sakerhetskopia/jobb", {"typ": "KOPIA"})
    kopia = rader(db, "SELECT json_extract(resultat, '$.kopia') FROM jobb WHERE typ = 'KOPIA'")
    r = _post(client, "/api/sakerhetskopia/jobb", {"typ": "ATERSTALL", "kopia": kopia, "bekraftelse": "ja"})
    assert r.status_code == 400 and "ÅTERSTÄLL" in r.text
    assert rader(db, "SELECT COUNT(*) FROM jobb WHERE typ = 'ATERSTALL'") == 0
    r = _post(client, "/api/sakerhetskopia/jobb", {"typ": "ATERSTALL", "kopia": kopia, "bekraftelse": "ÅTERSTÄLL"})
    assert r.status_code in (200, 204), r.text
    assert rader(db, "SELECT status FROM jobb WHERE typ = 'ATERSTALL'") == "KLAR"
    # Återställningen via chatten går inte: den ska göras på sidan.
    r = _post(client, "/api/sakerhetskopia/jobb", {"typ": "ATERSTALL", "kopia": kopia, "bekraftelse": "ÅTERSTÄLL", "via": "chatten"})
    assert r.status_code == 400


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg saknas")
def test_nyckel_laggs_till_pa_sidan(env, tmp_path):
    client, db = env
    fp = _nyckel(tmp_path)
    publik = subprocess.run(["gpg", "--armor", "--export", fp], check=True, capture_output=True, text=True).stdout
    _gpg_hem(tmp_path, "server")
    logga_in(client, "SYSADMIN")
    r = _post(client, "/api/sakerhetskopia/nyckel", {"text": publik})
    assert r.status_code in (200, 204), r.text
    s = _sida(client)
    assert fp in str(s.find(attrs={"name": "backup_mottagare"}))
    r = _post(client, "/api/sakerhetskopia/nyckel", {"text": "-----BEGIN PGP PRIVATE KEY BLOCK-----\nx"})
    assert r.status_code == 400 and "hemlig" in r.text


def test_export_laddas_ner(env, tmp_path):
    client, db = env
    logga_in(client, "SYSADMIN")
    _mapp(client, tmp_path)
    _post(client, "/api/sakerhetskopia/jobb", {"typ": "EXPORT", "krypterad": "0"})
    namn = rader(db, "SELECT json_extract(resultat, '$.namn') FROM jobb WHERE typ = 'EXPORT'")
    s = _sida(client)
    assert s.find(id="exporter").find("a", href=f"/sakerhetskopia/ladda-ner?namn={namn}") is not None
    r = client.get(f"/sakerhetskopia/ladda-ner?namn={namn}")
    assert r.status_code == 200 and "attachment" in r.headers.get("content-disposition", "")
    ut = tmp_path / "ner.tar.gz"
    ut.write_bytes(r.content)
    with tarfile.open(ut) as t:
        assert any(n.endswith("MANIFEST.sha256") for n in t.getnames())
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE kanal = 'nedladdning'") == 1
    for fel in ("../kopior", "/etc/passwd", "finns-inte"):
        assert client.get("/sakerhetskopia/ladda-ner", params={"namn": fel}).status_code == 404
    r = _post(client, "/api/sakerhetskopia/ta-bort", {"namn": namn})
    assert r.status_code in (200, 204)
    assert not (tmp_path / "kopior" / "export" / namn).exists()
    assert _post(client, "/api/sakerhetskopia/ta-bort", {"namn": "../../x"}).status_code == 404


def test_delarna_ar_hopfallda_fran_borjan(env, tmp_path):
    """Beslut av användaren 2026-09-27: delarna på sidan går att fälla ihop och är hopfällda från början.
    Rubriken visar ändå det viktigaste, så att man ser läget utan att öppna."""
    client, db = env
    logga_in(client, "SYSADMIN")
    s = _sida(client)
    delar = s.select("main details.backup-del")
    assert {d.find("section")["id"] for d in delar} >= {"laget", "gor-nu", "kopior", "exporter", "backup-installningar"}
    for d in delar:
        assert not d.has_attr("open"), d.get("id")
        assert d.find("summary").find("h2") is not None
    assert "Kom igång" in s.find(id="del-laget").find("summary").get_text()
    _mapp(client, tmp_path)
    r = _post(client, "/api/sakerhetskopia/jobb", {"typ": "KOPIA"})
    jid = rader(db, "SELECT MAX(id) FROM jobb")
    s = BeautifulSoup(client.get(f"/sakerhetskopia?jobb={jid}").text, "html.parser")
    assert s.find(id="del-gor-nu").has_attr("open"), "jobbet man just startade syns direkt"
    assert "1 kopia" in s.find(id="del-kopior").find("summary").get_text()
