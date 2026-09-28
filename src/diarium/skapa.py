"""Skapa: nya handlingar (filer och tjänsteanteckningar) och ärenden. Allt som skapas här loggas.
Filerna sparas oförändrade. AI-stödet föreslår sedan uppgifterna, och en människa granskar dem på Idag."""
import hashlib
import json

from .db import logg
from .intake import ingest, sokbar, FILTYPER

RIKTNINGAR = {"INKOMMEN": "Den kom in till skolan utifrån", "UPPRATTAD": "Skolan har skrivit den själv"}
# Hur en inkommen handling kom till skolan. Källor som hämtar själva (skanner, e-post till diariet) sätter egna koder.
KANALER_IN = {"MEJL": "E-post", "BREV": "Brev med post", "BESOK": "Lämnades på plats", "TELEFON": "Telefon",
              "DIGITAL": "Lärplattform, chatt eller annan digital kanal", "USB": "USB-minne eller liknande",
              "UPLOAD": "Annat eller vet inte"}
ANTECKNINGAR = {"TELEFON": "Telefonsamtal", "MOTE": "Möte", "BESOK": "Besök", "ANNAT": "Annat"}
MAX_FILER = 50


def _nu():
    from .service import stockholm_now
    return stockholm_now()


def dublett(conn, data):
    """Id för en handling som redan har exakt samma fil (samma innehåll), annars None."""
    sha = hashlib.sha256(data).hexdigest()
    r = conn.execute("SELECT f.handling_id FROM fil f JOIN handling h ON h.id = f.handling_id "
                     "WHERE f.sha256 = ? AND f.roll IN ('ORIGINAL', 'BILAGA') AND h.gallrad_at IS NULL "
                     "ORDER BY f.id LIMIT 1", (sha,)).fetchone()
    return r[0] if r else None


def textstatus(conn, handling_id):
    """SOKBAR (text finns), LASES (bild eller skannad sida: AI-stödet läser texten) eller EJ_SOKBAR."""
    f = conn.execute("SELECT mime, ursprungsnamn, extraherad_text FROM fil WHERE handling_id = ? "
                     "AND roll = 'ORIGINAL' ORDER BY id LIMIT 1", (handling_id,)).fetchone()
    if not f:
        return "EJ_SOKBAR"
    ocr = conn.execute("SELECT 1 FROM fil WHERE handling_id = ? AND roll = 'OCR' AND COALESCE(extraherad_text, '') != ''",
                       (handling_id,)).fetchone()
    if (f[2] or "").strip() or ocr:
        return "SOKBAR"
    namn, mime = (f[1] or "").lower(), f[0] or ""
    if mime.startswith("image/") or mime == "application/pdf" or namn.endswith(".pdf"):
        return "LASES"
    # En fil i ett känt format utan text (till exempel ett tomt dokument) räknas inte som sökbar.
    return "EJ_SOKBAR"


def registrera_fil(conn, store, data, namn, mime, user, riktning="INKOMMEN", datum=None, kanal="UPLOAD"):
    """Registrera en fil som en ny handling. Returnerar (handling_id, None) eller (None, id för dubletten)."""
    if riktning not in RIKTNINGAR:
        raise ValueError("Välj om handlingen kom in utifrån eller om skolan har skrivit den.")
    if riktning == "INKOMMEN" and kanal not in KANALER_IN:
        raise ValueError("Välj hur handlingen kom in.")
    finns = dublett(conn, data)
    if finns:
        return None, finns
    fore = conn.execute("SELECT COALESCE(MAX(id), 0) FROM handling").fetchone()[0]
    hid = ingest(conn, store, data, namn or "fil", mime or "application/octet-stream",
                 aktor=("ANVANDARE", str(user["id"])))
    if hid <= fore:  # samma mejl (Message-ID) fanns redan
        return None, hid
    nar = (datum or _nu().strftime("%Y-%m-%d")) + ("" if datum is None else "T12:00:00")
    with conn:
        if riktning == "UPPRATTAD":
            # Skolan skrev den: skolan är avsändare (fakta, som AI-stödet inte ändrar).
            hm = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'").fetchone()
            avsandare = hm[0] if hm and hm[0] else "Skolan"
            conn.execute("UPDATE handling SET riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, kanal = 'EGEN', "
                         "avsandare = ?, datum_osaker = 0 WHERE id = ?", (datum or _nu().isoformat(), avsandare, hid))
            efter = {"riktning": "UPPRATTAD", "datum": datum or "i dag", "kanal": "EGEN", "avsandare": avsandare}
        else:
            if datum:  # personen vet när den kom in (till exempel ett brev som skannas dagen efter)
                conn.execute("UPDATE handling SET inkom_at = ?, datum_osaker = 0 WHERE id = ?", (nar, hid))
            conn.execute("UPDATE handling SET kanal = ? WHERE id = ?", (kanal, hid))
            efter = {"riktning": "INKOMMEN", "kanal": kanal, **({"datum": datum} if datum else {})}
        logg(conn, "ANVANDARE", "UPDATE", "handling", hid, efter=json.dumps(efter, ensure_ascii=False),
             orsak="Registrerad i Skapa", aktor_id=str(user["id"]))
    return hid, None


def anteckning(conn, store, user, rubrik, text, datum, typ="TELEFON", med_vem="", arende_id=None):
    """En tjänsteanteckning: det som sades i telefon, på ett möte eller vid ett besök. Blir en upprättad handling (PDF)."""
    from .service import pdf_fran_markdown, validate_beskrivning, fts_uppdatera, handling_koppla
    rubrik = " ".join((rubrik or "").split())
    text = (text or "").strip()
    if typ not in ANTECKNINGAR:
        raise ValueError("Välj vad anteckningen gäller.")
    if not rubrik:
        raise ValueError("Skriv en rubrik.")
    if validate_beskrivning(rubrik):
        raise ValueError("rubrik ogiltig: " + "; ".join(validate_beskrivning(rubrik)))
    if not text:
        raise ValueError("Skriv vad som sades eller hände.")
    datum = datum or _nu().strftime("%Y-%m-%d")
    md = (f"# {rubrik}\n\nTjänsteanteckning: {ANTECKNINGAR[typ].lower()}\n\nDatum: {datum}\n\n"
          f"Antecknad av: {user['namn']}\n\n" + (f"Med: {' '.join(med_vem.split())}\n\n" if med_vem.strip() else "")
          + "## Anteckning\n\n" + text)
    pdf = pdf_fran_markdown(md)
    hid = ingest(conn, store, pdf, f"tjansteanteckning_{datum}.pdf", "application/pdf",
                 aktor=("ANVANDARE", str(user["id"])))
    # Skolan skrev anteckningen. Den man talade med står som mottagare. Det är fakta: AI-stödet ändrar dem inte.
    hm = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'").fetchone()
    avsandare = (hm[0] if hm and hm[0] else "Skolan")
    mottagare = " ".join(med_vem.split()) or None
    with conn:
        conn.execute("UPDATE handling SET riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, kanal = ?, "
                     "beskrivning = ?, avsandare = ?, mottagare = COALESCE(?, mottagare), datum_osaker = 0 WHERE id = ?",
                     (datum + "T12:00:00", "TELEFON" if typ == "TELEFON" else ("BESOK" if typ == "BESOK" else "EGEN"),
                      rubrik, avsandare, mottagare, hid))
        fts_uppdatera(conn, hid, rubrik)
        fakta = {"riktning": "UPPRATTAD", "beskrivning": rubrik, "datum": datum, "avsandare": avsandare}
        if mottagare:
            fakta["mottagare"] = mottagare
        logg(conn, "ANVANDARE", "UPDATE", "handling", hid,
             efter=json.dumps(fakta, ensure_ascii=False),
             orsak="Tjänsteanteckning", aktor_id=str(user["id"]))
    if arende_id:
        handling_koppla(conn, hid, int(arende_id), aktor=("ANVANDARE", str(user["id"])))
    return hid


def ordna(conn, user, handling_ids, arende_id=None, ny_rubrik=None):
    """Lägg nya handlingar i ett ärende: ett befintligt öppet ärende eller ett nytt. Returnerar ärendets id."""
    from .service import arende_skapa, handling_koppla
    aktor = ("ANVANDARE", str(user["id"]))
    ids = [int(h) for h in handling_ids]
    if not ids:
        raise ValueError("Välj minst en handling.")
    for h in ids:
        if not conn.execute("SELECT 1 FROM handling WHERE id = ? AND gallrad_at IS NULL", (h,)).fetchone():
            raise ValueError("En av handlingarna finns inte.")
    if ny_rubrik and ny_rubrik.strip():
        # Det nya ärendet får den process som flest av handlingarna har (den går att ändra på ärendesidan).
        pr = conn.execute("SELECT process_kod, COUNT(*) n FROM handling WHERE id IN (%s) AND process_kod IS NOT NULL "
                          "GROUP BY process_kod ORDER BY n DESC LIMIT 1" % ",".join("?" * len(ids)), ids).fetchone()
        aid = arende_skapa(conn, " ".join(ny_rubrik.split()), process_kod=pr[0] if pr else None, aktor=aktor)
    elif arende_id:
        a = conn.execute("SELECT id, status FROM arende WHERE id = ?", (int(arende_id),)).fetchone()
        if not a:
            raise ValueError("Ärendet finns inte.")
        if a["status"] == "AVSLUTAD":
            raise ValueError("Ärendet är avslutat. Välj ett öppet ärende.")
        aid = a["id"]
    else:
        raise ValueError("Välj ett ärende eller skriv en rubrik för ett nytt.")
    for h in ids:
        handling_koppla(conn, h, aid, aktor=aktor)
    return aid


def batch(conn, ids):
    """Handlingarna som just registrerades, för sidan: namn, filtyp, textstatus och ärende."""
    ut = []
    for hid in ids:
        r = conn.execute("SELECT h.id, h.riktning, h.beskrivning, h.arende_id, a.arende_nr, f.ursprungsnamn, f.mime, f.storlek, "
                         "h.process_kod, h.granskad_av, h.gallrad_at "
                         "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                         "LEFT JOIN fil f ON f.handling_id = h.id AND f.roll = 'ORIGINAL' WHERE h.id = ? "
                         "ORDER BY f.id LIMIT 1", (hid,)).fetchone()
        if not r:
            continue
        d = dict(r)
        namn = (d["ursprungsnamn"] or "").lower()
        ext = "." + namn.rsplit(".", 1)[-1] if "." in namn else ""
        d["filtyp"] = FILTYPER.get(ext, "Okänd filtyp")
        d["text"] = textstatus(conn, hid)
        from .guide import ai_lage
        d["ai_lage"] = ai_lage(conn, d)
        ut.append(d)
    return ut


def arende_forslag_for(conn, handlingar):
    """AI-stödets förslag på ärende för nya handlingar (se service.arende_foresla), sammanfattat för sidan Skapa.

    Returnerar {"forslag": {...} eller None, "vantar": bool}. Förslaget är det som flest av handlingarna fick.
    vantar: några handlingar utan ärende har inget förslag än (AI-stödet arbetar kanske med dem)."""
    utan = [h["id"] for h in handlingar if not h.get("arende_id")]
    if not utan:
        return {"forslag": None, "vantar": False}
    rader = conn.execute(
        "SELECT f.handling_id, f.arende_id, f.ny_rubrik, f.motivering, a.arende_nr, a.rubrik, a.status "
        "FROM arende_forslag f LEFT JOIN arende a ON a.id = f.arende_id WHERE f.handling_id IN (%s)" % ",".join("?" * len(utan)),
        utan).fetchall()
    grupper = {}
    for r in rader:
        if r["arende_id"] and r["status"] != "OPPEN":
            continue  # ärendet har stängts sedan dess
        nyckel = (r["arende_id"], r["ny_rubrik"])
        grupper.setdefault(nyckel, []).append(dict(r))
    forslag = None
    if grupper:
        nyckel, lista = max(grupper.items(), key=lambda kv: len(kv[1]))
        forsta = lista[0]
        forslag = {"arende_id": forsta["arende_id"], "arende_nr": forsta["arende_nr"], "rubrik": forsta["rubrik"],
                   "ny_rubrik": forsta["ny_rubrik"], "motivering": forsta["motivering"],
                   "antal": len(lista), "av": len(utan)}
    return {"forslag": forslag, "vantar": len(rader) < len(utan)}
