"""Beslutsfattande, CSRF/step-up, avslagslagrum, beslutstext utan handlingar, lagrumsguide, beslutslayout och standardavgifter.

Samlar även de mindre beslutstesterna från tidigare separata filer (test_beslut_avslag_lagrum, test_beslut_avgifter_standard,
test_beslut_finns_ej_text, test_beslut_lagrumsguide, test_beslut_layout, test_maskning_rita_dom).
"""
import hashlib
import os
import re
import sqlite3
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader, beslut_url, beslut_alla  # noqa: F401


@pytest.fixture
def db_path(tmp_path):
    """Temporär fil-databas."""
    from diarium.db import connect
    path = str(tmp_path / "test.db")
    os.environ["DIARIUM_DB"] = path
    os.environ["DIARIUM_STORE"] = str(tmp_path / "objects")
    conn = connect(path)
    token_hash = hashlib.sha256("testadmin".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, ?, ?)",
                 ("Test Admin", "ADMIN", token_hash))
    token_hash2 = hashlib.sha256("testbeslut".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash, delegation_ref, far_besluta) VALUES (?, ?, ?, ?, 1)",
                 ("Test Beslutsfattare", "BESLUTSFATTARE", token_hash2, "del-1"))
    conn.commit()
    conn.close()
    return path


@pytest.fixture
def client(db_path):
    from fastapi.testclient import TestClient
    from diarium.api import app
    return TestClient(app)


BODY = {"typ": "UTLAMNANDE", "fil_ids": [], "maskning_ids": [], "lagrum": [], "motivering": "Test",
        "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}}


def _begaran(db_path):
    from diarium.db import connect
    from diarium.service import begaran_skapa
    conn = connect(db_path)
    begaran_skapa(conn, text="Test begäran", kanal="MEJL")
    conn.commit()
    conn.close()


def _logga_in(client):
    r = client.post("/inlogg", data={"namn": "Test Beslutsfattare", "token": "testbeslut"}, follow_redirects=False)
    assert r.status_code == 303
    return client.cookies.get("csrf")


def _h(c):
    return {"X-CSRF": c.cookies.get("csrf", ""), "HX-Request": "true"}


def test_beslut_csrf_step_up_och_avslag_lagrum(client, db_path):
    """Cookie + X-CSRF + X-Step-Up, CSRF i formulär, fel step-up för API, lagrumskrav vid avslag."""
    _begaran(db_path)
    csrf = _logga_in(client)
    # CSRF i formulärkroppen når inloggning.
    assert client.post("/inlogg", data={"namn": "Test Beslutsfattare", "token": "testbeslut", "csrf": csrf},
                       follow_redirects=False).status_code == 303
    csrf = client.cookies.get("csrf")
    # Utan CSRF nekas beslut.
    assert client.post("/api/begaran/1/beslut", json=BODY, headers={"X-Step-Up": "Bearer testbeslut"}).status_code == 403
    # API-anrop (Authorization) kräver egen giltig step-up-kod.
    for fel in ("Bearer fel", "Bearer testadmin", ""):
        r = client.post("/api/begaran/1/beslut", json=BODY,
                        headers={"X-CSRF": csrf, "X-Step-Up": fel, "Authorization": "Bearer testbeslut"})
        assert r.status_code == 403, (fel, r.status_code)
    # Avslag och delvis avslag utan lagrum nekas vid fältet typ (tidigare test_beslut_avslag_lagrum.py).
    for typ in ("DELVIS_AVSLAG", "AVSLAG"):
        r = client.post("/api/begaran/1/beslut", json={**BODY, "typ": typ},
                        headers={"X-CSRF": csrf, "X-Step-Up": "Bearer testbeslut"})
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "typ" and "lagrum" in r.json()["detail"]
    # Människa i webben (utan X-Step-Up) kan fatta beslutet; ny begäran med AVSLAG + lagrum godtas.
    assert client.post("/api/begaran/1/beslut", json=BODY, headers={"X-CSRF": csrf}).status_code == 200
    _begaran(db_path)
    r2 = client.post("/api/begaran/2/beslut", json={**BODY, "typ": "AVSLAG", "lagrum": ["OSL 23:2 st.2"]},
                     headers={"X-CSRF": csrf, "X-Step-Up": "Bearer testbeslut"})
    assert r2.status_code == 200, r2.text


def test_beslut_html_app_js_och_standardavgifter(tmp_path):
    """Mallkontrakt för beslut.html/app.js samt nyinstallationsstandard för kopieavgifter."""
    import diarium
    from diarium.db import connect
    from diarium import service, styrdokument as sd

    html = (Path(diarium.__file__).parent / "templates" / "beslut.html").read_text(encoding="utf-8")
    assert "token=" not in html and "Authorization" not in html and "hx-confirm" in html
    # Beslut av användaren 2026-12-15: "AI-förslag"-taggen visas inte för beslutsfattare när registratorn redan granskat (dold_ai).
    assert "and not dold_ai %} <span class=\"tagg\">AI-förslag</span>" in html
    js = (Path(diarium.__file__).parent / "static" / "app.js").read_text(encoding="utf-8")
    # Ändrat medvetet (användaren 2026-12-24): varje bilaga har en egen yta och ett eget formulär att rita för.
    assert "htmx:configRequest" in js and "X-CSRF" in js and "closest('.granska-yta, article')" in js

    conn = connect(str(tmp_path / "ny.db"))
    try:
        satta = {r[0]: r[1] for r in conn.execute(
            "SELECT nyckel, varde FROM installning WHERE nyckel IN ('avgift_fri_sidor', 'avgift_grund_kr', 'avgift_kopia_kr_per_sida')")}
        assert satta == service.STATENS_AVGIFTER
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('huvudman_namn', 'Nyskolan AB')")
        conn.commit()
        text = sd.mall_text(conn, "beslut_avgifter")
        assert "{{" not in text and "}}" not in text and "kommuner och statliga myndigheter" in text
        assert "avgiftsförordningen (1992:191)" in text and "utan nytt styrelsebeslut" in text
        assert "Upp till 9 sidor är gratis. 10 sidor kostar 50 kr, och varje sida därutöver 2 kr" in text
    finally:
        conn.close()


def test_beslutssidan_layout_lagrumsguide_ritverktyg_och_omdirigering(env):
    """Beslutslayout, lagrumsguide, AI-utkastets lagrum, ritverktyg i samma handling och /sok-filtret Beslut."""
    from diarium.katalog import LAGRUM
    client, db = env
    logga_in(client, "BESLUTSFATTARE")

    # Layout och omdirigering (tidigare test_beslut_layout.py).
    assert client.get("/beslut", follow_redirects=False).headers["location"] == "/"
    klar = sqlite3.connect(db).execute(
        "SELECT id FROM begaran WHERE status != 'NY' OR NOT EXISTS (SELECT 1 FROM "
        "begaran_handling bh WHERE bh.begaran_id = begaran.id) LIMIT 1").fetchone()[0]
    assert client.get(f"/beslut/{klar}", follow_redirects=False).headers["location"] == f"/begaran/{klar}"

    s0 = BeautifulSoup(client.get(beslut_url(db)).text, "html.parser")
    kort = s0.select(".begaran")
    assert len(kort) == 1
    b = kort[0]
    assert s0.select_one("main .tillbaka-lank[href='/']") and "Beslut i ärende" in s0.select_one("h1").get_text()
    assert "Klart senast" in b.select_one(".beslut-huvud").get_text()
    # Ändrat medvetet (D7, docs/plan/2026-12-22_granskning_design.md): bara en stegrad på sidan; prövningens delar är rubriker.
    assert len(s0.select("main ol.fasflode")) == 1 and not b.select(".steg-nr")
    assert [h.get_text(" ", strip=True)[:5] for h in b.select(".steg-1 > summary h3, .steg-2 > .rubrik-hjalp h3, .steg-3 > h3")] == ["Vad p", "Pröva", "Fatta"]
    form0 = b.select_one("form.beslut")
    assert form0 and b.select_one(".beslut-nasta a[href='#" + form0["id"] + "']")
    # En handling öppen i taget, med vägen vidare till nästa och sist till beslutet.
    handl = b.select("details.handling")
    assert len({d["name"] for d in handl}) == 1 and sum(d.has_attr("open") for d in handl) == 1
    if len(handl) > 1:
        assert [d.select_one(".handling-nasta a")["href"] for d in handl] == [f"#{d['id']}" for d in handl[1:]] + ["#" + form0["id"]]
    for sel in ("details.mer-om", "details.maska-mer", "details.maskningar-i-beslut"):
        for d in b.select(sel):
            assert not d.has_attr("open") or sel == "details.maska-mer", sel
    assert not s0.find(id="senaste")
    html0 = str(form0)
    assert html0.index('name="motivering"') < html0.index('name="resten_lamnas_ut"')
    assert html0.split(">")[0].count("hx-confirm") == 1

    # AI-utkastets lagrum + ritverktygets sidbild i samma details.handling (tidigare test_maskning_rita_dom.py).
    s_alla = BeautifulSoup(beslut_alla(client, db), "html.parser")
    figurer = s_alla.select("figure.sidram[data-w]")
    assert figurer
    for fig in figurer:
        sektion = fig.find_parent("details", class_="handling")
        assert sektion is not None and sektion.select_one("form.maska-form") is not None
    for utkast in s_alla.find_all(class_="ai-utkast"):
        lank = utkast.find("a", href=lambda h: h and h.startswith("/wiki/"))
        if lank and lank.get_text(strip=True) in LAGRUM:
            assert LAGRUM[lank.get_text(strip=True)]["skyddar"][:30] in utkast.get_text(" ", strip=True)
            break

    # Lagrumsvalen + maskning -> lagrumsguide i beslutsformuläret (tidigare test_beslut_lagrumsguide.py).
    fil = rader(db, "SELECT id FROM fil WHERE ursprungsnamn = 'dokument_1.pdf'")
    assert client.post("/api/maskning", data={"fil_id": str(fil), "text": "Elsa", "lagrum": "OSL 23:2 st.2"},
                       headers=_h(client), follow_redirects=False).status_code == 200
    bid_fil = rader(db, "SELECT bh.begaran_id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id "
                        f"JOIN begaran b ON b.id = bh.begaran_id WHERE f.id = {fil} AND b.status = 'NY' LIMIT 1")
    s_fil = BeautifulSoup(client.get(beslut_url(db, bid_fil)).text, "html.parser")
    form = s_fil.find("form", class_="beslut")
    guide = form.find(class_="lagrumsguide")
    assert guide is not None
    gtext = guide.get_text(" ", strip=True)
    assert "OSL 23:2 st.2" in gtext and LAGRUM["OSL 23:2 st.2"]["skyddar"][:40] in gtext
    assert guide.find("a", href=lambda h: h and h.startswith("/wiki/osl-23"))
    assert "rakt" in gtext.lower() or "skada" in gtext.lower()
    assert LAGRUM["OSL 23:2 st.2"]["galler_inte"][:30] in gtext
    fhtml = str(form)
    assert fhtml.index("maskning_ids") < fhtml.index("lagrumsguide") < fhtml.index("lagrum_varje_ruta")
    # Maska mer-formulärets val. Rutlistan har också ett val name="lagrum" per ruta (V6, 2026-12-07), före formuläret.
    select = s_fil.select_one("form.maska-form select[name=lagrum]")
    assert select is not None
    for opt in select.find_all("option"):
        if opt.get("value", opt.get_text()) in LAGRUM:
            assert opt.get("title"), opt
    mform = select.find_parent("form")
    assert mform.find(class_="lagrum-forklaring") is not None and mform.find(class_="lagrumsguide") is None
    assert all(o.get("data-skyddar") for o in select.find_all("option") if o.get("value") in LAGRUM)
    verktyg = mform.find_parent(class_="maskning-verktyg")
    alla_g = verktyg.find_all(class_="lagrumsguide")
    assert len(alla_g) == 1 and alla_g[0].name == "details" and not alla_g[0].has_attr("open") and alla_g[0].find_parent("form") is None
    vtext = alla_g[0].get_text(" ", strip=True)
    assert all(kod in vtext for kod in LAGRUM) and "omvänt" in vtext.lower() and "rakt" in vtext.lower()
    assert len(s_fil.find_all(class_="lagrumsguide")) == len(s_fil.find_all(class_="maskning-verktyg")) + 1

    # Sök filtrerar ärenden på beslut.
    logga_in(client, "ADMIN")
    s_sok = BeautifulSoup(client.get("/sok?visa=arenden&typ=begaran").text, "html.parser")
    assert s_sok.select_one("select#a-beslut") and "Beslut" in [th.get_text(strip=True) for th in s_sok.select("table.arenden th")]
    s_inget = BeautifulSoup(client.get("/sok?visa=arenden&beslut=INGET").text, "html.parser")
    assert all(td.get_text(strip=True) == "–" for td in s_inget.select("td.beslutcell"))


def test_beslut_utan_handlingar_text_platser_overvaganden_och_diarienummer(env):
    """Beslutet när handlingen inte finns: inga sökord, platserna en gång, egna överväganden och diarienummer (2026-11-12)."""
    client, db = env
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                    "AND b.status = 'NY' AND (COALESCE(b.ai_sokord, '') NOT IN ('', '[]') OR COALESCE(b.sokord, '') "
                    "NOT IN ('', '[]')) ORDER BY b.id DESC").fetchone()[0]
    c.close()
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    for hid in [x["value"] for x in s.select("#valda form input[name=handling_id]")]:
        assert client.post(f"/api/begaran/{bid}/ta-bort", data={"handling_id": hid}, headers=_h(client)).status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    s2 = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    sokta = s2.select_one("details#inga-handlingar textarea#inga-sokta").get_text().strip()
    assert sokta.startswith("diariet") and "sökord" not in sokta, sokta
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"beslut": "1", "sokta": sokta}, headers=_h(client))
    assert r.status_code == 200, r.text[:300]
    c = sqlite3.connect(db)
    t = c.execute("SELECT f.extraherad_text FROM beslut b JOIN fil f ON f.id = b.dokument_fil_id "
                  "WHERE b.arende_id = (SELECT arende_id FROM begaran WHERE id = ?) ORDER BY b.id DESC", (bid,)).fetchone()[0]
    lopnr = c.execute("SELECT h.lopnr FROM delegation d JOIN handling h ON h.id = d.handling_id WHERE d.status = 'GALLER'").fetchone()[0]
    c.close()
    skal = t.split("## Skäl", 1)[1].split("##", 1)[0]
    assert skal.count("diariet") == 1 and "sökord" not in t and "Elsa" not in t and "4B" not in t
    assert "Vi har sökt efter den begärda handlingen där den skulle kunna finnas: " + sokta + "." in skal
    assert t.count("Handlingen finns inte hos oss.") == 1
    over = t.split("## Skolans överväganden", 1)[1].split("Beslutet har fattats", 1)[0].strip()
    assert over == "Begäran gäller en handling som vi inte har. Därför finns det ingen sekretess att pröva."
    assert lopnr and f"med stöd av delegationsbeslut {lopnr}." in t and not re.search(r"\(handling \d+\)", t)
