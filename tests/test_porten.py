"""Porten till Lämna in och hjälpen på sidan (P1–P9, G54, docs/plan/2026-11-19_porten.md).
Allt via HTTP (AGENTS.md T1), med de som inte ska komma in (T3)."""
import json
import os
import re
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_eht_anmal import ANMALAN  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

LISA = "lisa.larare@exempelskolan.se"


@pytest.fixture
def mejl(monkeypatch, env):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    _satt(env[1], "eht_anmal_doman", "exempelskolan.se")
    return falsk_post(monkeypatch)


def _satt(db, nyckel, varde):
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (nyckel, varde))
    c.commit(); c.close()


def _sql(db, sql, args=()):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        rader = [dict(r) for r in c.execute(sql, args)]
        c.commit()
        return rader
    finally:
        c.close()


def _soup(r):
    return BeautifulSoup(r.text, "html.parser")


def _ar_porten(s):
    return (s.select_one('form#porten[action="/lamna-in/porten"] input[name=epost][type=email][required]') is not None
            and not s.select_one(".anmal-fara") and not s.select_one("nav.li-val") and not s.select_one("#skapa-filer")
            and not s.select_one("#anmal-filer") and not s.select_one("#li-fraga"))


def _begar(client, epost):
    return client.post("/lamna-in/porten", data={"epost": epost})


def _llm(monkeypatch, svar="Ett mejl om läxor lämnar du inte in. Svara och radera det.", fel=False, verktyg=None):
    from diarium import chatt
    fragor, tur = [], list(verktyg or [])

    async def anropa_llm(messages, tools):
        fragor.append((messages[-1]["content"], messages[0]["content"]))
        if fel:
            raise RuntimeError("modellen svarar inte")
        if tur:
            nu = tur.pop(0)
            return {"content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {
                "name": nu["name"], "arguments": json.dumps(nu["arguments"])}}]}
        return {"content": svar, "tool_calls": None}
    monkeypatch.setattr(chatt, "anropa_llm", anropa_llm)
    return fragor


def test_chattens_lage_foljer_med_till_nasta_sida():
    """Statisk kontroll av app.js och _li_fraga.html / _chatt.html (G54)."""
    js = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    k = js.index("const portenId = document.getElementById('chatt')")
    del_ = js[k:k + 2800]
    assert "const lager = inlogg ? localStorage : sessionStorage;" in del_
    assert "const nyckelSuffix = inlogg || (portenId ? 'porten-' + portenId : 'flik');" in del_
    assert "getElementById('li-porten')" in del_ and del_.count("rensaPorten") >= 2 and "sessionStorage.removeItem(k)" in del_
    tpl = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "templates", "_li_fraga.html"), encoding="utf-8").read()
    assert '{% set chatt_lage = "porten" %}{% include "_chatt.html" %}' in tpl
    chatt = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "templates", "_chatt.html"), encoding="utf-8").read()
    assert "data-porten=" in chatt and "data-minns=" in chatt


def test_porten_sparr_elever_doman_lank_utgang_byt_grans_och_namn(env, mejl):
    """Utan porten, spärrade elevadresser, domänregler, engångslänk/kaka/annan klient, utgång, byt, 3/h-gräns och Personalingång."""
    from diarium.api import app
    client, db = env

    # 1. Utan porten syns bara porten; POST ger 403; lathund.pdf är öppen.
    for url in ("/lamna-in", "/lamna-in?val=fil", "/lamna-in?val=elev", "/lamna-in?lathund=1", "/anmal"):
        r = client.get(url)
        assert r.status_code == 200 and _ar_porten(_soup(r)), url
    assert "Personalingång" in _soup(client.get("/lamna-in")).title.get_text()
    for url, data in (("/lamna-in", {"epost": LISA, "vad": "Ett mejl", "riktning": "INKOMMEN", "kanal": "MEJL"}),
                      ("/anmal", {"epost": LISA, "vad": "Något hände på rasten i dag."}),
                      ("/lamna-in/chat", {"fraga": "Hej"})):
        r = client.post(url, data=data)
        assert r.status_code == 403 and _ar_porten(_soup(r)), url
    assert not mejl and client.get("/lamna-in/lathund.pdf").status_code == 200

    # 2. Elevernas adresser får ingen länk.
    for adress in ("anna.berg.elev@exempelskolan.se", "Anna.Berg.ELEV@Exempelskolan.se", "elev@exempelskolan.se",
                   "elev.anna@exempelskolan.se", "anna@elev.exempelskolan.se", "ali.khan.elev@gmail.com"):
        r = _begar(client, adress)
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "epost", adress
        s = _soup(r)
        assert _ar_porten(s) and "personal" in s.select_one("#porten-fel").get_text() and "vuxen" in s.get_text()
    assert not mejl

    # 3. Domänkrav + icke-elevadresser med "elev" + privat e-post utan domän.
    for adress in ("lisa@gmail.com", "lisa.larare@exempelskolan.se.example.com", "inte en adress"):
        r = _begar(client, adress)
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "epost", adress
    assert "@exempelskolan.se" in _soup(_begar(client, "lisa@gmail.com")).select_one("#porten-fel").get_text()
    assert _begar(client, "elevhalsan@exempelskolan.se").status_code == 200
    assert _begar(client, "anna.brelev@exempelskolan.se").status_code == 200
    assert not [m for m in mejl if m[0] not in ("elevhalsan@exempelskolan.se", "anna.brelev@exempelskolan.se")]
    _satt(db, "eht_anmal_doman", "")
    r_priv = _begar(client, "larare@gmail.com")
    assert r_priv.status_code == 400 and "privat" in r_priv.text.lower()
    _satt(db, "eht_anmal_doman", "exempelskolan.se")

    # 4. Engångslänk öppnar sidan en gång, HttpOnly-kaka, hash i DB, annan webbläsare nekas, nya sidnamnet Personalingång.
    mejl.clear()
    r = _begar(client, "Lisa.Larare@Exempelskolan.se")
    assert r.status_code == 200 and LISA in _soup(r).select_one("#porten-skickat").get_text()
    (till, amne, text), = mejl
    assert till == LISA and amne == "Din länk till Personalingång" and "30 minuter" in text and "AI" not in text
    assert "Öppna Personalingång" in text and "Lämna in" not in text
    lank = re.search(r"/lamna-in/oppna/[\w-]+", text).group(0)
    kod = lank.rsplit("/", 1)[1]
    assert not [row for row in _sql(db, "SELECT * FROM porten") if kod in " ".join(str(v) for v in row.values())]
    for _ in range(2):
        s_g = _soup(client.get(lank))
        assert s_g.select_one(f'form[method=post][action="{lank}"] button') and "lamna_in" not in client.cookies
        assert s_g.select_one("#porten-oppna").get_text(strip=True) == "Öppna Personalingång"
    r_p = client.post(lank, follow_redirects=False)
    assert r_p.status_code == 303 and r_p.headers["location"] == "/lamna-in"
    kaka = r_p.headers["set-cookie"].lower()
    assert "lamna_in=" in kaka and "httponly" in kaka and "samesite=lax" in kaka
    s_in = _soup(client.get("/lamna-in"))
    assert s_in.select_one("nav.li-val") and s_in.select_one('details#chatt #chatt-form[action="/lamna-in/chat"]') and not s_in.select_one("form#porten")
    assert s_in.title.get_text().startswith("Autodiarium - Personalingång") and s_in.select_one("h1").get_text(strip=True) == "Personalingång"
    lamna, hamta = s_in.select_one("#li-lamna"), s_in.select_one("#li-hamta")
    assert lamna.select_one("h2").get_text(strip=True) == "Registrera uppgifter"
    assert (lamna.select_one('a#li-val-elev[href="/lamna-in?val=elev"]')
            and lamna.select_one('a#li-val-olycka[href="/lamna-in?val=olycka"]')
            and lamna.select_one('a#li-val-fil[href="/lamna-in?val=fil"]'))
    assert hamta.select_one("h2").get_text(strip=True) == "Hämta uppgifter"
    assert hamta.select_one('a#li-val-tjanst[href="/lamna-in?val=tjanst"]')
    # Ändrat medvetet (PU5, beslut av användaren 2026-12-07): kortet #li-val-mina är nu personalens permanenta arbetsyta "Min sida — uppgifter och ärenden".
    assert hamta.select_one('a#li-val-mina[href="/lamna-in?val=mina"]').get_text(" ", strip=True).startswith("Min sida")
    inl = _soup(client.get("/inlogg")).select_one('a[href="/lamna-in"]')
    assert inl and inl.get_text(strip=True) == "Personalingång"
    assert client.post(lank, follow_redirects=False).status_code == 404
    annan = TestClient(app)
    assert _ar_porten(_soup(annan.get("/lamna-in")))
    annan.cookies.set("lamna_in", "pahittad")
    assert _ar_porten(_soup(annan.get("/lamna-in")))

    # 5. Byt avslutar sessionen; utgången länk och session ger 404/porten.
    r_byt = client.post("/lamna-in/byt", follow_redirects=False)
    assert r_byt.status_code == 303 and r_byt.headers["location"] == "/lamna-in"
    assert _ar_porten(_soup(client.get("/lamna-in"))) and not _sql(db, "SELECT * FROM porten WHERE sess_hash IS NOT NULL")

    _begar(client, LISA)
    lank2 = re.search(r"/lamna-in/oppna/[\w-]+", mejl[-1][2]).group(0)
    _sql(db, "UPDATE porten SET lank_till = '2000-01-01T00:00:00+01:00'")
    assert client.post(lank2, follow_redirects=False).status_code == 404
    porten(client, LISA)
    assert not _ar_porten(_soup(client.get("/lamna-in")))
    _sql(db, "UPDATE porten SET sess_till = '2000-01-01T00:00:00+01:00' WHERE sess_hash IS NOT NULL")
    assert _ar_porten(_soup(client.get("/lamna-in")))

    # 6. Högst tre länkar i timmen per adress.
    mejl.clear()
    ny_adr = "erik.larare@exempelskolan.se"
    for _ in range(3):
        assert _begar(client, ny_adr).status_code == 200
    r4 = _begar(client, ny_adr)
    assert r4.status_code == 429 and "timme" in _soup(r4).select_one("#porten-fel").get_text() and len(mejl) == 3


def test_bakom_porten_last_adress_och_inloggad_chatt(env, mejl):
    """Adressen bakom porten är låst för både fil och elev (inget andra mejl); inloggad får bara ett chattfönster."""
    client, db = env
    porten(client, LISA)
    antal = len(mejl)
    s = _soup(client.get("/lamna-in?val=fil"))
    assert not s.select_one("input[name=epost]") and LISA in s.select_one("#li-porten").get_text() and s.select_one('form[action="/lamna-in/byt"] button')
    r = client.post("/lamna-in", data={"epost": "nagon.annan@exempelskolan.se", "vad": "Ett klagomål från en förälder",
                                       "riktning": "INKOMMEN", "kanal": "MEJL"},
                    files=[("filer", ("klagomal.txt", b"Jag vill klaga formellt pa betygen.", "text/plain"))], follow_redirects=False)
    assert r.status_code == 303 and re.fullmatch(r"/lamna-in/bekrafta/[\w%-]+", r.headers["location"])
    assert "x-klart" not in {k.lower() for k in r.headers}
    assert LISA in _soup(client.get(r.headers["location"])).select_one("#li-verifierad").get_text()
    assert client.post(r.headers["location"]).status_code == 200
    assert {x["epost"] for x in _sql(db, "SELECT epost FROM inlamning")} == {LISA}

    s_el = _soup(client.get("/lamna-in?val=elev"))
    assert not s_el.select_one('[data-steg="epost"]') and not s_el.select_one("input[name=epost]") and LISA in s_el.select_one("#li-porten").get_text()
    r_el = client.post("/anmal", data={**ANMALAN, "epost": "nagon.annan@exempelskolan.se"}, follow_redirects=False)
    assert r_el.status_code == 303 and r_el.headers["location"].startswith("/anmal/bekrafta/")
    assert {x["epost"] for x in _sql(db, "SELECT epost FROM anmal_utkast")} == {LISA}
    assert [m[1] for m in mejl[antal:]] == ["Kvitto: det du lämnade in har kommit"]

    # Inloggad användare i Personalingången får ett enda chattfönster (portens), och diariets på /.
    logga_in(client, "ADMIN")
    s_in = _soup(client.get("/lamna-in?val=fil"))
    assert len(s_in.select("#chatt")) == 1 and len(s_in.select("#chatt-form")) == 1
    assert s_in.select_one('details#chatt > summary img.chatt-ansikte') and s_in.select_one('#chatt-form[action="/lamna-in/chat"]')
    assert s_in.select_one("details#chatt")["data-porten"]
    s_hem = _soup(client.get("/"))
    assert s_hem.select_one("details#chatt #chatt-form[action='/api/chat']") and not s_hem.select_one("details#chatt[data-porten]")


def test_hjalpen_svar_verktyg_fel_tak_och_rensa(env, mejl, monkeypatch):
    """Personalingångens AI-hjälp: namntvätt, verktyg (visa_sida + fyll_i_falt), tomt/fel/tak (400/500/429) och rensa."""
    from diarium import assistent, porten as p
    client, db = env
    _satt(db, "ai_namn", "Alba")
    assistent.glom()
    fragor = _llm(monkeypatch)
    porten(client, LISA)

    # 1. Svar utan namn, märkt som AI, sparas tvättat i porten_rad.
    hj = _soup(client.get("/lamna-in?val=fil")).select_one("details#chatt")
    assert "Fråga Alba (AI)" in hj.select_one("summary").get_text(" ", strip=True)
    assert hj.select_one('form[action="/lamna-in/chat"] textarea[name=fraga][maxlength="2000"]')
    assert hj.select_one("#li-fraga-hjalp") and "lagwiki" in hj.select_one("#li-fraga-hjalp").get_text().lower()
    namn = _sql(db, "SELECT namn FROM person WHERE aktiv = 1 AND namn LIKE '% %' LIMIT 1")[0]["namn"]
    r = client.post("/lamna-in/chat", data={"fraga": f"Ska jag lämna in ett mejl om läxor från {namn}?", "sida": "/lamna-in?val=fil"})
    assert r.status_code == 200 and "x-klart" not in {k.lower() for k in r.headers}
    assert "ai-markering" in r.text and "lämnar du inte in" in r.text and namn not in r.text
    rader_p = _sql(db, "SELECT fran, text FROM porten_rad ORDER BY id")
    assert [x["fran"] for x in rader_p] == ["PERSON", "AI"] and rader_p[0]["text"].startswith("Ska jag lämna in")
    assert all(namn not in x["text"] for x in rader_p)
    prompt, system = fragor[-1]
    assert "Grönt: lämna inte in" in system and "Alba (AI)" in system and namn not in prompt + system and "Jag vill klaga" not in system

    # 2. G54: visa_sida & fyll_i_falt (och avvisar påhittat fält samt otillåtna adresser).
    _llm(monkeypatch, svar="Här är ett förslag.", verktyg=[
        {"name": "visa_sida", "arguments": {"lank": "/lamna-in?val=oro"}},
        {"name": "fyll_i_falt", "arguments": {"falt": "vad", "text": "Elevens frånvaro har ökat sedan i höstas."}}])
    r_v = client.post("/lamna-in/chat", data={"fraga": "Hjälp mig fylla i orosanmälan",
                                              "falt": json.dumps([{"namn": "vad", "etikett": "Vad har hänt?"}])})
    assert r_v.status_code == 200 and 'data-visa="/lamna-in?val=oro"' in r_v.text
    fyll = _soup(r_v).select_one("form.chatt-fyll")
    assert fyll and fyll["data-falt"] == "vad" and "ökat sedan i höstas" in fyll.get_text()
    _llm(monkeypatch, svar="Okej.", verktyg=[{"name": "fyll_i_falt", "arguments": {"falt": "påhittat", "text": "x"}}])
    assert not _soup(client.post("/lamna-in/chat", data={"fraga": "Fyll i", "falt": json.dumps([{"namn": "vad"}])})).select_one("form.chatt-fyll")
    for lank in ("//ont.se/x", "/lamna-in?val=olycksfall"):
        _llm(monkeypatch, svar="Nej.", verktyg=[{"name": "visa_sida", "arguments": {"lank": lank}}])
        assert "data-visa" not in client.post("/lamna-in/chat", data={"fraga": "Öppna"}).text, lank

    # 3. Tomt/för långt 400, modellfel 500, och frågetak 429.
    _llm(monkeypatch, fel=True)
    for data in ({"fraga": "   "}, {"fraga": "x" * 2001}):
        r_b = client.post("/lamna-in/chat", data=data)
        assert r_b.status_code == 400 and r_b.headers.get("X-Fel-Falt") == "fraga"
    r_500 = client.post("/lamna-in/chat", data={"fraga": "Vad är ett protokoll?"})
    assert r_500.status_code == 500 and "registratorn" in r_500.text
    pid = _sql(db, "SELECT id FROM porten WHERE sess_hash IS NOT NULL")[0]["id"]
    _sql(db, "INSERT INTO porten_rad (porten_id, fran, text, skapad_at) SELECT ?, 'PERSON', 'x', '2000-01-01T00:00:00+01:00' "
             "FROM (SELECT 1 UNION ALL SELECT 2) a, (SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4 "
             "UNION ALL SELECT 5) b, (SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4) c", (pid,))
    r_429 = client.post("/lamna-in/chat", data={"fraga": "En fråga till"})
    assert r_429.status_code == 429 and "registratorn" in r_429.text

    # 4. Rader tas bort med byt och vid porten.rensa().
    client.post("/lamna-in/byt")
    assert not _sql(db, "SELECT * FROM porten_rad")
    _llm(monkeypatch)
    porten(client, LISA)
    client.post("/lamna-in/chat", data={"fraga": "Vad är ett tillbud?"})
    assert _sql(db, "SELECT * FROM porten_rad")
    _sql(db, "UPDATE porten SET sess_till = '2000-01-01T00:00:00+01:00', lank_till = '2000-01-01T00:00:00+01:00'")
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    p.rensa(c)
    c.close()
    assert not _sql(db, "SELECT * FROM porten") and not _sql(db, "SELECT * FROM porten_rad")
