"""Ombud, fullmakt och säker leverans av uppgifter som omfattas av sekretess.

Ombud (2026-10-06): personen får anlita ett ombud, men måste inte. Utan ombud frågar diariet aldrig efter vem
personen är (29 kap. 16 c § skollagen). Med ombud kontrollerar registratorn fullmakten innan något beslut fattas
eller något lämnas ut. Inget personnummer sparas, bara ombudets namn och vem ombudet företräder.

Säker leverans: lämnas uppgifter ut som omfattas av sekretess (se kanslig_utlamning) får de inte skickas med
vanlig e-post, länk eller vanligt brev. De skickas med rekommenderat brev med mottagningsbevis, hämtas personligen
mot legitimation eller läses på plats efter legitimationskontroll. Det som sparas är vem som kontrollerade och
när, aldrig legitimationens nummer. Begäran blir klar först när leveransen är registrerad.
"""
import json
import re
from datetime import date

from .db import logg
from .service import (BegaranLast, ONSKAD_FORMER, arende_avsluta, berakna_bevaras_till, diarieutdrag_i_begaran,
                      fts_uppdatera, handling_koppla, stockholm_now)

# Så här får sekretessbelagda uppgifter lämnas ut. Läsa på plats kräver legitimationskontroll när uppgifterna är sekretessbelagda.
SAKRA_FORMER = ("REKOMMENDERAT", "HAMTAS", "PA_STALLET")
# Prövningen eller beslutet bygger på vem som begär: en vårdnadshavare (12 kap. 3 § OSL) eller den det gäller
# (12 kap. 1 § OSL) får uppgifter som har sekretess mot alla andra. Då är utlämnandet alltid känsligt (beslut av
# användaren 2026-10-22), och det lämnas bara ut mot legitimation (den enskilde själv: L2, användaren 2026-11-15).
# En e-postadress styrker inte vem personen är. "12 kap. 2 §" (samtycke) och "12 kap. 10 §" räknas inte.
TILL_MOTTAGAREN = re.compile(r"(?<![\d.])12\s*kap\.?\s*[13]\s*§|(?<![\d:.])12:[13]\b|vårdnadshavar"
                             r"|den enskilde själv|sina egna uppgifter|uppgifter om sig själv", re.I)
# "Begäran är inte från vårdnadshavaren", "Det är ingen vårdnadshavare": en träff som säger att den som begär INTE är
# personen räknas inte. Bara den här snäva formen. "Sekretessen gäller inte mot vårdnadshavaren" räknas som förut.
_INTE_DEN_SOM_BEGAR = re.compile(r"\b(?:inte|ej|icke)\s+(?:är\s+|var\s+|kommer\s+|kom\s+)?(?:från\s+|av\s+)?"
                                 r"(?:en\s+|elevens\s+|barnets\s+|någon\s+)?$|\bingen\s+$", re.I)


def till_mottagaren(text):
    """Bygger texten på att den som begär är vårdnadshavaren (12 kap. 3 § OSL) eller den det gäller (12 kap. 1 §)?"""
    text = text or ""
    return any(not _INTE_DEN_SOM_BEGAR.search(text[:m.start()]) for m in TILL_MOTTAGAREN.finditer(text))


SVAR_KRAVS = ("Svara på frågan om du lämnar ut uppgifter som omfattas av sekretess. En handling med "
              "sekretessmarkering lämnas ut, och diariet kan inte se om maskningen tar bort allt som har sekretess.")
PERSONNR = re.compile(r"\b(\d{6}|\d{8})[-+ ]?\d{4}\b")
EPOST = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Bokstäver (svenska inräknade) före postnumret och en ort efter det: "Storgatan 1, 123 45 Stad", "Box 5, 12345 Stad".
POSTADRESS = re.compile(r"[A-Za-zÅÄÖåäöÉé]{2,}.*(?<!\d)\d{3} ?\d{2}(?!\d)[ ,]*[A-Za-zÅÄÖåäöÉé]{2,}", re.S)

FULLMAKT_SAKNAS = ("Begäran kommer via ombud och fullmakten är inte kontrollerad. Kontrollera fullmakten under "
                   "Uppgifter om den som begär först. Då kan du fatta beslut och lämna ut.")


def _begaran(conn, begaran_id):
    b = conn.execute("SELECT * FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        raise LookupError(f"Begäran {begaran_id} finns inte.")
    return b


def _ren(text, max_tecken=200):
    text = " ".join((text or "").split())
    if len(text) > max_tecken:
        raise ValueError(f"Uppgiften får vara högst {max_tecken} tecken.")
    return text


def ar_postadress(text):
    """Ser texten ut som en postadress ett brev kan skickas till? Enkel tumregel, ingen adresskontroll: efter att
    e-postadresser tagits bort ska texten ha bokstäver (gata eller namn), ett svenskt postnummer med fem siffror
    ("123 45" eller "12345") och en ort efter postnumret. Bara en e-postadress, ett telefonnummer eller en gata
    utan postnummer räknas inte. Registratorn kontrollerar ändå adressen själv innan brevet skickas."""
    return bool(POSTADRESS.search(EPOST.sub(" ", text or "")))


def postadress(b):
    """Postadressen som brevet skickas till: den sparade "Postadress för brevet", annars sökandens kontakt när den
    är en postadress. None om ingen postadress finns. b är en rad ur begaran."""
    for kalla in (b["postadress"], b["sokande_kontakt"]):
        if ar_postadress(kalla):
            return kalla.strip()
    return None


def postadress_spara(conn, begaran_id, text, user):
    """Spara "Postadress för brevet" på begäran och logga ändringen. Bara när personen har valt rekommenderat brev:
    annars frågar diariet aldrig efter en adress, så att personen får vara anonym. Fria rader, högst 4 och 200 tecken."""
    b = _begaran(conn, begaran_id)
    if b["status"] == "EXPEDIERAD":
        raise BegaranLast("Begäran är klar. Postadressen kan inte ändras.")
    if b["onskad_form"] != "REKOMMENDERAT":
        raise ValueError("Personen har inte valt rekommenderat brev, så en postadress behövs inte.")
    rader = [_ren(r) for r in (text or "").splitlines() if r.strip()]
    if len(rader) > 4:
        raise ValueError("Postadressen får vara högst 4 rader.")
    adress = "\n".join(rader)
    if not ar_postadress(adress):
        raise ValueError("Skriv en postadress med postnummer och ort, till exempel Storgatan 1, 123 45 Staden.")
    with conn:
        conn.execute("UPDATE begaran SET postadress = ? WHERE id = ?", (adress, begaran_id))
        logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=str(user["id"]),
             fore=json.dumps({"postadress": b["postadress"]}, ensure_ascii=False),
             efter=json.dumps({"postadress": adress}, ensure_ascii=False))


def _ar_ja(v):
    return str(v).lower() in ("1", "true", "on", "ja")


def _datum(text, falt="Datumet"):
    """Ett datum (ÅÅÅÅ-MM-DD) som inte ligger i framtiden. Tomt blir i dag."""
    text = (text or "").strip()
    if not text:
        return stockholm_now().date().isoformat()
    try:
        d = date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{falt} ska skrivas som år-månad-dag, till exempel 2027-03-14.")
    if d > stockholm_now().date():
        raise ValueError(f"{falt} kan inte vara i framtiden.")
    return d.isoformat()


# ---------------------------------------------------------------------------------------------------------------
# Ombud och fullmakt
# ---------------------------------------------------------------------------------------------------------------

def ombud_info(conn, begaran_id):
    """Ombudet i en begäran för sidorna, eller None när personen inte har något ombud."""
    b = conn.execute("""SELECT b.ombud_namn, b.ombud_foretrader, b.fullmakt_handling_id, b.fullmakt_kontrollerad_at,
                               u.namn AS kontrollerad_av_namn, h.beskrivning AS fullmakt_beskrivning
                        FROM begaran b LEFT JOIN anvandare u ON u.id = b.fullmakt_kontrollerad_av
                        LEFT JOIN handling h ON h.id = b.fullmakt_handling_id WHERE b.id = ?""",
                     (begaran_id,)).fetchone()
    if not b or not b["ombud_namn"]:
        return None
    return {"namn": b["ombud_namn"], "foretrader": b["ombud_foretrader"], "handling_id": b["fullmakt_handling_id"],
            "kontrollerad": bool(b["fullmakt_kontrollerad_at"]), "kontrollerad_at": b["fullmakt_kontrollerad_at"],
            "kontrollerad_av": b["kontrollerad_av_namn"], "fullmakt_beskrivning": b["fullmakt_beskrivning"]}


def kontrollera_fullmakt(conn, begaran_id):
    """Spärr före beslut, utlämnande och expediering: finns ett ombud ska fullmakten vara kontrollerad (ValueError)."""
    b = conn.execute("SELECT ombud_namn, fullmakt_kontrollerad_at FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if b and b["ombud_namn"] and not b["fullmakt_kontrollerad_at"]:
        raise ValueError(FULLMAKT_SAKNAS)


def ombud_spara(conn, begaran_id, namn, foretrader, user):
    """Registrera ombudet: namn och vem ombudet företräder (fri text, till exempel "vårdnadshavare för elev").
    Ändras ombudet eller vem det företräder nollställs fullmakten (ny uppladdning och ny kontroll krävs)."""
    b = _begaran(conn, begaran_id)
    if b["status"] == "EXPEDIERAD":
        raise BegaranLast("Begäran är klar. Ombudet kan inte ändras.")
    namn, foretrader = _ren(namn), _ren(foretrader)
    if not namn:
        raise ValueError("Skriv ombudets namn.")
    if not foretrader:
        raise ValueError("Skriv vem ombudet företräder, till exempel vårdnadshavare för elev.")
    if PERSONNR.search(namn) or PERSONNR.search(foretrader):
        raise ValueError("Skriv inget personnummer. Det behövs inte.")
    ny = (b["ombud_namn"] or "").lower() != namn.lower() or (b["ombud_foretrader"] or "").lower() != foretrader.lower()
    nollad = bool(ny and (b["fullmakt_handling_id"] or b["fullmakt_kontrollerad_at"]))
    with conn:
        conn.execute("UPDATE begaran SET ombud_namn = ?, ombud_foretrader = ? WHERE id = ?", (namn, foretrader, begaran_id))
        if nollad:  # den gamla fullmakten gäller inte det nya ombudet: ladda upp en ny och kontrollera den
            conn.execute("""UPDATE begaran SET fullmakt_handling_id = NULL, fullmakt_kontrollerad_av = NULL,
                            fullmakt_kontrollerad_at = NULL WHERE id = ?""", (begaran_id,))
        logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=str(user["id"]),
             fore=json.dumps({"ombud_namn": b["ombud_namn"], "ombud_foretrader": b["ombud_foretrader"],
                              "fullmakt_handling_id": b["fullmakt_handling_id"],
                              "fullmakt_kontrollerad": bool(b["fullmakt_kontrollerad_at"])}, ensure_ascii=False),
             efter=json.dumps({"ombud_namn": namn, "ombud_foretrader": foretrader,
                               "fullmakt_handling_id": None if nollad else b["fullmakt_handling_id"],
                               "fullmakt_ogiltig": nollad}, ensure_ascii=False))


def ombud_ta_bort(conn, begaran_id, user):
    """Personen använder inget ombud längre. Fullmakten ligger kvar som handling i ärendet."""
    b = _begaran(conn, begaran_id)
    if b["status"] == "EXPEDIERAD":
        raise BegaranLast("Begäran är klar. Ombudet kan inte ändras.")
    with conn:
        conn.execute("""UPDATE begaran SET ombud_namn = NULL, ombud_foretrader = NULL, fullmakt_handling_id = NULL,
                        fullmakt_kontrollerad_av = NULL, fullmakt_kontrollerad_at = NULL WHERE id = ?""", (begaran_id,))
        logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=str(user["id"]),
             fore=json.dumps({"ombud_namn": b["ombud_namn"], "ombud_foretrader": b["ombud_foretrader"],
                              "fullmakt_handling_id": b["fullmakt_handling_id"]}, ensure_ascii=False),
             efter=json.dumps({"ombud_namn": None}))


def _spara_bilaga(conn, store, b, data, namn, mime, user, beskrivning, avsandare=None):
    """Registrera en uppladdad fil som inkommen handling i begärans ärende (samma väg som Skapa). Fanns filen redan i
    diariet används den handlingen. Returnerar handlingens id."""
    from .skapa import registrera_fil
    hid, dubl = registrera_fil(conn, store, data, namn, mime, user, "INKOMMEN", None, "UPLOAD")
    if hid:
        bilaga_proc = "1.2"
        bilaga_typ = "Begäran om allmän handling – bifall och rutinutlämnande"
        bilaga_bev = berakna_bevaras_till(conn, bilaga_proc, stockholm_now().isoformat(), bilaga_typ)
        with conn:
            conn.execute(
                "UPDATE handling SET beskrivning = ?, avsandare = ?, process_kod = ?, handlingstyp = ?, bevaras_till = ? WHERE id = ?",
                (beskrivning, avsandare, bilaga_proc, bilaga_typ, bilaga_bev, hid),
            )
            fts_uppdatera(conn, hid, beskrivning)
    else:
        hid = dubl
    if not conn.execute("SELECT arende_id FROM handling WHERE id = ?", (hid,)).fetchone()[0]:
        handling_koppla(conn, hid, b["arende_id"], aktor=("ANVANDARE", str(user["id"])))
    return hid


def fullmakt_ladda_upp(conn, store, begaran_id, data, namn, mime, user):
    """Ladda upp fullmakten. Den blir en inkommen handling i begärans ärende. En ny fullmakt måste kontrolleras på nytt."""
    b = _begaran(conn, begaran_id)
    if b["status"] == "EXPEDIERAD":
        raise BegaranLast("Begäran är klar. Fullmakten kan inte ändras.")
    if not b["ombud_namn"]:
        raise ValueError("Skriv ombudets namn och spara det först.")
    hid = _spara_bilaga(conn, store, b, data, namn, mime, user, "Fullmakt – ombud i begäran om allmän handling",
                        b["ombud_namn"])
    with conn:
        conn.execute("""UPDATE begaran SET fullmakt_handling_id = ?, fullmakt_kontrollerad_av = NULL,
                        fullmakt_kontrollerad_at = NULL WHERE id = ?""", (hid, begaran_id))
        logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=str(user["id"]),
             fore=json.dumps({"fullmakt_handling_id": b["fullmakt_handling_id"],
                              "fullmakt_kontrollerad": bool(b["fullmakt_kontrollerad_at"])}),
             efter=json.dumps({"fullmakt_handling_id": hid}))
    return hid


def fullmakt_kontrollera(conn, begaran_id, user, bekraftad):
    """Registratorn bekräftar att fullmakten är underskriven, gäller begäran och inte har gått ut. Loggar vem och när."""
    b = _begaran(conn, begaran_id)
    if b["status"] == "EXPEDIERAD":
        raise BegaranLast("Begäran är klar.")
    if not b["ombud_namn"]:
        raise ValueError("Begäran har inget ombud.")
    if not b["fullmakt_handling_id"]:
        raise ValueError("Ladda upp fullmakten först. Då kan du kontrollera den.")
    if not _ar_ja(bekraftad):
        raise ValueError("Kryssa i att fullmakten är kontrollerad.")
    nu = stockholm_now().isoformat()
    with conn:
        conn.execute("UPDATE begaran SET fullmakt_kontrollerad_av = ?, fullmakt_kontrollerad_at = ? WHERE id = ?",
                     (user["id"], nu, begaran_id))
        logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=str(user["id"]),
             fore=json.dumps({"fullmakt_kontrollerad": bool(b["fullmakt_kontrollerad_at"])}),
             efter=json.dumps({"fullmakt_kontrollerad": True, "fullmakt_handling_id": b["fullmakt_handling_id"],
                               "ombud_namn": b["ombud_namn"]}, ensure_ascii=False))


# ---------------------------------------------------------------------------------------------------------------
# Sekretessbelagda uppgifter och hur de får lämnas ut
# ---------------------------------------------------------------------------------------------------------------

def _markerat(conn, begaran_id, handling_id):
    """Lagrummen i handlingens sekretessmarkering och i prövningen i begäran (DELVIS eller SEKRETESS), och om
    prövningen bygger på vem som begär (till_mottagaren)."""
    h = conn.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (handling_id,)).fetchone()
    markerat = set(json.loads((h["sekretess_lagrum"] if h else None) or "[]"))
    till = False
    if handling_id in diarieutdrag_i_begaran(conn, begaran_id):
        # Diarieutdraget: det som prövningen säger är sekretess står som [sekretess] och finns inte i filen (L1).
        return markerat, False
    for r in conn.execute("SELECT status, lagrum, motivering FROM begaran_handling WHERE begaran_id = ? AND handling_id = ?",
                          (begaran_id, handling_id)):
        if r["status"] in ("DELVIS", "SEKRETESS") and r["lagrum"]:
            markerat.add(r["lagrum"])
        till = till or till_mottagaren(r["motivering"])
    return markerat, till


def fragan_kravs(conn, begaran_id, typ, fil_ids):
    """Måste beslutsfattaren svara ja eller nej på om sekretessbelagda uppgifter lämnas ut? Ja när något lämnas ut ur
    en handling med sekretessmarkering: bara en människa vet om maskningen tar bort allt som har sekretess."""
    if typ == "AVSLAG":
        return False
    for fid in fil_ids or ():
        f = conn.execute("SELECT handling_id FROM fil WHERE id = ?", (fid,)).fetchone()
        if f and _markerat(conn, begaran_id, f["handling_id"])[0]:
            return True
    return False


def kanslig_utlamning(conn, begaran_id, typ, fil_ids, maskning_ids=(), uttryckligt=False, motivering="", forbehall=""):
    """Lämnas uppgifter ut som omfattas av sekretess? Svar: en lista med skäl, tom när svaret är nej.

    Regeln. Ett avslag lämnar inget ut, så det är aldrig känsligt. I övrigt är utlämnandet känsligt om
      1. en utlämnad fil hör till en handling vars sekretessmarkering (handling.sekretess_lagrum) eller
         prövning i begäran (begaran_handling med status DELVIS eller SEKRETESS och lagrum) anger ett lagrum
         som INTE har en godkänd maskning i just den filen med samma lagrum. Det som är maskat med lagrummet
         lämnas inte ut. Det som har lagrummet men inte är maskat lämnas ut trots sekretessen, till exempel till
         en vårdnadshavare (12 kap. 3 § OSL) eller någon annan som beslutsfattaren har prövat att hen får se det; eller
      2. beslutsfattaren själv har kryssat i att sekretessbelagda uppgifter lämnas ut (uttryckligt). Kryssrutan
         behövs när maskningen bara täcker en del, till exempel en annan elevs namn medan barnets egna uppgifter
         lämnas ut till vårdnadshavaren. Då syns det inte i data vad som lämnas ut; eller
      3. en markerad handling lämnas ut och prövningen i begäran eller beslutets motivering bygger på vem som begär
         (en vårdnadshavare, 12 kap. 3 § OSL, eller den det gäller, 12 kap. 1 § OSL). Maskningen tar då bort andras uppgifter, men det
         som lämnas ut har fortfarande sekretess mot alla andra (beslut av användaren 2026-10-22).

    Diarieutdraget i begäran är aldrig känsligt för sin prövning: det dolda står inte i filen (L1).
    Filerna kan vara de som ska prövas (original och maskningar) eller de som beslutet lagrade (MASKERAD fil med
    harledd_fran till originalet). Maskningar i en PDF-kopia räknas till originalet.
    Varje skäl är {"handling_id", "beskrivning", "lagrum": [...], "text"}."""
    if typ == "AVSLAG":
        return []
    maskade = {}  # originalfil -> lagrum som är maskade i den
    for mid in maskning_ids or ():
        m = conn.execute("""SELECT m.lagrum, f.id AS fil_id, f.roll, f.harledd_fran FROM maskning m
                            JOIN fil f ON f.id = m.fil_id WHERE m.id = ?""", (mid,)).fetchone()
        if m and m["lagrum"]:
            orig = m["harledd_fran"] if m["roll"] == "PDF" and m["harledd_fran"] else m["fil_id"]
            maskade.setdefault(orig, set()).add(m["lagrum"])
    skal, sedda = [], set()
    for fid in fil_ids or ():
        f = conn.execute("SELECT id, roll, handling_id, harledd_fran FROM fil WHERE id = ?", (fid,)).fetchone()
        if not f or f["handling_id"] in sedda:
            continue
        orig = f["harledd_fran"] if f["roll"] == "MASKERAD" and f["harledd_fran"] else f["id"]
        h = conn.execute("SELECT id, beskrivning FROM handling WHERE id = ?", (f["handling_id"],)).fetchone()
        markerat, till = _markerat(conn, begaran_id, h["id"])
        namn = h["beskrivning"] or f"Handling {h['id']}"
        omaskat = sorted(markerat - maskade.get(orig, set()))
        if omaskat:
            sedda.add(h["id"])
            har_annan_mask = bool(maskade.get(orig))
            skal_text = (f"{namn} ({', '.join(omaskat)}) saknar maskning med det lagrummet"
                         if har_annan_mask else f"{namn} ({', '.join(omaskat)}) lämnas ut utan maskning")
            skal.append({"handling_id": h["id"], "beskrivning": namn, "lagrum": omaskat, "text": skal_text})
        elif markerat and (till or till_mottagaren(motivering)):
            sedda.add(h["id"])
            skal.append({"handling_id": h["id"], "beskrivning": namn, "lagrum": sorted(markerat),
                         "text": f"{namn} ({', '.join(sorted(markerat))}) lämnas ut till den som begär som vårdnadshavare "
                                 "(12 kap. 3 § OSL) eller som den det gäller (12 kap. 1 § OSL). Uppgifterna har sekretess "
                                 "mot alla andra, så mottagaren ska visa legitimation eller få ett rekommenderat brev"})
    if (forbehall or "").strip():
        skal.append({
            "handling_id": None, "beskrivning": "", "lagrum": [],
            "text": "Handlingarna lämnas ut med förbehåll (10 kap. 14 § OSL). Mottagarens identitet måste "
                    "kontrolleras: välj rekommenderat brev med mottagningsbevis, hämtas personligen mot "
                    "legitimation eller läsa på plats efter legitimationskontroll",
        })
    if uttryckligt and not skal:
        skal.append({"handling_id": None, "beskrivning": "", "lagrum": [],
                     "text": "Beslutsfattaren har markerat att sekretessbelagda uppgifter lämnas ut"})
    return skal


def beslut_ar_kanslig(conn, begaran_id, beslut):
    """Samma bedömning för ett fattat beslut (rad i tabellen beslut), utifrån det som beslutet lagrade."""
    if not beslut:
        return []
    om = json.loads(beslut["omfattning"] or "{}")
    return kanslig_utlamning(conn, begaran_id, beslut["typ"], om.get("fil_ids", []), om.get("maskning_ids", []),
                             bool(om.get("sekretess_utlamnas")), beslut["motivering"] or "", om.get("forbehall", ""))


def begaran_kanslig(conn, begaran_id):
    """Skälen för begärans senaste beslut (tom lista: inget beslut än eller inget känsligt)."""
    b = conn.execute("SELECT arende_id FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        return []
    beslut = conn.execute("SELECT * FROM beslut WHERE arende_id = ? ORDER BY id DESC LIMIT 1", (b["arende_id"],)).fetchone()
    return beslut_ar_kanslig(conn, begaran_id, beslut)


KORT_FORKLARING = "Handlingarna innehåller uppgifter som omfattas av sekretess. De får inte skickas med e-post, länk eller vanligt brev."


def forklaring(kanslig):
    """Den enkla förklaringen till varför e-post och länk inte går att välja."""
    vad = "; ".join(s["text"] for s in kanslig if s.get("handling_id"))
    return (KORT_FORKLARING.replace("sekretess.", f"sekretess ({vad}).", 1) if vad else KORT_FORKLARING) + (
        " Välj rekommenderat brev med mottagningsbevis, hämtas personligen mot legitimation eller läsa på plats "
        "efter legitimationskontroll.")


def tillatna_former(kanslig):
    """Koderna i ONSKAD_FORMER som får väljas. Vid känsligt utlämnande bara de säkra."""
    return SAKRA_FORMER if kanslig else tuple(ONSKAD_FORMER)


def kontrollera_form(form, kanslig):
    """ValueError med en enkel förklaring om formen inte får användas för det som lämnas ut. Ingen form betyder att
    personen läser på plats."""
    if kanslig and form and form not in SAKRA_FORMER:
        raise ValueError(f"{ONSKAD_FORMER.get(form, form)} går inte. {forklaring(kanslig)}")


def kontrollera_form_i_begaran(conn, begaran_id, form):
    """Samma kontroll när uppgifterna ändras efter beslutet."""
    kontrollera_form(form, begaran_kanslig(conn, begaran_id))


def leveranssteg(form, kanslig):
    """Vilket leveranssteg som måste registreras innan begäran är klar:
    REKOMMENDERAT (adressen kontrollerad och brevet skickat), LEGITIMATION (hämtas eller läses på plats när
    uppgifterna är sekretessbelagda) eller None. Offentliga handlingar läses och hämtas utan legitimation,
    eftersom personen får vara anonym."""
    if form == "REKOMMENDERAT":
        return "REKOMMENDERAT"
    if kanslig and form in (None, "", "HAMTAS", "PA_STALLET"):
        return "LEGITIMATION"
    return None


def kontrollera_leverans(conn, begaran_id):
    """Spärr före expediering: leveransen för begärans form ska vara registrerad (ValueError)."""
    b = _begaran(conn, begaran_id)
    kanslig = begaran_kanslig(conn, begaran_id)
    kontrollera_form(b["onskad_form"], kanslig)  # känsligt: inte e-post eller papper, även om leveranssteget är None
    steg = leveranssteg(b["onskad_form"], kanslig)
    if steg == "REKOMMENDERAT" and not (b["leverans_skickad_at"] and b["adress_kontrollerad_at"]):
        raise ValueError("Registrera först att adressen är kontrollerad och att brevet är skickat, under Nästa steg.")
    if steg == "LEGITIMATION" and not b["legitimation_kontrollerad_at"]:
        raise ValueError("Registrera först att legitimationen är kontrollerad när personen hämtar eller läser, under Nästa steg.")


def vy(conn, begaran_id):
    """Det sidan Begäran behöver veta om leveransen."""
    b = _begaran(conn, begaran_id)
    kanslig = begaran_kanslig(conn, begaran_id)
    namn = None
    if b["legitimation_kontrollerad_av"]:
        u = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (b["legitimation_kontrollerad_av"],)).fetchone()
        namn = u["namn"] if u else None
    return {"kanslig": kanslig, "forklaring": forklaring(kanslig) if kanslig else "",
            "steg": leveranssteg(b["onskad_form"], kanslig), "svar_sparat": bool(b["svar_handling_id"]),
            "kort": KORT_FORKLARING, "adress": b["sokande_kontakt"], "postadress": postadress(b),
            "adress_bara_epost": bool(b["sokande_kontakt"]) and not re.sub(
                EPOST.pattern + r"|[\s,;<>]", "", b["sokande_kontakt"]), "adress_kontrollerad_at": b["adress_kontrollerad_at"],
            "skickad_at": b["leverans_skickad_at"], "bevis_at": b["mottagningsbevis_at"],
            "bevis_handling_id": b["mottagningsbevis_handling_id"], "legitimation_at": b["legitimation_kontrollerad_at"],
            "legitimation_av": namn, "idag": stockholm_now().date().isoformat()}


# ---------------------------------------------------------------------------------------------------------------
# Leveransen registreras
# ---------------------------------------------------------------------------------------------------------------

def _klar(conn, b, user_id, hall_oppet, text):
    """Begäran blir klar. Ärendet avslutas om ingen annan begäran i det är öppen, utom när registratorn håller det öppet."""
    if (not hall_oppet and b["arende_id"] and not conn.execute(
            "SELECT 1 FROM begaran WHERE arende_id = ? AND status NOT IN ('EXPEDIERAD', 'MAKULERAD') AND id != ?",
            (b["arende_id"], b["id"])).fetchone()
            and conn.execute("SELECT status FROM arende WHERE id = ?", (b["arende_id"],)).fetchone()[0] != "AVSLUTAD"):
        arende_avsluta(conn, b["arende_id"], text, aktor=("ANVANDARE", user_id))
        return True
    return False


def rekommenderat_skickat(conn, begaran_id, user, adress_kontrollerad, skickat_datum=None, hall_oppet=False):
    """Registrera att brevet är skickat med rekommenderat brev och att adressen är kontrollerad. Begäran blir klar.
    Mottagningsbeviset registreras senare (mottagningsbevis_registrera)."""
    b = _begaran(conn, begaran_id)
    if b["status"] != "BESLUTAD":
        raise ValueError("Begäran kan skickas först när beslutet är fattat.")
    if b["onskad_form"] != "REKOMMENDERAT":
        raise ValueError("Begäran ska inte skickas med rekommenderat brev.")
    kontrollera_fullmakt(conn, begaran_id)
    if not b["svar_handling_id"]:
        raise ValueError("Spara brevet först.")
    if not postadress(b):
        if not (b["sokande_kontakt"] or "").strip():
            raise ValueError("Adressen saknas. Skriv den under Uppgifter om den som begär, eller som Postadress för brevet.")
        raise ValueError("Postadressen saknas. Det finns ingen postadress med postnummer och ort. "
                         "Skriv den som Postadress för brevet.")
    if not _ar_ja(adress_kontrollerad):
        raise ValueError("Kryssa i att adressen är kontrollerad.")
    datum = _datum(skickat_datum, "Datumet när brevet skickades")
    nu, uid = stockholm_now(), str(user["id"])
    with conn:
        conn.execute("""UPDATE begaran SET status = 'EXPEDIERAD', expedierad_at = ?, adress_kontrollerad_at = ?,
                        leverans_skickad_at = ? WHERE id = ?""", (nu.isoformat(), nu.isoformat(), datum, begaran_id))
        logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=uid,
             efter=json.dumps({"status": "EXPEDIERAD", "rekommenderat_skickat": datum, "adress_kontrollerad": True}))
        avslutat = _klar(conn, b, uid, hall_oppet, "Brevet skickades rekommenderat. Ärendet avslutades automatiskt.")
    return {"arende_avslutat": avslutat, "skickat": datum}


def legitimation_kontrollerad(conn, begaran_id, user, bekraftad, hall_oppet=False):
    """Registrera att legitimationen är kontrollerad när personen hämtar eller läser på plats. Sparar vem och när,
    aldrig legitimationens nummer. Begäran blir klar."""
    b = _begaran(conn, begaran_id)
    if b["status"] != "BESLUTAD":
        raise ValueError("Begäran kan lämnas ut först när beslutet är fattat.")
    if leveranssteg(b["onskad_form"], begaran_kanslig(conn, begaran_id)) != "LEGITIMATION":
        raise ValueError("Begäran kräver ingen legitimationskontroll.")
    kontrollera_fullmakt(conn, begaran_id)
    if not _ar_ja(bekraftad):
        raise ValueError("Kryssa i att legitimationen är kontrollerad.")
    nu, uid = stockholm_now(), str(user["id"])
    with conn:
        conn.execute("""UPDATE begaran SET status = 'EXPEDIERAD', expedierad_at = ?, legitimation_kontrollerad_av = ?,
                        legitimation_kontrollerad_at = ? WHERE id = ?""", (nu.isoformat(), user["id"], nu.isoformat(), begaran_id))
        logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=uid,
             efter=json.dumps({"status": "EXPEDIERAD", "legitimation_kontrollerad": True}))
        avslutat = _klar(conn, b, uid, hall_oppet, "Handlingarna lämnades ut mot legitimation. Ärendet avslutades automatiskt.")
    return {"arende_avslutat": avslutat}


def mottagningsbevis_registrera(conn, store, begaran_id, user, datum=None, fil=None):
    """Mottagningsbeviset har kommit tillbaka. Datum (som standard i dag) och en valfri fil, som blir en inkommen
    handling i ärendet."""
    b = _begaran(conn, begaran_id)
    if b["onskad_form"] != "REKOMMENDERAT" or b["status"] != "EXPEDIERAD" or not b["leverans_skickad_at"]:
        raise ValueError("Mottagningsbevis kan registreras när ett rekommenderat brev är skickat.")
    if b["mottagningsbevis_at"]:
        raise ValueError("Mottagningsbeviset är redan registrerat.")
    datum = _datum(datum, "Datumet för mottagningsbeviset")
    hid = None
    if fil:
        data, namn, mime = fil
        hid = _spara_bilaga(conn, store, b, data, namn, mime, user, "Mottagningsbevis – rekommenderat brev i begäran om allmän handling")
    with conn:
        conn.execute("UPDATE begaran SET mottagningsbevis_at = ?, mottagningsbevis_handling_id = ? WHERE id = ?",
                     (datum, hid, begaran_id))
        logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=str(user["id"]),
             efter=json.dumps({"mottagningsbevis_at": datum, "mottagningsbevis_handling_id": hid}))
    return hid
