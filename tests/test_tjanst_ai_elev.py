"""AI-förslaget utgår från eleven (TJ20–TJ26, docs/plan/2026-11-19_tjanstebehov.md).

Användaren 2026-11-20 kväll: "AI föreslog mängder av handlingar som var felaktiga och inte hade något med Elsa att
göra." Testerna här visar att servern tar fram och prövar kandidaterna efter eleven, också när modellen gör fel: den
falska modellen säger ja till allt den får se. Handlingarna kommer in med det vanliga intaget (mejl), eleven läggs till
i ärendet på ärendesidan (HTTP), och begäran görs bakom porten (AGENTS.md T1). Den riktiga modellen prövas i
tools/tjanst_prov."""
import asyncio
import email.message
import os
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401
from test_tjanst import _h, _ny, _roll, _sql, mejl  # noqa: E402,F401
from test_tjanst_ai import call_tool, _utan_grans  # noqa: E402,F401

NR = "2026-0004"
ANMALAN, UTREDNING = 1, 14


def _ja_till_allt(personer, sokord=(), logg=None, vem_avsla=False, avsla=False, kommentar=""):
    """En modell som tar ut personerna och sedan föreslår allt den får se: servern ska ändå bara föreslå rätt.
    vem_avsla: modellen föreslår nej redan när den läser begäran; avsla: när den har läst handlingarna."""
    async def llm(prompt, system_prompt=None, schema=None):
        if logg is not None:
            logg.append(prompt)
        props = (schema or {}).get("properties", {})
        if "personer" in props:
            return {"personer": personer, "sokord": list(sokord), "avsla": vem_avsla,
                    "kommentar": kommentar if vem_avsla else ""}
        ids = schema["properties"]["val"]["items"]["properties"]["handling_id"]["enum"]
        return {"val": [{"handling_id": i, "lamna": True, "skal": "Behövs."} for i in ids], "avsla": avsla,
                "kommentar": kommentar}
    return llm


def _ai(llm):
    from diarium.agent import tjanst_forslag_once
    asyncio.run(tjanst_forslag_once(call_tool, llm))


def _mejl_in(db, amne, text):
    """En handling som kommer in med e-post, med det vanliga intaget."""
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.store import get_store
    m = email.message.EmailMessage()
    m["From"], m["To"], m["Subject"] = "forälder@exempel.se", "diarium@skolan.se", amne
    m.set_content(text)
    conn = connect(db)
    try:
        return ingest(conn, get_store(), bytes(m), "mejl.eml", "application/eml")
    finally:
        conn.close()


def _elev_i_arendet(db, nr, namn):
    reg = _roll("ADMIN")
    aid = _sql(db, "SELECT id FROM arende WHERE arende_nr = ?", (nr,))[0]["id"]
    r = reg.post(f"/api/arenden/{aid}/deltagare", data={"roll": "ELEV", "namn": namn}, headers=_h(reg))
    assert r.status_code in (200, 201, 204), r.text[:300]
    assert _sql(db, "SELECT person_id FROM arende_deltagare WHERE arende_id = ? AND namn = ?", (aid, namn))[0]["person_id"]


def _sida(tid):
    r = _roll("BESLUTSFATTARE").get(f"/tjanst/{tid}")
    assert r.status_code == 200
    return BeautifulSoup(r.text, "html.parser")


def _ikryssade(s):
    return sorted(int(i["value"]) for i in s.select("form#tjanst-lamna input[name=handling_id]") if i.has_attr("checked"))


def test_allt_om_elsa_galler_alla_som_heter_elsa(env, mejl):
    """Felet på demon: "allt om elsa" gav kränkningar av andra elever. Nu (TJ22, TJ27, användaren 2026-11-21): ingen
    allmän sökning när begäran gäller en elev, och säger begäran inte vilken Elsa gäller förslaget alla som heter Elsa på
    skolan, också en Elsa i 4B som inte finns i skolregistret. Servern hittar "elsa" med liten bokstav själv."""
    client, db = env
    elsa_4b = _mejl_in(db, "Begäran om allmän handling", "Jag begär utredningen om min dotter Elsa i 4B. Hon blev knuffad.")
    annat = _mejl_in(db, "Anmälan om kränkande behandling", "En elev i 7A blev kränkt på rasten. Utredningen pågår.")
    tid = _ny(client, db, {"vad": "allt om elsa", "uppdrag": "MENTOR",
                           "varfor": "jag behöver bakgrund för att förstå ett nytt kränkningsärende"})
    k = asyncio.run(call_tool("tjanst_kandidater", {"tjanstebegaran_id": tid, "personer": [], "sokord": ["kränkning"]}))
    assert k["elever"] == [{"namn": "Elsa Engström", "klass": "9A"}]
    styrka = {c["id"]: c["styrka"] for c in k["kandidater"]}
    assert styrka[elsa_4b] == "STARK" and annat not in styrka
    assert "säger inte vilken Elsa" in k["notering"] and "4B" in k["notering"]
    logg = []
    _ai(_ja_till_allt([], ["kränkning", "utredning"], logg))
    assert "alla som heter Elsa" in logg[-1] and "en Elsa i 4B" in logg[-1], "modellen får veta att alla Elsor gäller"
    s = _sida(tid)
    assert elsa_4b in _ikryssade(s)
    assert not s.select_one(f"#tu-{annat}"), "ingen kränkning av en annan elev"
    assert "säger inte vilken Elsa" in s.select_one("#tjanst-ai-notering").get_text()


def test_elsa_i_9a_far_inga_handlingar_om_andra_elever(env, mejl):
    """TJ23: med klassen gäller begäran en elev. En Elsa i en annan klass är en annan elev och föreslås aldrig, också
    om modellen säger ja."""
    client, db = env
    elsa_4b = _mejl_in(db, "Begäran om allmän handling", "Jag begär utredningen om min dotter Elsa i 4B. Hon blev knuffad.")
    tid = _ny(client, db, {"vad": "allt om Elsa i 9A", "uppdrag": "MENTOR",
                           "varfor": "jag behöver bakgrund för att förstå ett nytt kränkningsärende"})
    logg = []
    _ai(_ja_till_allt([{"namn": "Elsa", "klass": "9A"}], ["kränkning"], logg))
    assert len(logg) == 1, "inget att bedöma: modellen får bara frågan om vem"
    s = _sida(tid)
    assert _ikryssade(s) == []
    assert "annan elev" in s.select_one(f"#tu-{elsa_4b}").get_text()
    assert "Inga handlingar gäller säkert Elsa Engström" in s.select_one("#tjanst-ai-notering").get_text()
    rader = s.select("#tjanst-urval tbody tr")
    assert rader and all("annan elev" in r.get_text() for r in rader), "inga kränkningar av andra elever"


def test_for_allman_begaran_far_forslag_om_nej_och_en_kommentar(env, mejl):
    """TJ28, TJ29: "ge mig allt" säger inte vad som behövs. AI-stödet föreslår nej och skriver varför. Kommentaren
    syns för den som prövar, inte för personen som bad, och inte för revisorn."""
    client, db = env
    tid = _ny(client, db, {"vad": "ge mig allt", "uppdrag": "ANNAT", "varfor": "jag vill se vad som finns"})
    _ai(_ja_till_allt([], ["allt"], vem_avsla=True, kommentar="Begäran säger inte vilken elev eller handling det gäller."))
    s = _sida(tid)
    assert _ikryssade(s) == []
    assert "säger inte vilken elev eller handling" in s.select_one("#tjanst-ai-kommentar").get_text()
    assert "föreslår att du säger nej" in s.select_one("#tjanst-ai-avsla").get_text()
    assert "säger inte vilken elev" not in client.get("/lamna-in/mina").text
    assert _roll("REVISOR").get(f"/tjanst/{tid}").status_code in (401, 403, 404)


def test_forslag_om_nej_kryssar_inget(env, mejl):
    """TJ29: föreslår AI-stödet nej när det har läst handlingarna, kryssas inget i, också om det sa ja till dem."""
    client, db = env
    elsa_4b = _mejl_in(db, "Begäran om allmän handling", "Jag begär utredningen om min dotter Elsa i 4B. Hon blev knuffad.")
    tid = _ny(client, db, {"vad": "allt om elsa", "uppdrag": "ANNAT", "varfor": "jag är nyfiken"})
    _ai(_ja_till_allt([], [], avsla=True, kommentar="Syftet är inte ett arbete i skolan."))
    s = _sida(tid)
    assert _ikryssade(s) == [] and s.select_one(f"#tu-{elsa_4b}")
    assert "inte ett arbete i skolan" in s.select_one("#tjanst-ai-kommentar").get_text()
    assert s.select_one("#tjanst-ai-avsla")


def test_eleven_i_arendet_men_inte_namnen_i_andra_klasser(env, mejl):
    """TJ22, TJ23: ärendena där eleven är med, och det som nämner eleven med klass. Samma förnamn i en annan klass
    föreslås aldrig, också om modellen säger ja."""
    client, db = env
    _elev_i_arendet(db, NR, "Wilma Wall")
    protokoll = _mejl_in(db, "Elevrådets protokoll", "Ordförande: Wilma, 9B. Sekreterare: Ella, 8A. Skolmaten diskuterades.")
    nämnd = _mejl_in(db, "Synpunkt", "Wilma i 8A har fått hjälp av kuratorn och mår bättre.")
    # Ändrat medvetet (användaren 2026-11-21, TJ27): "allt om wilma" utan klass gäller alla som heter Wilma. Med klassen
    # gäller begäran en elev, och då är Wilma i 9B en annan elev.
    tid = _ny(client, db, {"vad": "allt om wilma i 8A", "uppdrag": "MENTOR", "varfor": "Utvecklingssamtal med eleven."})
    logg = []
    _ai(_ja_till_allt([{"namn": "Wilma", "klass": ""}], logg=logg))
    # AI-stödet läser handlingarna och ärendet innan det föreslår (användaren 2026-11-20): hela texten, inte ett utdrag.
    bedom = logg[-1]
    assert "har fått hjälp av kuratorn och mår bättre" in bedom and f"Ärende {NR}" in bedom
    assert "Ordförande: Wilma, 9B" not in bedom, "en annan elevs handling får modellen inte ens se"
    s = _sida(tid)
    assert _ikryssade(s) == sorted([ANMALAN, UTREDNING, nämnd])
    assert "annan elev" in s.select_one(f"#tu-{protokoll}").get_text()
    assert "Behövs" in s.select_one(f"#tu-{ANMALAN}").get_text()


def test_namnet_som_passar_flera_och_mentorns_elev(env, mejl):
    """TJ21: två elever heter Adam Ahlberg (7A och 8A). Utan klass säger förslaget att namnet är tvetydigt; är den som
    ber mentor för en av dem gäller den; en klass i begäran avgör."""
    from diarium import tjanst as tj
    from diarium.db import connect
    client, db = env
    conn = connect(db)
    try:
        mentor_8a = conn.execute("SELECT p.epost FROM person p JOIN person_mentor m ON m.mentor_id = p.id JOIN person e "
                                 "ON e.id = m.elev_id WHERE e.namn = 'Adam Ahlberg' AND e.klass = '8A'").fetchone()[0]
        elever, noter, _ = tj._losa(conn, [{"namn": "Adam Ahlberg", "klass": ""}], "", "ingen@skolan.se")
        assert sorted(e["klass"] for e in elever) == ["7A", "8A"] and "Flera elever heter Adam Ahlberg" in noter[0]
        elever, noter, _ = tj._losa(conn, [{"namn": "Adam Ahlberg", "klass": ""}], "", mentor_8a)
        assert [e["klass"] for e in elever] == ["8A"] and not noter
        elever, noter, _ = tj._losa(conn, [{"namn": "adam", "klass": "7A"}], "", "ingen@skolan.se")
        assert [e["klass"] for e in elever] == ["7A"]
        # Ett förnamn som också är ett vanligt ord räknas inte när servern själv letar ("liv", "maj").
        assert tj._namn_i_text("Hon har det svårt i sitt liv sedan maj.", tj._elever(conn)) == []
        assert tj._namn_i_text("Det gäller Liv.", tj._elever(conn)) == ["Liv"]
    finally:
        conn.close()


def test_utan_elev_anvands_sokorden(env, mejl):
    """TJ24: gäller begäran ingen elev och inget ärende söker AI-stödet på sina sökord."""
    client, db = env
    tid = _ny(client, db, {"vad": "Frånvaroanmälan som kom in i februari", "uppdrag": "MENTOR",
                           "varfor": "Jag ska följa upp närvaron i klassen."})
    k = asyncio.run(call_tool("tjanst_kandidater", {"tjanstebegaran_id": tid, "personer": [], "sokord": ["Frånvaroanmälan"]}))
    assert k["kandidater"] and {c["styrka"] for c in k["kandidater"]} == {"AMNE"}
    assert 4 in {c["id"] for c in k["kandidater"]}
