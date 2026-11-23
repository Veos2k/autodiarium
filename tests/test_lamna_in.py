"""Lämna in en handling (/lamna-in), docs/plan/2026-11-19_lamna_in.md (L1–L11). Hela vägen genom sidorna (T1), och de
roller som inte får se inlämningarna (T3).
Ändrat medvetet (2026-11-19, användaren: samma formulär och process som Skapa → Filer): formuläret frågar också hur
filerna kom till skolan (kanal, krävs för inkomna) och datumet; testerna skickar kanal. Lathunden är en PDF som görs ur
content/lathund_lamna_in.md (förut en fast fil)."""
import re
import sqlite3

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401
from anmal_hjalp import porten

TEXT = b"Hej! Jag vill klaga formellt pa hur betygen i svenska har satts i klass 9B. Med vanlig halsning, en vardnadshavare."


@pytest.fixture(autouse=True)
def _ny_dator():
    """Spärren (högst 10 per timme från samma dator) finns i minnet. Varje test börjar utan tidigare inlämningar."""
    from diarium import inlamning_rutter
    inlamning_rutter._SENASTE.clear()


@pytest.fixture(autouse=True)
def _genom_porten(request):
    """Ändrat medvetet (2026-11-19, P1 och P5 i docs/plan/2026-11-19_porten.md): sidan och formuläret finns bakom porten.
    Varje test med en klient går först igenom porten som a.b@skolan.se, över HTTP. Porten själv (adressen, domänen,
    elevernas adresser, länken och sessionen) prövas i test_porten.py."""
    if "env" in request.fixturenames:
        porten(request.getfixturevalue("env")[0], "a.b@skolan.se")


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
             riktning="INKOMMEN", filer=None, **falt):
    """Porten, formuläret och sidan där personen kontrollerar och lämnar in, som personen gör det. Returnerar svaret på
    bekräftelsen. Ändrat medvetet (2026-11-19, P5): förut kom länken i ett mejl; nu leder formuläret direkt dit."""
    porten(client, epost)
    antal = len(mejl)
    r = client.post("/lamna-in", data={"epost": epost, "vad": vad, "riktning": riktning, "kanal": "MEJL", **falt},
                    files=filer or [("filer", (namn, data, "text/plain"))], follow_redirects=False)
    assert r.status_code == 303, r.text[:500]
    lank = r.headers["location"]
    assert re.fullmatch(r"/lamna-in/bekrafta/[\w%-]+", lank) and len(mejl) == antal  # inget mejl med en länk
    s = BeautifulSoup(client.get(lank).text, "html.parser")
    assert (filer or [(0, (namn,))])[0][1][0] in s.select_one("#li-filer").get_text()
    assert epost in s.select_one("#li-verifierad").get_text()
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
    # Ändrat medvetet (2026-11-19, E1 i docs/plan/2026-11-19_en_sida_samtal_notiser.md): /lamna-in börjar med valet,
    # och filerna har sin väg på ?val=fil.
    s = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    assert s.select_one('a#li-val-elev[href="/lamna-in?val=elev"]') and s.select_one('a#li-val-fil[href="/lamna-in?val=fil"]')
    # Ändrat medvetet (2026-11-19, P6 i docs/plan/2026-11-19_porten.md): hjälpen på sidan är tydligt en AI (AI-förordningen
    # art. 50.1), som användaren bad om. All annan text nämner inte AI (E3).
    hjalpen = s.select_one("main details#chatt").extract()  # samma fönster som den inloggades chatt (2026-11-19)
    assert "AI" in hjalpen.select_one("summary").get_text()
    assert "AI" not in s.select_one("main").get_text(), "ingen fast text för den som lämnar in nämner AI (E3)"
    r = client.get("/lamna-in?val=fil")
    assert r.status_code == 200
    s = BeautifulSoup(r.text, "html.parser")
    assert "AI" not in s.select_one("section.lamna-in").get_text()
    assert s.select_one('#li-anmal a[href="/lamna-in?val=elev"]')
    # Samma utseende som Skapa → Filer: rutan att dra filerna till, listan, och sedan frågorna.
    assert s.select_one("label.slapp#slapp input#skapa-filer[type=file][name=filer][multiple]")
    assert s.select_one("ul#skapa-fillista") and s.select_one(".efter-filer select#skapa-kanal")
    # Ändrat medvetet (beslut av användaren 2026-11-23): inget e-postfält bakom porten (bekräftad adress används automatiskt).
    assert not s.select_one("input[name=epost]") and s.select_one("input#skapa-datum[type=date]")
    assert "registratorn tar hand om dem" not in s.get_text() and "AI-stödet bedömer först" not in s.get_text()
    lat = s.select_one("details#lathund")
    assert lat and not lat.has_attr("open")
    text = lat.get_text(" ")
    assert "Grönt" in text and "Rött" in text and "Registratorn bedömer." in text and "AI-stödet och registratorn" not in text
    # Inte bara e-post: protokoll, avtal, skannade papper, skärmbilder av sms.
    assert "protokoll" in text and "avtal" in text and "skannade" in text and "sms" in text
    # Markdown blir rubriker och listor, inte text med <h2> i (T4).
    assert [h.get_text() for h in lat.select("h2")][:3] == ["Grönt: lämna inte in", "Gult: du är osäker, lämna in",
                                                           "Rött: lämna in"]
    assert "<h2>" not in text and lat.select("li")
    assert lat.select_one('a[href="/lamna-in/lathund.pdf"]')
    pdf = client.get("/lamna-in/lathund.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert BeautifulSoup(client.get("/lamna-in?lathund=1").text, "html.parser").select_one("details#lathund").has_attr("open")


def test_e_post_kravs_och_ingenting_sparas_utan_den(env, mejl):
    client, db = env
    # Ändrat medvetet (2026-11-19, P5): adressen kommer från porten, inte från fältet. Felen för adressen (saknas,
    # ogiltig, fel domän, en elevs) prövas i porten (test_porten.py); här de andra fälten.
    for data, falt in (({"epost": "a.b@skolan.se", "riktning": "INKOMMEN", "kanal": "MEJL"}, "vad"),
                       ({"epost": "a.b@skolan.se", "vad": "x"}, "riktning"),
                       ({"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN"}, "kanal"),
                       ({"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN", "kanal": "MEJL",
                         "datum": "2999-01-01"}, "datum")):
        r = client.post("/lamna-in", data=data, files=[("filer", ("a.txt", TEXT, "text/plain"))])
        s = BeautifulSoup(r.text, "html.parser")
        assert r.status_code == 400 and s.select_one(f"#fel-{falt}"), (data, r.text[:300])
        # Efter ett fel syns frågorna direkt, och personen får veta att filerna ska väljas igen.
        assert "li-dolj" not in s.select_one("form.li-form")["class"] and s.select_one("#li-valj-igen")
    r = client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN"})
    assert r.status_code == 400 and "Välj en fil" in r.text
    assert rader(db, "SELECT id FROM inlamning") == [] and mejl == []


def test_ai_sager_spara_och_filen_blir_en_handling(env, mejl, monkeypatch):
    client, db = env
    fragor = ai(monkeypatch, "SPARA", "Ett formellt klagomål på undervisningen ska sparas.")
    fore = rader(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"]
    r = lamna_in(client, mejl)
    # Ändrat medvetet (2026-11-19, E3 i docs/plan/2026-11-19_en_sida_samtal_notiser.md): sidan nämner inte AI.
    s = BeautifulSoup(r.text, "html.parser")
    assert r.status_code == 200 and "Registratorn ser till" in s.select_one("#li-tack").get_text()
    assert "AI" not in s.select_one("section.lamna-in").get_text()
    # E9: ett fast kvitto, utan AI och utan filen.
    till, amne, text = mejl[-1]
    assert till == "lisa.larare@skolan.se" and amne.startswith("Kvitto") and "klagomal.txt" in text and "AI" not in text
    assert "Ett kvitto är skickat" in s.select_one("#li-kvitto").get_text()
    assert "Ett klagomål från en förälder" in fragor[0] and "klaga formellt" in fragor[0]
    i = rader(db, "SELECT * FROM inlamning")[0]
    assert i["status"] == "REGISTRERAD" and i["data"] is None and i["beslut_av"] == "AI" and i["handling_id"]
    h = rader(db, "SELECT * FROM handling WHERE id = ?", (i["handling_id"],))[0]
    # Ändrat medvetet (2026-11-19): kanalen är den personen valde (MEJL), som i Skapa → Filer, inte INLAMNING.
    assert h["kanal"] == "MEJL" and h["riktning"] == "INKOMMEN" and h["granskad_av"] is None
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
    # Ändrat medvetet (2026-11-19, P5): sidan där personen lämnar in kommer direkt efter formuläret, inte i ett mejl.
    lank = client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN", "kanal": "MEJL"},
                       files=[("filer", ("a.txt", TEXT, "text/plain"))], follow_redirects=False).headers["location"]
    assert client.post(lank).status_code == 200
    assert client.post(lank).status_code == 404 and client.get(lank).status_code == 404
    assert client.get("/lamna-in/bekrafta/fel-kod").status_code == 404
    client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN", "kanal": "MEJL"},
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
        r = client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN", "kanal": "MEJL"},
                        files=[("filer", (f"{i}.txt", TEXT + bytes([i]), "text/plain"))])
    assert r.status_code == 400 and "många gånger" in r.text
    assert len(rader(db, "SELECT id FROM inlamning")) == 10


def test_skolans_doman_och_avstangd_sida(env, mejl):
    client, db = env
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('eht_anmal_doman', 'skolan.se')")
    c.commit()
    # Ändrat medvetet (2026-11-19, P2, P5): domänen prövas i porten. En adress i formuläret räknas inte: den som
    # porten bekräftade gäller.
    r = client.post("/lamna-in/porten", data={"epost": "a.b@gmail.com"})
    assert r.status_code == 400 and "@skolan.se" in r.text
    r = client.post("/lamna-in", data={"epost": "a.b@gmail.com", "vad": "x", "riktning": "INKOMMEN", "kanal": "MEJL"},
                    files=[("filer", ("a.txt", TEXT, "text/plain"))], follow_redirects=False)
    assert r.status_code == 303 and rader(db, "SELECT epost FROM inlamning") == [{"epost": "a.b@skolan.se"}]
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('lamna_in', 'av')")
    c.commit()
    c.close()
    # Ändrat medvetet (2026-11-19, E1): /lamna-in har också elevvägen. Är filvägen stängd visas anmälan direkt, utan val.
    assert client.get("/lamna-in?val=fil").status_code == 404
    s = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    assert s.select_one('form[action="/anmal"]') and not s.select_one("#li-val-fil") and not s.select_one("#anmal-byt")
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


def test_manga_filer_pa_en_gang_med_kanal_och_datum(env, mejl, monkeypatch):
    """Användaren 2026-11-19: många filer samtidigt, som i Skapa. Varje fil bedöms och registreras för sig, med hur och
    när den kom till skolan. Det personen skrev blir en ledtråd till AI-stödet."""
    client, db = env
    ai(monkeypatch, "SPARA")
    filer = [("filer", (f"brev{i}.txt", TEXT + f" nr {i}".encode(), "text/plain")) for i in range(12)]
    r = lamna_in(client, mejl, filer=filer, kanal="BREV", datum="2026-11-02", vad="Brev från Skolinspektionen")
    assert r.status_code == 200 and "Tack, filerna har kommit in" in r.text
    rad = rader(db, "SELECT status, handling_id FROM inlamning ORDER BY id")
    assert len(rad) == 12 and {x["status"] for x in rad} == {"REGISTRERAD"}
    h = rader(db, "SELECT kanal, inkom_at, inlamning FROM handling WHERE id = ?", (rad[0]["handling_id"],))[0]
    assert h["kanal"] == "BREV" and h["inkom_at"].startswith("2026-11-02")
    assert "Brev från Skolinspektionen" in h["inlamning"]


def test_for_manga_filer(env, mejl):
    from diarium import inlamning
    client, db = env
    filer = [("filer", (f"{i}.txt", bytes([65 + i % 20]) * 3, "text/plain")) for i in range(inlamning.MAX_FILER + 1)]
    r = client.post("/lamna-in", data={"epost": "a.b@skolan.se", "vad": "x", "riktning": "INKOMMEN", "kanal": "MEJL"},
                    files=filer)
    assert r.status_code == 400 and f"Högst {inlamning.MAX_FILER} filer" in r.text
    assert rader(db, "SELECT id FROM inlamning") == []


def test_registratorn_stanger_och_oppnar_sidan_i_installningar(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s.select_one("#kallor select#lamna_in") and "Lämna in (personalen)" in s.select_one("#kallor").get_text()
    h = {"X-CSRF": client.cookies.get("csrf", "")}
    assert client.post("/api/installningar/skolregister", data={"lamna_in": "kanske"}, headers=h).status_code == 400
    assert client.post("/api/installningar/skolregister", data={"lamna_in": "av"}, headers=h).status_code < 300
    # Ändrat medvetet (2026-11-19, E1): bara filvägen stängs; elevvägen finns kvar på /lamna-in.
    assert client.get("/lamna-in?val=fil").status_code == 404 and client.get("/lamna-in/lathund.pdf").status_code == 404
    assert "Stängd" in BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("#kallor").get_text()
    assert client.post("/api/installningar/skolregister", data={"lamna_in": "pa"}, headers=h).status_code < 300
    assert client.get("/lamna-in").status_code == 200
    logga_in(client, "REVISOR")
    h = {"X-CSRF": client.cookies.get("csrf", "")}
    assert client.post("/api/installningar/skolregister", data={"lamna_in": "av"}, headers=h).status_code == 403
    assert client.get("/lamna-in").status_code == 200


def test_ai_stodet_far_lathunden():
    from diarium import inlamning
    t = inlamning.system_text()
    assert inlamning.lathund_md().strip() in t and "SPARA_INTE" in t


def test_inlamning_fil_neutraliserar_html_och_svg_med_sandbox(env, mejl, monkeypatch):
    """Uppladdade HTML/SVG-filer i /inlamningar/{id}/fil får inte skickas med aktiv MIME eller utan sandbox-CSP."""
    client, db = env
    ai(monkeypatch, "SPARA_INTE", "Inte en allmän handling.")
    lamna_in(client, mejl, filer=[
        ("filer", ("sida.html", b"<script>alert(1)</script>", "text/html")),
        ("filer", ("bild.svg", b"<svg onload=alert(1)/>", "image/svg+xml")),
    ])
    logga_in(client, "ADMIN")
    for row in rader(db, "SELECT id FROM inlamning ORDER BY id"):
        r = client.get(f"/inlamningar/{row['id']}/fil")
        assert r.status_code == 200
        assert "text/html" not in r.headers["content-type"] and "svg" not in r.headers["content-type"]
        assert r.headers["content-disposition"].startswith("attachment")
        assert "sandbox" in r.headers.get("content-security-policy", "")


def test_ai_skal_i_audit_logg_har_inga_personnamn(env, mejl, monkeypatch):
    """Om språkmodellen råkar upprepa ett elev- eller personalnamn i skälet ska det tvättas innan det hamnar i audit_logg."""
    client, db = env
    ai(monkeypatch, "SPARA_INTE", "Det här gäller eleven Vera Vaskadotter och hennes läxor.")
    lamna_in(client, mejl, data=b"Fraga om laxor.", namn="laxa.txt")
    for row in rader(db, "SELECT orsak, efter FROM audit_logg WHERE tabell = 'inlamning'"):
        assert "Vera" not in str(row) and "Vaskadotter" not in str(row)
    rad = rader(db, "SELECT ai_skal FROM inlamning")[0]
    assert "Vaskadotter" not in (rad["ai_skal"] or "") and "[namn]" in (rad["ai_skal"] or "")
