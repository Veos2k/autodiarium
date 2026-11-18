"""Acceptanstester för P0 av elevärendemodulen (plan: docs/plan/2026-10-21_elevarende.md).

Testerna är en spec: de får vara röda ännu, men de ska alltid gå att köra.
Idiom från tests/test_ui_flows.py: fixturen env, logga_in(client, roll), rader(db, sql).

Kontraktet som P0 bygger mot (mvp_elevarende.md + datamodellen i ids/db.py):
- POST /api/arenden skapar ärendet, typ = KRANKNING (finns redan).
- POST /api/arenden/{id}/deltagare lägger deltagare i arende_deltagare
  (fält: roll, namn, enhet). Bara en inloggad människa
  (ADMIN eller BESLUTSFATTARE) får posta; AI får aldrig skriva rader där.
- POST /api/arenden/{id}/uppgift sparar en uppgift i arende_uppgift
  (fält: text, ansvarig, tidsmal_at). Vägrar utan ansvarig och utan tidsmal_at.
- Idag har en sektion id="att-gora" (rubriken "Väntar på dig") med den tilldelades
  ärenden och uppgifter, försenade markerade. Otilldelade ärenden syns för alla som får besluta.
- POST /api/arenden/{id}/avsluta vägrar för ett elevärende utan beslut (grind 1).
- En utomstående = REVISOR i testerna: ser /sok och /statistik men ska aldrig se ett
  deltagarnamn. Diarieutdraget (diarieutdrag.csv) är den offentliga ytan, extraherad av registratorn.
"""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import os
import re
import sqlite3
import sys
from datetime import timedelta

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(__file__))
from seed_demo import ANVANDARE, seed_kopia  # noqa: E402

KOD = {roll: (namn, kod) for namn, roll, kod, _ in ANVANDARE}
UPPGIFT_VAG = "/api/arenden/{aid}/uppgift"
DELTAGARE_VAG = "/api/arenden/{aid}/deltagare"
# Två uttryckligen påhittade namn: inget annat i demodatabasen innehåller dem.
ELEV = "Vera Vaskadotter"
SKYDDAD_ELEV = "Klara Krypskytt"


@pytest.fixture
def env(tmp_path, monkeypatch, seedmall):
    # Testerna får aldrig nå den riktiga AI-modellen (en plats på :8080).
    monkeypatch.setenv("LOCAL_LLM_URL", "http://127.0.0.1:9")
    # En kopia av den färdigseedad databasen (malldatabasen skapas en gång per körning).
    db = seed_kopia(str(tmp_path), seedmall)
    from diarium.api import app
    return TestClient(app), db


def logga_in(client, roll):
    namn, kod = KOD[roll]
    r = client.post("/inlogg", data={"namn": namn, "token": kod}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client


def rader(db, sql, parametrar=()):
    """En fråga, en cell: första kolumnen på första raden. Samma idiom som `rader` i test_ui_flows,
    men med parametrar (så namn och annat aldrig hamnar i SQL-strängen)."""
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, parametrar).fetchone()[0]
    finally:
        c.close()


def exekvera(db, statement, parametrar=()):
    """Kör en skrivändring direkt på databasen (där modulens gränssnitt ännu inte finns)."""
    c = sqlite3.connect(db)
    try:
        with c:
            c.execute(statement, parametrar)
    finally:
        c.close()


def radlista(db, sql, parametrar=()):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, parametrar).fetchall()
    finally:
        c.close()


def cid(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def id_for_roll(db, roll):
    return rader(db, "SELECT id FROM anvandare WHERE roll = ? AND aktiv = 1 ORDER BY id LIMIT 1", (roll,))


def skapa_elevarende(client, typ="ELEVHALSA"):
    """Ett elevärende via den riktiga vägen. Returnerar dess id. Standard är ELEVHALSA, som inte får några fasta
    uppgifter, så att testerna själva bestämmer vilka uppgifter som finns. KRANKNING, KLAGOMAL och FRANVARO får
    fasta uppgifter när de skapas (UPPGIFTSMALLAR i service.py; testas i test_elevarende_mallar.py)."""
    rubrik = {"KRANKNING": "Kränkande behandling – åk 4B"}.get(typ, "Elevärende – åk 4B")
    # En kränkning registreras som upprepad: då kräver lagen alla fem stegen, också Anmäl till huvudmannen
    # (skollagen 6 kap. 10 §, användaren 2026-10-25). Utan allvar finns det steget inte (test_eht_lagkrav.py).
    data = {"rubrik": rubrik, "typ": typ, **({"allvar": "Upprepad kränkning"} if typ == "KRANKNING" else {})}
    r = client.post("/api/arenden", data=data, headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:300])
    return r.json()["id"]


def lagg_uppgift(db, aid, text, ansvarig_id, tidsmal_at):
    """Direkt i datamodellen (där personens uppgiftsväg ännu inte finns)."""
    exekvera(db, "INSERT INTO arende_uppgift (arende_id, text, ansvarig, tidsmal_at) VALUES (?, ?, ?, ?)",
             (aid, text, ansvarig_id, tidsmal_at))


def lagg_deltagare(db, aid, roll, namn, enhet="4B"):
    exekvera(db, "INSERT INTO arende_deltagare (arende_id, roll, namn, enhet) VALUES (?, ?, ?, ?)",
             (aid, roll, namn, enhet))


def pagaende_sida(client):
    """Idag-sidan, avsnittet Allt som pågår."""
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 200, r.text
    soup = BeautifulSoup(r.text, "html.parser")
    s = soup.find(attrs={"id": "pagaende"})
    assert s is not None, 'Avsnittet "Allt som pågår" finns inte på Idag'
    return s


def att_gora_sida(client):
    """Idag-sidan, sektionen Väntar på dig."""
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 200, r.text
    soup = BeautifulSoup(r.text, "html.parser")
    s = soup.find(attrs={"id": "att-gora"})
    assert s is not None, 'Sektionen "Väntar på dig" (id="att-gora") finns inte på Idag'
    return s


def hela_idag(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 200, r.text
    return r.text


def tidsmal_tre_dagar_sen():
    # Tre arbetsdagar sedan (förseningen räknas i arbetsdagar). Förut tre kalenderdagar: en måndag blev det en dag sen.
    from diarium.service import stockholm_now, ar_arbetsdag
    d, n = stockholm_now().date(), 0
    while n < 3:
        d -= timedelta(days=1)
        n += ar_arbetsdag(d)
    return d.strftime("%Y-%m-%d")


# ---------------------------------------------------------------- Krav 1


def test_p0_01_typat_elevarende_syns_pa_idag(env):
    """Ett elevärende med typ = KRANKNING ska synas i "Allt som pågår" på Idag.
    (idag.py tar idag bara med ärenden med typ = 'ARENDE' – ett typat ärende filtreras bort.)"""
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client, "KRANKNING")
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    assert rader(db, "SELECT typ FROM arende WHERE id = ?", (aid,)) == "KRANKNING"
    sida = pagaende_sida(client)
    assert nr in sida.get_text(), (f"Elevärendet {nr} syns inte i Allt som pågår – filtret i "
                                   "idag.py tar bara med typ = ARENDE")


# ---------------------------------------------------------------- Krav 2


def test_p0_02_tilldelat_elevarende_syns_i_vantar_pa_dig(env):
    """Ett ärende med arende.tilldelad_id satt syns under "Väntar på dig" för den som ärendet är
    tilldelat, och för ingen annan (varken registratorn utan rätt eller revisorn)."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client)
    exekvera(db, "UPDATE arende SET tilldelad_id = ? WHERE id = ?", (id_for_roll(db, "BESLUTSFATTARE"), aid))
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    # Den tilldelade ser det.
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    assert nr in att_gora_sida(client).get_text(), "Det tilldelade ärendet ska synas i Väntar på dig för den tilldelade"
    # Ingen annan: registratorn (far_besluta = 0 i demodatabasen) och revisorn.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    s = soup.find(attrs={"id": "att-gora"})
    assert s is None or nr not in s.get_text(), "Registratorn utan rätt ska inte se det tilldelade ärendet som sin väntan"
    client.cookies.clear()
    logga_in(client, "REVISOR")
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    s = soup.find(attrs={"id": "att-gora"})
    assert s is None or nr not in s.get_text(), "Revisorn (utomstående) ska inte se det tilldelade ärendet"


def test_p0_03_otilldelat_elevarende_syns_for_alla_som_far_besluta(env):
    """Ett ärende utan arende.tilldelad_id syns för alla som får besluta (far_besluta = 1 enligt
    delegationsordningen), och för ingen annan (revisorn får aldrig besluta)."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client)
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) is None
    # Tre människor får besluta i det här testet: Bo (delegationen) samt Rita och Sam (får besluta nu).
    for uid in (id_for_roll(db, "ADMIN"), id_for_roll(db, "SYSADMIN")):
        exekvera(db, "UPDATE anvandare SET far_besluta = 1 WHERE id = ?", (uid,))
    for roll in ("BESLUTSFATTARE", "ADMIN", "SYSADMIN"):
        client.cookies.clear()
        logga_in(client, roll)
        assert nr in hela_idag(client), f"Det otilldelade ärendet {nr} ska synas för {roll}, som får besluta"
    client.cookies.clear()
    logga_in(client, "REVISOR")
    assert nr not in hela_idag(client), f"Det otilldelade ärendet {nr} ska inte synas för revisorn"


# ---------------------------------------------------------------- Krav 3


def test_p0_04_uppgift_syns_pa_idag_for_ansvarig(env):
    """En uppgift i arende_uppgift med ansvarig och tidsmal_at syns på Idag (i Väntar på dig)
    för den ansvarende."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client)
    lagg_uppgift(db, aid, "Ring elevhälsan och boka ett första samtal", id_for_roll(db, "ADMIN"), "2027-05-01")
    assert "Ring elevhälsan och boka ett första samtal" in att_gora_sida(client).get_text(), \
        "Den ansvarende ska se sin uppgift på Idag, i Väntar på dig"


def test_p0_05_rektor_ser_att_uppgift_ar_tre_dagar_sen(env):
    """En uppgift vars tidsmal_at är tre dagar tidigare syns på Idag även för beslutsfattaren
    (rektorsrollen), markerad som försenad tre dagar."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client)
    lagg_uppgift(db, aid, "Skicka åtgärdsplanen till huvudman", id_for_roll(db, "BESLUTSFATTARE"),
                 tidsmal_tre_dagar_sen())
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    text = att_gora_sida(client).get_text()
    assert "Skicka åtgärdsplanen till huvudman" in text, \
        "En försenad uppgift med beslutsfattaren som ansvarig ska synas på Idag"
    assert re.search(r"försenad", text, re.IGNORECASE), "Den försenade uppgiften ska vara markerad som försenad"
    assert re.search(r"(3|tre) (arbets)?dagar", text, re.IGNORECASE), \
        "Försenadsmarkeringen ska säga att den är tre dagar sen (räknat i arbetsdagar, som tidsmålet)"


# ---------------------------------------------------------------- Krav 4 (grind 1)
# Granskning 2026-10-21: grinden krävde förut ett beslut, men ett elevärende kan inte få ett beslut i systemet
# (beslut skapas bara för begäran och överklagande). Testet satte in beslutet med SQL och dolde att ärendet aldrig
# gick att avsluta. Nu: ett skrivet resultat och inga öppna uppgifter.


def test_p0_06_elevarende_avslutas_ej_utan_resultat_eller_med_oppen_uppgift(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": ""}, headers=cid(client))
    assert r.status_code == 400, (r.status_code, r.text[:200])
    lagg_uppgift(db, aid, "Prata med klassen", id_for_roll(db, "EHT"), "2027-05-01")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Utrett, samtal med eleverna hållna."},
                    headers=cid(client))
    assert r.status_code == 409, (r.status_code, r.text[:200])
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "OPPEN"


def test_p0_07_elevarende_avslutas_genom_sidan_utan_sql(env):
    """Hela vägen genom gränssnittet: uppgift, gjord, resultat, avslutat. Ingen rad sätts in med SQL."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    r = client.post(UPPGIFT_VAG.format(aid=aid), headers=cid(client),
                    data={"text": "Prata med klassen", "ansvarig": str(id_for_roll(db, "EHT")), "tidsmal_at": "2027-05-01"})
    assert r.status_code == 200, r.text[:200]
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ?", (aid,))
    r = client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert rader(db, "SELECT klar_at IS NOT NULL FROM arende_uppgift WHERE id = ?", (uid,)) == 1
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Utrett, samtal med eleverna hållna."},
                    headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "AVSLUTAD"


def test_p0_07b_arende_kan_tilldelas_genom_sidan(env):
    """Ansvarig och tidsmål sätts på ärendet genom gränssnittet, och syns sedan i Väntar på dig för den ansvarige."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    bo = id_for_roll(db, "BESLUTSFATTARE")
    r = client.post(f"/api/arenden/{aid}/tilldela", data={"tilldelad_id": str(bo), "tidsmal_at": "2027-05-01"},
                    headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) == bo
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    assert nr in att_gora_sida(client).get_text()


def test_p0_07c_begarans_arende_blir_ingen_dubblett_pa_idag(env):
    """Ett ärende som hör till en begäran står inte som ett eget ärende i Väntar på dig (begäran har sina punkter)."""
    client, db = env
    from diarium.guide import att_gora
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    for roll in ("ADMIN", "BESLUTSFATTARE"):
        anv = dict(c.execute("SELECT id, roll FROM anvandare WHERE roll = ?", (roll,)).fetchone())
        urls = [p["url"] for p in att_gora(c, anv)]
        begarans = {f"/arenden/{r[0]}" for r in c.execute("SELECT arende_id FROM begaran")}
        assert not begarans & set(u.split("#")[0] for u in urls), roll


# ---------------------------------------------------------------- Krav 5 (grind 2)


def test_p0_08_uppgift_sparas_ej_utan_ansvarig_och_datum(env):
    """Grind 2: en uppgift utan ansvarig och utan tidsmal_at sparas inte – vägen svarar 400
    och ingen rad hamnar i arende_uppgift."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    r = client.post(UPPGIFT_VAG.format(aid=aid), data={"text": "Ring hemmet."}, headers=cid(client))
    assert r.status_code == 400, (f"En uppgift utan ansvarig och datum ska sparas ej "
                                  f"(svar {r.status_code}: {r.text[:200]})")
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 0, \
        "Ingen uppgift får sparas utan ansvarig och datum"
    # Halvkorgen: ansvarig men inget datum.
    r = client.post(UPPGIFT_VAG.format(aid=aid),
                    data={"text": "Ring hemmet.", "ansvarig": str(id_for_roll(db, "EHT"))}, headers=cid(client))
    assert r.status_code == 400, f"En uppgift utan tidsmal_at ska sparas ej (svar {r.status_code})"
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 0


def test_p0_09_uppgift_sparas_med_ansvarig_och_datum(env):
    """Grind 2, andra sidan: med ansvarig och tidsmal_at sparas uppgiften, med rätt kopplingar."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    eva_id = id_for_roll(db, "EHT")
    data = {"text": "Ring hemmet.", "ansvarig": str(eva_id), "tidsmal_at": "2027-05-01"}
    r = client.post(UPPGIFT_VAG.format(aid=aid), data=data, headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND ansvarig = ? "
                     "AND tidsmal_at = '2027-05-01' AND text = 'Ring hemmet.'", (aid, eva_id)) == 1


# ---------------------------------------------------------------- Krav 6


def test_p0_10_deltagare_elev_far_namn_i_deltagartabellen(env):
    """En deltagare med roll ELEV får namn i arende_deltagare (via deltagarvägen), och namnet
    syns för behörig personal i deltagarlistan på ärendesidan."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": ELEV, "enhet": "4B"},
                    headers=cid(client))
    assert r.status_code == 200, (f"Deltagaren skulle sparas i deltagartabellen (svar {r.status_code}: "
                                  f"{r.text[:200]})")
    assert rader(db, "SELECT COUNT(*) FROM arende_deltagare WHERE arende_id = ? AND roll = 'ELEV' "
                     "AND namn = ?", (aid, ELEV)) == 1, "Eleven ska finnas i deltagartabellen med sitt namn"
    sida = client.get(f"/eht/arenden/{aid}", follow_redirects=False)
    assert sida.status_code == 200
    assert ELEV in sida.text, "Namnet ska synas i deltagarlistan för behörig personal (elevhälsoteamet, i EHT)"


def test_p0_11_elevens_namn_syns_aldrig_offentligt(env):
    """Elevens namn lever bara i deltagartabellen. Det får aldrig stå i den offentliga
    beskrivningen (ärendets rubrik eller en handlings beskrivning), inte synas i sökresultat,
    statistik eller diarieutdraget för en utomstående."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client)
    lagg_deltagare(db, aid, "ELEV", ELEV)
    # Namnet finns där det ska, men där det ska vara dolt.
    assert rader(db, "SELECT COUNT(*) FROM arende_deltagare WHERE arende_id = ? AND namn = ?", (aid, ELEV)) == 1
    rubrik = rader(db, "SELECT rubrik FROM arende WHERE id = ?", (aid,))
    assert ELEV not in rubrik, "Ärendets rubrik är offentlig och får inte innehålla elevens namn"
    beskrivningar = [r[0] for r in radlista(db, "SELECT beskrivning FROM handling WHERE arende_id = ?", (aid,))]
    assert not any(ELEV in (b or "") for b in beskrivningar), \
        "Handlingarnas beskrivningar får inte innehålla elevens namn"
    # Utomstående: revisorn söker och kan se statistik – utan att namnet syns.
    # (Vi jämför bara texten på sidan, inte träfflistans echo av sökordet i rutans value.)
    client.cookies.clear()
    logga_in(client, "REVISOR")
    sok = client.get("/sok", params={"q": ELEV}, follow_redirects=False)
    assert sok.status_code == 200
    # Träfflistan (alla rader i sökresultatet) och inte sökrutans echo.
    resultat = BeautifulSoup(sok.text, "html.parser").select_one("#resultat")
    assert resultat is not None, "Sökresultatslistan saknas"
    assert ELEV not in resultat.get_text(), "Elevens namn får inte synas i träfflistan för en utomstående"
    stat = client.get("/statistik", follow_redirects=False)
    assert stat.status_code == 200
    assert ELEV not in BeautifulSoup(stat.text, "html.parser").get_text(), \
        "Elevens namn får inte synas i statistiken"
    # Diarieutdraget (det registratorn tar fram till allmänheten) rör inte namnet.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    utdrag = client.get("/diarieutdrag.csv", params={"q": "kränkande"}, follow_redirects=False)
    assert utdrag.status_code == 200, utdrag.text[:200]
    assert ELEV not in utdrag.text, "Diarieutdraget till allmänheten får inte innehålla elevens namn"


# ---------------------------------------------------------------- Krav 7


def test_p0_12_skyddad_identitet_behandlas_som_alla_andra(env):
    """Beslut av användaren 2026-10-21: en elev med skyddad identitet har redan nytt namn och personnummer och ska inte
    skiljas från andra elever på något sätt (då vet ingen). Det finns ingen markering: deltagaren läggs till genom
    sidan som alla andra, och sidan visar inget ord om skyddad identitet."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    r = client.post(DELTAGARE_VAG.format(aid=aid), headers=cid(client), data={"roll": "ELEV", "namn": SKYDDAD_ELEV})
    assert r.status_code == 200, r.text[:200]
    sida = client.get(f"/eht/arenden/{aid}", follow_redirects=False)
    assert sida.status_code == 200
    assert SKYDDAD_ELEV in sida.text, "Deltagaren ska synas för behörig personal"
    assert "skyddad identitet" not in sida.text.lower(), "Sidan får inte peka ut en elev med skyddad identitet"


def test_p0_13_revisorn_ser_inte_elevens_namn(env):
    """En utomstående (revisorn) ser varken elevens namn på ärendesidan, i sökresultatet eller i statistiken."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client)
    lagg_deltagare(db, aid, "ELEV", SKYDDAD_ELEV)
    client.cookies.clear()
    logga_in(client, "REVISOR")
    sida = client.get(f"/arenden/{aid}", follow_redirects=False)
    # Sedan 2026-10-25 (K4) skickas revisorn vidare till den anonyma listan över elevärenden i stället för 403.
    assert sida.status_code in (200, 303, 403)
    if sida.status_code == 303:
        assert sida.headers["location"].startswith("/elevarenden"), sida.headers["location"]
    if sida.status_code == 200:
        assert SKYDDAD_ELEV not in sida.text, "Elevens namn ska inte synas för revisorn"
    sok = client.get("/sok", params={"q": SKYDDAD_ELEV}, follow_redirects=False)
    assert sok.status_code == 200
    resultat = BeautifulSoup(sok.text, "html.parser").select_one("#resultat")
    assert resultat is not None, "Sökresultatslistan saknas"
    assert SKYDDAD_ELEV not in resultat.get_text(), \
        "Eleven ska inte stå i träfflistan för en utomstående"
    stat = client.get("/statistik", follow_redirects=False)
    assert stat.status_code == 200
    assert SKYDDAD_ELEV not in BeautifulSoup(stat.text, "html.parser").get_text(), \
        "Eleven ska inte stå i statistiken för en utomstående"


def test_p0_14_uppgift_listas_pa_arendesidan(env):
    """Uppgiften syns på ärendets sida för behörig personal: texten, den ansvarige och att den är öppen
    (v4: uppgiften bär ärendet, utan den är ärendet en pärm med ett nummer). En öppen uppgift har knappen Markera som gjord."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    r = client.post(UPPGIFT_VAG.format(aid=aid),
                    data={"text": "Följ upp samtalet med hemmet", "ansvarig": str(id_for_roll(db, "BESLUTSFATTARE")),
                          "tidsmal_at": "2027-05-01"}, headers=cid(client))
    assert r.status_code == 200, (r.status_code, r.text[:200])
    sida = client.get(f"/eht/arenden/{aid}", follow_redirects=False)
    assert sida.status_code == 200
    tabell = BeautifulSoup(sida.text, "html.parser").find(id="eht-uppgifter")
    assert tabell is not None, "Uppgifterna ska listas i en tabell på ärendets sida"
    rad = next((tr for tr in tabell.find_all("tr") if "Följ upp samtalet med hemmet" in tr.get_text()), None)
    assert rad is not None, "Uppgiften ska listas på ärendets sida"
    assert "Bo Beslutsfattare" in rad.get_text(), "Den som ska göra uppgiften ska synas på raden"
    assert "Markera som gjord" in rad.get_text(), "En öppen uppgift ska gå att markera som gjord (den är öppen)"
