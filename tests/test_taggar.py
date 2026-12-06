"""Tester för taggar.json, tagg_liknar, databas-seed/migrering, agentens enum-schema och godkännande av taggförslag.

Samlar tidigare test_taggar.py, test_tagg_kalla.py och test_agent_tags.py."""
import os
import re
import sqlite3

import diarium.katalog as katalog
import diarium.service as service
from test_ai_forslag import _anteckning, _db, _h
from test_ui_flows import env, logga_in  # noqa: F401

BASE = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "content", "taggar.json")
FACETTER = {"dokumenttyp", "amne", "verksamhet", "process", "atgard", "kanal", "sekretess", "larm", "motpart"}


def test_taggar_json_struktur_liknar_och_agent_schema():
    """Struktur, slugs, namn, beskrivningar, facetter, dubbletter, tagg_liknar och klassa_schema-enum."""
    from diarium.agent import klassa_schema

    assert os.path.exists(BASE)
    taggar = katalog.ladda_taggar()
    assert len(taggar) >= 120
    slugs = [t["slug"] for t in taggar]
    assert len(slugs) == len(set(slugs)), "Dubbletter i slugs"
    for tagg in taggar:
        assert re.fullmatch(r"[a-z0-9][a-z0-9-]*", tagg["slug"]), tagg["slug"]
        assert len(tagg["namn"].strip()) >= 2, tagg["namn"]
        assert len((tagg.get("beskrivning") or "").split()) >= 3, tagg.get("beskrivning")
        assert tagg["facett"] in FACETTER, tagg["facett"]

    namn_lower = [t["namn"].lower() for t in taggar if t["facett"] == "verksamhet"]
    for req in ("förskola", "förskoleklass", "grundskola", "fritidshem", "elevhälsa", "central administration"):
        assert any(req in n for n in namn_lower), req

    namn = [t["namn"] for t in taggar]
    for i in range(len(namn)):
        for j in range(i + 1, len(namn)):
            assert not service.tagg_liknar(namn[i], namn[j]), f"Nästan dubbletter: '{namn[i]}' och '{namn[j]}'"
    assert not service.tagg_liknar("Grundskola 4–6", "Grundskola 7–9")
    assert service.tagg_liknar("Elevhalsa", "Elevhälsan")

    # Tidigare test_agent_tags.py.
    s = klassa_schema(["3.1"], ["anmalan", "krankande-behandling"])
    assert s["properties"]["taggar"]["items"]["enum"] == ["anmalan", "krankande-behandling"] and "taggar" in s["required"]
    assert klassa_schema(["3.1"])["properties"]["taggar"]["maxItems"] == 0


def test_taggar_db_seed_satt_och_migrering(tmp_path):
    """Färsk DB seedas med alla taggar, tagg_satt med slug fungerar och äldre DB utan slug uppgraderas."""
    import diarium.db as db

    conn = sqlite3.connect(str(tmp_path / "test.db"))
    conn.row_factory = sqlite3.Row
    db.init_db(conn)
    assert conn.execute("SELECT COUNT(*) FROM tagg").fetchone()[0] == len(katalog.ladda_taggar())
    conn.execute("INSERT INTO handling (beskrivning) VALUES (?)", ("test",))
    conn.commit()
    hid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    service.tagg_satt(conn, hid, ["anmalan"])
    assert conn.execute("SELECT COUNT(*) FROM handling_tagg WHERE handling_id = ?", (hid,)).fetchone()[0] > 0
    conn.close()

    p = tmp_path / "gammal.db"
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE tagg (id INTEGER PRIMARY KEY AUTOINCREMENT, namn TEXT UNIQUE NOT NULL, "
              "facett TEXT NOT NULL, beskrivning TEXT, skapad_av TEXT, godkand INTEGER NOT NULL DEFAULT 0)")
    c.execute("INSERT INTO tagg (namn, facett) VALUES ('Förskola', 'x')")
    c.commit(); c.close()
    conn2 = db.connect(str(p))
    db.init_db(conn2)
    assert tuple(conn2.execute("SELECT slug, facett FROM tagg WHERE namn = 'Förskola'").fetchone()) == ("forskola", "verksamhet")
    assert conn2.execute("SELECT COUNT(*) FROM tagg").fetchone()[0] == len(katalog.ladda_taggar())
    conn2.close()


def test_tagg_kalla_godkann_och_avsla(env):
    """Tidigare test_tagg_kalla.py: godkänd tagg sätts på källhandlingarna (med T3-rollkontroll); avslagen sätts inte."""
    client, db = env
    logga_in(client, "ADMIN")
    hid, hid2 = _anteckning(client), _anteckning(client)
    c = _db(db)
    ny = service.tagg_foresla(c, "Pingisturnering", "amne", "Handlingen gäller skolskjuts.", aktor=("AI", "AI"), handling_id=hid)
    assert ny["status"] == "created"
    igen = service.tagg_foresla(c, "pingisturnering", "amne", "Igen.", aktor=("AI", "AI"), handling_id=hid2)
    assert igen["status"] == "exists" and igen["godkand"] is False
    idag = client.get("/").text
    assert f'href="/handlingar/{hid}"' in idag and "Får taggen" in idag
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/taggar/{ny['id']}/godkann", headers=_h(client)).status_code == 403
    assert c.execute("SELECT COUNT(*) FROM handling_tagg WHERE tagg_id = ?", (ny["id"],)).fetchone()[0] == 0
    logga_in(client, "ADMIN")
    r = client.post(f"/api/taggar/{ny['id']}/godkann", headers=_h(client))
    assert r.status_code == 200 and r.json()["handlingar"] == 2
    assert {x[0] for x in c.execute("SELECT handling_id FROM handling_tagg WHERE tagg_id = ?", (ny["id"],))} == {hid, hid2}
    assert c.execute("SELECT COUNT(*) FROM tagg_kalla WHERE tagg_id = ?", (ny["id"],)).fetchone()[0] == 0
    logg = c.execute("SELECT aktor_typ, orsak FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? "
                     "AND efter LIKE '%tagg_tillagd%'", (str(hid),)).fetchone()
    assert logg["aktor_typ"] == "ANVANDARE" and "AI-stödet föreslog" in logg["orsak"]
    assert "Pingisturnering" in client.get(f"/handlingar/{hid}").text

    # Avslagen tagg sätts inte på något.
    hid3 = _anteckning(client)
    ny_av = service.tagg_foresla(c, "Schackklubb", "amne", "Skolskjuts.", aktor=("AI", "AI"), handling_id=hid3)
    assert client.post(f"/api/taggar/{ny_av['id']}/avsla", headers=_h(client)).status_code == 200
    assert c.execute("SELECT COUNT(*) FROM tagg_kalla WHERE tagg_id = ?", (ny_av["id"],)).fetchone()[0] == 0
    assert not c.execute("SELECT 1 FROM handling_tagg ht JOIN tagg t ON t.id = ht.tagg_id WHERE t.namn = 'Schackklubb'").fetchone()
    c.close()
