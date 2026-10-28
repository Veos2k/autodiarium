"""Användaren 2026-10-28: handlingar som elevhälsans formulär skapar godkänns automatiskt, också när inställningen
auto_godkann är av. Registratorn behöver inte granska dem. Andra handlingar i elevärendet (anmälan på webben) och
handlingar i diariet granskas som förut, och det öppna diariet kräver fortfarande en människas godkännande.
Via HTTP (AGENTS.md T1); AI-stödets klassning anropas direkt som i test_auto_godkann.py."""
import json
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht_formular import INFORMERA, nytt_krankningsarende, skicka, uppgift  # noqa: E402


def _ai_klassar(db, hid):
    from diarium.db import connect
    from diarium.service import klassa
    c = connect(db)
    try:
        klassa(c, hid, "inkommen_handling", "FORE_2027", "3.3", "UPPRATTAD", "2026-10-20", "", "", "AI-stödets rubrik",
               aktor=("AI", "AI"))
    finally:
        c.close()


def _att_granska(client):
    return BeautifulSoup(client.get("/").text, "html.parser").find(id="granska-kort")


def test_formularets_handling_godkanns_automatiskt(env):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "INFORMERA_REKTOR")
    assert skicka(client, aid, uid, INFORMERA).status_code in (200, 204)
    hid = json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (uid,)))["handling_id"]
    assert rader(db, "SELECT COUNT(*) FROM installning WHERE nyckel = 'auto_godkann' AND varde = 'pa'") == 0, "inställningen är av"
    logga_in(client, "ADMIN")
    assert _att_granska(client).find("a", href=f"/handlingar/{hid}"), "innan AI-stödet har klassat den väntar den"
    _ai_klassar(db, hid)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    h = c.execute("SELECT granskad_av, auto_godkand_at, beskrivning FROM handling WHERE id = ?", (hid,)).fetchone()
    assert h["granskad_av"] == "AI-stödet (automatiskt)" and h["auto_godkand_at"]
    assert h["beskrivning"] == "Dokumentation av kränkande behandling", "AI-stödet skriver inte över formulärets rubrik"
    orsak = c.execute("SELECT orsak FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND efter LIKE '%automatiskt%'",
                      (str(hid),)).fetchone()[0]
    assert "Formulär i elevärende" in orsak
    # Registratorn har den inte under Att granska.
    assert not _att_granska(client).find("a", href=f"/handlingar/{hid}")


def test_anmalan_och_diariets_handlingar_granskas_som_forut(env, monkeypatch):
    from test_eht_anmal import _skicka, falsk_ai
    client, db = env
    falsk_ai(monkeypatch)
    aid = _skicka(client, db)
    hid = rader(db, "SELECT id FROM handling WHERE arende_id = ?", (aid,))
    _ai_klassar(db, hid)
    assert rader(db, "SELECT granskad_av FROM handling WHERE id = ?", (hid,)) is None, "anmälan på webben granskas av en människa"
    logga_in(client, "ADMIN")
    assert _att_granska(client).find("a", href=f"/handlingar/{hid}")
