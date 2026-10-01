"""Gate (senior): sökintyget (användarens beslut 2026-10-01).

Den som samlade handlingarna intygar var hen har sökt. Beslutsfattaren behöver då inte kryssa i det själv. Har ingen
intygat, intygar beslutsfattaren i eget namn. Beslutet sparar vem som sökte, när, var och hur många handlingar som
lades till efter sökningen."""
import json
import sqlite3

import pytest


@pytest.fixture
def miljo(tmp_path, monkeypatch):
    monkeypatch.setenv("DIARIUM_DB", str(tmp_path / "d.db"))
    monkeypatch.setenv("DIARIUM_STORE", str(tmp_path / "obj"))
    from diarium.db import connect, init_db
    from diarium.store import get_store
    c = connect(str(tmp_path / "d.db"))
    init_db(c)
    c.row_factory = sqlite3.Row
    with c:
        rita = c.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES ('Rita', 'ADMIN', 'x1')").lastrowid
        bo = c.execute("INSERT INTO anvandare (namn, roll, token_hash, far_besluta) VALUES ('Bo', 'BESLUTSFATTARE', 'x2', 1)").lastrowid
    return c, get_store(), rita, bo


def _begaran(c, store):
    from diarium import service as s
    from diarium.intake import ingest
    hid = ingest(c, store, "Protokoll från elevrådet.".encode(), "protokoll.txt", "text/plain", kanal="UPLOAD")
    bid, _ = s.begaran_skapa(c, text="Elevrådets protokoll", kanal="TELEFON", typ="TF", handling_ids=[hid])
    fil = c.execute("SELECT id FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,)).fetchone()[0]
    return bid, fil


def _besluta(c, store, bid, fil, bo, andra_system):
    from diarium import service as s
    user = {"id": bo, "namn": "Bo", "roll": "BESLUTSFATTARE", "kan_besluta": True}
    lista = {"lagrum_varje_ruta": 1, "resten_lamnas_ut": 1, **({"andra_system": 1} if andra_system else {})}
    beslut_id, _ = s.beslut_fatta(c, store, bid, "UTLAMNANDE", [fil], [], [], "", user, "EPOST", {"checklista": lista})
    return json.loads(c.execute("SELECT omfattning FROM beslut WHERE id = ?", (beslut_id,)).fetchone()[0])


def test_intygad_sokning_racker_for_beslutet(miljo):
    c, store, rita, bo = miljo
    bid, fil = _begaran(c, store)
    with c:
        c.execute("UPDATE begaran SET sokning_intygad_av = ?, sokning_intygad_at = '2026-10-01T09:00:00+02:00', "
                  "sokning_platser = '[\"E-post\", \"Papper\"]' WHERE id = ?", (rita, bid))
        c.execute("UPDATE begaran_handling SET tillagd_at = '2026-10-01T10:00:00+02:00' WHERE begaran_id = ?", (bid,))
    sok = _besluta(c, store, bid, fil, bo, andra_system=False)["sokning"]
    assert sok["av"] == "Rita" and sok["platser"] == ["E-post", "Papper"] and sok["at"].startswith("2026-10-01T09")
    assert sok["tillagda_efter"] == 1, "en handling lades till efter sökningen"


def test_utan_intyg_maste_beslutsfattaren_intyga_sjalv(miljo):
    c, store, rita, bo = miljo
    bid, fil = _begaran(c, store)
    with pytest.raises(ValueError, match="andra system"):
        _besluta(c, store, bid, fil, bo, andra_system=False)
    sok = _besluta(c, store, bid, fil, bo, andra_system=True)["sokning"]
    assert sok["av"] == "Bo"
    assert c.execute("SELECT sokning_intygad_av FROM begaran WHERE id = ?", (bid,)).fetchone()[0] == bo
