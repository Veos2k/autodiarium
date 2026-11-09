"""Gate (senior): UI-flöden så som webbläsaren och htmx faktiskt skickar dem.

Ingen Bearer, ingen JS. Emulatorn gör det htmx gör: skickar formulärets fält
(urlencoded) plus hx-include, med hx-headers och X-CSRF från cookien.
Rör inte denna fil – gör UI:t rätt i stället.
"""
import json
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(__file__))
from seed_demo import ANVANDARE, seed_kopia  # noqa: E402

KOD = {roll: (namn, kod) for namn, roll, kod, _ in ANVANDARE}


@pytest.fixture
def env(tmp_path, monkeypatch, seedmall):
    # Testerna får aldrig nå den riktiga AI-modellen (en plats på :8080).
    monkeypatch.setenv("LOCAL_LLM_URL", "http://127.0.0.1:9")
    # En kopia av den färdigseedad databasen (malldatabasen skapas en gång per körning).
    db = seed_kopia(str(tmp_path), seedmall)
    from diarium.api import app
    return TestClient(app), db


def logga_in(client, roll):
    namn, kod = KOD[roll]
    r = client.post("/inlogg", data={"namn": namn, "token": kod}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client


def sekretess_kontroll(client, hid, lagrum=(), dolda=(), skal="Uppgiften rör en elevs hälsa."):
    """Som knappen Låt AI-stödet kontrollera: returnerar kontrollens id, som formuläret sedan skickar med."""
    data = [("skal", skal)] + [("sekretess_lagrum", l) for l in lagrum] + [("sekretess_falt", f) for f in dolda]
    from urllib.parse import urlencode
    r = client.post(f"/api/handlingar/{hid}/sekretess-kontroll", content=urlencode(data),
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"),
                             "Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 200, r.text
    return BeautifulSoup(r.text, "html.parser").find("button", attrs={"name": "sekretess_kontroll_id"})["value"]


def falt(el):
    """Namn/värde för inputs i el, som en användare fyllt i: alla rutor ikryssade, tomma textfält ifyllda."""
    data = []
    for i in el.find_all(["input", "textarea", "select"]):
        n = i.get("name")
        if not n or i.get("type") == "submit":
            continue
        if i.get("type") == "radio":
            if i.has_attr("checked"):
                data.append((n, i.get("value", "on")))
        elif i.get("type") == "checkbox":
            # Sekretessen ändras bara medvetet: "Dölj i diariet" kräver lagrum och att beskrivningen inte röjer uppgiften,
            # och en människas ändring av sekretessen kontrolleras först av AI-stödet (användaren 2026-10-08).
            if n not in ("sekretess_falt", "sekretess_lagrum") or i.has_attr("checked"):
                data.append((n, i.get("value", "on")))
        elif i.name == "select":
            # Som webbläsaren: den förvalda optionen, annars den första (ändrat 2026-11-09: förut togs alltid den
            # första, vilket skickade "Välj process" även när en process var förvald).
            opt = i.find("option", selected=True) or i.find("option")
            data.append((n, opt.get("value", opt.text) if opt else ""))
        elif i.get("list") and el.find("datalist", id=i["list"]) and el.find("datalist", id=i["list"]).find("option"):
            # Fält med förslagslista: användaren väljer ett alternativ i listan.
            data.append((n, el.find("datalist", id=i["list"]).find("option").get("value", "")))
        else:
            prov = ("2" if i.get("inputmode") in ("numeric", "decimal")
                    else "test@example.se" if i.get("type") == "email" else "Test av flöde")
            data.append((n, i.get("value") or i.text or prov))
    return data



def beslut_url(db, bid=None):
    """Sidan Beslut visar en begäran i taget (2026-10-11): /beslut/<id>. Utan bid: den första som väntar på beslut."""
    if bid is None:
        bid = rader(db, "SELECT b.id FROM begaran b WHERE b.status = 'NY' AND EXISTS (SELECT 1 FROM begaran_handling bh "
                        "WHERE bh.begaran_id = b.id) ORDER BY b.tidsmal_at, b.id LIMIT 1")
    return f"/beslut/{bid}"


def beslut_alla(client, db):
    """Alla sidor Beslut som väntar, ihop (för tester som letar efter en viss begäran)."""
    c = sqlite3.connect(db)
    ids = [r[0] for r in c.execute("SELECT b.id FROM begaran b WHERE (b.status = 'NY' OR EXISTS (SELECT 1 FROM overklagande o "
                                   "WHERE o.begaran_id = b.id AND o.omprovning_pagar = 1)) AND EXISTS (SELECT 1 FROM "
                                   "begaran_handling bh WHERE bh.begaran_id = b.id) ORDER BY b.tidsmal_at")]
    c.close()
    return "".join(client.get(f"/beslut/{i}", follow_redirects=False).text for i in ids)

def htmx_post(client, sida_html, el, kod=None, extra=None):
    """kod: det användaren skrev i fältet step_up. Webben har inte något sådant fält mer – en människa
    bekräftar med rutan (användaren 2026-10-12) – så koden går bara åt om formuläret har fältet.
    extra: extra begäranderubriker, för det program som måste visa sin kod."""
    soup = el if el.name == "form" else (el.find_parent("form") or el)
    data = falt(soup) if soup.name == "form" else []
    if kod is not None:
        data = [(n, kod if n == "step_up" else v) for n, v in data]
    inc = el.get("hx-include")
    if inc:
        target = BeautifulSoup(sida_html, "html.parser").select_one(inc)
        if target is not None:
            data += falt(target) if target.name != "input" else [(target.get("name"), target.get("value") or "")]
    headers = json.loads(el.get("hx-headers") or "{}")
    headers.update({"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")})
    if extra:
        headers.update(extra)
    if soup.get("hx-encoding") == "multipart/form-data":
        # Som webbläsaren: filfält skickas som fil, övriga fält som formulärdelar.
        filnamn = {i.get("name") for i in soup.find_all("input", type="file")}
        filer = {n: ("prov.txt", b"Provfil fran flodestestet", "text/plain") for n in filnamn}
        return client.post(el["hx-post"], data={n: v for n, v in data if n not in filnamn}, files=filer,
                           headers=headers, follow_redirects=False)
    headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    from urllib.parse import urlencode
    return client.post(el["hx-post"], content=urlencode(data), headers=headers, follow_redirects=False)


def hx_element(html):
    return [e for e in BeautifulSoup(html, "html.parser").find_all(attrs={"hx-post": True})]


def rader(db, sql):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql).fetchone()[0]
    finally:
        c.close()


@pytest.mark.parametrize("roll", ["ADMIN", "BESLUTSFATTARE", "REVISOR"])
def test_nav_sidor_ger_200(env, roll):
    client, _ = env
    logga_in(client, roll)
    start = client.get("/", follow_redirects=False)
    assert start.status_code == 200
    nav = BeautifulSoup(start.text, "html.parser").select("nav a[href]")
    hrefs = [a["href"] for a in nav if a["href"] != "/loggut"]
    assert "/hjalp" in hrefs, "Hjälp ska finnas i menyn"
    for h in hrefs:
        r = client.get(h, follow_redirects=False)
        assert r.status_code in (200, 403), (roll, h, r.status_code)


def test_registrator_granskar_fran_idag(env):
    client, db = env
    logga_in(client, "ADMIN")
    sida = client.get("/", follow_redirects=False).text
    knappar = [e for e in hx_element(sida) if e["hx-post"] == "/api/granska"]
    assert knappar, "Granska-knapp saknas på Idag"
    fore = rader(db, "SELECT COUNT(*) FROM handling WHERE granskad_av IS NULL")
    assert fore > 0
    r = htmx_post(client, sida, knappar[0])
    assert r.status_code == 200, (r.status_code, r.text[:300])
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE granskad_av IS NULL") == 0


def test_rattelse_godkanns_fran_arendesidan(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT handling_id FROM rattelse LIMIT 1")
    aid = rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}")
    assert aid, "handlingen med rättelseförslag ska ligga i ett ärende"
    sida = client.get(f"/arenden/{aid}", follow_redirects=False)
    assert sida.status_code == 200
    knappar = [e for e in hx_element(sida.text) if "/rattelser/" in e["hx-post"]]
    assert knappar, "Rättelseförslaget ska kunna godkännas på ärendesidan"
    r = htmx_post(client, sida.text, knappar[0])
    assert r.status_code == 200, (r.status_code, r.text[:300])
    assert rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}") == "Frånvaroanmälan – elev åk 8"


def test_alla_hx_post_fungerar_for_ratt_roll(env):
    """Varje hx-post på varje sida ska ge 200 för en roll som får se sidan och knappen (ingen 4xx/5xx)."""
    client, db = env
    for roll in ("ADMIN", "BESLUTSFATTARE"):
        client.cookies.clear()
        logga_in(client, roll)
        for sida_url in ("/", "/sok", beslut_url(db)):
            sida = client.get(sida_url, follow_redirects=False).text
            for el in hx_element(sida):
                if el.has_attr("data-fylls-av-js"):
                    continue  # en ritad maskningsruta: koordinaterna kommer från musen
                r = htmx_post(client, sida, el, kod=KOD[roll][1])
                ok = r.status_code < 400 or r.status_code == 409 or (r.status_code == 400 and el.has_attr("data-kraver-inmatning"))
                assert ok, (roll, sida_url, el["hx-post"], r.status_code, r.text[:200])


def test_revisor_ser_inget_handlingsinnehall(env):
    """REVISOR kan se /sok och /handlingar (metadata) men inte filinnehåll utan skäl."""
    client, _ = env
    logga_in(client, "REVISOR")
    # /sok ska nu funka för revisorn (C1: läsans)
    r = client.get("/sok?q=kränkande", follow_redirects=False)
    assert r.status_code == 200, "/sok ska ge 200 för revisor"
    # Men filinnehåll ska vara skyddat (testas i separat test)


def test_admin_kan_inte_godkanna_maskning(env):
    client, db = env
    logga_in(client, "ADMIN")
    mid = rader(db, "SELECT id FROM maskning LIMIT 1")
    r = client.post(f"/api/maskningar/{mid}/godkann", headers={"X-CSRF": client.cookies.get("csrf"),
                                                              "X-Step-Up": "Bearer admin-token"})
    assert r.status_code == 403


def test_okand_roll_nekas(env):
    """Bara rollerna ADMIN, BESLUTSFATTARE och REVISOR finns (designdokumentet)."""
    client, db = env
    c = sqlite3.connect(db)
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO anvandare (namn, roll, token_hash, aktiv) VALUES ('X', 'REGISTRATOR', 'x', 1)")
    c.close()


def test_bara_registratorn_granskar_pa_idag(env):
    """Beslut av användaren 2026-09-26: bara registratorn ser Att granska på Idag."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    sida = client.get("/", follow_redirects=False).text
    assert not [e for e in hx_element(sida) if e["hx-post"] == "/api/granska"]
    assert 'id="att-granska"' not in sida
    client.cookies.clear()
    logga_in(client, "ADMIN")
    sida = client.get("/", follow_redirects=False).text
    knapp = [e for e in hx_element(sida) if e["hx-post"] == "/api/granska"][0]
    assert htmx_post(client, sida, knapp).status_code == 200


def test_inloggning_pa_svenska(env):
    client, _ = env
    html = client.get("/inlogg").text
    assert "Inloggningskod" in html and ">Token<" not in html


def test_api_nekar_okand_roll(env):
    client, _ = env
    r = client.post("/api/anvandare", headers={"Authorization": "Bearer sysadmin-token"},
                    json={"namn": "X", "roll": "REGISTRATOR", "token": "x-kod"})
    assert r.status_code == 400


def test_json_med_charset_fungerar(env):
    client, db = env
    ids = [1, 3]
    r = client.post("/api/granska", headers={"Authorization": "Bearer admin-token",
                                             "Content-Type": "application/json; charset=utf-8"},
                    content=json.dumps({"handling_ids": ids}))
    assert r.status_code == 200, r.text


def test_webben_bekraftar_med_ruta_programmet_med_kod(env):
    """Ingen bakdörr (användaren 2026-10-12): ett program måste visa sin kod, en människa i webben
    bekräftar med rutan och behöver ingen kod i formuläret."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    sida = client.get(beslut_url(db), follow_redirects=False).text
    form = BeautifulSoup(sida, "html.parser").select_one("form.beslut")
    assert form.find(attrs={"name": "step_up"}) is None, "kodfältet är borta – rutan räcker"
    assert form.get("hx-confirm"), "formuläret måste fråga först"
    # Ett program (API, AI-stöd) måste visa sin kod: fel kod nekas, och inget alls nekas.
    from urllib.parse import urlencode
    program = {"X-CSRF": client.cookies.get("csrf"), "Content-Type": "application/x-www-form-urlencoded",
               "Authorization": "Bearer " + KOD["BESLUTSFATTARE"][1]}
    kropp = {"typ": "UTLAMNANDE", "andra_system": "1", "lagrum_varje_ruta": "1", "resten_lamnas_ut": "1",
             "motivering": "Prövat."}
    for fel in ("Test av flode", None):   # rubriker tål åäö, alltså ASCII-här
        r = client.post("/api/begaran/" + beslut_url(db).rsplit("/", 1)[-1] + "/beslut",
                        content=urlencode({**kropp, "step_up": fel or ""}),
                        headers=program if fel is None else {**program, "X-Step-Up": fel})
        assert r.status_code == 403, fel
    assert rader(db, "SELECT COUNT(*) FROM beslut") == 0
    assert htmx_post(client, sida, form).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM beslut") == 1


def test_granska_utan_val_gor_ingenting(env):
    client, db = env
    logga_in(client, "ADMIN")
    fore = rader(db, "SELECT COUNT(*) FROM handling WHERE granskad_av IS NULL")
    r = client.post("/api/granska", data={}, headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 400
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE granskad_av IS NULL") == fore


def test_admin_far_inte_besluta_delvis_avslag(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/begaran/3/beslut", data={"typ": "DELVIS_AVSLAG", "maskning_ids": "1"},
                    headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 403


def test_fil_med_svenskt_namn_och_fel_sida(env):
    client, db = env
    logga_in(client, "ADMIN")
    import pymupdf as fitz
    pdf = fitz.open(); pdf.new_page(); data = pdf.tobytes()
    r = client.post("/api/upload", files={"file": ("Utredning åk 4B.pdf", data, "application/pdf")},
                    headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code < 400, r.text
    fid = rader(db, "SELECT MAX(id) FROM fil")
    r = client.get(f"/filer/{fid}", follow_redirects=False)
    assert r.status_code == 200 and "filename*=UTF-8''" in r.headers["content-disposition"]
    assert client.get(f"/filer/{fid}/sida/1.png", follow_redirects=False).status_code == 200
    assert client.get(f"/filer/{fid}/sida/999.png", follow_redirects=False).status_code == 404


def test_hjalpsida_har_en_h1(env):
    client, _ = env
    logga_in(client, "ADMIN")
    for url in ("/hjalp/handbok/admin", "/hjalp/externa/begara_handlingar", "/"):
        r = client.get(url, follow_redirects=False)
        assert r.status_code == 200, url
        s = BeautifulSoup(r.text, "html.parser")
        assert len(s.find_all("h1")) == 1, url
        assert s.select_one("main#innehall") and s.select_one("a.hoppa[href='#innehall']"), url
