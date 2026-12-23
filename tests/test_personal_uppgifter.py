"""HTTP- och enhetstester för Personaluppgifter i ärenden, omhändertaget föremål hos lärare,
påminnelser/eskalering, uppgraderad /lamna-in/mina och Porten 7 dagar (PU1–PU8, beslut av användaren 2026-12-07).
Allt enligt AGENTS.md T1–T4."""
import json
import os
import re
import sqlite3
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_eht_anmal import ANMALAN  # noqa: E402
from test_elevarende_p0 import env, logga_in  # noqa: E402,F401
from test_en_sida import _utan_ai  # noqa: E402

TZ = ZoneInfo("Europe/Stockholm")
KOLLEGA_EPOST = "karin.larare@skola.se"


@pytest.fixture(autouse=True)
def _rensa():
    from diarium import foremal
    foremal._SENASTE.clear()
    foremal._FORSLAG_SENASTE.clear()
    yield
    foremal._SENASTE.clear()
    foremal._FORSLAG_SENASTE.clear()


@pytest.fixture
def mejl(monkeypatch):
    return falsk_post(monkeypatch)


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def _falsk_llm_foremal(klass="8B"):
    async def _fn(prompt, system, schema, vanta=35):
        return {
            "rubrik": f"Omhändertagande av föremål – {klass}",
            "text": "Under lektionen störde en mobiltelefon undervisningen och omhändertogs enligt 5 kap. 22 § skollagen.",
            "grund": "STORANDE",
            "aterlamnande": "SKOLDAGENS_SLUT",
            "kommentar": "Renskriven.",
        }
    return _fn


def test_pu2_foremal_skoldagens_slut_stannar_hos_larare_och_aterlamnas_pa_mina(env, mejl, monkeypatch):
    """PU2 + PU5 + PU6 (T1, T3, T4):
    1) SKOLDAGENS_SLUT hamnar INTE hos Bo Beslutsfattare (tilldelad_id NULL, ej på Bos Idag, ingen BESLUTSFATTARE-notis).
    2) Rapporterande läraren blir deltagare (PERSONAL) och äger FOREMAL_ATERLAMNA-uppgiften.
    3) Läraren ser uppgiften på /lamna-in (sammanfattning) och /lamna-in/mina (#mina-att-gora) utan elevnamn/AI-ord.
    4) T3: annan kollega får 404, utan Porten får 403.
    5) 1-klicks klarmarkering skapar UPPRATTAD återlämningshandling (OSL 23:2 st.2), flyttar raden till #mina-historik
       och auto-avslutar ärendet. Dubbel klarmarkering ger 409."""
    client, db = env
    monkeypatch.setattr("diarium.formulera._llm", _falsk_llm_foremal())

    c = _db(db)
    elev = c.execute("SELECT id, namn, klass FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 ORDER BY id LIMIT 1").fetchone()
    c.close()

    porten(client, ANMALAN["epost"])
    r = client.post("/lamna-in/foremal", data={
        "person_id": str(elev["id"]),
        "foremal": "Mobiltelefon",
        "beskrivning": "Omhändertog mobiltelefon på mattelektionen efter flera tillsägelser. Förvaras på mitt arbetsrum.",
        "grund": "STORANDE",
        "aterlamnande": "SKOLDAGENS_SLUT",
    })
    assert r.status_code == 200, r.text[:400]
    s_kvitto = BeautifulSoup(r.text, "html.parser")
    nr = s_kvitto.select_one("#foremal-nr").get_text(strip=True)
    assert "/lamna-in/mina" in r.text

    c = _db(db)
    a = c.execute("SELECT id, status, tilldelad_id, rubrik FROM arende WHERE arende_nr = ?", (nr,)).fetchone()
    assert a["status"] == "OPPEN"
    assert a["tilldelad_id"] is None, "SKOLDAGENS_SLUT ska inte tilldelas Bo Beslutsfattare"

    # Deltagare: både eleven och rapporterande läraren.
    deltagare = c.execute("SELECT roll, namn, person_id FROM arende_deltagare WHERE arende_id = ?", (a["id"],)).fetchall()
    assert any(d["roll"] == "ELEV" and d["person_id"] == elev["id"] for d in deltagare)
    assert any(d["roll"] == "PERSONAL" and "Ola Idrott" in d["namn"] for d in deltagare)

    # Uppgiften ligger på lärarens e-post, inte på rektor.
    u = c.execute(
        "SELECT id, ansvarig, ansvarig_epost, ansvarig_namn, mall, tidsmal_at, klar_at FROM arende_uppgift WHERE arende_id = ?",
        (a["id"],),
    ).fetchone()
    assert u is not None and u["mall"] == "FOREMAL_ATERLAMNA"
    assert u["ansvarig"] is None
    assert (u["ansvarig_epost"] or "").lower() == ANMALAN["epost"].lower()
    assert "Ola Idrott" in (u["ansvarig_namn"] or "")

    # Ingen BESLUTSFATTARE-notis för SKOLDAGENS_SLUT; ADMIN får fortsatt granskningsnotis.
    assert c.execute("SELECT COUNT(*) FROM notis WHERE roll = 'BESLUTSFATTARE' AND lank = ?", (f"/arenden/{a['id']}",)).fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND skal = 'foremal_nytt'").fetchone()[0] >= 1
    c.close()

    # T3/T4: Bo Beslutsfattare ser INTE detta föremål på sin Idag-sida (#att-gora).
    from starlette.testclient import TestClient
    from diarium.api import app
    bo_client = TestClient(app)
    logga_in(bo_client, "BESLUTSFATTARE")
    bo_idag = BeautifulSoup(bo_client.get("/").text, "html.parser").find(id="att-gora")
    assert nr not in (bo_idag.get_text() if bo_idag else ""), "Bo Beslutsfattare ska inte få SKOLDAGENS_SLUT i Väntar på dig"

    # Startkortet på /lamna-in visar uppgiften att göra.
    s_start = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    mina_kort = s_start.select_one("#li-val-mina")
    assert mina_kort and "uppgift" in mina_kort.get_text().lower()

    # /lamna-in/mina visar uppgiften under #mina-att-gora, utan elevnamn och utan ordet 'AI' i statustext.
    r_mina = client.get("/lamna-in/mina")
    assert r_mina.status_code == 200
    s_mina = BeautifulSoup(r_mina.text, "html.parser")
    att_gora = s_mina.select_one("#mina-att-gora")
    assert att_gora is not None
    assert nr in att_gora.get_text()
    assert "Omhändertaget föremål" in att_gora.get_text()
    assert "Markera som återlämnat" in att_gora.get_text()
    assert elev["namn"].split()[0] not in att_gora.get_text(), "Elevnamn får inte synas på /lamna-in/mina"
    assert _utan_ai(s_mina)

    # T3: Utan Porten -> 403; annan kollega -> ser inte uppgiften och får 404 på POST.
    utan = TestClient(app)
    assert utan.post(f"/lamna-in/mina/uppgift/{u['id']}/klar", data={"svar_text": "hack"}).status_code == 403
    annan = TestClient(app)
    porten(annan, KOLLEGA_EPOST)
    assert nr not in annan.get("/lamna-in/mina").text
    assert annan.post(f"/lamna-in/mina/uppgift/{u['id']}/klar", data={"svar_text": "fel kollega"}).status_code == 404

    # Läraren markerar som återlämnat med kort anteckning.
    r_klar = client.post(
        f"/lamna-in/mina/uppgift/{u['id']}/klar",
        data={"svar_text": "Återlämnat till eleven kl. 15.10 efter sista lektionen."},
        follow_redirects=False,
    )
    assert r_klar.status_code == 303 and r_klar.headers["location"].startswith("/lamna-in/mina")

    # Dubbel klarmarkering ger 409.
    assert client.post(f"/lamna-in/mina/uppgift/{u['id']}/klar", data={}).status_code == 409

    # Efter klarmarkering: uppgiften borta från Att göra, synlig i Historik, UPPRATTAD handling skapad, ärende avslutat.
    s_efter = BeautifulSoup(client.get("/lamna-in/mina").text, "html.parser")
    assert s_efter.select_one(f"#mina-uppgift-{u['id']}") is None
    hist = s_efter.select_one("#mina-historik")
    assert hist is not None and nr in hist.get_text() and "Återlämnat till eleven kl. 15.10" in hist.get_text()

    c = _db(db)
    a_efter = c.execute("SELECT status, avslut_anteckning FROM arende WHERE id = ?", (a["id"],)).fetchone()
    assert a_efter["status"] == "AVSLUTAD"
    u_efter = c.execute("SELECT klar_at, klar_av_epost, svar_text, svar_handling_id FROM arende_uppgift WHERE id = ?", (u["id"],)).fetchone()
    assert u_efter["klar_at"] and u_efter["klar_av_epost"] == ANMALAN["epost"].lower()
    assert u_efter["svar_handling_id"] is not None
    h_svar = c.execute("SELECT riktning, kanal, beskrivning, sekretess_lagrum, upprattad_av FROM handling WHERE id = ?", (u_efter["svar_handling_id"],)).fetchone()
    assert h_svar["riktning"] == "UPPRATTAD" and h_svar["kanal"] == "PERSONALPORTAL"
    assert json.loads(h_svar["sekretess_lagrum"]) == ["OSL 23:2 st.2"]
    assert elev["namn"].split()[0] not in h_svar["beskrivning"]
    pdf_txt = c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (u_efter["svar_handling_id"],)).fetchone()["extraherad_text"]
    assert "Återlämnat till eleven kl. 15.10" in pdf_txt and "Ola Idrott" in pdf_txt
    c.close()


def test_pu2_foremal_vardnadshavare_larare_standard_och_overlamna_till_rektor(env, mejl, monkeypatch):
    """PU2 (beslut 2026-12-07):
    - VARDNADSHAVARE utan kryssruta stannar hos läraren (FOREMAL_VH + FOREMAL_ATERLAMNA); kryssruta vh_informerad i
      återlämningssteget stänger båda och avslutar ärendet.
    - VARDNADSHAVARE med lamna_till_rektor=1 går direkt till rektor (Bo) med notis och uppgifter."""
    client, db = env
    monkeypatch.setattr("diarium.formulera._llm", _falsk_llm_foremal())

    c = _db(db)
    elev = c.execute("SELECT id, namn FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 ORDER BY id LIMIT 1").fetchone()
    c.close()

    porten(client, ANMALAN["epost"])

    # 1. Standard VARDNADSHAVARE -> ägs av läraren.
    r1 = client.post("/lamna-in/foremal", data={
        "person_id": str(elev["id"]),
        "foremal": "Vape",
        "beskrivning": "Omhändertog en vape i kapprummet efter lunchrasten. Förvaras låst.",
        "grund": "STORANDE",
        "aterlamnande": "VARDNADSHAVARE",
    })
    assert r1.status_code == 200
    nr1 = BeautifulSoup(r1.text, "html.parser").select_one("#foremal-nr").get_text(strip=True)

    c = _db(db)
    a1 = c.execute("SELECT id, tilldelad_id FROM arende WHERE arende_nr = ?", (nr1,)).fetchone()
    assert a1["tilldelad_id"] is None
    uppg1 = c.execute("SELECT id, mall, ansvarig, ansvarig_epost FROM arende_uppgift WHERE arende_id = ? ORDER BY id", (a1["id"],)).fetchall()
    assert {u["mall"] for u in uppg1} == {"FOREMAL_VH", "FOREMAL_ATERLAMNA"}
    assert all(u["ansvarig"] is None and u["ansvarig_epost"] == ANMALAN["epost"].lower() for u in uppg1)
    ater_id = next(u["id"] for u in uppg1 if u["mall"] == "FOREMAL_ATERLAMNA")
    c.close()

    # Läraren markerar återlämnat och bockar i att vårdnadshavare informerats -> båda uppgifter klara & ärendet avslutas.
    r_klar = client.post(
        f"/lamna-in/mina/uppgift/{ater_id}/klar",
        data={"svar_text": "Ringt vårdnadshavare och lämnat tillbaka till eleven dag 2.", "vh_informerad": "1"},
        follow_redirects=False,
    )
    assert r_klar.status_code == 303
    c = _db(db)
    assert c.execute("SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL", (a1["id"],)).fetchone()[0] == 0
    assert c.execute("SELECT status FROM arende WHERE id = ?", (a1["id"],)).fetchone()["status"] == "AVSLUTAD"
    c.close()

    # 2. VARDNADSHAVARE med lamna_till_rektor=1 -> går direkt till Bo Beslutsfattare.
    r2 = client.post("/lamna-in/foremal", data={
        "person_id": str(elev["id"]),
        "foremal": "Snus",
        "beskrivning": "Omhändertog snusdosa under rasten, lämnas över till rektor för vårdnadshavarkontakt.",
        "grund": "STORANDE",
        "aterlamnande": "VARDNADSHAVARE",
        "lamna_till_rektor": "1",
    })
    assert r2.status_code == 200
    nr2 = BeautifulSoup(r2.text, "html.parser").select_one("#foremal-nr").get_text(strip=True)

    c = _db(db)
    a2 = c.execute("SELECT id, tilldelad_id FROM arende WHERE arende_nr = ?", (nr2,)).fetchone()
    assert a2["tilldelad_id"] is not None
    uppg2 = c.execute("SELECT ansvarig, ansvarig_epost FROM arende_uppgift WHERE arende_id = ?", (a2["id"],)).fetchall()
    assert uppg2 and all(u["ansvarig"] == a2["tilldelad_id"] and u["ansvarig_epost"] is None for u in uppg2)
    assert c.execute("SELECT 1 FROM notis WHERE roll = 'BESLUTSFATTARE' AND lank = ?", (f"/arenden/{a2['id']}",)).fetchone()
    c.close()

    # 3. SKOLDAGENS_SLUT med lamna_till_rektor=1 och UTAN separat foremal-fält -> går till rektor + extraherar 'Mobiltelefon' ur beskrivningen (beslut 2026-12-07).
    r3 = client.post("/lamna-in/foremal", data={
        "person_id": str(elev["id"]),
        "beskrivning": "Omhändertog elevens mobiltelefon efter upprepade störningar och lämnar över till rektor på grund av konflikt.",
        "grund": "STORANDE",
        "aterlamnande": "SKOLDAGENS_SLUT",
        "lamna_till_rektor": "1",
    })
    assert r3.status_code == 200
    nr3 = BeautifulSoup(r3.text, "html.parser").select_one("#foremal-nr").get_text(strip=True)
    c = _db(db)
    a3 = c.execute("SELECT id, tilldelad_id, anmalan_data FROM arende WHERE arende_nr = ?", (nr3,)).fetchone()
    assert a3["tilldelad_id"] is not None, "lamna_till_rektor=1 ska lämna över till rektor även vid SKOLDAGENS_SLUT"
    assert json.loads(a3["anmalan_data"] or "{}").get("foremal") == "Mobiltelefon"
    uppg3 = c.execute("SELECT ansvarig, ansvarig_epost FROM arende_uppgift WHERE arende_id = ?", (a3["id"],)).fetchall()
    assert uppg3 and all(u["ansvarig"] == a3["tilldelad_id"] and u["ansvarig_epost"] is None for u in uppg3)
    assert c.execute("SELECT 1 FROM notis WHERE roll = 'BESLUTSFATTARE' AND lank = ?", (f"/arenden/{a3['id']}",)).fetchone()
    c.close()


def test_pu4_paminnelser_och_eskalering_foremal_och_allmanna_uppgifter(env, mejl, monkeypatch):
    """PU4 (beslut 2026-12-07):
    - SKOLDAGENS_SLUT: påminnelse till läraren kl. 16.00 samma dag (inte kl. 15.30), eskalering till rektor kl. 08.00 nästa arbetsdag.
    - VARDNADSHAVARE (personalägd): eskalering till rektor dag 3–4 kl. 08.00 före lagens 4-dagarsgräns.
    - Allmän personaluppgift i annat ärende: daglig påminnelse från kl. 08.00 på arbetsdag när tidsmal_at <= idag.
    Inga elevnamn i något mejl."""
    from diarium import personal_uppgift
    client, db = env
    monkeypatch.setattr("diarium.formulera._llm", _falsk_llm_foremal())

    c = _db(db)
    elev = c.execute("SELECT id, namn FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 ORDER BY id LIMIT 1").fetchone()
    c.close()

    porten(client, ANMALAN["epost"])
    # Skapa ett SKOLDAGENS_SLUT och ett VARDNADSHAVARE via HTTP.
    r_dag = client.post("/lamna-in/foremal", data={
        "person_id": str(elev["id"]), "foremal": "Mobiltelefon",
        "beskrivning": "Omhändertog mobil under lektion i sal 12. Ska lämnas tillbaka vid skoldagens slut.",
        "grund": "STORANDE", "aterlamnande": "SKOLDAGENS_SLUT",
    })
    nr_dag = BeautifulSoup(r_dag.text, "html.parser").select_one("#foremal-nr").get_text(strip=True)

    r_vh = client.post("/lamna-in/foremal", data={
        "person_id": str(elev["id"]), "foremal": "Vape",
        "beskrivning": "Omhändertog vape efter rasten. Vårdnadshavare behöver kontaktas.",
        "grund": "STORANDE", "aterlamnande": "VARDNADSHAVARE", "vh_informerad": "1",
    })
    nr_vh = BeautifulSoup(r_vh.text, "html.parser").select_one("#foremal-nr").get_text(strip=True)

    mejl.clear()
    idag = date.today()
    # Bestäm nästa arbetsdag (hoppa över helg och helgdagar: testet föll den 23 december, för julafton är ledig).
    from diarium.service import ar_arbetsdag
    nasta_arb = idag + timedelta(days=1)
    while not ar_arbetsdag(nasta_arb):
        nasta_arb += timedelta(days=1)
    dag3 = idag + timedelta(days=3)

    c = _db(db)
    a_dag = c.execute("SELECT id FROM arende WHERE arende_nr = ?", (nr_dag,)).fetchone()["id"]
    a_vh = c.execute("SELECT id FROM arende WHERE arende_nr = ?", (nr_vh,)).fetchone()["id"]

    # Kl. 15.30 samma dag -> ingen påminnelse ännu.
    assert personal_uppgift.paminn(c, nu=datetime(idag.year, idag.month, idag.day, 15, 30, tzinfo=TZ), tvinga=True) == 0
    assert not mejl

    # Kl. 16.05 samma dag -> 1 påminnelse till läraren för SKOLDAGENS_SLUT (utan elevnamn, med /lamna-in/mina).
    assert personal_uppgift.paminn(c, nu=datetime(idag.year, idag.month, idag.day, 16, 5, tzinfo=TZ), tvinga=True) == 1
    assert len(mejl) == 1
    assert mejl[0][0] == ANMALAN["epost"] and nr_dag in mejl[0][1] + mejl[0][2]
    assert "/lamna-in/mina" in mejl[0][2] and elev["namn"].split()[0] not in mejl[0][2]

    # Kl. 16.30 samma dag -> ingen dubblett.
    assert personal_uppgift.paminn(c, nu=datetime(idag.year, idag.month, idag.day, 16, 30, tzinfo=TZ), tvinga=True) == 0

    # Nästa arbetsdag kl. 08.05 -> SKOLDAGENS_SLUT eskaleras till rektor!
    mejl.clear()
    n_esk = personal_uppgift.paminn(c, nu=datetime(nasta_arb.year, nasta_arb.month, nasta_arb.day, 8, 5, tzinfo=TZ), tvinga=True)
    assert n_esk >= 1
    assert c.execute("SELECT tilldelad_id FROM arende WHERE id = ?", (a_dag,)).fetchone()["tilldelad_id"] is not None
    assert c.execute("SELECT 1 FROM arende_uppgift WHERE arende_id = ? AND mall = 'FOREMAL_ESKALERAD' AND ansvarig IS NOT NULL", (a_dag,)).fetchone()
    assert c.execute("SELECT 1 FROM notis WHERE roll = 'BESLUTSFATTARE' AND skal = 'foremal_ej_aterlamnat' AND lank = ?", (f"/arenden/{a_dag}",)).fetchone()
    assert any(m[0] == ANMALAN["epost"] and nr_dag in m[1] + m[2] and "rektor" in m[2].lower() for m in mejl)

    # Dag 3 kl. 08.05 -> VARDNADSHAVARE eskaleras till rektor inför 4-dagarsgränsen!
    # Ändrat medvetet (2026-12-11): från en fredag är nästa arbetsdag måndag, som också är dag 3. Då eskalerades
    # VARDNADSHAVARE redan i steget ovan, och testet föll varje fredag fast koden gjorde rätt. Raderna nedanför
    # kontrollerar eskaleringen lika strikt varje dag.
    mejl.clear()
    n_vh = personal_uppgift.paminn(c, nu=datetime(dag3.year, dag3.month, dag3.day, 8, 5, tzinfo=TZ), tvinga=True)
    assert n_vh >= 1 or nasta_arb >= dag3
    assert c.execute("SELECT tilldelad_id FROM arende WHERE id = ?", (a_vh,)).fetchone()["tilldelad_id"] is not None
    assert c.execute("SELECT 1 FROM arende_uppgift WHERE arende_id = ? AND mall = 'FOREMAL_ESKALERAD'", (a_vh,)).fetchone()
    assert c.execute("SELECT 1 FROM notis WHERE roll = 'BESLUTSFATTARE' AND skal = 'foremal_ej_aterlamnat' AND lank = ?", (f"/arenden/{a_vh}",)).fetchone()
    # Ingen dubbletteskalering när slingan körs igen.
    assert personal_uppgift.paminn(c, nu=datetime(dag3.year, dag3.month, dag3.day, 10, 0, tzinfo=TZ), tvinga=True) == 0
    c.close()


def test_pu3_pu5_pu6_tilldela_personal_i_eht_och_vanligt_arende_samt_sekretess(env, mejl):
    """PU3 + PU4 + PU5 + PU6 (T1, T3, T4):
    Handläggare (EHT & ADMIN) kan tilldela uppgifter i både elevärende (KRANKNING) och vanligt ärende till personal ur
    skolregistret (person:<id>). Personalen kopplas som deltagare, får mejl (utan elevnamn), ser enbart OSL-säker
    uppgiftsvy på /lamna-in/mina (aldrig övriga handlingar i ärendet), klarmarkerar med anteckning -> ny UPPRATTAD
    handling + notis till handläggaren + rad i #mina-historik. Negativa kontroller för elev@ och REVISOR."""
    from diarium import personal_uppgift
    client, db = env
    c = _db(db)
    personal = c.execute(
        "SELECT id, namn, epost FROM person WHERE typ = 'PERSONAL' AND aktiv = 1 AND COALESCE(TRIM(epost), '') != '' ORDER BY id LIMIT 1"
    ).fetchone()
    assert personal is not None
    elev = c.execute("SELECT id, namn FROM person WHERE typ = 'ELEV' AND aktiv = 1 ORDER BY id LIMIT 1").fetchone()
    van_a = c.execute("SELECT id, arende_nr FROM arende WHERE typ = 'ARENDE' AND status = 'OPPEN' ORDER BY id LIMIT 1").fetchone()
    c.close()

    # Skapa ett öppet KRANKNING-ärende via HTTP (T1).
    logga_in(client, "ADMIN")
    r_ny = client.post(
        "/api/arenden",
        data={"rubrik": "Utredning kränkande behandling åk 7", "typ": "KRANKNING"},
        headers={"X-CSRF": client.cookies.get("csrf", "")},
    )
    assert r_ny.status_code == 200, r_ny.text
    c = _db(db)
    eht_a = c.execute("SELECT id, arende_nr FROM arende WHERE typ = 'KRANKNING' AND status = 'OPPEN' ORDER BY id DESC LIMIT 1").fetchone()
    if not van_a:
        client.post(
            "/api/arenden",
            data={"rubrik": "Skada i idrottshall", "typ": "ARENDE"},
            headers={"X-CSRF": client.cookies.get("csrf", "")},
        )
        van_a = c.execute("SELECT id, arende_nr FROM arende WHERE typ = 'ARENDE' AND status = 'OPPEN' ORDER BY id DESC LIMIT 1").fetchone()
    c.close()

    # 1. EHT tar kränkningsärendet och tilldelar en uppgift till Ola Idrott (personal utan diarieinloggning).
    logga_in(client, "EHT")
    csrf = {"X-CSRF": client.cookies.get("csrf", "")}
    # Ta ärendet om ingen äger det än (enligt regel i service.uppgift_lagg_till).
    client.post(f"/api/eht/arenden/{eht_a['id']}/ta", headers=csrf)

    r_sida = client.get(f"/eht/arenden/{eht_a['id']}")
    assert r_sida.status_code == 200
    assert f'value="person:{personal["id"]}"' in r_sida.text

    idag = date.today().isoformat()
    mejl.clear()
    r_add = client.post(
        f"/api/arenden/{eht_a['id']}/uppgift",
        data={
            "text": "Prata med vårdnadshavare och dokumentera hur rasten fungerat",
            "ansvarig": f"person:{personal['id']}",
            "tidsmal_at": idag,
            "instruktion": "Återkoppla kort före fredag, nämn inga andra elever.",
        },
        headers=csrf,
    )
    assert r_add.status_code == 200, r_add.text

    # Direktmejl skickat till läraren, utan elevnamn och utan känslig instruktion/handling.
    assert any(m[0] == personal["epost"] and eht_a["arende_nr"] in m[1] + m[2] and "/lamna-in/mina" in m[2] for m in mejl)
    for m in mejl:
        assert elev["namn"].split()[0] not in m[2]
        assert "Återkoppla kort före fredag" not in m[2], "Instruktionen visas bara inloggad bakom Porten, aldrig i mejl"

    # Negativ T3: en elev ur person-tabellen får aldrig väljas som uppgiftsmottagare (400).
    r_elev_fel = client.post(
        f"/api/arenden/{eht_a['id']}/uppgift",
        data={"text": "Otillåten uppgift", "ansvarig": f"person:{elev['id']}", "tidsmal_at": idag},
        headers=csrf,
    )
    assert r_elev_fel.status_code == 400 and r_elev_fel.headers.get("X-Fel-Falt") == "ansvarig"

    # Kontrollera att personalen automatiskt lades till som deltagare och att audit_logg saknar personnamn.
    c = _db(db)
    u_eht = c.execute(
        "SELECT id, ansvarig, ansvarig_epost, ansvarig_namn, instruktion FROM arende_uppgift WHERE arende_id = ? AND ansvarig_epost IS NOT NULL ORDER BY id DESC LIMIT 1",
        (eht_a["id"],),
    ).fetchone()
    assert u_eht is not None and u_eht["ansvarig"] is None
    assert u_eht["ansvarig_epost"] == personal["epost"].lower()
    assert u_eht["instruktion"] == "Återkoppla kort före fredag, nämn inga andra elever."
    assert c.execute(
        "SELECT 1 FROM arende_deltagare WHERE arende_id = ? AND roll = 'PERSONAL' AND person_id = ?",
        (eht_a["id"], personal["id"]),
    ).fetchone()
    sista_logg = c.execute(
        "SELECT efter FROM audit_logg WHERE tabell = 'arende_uppgift' AND rad_id = ? ORDER BY id DESC LIMIT 1",
        (str(u_eht["id"]),),
    ).fetchone()["efter"]
    for delnamn in personal["namn"].split():
        assert delnamn not in sista_logg, f"Personnamn '{delnamn}' får inte stå i audit_logg"
    c.close()

    # EHT-sidan visar lärarens namn + Personal-bricka.
    s_eht = BeautifulSoup(client.get(f"/eht/arenden/{eht_a['id']}").text, "html.parser")
    assert personal["namn"] in s_eht.select_one("#eht-uppgifter").get_text()
    assert "Personal" in s_eht.select_one("#eht-uppgifter").get_text()

    # 2. ADMIN tilldelar uppgift till samma lärare i ett vanligt diarieärende (/arenden/{id}).
    logga_in(client, "ADMIN")
    csrf_adm = {"X-CSRF": client.cookies.get("csrf", "")}
    assert f'value="person:{personal["id"]}"' in client.get(f"/arenden/{van_a['id']}").text
    r_van = client.post(
        f"/api/arenden/{van_a['id']}/uppgift",
        data={"text": "Lämna uppgift om skada i idrottshallen", "ansvarig": f"person:{personal['id']}", "tidsmal_at": idag},
        headers=csrf_adm,
    )
    assert r_van.status_code == 200, r_van.text

    # T3: REVISOR får 403.
    logga_in(client, "REVISOR")
    assert client.post(
        f"/api/arenden/{van_a['id']}/uppgift",
        data={"text": "Otillåten", "ansvarig": f"person:{personal['id']}", "tidsmal_at": idag},
        headers={"X-CSRF": client.cookies.get("csrf", "")},
    ).status_code == 403

    # 3. Påminnelse om förfallen personaluppgift skickas kl. 08.05 på arbetsdag (aldrig elevnamn).
    c = _db(db)
    mejl.clear()
    # Appens egen regel: testet räknade julafton som en arbetsdag och föll 2026-12-24.
    from diarium.service import ar_arbetsdag
    arb_dag = date.today()
    while not ar_arbetsdag(arb_dag):
        arb_dag += timedelta(days=1)
    assert personal_uppgift.paminn(c, nu=datetime(arb_dag.year, arb_dag.month, arb_dag.day, 8, 5, tzinfo=TZ), tvinga=True) >= 1
    assert any(m[0] == personal["epost"] and eht_a["arende_nr"] in m[1] + m[2] for m in mejl)
    # Ingen dubblett samma dag.
    assert personal_uppgift.paminn(c, nu=datetime(arb_dag.year, arb_dag.month, arb_dag.day, 11, 0, tzinfo=TZ), tvinga=True) == 0
    c.close()

    # 4. Läraren öppnar /lamna-in/mina bakom Porten -> ser båda uppgifterna (men aldrig hemliga handlingar i ärendet).
    from starlette.testclient import TestClient
    from diarium.api import app
    larare = TestClient(app)
    porten(larare, personal["epost"])
    r_mina = larare.get("/lamna-in/mina")
    assert r_mina.status_code == 200
    s_mina = BeautifulSoup(r_mina.text, "html.parser")
    att_gora_txt = s_mina.select_one("#mina-att-gora").get_text()
    assert eht_a["arende_nr"] in att_gora_txt and van_a["arende_nr"] in att_gora_txt
    assert "Prata med vårdnadshavare" in att_gora_txt
    assert "Återkoppla kort före fredag" in att_gora_txt
    assert "/handlingar/" not in r_mina.text and "/eht/arenden/" not in r_mina.text

    # Klarmarkera EHT-uppgiften med redogörelse -> skapar UPPRATTAD handling och notifierar EHT-handläggaren.
    r_done = larare.post(
        f"/lamna-in/mina/uppgift/{u_eht['id']}/klar",
        data={"svar_text": "Pratat med vårdnadshavare, möte bokat på torsdag."},
        follow_redirects=False,
    )
    assert r_done.status_code == 303
    s_efter = BeautifulSoup(larare.get("/lamna-in/mina").text, "html.parser")
    assert "Pratat med vårdnadshavare, möte bokat på torsdag." in s_efter.select_one("#mina-historik").get_text()

    c = _db(db)
    assert c.execute("SELECT 1 FROM notis WHERE skal = 'personal_uppgift_klar' AND lank LIKE ?", (f"/eht/arenden/{eht_a['id']}%",)).fetchone()
    u_done = c.execute("SELECT klar_at, svar_handling_id FROM arende_uppgift WHERE id = ?", (u_eht["id"],)).fetchone()
    assert u_done["klar_at"] and u_done["svar_handling_id"]
    c.close()


def test_pu7_porten_12h_standard_och_valfri_7_dagar(env, mejl):
    """PU7 (beslut 2026-12-07): Porten behåller 12 timmar som standard + valfri kryssruta för 7 dagar."""
    client, db = env
    # Formuläret har kryssrutan kom_ihag (av som standard).
    s_port = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    cb = s_port.select_one('form#porten input[type="checkbox"][name="kom_ihag"]')
    assert cb is not None and not cb.has_attr("checked")

    # 1. Utan kom_ihag -> 12 timmar (43200 s).
    assert client.post("/lamna-in/porten", data={"epost": ANMALAN["epost"]}).status_code == 200
    lank1 = re.search(r"/lamna-in/oppna/[\w-]+", mejl[-1][2]).group(0)
    assert "12 timmar" in client.get(lank1).text
    r1 = client.post(lank1, follow_redirects=False)
    assert r1.status_code == 303
    assert "max-age=43200" in (r1.headers.get("set-cookie") or "").lower()

    # 2. Med kom_ihag=1 -> 7 dagar (604800 s).
    assert client.post("/lamna-in/porten", data={"epost": KOLLEGA_EPOST, "kom_ihag": "1"}).status_code == 200
    lank2 = re.search(r"/lamna-in/oppna/[\w-]+", mejl[-1][2]).group(0)
    assert "7 dagar" in client.get(lank2).text
    r2 = client.post(lank2, follow_redirects=False)
    assert r2.status_code == 303
    assert "max-age=604800" in (r2.headers.get("set-cookie") or "").lower()
    c = _db(db)
    rad = c.execute("SELECT skapad_at, sess_till, kom_ihag FROM porten WHERE epost = ? ORDER BY id DESC LIMIT 1", (KOLLEGA_EPOST,)).fetchone()
    assert rad["kom_ihag"] == 1
    dt_diff = datetime.fromisoformat(rad["sess_till"]) - datetime.fromisoformat(rad["skapad_at"])
    assert timedelta(days=6, hours=23) < dt_diff <= timedelta(days=7, minutes=5)
    c.close()


def test_pu9_pu10_foremal_kontext_och_visa_egen_handling_medan_oppen(env, mejl, monkeypatch):
    """PU9 + PU10 + PU11 + PU12 (T1, T3, T4, beslut av användaren 2026-12-07):
    1) Omhändertaget föremål sparar 'foremal' i anmalan_data och visar föremålet direkt på /lamna-in/mina (utan elevnamn).
    2) Läraren kan se sin egen inskickade handling som sidbilder (/lamna-in/mina/handling/{id}) medan ärendet är öppet,
       utan nedladdning, med Cache-Control: no-store och PII-fri audit_logg (EGEN_HANDLING_OPPNAD).
    3) Negativt (T3): utan Porten -> 403/404; annan kollega -> 404; registrators handling i samma ärende -> 404;
       annan kollegas uppgiftssvar i samma ärende -> 404; samma egen handling EFTER att ärendet avslutats -> 404!
    4) När ärendet har andra handlingar (eller efter avslut) finns 1-klicks snabblänk till tjänstebegäran med arende_nr."""
    from starlette.testclient import TestClient
    from diarium.api import app
    client, db = env
    monkeypatch.setattr("diarium.formulera._llm", _falsk_llm_foremal())

    c = _db(db)
    elev = c.execute("SELECT id, namn FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 ORDER BY id LIMIT 1").fetchone()
    c.close()

    porten(client, ANMALAN["epost"])
    r = client.post("/lamna-in/foremal", data={
        "person_id": str(elev["id"]),
        "foremal": "Mobiltelefon",
        "beskrivning": "Omhändertog mobiltelefon under idrottslektionen efter två tillsägelser. Förvaras inlåst.",
        "grund": "STORANDE",
        "aterlamnande": "SKOLDAGENS_SLUT",
    })
    assert r.status_code == 200, r.text[:400]
    nr = BeautifulSoup(r.text, "html.parser").select_one("#foremal-nr").get_text(strip=True)

    c = _db(db)
    a = c.execute("SELECT id, anmalan_data FROM arende WHERE arende_nr = ?", (nr,)).fetchone()
    anm = json.loads(a["anmalan_data"] or "{}")
    assert anm.get("foremal") == "Mobiltelefon"
    h_egen = c.execute("SELECT id FROM handling WHERE arende_id = ? ORDER BY id LIMIT 1", (a["id"],)).fetchone()
    hid = h_egen["id"]
    u_ater = c.execute("SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'FOREMAL_ATERLAMNA'", (a["id"],)).fetchone()
    c.close()

    # 1. /lamna-in/mina visar föremålet ("Mobiltelefon") och länk till egen handling, utan elevnamn och utan 'AI'.
    r_mina = client.get("/lamna-in/mina")
    assert r_mina.status_code == 200
    s_mina = BeautifulSoup(r_mina.text, "html.parser")
    assert _utan_ai(s_mina)
    assert elev["namn"].split()[0] not in s_mina.select_one("main").get_text()
    assert s_mina.select_one("#mina-oversikt") is not None
    kort = s_mina.select_one(f"#mina-uppgift-{u_ater['id']}")
    assert kort is not None and "Mobiltelefon" in kort.get_text()
    visa_lank = kort.select_one(f'a[href="/lamna-in/mina/handling/{hid}"]')
    assert visa_lank is not None and not visa_lank.has_attr("download")
    assert "/handlingar/" not in r_mina.text

    # 2. Visa egen handling som sidbild (no-store, inline PNG, ingen nedladdning, PII-fri logg).
    r_vy = client.get(f"/lamna-in/mina/handling/{hid}")
    assert r_vy.status_code == 200
    assert "no-store" in (r_vy.headers.get("cache-control") or "").lower()
    s_vy = BeautifulSoup(r_vy.text, "html.parser")
    assert s_vy.select_one("a[download]") is None
    bild = s_vy.select_one(f'img.tjanst-sida[src^="/lamna-in/mina/handling/{hid}/sida/"]')
    assert bild is not None, r_vy.text[:400]
    r_png = client.get(bild["src"])
    assert r_png.status_code == 200 and r_png.headers["content-type"] == "image/png"
    assert r_png.content[:4] == b"\x89PNG"
    assert "inline" in (r_png.headers.get("content-disposition") or "").lower()
    assert "no-store" in (r_png.headers.get("cache-control") or "").lower()

    c = _db(db)
    al = c.execute(
        "SELECT efter FROM audit_logg WHERE atgard = 'EGEN_HANDLING_OPPNAD' AND tabell = 'handling' AND rad_id = ? ORDER BY id DESC LIMIT 1",
        (str(hid),),
    ).fetchone()
    assert al is not None
    assert ANMALAN["epost"].lower() not in (al["efter"] or "").lower()
    assert "Ola" not in (al["efter"] or "") and elev["namn"].split()[0] not in (al["efter"] or "")
    c.close()

    # 3. T3 negativt: utan Porten -> 403/404; annan kollega -> 404.
    utan = TestClient(app)
    assert utan.get(f"/lamna-in/mina/handling/{hid}").status_code == 403
    assert utan.get(bild["src"]).status_code == 404
    kollega = TestClient(app)
    porten(kollega, KOLLEGA_EPOST)
    assert kollega.get(f"/lamna-in/mina/handling/{hid}").status_code == 404
    assert kollega.get(bild["src"]).status_code == 404

    # 4. Registrator lägger till en annan handling i ärendet + kollega lämnar ett eget uppgiftssvar i samma ärende:
    #    - Anmälaren får INTE öppna någondera direkt (404), men ser nu snabbknappen 'Be om handlingar i ärendet'.
    adm = TestClient(app)
    logga_in(adm, "ADMIN")
    csrf = {"X-CSRF": adm.cookies.get("csrf", "")}
    r_upp = adm.post(
        "/api/skapa/filer",
        data={"arende_id": str(a["id"]), "riktning": "UPPRATTAD", "beskrivning": "Rektors anteckning om föremål"},
        files=[("filer", ("notering.txt", b"Intern anteckning fran rektor.", "text/plain"))],
        headers=csrf,
    )
    assert r_upp.status_code == 200, r_upp.text[:300]
    c = _db(db)
    h_admin = c.execute(
        "SELECT id FROM handling WHERE arende_id = ? AND id != ? ORDER BY id DESC LIMIT 1",
        (a["id"], hid),
    ).fetchone()["id"]
    c.close()

    # Tilldela kollega (epost) en uppgift i samma ärende som kollegan klarmarkerar med anteckning.
    from diarium import personal_uppgift
    c = _db(db)
    u_kol_id = personal_uppgift.uppgift_lagg_till_personal(
        c, a["id"], "Bekräfta förvaring i skåpet", KOLLEGA_EPOST, date.today().isoformat(),
        aktor=("SYSTEM", None), skicka_mejl=False, kontrollera_eht_tagen=False,
    )
    c.close()
    assert kollega.post(
        f"/lamna-in/mina/uppgift/{u_kol_id}/klar",
        data={"svar_text": "Ligger inlåst på expeditionen."},
        follow_redirects=False,
    ).status_code == 303
    c = _db(db)
    h_kol = c.execute("SELECT svar_handling_id FROM arende_uppgift WHERE id = ?", (u_kol_id,)).fetchone()["svar_handling_id"]
    c.close()
    assert h_kol is not None

    # Anmälaren får 404 på både registratorns och kollegans handling i sitt eget öppna ärende!
    assert client.get(f"/lamna-in/mina/handling/{h_admin}").status_code == 404
    assert client.get(f"/lamna-in/mina/handling/{h_kol}").status_code == 404
    # Men nu finns andra handlingar i ärendet -> snabbknapp 'Be om handlingar i ärendet' visas på uppgiftskortet!
    s_mina2 = BeautifulSoup(client.get("/lamna-in/mina").text, "html.parser")
    assert s_mina2.select_one(f'#mina-uppgift-{u_ater["id"]} a[href="/lamna-in?val=tjanst&arende_nr={nr}"]') is not None

    # 5. När ärendet avslutas (återlämnat) slutar direktvisningen att gälla (404) och ärendet flyttar till Historik.
    assert client.post(
        f"/lamna-in/mina/uppgift/{u_ater['id']}/klar",
        data={"svar_text": "Återlämnat kl. 15.00."},
        follow_redirects=False,
    ).status_code == 303
    assert client.get(f"/lamna-in/mina/handling/{hid}").status_code == 404
    assert client.get(bild["src"]).status_code == 404
    s_efter = BeautifulSoup(client.get("/lamna-in/mina").text, "html.parser")
    assert s_efter.select_one(f'a[href="/lamna-in/mina/handling/{hid}"]') is None
    assert s_efter.select_one(f'#mina-historik a[href="/lamna-in?val=tjanst&arende_nr={nr}"]') is not None


def test_pu9_befintligt_foremal_utan_anmalan_data_foremal_fallback(env, mejl, monkeypatch):
    """PU9: Även ett redan befintligt öppet föremålsärende som saknar 'foremal' i anmalan_data visar föremålet
    säkert på /lamna-in/mina (utläst ur raden '- Föremål:' i den egna PDF-texten, utan elevnamn)."""
    client, db = env
    monkeypatch.setattr("diarium.formulera._llm", _falsk_llm_foremal())
    c = _db(db)
    elev = c.execute("SELECT id, namn FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 ORDER BY id LIMIT 1").fetchone()
    c.close()

    porten(client, ANMALAN["epost"])
    r = client.post("/lamna-in/foremal", data={
        "person_id": str(elev["id"]),
        "foremal": "Vape",
        "beskrivning": "Omhändertog engångsvape i korridoren vid skåpen efter lunchrasten.",
        "grund": "STORANDE",
        "aterlamnande": "SKOLDAGENS_SLUT",
    })
    assert r.status_code == 200
    nr = BeautifulSoup(r.text, "html.parser").select_one("#foremal-nr").get_text(strip=True)

    # Simulera äldre ärende (före PU9) genom att ta bort 'foremal' ur anmalan_data.
    c = _db(db)
    row = c.execute("SELECT id, anmalan_data FROM arende WHERE arende_nr = ?", (nr,)).fetchone()
    anm = json.loads(row["anmalan_data"] or "{}")
    anm.pop("foremal", None)
    c.execute("UPDATE arende SET anmalan_data = ? WHERE id = ?", (json.dumps(anm, ensure_ascii=False), row["id"]))
    c.commit()
    c.close()

    s_mina = BeautifulSoup(client.get("/lamna-in/mina").text, "html.parser")
    att_gora = s_mina.select_one("#mina-att-gora")
    assert "Vape" in att_gora.get_text()
    assert elev["namn"].split()[0] not in s_mina.select_one("main").get_text()


def test_pu10_egen_anmalan_och_pu11_snabbatkomst_tjanstebegaran(env, mejl):
    """PU10 (Check D: EHT-anmälan utan e-postparentes i upprattad_av) + PU11 (förifyllt ärendenummer på /lamna-in?val=tjanst)
    + PU12 (Pågående ärenden skilt från Historik)."""
    from starlette.testclient import TestClient
    from diarium.api import app
    client, db = env

    c = _db(db)
    van_a = c.execute("SELECT id, arende_nr FROM arende WHERE typ = 'ARENDE' AND status = 'OPPEN' ORDER BY id LIMIT 1").fetchone()
    personal = c.execute(
        "SELECT id, epost FROM person WHERE typ = 'PERSONAL' AND aktiv = 1 AND COALESCE(TRIM(epost), '') != '' ORDER BY id LIMIT 1"
    ).fetchone()
    c.close()
    assert personal is not None
    porten(client, personal["epost"])

    # 1. Skicka in en EHT-anmälan (kränkning) -> anmälaren ska kunna se sin egen anmälan i Pågående ärenden medan öppet.
    payload = {
        "vad": "Alma Asp blev knuffad upprepade gånger på skolgården under förmiddagsrasten.",
        "allvar": "UPPREPAD",
        "lost": "Nej, det behöver följas upp",
        "uppfoljning": (date.today() + timedelta(days=7)).isoformat(),
    }
    r1 = client.post("/anmal", data=payload, follow_redirects=False)
    assert r1.status_code == 303
    r2 = client.post(r1.headers["location"], data=payload)
    assert r2.status_code == 200
    anm_nr = BeautifulSoup(r2.text, "html.parser").select_one("#anmal-nr").get_text(strip=True)

    c = _db(db)
    a_anm = c.execute("SELECT id FROM arende WHERE arende_nr = ?", (anm_nr,)).fetchone()
    h_anm = c.execute("SELECT id FROM handling WHERE arende_id = ? ORDER BY id LIMIT 1", (a_anm["id"],)).fetchone()["id"]
    c.close()

    adm = TestClient(app)
    logga_in(adm, "ADMIN")
    assert adm.post(
        f"/api/arenden/{van_a['id']}/uppgift",
        data={
            "text": "Kontrollera golvet i idrottshallen",
            "ansvarig": f"person:{personal['id']}",
            "tidsmal_at": date.today().isoformat(),
        },
        headers={"X-CSRF": adm.cookies.get("csrf", "")},
    ).status_code == 200

    # /lamna-in/mina: pågående EHT-anmälan under #mina-pagaende (inte i #mina-historik), med länk till egen handling, utan elevnamn!
    s_mina = BeautifulSoup(client.get("/lamna-in/mina").text, "html.parser")
    assert _utan_ai(s_mina)
    assert "Alma" not in s_mina.select_one("main").get_text()
    pag = s_mina.select_one("#mina-pagaende")
    assert pag is not None and anm_nr in pag.get_text()
    assert pag.select_one(f'a[href="/lamna-in/mina/handling/{h_anm}"]') is not None
    # Egen anmälan kan öppnas som sidbild medan ärendet pågår.
    assert client.get(f"/lamna-in/mina/handling/{h_anm}").status_code == 200

    # Snabbåtkomst på tilldelad uppgift i annat ärende -> /lamna-in?val=tjanst&arende_nr=...
    lank = s_mina.select_one(f'#mina-att-gora a[href="/lamna-in?val=tjanst&arende_nr={van_a["arende_nr"]}"]')
    assert lank is not None
    r_tj = client.get(lank["href"])
    assert r_tj.status_code == 200
    s_tj = BeautifulSoup(r_tj.text, "html.parser")
    assert s_tj.select_one("#tjanst-nr")["value"] == van_a["arende_nr"]
    assert van_a["arende_nr"] in s_tj.select_one("#tjanst-forifyll").get_text()

    # Ogiltigt ärendenummer i query-param ignoreras säkert.
    r_bad = client.get("/lamna-in?val=tjanst&arende_nr=<script>x")
    assert r_bad.status_code == 200
    s_bad = BeautifulSoup(r_bad.text, "html.parser")
    assert s_bad.select_one("#tjanst-nr")["value"] == ""
    assert s_bad.select_one("#tjanst-forifyll") is None
