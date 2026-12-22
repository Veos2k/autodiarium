"""Granskning A (2026-12-22): sex avgränsade fel A1–A6 i granskning_design.md."""
import sqlite3

from fastapi.testclient import TestClient

from test_ui_flows import KOD, env, htmx_post, logga_in, rader  # noqa: F401
from test_bladdra import _publik_handling, _sql  # noqa: F401
from anmal_hjalp import porten


def _nummret(db, hid):
    """(fullt diarienummer, kort lopnr, ärendenummer) för handlingen."""
    from diarium.service import diarienummer
    c = sqlite3.connect(db)
    r = c.execute("SELECT h.lopnr, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                  "WHERE h.id = ?", (hid,)).fetchone()
    c.close()
    return diarienummer(r[0], r[1]), r[0], r[1]


def test_a1_oppet_diarium_visar_fullt_diarienummer_overallt(env):
    """A1 (P1): samma fullständiga diarienummer i listan, på handlingen, i begäran och i kopian."""
    client, db = env
    logga_in(client, "ADMIN")
    csrf = {"X-CSRF": client.cookies.get("csrf", "")}
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"}, headers=csrf).status_code == 204
    hid = _publik_handling(db)
    fullt, lopnr, arende_nr = _nummret(db, hid)
    assert arende_nr, "testet behöver en handling i ett ärende så att numret har både ärende- och löpnummer"
    assert lopnr != fullt
    anonym = TestClient(client.app)
    # Listan visar det fulla numret (som förut).
    lista = anonym.get("/oppet").text
    assert fullt in lista
    # Handlingens sida visar det fulla numret.
    sida = anonym.get(f"/oppet/handlingar/{hid}")
    assert sida.status_code == 200 and fullt in sida.text, f"fullt nummer {fullt} saknas"
    # Begär-sidan visar det fulla numret i texten som förifylls.
    porten(anonym)
    begar = anonym.get(f"/oppet/begar?handling={hid}")
    assert begar.status_code == 200 and fullt in begar.text, f"fullt nummer {fullt} saknas i begäran"
    # Registratorns kopia visar det fulla numret.
    kopia = client.get(f"/handlingar/{hid}/oppet-kopia")
    assert kopia.status_code == 200 and fullt in kopia.text, f"fullt nummer {fullt} saknas i kopian"


def test_a1_oppet_diarium_soker_pa_fullt_och_kort_nummer(env):
    """A1: sökningen i det öppna diariet hittar handlingen på både fullt diarienummer och kort lopnr."""
    client, db = env
    logga_in(client, "ADMIN")
    csrf = {"X-CSRF": client.cookies.get("csrf", "")}
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"}, headers=csrf).status_code == 204
    hid = _publik_handling(db)
    fullt, lopnr, _arende_nr = _nummret(db, hid)
    anonym = TestClient(client.app)
    for q in (fullt, lopnr, lopnr.split("-")[-1]):
        r = anonym.get("/oppet", params={"q": q})
        assert r.status_code == 200 and f'href="/oppet/handlingar/{hid}"' in r.text, f"hittades inte med {q}"


def test_a1_oppet_diarium_avslojar_inte_icke_publik_handling(env):
    """A1: ett nummer på en handling som inte får visas ger exakt samma svar som ett nummer som inte finns."""
    client, db = env
    logga_in(client, "ADMIN")
    csrf = {"X-CSRF": client.cookies.get("csrf", "")}
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"}, headers=csrf).status_code == 204
    hid = _publik_handling(db)
    fullt, lopnr, arende_nr = _nummret(db, hid)
    assert arende_nr
    # Gör handlingen icke-publik (ej allmän handling): den finns kvar i diariet men visas inte i det öppna.
    _sql(db, "UPDATE handling SET allman_status = 'EJ_ALLMAN' WHERE id = ?", hid)
    anonym = TestClient(client.app)
    assert anonym.get(f"/oppet/handlingar/{hid}").status_code == 404
    pa_hittat = anonym.get("/oppet", params={"q": fullt})
    pa_finns_inte = anonym.get("/oppet", params={"q": "2099-9999-99999"})
    assert pa_hittat.status_code == pa_finns_inte.status_code == 200
    assert f"/oppet/handlingar/{hid}" not in pa_hittat.text
    # Samma svar när numret man sökte på byts mot en platshållare (sökfältet visar det man skrev).
    assert pa_hittat.text.replace(fullt, "Q") == pa_finns_inte.text.replace("2099-9999-99999", "Q")
    # Det korta numret läcker inte heller.
    kort = anonym.get("/oppet", params={"q": lopnr})
    assert f"/oppet/handlingar/{hid}" not in kort.text
    assert kort.text.replace(lopnr, "Q") == pa_finns_inte.text.replace("2099-9999-99999", "Q")


def _begaran_att_samla(db):
    """En begäran som ADMIN ser i läget samla med valda handlingar och utan sökintyg."""
    c = sqlite3.connect(db)
    r = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id "
                  "WHERE b.status = 'NY' AND b.sokning_intygad_at IS NULL AND b.ingar_av IS NULL "
                  "AND a.typ = 'BEGARAN_TF' AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) "
                  "ORDER BY b.id LIMIT 1").fetchone()
    c.close()
    assert r, "behöver en begäran i samla med valda handlingar"
    return r[0]


def test_a2_oversta_knappen_leder_till_bekraftelsen(env):
    """A2 (P2): översta knappen postar inte längre före sökintyget utan länkar till kryssrutan i #sok-intyg."""
    from bs4 import BeautifulSoup
    client, db = env
    logga_in(client, "ADMIN")
    bid = _begaran_att_samla(db)
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    bar = s.select_one("#nasta-bar")
    assert bar, "Nästa steg-raden ska finnas i samla"
    lank = bar.select_one("a.knapp")
    assert lank and lank.get_text(" ", strip=True) == "Bekräfta sökningen", bar.decode()
    assert not bar.find("button", attrs={"hx-post": f"/api/begaran/{bid}/till-provning"}), \
        "översta knappen ska inte posta direkt innan bekräftelsen"
    href = lank["href"]
    assert href.startswith("#") and len(href) > 1
    mal = s.select_one(f"[id='{href[1:]}']")
    assert mal is not None, f"ankaret {href} pekar inte på något element"
    assert mal.name == "input" and mal.get("type") == "checkbox" and mal.get("name") == "sokning_intyg"
    assert mal.find_parent("form", id="sok-intyg") is not None
    # Formuläret har fortfarande sin knapp som postar när man har kryssat i.
    form = s.select_one("form#sok-intyg")
    assert form and form.find("button", attrs={"type": "submit"})


def test_a2_utan_bekraftelse_ar_oversta_knappen_som_forut(env):
    """A2: när det inte finns någon bekräftelse kvar (redan intygad) ska ingen bekräfta-länk visas."""
    from bs4 import BeautifulSoup
    client, db = env
    logga_in(client, "ADMIN")
    bid = _begaran_att_samla(db)
    # Intyga sökningen via flödet (POST) men stanna kvar på begäran.
    h = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}
    r = client.post(f"/api/begaran/{bid}/till-provning", data={"sokning_intyg": "1"}, headers=h,
                    follow_redirects=False)
    assert r.status_code == 200, r.text
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    # Ingen bekräftelse att göra: ingen länk till kryssrutan (som inte finns), och inget nytt påhittat flöde.
    assert s.select_one('a[href="#sokning-intyg"]') is None
    assert not s.select_one("form#sok-intyg input[name=sokning_intyg]")
    # För den som får besluta är översta knappen som förut en länk till prövningen.
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    sbo = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    p = sbo.select_one("#nasta-bar a.knapp")
    assert p is not None and p.get("href") == f"/beslut/{bid}", sbo.select_one("#nasta-bar")


def test_a3_fatta_beslut_visar_bara_den_grona_rutan_och_ingen_popup(env):
    """A3 (P8): efter Fatta beslut står beslutet i den gröna rutan på sidan; sidans skript gör inte en pop-up av den.
    Bara Fatta beslut-fallet: andra kvitton beter sig som förut."""
    import os
    from bs4 import BeautifulSoup
    client, db = env
    # En öppen begäran med handlingar som Bo ska pröva (och där registratorn inte tar utskicket: Bo är tilldelad).
    bid = rader(db, "SELECT MIN(b.id) FROM begaran b JOIN arende a ON a.id = b.arende_id "
                    "WHERE b.status = 'NY' AND b.sokning_intygad_at IS NULL AND b.ingar_av IS NULL "
                    "AND a.typ IS NOT 'GDPR' AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")
    assert bid, "testet behöver en öppen begäran med handlingar"
    bo = rader(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1")
    logga_in(client, "ADMIN")
    h = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}
    r = client.post(f"/api/begaran/{bid}/till-provning",
                    data={"sokning_intyg": "1", "beslutsfattare": str(bo)}, headers=h, follow_redirects=False)
    assert r.status_code == 200, r.text

    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    html_beslut = client.get(f"/beslut/{bid}").text
    el = BeautifulSoup(html_beslut, "html.parser").find(attrs={"hx-post": f"/api/begaran/{bid}/beslut"})
    r = htmx_post(client, html_beslut, el, kod=KOD["BESLUTSFATTARE"][1])
    assert r.status_code == 200, r.text
    # Bo är tilldelad -> registratorn tar inte utskicket -> sidan hoppar till #nu (rutan längst upp hamnar utanför skärmen).
    assert r.headers["HX-Redirect"] == f"/begaran/{bid}?klart=beslut#nu"

    sida = BeautifulSoup(client.get(f"/begaran/{bid}?klart=beslut").text, "html.parser")
    ruta = sida.select_one(".notis.klar")
    assert ruta and "Beslutet är fattat och sparat" in ruta.get_text(" ", strip=True)
    assert ruta.get("data-kvitto") == "sida", \
        "efter Fatta beslut ska den gröna rutan stå kvar på sidan och sidans skript ska inte visa samma mening som pop-up"
    js = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"),
              encoding="utf-8").read()
    assert "egen.dataset.kvitto === 'sida'" in js, "app.js måste låta den gröna rutan på sidan räcka (ingen pop-up)"

    # Andra kvitton (till exempel efter en granskning) ska fortfarande kunna visas som pop-up när rutan inte syns.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    annan = BeautifulSoup(client.get("/?klart=granskad-alla").text, "html.parser").select_one(".notis.klar[data-kvitto]")
    assert annan is not None and annan.get("data-kvitto") != "sida"


def test_a1_ett_sekretessmarkerat_arendes_nummer_syns_inte(env):
    """Är ärendet sekretessmarkerat står handlingen utan ärende i portalen. Då får inte ärendets nummer synas i
    diarienumret, och en sökning på numret får inte ge träff."""
    client, db = env
    logga_in(client, "ADMIN")
    csrf = {"X-CSRF": client.cookies.get("csrf", "")}
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"}, headers=csrf).status_code == 204
    hid = _publik_handling(db)
    fullt, lopnr, arende_nr = _nummret(db, hid)
    _sql(db, "UPDATE arende SET sekretess_lagrum = '[\"OSL 23:2\"]' WHERE arende_nr = ?", arende_nr)
    anonym = TestClient(client.app)
    for vag in ("/oppet", f"/oppet?q={lopnr}", f"/oppet/handlingar/{hid}"):
        r = anonym.get(vag)
        assert r.status_code == 200 and fullt not in r.text and arende_nr not in r.text, vag
    assert f"/oppet/handlingar/{hid}" in anonym.get("/oppet", params={"q": lopnr}).text
    assert f"/oppet/handlingar/{hid}" not in anonym.get("/oppet", params={"q": arende_nr}).text
