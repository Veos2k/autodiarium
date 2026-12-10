"""Konsekvensbedömningar för skolans alla behandlingar: bedömningen av behovet (IMY:s nio kriterier), förslagen, egna
behandlingar, styrdokumentet per behandling och AI-stödets utkast.

Plan: docs/plan/2026-12-09_konsekvensbedomningar.md (beslut av användaren 2026-12-09).
"""
import pymupdf as fitz
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401

SIDA = "/installningar/konsekvensbedomningar"


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def _text(client, url):
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code, r.text[:300])
    return BeautifulSoup(r.text, "html.parser")


def _ny(client, **falt):
    data = {"namn": "Digitala prov", "system": "Exam.net", "beskrivning": "Elever skriver prov digitalt.",
            "kriterier": ["1", "5", "7"], "dpia": "ja", "motivering": "Tre kriterier: bedömning, stor omfattning, barn."}
    data.update(falt)
    return client.post("/api/behandlingar", data=data, headers=_h(client))


def _id(client, namn):
    rad = _text(client, SIDA).find("tr", attrs={"data-namn": namn})
    assert rad, namn
    return int(rad["data-id"])


def test_registratorn_lagger_till_behandlingar_fran_forslagen_och_egna(env):
    client, db = env
    logga_in(client, "ADMIN")
    sida = _text(client, SIDA)
    lista = sida.select_one("#behandlingar").get_text(" ", strip=True)
    assert "Diariet och AI-stödet" in lista, "diariet står alltid först, med sin konsekvensbedömning"
    forslag = sida.select_one("#forslag").get_text(" ", strip=True)
    assert "Kurators och specialpedagogers dokumentation om elever" in forslag
    assert "Visselblåsning" in forslag

    r = client.post("/api/behandlingar/forslag/elevhalsa_dokumentation", headers=_h(client))
    assert r.status_code == 200, r.text
    sida = _text(client, SIDA)
    rad = sida.find("tr", attrs={"data-namn": "Kurators och specialpedagogers dokumentation om elever"})
    assert rad and "Krävs" in rad.get_text(" ", strip=True), rad
    assert "Kurators och specialpedagogers" not in sida.select_one("#forslag").get_text(), "ett förslag läggs till en gång"
    assert client.post("/api/behandlingar/forslag/finns_inte", headers=_h(client)).status_code == 404

    assert _ny(client).status_code == 200
    rad = _text(client, SIDA).find("tr", attrs={"data-namn": "Digitala prov"}).get_text(" ", strip=True)
    assert "Exam.net" in rad and "Krävs" in rad and "1, 5, 7" in rad, rad

    r = _ny(client, namn=" ")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "namn"
    r = _ny(client, namn="Lön", motivering="")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "motivering"
    r = _ny(client, namn="Lön", dpia="kanske")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "dpia"

    # Två kriterier men "krävs inte": IMY:s huvudregel säger annat. Sidan säger till, men stoppar inte.
    assert _ny(client, namn="Skolfoto", system="Fotograf", kriterier=["5", "7"], dpia="nej",
               motivering="Bara namn och bild.").status_code == 200
    rad = _text(client, SIDA).find("tr", attrs={"data-namn": "Skolfoto"}).get_text(" ", strip=True)
    assert "Krävs inte" in rad and "huvudregel" in rad, rad

    bid = _id(client, "Skolfoto")
    r = client.post(f"/api/behandlingar/{bid}", data={"namn": "Skolfoto", "system": "Skolfotografen AB", "kriterier": ["5", "7"],
                                                      "dpia": "nej", "motivering": "Bara namn och bild."}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert "Skolfotografen AB" in _text(client, SIDA).find("tr", attrs={"data-namn": "Skolfoto"}).get_text()
    assert client.post(f"/api/behandlingar/{bid}/ta-bort", headers=_h(client)).status_code == 200
    assert not _text(client, SIDA).find("tr", attrs={"data-namn": "Skolfoto"})
    assert client.post("/api/behandlingar/99999/ta-bort", headers=_h(client)).status_code == 404

    from diarium.db import connect
    c = connect(db)
    try:
        logg = " ".join(r[0] or "" for r in c.execute("SELECT efter FROM audit_logg WHERE tabell = 'behandling'"))
    finally:
        c.close()
    assert "Skolfoto" in logg and "Rita" not in logg, "ändringarna loggas, utan personnamn"


def test_en_behandling_som_kraver_konsekvensbedomning_far_ett_eget_styrdokument(env):
    from diarium import kalendarium
    from diarium.db import connect
    client, db = env
    logga_in(client, "ADMIN")
    assert _ny(client).status_code == 200
    assert _ny(client, namn="Skolfoto", kriterier=["7"], dpia="nej", motivering="Bara namn och bild.").status_code == 200
    bid, nej = _id(client, "Digitala prov"), _id(client, "Skolfoto")

    oversikt = _text(client, "/installningar/styrdokument")
    rad = oversikt.find("a", string="Konsekvensbedömning (DPIA): Digitala prov")
    assert rad and rad["href"] == f"/installningar/styrdokument/dpia_{bid}", rad
    assert not oversikt.find("a", string="Konsekvensbedömning (DPIA): Skolfoto"), "krävs inte: inget dokument"
    assert client.get(f"/installningar/styrdokument/dpia_{nej}").status_code == 404
    assert client.get("/installningar/styrdokument/dpia_99999").status_code == 404

    kort = _text(client, "/kalendarium").select_one("#arkivmyndighet")
    assert kort.find("a", href=SIDA) and "Skolans övriga behandlingar: 2 dokument" in kort.get_text(" ", strip=True), \
        "bedömningen och konsekvensbedömningen för digitala prov saknas"

    sida = _text(client, f"/installningar/styrdokument/dpia_{bid}")
    mall = sida.select_one("#sd-text").get_text()
    assert "Digitala prov" in mall and "Exam.net" in mall and "Tre kriterier" in mall, mall[:600]
    assert sida.find("a", href=SIDA), "vägen tillbaka till listan över behandlingar"

    r = client.post(f"/api/styrdokument/dpia_{bid}/utkast", data={"text": "# Konsekvensbedömning: digitala prov"}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert client.get(f"/api/styrdokument/{r.json()['id']}/pdf").status_code == 200
    d = fitz.open()
    d.new_page().insert_text((50, 80), "Underskrivet")
    png = d[0].get_pixmap().tobytes("png")
    r = client.post(f"/api/styrdokument/{r.json()['id']}/underskriven", data={"bekraftar": "1"},
                    files={"file": ("dpia.png", png, "image/png")}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert "Gäller" in _text(client, SIDA).find("tr", attrs={"data-namn": "Digitala prov"}).get_text()
    c = connect(db)
    try:
        over = [h for h in kalendarium.handelser(c) if h["titel"] == "Se över: Konsekvensbedömning (DPIA): Digitala prov"]
    finally:
        c.close()
    assert len(over) == 1 and "artikel 35.11" in over[0]["text"], over
    # Den gällande konsekvensbedömningen tas inte bort i det tysta, och döljs inte med svaret nej (säkerhetsgranskningen pass 03).
    assert client.post(f"/api/behandlingar/{bid}/ta-bort", headers=_h(client)).status_code == 409
    r = client.post(f"/api/behandlingar/{bid}", data={"namn": "Digitala prov", "dpia": "nej", "motivering": "Inte längre."},
                    headers=_h(client))
    assert r.status_code == 409 and "gäller" in r.json()["detail"], r.text
    assert "Gäller" in _text(client, SIDA).find("tr", attrs={"data-namn": "Digitala prov"}).get_text()


def test_bedomningen_av_alla_behandlingar_ar_ett_styrdokument_for_styrelsen(env):
    client, _db = env
    logga_in(client, "ADMIN")
    assert _ny(client).status_code == 200
    assert _ny(client, namn="Skolfoto", kriterier=["7"], dpia="nej", motivering="Bara namn och bild, ingen profilering.").status_code == 200
    assert _text(client, SIDA).find("a", href="/installningar/styrdokument/behov_konsekvensbedomning")
    text = _text(client, "/installningar/styrdokument/behov_konsekvensbedomning").select_one("#sd-text").get_text()
    for bit in ("minst två", "barn", "Diariet och AI-stödet", "Digitala prov", "Exam.net", "Skolfoto",
                "Bara namn och bild, ingen profilering.", "artikel 35.4"):
        assert bit in text, (bit, text[:1500])


def test_ai_stodet_skriver_ett_utkast_som_en_manniska_kompletterar(env, monkeypatch):
    from diarium import dpia
    client, _db = env
    logga_in(client, "ADMIN")
    assert _ny(client).status_code == 200
    bid = _id(client, "Digitala prov")
    fragor = []

    # Den lokala modellen gav fritt tillbaka mallen oförändrad (demon 2026-12-09). Nu fyller den fälten i ett
    # JSON-schema, och diariet sätter in dem i mallen.
    def fejk(system, prompt, schema):
        fragor.append(system + "\n" + prompt)
        return {"andamal": "Att elever kan skriva prov digitalt och att lärare kan bedöma dem.",
                "registrerade": "Elever", "uppgifter": "Namn, klass, svar på prov och bedömning",
                "rattslig_grund": "KOMPLETTERA", "atkomst": "Läraren som har provet",
                "bitraden": "Leverantören av tjänsten. Var uppgifterna lagras: KOMPLETTERA", "lagringstid": "KOMPLETTERA",
                "samlad_risk": "Samlad risk efter åtgärderna: Låg.", "risker": [
                    {"risk": "Fusk anklagas felaktigt", "vad": "En elev misstänks utan grund", "atgarder": "Läraren bedömer själv"},
                    {"risk": "Prov | svar sprids", "vad": "Svaren delas", "atgarder": "Behörighet"},
                    {"risk": "Leverantören", "vad": "Uppgifter förs ut ur EU", "atgarder": "KOMPLETTERA"}]}
    monkeypatch.setattr(dpia, "LLM", fejk)
    r = client.post(f"/api/behandlingar/{bid}/ai", headers=_h(client))
    assert r.status_code == 200, r.text
    assert "Exam.net" in fragor[0] and "Tre kriterier" in fragor[0], "AI-stödet får behandlingen och bedömningen"
    assert "KOMPLETTERA" in fragor[0], "det som AI-stödet inte vet lämnar det åt en människa"

    sida = _text(client, f"/installningar/styrdokument/dpia_{bid}")
    text = sida.select_one("#sd-text").get_text()
    assert "Att elever kan skriva prov digitalt" in text and "| Rättslig grund | {{komplettera}} |" in text, text
    assert "| Fusk anklagas felaktigt | En elev misstänks utan grund | Läraren bedömer själv |" in text, text
    assert "| Prov / svar sprids |" in text, "ett lodstreck i svaret förstör inte tabellen"
    assert "Obehörig åtkomst" not in text, "riskerna för behandlingen ersätter de allmänna i mallen"
    assert "Samlad risk efter åtgärderna: Låg.\n" in text, "rubriken upprepas inte (demon 2026-12-09)"
    assert "{{dso_yttrande}}" in text, "dataskyddsombudets råd fyller en människa i"
    notis = sida.select_one("#ai-utkast").get_text(" ", strip=True)
    assert "AI-stödet" in notis and "Läs" in notis, notis
    assert "komplettera" in sida.select_one("#text").get_text(), "luckan syns"
    r = client.post(f"/api/styrdokument/dpia_{bid}/utkast", data={"text": text}, headers=_h(client))
    assert r.status_code == 400, "det som AI-stödet inte visste måste fyllas i först"

    jobb = client.get(f"/api/ai/aktivitet?bevaka=dpia:{bid}").json()["jobb"]
    assert jobb and jobb[0]["status"] == "klar", jobb


def test_bara_registratorn_arbetar_med_konsekvensbedomningarna(env):
    client, _db = env
    logga_in(client, "ADMIN")
    assert _ny(client).status_code == 200
    bid = _id(client, "Digitala prov")
    for roll in ("BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        assert client.get(SIDA).status_code == 403, roll
        assert _ny(client, namn="Annan").status_code == 403, roll
        assert client.post(f"/api/behandlingar/{bid}/ai", headers=_h(client)).status_code == 403, roll
        assert client.post(f"/api/behandlingar/{bid}/ta-bort", headers=_h(client)).status_code == 403, roll
        assert client.get(f"/installningar/styrdokument/dpia_{bid}").status_code == 403, roll
        assert client.get(f"/api/ai/aktivitet?bevaka=dpia:{bid}").json()["jobb"] == [], roll


def _registrera_beslut(client, nyckel, val="INGET_DSO"):
    """Välj vad styrelsen beslutar, fyll i utkastet, ladda ner PDF:en och ladda upp det underskrivna beslutet, som
    registratorn gör."""
    import re
    text = _text(client, f"/installningar/styrdokument/{nyckel}?val={val}").select_one("#sd-text").get_text()
    r = client.post(f"/api/styrdokument/{nyckel}/utkast",
                    data={"text": re.sub(r"\{\{\s*\w+\s*\}\}", "Nej, se ovan.", text), "val": val}, headers=_h(client))
    assert r.status_code == 200, r.text[:300]
    sid = r.json()["id"]
    client.get(f"/api/styrdokument/{sid}/pdf")
    r = client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": ("beslut.jpg", b"\xff\xd8beslut", "image/jpeg")},
                    data={"bekraftar": "1"}, headers=_h(client))
    assert r.status_code == 200, r.text[:300]


def test_skolan_utan_dataskyddsombud(env):
    """Styrelsen kan besluta att skolan inte behöver ett dataskyddsombud (artikel 37). Beslutet är ett styrdokument som
    styrelsen skriver under, och det är öppet för alla. Så länge beslutet gäller säger dokumenten och svaren det, och
    frågor om dataskydd går till skolans e-post. Det finns ingen inställning att ändra för hand: det underskrivna
    beslutet styr (beslut av användaren 2026-12-09; det ersatte ja/nej-inställningen som byggdes samma dag, därför
    är testet omskrivet och inte försvagat)."""
    import sqlite3
    from diarium.api import app
    from fastapi.testclient import TestClient
    from diarium.ui import svarsmall
    client, db = env
    logga_in(client, "REVISOR")
    assert client.post("/api/styrdokument/beslut_dataskyddsombud/utkast", data={"text": "x"},
                       headers=_h(client)).status_code == 403
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/uppgifter", data={"huvudman_epost": "info@skolan.example"},
                       headers=_h(client)).status_code == 200
    sida = _text(client, "/installningar")
    assert not sida.select_one('input[name="huvudman_dso_finns"]'), "ingen inställning för hand"
    lage = sida.select_one("#dso-lage")
    assert lage.select_one('a[href="/installningar/styrdokument/beslut_dataskyddsombud"]')
    assert "har ett dataskyddsombud" in lage.get_text()
    oversikt = _text(client, "/installningar/styrdokument")
    assert oversikt.find("a", href="/installningar/styrdokument/beslut_dataskyddsombud")

    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    assert "Kontakta vårt dataskyddsombud: " in svarsmall(c, "gdpr_kvittens", "2026-0009", {"sokande": "Anna"})
    assert not _text(client, "/installningar/styrdokument/incidentrutin").select_one("#dso-saknas")

    _registrera_beslut(client, "beslut_dataskyddsombud")

    kvitto = svarsmall(c, "gdpr_kvittens", "2026-0009", {"sokande": "Anna"})
    assert "Kontakta oss: info@skolan.example." in kvitto and "dataskyddsombud" not in kvitto, kvitto
    sida = client.get("/hjalp/externa/personuppgifter").text
    assert "kontakta oss: info@skolan.example" in sida and "Dataskyddsombud:" not in sida
    lage = _text(client, "/installningar").select_one("#dso-lage")
    assert "inte behöver" in lage.get_text() and lage.select_one('a[href="/styrdokument/beslut_dataskyddsombud"]')

    assert _ny(client).status_code == 200
    bid = _id(client, "Digitala prov")
    text = _text(client, f"/installningar/styrdokument/dpia_{bid}").select_one("#sd-text").get_text()
    assert "| Dataskyddsombud | Inget." in text, text
    assert "Dataskyddsombudets råd (artikel 35.2): Skolan har inget dataskyddsombud." in text
    assert not _text(client, f"/installningar/styrdokument/dpia_{bid}").select_one("#dso-saknas")
    notis = _text(client, "/installningar/styrdokument/incidentrutin").select_one("#dso-saknas")
    assert notis and "inget dataskyddsombud" in notis.get_text(), "texten nämner dataskyddsombudet som en roll"

    # Beslutet är öppet för alla, som de andra styrdokumenten.
    anonym = BeautifulSoup(TestClient(app).get("/styrdokument").text, "html.parser")
    rad = anonym.select_one("#gallande tr[data-nyckel=beslut_dataskyddsombud]")
    assert rad and rad.find("a", href="/styrdokument/beslut_dataskyddsombud/fil")
    c.close()


def test_styrelsens_val_i_beslutet_om_dataskyddsombud_styr_laget(env):
    """Beslutet om dataskyddsombud har två val: skolan behöver inget dataskyddsombud, eller skolan har ett. Det som
    styrelsen har skrivit under styr läget. Ett nytt beslut med ett dataskyddsombud stänger av läget utan
    dataskyddsombud (användaren 2026-12-10). Ett beslut som registreras färdigt (utan text i diariet) måste också säga
    vilket val det är."""
    import sqlite3
    from diarium.ui import svarsmall
    client, db = env
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/uppgifter", data={"huvudman_epost": "info@skolan.example",
                       "huvudman_dso": "Dataskyddsbyrån AB", "huvudman_dso_epost": "dso@byran.example"},
                       headers=_h(client)).status_code == 200
    url = "/installningar/styrdokument/beslut_dataskyddsombud"
    val = _text(client, url).select_one("#sd-val")
    assert val, "sidan visar valet"
    assert val.find("a", href=f"{url}?val=INGET_DSO") and val.find("a", href=f"{url}?val=DSO")
    inget = _text(client, f"{url}?val=INGET_DSO").select_one("#sd-text").get_text()
    utse = _text(client, f"{url}?val=DSO").select_one("#sd-text").get_text()
    assert "att skolan inte behöver ett dataskyddsombud" in inget and "Dataskyddsbyrån AB" not in inget
    assert "Dataskyddsbyrån AB, dso@byran.example" in utse and "inte behöver ett dataskyddsombud" not in utse
    assert "<!--" not in inget + utse, "valets markeringar syns inte i texten"

    r = client.post("/api/styrdokument/beslut_dataskyddsombud/utkast", data={"text": inget}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "val", "valet krävs"
    r = client.post("/api/styrdokument/beslut_dataskyddsombud/fardigt", data={"bekraftar": "1"},
                    files={"file": ("beslut.jpg", b"\xff\xd8beslut", "image/jpeg")}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "val", "valet krävs även för ett färdigt beslut"

    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    _registrera_beslut(client, "beslut_dataskyddsombud", "INGET_DSO")
    assert "inte behöver" in _text(client, "/installningar").select_one("#dso-lage").get_text()
    assert "Kontakta oss: info@skolan.example." in svarsmall(c, "gdpr_kvittens", "2026-0009", {"sokande": "Anna"})

    # Styrelsen utser ett dataskyddsombud: ett nytt beslut, som ersätter det förra. Texten namnger ombudet fast
    # läget utan dataskyddsombud gäller just nu.
    assert "att utse Dataskyddsbyrån AB, dso@byran.example" in _text(client, f"{url}?val=DSO").select_one("#sd-text").get_text()
    _registrera_beslut(client, "beslut_dataskyddsombud", "DSO")
    lage = _text(client, "/installningar").select_one("#dso-lage").get_text()
    assert "har ett dataskyddsombud" in lage and "inte behöver" not in lage, lage
    assert "Dataskyddsbyrån AB, dso@byran.example" in svarsmall(c, "gdpr_kvittens", "2026-0009", {"sokande": "Anna"})
    sida = _text(client, url)
    assert "har ett dataskyddsombud" in sida.select_one("#lage").get_text(), "läget säger vad beslutet säger"

    # Ett färdigt beslut med valet att skolan inte behöver ett dataskyddsombud slår på läget igen.
    r = client.post("/api/styrdokument/beslut_dataskyddsombud/fardigt", data={"bekraftar": "1", "val": "INGET_DSO"},
                    files={"file": ("beslut.jpg", b"\xff\xd8beslut2", "image/jpeg")}, headers=_h(client))
    assert r.status_code == 200, r.text[:300]
    assert "inte behöver" in _text(client, "/installningar").select_one("#dso-lage").get_text()
    c.close()
