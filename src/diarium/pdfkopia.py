"""PDF-kopia av en handling, för utlämning och maskning (önskemål från användaren 2026-09-30).

Originalfilen sparas alltid oförändrad: det är den allmänna handlingen, och den får inte bytas ut. Bredvid den sparas en
PDF-kopia (fil med roll PDF, harledd_fran = originalet). Kopian är en utskrift av handlingen. Den används när handlingen
ska maskas och lämnas ut: maskning görs i en kopia, aldrig i originalet (2 kap. 16 § TF: den som begär får en kopia).

Kopian görs när handlingen kommer in. För äldre handlingar görs den när den behövs (beslutsvyn, AI-stödets förslag på
maskning). Kontorsdokument konverteras med LibreOffice när det finns, annars skrivs texten ut. Bilder blir en PDF-sida
med bilden. Mejl skrivs ut med avsändare, mottagare, datum, ämne och text. En PDF behöver ingen kopia, utom när den har
skannade sidor utan text: då gör servern en sökbar kopia med texten (skanning.py), och vrider en sida som ligger fel. Den senaste kopian är den som maskas.
"""
import html
import io
import os
import shutil
import subprocess
import tempfile

KONTOR = {".doc", ".docx", ".odt", ".rtf", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp"}
BILD = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"}
TEXT = {".txt", ".csv", ".md", ".json", ".xml", ".html", ".htm"}


def _ext(namn):
    return os.path.splitext((namn or "").lower())[1]


def ar_mejl(mime, namn):
    """Mejlfilen har bilagorna inuti sig. Därför lämnas aldrig filen ut, bara PDF-kopian och de bilagor som prövats."""
    return _ext(namn) == ".eml" or mime in ("application/eml", "message/rfc822")


def kan_konverteras(mime, namn):
    """Går filen att göra en PDF-kopia av? Inte för PDF (den maskas direkt) och inte för okända format."""
    e = _ext(namn)
    if mime == "application/pdf" or e in (".pdf", ".heic", ".heif", ".msg"):
        return False
    return (e in KONTOR | BILD | TEXT or ar_mejl(mime, namn)
            or (mime or "").startswith(("image/", "text/")))


def text_till_pdf(text, rubrik=""):
    """Text som en sökbar PDF i A4, med svenska tecken och radbrytningar."""
    import pymupdf
    kropp = (f"<h3>{html.escape(rubrik)}</h3>" if rubrik else "") + (
        "<p style='font-family:sans-serif;font-size:10pt;white-space:pre-wrap'>" + html.escape(text or "") + "</p>")
    story = pymupdf.Story(html=kropp)
    buf = io.BytesIO()
    skrivare = pymupdf.DocumentWriter(buf)
    sida = pymupdf.paper_rect("a4")
    yta = sida + (50, 50, -50, -50)
    mer = 1
    while mer:
        enhet = skrivare.begin_page(sida)
        mer, _ = story.place(yta)
        story.draw(enhet)
        skrivare.end_page()
    skrivare.close()
    doc = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
    try:
        doc.subset_fonts()  # bara de tecken som används: kopian blir några kB i stället för 100 kB
    except Exception:
        pass
    return doc.tobytes(garbage=3, deflate=True)


def _kontor_till_pdf(data, namn):
    """LibreOffice gör om dokumentet med layouten kvar. None om det inte går."""
    if not shutil.which("soffice"):
        return None
    if data[:2] == b"PK":
        # Samma zipbombsgräns som textläsningen: LibreOffice packar annars upp allt (säkerhetsgranskningen pass 03).
        from .intake import _zip_safe_read
        z = _zip_safe_read(data, [])
        if z is None:
            return None
        z.close()
    with tempfile.TemporaryDirectory() as tmp:
        kalla = os.path.join(tmp, "dokument" + _ext(namn))
        with open(kalla, "wb") as f:
            f.write(data)
        profil = "file://" + os.path.join(tmp, "profil")  # en egen profil: flera konverteringar kan köras samtidigt
        try:
            subprocess.run(["soffice", f"-env:UserInstallation={profil}", "--headless", "--convert-to", "pdf",
                            "--outdir", tmp, kalla], check=True, timeout=120, capture_output=True)
        except Exception:
            return None
        pdf = os.path.join(tmp, "dokument.pdf")
        return open(pdf, "rb").read() if os.path.exists(pdf) else None


def _bild_till_pdf(data, namn):
    import pymupdf
    try:
        bild = pymupdf.open(stream=data, filetype=_ext(namn).lstrip(".") or "png")
        return bild.convert_to_pdf()
    except Exception:
        return None


def skapa_pdf(data, mime, namn, text=""):
    """PDF-bytes för filen, eller None om det inte går."""
    e = _ext(namn)
    if ar_mejl(mime, namn):
        from .ui import las_epost
        try:
            m = las_epost(data)
        except Exception:
            m = {}
        huvud = "\n".join(f"{etikett}: {m.get(k) or ''}" for etikett, k in
                          (("Från", "fran"), ("Till", "till"), ("Datum", "datum"), ("Ämne", "amne")) if m.get(k))
        bilagor = m.get("bilagor") or []
        bil = ("\n\nBilagor: " + ", ".join(str(b.get("namn", b) if isinstance(b, dict) else b) for b in bilagor)) if bilagor else ""
        if m.get("bilder"):
            bil += "\n\nBilder i texten som bara syns i mejlet: " + ", ".join(m["bilder"])
        return text_till_pdf(huvud + "\n\n" + (m.get("text") or text or "") + bil, m.get("amne") or namn)
    if e in KONTOR:
        return _kontor_till_pdf(data, namn) or (text_till_pdf(text, namn) if (text or "").strip() else None)
    if e in BILD or (mime or "").startswith("image/"):
        return _bild_till_pdf(data, namn)
    if e in TEXT or (mime or "").startswith("text/"):
        if not (text or "").strip():
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                text = data.decode("latin-1", errors="replace")
        return text_till_pdf(text, namn)
    return None


SOKBAR = " (sökbar kopia).pdf"  # namnet på en kopia där servern har läst texten i de skannade sidorna


def pdf_kopia(conn, store, fil_id, ny=False):
    """Id för den fil som kan maskas: den senaste PDF-kopian, annars originalet om det är en PDF. Kopian görs om den
    saknas. Har filen skannade sidor utan text läser servern texten en gång (skanning.py) och gör en sökbar kopia,
    om ingen har börjat maska i den gamla. En skannad sida som ligger fel vrids rätt i kopian. ny: filen kommer in nu.
    None om filen inte går att göra om till PDF."""
    from . import skanning
    f = conn.execute("SELECT id, handling_id, sha256, mime, ursprungsnamn, extraherad_text, roll FROM fil WHERE id = ?",
                     (fil_id,)).fetchone()
    if not f:
        return None
    if f["roll"] == "PDF":
        return f["id"]
    ar_pdf = f["mime"] == "application/pdf" or _ext(f["ursprungsnamn"]) == ".pdf"
    kopia = conn.execute("SELECT id, sha256, ursprungsnamn FROM fil WHERE harledd_fran = ? AND roll = 'PDF' "
                         "ORDER BY id DESC LIMIT 1", (fil_id,)).fetchone()
    nu = kopia or (f if ar_pdf else None)  # filen som maskas i dag
    if nu is not None and ((kopia and kopia["ursprungsnamn"].endswith(SOKBAR)) or not skanning.finns() or conn.execute(
            "SELECT 1 FROM maskning WHERE fil_id = ? AND status != 'BORTTAGEN'", (nu["id"],)).fetchone()):
        return nu["id"]
    if nu is None and not kan_konverteras(f["mime"], f["ursprungsnamn"]):
        return None
    try:
        data = store.read((nu or f)["sha256"])
    except (FileNotFoundError, ValueError):
        return nu["id"] if nu else None  # gallrad eller makulerad: filen finns inte längre
    pdf = data if nu else skapa_pdf(data, f["mime"], f["ursprungsnamn"], f["extraherad_text"] or "")
    if not pdf:
        return None
    try:
        last = skanning.lagg_till_text(pdf, ny)
    except Exception as e:
        print(f"pdf_kopia {fil_id}: texten i den skannade sidan gick inte att läsa: {e}")
        last = None
    if last is None and nu:
        return nu["id"]  # inga sidor utan text
    pdf, ocr_text = last or (pdf, "")
    import pymupdf
    try:
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            text = "".join(s.get_text() for s in doc)
    except Exception:
        text = ""
    sha = store.write(pdf)
    namn = os.path.splitext(f["ursprungsnamn"] or "fil")[0] + (SOKBAR if last else " (PDF-kopia).pdf")
    from .db import logg
    from .service import stockholm_now
    nu_tid = stockholm_now().isoformat()
    with conn:
        nytt = conn.execute(
            "INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, harledd_fran, extraherad_text, skapad_at) "
            "VALUES (?, ?, 'application/pdf', ?, ?, 'PDF', ?, ?, ?)",
            (f["handling_id"], sha, len(pdf), namn, f["id"], text, nu_tid)).lastrowid
        logg(conn, "SYSTEM", "CREATE", "fil", nytt, kanal="pdf-kopia",
             efter='{"roll": "PDF", "harledd_fran": %d, "maskinlast": %s}' % (f["id"], "true" if last else "false"))
        if ocr_text and not conn.execute("SELECT 1 FROM fil WHERE harledd_fran = ? AND roll = 'OCR'", (f["id"],)).fetchone():
            # Texten blir sökbar och AI-stödet kan klassa handlingen utan att läsa bilden själv.
            innehall = ("Text maskinläst på servern ur " + (f["ursprungsnamn"] or "filen") +
                        ". Texten kan innehålla fel.\n\n" + ocr_text).encode("utf-8")
            ocr_id = conn.execute(
                "INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, harledd_fran, extraherad_text, "
                "skapad_at) VALUES (?, ?, 'text/plain; charset=utf-8', ?, ?, 'OCR', ?, ?, ?)",
                (f["handling_id"], store.write(innehall), len(innehall), (f["ursprungsnamn"] or "fil") + ".txt", f["id"],
                 ocr_text, nu_tid)).lastrowid
            logg(conn, "SYSTEM", "CREATE", "fil", ocr_id, kanal="ocr-tesseract",
                 efter='{"roll": "OCR", "harledd_fran": %d}' % f["id"])
            from .service import fts_uppdatera
            fts_uppdatera(conn, f["handling_id"])
    return nytt


def pdf_kopior_for_handling(conn, store, handling_id, ny=False):
    """Gör PDF-kopior av handlingens original och bilagor som inte är PDF, och sökbara kopior av skannade PDF:er.
    Fel stoppar aldrig intaget."""
    ut = []
    for f in conn.execute("SELECT id FROM fil WHERE handling_id = ? AND roll IN ('ORIGINAL', 'BILAGA') ORDER BY id",
                          (handling_id,)).fetchall():
        try:
            k = pdf_kopia(conn, store, f[0], ny)
        except Exception:
            k = None
        if k and k != f[0]:
            ut.append(k)
    return ut
