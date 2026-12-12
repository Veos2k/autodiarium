"""Gate (senior): säkerhetskopior och exporter är signerade av diariet, och en återställning vägrar en kopia som
diariet inte själv gjorde (säkerhetsgranskningen pass 03, punkt 32). Plan: docs/plan/2026-12-11_signerade_sakerhetskopior.md.
Användaren 2026-12-11: gör kontrollen."""
import base64
import json
import os
import shutil
import sqlite3
import tarfile
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _post(client, data):
    return client.post("/api/sakerhetskopia/jobb", content=urlencode(data),
                       headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"),
                                "Content-Type": "application/x-www-form-urlencoded"}, follow_redirects=False)


def _redo(client, tmp_path):
    logga_in(client, "SYSADMIN")
    for k, v in (("backup_mapp", str(tmp_path / "kopior")), ("backup_skicka", "0")):
        r = client.post("/api/sakerhetskopia/installning", content=urlencode({k: v}),
                        headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"),
                                 "Content-Type": "application/x-www-form-urlencoded"})
        assert r.status_code == 200, r.text
    return tmp_path / "kopior"


def _senaste(db, typ):
    return rader(db, f"SELECT json_extract(resultat, '$.kopia') FROM jobb WHERE typ = '{typ}' ORDER BY id DESC LIMIT 1") \
        if typ == "KOPIA" else rader(db, "SELECT json_extract(resultat, '$.namn') FROM jobb WHERE typ = 'EXPORT' "
                                         "ORDER BY id DESC LIMIT 1")


def _lita_pa(gammal_db, ny_mapp):
    """Det den som sköter servern gör på en ny server: lägger den gamla serverns publika nyckel i betrodda-nycklar."""
    from diarium import signatur
    os.makedirs(os.path.join(ny_mapp, "betrodda-nycklar"), exist_ok=True)
    with open(os.path.join(ny_mapp, "betrodda-nycklar", "gamla-servern"), "w", encoding="utf-8") as f:
        f.write(signatur.publik_nyckel(gammal_db) + "\n")


def _sista_fel(db):
    return rader(db, "SELECT status || ' ' || COALESCE(fel, '') FROM jobb WHERE typ = 'ATERSTALL' ORDER BY id DESC LIMIT 1")


def _exportmapp(db):
    from diarium import backup
    from diarium.db import connect
    c = connect(db)
    try:
        return os.path.join(backup.export_mapp(c), _senaste(db, "EXPORT"))
    finally:
        c.close()


def _andra_db(path):
    """Det en angripare med skrivrätt i mappen gör: ändrar innehållet utan att röra loggkedjan."""
    c = sqlite3.connect(path)
    c.execute("INSERT INTO arende (arende_nr, rubrik, oppnad_at) VALUES ('2099-0666', 'Planterat', '2099-01-01')")
    c.commit()
    c.close()


def test_s1_nyckeln_ligger_bredvid_databasen_och_inte_i_kopian(env, tmp_path, monkeypatch):
    from diarium import db as db_mod
    client, db = env
    mapp = _redo(client, tmp_path)
    monkeypatch.setattr(db_mod, "FAST_TEST_DB", False)  # WAL som i drift (testerna kör annars med journal i minnet)
    c = sqlite3.connect(db)
    c.execute("PRAGMA journal_mode=WAL")
    c.close()
    assert _post(client, {"typ": "KOPIA"}).status_code in (200, 204)
    # Ändrat medvetet (2026-12-12, plan 2026-12-11_nyckelstatus_och_namngivna_elever 1.2–1.3): nyckeln är nu ett
    # Ed25519-nyckelpar i kopia-signeringsnyckel. Samma krav: bredvid databasen, bara ägaren, aldrig i kopian.
    nyckel = os.path.join(os.path.dirname(os.path.abspath(db)), "kopia-signeringsnyckel")
    assert os.path.exists(nyckel)
    assert oct(os.stat(nyckel).st_mode)[-3:] == "600"
    innehall = open(nyckel, "rb").read()
    assert len(innehall) >= 32
    kopia = mapp / _senaste(db, "KOPIA")
    assert sorted(os.listdir(kopia)) == ["KONTROLL.json", "SIGNATUR", "diarium.db", "filer"]
    for rot, _, filer in os.walk(kopia):
        assert "kopia-signeringsnyckel" not in filer and "kopia-nyckel" not in filer
        for namn in filer:
            assert innehall not in open(os.path.join(rot, namn), "rb").read()


def test_s2_kopia_och_export_far_signatur(env, tmp_path):
    from diarium import export
    client, db = env
    mapp = _redo(client, tmp_path)
    assert _post(client, {"typ": "KOPIA"}).status_code in (200, 204)
    assert _post(client, {"typ": "EXPORT", "krypterad": "0"}).status_code in (200, 204)
    kopia = mapp / _senaste(db, "KOPIA")
    exp = _exportmapp(db)
    for m in (kopia, exp):
        # Ändrat medvetet (2026-12-12, plan 2026-12-11_nyckelstatus_och_namngivna_elever 1.2–1.3): "ed25519 <publik> <signatur>",
        # en Ed25519-signatur är 64 byte.
        typ, publik, sig = open(os.path.join(m, "SIGNATUR"), encoding="utf-8").read().split()
        assert typ == "ed25519" and len(base64.b64decode(sig)) == 64 and len(base64.b64decode(publik)) == 32
    assert "SIGNATUR" not in open(os.path.join(exp, "MANIFEST.sha256"), encoding="utf-8").read()
    assert export.kontrollera_export(exp)["ok"]


def test_s3_andrad_kopia_vagras_pa_sidan(env, tmp_path):
    client, db = env
    mapp = _redo(client, tmp_path)
    assert _post(client, {"typ": "KOPIA"}).status_code in (200, 204)
    namn = _senaste(db, "KOPIA")
    kopia = mapp / namn
    _andra_db(kopia / "diarium.db")
    from diarium.sakerhetskopia import kontrollera
    assert kontrollera(str(kopia))["ok"], "kopian ser hel ut för den gamla kontrollen"

    r = _post(client, {"typ": "ATERSTALL", "kopia": namn, "bekraftelse": "ÅTERSTÄLL"})
    assert r.status_code in (200, 204), r.text
    fel = _sista_fel(db)
    assert fel.startswith("FEL ") and "inte gjord av det här diariet" in fel, fel
    assert rader(db, "SELECT COUNT(*) FROM arende WHERE arende_nr = '2099-0666'") == 0
    assert "inte gjord av det här diariet" in BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser").get_text()

    # Utan signatur, och med en annan servers signatur: samma sak.
    for gor in (lambda: os.remove(kopia / "SIGNATUR"), lambda: (kopia / "SIGNATUR").write_text("ab" * 32)):
        gor()
        _post(client, {"typ": "ATERSTALL", "kopia": namn, "bekraftelse": "ÅTERSTÄLL"})
        assert _sista_fel(db).startswith("FEL ")
        assert rader(db, "SELECT COUNT(*) FROM arende WHERE arende_nr = '2099-0666'") == 0

    # En orörd kopia går att läsa in som förut.
    assert _post(client, {"typ": "KOPIA"}).status_code in (200, 204)
    _post(client, {"typ": "ATERSTALL", "kopia": _senaste(db, "KOPIA"), "bekraftelse": "ÅTERSTÄLL"})
    assert _sista_fel(db).strip() == "KLAR"


def test_s3_andrad_export_vagras_pa_sidan(env, tmp_path):
    from diarium import export
    client, db = env
    _redo(client, tmp_path)
    assert _post(client, {"typ": "EXPORT", "krypterad": "0"}).status_code in (200, 204)
    namn = _senaste(db, "EXPORT")
    exp = _exportmapp(db)
    fil = os.path.join(exp, "tabeller", "arende.json")
    rad = json.load(open(fil, encoding="utf-8"))
    rad.append({**rad[0], "id": 99999, "arende_nr": "2099-0666", "rubrik": "Planterat"})
    json.dump(rad, open(fil, "w", encoding="utf-8"), ensure_ascii=False)
    os.remove(os.path.join(exp, "MANIFEST.sha256"))
    export._skriv_manifest(exp)  # angriparen räknar om kontrollsummorna
    assert export.kontrollera_export(exp)["ok"]

    _post(client, {"typ": "ATERSTALL", "export": namn, "bekraftelse": "ÅTERSTÄLL"})
    fel = _sista_fel(db)
    assert fel.startswith("FEL ") and "inte gjord av det här diariet" in fel, fel
    assert rader(db, "SELECT COUNT(*) FROM arende WHERE arende_nr = '2099-0666'") == 0


def test_s3_provlasning_vagrar_osignerad_kopia(env, tmp_path):
    from diarium import sakerhetskopia as sk
    client, db = env
    mapp = _redo(client, tmp_path)
    assert _post(client, {"typ": "KOPIA"}).status_code in (200, 204)
    kopia = str(mapp / _senaste(db, "KOPIA"))
    assert sk.provlas(kopia, db)["ok"]
    os.remove(os.path.join(kopia, "SIGNATUR"))
    res = sk.provlas(kopia, db)
    assert not res["ok"] and any("inte signerad" in f for f in res["fel"]), res


def test_s4_uppladdad_export_signeras_och_gar_att_lasa_in(env, tmp_path):
    """En export från en annan server (annan nyckel) laddas upp av systemadministratören och går sedan att läsa in."""
    import io
    client, db = env
    _redo(client, tmp_path)
    assert _post(client, {"typ": "EXPORT", "krypterad": "0"}).status_code in (200, 204)
    namn = _senaste(db, "EXPORT")
    exp = _exportmapp(db)
    (tmp_path / "ut").mkdir()
    flyttad = shutil.move(exp, tmp_path / "ut" / namn)
    (tmp_path / "ut" / namn / "SIGNATUR").write_text("cd" * 32)  # en annan servers signatur
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        t.add(flyttad, arcname=namn)
    r = client.post("/api/sakerhetskopia/ladda-upp-export", files={"fil": (f"{namn}.tar.gz", buf.getvalue(), "application/gzip")},
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)
    assert r.status_code == 204, r.text
    _post(client, {"typ": "ATERSTALL", "export": namn, "bekraftelse": "ÅTERSTÄLL"})
    assert _sista_fel(db).strip() == "KLAR"


def test_s5_kommandoraden_kraver_signatur_utom_med_flaggan(env, tmp_path, capsys):
    from diarium import export, sakerhetskopia as sk
    client, db = env
    mapp = _redo(client, tmp_path)
    assert _post(client, {"typ": "KOPIA"}).status_code in (200, 204)
    assert _post(client, {"typ": "EXPORT", "krypterad": "0"}).status_code in (200, 204)
    kopia = str(mapp / _senaste(db, "KOPIA"))
    exp = _exportmapp(db)
    ny = tmp_path / "ny"

    # En ny server utan nyckeln: vägras.
    assert sk.main(["--aterlas", kopia, "--db", str(ny / "d.db"), "--filer", str(ny / "obj")]) == 1
    # Ändrat medvetet (2026-12-12, plan 2026-12-11_nyckelstatus_och_namngivna_elever 1.2–1.3): felet pekar på mappen betrodda-nycklar.
    assert "betrodda-nycklar" in capsys.readouterr().err
    assert export.main_import([exp, "--db", str(ny / "e.db"), "--filer", str(ny / "obj")]) == 1
    assert not (ny / "d.db").exists() and not (ny / "e.db").exists()

    # Med den gamla serverns publika nyckel i betrodda-nycklar: går. Ändrat medvetet (2026-12-12, plan 2026-12-11_nyckelstatus_och_namngivna_elever 1.2–1.3): 
    # förut kopierades den hemliga kopia-nyckel.
    ny.mkdir(exist_ok=True)
    _lita_pa(db, ny)
    assert sk.main(["--aterlas", kopia, "--db", str(ny / "d.db"), "--filer", str(ny / "obj")]) == 0
    assert json.loads(capsys.readouterr().out)["signatur"] == "ok"
    assert export.main_import([exp, "--db", str(ny / "e.db"), "--filer", str(ny / "obj")]) == 0
    capsys.readouterr()

    # En osignerad kopia: bara med --godta-osignerad, och det syns i svaret.
    os.remove(os.path.join(kopia, "SIGNATUR"))
    assert sk.main(["--aterlas", kopia, "--db", str(ny / "f.db"), "--filer", str(ny / "obj")]) == 1
    assert sk.main(["--aterlas", kopia, "--db", str(ny / "f.db"), "--filer", str(ny / "obj"), "--godta-osignerad"]) == 0
    assert json.loads(capsys.readouterr().out)["signatur"] == "inte kontrollerad"
    os.remove(os.path.join(exp, "SIGNATUR"))
    assert export.main_import([exp, "--db", str(ny / "g.db"), "--filer", str(ny / "obj")]) == 1
    assert export.main_import([exp, "--db", str(ny / "g.db"), "--filer", str(ny / "obj"), "--godta-osignerad"]) == 0
