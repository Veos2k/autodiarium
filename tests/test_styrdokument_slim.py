"""Tester för slimmad Styrdokument-sida (Decision #3 / P4-SLIM-03), 1-klicks styrelsepaket ZIP
(P4-EXT-03), hopfällda extra mallar på /hjalp samt Snabbguide + uppdelade admin-kapitel."""
import io
import zipfile

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def test_styrdokument_2029_uppskjutna_vid_behov_och_dpia_obligatorisk(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar/styrdokument").text, "html.parser")

    # 2029 arkiv* ligger i egen hopfälld sektion ("Från 2029"), inte i Saknas.
    g2029 = s.select_one("details#grupp-2029")
    assert g2029 is not None and not g2029.has_attr("open")
    t2029 = g2029.get_text(" ", strip=True)
    assert "Arkivbeskrivning" in t2029 and "Systematisk arkivförteckning" in t2029
    assert "Från 2029" in t2029

    # Villkorliga dokument ligger under "Vid behov".
    vb = s.select_one("details#grupp-vid-behov")
    assert vb is not None and not vb.has_attr("open")
    tvb = vb.get_text(" ", strip=True)
    assert "Beslut om gallring" in tvb and "Personuppgiftsbiträdesavtal" in tvb
    assert "Beslut om dataskyddsombud" in tvb, "bara när styrelsen bedömer att skolan inte behöver ett"
    assert "Vid behov" in tvb

    # DPIA (konsekvensbedomning) och registerforteckning är obligatoriska i Saknas (grupp-1).
    saknas = s.select_one("#grupp-1")
    assert saknas is not None
    tsak = saknas.get_text(" ", strip=True)
    # Namnet säger "DPIA" så att dokumentet går att hitta på sidan (användaren 2026-12-09).
    assert "Konsekvensbedömning (DPIA) för diariet och AI-stödet" in tsak
    assert "Registerförteckning" in tsak
    assert "Arkivbeskrivning" not in tsak
    assert "Beslut om gallring" not in tsak

    # DOKUMENT-nycklarna och oversikt()-kontraktet finns kvar.
    from diarium import styrdokument
    from diarium.db import connect
    c = connect(env[1])
    try:
        ov = styrdokument.oversikt(c)
        # 19: bedömningen av vilka behandlingar som kräver en konsekvensbedömning och styrelsens beslut om
        # dataskyddsombud är nya dokument (docs/plan/2026-12-09_konsekvensbedomningar.md). Utan egna behandlingar
        # tillkommer inga dpia_<id>.
        assert len(ov) == len(styrdokument.DOKUMENT) == 19
        assert all({"nyckel", "titel", "kravs", "beslutas_av", "lagstod", "kod"} <= set(d) for d in ov)
    finally:
        c.close()


def test_styrelsepaket_zip_roller_och_innehall(env):
    client, _ = env
    # Tillåtna roller: ADMIN, BESLUTSFATTARE, HUVUDMAN.
    for roll in ("ADMIN", "BESLUTSFATTARE", "HUVUDMAN"):
        client.cookies.clear()
        logga_in(client, roll)
        r = client.get("/styrdokument/styrelsepaket.zip")
        assert r.status_code == 200, (roll, r.status_code)
        assert r.headers["content-type"] == "application/zip"
        assert "styrelsepaket-" in r.headers["content-disposition"]
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        namn = zf.namelist()
        assert "00-INNEHALL.txt" in namn
        pdfs = [n for n in namn if n.endswith(".pdf")]
        assert len(pdfs) >= 10
        assert zf.read(pdfs[0])[:4] == b"%PDF"
        innehall = zf.read("00-INNEHALL.txt").decode("utf-8")
        assert "Konsekvensbedömning" in innehall and "Registerförteckning" in innehall

    # Negativa roller (T3): REVISOR och EHT får inte ladda ner styrelsepaketet.
    for roll in ("REVISOR", "EHT"):
        client.cookies.clear()
        logga_in(client, roll)
        r = client.get("/styrdokument/styrelsepaket.zip", follow_redirects=False)
        assert r.status_code in (303, 403), (roll, r.status_code)

    # Knappen finns på /installningar/styrdokument.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar/styrdokument").text, "html.parser")
    assert s.select_one("a#ladda-ner-styrelsepaket[href='/styrdokument/styrelsepaket.zip']") is not None


def test_hjalp_hopfallda_mallar_snabbguide_och_adminkapitel(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/hjalp").text, "html.parser")
    extra = s.select_one("details#hjalp-mallar-extra")
    assert extra is not None and not extra.has_attr("open")
    assert extra.select("a[href^='/hjalp/dokument/']")

    for kap in ("snabbguide", "admin", "admin_rutin", "admin_begaran", "admin_styrdokument", "admin_drift"):
        assert s.select_one(f"a[href='/hjalp/handbok/{kap}']") is not None, kap
        r = client.get(f"/hjalp/handbok/{kap}")
        assert r.status_code == 200, (kap, r.status_code)
        assert len(BeautifulSoup(r.text, "html.parser").find_all("h1")) == 1


def test_g48_styrelsepaketet_har_texten_nar_det_underskrivna_ar_en_bild(env):
    """rita-B4 (genomgången 2026-12-05): ett styrdokument som skrevs under på papper och skannades blev bara en bild i
    styrelsepaketet. Styrelsen behöver en text att läsa när det är dags att se över det: paketet har också texten."""
    client, _ = env
    logga_in(client, "ADMIN")
    h = {"X-CSRF": client.cookies.get("csrf", "")}
    r = client.post("/api/styrdokument/incidentrutin/utkast",
                    data={"text": "# Incidentrutin\n\nRing dataskyddsombudet inom en timme."}, headers=h)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/styrdokument/{r.json()['id']}/underskriven", data={"bekraftar": "1"}, headers=h,
                    files={"file": ("skannad.jpg", b"\xff\xd8\xff\xe0skannad", "image/jpeg")})
    assert r.status_code == 200, r.text
    paket = zipfile.ZipFile(io.BytesIO(client.get("/styrdokument/styrelsepaket.zip").content))
    bild = next(n for n in paket.namelist() if n.endswith("_incidentrutin.jpg"))
    text = bild.removesuffix(".jpg") + "_text.pdf"
    assert text in paket.namelist(), paket.namelist()
    assert b"Ring dataskyddsombudet" in paket.read(text) or "dataskyddsombudet" in _pdf_text(paket.read(text))
    assert text in paket.read("00-INNEHALL.txt").decode()
    logga_in(client, "REVISOR")
    assert client.get("/styrdokument/styrelsepaket.zip").status_code == 403


def _pdf_text(data):
    import pymupdf
    return " ".join(s.get_text() for s in pymupdf.open(stream=data, filetype="pdf"))
