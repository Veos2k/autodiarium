"""HTTP-tester för Klagomål i Personalingången bakom Porten (KP1–KP4, beslut av användaren 2026-12-04).
Prövar Porten-krav (T3), ingen anonymitet (verifierat namn/e-post ur sessionen), mottagare SKOLA/HUVUDMAN,
bilagor, noll PII i rubrik/logg/klagomal.vad, UPPRATTAD/PERSONALPORTAL-handling, och att /klagomal/lamna är kvar
(AGENTS.md T1, T3, T4)."""
import json
import os
import re
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_eht_anmal import ANMALAN  # noqa: E402
from test_elevarende_p0 import env  # noqa: E402,F401
from test_en_sida import _utan_ai  # noqa: E402


@pytest.fixture(autouse=True)
def _rensa():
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


def test_kp1_klagomal_i_personalingang_kraver_porten_och_lankas_fran_valsidan(env, mejl):
    """KP1 + T3: /lamna-in?val=klagomal kräver Porten; POST /lamna-in/klagomal utan Porten ger 403 och skapar inget."""
    client, db = env

    # Utan Porten: GET visar Porten med val=klagomal, POST svarar 403 och skapar inget.
    r_utan = client.get("/lamna-in?val=klagomal")
    assert r_utan.status_code == 200
    assert BeautifulSoup(r_utan.text, "html.parser").select_one("form#porten input[name=val][value=klagomal]")

    r_post_utan = client.post("/lamna-in/klagomal", data={
        "mottagare": "SKOLA",
        "omrade": "LOKALER",
        "text": "Ventilationen i slöjdsalen har varit trasig i tre veckor.",
    })
    assert r_post_utan.status_code == 403
    c = _db(db)
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'klagomal_personal'").fetchone()[0] == 0
    c.close()

    # Genom Porten med val=klagomal -> landar direkt på /lamna-in?val=klagomal.
    assert client.post("/lamna-in/porten", data={"epost": ANMALAN["epost"], "val": "klagomal"}).status_code == 200
    lank = re.search(r"/lamna-in/oppna/[\w-]+", mejl[-1][2]).group(0)
    r_oppna = client.post(lank, follow_redirects=False)
    assert r_oppna.status_code == 303 and r_oppna.headers["location"] == "/lamna-in?val=klagomal"

    # Valsidan på /lamna-in visar kortet Klagomål under Registrera uppgifter.
    s_val = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    kort = s_val.select_one('#li-lamna a#li-val-klagomal[href="/lamna-in?val=klagomal"]')
    assert kort is not None and "Klagomål" in kort.get_text()

    # Formuläret på /lamna-in?val=klagomal visar vem personalen är, ingen anonymitet, och ingen fast AI-text (E3).
    s = BeautifulSoup(client.get("/lamna-in?val=klagomal").text, "html.parser")
    assert _utan_ai(s)
    form = s.select_one('form#personal-klagomal-form[action="/lamna-in/klagomal"]')
    assert form is not None
    assert "Ola Idrott" in s.get_text() and ANMALAN["epost"] in s.get_text()
    assert form.find(attrs={"name": "namn"}) is None, "Personalen kan inte ange annat namn eller vara anonym"
    assert form.find(attrs={"name": "kontakt"}) is None
    assert [x["value"] for x in form.select('input[name="mottagare"]')] == ["SKOLA", "HUVUDMAN"]
    assert form.select_one('select[name="omrade"]') is not None
    assert form.select_one('textarea[name="text"]') is not None
    assert form.select_one('input[type="file"][name="filer"]') is not None


def test_kp2_kp3_personal_klagomal_till_rektor_och_huvudman_identifierat_och_sakra_granser(env, mejl):
    """KP2 + KP3 (T1, T4): klagomål till SKOLA och HUVUDMAN får verifierad personal i handlingen,
    rätt ärendetyp, noll PII i rubrik/logg/klagomal.vad, och bifogade filer följer med."""
    client, db = env
    porten(client, ANMALAN["epost"])

    # Valideringsfel: för kort text -> 400 med X-Fel-Falt: text.
    r_kort = client.post("/lamna-in/klagomal", data={
        "mottagare": "SKOLA",
        "omrade": "LOKALER",
        "text": "Kort",
    })
    assert r_kort.status_code == 400 and r_kort.headers.get("X-Fel-Falt") == "text"

    # 1) Klagomål till skolan/rektorn med bilaga -> KLAGOMAL_SKOLA, UPPRATTAD/PERSONALPORTAL, rektorn ser vem.
    r_skola = client.post(
        "/lamna-in/klagomal",
        data={
            "mottagare": "SKOLA",
            "enhet": "Grundskola",
            "omrade": "LOKALER",
            "text": "Skåpen i korridoren vid bildsalen har saknat lås i en månad trots felanmälan.",
        },
        files=[("filer", ("skarmbild.txt", b"Felanmalan skickad 2026-11-01 utan atgard.", "text/plain"))],
    )
    assert r_skola.status_code == 200, r_skola.text[:400]
    s_skola = BeautifulSoup(r_skola.text, "html.parser")
    nr_skola = s_skola.select_one("#klagomal-nr").get_text(strip=True)
    assert nr_skola and "Ola Idrott" in s_skola.get_text() and "rektorn" in s_skola.get_text().lower()

    c = _db(db)
    a1 = c.execute("SELECT id, typ, rubrik, omrade, tilldelad_id FROM arende WHERE arende_nr = ?", (nr_skola,)).fetchone()
    assert a1["typ"] == "KLAGOMAL_SKOLA" and a1["omrade"] == "LOKALER"
    assert a1["tilldelad_id"] is not None, "Rektorn ska tilldelas KLAGOMAL_SKOLA (K9)"
    assert "Ola" not in a1["rubrik"] and "Idrott" not in a1["rubrik"] and "skåpen" not in a1["rubrik"].lower()

    h1_rader = c.execute(
        "SELECT id, allman_status, process_kod, riktning, kanal, avsandare, upprattad_av, beskrivning, "
        "sekretess_lagrum, granskad_av FROM handling WHERE arende_id = ? ORDER BY id",
        (a1["id"],),
    ).fetchall()
    assert len(h1_rader) == 2, "Huvudhandling + 1 bilaga"
    huvud, bilaga = h1_rader[0], h1_rader[1]
    assert huvud["riktning"] == "UPPRATTAD" and huvud["kanal"] == "PERSONALPORTAL"
    assert huvud["avsandare"] is None and "Ola Idrott" in (huvud["upprattad_av"] or "") and ANMALAN["epost"] in (huvud["upprattad_av"] or "")
    # Ändrat medvetet (K5, beslut av användaren 2026-12-06, docs/plan/2026-12-06_komplett_ihp_klassa.md):
    # '1.4' var en ogiltig processkod som smet förbi AI-klassaren; nu NULL så både huvudhandling och bilaga köas till AI.
    assert huvud["granskad_av"] is None and huvud["process_kod"] is None
    assert bilaga["process_kod"] is None
    from diarium.service import inkorg_lista
    inkorg_ids = {r["id"] for r in inkorg_lista(c)}
    assert huvud["id"] in inkorg_ids and bilaga["id"] in inkorg_ids
    assert json.loads(huvud["sekretess_lagrum"]) == ["OSL 23:2 st.3"]
    assert "Ola" not in huvud["beskrivning"]
    assert bilaga["riktning"] == "UPPRATTAD" and bilaga["kanal"] == "PERSONALPORTAL" and bilaga["beskrivning"] == "Fil bifogad till klagomål"

    pdf1 = c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (huvud["id"],)).fetchone()["extraherad_text"]
    assert "Ola Idrott" in pdf1 and ANMALAN["epost"] in pdf1 and "bildsalen" in pdf1

    # 2) Klagomål till huvudmannen (styrelsen) -> KLAGOMAL, kanal Personalingång, noll PII i rubrik/vad/logg.
    r_huv = client.post("/lamna-in/klagomal", data={
        "mottagare": "HUVUDMAN",
        "enhet": "Förskola",
        "omrade": "TRYGGHET",
        "text": "Rektorn har inte återkopplat om trygghetsbrister på avdelningen trots två påminnelser.",
    })
    assert r_huv.status_code == 200, r_huv.text[:400]
    s_huv = BeautifulSoup(r_huv.text, "html.parser")
    nr_huv = s_huv.select_one("#klagomal-nr").get_text(strip=True)
    assert nr_huv and "huvudmannen" in s_huv.get_text().lower()

    a2 = c.execute("SELECT id, typ, rubrik, omrade FROM arende WHERE arende_nr = ?", (nr_huv,)).fetchone()
    assert a2["typ"] == "KLAGOMAL" and a2["omrade"] == "TRYGGHET"
    assert "Ola" not in a2["rubrik"] and "Idrott" not in a2["rubrik"]

    k2 = c.execute("SELECT vad, kanal, enhet, kontakt FROM klagomal WHERE arende_id = ?", (a2["id"],)).fetchone()
    assert k2 is not None
    assert k2["kanal"] == "Personalingång"
    assert k2["vad"] == "Trygghet och studiero" and "Rektorn" not in k2["vad"] and "Ola" not in k2["vad"]
    assert "Ola Idrott" in (k2["kontakt"] or "") and ANMALAN["epost"] in (k2["kontakt"] or "")

    h2 = c.execute("SELECT sekretess_lagrum, upprattad_av FROM handling WHERE arende_id = ?", (a2["id"],)).fetchone()
    assert json.loads(h2["sekretess_lagrum"]) == ["OSL 23:1"]
    assert "Ola Idrott" in (h2["upprattad_av"] or "")

    # Noll PII i audit_logg och notis till ADMIN.
    loggar = c.execute("SELECT fore, efter, orsak FROM audit_logg WHERE tabell = 'klagomal_personal'").fetchall()
    assert len(loggar) == 2
    for rad in loggar:
        allt = " ".join(str(x or "") for x in (rad["fore"], rad["efter"], rad["orsak"]))
        assert "Ola" not in allt and "Idrott" not in allt and ANMALAN["epost"] not in allt and "bildsalen" not in allt

    notis = c.execute("SELECT skal, lank FROM notis WHERE skal = 'klagomal_personal' ORDER BY id DESC LIMIT 1").fetchone()
    assert notis is not None and notis["lank"].startswith("/handlingar/")
    c.close()

    # Kvitto-mejl skickat till verifierad adress.
    assert any(m[0] == ANMALAN["epost"] and nr_huv in m[2] for m in mejl)


def test_kp2_rate_limit_per_personal(env, mejl):
    """Högst 5 klagomål per timme per verifierad e-postadress (429)."""
    client, _ = env
    porten(client, ANMALAN["epost"])
    payload = {
        "mottagare": "SKOLA",
        "omrade": "MALTIDER",
        "text": "Maten räcker inte till sista lunchgruppen på onsdagar.",
    }
    for _ in range(5):
        assert client.post("/lamna-in/klagomal", data=payload).status_code == 200
    r6 = client.post("/lamna-in/klagomal", data=payload)
    assert r6.status_code == 429
