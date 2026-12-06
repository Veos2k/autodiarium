"""Gate (senior): en begäran utan handlingar kan avslutas, med eller utan beslut. Revisorn och chatten."""
import json
import sqlite3

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _tom(db):
    c = sqlite3.connect(db)
    return c.execute("SELECT b.id, a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.status = 'NY' "
                     "AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) ORDER BY b.id").fetchone()


def _tom_tf(db):
    """Begäran 2026-0003 (TF) med tom lista: ta bort handlingen ur listan."""
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                    "AND b.status = 'NY' ORDER BY b.id DESC").fetchone()[0]
    c.execute("DELETE FROM begaran_handling WHERE begaran_id = ?", (bid,))
    c.commit()
    return bid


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
    assert form and "spara svaret" in form.get_text().lower(), "knappen för tom lista saknas"
    assert form.find("textarea", attrs={"name": "sokta"}) and form.find("textarea", attrs={"name": "svar"}), \
        "flödet frågar efter spår och svar"
    mall = s.select_one("textarea#inga-svar").get_text()
    assert nr in mall and "{{" not in mall, mall
    r = client.post(f"/api/begaran/{bid}/inga-handlingar",
                    data={"sokta": "Rektors e-post", "svar": mall}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 200 and r.headers.get("HX-Redirect") == f"/begaran/{bid}", r.text
    c = sqlite3.connect(db)
    status, notering, utkast, av = c.execute(
        "SELECT status, kontroll_notering, svar_utkast, ingar_av FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert status == "NY" and "Rektors e-post" in notering, "begäran står kvar, svaret är sparat"
    assert utkast == mall and av, "svaret sparas i ärendet med den som letade"
    assert c.execute("SELECT COUNT(*) FROM begaran_kommentar WHERE begaran_id = ? "
                     "AND text LIKE 'Inga personuppgifter finns%'", (bid,)).fetchone()[0] == 1
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    # Ändrat medvetet (beslut av användaren 2026-11-12, regel M1 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): förut stod "En annan kontrollerar och skickar svaret". Nu skickar den som letade själv.
    assert nu.select_one("details#inga-handlingar button[data-skicka-svar]"), "registratorn skickar svaret själv"
    assert "en annan kontrollerar" not in nu.get_text().lower()
    # Utan svar går det inte.
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 400


def test_gdpr_utan_uppgifter_har_egen_mall_och_inget_tf_beslut(env):
    client, db = env
    bid, nr = _tom(db)
    c = sqlite3.connect(db)
    assert c.execute("SELECT a.typ FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = ?",
                     (bid,)).fetchone()[0] == "BEGARAN_GDPR"
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    # Ändrat medvetet (granskningen av utgående texter 2026-11-12): rubriken "Vi har inga personuppgifter om dig" står inte
    # längre först i svaret (ämnesraden säger vad det gäller). Mallen känns igen på brödtexten.
    assert "inte hittat några personuppgifter om dig" in s.select_one("textarea#inga-svar").get_text()
    assert not s.find("input", attrs={"name": "beslut", "value": "1"}), "GDPR får inget beslut enligt TF"
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"beslut": "1", "step_up": "beslutsfattare-token"},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 400


def test_tom_lista_beslut_om_avslag_kraver_beslutsratt_och_kod(env):
    client, db = env
    bid = _tom_tf(db)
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
                    headers={**_h(client), "Authorization": "Bearer beslutsfattare-token"},  # program: ingen ruta
                    follow_redirects=False)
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
    assert ".." not in text
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert nu["data-steg"] == "skicka"
    # Svaret med länk (användarens beslut 2026-09-26): personen hämtar beslutet, som talar om hur man överklagar.
    svar = nu.select_one(f'form[hx-post="/api/begaran/{bid}/skicka"] textarea[name=text]').get_text()
    assert "hur du överklagar" in svar and "[länken läggs automatiskt in här]" in svar
    assert "Hämta beslutet (zip)" in nu.get_text(), "annat sätt: beslutet som zip"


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
    for lank in ("/arenden/1", "/handlingar/1", "/begaran/1", "/sok?q=elev", "/beslut/1", "/skapa"):
        res, visa = visa_sida(lank, c, rut)
        assert visa is None and "Revisorn har inte tillgång" in res["fel"], lank
    for lank in ("/hjalp/handbok/revisor", "/logg/verifiera", "/wiki"):
        assert visa_sida(lank, c, rut)[1] == lank, lank
    for lank in ("/hjalp/handbok/elevhalsa", "/wiki/finns-inte", "/arenden/99999", "/handlingar/99999"):
        res, visa = visa_sida(lank, c, rita)
        assert visa is None and "finns inte" in res["fel"], lank
    assert visa_sida("/arenden/1", c, rita)[1] == "/arenden/1"
    assert "fel" in las_sida(c, rita, "/arenden/99999")


def test_arende_kan_avslutas_och_oppnas_igen(env):
    client, db = env
    logga_in(client, "ADMIN")
    c = sqlite3.connect(db)
    vanligt = c.execute("SELECT id FROM arende WHERE typ = 'ARENDE' AND status = 'OPPEN' ORDER BY id").fetchone()[0]
    s = BeautifulSoup(client.get(f"/arenden/{vanligt}").text, "html.parser")
    assert s.find("form", attrs={"hx-post": f"/api/arenden/{vanligt}/avsluta"})
    r = client.post(f"/api/arenden/{vanligt}/avsluta", data={"anteckning": "Klart"}, headers=_h(client),
                    follow_redirects=False)
    assert r.status_code == 200, r.text
    assert c.execute("SELECT status FROM arende WHERE id = ?", (vanligt,)).fetchone()[0] == "AVSLUTAD"
    s = BeautifulSoup(client.get(f"/arenden/{vanligt}").text, "html.parser")
    assert s.select_one('ol.steg li[aria-current="step"]') is None, "alla steg klara"
    assert s.find(attrs={"hx-post": f"/api/arenden/{vanligt}/oppna"})
    assert "Anteckning: Klart" in s.find(id="avsluta").get_text(" ", strip=True), "anteckningen syns på det avslutade ärendet"
    r = client.post(f"/api/arenden/{vanligt}/oppna", headers=_h(client), follow_redirects=False)
    assert r.status_code == 200
    assert c.execute("SELECT status FROM arende WHERE id = ?", (vanligt,)).fetchone()[0] == "OPPEN"
    # En begäran som inte är klar stoppar avslutet.
    bid, aid = c.execute("SELECT id, arende_id FROM begaran WHERE status = 'NY' ORDER BY id").fetchone()
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert not s.find("form", attrs={"hx-post": f"/api/arenden/{aid}/avsluta"})
    r = client.post(f"/api/arenden/{aid}/avsluta", data={}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 409
    client.cookies.clear()
    logga_in(client, "REVISOR")
    r = client.post(f"/api/arenden/{vanligt}/avsluta", data={}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 403


def test_maskerad_pdf_ar_liten_och_utan_text():
    import pymupdf
    from diarium.redact import apply_redactions
    d = pymupdf.open()
    sida = d.new_page()
    sida.insert_text((72, 72), "Noah Berg gick i 4B.")
    ut = apply_redactions(d.tobytes(), [{"sida": 0, "x0": 70, "y0": 60, "x1": 140, "y1": 76, "lagrum": "OSL 23:2"}])
    assert len(ut) < 500_000, "rastrerad sida ska komprimeras"
    assert "Noah" not in pymupdf.open(stream=ut)[0].get_text()


@pytest.mark.parametrize("roller", [("REVISOR", "EHT", "BESLUTSFATTARE"), ("ADMIN", "SYSADMIN")])
def test_ingen_synlig_knapp_ger_403(env, roller):
    """Varje synlig hx-post/hx-delete/form-post-knapp för en roll får inte ge 403 (behörighet prövas före indata)."""
    from lxml import html as lxml_html
    from test_ui_flows import rader
    hoppa = ("/api/logga-ut", "/api/logout", "/logga-ut", "/api/visa-som")
    client, db = env

    def _f(sql):
        try:
            return rader(db, sql)
        except Exception:
            return None

    pid = _f("SELECT MIN(id) FROM person WHERE typ = 'ELEV'")
    sidor = ["/", "/sok", "/bladdra", "/skapa", "/installningar", "/kalendarium", "/statistik", "/mitt-konto", "/eht",
             "/eht/personer", "/sakerhetskopia", "/styrdokument", "/logg", "/delegation",
             f"/handlingar/{_f('SELECT MIN(id) FROM handling')}", f"/begaran/{_f('SELECT MIN(id) FROM begaran')}",
             f"/arenden/{_f('SELECT MIN(id) FROM arende')}", f"/eht/personer/{pid}"]
    fel = []
    for roll in roller:
        logga_in(client, roll)
        for url in sidor:
            r = client.get(url, headers={"Accept": "text/html"}, follow_redirects=False)
            if r.status_code != 200:
                continue
            doc = lxml_html.fromstring(r.text)
            knappar = set()
            for attr, metod in (("hx-post", "POST"), ("hx-delete", "DELETE"), ("hx-put", "PUT")):
                for el in doc.xpath(f"//*[@{attr}]"):
                    vag = el.attrib[attr]
                    knappar.add((metod, vag, el.tag + ("#" + el.attrib["id"] if el.attrib.get("id") else "")))
            for f in doc.xpath("//form[@action and (translate(@method,'POST','post')='post')]"):
                knappar.add(("POST", f.attrib["action"], "form" + ("#" + f.attrib["id"] if f.attrib.get("id") else "")))
            for metod, vag, el in sorted(k for k in knappar if k[1].startswith("/") and "{" not in k[1] and not k[1].startswith(hoppa)):
                csrf = client.cookies.get("csrf") or ""
                svar = client.request(metod, vag, data={}, headers={"HX-Request": "true", "X-CSRF": csrf, "X-CSRF-Token": csrf})
                if svar.status_code == 403:
                    fel.append(f"{roll} {url} {el} {metod} {vag}: {svar.text[:120]}")
    assert not fel, "\n".join(fel)


def test_gdpr_och_tf_inga_handlingar_registrerar_svaret_som_skickat(env, monkeypatch):
    """Inga handlingar med SMTP aktivt: både GDPR (ADMIN sparar + skickar) och TF (beslut + skicka) sätter EXPEDIERAD + svar_epost_at."""
    from diarium import epost
    client, db = env
    skickade = []
    monkeypatch.setattr(epost, "installd", lambda: True)
    monkeypatch.setattr(epost, "skicka", lambda till, amne, text, **k: skickade.append((till, amne, text)))

    c = sqlite3.connect(db)
    bid_gdpr = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' "
                         "AND b.status = 'NY' AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) ORDER BY b.id").fetchone()[0]
    bid_tf = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                       "AND b.status = 'NY' ORDER BY b.id DESC").fetchone()[0]
    c.execute("DELETE FROM begaran_handling WHERE begaran_id = ?", (bid_tf,))
    c.commit()

    # 1. GDPR: ADMIN sparar svaret och skickar det direkt i samma formulär (regel M1).
    logga_in(client, "ADMIN")
    h = lambda: {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}
    assert client.post(f"/api/begaran/{bid_gdpr}/inga-handlingar",
                       data={"sokta": "Diariet och elevregistret", "svar": "Vi har inga personuppgifter om dig."},
                       headers=h(), follow_redirects=False).status_code == 200
    nu_g = BeautifulSoup(client.get(f"/begaran/{bid_gdpr}").text, "html.parser").select_one("section#nu")
    assert nu_g.select_one("details#inga-handlingar button[data-skicka-svar]")
    assert nu_g.select_one("textarea#inga-svar").get_text().strip() == "Vi har inga personuppgifter om dig."
    assert client.post(f"/api/begaran/{bid_gdpr}/inga-handlingar", data={"svar": "Vi har inga personuppgifter om dig.", "skicka": "1"},
                       headers=h(), follow_redirects=False).status_code == 200
    assert skickade
    st_g, at_g = c.execute("SELECT status, svar_epost_at FROM begaran WHERE id = ?", (bid_gdpr,)).fetchone()
    assert st_g == "EXPEDIERAD" and at_g
    nu_g2 = BeautifulSoup(client.get(f"/begaran/{bid_gdpr}").text, "html.parser").select_one("section#nu").get_text()
    assert "Inga personuppgifter fanns" in nu_g2 and "Svaret skickades till personen" in nu_g2

    # 2. TF: ADMIN sparar svaret, BESLUTSFATTARE fattar beslut om avslag och skickar svaret.
    skickade.clear()
    assert client.post(f"/api/begaran/{bid_tf}/inga-handlingar",
                       data={"sokta": "Diariet och elevregistret", "svar": "Vi hittar inte handlingen."},
                       headers=h(), follow_redirects=False).status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/begaran/{bid_tf}/inga-handlingar",
                       data={"beslut": "1", "step_up": "beslutsfattare-token", "sokta": "Diariet och elevregistret"},
                       headers=h(), follow_redirects=False).status_code == 200
    assert c.execute("SELECT status FROM begaran WHERE id = ?", (bid_tf,)).fetchone()[0] == "BESLUTAD"
    text_tf = BeautifulSoup(client.get(f"/begaran/{bid_tf}").text, "html.parser").select_one("section#nu").find(
        "form", attrs={"hx-post": f"/api/begaran/{bid_tf}/skicka"}).find("textarea", attrs={"name": "text"}).get_text().strip()
    assert "överklag" in text_tf
    assert client.post(f"/api/begaran/{bid_tf}/skicka", data={"text": text_tf}, headers=h(), follow_redirects=False).status_code == 200
    st_t, at_t = c.execute("SELECT status, svar_epost_at FROM begaran WHERE id = ?", (bid_tf,)).fetchone()
    c.close()
    assert skickade and st_t == "EXPEDIERAD" and at_t and "Svaret skickades" in BeautifulSoup(client.get(f"/begaran/{bid_tf}").text, "html.parser").select_one("section#nu").get_text()
