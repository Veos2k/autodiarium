"""Utlämning med länk.

Personen får en egen länk till en sida där hen hämtar beslutet och handlingarna. Länken går att använda
högst några gånger och bara en tid. Varje hämtning loggas, så registratorn vet när personen har fått dem.

Svaret registreras som en upprättad handling i ärendet. I diariets kopia står inte länken, eftersom kopian
är en allmän handling som någon annan kan begära ut.
"""
import hashlib
import io
import json
import re
import os
import secrets
import zipfile
from datetime import datetime, timedelta

from . import leverans
from .db import logg
from .service import (utgangen, arende_avsluta, avgift_rad, begaran_kalla_sekretess, fts_uppdatera, get_avgift,
                      pdf_fran_markdown, plus_ar, rakna_avgifts_sidor, rakna_sidor, stockholm_now, _epost_adress)

GILTIG_DAGAR = 30
MAX_ANTAL = (1, 2, 3)
LANK_HAR = "[länken läggs automatiskt in här]"
LANK_HAR_FORUT = "[länken läggs in här]"  # äldre utkast
DOLD_LANK = "[personlig länk – visas inte i diariet]"
ANTAL_TEXT = {1: "en gång", 2: "två gånger", 3: "tre gånger"}


def _sakert_namn(namn):
    """Filnamn utan kataloger och konstiga tecken, så att zip-filen inte kan packas upp utanför sin mapp."""
    namn = os.path.basename(str(namn).replace("\\", "/")).strip().lstrip(".")
    return "".join(c for c in namn if c.isalnum() or c in " ._-()åäöÅÄÖ")[:120] or "fil"


def _unikt_namn(namn, upptagna):
    bas, punkt, slut = namn.rpartition(".")
    if not punkt:
        bas, slut = namn, ""
    kandidat, n = namn, 2
    while kandidat in upptagna:
        kandidat = f"{bas}-{n}{punkt}{slut}"
        n += 1
    upptagna.add(kandidat)
    return kandidat


def _neutralt_namn(f, fid):
    """Filens namn i zip-filen: diarienumret och filtypen. Namnet som filen laddades upp med kan ha en elevs namn
    ("Anmalan_<namn>_7B.pdf"), och det maskas inte (T13, användaren 2026-11-14). Det öppna diariet gör likadant."""
    from .service import diarienummer
    slut = os.path.splitext(str(f["ursprungsnamn"] or ""))[1].lower()
    slut = slut if re.fullmatch(r"\.[a-z0-9]{1,8}", slut) else ""
    nr = diarienummer(f["lopnr"], f["arende_nr"]) if f["lopnr"] else f"handling-{f['handling_id'] or fid}"
    return _sakert_namn(f"{nr}{slut}")


def _mottagare(b):
    """Mottagaren i diariet: personens namn, aldrig adressen. Adressen står på begäran; i diariet kan den gå ut i ett
    utdrag, och en anonym persons e-post pekar ofta ut hen (T17, användaren 2026-11-14)."""
    return (b.get("sokande") or "").strip() or "Den som begärde"


def _beslut_filer(conn, beslut):
    """Deduplicerad lista [(filnamn, sha256, mime)] för beslutets leveranspaket."""
    fil_ids = json.loads(beslut["omfattning"] or "{}").get("fil_ids", [])
    if beslut["typ"] == "AVSLAG":
        fil_ids = []  # avslag: bara beslutet, aldrig handlingarna (också för beslut som sparades med filer)
    sedda, namn_, ut = set(), set(), []
    for fid in fil_ids:
        f = conn.execute("SELECT f.sha256, f.mime, f.ursprungsnamn, f.handling_id, h.lopnr, a.arende_nr FROM fil f "
                         "LEFT JOIN handling h ON h.id = f.handling_id LEFT JOIN arende a ON a.id = h.arende_id "
                         "WHERE f.id = ?", (fid,)).fetchone()
        if not f or f["sha256"] in sedda:
            continue
        sedda.add(f["sha256"])
        namn = _unikt_namn(_neutralt_namn(f, fid), namn_)
        ut.append((namn, f["sha256"], f["mime"] or ""))
    if beslut["dokument_fil_id"]:
        bf = conn.execute("SELECT sha256, mime FROM fil WHERE id = ?", (beslut["dokument_fil_id"],)).fetchone()
        if bf:
            ut.append(("beslut.pdf", bf["sha256"], bf["mime"] or "application/pdf"))
    return ut


def _paket_filer(conn, store, beslut):
    """Läser [(filnamn, bytes, mime)] för beslutets filer."""
    ut = []
    for namn, sha, mime in _beslut_filer(conn, beslut):
        try:
            ut.append((namn, store.read(sha), mime))
        except FileNotFoundError:
            pass
    return ut


def _ar_en_pdf(conn, beslut):
    """Sant när leveransen består av exakt en PDF-fil (som hämtas direkt i stället för zip)."""
    filer = _beslut_filer(conn, beslut)
    if len(filer) != 1:
        return False
    namn, _, mime = filer[0]
    return mime == "application/pdf" or namn.lower().endswith(".pdf")


def paket_zip(conn, store, beslut):
    """Beslutet och de handlingar som lämnas ut (maskade där beslutet säger det), som en zip-fil."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for namn, data, _mime in _paket_filer(conn, store, beslut):
            zf.writestr(namn, data)
    return buf.getvalue()


def bas_url(request_bas=""):
    """Adressen som personen når servern på utifrån. Inställningen eller miljövariabeln DIARIUM_PUBLIK_URL,
    annars adressen i anropet."""
    from . import epost
    return (epost.publik_url() or request_bas or "").rstrip("/")


def lank_url(bas, token):
    return f"{bas}/hamta/{token}"


def kod_hash(token):
    """Databasen sparar bara sha256 av länkens kod, så en kopia av databasen ger inga länkar som fungerar
    (säkerhetsgranskningen pass 03, punkt 95). Länken visas därför bara när den görs."""
    return hashlib.sha256(token.encode()).hexdigest()


def mejlas(b):
    """Skickar diariet svaret med e-post? Personen vill ha e-post och har en adress, och e-posten är inställd. Annars sparas
    svaret och man skickar det själv: då säger knappen inte "Skicka" (G36 i genomgången 2026-12-05)."""
    from . import epost
    b = dict(b)
    return bool(b.get("onskad_form") == "EPOST" and _epost_adress(b.get("sokande_kontakt") or "") and epost.installd())


def senaste_beslut(conn, begaran_id):
    b = conn.execute("SELECT arende_id FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        return None
    return conn.execute("SELECT * FROM beslut WHERE arende_id = ? ORDER BY id DESC LIMIT 1", (b["arende_id"],)).fetchone()


def med_lank(b, beslut):
    """Skickas svaret med länk? Ja, utom när personen läser eller hämtar handlingarna eller får dem med rekommenderat
    brev. Ett avslag skickas alltid med länk, utom med rekommenderat brev."""
    form = b.get("onskad_form") or "PA_STALLET"
    if form == "REKOMMENDERAT":
        return False
    if beslut and beslut["typ"] == "AVSLAG":
        return True
    return form not in ("PA_STALLET", "HAMTAS")


def avgift_nu(conn, b, beslut):
    """Avgiften i svaret. Beslutet fastställde en avgift med inställningarna då. Har avgiften sänkts sedan dess (eller
    fastställts efter beslutet) gäller den nya, lägre: personen betalar aldrig mer än det som gäller när svaret skickas.
    En höjning efter beslutet gäller inte (användaren 2026-10-09: avgiften ändrades till 0 men svaret sa 5 kr)."""
    avg = b.get("avgift_kr")
    if not beslut or b.get("onskad_form") not in ("EPOST", "PAPPER", "REKOMMENDERAT", "HAMTAS"):
        return avg
    from .store import get_store
    fil_ids = json.loads(beslut["omfattning"] or "{}").get("fil_ids", [])
    if beslut["typ"] == "AVSLAG":
        fil_ids = []
    nu = get_avgift(conn, rakna_avgifts_sidor(conn, get_store(), fil_ids, b.get("onskad_form")))
    if avg is None:
        return nu
    return min(avg, nu or 0.0)


def amne_med_ref(titel, arende_nr):
    """Ämnesrad för utgående mejl om en begäran: inkluderar [Begäran YYYY-NNNN] för trådning (P2-EXT-04)."""
    nr = (arende_nr or "").strip()
    bas = (titel or "Svar på din begäran").strip()
    if not nr:
        return bas
    tag = f"[Begäran {nr}]"
    return bas if tag in bas else f"{bas} {tag}"



def _registerutdrag_leverans(b, beslut, steg, valda):
    """G25/rita-B7 (genomgången 2026-12-05): svaret på ett registerutdrag hade TF-texten ("handlingarna du begärde",
    "du behöver inte visa legitimation"). Samma sätt att lämna ut som i svar_utkast, med ord för artikel 15."""
    lank = (f"Länken fungerar {{{{antal_ganger}}}} och gäller till och med {{{{giltig_till}}}}.")
    plats = "Plats: {{plats}}\nTider: {{tider}}\n\nTa med giltig legitimation. Uppgifterna gäller dig, så vi kontrollerar vem du är."
    avslag = bool(beslut) and beslut["typ"] == "AVSLAG"
    if b.get("onskad_form") == "REKOMMENDERAT":
        lev = ("Registerutdraget skickas till dig med rekommenderat brev med mottagningsbevis. Du kvitterar brevet när "
               "det kommer. Har du inte fått det inom några dagar, kontakta oss.")
    elif steg == "LEGITIMATION" or b.get("onskad_form") in ("HAMTAS", "PA_STALLET"):
        lev = "Du kan hämta registerutdraget hos oss, eller läsa det på plats.\n\n" + plats
    elif avslag:
        lev = ("Du kan hämta beslutet här:\n{{lank}}\n\nBeslutet talar om varför du inte får ta del av uppgifterna och "
               "hur du överklagar. " + lank + " Spara beslutet när du har hämtat det.")
    elif b.get("onskad_form") == "PAPPER":
        lev = ("Här är registerutdraget och kopiorna. Vill du också ha dem digitalt? Skriv in den här adressen i "
               "webbläsaren:\n{{lank}}\n\n" + lank)
    else:
        lev = "Du kan hämta registerutdraget och kopiorna här:\n{{lank}}\n\n" + lank + " Spara filerna när du har hämtat dem."
    namn = ", ".join(v.get("beskrivning") or f"handling {v['id']}" for v in valda)
    return {"{{leverans}}": lev,
            "{{handlingar}}": f"Handlingar med uppgifter om dig: {namn}" if namn and not avslag else ""}

def svar_utkast(conn, b, beslut, valda):
    """Titel och text till svaret. Länken står som LANK_HAR tills svaret skickas."""
    from .ui import svarsmall
    avg = avgift_nu(conn, b, beslut)
    giltig = (stockholm_now() + timedelta(days=GILTIG_DAGAR)).strftime("%Y-%m-%d")
    om = json.loads(beslut["omfattning"] or "{}") if beslut else {}
    mask_delar = []
    if beslut and beslut["typ"] == "DELVIS_AVSLAG":
        mask_delar.append(
            "Vissa uppgifter är maskade. Beslutet med skälen och hur du överklagar finns "
            + ("med i brevet." if b.get("onskad_form") == "PAPPER" else
               "bland filerna." if med_lank(b, beslut) else "bland handlingarna.")
        )
    if (om.get("forbehall") or "").strip():
        mask_delar.append(
            "Handlingarna lämnas ut med förbehåll (10 kap. 14 § offentlighets- och sekretesslagen). "
            "Förbehållet innebär tystnadsplikt för dig, och brott mot förbehållet kan medföra ansvar enligt "
            "20 kap. 3 § brottsbalken. Hela förbehållet och hur du överklagar står i beslutet."
        )
    extra = {
        "{{handlingar}}": ", ".join(v.get("beskrivning") or f"handling {v['id']}" for v in valda) or "–",
        "{{maskningsinfo}}": "\n\n".join(mask_delar),
        "{{avgift}}": avgift_rad(conn, avg, b.get("arende_nr")),
        "{{lank}}": LANK_HAR,
        "{{antal_ganger}}": ANTAL_TEXT[3],
        "{{giltig_till}}": giltig,
    }
    steg = leverans.leveranssteg(b.get("onskad_form"), leverans.beslut_ar_kanslig(conn, b["id"], beslut))
    if b.get("onskad_form") == "REKOMMENDERAT":
        mall, titel = "svar_rekommenderat", "Beslutet och handlingarna skickas med rekommenderat brev"
    elif steg == "LEGITIMATION":
        mall, titel = "svar_hamtas", "Du kan hämta det du begärde hos oss"
    elif beslut and beslut["typ"] == "AVSLAG":
        mall, titel = "svar_beslut_lank", "Beslut om din begäran"
    elif b.get("onskad_form") == "PAPPER":  # kopiorna i brevet, länken som extra (granskningen 2026-11-12)
        mall, titel = "svar_papper", "Här är handlingarna du begärde"
    elif med_lank(b, beslut):
        mall, titel = "svar_lank", "Här är handlingarna du begärde"
    elif b.get("onskad_form") == "HAMTAS":  # offentligt: kopior att hämta, ingen legitimation
        mall, titel = "svar_hamta_kopior", "Du kan hämta kopiorna hos oss"
    else:
        mall, titel = "svar_las_pa_stallet", "Du kan läsa det du begärde hos oss"
    if b.get("arende_typ") == "BEGARAN_GDPR":
        mall, titel = "svar_registerutdrag", "Ditt registerutdrag"
        extra.update(_registerutdrag_leverans(b, beslut, steg, valda))
    text = svarsmall(conn, mall, b.get("arende_nr"), b, extra)
    text = re.sub(r"\n{3,}", "\n\n", text)  # tom rad där en uppgift inte behövs
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    # Rubriken i mallen blir ämnesraden med [Begäran YYYY-NNNN] för svarstrådning (P2-EXT-04). Brödtexten är resten.
    forsta, _, rest = text.partition("\n")
    amne = amne_med_ref(forsta.strip() or titel, b.get("arende_nr"))
    ref = (b.get("extern_ref") or "").strip()
    if ref and ref not in amne:
        amne = f"{amne} (er ref {ref})"
    return {"titel": titel, "amne": amne, "text": rest.strip()}


def skapa_lank(conn, begaran_id, beslut_id, user_id, max_antal=3):
    """Ny länk. Gamla länkar till samma begäran slutar gälla. Ingen commit."""
    if max_antal not in MAX_ANTAL:
        raise ValueError("Välj hur många gånger länken ska fungera: 1, 2 eller 3.")
    nu = stockholm_now()
    token = secrets.token_urlsafe(32)
    conn.execute("UPDATE utlamning_lank SET aterkallad_at = ? WHERE begaran_id = ? AND aterkallad_at IS NULL",
                 (nu.isoformat(), begaran_id))
    conn.execute("""INSERT INTO utlamning_lank (begaran_id, beslut_id, token, max_antal, skapad_at, skapad_av, giltig_till)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""",
                 (begaran_id, beslut_id, kod_hash(token), max_antal, nu.isoformat(), str(user_id),
                  (nu + timedelta(days=GILTIG_DAGAR)).isoformat()))
    lid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    logg(conn, "ANVANDARE", "CREATE", "utlamning_lank", lid, aktor_id=str(user_id),
         efter=json.dumps({"begaran_id": begaran_id, "beslut_id": beslut_id, "max_antal": max_antal}))
    return token


def lank_hinder(conn, begaran_id, beslut=None):
    """Varför en länk inte får göras eller användas: en text, eller None när länk går bra. Sekretessbelagda uppgifter
    får aldrig lämnas ut med länk, och personen får bara länk när svaret skickas med länk (inte rekommenderat brev,
    hämtas eller läsa på plats). Bedömningen görs på nytt varje gång, så en länk spärras om begäran har blivit känslig."""
    b = conn.execute("SELECT * FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        return "Begäran finns inte."
    beslut = beslut or senaste_beslut(conn, begaran_id)
    kanslig = leverans.beslut_ar_kanslig(conn, begaran_id, beslut)
    if kanslig:
        return leverans.forklaring(kanslig)
    if not med_lank(dict(b), beslut):
        return ("Personen ska få svaret med rekommenderat brev, hämta det eller läsa på plats. "
                "Då görs ingen länk.")
    return None


def _status(r, nu=None):
    nu = nu or stockholm_now()
    if r["aterkallad_at"]:
        return "ATERKALLAD"
    if r["antal"] >= r["max_antal"]:
        return "SLUT"
    if utgangen(r["giltig_till"], nu):
        return "UTGANGEN"
    return "GILTIG"


def lank_info(conn, token):
    """Länken med status (GILTIG, SLUT, UTGANGEN, ATERKALLAD), eller None."""
    if not token or len(token) > 100:
        return None
    r = conn.execute("""SELECT l.*, a.arende_nr, bs.typ AS beslut_typ FROM utlamning_lank l
                        JOIN begaran b ON b.id = l.begaran_id LEFT JOIN arende a ON a.id = b.arende_id
                        JOIN beslut bs ON bs.id = l.beslut_id WHERE l.token = ?""", (kod_hash(token),)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["status"] = _status(r)
    beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (r["beslut_id"],)).fetchone()
    if d["status"] == "GILTIG" and lank_hinder(conn, r["begaran_id"], beslut):
        d["status"] = "SPARRAD"  # begäran har blivit känslig efter att länken gjordes
    d["kvar"] = max(0, r["max_antal"] - r["antal"])
    d["ar_pdf"] = bool(beslut and _ar_en_pdf(conn, beslut))
    return d


def hamta(conn, store, token):
    """Personen hämtar. Räknar och loggar hämtningen. LookupError om länken inte går att använda."""
    info = lank_info(conn, token)
    if not info or info["status"] != "GILTIG":
        raise LookupError(info["status"] if info else "OKAND")
    nu = stockholm_now()
    with conn:
        cur = conn.execute("""UPDATE utlamning_lank SET antal = antal + 1, senast_hamtad_at = ?
                              WHERE id = ? AND antal < max_antal AND aterkallad_at IS NULL""", (nu.isoformat(), info["id"]))
        if cur.rowcount != 1:
            raise LookupError("SLUT")
        antal = info["antal"] + 1
        logg(conn, "EXTERN", "HAMTNING", "utlamning_lank", info["id"], kanal="lank",
             efter=json.dumps({"begaran_id": info["begaran_id"], "antal": antal, "max_antal": info["max_antal"]}))
        b = conn.execute("SELECT kalla_handling_id FROM begaran WHERE id = ?", (info["begaran_id"],)).fetchone()
        skapare = int(info["skapad_av"]) if (info["skapad_av"] or "").isdecimal() else None
        text = (f"Personen har hämtat handlingarna i {info['arende_nr'] or 'begäran'} "
                f"({antal} av {info['max_antal']} {'gång' if info['max_antal'] == 1 else 'gånger'}).")
        if skapare:  # den som skickade länken
            conn.execute("INSERT INTO notis (ts, roll, anvandare_id, handling_id, skal, lank) VALUES (?, '', ?, ?, ?, ?)",
                         (nu.isoformat(), skapare, b["kalla_handling_id"], text, f"/begaran/{info['begaran_id']}"))
        else:
            conn.execute("INSERT INTO notis (ts, roll, handling_id, skal, lank) VALUES (?, 'ADMIN', ?, ?, ?)",
                         (nu.isoformat(), b["kalla_handling_id"], text, f"/begaran/{info['begaran_id']}"))
    beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (info["beslut_id"],)).fetchone()
    filer = _paket_filer(conn, store, beslut)
    if len(filer) == 1 and (filer[0][2] == "application/pdf" or filer[0][0].lower().endswith(".pdf")):
        pdf_namn = (f"beslut-{info['arende_nr'] or info['begaran_id']}.pdf"
                    if filer[0][0] == "beslut.pdf" else filer[0][0])
        return filer[0][1], pdf_namn, "application/pdf"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for namn, data, _mime in filer:
            zf.writestr(namn, data)
    namn = f"handlingar-{info['arende_nr'] or info['begaran_id']}.zip"
    return buf.getvalue(), namn, "application/zip"


def lankar(conn, begaran_id):
    """Länkarna till en begäran, nyast först, för begärans sida."""
    ut = []
    for r in conn.execute("SELECT * FROM utlamning_lank WHERE begaran_id = ? ORDER BY id DESC", (begaran_id,)):
        d = dict(r)
        d["status"] = _status(r)
        if d["status"] == "GILTIG" and lank_hinder(conn, begaran_id):
            d["status"] = "SPARRAD"
        ut.append(d)
    return ut


def aterkalla(conn, begaran_id, user_id):
    with conn:
        n = conn.execute("UPDATE utlamning_lank SET aterkallad_at = ? WHERE begaran_id = ? AND aterkallad_at IS NULL",
                         (stockholm_now().isoformat(), begaran_id)).rowcount
        if n:
            logg(conn, "ANVANDARE", "UPDATE", "utlamning_lank", None, aktor_id=str(user_id),
                 efter=json.dumps({"begaran_id": begaran_id, "aterkallad": n}))
    return n


def _fyll_lank(text, url, max_antal, giltig):
    if LANK_HAR in text or LANK_HAR_FORUT in text:
        text = text.replace(LANK_HAR, url).replace(LANK_HAR_FORUT, url)
    elif url not in text:
        text = text.rstrip() + f"\n\nHämta här: {url}"
    return text.replace(f"fungerar {ANTAL_TEXT[3]}", f"fungerar {ANTAL_TEXT[max_antal]}").replace(
        "{{giltig_till}}", giltig)


def kan_skicka_svar(b):
    """Svaret kan skickas när beslutet är fattat, eller när svaret är sparat utan beslut:
    vägen "inget finns" (användaren 2026-10-20). b har fälten status och svar_utkast."""
    if b["status"] == "BESLUTAD":
        return True
    return b["status"] == "NY" and bool((b["svar_utkast"] or "").strip())


def skicka(conn, store, begaran_id, user, text, bas, max_antal=3, hall_oppet=False, epost=None):
    """Skicka svaret i ett steg.

    1. Skapa länken (om svaret har länk).
    2. Registrera svaret som upprättad handling i ärendet. Diariets kopia har inte länken.
    3. Skicka e-post om personen vill ha e-post och e-post är inställd.
    4. Markera begäran som expedierad.
    5. Avsluta ärendet, om ingen annan begäran i det är öppen och hall_oppet är falskt.

    epost: funktion (till, amne, text) som skickar. None betyder epost.skicka med avsändaren "Svar på begäran".
    Svar: dict med lank, epost_skickad, handling_id, arende_avslutat.
    """
    from . import epost as epost_mod
    if epost is None:
        from functools import partial
        epost = partial(epost_mod.skicka, avsandare="Svar på begäran")
    from .service import utan_sokord
    # Inga sökord i svaret till personen (användaren 2026-11-14): de är ofta en elevs namn.
    text = utan_sokord((text or "").strip())
    if not text:
        raise ValueError("Skriv svaret till personen.")
    if len(text) > 20000:
        raise ValueError("Svaret är för långt.")
    b = conn.execute("""SELECT b.*, a.arende_nr, a.status AS arende_status, a.typ AS arende_typ FROM begaran b
                        LEFT JOIN arende a ON a.id = b.arende_id WHERE b.id = ?""", (begaran_id,)).fetchone()
    if not b:
        raise LookupError("Begäran finns inte.")
    if not kan_skicka_svar(b):
        raise ValueError("Begäran kan skickas först när beslutet är fattat.")
    beslut = senaste_beslut(conn, begaran_id)
    # Ingen andra kontroll: den som letade skickar själv (beslut av användaren 2026-11-12, regel M1).
    # Regel M7 (alternativ B): den som får besluta svarar på en begäran enligt TF med ett beslut, inte utan.
    if not beslut and user.get("kan_besluta") and conn.execute(
            "SELECT 1 FROM arende WHERE id = ? AND typ = 'BEGARAN_TF'", (b["arende_id"],)).fetchone():
        raise ValueError("Du får besluta. Svaret blir ett beslut om avslag: klicka Fatta beslut och skicka.")
    b = dict(b)
    leverans.kontrollera_fullmakt(conn, begaran_id)
    kanslig = leverans.beslut_ar_kanslig(conn, begaran_id, beslut)
    leverans.kontrollera_form(b.get("onskad_form"), kanslig)  # sekretess: inte e-post eller länk
    # Rekommenderat brev och legitimationskontroll: svaret sparas nu, och begäran blir klar först när leveransen
    # är registrerad (leverans.rekommenderat_skickat, leverans.legitimation_kontrollerad).
    forbered = leverans.leveranssteg(b.get("onskad_form"), kanslig) is not None
    if forbered and b.get("svar_handling_id"):
        raise ValueError("Svaret är redan sparat. Registrera leveransen under Nästa steg.")
    nu = stockholm_now()
    user_id = str(user["id"])
    url = None
    giltig = (nu + timedelta(days=GILTIG_DAGAR)).strftime("%Y-%m-%d")
    if beslut and med_lank(b, beslut):  # ingen länk utan beslut: svaret har inga handlingar
        token = skapa_lank(conn, begaran_id, beslut["id"], user["id"], max_antal)
        url = lank_url(bas, token)
        text = _fyll_lank(text, url, max_antal, giltig)
    diariet = text.replace(url, DOLD_LANK) if url else text
    rubrik, _, _ = diariet.partition("\n")
    till = _epost_adress(b.get("sokande_kontakt") or "")
    amne = amne_med_ref("Svar på din begäran", b.get("arende_nr"))
    ska_mejla = mejlas(b)
    try:
        # Svaret som handling i ärendet.
        pdf = pdf_fran_markdown(f"# {amne}\n\n{diariet}")
        sha = store.write(pdf)
        # En begäran om registerutdrag heter det i diariet också (användaren 2026-11-14: svaret på en GDPR-begäran
        # hette "Svar på begäran om allmän handling" och var svårt att känna igen).
        beskrivning = ("Svar på begäran om registerutdrag" if b["arende_typ"] == "BEGARAN_GDPR"
                       else "Svar på begäran om allmän handling") + (" – med länk till handlingarna" if url else "")
        kalla_lagrum, kalla_falt = begaran_kalla_sekretess(conn, b.get("kalla_handling_id"))
        conn.execute("""INSERT INTO handling (riktning, allman_status, upprattad_at, beskrivning, arende_id, process_kod,
                            bevaras_till, mottagare, kanal, sekretess_lagrum, sekretess_falt, granskad_av, granskad_at)
                        VALUES ('UPPRATTAD', 'ALLMAN', ?, ?, ?, '9.9', ?, ?, ?, ?, ?, ?, ?)""",
                     (nu.isoformat(), beskrivning, b["arende_id"], plus_ar(nu, 7).strftime("%Y-%m-%d"),
                      _mottagare(b),
                      "MEJL" if b.get("onskad_form") == "EPOST" else ("BREV" if b.get("onskad_form") in ("PAPPER", "REKOMMENDERAT") else "EGEN"),
                      kalla_lagrum, kalla_falt,
                      user.get("namn") or user_id, nu.isoformat()))  # namnet, inte numret (X21)
        hid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("""INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at)
                        VALUES (?, ?, 'application/pdf', ?, 'svar.pdf', 'ORIGINAL', ?, ?)""",
                     (hid, sha, len(pdf), diariet, nu.isoformat()))
        fts_uppdatera(conn, hid, beskrivning)
        logg(conn, "ANVANDARE", "CREATE", "handling", hid, aktor_id=user_id,
             efter=json.dumps({"svar_pa_begaran": begaran_id, "med_lank": bool(url)}))
        if forbered:
            conn.execute("UPDATE begaran SET svar_handling_id = ? WHERE id = ?", (hid, begaran_id))
            logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=user_id,
                 efter=json.dumps({"svar_handling_id": hid, "status": "BESLUTAD"}))
        else:
            conn.execute("UPDATE begaran SET status = 'EXPEDIERAD', expedierad_at = ?, svar_handling_id = ? WHERE id = ?",
                         (nu.isoformat(), hid, begaran_id))
            logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=user_id,
                 efter=json.dumps({"status": "EXPEDIERAD", "svar_handling_id": hid}))
        avg = avgift_nu(conn, b, beslut)
        if avg != b.get("avgift_kr"):
            # Avgiften sänktes efter beslutet: den lägre gäller, och det loggas (användaren 2026-10-09).
            conn.execute("UPDATE begaran SET avgift_kr = ? WHERE id = ?", (avg, begaran_id))
            logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=user_id,
                 orsak="Avgiften ändrades efter beslutet. Den lägre avgiften gäller.",
                 fore=json.dumps({"avgift_kr": b.get("avgift_kr")}), efter=json.dumps({"avgift_kr": avg}))
        epost_skickad = False
        if ska_mejla:
            epost(till, amne, text)  # fel här: inget sparas, registratorn ser felet och kan försöka igen
            epost_skickad = True
            conn.execute("UPDATE begaran SET svar_epost_at = ? WHERE id = ?", (nu.isoformat(), begaran_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    avslutat = False
    if not forbered and not hall_oppet and b["arende_id"] and b["arende_status"] != "AVSLUTAD" and not conn.execute(
            "SELECT 1 FROM begaran WHERE arende_id = ? AND status NOT IN ('EXPEDIERAD', 'MAKULERAD')", (b["arende_id"],)).fetchone():
        arende_avsluta(conn, b["arende_id"], ("Svaret skickades." if epost_skickad else "Svaret är sparat i ärendet.")
                       + " Ärendet avslutades automatiskt.",
                       aktor=("ANVANDARE", user_id))
        avslutat = True
    return {"lank": url, "epost_skickad": epost_skickad, "handling_id": hid, "arende_avslutat": avslutat,
            "forberett": forbered}


def svar_att_skicka_sjalv(conn, begaran_id):
    """Svaret att skicka själv, när det inte gick iväg med e-post. None om det inte behövs. behover_lank: texten har
    platsen för länken. Länken går inte att visa igen, så sidan gör en ny när svaret ska skickas."""
    b = conn.execute("SELECT svar_handling_id, svar_epost_at, sokande_kontakt, onskad_form FROM begaran WHERE id = ?",
                     (begaran_id,)).fetchone()
    if not b or not b["svar_handling_id"] or b["svar_epost_at"]:
        return None
    f = conn.execute("SELECT extraherad_text FROM fil WHERE handling_id = ? ORDER BY id LIMIT 1",
                     (b["svar_handling_id"],)).fetchone()
    if not f:
        return None
    # Ett svar som sparades innan sökorden togs bort kan ha dem: de visas inte i texten att skicka (2026-11-14).
    # Handlingen i diariet ändras inte.
    from .service import utan_sokord
    text = utan_sokord(f["extraherad_text"] or "")
    lank = next((x for x in lankar(conn, begaran_id) if x["status"] == "GILTIG"), None)
    if DOLD_LANK in text and not lank:
        return None
    return {"text": text, "behover_lank": DOLD_LANK in text, "max_antal": lank["max_antal"] if lank else 3,
            "till": _epost_adress(b["sokande_kontakt"] or ""),
            "papper": b["onskad_form"] in ("PAPPER", "REKOMMENDERAT")}


def skicka_rattelse(conn, store, begaran_id, user, text, ny_avgift=None, epost=None):
    """Rättelse eller tillägg till ett svar som redan är skickat (användaren 2026-10-09: svaret sa 5 kr fast avgiften
    var 0). Svaret i diariet ändras aldrig: det är en allmän handling. Rättelsen blir en ny upprättad handling i
    ärendet och skickas med e-post när personen ville ha svaret så. ny_avgift: en lägre avgift som gäller från nu.
    Svar: dict med handling_id och epost_skickad."""
    from . import epost as epost_mod
    if epost is None:
        from functools import partial
        epost = partial(epost_mod.skicka, avsandare="Rättelse av svar")
    text = (text or "").strip()
    if not text:
        raise ValueError("Skriv rättelsen till personen.")
    if RATTELSE_PLATS in text:
        raise ValueError("Skriv vad som var fel och vad som gäller nu, i stället för texten inom hakparentes.")
    if len(text) > 20000:
        raise ValueError("Rättelsen är för lång.")
    b = conn.execute("""SELECT b.*, a.arende_nr FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id
                        WHERE b.id = ?""", (begaran_id,)).fetchone()
    if not b:
        raise LookupError("Begäran finns inte.")
    b = dict(b)
    if not b.get("svar_handling_id"):
        raise ValueError("Svaret är inte skickat än. Ändra texten i svaret i stället.")
    if ny_avgift is not None and (b.get("avgift_kr") is None or ny_avgift < 0 or ny_avgift >= b["avgift_kr"]):
        raise ValueError("Avgiften kan bara sänkas i en rättelse.")
    nu = stockholm_now()
    user_id = str(user["id"])
    till = _epost_adress(b.get("sokande_kontakt") or "")
    amne = "Rättelse till svaret på din begäran" + (f" ({b['arende_nr']})" if b["arende_nr"] else "")
    ska_mejla = mejlas(b)
    try:
        pdf = pdf_fran_markdown(f"# {amne}\n\n{text}")
        sha = store.write(pdf)
        beskrivning = "Rättelse till svaret på begäran om allmän handling"
        kalla_lagrum, kalla_falt = begaran_kalla_sekretess(conn, b.get("kalla_handling_id"))
        conn.execute("""INSERT INTO handling (riktning, allman_status, upprattad_at, beskrivning, arende_id, process_kod,
                            bevaras_till, mottagare, kanal, sekretess_lagrum, sekretess_falt, granskad_av, granskad_at)
                        VALUES ('UPPRATTAD', 'ALLMAN', ?, ?, ?, '9.9', ?, ?, ?, ?, ?, ?, ?)""",
                     (nu.isoformat(), beskrivning, b["arende_id"], plus_ar(nu, 7).strftime("%Y-%m-%d"),
                      _mottagare(b), "MEJL" if ska_mejla else "EGEN",
                      kalla_lagrum, kalla_falt,
                      user.get("namn") or user_id, nu.isoformat()))  # namnet, inte numret (X21)
        hid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("""INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at)
                        VALUES (?, ?, 'application/pdf', ?, 'rattelse.pdf', 'ORIGINAL', ?, ?)""",
                     (hid, sha, len(pdf), text, nu.isoformat()))
        fts_uppdatera(conn, hid, beskrivning)
        logg(conn, "ANVANDARE", "CREATE", "handling", hid, aktor_id=user_id,
             efter=json.dumps({"rattelse_av_svar": b["svar_handling_id"], "begaran": begaran_id}))
        if ny_avgift is not None:
            conn.execute("UPDATE begaran SET avgift_kr = ? WHERE id = ?", (ny_avgift, begaran_id))
            logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=user_id,
                 orsak="Avgiften sänktes i en rättelse till svaret.",
                 fore=json.dumps({"avgift_kr": b["avgift_kr"]}), efter=json.dumps({"avgift_kr": ny_avgift}))
        epost_skickad = False
        if ska_mejla:
            epost(till, amne, text)
            epost_skickad = True
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"handling_id": hid, "epost_skickad": epost_skickad, "till": till}


def rattelse_forslag(conn, b, beslut):
    """Förslag till rättelse när svaret angav en högre avgift än den som gäller nu. None annars.
    Svar: dict med text och ny_avgift."""
    if not b.get("svar_handling_id") or not b.get("avgift_kr"):
        return None
    if b.get("onskad_form") == "PA_STALLET":  # svaret om att läsa på plats nämner ingen avgift (X22, junioren)
        return None
    nu = avgift_nu(conn, {**b, "avgift_kr": None}, beslut)
    nu = 0.0 if nu is None else nu
    if nu >= b["avgift_kr"]:
        return None
    gammal = f"{b['avgift_kr']:.2f}".replace(".", ",")
    ny = f"{nu:.2f}".replace(".", ",")
    namn = (b.get("sokande") or "").strip()
    text = (f"Hej{' ' + namn if namn else ''},\n\nI vårt svar på din begäran{' (' + b['arende_nr'] + ')' if b.get('arende_nr') else ''} stod att "
            f"avgiften är {gammal} kr. Det var fel. " +
            ("Ingen avgift tas ut. Du behöver inte betala något." if not nu else
             f"Avgiften är {ny} kr.") +
            " Har du redan betalat får du tillbaka det du betalat för mycket.\n\nVi ber om ursäkt för felet.")
    from .chatt import kontaktperson
    text += f"\n\nFrågor? Kontakta {kontaktperson(conn)}."
    return {"text": text, "ny_avgift": nu}


RATTELSE_PLATS = "[Skriv vad som var fel och vad som gäller nu.]"


def rattelse_ram(conn, b):
    """Rättelsen när ingen avgift ska rättas: hälsning, ärendet och kontakten. Personen skriver det som var fel
    i hakparentesen (granskningen av utgående texter 2026-11-12: förut var rutan tom, och rättelsen saknade både
    hälsning och ärendenummer)."""
    from .chatt import kontaktperson
    namn = (b.get("sokande") or "").strip()
    nr = f" i ärende {b['arende_nr']}" if b.get("arende_nr") else ""
    return (f"Hej{' ' + namn if namn else ''},\n\nVi rättar vårt svar på din begäran{nr}.\n\n{RATTELSE_PLATS}\n\n"
            f"Vi ber om ursäkt för felet.\n\nFrågor? Kontakta {kontaktperson(conn)}.")


FORLANG_DAGAR = (7, 14, 30)
FLER_HAMTNINGAR = (1, 2, 3)
MAX_TOTALT = 10  # så många hämtningar som mest, också efter förlängning


def alla_lankar(conn):
    """Alla hämtlänkar, för sidan Hämtlänkar (användaren 2026-10-11): ärendet, handlingarna i paketet, hur många
    gånger länken är hämtad och hur länge den gäller. Inaktiva (slut, utgångna, stängda) står kvar, så att de kan
    aktiveras igen och för statistiken. De som fungerar står först."""
    nu = stockholm_now()
    ut = []
    for r in conn.execute("""SELECT l.*, a.arende_nr, b.sokande, bs.omfattning, bs.typ AS beslut_typ, bs.beslutsfattare
                             FROM utlamning_lank l JOIN begaran b ON b.id = l.begaran_id
                             LEFT JOIN arende a ON a.id = b.arende_id JOIN beslut bs ON bs.id = l.beslut_id
                             ORDER BY l.giltig_till"""):
        d = dict(r)
        d["status"] = _status(r, nu)
        if d["status"] == "GILTIG" and lank_hinder(conn, r["begaran_id"]):
            d["status"] = "SPARRAD"
        try:
            dagar = (datetime.fromisoformat(r["giltig_till"]) - nu).total_seconds() / 86400
        except ValueError:
            dagar = 0
        d["dagar_kvar"] = max(0, int(dagar + 0.999))
        fil_ids = [] if r["beslut_typ"] == "AVSLAG" else json.loads(r["omfattning"] or "{}").get("fil_ids", [])
        d["handlingar"] = [dict(h) for h in conn.execute(
            f"""SELECT DISTINCT h.id, h.beskrivning FROM fil f JOIN handling h ON h.id = f.handling_id
                WHERE f.id IN ({",".join("?" * len(fil_ids))}) ORDER BY h.id""", fil_ids)] if fil_ids else []
        ut.append(d)
        d["aktiv"] = d["status"] == "GILTIG"
        d["nyare"] = bool(conn.execute("SELECT 1 FROM utlamning_lank WHERE begaran_id = ? AND id > ?",
                                       (r["begaran_id"], r["id"])).fetchone())
    ut.sort(key=lambda d: (not d["aktiv"], d["giltig_till"] if d["aktiv"] else "~" + d["giltig_till"]), reverse=False)
    aktiva = [d for d in ut if d["aktiv"]]
    inaktiva = sorted([d for d in ut if not d["aktiv"]], key=lambda d: d["skapad_at"], reverse=True)
    return aktiva + inaktiva


def lank_statistik(lankar):
    """Siffror överst på sidan Hämtlänkar."""
    alla = len(lankar)
    hamtade = sum(1 for x in lankar if x["antal"])
    return {"alla": alla, "aktiva": sum(1 for x in lankar if x["aktiv"]), "hamtningar": sum(x["antal"] for x in lankar),
            "hamtade": hamtade, "andel": round(100 * hamtade / alla) if alla else 0}


def forlang(conn, lank_id, user_id, dagar=0, fler=0):
    """Förläng tiden och/eller ge fler hämtningar. En inaktiv länk (slut, utgången eller stängd) fungerar igen: personen
    hann inte eller glömde (2026-10-11). Begäran har bara en länk som fungerar: andra länkar till den stängs.
    Tiden räknas från i dag om länken redan har gått ut. Ingen commit."""
    if dagar and dagar not in FORLANG_DAGAR:
        raise ValueError("Välj 7, 14 eller 30 dagar.")
    if fler and fler not in FLER_HAMTNINGAR:
        raise ValueError("Välj 1, 2 eller 3 hämtningar till.")
    if not dagar and not fler:
        raise ValueError("Välj fler dagar eller fler hämtningar.")
    r = conn.execute("SELECT * FROM utlamning_lank WHERE id = ?", (lank_id,)).fetchone()
    if not r:
        raise LookupError("Länken finns inte.")
    hinder = lank_hinder(conn, r["begaran_id"])
    if hinder:
        raise ValueError(hinder)
    nu = stockholm_now()
    till = r["giltig_till"]
    if dagar:
        bas = max(datetime.fromisoformat(r["giltig_till"]), nu)
        till = (bas + timedelta(days=dagar)).isoformat()
    max_antal = r["max_antal"] + fler
    if fler and max_antal - r["antal"] > MAX_TOTALT:
        raise ValueError(f"Länken kan ha högst {MAX_TOTALT} hämtningar kvar.")
    if r["aterkallad_at"]:
        if not dagar and r["giltig_till"] < nu.isoformat():
            raise ValueError("Länken har gått ut. Välj fler dagar.")
        if not fler and r["antal"] >= r["max_antal"]:
            raise ValueError("Länken är använd. Välj fler hämtningar.")
    elif r["giltig_till"] < nu.isoformat() and not dagar:
        raise ValueError("Länken har gått ut. Välj fler dagar.")
    elif r["antal"] >= r["max_antal"] and not fler:
        raise ValueError("Länken är använd. Välj fler hämtningar.")
    conn.execute("UPDATE utlamning_lank SET aterkallad_at = ? WHERE begaran_id = ? AND id != ? AND aterkallad_at IS NULL",
                 (nu.isoformat(), r["begaran_id"], lank_id))
    conn.execute("UPDATE utlamning_lank SET giltig_till = ?, max_antal = ?, aterkallad_at = NULL WHERE id = ?",
                 (till, max_antal, lank_id))
    logg(conn, "ANVANDARE", "UPDATE", "utlamning_lank", lank_id, aktor_id=str(user_id),
         fore=json.dumps({"giltig_till": r["giltig_till"], "max_antal": r["max_antal"]}),
         efter=json.dumps({"giltig_till": till, "max_antal": max_antal}), orsak="Hämtlänken förlängd" if not r["aterkallad_at"] else "Hämtlänken aktiverad igen")
    return r["begaran_id"]
