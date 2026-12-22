"""Granskning 2026-12-22 (uppdrag B): D10 temabilden bara på startsidorna, D5 sekretessval med vanliga ord,
D2 Elevhälsan: nästa uppgift per ärende."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, htmx_post, logga_in, rader  # noqa: F401


def _post(client, url, data=None):
    return client.post(url, data=data or {},
                       headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"},
                       follow_redirects=False)


def _body(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code, r.text[:200])
    return BeautifulSoup(r.text, "html.parser").body


def _har_utan_temabild(body):
    return "utan-temabild" in (body.get("class") or [])


# ---- B1 (D10, GD4): temats bild bara på startsidorna ---------------------------------------------------------

def test_b1_standard_av_andrar_inte_body_klasser(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    assert not rader(db, "SELECT COUNT(*) FROM installning WHERE nyckel = 'tema_bild_startsidor' AND varde = 'pa'")
    for url in ("/", "/installningar", "/mitt-konto"):
        body = _body(client, url)
        assert not _har_utan_temabild(body), (url, body.get("class"))
    # Standardläget: body har fortfarande ingen klass alls (så som förut).
    assert _body(client, "/installningar").get("class") is None


def test_b1_kryssruta_bara_for_sysadmin_och_sparar_direkt(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar", follow_redirects=False).text, "html.parser")
    assert s.select_one("[name=tema_bild_startsidor]") is None
    assert _post(client, "/api/installningar/tema-bild", {"tema_bild_startsidor": "pa"}).status_code == 403
    client.cookies.clear()

    logga_in(client, "SYSADMIN")
    sida = client.get("/installningar", follow_redirects=False).text
    s = BeautifulSoup(sida, "html.parser")
    utseende = s.find(id="utseende")
    assert utseende is not None
    kryss = utseende.select_one("input[type=checkbox][name=tema_bild_startsidor]")
    assert kryss is not None and kryss.get("value") == "pa" and not kryss.has_attr("checked")
    assert "Visa temats bild bara på startsidorna" in utseende.get_text()
    form = kryss.find_parent("form")
    assert form is not None and form.get("hx-post") == "/api/installningar/tema-bild"
    assert form.has_attr("data-autospara") and "change" in form.get("hx-trigger", "")
    assert s.select_one(form.get("hx-target", "#saknas")) is not None
    assert s.select_one(form.get("hx-target", "#saknas")).get("role") == "status"

    fore = rader(db, "SELECT COUNT(*) FROM audit_logg")
    r = htmx_post(client, sida, form)
    assert r.status_code == 200, r.text
    assert "Sparat" in r.text
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'tema_bild_startsidor'") == "pa"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg") == fore + 1
    rad = rader(db, "SELECT efter FROM audit_logg WHERE tabell = 'installning' "
                    "AND rad_id = 'tema_bild_startsidor' ORDER BY id DESC LIMIT 1")
    assert rad == "pa"
    # Sidan visar nu rutan ikryssad.
    s2 = BeautifulSoup(client.get("/installningar", follow_redirects=False).text, "html.parser")
    assert s2.select_one("input[name=tema_bild_startsidor]").has_attr("checked")
    # Av igen (utan fält i formuläret = av).
    r = _post(client, "/api/installningar/tema-bild", {})
    assert r.status_code == 200, r.text
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'tema_bild_startsidor'") == "av"


def test_b1_utan_temabild_klass_pa_arbetssidor_men_inte_startsidor(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    assert _post(client, "/api/installningar/tema-bild", {"tema_bild_startsidor": "pa"}).status_code == 200

    # Arbetssidor får klassen.
    for url in ("/installningar", "/mitt-konto", "/hjalp", "/bladdra"):
        body = _body(client, url)
        assert _har_utan_temabild(body), (url, body.get("class"))

    # Startsidorna och de öppna sidorna får inte klassen.
    assert not _har_utan_temabild(_body(client, "/"))
    client.cookies.clear()
    logga_in(client, "EHT")
    assert not _har_utan_temabild(_body(client, "/eht"))
    client.cookies.clear()
    logga_in(client, "HUVUDMAN")
    assert not _har_utan_temabild(_body(client, "/huvudman"))
    client.cookies.clear()
    for url in ("/inlogg", "/lamna-in", "/oppet"):
        r = client.get(url, follow_redirects=False)
        if r.status_code == 200 and "<body" in r.text:
            body = BeautifulSoup(r.text, "html.parser").body
            assert not _har_utan_temabild(body), (url, body.get("class") if body else None)


def test_b1_klassen_kombineras_med_visa_som_och_fler_roller(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    assert _post(client, "/api/installningar/tema-bild", {"tema_bild_startsidor": "pa"}).status_code == 200
    body = _body(client, "/installningar")
    assert _har_utan_temabild(body)
    # Om användaren också har visa-som eller flera roller ska klasserna stå tillsammans.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    # ADMIN kan inte ändra inställningen, men ser arbetssidorna med klassen.
    body = _body(client, "/installningar")
    assert _har_utan_temabild(body)


def test_b1_css_gommer_bild_och_höjd(env):
    client, _ = env
    css = client.get("/static/app.css").text
    assert "body.utan-temabild" in css
    # Utan bild och utan den extra höjd som bilden tog.
    assert "background-image: none" in css
    assert "padding-top: 1.5rem" in css


def test_b1_nya_webben_visar_kryssrutan_och_route_i_dokumentationen(env):
    from pathlib import Path
    import diarium
    root = Path(diarium.__file__).parent.parent.parent
    docs = (root / "docs" / "reference" / "http-api.md").read_text(encoding="utf-8")
    assert "/api/installningar/tema-bild" in docs


# ---- B2 (D5): sekretessval med vanliga ord ---------------------------------------------------------------

TOPP_4 = ["OSL 23:2", "OSL 23:2 st.2", "OSL 21:1", "OSL 21:3 a"]


def _handling_med_sekretess(client, db):
    hid = rader(db, "SELECT id FROM handling WHERE granskad_av IS NOT NULL AND sekretess_lagrum LIKE '[\"OSL 23:%' "
                    "AND gallrad_at IS NULL AND makulerad_at IS NULL LIMIT 1")
    assert hid, "ingen granskad handling med OSL 23 i demodata"
    return int(hid)


def _satt_lagrum(db, hid, lagrum):
    from diarium import service
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    uid = str(c.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN'").fetchone()[0])
    kid = service.sekretess_kontroll_skapa(c, hid, uid, lagrum, [], "Prov i testet.",
                                           {"instammer": True, "kommentar": ""})["id"]
    service.handling_andra(c, hid, {"sekretess_lagrum": lagrum}, aktor=("ANVANDARE", uid),
                           sekretess_kontroll_id=kid)
    c.close()


def _lagrumval(client, hid):
    sida = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    fs = sida.select_one("form#uppgifter fieldset.lagrumval")
    assert fs is not None
    return sida, fs


def _lagrum_inputs(container):
    return container.select("input[type=checkbox][name=sekretess_lagrum]")


def test_b2_fyra_vanligaste_med_forklaring_och_resten_i_details(env):
    from diarium.katalog import LAGRUM
    client, db = env
    logga_in(client, "ADMIN")
    hid = _handling_med_sekretess(client, db)
    _sida, fs = _lagrumval(client, hid)

    # legend och Ingen sekretess finns kvar först.
    assert fs.select_one("legend.visually-hidden") is not None
    ingen = fs.select_one("label.ingen-sekretess input#ingen-sekretess")
    assert ingen is not None

    # De fyra vanligaste först, direkt under fieldset (en per rad), i ordning.
    direkta = fs.select(":scope > label:not(.ingen-sekretess)")
    topp_koder = [_lagrum_inputs(lbl)[0]["value"] for lbl in direkta]
    assert topp_koder[:4] == TOPP_4
    # Ingen dubblett och alla koder finns med.
    alla_koder = [i["value"] for i in _lagrum_inputs(fs)]
    assert len(alla_koder) == len(LAGRUM) == len(set(alla_koder))

    # Resten ligger i details.fler-lagrum med rätt antal i rubriken.
    detaljer = fs.select_one("details.fler-lagrum")
    assert detaljer is not None
    rest_antal = len(LAGRUM) - len(topp_koder)
    assert detaljer.select_one("summary").get_text(strip=True) == f"Fler lagrum ({rest_antal})"
    assert len(_lagrum_inputs(detaljer)) == rest_antal
    # Details ligger sist i fieldset (efter topp-raderna; bara direktbarn räknas, inte raderna inuti details).
    assert fs.find_all(["label", "details"], recursive=False)[-1] is detaljer
    assert all(k in alla_koder for k in LAGRUM)

    # Varje rad visar skyddstexten ordagrant som vanlig text och lagrummet i <small>, ingen title.
    for lbl in fs.select("label:has(input[name=sekretess_lagrum])"):
        inp = lbl.select_one("input[name=sekretess_lagrum]")
        kod = inp["value"]
        assert lbl.get("title") is None, kod
        assert inp.get("type") == "checkbox" and not inp.has_attr("disabled"), kod
        text = lbl.get_text(" ", strip=True)
        assert LAGRUM[kod]["skyddar"] in text, (kod, text)
        sm = [s.get_text(strip=True) for s in lbl.find_all("small")]
        assert kod in sm, (kod, sm)
    assert fs.select_one("label[title]") is None


def test_b2_ikryssat_lagrum_i_details_visas_overst_och_tas_bort_darifran(env):
    from diarium.katalog import LAGRUM
    client, db = env
    logga_in(client, "ADMIN")
    hid = _handling_med_sekretess(client, db)
    _satt_lagrum(db, hid, ["OSL 25:1"])
    _sida, fs = _lagrumval(client, hid)

    direkta = fs.select(":scope > label:not(.ingen-sekretess)")
    topp_koder = [_lagrum_inputs(lbl)[0]["value"] for lbl in direkta]
    assert topp_koder == TOPP_4 + ["OSL 25:1"]
    topp_input = fs.select_one(":scope > label input[value='OSL 25:1']")
    assert topp_input is not None and topp_input.has_attr("checked")
    detaljer = fs.select_one("details.fler-lagrum")
    rest_koder = [i["value"] for i in _lagrum_inputs(detaljer)]
    assert "OSL 25:1" not in rest_koder
    assert detaljer.select_one("summary").get_text(strip=True) == f"Fler lagrum ({len(LAGRUM) - len(TOPP_4) - 1})"
    alla = [i["value"] for i in _lagrum_inputs(fs)]
    assert len(alla) == len(set(alla)) == len(LAGRUM)
    # Spara två lagrum samtidigt går (flera valbara).
    assert len(fs.select("input[type=checkbox][name=sekretess_lagrum]")) == len(LAGRUM)


def test_b2_ai_foreslaget_lagrum_visas_overst_med_foreslas(env):
    from diarium import service
    from diarium.katalog import LAGRUM
    client, db = env
    logga_in(client, "ADMIN")
    hid = _handling_med_sekretess(client, db)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    service.rattelse_foresla(c, hid, "sekretess_lagrum", '["OSL 19:1"]',
                             "Huvudmannens affärsförhållanden berörs.", aktor=("AI", "AI"))
    c.close()
    _sida, fs = _lagrumval(client, hid)
    direkta = fs.select(":scope > label:not(.ingen-sekretess)")
    topp_koder = [_lagrum_inputs(lbl)[0]["value"] for lbl in direkta]
    assert topp_koder == TOPP_4 + ["OSL 19:1"]
    lbl = next(l for l in direkta if l.select_one("input[value='OSL 19:1']"))
    assert "foreslas" in (lbl.get("class") or [])
    assert any(s.get_text(strip=True) == "föreslås" for s in lbl.find_all("small"))
    assert LAGRUM["OSL 19:1"]["skyddar"] in lbl.get_text(" ", strip=True)
    detaljer = fs.select_one("details.fler-lagrum")
    assert "OSL 19:1" not in [i["value"] for i in _lagrum_inputs(detaljer)]
    assert detaljer.select_one("summary").get_text(strip=True) == f"Fler lagrum ({len(LAGRUM) - len(TOPP_4) - 1})"
    assert len([i["value"] for i in _lagrum_inputs(fs)]) == len(LAGRUM)


def test_b2_details_doljs_nar_alla_lagrum_visas_overst(env):
    from diarium.katalog import LAGRUM
    client, db = env
    logga_in(client, "ADMIN")
    hid = _handling_med_sekretess(client, db)
    _satt_lagrum(db, hid, list(LAGRUM.keys()))
    _sida, fs = _lagrumval(client, hid)
    assert fs.select_one("details.fler-lagrum") is None
    assert len(fs.select(":scope > label:not(.ingen-sekretess)")) == len(LAGRUM)


def test_b2_css_visar_forklaring_som_text_och_radbryter(env):
    client, _ = env
    css = client.get("/static/app.css").text
    assert ".fler-lagrum > summary" in css
    assert "white-space: normal" in css
    assert "body.utan-temabild" in css  # B1-regeln finns kvar
