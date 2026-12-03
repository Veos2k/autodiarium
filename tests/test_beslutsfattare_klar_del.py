"""Beslutsfattaren klar med sin del (beslut av användaren 2026-12-03,
docs/plan/2026-12-03_beslutsfattare_klar_med_sin_del.md, regler BK1–BK5).

Hela flödet går via HTTP (AGENTS.md T1), med rollkontroller (T3) och synlig text/knappar (T4).
"""
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401
from test_eht_formular import INFORMERA, nytt_krankningsarende, skicka, uppgift  # noqa: E402
from test_ui_flows import KOD, htmx_post  # noqa: E402


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _soup(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def _uppgift_id(db, aid, mall):
    c = sqlite3.connect(db)
    try:
        r = c.execute("SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = ?", (aid, mall)).fetchone()
        return r[0] if r else None
    finally:
        c.close()


def test_bk1_bk2_krankning_anmal_huvudman_visar_din_del_klar_och_skuffar_inte_in_i_eht(env):
    """När Bo anmäler en kränkning till huvudman (ärendet ägs av EHT) landar han på 'Du är klar med din del'
    med knapp till Idag, och EHT:s nästa steg markeras inte som 'Nästa' för Bo — men går ändå att öppna."""
    client, db = env
    _byt(client, "EHT")
    aid = nytt_krankningsarende(client)
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200

    _byt(client, "BESLUTSFATTARE")
    # Före anmälan: syns i Bo:s Idag under Att anmäla till huvudman.
    assert f"/eht/arenden/{aid}" in _soup(client, "/").select_one("#huvudman-kort").decode()

    r = client.post(f"/api/eht/arenden/{aid}/huvudman", headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    redir = r.headers.get("HX-Redirect", "")
    assert redir == f"/eht/arenden/{aid}?klart=huvudman", f"ska landa överst på klar-beskedet, inte scrolla förbi: {redir}"

    s = _soup(client, redir)
    klar = s.select_one("#din-del-klar")
    assert klar is not None and "notis" in klar.get("class", []) and "klar" in klar.get("class", [])
    klar_text = klar.get_text(" ", strip=True)
    assert "Du är klar med din del" in klar_text
    assert "Eva Elevhälsa" in klar_text or "elevhälsan" in klar_text.lower()
    till_idag = klar.select_one('a.knapp[href="/"]')
    assert till_idag is not None and "Idag" in till_idag.get_text()
    # Inget dubbelt kvitto överst i base.html samtidigt.
    assert len(s.select(".notis.klar[data-kvitto]")) == 1
    # EHT:s kvarvarande steg får INTE brickan "Nästa" eller eht-nasta för Bo.
    assert s.select("#eht-uppgifter tr.eht-nasta") == []
    assert s.select("#eht-uppgifter .eht-nasta-bricka") == []
    # Men Bo får ändå öppna EHT:s steg om han vill (sekundär knapp).
    utred_uid = _uppgift_id(db, aid, "UTRED")
    utred_lank = s.select_one(f'#eht-uppgifter a.knapp[href="/eht/arenden/{aid}/uppgifter/{utred_uid}"]')
    assert utred_lank is not None and "sekundar" in (utred_lank.get("class") or [])
    # Borta från Bo:s Väntar på dig och Att anmäla till huvudman på Idag.
    idag = _soup(client, "/")
    assert f"/eht/arenden/{aid}" not in idag.select_one("#huvudman-kort").decode()
    assert f"/eht/arenden/{aid}" not in idag.select_one("#att-gora").decode()

    # T3/rollkontroll: för EHT visas inget #din-del-klar och EHT ser sitt eget Nästa-steg.
    _byt(client, "EHT")
    se = _soup(client, f"/eht/arenden/{aid}")
    assert se.select_one("#din-del-klar") is None
    assert len(se.select("#eht-uppgifter tr.eht-nasta")) == 1
    assert "Utred" in se.select_one("#eht-uppgifter tr.eht-nasta").get_text()

    # T3: revisor får inte öppna elevärendet.
    _byt(client, "REVISOR")
    assert client.get(f"/eht/arenden/{aid}", follow_redirects=False).status_code == 403


def test_bk1_bk2_franvaro_huvudman_och_hemkommun_visar_kvar_sedan_klar(env):
    """I ett frånvaroärende (ägt av EHT) har Bo två steg: Anmäl till huvudman och Underrätta hemkommunen.
    Efter steg 1 visas att han har 1 eget steg kvar (med länk dit, inte EHT:s steg).
    Efter steg 2 visas 'Du är klar med din del' med knapp till Idag och noll eht-nasta."""
    client, db = env
    _byt(client, "EHT")
    r = client.post("/api/arenden", data={"typ": "FRANVARO", "rubrik": "Frånvaro – åk 8"}, headers=cid(client))
    assert r.status_code == 200
    aid = r.json()["id"]
    assert client.post(f"/api/arenden/{aid}/deltagare",
                       data={"roll": "ELEV", "namn": "Kalle Frånvarosson", "enhet": "8A"},
                       headers=cid(client)).status_code == 200
    anm_uid = _uppgift_id(db, aid, "ANMAL_HUVUDMAN_FRANVARO")
    hem_uid = _uppgift_id(db, aid, "UNDERRATTA_HEMKOMMUN")
    folj_uid = _uppgift_id(db, aid, "FOLJ_UPP_FRANVARO")

    _byt(client, "BESLUTSFATTARE")
    # Före Bo gjort sina steg: Bo:s egen redo uppgift är markerad som Nästa, inte EHT:s UTRED_FRANVARO.
    s0 = _soup(client, f"/eht/arenden/{aid}")
    nasta0 = s0.select_one("#eht-uppgifter tr.eht-nasta")
    assert nasta0 is not None and f"/uppgifter/{anm_uid}" in nasta0.decode()

    # Steg 1: Bo anmäler frånvaron till huvudman.
    r1 = client.post(
        f"/api/eht/arenden/{aid}/uppgifter/{anm_uid}",
        data={"omfattning": "Över 20 procent", "sammanfattning": "Utredning om frånvaro inledd."},
        headers=cid(client),
    )
    assert r1.status_code == 200, r1.text[:200]
    assert r1.headers.get("HX-Redirect") == f"/eht/arenden/{aid}?klart=steg-kvar"
    s1 = _soup(client, r1.headers["HX-Redirect"])
    kvar = s1.select_one("#din-del-kvar")
    assert kvar is not None and f"/eht/arenden/{aid}/uppgifter/{hem_uid}" in kvar.decode()
    assert s1.select_one("#din-del-klar") is None
    nasta1 = s1.select_one("#eht-uppgifter tr.eht-nasta")
    assert nasta1 is not None and f"/uppgifter/{hem_uid}" in nasta1.decode()

    # Steg 2: Bo underrättar elevens hemkommun — nu är Bo helt klar med sin del i ärendet!
    r2 = client.post(
        f"/api/eht/arenden/{aid}/uppgifter/{hem_uid}",
        data={"hemkommun": "Uppsala kommun", "datum": "2026-12-03", "satt": "E-tjänst"},
        headers=cid(client),
    )
    assert r2.status_code == 200, r2.text[:200]
    assert r2.headers.get("HX-Redirect") == f"/eht/arenden/{aid}?klart=din-del"
    s2 = _soup(client, r2.headers["HX-Redirect"])
    klar = s2.select_one("#din-del-klar")
    assert klar is not None and "Du är klar med din del" in klar.get_text(" ", strip=True)
    assert "Eva Elevhälsa" in klar.get_text(" ", strip=True)
    assert klar.select_one('a.knapp[href="/"]') is not None
    assert s2.select("#eht-uppgifter tr.eht-nasta") == []
    # EHT:s uppföljning går fortfarande att öppna om Bo skulle vilja.
    assert s2.select_one(f'a[href="/eht/arenden/{aid}/uppgifter/{folj_uid}"]') is not None
    # Borta från Bo:s Idag-lista.
    assert f"/eht/arenden/{aid}" not in _soup(client, "/").select_one("#att-gora").decode()


def test_bk1_nar_bo_sjalv_ager_elevarendet_skuffas_han_som_vanligt(env):
    """Om Bo själv är ansvarig för elevärendet (tilldelad_id == Bo) är han inte 'klar med sin del' förrän allt är klart."""
    client, db = env
    _byt(client, "BESLUTSFATTARE")
    aid = nytt_krankningsarende(client)
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", headers=cid(client)).status_code == 200
    s = _soup(client, f"/eht/arenden/{aid}")
    assert s.select_one("#din-del-klar") is None
    assert len(s.select("#eht-uppgifter tr.eht-nasta")) == 1


def test_bk3_bk4_begaran_beslut_av_bo_visar_klar_och_lamnar_skicka_till_registratorn(env):
    """När Bo beslutar i en begäran (med aktiv registrator och inte tilldelad Bo):
    - landar överst på 'Beslutet är fattat – du är klar med din del' med knapp till Idag,
    - #nasta-bar visas inte för Bo,
    - #skicka-svar ligger hopfällt i details#skicka-sjalv-val (Bo får ändå skicka om han vill),
    - begäran försvinner från Bo:s Väntar på dig (4. Skicka) på Idag, men står kvar hos registratorn (ADMIN)."""
    client, db = env
    c = sqlite3.connect(db)
    bid = c.execute(
        "SELECT b.id FROM begaran b WHERE b.status = 'NY' AND b.tilldelad_id IS NULL "
        "AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) ORDER BY b.id LIMIT 1"
    ).fetchone()[0]
    c.close()

    _byt(client, "BESLUTSFATTARE")
    html_beslut = client.get(f"/beslut/{bid}").text
    el = BeautifulSoup(html_beslut, "html.parser").find(attrs={"hx-post": f"/api/begaran/{bid}/beslut"})
    r = htmx_post(client, html_beslut, el, kod=KOD["BESLUTSFATTARE"][1])
    assert r.status_code == 200, r.text[:200]
    assert r.headers["HX-Redirect"] == f"/begaran/{bid}?klart=beslut"

    s = _soup(client, r.headers["HX-Redirect"])
    klar = s.select_one("#din-del-klar")
    assert klar is not None and "klar" in klar.get("class", [])
    klar_text = klar.get_text(" ", strip=True)
    assert "Beslutet är fattat" in klar_text and "du är klar med din del" in klar_text.lower()
    assert "registrator" in klar_text.lower()
    assert klar.select_one('a.knapp[href="/"]') is not None
    # Inget pushigt Nästa steg-fält överst för Bo.
    assert s.select_one("#nasta-bar") is None
    # Skicka-formuläret finns kvar i section#nu men hopfällt som frivilligt val.
    nu = s.select_one("section#nu")
    assert nu is not None and nu["data-steg"] == "skicka"
    val = nu.select_one("details#skicka-sjalv-val")
    assert val is not None and not val.has_attr("open")
    assert val.find(attrs={"hx-post": f"/api/begaran/{bid}/skicka"}) is not None
    assert val.find(attrs={"hx-post": f"/api/begaran/{bid}/expediera"}) is not None
    assert any("/paket" in a["href"] for a in val.find_all("a", href=True))

    # På Bo:s Idag ligger begäran INTE kvar i Väntar på dig (4. Skicka), men syns i Allt som pågår.
    idag_bo = _soup(client, "/")
    assert f"/begaran/{bid}" not in idag_bo.select_one("#att-gora").decode()
    assert f"/begaran/{bid}" in idag_bo.select_one("#pagaende").decode()

    # För Rita Registrator (ADMIN): begäran står i 4. Skicka på Idag och har öppet formulär + #nasta-bar.
    _byt(client, "ADMIN")
    idag_rita = _soup(client, "/")
    assert idag_rita.select_one(f'#fas-skicka a[href="/begaran/{bid}"]') is not None
    sr = _soup(client, f"/begaran/{bid}")
    assert sr.select_one("#din-del-klar") is None
    assert sr.select_one("#nasta-bar") is not None
    assert sr.select_one("details#skicka-sjalv-val") is None
    assert sr.select_one(f'section#nu form[hx-post="/api/begaran/{bid}/skicka"]') is not None

    # T3: Bo FÅR fortfarande skicka svaret själv om han vill, medan REVISOR nekas (403).
    _byt(client, "REVISOR")
    assert client.post(f"/api/begaran/{bid}/skicka", data={"text": "Hej"}, headers=cid(client)).status_code == 403
    _byt(client, "BESLUTSFATTARE")
    svar_text = s.select_one("#svar-text").get_text()
    r_sk = client.post(f"/api/begaran/{bid}/skicka", data={"text": svar_text}, headers=cid(client))
    assert r_sk.status_code == 200, r_sk.text[:200]


def test_bk5_klagomal_yttrande_klart_visar_din_del_klar_for_bo(env):
    """När Bo har skickat in rektors yttrande i ett klagomål visas en tydlig 'Du är klar med din del'-ruta med länk till Idag."""
    client, db = env
    _byt(client, "ADMIN")
    r_ny = client.post(
        "/api/klagomal",
        data={"rubrik": "Klagomål om schema", "vad": "Synpunkter på schemat", "kanal": "E-post"},
        headers=cid(client),
    )
    assert r_ny.status_code == 200, r_ny.text[:200]
    aid = r_ny.json()["id"]
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "kvittera"}, headers=cid(client)).status_code == 200
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "begar_yttrande"}, headers=cid(client)).status_code == 200

    _byt(client, "BESLUTSFATTARE")
    assert f"/arenden/{aid}" in _soup(client, "/").select_one("#att-gora").decode()
    assert client.post(
        f"/api/klagomal/{aid}/steg",
        data={"steg": "yttrande", "yttrande_text": "Skolan har gått igenom schemat med lärarlaget."},
        headers=cid(client),
    ).status_code == 200

    s = _soup(client, f"/arenden/{aid}")
    klar = s.select_one("#klagomal-din-del-klar")
    assert klar is not None and "Du är klar med din del" in klar.get_text(" ", strip=True)
    assert klar.select_one('a.knapp[href="/"]') is not None
    assert f"/arenden/{aid}" not in _soup(client, "/").select_one("#att-gora").decode()
