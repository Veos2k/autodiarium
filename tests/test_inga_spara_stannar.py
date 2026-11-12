"""Inga data: svaret sparas utan att hoppa vidare (användaren 2026-10-20).

Registratorn letar, skriver svaret och sparar det. Begäran står kvar (NY): en annan kontrollerar
svaret och skickar det, eller fattar beslut om avslag. Sidan stannar där svaret sparades.
"""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _gdpr(db):
    """GDPR-begäran utan handlingar."""
    c = sqlite3.connect(db)
    return c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' "
                     "AND b.status = 'NY' AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) "
                     "ORDER BY b.id").fetchone()[0]


def _tf(db):
    """Begäran 2026-0003 (TF) med tom lista: ta bort handlingen ur listan."""
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                    "AND b.status = 'NY' ORDER BY b.id DESC").fetchone()[0]
    c.execute("DELETE FROM begaran_handling WHERE begaran_id = ?", (bid,))
    c.commit()
    return bid


def _anv(db, roll):
    c = sqlite3.connect(db)
    return c.execute("SELECT id FROM anvandare WHERE roll = ?", (roll,)).fetchone()[0]


def _spara(client, db, bid, svar="Vi har inga personuppgifter om dig.", sokta="Diariet, elevregistret och e-posten"):
    """Registratorn letar, skriver svaret och sparar det (utan beslut)."""
    logga_in(client, "ADMIN")
    return client.post(f"/api/begaran/{bid}/inga-handlingar", data={"sokta": sokta, "svar": svar},
                       headers=_h(client), follow_redirects=False)


def _idag(client):
    return BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")


def test_spara_utan_beslut_lar_begaran_sta_kvar(env):
    """1. Spara utan beslut: status NY, kontroll_notering + svar_utkast + ingar_av sparade, redirect tillbaka."""
    client, db = env
    bid = _gdpr(db)
    r = _spara(client, db, bid)
    assert r.status_code == 200, r.text
    assert r.headers.get("HX-Redirect") == f"/begaran/{bid}", "sidan stannar på begäran"
    c = sqlite3.connect(db)
    status, notering, utkast, av = c.execute(
        "SELECT status, kontroll_notering, svar_utkast, ingar_av FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert status == "NY", "begäran går inte vidare utan beslut"
    assert "Diariet, elevregistret och e-posten" in notering, "var hen har letat sparas"
    assert utkast == "Vi har inga personuppgifter om dig.", "svaret sparas som utkast"
    assert av == _anv(db, "ADMIN"), "den som letade står som ansvarig"
    # Den som sparade gör inget mer: en annan kontrollerar och skickar.
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert "Tack. En annan kontrollerar och skickar svaret." in nu.get_text(" ", strip=True)


def test_sokta_ar_valfritt_och_svar_kravs(env):
    """2. Var du har letat är valfritt, svaret till personen krävs."""
    client, db = env
    bid = _gdpr(db)
    logga_in(client, "ADMIN")
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"svar": "Vi har inga personuppgifter om dig."},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    assert c.execute("SELECT svar_utkast FROM begaran WHERE id = ?", (bid,)).fetchone()[0] == \
        "Vi har inga personuppgifter om dig."
    # Utan svar går det inte.
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"sokta": "Diariet"},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 400 and "svaret" in r.text.lower(), r.text


def test_sidan_visar_ai_sokningen_i_forifyllningen(env):
    """3. Fältet "Var har du letat?" är fyllt med det AI-stödet har letat, och det är inte obligatoriskt."""
    client, db = env
    bid = _gdpr(db)
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    sokta = s.select_one("textarea#inga-sokta")
    assert sokta is not None, "fältet saknas"
    assert not sokta.has_attr("required"), "var du har letat är valfritt"
    assert "diariet, både uppgifterna och dokumentens text" in sokta.get_text(), sokta.get_text()
    # Svaret har raden som ska skrivas om, och resten av svaret står kvar.
    svar = s.select_one("textarea#inga-svar")
    assert svar.get("data-svar-linje") == "Vi har sökt efter personuppgifter om dig i:"
    assert "Vi har inte hittat några personuppgifter" in svar.get_text()


def test_den_som_far_besluta_seer_punkten_under_prova_och_den_som_sparade_inte(env):
    """4. Idag: den som får besluta ser punkten under Pröva och besluta (TF och GDPR). Den som sparade ser den inte."""
    client, db = env
    gdpr = _gdpr(db)
    tf = _tf(db)
    for bid in (gdpr, tf):
        assert _spara(client, db, bid).status_code == 200
    # Den som sparade ser ingen punkt för begäran.
    idag = _idag(client)
    for bid in (gdpr, tf):
        assert not idag.select_one(f'#att-gora a[href="/begaran/{bid}"]'), "den som sparade ska inte se något"
    # Beslutsfattaren ser den, under Pröva och besluta.
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    idag = _idag(client)
    for bid, text in ((gdpr, "kontrollera att inget finns och skicka svaret"),
                       (tf, "fatta beslut om avslag: handlingen finns inte")):
        a = idag.select_one(f'#fas-prova a[href="/begaran/{bid}#inga-handlingar"]')
        assert a is not None, f"begäran {bid} ska ligga under Pröva och besluta"
        assert text in a.get_text().lower(), a.get_text()


def test_nyskapad_begaran_utan_handlingar_syns_for_den_som_far_besluta(env):
    """5. En nyskapad begäran utan handlingar syns på Idag hos registratorn, inte hos den som får besluta.

    Ändrat medvetet (beslut av användaren 2026-11-12, regel L6 i docs/plan/2026-11-12_lankar_och_begaran_vy.md): förut
    skulle den synas för den som får besluta (användaren 2026-10-20). Nu ser beslutsfattaren den först när den är flyttad
    till hen eller klar för prövning."""
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/begaran", data={"text": "Jag begär att få ta del av en handling.",
                                          "kanal": "TELEFON", "typ": "TF"},
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)
    assert r.status_code == 200, r.text
    bid = int(r.headers["HX-Redirect"].rsplit("/", 1)[1])
    assert _idag(client).select_one(f'#att-gora a[href="/begaran/{bid}"]'), "den nyskapade begäran syns hos registratorn"
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    idag = _idag(client)
    assert not idag.select_one(f'#att-gora a[href="/begaran/{bid}"]'), "inte hos beslutsfattaren medan ingen har bett hen"


def test_fortsatt_senare_raden_har_skiljetecken(env):
    """6. "Fortsätt senare" och meningen efteråt ska ha ett skiljetecken mellan sig."""
    client, db = env
    bid = _gdpr(db)
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    lank = s.find("a", href="/", string="Fortsätt senare")
    assert lank is not None, "länken till Idag saknas"
    rad = str(lank.find_parent("p"))
    assert "</a>. " in rad, "skiljetecken ska stå mellan länken och meningen: " + rad


def test_sokraden_i_svaret_skrivs_om_av_javascripten():
    """C: fältet "Var har du letat?" och svaret kopplas ihop i app.js - ingen inline-JS i mallen (CSP)."""
    import os
    rot = os.path.join(os.path.dirname(__file__), "..")
    js = open(os.path.join(rot, "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    assert "data-sok-plats" in js and "data-svar-linje" in js, "skriptet ska skriva om raden i svaret"
    mall = open(os.path.join(rot, "src", "diarium", "templates", "begaran.html"), encoding="utf-8").read()
    assert "data-sok-plats" in mall and "data-svar-linje" in mall
    assert "<script" not in mall, "ingen inline-JS i mallen"


def test_efter_beslut_har_bade_registratorn_och_den_som_beslutar_skicka_punkt(env):
    """7. Efter beslut: både registratorn och den som fattade beslutet har skicka-punkten på Idag."""
    client, db = env
    from diarium.guide import att_gora
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    bo = dict(c.execute("SELECT id, roll FROM anvandare WHERE roll = 'BESLUTSFATTARE'").fetchone())
    admin = dict(c.execute("SELECT id, roll FROM anvandare WHERE roll = 'ADMIN'").fetchone())
    bid = c.execute("SELECT id FROM begaran WHERE status = 'NY' ORDER BY id").fetchone()[0]
    arende = c.execute("SELECT arende_id FROM begaran WHERE id = ?", (bid,)).fetchone()[0]
    c.execute("UPDATE begaran SET status = 'BESLUTAD' WHERE id = ?", (bid,))
    c.execute("INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) "
              "VALUES (?, 'UTLAMNANDE', ?, '2026-10-20T10:00:00')", (arende, str(bo["id"])))
    c.commit()
    for anv in (admin, bo):
        punkter = att_gora(c, anv)
        skick = [p for p in punkter if p["fas"] == "skicka"]
        assert f"/begaran/{bid}" in [p["url"] for p in skick], f"{anv['roll']} ska se steget Skicka"
