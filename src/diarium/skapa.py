"""Skapa: nya handlingar (filer och tjänsteanteckningar) och ärenden. Allt som skapas här loggas.
Filerna sparas oförändrade. AI-stödet föreslår sedan uppgifterna, och en människa granskar dem på Idag."""
import hashlib
import json
import re

from .db import logg
from .intake import ingest, FILTYPER

RIKTNINGAR = {"INKOMMEN": "Den kom in till skolan utifrån", "UPPRATTAD": "Skolan har skrivit den själv"}
# Hur en inkommen handling kom till skolan. Källor som hämtar själva (skanner, e-post till diariet) sätter egna koder.
KANALER_IN = {"MEJL": "E-post", "BREV": "Brev med post", "BESOK": "Lämnades på plats", "TELEFON": "Telefon",
              "DIGITAL": "Lärplattform, chatt eller annan digital kanal", "USB": "USB-minne eller liknande",
              "UPLOAD": "Annat eller vet inte"}
# Källor som inte väljs i Skapa: filer som personalen lämnade in på /lamna-in (inlamning.py).
KALLOR = {"INLAMNING": "Lämna in (personalen)"}
ANTECKNINGAR = {"TELEFON": "Telefonsamtal", "MOTE": "Möte", "BESOK": "Besök", "ANNAT": "Annat"}
MAX_FILER = 50


def _nu():
    from .service import stockholm_now
    return stockholm_now()


def elev_klasser(conn):
    """Aktiva icke-skyddade elevklasser och avdelningar i ordning, för elevsök i tjänsteanteckning (TA8)."""
    from .skolregister import klass_ordning
    rader = [
        dict(r) for r in conn.execute(
            "SELECT klass, COUNT(*) AS elever FROM person "
            "WHERE typ = 'ELEV' AND aktiv = 1 AND COALESCE(skydd, 0) = 0 AND COALESCE(klass, '') <> '' "
            "GROUP BY klass"
        )
    ]
    return sorted(rader, key=lambda k: klass_ordning(k["klass"]))


def valda_elever(conn, pids, bara_ej_skydd=True):
    """Hämta valda aktiva elever (namn + klass) i vald ordning för tjänsteanteckning (TA9)."""
    ids = [int(x) for x in dict.fromkeys(pids or ()) if str(x).isdecimal()][:10]
    if not ids:
        return []
    skydd_villkor = " AND COALESCE(skydd, 0) = 0" if bara_ej_skydd else ""
    rader = {
        r["id"]: dict(r)
        for r in conn.execute(
            f"SELECT id, namn, klass FROM person WHERE aktiv = 1 AND typ = 'ELEV'{skydd_villkor} "
            f"AND id IN ({','.join('?' * len(ids))})",
            ids,
        )
    }
    return [rader[i] for i in ids if i in rader]


def formatera_elever(elever):
    """Lista med 'Namn (klass)'-strängar för AI-prompt och PDF-handling (TA9)."""
    return [p["namn"] + (f" ({p['klass']})" if p.get("klass") else "") for p in (elever or ())]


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


def registrera_fil(conn, store, data, namn, mime, user, riktning="INKOMMEN", datum=None, kanal="UPLOAD", aktor=None,
                   orsak="Registrerad i Skapa"):
    """Registrera en fil som en ny handling. Returnerar (handling_id, None) eller (None, id för dubletten).
    aktor: vem som registrerar, om det inte är user (till exempel ("AI", "AI") för Lämna in, inlamning.py)."""
    aktor = aktor or ("ANVANDARE", str(user["id"]))
    if riktning not in RIKTNINGAR:
        raise ValueError("Välj om handlingen kom in utifrån eller om skolan har skrivit den.")
    if riktning == "INKOMMEN" and kanal not in KANALER_IN and kanal not in KALLOR:
        raise ValueError("Välj hur handlingen kom in.")
    finns = dublett(conn, data)
    if finns:
        return None, finns
    fore = conn.execute("SELECT COALESCE(MAX(id), 0) FROM handling").fetchone()[0]
    hid = ingest(conn, store, data, namn or "fil", mime or "application/octet-stream",
                 aktor=aktor)
    if hid <= fore:  # samma mejl (Message-ID) fanns redan
        return None, hid
    nar = (datum or _nu().strftime("%Y-%m-%d")) + ("" if datum is None else "T12:00:00")
    with conn:
        if riktning == "UPPRATTAD":
            # Skolan skrev den och den har inte skickats: ingen avsändare eller mottagare (OSL 5 kap. 2 § kräver dem
            # bara när en handling har kommit in eller skickats). Tomt är ett val som AI-stödet inte ändrar.
            # Skickas handlingen senare, fyller man i mottagaren då.
            conn.execute("UPDATE handling SET riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, kanal = 'EGEN', "
                         "avsandare = NULL, mottagare = NULL, datum_osaker = 0 WHERE id = ?", (datum or _nu().isoformat(), hid))
            efter = {"riktning": "UPPRATTAD", "datum": datum or "i dag", "kanal": "EGEN", "avsandare": "", "mottagare": ""}
        else:
            if datum:  # personen vet när den kom in (till exempel ett brev som skannas dagen efter)
                conn.execute("UPDATE handling SET inkom_at = ?, datum_osaker = 0 WHERE id = ?", (nar, hid))
            conn.execute("UPDATE handling SET kanal = ? WHERE id = ?", (kanal, hid))
            efter = {"riktning": "INKOMMEN", "kanal": kanal, **({"datum": datum} if datum else {})}
        logg(conn, aktor[0], "UPDATE", "handling", hid, efter=json.dumps(efter, ensure_ascii=False),
             orsak=orsak, aktor_id=aktor[1])
    return hid, None


def normalisera_klockslag(varde):
    """Normalisera klockslag (t.ex. '9.30' eller '14:15') till 'TT:MM'. Tom sträng ger ''. Ogiltig tid ger ValueError."""
    ren = str(varde or "").strip()
    if not ren:
        return ""
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", ren)
    if not m:
        raise ValueError("Skriv klockslaget som tt:mm, till exempel 13:30.")
    tim, min_ = int(m.group(1)), int(m.group(2))
    if not (0 <= tim <= 23 and 0 <= min_ <= 59):
        raise ValueError("Skriv ett giltigt klockslag mellan 00:00 och 23:59.")
    return f"{tim:02d}:{min_:02d}"


def anteckning(conn, store, user, rubrik, text, datum, typ="TELEFON", med_vem="", arende_id=None, process_kod=None,
               elever=(), klockslag="", nasta_steg=""):
    """En tjänsteanteckning: det som sades i telefon, på ett möte eller vid ett besök. Blir en upprättad handling (PDF)."""
    from .service import pdf_fran_markdown, validate_beskrivning, fts_uppdatera, handling_koppla, berakna_bevaras_till
    rubrik = " ".join((rubrik or "").split())
    text = (text or "").strip()
    med_vem = " ".join((med_vem or "").split())[:200]
    nasta_steg = (nasta_steg or "").strip()[:2000]
    klockslag_norm = normalisera_klockslag(klockslag)
    process_kod = (process_kod or "").strip() or None
    if typ not in ANTECKNINGAR:
        raise ValueError("Välj vad anteckningen gäller.")
    if not rubrik:
        raise ValueError("Skriv en rubrik.")
    if validate_beskrivning(rubrik):
        raise ValueError("rubrik ogiltig: " + "; ".join(validate_beskrivning(rubrik)))
    if not text:
        raise ValueError("Skriv vad som sades eller hände.")
    if process_kod and not conn.execute("SELECT 1 FROM process WHERE kod = ?", (process_kod,)).fetchone():
        raise ValueError("Välj en giltig process.")
    datum = datum or _nu().strftime("%Y-%m-%d")
    # Klockslag angivet (TA10): använd exakt klockslag. Annars i dag = nu, annan dag = mitt på dagen (G8).
    if klockslag_norm:
        nar = f"{datum}T{klockslag_norm}:00"
    else:
        nar = _nu().isoformat(timespec="seconds") if datum == _nu().strftime("%Y-%m-%d") else datum + "T12:00:00"
    bevaras_till = berakna_bevaras_till(conn, process_kod, nar) if process_kod else None
    elev_lista = formatera_elever(elever)
    elev_rad = (
        f"{'Berörd elev' if len(elev_lista) == 1 else 'Berörda elever'}: {', '.join(elev_lista)}\n\n"
        if elev_lista else ""
    )
    datum_rad = f"Datum: {datum} kl. {klockslag_norm}\n\n" if klockslag_norm else f"Datum: {datum}\n\n"
    nasta_del = f"\n\n## Överenskommelse / nästa steg\n\n{nasta_steg}" if nasta_steg else ""
    md = (f"# {rubrik}\n\nTjänsteanteckning: {ANTECKNINGAR[typ].lower()}\n\n{datum_rad}"
          f"Antecknad av: {user['namn']}\n\n" + elev_rad
          + (f"Deltagare: {med_vem}\n\n" if med_vem else "")
          + "## Sakuppgifter / redogörelse\n\n" + text + nasta_del)
    pdf = pdf_fran_markdown(md)
    hid = ingest(conn, store, pdf, f"tjansteanteckning_{datum}.pdf", "application/pdf",
                 aktor=("ANVANDARE", str(user["id"])))
    # En anteckning skickas inte: ingen avsändare eller mottagare (OSL 5 kap. 2 §). Vem man talade med står i
    # anteckningen. Tomt är ett val som AI-stödet inte ändrar.
    with conn:
        conn.execute("UPDATE handling SET riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, kanal = ?, "
                     "beskrivning = ?, avsandare = NULL, mottagare = NULL, upprattad_av = ?, datum_osaker = 0, "
                     "process_kod = COALESCE(?, process_kod), bevaras_till = COALESCE(?, bevaras_till), "
                     "ai_vantar = CASE WHEN ? IS NOT NULL THEN 1 ELSE ai_vantar END WHERE id = ?",
                     (nar, "TELEFON" if typ == "TELEFON" else ("BESOK" if typ == "BESOK" else "EGEN"),
                      rubrik, user["namn"], process_kod, bevaras_till, process_kod, hid))
        fts_uppdatera(conn, hid, rubrik)
        # Den som skrev anteckningen i diariet har upprättat den (användaren 2026-10-10).
        fakta = {"riktning": "UPPRATTAD", "beskrivning": rubrik, "datum": datum, "avsandare": "", "mottagare": "",
                 "upprattad_av": user["namn"]}
        if klockslag_norm:
            fakta["klockslag"] = klockslag_norm
        if process_kod:
            fakta["process_kod"] = process_kod
        logg(conn, "ANVANDARE", "UPDATE", "handling", hid,
             efter=json.dumps(fakta, ensure_ascii=False),
             orsak="Tjänsteanteckning", aktor_id=str(user["id"]))
    if arende_id:
        handling_koppla(conn, hid, int(arende_id), aktor=("ANVANDARE", str(user["id"])))
    return hid



def batch(conn, ids):
    """Handlingarna som just registrerades, för sidan: namn, filtyp, textstatus och ärende."""
    ut = []
    for hid in ids:
        r = conn.execute("SELECT h.id, h.riktning, h.beskrivning, h.arende_id, a.arende_nr, f.ursprungsnamn, f.mime, f.storlek, "
                         "h.process_kod, h.granskad_av, h.gallrad_at, h.ai_sakerhet, h.ai_sakerhet_skal "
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


