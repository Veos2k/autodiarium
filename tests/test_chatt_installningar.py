"""Acceptanstester för rollstyrda inställningsverktyg och exakt gränssnittskarta i Fråga AI.

Plan: docs/plan/2026-12-03_chatt_installningar_och_sidkarta.md (regler CI1–CI5).
Beslut av användaren 2026-12-03.
"""
from datetime import date, timedelta
import json
import os
import sqlite3
import sys

from bs4 import BeautifulSoup
import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: F401,E402
from test_chatt import FalskModell, anrop, svar  # noqa: E402

from diarium import chatt  # noqa: E402


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def _chatta(client, fraga, sida="/"):
    return client.post("/api/chat", data={"fraga": fraga, "sida": sida}, headers=_csrf(client))


def _submit_bekrafta(client, form):
    data = {}
    for inp in form.find_all("input"):
        name = inp.get("name")
        if not name:
            continue
        val = inp.get("value", "")
        if name in data:
            if not isinstance(data[name], list):
                data[name] = [data[name]]
            data[name].append(val)
        else:
            data[name] = val
    return client.post(
        form["action"],
        data=data,
        headers={**_csrf(client), "HX-Request": "true"},
        follow_redirects=False,
    )


def _db_one(db_path, sql, params=()):
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(sql, params).fetchone()
        return row[0] if row else None
    finally:
        conn.close()


# --- CI1: Rollstyrd läsning av inställningar + inga hemligheter läckta ----------------

@pytest.mark.parametrize("roll", ["REVISOR", "EHT", "BESLUTSFATTARE", "ADMIN", "SYSADMIN"])
def test_las_installningar_rollmatris_och_inga_hemligheter(env, monkeypatch, roll):
    client, db = env
    hemlisar = {
        "smtp_pass": "HEMLIGT_SMTP_LOSEN_991",
        "google_nyckel": "HEMLIG_GOOGLE_JSON_992",
        "brave_api_key": "HEMLIG_BRAVE_KEY_993",
        "mcp_token": "HEMLIG_MCP_TOKEN_994",
        "mcp_token_extern": "HEMLIG_MCP_EXT_995",
    }
    c = sqlite3.connect(db)
    for k, v in hemlisar.items():
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (k, v))
    c.commit()
    c.close()

    logga_in(client, roll)
    sida = "/eht" if roll == "EHT" else "/"
    modell = FalskModell(anrop("las_installningar"), svar("Här är dina inställningar."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta(client, "Vilka inställningar och teman kan jag ändra?", sida=sida)
    assert r.status_code == 200, r.text

    ra = modell.verktygssvar()[0]
    for marker in hemlisar.values():
        assert marker not in ra, f"Hemlighet {marker} läckte för roll {roll}"
    data = json.loads(ra)
    assert "fel" not in data, data
    assert data["kan_andra"] is True
    assert "mitt_konto" in data and "teman" in data
    teman = data["teman"]
    assert len(teman["alla"]) >= 40
    assert any(t["id"] == "jul" for t in teman["alla"]), "Jul-temat ska synas i alla teman"
    # Beslut av användaren 2026-12-03: 16 utvalda teman direkt i väljaren (+ utfällbar Fler teman för resten).
    assert len(teman["standard_i_valjaren"]) == 16

    if roll in ("ADMIN", "SYSADMIN"):
        assert "skola" in data
        assert "mal_utan_sekretess_dagar" in data["skola"]
        assert "fyra_ogon" in data["skola"]
        assert "portal" in data["skola"]
        assert "lagwiki_intervall" in data["skola"]
        assert "smtp_pass" not in data["skola"]
        assert "google_nyckel" not in data["skola"]
    else:
        assert "skola" not in data

    if roll == "SYSADMIN":
        assert "system" in data
        assert {"system_tema", "ai_namn", "varumarke_namn", "ovningslage"} <= set(data["system"])
    else:
        assert "system" not in data

    if roll == "REVISOR":
        assert "epost_notiser" not in data["mitt_konto"]
        assert "semesterlage" not in data["mitt_konto"]
    else:
        assert "epost_notiser" in data["mitt_konto"]
        assert "semesterlage" in data["mitt_konto"]


# --- CI2: Fullt HTTP-flöde (T1 + T4) — Rita byter till jultema ------------------------

def _rita_id(db):
    return _db_one(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1")


@pytest.mark.parametrize("varde", ["christmas", "jultema", "jul", "Jul"])
def test_rita_byter_till_jultema_hela_vagen_genom_http(env, monkeypatch, varde):
    client, db = env
    logga_in(client, "ADMIN")
    rita_id = _rita_id(db)
    assert rita_id is not None
    assert _db_one(db, "SELECT tema FROM anvandare WHERE id = ?", (rita_id,)) != "jul"

    modell = FalskModell(
        anrop("andra_installning", nyckel="konto_tema", varde=varde),
        svar("Klicka Ja nedan så byter jag ditt tema till Jul."),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta(client, "please change the theme to a christmas theme")
    assert r.status_code == 200, r.text

    # Inget får ändras innan Rita klickar Ja
    assert _db_one(db, "SELECT tema FROM anvandare WHERE id = ?", (rita_id,)) != "jul"

    soup = BeautifulSoup(r.text, "html.parser")
    form = soup.find("form", class_="chatt-bekrafta")
    assert form is not None, f"Förväntade bekräftelseformulär, fick: {r.text}"
    assert form["action"] == "/api/konto/tema"
    assert form.find("input", {"name": "tema"})["value"] == "jul"
    assert "Jul" in form.get_text()

    # Rita klickar Ja
    res = _submit_bekrafta(client, form)
    assert res.status_code == 200, res.text
    assert _db_one(db, "SELECT tema FROM anvandare WHERE id = ?", (rita_id,)) == "jul"

    # Verifiera att användaren faktiskt ser jultemat i /tema.css och på /mitt-konto (T4)
    css = client.get("/tema.css")
    assert css.status_code == 200
    assert "jul" in css.text.lower()
    konto = client.get("/mitt-konto")
    assert konto.status_code == 200
    konto_soup = BeautifulSoup(konto.text, "html.parser")
    jul_radio = konto_soup.find("input", {"name": "tema", "value": "jul"})
    assert jul_radio is not None and jul_radio.has_attr("checked")


# --- CI2: Rita (ADMIN) kan ändra skolinställningar men inte SYSADMIN-inställningar ----

def test_rita_kan_andra_skolinstallningar_men_nekas_sysadmin_installningar(env, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")

    fall = [
        ("mal_utan_sekretess_dagar", "2", "/api/installningar/uppgifter", "mal_utan_sekretess_dagar", "2"),
        ("fyra_ogon", "pa", "/api/installningar/fyra-ogon", "fyra_ogon", "1"),
        ("portal", "pa", "/api/installningar/uppgifter", "portal", "pa"),
        ("huvudman_telefon", "08-555 12 34", "/api/installningar/uppgifter", "huvudman_telefon", "08-555 12 34"),
        ("lagwiki_intervall", "HALVAR", "/api/lagwiki/intervall", "lagwiki_intervall", "HALVAR"),
        ("lamna_in", "av", "/api/installningar/skolregister", "lamna_in", "av"),
        ("eht_anmalan", "av", "/api/installningar/skolregister", "eht_anmalan", "av"),
        ("smtp_port", "465", "/api/installningar/epost", "smtp_port", "465"),
    ]
    for nyckel, varde, action, db_nyckel, vantat in fall:
        modell = FalskModell(anrop("andra_installning", nyckel=nyckel, varde=varde), svar("Bekräfta nedan."))
        monkeypatch.setattr(chatt, "anropa_llm", modell)
        r = _chatta(client, f"Ändra {nyckel} till {varde}")
        assert r.status_code == 200, r.text
        form = BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta")
        assert form is not None, f"{nyckel}: saknar form. Verktygssvar: {modell.verktygssvar()}"
        assert form["action"] == action
        res = _submit_bekrafta(client, form)
        assert res.status_code == 200, f"{nyckel}: {res.status_code} {res.text}"
        assert _db_one(db, "SELECT varde FROM installning WHERE nyckel = ?", (db_nyckel,)) == vantat

    # SYSADMIN-inställningar ska nekas för vanlig ADMIN
    for sys_nyckel, sys_varde in (
        ("system_tema", "jul"),
        ("ai_namn", "Alba"),
        ("varumarke_namn", "Ny skola"),
        ("ovningslage", "pa"),
    ):
        modell = FalskModell(anrop("andra_installning", nyckel=sys_nyckel, varde=sys_varde), svar("Det går inte."))
        monkeypatch.setattr(chatt, "anropa_llm", modell)
        r = _chatta(client, f"Ändra {sys_nyckel}")
        assert r.status_code == 200
        assert BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta") is None
        verktyg = json.loads(modell.verktygssvar()[0])
        assert "fel" in verktyg
        if sys_nyckel == "system_tema":
            assert "konto_tema" in verktyg["fel"], "Ska tipsa registratorn om att ändra sitt eget tema"


# --- CI2: SYSADMIN kan ändra systeminställningar via chatten --------------------------

def test_sysadmin_kan_andra_systeminstallningar_via_chatten(env, monkeypatch):
    client, db = env
    logga_in(client, "SYSADMIN")

    for nyckel, varde, action, db_nyckel, vantat in (
        ("system_tema", "jul", "/api/installningar/tema", "tema", "jul"),
        ("ai_namn", "Alba", "/api/installningar/ai-namn", "ai_namn", "Alba"),
        ("varumarke_namn", "Tallbackaskolan", "/api/installningar/varumarke", "varumarke_namn", "Tallbackaskolan"),
        ("ovningslage", "pa", "/api/installningar/ovningslage", "ovningslage", "pa"),
    ):
        modell = FalskModell(anrop("andra_installning", nyckel=nyckel, varde=varde), svar("Bekräfta."))
        monkeypatch.setattr(chatt, "anropa_llm", modell)
        r = _chatta(client, f"Ändra {nyckel}")
        assert r.status_code == 200
        form = BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta")
        assert form is not None, f"{nyckel}: {modell.verktygssvar()}"
        assert form["action"] == action
        res = _submit_bekrafta(client, form)
        assert res.status_code == 200, f"{nyckel}: {res.status_code} {res.text}"
        assert _db_one(db, "SELECT varde FROM installning WHERE nyckel = ?", (db_nyckel,)) == vantat


# --- CI2: Rollgränser för BESLUTSFATTARE, REVISOR, EHT + semesterläge -----------------

def test_beslutsfattare_revisor_och_eht_rollgranser(env, monkeypatch):
    client, db = env

    # BESLUTSFATTARE: eget tema och notiser OK, skol-/systeminställning nekas
    logga_in(client, "BESLUTSFATTARE")
    bo_id = _db_one(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1")
    modell = FalskModell(anrop("andra_installning", nyckel="konto_tema", varde="norrsken"), svar("Ok."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta(client, "Byt till mörkt tema")
    form = BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta")
    assert form is not None and form["action"] == "/api/konto/tema"
    assert _submit_bekrafta(client, form).status_code == 200
    assert _db_one(db, "SELECT tema FROM anvandare WHERE id = ?", (bo_id,)) == "norrsken"

    # Semesterläge för BESLUTSFATTARE med en giltig kollega
    ers_id = _rita_id(db)
    imorgon = (date.today() + timedelta(days=5)).isoformat()
    modell = FalskModell(
        anrop("andra_installning", nyckel="konto_franvaro", varde=imorgon, ersattare_id=ers_id),
        svar("Bekräfta semesterläge."),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta(client, f"Sätt semesterläge till {imorgon}")
    form = BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta")
    assert form is not None and form["action"] == "/api/konto/franvaro"
    assert _submit_bekrafta(client, form).status_code == 200
    assert _db_one(db, "SELECT franvarande_till FROM anvandare WHERE id = ?", (bo_id,)) == imorgon

    for otillaten in ("mal_utan_sekretess_dagar", "portal", "system_tema"):
        modell = FalskModell(anrop("andra_installning", nyckel=otillaten, varde="pa"), svar("Nej."))
        monkeypatch.setattr(chatt, "anropa_llm", modell)
        r = _chatta(client, f"Ändra {otillaten}")
        assert BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta") is None
        assert "fel" in json.loads(modell.verktygssvar()[0])

    # REVISOR: eget tema OK, e-postnotiser & semesterläge & skolinställningar nekas
    logga_in(client, "REVISOR")
    rut_id = _db_one(db, "SELECT id FROM anvandare WHERE roll = 'REVISOR' ORDER BY id LIMIT 1")
    modell = FalskModell(anrop("andra_installning", nyckel="konto_tema", varde="midnatt"), svar("Ok."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta(client, "Byt till Midnatt")
    form = BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta")
    assert form is not None and form["action"] == "/api/konto/tema"
    assert _submit_bekrafta(client, form).status_code == 200
    assert _db_one(db, "SELECT tema FROM anvandare WHERE id = ?", (rut_id,)) == "midnatt"

    for otillaten in ("konto_epost_ny", "konto_franvaro", "huvudman_telefon", "system_tema"):
        modell = FalskModell(anrop("andra_installning", nyckel=otillaten, varde="av"), svar("Nej."))
        monkeypatch.setattr(chatt, "anropa_llm", modell)
        r = _chatta(client, f"Ändra {otillaten}")
        assert BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta") is None
        assert "fel" in json.loads(modell.verktygssvar()[0])

    # EHT (via eht_chatt): eget tema till Jul OK, skolinställning nekas
    logga_in(client, "EHT")
    eva_id = _db_one(db, "SELECT id FROM anvandare WHERE roll = 'EHT' ORDER BY id LIMIT 1")
    modell = FalskModell(anrop("andra_installning", nyckel="konto_tema", varde="jultema"), svar("Ok."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta(client, "Byt till jultema", sida="/eht")
    form = BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta")
    assert form is not None and form["action"] == "/api/konto/tema"
    assert _submit_bekrafta(client, form).status_code == 200
    assert _db_one(db, "SELECT tema FROM anvandare WHERE id = ?", (eva_id,)) == "jul"

    modell = FalskModell(anrop("andra_installning", nyckel="portal", varde="pa"), svar("Nej."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta(client, "Slå på öppet diarium", sida="/eht")
    assert BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta") is None
    assert "fel" in json.loads(modell.verktygssvar()[0])


# --- CI2: Hemligheter, destruktiva åtgärder och visa_som nekas alltid -----------------

def test_hemligheter_destruktiva_och_visa_som_nekas_alltid(env, monkeypatch):
    client, db = env
    logga_in(client, "SYSADMIN")

    for forbjuden in (
        "smtp_pass",
        "google_nyckel",
        "brave_api_key",
        "mcp_token",
        "mcp_token_extern",
        "nytt_losenord",
        "losenord",
        "ovningslage_nollstall",
        "radera_anvandare",
    ):
        modell = FalskModell(anrop("andra_installning", nyckel=forbjuden, varde="nytt"), svar("Nej."))
        monkeypatch.setattr(chatt, "anropa_llm", modell)
        r = _chatta(client, f"Ändra {forbjuden}")
        assert BeautifulSoup(r.text, "html.parser").find("form", class_="chatt-bekrafta") is None
        res = json.loads(modell.verktygssvar()[0])
        assert "fel" in res

    # I Visa som-läge blockerar middlewaren POST /api/chat (403) och chatt_installningar nekar dessutom som extra skydd
    rita_id = _rita_id(db)
    assert client.post("/api/visa-som", data={"anvandare_id": str(rita_id)}, headers=_csrf(client)).status_code in (200, 204)
    r = _chatta(client, "Byt tema")
    assert r.status_code == 403
    from diarium import chatt_installningar, db as dmod
    conn = dmod.connect(db)
    try:
        visa_som_user = {"id": rita_id, "roll": "ADMIN", "rollkod": "ADMIN", "sysadmin": False, "visa_som_av": {"id": 1, "namn": "Sam"}}
        las_ = chatt_installningar.las_installningar(conn, visa_som_user)
        andra_, bek = chatt_installningar.bekrafta_installning(conn, visa_som_user, {"nyckel": "konto_tema", "varde": "jul"})
        assert las_["kan_andra"] is False
        assert "fel" in andra_ and bek is None
    finally:
        conn.close()


# --- CI3: Exakt gränssnittskarta i prompten, mall-driftkontroll och las_sida ----------

def test_granssnitt_karta_stammer_med_mallar_och_las_sida(env, monkeypatch):
    client, _ = env
    rot = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(rot, "src/diarium/templates/_ikoner.html"), encoding="utf-8") as fh:
        ikoner_html = fh.read()
    with open(os.path.join(rot, "src/diarium/templates/base.html"), encoding="utf-8") as fh:
        base_html = fh.read()
    # Driftkontroll mot faktiska mallar: Inställningar-ikonen är 3 horisontella reglage, och Mitt konto nås via .anvandare.
    assert '<circle cx="15" cy="6" r="2"/>' in ikoner_html and '<circle cx="8" cy="12" r="2"/>' in ikoner_html
    assert 'href="/mitt-konto"' in base_html

    # ADMIN-prompten beskriver toppmeny, ikoner (tre horisontella reglage/sliders, aldrig kugghjul) och Mitt konto
    logga_in(client, "ADMIN")
    modell = FalskModell(svar("Klicka på reglage-ikonen."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    assert _chatta(client, "Var hittar jag inställningar?", sida="/").status_code == 200
    sysprompt = modell.sett[0]["messages"][0]["content"]
    assert "tre horisontella reglage" in sysprompt.lower() or "sliders" in sysprompt.lower()
    assert "aldrig ett kugghjul" in sysprompt.lower() or "inte ett kugghjul" in sysprompt.lower()
    assert "/mitt-konto" in sysprompt and "/installningar" in sysprompt

    # las_sida på /installningar och /mitt-konto ger verkliga sektioner inklusive Utseende/tema
    for lank, vantade in (
        ("/installningar", ["Skola och kontakt", "Avancerat", "Utseende", "Lagwikin"]),
        ("/mitt-konto", ["Rundturen", "Utseende", "Lösenord", "Inloggningar"]),
    ):
        modell = FalskModell(anrop("las_sida", lank=lank), svar("Klart."))
        monkeypatch.setattr(chatt, "anropa_llm", modell)
        assert _chatta(client, f"Vad finns på {lank}?").status_code == 200
        ut = json.loads(modell.verktygssvar()[0])
        assert "fel" not in ut, ut
        text_ut = json.dumps(ut, ensure_ascii=False)
        for v in vantade:
            assert v in text_ut, f"{lank} saknar {v} i las_sida: {text_ut[:400]}"

    # EHT-prompten har gränssnittskarta men nämner ALDRIG /installningar eller "Diariet" före Vad du inte kan göra
    logga_in(client, "EHT")
    modell = FalskModell(svar("Klicka på ditt namn uppe till höger."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    assert _chatta(client, "Var byter jag tema?", sida="/eht").status_code == 200
    eht_prompt = modell.sett[0]["messages"][0]["content"]
    assert "/mitt-konto" in eht_prompt
    assert "/installningar" not in eht_prompt
    assert "Diariet" not in eht_prompt.split("## Vad du inte kan göra")[0].replace("Autodiarium", "")


# --- Systemadmin ska kunna gå in för alla: samma rollinställningar som registratorn ----
# Beslut av användaren 2026-12-09: alla inställningar som inte är personliga ska finnas för systemadmin.

INSTALLNINGSSIDOR = ("/installningar", "/installningar/styrdokument", "/installningar/lagwiki",
                     "/installningar/konsekvensbedomningar", "/installningar/ihp")


def _formular(client):
    ut = set()
    for sida in INSTALLNINGSSIDOR:
        r = client.get(sida)
        if r.status_code != 200:
            continue
        for form in BeautifulSoup(r.text, "html.parser").find_all("form"):
            act = form.get("hx-post") or form.get("action") or ""
            if act.startswith("/api/konto"):
                continue
            for inp in form.find_all(["input", "select", "textarea"]):
                if inp.get("name"):
                    ut.add((sida, act, inp["name"]))
    return ut


@pytest.mark.parametrize("roll", ["ADMIN", "BESLUTSFATTARE", "EHT", "HUVUDMAN", "REVISOR"])
def test_sysadmin_ser_alla_rollinstallningar_pa_sidorna(env, roll):
    client, _ = env
    logga_in(client, roll)
    andra = _formular(client)
    client.cookies.clear()
    logga_in(client, "SYSADMIN")
    sam = _formular(client)
    assert andra <= sam, sorted(andra - sam)

