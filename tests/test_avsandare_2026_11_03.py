"""Avsändaren i diariet (användaren 2026-11-03):

- En upprättad handling har ingen avsändare. Att granska visar den som skrev den (Upprättad av), annars den som lade in
  den, som Upprättad av sedan 2026-10-10.
- Ingen roll inom parentes efter namnet: AI-stödet skrev ibland "Ola Idrott (personal)".
- Det som kommer via webbformulären har anmälaren som avsändare, och AI-stödet byter inte ut den.

Via HTTP (AGENTS.md T1) där det går, med fel roll (T3), avgränsat till sin del av sidan (T4)."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader, skapa_elevarende  # noqa: E402,F401


def _rad(client, hid):
    s = BeautifulSoup(client.get("/").text, "html.parser")
    lank = s.select_one(f"#att-granska a[href='/handlingar/{hid}']")
    assert lank, "handlingen står under Att granska"
    return lank.find_parent("tr").select_one("td.k-fran").get_text(" ", strip=True)


def test_att_granska_visar_vem_som_upprattade_handlingen(env):
    import sqlite3
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    r = client.post(f"/api/eht/arenden/{aid}/fil", headers=cid(client), data={"riktning": "UPPRATTAD"},
                    files={"fil": ("kartlaggning.txt", b"Pedagogisk kartlaggning.", "text/plain")})
    assert r.status_code == 200, r.text[:200]
    hid = r.json()["handling_id"]
    eva = rader(db, "SELECT namn FROM anvandare WHERE roll = 'EHT' AND aktiv = 1 ORDER BY id LIMIT 1")
    assert "att-granska" not in client.get("/", follow_redirects=False).text, "elevhälsan ser inte Att granska"
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert [th.get_text() for th in s.select("#att-granska thead th")][2] == "Från"
    assert _rad(client, hid) == f"{eva} upprättad", "ingen författare i dokumentet: den som lade in det"
    with sqlite3.connect(db) as c:
        c.execute("UPDATE handling SET upprattad_av = 'Specialpedagog och skolpsykolog' WHERE id = ?", (hid,))
    assert _rad(client, hid) == "Specialpedagog och skolpsykolog upprättad"
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert "Upprättad av" in [th.get_text() for th in s.select("table.fakta th")] or s.find(id="f-upprattad-av")


def _seed(tmp_path, seedmall):
    from seed_demo import seed_kopia
    from diarium.db import connect
    return connect(seed_kopia(str(tmp_path), seedmall))


def test_ai_stodet_skriver_ingen_roll_efter_namnet(tmp_path, seedmall):
    from diarium import service as s
    conn = _seed(tmp_path, seedmall)
    hid, hid2 = [r[0] for r in conn.execute("SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 2")]
    kod = conn.execute("SELECT kod FROM process LIMIT 1").fetchone()[0]
    s.klassa(conn, hid, "inkommen_handling", "ALLMAN", kod, "INKOMMEN", "", "Ola Idrott (personal)",
             "Elevhälsan", "Fråga om rastvakter", aktor=("AI", "AI"))
    assert conn.execute("SELECT avsandare FROM handling WHERE id = ?", (hid,)).fetchone()[0] == "Ola Idrott"
    s.klassa(conn, hid2, "inkommen_handling", "ALLMAN", kod, "INKOMMEN", "", "Skolverket (myndighet)", "",
             "Fråga om statistik", aktor=("AI", "AI"))
    assert conn.execute("SELECT avsandare FROM handling WHERE id = ?", (hid2,)).fetchone()[0] == \
        "Skolverket (myndighet)", "bara en roll tas bort, inte allt inom parentes"
    assert s.utan_roll("Eva Ek (EHT)") == "Eva Ek" and s.utan_roll("Rut (elev)") == "Rut"


def test_webbformularets_avsandare_ar_anmalaren_och_ai_stodet_byter_inte(tmp_path, seedmall):
    from diarium import service as s
    conn = _seed(tmp_path, seedmall)
    hid = conn.execute("SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 1").fetchone()[0]
    with conn:
        conn.execute("UPDATE handling SET kanal = 'WEBB', riktning = 'INKOMMEN', avsandare = 'Ola Idrott' WHERE id = ?", (hid,))
    kod = conn.execute("SELECT kod FROM process LIMIT 1").fetchone()[0]
    s.klassa(conn, hid, "inkommen_handling", "ALLMAN", kod, "INKOMMEN", "", "Diarium", "", "Anmälan om kränkande "
             "behandling", aktor=("AI", "AI"))
    assert conn.execute("SELECT avsandare FROM handling WHERE id = ?", (hid,)).fetchone()[0] == "Ola Idrott"


def test_ai_skrapvarden_som_null_blir_tomma(tmp_path, seedmall):
    """Handling 2026-0021-00108 fick ':null' och 2026-00073 fick ':null,' som mottagare när språkmodellen skrev null i ett strängfält."""
    from diarium import service as s
    from diarium.db import init_db

    conn = _seed(tmp_path, seedmall)
    hid, hid2 = [r[0] for r in conn.execute("SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 2")]
    kod = conn.execute("SELECT kod FROM process LIMIT 1").fetchone()[0]

    s.klassa(conn, hid, "inkommen_handling", "ALLMAN", kod, "UPPRATTAD", "", ":null,", ":null,",
             "Omhändertagande av föremål – åk 8A", aktor=("AI", "AI"), upprattad_av="null,")
    rad = conn.execute("SELECT avsandare, mottagare, upprattad_av FROM handling WHERE id = ?", (hid,)).fetchone()
    assert (rad["avsandare"], rad["mottagare"], rad["upprattad_av"]) == (None, None, None)

    for skrap in ("", "   ", ":null", ":null,", ": null,", "null,", ":\"\",", "{}", "[]", ":", ",",
                  "null", "NULL", "None", "nil", "undefined", "N/A", "N/A.", "-", "–", "ingen", "saknas"):
        assert s.rensa_part(skrap) is None, f"{skrap!r} borde rensas till None"
    assert s.rensa_part("Skolinspektionen") == "Skolinspektionen"
    assert s.rensa_part("V V (v.v@exempelskolan.se)") == "V V (v.v@exempelskolan.se)"
    assert s.rensa_part("Ola Idrott (personal)") == "Ola Idrott"

    # Historisk rad med ':null,' eller ':null' i databasen städas vid uppstart (init_db)
    with conn:
        conn.execute("UPDATE handling SET mottagare = ':null,', avsandare = 'null' WHERE id = ?", (hid2,))
    init_db(conn)
    rad2 = conn.execute("SELECT avsandare, mottagare FROM handling WHERE id = ?", (hid2,)).fetchone()
    assert (rad2["avsandare"], rad2["mottagare"]) == (None, None)
