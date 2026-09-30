"""Gate (senior): miljövariablerna betyder samma sak överallt. Förut läste sex ställen filförrådet från "obj" när
DIARIUM_STORE saknades (resten från data/objects), och Skapa visade skannern som inte inställd fast DIARIUM_SCAN_DIR var satt."""
import glob
import os
import re

SRC = os.path.join(os.path.dirname(__file__), "..", "src", "diarium")


def test_filforradet_har_ett_standardvarde():
    for f in glob.glob(os.path.join(SRC, "*.py")):
        for m in re.findall(r'environ\.get\("DIARIUM_STORE", "([^"]*)"\)', open(f, encoding="utf-8").read()):
            assert m == "data/objects", (os.path.basename(f), m)


def test_databasen_har_ett_standardvarde():
    for f in glob.glob(os.path.join(SRC, "*.py")):
        for m in re.findall(r'environ\.get\("DIARIUM_DB", "([^"]*)"\)', open(f, encoding="utf-8").read()):
            assert m == "data/diarium.db", (os.path.basename(f), m)


def test_skannern_aktiv_med_diarium_scan_dir(monkeypatch):
    from diarium.kallor import Skanner
    monkeypatch.delenv("DIARIUM_SCAN_DIR", raising=False)
    assert Skanner().status == "EJ_INSTALLD"
    monkeypatch.setenv("DIARIUM_SCAN_DIR", "/tmp")
    assert Skanner().status == "AKTIV"


def test_relativ_databas_galler_fran_mappen(tmp_path, monkeypatch):
    """Webbservern och kommandona hittar samma databas när DIARIUM_DB är relativ (förut letade webbservern i src/)."""
    from diarium.db import db_sokvag
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DIARIUM_DB", raising=False)
    assert db_sokvag() == str(tmp_path / "data" / "diarium.db")
    monkeypatch.setenv("DIARIUM_DB", "x/d.db")
    assert db_sokvag() == str(tmp_path / "x" / "d.db")
    from diarium import api
    import inspect
    assert "__file__" not in inspect.getsource(api.get_db)
