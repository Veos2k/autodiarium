"""LA1-LA4 (beslut av användaren 2026-12-23, docs/plan/2026-12-23_elevregister_lasar_och_gallring.md): ett ärende
behåller klassen från när det hände, och en elev som byter klass är samma person."""
import sqlite3

from bs4 import BeautifulSoup

from test_eht import byt
from test_elevarende_p0 import cid, env, rader  # noqa: F401

VAG = "/api/installningar/skolregister/importera"


def _importera(client, text, **falt):
    return client.post(VAG, files={"fil": ("lista.csv", text.encode(), "text/csv")}, data=falt,
                       headers={**cid(client), "hx-request": "true"})


def _elever(db, namn):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    ut = [dict(r) for r in c.execute("SELECT * FROM person WHERE typ = 'ELEV' AND namn = ? ORDER BY id", (namn,))]
    c.close()
    return ut


def _satt(db, sql, *par):
    c = sqlite3.connect(db)
    c.execute(sql, par)
    c.commit()
    c.close()


def _arende(client, pid, typ="ELEVHALSA"):
    r = client.post("/api/arenden", data={"typ": typ, "rubrik": "Stöd", "person_id": pid}, headers=cid(client))
    assert r.status_code == 200, r.text
    return int(r.headers["HX-Redirect"].split("/arenden/")[1].split("?")[0].split("#")[0])


def test_arendet_behaller_klassen_nar_eleven_byter(env):  # noqa: F811
    client, db = env
    byt(client, "ADMIN")
    assert _importera(client, "Elev;Klass\nTuva Testsson;7A\n").status_code == 200
    pid = _elever(db, "Tuva Testsson")[0]["id"]
    byt(client, "BESLUTSFATTARE")
    aid = _arende(client, pid)
    _satt(db, "UPDATE arende SET oppnad_at = '2025-10-01T09:00:00+02:00' WHERE id = ?", aid)
    byt(client, "ADMIN")
    assert "Importerat" in _importera(client, "Elev;Klass\nTuva Testsson;8A\n").text
    (p,) = _elever(db, "Tuva Testsson")  # samma person, inte en till
    assert (p["id"], p["klass"]) == (pid, "8A")
    byt(client, "BESLUTSFATTARE")
    rad = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").select_one("#eht-deltagare tbody tr").get_text(" ")
    assert "7A" in rad and "går nu i 8A" in rad
    # Listan säger vilket läsår klassen gällde, och ärendet hittas på båda klasserna.
    for klass in ("7A", "8A"):
        assert "7A 2025/26" in client.get(f"/eht?status=alla&klass={klass}").text, klass
    stat = client.get("/eht/statistik?fran=2025-07-01&till=2027-06-30").text
    assert "7A 2025/26" in BeautifulSoup(stat, "html.parser").select_one("[aria-labelledby=stc-3]").get_text(" ")
    # Slutar eleven syns det i ärendet och på Elevkortet.
    _satt(db, "UPDATE person SET aktiv = 0 WHERE id = ?", pid)
    ar = _elever(db, "Tuva Testsson")[0]["slutade_at"][:4]
    assert f"slutade {ar}" in client.get(f"/eht/arenden/{aid}").text
    assert "Slutade" in client.get(f"/eht/personer/{pid}").text
    _satt(db, "UPDATE person SET aktiv = 1 WHERE id = ?", pid)
    assert _elever(db, "Tuva Testsson")[0]["slutade_at"] is None


def test_forskolearendet_ar_forskola_ocksa_nar_barnet_gar_i_skolan(env):  # noqa: F811
    from diarium.db import connect
    from diarium.skolregister import ar_forskola_arende
    client, db = env
    byt(client, "ADMIN")
    assert _importera(client, "Barn;Avdelning;Enhet\nTuva Testsson;Ekorren;Förskola\n").status_code == 200
    pid = _elever(db, "Tuva Testsson")[0]["id"]
    byt(client, "BESLUTSFATTARE")
    aid = _arende(client, pid)
    _satt(db, "UPDATE person SET klass = '1A', enhet = 'Grundskola' WHERE id = ?", pid)
    conn = connect(db)
    assert ar_forskola_arende(conn, aid)  # OSL 23:1, inte 23:2
    conn.close()


def test_importen_fragar_nar_det_kan_vara_nagon_annan(env):  # noqa: F811
    client, db = env
    byt(client, "ADMIN")
    _importera(client, "Elev;Klass\nAdam Testsson;7A\nAdam Testsson;8A\n")
    sju, atta = _elever(db, "Adam Testsson")
    r = _importera(client, "Elev;Klass\nAdam Testsson;8A\nAdam Testsson;9A\n")
    assert r.status_code == 200 and r.headers["X-Ingen-Omladdning"] and "Är det här samma elev?" in r.text
    assert _elever(db, "Adam Testsson") == [sju, atta]  # inget är ändrat
    falt = {}
    for f, p in zip(BeautifulSoup(r.text, "html.parser").select("fieldset"), (sju, atta)):
        assert {i["value"] for i in f.select("input")} == {str(sju["id"]), str(atta["id"]), "ny"}
        falt[f.select_one("input")["name"]] = str(p["id"])
    assert _importera(client, "Elev;Klass\nAdam Testsson;8A\nAdam Testsson;9A\n", **{k: str(sju["id"]) for k in falt}).status_code == 400
    r = _importera(client, "Elev;Klass\nAdam Testsson;8A\nAdam Testsson;9A\n", **falt)
    assert "Importerat" in r.text, r.text
    assert [(p["id"], p["klass"]) for p in _elever(db, "Adam Testsson")] == [(sju["id"], "8A"), (atta["id"], "9A")]


def test_en_ny_elev_far_inte_den_som_slutades_arenden(env):  # noqa: F811
    client, db = env
    byt(client, "ADMIN")
    _importera(client, "Elev;Klass\nAdam Testsson;7A\n")
    (gammal,) = _elever(db, "Adam Testsson")
    _satt(db, "UPDATE person SET aktiv = 0, slutade_at = '2024-06-10' WHERE id = ?", gammal["id"])
    r = _importera(client, "Elev;Klass\nAdam Testsson;7A\n")
    s = BeautifulSoup(r.text, "html.parser")
    assert "Den som gick i 7A och slutade 2024" in s.get_text(" ")
    r = _importera(client, "Elev;Klass\nAdam Testsson;7A\n", **{s.select_one("input")["name"]: "ny"})
    assert "Importerat" in r.text
    a, b = _elever(db, "Adam Testsson")
    assert (a["id"], a["aktiv"], b["aktiv"]) == (gammal["id"], 0, 1)
