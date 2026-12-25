"""Klagomål till huvudmannen (skollagen 4 kap. 7 och 8 §§, användaren 2026-11-10).

Ett klagomål är ett ärende av typen KLAGOMAL. Ärendet håller handlingarna; den här modulen håller processen omkring dem:
kvittot till klaganden, beredaren, jävet, frågorna till rektor, yttrandet, underlaget till styrelsen, beslutet och
återkopplingen. Underlaget skrivs som markdown och sparas som en upprättad handling i ärendet, så att det finns i diariet.

Rektorns steg: kvittera, utreda, yttrandet till styrelsen, åtgärda och återrapportera, återkoppla till klaganden.
Huvudmannens steg: ta emot, utse beredare, kontrollera jäv, begära yttrande, fatta beslut, ge skriftligt besked.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta

from .db import logg

TYP = "KLAGOMAL"
BESLUT = {"INGA_BRISTER": "Inga brister", "BRIST": "Brist konstaterad"}

# Stegen i processen: nyckel, text, vem som gör det, och när det räknas som klart.
STEG = (
    ("emot", "Ta emot och diarieföra klagomålet", "HUVUDMAN", "alltid"),
    ("kvittera", "Kvittera klaganden", "HUVUDMAN", "bekraftad_at"),
    # Jävet före beredaren (P4, 2026-12-22): den som har jäv får inte bereda ärendet.
    ("jav", "Kontrollera jäv", "HUVUDMAN", "jav"),
    ("beredare", "Utse den som bereder ärendet", "HUVUDMAN", "beredare_id"),
    ("yttrande", "Begära yttrande från rektor", "HUVUDMAN", "yttrande_begart_at"),
    ("svar", "Rektors yttrande till styrelsen", "REKTOR", "yttrande_at"),
    ("underlag", "Ta fram underlag till styrelsen", "HUVUDMAN", "underlag_handling_id"),
    ("beslut", "Fatta beslut", "HUVUDMAN", "beslut_at"),
    ("besked", "Skriftligt besked till klaganden", "HUVUDMAN", "aterkoppling_at"),
    ("atgard", "Åtgärda och återrapportera", "REKTOR", "atgardad_at"),
    # Huvudmannen ska se till att bristen åtgärdas (4 kap. 7 §): styrelsen bedömer återrapporten (HA6, 2026-11-15).
    ("atgard_bedomd", "Bedöma att bristen är åtgärdad", "HUVUDMAN", "atgard_bedomd_at"),
    # Styrelsen markerar klagomålet som klart (KR3, användaren 2026-11-21): klart när ärendet är avslutat.
    ("avsluta", "Avsluta klagomålet", "HUVUDMAN", "avslutad_at"),
)


def _nu():
    from .service import stockholm_now
    return stockholm_now()


# Vem som gör vad (beslut B4 2026-11-11). Styrelsens steg görs av huvudmannen; rektorn (BESLUTSFATTARE) gör dem
# aldrig, för rektorn ska inte besluta i ett klagomål mot sin egen skola. Rektorns svar skrivs av rektorn, aldrig av
# styrelsen. Registratorn (ADMIN, och systemadministratören som också är ADMIN) får föra in båda sidornas steg; loggen
# visar vem som gjorde det. Det som inte står här får alla tre göra: uppgifterna om klagomålet, kvittot, att yttrandet
# har kommit in, beskedet, åtgärden och kronologin.
STYRELSE = ("ADMIN", "HUVUDMAN")
REKTOR = ("ADMIN", "BESLUTSFATTARE")
ALLA = ("ADMIN", "BESLUTSFATTARE", "HUVUDMAN")
STYRELSENS_STEG = ("jav_kontrollera", "begar_yttrande", "underlag", "beslut", "aterkoppling", "atgard_bedomd", "avsluta")
# Rektorns återrapport gör rektorn, eller registratorn som för in den (kom den på papper), aldrig styrelsen (KR2,
# användaren 2026-11-21; ersätter B4 för det steget).
ATERRAPPORTERAR = ("ADMIN", "BESLUTSFATTARE")
# Yttrandets text är rektorns svar: styrelsen skriver den inte (K1, R8; api.klagomal_steg). Att yttrandet har kommit in,
# och återrapporten, får alla tre föra in (B4 2026-11-11).
STYRELSENS_FALT = ("beredare_id", "yttrande_senast")
# Den som bereder ärendet åt styrelsen väljs bland dem (inte rektorn, vars verksamhet granskas).
BEREDARE_ROLLER = ("SYSADMIN", "ADMIN", "HUVUDMAN")


class Last(ValueError):
    """Steget går inte att göra i det läge klagomålet är i (svaret blir 409)."""


KANALER = ("", "E-post", "Brev", "Webbformulär", "Personalingång", "Telefon", "Möte")


class Fel(ValueError):
    """Fel i ett fält (svaret blir 400 och pekar ut fältet)."""
    def __init__(self, text, falt):
        super().__init__(text)
        self.falt = falt


def _dag(varde, falt):
    """Ett datum från ett formulär, ÅÅÅÅ-MM-DD, eller None när fältet är tomt."""
    from datetime import date
    varde = (varde or "").strip()
    if not varde:
        return None
    try:
        return date.fromisoformat(varde[:10]).isoformat()
    except ValueError:
        raise Fel("Skriv datumet som år-månad-dag, till exempel 2027-03-14.", falt)


def finns(conn, arende_id):
    """Finns klagomålet? Ärendet ska ha typen Klagomål: byter ärendet typ är det inget klagomål längre, och raden
    ligger kvar orörd om typen byts tillbaka."""
    return conn.execute("SELECT 1 FROM klagomal k JOIN arende a ON a.id = k.arende_id WHERE k.arende_id = ? AND a.typ = ?",
                        (arende_id, TYP)).fetchone() is not None


def paborjat(conn, arende_id):
    """Har någon gjort något i klagomålet (ett steg, jäv, en fråga, en händelse)? Då tas ärendet inte bort och byter
    inte typ (service.arende_ta_bort_hinder, service.arende_andra)."""
    k = conn.execute("SELECT * FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
    if k is None:
        return False
    return bool(any(k[kol] for kol in ("bekraftad_at", "beredare_id", "jav_kontrollerat_at", "yttrande_begart_at",
                                       "yttrande_at", "underlag_handling_id", "beslut_typ", "aterkoppling_at",
                                       "atgardad_at"))
                or (k["jav"] or "[]") not in ("", "[]")
                or conn.execute("SELECT 1 FROM klagomal_fraga WHERE arende_id = ?", (arende_id,)).fetchone()
                or conn.execute("SELECT 1 FROM klagomal_handelse WHERE arende_id = ?", (arende_id,)).fetchone())


def oppna(conn, arende_id, aktor=("SYSTEM", None), **falt):
    """Skapa processen för ett klagomål. Gör inget om den redan finns."""
    if conn.execute("SELECT 1 FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone():
        return hamta(conn, arende_id)
    a = conn.execute("SELECT typ, oppnad_at FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if a is None:
        raise LookupError("ärendet finns inte")
    if a["typ"] != TYP:
        raise ValueError("Ärendet är inte ett klagomål.")
    nu = _nu().isoformat()
    with conn:
        conn.execute(
            "INSERT INTO klagomal (arende_id, vad, enhet, arskurs, kanal, kontakt, inkom_at, skapad_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (arende_id, falt.get("vad", ""), falt.get("enhet", ""), falt.get("arskurs", ""), falt.get("kanal", ""),
             falt.get("kontakt", ""), falt.get("inkom_at") or a["oppnad_at"], nu))
        logg(conn, aktor[0], "CREATE", "klagomal", arende_id, efter=_logg_falt(falt), aktor_id=aktor[1])
    if not falt.get("inkom_at"):
        inkom_fran_handlingar(conn, arende_id)  # ett ärende som blev ett klagomål har redan sina handlingar (D3)
    till_styrelsen(conn, arende_id, "klagomal_nytt", "Ett klagomål till huvudman har kommit in")
    return hamta(conn, arende_id)


def _tid(v):
    """En tid ur databasen som en jämförbar tid (utan tidszon: svensk tid), eller None."""
    from zoneinfo import ZoneInfo
    try:
        t = datetime.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=ZoneInfo("Europe/Stockholm"))


def inkom_fran_handlingar(conn, arende_id):
    """D3: klagomålets datum är det tidigaste datumet bland ärendets inkomna handlingar, så att ett mejl som en ledamot
    vidarebefordrade räknas från originalet (TF 2 kap. 9 §). Det ändras aldrig när en människa har satt det
    (inkom_satt_av). Utan inkomna handlingar står datumet kvar. Kanalen blir E-post om den är tom och en handling kom med mejl."""
    k = conn.execute("SELECT inkom_at, kanal, inkom_satt_av FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
    if k is None:
        return
    rader = conn.execute("SELECT inkom_at, kanal FROM handling WHERE arende_id = ? AND riktning = 'INKOMMEN' "
                         "AND inkom_at IS NOT NULL AND gallrad_at IS NULL AND makulerad_at IS NULL",
                         (arende_id,)).fetchall()
    nya = {}
    if k["inkom_satt_av"] is None:
        tider = [(t, r["inkom_at"]) for r in rader if (t := _tid(r["inkom_at"])) is not None]
        nu = _tid(k["inkom_at"])
        if tider and (nu is None or min(tider)[0] != nu):
            nya["inkom_at"] = min(tider)[1]
    if not k["kanal"] and any(r["kanal"] == "MEJL" for r in rader):
        nya["kanal"] = "E-post"
    if nya:
        with conn:
            conn.execute("UPDATE klagomal SET " + ", ".join(f"{c} = ?" for c in nya) + " WHERE arende_id = ?",
                         (*nya.values(), arende_id))
            logg(conn, "SYSTEM", "UPDATE", "klagomal", arende_id,
                 fore=json.dumps({c: k[c] for c in nya}, ensure_ascii=False), efter=json.dumps(nya, ensure_ascii=False),
                 orsak="Datumet och kanalen från ärendets handlingar")


def _rensa_klagomalstext(ra_text):
    """Plocka fram själva klagomålstexten ur en inlämnad/inkommen handling och rensa bort mallens avsändarhuvud
    (t.ex. '- Anmälare (personal): …', '- Namn: …', 'From: …'). All kvarvarande text tvättas fortfarande i två steg
    (regel H1/H5) innan huvudmannen ser den."""
    t = str(ra_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not t:
        return ""
    m = re.search(r"(?im)^(?:#{1,3}\s*)?beskrivning\s*$", t)
    if m:
        kropp = t[m.end():].strip()
        if kropp:
            return kropp[:6000]
    rader = []
    for rad in t.splitlines():
        if re.match(r"(?i)^\s*(?:-\s*)?(?:\*\*)?(?:från|from|reply-to|avsändare|till|to|cc|kopia|anmälare|namn|kontakt)(?:\*\*)?\s*:", rad):
            continue
        rader.append(rad)
    return "\n".join(rader).strip()[:6000]


def _klagomal_handling_texter(conn, arende_id, k_rad=None):
    """Själva klagomålstexterna ur ärendets handlingar (utom underlag och styrelsens eget beslut).
    Returnerar [{id, diarienr, beskrivning, text}]."""
    from .service import diarienummer
    if k_rad is None:
        k_rad = conn.execute("SELECT underlag_handling_id, beslut_handling_id FROM klagomal WHERE arende_id = ?",
                             (arende_id,)).fetchone()
    exkl = {x for x in ((k_rad["underlag_handling_id"] if k_rad else None),
                        (k_rad["beslut_handling_id"] if k_rad else None)) if x}
    a = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (arende_id,)).fetchone()
    ut = []
    for h in conn.execute("SELECT id, lopnr, beskrivning FROM handling WHERE arende_id = ? "
                          "AND gallrad_at IS NULL AND makulerad_at IS NULL ORDER BY id", (arende_id,)):
        if h["id"] in exkl:
            continue
        f = conn.execute(
            "SELECT extraherad_text FROM fil WHERE handling_id = ? AND TRIM(COALESCE(extraherad_text, '')) != '' "
            "ORDER BY (roll = 'ORIGINAL') DESC, (roll = 'PDF') DESC, id LIMIT 1",
            (h["id"],),
        ).fetchone()
        if not f:
            continue
        ren = _rensa_klagomalstext(f["extraherad_text"])
        if ren:
            ut.append({
                "id": h["id"],
                "diarienr": diarienummer(h["lopnr"], a["arende_nr"] if a else None),
                "beskrivning": h["beskrivning"] or "Klagomål",
                "text": ren,
            })
    return ut


def hamta(conn, arende_id):
    r = conn.execute("SELECT * FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
    if r is None:
        return None
    k = dict(r)
    try:
        k["jav_lista"] = json.loads(k["jav"] or "[]")
    except ValueError:
        k["jav_lista"] = []
    k["fragor"] = [dict(f) for f in conn.execute(
        "SELECT * FROM klagomal_fraga WHERE arende_id = ? ORDER BY id", (arende_id,))]
    a = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (arende_id,)).fetchone()
    from .service import diarienummer
    k["bilagor"] = [{"id": h["id"], "beskrivning": h["beskrivning"], "fil_id": _las_fil(conn, h["id"]),
                     "diarienr": diarienummer(h["lopnr"], a["arende_nr"] if a else None)}
                    for h in conn.execute("SELECT id, lopnr, beskrivning FROM handling WHERE arende_id = ? "
                                          "AND gallrad_at IS NULL AND makulerad_at IS NULL ORDER BY id", (arende_id,))]
    k["underlag_fil_id"] = _las_fil(conn, k["underlag_handling_id"]) if k["underlag_handling_id"] else None
    k["yttrande_muntligt_etikett"] = _muntligt_etikett(conn, k)
    k["klagomal_texter"] = _klagomal_handling_texter(conn, arende_id, k_rad=k)
    return k


def _muntligt_etikett(conn, k):
    """Tydlig märkning när rektorns yttrande har antecknats muntligt (beslut av användaren 2026-12-15)."""
    if not k or not k.get("yttrande_muntligt"):
        return ""
    uid = k.get("yttrande_antecknat_av")
    if uid:
        av = conn.execute("SELECT roll FROM anvandare WHERE id = ?", (uid,)).fetchone()
        if av:
            if av["roll"] == "HUVUDMAN":
                return "Muntligt yttrande, antecknat av styrelsen"
            if av["roll"] in ("ADMIN", "SYSADMIN"):
                return "Muntligt yttrande, antecknat av registratorn"
            if av["roll"] == "BESLUTSFATTARE":
                return "Muntligt yttrande, antecknat av rektorn"
    return "Muntligt yttrande"


def _las_fil(conn, handling_id):
    """Filen att öppna för att läsa handlingen: en PDF om det finns en (originalet eller kopian), annars originalet.
    Huvudmannen läser klagomålets dokument den vägen, eftersom huvudmannen inte ser diariets handlingssidor."""
    r = conn.execute("SELECT id FROM fil WHERE handling_id = ? AND roll IN ('ORIGINAL', 'PDF') "
                     "ORDER BY (mime = 'application/pdf') DESC, (roll = 'ORIGINAL') DESC, id LIMIT 1",
                     (handling_id,)).fetchone()
    return r[0] if r else None


def fil_i_klagomalet(conn, arende_id, fil_id):
    """Filen, om den är klagomålets underlag till styrelsen och underlaget är byggt av den tvättade texten. Annars None.
    Det är hela behörigheten för huvudmannens läsning: handlingarna i klagomålet är i klartext, och dem öppnar
    huvudmannen inte (användaren 2026-11-12, regel H6). Inget annat i diariet går att nå den vägen."""
    if not finns(conn, arende_id):
        return None
    return conn.execute(
        "SELECT f.* FROM fil f JOIN handling h ON h.id = f.handling_id JOIN klagomal k ON k.arende_id = h.arende_id "
        "WHERE f.id = ? AND h.arende_id = ? AND h.id = k.underlag_handling_id AND k.underlag_anonymt = 1 "
        "AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND f.roll != 'OCR'", (fil_id, arende_id)).fetchone()


# Loggen går inte att ändra, och revisorn läser den: inga personnamn och ingen fritext i loggraderna (AGENTS.md avsnitt 5;
# granskningen 2026-11-11, F18). Fälten nedan är fritext eller kontaktuppgifter: loggraden säger att de ändrades, inte
# vad som står i dem. Texten själv finns i klagomålet.
_FRITEXT = ("vad", "kontakt", "beslut_motivering")


def _logg_falt(falt):
    return json.dumps({k: ("ändrad" if k in _FRITEXT else v) for k, v in falt.items()}, ensure_ascii=False)


def uppdatera(conn, arende_id, aktor=("ANVANDARE", None), **falt):
    """Ändra uppgifterna om klagomålet. Bara kända fält, och allt loggas."""
    if "kanal" in falt and (falt["kanal"] or "") not in KANALER:
        # Kanalen är ett val i en lista: fritext kunde bära ett namn till styrelsen (T21, 2026-11-14).
        raise Fel("Välj hur klagomålet kom in i listan.", "kanal")
    tillatna = ("vad", "enhet", "arskurs", "kanal", "kontakt", "inkom_at", "beredare_id",
                "yttrande_senast", "beslut_motivering")
    nya = {k: v for k, v in falt.items() if k in tillatna}
    if not nya:
        return {}
    if "yttrande_senast" in nya:
        nya["yttrande_senast"] = _dag(nya["yttrande_senast"], "yttrande_senast")
    if "inkom_at" in nya:
        # D4: registratorn sätter datumet för hand. Det följer sedan inte ärendets handlingar.
        nya["inkom_at"] = _dag(nya["inkom_at"], "inkom_at")
        if not nya["inkom_at"]:
            raise Fel("Skriv datumet när klagomålet kom in.", "inkom_at")
        if nya["inkom_at"] > _nu().date().isoformat():
            raise Fel("Datumet kan inte vara senare än i dag.", "inkom_at")
        nya["inkom_satt_av"] = int(aktor[1]) if str(aktor[1] or "").isdecimal() else None
    from .auth import roller_villkor
    villkor, roller = roller_villkor("u", BEREDARE_ROLLER)
    if nya.get("beredare_id") is not None and not conn.execute(
            f"SELECT 1 FROM anvandare u WHERE u.id = ? AND u.aktiv = 1 AND {villkor}",
            (nya["beredare_id"], *roller)).fetchone():
        raise Fel("Välj en person i listan.", "beredare_id")
    fore = conn.execute(f"SELECT {', '.join(nya)} FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
    if fore is None:
        raise LookupError("klagomålet finns inte")
    with conn:
        conn.execute("UPDATE klagomal SET " + ", ".join(f"{k} = ?" for k in nya) + " WHERE arende_id = ?",
                     (*nya.values(), arende_id))
        logg(conn, aktor[0], "UPDATE", "klagomal", arende_id,
             fore=_logg_falt({k: v for k, v in dict(fore).items() if k not in _FRITEXT}), efter=_logg_falt(nya),
             aktor_id=aktor[1])
    return nya


def _satt(conn, arende_id, kolumn, varde, aktor, orsak=None, i_loggen=None):
    """i_loggen: det som står i loggraden i stället för värdet, när värdet har namn eller fritext."""
    with conn:
        conn.execute(f"UPDATE klagomal SET {kolumn} = ? WHERE arende_id = ?", (varde, arende_id))
        logg(conn, aktor[0], "UPDATE", "klagomal", arende_id,
             efter=json.dumps({kolumn: varde if i_loggen is None else i_loggen}, ensure_ascii=False),
             orsak=orsak, aktor_id=aktor[1])


def kvittera(conn, arende_id, aktor=("ANVANDARE", None), nar=None):
    """Klaganden har fått ett kvitto på att klagomålet tagits emot (4 kap. 8 § skollagen)."""
    _en_gang(conn, arende_id, "bekraftad_at", "Klaganden har redan fått kvittot.")
    _satt(conn, arende_id, "bekraftad_at", nar or _nu().isoformat(), aktor, orsak="Kvitto till klaganden")
    return hamta(conn, arende_id)


def begar_yttrande(conn, arende_id, senast=None, aktor=("ANVANDARE", None)):
    """Huvudmannen begär rektors yttrande (4 kap. 8 §): skyndsam utredning, med ett datum."""
    _en_gang(conn, arende_id, "yttrande_begart_at", "Yttrandet är redan begärt.")
    nu = _nu()
    senast = _dag(senast, "yttrande_senast") or (nu + timedelta(days=14)).date().isoformat()
    with conn:
        conn.execute("UPDATE klagomal SET yttrande_begart_at = ?, yttrande_senast = ? WHERE arende_id = ?",
                     (nu.isoformat(), senast, arende_id))
        logg(conn, aktor[0], "UPDATE", "klagomal", arende_id,
             efter=json.dumps({"yttrande_begart_at": nu.isoformat(), "yttrande_senast": senast}, ensure_ascii=False),
             orsak="Yttrande begärt från rektor", aktor_id=aktor[1])
    till_rektorn(conn, arende_id, "klagomal_yttrande_begart",
                 f"Styrelsen begär ditt yttrande i ett klagomål (senast {senast})", ankare="#klagomal-fragor")
    return hamta(conn, arende_id)


def _en_gang(conn, arende_id, kolumn, redan, kraver=None, saknas=None):
    """Ett steg görs en gång, och i ordning: datumet för ett gjort steg skrivs inte över (granskningen 2026-11-11, F21).
    kraver: kolumnen som måste vara satt först."""
    k = conn.execute("SELECT * FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
    if k is None:
        raise LookupError("klagomålet finns inte")
    if kraver and not k[kraver]:
        raise Last(saknas)
    if k[kolumn]:
        raise Last(redan)
    return k


def yttrande_inkommet(conn, arende_id, aktor=("ANVANDARE", None), nar=None, text="", muntligt=False):
    """Rektors yttrande har kommit in. Yttrandet är en text som styrelsen läser tvättad (K1, genomgången 2026-11-15:
    förut var det en knapp, och en uppladdad fil går inte att öppna för styrelsen). Svar på alla frågor räcker också.
    muntligt=True: muntligt yttrande antecknat av styrelsen, registratorn eller AI (beslut av användaren 2026-12-15)."""
    _en_gang(conn, arende_id, "yttrande_at", "Yttrandet är redan registrerat som inkommet.",
             kraver="yttrande_begart_at", saknas="Begär yttrandet från rektorn först.")
    text = (text or "").strip()[:5000]
    if muntligt:
        if not text:
            raise Fel("Skriv sammanfattningen av rektorns muntliga yttrande.", "yttrande_text")
    elif not text:
        fragor = conn.execute("SELECT svar FROM klagomal_fraga WHERE arende_id = ?", (arende_id,)).fetchall()
        besvarade = [f for f in fragor if (f["svar"] or "").strip()]
        if not fragor or not besvarade:
            raise Fel("Skriv yttrandet, eller svara på styrelsens frågor.", "yttrande_text")
        if len(besvarade) < len(fragor):
            raise Fel("Svara på alla styrelsens frågor, eller skriv yttrandet i textrutan.", "yttrande_text")
    if text:
        _satt(conn, arende_id, "yttrande_text", text, aktor, i_loggen="sparat")
    if muntligt:
        ant_av = int(aktor[1]) if aktor[0] == "ANVANDARE" and str(aktor[1] or "").isdecimal() else None
        with conn:
            conn.execute("UPDATE klagomal SET yttrande_muntligt = 1, yttrande_antecknat_av = ? WHERE arende_id = ?",
                         (ant_av, arende_id))
            logg(conn, aktor[0], "UPDATE", "klagomal", arende_id,
                 efter=json.dumps({"yttrande_muntligt": 1}, ensure_ascii=False),
                 orsak="Muntligt yttrande från rektor antecknat", aktor_id=aktor[1])
    _satt(conn, arende_id, "yttrande_at", nar or _nu().isoformat(), aktor,
          orsak="Muntligt yttrande från rektor inkommet" if muntligt else "Rektors yttrande inkommet")
    if not notifiera_styrelsen_om_klar(conn, arende_id):
        _notis_registrator_tvatt(conn, arende_id)
    return hamta(conn, arende_id)


def beslut(conn, arende_id, typ, motivering="", aktor=("ANVANDARE", None), beslutsform="", protokoll="", senast=""):
    """Styrelsens beslut: inga brister, eller brist konstaterad med uppdrag att åtgärda (4 kap. 7 §). Beslutet går att
    ändra tills klaganden har fått beskedet. Sedan är det låst (beslut B4 2026-11-11). Hur beslutet fattades och datumet
    för återrapporten krävs, som i styrelsens bedömning i elevärenden (K3, K4, HA3)."""
    from .huvudman_ansvar import BESLUTSFORM
    if typ not in BESLUT:
        raise Fel("Välj ett beslut: inga brister, eller brist konstaterad.", "beslut_typ")
    if typ == "BRIST" and not (motivering or "").strip():
        raise Fel("Skriv vad bristen består i, så att rektorn vet vad som ska åtgärdas.", "beslut_motivering")
    if beslutsform not in BESLUTSFORM:
        raise Fel("Välj hur beslutet fattades.", "beslutsform")
    senast = _dag(senast, "atgard_senast") if typ == "BRIST" else None
    if typ == "BRIST" and (not senast or senast < _nu().date().isoformat()):
        raise Fel("Välj ett datum för återrapporten. Det ska vara i dag eller senare.", "atgard_senast")
    protokoll = " ".join(str(protokoll or "").split())[:100] or None
    rad = conn.execute("SELECT beslut_typ, aterkoppling_at, atgardad_at FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
    if rad is None:
        raise LookupError("klagomålet finns inte")
    if rad["aterkoppling_at"]:
        raise Last("Klaganden har fått beskedet. Beslutet går inte att ändra.")
    if rad["atgardad_at"]:
        raise Last("Rektorn har redan återrapporterat åtgärden. Beslutet går inte att ändra.")
    fore = rad["beslut_typ"]
    with conn:
        conn.execute("UPDATE klagomal SET beslut_typ = ?, beslut_motivering = ?, beslut_at = ?, beslutsform = ?, "
                     "beslut_protokoll = ?, atgard_senast = ?, beslut_av = ? WHERE arende_id = ?",
                     (typ, (motivering or "").strip(), _nu().isoformat(), beslutsform, protokoll, senast,
                      int(aktor[1]) if str(aktor[1] or "").isdigit() else None, arende_id))
        logg(conn, aktor[0], "UPDATE", "klagomal", arende_id,
             fore=json.dumps({"beslut_typ": fore}) if fore else None,
             efter=json.dumps({"beslut_typ": typ, "motivering": "i klagomålet" if (motivering or "").strip() else None,
                               "beslutsform": beslutsform, "atgard_senast": senast}, ensure_ascii=False),
             orsak="Beslut i klagomålet" if not fore else "Beslutet i klagomålet ändrat", aktor_id=aktor[1])
    if typ == "BRIST":
        till_rektorn(conn, arende_id, "klagomal_brist_beslut",
                     f"Styrelsen har konstaterat en brist i ett klagomål (återrapport senast {senast})",
                     ankare="#klagomal-atgard")
    return hamta(conn, arende_id)


def _klagande_epost(kontakt):
    """Plocka fram klagandens e-postadress ur klagomal.kontakt (visas aldrig för huvudmannen, regel H6)."""
    ep = _bara_epost(kontakt)
    if ep:
        return ep
    m = re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", str(kontakt or ""))
    return m.group(0) if m else ""


def _forslag_besked(conn, arende_id, k):
    """Förifylld beskedstext till klaganden efter styrelsens beslut (beslut av användaren 2026-12-16)."""
    if not k or not k.get("beslut_typ"):
        return ""
    a = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (arende_id,)).fetchone()
    h = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'").fetchone()
    hm = (h["varde"].strip() if h and h["varde"] else "Huvudman")
    nr = a["arende_nr"] if a else str(arende_id)
    rader = [
        "Hej,",
        "",
        f"Styrelsen ({hm}) har prövat ditt klagomål (ärende {nr}).",
        "",
        f"Beslut: {BESLUT[k['beslut_typ']]}.",
    ]
    mot = (k.get("beslut_motivering") or "").strip()
    if mot and mot != VANTAR:
        rader += ["", mot]
    if k["beslut_typ"] == "BRIST" and k.get("atgard_senast"):
        rader += ["", f"Rektorn har fått i uppdrag att åtgärda bristen och återrapportera senast {k['atgard_senast']}."]
    rader += ["", "Med vänlig hälsning,", hm]
    return "\n".join(rader)


def _notis_registrator_besked(conn, arende_id):
    """Meddela registratorn att styrelsens besked till klaganden finns sparat och ska skickas."""
    from .eht import _notis
    lank = f"/arenden/{arende_id}#klagomal"
    from .auth import roller_villkor
    villkor, params = roller_villkor("u", ("ADMIN",))
    with conn:
        for adm in conn.execute(f"SELECT u.id FROM anvandare u WHERE u.aktiv = 1 AND {villkor}", params).fetchall():
            _notis(conn, adm["id"], "ADMIN", "klagomal_besked_skicka", lank)


def aterkoppla(conn, arende_id, aktor=("ANVANDARE", None), nar=None, text="", satt="MANUELL"):
    """Klaganden får det skriftliga beskedet efter styrelsens beslut (4 kap. 8 § skollagen, beslut av användaren
    2026-12-16). satt: 'EPOST' (skicka automatiskt till klagandens e-post utan att visa adressen för styrelsen, med
    mjuk återgång till registratorn), 'REGISTRATOR' (spara och meddela registratorn), eller 'MANUELL'."""
    k = _en_gang(conn, arende_id, "aterkoppling_at", "Klaganden har redan fått beskedet.",
                 kraver="beslut_typ", saknas="Styrelsen har inte beslutat än. Beskedet ges efter beslutet.")
    satt = (satt or "MANUELL").strip().upper()
    if satt not in ("EPOST", "REGISTRATOR", "MANUELL"):
        raise Fel("Välj hur beskedet ska lämnas till klaganden.", "besked_satt")
    text = (text or "").strip()[:5000]
    if satt in ("EPOST", "REGISTRATOR") and not text:
        raise Fel("Skriv beskedet som ska skickas till klaganden.", "besked_text")
    a = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (arende_id,)).fetchone()
    nr = a["arende_nr"] if a else str(arende_id)
    faktiskt_satt = satt
    svar_text = "Klart. Klaganden har fått det skriftliga beskedet. Styrelsens beslut är sparat som handling."
    if satt == "EPOST":
        from . import epost as _epost
        ep = _klagande_epost(k["kontakt"])
        if ep and _epost.installd():
            fel = _epost.skicka(ep, f"Besked om klagomål {nr}", text, avsandare="Klagomål till huvudman")
            if fel:
                faktiskt_satt = "REGISTRATOR"
                svar_text = f"Beskedet är sparat, men mejlet kunde inte skickas ({fel}). Registratorn har fått en notis att skicka det."
            else:
                svar_text = "Klart. Beskedet är skickat via e-post till klaganden och beslutet är sparat som handling."
        else:
            faktiskt_satt = "REGISTRATOR"
            svar_text = "Beskedet är sparat. Klaganden saknar e-postadress (eller e-post är inte inställd), så registratorn har fått en notis att skicka det."
    elif satt == "REGISTRATOR":
        svar_text = "Klart. Beskedet är sparat och registratorn har fått en notis att skicka det till klaganden."

    tid = nar or _nu().isoformat()
    with conn:
        conn.execute(
            "UPDATE klagomal SET aterkoppling_at = ?, besked_text = ?, besked_satt = ? WHERE arende_id = ?",
            (tid, text or None, faktiskt_satt, arende_id),
        )
        # Varken beskedstext eller e-postadress skrivs i loggen (AGENTS.md avsnitt 5, F18).
        logg(conn, aktor[0], "UPDATE", "klagomal", arende_id,
             efter=json.dumps({"aterkoppling_at": tid, "besked_satt": faktiskt_satt, "har_text": bool(text)}, ensure_ascii=False),
             orsak="Skriftligt besked till klaganden", aktor_id=aktor[1])
    if faktiskt_satt == "REGISTRATOR":
        _notis_registrator_besked(conn, arende_id)
    return svar_text


def atgardad(conn, arende_id, aktor=("ANVANDARE", None), nar=None, text=""):
    """Rektorns återrapport: vad skolan har gjort, som text som styrelsen läser tvättad (K2: förut bara en knapp)."""
    k = _en_gang(conn, arende_id, "atgardad_at", "Åtgärden är redan återrapporterad.",
                 kraver="beslut_typ", saknas="Styrelsen har inte beslutat än.")
    if k["beslut_typ"] != "BRIST":
        raise Last("Styrelsen har inte konstaterat någon brist. Då finns inget att åtgärda.")
    text = (text or "").strip()[:5000]
    if not text:
        raise Fel("Skriv vad skolan har gjort.", "atgard_text")
    _satt(conn, arende_id, "atgard_text", text, aktor, i_loggen="sparad")
    _satt(conn, arende_id, "atgardad_at", nar or _nu().isoformat(), aktor, orsak="Rektorn har åtgärdat och återrapporterat")
    if not notifiera_styrelsen_om_klar(conn, arende_id):
        _notis_registrator_tvatt(conn, arende_id)


ATGARD_BEDOMNING = {"RACKER": "Räcker: bristen är åtgärdad", "RACKER_INTE": "Räcker inte: rektorn gör mer och återrapporterar igen"}


def atgard_bedomd(conn, arende_id, aktor=("ANVANDARE", None), bedomning="RACKER", kommentar=""):
    """Styrelsen bedömer återrapporten (4 kap. 7 §, HA6 i docs/plan/2026-11-15_huvudmannens_ansvar.md). Räcker: bristen
    är åtgärdad. Räcker inte (K2): styrelsen skriver varför, och rektorn får steget tillbaka och återrapporterar igen."""
    if bedomning not in ATGARD_BEDOMNING:
        raise Fel("Välj Räcker eller Räcker inte.", "bedomning")
    _en_gang(conn, arende_id, "atgard_bedomd_at", "Styrelsen har redan bedömt att bristen är åtgärdad.",
             kraver="atgardad_at", saknas="Rektorn har inte återrapporterat åtgärden än.")
    if bedomning == "RACKER":
        _satt(conn, arende_id, "atgard_bedomd_at", _nu().isoformat(), aktor, orsak="Styrelsen bedömer att bristen är åtgärdad")
        return
    kommentar = (kommentar or "").strip()[:2000]
    if not kommentar:
        raise Fel("Skriv vad som saknas, så att rektorn vet vad mer som ska göras.", "atgard_kommentar")
    with conn:
        conn.execute("UPDATE klagomal SET atgardad_at = NULL, atgard_kommentar = ? WHERE arende_id = ?", (kommentar, arende_id))
        logg(conn, aktor[0], "UPDATE", "klagomal", arende_id, efter=json.dumps({"atgard_bedomning": "RACKER_INTE"}),
             orsak="Styrelsen bedömer att åtgärden inte räcker", aktor_id=aktor[1])
    till_rektorn(conn, arende_id, "klagomal_atgard_racker_inte",
                 "Styrelsen bedömer att åtgärden i ett klagomål inte räcker", ankare="#klagomal")


def till_rektorn(conn, arende_id, skal, amne, ankare="#klagomal"):
    """Rektorn får veta att styrelsen begärt yttrande, ställt en fråga eller beslutat om brist: notis + mejl med bara länken."""
    from .eht import _notis, _mejla, _lank
    lank = f"/arenden/{arende_id}{ankare}"
    from .auth import roller_villkor
    villkor, params = roller_villkor("u", ("BESLUTSFATTARE",))
    rektorer = conn.execute(f"SELECT u.id, u.epost FROM anvandare u WHERE u.aktiv = 1 AND {villkor}", params).fetchall()
    with conn:
        for r in rektorer:
            _notis(conn, r["id"], "BESLUTSFATTARE", skal, lank)
    for r in rektorer:
        if r["epost"]:
            _mejla(r["epost"], amne, f"{amne}.\n\nLogga in och läs: {_lank(lank)}\n\nAv hänsyn till sekretessen står inga namn i mejlet.",
                   "Klagomål till huvudman")


def _notis_registrator_tvatt(conn, arende_id):
    """Registratorn får en notis när ny text i klagomålet väntar på godkännande innan styrelsen ser den."""
    from .eht import _notis
    lank = f"/arenden/{arende_id}#klagomal-tvatt"
    from .auth import roller_villkor
    villkor, params = roller_villkor("u", ("ADMIN",))
    with conn:
        for adm in conn.execute(f"SELECT u.id FROM anvandare u WHERE u.aktiv = 1 AND {villkor}", params).fetchall():
            _notis(conn, adm["id"], "ADMIN", "klagomal_tvatt_vantar", lank)


def notifiera_styrelsen_om_klar(conn, arende_id):
    """Skicka yttrande-/återrapportnotis till styrelsen först när texten är godkänd och synlig för styrelsen.
    Returnerar True om all text nu är synlig för styrelsen, False om den fortfarande väntar på tvätt/godkännande."""
    if tvattad(conn, arende_id)[1]:
        return False
    k = hamta(conn, arende_id)
    if not k:
        return True
    lank = f"/klagomal/{arende_id}"
    # Sidan lovar ett meddelande när klagomålet går att läsa (P4, 2026-12-22): en gång, och inte sent i processen.
    if not k.get("yttrande_begart_at") and not k.get("beslut_typ") and not conn.execute(
            "SELECT 1 FROM notis WHERE roll = 'HUVUDMAN' AND skal = 'klagomal_lasbart' AND lank = ? LIMIT 1", (lank,)).fetchone():
        till_styrelsen(conn, arende_id, "klagomal_lasbart", "Ett klagomål till huvudman går nu att läsa")
    if k.get("yttrande_at"):
        redan = conn.execute(
            "SELECT 1 FROM notis WHERE roll = 'HUVUDMAN' AND skal = 'klagomal_yttrande' AND lank = ? LIMIT 1",
            (lank,),
        ).fetchone()
        if not redan:
            till_styrelsen(conn, arende_id, "klagomal_yttrande", "Rektorns yttrande i ett klagomål finns att läsa")
    if k.get("atgardad_at"):
        redan_a = conn.execute(
            "SELECT 1 FROM notis WHERE roll = 'HUVUDMAN' AND skal = 'klagomal_atgardad' AND lank = ? "
            "AND ts >= ? LIMIT 1",
            (lank, str(k["atgardad_at"])[:19]),
        ).fetchone()
        if not redan_a:
            till_styrelsen(conn, arende_id, "klagomal_atgardad", "Rektorn har återrapporterat åtgärden i ett klagomål")
    return True


def till_styrelsen(conn, arende_id, skal, amne):
    """Styrelsen får veta att något har hänt i ett klagomål: en notis och ett mejl med bara länken (HA6)."""
    from .eht import _notis, _mejla, _lank, huvudman_mottagare
    lank = f"/klagomal/{arende_id}"
    from .auth import roller_villkor
    villkor, params = roller_villkor("u", ("HUVUDMAN",))
    with conn:
        for h in conn.execute(f"SELECT u.id FROM anvandare u WHERE u.aktiv = 1 AND {villkor}", params).fetchall():
            _notis(conn, h["id"], "HUVUDMAN", skal, lank)
    for a in huvudman_mottagare(conn):
        _mejla(a, amne, f"{amne}.\n\nLogga in och läs: {_lank(lank)}\n\nAv hänsyn till sekretessen står inga namn i mejlet.",
               "Klagomål till huvudman")


def beslut_handling(conn, store, arende_id, user):
    """Styrelsens beslut blir en upprättad handling när klaganden får beskedet (TF 2 kap. 10 §: ett beslut är upprättat
    när det har expedierats; HA6). Förut fanns beslutet bara som kolumner. Ett alias i motiveringen blir namnet (H9)."""
    from .overklagande import _upprattad
    from .service import pdf_fran_markdown
    from .huvudman_ansvar import alias_till_namn
    k = hamta(conn, arende_id)
    if not k or not k["beslut_typ"] or k.get("beslut_handling_id"):
        return None
    from .huvudman_ansvar import BESLUTSFORM
    a = conn.execute("SELECT arende_nr, rubrik FROM arende WHERE id = ?", (arende_id,)).fetchone()
    h = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'").fetchone()
    # Vad klagomålet gäller, vem som beslutade och hur (K4, genomgången 2026-11-15: förut stod bara "Registrerat av"
    # och namnet på den som klickade på beskedet).
    md = [f"# Styrelsens beslut i klagomål {a['arende_nr']}", "", f"Klagomålet gäller: {a['rubrik']}", "",
          f"Beslut: {BESLUT[k['beslut_typ']]}", ""]
    if (k["beslut_motivering"] or "").strip():
        md += ["## Motivering", "", alias_till_namn(conn, arende_id, k["beslut_motivering"].strip()), ""]
    if (k.get("besked_text") or "").strip():
        md += ["## Skriftligt besked till klaganden", "", alias_till_namn(conn, arende_id, k["besked_text"].strip()), ""]
    if k["beslut_typ"] == "BRIST" and k.get("atgard_senast"):
        md += [f"Rektorn åtgärdar bristen och återrapporterar senast {k['atgard_senast']} till styrelsen.", ""]
    form_ = BESLUTSFORM.get(k.get("beslutsform") or "")
    if form_:
        md += [(f"{h['varde'].rstrip('.')}. " if h and h["varde"] else "") + form_
               + (f", {k['beslut_protokoll']}" if k.get("beslut_protokoll") else "") + ".", ""]
    md += [f"Beslutat {str(k['beslut_at'] or '')[:10]}. Klaganden fick beskedet {str(k['aterkoppling_at'] or '')[:10]}."]
    # "Införd av" bara när någon annan än styrelsen förde in beslutet (HB2).
    av = conn.execute("SELECT namn, roll FROM anvandare WHERE id = ?", (k["beslut_av"],)).fetchone() if k.get("beslut_av") else None
    if av and av["roll"] != "HUVUDMAN":
        md += ["", f"Införd av {av['namn']} för styrelsen."]
    data = pdf_fran_markdown("\n".join(md), sidfot=f"Styrelsens beslut · {a['arende_nr']}")
    beskr = f"Styrelsens beslut i klagomål {a['arende_nr']}"
    hid = _upprattad(conn, store, user, arende_id, data, f"beslut_styrelsen_{a['arende_nr']}.pdf",
                     beskr,
                     process_kod="1.1", handlingstyp="Protokoll och beslut (styrelse, utskott, arbetsgrupper)")
    rad_an = conn.execute("SELECT anonym FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
    try:
        kopia = json.loads(rad_an["anonym"]) if rad_an and rad_an["anonym"] else {}
    except ValueError:
        kopia = {}
    ks = _karta_summa(conn, arende_id)
    kopia[f"d{hid}"] = {"h": _summa(beskr, ks), "t": beskr, "g": user["id"]}
    with conn:
        conn.execute("UPDATE klagomal SET beslut_handling_id = ?, anonym = ? WHERE arende_id = ?",
                     (hid, json.dumps(kopia, ensure_ascii=False), arende_id))
        logg(conn, "ANVANDARE", "UPDATE", "klagomal", arende_id, efter=json.dumps({"beslut_handling_id": hid}),
             orsak="Styrelsens beslut sparat som handling", aktor_id=str(user["id"]))
    return hid


def jav_kontrollera(conn, arende_id, aktor=("ANVANDARE", None)):
    """Jävet är kontrollerat. Antecknas också när svaret är att ingen ledamot har jäv."""
    _satt(conn, arende_id, "jav_kontrollerat_at", _nu().isoformat(), aktor, orsak="Jäv kontrollerat")


def jav_lagg_till(conn, arende_id, namn, skal, aktor=("ANVANDARE", None)):
    """En ledamot som inte deltar i beredning eller beslut, och varför."""
    k = hamta(conn, arende_id)
    if k is None:
        raise LookupError("klagomålet finns inte")
    namn, skal = (namn or "").strip(), (skal or "").strip()
    if not namn:
        raise Fel("Skriv namnet på den som inte deltar.", "namn")
    lista = k["jav_lista"] + [{"namn": namn[:120], "skal": skal[:300]}]
    _satt(conn, arende_id, "jav", json.dumps(lista, ensure_ascii=False), aktor, orsak="Jäv antecknat",
          i_loggen=f"{len(lista)} antecknade")
    _satt(conn, arende_id, "jav_kontrollerat_at", _nu().isoformat(), aktor, orsak="Jäv kontrollerat")


def jav_ta_bort(conn, arende_id, index, aktor=("ANVANDARE", None)):
    k = hamta(conn, arende_id)
    if k is None:
        raise LookupError("klagomålet finns inte")
    lista = k["jav_lista"]
    if not (0 <= index < len(lista)):
        raise LookupError("posten finns inte")
    lista.pop(index)
    _satt(conn, arende_id, "jav", json.dumps(lista, ensure_ascii=False), aktor, orsak="Jäv borttaget",
          i_loggen=f"{len(lista)} antecknade")


def fraga_lagg_till(conn, arende_id, text, aktor=("ANVANDARE", None)):
    """En numrerad fråga till rektor (a, b, c ...), som i underlaget till styrelsen."""
    text = (text or "").strip()
    if not text:
        raise Fel("Skriv frågan.", "text")
    # Nästa bokstav efter den högsta som finns: räknat från antalet fick två frågor samma bokstav efter en borttagning.
    nrs = [r[0] for r in conn.execute("SELECT nr FROM klagomal_fraga WHERE arende_id = ?", (arende_id,))]
    bokstaver = [x for x in nrs if len(x) == 1 and "a" <= x <= "z"]
    tal = [int(x) for x in nrs if x.isdecimal()]
    if tal or (bokstaver and max(bokstaver) == "z"):
        nr = str(max(tal + [26]) + 1)
    else:
        nr = chr(ord(max(bokstaver)) + 1) if bokstaver else "a"
    with conn:
        fid = conn.execute("INSERT INTO klagomal_fraga (arende_id, nr, text) VALUES (?, ?, ?)",
                           (arende_id, nr, text[:1000])).lastrowid
        logg(conn, aktor[0], "CREATE", "klagomal_fraga", fid,
             efter=json.dumps({"arende_id": arende_id, "nr": nr}, ensure_ascii=False), aktor_id=aktor[1])
    rad = conn.execute("SELECT yttrande_begart_at FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
    if rad and rad["yttrande_begart_at"]:
        till_rektorn(conn, arende_id, "klagomal_ny_fraga", "Styrelsen har lagt till en ny fråga i ett klagomål",
                     ankare="#klagomal-fragor")
    return nr


def fraga_svara(conn, arende_id, fraga_id, svar, aktor=("ANVANDARE", None)):
    svar = (svar or "").strip()
    with conn:
        if not conn.execute("UPDATE klagomal_fraga SET svar = ?, svar_at = ? WHERE id = ? AND arende_id = ?",
                            (svar, _nu().isoformat(), fraga_id, arende_id)).rowcount:
            raise LookupError("frågan finns inte")
        logg(conn, aktor[0], "UPDATE", "klagomal_fraga", fraga_id,
             efter=json.dumps({"arende_id": arende_id, "svar": "sparat" if svar else "tomt"}, ensure_ascii=False),
             aktor_id=aktor[1])


def fraga_ta_bort(conn, arende_id, fraga_id, aktor=("ANVANDARE", None)):
    with conn:
        if not conn.execute("DELETE FROM klagomal_fraga WHERE id = ? AND arende_id = ?", (fraga_id, arende_id)).rowcount:
            raise LookupError("frågan finns inte")
        logg(conn, aktor[0], "DELETE", "klagomal_fraga", fraga_id, fore=json.dumps({"arende_id": arende_id}),
             aktor_id=aktor[1])


def handelse(conn, arende_id, datum, text, handling_id=None, aktor=("ANVANDARE", None)):
    """En rad i kronologin, utöver handlingarna i ärendet."""
    if not (text or "").strip():
        raise Fel("Skriv vad som hände.", "text")
    datum = _dag(datum, "datum") or _nu().date().isoformat()
    with conn:
        hid = conn.execute("INSERT INTO klagomal_handelse (arende_id, datum, text, handling_id, skapad_at) "
                           "VALUES (?, ?, ?, ?, ?)",
                           (arende_id, datum, text.strip()[:500], handling_id, _nu().isoformat())).lastrowid
        logg(conn, aktor[0], "CREATE", "klagomal_handelse", hid,
             efter=json.dumps({"arende_id": arende_id, "datum": datum}, ensure_ascii=False), aktor_id=aktor[1])


def handelse_ta_bort(conn, arende_id, handelse_id, aktor=("ANVANDARE", None)):
    """Ta bort en rad som skrevs fel i kronologin. Handlingarna i ärendet står kvar: de är inga antecknade händelser."""
    with conn:
        if not conn.execute("DELETE FROM klagomal_handelse WHERE id = ? AND arende_id = ?",
                            (handelse_id, arende_id)).rowcount:
            raise LookupError("händelsen finns inte")
        logg(conn, aktor[0], "DELETE", "klagomal_handelse", handelse_id, fore=json.dumps({"arende_id": arende_id}),
             aktor_id=aktor[1])


def kronologi(conn, arende_id):
    """Datum och händelse: handlingar i ärendet och de antecknade händelserna, i tidsordning."""
    from .service import diarienummer
    rader = []
    a = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (arende_id,)).fetchone()
    for h in conn.execute(
            "SELECT id, lopnr, COALESCE(inkom_at, upprattad_at) AS datum, beskrivning, riktning FROM handling "
            "WHERE arende_id = ? AND gallrad_at IS NULL AND makulerad_at IS NULL", (arende_id,)):
        rader.append({"datum": (h["datum"] or "")[:10], "text": h["beskrivning"] or "Handling",
                      "kalla": h["beskrivning"] or "", "handling_id": h["id"],
                      "diarienr": diarienummer(h["lopnr"], a["arende_nr"] if a else None)})
    for e in conn.execute("SELECT * FROM klagomal_handelse WHERE arende_id = ?", (arende_id,)):
        rader.append({"datum": (e["datum"] or "")[:10], "text": e["text"], "handling_id": e["handling_id"],
                      "diarienr": "", "handelse_id": e["id"]})
    return sorted(rader, key=lambda r: (r["datum"] or "", r["text"]))


def lage(conn, arende_id):
    """Stegen med läge: (nyckel, text, vem, klar, datum)."""
    k = hamta(conn, arende_id)
    if k is None:
        return []
    ut = []
    for nyckel, text, vem, villkor in STEG:
        if nyckel == "emot":
            klar, datum = True, k["inkom_at"]
        elif nyckel == "beredare":
            # Beredaren är en person, inte ett datum: steget är klart när någon är utsedd.
            klar, datum = bool(k["beredare_id"]), None
        elif nyckel == "jav":
            # Jäv är kontrollerat när någon har kvitterat det, också när svaret blev "inget jäv".
            klar, datum = bool(k["jav_kontrollerat_at"]), k["jav_kontrollerat_at"]
        elif nyckel == "underlag":
            # Underlaget är en handling, inte ett datum.
            klar, datum = bool(k["underlag_handling_id"]), None
        elif nyckel in ("atgard", "atgard_bedomd"):
            if k.get("beslut_typ") != "BRIST":
                continue  # bara när styrelsen har konstaterat en brist
            klar, datum = bool(k[villkor]), k[villkor]
        elif nyckel == "avsluta":
            datum = conn.execute("SELECT avslutad_at FROM arende WHERE id = ?", (arende_id,)).fetchone()[0]
            klar = bool(datum)
        else:
            klar, datum = bool(k[villkor]), k[villkor]
        ut.append((nyckel, text, vem, klar, datum))
    return ut


def nasta_steg(conn, arende_id):
    laget = lage(conn, arende_id)
    for n, (nyckel, text, vem, klar, _datum) in enumerate(laget):
        # Beredaren är valfri: steget hoppas över när ett senare steg är klart. Kvittensen och jävet hoppas aldrig över.
        if not klar and not (nyckel == "beredare" and any(s[3] for s in laget[n + 1:])):
            return nyckel, text, vem
    return None, None, None


def att_gora_rektor(conn):
    """Klagomål där rektorn har något att göra: yttrandet till styrelsen, eller att åtgärda en brist."""
    ut = []
    for r in conn.execute(
            "SELECT a.id, a.arende_nr, a.oppnad_at, k.yttrande_begart_at, k.yttrande_at, k.yttrande_senast, "
            "k.beslut_typ, k.atgardad_at, k.atgard_senast, k.atgard_kommentar, k.vad FROM klagomal k JOIN arende a ON a.id = k.arende_id "
            "WHERE a.status <> 'AVSLUTAD' AND a.typ = 'KLAGOMAL' ORDER BY a.id"):
        if r["yttrande_begart_at"] and not r["yttrande_at"]:
            ut.append({"arende_id": r["id"], "arende_nr": r["arende_nr"], "sort": "Yttrande",
                       "text": "Rektors yttrande till styrelsen", "senast": r["yttrande_senast"],
                       "sedan": r["yttrande_begart_at"], "lank": f"/arenden/{r['id']}#klagomal-fragor"})  # rektorn svarar där
        elif r["beslut_typ"] == "BRIST" and not r["atgardad_at"]:
            ut.append({"arende_id": r["id"], "arende_nr": r["arende_nr"], "sort": "Åtgärda",
                       "text": ("Styrelsen bedömer att åtgärden inte räcker. Gör mer och återrapportera igen"
                                if r["atgard_kommentar"] else "Åtgärda det styrelsen har beslutat och återrapportera"),
                       "senast": r["atgard_senast"],
                       "sedan": r["oppnad_at"], "lank": f"/arenden/{r['id']}#klagomal"})
        elif r["yttrande_at"] and conn.execute(
                "SELECT 1 FROM klagomal_fraga WHERE arende_id = ? AND TRIM(COALESCE(svar, '')) = '' LIMIT 1",
                (r["id"],)).fetchone():
            ut.append({"arende_id": r["id"], "arende_nr": r["arende_nr"], "sort": "Följdfråga",
                       "text": "Styrelsen har ställt en följdfråga — svara på den",
                       "senast": None, "sedan": r["yttrande_at"], "lank": f"/arenden/{r['id']}#klagomal-fragor"})
    return ut


# --- Det huvudmannen ser: tvättad text (användaren 2026-11-12, docs/plan/2026-11-12_huvudmannen_anonymt.md) ----------
# Huvudmannen ser aldrig namn eller fritext som inte är tvättad (regel H1). Varje text i klagomålet tvättas i två steg
# (eht_anonym.tvatta_texter, regel H5) och sparas i klagomal.anonym tillsammans med en kontrollsumma av originalet och
# namnkartan. Ändras originalet, eller läggs en deltagare till, stämmer summan inte längre: då visas texten inte
# förrän den är tvättad igen. Originalet ändras aldrig, och alla andra roller ser det som förut (regel H9).
VANTAR = "Texten kontrolleras innan den visas."


def _kallor(conn, arende_id):
    """Klagomålets fritext som huvudmannen ska kunna läsa: [(nyckel, etikett, text)]. Inte hur klaganden nås (aldrig för
    huvudmannen, regel H6) och inte ledamöternas namn i jävet (styrelsens egna, regel H7)."""
    k = hamta(conn, arende_id)
    a = conn.execute("SELECT rubrik FROM arende WHERE id = ?", (arende_id,)).fetchone()
    ut = [("rubrik", "Rubrik", a["rubrik"]), ("vad", "Vad klagomålet gäller", k["vad"]), ("enhet", "Enhet", k["enhet"]),
          ("arskurs", "Årskurs", k["arskurs"]), ("motivering", "Beslutets motivering", k["beslut_motivering"]),
          ("besked", "Skriftligt besked till klaganden", k.get("besked_text")),
          ("yttrande", "Rektors yttrande", k.get("yttrande_text")), ("atgard", "Rektors återrapport", k.get("atgard_text")),
          ("atgard_kommentar", "Styrelsens bedömning av återrapporten", k.get("atgard_kommentar")),
          ("protokoll", "Protokoll", k.get("beslut_protokoll"))]  # fritext, tvättas som de andra (säkerhetsgranskningen pass 03)
    for item in k.get("klagomal_texter", []):
        ut.append((f"t{item['id']}", f"Klagomålstext ({item['beskrivning']})", item["text"]))
    for i, j in enumerate(k["jav_lista"]):
        ut.append((f"j{i}", "Jäv, skäl", j.get("skal")))
    for f in k["fragor"]:
        ut += [(f"f{f['id']}.text", "Fråga till rektor", f["text"]), (f"f{f['id']}.svar", "Rektorns svar", f["svar"])]
    for e in conn.execute("SELECT id, text FROM klagomal_handelse WHERE arende_id = ? ORDER BY id", (arende_id,)):
        ut.append((f"h{e['id']}", "Händelse", e["text"]))
    for h in conn.execute("SELECT id, beskrivning FROM handling WHERE arende_id = ? AND gallrad_at IS NULL "
                          "AND makulerad_at IS NULL ORDER BY id", (arende_id,)):
        ut.append((f"d{h['id']}", "Handling", h["beskrivning"]))
    return [(n, e, str(v)) for n, e, v in ut if str(v or "").strip()]


def _summa(text, karta_summa):
    import hashlib
    return hashlib.sha256((karta_summa + "\x00" + text).encode("utf-8")).hexdigest()[:32]


def _karta(conn, arende_id):
    """Namnkartan för ärendet och dess kontrollsumma. Summan gäller ärendets egna deltagare: en ny deltagare, eller ett
    nytt alias, gör att texterna tvättas om. Ett nytt namn i skolregistret gör det inte (då skulle varje synkning av
    registret dölja all text i alla klagomål tills den var tvättad igen); sådana namn tar AI-stödets steg."""
    from . import eht_anonym
    return eht_anonym.alias_karta(conn, arende_id), _karta_summa(conn, arende_id)


def _karta_summa(conn, arende_id):
    """Kontrollsumman i _karta(), utan att läsa hela skolregistret (P7: listorna gör det för varje klagomål)."""
    import hashlib
    from . import eht_anonym
    # Klassnamnen ur registret ([klass], K13) räknas inte heller: de byts i tvattad() utan AI-stödet, så att en ändring
    # i registret inte döljer texterna tills de är tvättade igen (granskningen 2026-11-18).
    egna = sorted(eht_anonym.egna_alias(conn, arende_id).items())
    return hashlib.sha256(json.dumps(egna, ensure_ascii=False).encode("utf-8")).hexdigest()


def tvattad(conn, arende_id, godkand=True):
    """({nyckel: tvättad text, eller None när texten väntar på kontroll}, väntar något?) för klagomålets texter.
    godkand: en tvättad text räknas först när registratorn har godkänt den ("g", säkerhetsgranskningen pass 03,
    punkt 39). godkand=False: bara om AI-stödet har tvättat den (för tvätten själv)."""
    r = conn.execute("SELECT anonym FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
    try:
        kopia = json.loads(r["anonym"]) if r and r["anonym"] else {}
    except ValueError:
        kopia = {}
    from .eht_anonym import utan_klass_och_kon
    ks = _karta_summa(conn, arende_id)
    ut = {}
    for nyckel, _e, text in _kallor(conn, arende_id):
        rad = kopia.get(nyckel) or {}
        ut[nyckel] = rad.get("t") if rad.get("h") == _summa(text, ks) and (rad.get("g") or not godkand) else None
    # Ett klassnamn ur registret byts här, också i en tvätt från före K13 (granskningen 2026-11-18).
    return utan_klass_och_kon(conn, ut), any(v is None for v in ut.values())


async def anonymisera(conn, arende_id, llm=None):
    """Tvätta klagomålets texter för huvudmannen. Sant när allt är tvättat, falskt när AI-stödet inte svarade (då görs
    det senare: nästa ändring, nästa gång huvudmannen öppnar sidan, eller agentens slinga)."""
    from . import eht_anonym
    if not conn.execute("SELECT 1 FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone() or not finns(conn, arende_id):
        return False
    if not tvattad(conn, arende_id, godkand=False)[1]:
        return True
    kallor = _kallor(conn, arende_id)
    karta, ks = _karta(conn, arende_id)
    ny = await eht_anonym.tvatta_texter(kallor, karta, llm, vad="ett klagomål till skolans huvudman",
                                        skydd=eht_anonym.huvudmannens_namn(conn))
    if ny is None:
        return False
    # Texterna kan ha ändrats medan AI-stödet arbetade, och en annan tvätt kan ha blivit klar under tiden (varje ändring
    # startar en). Spara därför bara det som stämmer med texten nu, och behåll det som redan är sparat och stämmer: en
    # äldre tvätt skriver aldrig över en nyare (demon 2026-11-12).
    egen = {_summa(text, ks): {"h": _summa(text, ks), "t": ny[n]} for n, _e, text in kallor}
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")  # ingen annan skriver mellan läsningen och skrivningen
        rad = conn.execute("SELECT anonym FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
        sparad = json.loads((rad[0] if rad else None) or "{}")
        ks_nu = _karta_summa(conn, arende_id)
        kopia = {}
        for n, _e, text in _kallor(conn, arende_id):
            h = _summa(text, ks_nu)
            if (sparad.get(n) or {}).get("h") == h:
                kopia[n] = sparad[n]
            elif h in egen:
                kopia[n] = egen[h]
        conn.execute("UPDATE klagomal SET anonym = ?, anonym_at = ? WHERE arende_id = ?",
                     (json.dumps(kopia, ensure_ascii=False), _nu().isoformat(timespec="seconds"), arende_id))
        logg(conn, "AI", "UPDATE", "klagomal", arende_id, efter=json.dumps({"anonymiserad": len(kopia)}),
             kanal="anonym", aktor_id="AI")
    return True


async def vantande_anonym(conn, llm=None, max_antal=3):
    """Öppna klagomål med text som väntar på kontroll (agentens slinga). Returnerar antalet som blev klara."""
    klara = 0
    for (aid,) in conn.execute("SELECT k.arende_id FROM klagomal k JOIN arende a ON a.id = k.arende_id "
                               "WHERE a.typ = ? ORDER BY k.arende_id DESC", (TYP,)).fetchall():
        if klara >= max_antal:
            break
        if tvattad(conn, aid, godkand=False)[1] and await anonymisera(conn, aid, llm):
            klara += 1
    return klara


def att_godkanna(conn, arende_id):
    """Texterna som AI-stödet har tvättat men som registratorn inte har godkänt än: [{nyckel, etikett, original,
    tvattad}]. Styrelsen ser dem först när de är godkända (säkerhetsgranskningen pass 03, punkt 39)."""
    r = conn.execute("SELECT anonym FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
    kopia = json.loads(r["anonym"]) if r and r["anonym"] else {}
    ks = _karta_summa(conn, arende_id)
    ut = []
    for nyckel, etikett, text in _kallor(conn, arende_id):
        rad = kopia.get(nyckel) or {}
        if rad.get("h") == _summa(text, ks) and not rad.get("g"):
            ut.append({"nyckel": nyckel, "etikett": etikett, "original": text, "tvattad": rad.get("t") or ""})
    return ut


def godkann_summa(rader):
    import hashlib
    return hashlib.sha256(json.dumps([(r["nyckel"], r["tvattad"]) for r in rader], ensure_ascii=False)
                          .encode("utf-8")).hexdigest()[:32]


def godkann_tvatt(conn, arende_id, user, summa, dolj=""):
    """Registratorn har läst de tvättade texterna (att_godkanna) och godkänner dem. Med dolj tas orden bort ur alla
    tvättade texter i klagomålet; en text som ändras ska läsas och godkännas igen. True när texterna är godkända."""
    from .eht_anonym import Andrad, BORTTAGET, KLASS, _rensare, dolj_lista
    rader = att_godkanna(conn, arende_id)
    if summa != godkann_summa(rader):
        raise Andrad("Texterna har ändrats sedan du öppnade sidan. Läs dem igen innan du godkänner dem.")
    ord_ = dolj_lista(dolj)
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        kopia = json.loads((conn.execute("SELECT anonym FROM klagomal WHERE arende_id = ?", (arende_id,))
                            .fetchone()[0]) or "{}")
        if ord_:
            karta, _ks = _karta(conn, arende_id)
            rensa = _rensare(ord_, set(karta.values()) | {KLASS, BORTTAGET, "[namn]"})
            for rad in kopia.values():
                ny = rensa(rad.get("t") or "")
                if ny != rad.get("t"):
                    rad["t"] = ny
                    rad.pop("g", None)
        else:
            for r in rader:
                kopia[r["nyckel"]]["g"] = user["id"]
        conn.execute("UPDATE klagomal SET anonym = ? WHERE arende_id = ?", (json.dumps(kopia, ensure_ascii=False), arende_id))
        logg(conn, "ANVANDARE", "UPDATE", "klagomal", arende_id,
             efter=json.dumps({"anonym_dolt": len(ord_)} if ord_ else {"anonym_godkand": len(rader)}),
             kanal="anonym", aktor_id=str(user["id"]))
    return not ord_


def att_godkanna_alla(conn):
    """Klagomål med tvättad text som väntar på registratorn (Väntar på dig). Också avslutade: styrelsen läser dem."""
    ut = []
    for r in conn.execute("SELECT a.id, a.arende_nr FROM klagomal k JOIN arende a ON a.id = k.arende_id "
                          "WHERE a.typ = ? AND k.anonym IS NOT NULL ORDER BY a.id", (TYP,)):
        n = len(att_godkanna(conn, r["id"]))
        if n:
            ut.append({"id": r["id"], "arende_nr": r["arende_nr"], "antal": n})
    return ut


def _for_huvudmannen(conn, arende_id, k, kron):
    """Klagomålet och kronologin som huvudmannen ser dem: tvättad text, eller VANTAR. Aldrig kontaktuppgiften, och
    ingen väg till handlingarnas filer. Returnerar (k, kronologi, väntar något?)."""
    tv, vantar = tvattad(conn, arende_id)

    def t(nyckel, original):
        if not str(original or "").strip():
            return ""
        return tv.get(nyckel) if tv.get(nyckel) is not None else VANTAR
    k = dict(k)
    k.update(vad=t("vad", k["vad"]), enhet=t("enhet", k["enhet"]), arskurs=t("arskurs", k["arskurs"]), kontakt="",
             beslut_motivering=t("motivering", k["beslut_motivering"]), besked_text=t("besked", k.get("besked_text")),
             yttrande_text=t("yttrande", k.get("yttrande_text")),
             atgard_text=t("atgard", k.get("atgard_text")), atgard_kommentar=t("atgard_kommentar", k.get("atgard_kommentar")),
             beslut_protokoll=t("protokoll", k.get("beslut_protokoll")))
    k["klagomal_texter"] = [{**x, "beskrivning": t(f"d{x['id']}", x["beskrivning"]) or "Klagomål",
                             "text": t(f"t{x['id']}", x["text"])} for x in k.get("klagomal_texter", [])]
    k["jav_lista"] = [{"namn": j["namn"], "skal": t(f"j{i}", j.get("skal"))} for i, j in enumerate(k["jav_lista"])]
    k["fragor"] = [{**f, "text": t(f"f{f['id']}.text", f["text"]), "svar": t(f"f{f['id']}.svar", f["svar"])}
                   for f in k["fragor"]]
    k["bilagor"] = [{**b, "beskrivning": t(f"d{b['id']}", b["beskrivning"]), "fil_id": None} for b in k["bilagor"]]
    if not k.get("underlag_anonymt"):
        k["underlag_fil_id"] = None  # ett underlag från före 2026-11-12 är byggt av otvättad text
    # En handling utan beskrivning heter "Handling": det ordet behöver ingen kontroll, och tvätten har ingen text för den.
    kron = [{**r, "text": t(f"h{r['handelse_id']}", r["text"]) if r.get("handelse_id")
             else (t(f"d{r['handling_id']}", r.get("kalla", r["text"])) or "Handling")} for r in kron]
    return k, kron, vantar


def avsluta(conn, arende_id, aktor=("ANVANDARE", None)):
    """Styrelsen avslutar klagomålet när inget hindrar (KR3). Last om det inte går."""
    from .service import arende_avsluta
    hinder = avslut_hinder(conn, arende_id)
    if hinder:
        raise Last(hinder + " Klagomålet avslutas när det är gjort.")
    arende_avsluta(conn, arende_id, None, aktor=aktor)


def avslut_hinder(conn, arende_id):
    """Varför klagomålet inte kan avslutas än, eller None. Ett klagomål är utrett och besvarat när styrelsen har
    beslutat och klaganden har fått beskedet, och en brist är åtgärdad (skollagen 4 kap. 7–8 §§; S3a i
    docs/plan/2026-11-13_sex_beslut.md)."""
    k = conn.execute("SELECT beslut_typ, aterkoppling_at, atgardad_at, atgard_bedomd_at FROM klagomal WHERE arende_id = ?",
                     (arende_id,)).fetchone()
    if k is None:
        return None
    if not k["beslut_typ"]:
        return "Styrelsen har inte beslutat i klagomålet än."
    if not k["aterkoppling_at"]:
        return "Klaganden har inte fått beskedet än."
    if k["beslut_typ"] == "BRIST" and not k["atgardad_at"]:
        return "Rektorn har inte åtgärdat bristen och återrapporterat än."
    if k["beslut_typ"] == "BRIST" and not k["atgard_bedomd_at"]:
        return "Styrelsen har inte bedömt att bristen är åtgärdad än."
    return None


def vy(conn, arende_id, roll):
    """Allt mallen _klagomal.html behöver, för ärendesidan och för huvudmannens sida. roll: användarens roll.
    Vem som ser vilket formulär följer STYRELSE, REKTOR och ALLA. I ett avslutat ärende, och för den som bara läser
    (revisorn), visas stegen och beslutet utan formulär."""
    from .huvudman_ansvar import BESLUTSFORM
    from . import epost as _epost
    k = hamta(conn, arende_id)
    a = conn.execute("SELECT arende_nr, rubrik, status FROM arende WHERE id = ?", (arende_id,)).fetchone()
    oppet = a["status"] != "AVSLUTAD"
    har_klagande_epost = bool(_klagande_epost(k.get("kontakt")))
    arende_rubrik = a["rubrik"] or ""
    kron, vantar, vantar_ai, vantar_registrator, personer = kronologi(conn, arende_id), False, False, False, []
    if roll == "HUVUDMAN":
        from . import eht_anonym
        tv_rub, _ = tvattad(conn, arende_id)
        arende_rubrik = tv_rub.get("rubrik") if tv_rub.get("rubrik") is not None else (VANTAR if arende_rubrik else "")
        k, kron, vantar = _for_huvudmannen(conn, arende_id, k, kron)
        vantar_ai = tvattad(conn, arende_id, godkand=False)[1] if vantar else False
        vantar_registrator = bool(vantar and not vantar_ai)
        personer = eht_anonym.arende_alias(conn, [arende_id])[arende_id]
    elif roll == "REVISOR":
        # P3-IMP-14: revisorn ser stegen och beslutet, aldrig fria fält med namn/personuppgifter.
        for f in ("vad", "arskurs", "enhet", "kontakt", "yttrande_text",
                  "beslut_motivering", "besked_text", "atgard_text", "atgard_kommentar", "beslut_protokoll"):
            k[f] = ""
        k["jav_lista"] = []
        k["fragor"] = []
        k["klagomal_texter"] = []
        kron = []
    laget = lage(conn, arende_id)
    # Steget som är nu: det första som inte är klart efter det senaste klara. Styrelsen kan hoppa över ett steg (till
    # exempel beredaren); då står det kvar som inte klart, men det är inte det som är nu.
    sist = max((n for n, s in enumerate(laget) if s[3]), default=-1)
    nasta = next((s[0] for s in laget[sist + 1:] if not s[3]), None)
    from .auth import roller_villkor
    villkor_beredare, params_beredare = roller_villkor("u", BEREDARE_ROLLER)
    return {
        "k": k, "arende_id": arende_id, "arende_nr": a["arende_nr"], "arende_rubrik": arende_rubrik, "laget": laget,
        # Steget som är nu (S3b): bara det har huvudknappen, och senare steg är stängda.
        "nasta": nasta, "steg_nr": {s[0]: n for n, s in enumerate(laget, 1)},
        # Rektorns tur: frågorna står först och öppna (S3c).
        "rektor_tur": oppet and nasta == "svar" and roll == "BESLUTSFATTARE",
        "avslut_hinder": avslut_hinder(conn, arende_id),
        "har_klagande_epost": har_klagande_epost,
        "epost_installd": bool(_epost.installd()),
        "forslag_besked": _forslag_besked(conn, arende_id, k),
        "kronologi": kron, "beslut_typer": BESLUT, "idag": _nu().date().isoformat(),
        "beslutsformer": BESLUTSFORM,
        "atgard_bedomningar": ATGARD_BEDOMNING,
        # Huvudmannen: tvättad text, alias för personerna, och skolans uppgifter går inte att ändra (2026-11-12).
        "huvudman": roll == "HUVUDMAN", "vantar": vantar, "vantar_ai": vantar_ai,
        "vantar_registrator": vantar_registrator, "vantar_text": VANTAR, "personer": personer,
        # Registratorn godkänner den tvättade texten innan styrelsen ser den (pass 03, punkt 39).
        "tvatt": (tv := att_godkanna(conn, arende_id) if roll == "ADMIN" else []), "tvatt_summa": godkann_summa(tv),
        "kan_redigera": oppet and roll in ALLA, "far_styrelse": oppet and roll in STYRELSE,
        "far_rektor": oppet and roll in REKTOR, "far_aterrapport": oppet and roll in ATERRAPPORTERAR,
        "beredare": [dict(r) for r in conn.execute(
            f"SELECT u.id, u.namn FROM anvandare u WHERE u.aktiv = 1 AND {villkor_beredare} ORDER BY u.namn",
            params_beredare)],
        "tider": [("Kvitterat", k["bekraftad_at"]), ("Yttrande begärt", k["yttrande_begart_at"]),
                  ("Yttrande inkommet", k["yttrande_at"]), ("Beslut", k["beslut_at"]),
                  ("Besked till klaganden", k["aterkoppling_at"]), ("Åtgärdat", k["atgardad_at"])],
    }


def for_huvudman(conn, roll=None):
    """Klagomålen till styrelsen, med läget. För rollen HUVUDMAN: tvättad rubrik och text, och personernas alias."""
    from . import eht_anonym
    ut = []
    for r in conn.execute("SELECT k.*, a.arende_nr, a.rubrik, a.oppnad_at, a.status FROM klagomal k "
                          "JOIN arende a ON a.id = k.arende_id WHERE a.typ = 'KLAGOMAL' ORDER BY a.id DESC"):
        rad = dict(r)
        nyckel, text, vem = nasta_steg(conn, r["arende_id"])
        rad["nasta"] = text
        rad["nasta_vem"] = vem
        if roll == "HUVUDMAN":
            tv, rad["vantar"] = tvattad(conn, r["arende_id"])
            rad["rubrik"] = tv.get("rubrik") or VANTAR
            rad["vad"] = (tv.get("vad") or VANTAR) if (r["vad"] or "").strip() else ""
            rad["kontakt"] = rad["beslut_motivering"] = ""
            rad["personer"] = eht_anonym.arende_alias(conn, [r["arende_id"]])[r["arende_id"]]
        ut.append(rad)
    return ut


def _datum(v):
    return (v or "")[:10]


def underlag_markdown(conn, arende_id, idag=None):
    """Underlaget till styrelsen, med samma rubriker som dokumentet användaren förberedde 2026-11-05. Det byggs av den
    tvättade texten, vem som än skapar det: underlaget är till styrelsen, och styrelsen ser inga namn (användaren
    2026-11-12). Väntar någon text på kontroll går underlaget inte att skapa (Last)."""
    k = hamta(conn, arende_id)
    a = conn.execute("SELECT * FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if k is None or a is None:
        raise LookupError("klagomålet finns inte")
    underlag_id = k["underlag_handling_id"]
    k, rader, vantar = _for_huvudmannen(conn, arende_id, k, kronologi(conn, arende_id))
    if vantar:
        raise Last("AI-stödet har inte kontrollerat texten i klagomålet än. Försök igen om en stund.")
    a = {**dict(a), "rubrik": tvattad(conn, arende_id)[0].get("rubrik") or ""}
    h = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'").fetchone()
    huvudman = h["varde"] if h else "Huvudman"
    idag = idag or _nu().date().isoformat()
    L = ["# Underlag till styrelsen – klagomål", "",
         f"{huvudman.rstrip('.')}. Styrelsen i rollen som huvudman.", "",
         f"Underlag daterat {idag}", "", f"## {a['rubrik']}", "",
         f"Ärende: {a['arende_nr']}. Klagomål till huvudman, inkom {_datum(k['inkom_at'])}"
         + (f" via {k['kanal']}" if k["kanal"] else "") + ".", ""]
    L += [f"Vad det gäller: {k['vad'] or '[ … ]'}"
          + (f", {k['enhet']}" if k["enhet"] else "") + (f", årskurs {k['arskurs']}" if k["arskurs"] else "") + ".", ""]
    # Status
    # Steget efter underlaget: underlaget säger inte att det självt är nästa steg (genomgången 2026-11-15, C8).
    nyckel, text, vem = next(((n, t_, v) for n, t_, v, klar, _d in lage(conn, arende_id) if not klar and n != "underlag"),
                             (None, None, None))
    status = "Klar" if not nyckel else f"Nästa steg: {text} ({'rektorn' if vem == 'REKTOR' else 'styrelsen'})"
    if k["beslut_typ"]:
        status = BESLUT[k["beslut_typ"]] + (f", {_datum(k['beslut_at'])}" if k["beslut_at"] else "")
    L += ["## Status", status, ""]
    # Beredning och jäv
    beredare = ""
    if k["beredare_id"]:
        b = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (k["beredare_id"],)).fetchone()
        beredare = b["namn"] if b else ""
    L += ["## Beredning", beredare or "Inte utsedd. Föreslås på mötet.", ""]
    L += ["## Jäv"]
    if k["jav_lista"]:
        L += [f"{j['namn']} deltar inte i beredning, bedömning eller beslut"
              + (f": {j['skal'].rstrip('.')}" if j.get("skal") else "") + "." for j in k["jav_lista"]]
    else:
        L += ["Ingen ledamot har anmält jäv."]
    L += [""]
    # Bilagor
    bilagor = [f"{b['diarienr']} {b['beskrivning']}" for b in k["bilagor"] if b["id"] != underlag_id]
    L += ["## Bilagor", ("; ".join(bilagor) if bilagor else "Inga."), ""]
    # Förslag till beslut om hanteringen
    L += ["## Förslag till beslut om hanteringen", "Styrelsen beslutar", ""]
    att = []
    if k["jav_lista"]:
        att.append("att notera att " + ", ".join(j["namn"] for j in k["jav_lista"])
                   + " inte deltar i beredning eller beslut i ärendet")
    if not k["beredare_id"]:
        att.append("att utse [ … ] att bereda ärendet och lägga fram förslag till beslut")
    if k["yttrande_begart_at"] and not k["yttrande_at"]:
        att.append("att ge rektor i uppdrag att lämna yttrandet"
                   + (f" senast {_datum(k['yttrande_senast'])}" if k["yttrande_senast"] else ""))
    att.append("att ärendet avgörs [ på styrelsemöte / per capsulam ] när yttrandet och beredningen är klara")
    L += [f"- {x}" for x in att] + ["", "Förslaget gäller bara hur ärendet ska hanteras. Förslag i sak tas fram av den som "
                                     "bereder ärendet.", ""]
    # Bakgrund och kronologi
    if k["vad"] or k.get("klagomal_texter"):
        L += ["## Bakgrund"]
        if k["vad"]:
            L += [k["vad"], ""]
        for kt in k.get("klagomal_texter", []):
            L += [kt["text"], ""]
    rader = [r for r in rader if r.get("handling_id") != underlag_id or r.get("handelse_id")]
    L += ["## Datum och händelse"]
    if rader:
        # En rad per händelse: PDF-skrivaren gör text, inte tabeller.
        L += [f"- {r['datum']} {r['text']}" + (f" ({r['diarienr']})" if r["diarienr"] else "") for r in rader]
    else:
        L += ["Inga handlingar eller händelser än."]
    L += [""]
    # Rektors yttrande
    L += ["## Rektors yttrande"]
    if k["yttrande_at"]:
        inled = (f"{k['yttrande_muntligt_etikett']} ({_datum(k['yttrande_at'])})."
                 if k.get("yttrande_muntligt_etikett") else f"Yttrandet kom in {_datum(k['yttrande_at'])}.")
        L += [inled + (" Svaren på frågorna står nedan." if k["fragor"] else ""), ""]
        if k.get("yttrande_text"):
            L += [k["yttrande_text"], ""]
    else:
        L += ["Yttrandet har inte kommit in." + (f" Det begärdes {_datum(k['yttrande_begart_at'])}"
                                                 + (f", senast {_datum(k['yttrande_senast'])}." if k["yttrande_senast"] else ".")
                                                 if k["yttrande_begart_at"] else ""), ""]
    # Frågorna till rektor
    if k["fragor"]:
        L += ["## Frågor till rektor"]
        for f in k["fragor"]:
            L += [f"{f['nr']}. {f['text']}", f"   Svar: {f['svar'] or '[ … ]'}", ""]
    # Beslut
    L += ["## Beslut"]
    if k["beslut_typ"]:
        L += [f"{BESLUT[k['beslut_typ']]}, {_datum(k['beslut_at'])}.", k["beslut_motivering"] or "", ""]
    else:
        L += ["Inte beslutat. Två alternativ: inga brister, eller brist konstaterad med uppdrag till rektor att "
              "åtgärda och återrapportera (skollagen 4 kap. 7 §).", ""]
    L += ["## Nästa steg"]
    if k["aterkoppling_at"]:
        L += [f"Klaganden fick det skriftliga beskedet {_datum(k['aterkoppling_at'])}."]
    else:
        L += ["Klaganden får ett skriftligt besked med motivering när styrelsen har beslutat (skollagen 4 kap. 8 §)."]
    if k["beslut_typ"] == "BRIST":
        L += [f"Rektorn ska åtgärda och återrapportera"
              + (f" senast {_datum(k['atgard_senast'])}. " if k.get("atgard_senast") else ". ")
              + (f"Klart {_datum(k['atgardad_at'])}." if k["atgardad_at"] else "Det återstår.")]
        if k.get("atgard_text"):
            L += ["", "Återrapporten: " + k["atgard_text"]]
    L += ["", "Underlaget är byggt av tvättad text: namnen på dem som klagomålet gäller är utbytta mot alias, och det som "
              "kan peka ut någon är borttaget. Kontrollera ändå underlaget innan det delas.", ""]
    text = "\n".join(L)
    if VANTAR in text:  # sista spärren: väntetexten står aldrig i ett underlag (demon 2026-11-12)
        raise Last("AI-stödet har inte kontrollerat texten i klagomålet än. Försök igen om en stund.")
    return text


def skapa_underlag(conn, store, arende_id, user):
    """Skriv underlaget som en upprättad handling i ärendet, så att det finns i diariet. Samma väg som andra handlingar
    som skolan skriver i systemet (overklagande._upprattad): process 9.9 med sin bevarandetid, och registreringen står i
    loggen. Förut sattes uppgifterna med SQL, utan bevarandetid och utan loggrad (granskningen 2026-11-11, F22).
    Ett tidigare underlag ligger kvar som handling i ärendet: det kan redan ha delats."""
    from .overklagande import _upprattad
    from .service import pdf_fran_markdown
    text = underlag_markdown(conn, arende_id)
    a = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (arende_id,)).fetchone()
    data = pdf_fran_markdown(text, sidfot=f"Underlag till styrelsen · {a['arende_nr']}")
    beskr = f"Underlag till styrelsen – {a['arende_nr']}"
    hid = _upprattad(conn, store, user, arende_id, data, f"underlag_styrelsen_{a['arende_nr']}.pdf",
                     beskr,
                     process_kod="1.1", handlingstyp="Underlag och rapporter till styrelsen")
    # Rubriken på systemets eget underlag innehåller aldrig personnamn: märk den som godkänd i anonym-kopian
    # så att ett nyss godkänt klagomål inte hoppar tillbaka till vänteläge (2026-12-15).
    rad_an = conn.execute("SELECT anonym FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
    try:
        kopia = json.loads(rad_an["anonym"]) if rad_an and rad_an["anonym"] else {}
    except ValueError:
        kopia = {}
    ks = _karta_summa(conn, arende_id)
    kopia[f"d{hid}"] = {"h": _summa(beskr, ks), "t": beskr, "g": user["id"]}
    with conn:
        conn.execute("UPDATE klagomal SET underlag_handling_id = ?, underlag_anonymt = 1, anonym = ? WHERE arende_id = ?",
                     (hid, json.dumps(kopia, ensure_ascii=False), arende_id))
        logg(conn, "ANVANDARE", "UPDATE", "handling", hid, efter=json.dumps(
            {"riktning": "UPPRATTAD", "process_kod": "1.1", "handlingstyp": "Underlag och rapporter till styrelsen", "granskad": True},
            ensure_ascii=False), orsak="Underlag till styrelsen",
            aktor_id=str(user["id"]))
        logg(conn, "ANVANDARE", "UPDATE", "klagomal", arende_id, efter=json.dumps({"underlag_handling_id": hid}),
             orsak="Underlag till styrelsen skapat", aktor_id=str(user["id"]))
    return hid


ANALYS_TIMEOUT = 45  # max sekunder för interaktiv AI-analys på Skapa (aldrig 15 min)


def _bara_epost(raw):
    """Plocka ut enbart e-postadressen ur t.ex. 'Anna Andersson <anna@example.org>' så inget namn följer med."""
    import email.utils
    _namn, addr = email.utils.parseaddr(str(raw or "").strip())
    return addr.strip() if "@" in addr else ""


def _las_eml_for_analys(data):
    """Läs ut ämne, datum, avsändaradress (utan visningsnamn) och text ur en .eml-fil utan att spara något."""
    import email
    import email.policy
    import email.utils
    from . import intake
    msg = email.message_from_bytes(data, policy=email.policy.default)
    amne = (intake._rubrik(msg, "Subject") or "").strip()
    ra_kontakt = (intake._rubrik(msg, "Reply-To") or intake._rubrik(msg, "From") or "").strip()
    kontakt = _bara_epost(ra_kontakt)
    orig_dt, _vb = intake.originalets_datum(msg, data)
    datum = None
    if orig_dt:
        datum = orig_dt.date().isoformat()
    elif msg.get("Date"):
        try:
            d = email.utils.parsedate_to_datetime(str(msg.get("Date")))
            if d:
                datum = d.date().isoformat()
        except (TypeError, ValueError, IndexError):
            pass
    delar = []
    if amne:
        delar.append(f"Ämne: {amne}")
    if kontakt:
        delar.append(f"Från: {kontakt}")
    if datum:
        delar.append(f"Datum: {datum}")
    kropp = ""
    for part in msg.walk():
        if part.get_filename():
            continue
        ct = part.get_content_type()
        if ct == "text/plain":
            try:
                kropp = str(part.get_content() or "").strip()
                if kropp:
                    break
            except Exception:
                pass
        elif ct == "text/html" and not kropp:
            try:
                raw = part.get_payload(decode=True) or b""
                kropp = intake._html_text(raw).strip()
            except Exception:
                pass
    if kropp:
        delar.append(kropp)
    return "\n".join(delar), datum, kontakt


async def analysera_filer(bilagor, huvudman=False):
    """Läs uppladdade filer och föreslå fält för Nytt klagomål till huvudman med lokalt AI-stöd (beslut av användaren
    2026-11-22). Sparar inget i databasen eller fillagret. Faller mjukt tillbaka på mejlmetadata om AI-stödet inte svarar."""
    import asyncio
    import base64
    import time as _time
    from . import agent, intake
    from .service import OMRADEN

    idag = _nu().date().isoformat()
    sluttid = _time.monotonic() + ANALYS_TIMEOUT
    texter = []
    det_datum = None
    det_kontakt = ""
    det_kanal = ""
    vision_antal = 0

    for filnamn, mime, data in bilagor:
        gissad = intake.gissa_mime(filnamn, data) or mime or "application/octet-stream"
        ext = intake._extension(filnamn)
        text = ""
        if ext == ".eml" or gissad in ("message/rfc822", "application/eml"):
            det_kanal = det_kanal or "E-post"
            try:
                text, eml_datum, eml_kontakt = _las_eml_for_analys(data)
                if eml_datum and eml_datum <= idag and (det_datum is None or eml_datum < det_datum):
                    det_datum = eml_datum
                if eml_kontakt and not det_kontakt:
                    det_kontakt = eml_kontakt[:200]
            except Exception:
                text = ""
        else:
            if ext == ".msg":
                det_kanal = det_kanal or "E-post"
            text = (intake.filtext(data, gissad, filnamn) or "").strip()
            # Skärmdump eller foto på ett klagomål: läs texten med bildmodellen om den lokala AI-servern svarar.
            kvar = sluttid - _time.monotonic()
            if not text and ext in (".png", ".jpg", ".jpeg", ".webp") and vision_antal < 2 and kvar > 3:
                vision_antal += 1
                try:
                    b64 = base64.b64encode(data).decode("ascii")
                    text = (await asyncio.wait_for(
                        agent.ask_vision(b64, "Läs av all text i bilden ordagrant på svenska. Svara bara med texten."),
                        timeout=min(20, kvar),
                    ) or "").strip()
                except Exception:
                    text = ""
        if text:
            texter.append(f"--- Fil: {filnamn} ---\n{text[:5000]}")

    bas = {
        "rubrik": "",
        "omrade": "",
        "kanal": det_kanal if det_kanal in KANALER else "",
        "inkom_at": det_datum or "",
        "vad": "",
        "kontakt": det_kontakt,
    }
    if not texter:
        har_meta = any(bas.values())
        return {
            "forslag": bas,
            "ai": False,
            "meddelande": ("Filen innehåller ingen läsbar text. Grunduppgifter hämtades från filnamnet – fyll i resten själv."
                           if har_meta else "Filen innehåller ingen läsbar text. Fyll i fälten själv."),
        }

    omraden_text = "\n".join(f"- {k}: {n}" for k, n in OMRADEN.items())
    kontakt_instruktion = (
        "- kontakt: enbart e-postadress eller telefonnummer till den som klagade (ALDRIG personnamn, högst 200 tecken), eller \"\"."
        if huvudman else
        "- kontakt: e-postadress, telefonnummer eller adress till den som klagade (högst 200 tecken), eller \"\"."
    )
    system = (
        "Du hjälper styrelsen (huvudman) på en svensk skola att fylla i ett formulär för ett nytt klagomål till "
        "huvudman (skollagen 4 kap. 8 §) utifrån bifogade filer eller mejl. Hitta aldrig på fakta: lämna fält tomma "
        "(\"\") om uppgiften inte finns i filerna. Svara bara med JSON enligt schemat.\n"
        "- rubrik: kort, saklig svensk rubrik (högst 80 tecken). SKRIV ALDRIG PERSONNAMN (varken elever, vårdnadshavare "
        "eller personal). Exempel: \"Klagomål på särskilt stöd i årskurs 6\".\n"
        f"- omrade: välj den nyckel som passar bäst, eller \"\" om oklart:\n{omraden_text}\n"
        "- kanal: hur klagomålet kom in (\"E-post\", \"Brev\", \"Webbformulär\", \"Telefon\", \"Möte\" eller \"\").\n"
        f"- inkom_at: datumet då klagomålet kom in som ÅÅÅÅ-MM-DD (aldrig senare än {idag}), eller \"\" om det saknas.\n"
        "- vad: kort saklig sammanfattning (högst 200 tecken) av vad klagomålet gäller.\n"
        f"{kontakt_instruktion}"
    )
    schema = {
        "type": "object",
        "properties": {
            "rubrik": {"type": "string"},
            "omrade": {"type": "string", "enum": ["", *OMRADEN.keys()]},
            "kanal": {"type": "string", "enum": list(KANALER)},
            "inkom_at": {"type": "string"},
            "vad": {"type": "string"},
            "kontakt": {"type": "string"},
        },
        "required": ["rubrik", "omrade", "kanal", "inkom_at", "vad", "kontakt"],
    }
    prompt = "Läs filerna nedan och föreslå värden för klagomålsformuläret:\n\n" + "\n\n".join(texter)[:12000]

    try:
        kvar = max(min(1.0, ANALYS_TIMEOUT), sluttid - _time.monotonic())
        svar = await asyncio.wait_for(
            agent.ask_llm(prompt, system_prompt=system, schema=schema, tank=False),
            timeout=kvar,
        )
        if not isinstance(svar, dict):
            raise ValueError("oväntat AI-svar")
    except Exception:
        har_meta = any(bas.values())
        return {
            "forslag": bas,
            "ai": False,
            "meddelande": ("AI-stödet svarar inte just nu. Uppgifter ur mejlhuvudet är ifyllda – fyll i resten själv."
                           if har_meta else "AI-stödet svarar inte just nu. Fyll i fälten själv, eller försök igen om en stund."),
        }

    from .eht_anonym import utan_kon_ai
    rubrik = utan_kon_ai(" ".join(str(svar.get("rubrik") or "").split()))[:80]
    omrade = str(svar.get("omrade") or "").strip()
    if omrade not in OMRADEN:
        omrade = ""
    kanal = str(svar.get("kanal") or "").strip()
    if kanal not in KANALER or not kanal:
        kanal = bas["kanal"]
    # Deterministiskt mejldatum (TF 2 kap. 9 §) går före AI-gissning.
    inkom = det_datum or ""
    if not inkom:
        ra_dag = str(svar.get("inkom_at") or "").strip()
        if ra_dag:
            try:
                giltig = _dag(ra_dag, "inkom_at")
                if giltig and giltig <= idag:
                    inkom = giltig
            except Fel:
                pass
    vad = utan_kon_ai(" ".join(str(svar.get("vad") or "").split()))[:200]
    ra_k = " ".join(str(svar.get("kontakt") or "").split())[:200]
    if "<" in ra_k and "@" in ra_k:
        ra_k = _bara_epost(ra_k) or ra_k
    elif huvudman and "@" in ra_k:
        m_epost = re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", ra_k)
        if m_epost:
            ra_k = m_epost.group(0)
    kontakt = ra_k or bas["kontakt"]

    return {
        "forslag": {
            "rubrik": rubrik,
            "omrade": omrade,
            "kanal": kanal,
            "inkom_at": inkom,
            "vad": vad,
            "kontakt": kontakt,
        },
        "ai": True,
        "meddelande": "AI-stödet har läst filerna och fyllt i förslag. Kontrollera uppgifterna innan du registrerar.",
    }
