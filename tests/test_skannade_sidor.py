"""Skannade sidor: servern läser texten (Tesseract), och en människa kan maska utan AI-stödet
(docs/plan/2026-12-10_skannade_sidor_och_felregistrerat_arende.md, S1–S5)."""
import pymupdf
import pytest

from diarium import skanning
from diarium.redact import apply_redactions, hitta
from test_ui_flows import env, logga_in, rader  # noqa: F401

RADER = ["Anmälan om kränkande behandling", "Elev: Åsa Björklund, klass 7B", "Personnummer 120304-1234",
         "Mentor Lisa Åberg har pratat med eleven."]
tesseract = pytest.mark.skipif(not skanning.finns(), reason="Tesseract med svenska saknas (apt install tesseract-ocr-swe)")


def _skannad_png():
    """En sida som skannats till en bild i 200 dpi: ingen text, bara pixlar."""
    d = pymupdf.open()
    s = d.new_page()
    for i, t in enumerate(RADER):
        s.insert_text((60, 90 + i * 28), t, fontsize=12)
    return s.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY).tobytes("png")


def _skannad_pdf():
    bild = pymupdf.open(stream=_skannad_png(), filetype="png")
    return bild.convert_to_pdf()


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _ladda_upp(client, namn, data, mime):
    r = client.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "BREV"},
                    files=[("filer", (namn, data, mime))], headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["nya"][0]


def _i_begaran(client, db, hid):
    """Lägg handlingen i den öppna begäran som utredningen ligger i, som registratorn gör på sidan."""
    bid = rader(db, "SELECT bh.begaran_id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id "
                    "WHERE f.ursprungsnamn = 'dokument_1.pdf'")
    r = client.post(f"/api/begaran/{bid}/lagg-till", data={"handling_ids": [str(hid)]}, headers=_h(client))
    assert r.status_code == 200, r.text
    return bid


@tesseract
def test_s1_skannad_bild_blir_sokbar_och_texten_kan_maskas(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _ladda_upp(client, "anmalan_skannad.png", _skannad_png(), "image/png")
    kopia = rader(db, f"SELECT ursprungsnamn FROM fil WHERE handling_id = {hid} AND roll = 'PDF'")
    assert kopia.endswith("(sökbar kopia).pdf")
    assert "Björklund" in rader(db, f"SELECT extraherad_text FROM fil WHERE handling_id = {hid} AND roll = 'OCR'")
    # Texten går att söka på, utan AI-stödet (T4: det användaren ser).
    assert f"/handlingar/{hid}" in client.get("/sok?q=Björklund").text

    bid = _i_begaran(client, db, hid)
    logga_in(client, "BESLUTSFATTARE")
    fil = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND roll = 'PDF'")
    r = client.post("/api/maskning", data={"fil_id": str(fil), "text": "Åsa Björklund", "lagrum": "OSL 23:2 st.2"},
                    headers=_h(client))
    assert r.status_code == 200, r.text
    sida = client.get(f"/beslut/{bid}").text
    assert "Skannad sida." in sida and "Texten kan vara fel" in sida


@tesseract
def test_s1_skannad_pdf_far_sokbar_kopia_men_inte_om_nagon_redan_maskat(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _ladda_upp(client, "skannad.pdf", _skannad_pdf(), "application/pdf")
    assert rader(db, f"SELECT COUNT(*) FROM fil WHERE handling_id = {hid} AND roll = 'PDF' "
                     "AND ursprungsnamn LIKE '%(sökbar kopia).pdf'") == 1
    assert "120304-1234" in rader(db, f"SELECT extraherad_text FROM fil WHERE handling_id = {hid} AND roll = 'PDF'")


def test_s2_utan_tesseract_ritar_manniskan_rutor_och_beslutet_maskar(env, monkeypatch):
    """AI-stödet och OCR saknas: sidan är en bild utan text, och en ritad ruta maskar den (T1: hela vägen via HTTP)."""
    monkeypatch.setattr(skanning, "finns", lambda: False)
    client, db = env
    logga_in(client, "ADMIN")
    hid = _ladda_upp(client, "skannad.png", _skannad_png(), "image/png")
    assert rader(db, f"SELECT ursprungsnamn FROM fil WHERE handling_id = {hid} AND roll = 'PDF'").endswith("(PDF-kopia).pdf")
    bid = _i_begaran(client, db, hid)
    logga_in(client, "BESLUTSFATTARE")
    sida = client.get(f"/beslut/{bid}").text
    assert "Sidan är en bild utan text." in sida
    fil = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND roll = 'PDF'")
    r = client.post("/api/maskning", data={"fil_id": str(fil), "text": "Björklund", "lagrum": "OSL 23:2 st.2"},
                    headers=_h(client))
    assert r.status_code == 400  # ingen text att söka i
    r = client.post("/api/maskning", data={"fil_id": str(fil), "sida": "0", "x0": "80", "y0": "100", "x1": "200",
                                           "y1": "126", "lagrum": "OSL 23:2 st.2"}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT kalla FROM maskning WHERE fil_id = {fil} ORDER BY id DESC LIMIT 1") == "ANVANDARE"


@tesseract
def test_s3_maskningen_tacker_hela_ordet_pa_en_skannad_sida():
    """Den osynliga texten följer inte bokstäverna exakt: rutan görs större, aldrig mindre (inga synliga kanter)."""
    pdf, text = skanning.lagg_till_text(_skannad_pdf())
    assert "Åsa Björklund" in " ".join(text.split())
    d = pymupdf.open(stream=pdf)
    assert skanning.maskinlast(d[0])
    (rutor, _), = hitta(d[0], "Åsa Björklund")
    ut = pymupdf.open(stream=apply_redactions(pdf, [{"sida": 0, "x0": r.x0, "y0": r.y0, "x1": r.x1, "y1": r.y1,
                                                      "lagrum": ""} for r in rutor]))
    pix = ut[0].get_pixmap(dpi=72, colorspace=pymupdf.csGRAY)
    ruta = rutor[0]
    # Mitten av ordet och strax ovanför (ringen i Å) är svarta.
    for x, y in (((ruta.x0 + ruta.x1) / 2, (ruta.y0 + ruta.y1) / 2), (ruta.x0 + 3, ruta.y0 + 1)):
        assert pix.pixel(int(x), int(y))[0] < 60, (x, y)
    assert "Björklund" not in ut[0].get_text()


@tesseract
def test_s4_portalen_visar_aldrig_maskinlast_text(env):
    """Portalen svärtar personuppgifter själv. I maskinläst text kan ett namn vara felläst: då visas filen inte."""
    from diarium import bladdra
    from diarium.db import connect
    client, db = env
    logga_in(client, "ADMIN")
    hid = _ladda_upp(client, "skannad.png", _skannad_png(), "image/png")
    fil = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND roll = 'PDF'")
    c = connect(db)
    try:
        assert bladdra.publik_pdf(c, fil) is None
    finally:
        c.close()


def test_s5_texten_ar_inte_maskinlast_i_en_vanlig_pdf():
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "Vanlig text")
    assert not skanning.maskinlast(d[0])
    assert skanning.lagg_till_text(d.tobytes()) is None
