"""Lämna in en handling (/lamna-in), docs/plan/2026-11-19_lamna_in.md (L1–L11). Hela vägen genom sidorna (T1), och de
roller som inte får se inlämningarna (T3)."""
import re
import sqlite3

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401

TEXT = b"Hej! Jag vill klaga formellt pa hur betygen i svenska har satts i klass 9B. Med vanlig halsning, en vardnadshavare."


@pytest.fixture(autouse=True)
def _ny_dator():
    """Spärren (högst 10 per timme från samma dator) finns i minnet. Varje test börjar utan tidigare inlämningar."""
    from diarium import inlamning_rutter
    inlamning_rutter._SENASTE.clear()


@pytest.fixture
def mejl(monkeypatch):
    from diarium import epost
    skickat = []
    monkeypatch.setattr(epost, "installd", lambda: True)
    monkeypatch.setattr(epost, "skicka", lambda till, amne, text, **k: skickat.append((till, amne, text)))
    return skickat


def ai(monkeypatch, forslag, skal="Skälet."):
    from diarium import agent
    fragor = []

    async def ask_llm(prompt, system, schema, tank=False):
        if "forslag" in (schema or {}).get("properties", {}):
            fragor.append(prompt)
            return {"forslag": forslag, "skal": skal}
        return {}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    return fragor


def lamna_in(client, mejl, data=TEXT, namn="klagomal.txt", epost="lisa.larare@skolan.se", vad="Ett klagomål från en förälder",
             riktning="INKOMMEN"):
    """Formuläret och länken i mejlet, som personen gör det. Returnerar svaret på bekräftelsen."""
    r = client.post("/lamna-in", data={"epost": epost, "vad": vad, "riktning": riktning},
                    files=[("filer", (namn, data, "text/plain"))])
    assert r.status_code == 200, r.text[:500]
    assert "Öppna länken i mejlet" in r.text
    till, amne, text = mejl[-1]
    assert till == epost and amne == "Bekräfta att du lämnar in"
    lank = re.search(r"/lamna-in/bekrafta/[\w-]+", text).group(0)
    s = BeautifulSoup(client.get(lank).text, "html.parser")
    assert namn in s.select_one("#li-filer").get_text() and epost in s.select_one("#li-verifierad").get_text()
    return client.post(lank)


def rader(db, sql, args=()):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(sql, args)]
    finally:
        c.close()


def test_sidan_ar_oppen_och_har_lathunden(env):
    client, _ = env
    r = client.get("/lamna-in")
    assert r.status_code == 200
    s = BeautifulSoup(r.text, "html.parser")
    assert s.select_one("input[type=file][name=filer]") and s.select_one("input[name=epost][required]")
    lat = s.select_one("details#lathund")
    assert lat and not lat.has_attr("open") and "Grönt" in lat.get_text() and "Rött" in lat.get_text()
    assert lat.select_one('a[href="/static/dokument/lathund-allmanna-handlingar.pdf"]')
    assert client.get("/static/dokument/lathund-allmanna-handlingar.pdf").content[:4] == b"%PDF"
    assert BeautifulSoup(client.get("/lamna-in?lathund=1").text, "html.parser").select_one("details#lathund").has_attr("open")


def test_e_post_kravs_och_ingenting_sparas_utan_den(env, mejl):
    client, db = env
    for data, falt in (({"vad": "x", "riktning": "INKOMMEN"}, "epost"),
                       ({"epost": "inte-en-adress", "vad": "x", "riktning": "INKOMMEN"}, "epost"),
                       ({"epost": "a.b@skolan.se", "riktning": "INKOMMEN"}, "vad"),
                       ({"epost": "a.b@skolan.se", "vad": "x"}, "riktning")):
        r = client.post("/lamna-in", data=data, files=[("filer", ("a.txt", TEXT, "text/plain"))])
        assert r.status_code == 400 and BeautifulSoup(r.text, "html.parser").select_one(f"#fel-{falt}"), (data, r.text[:300])
    r = client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN"})
    assert r.status_code == 400 and "Välj en fil" in r.text
    assert rader(db, "SELECT id FROM inlamning") == [] and mejl == []


def test_ai_sager_spara_och_filen_blir_en_handling(env, mejl, monkeypatch):
    client, db = env
    fragor = ai(monkeypatch, "SPARA", "Ett formellt klagomål på undervisningen ska sparas.")
    fore = rader(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"]
    r = lamna_in(client, mejl)
    assert r.status_code == 200 and "AI-stödet bedömer" in r.text
    assert "Ett klagomål från en förälder" in fragor[0] and "klaga formellt" in fragor[0]
    i = rader(db, "SELECT * FROM inlamning")[0]
    assert i["status"] == "REGISTRERAD" and i["data"] is None and i["beslut_av"] == "AI" and i["handling_id"]
    h = rader(db, "SELECT * FROM handling WHERE id = ?", (i["handling_id"],))[0]
    assert h["kanal"] == "INLAMNING" and h["riktning"] == "INKOMMEN" and h["granskad_av"] is None
    assert rader(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"] == fore + 1
    # Registratorn ser varifrån den kom, och granskar den som vanligt (L5).
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/handlingar/{h['id']}").text, "html.parser")
    assert "Lisa Larare" in s.select_one("#inlamnad").get_text() and "AI-stödet bedömde" in s.select_one("#inlamnad").get_text()
    assert "Inlämnade" not in s.find(id="att-gora").get_text() if s.find(id="att-gora") else True
    # Inga namn och inga adresser i loggen.
    for r_ in rader(db, "SELECT * FROM audit_logg WHERE tabell = 'inlamning'"):
        assert "Lisa" not in str(r_) and "lisa.larare" not in str(r_)


def test_ai_sager_spara_inte_och_registratorn_bestammer(env, mejl, monkeypatch):
    client, db = env
    ai(monkeypatch, "SPARA_INTE", "Det är en fråga om läxor, som är vardag och inte behöver sparas.")
    fore = rader(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"]
    lamna_in(client, mejl, data=b"Vilken laxa har vi till fredag?", namn="laxa.txt")
    iid = rader(db, "SELECT id FROM inlamning")[0]["id"]
    assert rader(db, "SELECT status FROM inlamning")[0]["status"] == "BEDOMD"
    assert rader(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"] == fore
    logga_in(client, "ADMIN")
    idag = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    assert idag.select_one('a[href="/inlamningar"]') and "1 inlämnad fil" in idag.get_text()
    s = BeautifulSoup(client.get("/inlamningar").text, "html.parser")
    rad = s.select_one(f"#inlamning-{iid}")
    assert "AI-stödet föreslår att filen inte sparas i diariet. Stämmer det?" in rad.get_text()
    assert "vardag och inte behöver sparas" in rad.select_one("textarea[name=skal]").get_text()
    assert client.get(f"/inlamningar/{iid}/fil").content == b"Vilken laxa har vi till fredag?"
    h = {"X-CSRF": client.cookies.get("csrf", "")}
    r = client.post(f"/api/inlamningar/{iid}/avvisa", data={"skal": " "}, headers=h)
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "skal"
    r = client.post(f"/api/inlamningar/{iid}/avvisa", data={"skal": "En fråga om läxor behöver inte sparas."}, headers=h)
    assert r.status_code == 200 and r.json()["mejlat"]
    till, amne, text = mejl[-1]
    assert till == "lisa.larare@skolan.se" and amne == "Filen sparas inte i diariet"
    assert "laxa.txt" in text and "En fråga om läxor behöver inte sparas." in text and "/lamna-in?lathund=1#lathund" in text
    assert "Vilken laxa" not in text
    i = rader(db, "SELECT * FROM inlamning")[0]
    assert i["status"] == "AVVISAD" and i["data"] is None and i["vad"] is None
    assert rader(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"] == fore
    assert client.post(f"/api/inlamningar/{iid}/avvisa", data={"skal": "igen"}, headers=h).status_code == 409
    assert client.get(f"/inlamningar/{iid}/fil").status_code == 404
    s = BeautifulSoup(client.get("/inlamningar").text, "html.parser")
    assert s.select_one("#li-inget") and "Sparas inte" in s.select_one("#li-beslutade").get_text()
    assert BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora").select_one('a[href="/inlamningar"]') is None


def test_osaker_och_diariefor_anda(env, mejl, monkeypatch):
    client, db = env
    ai(monkeypatch, "OSAKER", "Det är oklart om mejlet är ett formellt klagomål.")
    lamna_in(client, mejl, riktning="UPPRATTAD")
    iid = rader(db, "SELECT id FROM inlamning")[0]["id"]
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get("/inlamningar").text, "html.parser")
    assert "AI-stödet är osäkert. Ska filen sparas i diariet?" in s.select_one(f"#inlamning-{iid}").get_text()
    r = client.post(f"/api/inlamningar/{iid}/diarifor", headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 200 and not r.json()["fanns"]
    i = rader(db, "SELECT * FROM inlamning")[0]
    assert i["status"] == "REGISTRERAD" and i["beslut_av"] != "AI"
    assert rader(db, "SELECT riktning FROM handling WHERE id = ?", (i["handling_id"],))[0]["riktning"] == "UPPRATTAD"


def test_samma_fil_igen_registreras_inte_tva_ganger(env, mejl, monkeypatch):
    client, db = env
    ai(monkeypatch, "SPARA")
    lamna_in(client, mejl)
    lamna_in(client, mejl)
    s = rader(db, "SELECT status, handling_id FROM inlamning ORDER BY id")
    assert [x["status"] for x in s] == ["REGISTRERAD", "FANNS"] and s[0]["handling_id"] == s[1]["handling_id"]


def test_ai_svarar_inte_och_det_gors_senare(env, mejl, monkeypatch):
    """L4 och L6: utan svar väntar filen; agentens slinga bedömer den senare. Efter 15 minuter bestämmer registratorn."""
    import asyncio
    from diarium import inlamning
    from diarium.db import connect
    client, db = env
    lamna_in(client, mejl)  # den påhittade modellen svarar inget
    assert rader(db, "SELECT status FROM inlamning")[0]["status"] == "VANTAR_AI"
    c = connect(db)
    try:
        assert inlamning.att_besluta(c) == []
        c.execute("UPDATE inlamning SET inlamnad_at = '2020-01-01T00:00:00'")
        c.commit()
        assert [x["status"] for x in inlamning.att_besluta(c)] == ["VANTAR_AI"]
        ai(monkeypatch, "SPARA_INTE")
        assert asyncio.run(inlamning.vantande(c)) == 1
    finally:
        c.close()
    assert rader(db, "SELECT status FROM inlamning")[0]["status"] == "BEDOMD"


def test_lanken_galler_en_gang_och_utkastet_tas_bort(env, mejl):
    from diarium import inlamning
    from diarium.db import connect
    client, db = env
    client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN"},
                files=[("filer", ("a.txt", TEXT, "text/plain"))])
    lank = re.search(r"/lamna-in/bekrafta/[\w-]+", mejl[-1][2]).group(0)
    assert client.post(lank).status_code == 200
    assert client.post(lank).status_code == 404 and client.get(lank).status_code == 404
    assert client.get("/lamna-in/bekrafta/fel-kod").status_code == 404
    client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN"},
                files=[("filer", ("b.txt", b"annat", "text/plain"))])
    c = connect(db)
    try:
        c.execute("UPDATE inlamning SET giltig_till = '2020-01-01T00:00:00' WHERE status = 'UTKAST'")
        c.commit()
        assert inlamning.rensa(c) == 1
    finally:
        c.close()
    assert [x["filnamn"] for x in rader(db, "SELECT filnamn FROM inlamning")] == ["a.txt"]


def test_hogst_tio_per_timme(env, mejl):
    client, db = env
    for i in range(11):
        r = client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN"},
                        files=[("filer", (f"{i}.txt", TEXT + bytes([i]), "text/plain"))])
    assert r.status_code == 400 and "många gånger" in r.text
    assert len(rader(db, "SELECT id FROM inlamning")) == 10


def test_skolans_doman_och_avstangd_sida(env, mejl):
    client, db = env
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('eht_anmal_doman', 'skolan.se')")
    c.commit()
    r = client.post("/lamna-in", data={"epost": "a.b@gmail.com", "vad": "x", "riktning": "INKOMMEN"},
                    files=[("filer", ("a.txt", TEXT, "text/plain"))])
    assert r.status_code == 400 and "@skolan.se" in r.text
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('lamna_in', 'av')")
    c.commit()
    c.close()
    assert client.get("/lamna-in").status_code == 404
    assert client.post("/lamna-in", data={"epost": "a.b@skolan.se"}).status_code == 404


@pytest.mark.parametrize("roll", ["REVISOR", "EHT", "HUVUDMAN"])
def test_andra_roller_ser_inte_inlamningarna(env, mejl, monkeypatch, roll):
    client, db = env
    ai(monkeypatch, "SPARA_INTE")
    lamna_in(client, mejl)
    iid = rader(db, "SELECT id FROM inlamning")[0]["id"]
    logga_in(client, roll)
    h = {"X-CSRF": client.cookies.get("csrf", "")}
    assert client.get("/inlamningar").status_code == 403
    assert client.get(f"/inlamningar/{iid}/fil").status_code == 403
    assert client.post(f"/api/inlamningar/{iid}/diarifor", headers=h).status_code == 403
    assert client.post(f"/api/inlamningar/{iid}/avvisa", data={"skal": "x"}, headers=h).status_code == 403
    assert rader(db, "SELECT status FROM inlamning")[0]["status"] == "BEDOMD"


def test_utan_inloggning_ser_man_inte_inlamningarna(env, mejl, monkeypatch):
    client, db = env
    ai(monkeypatch, "SPARA_INTE")
    lamna_in(client, mejl)
    iid = rader(db, "SELECT id FROM inlamning")[0]["id"]
    client.cookies.clear()
    assert client.get("/inlamningar", follow_redirects=False).status_code in (303, 401, 403)
    assert client.get(f"/inlamningar/{iid}/fil", follow_redirects=False).status_code in (303, 401, 403)
    assert client.post(f"/api/inlamningar/{iid}/avvisa", data={"skal": "x"}).status_code in (401, 403)


def test_beskrivningen_16e_har_handlingarna_och_ordningen(env):
    from diarium import styrdokument
    from diarium.db import connect
    _, db = env
    c = connect(db)
    try:
        t = styrdokument.mall_text(c, "beskrivning_16e")
    finally:
        c.close()
    assert "## Vilka allmänna handlingar vi har och hur de är ordnade" in t
    assert "| Process |" in t and "{{handlingsbestand}}" not in t and "/lamna-in" in t
