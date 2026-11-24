"""Fasta uppgifter när ett elevärende skapas (UPPGIFTSMALLAR i service.py, plan: docs/plan/2026-10-21_elevarende.md P1.3).
Allt genom HTTP (AGENTS.md T1)."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader, skapa_elevarende  # noqa: E402,F401


def rader_alla(db, sql, param):
    import sqlite3
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, param).fetchall()
    finally:
        c.close()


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
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    u = _uppgifter(db, aid)
    assert [t for _, t, _, _ in u] == [m[0] for m in UPPGIFTSMALLAR["KRANKNING"]]
    # Det första steget sa förut "(rektorn har fått en notis)"; nu får rektorn notisen bara när lagen kräver det
    # (användaren 2026-10-25), så texten säger det inte längre.
    # Ändrat medvetet (användaren 2026-11-18): "It should be 'Anmäl till huvudman' not ...mannen".
    assert u[0][1].startswith("Dokumentera") and u[1][1].startswith("Anmäl till huvudman (") and "Utred" in u[2][1]
    eva = id_for_roll(db, "EHT")
    # Anmälan till huvudmannen är rektorns (skollagen 6 kap. 10 § fjärde stycket); seniorn 2026-10-21 på användarens
    # uppdrag ("gör det du tycker är bäst"). De andra stegen ligger på den som skapade ärendet.
    assert [a for _, _, a, _ in u] == [eva, id_for_roll(db, "BESLUTSFATTARE"), eva, eva, eva], \
        "Uppgifterna ska ligga på den som skapade ärendet, anmälan till huvudmannen på rektorn"
    assert u[0][3] == arbetsdagar_fram(stockholm_now(), 0).strftime("%Y-%m-%d"), "Rektorn informeras samma arbetsdag"
    assert [d for *_, d in u] == sorted(d for *_, d in u), "Stegen kommer i ordning"
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) == eva, "Den som skapade ärendet ansvarar"
    # Uppgifterna syns på ärendesidan i EHT och i Väntar på dig i EHT.
    sida = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="uppgifter")
    assert sida is not None and "Dokumentera vad som hände" in sida.get_text()  # förut "Informera rektorn": användaren 2026-10-24 tog bort utskicket, steget dokumenterar
    vantar = BeautifulSoup(client.get("/eht").text, "html.parser").find(id="vantar")
    assert vantar is not None and "Dokumentera vad som hände" in vantar.get_text()  # förut "Informera rektorn": användaren 2026-10-24 tog bort utskicket, steget dokumenterar


def test_krankning_avslutas_forst_nar_alla_steg_ar_gjorda(env):
    """R5 och mallen tillsammans: ärendet går inte att avsluta förrän varje steg är markerat som gjort."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    resultat = {"anteckning": "Utrett med samtal, åtgärder gjorda och uppföljda."}
    u = _uppgifter(db, aid)
    from diarium.eht_mallar import REKTORNS
    rektorns = {r[0] for r in rader_alla(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall IN (%s)"
                                          % ",".join("?" * len(REKTORNS)), (aid, *REKTORNS))}
    for uid, *_ in u[:-1]:
        if uid in rektorns:  # rektorns steg (F1 i docs/plan/2026-10-24_rektorns_steg_utred_direkt.md): rektorn gör det
            assert client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=cid(client)).status_code == 403
            client.cookies.clear()
            logga_in(client, "BESLUTSFATTARE")
        assert client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=cid(client)).status_code == 200
        if uid in rektorns:
            client.cookies.clear()
            logga_in(client, "EHT")
    r = client.post(f"/api/arenden/{aid}/avsluta", headers=cid(client), data=resultat)
    assert r.status_code == 409, "Uppföljningen är inte gjord: ärendet ska inte gå att avsluta"
    assert client.post(f"/api/arenden/{aid}/uppgift/{u[-1][0]}/klar", headers=cid(client)).status_code == 200
    r = client.post(f"/api/arenden/{aid}/avsluta", headers=cid(client), data=resultat)
    assert r.status_code == 200, r.text[:200]


def test_franvaro_far_sina_steg_men_inte_elevhalsa_klagomal_eller_olycka(env):
    """Ändrat medvetet (användaren 2026-11-03): klagomål och olycka är diariets ärenden, inte elevhälsans. De får inga fasta steg från elevhälsan."""
    from diarium.service import UPPGIFTSMALLAR
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    # Ändrat medvetet (användaren 2026-11-18): "It should be 'Anmäl till huvudman' not ...mannen".
    for typ, ord_ in (("FRANVARO", "Anmäl till huvudman att"),):
        aid = skapa_elevarende(client, typ)
        u = _uppgifter(db, aid)
        assert len(u) == len(UPPGIFTSMALLAR[typ]) and any(ord_ in t for _, t, _, _ in u), typ
        assert {a for _, _, a, _ in u} == {id_for_roll(db, "BESLUTSFATTARE")}
    for typ in ("ELEVHALSA", "OLYCKA", "KLAGOMAL"):
        assert _uppgifter(db, skapa_elevarende(client, typ)) == [], typ
    # P3-EXT-02: ELEVHALSA med stod_steg=1 får 3 kap. skollagen-uppgifterna.
    r_stod = client.post("/api/arenden", data={"rubrik": "Behov av särskilt stöd", "typ": "ELEVHALSA", "stod_steg": "1"},
                         headers=cid(client))
    assert r_stod.status_code == 200, r_stod.text
    stod_u = _uppgifter(db, r_stod.json()["id"])
    assert len(stod_u) == len(UPPGIFTSMALLAR["ELEVHALSA"])
    assert any("3 kap. 7 §" in t for _, t, _, _ in stod_u) and any("3 kap. 9 §" in t for _, t, _, _ in stod_u)
    r = client.post("/api/arenden", data={"rubrik": "Avtal med leverantör", "typ": "AVTAL"}, headers=cid(client))
    assert _uppgifter(db, r.json()["id"]) == []
