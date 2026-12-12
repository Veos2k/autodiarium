"""Signatur med nyckelpar (Ed25519) och betrodda nycklar (docs/plan/2026-12-11_nyckelstatus_och_namngivna_elever.md,
1.2–1.3). Användaren 2026-12-12: gör det.

Den publika nyckeln räcker för att kontrollera en kopia och är inte hemlig. På en ny server läggs den gamla serverns
publika nyckel i betrodda-nycklar; det görs bara på servern, aldrig från webbsidan. Kopior med den gamla HMAC-signaturen
kontrolleras fortfarande med kopia-nyckel under övergången."""
import hashlib
import hmac
import os

from bs4 import BeautifulSoup

from test_signerade_kopior import _lita_pa, _post, _redo, _senaste, _sista_fel
from test_ui_flows import env, logga_in, rader  # noqa: F401


def _ny_kopia(client, db, mapp):
    assert _post(client, {"typ": "KOPIA"}).status_code in (200, 204)
    return mapp / _senaste(db, "KOPIA")


def _annan_server(tmp_path):
    """En kopia gjord på en annan server: en egen databas med ett eget nyckelpar."""
    from diarium import signatur
    annan = tmp_path / "annan"
    annan.mkdir()
    return str(annan / "d.db"), signatur


def test_e1_kopia_fran_annan_server_godtas_forst_nar_nyckeln_ar_betrodd(env, tmp_path):
    client, db = env
    mapp = _redo(client, tmp_path)
    kopia = _ny_kopia(client, db, mapp)
    annan_db, signatur = _annan_server(tmp_path)
    signatur.signera(str(kopia), annan_db)  # som om kopian var gjord på den andra servern

    r = _post(client, {"typ": "ATERSTALL", "kopia": kopia.name, "bekraftelse": "ÅTERSTÄLL"})
    assert r.status_code in (200, 204), r.text
    fel = _sista_fel(db)
    assert fel.startswith("FEL ") and "betrodda-nycklar" in fel, fel

    _lita_pa(annan_db, os.path.dirname(os.path.abspath(db)))
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    li = next(li for li in s.select("li.kopia") if kopia.name in li.get_text())
    assert li.select_one(".kopia-nyckel").get_text(strip=True) == "Betrodd nyckel"
    _post(client, {"typ": "ATERSTALL", "kopia": kopia.name, "bekraftelse": "ÅTERSTÄLL"})
    assert _sista_fel(db).strip() == "KLAR"


def test_e1_publik_nyckel_racker_inte_for_att_forfalska(env, tmp_path):
    """Den som bara har den publika nyckeln (den är inte hemlig) kan inte signera en ändrad kopia."""
    from diarium import signatur
    client, db = env
    kopia = _ny_kopia(client, db, _redo(client, tmp_path))
    with open(kopia / "diarium.db", "ab") as f:
        f.write(b"x")
    typ, publik, sig = (kopia / "SIGNATUR").read_text().split()
    (kopia / "SIGNATUR").write_text(f"{typ} {publik} {sig[:-4]}AAA=\n")
    try:
        signatur.kontrollera(str(kopia), db)
        raise AssertionError("ändrad kopia godtogs")
    except OSError as e:
        assert "ändrad eller inte gjord av det här diariet" in str(e)


def test_e2_gammal_hmac_kopia_godtas_under_overgangen(env, tmp_path):
    from diarium import signatur
    client, db = env
    mapp = _redo(client, tmp_path)
    kopia = _ny_kopia(client, db, mapp)
    gammal = os.path.join(os.path.dirname(os.path.abspath(db)), "kopia-nyckel")
    # En kopia signerad som före 2026-12-12: HMAC-SHA256 med kopia-nyckel.
    with open(gammal, "w") as f:
        f.write("cd" * 32 + "\n")
    (kopia / "SIGNATUR").write_text(hmac.new(("cd" * 32).encode(), signatur._innehall(str(kopia)),
                                             hashlib.sha256).hexdigest() + "\n")
    signatur.kontrollera(str(kopia), db)
    _post(client, {"typ": "ATERSTALL", "kopia": kopia.name, "bekraftelse": "ÅTERSTÄLL"})
    assert _sista_fel(db).strip() == "KLAR"

    os.remove(gammal)
    _post(client, {"typ": "ATERSTALL", "kopia": kopia.name, "bekraftelse": "ÅTERSTÄLL"})
    fel = _sista_fel(db)
    assert fel.startswith("FEL ") and "gamla sättet" in fel, fel


def test_e3_sidan_visar_nycklarna_men_kan_inte_lagga_till(env, tmp_path):
    from diarium import signatur
    client, db = env
    _ny_kopia(client, db, _redo(client, tmp_path))
    annan_db, _ = _annan_server(tmp_path)
    signatur.publik_nyckel(annan_db, skapa=True)
    _lita_pa(annan_db, os.path.dirname(os.path.abspath(db)))
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    assert s.find(id="publik-nyckel").get_text(strip=True) == signatur.publik_nyckel(db)
    assert signatur.publik_nyckel(annan_db) in s.find(id="betrodda-nycklar").get_text()
    # Ingen form på sidan tar emot en nyckel: bara visning.
    for form in s.find_all("form"):
        assert "betrodd" not in (form.get("hx-post") or form.get("action") or "")
        assert not form.find(attrs={"name": lambda n: n and "betrodd" in n})
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        assert client.get("/sakerhetskopia").status_code == 403


def test_e4_kommandoraden_skriver_ut_publika_nyckeln(env, capsys, monkeypatch):
    from diarium import sakerhetskopia as sk, signatur
    _, db = env
    monkeypatch.setenv("DIARIUM_DB", db)
    assert sk.main(["--publik-nyckel"]) == 0
    assert capsys.readouterr().out.strip() == signatur.publik_nyckel(db)
