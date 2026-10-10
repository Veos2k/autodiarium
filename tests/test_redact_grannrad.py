"""Maskningen tar bara bort det som står under rutan (2026-10-10)."""


def test_maskning_tar_inte_med_raden_under():
    """En ruta över ett ord på en rad får inte ta bort tecken på raden under (raderna överlappar några punkter).
    Hittat 2026-10-10: "Till: arkiv@skolan.example" blev "Till: rkiv@..." under en maskad avsändare."""
    import pymupdf
    from diarium.redact import apply_redactions
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((50, 60), "Från: Karin Svensson", fontsize=11)
    p.insert_text((50, 72), "Till: arkiv@skolan.example", fontsize=11)
    rc = p.search_for("Karin Svensson")[0]
    rad2 = pymupdf.Rect(40, 64, 300, 76)

    def morkt(pdf):
        pix = pymupdf.open(stream=pdf)[0].get_pixmap(dpi=100, clip=rad2, colorspace=pymupdf.csGRAY)
        return sum(1 for b in pix.samples if b < 128)
    fore = morkt(doc.tobytes())
    ut = apply_redactions(doc.tobytes(), [{"sida": 0, "x0": rc.x0, "y0": rc.y0 - 1, "x1": rc.x1, "y1": rc.y1 + 1,
                                            "lagrum": ""}])
    assert morkt(ut) >= fore * 0.9, "raden under ska stå kvar"
