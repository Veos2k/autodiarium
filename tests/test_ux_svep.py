"""UX-svepet natten 2026-11-12/13 (docs/plan/2026-11-13_ux_svep.md): små fel som en granskning av alla sidor hittade."""
import sqlite3

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(c):
    return {"X-CSRF": c.cookies.get("csrf", ""), "HX-Request": "true"}


def _soup(c, url):
    r = c.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


@pytest.mark.parametrize("roll,url", [("HUVUDMAN", "/huvudman"), ("ADMIN", "/styrdokument"), ("ADMIN", "/gallring"),
                                      ("EHT", "/eht")])
def test_datumformatet_finns_pa_alla_sidor(env, roll, url):
    """X1: utan värde använde webbläsaren sitt eget format (MM/DD/ÅÅÅÅ i en amerikansk webbläsare)."""
    client, db = env
    logga_in(client, roll)
    assert _soup(client, url).html.get("data-datumformat"), url


def test_rektorn_far_ingen_lank_som_ger_403_fran_gallring(env):
    """X2: Öppna styrdokumenten pekade på Inställningar, som rektorn inte får öppna."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    s = _soup(client, "/gallring")
    for a in s.select("main a[href]"):
        if a["href"].startswith("/"):
            assert client.get(a["href"], follow_redirects=False).status_code != 403, a["href"]


def test_mitt_konto_namnger_ratt_roll_for_e_postadressen(env):
    """X3: konton sköts av systemadministratören, inte registratorn."""
    client, db = env
    c = sqlite3.connect(db)
    c.execute("UPDATE anvandare SET epost = NULL WHERE roll = 'ADMIN'")
    c.commit()
    c.close()
    logga_in(client, "ADMIN")
    t = _soup(client, "/mitt-konto").get_text(" ", strip=True)
    assert "Be systemadministratören lägga till den." in t and "Be registratorn" not in t


@pytest.mark.usefixtures("klagomal_ai")
def test_rektorns_yttrande_leder_till_fragorna(env):
    """X5: länken på Idag går direkt till frågorna som rektorn svarar på, inte till toppen av klagomålet."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = client.post("/api/arenden", data={"rubrik": "Klagomål om läxor", "typ": "KLAGOMAL"}, headers=_h(client)).json()["id"]
    client.post(f"/api/klagomal/{aid}/steg", data={"steg": "begar_yttrande", "yttrande_senast": "2026-12-01"},
                headers=_h(client))
    logga_in(client, "BESLUTSFATTARE")
    a = _soup(client, "/").select_one(f'#att-gora a[href^="/arenden/{aid}"]')
    assert a and a["href"] == f"/arenden/{aid}#klagomal-fragor", a
    assert _soup(client, f"/arenden/{aid}").find(id="klagomal-fragor")


def test_gdpr_sidan_sager_inte_ovan_och_inte_att_namnet_saknas(env):
    """X7: listan står inte alltid ovanför, och AI-stödet sökte innan namnet fanns."""
    client, db = env
    logga_in(client, "ADMIN")
    t = _soup(client, "/begaran/2").get_text(" ", strip=True)
    assert "listan ovan" not in t
    assert "begäran har inget namn och ingen e-postadress" not in t, "begäran 2 har både namn och e-postadress"


def test_oppet_begar_lovar_inte_fel_om_avgiften(env):
    """X8: "när de är många sidor" stämmer inte när gränsen för gratis kopior är noll."""
    client, db = env
    r = client.get("/oppet/begar")
    if r.status_code == 200:
        assert "när de är många sidor" not in r.text


def test_felet_i_beslutet_pekar_pa_rutan(env):
    """X13: felet säger vilken ruta, och fältet markeras (AGENTS.md 5: X-Fel-Falt)."""
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/begaran/1/beslut", headers={"Authorization": "Bearer admin-token"}, json={
        "typ": "UTLAMNANDE", "fil_ids": [], "maskning_ids": [], "lagrum": [], "motivering": "",
        "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": False}})
    assert r.status_code == 400
    assert r.headers.get("X-Fel-Falt") == "resten_lamnas_ut"
    assert "sista rutan" in r.json()["detail"]


def test_en_handling_kan_laggas_i_ett_arende_fran_handlingens_sida(env):
    """X16: dörren från handlingen till ett öppet ärende. Revisorn ser den inte."""
    client, db = env
    c = sqlite3.connect(db)
    hid = c.execute("SELECT h.id FROM handling h WHERE h.arende_id IS NULL AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
                    "AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.handling_id = h.id) "
                    "AND NOT EXISTS (SELECT 1 FROM begaran b WHERE b.kalla_handling_id = h.id) ORDER BY h.id").fetchone()[0]
    c.close()
    logga_in(client, "REVISOR")
    assert not _soup(client, f"/handlingar/{hid}").select_one("#lagg-arende-nr")
    logga_in(client, "ADMIN")
    val = _soup(client, f"/handlingar/{hid}").select_one("#lagg-arende-nr")
    assert val, "Lägg i ett ärende"
    nr = [o["value"] for o in val.select("option") if o["value"]][0]
    r = client.post(f"/api/handlingar/{hid}/arende", data={"arende_nr": nr}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert nr in _soup(client, f"/handlingar/{hid}").select_one("#arende").get_text()


def test_fel_kod_namnger_ratt_roll(env):
    """X3b: den som glömt koden ska till systemadministratören, som sköter kontona (junioren jr_visuell, flöde A)."""
    client, db = env
    r = client.post("/inlogg", data={"token": "fel-kod"}, follow_redirects=False)
    assert "Kontakta systemadministratören." in r.text and "Kontakta registratorn" not in r.text



@pytest.mark.parametrize("roll", ["REVISOR", "BESLUTSFATTARE"])
def test_instruktionen_pa_idag_talar_om_det_som_finns_for_rollen(env, roll):
    """X17 (junioren jr_visuell, flöde B): revisorn och rektorn har ingen Att granska, men instruktionen sa att den fanns."""
    client, db = env
    logga_in(client, roll)
    s = _soup(client, "/")
    ins = s.find(id="instruktion")
    if ins:
        t = ins.get_text(" ", strip=True)
        assert "Att granska" not in t, t
        if roll == "REVISOR":
            assert "Väntar på dig" not in t, t


def test_instruktionen_pa_arendet_lovar_inte_revisorn_knappar(env):
    """X17: revisorn läser ärendet. Den kan inte lägga till handlingar eller avsluta."""
    client, db = env
    logga_in(client, "REVISOR")
    aid = sqlite3.connect(db).execute("SELECT id FROM arende WHERE typ = 'ARENDE' ORDER BY id").fetchone()[0]
    t = _soup(client, f"/arenden/{aid}").find(id="instruktion").get_text(" ", strip=True)
    assert "Godkänn och avsluta" not in t and "Lägg till fler handlingar" not in t, t
    assert "läsa" in t, t



def test_klar_begaran_har_inga_steg_kvar_och_inga_knappar_som_saknas(env):
    """X20 (junioren jr_visuell, flöde E4): på en klar begäran stod stegen kvar, och de nämnde Markera som expedierad,
    som bara finns under Annat sätt."""
    client, db = env
    logga_in(client, "ADMIN")
    c = sqlite3.connect(db)
    c.execute("UPDATE begaran SET status = 'EXPEDIERAD' WHERE id = 3")  # bara läget på sidan prövas här
    c.commit()
    c.close()
    ins = _soup(client, "/begaran/3").select_one(".rubrik-med-hjalp")  # begäran har instruktionen bakom en ikon
    assert ins and "Begäran är klar" in ins.get_text() and not ins.find("ol"), ins
    ins1 = _soup(client, "/begaran/1").select_one(".rubrik-med-hjalp")
    assert ins1.find("ol") and "Markera som skickad" not in ins1.get_text()  # Ändrat medvetet (S5a): nytt namn, ins1.get_text()



def test_beslutet_och_svaret_visar_namnet_pa_den_som_godkande(env):
    """X21 (junioren jr_visuell2, flöde E6): "Granskad och godkänd av 2" — numret i stället för namnet.
    Beslutet, svaret och rättelsen skrev användarens nummer i granskad_av. Hela vägen via HTTP (T1)."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    c = sqlite3.connect(db)
    namn = c.execute("SELECT namn FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id").fetchone()[0]
    fil_ids = [r[0] for r in c.execute("SELECT f.id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id "
                                       "WHERE bh.begaran_id = 1 AND f.roll = 'ORIGINAL'")]
    c.close()
    r = client.post("/api/begaran/1/beslut", headers=_h(client), json={
        "typ": "UTLAMNANDE", "fil_ids": fil_ids, "maskning_ids": [], "lagrum": [], "motivering": "",
        "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}})
    assert r.status_code in (200, 303), r.text
    r = client.post("/api/begaran/1/skicka", headers=_h(client), data={"text": "Hej. Här är handlingarna. [länken läggs automatiskt in här]"})
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    nya = [h for (h,) in c.execute("SELECT h.id FROM handling h JOIN begaran b ON b.arende_id = h.arende_id "
                                   "WHERE b.id = 1 AND h.riktning = 'UPPRATTAD' AND h.granskad_av IS NOT NULL")]
    c.close()
    assert len(nya) >= 2, nya  # beslutet och svaret
    for hid in nya:
        t = _soup(client, f"/handlingar/{hid}").get_text(" ", strip=True)
        assert f"Granskad och godkänd av {namn}" in t, (hid, t[:600])



def test_ingen_rattelse_av_avgiften_nar_svaret_inte_namnde_nagon(env):
    """X22 (junioren jr_visuell2, flöde E6): "Svaret angav 55,00 kr", men svaret om att läsa på plats nämner ingen avgift."""
    from diarium import utlamning
    client, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    b = {"svar_handling_id": 1, "avgift_kr": 55.0, "onskad_form": "PA_STALLET", "sokande": "", "arende_nr": "2026-0001"}
    assert utlamning.rattelse_forslag(c, b, None) is None
    c.close()



def test_nytt_satt_efter_beslutet_laddar_om_svaret(env):
    """X23 (junioren jr_visuell2, flöde E4): byttes "Hur vill personen få handlingarna?" efter beslutet, stod det gamla
    utkastet kvar i rutan, och det var det som skickades. Nu laddas sidan om, och svaret skrivs för det nya sättet."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    c = sqlite3.connect(db)
    fil_ids = [r[0] for r in c.execute("SELECT f.id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id "
                                       "WHERE bh.begaran_id = 1 AND f.roll = 'ORIGINAL'")]
    c.close()
    r = client.post("/api/begaran/1/beslut", headers=_h(client), json={
        "typ": "UTLAMNANDE", "fil_ids": fil_ids, "maskning_ids": [], "lagrum": [], "motivering": "", "onskad_form": "EPOST",
        "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}})
    assert r.status_code in (200, 303), r.text
    s = _soup(client, "/begaran/1")
    f = {"autospara": "1", "sokande": s.select_one("#b-sokande")["value"], "kontakt": s.select_one("#b-kontakt")["value"]}
    # Bara namnet: ingen omladdning mitt i skrivandet.
    r = client.post("/api/begaran/1/uppgifter", headers=_h(client), data={**f, "onskad_form": "EPOST"})
    assert r.status_code == 200 and not r.headers.get("HX-Refresh")
    r = client.post("/api/begaran/1/uppgifter", headers=_h(client), data={**f, "onskad_form": "PAPPER"})
    assert r.status_code == 200 and r.headers.get("HX-Refresh") == "true", r.headers
    assert "Här är kopior av handlingarna" in _soup(client, "/begaran/1").select_one("#svar-text").get_text()



def test_403_sidan_ber_inte_registratorn_fraga_sig_sjalv(env):
    """X24 (junioren): "Fråga registratorn" till registratorn, och samma råd två gånger."""
    client, db = env
    logga_in(client, "ADMIN")
    # P2-IMP-03 (T2): ADMIN får nu se /statistik, så vi provar 403-sidan mot /sakerhetskopia.
    r = client.get("/sakerhetskopia", headers={"accept": "text/html"})
    assert r.status_code == 403
    t = BeautifulSoup(r.text, "html.parser").get_text(" ", strip=True)
    assert "Fråga registratorn" not in t and "Fråga systemadministratören." in t, t[-400:]
    logga_in(client, "REVISOR")
    t = BeautifulSoup(client.get("/begaran/1", headers={"accept": "text/html"}).text, "html.parser").get_text(" ", strip=True)
    assert t.count("Fråga ") == 1, t[-400:]


def test_klar_begaran_sager_inte_expedierad_och_en_hamtning_ar_ental(env):
    """X24 (junioren): "klar och expedierad" fast inget skickats; "1 hämtningar"."""
    from diarium.guide import sidtext
    client, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    c.execute("UPDATE begaran SET status = 'EXPEDIERAD' WHERE id = 3")
    t = sidtext(c, {"roll": "ADMIN", "id": 1}, "/begaran/3")["text"]
    c.close()
    assert t == "Begäran är klar. Inget mer att göra här.", t



def test_avslag_utan_handlingar_far_ingen_omprovning_som_leder_ingenstans(env):
    """X25 (junioren, flöde G): ett avslag när inga handlingar fanns gick att ompröva, men sidan Beslut kräver handlingar i
    listan och skickade tillbaka. Nu erbjuds ingen omprövning, och sidan säger varför."""
    import datetime
    import pymupdf as fitz
    from test_inga_handlingar import _tom_tf
    client, db = env
    bid = _tom_tf(db)
    logga_in(client, "BESLUTSFATTARE")
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", headers=_h(client), follow_redirects=False,
                    data={"beslut": "1", "sokta": "Diariet och pärmen i expeditionen"})
    assert r.status_code == 200, r.text
    logga_in(client, "ADMIN")
    d = fitz.open()
    d.new_page().insert_text((50, 72), "Jag överklagar beslutet.")
    idag = datetime.date.today().isoformat()
    r = client.post(f"/api/begaran/{bid}/overklagande", files={"fil": ("overklagande.pdf", d.tobytes(), "application/pdf")},
                    data={"kom_in": idag, "fick_del": idag, "kanal": "BREV"}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    oid, aid = r.json()["overklagande_id"], r.json()["arende_id"]
    logga_in(client, "BESLUTSFATTARE")
    s = _soup(client, f"/arenden/{aid}")
    assert not s.find("form", attrs={"hx-post": f"/api/overklaganden/{oid}/omprovning"})
    assert "Ompröva beslutet" not in s.find("ol", class_="steg-lista").get_text()
    assert client.post(f"/api/overklaganden/{oid}/omprovning", headers=_h(client)).status_code == 400
