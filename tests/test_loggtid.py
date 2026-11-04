"""Tiden först på varje rad i tjänsternas loggar (användaren 2026-11-04), men inte när journalen sätter den."""
import io
import re
import sys

from diarium import loggtid


def test_varje_ny_rad_far_tiden_ocksa_nar_raden_skrivs_i_delar(monkeypatch):
    monkeypatch.delenv("JOURNAL_STREAM", raising=False)
    ut = io.StringIO()
    s = loggtid._MedTid(ut)
    s.write("Classified handling 89\nOCR ")
    s.write("error: x\n")
    s.write("")
    rader = ut.getvalue().splitlines()
    assert len(rader) == 2
    assert all(re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", r) for r in rader), rader
    assert rader[0].endswith(" Classified handling 89") and rader[1].endswith(" OCR error: x")


def test_ingen_tid_nar_journalen_tar_emot(monkeypatch):
    monkeypatch.setenv("JOURNAL_STREAM", "8:1234")
    fore = sys.stdout
    loggtid.tidsstampla()
    assert sys.stdout is fore


def test_tidsstampla_lindar_bara_en_gang(monkeypatch):
    monkeypatch.delenv("JOURNAL_STREAM", raising=False)
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    monkeypatch.setattr(sys, "stderr", io.StringIO())
    loggtid.tidsstampla()
    forsta = sys.stdout
    loggtid.tidsstampla()
    assert sys.stdout is forsta and isinstance(forsta, loggtid._MedTid)


def test_loggare_som_redan_skriver_till_stderr_far_tiden(monkeypatch):
    import logging
    monkeypatch.delenv("JOURNAL_STREAM", raising=False)
    ut = io.StringIO()
    monkeypatch.setattr(sys, "stderr", ut)
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    logg = logging.getLogger("test_loggtid")
    h = logging.StreamHandler(ut)
    logg.addHandler(h)
    try:
        loggtid.tidsstampla()
        logg.warning("Terminating session: x")
    finally:
        logg.removeHandler(h)
    assert re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d Terminating session: x", ut.getvalue()), ut.getvalue()
