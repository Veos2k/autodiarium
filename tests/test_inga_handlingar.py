"""Gate (senior): en begäran utan handlingar kan avslutas, med eller utan beslut. Revisorn och chatten."""
import json
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _tom(db):
    c = sqlite3.connect(db)
    return c.execute("SELECT b.id, a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.status = 'NY' "
                     "AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) ORDER BY b.id").fetchone()


def _full(db):
    c = sqlite3.connect(db)
    return c.execute("SELECT b.id FROM begaran b WHERE b.status = 'NY' "
                     "AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)").fetchone()[0]


def test_tom_lista_kan_avslutas_utan_beslut(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid, nr = _tom(db)
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    form = s.find("form", attrs={"hx-post": f"/api/begaran/{bid}/inga-handlingar"})
    assert form and "avsluta begäran" in form.get_text(), "knappen för tom lista saknas"
    mall = s.select_one("textarea#svar-finns-ej").get_text()
    assert nr in mall and "{{" not in mall, mall
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"sokta": "Rektors e-post"}, headers=_h(client),
                    follow_redirects=False)
    assert r.status_code == 200 and r.headers.get("HX-Redirect"), r.text
    c = sqlite3.connect(db)
    status, notering = c.execute("SELECT status, kontroll_notering FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert status == "EXPEDIERAD" and "Rektors e-post" in notering
    assert c.execute("SELECT COUNT(*) FROM begaran_kommentar WHERE begaran_id = ? AND text LIKE 'Inga handlingar%'",
                     (bid,)).fetchone()[0] == 1
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert "Inga handlingar fanns" in nu.get_text()
    # Två gånger går inte.
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 400


def test_tom_lista_beslut_om_avslag_kraver_beslutsratt_och_kod(env):
    client, db = env
    bid, _ = _tom(db)
    logga_in(client, "ADMIN")
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"beslut": "1", "step_up": "admin-token"},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 403
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert not s.find("input", attrs={"name": "beslut", "value": "1"}), "Rita får inte besluta om avslag"
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert s.find("input", attrs={"name": "beslut", "value": "1"})
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"beslut": "1", "step_up": "fel", "sokta": "x"},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 403
    r = client.post(f"/api/begaran/{bid}/inga-handlingar",
                    data={"beslut": "1", "step_up": "beslutsfattare-token", "sokta": "Diariet och pärmen i expeditionen"},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    assert c.execute("SELECT status FROM begaran WHERE id = ?", (bid,)).fetchone()[0] == "BESLUTAD"
    typ, text = c.execute("SELECT b.typ, f.extraherad_text FROM beslut b JOIN fil f ON f.id = b.dokument_fil_id "
                          "ORDER BY b.id DESC LIMIT 1").fetchone()
    assert typ == "AVSLAG" and "Diariet och pärmen i expeditionen" in text and "{{" not in text
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert nu["data-steg"] == "skicka"


def test_lista_med_handlingar_och_revisor_nekas(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post(f"/api/begaran/{_full(db)}/inga-handlingar", data={}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 400
    client.cookies.clear()
    logga_in(client, "REVISOR")
    r = client.post(f"/api/begaran/{_tom(db)[0]}/inga-handlingar", data={}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 403


def test_chatten_oppnar_bara_sidor_som_finns_och_som_personen_far_se(env):
    _, db = env
    from diarium.chatt import visa_sida, las_sida
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    rut = {"id": 3, "roll": "REVISOR", "namn": "Rut"}
    rita = {"id": 1, "roll": "ADMIN", "namn": "Rita"}
    for lank in ("/arenden/1", "/handlingar/1", "/begaran/1", "/sok?q=elev", "/beslut", "/skapa"):
        res, visa = visa_sida(lank, c, rut)
        assert visa is None and "Revisorn har inte tillgång" in res["fel"], lank
    for lank in ("/hjalp/handbok/revisor", "/logg/verifiera", "/wiki"):
        assert visa_sida(lank, c, rut)[1] == lank, lank
    for lank in ("/hjalp/handbok/elevhalsa", "/wiki/finns-inte", "/arenden/99999", "/handlingar/99999"):
        res, visa = visa_sida(lank, c, rita)
        assert visa is None and "finns inte" in res["fel"], lank
    assert visa_sida("/arenden/1", c, rita)[1] == "/arenden/1"
    assert "fel" in las_sida(c, rita, "/arenden/99999")
