"""Genomgången 2026-12-05 (docs/plan/2026-12-05_genomgang_fel.md), användbarhet för elevhälsan, huvudmannen och
revisorn: G41–G47.

Allt via HTTP (AGENTS.md T1), med fel roll (T3), avgränsat till sin del av sidan (T4). AI-stödet och e-posten är falska.
"""
import json
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import DELTAGARE_VAG, cid, env, logga_in, rader  # noqa: E402,F401


def _sida(client, url):
    r = client.get(url)
    assert r.status_code == 200, r.text[:300]
    return BeautifulSoup(r.text, "html.parser")


def _elevarende(client, typ, rubrik, deltagare):
    r = client.post("/api/arenden", headers=cid(client), data={"typ": typ, "rubrik": rubrik})
    assert r.status_code == 200, r.text[:300]
    aid = r.json()["id"]
    for roll, namn in deltagare:
        r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": roll, "namn": namn, "enhet": "7A"}, headers=cid(client))
        assert r.status_code == 200, r.text[:300]
    return aid


def _del_val(s, namn):
    """Valen i rutan "Vad hade <namn> för del i det som hände?" (tom lista: ingen ruta)."""
    sel = s.find("select", attrs={"aria-label": f"Vad hade {namn} för del i det som hände?"})
    return [o.get_text(strip=True) for o in sel.find_all("option")] if sel else []


def test_g41_ingen_del_finns_kvar_och_franvaro_har_inga_kranknings_delar(env):
    """G41: personalen kunde inte få tillbaka "Ingen del" efter "Såg det eller var med", och en elev i ett
    frånvaroärende erbjöds "Utsatte någon"."""
    client, db = env
    logga_in(client, "EHT")
    aid = _elevarende(client, "KRANKNING", "Kränkande behandling, åk 7",
                      [("ELEV", "Vera Vaskadotter"), ("PERSONAL", "Ola Lärarsson")])
    did = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ? AND roll = 'PERSONAL'", (aid,))
    vag = f"/api/eht/arenden/{aid}/deltagare/{did}/del"
    assert client.post(vag, headers=cid(client), data={"del_roll": "ANNAN"}).status_code == 204
    s = _sida(client, f"/eht/arenden/{aid}")
    assert _del_val(s, "Ola Lärarsson") == ["Ingen del", "Utsatte en elev", "Såg det eller var med"]
    assert client.post(vag, headers=cid(client), data={"del_roll": ""}).status_code == 204
    s = _sida(client, f"/eht/arenden/{aid}")
    sel = s.find("select", attrs={"aria-label": "Vad hade Ola Lärarsson för del i det som hände?"})
    assert sel.find("option", selected=True).get_text(strip=True) == "Ingen del"
    assert client.post(vag, headers=cid(client), data={"del_roll": "UTSATT"}).status_code == 400, "personal är inte utsatt"

    fid = _elevarende(client, "FRANVARO", "Frånvaro, åk 8", [("ELEV", "Selma Sjöberg")])
    s = _sida(client, f"/eht/arenden/{fid}")
    assert _del_val(s, "Selma Sjöberg") == []
    deltagare = s.find(id="eht-deltagare").get_text(" ", strip=True)
    assert "Utsatte någon" not in deltagare and "Den det gäller" in deltagare
    eid = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ?", (fid,))
    r = client.post(f"/api/eht/arenden/{fid}/deltagare/{eid}/del", headers=cid(client), data={"del_roll": "UTOVARE"})
    assert r.status_code == 400


def test_g42_en_atgard_star_en_gang_i_vantar_pa_dig(env):
    """G42: varje åtgärd stod två gånger i rad i Väntar på dig: "Åtgärd: Samtal … (ansvarig: …)" och samma text utan
    "Åtgärd:". Nu en rad, med märket Åtgärd."""
    from test_eht_formular import nytt_krankningsarende, stegen_fore_gjorda, uppgift
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    stegen_fore_gjorda(db, aid, "ATGARDER")
    uid = uppgift(db, aid, "ATGARDER")
    eva = rader(db, "SELECT namn FROM anvandare WHERE roll = 'EHT' AND aktiv = 1 ORDER BY id LIMIT 1")
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", headers=cid(client), data={
        "atgarder-0-atgard": "Egen åtgärd", "atgarder-0-egen": "Uppföljningssamtal med eleven",
        "atgarder-0-vem": eva, "atgarder-0-senast": "2027-01-10"})
    assert r.status_code == 200, r.text[:300]
    rad = next(li for li in _sida(client, "/eht").find(id="vantar").select("li.vantar-uppgift")
               if "Uppföljningssamtal med eleven" in li.get_text())
    assert rad.get_text(" ", strip=True).count("Uppföljningssamtal med eleven") == 1
    assert rad.select_one(".sort-markering").get_text(strip=True) == "Åtgärd"


def _franvaro_utred(client, db):
    logga_in(client, "EHT")
    r = client.post("/api/arenden", data={"rubrik": "Frånvaro – åk 4B", "typ": "FRANVARO"}, headers=cid(client))
    aid = r.json()["id"]
    return aid, rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'UTRED_FRANVARO'", (aid,))


def _andra_flik(client):
    """En andra flik i samma webbläsare: samma inloggning, medan den första väntar på AI-stödet."""
    from fastapi.testclient import TestClient
    from diarium.api import app
    flik = TestClient(app)
    flik.cookies = client.cookies
    return flik


def test_g43_det_jag_skrev_syns_medan_ai_stodet_arbetar(env, monkeypatch):
    """G43 (eva-U3): efter "Fyll i med AI-stödet" och en omladdning var det jag hade skrivit borta tills AI-stödet var
    klart. Nu står det kvar, med beskedet att ett förslag tas fram."""
    from diarium import agent
    client, db = env
    aid, uid = _franvaro_utred(client, db)
    under = {}

    async def ask_llm(prompt, system, schema, tank=False):
        r = _andra_flik(client).get(f"/eht/arenden/{aid}/uppgifter/{uid}")
        under["sida"] = BeautifulSoup(r.text, "html.parser")
        return {"omfattning": "Över 20 procent", "orsaker": ["Hälsa"]}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai", headers=cid(client),
                    data={"plan": "Mentorn ringer hem varje fredag."})
    assert r.status_code == 204, r.text
    s = under["sida"]
    assert "Ett förslag håller på att tas fram" in s.find(id="ai-pagar").get_text()
    assert s.find("textarea", attrs={"name": "plan"}).get_text() == "Mentorn ringer hem varje fredag."
    assert "Mentorn ringer hem varje fredag." in _sida(client, f"/eht/arenden/{aid}/uppgifter/{uid}").find(
        "textarea", attrs={"name": "plan"}).get_text()


def test_g43_ai_stodet_sager_inte_att_det_fyllde_i_det_jag_sparade(env, monkeypatch):
    """G43 (eva-U6): jag sparade utkastet medan AI-stödet arbetade. AI-stödet skriver då inget, och sa ändå "Klart! Jag
    har fyllt i ett förslag". Nu säger knappens svar och Fråga AI som det är."""
    from diarium import agent
    client, db = env
    aid, uid = _franvaro_utred(client, db)

    async def ask_llm(prompt, system, schema, tank=False):
        flik = _andra_flik(client)
        r = flik.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", headers=cid(client),
                      data={"utkast": "1", "plan": "Min egen plan.", "omfattning": "Under 10 procent"})
        assert r.status_code == 204, r.text
        return {"omfattning": "Över 20 procent", "orsaker": ["Hälsa"]}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}/ai", headers=cid(client), data={})
    assert r.status_code == 409 and "AI-stödet ändrade inget" in r.json()["detail"]
    s = _sida(client, f"/eht/arenden/{aid}/uppgifter/{uid}")
    assert s.find("textarea", attrs={"name": "plan"}).get_text() == "Min egen plan."
    jobb = client.get(f"/api/ai/aktivitet?bevaka=eht-u:{aid}:{uid}").json()["jobb"]
    assert jobb and "så det ändrades inte" in jobb[0]["text"] and "fyllt i" not in jobb[0]["text"]


def test_g44_kvitto_efter_jag_tar_arendet_och_spara_utkast(env):
    """G44 (eva-U5): kvittot finns på svaret och i kakan som visar det efter omladdningen (app.js). I genomgången
    syntes det inte; Fråga AI öppnades då av sig själv över det (rättat i fix-visual). Kontrollerat på demon 2026-12-06."""
    from urllib.parse import unquote
    from test_eht_formular import nytt_krankningsarende
    client, db = env
    logga_in(client, "EHT")
    kr = nytt_krankningsarende(client)
    r = client.post(f"/api/eht/arenden/{kr}/ta", headers=cid(client))
    assert r.status_code == 200, r.text
    assert unquote(client.cookies.get("klart", "")) == "Klart. Du ansvarar nu för ärendet och har fått dess uppgifter."
    aid, uid = _franvaro_utred(client, db)
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", headers=cid(client), data={"utkast": "1", "plan": "Ring hem."})
    assert r.status_code == 204, r.text
    assert unquote(r.headers["X-Klart"]) == "Klart. Det är sparat i ärendet."


# --- G45 (huvudmannens sidor) ----------------------------------------------------------------------------------------
def test_g45_visa_namnet_byter_ut_formularet(env, klagomal_ai):
    """hugo-U1: efter "Visa namnet" stod formuläret kvar under namnet, och ett andra klick loggade en visning till."""
    from test_genomgang_huvudman import _personal_med_del
    from test_huvudman_ansvar import anmalt_arende, html
    client, db = env
    aid, rid = anmalt_arende(client, db)
    _personal_med_del(client, db, aid)
    logga_in(client, "HUVUDMAN")
    s = html(client, f"/huvudman/{rid}")
    form = s.select_one("#personal-namn > form#visa-personal")
    assert form and form["hx-target"] == "#personal-namn", "svaret byter ut formuläret, inte läggs under det"
    r = client.post(f"/api/huvudman/{rid}/visa-personal", data={"skal": "Styrelsen är arbetsgivare."}, headers=cid(client))
    assert r.status_code == 200 and "personal-lista" in r.text and "<form" not in r.text


def test_g45_att_gora_sager_att_svaret_kontrolleras(env, klagomal_ai, monkeypatch):
    """hugo-U8: Att göra sa "läs svaret och skriv din bedömning" medan sidan bara visade "Texten kontrolleras innan den
    visas." och inget formulär. Nu säger båda att AI-stödet tar bort namnen först, och hur länge det brukar ta."""
    from diarium import huvudman_ansvar
    from test_genomgang_huvudman import _rektorn_svarar
    from test_huvudman_ansvar import anmalt_arende, begar, html
    client, db = env
    aid, rid = anmalt_arende(client, db)
    logga_in(client, "HUVUDMAN")
    assert begar(client, rid).status_code == 200
    riktig = huvudman_ansvar.anonymisera

    async def svarar_inte(conn, sid, llm=None):
        return False
    monkeypatch.setattr(huvudman_ansvar, "anonymisera", svarar_inte)
    _rektorn_svarar(client, db, aid, "Rektorn har pratat med eleverna.")
    logga_in(client, "HUVUDMAN")
    att = html(client, "/huvudman").find(id="att-gora").get_text(" ", strip=True)
    assert "tar bort namnen ur svaret" in att and "läs svaret" not in att, att
    upp = html(client, f"/huvudman/{rid}").select_one("#uppfoljning")
    assert "Det tar oftast några minuter" in upp.get_text() and not upp.select_one("form#huvudman-bedomning")
    monkeypatch.setattr(huvudman_ansvar, "anonymisera", riktig)
    html(client, f"/huvudman/{rid}")  # sidan ber AI-stödet ta bort namnen igen
    att = html(client, "/huvudman").find(id="att-gora").get_text(" ", strip=True)
    assert "läs svaret och skriv din bedömning" in att, att


# --- G46 (styrelsens uppföljning) ------------------------------------------------------------------------------------
def _larm_och_anmalan(client, db):
    """Ett ärende som elevhälsan larmade om vid registreringen och som rektorn sedan anmälde: två sidor för styrelsen."""
    from test_eht import byt
    from test_eht_formular import INFORMERA, skicka, uppgift
    byt(client, "EHT")
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7",
                                          "allvar": "Upprepad kränkning", "larm": "Annat allvarligt"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": "Vera Vaskadotter", "enhet": "7A"},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    byt(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", headers=cid(client)).status_code == 200
    rid = rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ? AND sort = 'KRANKNING'", (aid,))
    larm = rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ? AND sort = 'LARM'", (aid,))
    assert rid and larm
    return aid, rid, larm


def test_g46_larmet_och_anmalan_har_en_uppfoljning(env, klagomal_ai):
    """hugo-U2: begäran från larmets sida syntes inte på anmälans sida, som erbjöd formuläret igen."""
    from test_huvudman_ansvar import begar, html
    client, db = env
    aid, rid, larm = _larm_och_anmalan(client, db)
    logga_in(client, "HUVUDMAN")
    assert begar(client, larm, text="Hur går utredningen?").status_code == 200
    upp = html(client, f"/huvudman/{rid}").select_one("#uppfoljning")
    assert "Hur går utredningen?" in upp.get_text() and "Väntar på rektorns svar" in upp.get_text()
    assert not upp.select_one("form#huvudman-begaran"), "en begäran åt gången, också från den andra sidan"
    r = begar(client, rid)
    assert r.status_code == 409 and "inte svarat" in r.json()["detail"]
    from test_genomgang_huvudman import _rektorn_svarar
    _rektorn_svarar(client, db, aid, "Rektorn har pratat med eleverna.")
    logga_in(client, "HUVUDMAN")
    html(client, f"/huvudman/{rid}")
    att = html(client, "/huvudman").find(id="att-gora").get_text(" ", strip=True)
    assert att.count("läs svaret och skriv din bedömning") == 1, att
    from test_huvudman_ansvar import bedom
    assert bedom(client, rid, bedomning="RACKER", beslutsform="DELEGATION").status_code == 200
    larm_sida = html(client, f"/huvudman/{larm}").select_one("#uppfoljning")
    assert larm_sida.select_one("#uppfoljning-klar") and not larm_sida.select_one("form#huvudman-bedomning")


def test_g46_begaran_efter_racker_och_i_avslutat_arende(env, klagomal_ai):
    """hugo-U3, U4: efter Räcker, och i ett avslutat ärende, gick det inte att begära en redovisning. Nu går det, utan
    att ärendet öppnas, och rektorn kan svara."""
    from test_genomgang_huvudman import _rektorn_svarar
    from test_huvudman_ansvar import begar, bedom, html
    client, db = env
    aid, rid = anmalt_arende_avslutat(client, db)
    logga_in(client, "HUVUDMAN")
    assert bedom(client, rid, bedomning="RACKER", beslutsform="DELEGATION").status_code == 200
    s = html(client, f"/huvudman/{rid}")
    assert s.select_one("#uppfoljning-klar") and s.select_one("form#huvudman-begaran"), "formuläret står kvar efter Räcker"
    r = begar(client, rid, text="Varför kom redovisningen fem veckor sent?")
    assert r.status_code == 200, r.text[:300]
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "AVSLUTAD", "ärendet öppnas inte"
    # Rektorn ser uppgiften i Väntar på dig och kan svara i det avslutade ärendet.
    logga_in(client, "BESLUTSFATTARE")
    vantar = html(client, "/").find(id="att-gora").get_text(" ", strip=True)
    assert "Svara huvudman" in vantar, vantar
    from test_eht_formular import uppgift
    uid = uppgift(db, aid, "SVAR_HUVUDMAN")
    sida = html(client, f"/eht/arenden/{aid}/uppgifter/{uid}")
    assert sida.select_one(f'form[hx-post="/api/eht/arenden/{aid}/uppgifter/{uid}"] textarea[name="svar"]'), "rektorn kan svara"
    _rektorn_svarar(client, db, aid, "Personalen var sjuk. Vi har en ny rutin.")
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "AVSLUTAD"
    logga_in(client, "HUVUDMAN")
    html(client, f"/huvudman/{rid}")
    upp = html(client, f"/huvudman/{rid}").select_one("#uppfoljning").get_text(" ", strip=True)
    assert "Personalen var sjuk" in upp, upp
    # Andra steg i det avslutade ärendet går fortfarande inte att spara.
    logga_in(client, "EHT")
    annan = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall <> 'SVAR_HUVUDMAN' ORDER BY id LIMIT 1", (aid,))
    r = client.post(f"/api/eht/arenden/{aid}/uppgifter/{annan}", data={"utkast": "1"}, headers=cid(client))
    assert r.status_code == 409


def anmalt_arende_avslutat(client, db):
    from test_huvudman_ansvar import anmalt_arende
    aid, rid = anmalt_arende(client, db)
    c = sqlite3.connect(db)
    with c:  # stegen i utredningen är gjorda (de prövas i test_eht_formular), som i test_huvudman_ansvar
        c.execute("UPDATE arende_uppgift SET klar_at = '2026-10-21T08:00:00' WHERE arende_id = ? AND klar_at IS NULL", (aid,))
    c.close()
    logga_in(client, "BESLUTSFATTARE")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Utrett och åtgärdat, uppföljt."}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    return aid, rid


def test_g46_vantar_pa_rektorns_svar_pa_startsidan(env, klagomal_ai):
    """hugo-U6: styrelsen såg inte sina obesvarade begäran på startsidan."""
    from test_huvudman_ansvar import SENAST, begar, html
    client, db = env
    aid, rid = _larm_och_anmalan(client, db)[:2]
    logga_in(client, "HUVUDMAN")
    assert not html(client, "/huvudman").find(id="vantar-rektorn")
    assert begar(client, rid).status_code == 200
    v = html(client, "/huvudman").find(id="vantar-rektorn")
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    assert v and nr in v.get_text() and v.select_one(f'a[href="/huvudman/{rid}#uppfoljning"]')
    assert len(v.select("li")) == 1, "en rad per begäran, inte per sida"
    assert "svar senast" in v.get_text() and "Vaskadotter" not in v.get_text()


def _bedom(client, s, val="OK"):
    form = s.select_one("form.granskning-checklista")
    falt = {i["name"]: i.get("value", "") for i in form.select("input[type=hidden]")}
    r = client.post("/granskning/spara", data={**falt, "check_1": val}, headers=cid(client), follow_redirects=False)
    assert r.status_code == 303, r.text[:200]


def test_g47_granskning_oppnar_det_senaste_ofardiga_stickprovet(env):
    """G47 (rut-sam-U4): varje besök på Granskning drog ett nytt stickprov med ett nytt seed. Ett avbrutet stickprov
    var borta om man inte hade sparat adressen. Nu öppnar menyn det senaste stickprovet som inte är färdigt."""
    client, db = env
    logga_in(client, "REVISOR")
    s = _sida(client, "/granskning?fran=2020-01-01&till=2030-12-31&antal=2")
    seed = s.select_one(".resultathuvud strong").get_text(strip=True)
    _bedom(client, s)

    s = _sida(client, "/granskning")
    assert s.select_one(".resultathuvud strong").get_text(strip=True) == seed
    assert "Du fortsätter" in s.find(id="fortsatter").get_text()
    assert "Handling 2 av 2" in s.select_one("section.granskning-item").get_text(" ", strip=True)
    dra = s.select_one("form[action='/granskning']")
    assert dra.select_one("button").get_text(strip=True) == "Dra ett nytt stickprov"
    assert dra.select_one("input[name=seed]").get("value", "") == "", "tomt seed: ett nytt stickprov"

    _bedom(client, s)
    s = _sida(client, "/granskning")
    assert not s.find(id="fortsatter"), "ett färdigt stickprov öppnas inte igen"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'STICKPROV_DRA'") == 2

    # Med ett seed i formuläret görs samma stickprov om.
    s = _sida(client, f"/granskning?fran=2020-01-01&till=2030-12-31&antal=2&seed={seed}")
    assert s.select_one(".resultathuvud strong").get_text(strip=True) == seed

    # Ett annat konto fortsätter inte revisorns stickprov (T3).
    logga_in(client, "ADMIN")
    assert client.get("/granskning").status_code == 403


def test_g47_revisorns_texter_och_nummer_stammer(env):
    """G47 (rut-sam-U1, U2, U5): Idag talade om Bläddra, som inte finns i revisorns meny; "Du ser inte handlingarnas
    innehåll" stämde inte (med ett skäl som loggas öppnar revisorn filen); Granskning visade numret 2026-00033 när Sök
    och handlingens sida visar 2026-0000-00033."""
    client, db = env
    logga_in(client, "REVISOR")
    s = _sida(client, "/")
    text = s.find(id="innehall").get_text(" ", strip=True)
    assert "Bläddra" not in text
    assert "Du ser inte handlingarnas innehåll" not in text
    assert "skäl" in s.find(id="revisor-om").get_text() and "loggas" in s.find(id="revisor-om").get_text()

    s = _sida(client, "/granskning?fran=2020-01-01&till=2030-12-31&antal=3&seed=7")
    lank = s.select_one("section.granskning-item h3 a")
    hid = lank["href"].split("/handlingar/")[1].split("?")[0]
    rubrik = _sida(client, f"/handlingar/{hid}").find("h1").get_text(" ", strip=True)
    assert rubrik == f"Handling {lank.get_text(strip=True)}"
    for a in s.select("td.s-namn a"):
        assert a.get_text(strip=True).count("-") == 2, a.get_text()
    _bedom(client, s)
    rapport = client.get("/granskning/export?seed=7").text.lstrip("\ufeff")
    assert rapport.splitlines()[1].split(";")[0] == lank.get_text(strip=True), "samma nummer i granskningsrapporten"
