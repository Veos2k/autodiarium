"""KL1 (beslut av användaren 2026-12-23, docs/plan/2026-12-23_elevregister_lasar_och_gallring.md): läsårets klasslistor
sparas i diariet, för registret minns inte vilken klass en elev gick i förra året."""
from datetime import datetime
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401

SE = ZoneInfo("Europe/Stockholm")


def _elever(db):
    from diarium.db import connect
    c = connect(db)
    c.execute("DELETE FROM person_mentor")
    c.execute("DELETE FROM person_vardnadshavare")
    c.execute("UPDATE person SET aktiv = 0")
    for namn, klass, skydd, aktiv in (("Alma Asp", "7A", 0, 1), ("Bo Ek", "7A", 1, 1), ("Cia Gran", "9A", 0, 0),
                                      ("Dag Björk", "Förskola Ekorren", 0, 1)):
        c.execute("INSERT INTO person (typ, kalla, extern_id, namn, klass, skydd, aktiv) VALUES ('ELEV', 'IMPORT', ?, ?, ?, ?, ?)",
                  ("kl-" + namn, namn, klass, skydd, aktiv))
    c.commit()
    return c


def test_registratorn_sparar_klasslistorna(env):  # noqa: F811
    client, db = env
    c = _elever(db)
    logga_in(client, "ADMIN")
    r = client.post("/api/installningar/skolregister/klasslistor", headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 200, r.text
    ids = r.json()["handlingar"]
    assert len(ids) == 2, "förskolan har strängare sekretess och får en egen handling"
    rader = {h["beskrivning"].split(" –")[0]: dict(h) for h in c.execute(
        "SELECT h.*, f.extraherad_text AS text FROM handling h JOIN fil f ON f.handling_id = h.id WHERE h.id IN (?, ?)",
        ids)}
    skola, forskola = rader["Klasslistor"], rader["Klasslistor förskolan"]
    assert "Alma Asp" in skola["text"] and "7A" in skola["text"]
    for borta in ("Bo Ek", "Cia Gran", "Dag Björk"):  # skyddad, har slutat, förskolan
        assert borta not in skola["text"], borta
    assert "Dag Björk" in forskola["text"] and "23:1" in forskola["sekretess_lagrum"]
    assert skola["bevaras_till"] is None and skola["process_kod"] == "3.1"
    from diarium.bladdra import publik_hinder
    assert publik_hinder(c, skola["id"]), "namnen på alla elever ska aldrig ligga i det öppna diariet"
    sida = BeautifulSoup(client.get("/installningar").text, "html.parser")
    lankar = {a.get("href") for a in sida.select("#skolregister a")}
    assert {f"/handlingar/{i}" for i in ids} <= lankar and "Lägg in listorna igen" in sida.get_text()
    c.close()


def test_bara_registratorn_och_inte_utan_elever(env):  # noqa: F811
    client, db = env
    c = _elever(db)
    logga_in(client, "REVISOR")
    vag = "/api/installningar/skolregister/klasslistor"
    assert client.post(vag, headers={"X-CSRF": client.cookies.get("csrf", "")}).status_code == 403
    client.cookies.clear()
    c.execute("UPDATE person SET aktiv = 0")
    c.commit()
    c.close()
    logga_in(client, "ADMIN")
    r = client.post(vag, headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 409 and "inga elever" in r.text


def test_paminnelsen_star_pa_idag_fran_juni_tills_listorna_ar_sparade(env):  # noqa: F811
    import os
    from diarium import klasslistor
    from diarium.guide import att_gora
    from diarium.store import Store
    _, db = env
    c = _elever(db)
    reg = {"id": 1, "roll": "ADMIN", "namn": "Rita Registrator"}
    dag = lambda m: datetime(2028, m, 10, 9, 0, tzinfo=SE)  # noqa: E731
    har = lambda m: [str(x) for x in att_gora(c, reg, dag(m)) if "klasslistorna" in str(x)]  # noqa: E731
    assert not har(5) and len(har(6)) == 1 and "2027/28" in har(6)[0] and har(7) and not har(8)
    klasslistor.spara(c, Store(os.environ["DIARIUM_STORE"]), reg, nu=dag(6))
    assert not har(6) and not har(7)
    c.close()
