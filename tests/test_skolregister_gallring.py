"""GR1-GR6 (beslut av användaren 2026-12-23, docs/plan/2026-12-23_elevregister_lasar_och_gallring.md): uppgifterna i
skolregistret om den som har slutat."""
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from bs4 import BeautifulSoup

from test_eht import byt
from test_elevarende_p0 import cid, env  # noqa: F401
from test_lasar_klasser import _arende, _elever, _importera, _satt

FIL = ("Elev;Klass;Vårdnadshavare 1;Telefon 1;E-post 1\n"
       "Tuva Testsson;9A;Tora Testsson;070-111;tora@hem.se\n"
       "Sixten Testsson;7A;Tora Testsson;070-111;tora@hem.se\n"
       "Ada Provsson;9A;Per Provsson;070-222;per@hem.se\n")


def _plan(db, namn=7, kontakt=7, stod="29 kap. 16 f § skollagen", rader=True):
    """En fastställd plan. Vägen dit (underskriften) prövas i test_ihp.py."""
    from diarium import ihp
    from diarium.db import connect
    c = connect(db)
    plan = ihp.mall(c)
    p = next(p for p in plan["processer"] if p["kod"] == "3.1")
    for t in p["typer"]:
        if t["namn"] in ihp.SKOLREGISTER:
            t.update(bevarande=namn if t["namn"] == ihp.SKOLREGISTER[0] else kontakt, stod=stod)
    if not rader:
        p["typer"] = [t for t in p["typer"] if t["namn"] not in ihp.SKOLREGISTER]
    ihp.forbered(c)
    with c:
        c.execute("UPDATE ihp_version SET status = 'ERSATT'")
        c.execute("INSERT INTO ihp_version (skapad_at, kalla, status, plan_json) VALUES ('2027-01-01', 'MALL', 'GALLER', ?)",
                  (json.dumps(plan, ensure_ascii=False),))
    c.close()


@pytest.fixture
def skola(env, monkeypatch):  # noqa: F811
    """Tre elever ur en fil. Tuva och Ada slutade för åtta år sedan, Tuvas syskon Sixten går kvar. Styrelsens beslut gäller."""
    from diarium import gallring
    client, db = env
    byt(client, "ADMIN")
    assert "Importerat" in _importera(client, FIL).text
    monkeypatch.setattr(gallring, "styrelsens_beslut", lambda conn: {"handling_id": None})
    ids = {n: _elever(db, n)[0]["id"] for n in ("Tuva Testsson", "Sixten Testsson", "Ada Provsson")}
    return client, db, ids


def _slutade(db, pid, ar=8):
    dag = (datetime.now() - timedelta(days=366 * ar)).date().isoformat()
    _satt(db, "UPDATE person SET aktiv = 0, slutade_at = ? WHERE id = ?", dag, pid)


def _val(client):
    s = BeautifulSoup(client.get("/gallring").text, "html.parser")
    return s, {i["value"]: i.parent.get_text(" ", strip=True) for i in s.select("input[name=person_id]")}


def _namn(db, sql="SELECT namn FROM person WHERE namn LIKE '%Testsson' OR namn LIKE '%Provsson'"):
    c = sqlite3.connect(db)
    ut = {r[0] for r in c.execute(sql)}
    c.close()
    return ut


def _gallra(client, *pids):
    return client.post("/api/gallring", data={"person_id": [str(p) for p in pids], "bekraftar": "1"}, headers=cid(client))


def test_den_som_har_slutat_gallras_och_den_i_ett_arende_har_namnet_kvar(skola):
    client, db, ids = skola
    tuva, ada = ids["Tuva Testsson"], ids["Ada Provsson"]
    byt(client, "BESLUTSFATTARE")
    aid = _arende(client, ada)
    _satt(db, "UPDATE arende SET status = 'AVSLUTAD', avslutad_at = '2020-01-01' WHERE id = ?", aid)
    _slutade(db, tuva)
    _slutade(db, ada)
    _plan(db)
    s, val = _val(client)
    assert set(val) == {str(tuva), str(ada)}
    assert "bara kontaktuppgifterna" in val[str(ada)] and "bara kontaktuppgifterna" not in val[str(tuva)]
    assert _gallra(client, tuva, ada).status_code == 200
    # Tuva är borta. Hennes mamma har ett barn kvar på skolan. Adas pappa är borta, och Ada har namn och klass kvar.
    assert _namn(db) == {"Sixten Testsson", "Tora Testsson", "Ada Provsson"}
    (a,) = _elever(db, "Ada Provsson")
    assert (a["id"], a["klass"]) == (ada, "9A") and not any(a[k] for k in ("epost", "telefon", "kon", "extern_id"))
    assert client.get(f"/eht/arenden/{aid}").status_code == client.get(f"/eht/personer/{ada}").status_code == 200
    s, val = _val(client)
    assert not val and "2 personer i skolregistret" in s.select_one("#gjorda").get_text(" ")
    # Loggen och journalen har bara id.
    loggen = " ".join(_namn(db, "SELECT COALESCE(efter, '') || COALESCE(fore, '') || COALESCE(orsak, '') FROM audit_logg WHERE tabell = 'person'"))
    assert "Testsson" not in loggen and "Provsson" not in loggen


def test_det_som_behovs_star_kvar(skola):
    client, db, ids = skola
    tuva, ada = ids["Tuva Testsson"], ids["Ada Provsson"]
    byt(client, "BESLUTSFATTARE")
    _arende(client, ada)  # öppet
    _slutade(db, ada)
    _slutade(db, tuva, ar=5)
    _plan(db)
    s, val = _val(client)
    assert not val and "Är med i ett öppet ärende" in s.select_one("#stoppade-gallring").get_text(" ")
    # Registratorn får inte veta vilka elever som är med i ett ärende.
    byt(client, "ADMIN")
    s = BeautifulSoup(client.get("/gallring").text, "html.parser").select_one("main").get_text(" ")
    assert "1 person i skolregistret" in s and "Ada Provsson" not in s and "öppet ärende" not in s.split("Kan gallras nu")[1]
    byt(client, "BESLUTSFATTARE")
    assert _gallra(client, ada).status_code == 400 and _gallra(client, tuva).status_code == 400
    # En kortare tid gäller bara med kommunens beslut.
    _plan(db, namn=7, kontakt=2)
    assert not _val(client)[1]
    _plan(db, namn=7, kontakt=2, stod="Kommunens gallringsbeslut 2026:4")
    assert "bara kontaktuppgifterna" in _val(client)[1][str(tuva)]
    # En öppen begäran om personen stoppar.
    _satt(db, "INSERT INTO begaran (mottagen_at, tidsmal_at, status, begaran_text) VALUES ('2027-01-01', '2027-01-02', 'NY', 'Allt om Tuva Testsson')")
    s, val = _val(client)
    assert not val and "öppen begäran" in s.select_one("#stoppade-gallring").get_text(" ")
    byt(client, "REVISOR")
    assert client.get("/gallring").status_code == 403


def test_utan_rader_i_planen_tas_inget_bort_och_de_laggs_till_med_en_knapp(skola):
    from diarium import ihp
    client, db, ids = skola
    _slutade(db, ids["Tuva Testsson"])
    byt(client, "BESLUTSFATTARE")
    assert not _val(client)[1]  # ingen fastställd plan
    _plan(db, rader=False)
    s, val = _val(client)
    assert not val and s.select_one("#planen-saknar-registret")
    byt(client, "ADMIN")
    assert BeautifulSoup(client.get("/installningar/ihp").text, "html.parser").select_one("#skolregistret button")
    assert client.post("/api/ihp/skolregistret", headers=cid(client)).status_code == 200
    s = client.get("/installningar/ihp").text
    assert ihp.SKOLREGISTER[1] in s and "Planen saknar skolregistret" not in s
    assert not _val(client)[1]  # utkastet gäller inte förrän styrelsen har fastställt det


def test_kontaktuppgifterna_visas_inte_nar_eleven_har_slutat(skola):
    client, db, ids = skola
    ada = ids["Ada Provsson"]
    byt(client, "EHT")
    kort = lambda: client.get(f"/eht/personer/{ada}").text  # noqa: E731
    assert "070-222" in kort()
    _satt(db, "UPDATE person SET aktiv = 0 WHERE id = ?", ada)
    s = kort()
    assert "070-222" not in s and "per@hem.se" not in s and "Per Provsson" in s and "Kontaktuppgifterna visas inte" in s
    assert "Per Provsson" not in client.get("/eht/personer?q=Provsson").text
    (pappa,) = _namn(db, "SELECT id FROM person WHERE namn = 'Per Provsson'")
    assert "070-222" not in client.get(f"/eht/personer/{pappa}").text
    # Syskonet går kvar: mammans uppgifter behövs.
    _satt(db, "UPDATE person SET aktiv = 0 WHERE id = ?", ids["Tuva Testsson"])
    (mamma,) = _namn(db, "SELECT id FROM person WHERE namn = 'Tora Testsson'")
    assert "070-111" in client.get(f"/eht/personer/{mamma}").text
    # I ett öppet ärende måste skolan kunna nå hemmet.
    _satt(db, "UPDATE person SET aktiv = 1 WHERE id = ?", ada)
    _arende(client, ada)
    _satt(db, "UPDATE person SET aktiv = 0 WHERE id = ?", ada)
    assert "070-222" in kort()


def test_en_aldre_kopia_tar_inte_tillbaka_personen(skola, tmp_path, monkeypatch):
    from diarium import sakerhetskopia as sk
    client, db, ids = skola
    _slutade(db, ids["Ada Provsson"])
    _plan(db)
    monkeypatch.setattr(sk, "_nu", lambda: datetime.now(timezone.utc) - timedelta(seconds=5))
    mapp, _ = sk.ta_kopia(db, os.environ["DIARIUM_STORE"], str(tmp_path / "kopior"))
    monkeypatch.setattr(sk, "_nu", lambda: datetime.now(timezone.utc))
    monkeypatch.setenv("DIARIUM_GALLRINGSJOURNAL", str(tmp_path / "gallringsjournal.jsonl"))
    byt(client, "BESLUTSFATTARE")
    assert _gallra(client, ids["Ada Provsson"]).status_code == 200
    assert "Provsson" not in (tmp_path / "gallringsjournal.jsonl").read_text()
    sk.aterlas(mapp, str(tmp_path / "ny.db"), str(tmp_path / "nyobj"))
    assert _namn(str(tmp_path / "ny.db")) == {"Tuva Testsson", "Sixten Testsson", "Tora Testsson"}
