"""Genomgången 2026-12-05: användbarhet för elevhälsan, huvudmannen och revisorn (G41–G47). Allt via HTTP (T1, T3, T4)."""
import os
import sqlite3
import sys
from urllib.parse import unquote

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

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
        assert client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": roll, "namn": namn, "enhet": "7A"}, headers=cid(client)).status_code == 200
    return aid


def _del_val(s, namn):
    sel = s.find("select", attrs={"aria-label": f"Vad hade {namn} för del i det som hände?"})
    return [o.get_text(strip=True) for o in sel.find_all("option")] if sel else []


def _franvaro_utred(client, db):
    logga_in(client, "EHT")
    aid = client.post("/api/arenden", data={"rubrik": "Frånvaro – åk 4B", "typ": "FRANVARO"}, headers=cid(client)).json()["id"]
    return aid, rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'UTRED_FRANVARO'", (aid,))


def _andra_flik(client):
    from diarium.api import app
    flik = TestClient(app)
    flik.cookies = client.cookies
    return flik


def _larm_och_anmalan(client, db):
    from test_eht import byt
    from test_eht_formular import INFORMERA, skicka, uppgift
    byt(client, "EHT")
    aid = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7",
                                            "allvar": "Upprepad kränkning", "larm": "Annat allvarligt"}, headers=cid(client)).json()["id"]
    assert client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": "Vera Vaskadotter", "enhet": "7A"}, headers=cid(client)).status_code == 200
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    byt(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 200
    rid = rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ? AND sort = 'KRANKNING'", (aid,))
    larm = rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ? AND sort = 'LARM'", (aid,))
    assert rid and larm
    return aid, rid, larm


def anmalt_arende_avslutat(client, db):
    from test_huvudman_ansvar import anmalt_arende
    aid, rid = anmalt_arende(client, db)
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET klar_at = '2026-10-21T08:00:00' WHERE arende_id = ? AND klar_at IS NULL", (aid,))
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Utrett och åtgärdat, uppföljt."}, headers=cid(client)).status_code == 200
    return aid, rid


def _bedom(client, s, val="OK"):
    form = s.select_one("form.granskning-checklista")
    falt = {i["name"]: i.get("value", "") for i in form.select("input[type=hidden]")}
    assert client.post("/granskning/spara", data={**falt, "check_1": val}, headers=cid(client), follow_redirects=False).status_code == 303


def test_g41_g42_g44_del_atgard_och_kvitto(env):
    """G41 (Ingen del + frånvaro utan kränkningsdelar), G42 (åtgärd står en gång i Väntar på dig), G44 (kvitto-kaka & X-Klart)."""
    from test_eht_formular import nytt_krankningsarende, stegen_fore_gjorda, uppgift
    client, db = env
    logga_in(client, "EHT")

    # G41
    aid = _elevarende(client, "KRANKNING", "Kränkande behandling, åk 7", [("ELEV", "Vera Vaskadotter"), ("PERSONAL", "Ola Lärarsson")])
    did = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ? AND roll = 'PERSONAL'", (aid,))
    vag = f"/api/eht/arenden/{aid}/deltagare/{did}/del"
    assert client.post(vag, headers=cid(client), data={"del_roll": "ANNAN"}).status_code == 204
    assert _del_val(_sida(client, f"/eht/arenden/{aid}"), "Ola Lärarsson") == ["Ingen del", "Utsatte en elev", "Såg det eller var med"]
    assert client.post(vag, headers=cid(client), data={"del_roll": ""}).status_code == 204
    sel = _sida(client, f"/eht/arenden/{aid}").find("select", attrs={"aria-label": "Vad hade Ola Lärarsson för del i det som hände?"})
    assert sel.find("option", selected=True).get_text(strip=True) == "Ingen del"
    assert client.post(vag, headers=cid(client), data={"del_roll": "UTSATT"}).status_code == 400

    fid = _elevarende(client, "FRANVARO", "Frånvaro, åk 8", [("ELEV", "Selma Sjöberg")])
    s_f = _sida(client, f"/eht/arenden/{fid}")
    assert _del_val(s_f, "Selma Sjöberg") == [] and "Utsatte någon" not in s_f.find(id="eht-deltagare").get_text(" ", strip=True) and "Den det gäller" in s_f.find(id="eht-deltagare").get_text(" ", strip=True)
    eid = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ?", (fid,))
    assert client.post(f"/api/eht/arenden/{fid}/deltagare/{eid}/del", headers=cid(client), data={"del_roll": "UTOVARE"}).status_code == 400

    # G42 + G44: ta ärende (kvitto-kaka), åtgärd en gång i #vantar, spara utkast (X-Klart).
    kr = nytt_krankningsarende(client)
    assert client.post(f"/api/eht/arenden/{kr}/ta", headers=cid(client)).status_code == 200
    assert unquote(client.cookies.get("klart", "")) == "Klart. Du ansvarar nu för ärendet och har fått dess uppgifter."
    stegen_fore_gjorda(db, kr, "ATGARDER")
    uid = uppgift(db, kr, "ATGARDER")
    eva = rader(db, "SELECT namn FROM anvandare WHERE roll = 'EHT' AND aktiv = 1 ORDER BY id LIMIT 1")
    assert client.post(f"/api/eht/arenden/{kr}/uppgifter/{uid}", headers=cid(client), data={
        "atgarder-0-atgard": "Egen åtgärd", "atgarder-0-egen": "Uppföljningssamtal med eleven",
        "atgarder-0-vem": eva, "atgarder-0-senast": "2027-01-10"}).status_code == 200
    rad = next(li for li in _sida(client, "/eht").find(id="vantar").select("li.vantar-uppgift") if "Uppföljningssamtal med eleven" in li.get_text())
    assert rad.get_text(" ", strip=True).count("Uppföljningssamtal med eleven") == 1 and rad.select_one(".sort-markering").get_text(strip=True) == "Åtgärd"

    aid_fr, uid_fr = _franvaro_utred(client, db)
    r_ut = client.post(f"/api/eht/arenden/{aid_fr}/uppgifter/{uid_fr}", headers=cid(client), data={"utkast": "1", "plan": "Ring hem."})
    assert r_ut.status_code == 204 and unquote(r_ut.headers["X-Klart"]) == "Klart. Det är sparat i ärendet."


def test_g43_ai_stodet_sparar_text_under_arbete_och_skriver_inte_over_utkast(env, monkeypatch):
    """G43 (eva-U3 + U6): inmatad text syns medan AI-stödet arbetar; om användaren sparar samtidigt skriver AI inget och säger 409."""
    from diarium import agent
    client, db = env
    aid1, uid1 = _franvaro_utred(client, db)
    aid2, uid2 = _franvaro_utred(client, db)
    under = {}

    async def ask_llm_las(prompt, system, schema, tank=False):
        under["sida"] = BeautifulSoup(_andra_flik(client).get(f"/eht/arenden/{aid1}/uppgifter/{uid1}").text, "html.parser")
        return {"omfattning": "Över 20 procent", "orsaker": ["Hälsa"]}
    monkeypatch.setattr(agent, "ask_llm", ask_llm_las)
    assert client.post(f"/api/eht/arenden/{aid1}/uppgifter/{uid1}/ai", headers=cid(client), data={"plan": "Mentorn ringer hem varje fredag."}).status_code == 204
    assert "Ett förslag håller på att tas fram" in under["sida"].find(id="ai-pagar").get_text()
    assert under["sida"].find("textarea", attrs={"name": "plan"}).get_text() == "Mentorn ringer hem varje fredag."
    assert "Mentorn ringer hem varje fredag." in _sida(client, f"/eht/arenden/{aid1}/uppgifter/{uid1}").find("textarea", attrs={"name": "plan"}).get_text()

    async def ask_llm_krock(prompt, system, schema, tank=False):
        assert _andra_flik(client).post(f"/api/eht/arenden/{aid2}/uppgifter/{uid2}", headers=cid(client),
                                        data={"utkast": "1", "plan": "Min egen plan.", "omfattning": "Under 10 procent"}).status_code == 204
        return {"omfattning": "Över 20 procent", "orsaker": ["Hälsa"]}
    monkeypatch.setattr(agent, "ask_llm", ask_llm_krock)
    r = client.post(f"/api/eht/arenden/{aid2}/uppgifter/{uid2}/ai", headers=cid(client), data={})
    assert r.status_code == 409 and "AI-stödet ändrade inget" in r.json()["detail"]
    assert _sida(client, f"/eht/arenden/{aid2}/uppgifter/{uid2}").find("textarea", attrs={"name": "plan"}).get_text() == "Min egen plan."
    jobb = client.get(f"/api/ai/aktivitet?bevaka=eht-u:{aid2}:{uid2}").json()["jobb"]
    assert jobb and "så det ändrades inte" in jobb[0]["text"] and "fyllt i" not in jobb[0]["text"]


def test_g45_visa_namn_och_anonymisering_pa_att_gora(env, klagomal_ai, monkeypatch):
    """G45 (hugo-U1 + U8): Visa namnet byter ut formuläret; Att göra säger att namnen tas bort medan anonymisering pågår."""
    from diarium import huvudman_ansvar
    from test_genomgang_huvudman import _personal_med_del, _rektorn_svarar
    from test_huvudman_ansvar import anmalt_arende, begar, html
    client, db = env
    aid, rid = anmalt_arende(client, db)
    _personal_med_del(client, db, aid)
    logga_in(client, "HUVUDMAN")
    form = html(client, f"/huvudman/{rid}").select_one("#personal-namn > form#visa-personal")
    assert form and form["hx-target"] == "#personal-namn"
    r_v = client.post(f"/api/huvudman/{rid}/visa-personal", data={"skal": "Styrelsen är arbetsgivare."}, headers=cid(client))
    assert r_v.status_code == 200 and "personal-lista" in r_v.text and "<form" not in r_v.text

    assert begar(client, rid).status_code == 200
    riktig = huvudman_ansvar.anonymisera
    async def svarar_inte(conn, sid, llm=None):
        return False
    monkeypatch.setattr(huvudman_ansvar, "anonymisera", svarar_inte)
    _rektorn_svarar(client, db, aid, "Rektorn har pratat med eleverna.")
    logga_in(client, "HUVUDMAN")
    att1 = html(client, "/huvudman").find(id="att-gora").get_text(" ", strip=True)
    assert "tar bort namnen ur svaret" in att1 and "läs svaret" not in att1
    upp = html(client, f"/huvudman/{rid}").select_one("#uppfoljning")
    assert "Det tar oftast några minuter" in upp.get_text() and not upp.select_one("form#huvudman-bedomning")
    monkeypatch.setattr(huvudman_ansvar, "anonymisera", riktig)
    html(client, f"/huvudman/{rid}")
    assert "läs svaret och skriv din bedömning" in html(client, "/huvudman").find(id="att-gora").get_text(" ", strip=True)


def test_g46_larm_och_anmalan_gemensam_uppfoljning_startsidan_och_avslutat_arende(env, klagomal_ai):
    """G46 (hugo-U2, U3, U4, U6): larm+anmälan delar uppföljning och #vantar-rektorn (1 rad); ny begäran efter Räcker och i avslutat ärende."""
    from test_eht_formular import uppgift
    from test_genomgang_huvudman import _rektorn_svarar
    from test_huvudman_ansvar import bedom, begar, html
    client, db = env

    # 1. Larm + anmälan: #vantar-rektorn (en rad), delad uppföljning och bedömning.
    aid, rid, larm = _larm_och_anmalan(client, db)
    logga_in(client, "HUVUDMAN")
    assert not html(client, "/huvudman").find(id="vantar-rektorn")
    assert begar(client, larm, text="Hur går utredningen?").status_code == 200
    v = html(client, "/huvudman").find(id="vantar-rektorn")
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    assert v and nr in v.get_text() and len(v.select("li")) == 1 and "svar senast" in v.get_text() and "Vaskadotter" not in v.get_text()
    upp = html(client, f"/huvudman/{rid}").select_one("#uppfoljning")
    assert "Hur går utredningen?" in upp.get_text() and "Väntar på rektorns svar" in upp.get_text() and not upp.select_one("form#huvudman-begaran")
    r_dup = begar(client, rid)
    assert r_dup.status_code == 409 and "inte svarat" in r_dup.json()["detail"]
    _rektorn_svarar(client, db, aid, "Rektorn har pratat med eleverna.")
    logga_in(client, "HUVUDMAN")
    html(client, f"/huvudman/{rid}")
    assert html(client, "/huvudman").find(id="att-gora").get_text(" ", strip=True).count("läs svaret och skriv din bedömning") == 1
    assert bedom(client, rid, bedomning="RACKER", beslutsform="DELEGATION").status_code == 200
    larm_s = html(client, f"/huvudman/{larm}").select_one("#uppfoljning")
    assert larm_s.select_one("#uppfoljning-klar") and not larm_s.select_one("form#huvudman-bedomning")

    # 2. Efter Räcker i avslutat ärende: ny begäran utan att ärendet öppnas; rektorn kan svara men andra steg ger 409.
    aid2, rid2 = anmalt_arende_avslutat(client, db)
    logga_in(client, "HUVUDMAN")
    assert bedom(client, rid2, bedomning="RACKER", beslutsform="DELEGATION").status_code == 200
    s2 = html(client, f"/huvudman/{rid2}")
    assert s2.select_one("#uppfoljning-klar") and s2.select_one("form#huvudman-begaran")
    assert begar(client, rid2, text="Varför kom redovisningen fem veckor sent?").status_code == 200
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid2,)) == "AVSLUTAD"
    logga_in(client, "BESLUTSFATTARE")
    assert "Svara huvudman" in html(client, "/").find(id="att-gora").get_text(" ", strip=True)
    uid = uppgift(db, aid2, "SVAR_HUVUDMAN")
    assert html(client, f"/eht/arenden/{aid2}/uppgifter/{uid}").select_one(f'form[hx-post="/api/eht/arenden/{aid2}/uppgifter/{uid}"] textarea[name="svar"]')
    _rektorn_svarar(client, db, aid2, "Personalen var sjuk. Vi har en ny rutin.")
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid2,)) == "AVSLUTAD"
    logga_in(client, "HUVUDMAN")
    html(client, f"/huvudman/{rid2}")
    assert "Personalen var sjuk" in html(client, f"/huvudman/{rid2}").select_one("#uppfoljning").get_text(" ", strip=True)
    logga_in(client, "EHT")
    annan = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall <> 'SVAR_HUVUDMAN' ORDER BY id LIMIT 1", (aid2,))
    assert client.post(f"/api/eht/arenden/{aid2}/uppgifter/{annan}", data={"utkast": "1"}, headers=cid(client)).status_code == 409


def test_g47_revisorns_stickprov_texter_och_nummer(env):
    """G47 (rut-sam-U1, U2, U4, U5): fortsätt senaste ofärdiga stickprov, rätt texter på Idag och fulla diarienummer i export."""
    client, db = env
    logga_in(client, "REVISOR")

    s_idag = _sida(client, "/")
    text = s_idag.find(id="innehall").get_text(" ", strip=True)
    assert "Bläddra" not in text and "Du ser inte handlingarnas innehåll" not in text
    assert "skäl" in s_idag.find(id="revisor-om").get_text() and "loggas" in s_idag.find(id="revisor-om").get_text()

    s1 = _sida(client, "/granskning?fran=2020-01-01&till=2030-12-31&antal=2")
    seed = s1.select_one(".resultathuvud strong").get_text(strip=True)
    lank = s1.select_one("section.granskning-item h3 a")
    hid = lank["href"].split("/handlingar/")[1].split("?")[0]
    assert _sida(client, f"/handlingar/{hid}").find("h1").get_text(" ", strip=True) == f"Handling {lank.get_text(strip=True)}"
    assert all(a.get_text(strip=True).count("-") == 2 for a in s1.select("td.s-namn a"))
    _bedom(client, s1)
    assert client.get(f"/granskning/export?seed={seed}").text.lstrip("\ufeff").splitlines()[1].split(";")[0] == lank.get_text(strip=True)

    s2 = _sida(client, "/granskning")
    assert s2.select_one(".resultathuvud strong").get_text(strip=True) == seed and "Du fortsätter" in s2.find(id="fortsatter").get_text()
    assert "Handling 2 av 2" in s2.select_one("section.granskning-item").get_text(" ", strip=True)
    dra = s2.select_one("form[action='/granskning']")
    # Ändrat medvetet (T2, beslut av användaren 2026-12-07): rubriken heter enbart 'Seed' och fältet är alltid
    # förifyllt med ett nytt slumpat seed (inte tomt) så man slipper fylla i eller gissa.
    seed_in = dra.select_one("input[name=seed]").get("value", "")
    assert dra.select_one("button").get_text(strip=True) == "Dra ett nytt stickprov" and seed_in.isdecimal() and seed_in != seed
    _bedom(client, s2)
    assert not _sida(client, "/granskning").find(id="fortsatter")
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'STICKPROV_DRA'") == 2
    assert _sida(client, f"/granskning?fran=2020-01-01&till=2030-12-31&antal=2&seed={seed}").select_one(".resultathuvud strong").get_text(strip=True) == seed

    logga_in(client, "ADMIN")
    assert client.get("/granskning").status_code == 403
