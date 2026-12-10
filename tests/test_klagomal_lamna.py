"""HTTP-tester för klagomålsformulär: publikt (/klagomal/lamna, P1-EXT-01) och i Personalingången bakom Porten
(/lamna-in/klagomal, KP1–KP4). Samlar tidigare test_klagomal_lamna.py och test_klagomal_personalingang.py
(AGENTS.md T1, T3, T4)."""
import json
import os
import re
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_eht_anmal import ANMALAN  # noqa: E402
from test_en_sida import _utan_ai  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401


@pytest.fixture(autouse=True)
def _rensa_rate_limit():
    from diarium import klagomal_rutter
    klagomal_rutter._KLAGOMAL_SENASTE.clear()
    if hasattr(klagomal_rutter, "_PERSONAL_KLAGOMAL_SENASTE"):
        klagomal_rutter._PERSONAL_KLAGOMAL_SENASTE.clear()
    yield
    klagomal_rutter._KLAGOMAL_SENASTE.clear()
    if hasattr(klagomal_rutter, "_PERSONAL_KLAGOMAL_SENASTE"):
        klagomal_rutter._PERSONAL_KLAGOMAL_SENASTE.clear()


@pytest.fixture
def mejl(monkeypatch):
    return falsk_post(monkeypatch)


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def test_publikt_klagomal_form_validering_triage_och_grans(env):
    """P1-EXT-01: länkar från /hjalp, validering/honeypot, skola+huvudman med noll PII, IP-gräns och CSRF-undantag."""
    from diarium import klagomal_rutter
    from diarium.service import inkorg_lista
    client, db = env
    anonym = TestClient(client.app)

    # 1. Länkar och formulärstruktur. Ändrat medvetet (beslut av användaren 2026-12-10, I1/I3): allmänheten mejlar;
    # formuläret tar bara emot inloggade och personal bakom porten.
    assert 'href="/klagomal/lamna"' not in anonym.get("/hjalp").text
    assert 'href="/klagomal/lamna"' not in anonym.get("/hjalp/externa/klagomal_och_synpunkter").text
    assert anonym.get("/klagomal/lamna").status_code == 403
    porten(anonym)
    r = anonym.get("/klagomal/lamna")
    assert r.status_code == 200
    s = BeautifulSoup(r.text, "html.parser")
    assert s.select_one('form#klagomal-lamna-form[action="/klagomal/lamna"]') is not None
    assert s.select_one('input[name="webbplats"]') is not None
    assert [x["value"] for x in s.select('input[name="steg1"]')] == ["PRATAT", "BRADSKANDE", "NEJ"]
    assert [x["value"] for x in s.select('input[name="mottagare"]')] == ["SKOLA", "HUVUDMAN"]

    # 2. Validering: steg1, honeypot, för kort text skapar inget ärende.
    for steg1 in ("", "NEJ"):
        r_s1 = anonym.post("/klagomal/lamna", data={
            "steg1": steg1, "mottagare": "SKOLA", "omrade": "BEMOTANDE",
            "text": "Vi har synpunkter på kommunikationen kring utflykterna.",
        })
        assert r_s1.status_code == 400 and r_s1.headers.get("X-Fel-Falt") == "steg1" and "prata med" in r_s1.text.lower()
    assert anonym.post("/klagomal/lamna", data={
        "steg1": "PRATAT", "mottagare": "SKOLA", "omrade": "BEMOTANDE",
        "text": "Automatiserad text som försöker skicka skräp.", "webbplats": "https://spam.example",
    }).status_code == 400
    r_kort = anonym.post("/klagomal/lamna", data={
        "steg1": "PRATAT", "mottagare": "SKOLA", "omrade": "BEMOTANDE", "text": "Kort",
    })
    assert r_kort.status_code == 400 and r_kort.headers.get("X-Fel-Falt") == "text"
    c = _db(db)
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'klagomal_webb'").fetchone()[0] == 0

    # 3. HUVUDMAN + SKOLA anonymt med noll PII och registrator-triage.
    r_huv = anonym.post("/klagomal/lamna", data={
        "steg1": "BRADSKANDE", "mottagare": "HUVUDMAN", "enhet": "Förskolan Solen", "omrade": "STOD",
        "text": "Mitt barn Klara Kvast på Förskolan Solen fick inte särskilt stöd efter mötet med rektorn.",
        "namn": "Kalle Kvast", "kontakt": "kalle.kvast@example.se",
    })
    assert r_huv.status_code == 200, r_huv.text[:300]
    nr = BeautifulSoup(r_huv.text, "html.parser").select_one("#klagomal-nr").get_text(strip=True)
    assert nr
    a = c.execute("SELECT id, typ, rubrik, omrade FROM arende WHERE arende_nr = ?", (nr,)).fetchone()
    assert a["typ"] == "KLAGOMAL" and a["omrade"] == "STOD" and "stöd och elevhälsa" in a["rubrik"].lower()
    for pii in ("Klara", "Kvast", "Kalle", "example.se", "särskilt stöd"):
        assert pii.lower() not in a["rubrik"].lower()
    h = c.execute(
        "SELECT id, allman_status, process_kod, riktning, kanal, beskrivning, sekretess_lagrum, sekretess_falt, granskad_av "
        "FROM handling WHERE arende_id = ?", (a["id"],),
    ).fetchone()
    assert h["allman_status"] == "ALLMAN" and h["process_kod"] is None
    assert h["id"] in {r["id"] for r in inkorg_lista(c)}
    assert h["riktning"] == "INKOMMEN" and h["kanal"] == "WEBB" and h["granskad_av"] is None
    assert json.loads(h["sekretess_lagrum"]) == ["OSL 23:1"] and json.loads(h["sekretess_falt"]) == ["avsandare"]
    assert "Kvast" not in h["beskrivning"]
    k = c.execute("SELECT vad, kanal, enhet, kontakt FROM klagomal WHERE arende_id = ?", (a["id"],)).fetchone()
    assert k is not None and k["vad"] == "Stöd och elevhälsa" and k["kanal"] == "Webbformulär" and k["enhet"] == "Förskolan Solen"
    assert "Klara" not in k["vad"] and "Kvast" not in k["vad"]
    loggar = c.execute("SELECT fore, efter, orsak FROM audit_logg WHERE tabell = 'klagomal_webb'").fetchall()
    assert len(loggar) == 1
    for rad in loggar:
        allt = " ".join(str(x or "") for x in (rad["fore"], rad["efter"], rad["orsak"]))
        for pii in ("Klara", "Kvast", "Kalle", "example.se"):
            assert pii not in allt
    notis = c.execute("SELECT skal, lank FROM notis WHERE skal = 'klagomal_webb' ORDER BY id DESC LIMIT 1").fetchone()
    assert notis is not None and notis["lank"] == f"/handlingar/{h['id']}"

    r_skola = anonym.post("/klagomal/lamna", data={
        "steg1": "PRATAT", "mottagare": "SKOLA", "enhet": "Grundskola", "omrade": "LOKALER",
        "text": "Ventilationen i klassrummet fungerar dåligt på eftermiddagarna.",
    })
    assert r_skola.status_code == 200
    nr2 = BeautifulSoup(r_skola.text, "html.parser").select_one("#klagomal-nr").get_text(strip=True)
    a2 = c.execute("SELECT id, typ FROM arende WHERE arende_nr = ?", (nr2,)).fetchone()
    assert a2["typ"] == "KLAGOMAL_SKOLA"
    h2 = c.execute("SELECT avsandare, sekretess_lagrum, sekretess_falt, granskad_av FROM handling WHERE arende_id = ?", (a2["id"],)).fetchone()
    assert h2["avsandare"] == "Anonym" and h2["granskad_av"] is None
    assert json.loads(h2["sekretess_lagrum"]) == ["OSL 23:2 st.3"] and h2["sekretess_falt"] is None
    c.close()

    # 4. IP-gräns (5/h) och CSRF-undantag även som inloggad ADMIN.
    klagomal_rutter._KLAGOMAL_SENASTE.clear()
    logga_in(client, "ADMIN")
    payload = {"steg1": "PRATAT", "mottagare": "SKOLA", "omrade": "MALTIDER",
               "text": "Maten tar slut innan sista gruppen hinner äta på tisdagar."}
    for _ in range(5):
        assert client.post("/klagomal/lamna", data=payload).status_code == 200
    r_sjatte = client.post("/klagomal/lamna", data=payload)
    assert r_sjatte.status_code == 400 and "många klagomål" in r_sjatte.text.lower()


def test_personalingang_klagomal_porten_triage_och_grans(env, mejl):
    """Tidigare test_klagomal_personalingang.py (KP1–KP4): Porten-krav, ingen anonymitet, SKOLA/HUVUDMAN + bilaga, rate limit."""
    from diarium import klagomal_rutter
    from diarium.service import inkorg_lista
    client, db = env

    # KP1 + T3: utan Porten visar GET Porten och POST ger 403.
    r_utan = client.get("/lamna-in?val=klagomal")
    assert r_utan.status_code == 200
    assert BeautifulSoup(r_utan.text, "html.parser").select_one("form#porten input[name=val][value=klagomal]")
    assert client.post("/lamna-in/klagomal", data={
        "mottagare": "SKOLA", "omrade": "LOKALER",
        "text": "Ventilationen i slöjdsalen har varit trasig i tre veckor.",
    }).status_code == 403
    c = _db(db)
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'klagomal_personal'").fetchone()[0] == 0

    # Genom Porten med val=klagomal -> landar på /lamna-in?val=klagomal + valsidan har kortet.
    assert client.post("/lamna-in/porten", data={"epost": ANMALAN["epost"], "val": "klagomal"}).status_code == 200
    lank = re.search(r"/lamna-in/oppna/[\w-]+", mejl[-1][2]).group(0)
    r_oppna = client.post(lank, follow_redirects=False)
    assert r_oppna.status_code == 303 and r_oppna.headers["location"] == "/lamna-in?val=klagomal"
    kort = BeautifulSoup(client.get("/lamna-in").text, "html.parser").select_one('#li-lamna a#li-val-klagomal[href="/lamna-in?val=klagomal"]')
    assert kort is not None and "Klagomål" in kort.get_text()
    s = BeautifulSoup(client.get("/lamna-in?val=klagomal").text, "html.parser")
    assert _utan_ai(s)
    form = s.select_one('form#personal-klagomal-form[action="/lamna-in/klagomal"]')
    assert form is not None and "Ola Idrott" in s.get_text() and ANMALAN["epost"] in s.get_text()
    assert form.find(attrs={"name": "namn"}) is None and form.find(attrs={"name": "kontakt"}) is None
    assert [x["value"] for x in form.select('input[name="mottagare"]')] == ["SKOLA", "HUVUDMAN"]
    assert form.select_one('select[name="omrade"]') and form.select_one('textarea[name="text"]') and form.select_one('input[type="file"][name="filer"]')

    # KP2 + KP3: valideringsfel, SKOLA med bilaga, HUVUDMAN.
    r_kort = client.post("/lamna-in/klagomal", data={"mottagare": "SKOLA", "omrade": "LOKALER", "text": "Kort"})
    assert r_kort.status_code == 400 and r_kort.headers.get("X-Fel-Falt") == "text"
    r_skola = client.post(
        "/lamna-in/klagomal",
        data={"mottagare": "SKOLA", "enhet": "Grundskola", "omrade": "LOKALER",
              "text": "Skåpen i korridoren vid bildsalen har saknat lås i en månad trots felanmälan."},
        files=[("filer", ("skarmbild.txt", b"Felanmalan skickad 2026-11-01 utan atgard.", "text/plain"))],
    )
    assert r_skola.status_code == 200, r_skola.text[:400]
    s_skola = BeautifulSoup(r_skola.text, "html.parser")
    nr_skola = s_skola.select_one("#klagomal-nr").get_text(strip=True)
    assert nr_skola and "Ola Idrott" in s_skola.get_text() and "rektorn" in s_skola.get_text().lower()
    a1 = c.execute("SELECT id, typ, rubrik, omrade, tilldelad_id FROM arende WHERE arende_nr = ?", (nr_skola,)).fetchone()
    assert a1["typ"] == "KLAGOMAL_SKOLA" and a1["omrade"] == "LOKALER" and a1["tilldelad_id"] is not None
    assert "Ola" not in a1["rubrik"] and "Idrott" not in a1["rubrik"] and "skåpen" not in a1["rubrik"].lower()
    h1_rader = c.execute(
        "SELECT id, allman_status, process_kod, riktning, kanal, avsandare, upprattad_av, beskrivning, "
        "sekretess_lagrum, granskad_av FROM handling WHERE arende_id = ? ORDER BY id", (a1["id"],),
    ).fetchall()
    assert len(h1_rader) == 2
    huvud, bilaga = h1_rader[0], h1_rader[1]
    assert huvud["riktning"] == "UPPRATTAD" and huvud["kanal"] == "PERSONALPORTAL" and huvud["avsandare"] is None
    assert "Ola Idrott" in (huvud["upprattad_av"] or "") and ANMALAN["epost"] in (huvud["upprattad_av"] or "")
    assert huvud["granskad_av"] is None and huvud["process_kod"] is None and bilaga["process_kod"] is None
    inkorg_ids = {r["id"] for r in inkorg_lista(c)}
    assert huvud["id"] in inkorg_ids and bilaga["id"] in inkorg_ids
    assert json.loads(huvud["sekretess_lagrum"]) == ["OSL 23:2 st.3"] and "Ola" not in huvud["beskrivning"]
    assert bilaga["riktning"] == "UPPRATTAD" and bilaga["kanal"] == "PERSONALPORTAL" and bilaga["beskrivning"] == "Fil bifogad till klagomål"
    pdf1 = c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (huvud["id"],)).fetchone()["extraherad_text"]
    assert "Ola Idrott" in pdf1 and ANMALAN["epost"] in pdf1 and "bildsalen" in pdf1

    r_huv = client.post("/lamna-in/klagomal", data={
        "mottagare": "HUVUDMAN", "enhet": "Förskola", "omrade": "TRYGGHET",
        "text": "Rektorn har inte återkopplat om trygghetsbrister på avdelningen trots två påminnelser.",
    })
    assert r_huv.status_code == 200, r_huv.text[:400]
    s_huv = BeautifulSoup(r_huv.text, "html.parser")
    nr_huv = s_huv.select_one("#klagomal-nr").get_text(strip=True)
    assert nr_huv and "huvudmannen" in s_huv.get_text().lower()
    a2 = c.execute("SELECT id, typ, rubrik, omrade FROM arende WHERE arende_nr = ?", (nr_huv,)).fetchone()
    assert a2["typ"] == "KLAGOMAL" and a2["omrade"] == "TRYGGHET" and "Ola" not in a2["rubrik"] and "Idrott" not in a2["rubrik"]
    k2 = c.execute("SELECT vad, kanal, enhet, kontakt FROM klagomal WHERE arende_id = ?", (a2["id"],)).fetchone()
    assert k2 is not None and k2["kanal"] == "Personalingång" and k2["vad"] == "Trygghet och studiero"
    assert "Rektorn" not in k2["vad"] and "Ola" not in k2["vad"] and "Ola Idrott" in (k2["kontakt"] or "") and ANMALAN["epost"] in (k2["kontakt"] or "")
    h2 = c.execute("SELECT sekretess_lagrum, upprattad_av FROM handling WHERE arende_id = ?", (a2["id"],)).fetchone()
    assert json.loads(h2["sekretess_lagrum"]) == ["OSL 23:1"] and "Ola Idrott" in (h2["upprattad_av"] or "")
    loggar = c.execute("SELECT fore, efter, orsak FROM audit_logg WHERE tabell = 'klagomal_personal'").fetchall()
    assert len(loggar) == 2
    for rad in loggar:
        allt = " ".join(str(x or "") for x in (rad["fore"], rad["efter"], rad["orsak"]))
        assert "Ola" not in allt and "Idrott" not in allt and ANMALAN["epost"] not in allt and "bildsalen" not in allt
    notis = c.execute("SELECT skal, lank FROM notis WHERE skal = 'klagomal_personal' ORDER BY id DESC LIMIT 1").fetchone()
    assert notis is not None and notis["lank"].startswith("/handlingar/")
    c.close()
    assert any(m[0] == ANMALAN["epost"] and nr_huv in m[2] for m in mejl)

    # Rate limit: högst 5 per timme per personal (429 på den sjätte).
    klagomal_rutter._PERSONAL_KLAGOMAL_SENASTE.clear()
    payload = {"mottagare": "SKOLA", "omrade": "MALTIDER", "text": "Maten räcker inte till sista lunchgruppen på onsdagar."}
    for _ in range(5):
        assert client.post("/lamna-in/klagomal", data=payload).status_code == 200
    assert client.post("/lamna-in/klagomal", data=payload).status_code == 429
