"""Gate (senior): styrelsens delegationsbeslut styr vem som får besluta om maskning och avslag.
Utkast i Inställningar, PDF för underskrift, skannat beslut registreras i diariet. Registratorn förbereder maskning.
"""
import io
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


def test_ratten_ges_inte_med_en_kryssruta(env):
    client, db = env
    rita = _klient(client, "ADMIN")
    url = f"/api/anvandare/{_id(db, 'ADMIN')}/behorighet"
    assert _post(rita, url, {"far_besluta": "1", "delegation_ref": "Styrelsen § 4"}).status_code == 400
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {_id(db, 'ADMIN')}") == 0
    # Att ta bort rätten går direkt.
    bo_id = _id(db, "BESLUTSFATTARE")
    assert _post(rita, f"/api/anvandare/{bo_id}/behorighet", {"far_besluta": "0"}).status_code == 200
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {bo_id}") == 0


def test_registrator_forbereder_maskning_men_beslutar_inte(env):
    client, db = env
    rita, bid, fil = _klient(client, "ADMIN"), _karins_begaran(db), _utredning_fil(db)
    assert _post(rita, "/api/maskning", {"fil_id": str(fil), "text": "Elsa", "lagrum": "OSL 23:2 st.2"}).status_code == 200
    ids = [r[0] for r in sqlite3.connect(db).execute(f"SELECT id FROM maskning WHERE fil_id = {fil} AND status = 'FORSLAG'")]
    assert _post(rita, f"/api/maskning/{ids[-1]}/ta-bort").status_code == 200
    assert _beslut(rita, bid, "DELVIS_AVSLAG", ids[:-1], "admin-token").status_code == 403
    # Beslutssidan säger vem som får besluta och har en knapp för att be hen.
    s = BeautifulSoup(rita.get("/beslut").text, "html.parser")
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
    r = _utkast(rita, [rita_id, bo_id], "2027-01-01")
    assert r.status_code == 200, r.text
    did = r.json()["id"]
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {rita_id}") == 0, "utkastet ger ingen rätt"
    pdf = rita.get(f"/api/delegation/{did}/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    text = "".join(p.get_text() for p in fitz.open(stream=pdf.content))
    for maste in ("Delegationsbeslut om allmänna handlingar", "Rita Registrator", "Bo Beslutsfattare",
                  "Kontrollkod: D", "Ordförande", "Exempelskolan AB", "AI-stödet", "[kontrollera med jurist]"):
        assert maste in text, maste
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
    assert rader(db, f"SELECT delegation_ref FROM anvandare WHERE id = {rita_id}").startswith("i ärende ")
    assert rader(db, f"SELECT riktning FROM handling WHERE id = {hid}") == "UPPRATTAD"
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}")
    assert rader(db, f"SELECT COUNT(*) FROM notis WHERE anvandare_id = {bo_id} AND handling_id = {hid}") == 1
    assert rader(db, f"SELECT COUNT(*) FROM notis WHERE anvandare_id = {rut_id} AND handling_id = {hid}") == 1
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'delegation' AND rad_id = '{did}'") >= 2
    # Nu får Rita besluta om AI:ns maskning (hon har inte själv lagt till den).
    rita2 = _klient(client, "ADMIN")
    bid = _karins_begaran(db)
    ids = [r[0] for r in sqlite3.connect(db).execute(f"SELECT id FROM maskning WHERE fil_id = {_utredning_fil(db)} AND status = 'FORSLAG'")]
    s = BeautifulSoup(rita2.get("/beslut").text, "html.parser")
    assert s.find(class_="behover-ratt") is None and s.find("input", attrs={"name": "step_up"})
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
