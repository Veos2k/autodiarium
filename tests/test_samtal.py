"""Samtal med AI-assistenten i stället för frågeformulär (E4, E5, E8 i docs/plan/2026-11-19_en_sida_samtal_notiser.md).
Hela vägen genom sidorna (T1): mejlet med länken, samtalet, Jag är klar, och det som sparas. Fel roll (T3) och det som
personen ser (T4). AI:n och e-posten är falska."""
import re
import sqlite3

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401
from test_lamna_in import _ny_dator, lamna_in, mejl  # noqa: F401
from test_eht_komplettera import _ai as _anmal_ai, _skicka as _skicka_anmalan  # noqa: E402


def _q(db, sql, args=()):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(sql, args)]
    finally:
        c.close()


def _chatt_ai(monkeypatch, svar, bedomning=None, anrop=None):
    """AI:n i samtalet: svar är en lista av (text, klar) i tur och ordning. bedomning: svaret när en fil bedöms."""
    from diarium import agent
    kvar = list(svar)
    tidigare = agent.ask_llm

    async def ask_llm(prompt, system, schema, tank=False):
        p = (schema or {}).get("properties", {})
        if "klar" in p:
            if anrop is not None:
                anrop.append((prompt, system))
            text, klar = kvar.pop(0)
            return {"svar": text, "klar": klar}
        if "forslag" in p and bedomning is not None:
            return dict(bedomning)
        return await tidigare(prompt, system, schema, tank)
    monkeypatch.setattr(agent, "ask_llm", ask_llm)


@pytest.fixture(autouse=True)
def _nollstall_samtal():
    from diarium import eht, samtal
    samtal._SENASTE.clear()
    eht._KOMPL_SENASTE.clear()


def _satt_namn(db, namn="Alba"):
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_namn', ?)", (namn,))
    c.commit()
    c.close()
    from diarium import assistent
    assistent.glom()


def test_fragan_om_en_anmalan_ar_ett_samtal(env, monkeypatch, mejl):
    client, db = env
    _satt_namn(db)
    _anmal_ai(monkeypatch)
    anrop = []
    _chatt_ai(monkeypatch, [("Tack! Har Vera Vaskadotter varit utsatt förut?", False),
                            ("Tack, nu har jag det jag behöver. Det sparas i anmälan.", True)], anrop=anrop)
    _skicka_anmalan(client, db)
    till, amne, text = next(m for m in mejl if m[1].startswith("En fråga om din anmälan"))
    assert text.rstrip().endswith("Alba (AI-assistent i Autodiarium)") and "Vera" not in text
    lank = re.search(r"/komplettera/[\w-]+", text).group(0)
    client.cookies.clear()
    s = BeautifulSoup(client.get(lank).text, "html.parser")
    forsta = s.select_one("#samtal-logg li.chatt-svar")
    assert forsta.select_one(".samtal-vem").get_text() == "Alba (AI)"
    assert "[namn]" in forsta.get_text() and "Vaskadotter" not in s.get_text()
    assert client.post(lank, data={"meddelande": ""}).status_code == 400
    assert client.post(lank, data={"meddelande": "x" * 2001}).status_code == 400
    r = client.post(lank, data={"meddelande": "Hon sa att Vera blev retad i omklädningsrummet."})
    assert r.status_code == 200 and "X-Klart" not in r.headers and "klart=" not in r.headers.get("set-cookie", ""), \
        "inget kvitto mitt i samtalet"
    s = BeautifulSoup(r.text, "html.parser")
    rader = s.select("#samtal-logg > li")
    assert [x.select_one(".samtal-vem").get_text() for x in rader] == ["Alba (AI)", "Du", "Alba (AI)"]
    assert "Vaskadotter" not in s.get_text(), "namn ur registret visas som [namn]"
    # Assistenten vet bara frågorna och samtalet, aldrig anmälan.
    prompt, system = anrop[0]
    assert "omklädningsrummet" in prompt and "fula ord" not in prompt + system and "Alba (AI)" in system
    r = client.post(lank, data={"meddelande": "Ja, en gång förut."})
    assert r.status_code == 200 and BeautifulSoup(r.text, "html.parser").find(id="kompl-klar")
    avslut = BeautifulSoup(r.text, "html.parser").select_one("#samtal-avslut")
    assert "Alba (AI)" in avslut.get_text() and "nu har jag det jag behöver" in avslut.get_text(), "assistentens sista ord syns"
    k = _q(db, "SELECT status, handling_id FROM anmal_komplettering WHERE sort = 'KOMPLETTERING'")[0]
    assert k["status"] == "BESVARAD"
    text = _q(db, "SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (k["handling_id"],))[0]["extraherad_text"]
    assert "omklädningsrummet" in text and "en gång förut" in text and "Alba (AI)" in text
    assert _q(db, "SELECT COUNT(*) AS n FROM samtal_rad")[0]["n"] == 0, "meddelandena står i handlingen, inte kvar här"
    assert client.get(lank).status_code == 404 and client.post(lank, data={"meddelande": "Igen"}).status_code == 404


def test_jag_ar_klar_utan_att_skriva(env, monkeypatch, mejl):
    client, db = env
    _anmal_ai(monkeypatch)
    _skicka_anmalan(client, db)
    lank = re.search(r"/komplettera/[\w-]+", next(m for m in mejl if "/komplettera/" in m[2])[2]).group(0)
    client.cookies.clear()
    assert client.get(lank).status_code == 200
    r = client.post(lank, data={"val": "klar"})
    assert r.status_code == 200
    assert _q(db, "SELECT status FROM anmal_komplettering WHERE sort = 'KOMPLETTERING'")[0]["status"] == "AVBOJD"


def test_fragor_om_filer_i_ett_samtal_och_ett_mejl(env, monkeypatch, mejl):
    client, db = env
    from diarium.samtal import FIL_AMNE
    _chatt_ai(monkeypatch, [("Tack! Är det ett klagomål på skolan?", False)],
              bedomning={"forslag": "OSAKER", "skal": "Det går inte att se vad det är.", "elev": False,
                         "fraga": "Vad handlar filen om?"})
    filer = [("filer", ("a.txt", b"Text ett.", "text/plain")), ("filer", ("b.txt", b"Text tva.", "text/plain"))]
    r = lamna_in(client, mejl, filer=filer)
    assert r.status_code == 200
    fragor = [m for m in mejl if m[1] == FIL_AMNE]
    assert len(fragor) == 1, "ett mejl för hela inlämningen"
    till, amne, text = fragor[0]
    assert till == "lisa.larare@skolan.se" and text.rstrip().endswith("AI-assistenten i Autodiarium")
    lank = re.search(r"/samtal/[\w-]+", text).group(0)
    s = BeautifulSoup(client.get(lank).text, "html.parser")
    alla = s.select_one("#samtal-logg").get_text()
    assert 'Om filen "a.txt": Vad handlar filen om?' in alla and 'Om filen "b.txt"' in alla
    assert not s.select_one("#samtal-elev")
    r = client.post(lank, data={"meddelande": "Det är ett klagomål från en förälder om skolskjutsen."})
    assert "Är det ett klagomål" in BeautifulSoup(r.text, "html.parser").select_one("#samtal-logg").get_text()
    # Registratorn ser samtalet; revisorn ser inte sidan.
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/inlamningar").text, "html.parser")
    sam = s.select_one("details.li-samtal")
    assert sam and "skolskjutsen" in sam.get_text() and "AI-assistenten" in sam.get_text()
    logga_in(client, "REVISOR")
    assert client.get("/inlamningar").status_code == 403
    client.cookies.clear()
    r = client.post(lank, data={"val": "klar", "meddelande": "Det är allt."})
    s = BeautifulSoup(r.text, "html.parser")
    assert r.status_code == 200 and s.find(id="samtal-klart")
    assert not s.select_one("#samtal-avslut"), "personen avslutade: assistentens sista fråga visas inte igen"
    assert "AI" not in s.select_one("main").get_text(), "den fasta texten nämner inte AI"
    rader = _q(db, "SELECT status, vad FROM inlamning ORDER BY id")
    assert all("skolskjutsen" in x["vad"] and "Det är allt." in x["vad"] for x in rader)
    assert all(x["status"] == "BEDOMD" for x in rader), "bedömda igen; fortfarande osäkert"
    assert len([m for m in mejl if m[1] == FIL_AMNE]) == 1, "ingen ny fråga efter samtalet"
    assert client.get(lank).status_code == 404


def test_en_fil_om_en_elev_registreras_aldrig_av_sig_sjalv(env, monkeypatch, mejl):
    client, db = env
    _chatt_ai(monkeypatch, [], bedomning={"forslag": "SPARA", "skal": "Ett mejl om en elev.", "elev": True,
                                          "fraga": "Gäller det här en elev?"})
    fore = _q(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"]
    lamna_in(client, mejl, data=b"Eleven blev slagen pa rasten.", namn="mejl.txt")
    assert _q(db, "SELECT status, ai_elev FROM inlamning")[0] == {"status": "BEDOMD", "ai_elev": 1}
    assert _q(db, "SELECT COUNT(*) AS n FROM handling")[0]["n"] == fore
    from diarium.samtal import FIL_AMNE
    lank = re.search(r"/samtal/[\w-]+", next(m for m in mejl if m[1] == FIL_AMNE)[2]).group(0)
    s = BeautifulSoup(client.get(lank).text, "html.parser")
    assert s.select_one('#samtal-elev a[href="/lamna-in?val=elev"]')
    assert "Om filen \"mejl.txt\": Gäller det här en elev?" in s.select_one("#samtal-logg").get_text()
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/inlamningar").text, "html.parser")
    assert s.select_one(".li-elev") and "kan gälla en elev" in s.select_one(".li-elev").get_text()
    # Registratorn bestämmer: då gäller inte länken längre.
    h = {"X-CSRF": client.cookies.get("csrf", "")}
    iid = _q(db, "SELECT id FROM inlamning")[0]["id"]
    assert client.post(f"/api/inlamningar/{iid}/avvisa", data={"skal": "Ska anmälas till elevhälsan."}, headers=h).status_code < 300
    client.cookies.clear()
    assert client.get(lank).status_code == 404


def test_for_manga_meddelanden(env, monkeypatch, mejl):
    client, db = env
    from diarium import samtal
    _chatt_ai(monkeypatch, [("Tack.", False)] * 30,
              bedomning={"forslag": "OSAKER", "skal": "Osäkert.", "elev": False, "fraga": "Vad är det?"})
    lamna_in(client, mejl)
    lank = re.search(r"/samtal/[\w-]+", next(m for m in mejl if m[1] == samtal.FIL_AMNE)[2]).group(0)
    for i in range(samtal.MAX_SVAR - 1):
        assert client.post(lank, data={"meddelande": f"Svar {i}"}).status_code == 200
    r = client.post(lank, data={"meddelande": "Det sista."})
    s = BeautifulSoup(r.text, "html.parser")
    assert s.find(id="samtal-klart"), "efter 12 svar sparas samtalet"
    assert "Nu sparar jag samtalet" in s.select_one("#samtal-avslut").get_text()
    samtal._SENASTE.clear()
    samtal._SENASTE["testclient"] = [__import__("time").time()] * samtal.PER_TIMME
    assert client.post("/samtal/vadsomhelst", data={"meddelande": "x"}).status_code == 429
