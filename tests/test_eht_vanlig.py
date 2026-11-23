"""Anmälan i två spår (användaren 2026-11-01, skollagen 6 kap. 10 § från 1 augusti 2026).

- E-posten verifieras: /anmal sparar ett utkast och mejlar en länk; anmälan blir en handling först när anmälaren
  skickar från länken (eht_utkast). Bara adresser på skolans domän när inställningen finns.
- Med länken kan anmälaren välja elever och personal ur registret; utan den går registret inte att söka.
- En enstaka kränkning hanterar anmälaren själv med AI-stödet (eht_vanlig): ingen i elevhälsan granskar, och ärendet
  avslutas av sig självt när allt finns och det har upphört. Allvarligt, upprepat eller personal: elevhälsan och rektorn.
- Finns eleven i en annan anmälan om kränkning samma läsår frågar diariet anmälaren, som avgör.
- Planen mot kränkande behandling finns på en öppen sida och påminner elevhälsan när den ska ses över.
- Demons register går från förskolan till årskurs 9.

Allt via HTTP (AGENTS.md T1) utom agentens slinga, med fel roll (T3), avgränsat till sin del av sidan (T4). AI-stödet
och e-posten är falska.
"""
import json
import os
import re
import sqlite3
import sys
from datetime import date, timedelta

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht_anmal import ANMALAN, falsk_ai  # noqa: E402
from anmal_hjalp import falsk_post, porten, skicka_anmalan  # noqa: E402

UPPHORT = "Ja, det har upphört"
ENSTAKA = {**ANMALAN, "allvar": "ENSTAKA", "lost": UPPHORT}


@pytest.fixture(autouse=True)
def mejl(monkeypatch):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    return falsk_post(monkeypatch)


@pytest.fixture(autouse=True)
def _genom_porten(request):
    """Ändrat medvetet (2026-11-19, P1 och P5 i docs/plan/2026-11-19_porten.md): anmälan finns bakom porten. Varje test
    med en klient går först igenom porten med anmälarens adress, över HTTP. Porten själv prövas i test_porten.py."""
    if "env" in request.fixturenames:
        porten(request.getfixturevalue("env")[0], ANMALAN["epost"])


def _till_sidan(client, data=ANMALAN):
    """Formuläret leder direkt till sidan där anmälaren skickar (P5): porten har redan bekräftat adressen."""
    r = client.post("/anmal", data=data, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/anmal/bekrafta/"), r.text[:300]
    return r.headers["location"]


def _lank(mejl, amne=None):
    m = [x for x in mejl if amne is None or x[1].startswith(amne)]
    return re.search(r"/(?:anmal/bekrafta|komplettera)/[\w-]+", m[-1][2]).group(0)


def _nr(r):
    return BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text()


def _aid(db, r):
    return rader(db, "SELECT id FROM arende WHERE arende_nr = ?", (_nr(r),))


def _anm(db, aid):
    return json.loads(rader(db, "SELECT anmalan_data FROM arende WHERE id = ?", (aid,)))


def test_anmalan_blir_en_handling_forst_fran_lanken_i_mejlet(env, mejl):
    """Användaren 2026-11-01: "efter att man skickat in sin anmälan" kommer en länk; den öppnar formuläret ifyllt, och
    anmälan skapas när anmälaren skickar därifrån, som den är eller ändrad. Utkastet är arbetsmaterial."""
    client, db = env
    fore = rader(db, "SELECT COUNT(*) FROM handling")
    # Ändrat medvetet (2026-11-19, P5 i docs/plan/2026-11-19_porten.md): porten har bekräftat adressen med en länk i ett
    # mejl. Därför kommer inget andra mejl: formuläret leder direkt till sidan där anmälaren kontrollerar och skickar.
    # Utkastet är fortfarande arbetsmaterial, och anmälan blir en handling först därifrån.
    # Ändrat medvetet (beslut av användaren 2026-11-23): formuläret Kränkning visar bara de tre lagstadgade grunderna
    # i skollagen 6 kap. 10 § 2–3 st. (ALLVARLIG, UPPREPAD, PERSONAL); inte VET_INTE.
    anm_allvarlig = {**ANMALAN, "allvar": "ALLVARLIG"}
    lank = _till_sidan(client, anm_allvarlig)
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore and rader(db, "SELECT COUNT(*) FROM anmal_utkast") == 1
    assert not mejl, "inget mejl med en länk till"
    assert lank.rsplit("/", 1)[1] not in rader(db, "SELECT token_hash FROM anmal_utkast"), "bara kodens hash sparas"
    # Länken: formuläret ifyllt, adressen verifierad och inte ändringsbar.
    r = client.get(lank)
    assert r.status_code == 200 and r.headers["Referrer-Policy"] == "no-referrer"
    s = BeautifulSoup(r.text, "html.parser")
    form = s.find("form", action=lank)
    assert "verifierad" in s.find(id="anmal-verifierad").get_text()
    assert "omklädningsrummet" in form.find("textarea", attrs={"name": "vad"}).get_text()
    assert not form.find("input", attrs={"name": "epost"}) and "ola.idrott@skola.se" in form.find(id="anmal-epost-verifierad").get_text()
    assert form.find("input", attrs={"name": "allvar", "value": "ALLVARLIG"}).has_attr("checked")
    assert form.select_one("[data-elevval] input[type=search]")["hx-get"] == lank + "/personer"
    # Ändrad text, och fel i formuläret ger formuläret igen med länken.
    assert client.post(lank, data={**ANMALAN, "vad": ""}).status_code == 400
    r = client.post(lank, data={**ANMALAN, "epost": "nagon.annan@skola.se", "vad": ANMALAN["vad"] + " Det hände i går."})
    assert r.status_code == 200
    aid = _aid(db, r)
    anm = _anm(db, aid)
    assert anm["epost"] == "ola.idrott@skola.se", "den verifierade adressen gäller, inte ett dolt fält"
    assert anm["original"].endswith("Det hände i går.") or "Det hände i går." in anm["original"]
    assert rader(db, "SELECT COUNT(*) FROM anmal_utkast") == 0
    assert [m[1] for m in mejl if m[1].startswith("Kvitto")], "kvittot kommer efter steg 2"
    assert client.get(lank).status_code == 404 and client.post(lank, data=ANMALAN).status_code == 404, "en gång"


def test_utkastet_slutar_galla_efter_ett_dygn(env, mejl):
    from diarium import eht_utkast
    from diarium.db import connect
    client, db = env
    lank = _till_sidan(client)
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anmal_utkast SET giltig_till = '2000-01-01T00:00:00+01:00'")
    c.close()
    assert client.get(lank).status_code == 404
    assert client.get(lank + "/personer?q=Vera").status_code == 404
    c = connect(db)
    try:
        assert eht_utkast.rensa(c) == 1, "agentens slinga tar bort utkastet"
    finally:
        c.close()
    assert rader(db, "SELECT COUNT(*) FROM anmal_utkast") == 0


def test_bara_adresser_pa_skolans_doman(env, mejl):
    """Användaren 2026-11-01: "begränsa e-post till @birkaskolan.se adresser, inställningsbart"."""
    client, db = env
    logga_in(client, "EHT")
    assert client.post("/api/installningar/skolregister", data={"eht_anmal_doman": "skola.se"},
                       headers=cid(client)).status_code == 403, "fel roll"
    logga_in(client, "ADMIN")
    r = client.post("/api/installningar/skolregister", data={"eht_anmal_doman": "inte en domän"}, headers=cid(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "eht_anmal_doman"
    assert client.post("/api/installningar/skolregister", data={"eht_anmal_doman": "birkaskolan.se"},
                       headers=cid(client)).status_code in (200, 204)
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s.find("input", id="eht_anmal_doman")["value"] == "birkaskolan.se"
    # Ändrat medvetet (2026-11-19, P2 och P5 i docs/plan/2026-11-19_porten.md): domänen prövas i porten, innan någon
    # länk skickas. En session med en adress som inte längre gäller räcker inte heller.
    r = client.post("/anmal", data=ANMALAN)
    assert r.status_code == 400 and BeautifulSoup(r.text, "html.parser").find(id="fel-epost")
    client.cookies.clear()
    s = BeautifulSoup(client.get("/anmal").text, "html.parser")
    assert "@birkaskolan.se" in s.find(id="porten-epost")["placeholder"]
    for fel in (ANMALAN["epost"], "ola@birkaskolan.se.example.com"):
        r = client.post("/lamna-in/porten", data={"epost": fel, "val": "elev"})
        assert r.status_code == 400 and BeautifulSoup(r.text, "html.parser").find(id="porten-fel"), fel
    assert not mejl
    porten(client, "ola.idrott@BIRKASKOLAN.se")
    assert _till_sidan(client)


def test_anmalaren_valjer_elever_och_personal_med_lanken(env, mejl, monkeypatch):
    """Användaren 2026-11-01: efter verifieringen kan anmälaren välja elever och personal ur registret."""
    client, db = env
    falsk_ai(monkeypatch)
    assert client.get("/anmal/bekrafta/" + "x" * 43 + "/personer?q=Vera").status_code == 404, "utan länk: ingen sökning"
    lank = _till_sidan(client)
    knappar = [b.get_text(strip=True) for b in BeautifulSoup(client.get(lank).text, "html.parser").select("[data-klassknapp]")]
    assert knappar[:3] == ["Förskola Ekorren", "Förskola Igelkotten", "FA"] and knappar[-1] == "9A", "förskolan först"
    s = BeautifulSoup(client.get(lank + "/personer?q=vera").text, "html.parser")
    assert "Vera Vaskadotter" in s.get_text()
    s = BeautifulSoup(client.get(lank + "/personer?q=Karl").text, "html.parser")
    knapp = s.select_one("[data-valj-elev]")
    assert knapp["data-namn"] == "Karl Kurator" and knapp["data-klass"] == "Kurator", "personalen också, med titeln"
    s = BeautifulSoup(client.get(lank + "/personer?klass=1A").text, "html.parser")
    assert "Ebba Ekdahl" in s.get_text()
    assert "Skriv namnet i texten" in client.get(lank + "/personer?q=Zzzz").text
    hanna = rader(db, "SELECT id FROM person WHERE namn = 'Hanna Holm'")
    karl = rader(db, "SELECT id FROM person WHERE namn = 'Karl Kurator'")
    # Ändrat medvetet (användaren 2026-11-02, kväll): anmälaren väljer bara personerna, inte deras del (det gjorde det
    # svårare att anmäla). AI-stödet sätter delen (test_eht_delar).
    r = client.post(lank, data={**ANMALAN, "person_id": [str(hanna), str(karl), "nej"]})
    assert r.status_code == 200
    aid = _aid(db, r)
    namn = {x[0] for x in sqlite3.connect(db).execute(
        "SELECT d.namn FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id WHERE COALESCE(a.handelse_id, a.id) = "
        "(SELECT COALESCE(handelse_id, id) FROM arende WHERE id = ?)", (aid,))}
    assert {"Hanna Holm", "Karl Kurator", "Vera Vaskadotter"} <= namn, "de valda och namnet i texten"


def test_en_enstaka_krankning_som_har_upphort_avslutas_av_sig_sjalv(env, mejl, monkeypatch):
    """Användaren 2026-11-01: en vanlig kränkning sparas och avslutas "utan att någon ytterligare personlig kontroll
    sker". Elevhälsan och rektorn får ingen notis och inget mejl."""
    client, db = env
    falsk_ai(monkeypatch)
    r = skicka_anmalan(client, ENSTAKA)
    assert r.status_code == 200
    assert "Du hanterar en enstaka kränkning själv" in BeautifulSoup(r.text, "html.parser").find(id="anmal-spar").get_text()
    aid = _aid(db, r)
    status, typ, anteckning = sqlite3.connect(db).execute(
        "SELECT status, typ, avslut_anteckning FROM arende WHERE id = ?", (aid,)).fetchone()
    assert (status, typ) == ("AVSLUTAD", "KRANKNING")
    assert "enstaka kränkning" in anteckning and "Vera" not in anteckning
    anm = _anm(db, aid)
    assert anm["spar"] == "ANMALAREN" and anm["allvar"] == "Eleven upplever sig kränkt" and anm["avslutad_av_sig_sjalv"]
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan'") == 0
    assert not [m for m in mejl if m[1].startswith("Ny anmälan")]
    kvitto = [m for m in mejl if m[1].startswith("Kvitto")][0][2]
    assert "själv" in kvitto
    # Handlingen granskar registratorn som förut.
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE arende_id = ? AND granskad_av IS NULL", (aid,)) >= 1


def test_en_enstaka_krankning_som_inte_har_upphort_vantar_pa_uppfoljningen(env, mejl, monkeypatch):
    client, db = env
    falsk_ai(monkeypatch)
    dag = (date.today() + timedelta(days=10)).isoformat()
    r = skicka_anmalan(client, {**ENSTAKA, "lost": "Vet inte", "uppfoljning": dag})
    aid = _aid(db, r)
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "OPPEN"
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get("/eht").text, "html.parser")
    assert f"/eht/arenden/{aid}" in str(s.find(id="vanliga")) and dag in s.find(id="vanliga").get_text()
    assert f"/eht/arenden/{aid}" not in str(s.find("form", attrs={"hx-post": f"/api/eht/arenden/{aid}/ta"}) or ""), \
        "inte bland ärendena som ingen har tagit"
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert "hanterar kränkningen själv" in s.find(id="vanlig-lage").get_text()
    assert s.select_one("#ta button").get_text() == "Ta över ärendet"
    # Delvis: anmälaren väljer om rektorn ska få veta eller en ny dag.
    client.cookies.clear()
    lank = _lank(mejl, "Kvitto")
    form = BeautifulSoup(client.get(lank).text, "html.parser").find(id="kompl-form")
    assert form.select("input[name=igen]")
    assert client.post(lank, data={"val": "svara", "fungerar": "Delvis"}).status_code == 400, "igen saknas"
    ny = (date.today() + timedelta(days=20)).isoformat()
    r = client.post(lank, data={"val": "svara", "fungerar": "Delvis", "igen": "Nej, jag hanterar det själv och följer upp igen",
                                "ny_uppfoljning": ny})
    assert r.status_code == 200 and ny in BeautifulSoup(r.text, "html.parser").find(id="kompl-klar").get_text()
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "OPPEN"
    lank2 = _lank(mejl, "Ny uppföljning")
    r = client.post(lank2, data={"val": "svara", "fungerar": "Ja, det har slutat"})
    assert r.status_code == 200
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "AVSLUTAD"
    assert "Ja, det har slutat" in rader(db, "SELECT avslut_anteckning FROM arende WHERE id = ?", (aid,))


def test_det_fortsatter_och_rektorn_ska_fa_veta(env, mejl, monkeypatch):
    client, db = env
    falsk_ai(monkeypatch)
    r = skicka_anmalan(client, {**ENSTAKA, "lost": "Vet inte", "uppfoljning": (date.today() + timedelta(days=10)).isoformat()})
    aid = _aid(db, r)
    client.post(_lank(mejl, "Kvitto"), data={"val": "svara", "fungerar": "Nej, det fortsätter",
                                            "igen": "Ja, det har hänt fler gånger (upprepad kränkning)"})
    anm = _anm(db, aid)
    assert anm["spar"] == "ELEVHALSAN" and anm["allvar"] == "Upprepad kränkning" and anm["allvar_av"] == "ANMALAREN"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan'") >= 1


def test_ai_stodet_sorterar_som_nagot_annat_och_den_gar_till_elevhalsan(env, mejl, monkeypatch):
    client, db = env
    falsk_ai(monkeypatch, sort="OVRIGT", sort_text="Klotter", formular={})
    aid = _aid(db, skicka_anmalan(client, ENSTAKA))
    anm = _anm(db, aid)
    assert anm["spar"] == "ELEVHALSAN" and rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "OPPEN"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan'") >= 1


def test_allvarligt_eller_personal_gar_till_elevhalsan_direkt(env, mejl, monkeypatch):
    client, db = env
    falsk_ai(monkeypatch)
    aid = _aid(db, skicka_anmalan(client, {**ENSTAKA, "allvar": "PERSONAL"}))
    anm = _anm(db, aid)
    assert anm["spar"] == "ELEVHALSAN" and anm["allvar"] == "Kränkning av någon i personalen"
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "OPPEN"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan'") >= 1


def test_en_elev_i_flera_anmalningar_och_anmalaren_avgor(env, mejl, monkeypatch):
    """Användaren 2026-11-01: diariet flaggar upprepning av sig självt, men två anmälningar om samma elev är inte
    alltid en upprepad kränkning. Anmälaren avgör."""
    client, db = env
    falsk_ai(monkeypatch)
    forsta = _aid(db, skicka_anmalan(client, ANMALAN))  # VET_INTE: elevhälsan
    assert rader(db, "SELECT typ FROM arende WHERE id = ?", (forsta,)) == "KRANKNING"
    aid = _aid(db, skicka_anmalan(client, ENSTAKA))
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "OPPEN", "inte avslutat: frågan väntar"
    fraga = [m for m in mejl if m[1].startswith("En fråga om din anmälan")]
    assert len(fraga) == 1 and "Vera" not in fraga[0][2]
    assert rader(db, "SELECT sort || status FROM anmal_komplettering WHERE arende_id = ? AND sort = 'UPPREPAD'", (aid,)) == "UPPREPADVANTAR"
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    varning = s.find(id="upprepning-varning")
    assert varning and rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (forsta,)) in varning.get_text()
    logga_in(client, "REVISOR")
    assert client.get(f"/eht/arenden/{aid}").status_code in (403, 404), "fel roll"
    client.cookies.clear()
    lank = _lank(mejl, "En fråga om din anmälan")
    s = BeautifulSoup(client.get(lank).text, "html.parser")
    assert "Vaskadotter" not in s.get_text() and s.select("input[name=upprepad]")
    assert client.post(lank, data={"upprepad": "Kanske"}).status_code == 400
    r = client.post(lank, data={"upprepad": "Ja, det är en upprepad kränkning", "ovrigt": "Det har hänt förut."})
    assert r.status_code == 200
    anm = _anm(db, aid)
    assert anm["spar"] == "ELEVHALSAN" and anm["allvar"] == "Upprepad kränkning"
    assert anm["upprepning"]["svar"] == "Ja, det är en upprepad kränkning" and anm["upprepning"]["antal"] == 1


def test_inte_upprepad_och_arendet_avslutas(env, mejl, monkeypatch):
    client, db = env
    falsk_ai(monkeypatch)
    skicka_anmalan(client, ANMALAN)
    aid = _aid(db, skicka_anmalan(client, ENSTAKA))
    client.cookies.clear()
    r = client.post(_lank(mejl, "En fråga om din anmälan"), data={"upprepad": "Nej, det är inte en upprepad kränkning"})
    assert r.status_code == 200
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "AVSLUTAD"
    assert "inte en upprepad" in rader(db, "SELECT avslut_anteckning FROM arende WHERE id = ?", (aid,))


def test_elevhalsan_tar_over_och_da_avslutas_det_inte_av_sig_sjalvt(env, mejl, monkeypatch):
    from diarium import eht_vanlig
    from diarium.db import connect
    client, db = env
    falsk_ai(monkeypatch)
    aid = _aid(db, skicka_anmalan(client, {**ENSTAKA, "lost": "Vet inte",
                                            "uppfoljning": (date.today() + timedelta(days=10)).isoformat()}))
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    assert _anm(db, aid)["spar"] == "ELEVHALSAN"
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE arende SET anmalan_data = json_set(anmalan_data, '$.lost', ?) WHERE id = ?", (UPPHORT, aid))
    c.close()
    c = connect(db)
    try:
        assert eht_vanlig.kontrollera_alla(c) == 0
    finally:
        c.close()
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "OPPEN"


def test_planen_mot_krankande_behandling(env):
    """Användaren 2026-11-01: planen ska finnas vid anmälan och för elevhälsan, och ses över varje år."""
    from diarium.service import stockholm_now
    client, db = env
    r = client.get("/plan-mot-krankande-behandling")
    assert r.status_code == 200 and BeautifulSoup(r.text, "html.parser").find(id="plan-saknas")
    assert "finns inte" in BeautifulSoup(client.get("/anmal").text, "html.parser").find(id="anmal-plan").get_text()
    logga_in(client, "EHT")
    assert "ingen plan" in BeautifulSoup(client.get("/eht").text, "html.parser").find(id="plan-varning").get_text()
    nu = stockholm_now()
    c = sqlite3.connect(db)
    from diarium import styrdokument
    styrdokument.forbered(c)
    with c:
        c.execute("INSERT INTO styrdokument (nyckel, status, text_md, registrerad_at) VALUES ('plan_krankande', 'GALLER', ?, ?)",
                  ("# Plan mot kränkande behandling\n\n## Vårt arbete\n\nVi främjar trygghet.\n", nu.isoformat(timespec="seconds")))
    c.close()
    client.cookies.clear()
    porten(client, ANMALAN["epost"])  # Ändrat medvetet (2026-11-19, P1): anmälan finns bakom porten.
    r = client.get("/plan-mot-krankande-behandling")
    s = BeautifulSoup(r.text, "html.parser")
    assert r.status_code == 200 and s.select_one(".plan-text h2").get_text() == "Vårt arbete"
    assert s.select_one(".plan-text").find("h1") is None, "rubriken bara en gång"
    assert BeautifulSoup(client.get("/anmal").text, "html.parser").select_one("#anmal-plan a")["href"] == "/plan-mot-krankande-behandling"
    logga_in(client, "EHT")
    assert not BeautifulSoup(client.get("/eht").text, "html.parser").find(id="plan-varning")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE styrdokument SET registrerad_at = ?", ((nu - timedelta(days=400)).isoformat(timespec="seconds"),))
    c.close()
    assert "ses över nu" in BeautifulSoup(client.get("/eht").text, "html.parser").find(id="plan-varning").get_text()
    # Användaren 2026-11-02: från Elevärenden fanns ingen väg tillbaka. Inloggad syns menyn och länken tillbaka.
    s = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
    assert s.select_one(".tillbaka-nav a")["href"] == "/eht" and s.select_one("nav a[href='/eht']")
    logga_in(client, "REVISOR")
    s = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
    assert s.select_one(".tillbaka-nav a")["href"] == "/" and s.select_one(".plan-text"), "fel roll: startsidan"
    client.cookies.clear()
    s = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
    assert s.select_one(".tillbaka-nav a")["href"] == "/anmal"


def test_demons_register_gar_fran_forskolan_till_arskurs_9(env):
    from diarium import skolregister
    from diarium.db import connect
    client, db = env
    klasser = {r[0] for r in sqlite3.connect(db).execute("SELECT DISTINCT klass FROM person WHERE typ = 'ELEV'")}
    assert {"Förskola Ekorren", "Förskola Igelkotten", "FA", *(f"{i}A" for i in range(1, 10))} <= klasser
    ordning = sorted(["8A", "FA", "1A", "Förskola Ekorren", "10A", "7B"], key=skolregister.klass_ordning)
    assert ordning == ["Förskola Ekorren", "FA", "1A", "7B", "8A", "10A"]
    # En äldre demo (bara 7A, 7B och 8A) får det som saknas, och inget dubbelt.
    c = sqlite3.connect(db)
    with c:
        c.execute("DELETE FROM person_mentor WHERE elev_id IN (SELECT id FROM person WHERE klass IN ('1A', 'FA'))")
        c.execute("DELETE FROM person WHERE klass IN ('1A', 'FA') AND kalla = 'DEMO'")
    fore = c.execute("SELECT COUNT(*) FROM person WHERE kalla = 'DEMO'").fetchone()[0]
    c.close()
    k = connect(db)
    try:
        skolregister.demo_seed(k)
        skolregister.demo_seed(k)
    finally:
        k.close()
    c = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM person WHERE kalla = 'DEMO'").fetchone()[0] == fore + 8
    assert c.execute("SELECT COUNT(*) FROM person WHERE namn = 'Ebba Ekdahl'").fetchone()[0] == 1
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get("/eht").text, "html.parser")
    knappar = [b.get_text(strip=True) for b in s.select("[data-klassknapp]")]
    assert knappar.index("Förskola Ekorren") < knappar.index("FA") < knappar.index("1A") < knappar.index("9A")


def test_svaret_pa_ai_stodets_fraga_i_en_enstaka_krankning(env, mejl, monkeypatch):
    """AI-stödet frågar anmälaren efter det som saknas. Kvittot på svaret säger vad som händer nu, inte att
    elevhälsan hör av sig (ingen i elevhälsan läser en enstaka kränkning)."""
    from diarium import eht_komplettera
    from diarium.db import connect
    client, db = env
    falsk_ai(monkeypatch)
    aid = _aid(db, skicka_anmalan(client, {**ENSTAKA, "lost": "Vet inte",
                                            "uppfoljning": (date.today() + timedelta(days=10)).isoformat()}))
    c = connect(db)
    try:
        eht_komplettera.skapa(c, aid, ["Vem var det?"], "AI", "AI")
    finally:
        c.close()
    client.cookies.clear()
    r = client.post(_lank(mejl, "En fråga"), data={"val": "svara", "svar-0": "En klasskamrat."})
    assert r.status_code == 200
    text = BeautifulSoup(r.text, "html.parser").find(id="kompl-svar-vanlig").get_text()
    # Ändrat medvetet (2026-11-19, E3): texten för anmälaren nämner inte AI.
    assert "Saknas något fortfarande" in text and "AI" not in text and "elevhälsan" not in text.lower()


def test_rektorn_ser_inte_en_enstaka_krankning_i_vantar_pa_dig(env, mejl, monkeypatch):
    """UX-genomgången 2026-11-02: rektorns Idag visade en enstaka kränkning som "Ingen ansvarar för det än", fast
    anmälaren hanterar den själv. Elevhälsans lista Anmälaren hanterar själv visar den fortfarande."""
    client, db = env
    falsk_ai(monkeypatch)
    aid = _aid(db, skicka_anmalan(client, {**ENSTAKA, "lost": "Vet inte",
                                            "uppfoljning": (date.today() + timedelta(days=10)).isoformat()}))
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    logga_in(client, "BESLUTSFATTARE")
    assert nr not in BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora").get_text()
    assert f"/eht/arenden/{aid}" in str(BeautifulSoup(client.get("/eht").text, "html.parser").find(id="vanliga"))


def test_ai_stodet_laser_svaret_och_fragar_inte_samma_sak_igen(env, mejl, monkeypatch):
    """UX-genomgången 2026-11-02: anmälaren svarade "Det var Felix Fält i 1A", och AI-stödet frågade samma sak igen,
    för det läste bara anmälan. Nu läser det svaren, och ett namn i svaret kopplas till registret."""
    from diarium import eht_komplettera
    from diarium.db import connect
    client, db = env
    anrop = []
    falsk_ai(monkeypatch, anrop=anrop, personer=[{"namn": "Felix Fält", "roll": "ELEV", "klass": "1A"}])
    aid = _aid(db, skicka_anmalan(client, {**ENSTAKA, "lost": "Vet inte", "vad": "Hugo Hägg i 1A blev kallad fula ord.",
                                            "uppfoljning": (date.today() + timedelta(days=10)).isoformat()}))
    assert "Felix" not in str(_anm(db, aid).get("ai_personer")), "namnet står inte i anmälan: inte kopplat"
    c = connect(db)
    try:
        eht_komplettera.skapa(c, aid, ["Vem kallade eleven fula ord?"], "AI", "AI")
    finally:
        c.close()
    client.cookies.clear()
    fore = len(anrop)
    assert client.post(_lank(mejl, "En fråga"), data={"val": "svara", "svar-0": "Det var Felix Fält i 1A."}).status_code == 200
    prompt = [p for typ, _, p in anrop[fore:] if typ == "sort"][0]
    assert "Fråga: Vem kallade eleven fula ord?" in prompt and "Svar: Det var Felix Fält i 1A." in prompt
    assert _anm(db, aid)["svar"][0]["svar"] == ["Det var Felix Fält i 1A."]
    namn = {r[0] for r in sqlite3.connect(db).execute(
        "SELECT d.namn FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id WHERE COALESCE(a.handelse_id, a.id) = "
        "(SELECT COALESCE(handelse_id, id) FROM arende WHERE id = ?)", (aid,))}
    assert "Felix Fält" in namn
