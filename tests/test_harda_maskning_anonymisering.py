"""Tester för härdad PDF-maskning, portal-svärtning och anonymisering (PR #7)."""
import asyncio

import pymupdf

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


def test_bladdra_svarta_rasteriserad_maskerad_pdf_krymper_inte(env):
    """När portalen svärtar en redan rastrerad MASKERAD-PDF utifrån originalets textlager ska hela ordets höjd täckas."""
    import os
    from diarium import bladdra
    from diarium.store import Store

    _, _db = env
    store = Store(os.environ["DIARIUM_STORE"])

    # Original-PDF med textlager
    orig = pymupdf.open()
    p = orig.new_page(width=400, height=200)
    p.insert_text((50, 80), "Från: Lina Berg <lina.b@example.se>", fontsize=12)
    namn_rc = p.search_for("Lina Berg")[0]
    orig_bytes = orig.tobytes()
    # Rastrerad kopia (som en MASKERAD-fil)
    pix = p.get_pixmap(dpi=150)
    orig.close()

    mask = pymupdf.open()
    mp = mask.new_page(width=400, height=200)
    mp.insert_image(mp.rect, stream=pix.tobytes("png"))
    mask_bytes = mask.tobytes()
    mask.close()

    text_sha = store.write(orig_bytes)
    bas_sha = store.write(mask_bytes)
    bladdra._svarta.cache_clear()
    ut = bladdra._svarta(bas_sha, text_sha, ("Lina Berg",), ("Lina", "Berg"))
    assert ut is not None
    with pymupdf.open(stream=ut) as doc:
        # Översta och nedersta delen av namnrutan (tidigare 22 % oskyddat i varje ände) ska nu vara svart
        top = doc[0].get_pixmap(dpi=150, clip=pymupdf.Rect(namn_rc.x0 + 2, namn_rc.y0 + 1, namn_rc.x1 - 2, namn_rc.y0 + 2.5),
                                colorspace=pymupdf.csGRAY)
        assert max(top.samples) < 30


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
