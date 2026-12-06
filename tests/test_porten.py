"""Porten till Lämna in och hjälpen på sidan (P1–P9, docs/plan/2026-11-19_porten.md). Allt via HTTP (AGENTS.md T1),
med de som inte ska komma in (T3): elevernas adresser, andra domäner, gamla länkar och en annan webbläsare."""
import os
import re
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env  # noqa: E402,F401
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_eht_anmal import ANMALAN  # noqa: E402

LISA = "lisa.larare@birkaskolan.se"


@pytest.fixture
def mejl(monkeypatch, env):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    _satt(env[1], "eht_anmal_doman", "birkaskolan.se")
    return falsk_post(monkeypatch)


def _satt(db, nyckel, varde):
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (nyckel, varde))
    c.commit()
    c.close()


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
    # Ändrat medvetet (beslut av användaren 2026-11-23): 112-boxen är borttagen från Personalingång.
    return (s.select_one('form#porten[action="/lamna-in/porten"] input[name=epost][type=email][required]') is not None
            and not s.select_one(".anmal-fara") and not s.select_one("nav.li-val") and not s.select_one("#skapa-filer")
            and not s.select_one("#anmal-filer") and not s.select_one("#li-fraga"))


def _begar(client, epost):
    return client.post("/lamna-in/porten", data={"epost": epost})


def test_utan_porten_syns_bara_porten(env, mejl):
    client, _ = env
    for url in ("/lamna-in", "/lamna-in?val=fil", "/lamna-in?val=elev", "/lamna-in?lathund=1", "/anmal"):
        r = client.get(url)
        assert r.status_code == 200 and _ar_porten(_soup(r)), url
    # Utan porten går inget att skicka, och hjälpen svarar inte.
    for url, data in (("/lamna-in", {"epost": LISA, "vad": "Ett mejl", "riktning": "INKOMMEN", "kanal": "MEJL"}),
                      ("/anmal", {"epost": LISA, "vad": "Något hände på rasten i dag."}),
                      ("/lamna-in/fraga", {"meddelande": "Hej"})):
        r = client.post(url, data=data)
        assert r.status_code == 403 and _ar_porten(_soup(r)), url
    assert not mejl
    # Lathunden som PDF har inga uppgifter och finns kvar utan porten.
    assert client.get("/lamna-in/lathund.pdf").status_code == 200


@pytest.mark.parametrize("adress", ["anna.berg.elev@birkaskolan.se", "Anna.Berg.ELEV@Birkaskolan.se", "elev@birkaskolan.se",
                                    "elev.anna@birkaskolan.se", "anna@elev.birkaskolan.se", "ali.khan.elev@gmail.com"])
def test_elevernas_adresser_far_ingen_lank(env, mejl, adress):
    client, _ = env
    r = _begar(client, adress)
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "epost"
    s = _soup(r)
    assert _ar_porten(s) and "personal" in s.select_one("#porten-fel").get_text() and "vuxen" in s.get_text()
    assert not mejl


def test_bara_skolans_doman(env, mejl):
    client, _ = env
    for adress in ("lisa@gmail.com", "lisa.larare@birkaskolan.se.example.com", "inte en adress"):
        r = _begar(client, adress)
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "epost", adress
    assert "@birkaskolan.se" in _soup(_begar(client, "lisa@gmail.com")).select_one("#porten-fel").get_text()
    # Elevhälsans adress och namn som slutar på elev men inte .elev@ släpps fram; privat e-post nekas om domän saknas.
    assert _begar(client, "elevhalsan@birkaskolan.se").status_code == 200
    assert _begar(client, "anna.brelev@birkaskolan.se").status_code == 200
    assert not [m for m in mejl if m[0] not in ("elevhalsan@birkaskolan.se", "anna.brelev@birkaskolan.se")]
    _satt(env[1], "eht_anmal_doman", "")
    r_priv = _begar(client, "larare@gmail.com")
    assert r_priv.status_code == 400 and "privat" in r_priv.text.lower()


def test_lanken_oppnar_sidan_en_gang(env, mejl):
    client, db = env
    r = _begar(client, "Lisa.Larare@Birkaskolan.se")
    assert r.status_code == 200 and LISA in _soup(r).select_one("#porten-skickat").get_text()
    (till, amne, text), = mejl
    # Ändrat medvetet (2026-11-20, användaren): sidan heter Personalingång; adressen /lamna-in är kvar.
    assert till == LISA and amne == "Din länk till Personalingång" and "30 minuter" in text and "AI" not in text
    assert "Öppna Personalingång" in text and "Lämna in" not in text
    lank = re.search(r"/lamna-in/oppna/[\w-]+", text).group(0)
    # Bara ett hash sparas.
    kod = lank.rsplit("/", 1)[1]
    assert not [r for r in _sql(db, "SELECT * FROM porten") if kod in " ".join(str(v) for v in r.values())]
    # Att öppna länken (GET) förbrukar den inte: program som läser länkar i mejl gör det.
    for _ in range(2):
        s = _soup(client.get(lank))
        assert s.select_one(f'form[method=post][action="{lank}"] button') and "lamna_in" not in client.cookies
    r = client.post(lank, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/lamna-in"
    kaka = r.headers["set-cookie"].lower()
    assert "lamna_in=" in kaka and "httponly" in kaka and "samesite=lax" in kaka
    s = _soup(client.get("/lamna-in"))
    # Ändrat medvetet (2026-11-19, användaren): hjälpen har samma chattfönster som för den inloggade (details#chatt).
    assert s.select_one("nav.li-val") and s.select_one("details#chatt #chatt-form[data-lamna-in]") and not s.select_one("form#porten")
    # En gång.
    assert client.post(lank, follow_redirects=False).status_code == 404
    # En annan webbläsare har ingen session, och en påhittad kaka hjälper inte.
    from fastapi.testclient import TestClient
    from diarium.api import app
    annan = TestClient(app)
    assert _ar_porten(_soup(annan.get("/lamna-in")))
    annan.cookies.set("lamna_in", "pahittad")
    assert _ar_porten(_soup(annan.get("/lamna-in")))


def test_lanken_och_sessionen_gar_ut(env, mejl):
    client, db = env
    _begar(client, LISA)
    lank = re.search(r"/lamna-in/oppna/[\w-]+", mejl[-1][2]).group(0)
    _sql(db, "UPDATE porten SET lank_till = '2000-01-01T00:00:00+01:00'")
    assert client.post(lank, follow_redirects=False).status_code == 404
    porten(client, LISA)
    assert not _ar_porten(_soup(client.get("/lamna-in")))
    _sql(db, "UPDATE porten SET sess_till = '2000-01-01T00:00:00+01:00' WHERE sess_hash IS NOT NULL")
    assert _ar_porten(_soup(client.get("/lamna-in")))


def test_byt_avslutar_sessionen(env, mejl):
    client, db = env
    porten(client, LISA)
    r = client.post("/lamna-in/byt", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/lamna-in"
    assert _ar_porten(_soup(client.get("/lamna-in")))
    assert not _sql(db, "SELECT * FROM porten WHERE sess_hash IS NOT NULL")


def test_hogst_tre_lankar_i_timmen(env, mejl):
    client, _ = env
    for _ in range(3):
        assert _begar(client, LISA).status_code == 200
    r = _begar(client, LISA)
    assert r.status_code == 429 and "timme" in _soup(r).select_one("#porten-fel").get_text()
    assert len(mejl) == 3


def test_bakom_porten_ar_adressen_last_och_inget_andra_mejl(env, mejl):
    client, db = env
    porten(client, LISA)
    antal = len(mejl)
    # Ändrat medvetet (beslut av användaren 2026-11-23): användaren har redan loggat in med e-post genom porten, så
    # formulären hoppar över e-poststeget/fältet och använder den bekräftade adressen direkt (visas i #li-porten).
    s = _soup(client.get("/lamna-in?val=fil"))
    assert not s.select_one("input[name=epost]")
    assert LISA in s.select_one("#li-porten").get_text()
    assert s.select_one('form[action="/lamna-in/byt"] button')
    r = client.post("/lamna-in", data={"epost": "nagon.annan@birkaskolan.se", "vad": "Ett klagomål från en förälder",
                                       "riktning": "INKOMMEN", "kanal": "MEJL"},
                    files=[("filer", ("klagomal.txt", b"Jag vill klaga formellt pa betygen.", "text/plain"))],
                    follow_redirects=False)
    assert r.status_code == 303 and re.fullmatch(r"/lamna-in/bekrafta/[\w%-]+", r.headers["location"])
    assert "x-klart" not in {k.lower() for k in r.headers}
    s = _soup(client.get(r.headers["location"]))
    assert LISA in s.select_one("#li-verifierad").get_text()
    assert client.post(r.headers["location"]).status_code == 200
    assert {x["epost"] for x in _sql(db, "SELECT epost FROM inlamning")} == {LISA}
    # Elevvägen: inget e-poststeg; portens adress används direkt och leder till sidan där personen väljer elever och skickar.
    s = _soup(client.get("/lamna-in?val=elev"))
    assert not s.select_one('[data-steg="epost"]') and not s.select_one("input[name=epost]")
    assert LISA in s.select_one("#li-porten").get_text()
    r = client.post("/anmal", data={**ANMALAN, "epost": "nagon.annan@birkaskolan.se"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/anmal/bekrafta/"), r.text[:300]
    assert {x["epost"] for x in _sql(db, "SELECT epost FROM anmal_utkast")} == {LISA}
    # Bara kvittot för filerna har mejlats sedan porten; ingen länk för att bekräfta.
    assert [m[1] for m in mejl[antal:]] == ["Kvitto: det du lämnade in har kommit"]


def _llm(monkeypatch, svar="Ett mejl om läxor lämnar du inte in. Svara och radera det.", fel=False):
    from diarium import agent
    fragor = []

    async def ask_llm(prompt, system, schema, tank=False):
        fragor.append((prompt, system))
        if fel:
            raise RuntimeError("modellen svarar inte")
        return {"svar": svar}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    return fragor


def test_hjalpen_svarar_utan_namn_och_ar_markt_som_ai(env, mejl, monkeypatch):
    client, db = env
    _satt(db, "ai_namn", "Alba")
    from diarium import assistent
    assistent.glom()
    fragor = _llm(monkeypatch)
    porten(client, LISA)
    s = _soup(client.get("/lamna-in?val=fil"))
    # Ändrat medvetet (2026-11-19, användaren): hjälpen har samma chattfönster som för den inloggade (details#chatt).
    hj = s.select_one("details#chatt")
    assert "Fråga Alba (AI)" in hj.select_one("summary").get_text(" ", strip=True)
    assert hj.select_one('form[hx-post="/lamna-in/fraga"] textarea[name=meddelande][maxlength="2000"]')
    namn = _sql(db, "SELECT namn FROM person WHERE aktiv = 1 AND namn LIKE '% %' LIMIT 1")[0]["namn"]
    r = client.post("/lamna-in/fraga", data={"meddelande": f"Ska jag lämna in ett mejl om läxor från {namn}?"})
    assert r.status_code == 200 and "x-klart" not in {k.lower() for k in r.headers}
    s = _soup(r)
    rader = s.select("#li-fraga #chatt-logg .li-fraga-rad")
    assert [x.select_one(".li-fraga-vem").get_text(strip=True) for x in rader] == ["Du", "Alba (AI)"]
    assert "[namn]" in rader[0].get_text() and namn not in s.get_text()
    assert "lämnar du inte in" in rader[1].get_text()
    assert s.select_one("div#li-fraga > form#chatt-form") and not s.select_one("details"), "bara den inre delen byts ut"
    # Ändrat medvetet (2026-11-19, användaren: "I want the chat window to stay closed if i move to another page. Only if
    # it is already open and i change page should it stay open"): servern öppnar aldrig fönstret, inte heller när det
    # finns meddelanden. Webbläsaren minns om det var öppet (sessionStorage i app.js, test_chattens_lage_foljer_med).
    assert not _soup(client.get("/lamna-in?val=fil")).select_one("details#chatt").has_attr("open")
    assert _soup(client.get("/lamna-in?val=fil")).select("#chatt-logg .li-fraga-rad"), "meddelandena står kvar"
    # Assistenten har lathunden, men inga filer, utkast eller ärenden.
    prompt, system = fragor[-1]
    assert "Grönt: lämna inte in" in system and "Alba (AI)" in system and namn not in prompt + system
    assert "Jag vill klaga" not in system
    assert all(namn not in x["text"] for x in _sql(db, "SELECT text FROM porten_rad"))
    # Samtalet står kvar när sidan laddas om, i alla vägar.
    for url in ("/lamna-in", "/lamna-in?val=elev"):
        assert len(_soup(client.get(url)).select("details#chatt #chatt-logg .li-fraga-rad")) == 2, url


def test_hjalpen_tomt_fel_och_tak(env, mejl, monkeypatch):
    client, db = env
    porten(client, LISA)
    _llm(monkeypatch, fel=True)
    r = client.post("/lamna-in/fraga", data={"meddelande": "   "})
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "meddelande"
    r = client.post("/lamna-in/fraga", data={"meddelande": "x" * 2001})
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "meddelande"
    r = client.post("/lamna-in/fraga", data={"meddelande": "Vad är ett protokoll?"})
    assert r.status_code == 200 and "registratorn" in _soup(r).select(".li-fraga-rad")[-1].get_text()
    pid = _sql(db, "SELECT id FROM porten WHERE sess_hash IS NOT NULL")[0]["id"]
    _sql(db, "INSERT INTO porten_rad (porten_id, fran, text, skapad_at) SELECT ?, 'PERSON', 'x', '2000-01-01T00:00:00+01:00' "
             "FROM (SELECT 1 UNION ALL SELECT 2) a, (SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4 "
             "UNION ALL SELECT 5) b, (SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4) c", (pid,))
    r = client.post("/lamna-in/fraga", data={"meddelande": "En fråga till"})
    assert r.status_code == 429 and "registratorn" in _soup(r).get_text()


def test_hjalpen_tas_bort_med_sessionen(env, mejl, monkeypatch):
    client, db = env
    _llm(monkeypatch)
    porten(client, LISA)
    client.post("/lamna-in/fraga", data={"meddelande": "Vad är ett tillbud?"})
    assert _sql(db, "SELECT * FROM porten_rad")
    client.post("/lamna-in/byt")
    assert not _sql(db, "SELECT * FROM porten_rad")
    # Utgångna sessioner och länkar tas bort av rensa.
    porten(client, LISA)
    client.post("/lamna-in/fraga", data={"meddelande": "Vad är ett tillbud?"})
    _sql(db, "UPDATE porten SET sess_till = '2000-01-01T00:00:00+01:00', lank_till = '2000-01-01T00:00:00+01:00'")
    from diarium import porten as p
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    p.rensa(c)
    c.close()
    assert not _sql(db, "SELECT * FROM porten") and not _sql(db, "SELECT * FROM porten_rad")


def test_hjalpen_visar_skriver_bara_medan_fragan_skickas():
    """Granskningen 2026-11-19: "{namn} skriver …" stod kvar under svaret. Den syns bara medan formuläret skickar."""
    css = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.css"), encoding="utf-8").read()
    assert ".li-fraga-vantar { display: none;" in css
    assert ".li-fraga-form.htmx-request .li-fraga-vantar { display: inline; }" in css


def test_byt_andrar_bara_den_egna_sessionen(env, mejl):
    """P4: Byt e-postadress avslutar webbläsarens egen session och tar bort dess meddelanden, inget annat. En annan
    webbläsare (eller en inloggad revisor utan session i porten) kan inte avsluta någon annans session."""
    from fastapi.testclient import TestClient
    from diarium.api import app
    from test_ui_flows import logga_in
    client, db = env
    porten(client, LISA)
    annan = TestClient(app)
    logga_in(annan, "REVISOR")
    fore_logg = _sql(db, "SELECT COUNT(*) AS n FROM audit_logg")[0]["n"]  # efter inloggningens egen rad
    r = annan.post("/lamna-in/byt", headers={"X-CSRF": annan.cookies.get("csrf", "")}, follow_redirects=False)
    assert r.status_code == 303
    assert [x["epost"] for x in _sql(db, "SELECT epost FROM porten WHERE sess_hash IS NOT NULL")] == [LISA]
    assert _sql(db, "SELECT COUNT(*) AS n FROM audit_logg")[0]["n"] == fore_logg
    assert client.get("/lamna-in").status_code == 200 and not _ar_porten(_soup(client.get("/lamna-in")))
    client.post("/lamna-in/byt", follow_redirects=False)
    assert _sql(db, "SELECT COUNT(*) AS n FROM porten WHERE sess_hash IS NOT NULL")[0]["n"] == 0
    assert _ar_porten(_soup(client.get("/lamna-in")))


def test_inloggad_far_en_chatt_pa_lamna_in(env, mejl):
    """Användaren 2026-11-19: samma chattfönster som för den inloggade. En inloggad på Lämna in får bara ett fönster
    (inget dubbelt id), och det är Lämna in-hjälpen; på andra sidor den vanliga chatten."""
    from test_ui_flows import logga_in
    client, db = env
    logga_in(client, "ADMIN")
    porten(client, LISA)
    s = _soup(client.get("/lamna-in?val=fil"))
    assert len(s.select("#chatt")) == 1 and len(s.select("#chatt-form")) == 1
    assert s.select_one('details#chatt > summary img.chatt-ansikte') and s.select_one("#chatt-form[data-lamna-in]")
    s = _soup(client.get("/"))
    assert s.select_one("details#chatt #chatt-form[action='/api/chat']") and not s.select_one("[data-lamna-in]")


def test_chattens_lage_foljer_med_till_nasta_sida():
    """Användaren 2026-11-19: stängd chatt förblir stängd på nästa sida, öppen förblir öppen. Lämna in-chatten minns det
    i fliken (sessionStorage), och glömmer det när personen byter e-postadress."""
    js = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    k = js.index("form.hasAttribute('data-lamna-in')")
    del_ = js[k:k + 1200]
    assert "LI_OPPEN = 'diarium-li-chatt-oppen'" in del_
    assert "d.open = sessionStorage.getItem(LI_OPPEN) === '1'" in del_
    assert "sessionStorage.setItem(LI_OPPEN, d.open ? '1' : '0')" in del_
    assert "getElementById('li-porten')" in del_ and "removeItem(LI_OPPEN)" in del_
    tpl = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "templates", "_li_fraga.html"),
               encoding="utf-8").read()
    assert "{% if hjalp.rader %} open{% endif %}" not in tpl


def test_sidan_heter_personalingang_med_lamna_in_och_hamta_uppgifter(env, mejl):
    """Användaren 2026-11-20: sidan Lämna in heter Personalingång, eftersom personalen också hämtar uppgifter där
    (tjänstebegäran). Två delar: Lämna in (en elev, ett mejl eller dokument) och Hämta uppgifter (be om uppgifter,
    dina begäranden). Adressen /lamna-in är kvar, så att gamla länkar fungerar."""
    client, _ = env
    s = _soup(client.get("/lamna-in"))
    assert s.select_one("form#porten") and "Personalingång" in s.title.get_text()
    r = _begar(client, LISA)
    lank = re.search(r"/lamna-in/oppna/[\w-]+", mejl[-1][2]).group(0)
    s = _soup(client.get(lank))
    assert s.select_one("#porten-oppna").get_text(strip=True) == "Öppna Personalingång"
    client.post(lank)
    s = _soup(client.get("/lamna-in"))
    # Ändrat medvetet (beslut av användaren 2026-12-06, G52): fliken börjar alltid med Autodiarium, sedan sidans namn.
    assert s.title.get_text().startswith("Autodiarium - Personalingång")
    assert s.select_one("h1").get_text(strip=True) == "Personalingång"
    lamna, hamta = s.select_one("#li-lamna"), s.select_one("#li-hamta")
    # Ändrat medvetet (beslut av användaren 2026-11-23): Registrera uppgifter (Kränkning, Olycksfall, Handling) och Hämta uppgifter.
    assert lamna.select_one("h2").get_text(strip=True) == "Registrera uppgifter"
    assert (lamna.select_one('a#li-val-elev[href="/lamna-in?val=elev"]')
            and lamna.select_one('a#li-val-olycka[href="/lamna-in?val=olycka"]')
            and lamna.select_one('a#li-val-fil[href="/lamna-in?val=fil"]'))
    assert hamta.select_one("h2").get_text(strip=True) == "Hämta uppgifter"
    assert hamta.select_one('a#li-val-tjanst[href="/lamna-in?val=tjanst"]')
    assert hamta.select_one('a#li-val-mina[href="/lamna-in?val=mina"]').get_text(" ", strip=True).startswith("Dina begäranden")
    # Inloggningssidan pekar dit med det nya namnet.
    inl = _soup(client.get("/inlogg")).select_one('a[href="/lamna-in"]')
    assert inl and inl.get_text(strip=True) == "Personalingång"
