"""En sida för att lämna in (E1, E2, E3 i docs/plan/2026-11-19_en_sida_samtal_notiser.md): valet först, /anmal leder
till elevvägen, filer i elevvägen blir inkomna handlingar i elevens ärende, och ingen text för den som lämnar in
nämner AI. Allt via HTTP (AGENTS.md T1)."""
import os
import re
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in  # noqa: E402,F401
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_eht_anmal import ANMALAN  # noqa: E402


@pytest.fixture(autouse=True)
def _genom_porten(env):
    """Ändrat medvetet (2026-11-19, P1 och P5 i docs/plan/2026-11-19_porten.md): sidan finns bakom porten. Varje test går
    först igenom porten med anmälarens adress, över HTTP. Porten själv prövas i test_porten.py."""
    porten(env[0], ANMALAN["epost"])


@pytest.fixture
def mejl(monkeypatch):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    return falsk_post(monkeypatch)


def _satt(db, nyckel, varde):
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (nyckel, varde))
    c.commit()
    c.close()


def _utan_ai(s):
    # Ändrat medvetet (2026-11-19, P6): hjälpen på sidan är tydligt en AI, som användaren bad om.
    # Ändrat medvetet (beslut av användaren 2026-12-04, PT3): granskningsknappen på anmälningsformuläret är tydligt
    # märkt som AI (AI-förordningen art. 50.1). All annan text nämner inte AI (E3).
    main = s.select_one("main")
    assert main is not None
    hjalpen = main.select_one("details#chatt")  # samma fönster som den inloggades chatt (2026-11-19)
    if hjalpen:
        assert "AI" in hjalpen.extract().select_one("summary").get_text()
    granska = main.select_one("[data-anmal-granska-del]")
    if granska:
        assert "AI" in granska.extract().get_text()
    return "AI" not in main.get_text() and "AI-stöd" not in main.get_text()


def test_valet_forst_och_anmal_leder_till_elevvagen(env, mejl):
    client, db = env
    s = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    # Ändrat medvetet (2026-11-20, TJ1 i docs/plan/2026-11-19_tjanstebehov.md): ett tredje val, uppgifter för arbetet.
    # Ändrat medvetet (2026-11-20, användaren: Personalingång): Dina begäranden är ett fjärde val, under Hämta uppgifter.
    # Ändrat medvetet (beslut av användaren 2026-11-23): Registrera uppgifter har Kränkning, Olycksfall och Handling;
    # 112-boxen och "Sidan är för skolans..." är borttagna.
    # Ändrat medvetet (P1-IMP-01): fjärde kortet Oro för barn eller elev (/lamna-in?val=oro) tillagt under Registrera uppgifter.
    # Ändrat medvetet (beslut av användaren 2026-12-04, KP1): femte kortet Klagomål (/lamna-in?val=klagomal) tillagt under Registrera uppgifter.
    # Ändrat medvetet (beslut av användaren 2026-12-06, OF1): sjätte kortet Omhändertaget föremål (/lamna-in?val=foremal) tillagt under Registrera uppgifter.
    # Ändrat medvetet (beslut av användaren 2026-12-07, TA1): sjunde kortet Tjänsteanteckning (/lamna-in?val=anteckning) tillagt under Registrera uppgifter.
    assert [a["href"] for a in s.select("nav.li-val a")] == ["/lamna-in?val=elev", "/lamna-in?val=oro",
                                                            "/lamna-in?val=olycka", "/lamna-in?val=fil",
                                                            "/lamna-in?val=klagomal", "/lamna-in?val=foremal",
                                                            "/lamna-in?val=anteckning",
                                                            "/lamna-in?val=tjanst", "/lamna-in?val=mina"]
    assert not s.select_one(".anmal-fara") and "112" not in s.get_text() and _utan_ai(s)
    r = client.get("/anmal", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/lamna-in?val=elev"
    s = BeautifulSoup(client.get("/anmal").text, "html.parser")
    assert s.select_one('form[action="/anmal"][enctype="multipart/form-data"] input#anmal-filer[type=file][multiple]')
    assert s.select_one('a#anmal-byt[href="/lamna-in"]') and _utan_ai(s)
    # Inloggningssidan har en länk, inte två.
    s = BeautifulSoup(client.get("/inlogg").text, "html.parser")
    assert s.select('a[href="/lamna-in"]') and not s.select('a[href="/anmal"]')


def test_bara_en_vag_eller_ingen(env, mejl):
    client, db = env
    _satt(db, "eht_anmalan", "av")
    s = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    assert not s.select_one("nav.li-val") and s.select_one("#skapa-filer") and not s.select_one("#li-anmal")
    assert client.get("/lamna-in?val=elev").status_code == 404 and client.get("/anmal").status_code == 404
    _satt(db, "lamna_in", "av")
    assert client.get("/lamna-in").status_code == 404


def test_filer_i_elevvagen_blir_handlingar_i_arendet(env, mejl):
    client, db = env
    from diarium import eht
    from diarium.eht_utkast import BEKRAFTA_AMNE
    r = client.post("/anmal", data=ANMALAN, files=[("filer", ("skarmbild_vera.png", b"\x89PNG fake", "image/png")),
                                                    ("filer", ("mejl.txt", b"Ett mejl om det som hande.", "text/plain"))],
                    follow_redirects=False)
    # Ändrat medvetet (2026-11-19, P5): porten har bekräftat adressen, så sidan där anmälaren skickar kommer direkt.
    assert r.status_code == 303, r.text[:300]
    assert not [m for m in mejl if m[1] == BEKRAFTA_AMNE]
    lank = r.headers["location"]
    s = BeautifulSoup(client.get(lank).text, "html.parser")
    assert "skarmbild_vera.png" in s.select_one("#anmal-bifogat").get_text()
    assert not s.select_one("input[type=file]"), "filerna är redan sparade med utkastet"
    r = client.post(lank, data=ANMALAN)
    assert r.status_code == 200
    s = BeautifulSoup(r.text, "html.parser")
    nr = s.find(id="anmal-nr").get_text()
    assert _utan_ai(s)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    aid = c.execute("SELECT id FROM arende WHERE arende_nr = ?", (nr,)).fetchone()[0]
    h = c.execute("SELECT id, beskrivning, riktning, upprattad_av, avsandare, kanal FROM handling WHERE arende_id = ? AND beskrivning = "
                  "'Fil bifogad till en anmälan' ORDER BY id", (aid,)).fetchall()
    anm = c.execute("SELECT upprattad_av FROM handling WHERE arende_id = ? AND beskrivning = 'Anmälan till elevhälsan'", (aid,)).fetchone()
    # Ändrat medvetet (beslut av användaren 2026-11-23): personalens anmälan och bilagor är UPPRATTAD via PERSONALPORTAL.
    assert len(h) == 2 and all(x["riktning"] == "UPPRATTAD" and x["upprattad_av"] == anm[0] and x["avsandare"] is None
                               and x["kanal"] == "PERSONALPORTAL" for x in h), "samma upprättare som anmälan"
    assert c.execute("SELECT COUNT(*) FROM anmal_fil").fetchone()[0] == 0, "utkastets filer är borttagna"
    # Elevhälsan ser filen i ärendet; revisorn ser inte namnet i diariet, och den publika listan visar den inte.
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get(f"/eht/arenden/{aid}").text, "html.parser")
    lankar = [a for a in s.select("#handlingar a[href^='/eht/filer/']") if a.get_text() == "Fil bifogad till en anmälan"]
    assert len(lankar) == 2
    assert b"Ett mejl om det som hande." in [client.get(a["href"]).content for a in lankar][1]
    logga_in(client, "REVISOR")
    assert "skarmbild_vera" not in client.get("/diarium").text
    client.cookies.clear()
    assert "skarmbild_vera" not in client.get("/oppet").text and "Fil bifogad" not in client.get("/oppet").text


def test_for_manga_filer_i_elevvagen(env, mejl):
    client, db = env
    from diarium.eht import ANMAL_MAX_FILER
    filer = [("filer", (f"f{i}.txt", b"x", "text/plain")) for i in range(ANMAL_MAX_FILER + 1)]
    r = client.post("/anmal", data=ANMALAN, files=filer)
    assert r.status_code == 400 and "Bifoga högst" in r.text
    s = BeautifulSoup(r.text, "html.parser")
    assert s.select_one("#fel-filer") and "Välj filerna igen" in s.select_one("#anmal-filer-hjalp").get_text()
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM anmal_fil").fetchone()[0] == 0
