"""Nyckelstatus för säkerhetskopior (docs/plan/2026-12-11_nyckelstatus_och_namngivna_elever.md, N1–N3).

En ny demodatabas eller en ny server får en ny nyckel (kopia-nyckel). Då vägras äldre kopior vid återläsning. Listan och
Idag ska säga det i förväg, inte först när någon försöker återställa."""
import os

from bs4 import BeautifulSoup

from test_signerade_kopior import _post, _redo, _senaste
from test_ui_flows import env, logga_in  # noqa: F401


def _ny_kopia(client, db, mapp):
    assert _post(client, {"typ": "KOPIA"}).status_code in (200, 204)
    return mapp / _senaste(db, "KOPIA")


def _byt_nyckel(db):
    """Det som händer vid en ny demodatabas eller en ny server: ett nytt nyckelpar bredvid databasen.
    Ändrat medvetet (2026-12-12, plan 2026-12-11_nyckelstatus_och_namngivna_elever 1.2–1.3): nyckelparet ersatte kopia-nyckel."""
    from diarium import signatur
    os.remove(signatur.nyckelfil(db))
    signatur.publik_nyckel(db, skapa=True)


def _status(client, namn):
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    li = next(li for li in s.select("li.kopia") if namn in li.get_text())
    return li.select_one(".kopia-nyckel").get_text(" ", strip=True)


def test_n1_kopian_sager_vilken_nyckel_som_gjorde_den_utan_att_avsloja_den(env, tmp_path):
    # Ändrat medvetet (2026-12-12, plan 2026-12-11_nyckelstatus_och_namngivna_elever 1.2–1.3): nyckel_id i KONTROLL.json
    # ersattes av den publika nyckeln i SIGNATUR. Samma krav: kopian säger vilken nyckel, men den hemliga syns inte.
    from diarium import signatur
    client, db = env
    kopia = _ny_kopia(client, db, _redo(client, tmp_path))
    hemlig = open(signatur.nyckelfil(db), "rb").read()
    assert open(kopia / "SIGNATUR", encoding="utf-8").read().split()[1] == signatur.publik_nyckel(db)
    for rot, _, filer in os.walk(kopia):
        for namn in filer:
            assert hemlig not in open(os.path.join(rot, namn), "rb").read()
    assert sorted(os.listdir(kopia)) == ["KONTROLL.json", "SIGNATUR", "diarium.db", "filer"]


def test_n2_listan_visar_nyckelstatus(env, tmp_path):
    client, db = env
    mapp = _redo(client, tmp_path)
    forsta = _ny_kopia(client, db, mapp)
    assert _status(client, forsta.name) == "Signerad här"
    # En kopia från före N1: HMAC-signerad, utan nyckel_id. Ändrat medvetet (2026-12-12, plan 2026-12-11_nyckelstatus_och_namngivna_elever 1.2–1.3): 
    # en sådan kopia görs nu genom att skriva en gammal signatur.
    (forsta / "SIGNATUR").write_text("ab" * 32 + "\n")
    assert _status(client, forsta.name).startswith("Signerad")
    assert "Signerad här" not in _status(client, forsta.name)
    andra = _ny_kopia(client, db, mapp)
    _byt_nyckel(db)
    assert _status(client, andra.name).startswith("Annan nyckel")
    os.remove(andra / "SIGNATUR")
    assert _status(client, andra.name).startswith("Inte signerad")
    # Krypterade kopior och kopior utan signatur visar inget om de inte är i huset.
    tredje = _ny_kopia(client, db, mapp)
    assert _status(client, tredje.name) == "Signerad här"


def test_n3_idag_varnar_nar_senaste_kopian_har_annan_nyckel(env, tmp_path):
    client, db = env
    mapp = _redo(client, tmp_path)
    _ny_kopia(client, db, mapp)

    def punkter(roll="SYSADMIN"):
        logga_in(client, roll)
        ag = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
        return ag.get_text(" ", strip=True)

    assert "annan nyckel" not in punkter()
    _byt_nyckel(db)
    text = punkter()
    assert "Den senaste säkerhetskopian är gjord med en annan nyckel" in text
    # Registratorn ser inte systemets punkter.
    assert "annan nyckel" not in punkter("ADMIN")
    logga_in(client, "SYSADMIN")
    _ny_kopia(client, db, mapp)
    assert "annan nyckel" not in punkter()
