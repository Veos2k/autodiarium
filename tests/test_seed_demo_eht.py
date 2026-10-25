"""Demons elevärenden (seed_demo_eht.py) går att skapa med dagens arbetsgång. Användaren 2026-10-25: "Du borde ta bort
allt och fylla på med relevanta handlingar i systemet." Testet ser till att demon går att återställa också när
arbetsgången ändras igen."""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(__file__))
from seed_demo import seed_kopia  # noqa: E402


def test_demons_elevarenden(tmp_path, monkeypatch, seedmall):
    monkeypatch.setenv("LOCAL_LLM_URL", "http://127.0.0.1:9")
    for k in ("DIARIUM_DB", "DIARIUM_STORE", "DIARIUM_DEMO"):
        monkeypatch.setenv(k, os.environ.get(k, ""))
    db = seed_kopia(str(tmp_path), seedmall)
    from seed_demo_eht import fyll
    assert fyll(str(tmp_path)) == (6, 2)
    c = sqlite3.connect(db)
    rad = lambda sql: c.execute(sql).fetchall()  # noqa: E731
    assert rad("SELECT COUNT(*) FROM arende WHERE rubrik = 'Kränkande behandling – åk 4B'") == [(0,)], \
        "det gamla kränkningsärendet i diariet är borta"
    assert rad("SELECT typ, status FROM arende WHERE typ IN ('KRANKNING', 'FRANVARO', 'ELEVHALSA') ORDER BY id") == [
        ("KRANKNING", "AVSLUTAD"), ("KRANKNING", "OPPEN"), ("KRANKNING", "OPPEN"), ("KRANKNING", "AVSLUTAD"),
        ("FRANVARO", "OPPEN"), ("ELEVHALSA", "OPPEN")]
    # Löst på plats: inget steg Anmäl till huvudmannen. Upprepad: steget väntar på rektorn.
    steg = dict(rad("SELECT a.rubrik, GROUP_CONCAT(u.mall) FROM arende a JOIN arende_uppgift u ON u.arende_id = a.id "
                    "WHERE u.mall = 'ANMAL_HUVUDMAN' GROUP BY a.id"))
    assert "Kränkande behandling, åk 7, korridoren" not in steg and "Kränkande behandling, åk 7, rasterna" in steg
    assert ("LARM",) in rad("SELECT sort FROM huvudman_anmalan")
    assert rad("SELECT COUNT(*) FROM fil WHERE handling_id NOT IN (SELECT id FROM handling)") == [(0,)]
    assert rad("SELECT name FROM sqlite_master WHERE name = 'tg_fil_no_delete'"), "filskyddet är på igen"
