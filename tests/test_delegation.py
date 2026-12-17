"""Gate (senior): styrelsens delegationsbeslut styr vem som får besluta om maskning och avslag.
Utkast i Inställningar, PDF för underskrift, skannat beslut registreras i diariet. Registratorn förbereder maskning.
"""
import io
import json
import sqlite3

import pymupdf as fitz
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_begaran_ko import _post, _klient, _karins_begaran, _id, _utredning_fil, _beslut


def _ladda_upp(c, did, data, bekraftar=True, namn="underskrivet.pdf", mime="application/pdf"):
    return c.post(f"/api/delegation/{did}/underskriven", files={"file": (namn, data, mime)},
                  data={"bekraftar": "1"} if bekraftar else {},
                  headers={"X-CSRF": c.cookies.get("csrf"), "HX-Request": "true"}, follow_redirects=False)


def _utkast(c, person_ids, galler_fran=None):
    data = {"person_ids": [str(p) for p in person_ids]}
    if galler_fran:
        data["galler_fran"] = galler_fran
    return _post(c, "/api/delegation", data)


def _signerad(pdf):
    doc = fitz.open(stream=pdf)
    doc[-1].insert_text((60, 780), "Anna Ordförande (underskrift)", fontsize=11)
    return doc.tobytes()


def test_demo_bo_har_delegation_och_rita_inte(env):
    client, db = env
    assert rader(db, "SELECT status FROM delegation") == "GALLER"
    assert rader(db, "SELECT far_besluta FROM anvandare WHERE roll = 'BESLUTSFATTARE'") == 1
    assert rader(db, "SELECT far_besluta FROM anvandare WHERE roll = 'ADMIN'") == 0
    hid = rader(db, "SELECT handling_id FROM delegation")
    assert rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}").startswith("Delegationsbeslut")
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser").find(id="beslutsratt")
    assert "Bo Beslutsfattare" in s.get_text() and s.find("a", href=f"/handlingar/{hid}")


def test_ratten_ges_och_tas_bort_inte_utan_beslut(env):
    """Rätten ges och tas bort bara med registrerade styrelsebeslut (delegation, återkallelse). Det finns ingen genväg
    som en registrator kan använda: inte för att ge rätten, inte för att ta bort den eller skriva om delegation_ref."""
    client, db = env
    rita = _klient(client, "ADMIN")
    bo_id = _id(db, "BESLUTSFATTARE")
    ref = rader(db, f"SELECT delegation_ref FROM anvandare WHERE id = {bo_id}")
    for id_, data in ((_id(db, "ADMIN"), {"far_besluta": "1", "delegation_ref": "Styrelsen § 4"}),
                      (bo_id, {"far_besluta": "0", "delegation_ref": "bluff 123"})):
        assert _post(rita, f"/api/anvandare/{id_}/behorighet", data).status_code in (404, 405)
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {_id(db, 'ADMIN')}") == 0
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {bo_id}") == 1
    assert rader(db, f"SELECT delegation_ref FROM anvandare WHERE id = {bo_id}") == ref


def test_registrator_forbereder_maskning_men_beslutar_inte(env):
    client, db = env
    rita, bid, fil = _klient(client, "ADMIN"), _karins_begaran(db), _utredning_fil(db)
    assert _post(rita, "/api/maskning", {"fil_id": str(fil), "text": "Elsa", "lagrum": "OSL 23:2 st.2"}).status_code == 200
    ids = [r[0] for r in sqlite3.connect(db).execute(f"SELECT id FROM maskning WHERE fil_id = {fil} AND status = 'FORSLAG'")]
    assert _post(rita, f"/api/maskning/{ids[-1]}/ta-bort").status_code == 200
    assert _beslut(rita, bid, "DELVIS_AVSLAG", ids[:-1], "admin-token").status_code == 403
    # Beslutssidan säger vem som får besluta och har en knapp för att be hen.
    s = BeautifulSoup(rita.get(f"/beslut/{bid}").text, "html.parser")
    ruta = s.find(class_="behover-ratt")
    assert ruta and "Bo Beslutsfattare" in ruta.get_text() and "Du får inte besluta" in ruta.get_text()
    assert s.find("form", class_="maska-form"), "registratorn ska kunna förbereda maskningen"
    assert "Noah" in s.get_text(), "rutlistan visar texten under rutan"


def test_hela_flodet_utkast_underskrift_registrering(env):
    client, db = env
    rita, bo = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE")
    rita_id, bo_id, rut_id = _id(db, "ADMIN"), _id(db, "BESLUTSFATTARE"), _id(db, "REVISOR")
    # Bara registratorn gör utkast, och en revisor kan inte få rätten.
    assert _utkast(bo, [bo_id]).status_code == 403
    assert _utkast(rita, [rut_id]).status_code == 400
    assert _utkast(rita, []).status_code == 400
    # Ändrat medvetet (pass 03, punkt 11 och 12, beslut av användaren 2026-12-11): ett datum efter i dag sätter nu
    # beslutet i kraft först den dagen. Det här flödet prövar ett beslut som gäller direkt, därför ett datum som har varit.
    # Ett datum längre fram prövas i test_beslut_med_senare_datum_vantar_och_det_forra_galler_till_dess.
    r = _utkast(rita, [rita_id, bo_id], "2026-02-01")
    assert r.status_code == 200, r.text
    did = r.json()["id"]
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {rita_id}") == 0, "utkastet ger ingen rätt"
    pdf = rita.get(f"/api/delegation/{did}/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    text = "".join(p.get_text() for p in fitz.open(stream=pdf.content))
    for maste in ("Delegationsbeslut", "2 kap. 3 a §", "Offentlighetsprincipen", "Rita Registrator", "Bo Beslutsfattare",
                  "Kontrollkod: D", "Ordförande", "Exempelskolan AB", "AI-stödet"):
        assert maste in text, maste
    assert "[kontrollera" not in text  # inga juristanteckningar i beslutet (användaren 2026-10-17)
    assert "Delegationsbeslut om allmänna handlingar" not in text and "2027-01-01" not in text.replace("-\n", "-")
    assert _klient(client, "REVISOR").get(f"/api/delegation/{did}/pdf").status_code == 403
    # Utkastet utan underskrift, utan bekräftelse eller fel filtyp går inte att registrera.
    assert _ladda_upp(rita, did, pdf.content).status_code == 400
    signerad = _signerad(pdf.content)
    assert _ladda_upp(rita, did, signerad, bekraftar=False).status_code == 400
    assert _ladda_upp(rita, did, b"hej", namn="x.txt", mime="text/plain").status_code == 400
    assert _ladda_upp(bo, did, signerad).status_code == 403
    r = _ladda_upp(rita, did, signerad)
    assert r.status_code == 200, r.text
    hid = r.json()["handling_id"]
    assert rader(db, f"SELECT status FROM delegation WHERE id = {did}") == "GALLER"
    assert rader(db, "SELECT COUNT(*) FROM delegation WHERE status = 'GALLER'") == 1
    assert rader(db, "SELECT COUNT(*) FROM delegation WHERE status = 'UPPHORD'") == 1
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {rita_id}") == 1
    assert rader(db, f"SELECT delegation_ref FROM anvandare WHERE id = {rita_id}")== f"(handling {hid})"
    assert rader(db, f"SELECT riktning FROM handling WHERE id = {hid}") == "UPPRATTAD"
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") is None  # fri handling, inget ärende (2026-10-08)
    assert rader(db, f"SELECT COUNT(*) FROM notis WHERE anvandare_id = {bo_id} AND handling_id = {hid}") == 1
    assert rader(db, f"SELECT COUNT(*) FROM notis WHERE anvandare_id = {rut_id} AND handling_id = {hid}") == 1
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'delegation' AND rad_id = '{did}'") >= 2
    # Nu får Rita besluta om AI:ns maskning (hon har inte själv lagt till den).
    rita2 = _klient(client, "ADMIN")
    bid = _karins_begaran(db)
    ids = [r[0] for r in sqlite3.connect(db).execute(f"SELECT id FROM maskning WHERE fil_id = {_utredning_fil(db)} AND status = 'FORSLAG'")]
    s = BeautifulSoup(rita2.get(f"/beslut/{bid}").text, "html.parser")
    assert s.find(class_="behover-ratt") is None and s.select_one("form[hx-confirm]")
    assert _beslut(rita2, bid, "DELVIS_AVSLAG", ids, "admin-token").status_code == 200
    # Ett nytt beslut utan Bo tar bort hans rätt.
    did2 = _utkast(rita2, [rita_id]).json()["id"]
    pdf2 = rita2.get(f"/api/delegation/{did2}/pdf").content
    assert _ladda_upp(rita2, did2, _signerad(pdf2)).status_code == 200
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {bo_id}") == 0


def test_utkast_kan_tas_bort(env):
    client, db = env
    rita = _klient(client, "ADMIN")
    did = _utkast(rita, [_id(db, "ADMIN")]).json()["id"]
    s = BeautifulSoup(rita.get("/installningar").text, "html.parser").find(id="beslutsratt")
    assert s.find("a", href=f"/api/delegation/{did}/pdf") and s.find("input", attrs={"type": "file"})
    assert _post(rita, f"/api/delegation/{did}/ta-bort").status_code == 200
    assert rader(db, f"SELECT status FROM delegation WHERE id = {did}") == "BORTTAGET"
    assert _post(rita, f"/api/delegation/{did}/ta-bort").status_code == 404


def test_onskad_form_forvals_fran_mejlet(env):
    client, db = env
    bid = _karins_begaran(db)
    assert rader(db, f"SELECT sokande_kontakt FROM begaran WHERE id = {bid}") == "karin.s@example.se"
    assert rader(db, f"SELECT onskad_form FROM begaran WHERE id = {bid}") == "EPOST"
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    sel = s.find("select", id="b-form")
    assert sel and sel.find("option", selected=True)["value"] == "EPOST"
    assert s.find(id="b-kontakt")["value"] == "karin.s@example.se"
    # Sök fler handlingar ligger under Handlingar i begäran, som en utfällbar rad.
    assert s.find(id="valda").find("details", id="sok")


def _pdf_text(pdf):
    return "".join(p.get_text() for p in fitz.open(stream=pdf))


def _avregistrera(c, person_id):
    return _post(c, "/api/delegation/aterkallelse", {"person_id": str(person_id)})


def _ge_ratt(env_db, client, *roller):
    """Ge fler personer rätten med ett registrerat delegationsbeslut. Returnerar deras id."""
    rita = _klient(client, "ADMIN")
    ids = [_id(env_db, r) for r in roller]
    did = _utkast(rita, ids).json()["id"]
    assert _ladda_upp(rita, did, _signerad(rita.get(f"/api/delegation/{did}/pdf").content)).status_code == 200
    return rita, ids


def test_avregistrera_gor_utkast_utan_att_ta_bort_ratten(env):
    client, db = env
    rita, bo = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE")
    rita_id, bo_id, rut_id = _id(db, "ADMIN"), _id(db, "BESLUTSFATTARE"), _id(db, "REVISOR")
    assert _avregistrera(bo, bo_id).status_code == 403
    assert _avregistrera(rita, rita_id).status_code == 400, "Rita har ingen rätt att återkalla"
    assert _avregistrera(rita, rut_id).status_code == 400
    assert _avregistrera(rita, 9999).status_code == 400
    r = _avregistrera(rita, bo_id)
    assert r.status_code == 200 and r.headers["HX-Refresh"] == "true"
    did = r.json()["id"]
    assert rader(db, f"SELECT typ || status FROM delegation WHERE id = {did}") == "ATERKALLELSEUTKAST"
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {bo_id}") == 1, "rätten ligger kvar tills beslutet är registrerat"
    assert _avregistrera(rita, bo_id).json()["id"] == did, "samma person läggs inte till två gånger"
    # Det gällande delegationsbeslutet påverkas inte av utkastet.
    assert rader(db, "SELECT COUNT(*) FROM delegation WHERE typ = 'DELEGATION' AND status = 'GALLER'") == 1
    s = BeautifulSoup(rita.get("/installningar").text, "html.parser").find(id="beslutsratt")
    # Ändrat medvetet (genomgången 2026-11-03): rubriken är "Väntar på underskrift" + "Beslut om återkallelse", som för
    # styrdokumenten, i stället för "Utkast till beslut om återkallelse som väntar på underskrift".
    assert "Beslut om återkallelse" in s.get_text() and "Återkallelse väntar på underskrift" in s.get_text()
    assert s.find("a", href=f"/api/delegation/aterkallelse/{did}/pdf")
    assert s.find("form", attrs={"hx-post": f"/api/delegation/aterkallelse/{did}/underskriven"})
    assert not s.find("form", attrs={"hx-post": f"/api/anvandare/{bo_id}/behorighet"})
    assert "Ta bort rätten att besluta" not in s.get_text()


def test_avregistrera_laggs_till_i_utkastet_och_kan_tas_bort(env):
    client, db = env
    rita, (rita_id, bo_id) = _ge_ratt(db, client, "ADMIN", "BESLUTSFATTARE")
    d1 = _avregistrera(rita, bo_id).json()["id"]
    d2 = _avregistrera(rita, rita_id).json()["id"]
    assert d1 == d2 and rader(db, "SELECT COUNT(*) FROM delegation WHERE typ = 'ATERKALLELSE' AND status = 'UTKAST'") == 1
    assert sorted(p["namn"] for p in json.loads(rader(db, f"SELECT personer FROM delegation WHERE id = {d1}"))) \
        == ["Bo Beslutsfattare", "Rita Registrator"]
    # Ett nytt delegationsbeslut tar inte bort utkastet till återkallelse, och tvärtom.
    assert _post(rita, "/api/delegation", {"person_ids": [str(rita_id)]}).status_code == 200
    assert rader(db, f"SELECT status FROM delegation WHERE id = {d1}") == "UTKAST"
    assert _post(rita, f"/api/delegation/{d1}/ta-bort").status_code == 404, "grundflödets ta-bort rör inte återkallelser"
    assert _post(rita, f"/api/delegation/aterkallelse/{d1}/ta-bort").status_code == 200
    assert rader(db, f"SELECT status FROM delegation WHERE id = {d1}") == "BORTTAGET"
    assert _post(rita, f"/api/delegation/aterkallelse/{d1}/ta-bort").status_code == 404
    assert rader(db, "SELECT COUNT(*) FROM anvandare WHERE far_besluta = 1") == 2


def test_aterkallelse_pdf_text(env):
    client, db = env
    rita, bo_id = _klient(client, "ADMIN"), _id(db, "BESLUTSFATTARE")
    did = _avregistrera(rita, bo_id).json()["id"]
    pdf = rita.get(f"/api/delegation/aterkallelse/{did}/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    text = _pdf_text(pdf.content)
    nr = rader(db, "SELECT handling_id FROM delegation WHERE status = 'GALLER'")
    for maste in ("Beslut om återkallelse av delegation", "Exempelskolan AB", "Kontrollkod: A", "Bo Beslutsfattare", "Beslutet gäller från den dag",
                  "Ordförande", "Ledamot", "Ort och datum", "Så registreras beslutet", "2 kap. 3 a §", "6 kap.", "23 kap.", "29 kap.",
                  f"delegationsbeslutet, handling {nr}."):
        assert maste in text, maste
    assert "[kontrollera" not in text
    assert "2027-01-01" not in text.replace("-\n", "-") and "Delegationsbeslut om allmänna handlingar" not in text
    # Samma lagstöd som i delegationsbeslutet.
    assert "Offentlighetsprincipen betyder" in text and "Skollagen (2010:800) 29 kap. 16–16 f §§" in text.replace("\n", " ")
    assert _klient(client, "REVISOR").get(f"/api/delegation/aterkallelse/{did}/pdf").status_code == 403
    assert rita.get(f"/api/delegation/{did}/pdf").status_code == 404, "grundflödets PDF är bara för delegationsbeslut"


def test_registrera_aterkallelse(env):
    client, db = env
    rita, (rita_id, bo_id) = _ge_ratt(db, client, "ADMIN", "BESLUTSFATTARE")
    bo = _klient(client, "BESLUTSFATTARE")
    rut_id = _id(db, "REVISOR")
    gallande = rader(db, "SELECT id FROM delegation WHERE status = 'GALLER'")
    did = _avregistrera(rita, bo_id).json()["id"]
    pdf = rita.get(f"/api/delegation/aterkallelse/{did}/pdf").content
    signerad = _signerad(pdf)
    up = lambda *a, **k: rita.post(f"/api/delegation/aterkallelse/{did}/underskriven", files={"file": ("a.pdf", a[0], k.get("mime", "application/pdf"))},
                                   data={"bekraftar": "1"} if k.get("bekraftar", True) else {},
                                   headers={"X-CSRF": rita.cookies.get("csrf"), "HX-Request": "true"})
    assert up(pdf).status_code == 400, "utkastet utan underskrift"
    assert up(signerad, bekraftar=False).status_code == 400
    assert up(b"hej", mime="text/plain").status_code == 400
    assert bo.post(f"/api/delegation/aterkallelse/{did}/underskriven", files={"file": ("a.pdf", signerad, "application/pdf")},
                   data={"bekraftar": "1"}, headers={"X-CSRF": bo.cookies.get("csrf")}).status_code == 403
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {bo_id}") == 1
    r = up(signerad)
    assert r.status_code == 200, r.text
    hid = r.json()["handling_id"]
    # Bara Bo förlorar rätten. Rita behåller den.
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {bo_id}") == 0
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {rita_id}") == 1
    # Beslutet blir aldrig det gällande delegationsbeslutet.
    assert rader(db, f"SELECT status FROM delegation WHERE id = {did}") == "REGISTRERAD"
    assert rader(db, "SELECT COUNT(*) FROM delegation WHERE typ = 'DELEGATION' AND status = 'GALLER'") == 1
    assert rader(db, "SELECT id FROM delegation WHERE typ = 'DELEGATION' AND status = 'GALLER'") == gallande
    # En fri handling, inget ärende (användaren 2026-10-08).
    # Ändrat medvetet (K2, beslut av användaren 2026-12-06, docs/plan/2026-12-06_komplett_ihp_klassa.md):
    # Delegationsbeslut hör nu till KlaSSa-process 1.1 Ledning och styrning i stället för 9.9 Övrigt.
    assert rader(db, f"SELECT riktning || avsandare || process_kod FROM handling WHERE id = {hid}") == "UPPRATTADStyrelsen1.1"
    assert rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}") == "Beslut om återkallelse av delegation – maskning och avslag"
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") is None
    # Loggen och notiserna.
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'delegation' AND rad_id = '{did}'") >= 2
    rad = sqlite3.connect(db).execute(f"SELECT fore, efter FROM audit_logg WHERE tabell = 'anvandare' AND rad_id = '{bo_id}' "
                                      "AND atgard = 'UPDATE' ORDER BY id DESC LIMIT 1").fetchone()
    assert '"far_besluta": 1' in rad[0] and '"far_besluta": 0' in rad[1]
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'anvandare' AND rad_id = '{rita_id}' AND efter LIKE '%aterkallelse%'") == 0
    assert rader(db, f"SELECT COUNT(*) FROM notis WHERE anvandare_id = {bo_id} AND handling_id = {hid}") == 1
    assert rader(db, f"SELECT COUNT(*) FROM notis WHERE anvandare_id = {rut_id} AND handling_id = {hid}") == 1
    assert rader(db, f"SELECT COUNT(*) FROM notis WHERE anvandare_id = {rita_id} AND handling_id = {hid}") == 0
    # Utkastet är förbrukat.
    assert up(signerad).status_code == 404


def test_aterkallelse_loggar_inget_om_rattan_redan_ar_borta(env):
    client, db = env
    rita, bo_id = _klient(client, "ADMIN"), _id(db, "BESLUTSFATTARE")
    # Har rätten tagits bort medan utkastet väntar, påverkar registreringen ingen annan.
    did = _avregistrera(rita, bo_id).json()["id"]
    sqlite3.connect(db).execute(f"UPDATE anvandare SET far_besluta = 0 WHERE id = {bo_id}").connection.commit()
    pdf = rita.get(f"/api/delegation/aterkallelse/{did}/pdf").content
    assert _ladda_upp(rita, did, _signerad(pdf)).status_code == 404, "grundflödet registrerar inga återkallelser"
    assert rita.post(f"/api/delegation/aterkallelse/{did}/underskriven", files={"file": ("a.pdf", _signerad(pdf), "application/pdf")},
                     data={"bekraftar": "1"}, headers={"X-CSRF": rita.cookies.get("csrf")}).status_code == 200
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'anvandare' AND rad_id = '{bo_id}' AND efter LIKE '%aterkallelse%'") == 0


def test_avstangning_tar_bort_rattan_och_aktivera_ger_inte_tillbaka_den(env):
    client, db = env
    sam, bo_id = _klient(client, "SYSADMIN"), _id(db, "BESLUTSFATTARE")
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {bo_id}") == 1
    assert _post(sam, f"/api/anvandare/{bo_id}/inaktivera").status_code == 200
    assert rader(db, f"SELECT aktiv || far_besluta FROM anvandare WHERE id = {bo_id}") == "00"
    fore, efter = [json.loads(x) for x in sqlite3.connect(db).execute(
        f"SELECT fore, efter FROM audit_logg WHERE tabell = 'anvandare' AND rad_id = '{bo_id}' ORDER BY id DESC LIMIT 1").fetchone()]
    assert fore == {"aktiv": 1, "far_besluta": 1} and efter == {"aktiv": 0, "far_besluta": 0}
    assert _post(sam, f"/api/anvandare/{bo_id}/aktivera").status_code == 200
    assert rader(db, f"SELECT aktiv || far_besluta FROM anvandare WHERE id = {bo_id}") == "10", "rätten kommer inte tillbaka"
    assert not kan_besluta_i_db(db, bo_id)
    # Bara ett nytt registrerat delegationsbeslut ger rätten.
    rita = _klient(client, "ADMIN")
    did = _utkast(rita, [bo_id]).json()["id"]
    assert _ladda_upp(rita, did, _signerad(rita.get(f"/api/delegation/{did}/pdf").content)).status_code == 200
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {bo_id}") == 1


def kan_besluta_i_db(db, uid):
    from diarium.delegation import kan_besluta
    roll, far = sqlite3.connect(db).execute("SELECT roll, far_besluta FROM anvandare WHERE id = ?", (uid,)).fetchone()
    return kan_besluta(roll, far)


def test_avstangd_tas_ur_utkast_till_aterkallelse(env):
    client, db = env
    rita, (rita_id, bo_id) = _ge_ratt(db, client, "ADMIN", "BESLUTSFATTARE")
    sam = _klient(client, "SYSADMIN")
    did = _avregistrera(rita, bo_id).json()["id"]
    assert _avregistrera(rita, rita_id).json()["id"] == did
    rita.get(f"/api/delegation/aterkallelse/{did}/pdf")
    assert rader(db, f"SELECT utkast_sha FROM delegation WHERE id = {did}")
    kod = rader(db, f"SELECT personer FROM delegation WHERE id = {did}")
    assert _post(sam, f"/api/anvandare/{bo_id}/inaktivera").status_code == 200
    # Bo är borta ur utkastet, sha nollställd (ny PDF och ny kontrollkod), utkastet lever kvar för Rita.
    assert [p["namn"] for p in json.loads(rader(db, f"SELECT personer FROM delegation WHERE id = {did}"))] == ["Rita Registrator"]
    assert json.loads(kod) != json.loads(rader(db, f"SELECT personer FROM delegation WHERE id = {did}"))
    assert rader(db, f"SELECT utkast_sha FROM delegation WHERE id = {did}") is None
    assert rader(db, f"SELECT status FROM delegation WHERE id = {did}") == "UTKAST"
    assert "Bo Beslutsfattare" not in _pdf_text(rita.get(f"/api/delegation/aterkallelse/{did}/pdf").content)
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'delegation' AND rad_id = '{did}' AND orsak = 'personen är avstängd'") == 1
    # Stängs även den sista av blir utkastet tomt och tas bort, med en logg.
    assert _post(sam, f"/api/anvandare/{rita_id}/inaktivera").status_code == 200
    assert rader(db, f"SELECT status FROM delegation WHERE id = {did}") == "BORTTAGET"
    assert rader(db, "SELECT COUNT(*) FROM delegation WHERE typ = 'ATERKALLELSE' AND status = 'UTKAST'") == 0
    efter = [json.loads(x[0]) for x in sqlite3.connect(db).execute(
        f"SELECT efter FROM audit_logg WHERE tabell = 'delegation' AND rad_id = '{did}' ORDER BY id")]
    assert efter[-1] == {"typ": "ATERKALLELSE", "status": "BORTTAGET"}


def test_avstangning_lamnar_utkast_till_delegation_ifred(env):
    client, db = env
    rita, bo_id, sam = _klient(client, "ADMIN"), _id(db, "BESLUTSFATTARE"), _klient(client, "SYSADMIN")
    did = _utkast(rita, [bo_id]).json()["id"]
    assert _post(sam, f"/api/anvandare/{bo_id}/inaktivera").status_code == 200
    assert rader(db, f"SELECT status FROM delegation WHERE id = {did}") == "UTKAST"
    assert [p["id"] for p in json.loads(rader(db, f"SELECT personer FROM delegation WHERE id = {did}"))] == [bo_id]


def _anv(db, roll):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    r = dict(c.execute("SELECT * FROM anvandare WHERE roll = ?", (roll,)).fetchone())
    c.close()
    return r


def _sql(db, sql, *args):
    c = sqlite3.connect(db)
    c.execute(sql, args)
    c.commit()
    c.close()


def test_utkast_kraver_ett_riktigt_datum_och_riktiga_siffror(env):
    client, db = env
    rita, bo_id = _klient(client, "ADMIN"), _id(db, "BESLUTSFATTARE")
    for fel in ("i morse!!!", "2027-13-45", "2027-02-30", "20270101", "2027-1-15 x", "²⁰²⁷-⁰¹-¹⁵", "٢٠٢٧-٠١-١٥"):
        r = _utkast(rita, [bo_id], fel)
        assert r.status_code == 400 and "ÅÅÅÅ-MM-DD" in r.json()["detail"], fel
    # "²" är en siffra för isdigit() men inget id: ett fel i stället för ett krasch.
    for fel in ("²", "٣"):
        r = _post(rita, "/api/delegation", {"person_ids": [fel], "galler_fran": ""})
        assert r.status_code == 400 and "minst en person" in r.json()["detail"], fel
    assert rader(db, "SELECT COUNT(*) FROM delegation WHERE status = 'UTKAST'") == 0
    r = _utkast(rita, [bo_id], "2027-02-01")
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT galler_fran FROM delegation WHERE id = {r.json()['id']}") == "2027-02-01"


def test_utkast_loggar_fore_nar_det_ersatts_eller_tas_bort(env):
    client, db = env
    rita, bo_id = _klient(client, "ADMIN"), _id(db, "BESLUTSFATTARE")
    forsta = _utkast(rita, [bo_id]).json()["id"]
    andra = _utkast(rita, [bo_id]).json()["id"]
    assert _post(rita, f"/api/delegation/{andra}/ta-bort").status_code == 200
    for did in (forsta, andra):
        fore, efter = sqlite3.connect(db).execute(
            f"SELECT fore, efter FROM audit_logg WHERE tabell = 'delegation' AND rad_id = '{did}' ORDER BY id DESC LIMIT 1").fetchone()
        assert json.loads(fore) == {"status": "UTKAST"} and json.loads(efter) == {"status": "BORTTAGET"}


def test_registrera_loggar_det_som_faktiskt_hande_med_rattan(env):
    """Utkastet innehåller Bo, men Bo stängdes av före registreringen: loggen får inte säga att Bo fick rätten."""
    client, db = env
    rita, rita_id, bo_id = _klient(client, "ADMIN"), _id(db, "ADMIN"), _id(db, "BESLUTSFATTARE")
    did = _utkast(rita, [rita_id, bo_id]).json()["id"]
    signerad = _signerad(rita.get(f"/api/delegation/{did}/pdf").content)
    _sql(db, "UPDATE anvandare SET aktiv = 0 WHERE id = ?", bo_id)  # rätten ligger kvar tills beslutet registreras
    assert _ladda_upp(rita, did, signerad).status_code == 200
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {bo_id}") == 0
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {rita_id}") == 1

    def logg(uid):
        fore, efter = sqlite3.connect(db).execute(
            f"SELECT fore, efter FROM audit_logg WHERE tabell = 'anvandare' AND rad_id = '{uid}' ORDER BY id DESC LIMIT 1").fetchone()
        return json.loads(fore)["far_besluta"], json.loads(efter)["far_besluta"]
    assert logg(bo_id) == (1, 0), "Bo förlorade rätten: loggen säger det, inte att hen fick den"
    assert logg(rita_id) == (0, 1)
    fick_inte = json.loads(rader(db, f"SELECT efter FROM audit_logg WHERE tabell = 'delegation' AND rad_id = '{did}' "
                                     "AND efter LIKE '%GALLER%' ORDER BY id DESC LIMIT 1"))["fick_inte_ratt"]
    assert fick_inte == ["Bo Beslutsfattare"]


def test_registrera_nekas_nar_ingen_i_beslutet_kan_fa_rattan(env):
    client, db = env
    rita, bo_id = _klient(client, "ADMIN"), _id(db, "BESLUTSFATTARE")
    sam = _klient(client, "SYSADMIN")
    gallande = rader(db, "SELECT id FROM delegation WHERE status = 'GALLER'")
    handlingar = rader(db, "SELECT COUNT(*) FROM handling")
    did = _utkast(rita, [bo_id]).json()["id"]
    signerad = _signerad(rita.get(f"/api/delegation/{did}/pdf").content)
    assert _post(sam, f"/api/anvandare/{bo_id}/inaktivera").status_code == 200
    _sql(db, "UPDATE anvandare SET far_besluta = 1 WHERE roll = 'ADMIN'")  # någon annan har rätten kvar
    r = _ladda_upp(rita, did, signerad)
    assert r.status_code == 400
    assert r.json()["detail"] == "Ingen i beslutet kan få rätten att besluta: Bo Beslutsfattare. Gör ett nytt utkast."
    # Inget har ändrats: utkastet väntar, det gamla beslutet gäller, ingen handling registrerades.
    assert rader(db, f"SELECT status FROM delegation WHERE id = {did}") == "UTKAST"
    assert rader(db, "SELECT id FROM delegation WHERE status = 'GALLER'") == gallande
    assert rader(db, "SELECT COUNT(*) FROM handling") == handlingar
    assert rader(db, "SELECT COUNT(*) FROM anvandare WHERE far_besluta = 1") == 1


def test_beslut_med_senare_datum_vantar_och_det_forra_galler_till_dess(env):
    """Pass 03, punkt 11 och 12: ett beslut som gäller från ett senare datum ger ingen rätt och tar ingen rätt förrän
    den dagen. Diarium-watch sätter det i kraft (delegation.aktivera_vantande)."""
    from datetime import date, timedelta
    from diarium import delegation
    from diarium.db import connect
    client, db = env
    rita, rita_id, bo_id = _klient(client, "ADMIN"), _id(db, "ADMIN"), _id(db, "BESLUTSFATTARE")
    gammalt = rader(db, "SELECT id FROM delegation WHERE status = 'GALLER'")
    dag = (date.today() + timedelta(days=30)).isoformat()
    did = _utkast(rita, [rita_id], dag).json()["id"]
    r = _ladda_upp(rita, did, _signerad(rita.get(f"/api/delegation/{did}/pdf").content))
    assert r.status_code == 200, r.text
    hid = r.json()["handling_id"]
    assert rader(db, f"SELECT status FROM delegation WHERE id = {did}") == "VANTAR"
    assert rader(db, "SELECT id FROM delegation WHERE status = 'GALLER'") == gammalt, "det förra beslutet gäller"
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {bo_id}") == 1
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {rita_id}") == 0
    s = BeautifulSoup(rita.get("/installningar").text, "html.parser")
    vantar = s.find(id="deleg-vantar")
    assert vantar and dag in vantar.get_text() and "Rita Registrator" in vantar.get_text()
    assert vantar.find("a", href=f"/handlingar/{hid}")
    assert "Bo Beslutsfattare" in s.find(class_="med-ratt").get_text(), "Bo får besluta tills dagen kommer"
    assert dag in rader(db, f"SELECT skal FROM notis WHERE anvandare_id = {bo_id} AND handling_id = {hid}")

    conn = connect(db)
    try:
        assert delegation.aktivera_vantande(conn, (date.today() + timedelta(days=29)).isoformat()) == []
        assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {rita_id}") == 0
        assert delegation.aktivera_vantande(conn, dag) == [did]
        assert delegation.aktivera_vantande(conn, dag) == []
    finally:
        conn.close()
    assert rader(db, f"SELECT status FROM delegation WHERE id = {did}") == "GALLER"
    assert rader(db, f"SELECT status FROM delegation WHERE id = {gammalt}") == "UPPHORD"
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {bo_id}") == 0
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {rita_id}") == 1
    assert rader(db, f"SELECT delegation_ref FROM anvandare WHERE id = {rita_id}") == f"(handling {hid})"
    assert rader(db, f"SELECT aktor_typ FROM audit_logg WHERE tabell = 'anvandare' AND rad_id = '{bo_id}' "
                     "ORDER BY id DESC LIMIT 1") == "SYSTEM"
    s = BeautifulSoup(_klient(client, "ADMIN").get("/installningar").text, "html.parser")
    assert s.find(id="deleg-vantar") is None and "Rita Registrator" in s.find(class_="med-ratt").get_text()
    assert rader(db, f"SELECT COUNT(*) FROM notis WHERE anvandare_id = {bo_id} AND handling_id = {hid} "
                     "AND skal LIKE 'Det nya delegationsbeslutet gäller från i dag%'") == 1


def test_nytt_beslut_ersatter_ett_som_vantar(env):
    from datetime import date, timedelta
    client, db = env
    rita, rita_id, bo_id = _klient(client, "ADMIN"), _id(db, "ADMIN"), _id(db, "BESLUTSFATTARE")
    did = _utkast(rita, [rita_id], (date.today() + timedelta(days=30)).isoformat()).json()["id"]
    assert _ladda_upp(rita, did, _signerad(rita.get(f"/api/delegation/{did}/pdf").content)).status_code == 200
    did2 = _utkast(rita, [bo_id]).json()["id"]
    assert _ladda_upp(rita, did2, _signerad(rita.get(f"/api/delegation/{did2}/pdf").content)).status_code == 200
    assert rader(db, f"SELECT status FROM delegation WHERE id = {did}") == "UPPHORD", "det väntande sätts aldrig i kraft"
    assert rader(db, f"SELECT status FROM delegation WHERE id = {did2}") == "GALLER"
    assert rader(db, "SELECT COUNT(*) FROM delegation WHERE status IN ('GALLER', 'VANTAR')") == 1


def test_avregistrera_knappen_har_personens_namn_som_tillganglig_namn(env):
    client, db = env
    rita, _ = _ge_ratt(db, _klient(client, "ADMIN"), "ADMIN", "BESLUTSFATTARE")
    s = BeautifulSoup(rita.get("/installningar").text, "html.parser").find(id="beslutsratt")
    knappar = [b for b in s.find_all("button") if b.get_text(strip=True) == "Avregistrera"]
    assert sorted(b["aria-label"] for b in knappar) == ["Avregistrera Bo Beslutsfattare", "Avregistrera Rita Registrator"]


def test_delegation_rakknar_extra_roller(env):
    """M3: en person som har beslutsroll bara som extra roll får delegationen och kan återkallas."""
    from diarium.delegation import personer_med_ratt
    from diarium.db import connect

    client, db = env
    sam = _klient(client, "SYSADMIN")
    rita = _klient(client, "ADMIN")
    hugo = _id(db, "HUVUDMAN")
    assert _post(sam, f"/api/anvandare/{hugo}/roller/lagg-till", {"roll": "ADMIN"}).status_code in (200, 204)
    did = _utkast(rita, [hugo]).json()["id"]
    pdf = rita.get(f"/api/delegation/{did}/pdf").content
    assert _ladda_upp(rita, did, _signerad(pdf)).status_code == 200
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {hugo}") == 1
    conn = connect(db)
    try:
        rad = [p for p in personer_med_ratt(conn) if p["id"] == hugo]
        assert rad and rad[0]["roll"] == "ADMIN"
    finally:
        conn.close()
    assert _avregistrera(rita, hugo).status_code == 200
