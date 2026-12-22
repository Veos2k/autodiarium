"""Gate (senior): beslutsfattaren registrerar också (Skapa, ärenden, begäran), och demoläget har snabbinloggning.
Beslutsfattaren gör ofta hela flödet själv: tar emot, registrerar, prövar och skickar. Revisorn läser bara.
Ändra inte den här filen. Gör koden rätt i stället.
"""
import sqlite3
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from test_ui_flows import KOD, env, htmx_post, logga_in, rader  # noqa: F401
import diarium.chatt as chatt


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"), "Content-Type": "application/x-www-form-urlencoded"}


def _post(client, url, data=None):
    return client.post(url, content=urlencode(data or {}, doseq=True), headers=_h(client), follow_redirects=False)


def test_beslutsfattaren_har_skapa_i_menyn_och_kan_registrera(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    idag = BeautifulSoup(client.get("/").text, "html.parser")
    assert idag.select_one("nav a[href='/skapa']"), "Skapa finns i menyn för beslutsfattaren"
    s = client.get("/skapa", follow_redirects=False)
    assert s.status_code == 200
    soup = BeautifulSoup(s.text, "html.parser")
    ant = soup.find("form", attrs={"hx-post": "/api/skapa/anteckning"})
    assert ant is not None
    r = htmx_post(client, s.text, ant)
    assert r.status_code == 200 and r.headers.get("HX-Redirect"), r.text
    fore = rader(db, "SELECT COUNT(*) FROM arende")
    assert _post(client, "/api/arenden", {"rubrik": "Elevrådet hösten"}).status_code in (200, 201)
    assert rader(db, "SELECT COUNT(*) FROM arende") == fore + 1
    fore = rader(db, "SELECT COUNT(*) FROM begaran")
    r = _post(client, "/api/begaran", {"text": "Protokollen från januari", "kanal": "TELEFON", "typ": "TF"})
    assert r.status_code in (200, 201), r.text
    assert rader(db, "SELECT COUNT(*) FROM begaran") == fore + 1


def test_beslutsfattaren_ser_registrera_begaran(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    soup = BeautifulSoup(client.get("/skapa").text, "html.parser")
    assert soup.find(attrs={"hx-post": "/api/begaran"}), "formuläret Registrera en begäran visas för beslutsfattaren"


def test_revisorn_registrerar_inte(env):
    client, db = env
    logga_in(client, "REVISOR")
    assert client.get("/skapa", follow_redirects=False).status_code in (303, 403)
    assert _post(client, "/api/arenden", {"rubrik": "x"}).status_code == 403
    assert _post(client, "/api/begaran", {"text": "x", "kanal": "TELEFON", "typ": "TF"}).status_code == 403
    idag = BeautifulSoup(client.get("/").text, "html.parser")
    assert not idag.select_one("nav a[href='/skapa']")


def test_chatten_later_beslutsfattaren_skapa_arende_och_begaran():
    namn = {v["function"]["name"] for v in chatt.verktyg_for("BESLUTSFATTARE")}
    assert {"skapa_arende", "koppla_till_arende", "registrera_begaran"} <= namn
    namn_r = {v["function"]["name"] for v in chatt.verktyg_for("REVISOR")}
    assert not ({"skapa_arende", "koppla_till_arende", "registrera_begaran"} & namn_r)


def test_demolage_snabbinloggning(env, monkeypatch):
    client, db = env
    # Utan demoläge: inga knappar, och inga koder i sidan.
    monkeypatch.delenv("DIARIUM_DEMO", raising=False)
    html = client.get("/inlogg").text
    assert not BeautifulSoup(html, "html.parser").select("form.demo-inlogg")
    assert KOD["ADMIN"][1] not in html
    # Med DIARIUM_DEMO=1: en knapp per aktiv användare, med namn och roll. Ett klick loggar in. Systemadministratören
    # finns bara i en demo på den egna datorn (DIARIUM_DEMO_SYSADMIN, 2026-12-22; den öppna demon: test_demo_oppen.py).
    monkeypatch.setenv("DIARIUM_DEMO", "1")
    monkeypatch.setenv("DIARIUM_DEMO_SYSADMIN", "1")
    soup = BeautifulSoup(client.get("/inlogg").text, "html.parser")
    former = soup.select("form.demo-inlogg")
    # också systemadminen (2026-10-03), elevhälsoteamet (2026-10-21), huvudmannen (2026-10-24) och styrelsens andra
    # konto, ledamoten (B1 i docs/plan/2026-12-14_styrelsens_rum.md, beslut av användaren 2026-12-14)
    assert len(former) == 7
    texter = " ".join(f.get_text(" ", strip=True) for f in former)
    for namn, _ in KOD.values():
        assert namn in texter
    assert "Registrator" in texter or "registrator" in texter
    bo = [f for f in former if KOD["BESLUTSFATTARE"][0] in f.get_text()][0]
    assert bo.get("method", "").lower() == "post" and bo.get("action") == "/inlogg/demo"
    data = {i["name"]: i.get("value", "") for i in bo.find_all("input") if i.get("name")}
    r = client.post("/inlogg/demo", data=data, follow_redirects=False)
    assert r.status_code == 303
    assert "Bo Beslutsfattare" in client.get("/").text
    # Demoinloggningen finns bara i demoläge.
    client.cookies.clear()
    monkeypatch.delenv("DIARIUM_DEMO", raising=False)
    assert client.post("/inlogg/demo", data=data, follow_redirects=False).status_code == 404
    monkeypatch.setenv("DIARIUM_DEMO", "1")
    assert client.post("/inlogg/demo", data={"anvandare_id": "999"}, follow_redirects=False).status_code == 400
