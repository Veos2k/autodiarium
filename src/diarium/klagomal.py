"""Klagomål till huvudmannen (skollagen 4 kap. 7 och 8 §§, användaren 2026-11-10).

Ett klagomål är ett ärende av typen KLAGOMAL. Ärendet håller handlingarna; den här modulen håller processen omkring dem:
kvittot till klaganden, beredaren, jävet, frågorna till rektor, yttrandet, underlaget till styrelsen, beslutet och
återkopplingen. Underlaget skrivs som markdown och sparas som en upprättad handling i ärendet, så att det finns i diariet.

Rektorns steg: kvittera, utreda, yttrandet till styrelsen, åtgärda och återrapportera, återkoppla till klaganden.
Huvudmannens steg: ta emot, utse beredare, kontrollera jäv, begära yttrande, fatta beslut, ge skriftligt besked.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from .db import logg

TYP = "KLAGOMAL"
BESLUT = {"INGA_BRISTER": "Inga brister", "BRIST": "Brist konstaterad"}

# Stegen i processen: nyckel, text, vem som gör det, och när det räknas som klart.
STEG = (
    ("emot", "Ta emot och diarieföra klagomålet", "HUVUDMAN", "alltid"),
    ("kvittera", "Kvittera klaganden", "HUVUDMAN", "bekraftad_at"),
    ("beredare", "Utse den som bereder ärendet", "HUVUDMAN", "beredare_id"),
    ("jav", "Kontrollera jäv", "HUVUDMAN", "jav"),
    ("yttrande", "Begära yttrande från rektor", "HUVUDMAN", "yttrande_begart_at"),
    ("svar", "Rektors yttrande till styrelsen", "REKTOR", "yttrande_at"),
    ("underlag", "Ta fram underlag till styrelsen", "HUVUDMAN", "underlag_handling_id"),
    ("beslut", "Fatta beslut", "HUVUDMAN", "beslut_at"),
    ("besked", "Skriftligt besked till klaganden", "HUVUDMAN", "aterkoppling_at"),
    ("atgard", "Åtgärda och återrapportera", "REKTOR", "atgardad_at"),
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
STYRELSENS_STEG = ("jav_kontrollera", "begar_yttrande", "underlag", "beslut")
STYRELSENS_FALT = ("beredare_id", "yttrande_senast")
# Den som bereder ärendet åt styrelsen väljs bland dem.
BEREDARE_ROLLER = ("SYSADMIN", "ADMIN", "BESLUTSFATTARE", "HUVUDMAN")


class Last(ValueError):
    """Steget går inte att göra i det läge klagomålet är i (svaret blir 409)."""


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
    return hamta(conn, arende_id)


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
    return k


def _las_fil(conn, handling_id):
    """Filen att öppna för att läsa handlingen: en PDF om det finns en (originalet eller kopian), annars originalet.
    Huvudmannen läser klagomålets dokument den vägen, eftersom huvudmannen inte ser diariets handlingssidor."""
    r = conn.execute("SELECT id FROM fil WHERE handling_id = ? AND roll IN ('ORIGINAL', 'PDF') "
                     "ORDER BY (mime = 'application/pdf') DESC, (roll = 'ORIGINAL') DESC, id LIMIT 1",
                     (handling_id,)).fetchone()
    return r[0] if r else None


def fil_i_klagomalet(conn, arende_id, fil_id):
    """Filen, om den hör till en handling som ligger i klagomålet (och inte är gallrad eller makulerad). Annars None.
    Det är hela behörigheten för huvudmannens läsning: inget annat i diariet går att nå den vägen."""
    if not finns(conn, arende_id):
        return None
    return conn.execute(
        "SELECT f.* FROM fil f JOIN handling h ON h.id = f.handling_id JOIN arende a ON a.id = h.arende_id "
        "WHERE f.id = ? AND h.arende_id = ? AND a.typ = ? AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
        "AND f.roll != 'OCR'", (fil_id, arende_id, TYP)).fetchone()


# Loggen går inte att ändra, och revisorn läser den: inga personnamn och ingen fritext i loggraderna (AGENTS.md avsnitt 5;
# granskningen 2026-11-11, F18). Fälten nedan är fritext eller kontaktuppgifter: loggraden säger att de ändrades, inte
# vad som står i dem. Texten själv finns i klagomålet.
_FRITEXT = ("vad", "kontakt", "beslut_motivering")


def _logg_falt(falt):
    return json.dumps({k: ("ändrad" if k in _FRITEXT else v) for k, v in falt.items()}, ensure_ascii=False)


def uppdatera(conn, arende_id, aktor=("ANVANDARE", None), **falt):
    """Ändra uppgifterna om klagomålet. Bara kända fält, och allt loggas."""
    tillatna = ("vad", "enhet", "arskurs", "kanal", "kontakt", "inkom_at", "beredare_id",
                "yttrande_senast", "beslut_motivering")
    nya = {k: v for k, v in falt.items() if k in tillatna}
    if not nya:
        return {}
    if "yttrande_senast" in nya:
        nya["yttrande_senast"] = _dag(nya["yttrande_senast"], "yttrande_senast")
    if nya.get("beredare_id") is not None and not conn.execute(
            f"SELECT 1 FROM anvandare WHERE id = ? AND aktiv = 1 AND roll IN ({','.join('?' * len(BEREDARE_ROLLER))})",
            (nya["beredare_id"], *BEREDARE_ROLLER)).fetchone():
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


def yttrande_inkommet(conn, arende_id, aktor=("ANVANDARE", None), nar=None):
    _en_gang(conn, arende_id, "yttrande_at", "Yttrandet är redan registrerat som inkommet.",
             kraver="yttrande_begart_at", saknas="Begär yttrandet från rektorn först.")
    _satt(conn, arende_id, "yttrande_at", nar or _nu().isoformat(), aktor, orsak="Rektors yttrande inkommet")
    return hamta(conn, arende_id)


def beslut(conn, arende_id, typ, motivering="", aktor=("ANVANDARE", None)):
    """Styrelsens beslut: inga brister, eller brist konstaterad med uppdrag att åtgärda (4 kap. 7 §). Beslutet går att
    ändra tills klaganden har fått beskedet. Sedan är det låst (beslut B4 2026-11-11)."""
    if typ not in BESLUT:
        raise Fel("Välj ett beslut: inga brister, eller brist konstaterad.", "beslut_typ")
    if typ == "BRIST" and not (motivering or "").strip():
        raise Fel("Skriv vad bristen består i, så att rektorn vet vad som ska åtgärdas.", "beslut_motivering")
    rad = conn.execute("SELECT beslut_typ, aterkoppling_at FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
    if rad is None:
        raise LookupError("klagomålet finns inte")
    if rad["aterkoppling_at"]:
        raise Last("Klaganden har fått beskedet. Beslutet går inte att ändra.")
    fore = rad["beslut_typ"]
    with conn:
        conn.execute("UPDATE klagomal SET beslut_typ = ?, beslut_motivering = ?, beslut_at = ? WHERE arende_id = ?",
                     (typ, (motivering or "").strip(), _nu().isoformat(), arende_id))
        logg(conn, aktor[0], "UPDATE", "klagomal", arende_id,
             fore=json.dumps({"beslut_typ": fore}) if fore else None,
             efter=json.dumps({"beslut_typ": typ, "motivering": "i klagomålet" if (motivering or "").strip() else None},
                              ensure_ascii=False),
             orsak="Beslut i klagomålet" if not fore else "Beslutet i klagomålet ändrat", aktor_id=aktor[1])
    return hamta(conn, arende_id)


def aterkoppla(conn, arende_id, aktor=("ANVANDARE", None), nar=None):
    _en_gang(conn, arende_id, "aterkoppling_at", "Klaganden har redan fått beskedet.",
             kraver="beslut_typ", saknas="Styrelsen har inte beslutat än. Beskedet ges efter beslutet.")
    _satt(conn, arende_id, "aterkoppling_at", nar or _nu().isoformat(), aktor, orsak="Skriftligt besked till klaganden")


def atgardad(conn, arende_id, aktor=("ANVANDARE", None), nar=None):
    k = _en_gang(conn, arende_id, "atgardad_at", "Åtgärden är redan återrapporterad.",
                 kraver="beslut_typ", saknas="Styrelsen har inte beslutat än.")
    if k["beslut_typ"] != "BRIST":
        raise Last("Styrelsen har inte konstaterat någon brist. Då finns inget att åtgärda.")
    _satt(conn, arende_id, "atgardad_at", nar or _nu().isoformat(), aktor, orsak="Rektorn har åtgärdat och återrapporterat")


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
                      "handling_id": h["id"],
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
        elif nyckel == "atgard":
            if k.get("beslut_typ") != "BRIST":
                continue  # bara när styrelsen har konstaterat en brist
            klar, datum = bool(k["atgardad_at"]), k["atgardad_at"]
        else:
            klar, datum = bool(k[villkor]), k[villkor]
        ut.append((nyckel, text, vem, klar, datum))
    return ut


def nasta_steg(conn, arende_id):
    for nyckel, text, vem, klar, _datum in lage(conn, arende_id):
        if not klar:
            return nyckel, text, vem
    return None, None, None


def att_gora_rektor(conn):
    """Klagomål där rektorn har något att göra: yttrandet till styrelsen, eller att åtgärda en brist."""
    ut = []
    for r in conn.execute(
            "SELECT a.id, a.arende_nr, a.oppnad_at, k.yttrande_begart_at, k.yttrande_at, k.yttrande_senast, "
            "k.beslut_typ, k.atgardad_at, k.vad FROM klagomal k JOIN arende a ON a.id = k.arende_id "
            "WHERE a.status <> 'AVSLUTAD' AND a.typ = 'KLAGOMAL' ORDER BY a.id"):
        if r["yttrande_begart_at"] and not r["yttrande_at"]:
            ut.append({"arende_id": r["id"], "arende_nr": r["arende_nr"], "sort": "Yttrande",
                       "text": "Rektors yttrande till styrelsen", "senast": r["yttrande_senast"],
                       "sedan": r["yttrande_begart_at"], "lank": f"/arenden/{r['id']}#klagomal"})
        elif r["beslut_typ"] == "BRIST" and not r["atgardad_at"]:
            ut.append({"arende_id": r["id"], "arende_nr": r["arende_nr"], "sort": "Åtgärda",
                       "text": "Åtgärda det styrelsen har beslutat och återrapportera", "senast": None,
                       "sedan": r["oppnad_at"], "lank": f"/arenden/{r['id']}#klagomal"})
    return ut


def vy(conn, arende_id, roll):
    """Allt mallen _klagomal.html behöver, för ärendesidan och för huvudmannens sida. roll: användarens roll.
    Vem som ser vilket formulär följer STYRELSE, REKTOR och ALLA. I ett avslutat ärende, och för den som bara läser
    (revisorn), visas stegen och beslutet utan formulär."""
    k = hamta(conn, arende_id)
    a = conn.execute("SELECT arende_nr, status FROM arende WHERE id = ?", (arende_id,)).fetchone()
    oppet = a["status"] != "AVSLUTAD"
    return {
        "k": k, "arende_id": arende_id, "arende_nr": a["arende_nr"], "laget": lage(conn, arende_id),
        "kronologi": kronologi(conn, arende_id), "beslut_typer": BESLUT, "idag": _nu().date().isoformat(),
        "kan_redigera": oppet and roll in ALLA, "far_styrelse": oppet and roll in STYRELSE,
        "far_rektor": oppet and roll in REKTOR,
        "beredare": [dict(r) for r in conn.execute(
            f"SELECT id, namn FROM anvandare WHERE aktiv = 1 AND roll IN ({','.join('?' * len(BEREDARE_ROLLER))}) "
            "ORDER BY namn", BEREDARE_ROLLER)],
        "tider": [("Kvitterat", k["bekraftad_at"]), ("Yttrande begärt", k["yttrande_begart_at"]),
                  ("Yttrande inkommet", k["yttrande_at"]), ("Beslut", k["beslut_at"]),
                  ("Besked till klaganden", k["aterkoppling_at"]), ("Åtgärdat", k["atgardad_at"])],
    }


def for_huvudman(conn):
    """Klagomålen till styrelsen, med läget."""
    ut = []
    for r in conn.execute("SELECT k.*, a.arende_nr, a.rubrik, a.oppnad_at, a.status FROM klagomal k "
                          "JOIN arende a ON a.id = k.arende_id WHERE a.typ = 'KLAGOMAL' ORDER BY a.id DESC"):
        rad = dict(r)
        nyckel, text, vem = nasta_steg(conn, r["arende_id"])
        rad["nasta"] = text
        rad["nasta_vem"] = vem
        ut.append(rad)
    return ut


def _datum(v):
    return (v or "")[:10]


def underlag_markdown(conn, arende_id, idag=None):
    """Underlaget till styrelsen, med samma rubriker som dokumentet användaren förberedde 2026-11-05."""
    from .service import diarienummer
    k = hamta(conn, arende_id)
    a = conn.execute("SELECT * FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if k is None or a is None:
        raise LookupError("klagomålet finns inte")
    h = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'").fetchone()
    huvudman = h["varde"] if h else "Huvudmannen"
    idag = idag or _nu().date().isoformat()
    L = ["# Underlag till styrelsen – klagomål", "",
         f"{huvudman.rstrip('.')}. Styrelsen i rollen som huvudman.", "",
         f"Underlag daterat {idag}", "", f"## {a['rubrik']}", "",
         f"Ärende: {a['arende_nr']}. Klagomål till huvudmannen, inkom {_datum(k['inkom_at'])}"
         + (f" via {k['kanal']}" if k["kanal"] else "") + ".", ""]
    L += [f"Vad det gäller: {k['vad'] or '[ … ]'}"
          + (f", {k['enhet']}" if k["enhet"] else "") + (f", årskurs {k['arskurs']}" if k["arskurs"] else "") + ".", ""]
    # Status
    nyckel, text, vem = nasta_steg(conn, arende_id)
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
              + (f": {j['skal']}" if j.get("skal") else "") + "." for j in k["jav_lista"]]
    else:
        L += ["Ingen ledamot har anmält jäv."]
    L += [""]
    # Bilagor
    bilagor = [f"{diarienummer(x['lopnr'], a['arende_nr'])} {x['beskrivning']}" for x in conn.execute(
        "SELECT id, lopnr, beskrivning FROM handling WHERE arende_id = ? AND gallrad_at IS NULL "
        "AND makulerad_at IS NULL AND id IS NOT ? ORDER BY id", (arende_id, k["underlag_handling_id"]))]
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
    if k["vad"]:
        L += ["## Bakgrund", k["vad"], ""]
    rader = kronologi(conn, arende_id)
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
        L += [f"Yttrandet kom in {_datum(k['yttrande_at'])}. Det ligger som handling i ärendet.", ""]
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
        L += [f"Rektorn ska åtgärda och återrapportera. "
              + (f"Klart {_datum(k['atgardad_at'])}." if k["atgardad_at"] else "Det återstår.")]
    # Underlaget byggs av texten i ärendet (rubriker, frågor, svar, händelser), så det kan innehålla namn. Förut stod här
    # att det inte gör det, vilket ingen kunde lova (granskningen 2026-11-11, F22).
    L += ["", "Kontrollera underlaget innan det delas. Det är byggt av texten i ärendet. Namn på klagande, elever och "
              "lärare ska inte stå i protokollet.", ""]
    return "\n".join(L)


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
    hid = _upprattad(conn, store, user, arende_id, data, f"underlag_styrelsen_{a['arende_nr']}.pdf",
                     f"Underlag till styrelsen – {a['arende_nr']}")
    with conn:
        conn.execute("UPDATE klagomal SET underlag_handling_id = ? WHERE arende_id = ?", (hid, arende_id))
        logg(conn, "ANVANDARE", "UPDATE", "handling", hid, efter=json.dumps(
            {"riktning": "UPPRATTAD", "process_kod": "9.9", "granskad": True}), orsak="Underlag till styrelsen",
            aktor_id=str(user["id"]))
        logg(conn, "ANVANDARE", "UPDATE", "klagomal", arende_id, efter=json.dumps({"underlag_handling_id": hid}),
             orsak="Underlag till styrelsen skapat", aktor_id=str(user["id"]))
    return hid
