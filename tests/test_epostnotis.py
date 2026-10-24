"""E-post när något väntar (användaren 2026-10-24): personen väljer själv, mejlen har inga namn eller rubriker, nytt
mejlas en gång, och påminnelsen om det försenade kommer en gång per arbetsdag."""
import os
import sqlite3
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader, skapa_elevarende  # noqa: E402,F401

STHLM = ZoneInfo("Europe/Stockholm")


def _uid(db, roll):
    return rader(db, f"SELECT id FROM anvandare WHERE roll = '{roll}' AND aktiv = 1 ORDER BY id LIMIT 1")


def test_valet_under_mitt_konto(env):
    client, db = env
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get("/mitt-konto").text, "html.parser")
    form = s.select_one('#notiser form[hx-post="/api/konto/notiser"]')
    assert form and form.select_one("input[type=checkbox][name=epost_ny]") and form.select_one("input[type=checkbox][name=epost_paminn]")
    r = client.post("/api/konto/notiser", data={"epost_ny": "1", "epost_paminn": "1"}, headers=cid(client))
    assert r.status_code == 200
    uid = _uid(db, "EHT")
    assert sqlite3.connect(db).execute("SELECT epost_ny, epost_paminn FROM anvandare WHERE id = ?", (uid,)).fetchone() == (1, 1)
    assert client.post("/api/konto/notiser", data={"epost_ny": "ja"}, headers=cid(client)).status_code == 400
    logga_in(client, "REVISOR")
    assert not BeautifulSoup(client.get("/mitt-konto").text, "html.parser").select_one("#notiser")
    assert client.post("/api/konto/notiser", data={"epost_ny": "1"}, headers=cid(client)).status_code == 400


def test_nytt_mejlas_en_gang_utan_namn(env):
    client, db = env
    from diarium import epostnotis
    from diarium.db import connect
    logga_in(client, "EHT")
    client.post("/api/konto/notiser", data={"epost_ny": "1", "epost_paminn": "0"}, headers=cid(client))
    uid = _uid(db, "EHT")
    sqlite3.connect(db).execute("UPDATE anvandare SET epost = 'eva@skolan.example' WHERE id = ?", (uid,)).connection.commit()
    skickat = []
    nu = datetime.now(STHLM)
    conn = connect(db)
    assert epostnotis.nya(conn, nu, lambda *a: skickat.append(a)) == 0, "det som väntade redan när valet gjordes mejlas inte"
    aid = skapa_elevarende(client, "KRANKNING")
    rubrik = sqlite3.connect(db).execute("SELECT rubrik FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    assert epostnotis.nya(conn, nu, lambda *a: skickat.append(a)) == 1
    till, amne, text = skickat[0]
    assert till == "eva@skolan.example" and "nya saker väntar" in amne
    assert rubrik not in text and "Kränk" not in text, "inga rubriker eller sorter i mejlet"
    assert epostnotis.nya(conn, nu, lambda *a: skickat.append(a)) == 0, "samma sak mejlas inte igen"


def test_paminnelse_en_gang_per_arbetsdag(env):
    client, db = env
    from diarium import epostnotis
    from diarium.db import connect
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    uid = _uid(db, "EHT")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anvandare SET epost = 'eva@skolan.example', epost_paminn = 1 WHERE id = ?", (uid,))
        c.execute("UPDATE arende_uppgift SET tidsmal_at = '2026-10-01' WHERE arende_id = ?", (aid,))
    skickat = []
    conn = connect(db)
    mandag_tidigt = datetime(2026, 10, 26, 6, 0, tzinfo=STHLM)
    assert epostnotis.paminn(conn, mandag_tidigt, lambda *a: skickat.append(a)) == 0, "inte före 7.30"
    mandag = datetime(2026, 10, 26, 8, 0, tzinfo=STHLM)
    assert epostnotis.paminn(conn, mandag, lambda *a: skickat.append(a)) == 1
    assert "försenade" in skickat[0][1] and "Tidsmålet har passerat" in skickat[0][2]
    assert epostnotis.paminn(conn, mandag.replace(hour=15), lambda *a: skickat.append(a)) == 0, "en gång per dag"
    lordag = datetime(2026, 10, 31, 9, 0, tzinfo=STHLM)
    assert epostnotis.paminn(conn, lordag, lambda *a: skickat.append(a)) == 0, "bara arbetsdagar"
