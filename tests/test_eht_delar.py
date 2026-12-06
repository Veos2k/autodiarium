"""Elevernas del i det som hände (användaren 2026-11-02, ärende 2026-0021).

Anmälaren valde två elever i 8A som knuffade en elev i 7A. Diariet visste inte vilka som var utsatta: varje vald elev
fick ett eget ärende som om hen var den utsatta, och "Vilka är inblandade?" visade en ensam kryssruta. Nu:

- Anmälaren väljer bara personerna, inte deras del (användaren 2026-11-02, samma kväll: "ytterligare information som
  kommer att göra det svårare ... att anmäla. Ta bort alternativen och lös det på något annat sätt som är automatiserat.
  annars räcker det med att personerna finns med i ärendet utan att det står vad de gör").
- Flera elever står först med i samma ärende, utan del (MED). AI-stödet sätter delen när det sorterar anmälan.
- Bara en utsatt elev får ett eget ärende. Bråkade två elever är båda utsatta ("om två bråkar kommer båda att anse sig
  utsatta") och får var sitt ärende i samma händelse.
- "Vilka är inblandade?" visar alla i händelsen, med delen när den är känd. Delen ändras under Deltagare.

Allt via HTTP (AGENTS.md T1), med fel roll (T3), avgränsat till sin del av sidan (T4). AI-stödet och e-posten är falska.
"""
import os
import re
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401
from test_eht_anmal import ANMALAN, falsk_ai  # noqa: E402
from anmal_hjalp import bekrafta_lank, falsk_post  # noqa: E402

KNUFF = {**ANMALAN, "allvar": "ALLVARLIG",
         "vad": "Två elever knuffade en elev i 7A mot ett skåp och kallade henne fula ord på rasten."}


@pytest.fixture(autouse=True)
def mejl(monkeypatch):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    return falsk_post(monkeypatch)


def ai_med_delar(monkeypatch, delar=None, prompter=None, **kw):
    """falsk_ai, och delen för varje person som anmälaren valde: delar = {namn: UTSATT/UTOVARE/ANNAN/OKANT}. Namnen
    och deltagarnas id står i prompten ("- id 12: Namn (elev, 8A)"). delar=None: AI-stödet svarar inte."""
    from diarium import agent
    falsk_ai(monkeypatch, **kw)
    fore = agent.ask_llm

    async def ask_llm(prompt, system, schema, tank=False):
        if delar is None:
            raise TimeoutError("AI-stödet svarar inte")
        svar = await fore(prompt, system, schema, tank)
        if "delar" in schema["properties"]:
            if prompter is not None:
                prompter.append(prompt)
            svar["delar"] = [{"id": int(i), "del": delar.get(n.strip(), "OKANT")}
                             for i, n in re.findall(r"^- id (\d+): ([^(]+)\(", prompt, re.M)]
        return svar
    monkeypatch.setattr(agent, "ask_llm", ask_llm)


def _forsta(client, data):
    """Porten och formuläret. Ändrat medvetet (2026-11-19, P5 i docs/plan/2026-11-19_porten.md): porten har bekräftat
    adressen, så sidan där anmälaren väljer personerna kommer direkt, inte i ett mejl."""
    r, lank = bekrafta_lank(client, data)
    assert lank, r.text[:300]
    return lank[1]


def _tva_elever(db):
    return [tuple(r) for r in sqlite3.connect(db).execute(
        "SELECT id, namn FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND namn NOT LIKE 'Vera%' ORDER BY id LIMIT 2")]


def _handelse(db, aid):
    return sqlite3.connect(db).execute(
        "SELECT d.arende_id, d.person_id, d.del_roll FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id "
        "WHERE COALESCE(a.handelse_id, a.id) = (SELECT COALESCE(handelse_id, id) FROM arende WHERE id = ?) "
        "AND d.roll = 'ELEV' ORDER BY d.id", (aid,)).fetchall()


def _skicka(client, db, mejl, data, valda):
    lank = _forsta(client, data)
    r = client.post(lank, data={**data, "person_id": [str(i) for i in valda]})
    assert r.status_code == 200, r.text[:300]
    nr = BeautifulSoup(r.text, "html.parser").find(id="anmal-nr").get_text()
    return rader(db, "SELECT id FROM arende WHERE arende_nr = ?", (nr,))


def test_anmalaren_valjer_bara_personerna(env, mejl, monkeypatch):
    """Inget val av del. AI-stödet svarar inte: eleverna står med i samma ärende, utan del."""
    client, db = env
    ai_med_delar(monkeypatch, None)
    (a, _), (b, _) = _tva_elever(db)
    s = BeautifulSoup(client.get(_forsta(client, KNUFF)).text, "html.parser")
    val = s.find(id="anmal-valda").find_parent(class_="anmal-personval")
    assert val and not s.select("input[type=radio][name^=del-]") and not s.select(".del-val, template#del-mall")
    assert "har för del" not in val.get_text()
    aid = _skicka(client, db, mejl, KNUFF, [a, b])
    assert _handelse(db, aid) == [(aid, a, "MED"), (aid, b, "MED")], "ett ärende, ingen del"
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    delt = s.find(id="eht-deltagare")
    assert not delt.select(".del-bricka")
    elever = [tr for tr in delt.select("tbody tr") if tr.find(attrs={"data-etikett": "Roll"}).get_text().strip().startswith("Elev")]
    assert [tr.select_one("option[selected]").get_text() for tr in elever] == ["Inte känd än", "Inte känd än"]
    assert not s.find(id="ingen-elev"), "eleverna står med i ärendet"
    kort = BeautifulSoup(client.get("/eht").text, "html.parser").find(id=f"kort-{aid}")
    assert len(kort.select(".elev-chip")) == 2, "båda eleverna syns på kortet"


def test_ai_stodet_satter_delen(env, mejl, monkeypatch):
    """Eleverna utsatte någon som inte finns i registret: ett ärende, båda med sin del, ingen elev som är utsatt."""
    client, db = env
    (a, na), (b, nb) = _tva_elever(db)
    prompter = []
    ai_med_delar(monkeypatch, {na: "UTOVARE", nb: "UTOVARE"}, prompter)
    aid = _skicka(client, db, mejl, KNUFF, [a, b])
    assert "var och en UTSATT" in prompter[0] and na in prompter[0], "prompten tar upp bråk och personerna"
    assert _handelse(db, aid) == [(aid, a, "UTOVARE"), (aid, b, "UTOVARE")]
    assert rader(db, "SELECT COUNT(*) FROM arende WHERE handelse_id = ?", (aid,)) == 0
    assert not re.search(r", \d", rader(db, "SELECT rubrik FROM arende WHERE id = ?", (aid,))), \
        "rubriken får inte de andra elevernas klass"
    assert rader(db, "SELECT aktor_typ FROM audit_logg WHERE tabell = 'arende_deltagare' AND atgard = 'UPDATE' "
                     "ORDER BY id DESC LIMIT 1") == "AI"
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    assert "Den utsatta eleven är inte med i ärendet än" in s.find(id="ingen-elev").get_text()
    assert not s.find(id="dela"), "inga elever att dela upp"
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,))
    inbl = BeautifulSoup(client.get(f"/eht/arenden/{aid}/uppgifter/{uid}").text, "html.parser").find(id="inblandade-inblandade")
    assert not inbl.select("input[type=checkbox]")
    assert [x.get_text() for x in inbl.select(".del-bricka")] == ["Utsatte någon", "Utsatte någon"]
    assert inbl.find("a", href=f"/eht/arenden/{aid}#deltagare") and inbl.select_one(".inblandade-varning")


def test_tva_som_brakar_far_var_sitt_arende(env, mejl, monkeypatch):
    """Användaren 2026-11-02: "om två bråkar kommer båda att anse sig utsatta". Båda är utsatta: två ärenden."""
    client, db = env
    (a, na), (b, nb) = _tva_elever(db)
    ai_med_delar(monkeypatch, {na: "UTSATT", nb: "UTSATT"})
    aid = _skicka(client, db, mejl, {**KNUFF, "vad": "Två elever bråkade och slog varandra på rasten."}, [a, b])
    h = _handelse(db, aid)
    assert h[0] == (aid, a, "UTSATT") and h[1][1:] == (b, "UTSATT") and h[1][0] != aid
    assert rader(db, "SELECT handelse_id FROM arende WHERE id = ?", (h[1][0],)) == aid


def test_den_utsatta_far_arendet_och_de_andra_star_med(env, mejl, monkeypatch):
    client, db = env
    (a, na), (b, nb) = _tva_elever(db)
    ai_med_delar(monkeypatch, {na: "UTSATT", nb: "UTOVARE"})
    aid = _skicka(client, db, mejl, KNUFF, [b, a])
    assert sorted(_handelse(db, aid)) == sorted([(aid, a, "UTSATT"), (aid, b, "UTOVARE")])
    # En elev till som var utsatt: ett eget ärende i samma händelse. En som såg det: i det här ärendet.
    c, d = [r[0] for r in sqlite3.connect(db).execute(
        "SELECT id FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND id NOT IN (?, ?) ORDER BY id LIMIT 2", (a, b))]
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    vag = f"/api/eht/arenden/{aid}/deltagare-person"
    assert client.post(vag, data={"person_id": c, "del_roll": "ANNAN"}, headers=cid(client)).status_code == 200
    r = client.post(vag, data={"person_id": d, "del_roll": "UTSATT"}, headers=cid(client))
    assert r.status_code == 200 and r.json()["arende_id"] != aid
    assert (aid, c, "ANNAN") in _handelse(db, aid) and (r.json()["arende_id"], d, "UTSATT") in _handelse(db, aid)
    assert client.post(vag, data={"person_id": c, "del_roll": "FEL"}, headers=cid(client)).status_code == 400
    # Den andra elevens ärende visar också alla inblandade i händelsen.
    eget = r.json()["arende_id"]
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (eget,))
    inbl = BeautifulSoup(client.get(f"/eht/arenden/{eget}/uppgifter/{uid}").text, "html.parser").find(id="inblandade-inblandade")
    # Ändrat medvetet (genomgång 2026-12-05, G7 i docs/plan/2026-12-05_genomgang_fel.md): delen gäller per ärende.
    # Eleverna från det andra ärendet står med i listan, men utan sin del där ("Utsatt" där är inte "Utsatt" här).
    assert sorted(x.get_text() for x in inbl.select(".inblandad-namn")) == sorted(
        rader(db, "SELECT namn FROM person WHERE id = ?", (p,)) for p in (a, b, c, d))
    assert [x.get_text() for x in inbl.select(".del-bricka")] == ["Utsatt"]


def test_delen_andras_pa_arendets_sida(env, mejl, monkeypatch):
    client, db = env
    (a, na), (b, nb) = _tva_elever(db)
    ai_med_delar(monkeypatch, {na: "UTSATT", nb: "UTSATT"})
    aid = _skicka(client, db, mejl, KNUFF, [a, b])
    eget = [x for x, _, _ in _handelse(db, aid) if x != aid][0]
    did = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ? AND person_id = ?", (eget, b))
    vag = f"/api/eht/arenden/{eget}/deltagare/{did}/del"
    logga_in(client, "REVISOR")
    assert client.post(vag, data={"del_roll": "UTOVARE"}, headers=cid(client)).status_code == 403, "fel roll"
    client.cookies.clear()
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{eget}").text, "html.parser")
    val = s.find(id="eht-deltagare").find("form", attrs={"hx-post": vag})
    assert val["hx-trigger"] == "change" and val.find("option", selected=True)["value"] == "UTSATT"
    assert client.post(vag, data={"del_roll": "UTOVARE"}, headers=cid(client)).status_code == 204
    assert rader(db, "SELECT del_roll FROM arende_deltagare WHERE id = ?", (did,)) == "UTOVARE"
    assert client.post(vag, data={"del_roll": "NAGOT"}, headers=cid(client)).status_code == 400
    assert client.post(vag, data={"del_roll": "MED"}, headers=cid(client)).status_code == 400, "MED sätts inte av en människa"
    assert client.post(f"/api/eht/arenden/{eget}/deltagare/999999/del", data={"del_roll": "ANNAN"},
                       headers=cid(client)).status_code == 404
    assert "UTOVARE" in str(rader(db, "SELECT efter FROM audit_logg WHERE tabell = 'arende_deltagare' AND atgard = 'UPDATE' "
                                     "AND rad_id = ? ORDER BY id DESC LIMIT 1", (str(did),))), "ändringen loggas"
