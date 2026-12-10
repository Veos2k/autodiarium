"""Rättelser efter granskningen pa2 (2026-12-10): personnummer utan streck, länkar i mejl, loggkedjan och schemat
när flera tjänster skriver samtidigt."""
import multiprocessing as mp
import os
import sqlite3


def test_personnummer_utan_streck_stoppas_i_beskrivningen():
    from diarium.service import validate_beskrivning
    for pnr in ("9001011234", "199001011234", "900101-1234", "19900101-1234"):
        assert "beskrivning innehåller personnummer" in validate_beskrivning(f"Brev om elev {pnr}"), pnr
    assert validate_beskrivning("Protokoll styrelsemöte 2026-05-12, dnr 2026-0009") == []


def test_lankar_i_mejl_anvander_adressen_fran_servern(monkeypatch, tmp_path):
    from diarium import db, eht
    monkeypatch.setenv("DIARIUM_DB", str(tmp_path / "d.db"))
    monkeypatch.setenv("DIARIUM_PUBLIK_URL", "https://diarium.skolan.example/")
    assert eht._lank("/komplettera/abc") == "https://diarium.skolan.example/komplettera/abc"


def _oppna(path):
    from diarium import db
    db.connect(path).close()


def test_en_annan_tjanst_kan_inte_skriva_mellan_lasningen_och_raden_i_loggen(tmp_path, monkeypatch):
    """Tjänst B läser den sista hashen. Om tjänst A då hinner skriva en rad, får båda samma föregångare och kedjan
    delar sig. B ska alltså låsa databasen för skrivning innan den läser."""
    from diarium import db
    path = str(tmp_path / "d.db")
    a, b = db.connect(path), db.connect(path)
    a.execute("PRAGMA busy_timeout=100")
    las = db.get_last_hash

    def las_och_lat_a_skriva(conn):
        h = las(conn)
        if conn is b:
            try:
                db.logg(a, "SYSTEM", "A skriver emellan", tabell="test", rad_id=1)
                a.commit()
            except sqlite3.OperationalError:
                a.rollback()  # B har låset: A får vänta, och kedjan håller
        return h

    monkeypatch.setattr(db, "get_last_hash", las_och_lat_a_skriva)
    db.logg(b, "SYSTEM", "B", tabell="test", rad_id=2)
    b.commit()
    monkeypatch.setattr(db, "get_last_hash", las)
    ok, brott = db.verifiera_kedja(b)
    assert ok, brott[:3]


def test_atta_processer_som_skapar_samma_nya_databas(tmp_path):
    path = str(tmp_path / "ny.db")
    ctx = mp.get_context("fork")
    ps = [ctx.Process(target=_oppna, args=(path,)) for _ in range(8)]
    [p.start() for p in ps]
    [p.join() for p in ps]
    assert [p.exitcode for p in ps] == [0] * 8
