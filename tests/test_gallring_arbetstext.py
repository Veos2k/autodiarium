"""Gallring förstör också det som diariet har sparat bredvid handlingarna: formulär, anmälan, uppföljning, klagomål och
begäran (GA1-GA4 i docs/plan/2026-12-22_gallring_arbetstext.md)."""
import json
import os
import sqlite3
from datetime import datetime, timedelta

from test_beslutsfattare_klar_del import _byt
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: F401
from test_eht_formular import INFORMERA, nytt_krankningsarende, skicka, uppgift

ORD = "zebrafinken"  # står i allt som skrivs i testet


def _spar(conn, ord_=ORD):
    """[tabell.kolumn] där ordet står kvar. Loggen räknas med: den ska aldrig ha texten."""
    ut = []
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        for k in conn.execute(f"PRAGMA table_info('{t}')").fetchall():
            try:
                if conn.execute(f"SELECT 1 FROM \"{t}\" WHERE LOWER(CAST(\"{k[1]}\" AS TEXT)) LIKE ? LIMIT 1", (f"%{ord_}%",)).fetchone():
                    ut.append(f"{t}.{k[1]}")
            except sqlite3.Error:
                pass
    return ut


def _gallra_arendet(conn, aid):
    from diarium.service import gallra, stockholm_now
    from diarium.store import Store
    hids = [r[0] for r in conn.execute("SELECT id FROM handling WHERE arende_id = ?", (aid,))]
    assert hids
    gammalt, passerat = ((stockholm_now() - timedelta(days=d)).isoformat() for d in (365 * 8, 30))
    with conn:
        conn.executemany("UPDATE handling SET inkom_at = ?, upprattad_at = ?, bevaras_till = ? WHERE id = ?",
                         [(gammalt, gammalt, passerat, h) for h in hids])
        bid = conn.execute("INSERT INTO beslut (typ, beslutsfattare, beslutat_at) VALUES ('GALLRING', '2', ?)",
                           (datetime.now().isoformat(),)).lastrowid
    gallra(conn, hids, bid, store=Store(os.environ["DIARIUM_STORE"]), aktor=("ANVANDARE", "2"))
    return hids


def _anmalt_arende(client, db):
    """Ett elevärende genom sidorna: formuläret, deltagaren, anmälan till huvudmannen, styrelsens fråga och avslutet."""
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    h = lambda: cid(client)  # noqa: E731
    assert client.post(f"/api/arenden/{aid}/deltagare", data={"roll": "PERSONAL", "namn": "Zebrafinken Persson"}, headers=h()).status_code == 200
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"),
                  {**INFORMERA, "vad": f"Eleven blev knuffad vid {ORD}.", "direkt": f"Samtal vid {ORD}."}).status_code == 200
    _byt(client, "BESLUTSFATTARE")
    r = client.post(f"/api/eht/arenden/{aid}/huvudman", headers=h(), data={
        "granskad": "1", "sammanfattning": "Eleven blev knuffad vid fågelburen.", "atgarder": "Samtal."})
    assert r.status_code == 200, r.text
    rid = rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ?", (aid,))
    _byt(client, "HUVUDMAN")
    from diarium.service import stockholm_now
    r = client.post(f"/api/huvudman/{rid}/begaran", headers=h(), data={
        "text": f"Vad hände vid {ORD}?", "senast": (stockholm_now() + timedelta(days=9)).strftime("%Y-%m-%d")})
    assert r.status_code == 200, r.text
    return aid


def test_inget_av_texten_finns_kvar_efter_gallringen(env):
    from diarium.db import connect
    client, db = env
    aid = _anmalt_arende(client, db)
    conn = connect(db)
    fore = _spar(conn)
    assert {"arende_uppgift.data", "arende_deltagare.namn", "huvudman_steg.text"} <= set(fore), fore
    assert _spar(conn, "fågelburen")
    _gallra_arendet(conn, aid)
    assert _spar(conn) == [] and _spar(conn, "fågelburen") == []
    # Raden om ärendet står kvar, och sidorna går att öppna.
    nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    with conn:
        conn.execute("UPDATE arende SET status = 'AVSLUTAD', avslutad_at = '2026-12-01' WHERE id = ?", (aid,))
    rid = conn.execute("SELECT id FROM huvudman_anmalan WHERE arende_id = ?", (aid,)).fetchone()[0]
    conn.close()
    for roll, vagar in (("HUVUDMAN", ("/huvudman", f"/huvudman/{rid}", "/elevarenden", "/huvudman/sok", "/huvudman/statistik")),
                        ("BESLUTSFATTARE", ("/", "/eht", f"/eht/arenden/{aid}", "/eht/statistik")), ("REVISOR", ("/", "/elevarenden"))):
        _byt(client, roll)
        for v in vagar:
            assert client.get(v).status_code == 200, (roll, v)
    assert nr


def test_aterlasningen_tar_inte_tillbaka_namnen(env, tmp_path, monkeypatch):
    """En kopia från före gallringen har texten kvar. Den gallras igen när kopian läses in, precis som handlingarna."""
    from datetime import timezone
    from diarium import sakerhetskopia as sk
    from diarium.db import connect
    client, db = env
    aid = _anmalt_arende(client, db)
    monkeypatch.setattr(sk, "_nu", lambda: datetime.now(timezone.utc) - timedelta(seconds=5))
    mapp, _ = sk.ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    monkeypatch.undo()
    journal = tmp_path / "gallringsjournal.jsonl"
    monkeypatch.setenv("DIARIUM_GALLRINGSJOURNAL", str(journal))
    conn = connect(db)
    _gallra_arendet(conn, aid)
    conn.close()
    sk.aterlas(mapp, str(tmp_path / "ny.db"), str(tmp_path / "nyobj"))
    ny = sqlite3.connect(tmp_path / "ny.db")
    assert _spar(ny) == [] and _spar(ny, "fågelburen") == []
    ny.close()


def test_varje_textkolumn_i_ett_arende_gallras_eller_ar_vald_att_vara_kvar(env):
    """En ny kolumn med text om ett ärende måste läggas till i gallringen, eller här med ett skäl."""
    from diarium.gallring import ARENDETS_TEXT, BEHALLS
    _client, db = env
    conn = sqlite3.connect(db)
    glomda = []
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        kol = {k[1]: k[2] for k in conn.execute(f"PRAGMA table_info('{t}')")}
        if not ({"arende_id", "begaran_id", "samtal_id"} & set(kol) or t == "arende") or t in ("handling", "arende_borttaget", "inlamning"):  # inlamning tas bort efter 90 dagar
            continue
        gallras = {k for tab, _v, satt in ARENDETS_TEXT if tab == t for k in satt}
        for k, typ in kol.items():
            if typ == "TEXT" and not k.endswith(("_at", "_till")) and k not in gallras and f"{t}.{k}" not in BEHALLS:
                glomda.append(f"{t}.{k}")
    assert not glomda, " ".join(glomda)


def test_ett_kvarvarande_dokument_haller_kvar_arendets_texter(env):
    """Bara formuläret som hör till den gallrade handlingen töms när ärendet har handlingar kvar."""
    from diarium.db import connect
    from diarium.gallring import gallra_arbetstext
    client, db = env
    aid = _anmalt_arende(client, db)
    conn = connect(db)
    hid = next(json.loads(r[0])["handling_id"] for r in conn.execute(
        "SELECT data FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,)))
    with conn:
        conn.execute("UPDATE handling SET gallrad_at = '2026-12-01' WHERE id = ?", (hid,))
        gallra_arbetstext(conn, [hid], "test", ("SYSTEM", None))
    kvar = _spar(conn)
    assert conn.execute("SELECT data FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,)).fetchone()[0] is None
    assert "arende_deltagare.namn" in kvar and "huvudman_steg.text" in kvar
    conn.close()
