"""Tester för härdad PDF-maskning, portal-svärtning och anonymisering (PR #7)."""
import asyncio

import pymupdf
import pytest

from test_ui_flows import env  # noqa: F401


def _skannad_pdf(text="HEMLIGT NAMN"):
    """Skapar en rent bildbaserad (skannad) PDF utan textlager, med synlig text i y=80..180."""
    src = pymupdf.open()
    p = src.new_page(width=400, height=300)
    for y in (95, 115, 135, 155):
        p.insert_text((60, y), text, fontsize=14)
    pix = p.get_pixmap(dpi=150)
    img = pix.tobytes("png")
    src.close()

    out = pymupdf.open()
    op = out.new_page(width=400, height=300)
    op.insert_image(op.rect, stream=img)
    data = out.tobytes()
    out.close()
    return data


def test_redact_skannad_pdf_krymper_inte_rutan():
    """På en bildbaserad PDF utan textlager ska hela den ritade maskningsrutan bli svart (inte krympas 40 %).
    Verifierar även att produktions-DPI för maskning alltid är 200 dpi."""
    from diarium import redact
    from diarium.redact import apply_redactions

    assert redact.RASTER_DPI_PRODUKTION == 200
    pdf_bytes = _skannad_pdf()
    gammal_dpi = redact.RASTER_DPI
    try:
        redact.RASTER_DPI = redact.RASTER_DPI_PRODUKTION
        # Ruta från y=80 till y=170 (90 pt hög). Med gamla 20%-krympningen lämnades y=80..98 och y=152..170 vita!
        ut = apply_redactions(pdf_bytes, [{"sida": 0, "x0": 50, "y0": 80, "x1": 300, "y1": 170, "lagrum": ""}])
    finally:
        redact.RASTER_DPI = gammal_dpi
    with pymupdf.open(stream=ut) as doc:
        # Kontrollera översta kanten (y=83..88) och nedersta kanten (y=162..167) inuti rutan: ska vara svarta
        for clip in (pymupdf.Rect(60, 83, 250, 88), pymupdf.Rect(60, 162, 250, 167)):
            pix = doc[0].get_pixmap(dpi=100, clip=clip, colorspace=pymupdf.csGRAY)
            assert max(pix.samples) < 30, f"överkant/underkant av rutan var inte maskad: {clip}"


def test_redact_flera_forekomster_och_flerradig_text():
    """Att maska en av två förekomster av samma ord på sidan får inte ge falskt larm; flerradig ruta tar bort alla rader."""
    from diarium.redact import apply_redactions

    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((50, 60), "Skolan heter Ekskolan och rektorn besökte Ekskolan.", fontsize=11)
    p.insert_text((50, 120), "Rad 1 hemlig", fontsize=11)
    p.insert_text((50, 134), "Rad 2 hemlig", fontsize=11)
    p.insert_text((50, 148), "Rad 3 hemlig", fontsize=11)
    p.insert_text((50, 162), "Rad 4 hemlig", fontsize=11)
    traffar = p.search_for("Ekskolan")
    assert len(traffar) == 2
    r1 = traffar[0]
    ut = apply_redactions(doc.tobytes(), [
        {"sida": 0, "x0": r1.x0, "y0": r1.y0, "x1": r1.x1, "y1": r1.y1, "lagrum": ""},
        {"sida": 0, "x0": 45, "y0": 108, "x1": 220, "y1": 168, "lagrum": ""},
    ])
    doc.close()
    assert ut.startswith(b"%PDF")


def _bild(pdf, dpi=100):
    with pymupdf.open(stream=pdf) as d:
        return d[0].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)


def _tre_rader():
    d = pymupdf.open()
    p = d.new_page(width=400, height=200)
    for i, rad in enumerate(["Rad ett om bussen", "Rad två om Lina Berg", "Rad tre om bilen"]):
        p.insert_text((50, 60 + 15 * i), rad, fontsize=11)
    rader = [pymupdf.Rect(x["bbox"]) for b in p.get_text("dict")["blocks"] for x in b["lines"]]
    return d.tobytes(), rader


@pytest.mark.parametrize("over", [1, 4, 6])
def test_inget_forsvinner_utan_svart_ruta(over):
    """Användaren 2026-12-24: en ritad ruta som gick in lite på nästa rad tog bort hela den raden, utan att något blev svart.
    Allt som inte är svart ska se ut som i originalet."""
    from diarium.redact import apply_redactions
    pdf, rader = _tre_rader()
    ruta = pymupdf.Rect(45, rader[1].y0, 300, rader[2].y0 + over)
    fore = _bild(pdf)
    efter = _bild(apply_redactions(pdf, [{"sida": 0, "x0": ruta.x0, "y0": ruta.y0, "x1": ruta.x1, "y1": ruta.y1, "lagrum": ""}]))
    k = 100 / 72
    for y in range(fore.height):
        for x in range(fore.width):
            if ruta.x0 * k + 1 < x < ruta.x1 * k - 1 and ruta.y0 * k + 1 < y < ruta.y1 * k - 1:
                assert efter.pixel(x, y)[0] < 40, f"inte svart i rutan: {x}, {y}"
            elif y > ruta.y1 * k + 2 or y < ruta.y0 * k - 2:
                assert abs(efter.pixel(x, y)[0] - fore.pixel(x, y)[0]) < 90, f"ändrat utanför rutan: {x}, {y}"


def test_en_rad_som_rutan_tacker_till_mer_an_halften_blir_helt_svart():
    """Underkanten på bokstäverna får inte sticka fram under en slarvigt ritad ruta."""
    from diarium.redact import apply_redactions
    pdf, rader = _tre_rader()
    r = rader[1]
    ut = _bild(apply_redactions(pdf, [{"sida": 0, "x0": 45, "y0": r.y0, "x1": 300, "y1": r.y0 + r.height * 0.6, "lagrum": ""}]))
    k = 100 / 72
    for y in range(int(r.y0 * k) + 2, int(r.y1 * k) - 1):
        assert all(ut.pixel(x, y)[0] < 40 for x in range(int(r.x0 * k) + 1, int(r.x1 * k) - 1)), y


@pytest.mark.parametrize("vridning", [0, 90, 180, 270])
def test_ritad_ruta_hamnar_ratt_pa_en_vriden_sida(env, vridning):
    """En sida som är sparad vriden (en liggande skanning): rutan som man ritar på det man ser ska täcka just det, och
    samma ruta ska visas på samma ställe. En sökt text ska också hamna rätt."""
    from test_bladdra import _maska
    from test_ui_flows import logga_in, rader
    from diarium import bladdra
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.store import get_store
    from bs4 import BeautifulSoup
    client, db = env
    logga_in(client, "ADMIN")
    d = pymupdf.open()
    p = d.new_page(width=400, height=300)
    p.insert_text((50, 80), "HEMLIG", fontsize=20)
    p.insert_text((50, 200), "Offentlig", fontsize=20)
    p.set_rotation(vridning)
    pdf = d.tobytes()
    visas = [pymupdf.Rect(p.search_for(t)[0]) * p.rotation_matrix for t in ("HEMLIG", "Offentlig")]
    for sokt in (False, True):
        conn = connect(db)
        hid = ingest(conn, get_store(), pdf + (b"\n%sokt" if sokt else b""), "vriden.pdf", "application/pdf")
        fil = conn.execute("SELECT id FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,)).fetchone()[0]
        conn.close()
        h = visas[0]
        falt = {"text": "HEMLIG", "sida": ""} if sokt else {"x0": h.x0, "y0": h.y0, "x1": h.x1, "y1": h.y1}
        r = _maska(client, fil, **falt)
        assert r.status_code == 200, r.text
        conn = connect(db)
        ut = _bild(bladdra.publik_kopia(conn, fil), 72)
        conn.close()
        inuti = [ut.pixel(x, y)[0] for x in range(int(h.x0) + 2, int(h.x1) - 1) for y in range(int(h.y0) + 2, int(h.y1) - 1)]
        assert sum(b > 100 for b in inuti) < 0.2 * len(inuti), "bara lagrummet i vitt syns i det svarta"
        o = visas[1]
        ljus = [ut.pixel(x, y)[0] for x in range(int(o.x0), int(o.x1)) for y in range(int(o.y0), int(o.y1))]
        assert max(ljus) > 200 and min(ljus) < 100, "det offentliga står kvar"
        # Sidan visar rutan där den är.
        s = BeautifulSoup(client.get(f"/handlingar/{hid}/oppet-kopia").text, "html.parser").select_one(".maskruta")
        stil = dict(x.split(":") for x in s["style"].split(";"))
        w, hojd = (400, 300) if vridning % 180 == 0 else (300, 400)
        assert abs(float(stil["left"][:-1]) * w / 100 - h.x0) < 1 and abs(float(stil["top"][:-1]) * hojd / 100 - h.y0) < 1, stil


def test_eht_anonym_genitiv_versaler_bindestreck_och_chunking(env):
    """Anonymisering ska fånga genitiv (-s), VERSALER, bindestrecksnamn, rubrik och text över 12 000 tecken."""
    from diarium import eht_anonym
    from diarium.db import connect

    _, db = env
    conn = connect(db)
    try:
        with conn:
            conn.execute("INSERT INTO person (namn, fornamn, efternamn, typ) VALUES ('Anna-Karin Lind-Berg', 'Anna-Karin', 'Lind-Berg', 'ELEV')")
            aid = conn.execute(
                "INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at, avslutad_at, avslut_anteckning) "
                "VALUES ('2027-8801', 'Händelse vid Blåbärsbacken', 'KRANKNING', 'AVSLUTAD', '2026-06-01', '2026-06-02', "
                "'Veras ryggsäck togs. VERA och ANNA-KARIN pratade med Lind-Bergs mamma. Hon vill bo kvar i hans klass.')"
            ).lastrowid
            conn.execute("INSERT INTO arende_deltagare (arende_id, roll, namn) VALUES (?, 'ELEV', 'Vera Vaskadotter')", (aid,))
        karta = eht_anonym.pseudonymer(conn, aid)
        tv = eht_anonym.tvatta(
            "Veras ryggsäck togs. VERA och Anna-Karins kompis Lind-Bergs mamma. Hon vill bo kvar i hans klass.",
            karta,
        )
        assert "Vera" not in tv and "VERA" not in tv
        # Genitiv i VERSALER ("VERAS") ska också bytas
        assert "VERAS" not in eht_anonym.tvatta("VERAS ryggsäck och ANNA-KARINS jacka.", karta)
        assert "ANNA-KARIN" not in eht_anonym.tvatta("VERAS ryggsäck och ANNA-KARINS jacka.", karta)
        assert "Elev A:s" in tv
        assert "Anna-Karin" not in tv and "Lind-Berg" not in tv
        # Vanliga gemena svenska ord som råkar heta som namn får inte förstöras
        # "hans" är inget namn här, men blir "hens": kön ska inte synas (beslut av användaren 2026-12-22, AH6)
        assert "bo kvar" in tv and "hens klass" in tv

        # Rubriken ska vara med i _texter så att AI får granska den
        a = conn.execute("SELECT * FROM arende WHERE id = ?", (aid,)).fetchone()
        nycklar = [k for k, _, _ in eht_anonym._texter(conn, a)]
        assert "rubrik" in nycklar

        # _ai_strangar ska dela upp texter > 12 000 tecken i flera anrop i stället för att klippa bort slutet
        anrop = []

        async def fake_llm(prompt, system, schema):
            anrop.append(prompt)
            if "SLUTHEMLIGHET" in prompt:
                return {"strangar": ["SLUTHEMLIGHET"]}
            return {"strangar": ["STARTHEMLIGHET"]}

        lang_text = [("a", "A", "STARTHEMLIGHET " + ("x" * 13000)), ("b", "B", "Text med SLUTHEMLIGHET i slutet.")]
        strangar = asyncio.run(eht_anonym._ai_strangar(lang_text, llm=fake_llm))
        assert len(anrop) >= 2
        assert "STARTHEMLIGHET" in strangar and "SLUTHEMLIGHET" in strangar
    finally:
        conn.close()


def test_eht_komplettera_utan_namn_genitiv_och_bindestreck(env):
    """utan_namn ska rensa bindestrecksnamn, genitiv (-s) och VERSALER utan att förstöra vanliga gemena ord."""
    from diarium import eht_komplettera
    from diarium.db import connect

    _, db = env
    conn = connect(db)
    try:
        with conn:
            conn.execute("INSERT INTO person (namn, fornamn, efternamn, typ) VALUES ('Klara-Fina Sten-Holm', 'Klara-Fina', 'Sten-Holm', 'ELEV')")
        ut = eht_komplettera.utan_namn(conn, "Vad hände med Klara-Finas och STEN-HOLM på rasten? Kan ni klara detta?")
        assert "Klara-Fina" not in ut and "STEN-HOLM" not in ut
        assert "STEN-HOLMS" not in eht_komplettera.utan_namn(conn, "Hos STEN-HOLMS familj.")
        assert "klara detta" in ut
    finally:
        conn.close()
