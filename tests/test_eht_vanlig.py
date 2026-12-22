"""Anmälan i två spår (skollagen 6 kap. 10 §): utkast bakom porten, domänkrav, elev-/personalval, enstaka kränkning
(eht_vanlig), upprepning, plan mot kränkande behandling och demons klassregister. Allt via HTTP (T1, T3, T4)."""
import json
import os
import re
import sqlite3
import sys
from datetime import date, timedelta

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten, skicka_anmalan  # noqa: E402
from test_eht_anmal import ANMALAN, falsk_ai  # noqa: E402
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401

UPPHORT = "Ja, det har upphört"
ENSTAKA = {**ANMALAN, "allvar": "ENSTAKA", "lost": UPPHORT}


@pytest.fixture(autouse=True)
def mejl(monkeypatch):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    return falsk_post(monkeypatch)


@pytest.fixture(autouse=True)
def _genom_porten(request):
    if "env" in request.fixturenames:
        porten(request.getfixturevalue("env")[0], ANMALAN["epost"])


def _till_sidan(client, data=ANMALAN):
    r = client.post("/anmal", data=data, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/anmal/bekrafta/"), r.text[:300]
    return r.headers["location"]


def _lank(mejl, amne=None):
    m = [x for x in mejl if amne is None or x[1].startswith(amne)]
    return re.search(r"/(?:anmal/bekrafta|komplettera)/[\w-]+", m[-1][2]).group(0)


def _aid(db, r):
    nr = BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text()
    return rader(db, "SELECT id FROM arende WHERE arende_nr = ?", (nr,))


def _anm(db, aid):
    return json.loads(rader(db, "SELECT anmalan_data FROM arende WHERE id = ?", (aid,)))


def test_utkast_verifierad_lank_utgang_personval_och_doman(env, mejl, monkeypatch):
    """Utkast arbetsmaterial, engångslänk, utgånget utkast rensas, elev-/personalval och skolans e-postdomän (T3)."""
    from diarium import eht_utkast
    from diarium.db import connect
    client, db = env
    falsk_ai(monkeypatch)

    # 1. Utkast + länk + personval (förskola -> 9A + personal) + bekräftad anmälan.
    fore = rader(db, "SELECT COUNT(*) FROM handling")
    assert client.get("/anmal/bekrafta/" + "x" * 43 + "/personer?q=Vera").status_code == 404
    lank = _till_sidan(client, {**ANMALAN, "allvar": "ALLVARLIG"})
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore and rader(db, "SELECT COUNT(*) FROM anmal_utkast") == 1 and not mejl
    assert lank.rsplit("/", 1)[1] not in rader(db, "SELECT token_hash FROM anmal_utkast")
    r_g = client.get(lank)
    assert r_g.status_code == 200 and r_g.headers["Referrer-Policy"] == "no-referrer"
    s = BeautifulSoup(r_g.text, "html.parser")
    form = s.find("form", action=lank)
    # Ändrat medvetet (D1 och P3, docs/plan/2026-12-22_granskning_design.md): adressen är alltid bekräftad i porten, så det sägs bara vid Skicka.
    assert "verifierad" in s.find(id="anmal-epost-verifierad").get_text() and "omklädningsrummet" in form.find("textarea", attrs={"name": "vad"}).get_text()
    assert not form.find("input", attrs={"name": "epost"}) and "ola.idrott@skola.se" in form.find(id="anmal-epost-verifierad").get_text()
    assert form.find("input", attrs={"name": "allvar", "value": "ALLVARLIG"}).has_attr("checked")
    assert form.select_one("[data-elevval] input[type=search]")["hx-get"] == lank + "/personer"
    knappar = [b.get_text(strip=True) for b in s.select("[data-klassknapp]")]
    assert knappar[:3] == ["Förskola Ekorren", "Förskola Igelkotten", "FA"] and knappar[-1] == "9A"
    assert "Vera Vaskadotter" in client.get(lank + "/personer?q=vera").text
    k_kn = BeautifulSoup(client.get(lank + "/personer?q=Karl").text, "html.parser").select_one("[data-valj-elev]")
    assert k_kn["data-namn"] == "Karl Kurator" and k_kn["data-klass"] == "Kurator"
    assert "Ebba Ekdahl" in client.get(lank + "/personer?klass=1A").text
    assert "Skriv namnet i texten" in client.get(lank + "/personer?q=Zzzz").text

    assert client.post(lank, data={**ANMALAN, "vad": ""}).status_code == 400
    hanna = rader(db, "SELECT id FROM person WHERE namn = 'Hanna Holm'")
    karl = rader(db, "SELECT id FROM person WHERE namn = 'Karl Kurator'")
    r_ok = client.post(lank, data={**ANMALAN, "epost": "nagon.annan@skola.se", "vad": ANMALAN["vad"] + " Det hände i går.",
                                   "person_id": [str(hanna), str(karl), "nej"]})
    assert r_ok.status_code == 200
    aid = _aid(db, r_ok)
    anm = _anm(db, aid)
    assert anm["epost"] == "ola.idrott@skola.se" and "Det hände i går." in anm["original"]
    assert rader(db, "SELECT COUNT(*) FROM anmal_utkast") == 0 and [m[1] for m in mejl if m[1].startswith("Kvitto")]
    assert client.get(lank).status_code == 404 and client.post(lank, data=ANMALAN).status_code == 404
    namn = {x[0] for x in sqlite3.connect(db).execute(
        "SELECT d.namn FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id WHERE COALESCE(a.handelse_id, a.id) = "
        "(SELECT COALESCE(handelse_id, id) FROM arende WHERE id = ?)", (aid,))}
    assert {"Hanna Holm", "Karl Kurator", "Vera Vaskadotter"} <= namn

    # 2. Utgånget utkast ger 404 och rensas av eht_utkast.rensa.
    lank2 = _till_sidan(client)
    with sqlite3.connect(db) as c_sql:
        c_sql.execute("UPDATE anmal_utkast SET giltig_till = '2000-01-01T00:00:00+01:00'")
    assert client.get(lank2).status_code == 404 and client.get(lank2 + "/personer?q=Vera").status_code == 404
    cc = connect(db)
    try:
        assert eht_utkast.rensa(cc) == 1
    finally:
        cc.close()
    assert rader(db, "SELECT COUNT(*) FROM anmal_utkast") == 0

    # 3. Begränsning till skolans e-postdomän (inställning + T3 + porten).
    mejl.clear()
    logga_in(client, "EHT")
    assert client.post("/api/installningar/skolregister", data={"eht_anmal_doman": "skola.se"}, headers=cid(client)).status_code == 403
    logga_in(client, "ADMIN")
    r_d = client.post("/api/installningar/skolregister", data={"eht_anmal_doman": "inte en domän"}, headers=cid(client))
    assert r_d.status_code == 400 and r_d.headers.get("X-Fel-Falt") == "eht_anmal_doman"
    assert client.post("/api/installningar/skolregister", data={"eht_anmal_doman": "exempelskolan.se"}, headers=cid(client)).status_code in (200, 204)
    assert BeautifulSoup(client.get("/installningar").text, "html.parser").find("input", id="eht_anmal_doman")["value"] == "exempelskolan.se"
    r_g2 = client.post("/anmal", data=ANMALAN)
    assert r_g2.status_code == 400 and BeautifulSoup(r_g2.text, "html.parser").find(id="fel-epost")
    client.cookies.clear()
    assert "@exempelskolan.se" in BeautifulSoup(client.get("/anmal").text, "html.parser").find(id="porten-epost")["placeholder"]
    for fel in (ANMALAN["epost"], "ola@exempelskolan.se.example.com"):
        r_f = client.post("/lamna-in/porten", data={"epost": fel, "val": "elev"})
        assert r_f.status_code == 400 and BeautifulSoup(r_f.text, "html.parser").find(id="porten-fel")
    assert not mejl
    porten(client, "ola.idrott@EXEMPELSKOLAN.se")
    assert _till_sidan(client)


def test_enstaka_upphort_personal_och_ovrigt_spar(env, mejl, monkeypatch):
    """Enstaka + upphört avslutas av sig självt utan EHT-notis; PERSONAL och OVRIGT går direkt till elevhälsan."""
    client, db = env
    falsk_ai(monkeypatch)
    r = skicka_anmalan(client, ENSTAKA)
    assert r.status_code == 200 and "Du hanterar en enstaka kränkning själv" in BeautifulSoup(r.text, "html.parser").find(id="anmal-spar").get_text()
    aid1 = _aid(db, r)
    st, typ, ant = sqlite3.connect(db).execute("SELECT status, typ, avslut_anteckning FROM arende WHERE id = ?", (aid1,)).fetchone()
    assert (st, typ) == ("AVSLUTAD", "KRANKNING") and "enstaka kränkning" in ant and "Vera" not in ant
    anm1 = _anm(db, aid1)
    assert anm1["spar"] == "ANMALAREN" and anm1["allvar"] == "Eleven upplever sig kränkt" and anm1["avslutad_av_sig_sjalv"]
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan'") == 0 and not [m for m in mejl if m[1].startswith("Ny anmälan")]
    assert "själv" in [m for m in mejl if m[1].startswith("Kvitto")][0][2]
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE arende_id = ? AND granskad_av IS NULL", (aid1,)) >= 1

    # PERSONAL -> elevhälsan direkt.
    aid2 = _aid(db, skicka_anmalan(client, {**ENSTAKA, "allvar": "PERSONAL"}))
    anm2 = _anm(db, aid2)
    assert anm2["spar"] == "ELEVHALSAN" and anm2["allvar"] == "Kränkning av någon i personalen"
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid2,)) == "OPPEN"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan'") >= 1

    # AI sorterar OVRIGT -> elevhälsan.
    falsk_ai(monkeypatch, sort="OVRIGT", sort_text="Klotter", formular={})
    aid3 = _aid(db, skicka_anmalan(client, ENSTAKA))
    assert _anm(db, aid3)["spar"] == "ELEVHALSAN" and rader(db, "SELECT status FROM arende WHERE id = ?", (aid3,)) == "OPPEN"


def test_enstaka_uppfoljning_rektorn_overtagande_och_eskalerad(env, mejl, monkeypatch):
    """Uppföljning (delvis -> ny dag -> slutat), ej i rektorns Väntar på dig, fortsätter -> rektor, och EHT tar över."""
    from diarium import eht_vanlig
    from diarium.db import connect
    client, db = env
    falsk_ai(monkeypatch)
    dag = (date.today() + timedelta(days=10)).isoformat()

    # 1. Enstaka som väntar på uppföljning: syns i /eht #vanliga, inte i rektorns #att-gora; delvis -> ny dag -> avslutas.
    aid1 = _aid(db, skicka_anmalan(client, {**ENSTAKA, "lost": "Vet inte", "uppfoljning": dag}))
    nr1 = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid1,))
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid1,)) == "OPPEN"
    logga_in(client, "BESLUTSFATTARE")
    assert nr1 not in BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora").get_text()
    logga_in(client, "EHT")
    s_e = BeautifulSoup(client.get("/eht").text, "html.parser")
    assert f"/eht/arenden/{aid1}" in str(s_e.find(id="vanliga")) and dag in s_e.find(id="vanliga").get_text()
    assert f"/eht/arenden/{aid1}" not in str(s_e.find("form", attrs={"hx-post": f"/api/eht/arenden/{aid1}/ta"}) or "")
    s_a = BeautifulSoup(client.get(f"/eht/arenden/{aid1}").text, "html.parser")
    assert "hanterar kränkningen själv" in s_a.find(id="vanlig-lage").get_text() and s_a.select_one("#ta button").get_text() == "Ta över ärendet"
    client.cookies.clear()
    lank1 = _lank(mejl, "Kvitto")
    assert BeautifulSoup(client.get(lank1).text, "html.parser").find(id="kompl-form").select("input[name=igen]")
    assert client.post(lank1, data={"val": "svara", "fungerar": "Delvis"}).status_code == 400
    ny = (date.today() + timedelta(days=20)).isoformat()
    r_d = client.post(lank1, data={"val": "svara", "fungerar": "Delvis", "igen": "Nej, jag hanterar det själv och följer upp igen", "ny_uppfoljning": ny})
    assert r_d.status_code == 200 and ny in BeautifulSoup(r_d.text, "html.parser").find(id="kompl-klar").get_text()
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid1,)) == "OPPEN"
    assert client.post(_lank(mejl, "Ny uppföljning"), data={"val": "svara", "fungerar": "Ja, det har slutat"}).status_code == 200
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid1,)) == "AVSLUTAD"
    assert "Ja, det har slutat" in rader(db, "SELECT avslut_anteckning FROM arende WHERE id = ?", (aid1,))

    # 2. Det fortsätter -> eskaleras till elevhälsan och rektorn.
    porten(client, ANMALAN["epost"])
    aid2 = _aid(db, skicka_anmalan(client, {**ENSTAKA, "lost": "Vet inte", "uppfoljning": dag, "vad": "En elev i 5A blev knuffad på skolgården."}))
    client.post(_lank(mejl, "Kvitto"), data={"val": "svara", "fungerar": "Nej, det fortsätter", "igen": "Ja, det har hänt fler gånger (upprepad kränkning)"})
    anm2 = _anm(db, aid2)
    assert anm2["spar"] == "ELEVHALSAN" and anm2["allvar"] == "Upprepad kränkning" and anm2["allvar_av"] == "ANMALAREN"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan'") >= 1

    # 3. Elevhälsan tar över -> avslutas inte av sig självt när lost blir UPPHORT.
    aid3 = _aid(db, skicka_anmalan(client, {**ENSTAKA, "lost": "Vet inte", "uppfoljning": dag, "vad": "En elev i 6A blev retad i matsalen."}))
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid3}/ta", headers=cid(client)).status_code == 200
    assert _anm(db, aid3)["spar"] == "ELEVHALSAN"
    with sqlite3.connect(db) as c_sql:
        c_sql.execute("UPDATE arende SET anmalan_data = json_set(anmalan_data, '$.lost', ?) WHERE id = ?", (UPPHORT, aid3))
    cc = connect(db)
    try:
        assert eht_vanlig.kontrollera_alla(cc) == 0
    finally:
        cc.close()
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid3,)) == "OPPEN"


def test_upprepning_ja_och_nej_anmalaren_avgor(env, mejl, monkeypatch):
    """Samma elev i två anmälningar: fråga utan elevnamn, EHT-varning, revisor 403/404, svar Ja -> elevhälsan, Nej -> avslutas."""
    client, db = env
    falsk_ai(monkeypatch)
    forsta = _aid(db, skicka_anmalan(client, ANMALAN))
    assert rader(db, "SELECT typ FROM arende WHERE id = ?", (forsta,)) == "KRANKNING"

    # Fall 1: anmälaren svarar Ja -> elevhälsan.
    aid1 = _aid(db, skicka_anmalan(client, ENSTAKA))
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid1,)) == "OPPEN"
    fraga = [m for m in mejl if m[1].startswith("En fråga om din anmälan")]
    assert len(fraga) == 1 and "Vera" not in fraga[0][2]
    assert rader(db, "SELECT sort || status FROM anmal_komplettering WHERE arende_id = ? AND sort = 'UPPREPAD'", (aid1,)) == "UPPREPADVANTAR"
    logga_in(client, "EHT")
    varning = BeautifulSoup(client.get(f"/eht/arenden/{aid1}").text, "html.parser").find(id="upprepning-varning")
    assert varning and rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (forsta,)) in varning.get_text()
    logga_in(client, "REVISOR")
    assert client.get(f"/eht/arenden/{aid1}").status_code in (403, 404)
    client.cookies.clear()
    lank1 = _lank(mejl, "En fråga om din anmälan")
    s1 = BeautifulSoup(client.get(lank1).text, "html.parser")
    assert "Vaskadotter" not in s1.get_text() and s1.select("input[name=upprepad]")
    assert client.post(lank1, data={"upprepad": "Kanske"}).status_code == 400
    assert client.post(lank1, data={"upprepad": "Ja, det är en upprepad kränkning", "ovrigt": "Det har hänt förut."}).status_code == 200
    anm1 = _anm(db, aid1)
    assert anm1["spar"] == "ELEVHALSAN" and anm1["allvar"] == "Upprepad kränkning" and anm1["upprepning"]["svar"] == "Ja, det är en upprepad kränkning" and anm1["upprepning"]["antal"] == 1

    # Fall 2: anmälaren svarar Nej -> avslutas.
    porten(client, ANMALAN["epost"])
    aid2 = _aid(db, skicka_anmalan(client, ENSTAKA))
    client.cookies.clear()
    assert client.post(_lank(mejl, "En fråga om din anmälan"), data={"upprepad": "Nej, det är inte en upprepad kränkning"}).status_code == 200
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid2,)) == "AVSLUTAD"
    assert "inte en upprepad" in rader(db, "SELECT avslut_anteckning FROM arende WHERE id = ?", (aid2,))


def test_ai_komplettering_kvitto_och_laser_svaret_med_personkoppling(env, mejl, monkeypatch):
    """Svaret på AI-fråga i enstaka kränkning nämner varken AI eller elevhälsan, skickas med i prompten och kopplar namn."""
    from diarium import eht_komplettera
    from diarium.db import connect
    client, db = env
    anrop = []
    falsk_ai(monkeypatch, anrop=anrop, personer=[{"namn": "Felix Fält", "roll": "ELEV", "klass": "1A"}])
    aid = _aid(db, skicka_anmalan(client, {**ENSTAKA, "lost": "Vet inte", "vad": "Hugo Hägg i 1A blev kallad fula ord.",
                                           "uppfoljning": (date.today() + timedelta(days=10)).isoformat()}))
    assert "Felix" not in str(_anm(db, aid).get("ai_personer"))
    cc = connect(db)
    try:
        eht_komplettera.skapa(cc, aid, ["Vem kallade eleven fula ord?"], "AI", "AI")
    finally:
        cc.close()
    client.cookies.clear()
    fore = len(anrop)
    r = client.post(_lank(mejl, "En fråga"), data={"val": "svara", "svar-0": "Det var Felix Fält i 1A."})
    assert r.status_code == 200
    text = BeautifulSoup(r.text, "html.parser").find(id="kompl-svar-vanlig").get_text()
    assert "Saknas något fortfarande" in text and "AI" not in text and "elevhälsan" not in text.lower()
    prompt = [p for typ, _, p in anrop[fore:] if typ == "sort"][0]
    assert "Fråga: Vem kallade eleven fula ord?" in prompt and "Svar: Det var Felix Fält i 1A." in prompt
    assert _anm(db, aid)["svar"][0]["svar"] == ["Det var Felix Fält i 1A."]
    namn = {x[0] for x in sqlite3.connect(db).execute(
        "SELECT d.namn FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id WHERE COALESCE(a.handelse_id, a.id) = "
        "(SELECT COALESCE(handelse_id, id) FROM arende WHERE id = ?)", (aid,))}
    assert "Felix Fält" in namn


def test_planen_mot_krankande_behandling_och_demons_register(env):
    """Planen mot kränkande behandling (saknas/gäller/gammal/tillbaka per roll) samt demons register Förskola–9A."""
    from diarium import skolregister, styrdokument
    from diarium.db import connect
    from diarium.service import stockholm_now
    client, db = env

    assert BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser").find(id="plan-saknas")
    assert "finns inte" in BeautifulSoup(client.get("/anmal").text, "html.parser").find(id="anmal-plan").get_text()
    logga_in(client, "EHT")
    assert "ingen plan" in BeautifulSoup(client.get("/eht").text, "html.parser").find(id="plan-varning").get_text()
    nu = stockholm_now()
    c = sqlite3.connect(db)
    styrdokument.forbered(c)
    with c:
        c.execute("INSERT INTO styrdokument (nyckel, status, text_md, registrerad_at) VALUES ('plan_krankande', 'GALLER', ?, ?)",
                  ("# Plan mot kränkande behandling\n\n## Vårt arbete\n\nVi främjar trygghet.\n", nu.isoformat(timespec="seconds")))
    client.cookies.clear()
    porten(client, ANMALAN["epost"])
    s_p = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
    assert s_p.select_one(".plan-text h2").get_text() == "Vårt arbete" and s_p.select_one(".plan-text").find("h1") is None
    assert BeautifulSoup(client.get("/anmal").text, "html.parser").select_one("#anmal-plan a")["href"] == "/plan-mot-krankande-behandling"
    logga_in(client, "EHT")
    assert not BeautifulSoup(client.get("/eht").text, "html.parser").find(id="plan-varning")
    with c:
        c.execute("UPDATE styrdokument SET registrerad_at = ?", ((nu - timedelta(days=400)).isoformat(timespec="seconds"),))
    assert "ses över nu" in BeautifulSoup(client.get("/eht").text, "html.parser").find(id="plan-varning").get_text()
    s_e = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
    assert s_e.select_one(".tillbaka-nav a")["href"] == "/eht" and s_e.select_one("nav a[href='/eht']")
    logga_in(client, "REVISOR")
    s_r = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
    assert s_r.select_one(".tillbaka-nav a")["href"] == "/" and s_r.select_one(".plan-text")
    client.cookies.clear()
    assert BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser").select_one(".tillbaka-nav a")["href"] == "/anmal"

    # Demons register Förskola–9A och idempotent komplettering.
    klasser = {r[0] for r in c.execute("SELECT DISTINCT klass FROM person WHERE typ = 'ELEV'")}
    assert {"Förskola Ekorren", "Förskola Igelkotten", "FA", *(f"{i}A" for i in range(1, 10))} <= klasser
    assert sorted(["8A", "FA", "1A", "Förskola Ekorren", "10A", "7B"], key=skolregister.klass_ordning) == [
        "Förskola Ekorren", "FA", "1A", "7B", "8A", "10A"]
    with c:
        c.execute("DELETE FROM person_mentor WHERE elev_id IN (SELECT id FROM person WHERE klass IN ('1A', 'FA'))")
        c.execute("DELETE FROM person WHERE klass IN ('1A', 'FA') AND kalla = 'DEMO'")
    fore = c.execute("SELECT COUNT(*) FROM person WHERE kalla = 'DEMO'").fetchone()[0]
    k = connect(db)
    try:
        skolregister.demo_seed(k)
        skolregister.demo_seed(k)
    finally:
        k.close()
    assert c.execute("SELECT COUNT(*) FROM person WHERE kalla = 'DEMO'").fetchone()[0] == fore + 8
    assert c.execute("SELECT COUNT(*) FROM person WHERE namn = 'Ebba Ekdahl'").fetchone()[0] == 1
    c.close()
    logga_in(client, "EHT")
    kn = [b.get_text(strip=True) for b in BeautifulSoup(client.get("/eht").text, "html.parser").select("[data-klassknapp]")]
    assert kn.index("Förskola Ekorren") < kn.index("FA") < kn.index("1A") < kn.index("9A")
