"""Fasta uppgifter när ett elevärende skapas (UPPGIFTSMALLAR i service.py, plan: docs/plan/2026-10-21_elevarende.md P1.3).
Allt genom HTTP (AGENTS.md T1)."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader, skapa_elevarende  # noqa: E402,F401


def _uppgifter(db, aid):
    import sqlite3
    c = sqlite3.connect(db)
    try:
        return c.execute("SELECT id, text, ansvarig, tidsmal_at FROM arende_uppgift WHERE arende_id = ? ORDER BY id",
                         (aid,)).fetchall()
    finally:
        c.close()


def test_krankning_far_lagens_steg_som_uppgifter(env):
    from diarium.service import UPPGIFTSMALLAR, arbetsdagar_fram, stockholm_now
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client, "KRANKNING")
    u = _uppgifter(db, aid)
    assert [t for _, t, _, _ in u] == [t for t, _ in UPPGIFTSMALLAR["KRANKNING"]]
    assert "rektorn" in u[0][1] and "huvudmannen" in u[1][1] and "Utred" in u[2][1]
    rita = id_for_roll(db, "ADMIN")
    assert {a for _, _, a, _ in u} == {rita}, "Uppgifterna ska ligga på den som skapade ärendet"
    assert u[0][3] == arbetsdagar_fram(stockholm_now(), 0).strftime("%Y-%m-%d"), "Rektorn informeras samma arbetsdag"
    assert [d for *_, d in u] == sorted(d for *_, d in u), "Stegen kommer i ordning"
    # Uppgifterna syns på ärendesidan och i Väntar på dig.
    sida = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").find(id="uppgifter-lista")
    assert sida is not None and "Informera rektorn" in sida.get_text()
    idag = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    assert idag is not None and "Informera rektorn" in idag.get_text()


def test_krankning_avslutas_forst_nar_alla_steg_ar_gjorda(env):
    """R5 och mallen tillsammans: ärendet går inte att avsluta förrän varje steg är markerat som gjort."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client, "KRANKNING")
    resultat = {"anteckning": "Utrett med samtal, åtgärder gjorda och uppföljda."}
    u = _uppgifter(db, aid)
    for uid, *_ in u[:-1]:
        assert client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=cid(client)).status_code == 200
    r = client.post(f"/api/arenden/{aid}/avsluta", headers=cid(client), data=resultat)
    assert r.status_code == 409, "Uppföljningen är inte gjord: ärendet ska inte gå att avsluta"
    assert client.post(f"/api/arenden/{aid}/uppgift/{u[-1][0]}/klar", headers=cid(client)).status_code == 200
    r = client.post(f"/api/arenden/{aid}/avsluta", headers=cid(client), data=resultat)
    assert r.status_code == 200, r.text[:200]


def test_klagomal_och_franvaro_far_sina_steg_men_inte_elevhalsa(env):
    from diarium.service import UPPGIFTSMALLAR
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    for typ, ord_ in (("KLAGOMAL", "Bekräfta"), ("FRANVARO", "huvudmannen")):
        aid = skapa_elevarende(client, typ)
        u = _uppgifter(db, aid)
        assert len(u) == len(UPPGIFTSMALLAR[typ]) and any(ord_ in t for _, t, _, _ in u), typ
        assert {a for _, _, a, _ in u} == {id_for_roll(db, "BESLUTSFATTARE")}
    for typ in ("ELEVHALSA", "OLYCKA"):
        assert _uppgifter(db, skapa_elevarende(client, typ)) == [], typ
    r = client.post("/api/arenden", data={"rubrik": "Avtal med leverantör", "typ": "AVTAL"}, headers=cid(client))
    assert _uppgifter(db, r.json()["id"]) == []
