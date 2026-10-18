"""M15: inloggningskoder sparas som HMAC när DIARIUM_KOD_NYCKEL är satt (slutgranskningen 2026-10-17)."""
import hashlib
import sqlite3

from diarium import auth


def _db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE anvandare (id INTEGER PRIMARY KEY, namn TEXT, roll TEXT, aktiv INT, far_besluta INT,"
              " delegation_ref TEXT, token_hash TEXT)")
    return c


def test_utan_nyckel_ar_det_sha256(monkeypatch):
    monkeypatch.delenv("DIARIUM_KOD_NYCKEL", raising=False)
    assert auth.kod_hash("hemlig-kod") == hashlib.sha256(b"hemlig-kod").hexdigest()


def test_med_nyckel_hmac_och_gammal_hash_byts(monkeypatch):
    c = _db()
    c.execute("INSERT INTO anvandare VALUES (1, 'Rita', 'ADMIN', 1, 0, NULL, ?)", (hashlib.sha256(b"hemlig-kod").hexdigest(),))
    monkeypatch.setenv("DIARIUM_KOD_NYCKEL", "nyckel-1")
    ny = auth.kod_hash("hemlig-kod")
    assert ny != hashlib.sha256(b"hemlig-kod").hexdigest()
    assert auth.fran_kod(c, "hemlig-kod")["namn"] == "Rita"
    assert c.execute("SELECT token_hash FROM anvandare").fetchone()[0] == ny
    assert auth.fran_kod(c, "fel-kod") is None
    monkeypatch.setenv("DIARIUM_KOD_NYCKEL", "nyckel-2")
    assert auth.fran_kod(c, "hemlig-kod") is None  # annan nyckel: koden gäller inte
