"""Elevhälsoteamets roll och portal (användaren 2026-10-21, docs/plan/2026-10-21_eht.md, reglerna E1–E10).

EHT arbetar med elevärenden i sin egen portal (/eht) och ser eller beslutar aldrig något i diariet. Registratorn ser ett
elevärende med nummer, rubrik, status och handlingar, aldrig deltagare, uppgifter eller avslutsanteckning. Allt går
genom HTTP, som en människa gör (AGENTS.md T1), och varje regel prövas också med fel roll (T3).
"""
import os
import re
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import (DELTAGARE_VAG, ELEV, UPPGIFT_VAG, cid, env, id_for_roll,  # noqa: E402,F401
                                logga_in, rader, skapa_elevarende)

RESULTAT = {"anteckning": "Utrett med samtal, åtgärder gjorda och uppföljda."}


def byt(client, roll):
    client.cookies.clear()
    return logga_in(client, roll)


def _alla_klara(client, db, aid):
    """EHT markerar varje steg som gjort. Rektorns steg (eht_mallar.REKTORNS, F1 i
    docs/plan/2026-10-24_rektorns_steg_utred_direkt.md) gör rektorn: EHT får 403 på /klar, rektorn 200."""
    from diarium.eht_mallar import REKTORNS
    for uid, mall in __import__("sqlite3").connect(db).execute(
            "SELECT id, mall FROM arende_uppgift WHERE arende_id = ?", (aid,)).fetchall():
        if mall in REKTORNS:
            assert client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=cid(client)).status_code == 403
            byt(client, "BESLUTSFATTARE")
            assert client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=cid(client)).status_code == 200
            byt(client, "EHT")
        else:
            assert client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=cid(client)).status_code == 200


def vanligt_arende(client):
    """Ett ärende som inte är ett elevärende, skapat av registratorn."""
    byt(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": "Avtal med leverantör", "typ": "AVTAL"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    return r.json()["id"]


def _get_vagar():
    from diarium.api import app
    vagar = []
    for r in app.routes:
        if "GET" in getattr(r, "methods", set()) and not r.path.startswith(("/static", "/eht")):
            vagar.append(re.sub(r"\{[^}]+\}", "1", r.path))
    return sorted(set(vagar))


# ---------------------------------------------------------------- E1: bara portalen


def test_e1_eht_hamnar_i_portalen(env):
    client, db = env
    logga_in(client, "EHT")
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/eht", (r.status_code, r.headers.get("location"))
    r = client.get("/eht")
    assert r.status_code == 200, r.text[:200]
    soup = BeautifulSoup(r.text, "html.parser")
    meny = soup.find("nav", attrs={"aria-label": "Huvudmeny"})
    # Statistik för elevhälsan kom till 2026-10-24 (användaren); den är EHT:s egen sida, inte diariets.
    # Ändrat medvetet (användaren 2026-11-03): Elever och personal heter Sök och söker också ärenden och handlingar.
    assert [(a["href"], a.get_text()) for a in meny.find_all("a")] == [
        ("/eht", "Elevärenden"), ("/eht/sok", "Sök"), ("/eht/statistik", "Statistik")], \
        "EHT ska bara ha Elevärenden, Sök och Statistik i menyn"
    # Användaren 2026-10-22: EHT får chatten, men den svarar bara om elevärendena (test_eht_chatt.py).
    assert soup.find(id="chatt") and soup.find(id="chatt-sidhjalp"), "Chatten och ?-knappen för sidhjälpen finns"
    assert "ai-ansikte-eht.svg" in soup.find(id="chatt").find("img", class_="chatt-ansikte")["src"], "EHT:s chatt har sitt ansikte"
    # Sidans instruktion ligger bakom ?-ikonen vid rubriken, inte som en rad (användaren 2026-10-22).
    assert soup.find(id="instruktion") is None and soup.select_one(".rubrik-med-hjalp details.hjalp")
    hjalp = client.get("/api/sidhjalp", params={"sida": "/eht"})
    assert hjalp.status_code == 200 and "elevhälsoteamet" in hjalp.json()["sida"]["text"]
    # Ändrat medvetet (S5c, docs/plan/2026-11-13_sex_beslut.md; utvidgat med /wiki 2026-11-24 T2 P3-IMP-13):
    # /wiki och /hjalp finns i menyn och visar inget ur diariet.
    for lank in ("/sok", "/bladdra", "/skapa", "/statistik", "/installningar"):
        assert not soup.find("a", href=lank), f"EHT ser en länk till {lank}"
    assert soup.find("a", href="/wiki")


def test_e1_ingen_diarievag_ar_oppen_for_eht(env):
    """Varje GET-väg i appen utanför portalen: en sida skickar EHT till /eht, ett API svarar 403. En väg som svarar
    200 måste vara offentlig, alltså svara likadant för den som inte är inloggad."""
    from fastapi.testclient import TestClient
    from diarium.api import app
    client, db = env
    anonym = TestClient(app)
    logga_in(client, "EHT")
    # Lagwikin är öppen för EHT: chatten länkar till den som källa (2026-10-22). Den har inget ur diariet.
    # Rundturen (2026-10-23) är personens egen och har inget ur diariet: EHT får sina egna steg (tests/test_tur.py).
    # Ändrat medvetet (analysen 2026-11-02, 3.1, godkänd av användaren 2026-11-03): /api/chat/steg säger bara vad
    # AI-stödet gör med personens egen fråga i chatten (EHT har chatten), inget ur diariet (tests/test_chatt_steg.py).
    # Ändrat medvetet (S5c): /hjalp skickar EHT till sin egen handbok, som inte har något ur diariet.
    # Ändrat medvetet (2026-11-20, TJ9 i docs/plan/2026-11-19_tjanstebehov.md): /tjanst listar bara de begäranden om
    # uppgifter för arbetet som väntar på elevhälsan eller som den har prövat, inget annat ur diariet (tests/test_tjanst.py).
    # Ändrat medvetet (beslut av användaren 2026-12-02, A6 i docs/plan/2026-12-02_ai_status_i_fraga_ai.md): /api/ai/aktivitet
    # visar bara pågående EHT-jobb för elevhälsan och aldrig något ur diariet (tests/test_ai_narvaro.py).
    tillatna = {"/mitt-konto", "/loggut", "/tema.css", "/epost-verifiera", "/wiki", "/api/tur", "/api/chat/steg",
                "/api/ai/aktivitet", "/hjalp", "/tjanst"}
    oppna = []
    for vag in _get_vagar():
        if vag in tillatna or vag.startswith("/wiki/"):
            continue
        r = client.get(vag, follow_redirects=False)
        if vag.startswith("/api/"):
            ok = r.status_code in (401, 403, 404, 405) or anonym.get(vag, follow_redirects=False).status_code == r.status_code
        elif r.status_code in (301, 302, 303, 307):
            ok = r.headers.get("location") == "/eht" or \
                anonym.get(vag, follow_redirects=False).headers.get("location") == r.headers.get("location")
        else:
            ok = r.status_code >= 400 or anonym.get(vag, follow_redirects=False).status_code == r.status_code
        if not ok:
            oppna.append((vag, r.status_code))
    assert not oppna, f"EHT når diariet här: {oppna}"


def test_e1_varje_skrivande_api_ar_stangt_for_eht(env):
    """Varje POST-väg under /api utanför EHT_VAGAR svarar 403 för EHT, också vägar som läggs till senare."""
    from diarium.api import app
    from diarium.auth import eht_far
    client, db = env
    logga_in(client, "EHT")
    vagar = sorted({re.sub(r"\{[^}]+\}", "1", r.path) for r in app.routes if "POST" in getattr(r, "methods", set())})
    vagar = [v for v in vagar if v.startswith("/api/") and not eht_far(v)]
    assert len(vagar) > 100, len(vagar)
    oppna = [(v, s) for v in vagar if (s := client.post(v, headers=cid(client), follow_redirects=False).status_code) != 403]
    assert not oppna, f"EHT når de här vägarna: {oppna}"
    # Vägarna som EHT får använda prövar ändå ärendet: ett vanligt ärende är stängt (E3).
    aid = vanligt_arende(client)
    byt(client, "EHT")
    for v in ("deltagare", "uppgift", "tilldela", "avsluta", "uppgift/1/klar"):
        assert client.post(f"/api/arenden/{aid}/{v}", headers=cid(client)).status_code == 403, v
    for v in ("ta", "fil", "anteckning"):
        assert client.post(f"/api/eht/arenden/{aid}/{v}", headers=cid(client)).status_code == 404, v


def test_e1_eht_kan_inte_skriva_i_diariet(env):
    client, db = env
    aid = vanligt_arende(client)
    hid = rader(db, "SELECT MIN(id) FROM handling")
    byt(client, "EHT")
    for vag, data in ((f"/api/arenden/{aid}/uppgifter", {"rubrik": "Ny rubrik"}),
                      (f"/api/handlingar/{hid}/makulera", {"skal": "FEL"}),
                      (f"/api/handlingar/{hid}/arende", {"arende_id": str(aid)}),
                      ("/api/skapa/anteckning", {"rubrik": "Samtal", "text": "x", "typ": "MOTE"})):
        # /api/chat är öppen för EHT sedan 2026-10-22 (användaren), men bara med elevärendenas verktyg:
        # test_eht_chatt.test_eht_far_bara_elevarendenas_verktyg.
        r = client.post(vag, data=data, headers=cid(client), follow_redirects=False)
        assert r.status_code == 403, (vag, r.status_code, r.text[:200])


# ---------------------------------------------------------------- E2: EHT beslutar aldrig


def test_e2_eht_far_aldrig_besluta(env):
    """Blir någon EHT tas rätten att besluta bort, och EHT kan inte få den."""
    from diarium.delegation import ROLLER_MED_BESLUTSRATT
    client, db = env
    assert "EHT" not in ROLLER_MED_BESLUTSRATT
    bo = id_for_roll(db, "BESLUTSFATTARE")
    import sqlite3
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anvandare SET far_besluta = 1 WHERE id = ?", (bo,))
    c.close()
    byt(client, "SYSADMIN")
    r = client.post(f"/api/anvandare/{bo}/roll", data={"roll": "EHT"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    assert rader(db, "SELECT roll FROM anvandare WHERE id = ?", (bo,)) == "EHT"
    assert rader(db, "SELECT far_besluta FROM anvandare WHERE id = ?", (bo,)) == 0


# ---------------------------------------------------------------- E3: bara elevärenden


def test_e3_eht_ser_och_skapar_bara_elevarenden(env):
    client, db = env
    aid = vanligt_arende(client)
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    byt(client, "EHT")
    assert client.get(f"/eht/arenden/{aid}").status_code == 404
    assert nr not in client.get("/eht?visa=alla").text
    r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": ELEV}, headers=cid(client))
    assert r.status_code == 403, r.text[:200]
    r = client.post("/api/arenden", data={"rubrik": "Avtal", "typ": "AVTAL"}, headers=cid(client))
    assert r.status_code == 403, r.text[:200]
    assert rader(db, "SELECT COUNT(*) FROM arende WHERE rubrik = 'Avtal'") == 0


# ---------------------------------------------------------------- E4: registratorn ser bara ramen


def test_e4_registratorn_ser_bara_nummer_rubrik_och_status(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    assert client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": ELEV}, headers=cid(client)).status_code == 200
    _alla_klara(client, db, aid)
    assert client.post(f"/api/arenden/{aid}/avsluta", data=RESULTAT, headers=cid(client)).status_code == 200
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    for roll in ("ADMIN", "SYSADMIN"):
        byt(client, roll)
        r = client.get(f"/arenden/{aid}")
        assert r.status_code == 200, r.text[:200]
        assert nr in r.text and "Kränkande behandling" in r.text and "Avslutat" in r.text
        assert ELEV not in r.text, f"{roll} ser deltagarens namn"
        assert "Dokumentera vad som hände" not in r.text, f"{roll} ser uppgifterna"  # förut "Informera rektorn": användaren 2026-10-24 tog bort utskicket, steget dokumenterar
        assert "åtgärder gjorda" not in r.text, f"{roll} ser avslutsanteckningen"
        assert client.get("/eht").status_code == 403, f"{roll} når EHT-portalen"
        api = client.get(f"/api/arenden/{aid}")
        assert api.status_code == 200 and "åtgärder gjorda" not in api.text, f"{roll} ser avslutet i API:t"


def test_e4_registratorn_kan_inte_arbeta_i_elevarendet(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    uid = rader(db, "SELECT MIN(id) FROM arende_uppgift WHERE arende_id = ?", (aid,))
    byt(client, "ADMIN")
    rita = id_for_roll(db, "ADMIN")
    for vag, data in ((DELTAGARE_VAG.format(aid=aid), {"roll": "ELEV", "namn": ELEV}),
                      (UPPGIFT_VAG.format(aid=aid), {"text": "x", "ansvarig": str(rita), "tidsmal_at": "2027-05-01"}),
                      (f"/api/arenden/{aid}/tilldela", {"tilldelad_id": str(rita)}),
                      (f"/api/arenden/{aid}/uppgift/{uid}/klar", {}),
                      (f"/api/arenden/{aid}/avsluta", RESULTAT),
                      (f"/api/eht/arenden/{aid}/anteckning", {"rubrik": "Samtal", "text": "x"})):
        r = client.post(vag, data=data, headers=cid(client))
        assert r.status_code == 403, (vag, r.status_code, r.text[:200])
    assert rader(db, "SELECT COUNT(*) FROM arende_deltagare WHERE arende_id = ?", (aid,)) == 0
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "OPPEN"


# ---------------------------------------------------------------- E5: rektorn ser allt


def test_e5_rektorn_har_eht_i_menyn_och_arbetar_dar(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    assert client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": ELEV}, headers=cid(client)).status_code == 200
    byt(client, "BESLUTSFATTARE")
    meny = BeautifulSoup(client.get("/").text, "html.parser").find("nav", attrs={"aria-label": "Huvudmeny"})
    assert meny.find("a", href="/eht"), "Rektorn ska ha EHT i menyn"
    r = client.get(f"/eht/arenden/{aid}")
    assert r.status_code == 200 and ELEV in r.text
    assert f'href="/eht/arenden/{aid}"' in client.get(f"/arenden/{aid}").text, "Diariets ärendesida länkar till EHT"


# ---------------------------------------------------------------- E6: vem som kan ansvara


def test_e6_bara_eht_och_rektorn_ansvarar_for_elevarenden(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    eva = id_for_roll(db, "EHT")
    for roll in ("ADMIN", "SYSADMIN", "REVISOR"):
        annan = id_for_roll(db, roll)
        r = client.post(f"/api/arenden/{aid}/tilldela", data={"tilldelad_id": str(annan)}, headers=cid(client))
        assert r.status_code == 400, (roll, r.status_code)
        r = client.post(UPPGIFT_VAG.format(aid=aid), headers=cid(client),
                        data={"text": "x", "ansvarig": str(annan), "tidsmal_at": "2027-05-01"})
        assert r.status_code == 400, (roll, r.status_code)
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) == eva
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 0
    bo = id_for_roll(db, "BESLUTSFATTARE")
    r = client.post(f"/api/arenden/{aid}/tilldela", data={"tilldelad_id": str(bo)}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    # Listan på sidan har bland diarieanvändare bara EHT och rektorn (ändrat medvetet: PU3, beslut av användaren
    # 2026-12-07 — personal ur skolregistret med 'person:<id>' kan numera också tilldelas uppgifter i elevärenden,
    # medan ADMIN/SYSADMIN/REVISOR fortsatt aldrig får stå med; ansvarslistan #ansv-tilldelad är bara EHT och rektor).
    sida = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    val = sida.find(id="upp-ansvarig")
    # Rollen står efter namnet (ändrat medvetet: användaren 2026-10-23 vill se rollen i alla listor med användare).
    assert {o.get_text() for o in val.find_all("option") if o.get("value") and not o["value"].startswith("person:")} == {
        "Eva Elevhälsa (elevhälsoteamet)", "Bo Beslutsfattare (beslutsfattare)"}
    ansv = sida.find(id="ansv-tilldelad")
    assert {o.get_text() for o in ansv.find_all("option") if o.get("value")} == {
        "Eva Elevhälsa (elevhälsoteamet)", "Bo Beslutsfattare (beslutsfattare)"}
    # Och tvärtom: EHT ansvarar inte för ett vanligt ärende.
    vanligt = vanligt_arende(client)
    r = client.post(f"/api/arenden/{vanligt}/tilldela", data={"tilldelad_id": str(eva)}, headers=cid(client))
    assert r.status_code == 400, r.text[:200]


# ---------------------------------------------------------------- E7: skapa och ta ärendet


def test_e7_nytt_elevarende_i_portalen(env):
    client, db = env
    logga_in(client, "EHT")
    sida = BeautifulSoup(client.get("/eht").text, "html.parser")
    form = sida.find("form", attrs={"hx-post": "/api/arenden"})
    assert form is not None and {o["value"] for o in form.find_all("option") if o.get("value")} == \
        {"KRANKNING", "ELEVHALSA", "FRANVARO"}  # skadegörelse bort: användaren 2026-10-24 kväll. Ändrat medvetet (användaren 2026-11-03): klagomål och olycka är diariets ärenden, inte elevhälsans.
    # Upprepad: då kräver lagen anmälan till huvudmannen (6 kap. 10 §, användaren 2026-10-25), och steget finns.
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7",
                                          "allvar": "Upprepad kränkning"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    assert r.headers["HX-Redirect"] == f"/eht/arenden/{aid}"
    eva = id_for_roll(db, "EHT")
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) == eva
    # Anmälan till huvudmannen är rektorns uppgift (skollagen 6 kap. 10 § fjärde stycket; användaren 2026-10-21:
    # "gör det du tycker är bäst" – seniorn lade den på rektorn). De andra fyra är skaparens.
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND ansvarig = ?", (aid, eva)) == 4
    assert rader(db, "SELECT ansvarig FROM arende_uppgift WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN'", (aid,)) == \
        id_for_roll(db, "BESLUTSFATTARE")
    assert "Dokumentera vad som hände" in BeautifulSoup(client.get("/eht").text, "html.parser").find(id="vantar").get_text()  # förut "Informera rektorn": användaren 2026-10-24 tog bort utskicket, steget dokumenterar
    # En rubrik med personnummer vägras, som i diariet.
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Elev 120101-1234"}, headers=cid(client))
    assert r.status_code == 400


def test_e7_registratorns_elevarende_tas_av_eht(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client, "KRANKNING")
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) is None
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 0, \
        "Registratorn får inga uppgifter i ett elevärende"
    byt(client, "EHT")
    # Ändrat medvetet (användaren 2026-11-02): listorna är egna hopfällbara delar; de otagna står i #utan-del, och "Jag tar ärendet" stannar på /eht (?stanna=1).
    utan = BeautifulSoup(client.get("/eht").text, "html.parser").find(id="utan-del")
    assert utan.find("form", attrs={"hx-post": f"/api/eht/arenden/{aid}/ta?stanna=1"}), "Ärendet ska stå bland dem ingen har tagit"
    r = client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    eva = id_for_roll(db, "EHT")
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) == eva
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND ansvarig = ?", (aid, eva)) == 4, \
        "Fyra till den som tog ärendet, anmälan till huvudmannen till rektorn"
    # Ändrat medvetet (användaren 2026-11-02): den som redan ansvarar får inget fel när hen tar ärendet igen (chatten
    # frågade två gånger); inget ändras och inget loggas. Någon annan får fortfarande 409 (test_eht_oversikt).
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende' AND rad_id = ? AND kanal = 'arende_ta'",
                 (str(aid),)) == 1


# ---------------------------------------------------------------- E8: filer och anteckningar


def test_e8_fil_och_anteckning_blir_handlingar_i_arendet(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    r = client.post(f"/api/eht/arenden/{aid}/fil", headers=cid(client), data={"riktning": "UPPRATTAD"},
                    files={"fil": ("plan.txt", b"Plan for atgarder, version 1 (EHT-test).", "text/plain")})
    assert r.status_code == 200, r.text[:200]
    hid = r.json()["handling_id"]
    r = client.post(f"/api/eht/arenden/{aid}/anteckning", headers=cid(client),
                    data={"rubrik": "Samtal med eleven", "text": "Vi pratade om rasterna.", "typ": "MOTE"})
    assert r.status_code == 200, r.text[:200]
    ant = r.json()["handling_id"]
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE arende_id = ? AND id IN (?, ?)", (aid, hid, ant)) == 2
    sida = client.get(f"/eht/arenden/{aid}").text
    assert "Samtal med eleven" in sida and "granska" not in sida.lower(), "EHT ser inte diariets granskning"
    fil_id = rader(db, "SELECT id FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,))
    assert f"/eht/filer/{fil_id}" in sida
    r = client.get(f"/eht/filer/{fil_id}")
    assert r.status_code == 200 and b"EHT-test" in r.content
    # En fil utanför elevärendena finns inte för EHT.
    annan = rader(db, "SELECT MIN(f.id) FROM fil f JOIN handling h ON h.id = f.handling_id WHERE h.arende_id IS NULL")
    assert client.get(f"/eht/filer/{annan}").status_code == 404
    # Ändrat medvetet (S4): en sida utanför EHT förklarar i stället för att tyst skicka till /eht.
    assert client.get(f"/filer/{fil_id}", follow_redirects=False).status_code == 403
    # Registratorn granskar handlingarna som vanligt.
    byt(client, "ADMIN")
    assert "Samtal med eleven" in client.get(f"/arenden/{aid}").text


# ---------------------------------------------------------------- E9: EHT avslutar


def test_e9_eht_avslutar_nar_allt_ar_gjort(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "FRANVARO")  # Ändrat medvetet (användaren 2026-11-03): klagomål och olycka är diariets ärenden, inte elevhälsans.
    r = client.post(f"/api/arenden/{aid}/avsluta", data=RESULTAT, headers=cid(client))
    assert r.status_code == 409, "Uppgifterna är inte gjorda"
    avsluta = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="avsluta")
    assert avsluta.find("form") is None and "uppgifter är kvar" in avsluta.get_text(), \
        "Med öppna uppgifter visar sidan varför ärendet inte kan avslutas, inte ett formulär som vägras"
    _alla_klara(client, db, aid)
    avsluta = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="avsluta")
    assert avsluta.find("textarea", attrs={"name": "anteckning"}) is not None, "Allt gjort: formuläret syns"
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": ""}, headers=cid(client))
    assert r.status_code == 400, "Utan skrivet resultat avslutas inget"
    r = client.post(f"/api/arenden/{aid}/avsluta", data=RESULTAT, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    assert r.headers["HX-Redirect"] == f"/eht/arenden/{aid}"
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "AVSLUTAD"
    assert rader(db, "SELECT COUNT(*) FROM beslut WHERE arende_id = ?", (aid,)) == 0, "Ett avslut är inget beslut"
    sida = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser").find(id="avsluta")
    assert "åtgärder gjorda" in sida.get_text() and sida.find("form") is None
    assert client.post(f"/api/eht/arenden/{aid}/anteckning", headers=cid(client),
                       data={"rubrik": "Sent", "text": "x"}).status_code == 409


# ---------------------------------------------------------------- E10: revisorn


def test_e10_revisorn_nar_inte_eht(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    assert client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": ELEV}, headers=cid(client)).status_code == 200
    byt(client, "REVISOR")
    assert client.get("/eht").status_code == 403
    assert client.get(f"/eht/arenden/{aid}").status_code == 403
    assert ELEV not in client.get(f"/arenden/{aid}").text
    # En egen uppgift i ett elevärende kan säga något om eleven: loggen vet bara att den finns.
    byt(client, "EHT")
    r = client.post(UPPGIFT_VAG.format(aid=aid), headers=cid(client),
                    data={"text": "Boka samtal om oron hemma", "ansvarig": str(id_for_roll(db, "EHT")), "tidsmal_at": "2027-05-01"})
    assert r.status_code == 200, r.text[:200]
    byt(client, "REVISOR")
    export = client.get("/api/logg/export")
    assert export.status_code == 200 and "oron hemma" not in export.text and ELEV not in export.text
