"""Läget syns direkt på ärendet (U14 och U15 i docs/plan/2026-11-14_utseende.md, användaren 2026-11-15): en liten
etikett under rubriken som säger Avslutat (med datum) eller Pågår. Via HTTP (T1), med text och inte bara färg (F5, T4)."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_anonyma_elevarenden import _avslutat_elevarende, ai, html  # noqa: E402,F401
from test_elevarende_p0 import cid, env, logga_in, rader, skapa_elevarende  # noqa: E402,F401
from test_huvudman_ansvar import anmalt_arende  # noqa: E402


def lage(s):
    ruta = s.select_one("main #arende-lage")
    assert ruta is not None and ruta.get("role") == "status"
    return ruta


def test_oppet_elevarende_visar_pagar_och_avslutat_visar_avslutat(env, ai):
    client, db = env
    logga_in(client, "EHT")
    oppet = skapa_elevarende(client)
    ruta = lage(html(client, f"/eht/arenden/{oppet}"))
    assert "pagar" in ruta["class"] and "Pågår" in ruta.get_text() and "Avslutat" not in ruta.get_text()
    aid, _ = _avslutat_elevarende(client, db)
    datum = rader(db, "SELECT substr(avslutad_at, 1, 10) FROM arende WHERE id = ?", (aid,))
    for vag in (f"/eht/arenden/{aid}", f"/arenden/{aid}"):
        logga_in(client, "BESLUTSFATTARE")
        ruta = lage(html(client, vag))
        assert "klar" in ruta["class"] and "Avslutat" in ruta.get_text() and datum in ruta.get_text(), vag
    for roll in ("HUVUDMAN", "REVISOR"):
        logga_in(client, roll)
        ruta = lage(html(client, f"/elevarenden/{aid}"))
        assert "klar" in ruta["class"] and "Avslutat" in ruta.get_text() and datum in ruta.get_text(), roll


def test_diariets_oppna_arende_visar_pagar(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = rader(db, "SELECT id FROM arende WHERE avslutad_at IS NULL AND typ = 'ARENDE' ORDER BY id LIMIT 1")
    ruta = lage(html(client, f"/arenden/{aid}"))
    assert "pagar" in ruta["class"] and "Pågår" in ruta.get_text()


def test_huvudmannen_ser_att_arendet_pagar(env):
    client, db = env
    aid, rid = anmalt_arende(client, db)
    logga_in(client, "HUVUDMAN")
    ruta = lage(html(client, f"/huvudman/{rid}"))
    assert "pagar" in ruta["class"] and "Pågår" in ruta.get_text()
