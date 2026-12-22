"""UX-svepet natten 2026-11-12/13 (docs/plan/2026-11-13_ux_svep.md): små fel som en granskning av alla sidor hittade."""
import datetime
import sqlite3

import pymupdf as fitz
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(c):
    return {"X-CSRF": c.cookies.get("csrf", ""), "HX-Request": "true"}


def _soup(c, url):
    r = c.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def test_ux_svep_las_fel_och_instruktioner(env):
    """Samlar läsande kontroller X1–X3b, X7–X8, X13, X17, X22 och X24 över alla roller i en miljö."""
    from diarium import utlamning
    client, db = env

    # X8 + X3b (oinloggad).
    r_oppet = client.get("/oppet/begar")
    if r_oppet.status_code == 200:
        assert "när de är många sidor" not in r_oppet.text
    r_fel = client.post("/inlogg", data={"token": "fel-kod"}, follow_redirects=False)
    assert "Kontakta systemadministratören." in r_fel.text and "Kontakta registratorn" not in r_fel.text

    # X1: datumformat på alla sidor (HUVUDMAN, EHT, ADMIN).
    for roll, url in (("HUVUDMAN", "/huvudman"), ("EHT", "/eht"), ("ADMIN", "/styrdokument"), ("ADMIN", "/gallring")):
        logga_in(client, roll)
        assert _soup(client, url).html.get("data-datumformat"), url

    # X7 + X13 + X24 (ADMIN): GDPR-sidan, checklista 400 med X-Fel-Falt, 403-sidan.
    t_gdpr = _soup(client, "/begaran/2").get_text(" ", strip=True)
    assert "listan ovan" not in t_gdpr
    assert "begäran har inget namn och ingen e-postadress" not in t_gdpr
    r_bes = client.post("/api/begaran/1/beslut", headers={"Authorization": "Bearer admin-token"}, json={
        "typ": "UTLAMNANDE", "fil_ids": [], "maskning_ids": [], "lagrum": [], "motivering": "",
        "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": False}})
    assert r_bes.status_code == 400 and r_bes.headers.get("X-Fel-Falt") == "resten_lamnas_ut" and "sista rutan" in r_bes.json()["detail"]
    r_403 = client.get("/sakerhetskopia", headers={"accept": "text/html"})
    assert r_403.status_code == 403
    t_403 = BeautifulSoup(r_403.text, "html.parser").get_text(" ", strip=True)
    assert "Fråga registratorn" not in t_403 and "Fråga systemadministratören." in t_403

    # X2 + X17 (BESLUTSFATTARE): gallringslänkar utan 403 och instruktion på Idag.
    logga_in(client, "BESLUTSFATTARE")
    for a in _soup(client, "/gallring").select("main a[href]"):
        if a["href"].startswith("/"):
            assert client.get(a["href"], follow_redirects=False).status_code != 403, a["href"]
    ins_b = _soup(client, "/").find(id="sidans-hjalp")
    if ins_b:
        assert "Att granska" not in ins_b.get_text(" ", strip=True)

    # X17 + X24 (REVISOR): instruktion på Idag och ärende, 403-sidan med ett "Fråga ".
    logga_in(client, "REVISOR")
    ins_r = _soup(client, "/").find(id="sidans-hjalp")
    if ins_r:
        t_r = ins_r.get_text(" ", strip=True)
        assert "Att granska" not in t_r and "Väntar på dig" not in t_r
    aid = sqlite3.connect(db).execute("SELECT id FROM arende WHERE typ = 'ARENDE' ORDER BY id").fetchone()[0]
    t_ar = _soup(client, f"/arenden/{aid}").find(id="sidans-hjalp").get_text(" ", strip=True)
    assert "Godkänn och avsluta" not in t_ar and "Lägg till fler handlingar" not in t_ar and "läsa" in t_ar
    t_rev403 = BeautifulSoup(client.get("/begaran/1", headers={"accept": "text/html"}).text, "html.parser").get_text(" ", strip=True)
    assert t_rev403.count("Fråga ") == 1

    # X3 (ADMIN): Mitt konto utan e-post nämner systemadministratören + X22 (rattelse_forslag None vid PA_STALLET).
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    c.execute("UPDATE anvandare SET epost = NULL WHERE roll = 'ADMIN'")
    c.commit()
    b = {"svar_handling_id": 1, "avgift_kr": 55.0, "onskad_form": "PA_STALLET", "sokande": "", "arende_nr": "2026-0001"}
    assert utlamning.rattelse_forslag(c, b, None) is None
    c.close()
    logga_in(client, "ADMIN")
    t_mk = _soup(client, "/mitt-konto").get_text(" ", strip=True)
    assert "Be systemadministratören lägga till den." in t_mk and "Be registratorn" not in t_mk


def test_ux_svep_handling_klagomal_och_klar_begaran(env, klagomal_ai):
    """X5 (länk till klagomålets frågor), X16 (lägga handling i ärende + T3), X20 och X24b (klar begäran)."""
    from diarium.guide import sidtext
    client, db = env

    # X16: revisorn ser inte #lagg-arende-nr, registratorn lägger handling i öppet ärende.
    c = sqlite3.connect(db)
    hid = c.execute("SELECT h.id FROM handling h WHERE h.arende_id IS NULL AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
                    "AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.handling_id = h.id) "
                    "AND NOT EXISTS (SELECT 1 FROM begaran b WHERE b.kalla_handling_id = h.id) ORDER BY h.id").fetchone()[0]
    c.close()
    logga_in(client, "REVISOR")
    assert not _soup(client, f"/handlingar/{hid}").select_one("#lagg-arende-nr")
    logga_in(client, "ADMIN")
    val = _soup(client, f"/handlingar/{hid}").select_one("#lagg-arende-nr")
    assert val
    nr = [o["value"] for o in val.select("option") if o["value"]][0]
    assert client.post(f"/api/handlingar/{hid}/arende", data={"arende_nr": nr}, headers=_h(client)).status_code == 200
    assert nr in _soup(client, f"/handlingar/{hid}").select_one("#arende").get_text()

    # X20 + X24b: klar begäran har inga steg kvar och säger inte expedierad.
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    c.execute("UPDATE begaran SET status = 'EXPEDIERAD' WHERE id = 3")
    c.commit()
    assert sidtext(c, {"roll": "ADMIN", "id": 1}, "/begaran/3")["text"] == "Begäran är klar. Inget mer att göra här."
    c.close()
    ins3 = _soup(client, "/begaran/3").select_one(".rubrik-med-hjalp")
    assert ins3 and "Begäran är klar" in ins3.get_text() and not ins3.find("ol")
    ins1 = _soup(client, "/begaran/1").select_one(".rubrik-med-hjalp")
    assert ins1.find("ol") and "Markera som skickad" not in ins1.get_text()

    # X5: rektorns yttrande-länk på Idag leder till #klagomal-fragor.
    aid = client.post("/api/arenden", data={"rubrik": "Klagomål om läxor", "typ": "KLAGOMAL"}, headers=_h(client)).json()["id"]
    client.post(f"/api/klagomal/{aid}/steg", data={"steg": "begar_yttrande", "yttrande_senast": "2026-12-01"}, headers=_h(client))
    logga_in(client, "BESLUTSFATTARE")
    a = _soup(client, "/").select_one(f'#att-gora a[href^="/arenden/{aid}"]')
    assert a and a["href"] == f"/arenden/{aid}#klagomal-fragor"
    assert _soup(client, f"/arenden/{aid}").find(id="klagomal-fragor")


def test_beslut_nytt_satt_och_namn_pa_den_som_godkande(env):
    """X23 (nytt utlämningssätt laddar om svaret) och X21 (beslutet och svaret visar namnet på den som godkände)."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    c = sqlite3.connect(db)
    namn = c.execute("SELECT namn FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id").fetchone()[0]
    fil_ids = [r[0] for r in c.execute("SELECT f.id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id "
                                       "WHERE bh.begaran_id = 1 AND f.roll = 'ORIGINAL'")]
    c.close()
    r = client.post("/api/begaran/1/beslut", headers=_h(client), json={
        "typ": "UTLAMNANDE", "fil_ids": fil_ids, "maskning_ids": [], "lagrum": [], "motivering": "", "onskad_form": "EPOST",
        "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}})
    assert r.status_code in (200, 303), r.text

    # X23: bara spara samma form → ingen HX-Refresh; byta till PAPPER → HX-Refresh och uppdaterad svarstext.
    s = _soup(client, "/begaran/1")
    f = {"autospara": "1", "sokande": s.select_one("#b-sokande")["value"], "kontakt": s.select_one("#b-kontakt")["value"]}
    r_ej = client.post("/api/begaran/1/uppgifter", headers=_h(client), data={**f, "onskad_form": "EPOST"})
    assert r_ej.status_code == 200 and not r_ej.headers.get("HX-Refresh")
    r_ny = client.post("/api/begaran/1/uppgifter", headers=_h(client), data={**f, "onskad_form": "PAPPER"})
    assert r_ny.status_code == 200 and r_ny.headers.get("HX-Refresh") == "true"
    assert "Här är kopior av handlingarna" in _soup(client, "/begaran/1").select_one("#svar-text").get_text()

    # X21: skicka svaret och kontrollera att både beslut och svar visar namnet (inte id-numret).
    assert client.post("/api/begaran/1/uppgifter", headers=_h(client), data={**f, "onskad_form": "EPOST"}).status_code == 200
    assert client.post("/api/begaran/1/skicka", headers=_h(client),
                       data={"text": "Hej. Här är handlingarna. [länken läggs automatiskt in här]"}).status_code == 200
    c = sqlite3.connect(db)
    nya = [h for (h,) in c.execute("SELECT h.id FROM handling h JOIN begaran b ON b.arende_id = h.arende_id "
                                   "WHERE b.id = 1 AND h.riktning = 'UPPRATTAD' AND h.granskad_av IS NOT NULL")]
    c.close()
    assert len(nya) >= 2, nya
    for hid in nya:
        assert f"Granskad och godkänd av {namn}" in _soup(client, f"/handlingar/{hid}").get_text(" ", strip=True)


def test_avslag_utan_handlingar_far_ingen_omprovning_som_leder_ingenstans(env):
    """X25: ett avslag när inga handlingar fanns erbjuder ingen omprövning."""
    from test_inga_handlingar import _tom_tf
    client, db = env
    bid = _tom_tf(db)
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/begaran/{bid}/inga-handlingar", headers=_h(client), follow_redirects=False,
                       data={"beslut": "1", "sokta": "Diariet och pärmen i expeditionen"}).status_code == 200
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
