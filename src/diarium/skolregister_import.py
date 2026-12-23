"""Import av barn, elever och personal till skolregistret utan Google Workspace (CSV/Excel och för hand).

Varför (P3-EXT-05 + P4-EXT-02): skolor utan Google Workspace – och förskolor där barnen aldrig har egna
Google-konton – behöver ett fullvärdigt skolregister i Autodiarium. Rader som importeras här får kalla='IMPORT'
och rader som läggs till för hand får kalla='MANUELL'. Google-synken i skolregister.py rör bara kalla='GOOGLE',
så importerade och manuella rader lever sida vid sida med Google Workspace utan att skrivas över.

Loggen (audit_logg) får bara antal, id och typ – aldrig namn, e-post eller telefonnummer.
"""
import json
import re
import uuid
import zlib
from datetime import date, datetime, timezone

from .db import logg
from .infomentor import _las_csv, _las_xlsx, _normalisera, _nyckel_vh, _rensa, _vh_av

KALLA = "IMPORT"
INSTALLNING = "skolregister_import_senast"
MAX_FIL = 5 * 1024 * 1024  # 5 MB

# Kända kolumnrubriker (normaliserade med infomentor._normalisera).
RUBRIKER = {
    # Radtyp / roll
    "roll": "rad_typ",
    "typ": "rad_typ",
    "kategori": "rad_typ",
    "personkategori": "rad_typ",
    # Generiska namnkolumner
    "namn": "namn",
    "fullstandigtnamn": "namn",
    "personnamn": "namn",
    "fornamn": "fornamn",
    "efternamn": "efternamn",
    # Barn / elev
    "barn": "elev_namn",
    "barnetsnamn": "elev_namn",
    "barnnamn": "elev_namn",
    "elev": "elev_namn",
    "elevnamn": "elev_namn",
    "elevensnamn": "elev_namn",
    "elevetsnamn": "elev_namn",
    "barnfornamn": "elev_fornamn",
    "barnetsfornamn": "elev_fornamn",
    "elevfornamn": "elev_fornamn",
    "elevensfornamn": "elev_fornamn",
    "barnefternamn": "elev_efternamn",
    "barnetsefternamn": "elev_efternamn",
    "elevefternamn": "elev_efternamn",
    "elevensefternamn": "elev_efternamn",
    "elevensepost": "elev_epost",
    "epostelev": "elev_epost",
    # Personal
    "personal": "personal_namn",
    "personalnamn": "personal_namn",
    "personalensnamn": "personal_namn",
    "larare": "personal_namn",
    "pedagog": "personal_namn",
    "titel": "titel",
    "befattning": "titel",
    "yrkesroll": "titel",
    "tjanst": "titel",
    # Klass / avdelning / enhet / kön
    "avdelning": "klass",
    "klass": "klass",
    "grupp": "klass",
    "barngrupp": "klass",
    "elevklass": "klass",
    "elevensklass": "klass",
    "mentorsklass": "klass",
    "enhet": "enhet",
    "skolenhet": "enhet",
    "verksamhet": "enhet",
    "skola": "enhet",
    "forskola": "enhet",
    "kon": "kon",
    "elevenskon": "kon",
    "barnetskon": "kon",
    "elevkon": "kon",
    "kansidentitet": "kon",
    # Kontaktuppgifter (för radens egen person)
    "epost": "epost",
    "mejl": "epost",
    "mail": "epost",
    "epostadress": "epost",
    "telefon": "telefon",
    "mobil": "telefon",
    "mobiltelefon": "telefon",
    # Mentor / ansvarig pedagog (på elevrad)
    "mentor": "mentor",
    "ansvarigpedagog": "mentor",
    "forskollarare": "mentor",
    "kontaktpedagog": "mentor",
    "mentorepost": "mentor",
    # Numrerade vårdnadshavarfält utan "vh"-prefix (t.ex. "Telefon 1", "E-post 2")
    "telefon1": "vh1_telefon",
    "mobil1": "vh1_telefon",
    "telefon2": "vh2_telefon",
    "mobil2": "vh2_telefon",
    "epost1": "vh1_epost",
    "mejl1": "vh1_epost",
    "epost2": "vh2_epost",
    "mejl2": "vh2_epost",
}

_PERSONAL_ORD = {"personal", "larare", "pedagog", "forskollarare", "barnskotare", "fritidspedagog", "anstalld", "staff"}
_ELEV_ORD = {"elev", "barn", "forskolebarn", "student", "pupil"}


def _nyckel(rubrik):
    n = _normalisera(rubrik)
    if not n:
        return None
    if n in RUBRIKER:
        return RUBRIKER[n]
    return _nyckel_vh(n)


def _rader_till_dict(rader, rubrikrad):
    nycklar = [_nyckel(r) for r in rubrikrad]
    ut = []
    for i, rad in enumerate(rader):
        d = {"radnummer": i + 2}
        for j, cell in enumerate(rad):
            if j >= len(nycklar):
                break
            nyckel = nycklar[j]
            if not nyckel:
                continue
            varde = _rensa(cell)
            if varde and not d.get(nyckel):
                d[nyckel] = varde
        if not any(v for k, v in d.items() if k != "radnummer"):
            continue
        ut.append(d)
    return ut


def las_fil(data: bytes, filnamn: str) -> list[dict]:
    """Läs en CSV- eller Excel-fil med barn/elever och/eller personal. ValueError vid ogiltig fil."""
    if not data:
        raise ValueError("Filen är tom. Välj en CSV- eller Excel-fil med barn, elever eller personal.")
    namn = str(filnamn or "").lower().strip()
    if namn.endswith(".xlsx") or data[:2] == b"PK":
        rubrikrad, rader = _las_xlsx(data)
    else:
        rubrikrad, rader = _las_csv(data)
    if not any(_nyckel(r) for r in rubrikrad):
        raise ValueError("Filen har inga kända rubriker. Använd till exempel Barn/Elev eller Namn, Avdelning/Klass, Enhet, Titel eller E-post.")
    poster = _rader_till_dict(rader, rubrikrad)
    if not poster:
        raise ValueError("Filen har inga rader med personer.")
    return poster


def _dela_namn(namn, fornamn="", efternamn=""):
    namn = _rensa(namn)
    f, e = _rensa(fornamn), _rensa(efternamn)
    if not namn and (f or e):
        namn = f"{f} {e}".strip()
    elif namn and not f and not e:
        f, _, e = namn.partition(" ")
    return namn, f or None, e or None


def _rad_typ(rad):
    rt = _normalisera(rad.get("rad_typ"))
    if rt in _PERSONAL_ORD:
        return "PERSONAL"
    if rt in _ELEV_ORD:
        return "ELEV"
    if rad.get("personal_namn"):
        return "PERSONAL"
    if any(rad.get(k) for k in ("elev_namn", "elev_fornamn", "elev_efternamn", "elev_epost", "vh1_namn", "vh1_fornamn", "mentor", "kon")):
        return "ELEV"
    if rad.get("titel"):
        return "PERSONAL"
    return "ELEV"


def _extern_id(typ, namn, klass, epost):
    if epost:
        return epost.strip().lower()
    return f"{typ}:{_normalisera(namn)}:{(klass or '').strip().lower()}"


def _giltig_epost(epost):
    return bool(epost and epost.count("@") == 1 and "." in epost.split("@")[1] and " " not in epost)


def _hitta_befintlig_annan_kalla(conn, typ, namn, klass, epost):
    """Dubblettskydd mot aktiva GOOGLE/MANUELL/DEMO-rader innan en ny IMPORT-rad skapas."""
    if epost:
        traff = conn.execute(
            "SELECT id, kalla FROM person WHERE typ = ? AND aktiv = 1 AND lower(epost) = ? AND kalla != ?",
            (typ, epost.lower(), KALLA),
        ).fetchall()
        if len(traff) == 1:
            return traff[0]["id"]
    if typ == "ELEV":
        traff = conn.execute(
            "SELECT id, kalla FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND lower(namn) = lower(?) "
            "AND lower(COALESCE(klass, '')) = lower(?) AND kalla != ?",
            (namn, klass or "", KALLA),
        ).fetchall()
        if len(traff) == 1:
            return traff[0]["id"]
    else:
        traff = conn.execute(
            "SELECT id, kalla FROM person WHERE typ = 'PERSONAL' AND aktiv = 1 AND lower(namn) = lower(?) AND kalla != ?",
            (namn, KALLA),
        ).fetchall()
        if len(traff) == 1:
            return traff[0]["id"]
    return None


def _matcha_mentor_id(conn, text):
    """Matcha en mentorsträng (e-post eller fullständigt namn) mot exakt en aktiv PERSONAL-rad."""
    t = _rensa(text)
    if not t:
        return None
    if "@" in t:
        traff = conn.execute(
            "SELECT id FROM person WHERE typ = 'PERSONAL' AND aktiv = 1 AND lower(epost) = ?", (t.lower(),)
        ).fetchall()
        return traff[0]["id"] if len(traff) == 1 else None
    traff = conn.execute(
        "SELECT id FROM person WHERE typ = 'PERSONAL' AND aktiv = 1 AND lower(namn) = lower(?)", (t,)
    ).fetchall()
    return traff[0]["id"] if len(traff) == 1 else None


class BehoverSvar(ValueError):
    """Filen har elever som kan vara samma person som någon i registret. fragor: [{"nyckel", "rad", "namn", "klass",
    "val": [(person_id, text)]}]. Inget är ändrat."""

    def __init__(self, fragor):
        self.fragor = fragor
        super().__init__("Filen har elever som kanske redan finns i registret, på rad "
                         + ", ".join(str(f["rad"]) for f in fragor) + ". Importera filen under Inställningar och svara där.")


def fraga_nyckel(rad):
    """Fältet för svaret om en rad. Namnet och klassen är med, så att ett svar inte gäller en annan fil."""
    return f"elev_{rad.get('radnummer')}_{zlib.crc32((rad['_namn'] + '|' + _rensa(rad.get('klass'))).lower().encode()):x}"


def _nasta_arskurs(fran, till):
    """Är klassen till årskursen efter klassen fran?"""
    from .eht_statistik import arskurs
    steg = ["Förskola", "F", *"123456789"]
    a, b = arskurs(fran), arskurs(till)
    return a in steg and b in steg and steg.index(b) == steg.index(a) + 1


def _samma_elev(conn, elev_rader, svar):
    """{radens plats i listan: personens id} för elever som har bytt klass sedan förra filen (beslut av användaren
    2026-12-23, LA3). Utan e-post känns en elev igen på namnet: en rad och en elev, som har gått upp en årskurs. Kan det
    vara någon annan frågar vi (BehoverSvar), för fel elev skulle få den andras ärenden."""
    from .klasslistor import lasar
    from .service import stockholm_now
    finns = {}
    for p in conn.execute("SELECT id, kalla, namn, klass, epost, aktiv, slutade_at FROM person WHERE typ = 'ELEV'"):
        finns.setdefault(p["namn"].lower(), []).append(p)
    grupper = {}
    for i, rad in enumerate(elev_rader):
        grupper.setdefault(rad["_namn"].lower(), []).append((i, rad, _rensa(rad.get("elev_epost") or rad.get("epost")).lower()))
    ut, fragor = {}, []
    i_ar = lasar(stockholm_now().date())

    def lika(p, rad):
        """Samma klass i år. Den som slutade ett tidigare läsår är troligen någon annan med samma namn."""
        return (p["klass"] or "").lower() == _rensa(rad.get("klass")).lower() and (
            p["aktiv"] or not p["slutade_at"] or lasar(date.fromisoformat(p["slutade_at"])) == i_ar)
    for namn, rader in grupper.items():
        personer = finns.get(namn, [])
        adresser = {e for _, _, e in rader if e}
        kanda = {p["epost"].lower() for p in personer if p["epost"]}
        rader = [r for r in rader if r[2] not in kanda]
        # En annan adress är en annan person. Google sköter sina egna elever.
        personer = [p for p in personer if not (p["epost"] and (p["epost"].lower() in adresser or all(r[2] for r in rader)))]
        egna = [p for p in personer if p["kalla"] in (KALLA, "MANUELL")]
        nya = [r for r in rader if not any(lika(p, r[1]) for p in personer)]
        over = [p for p in egna if not any(lika(p, r[1]) for r in rader)]
        if not rader or not over or (not nya and not any(
                p["aktiv"] and _nasta_arskurs(p["klass"], r[1].get("klass")) for p in over for r in rader)):
            for i, rad, epost in rader:  # samma klass, men filen har fått e-postadresser sedan sist
                p = [p for p in egna if lika(p, rad) and p["kalla"] == KALLA]
                if epost and len(p) == 1:
                    ut[i] = p[0]["id"]
            continue
        if len(rader) == len(egna) == 1 and over[0]["aktiv"] and _nasta_arskurs(over[0]["klass"], rader[0][1].get("klass")):
            ut[rader[0][0]] = over[0]["id"]
            continue
        for i, rad, _ in rader:
            nyckel, val = fraga_nyckel(rad), {str(p["id"]): p for p in egna}
            s = str(svar.get(nyckel) or "")
            if s in val:
                ut[i] = int(s)
            elif s != "ny":
                fragor.append({"nyckel": nyckel, "rad": rad.get("radnummer"), "namn": rad["_namn"], "klass": _rensa(rad.get("klass")),
                               "val": [(p["id"], f"Den som gick i {p['klass'] or 'okänd klass'} och slutade {p['slutade_at'][:4]}" if p["slutade_at"]
                                        else f"Den som nu står i {p['klass'] or 'ingen klass'}") for p in egna]})
            else:
                ut[i] = None
    if fragor:
        raise BehoverSvar(fragor)
    valda = [p for p in ut.values() if p]
    if len(valda) != len(set(valda)):
        raise ValueError("Samma elev är vald på två rader. Välj en elev för varje rad.")
    return ut


def importera_skolregister(conn, rader, ersatt_import=False, nu=None, aktor=("SYSTEM", None), svar=None) -> dict:
    """Importera barn/elever, personal, vårdnadshavare och mentorskopplingar (kalla='IMPORT').

    Additivt som standard: tidigare importerade rader ligger kvar. Med ersatt_import=True inaktiveras bara
    kalla='IMPORT'-rader av de importerade typerna som saknas i filen. Rör aldrig GOOGLE, MANUELL, DEMO eller INFOMENTOR.
    En elev som har bytt klass är samma person (_samma_elev). svar: {fraga_nyckel: person_id eller "ny"}.
    """
    from .skolregister import koppla_deltagare, tolka_kon

    nu = nu or datetime.now(timezone.utc).isoformat(timespec="seconds")
    personal_rader, elev_rader, hoppade = [], [], []
    for rad in rader:
        typ = _rad_typ(rad)
        if typ == "PERSONAL":
            namn, f, e = _dela_namn(rad.get("personal_namn") or rad.get("namn"), rad.get("fornamn"), rad.get("efternamn"))
        else:
            namn, f, e = _dela_namn(
                rad.get("elev_namn") or rad.get("namn"),
                rad.get("elev_fornamn") or rad.get("fornamn"),
                rad.get("elev_efternamn") or rad.get("efternamn"),
            )
        if not namn:
            hoppade.append(rad.get("radnummer"))
            continue
        post = {**rad, "_typ": typ, "_namn": namn, "_fornamn": f, "_efternamn": e}
        (personal_rader if typ == "PERSONAL" else elev_rader).append(post)

    if not personal_rader and not elev_rader:
        raise ValueError("Ingen rad i filen hade ett namn. Inget är ändrat.")

    samma = _samma_elev(conn, elev_rader, svar or {})
    sedda_import = {"ELEV": set(), "PERSONAL": set()}
    importerade_typer = set()
    antal_elever, antal_personal = set(), set()
    antal_vh, antal_mentorspar = set(), 0
    personal_klasser = []  # (mentor_id, [klass, ...])

    with conn:
        # 1. Personal först, så att elevrader med mentor-kolumn hittar nyimporterad personal.
        for rad in personal_rader:
            importerade_typer.add("PERSONAL")
            epost = _rensa(rad.get("epost")).lower() or None
            if epost and not _giltig_epost(epost):
                epost = None
            titel = _rensa(rad.get("titel")) or None
            enhet = _rensa(rad.get("enhet")) or None
            telefon = _rensa(rad.get("telefon")) or None
            klass_text = _rensa(rad.get("klass"))

            bef_id = _hitta_befintlig_annan_kalla(conn, "PERSONAL", rad["_namn"], None, epost)
            if bef_id is not None:
                conn.execute(
                    "UPDATE person SET titel = COALESCE(titel, ?), enhet = COALESCE(enhet, ?), "
                    "telefon = COALESCE(telefon, ?), epost = COALESCE(epost, ?) WHERE id = ?",
                    (titel, enhet, telefon, epost, bef_id),
                )
                pid = bef_id
            else:
                ext = _extern_id("PERSONAL", rad["_namn"], None, epost)
                conn.execute(
                    "INSERT INTO person (typ, kalla, extern_id, epost, namn, fornamn, efternamn, telefon, titel, enhet, aktiv, synkad_at) "
                    "VALUES ('PERSONAL', ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?) "
                    "ON CONFLICT(kalla, extern_id) DO UPDATE SET epost = COALESCE(excluded.epost, person.epost), "
                    "namn = excluded.namn, fornamn = excluded.fornamn, efternamn = excluded.efternamn, "
                    "telefon = COALESCE(excluded.telefon, person.telefon), titel = COALESCE(excluded.titel, person.titel), "
                    "enhet = COALESCE(excluded.enhet, person.enhet), aktiv = 1, synkad_at = excluded.synkad_at",
                    (KALLA, ext, epost, rad["_namn"], rad["_fornamn"], rad["_efternamn"], telefon, titel, enhet, nu),
                )
                pid = conn.execute("SELECT id FROM person WHERE kalla = ? AND extern_id = ?", (KALLA, ext)).fetchone()["id"]
                sedda_import["PERSONAL"].add(pid)
            antal_personal.add(pid)
            if klass_text:
                klasser = [_rensa(k) for k in re.split(r"[,;/]+", klass_text) if _rensa(k)]
                if klasser:
                    personal_klasser.append((pid, klasser))

        # 2. Barn / elever (e-post är frivillig) + vårdnadshavare + explicit mentor-kolumn.
        importerade_elev_ids = []
        # Eleverna som finns lämnar sina gamla nycklar först: Adam i 7A tar över nyckeln från Adam som var i 8A.
        conn.executemany("UPDATE person SET extern_id = 'flyttas:' || id WHERE id = ? AND kalla = ?",
                         [(p, KALLA) for p in samma.values() if p])
        for i, p in samma.items():
            if p is None:  # en ny elev med samma namn och klass som någon i registret
                rad = elev_rader[i]
                conn.execute("UPDATE person SET extern_id = 'flyttas:' || id WHERE kalla = ? AND extern_id = ?",
                             (KALLA, _extern_id("ELEV", rad["_namn"], _rensa(rad.get("klass")) or None, None)))
        for i, rad in enumerate(elev_rader):
            importerade_typer.add("ELEV")
            epost = _rensa(rad.get("elev_epost") or rad.get("epost")).lower() or None
            if epost and not _giltig_epost(epost):
                epost = None
            klass = _rensa(rad.get("klass")) or None
            enhet = _rensa(rad.get("enhet")) or None
            telefon = _rensa(rad.get("telefon")) or None
            kon = tolka_kon(rad.get("kon"))

            bef_id = None if i in samma else _hitta_befintlig_annan_kalla(conn, "ELEV", rad["_namn"], klass, epost)
            if samma.get(i):
                eid = samma[i]
                p = conn.execute("SELECT kalla, klass, enhet FROM person WHERE id = ?", (eid,)).fetchone()
                ext = _extern_id("ELEV", rad["_namn"], klass, epost)
                bytt = (p["klass"] or "").lower() != (klass or "").lower()
                if bytt:  # den gamla klassens mentorer och enhet (förskolan) följer inte med
                    conn.execute("DELETE FROM person_mentor WHERE elev_id = ? AND kalla = ?", (eid, KALLA))
                conn.execute(
                    "UPDATE person SET extern_id = CASE WHEN kalla = ? THEN ? ELSE extern_id END, epost = COALESCE(?, epost), "
                    "namn = ?, fornamn = ?, efternamn = ?, telefon = COALESCE(?, telefon), klass = ?, enhet = ?, "
                    "kon = COALESCE(?, kon), aktiv = 1, synkad_at = ? WHERE id = ?",
                    (KALLA, ext, epost, rad["_namn"], rad["_fornamn"], rad["_efternamn"], telefon, klass,
                     enhet or (None if bytt else p["enhet"]), kon, nu, eid))
                sedda_import["ELEV"].add(eid)
            elif bef_id is not None:
                conn.execute(
                    "UPDATE person SET enhet = COALESCE(enhet, ?), kon = COALESCE(kon, ?), "
                    "telefon = COALESCE(telefon, ?), epost = COALESCE(epost, ?) WHERE id = ?",
                    (enhet, kon, telefon, epost, bef_id),
                )
                eid = bef_id
            else:
                ext = _extern_id("ELEV", rad["_namn"], klass, epost)
                conn.execute(
                    "INSERT INTO person (typ, kalla, extern_id, epost, namn, fornamn, efternamn, telefon, klass, enhet, kon, aktiv, synkad_at) "
                    "VALUES ('ELEV', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?) "
                    "ON CONFLICT(kalla, extern_id) DO UPDATE SET epost = COALESCE(excluded.epost, person.epost), "
                    "namn = excluded.namn, fornamn = excluded.fornamn, efternamn = excluded.efternamn, "
                    "telefon = COALESCE(excluded.telefon, person.telefon), klass = COALESCE(excluded.klass, person.klass), "
                    "enhet = COALESCE(excluded.enhet, person.enhet), kon = COALESCE(excluded.kon, person.kon), "
                    "aktiv = 1, synkad_at = excluded.synkad_at",
                    (KALLA, ext, epost, rad["_namn"], rad["_fornamn"], rad["_efternamn"], telefon, klass, enhet, kon, nu),
                )
                eid = conn.execute("SELECT id FROM person WHERE kalla = ? AND extern_id = ?", (KALLA, ext)).fetchone()["id"]
                sedda_import["ELEV"].add(eid)
            antal_elever.add(eid)
            importerade_elev_ids.append((eid, rad))

        if ersatt_import and importerade_elev_ids:
            for eid, _ in importerade_elev_ids:
                conn.execute("DELETE FROM person_mentor WHERE kalla = ? AND elev_id = ?", (KALLA, eid))

        for eid, rad in importerade_elev_ids:
            # Vårdnadshavare på elevraden
            for vh in _vh_av(rad):
                bef_vh = None
                if vh["epost"]:
                    r_vh = conn.execute(
                        "SELECT id FROM person WHERE typ = 'VARDNADSHAVARE' AND aktiv = 1 AND lower(epost) = ?",
                        (vh["epost"],),
                    ).fetchone()
                    bef_vh = r_vh["id"] if r_vh else None
                if bef_vh is not None:
                    vid = bef_vh
                else:
                    conn.execute(
                        "INSERT INTO person (typ, kalla, extern_id, epost, namn, fornamn, efternamn, telefon, aktiv, synkad_at) "
                        "VALUES ('VARDNADSHAVARE', ?, ?, ?, ?, ?, ?, ?, 1, ?) "
                        "ON CONFLICT(kalla, extern_id) DO UPDATE SET epost = COALESCE(excluded.epost, person.epost), "
                        "namn = excluded.namn, fornamn = excluded.fornamn, efternamn = excluded.efternamn, "
                        "telefon = COALESCE(excluded.telefon, person.telefon), aktiv = 1, synkad_at = excluded.synkad_at",
                        (KALLA, vh["extern_id"], vh["epost"] or None, vh["namn"], vh["fornamn"] or None,
                         vh["efternamn"] or None, vh["telefon"] or None, nu),
                    )
                    vid = conn.execute(
                        "SELECT id FROM person WHERE kalla = ? AND extern_id = ?", (KALLA, vh["extern_id"])
                    ).fetchone()["id"]
                antal_vh.add(vid)
                conn.execute(
                    "INSERT OR IGNORE INTO person_vardnadshavare (elev_id, vh_id, kalla) VALUES (?, ?, ?)",
                    (eid, vid, KALLA),
                )
            # Explicit mentor / ansvarig pedagog på elevraden
            mentor_text = _rensa(rad.get("mentor"))
            if mentor_text:
                for del_ in re.split(r"[,;]+", mentor_text):
                    mid = _matcha_mentor_id(conn, del_)
                    if mid:
                        antal_mentorspar += conn.execute(
                            "INSERT OR IGNORE INTO person_mentor (elev_id, mentor_id, kalla) VALUES (?, ?, ?)",
                            (eid, mid, KALLA),
                        ).rowcount

        # 3. Mentorskopplingar utifrån personalens klass/avdelning (körs efter att filens elever har lagts in).
        for mid, klasser in personal_klasser:
            for kl in klasser:
                for er in conn.execute(
                    "SELECT id FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND lower(COALESCE(klass, '')) = lower(?)",
                    (kl,),
                ).fetchall():
                    antal_mentorspar += conn.execute(
                        "INSERT OR IGNORE INTO person_mentor (elev_id, mentor_id, kalla) VALUES (?, ?, ?)",
                        (er["id"], mid, KALLA),
                    ).rowcount

        # 4. Valfri avaktivering (endast kalla='IMPORT' och bara de typer som fanns i filen).
        inaktiverade = 0
        if ersatt_import:
            for typ in importerade_typer:
                for r in conn.execute(
                    "SELECT id FROM person WHERE kalla = ? AND typ = ? AND aktiv = 1", (KALLA, typ)
                ).fetchall():
                    if r["id"] not in sedda_import[typ]:
                        conn.execute("UPDATE person SET aktiv = 0 WHERE id = ?", (r["id"],))
                        inaktiverade += 1

        antal = {
            "elever": len(antal_elever),
            "personal": len(antal_personal),
            "vardnadshavare": len(antal_vh),
            "mentorspar": antal_mentorspar,
            "inaktiverade": inaktiverade,
            "hoppade": len(hoppade),
            "ersatt_import": bool(ersatt_import),
            "at": nu,
        }
        conn.execute(
            "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)",
            (INSTALLNING, json.dumps(antal)),
        )
        # Loggen får bara antal – aldrig namn, e-post eller telefonnummer.
        logg(
            conn, aktor[0], "IMPORT", "person", None, aktor_id=aktor[1],
            efter=json.dumps({k: antal[k] for k in ("elever", "personal", "vardnadshavare", "mentorspar", "inaktiverade")}),
            kanal=KALLA,
        )
    koppla_deltagare(conn)
    return antal


def senast(conn):
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (INSTALLNING,)).fetchone()
    try:
        return json.loads(rad[0]) if rad else None
    except ValueError:
        return None


def skapa_person_manuell(conn, typ, namn, klass=None, enhet=None, titel=None, epost=None, telefon=None,
                         kon=None, mentor_id=None, aktor=("ANVANDARE", None), kanal="MANUELL") -> int:
    """Lägg till en elev/ett barn eller en person i personalen för hand (kalla='MANUELL')."""
    from .skolregister import KON, koppla_deltagare

    typ = str(typ or "").strip().upper()
    if typ not in ("ELEV", "PERSONAL"):
        raise ValueError(("Välj Barn/elev eller Personal.", "typ"))
    namn, f, e = _dela_namn(namn)
    if not namn or len(namn) > 120:
        raise ValueError(("Skriv personens namn (högst 120 tecken).", "namn"))
    klass = _rensa(klass)[:80] or None
    enhet = _rensa(enhet)[:80] or None
    titel = _rensa(titel)[:120] or None
    epost = _rensa(epost).lower()[:200] or None
    telefon = _rensa(telefon)[:40] or None
    kon = _rensa(kon).upper() or None
    if epost and not _giltig_epost(epost):
        raise ValueError(("E-postadressen ser inte rätt ut.", "epost"))
    if kon and kon not in KON:
        raise ValueError(("Välj ett kön i listan.", "kon"))
    mid = None
    if mentor_id not in (None, ""):
        if not str(mentor_id).strip().isdigit():
            raise ValueError(("Välj en mentor eller ansvarig pedagog i listan.", "mentor_id"))
        mid = int(str(mentor_id).strip())
        if not conn.execute("SELECT 1 FROM person WHERE id = ? AND typ = 'PERSONAL' AND aktiv = 1", (mid,)).fetchone():
            raise ValueError(("Vald mentor finns inte i registret.", "mentor_id"))

    nu = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with conn:
        pid = conn.execute(
            "INSERT INTO person (typ, kalla, extern_id, epost, namn, fornamn, efternamn, telefon, klass, titel, enhet, kon, aktiv, synkad_at) "
            "VALUES (?, 'MANUELL', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
            (typ, uuid.uuid4().hex, epost, namn, f, e, telefon, klass if typ == "ELEV" else None,
             titel if typ == "PERSONAL" else None, enhet, kon if typ == "ELEV" else None, nu),
        ).lastrowid
        if typ == "ELEV" and mid is not None:
            conn.execute("INSERT OR IGNORE INTO person_mentor (elev_id, mentor_id, kalla) VALUES (?, ?, 'MANUELL')", (pid, mid))
        elif typ == "PERSONAL" and klass:
            for er in conn.execute(
                "SELECT id FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND lower(COALESCE(klass, '')) = lower(?)",
                (klass,),
            ).fetchall():
                conn.execute("INSERT OR IGNORE INTO person_mentor (elev_id, mentor_id, kalla) VALUES (?, ?, 'MANUELL')",
                             (er["id"], pid))
        logg(conn, aktor[0], "CREATE", "person", pid,
             efter=json.dumps({"typ": typ, "kalla": "MANUELL"}), kanal=kanal, aktor_id=aktor[1])
    koppla_deltagare(conn)
    return pid


def uppdatera_person(conn, pid: int, form_data: dict, aktor=("ANVANDARE", None), kanal="EHT") -> dict:
    """Ändra klass/avdelning, enhet, titel, mentor_id eller aktiv på MANUELL/IMPORT-rader."""
    p = conn.execute("SELECT * FROM person WHERE id = ?", (pid,)).fetchone()
    if not p:
        raise LookupError("Personen finns inte i registret.")
    if p["kalla"] not in ("MANUELL", "IMPORT"):
        raise PermissionError("Personer som hämtas från Google eller demo ändras inte här.")
    andrade = []
    uppd = {}
    if "klass" in form_data and p["typ"] == "ELEV":
        ny_klass = _rensa(form_data.get("klass"))[:80] or None
        if ny_klass != p["klass"]:
            uppd["klass"] = ny_klass
            andrade.append("klass")
    if "enhet" in form_data:
        ny_enhet = _rensa(form_data.get("enhet"))[:80] or None
        if ny_enhet != p["enhet"]:
            uppd["enhet"] = ny_enhet
            andrade.append("enhet")
    if "titel" in form_data and p["typ"] == "PERSONAL":
        ny_titel = _rensa(form_data.get("titel"))[:120] or None
        if ny_titel != p["titel"]:
            uppd["titel"] = ny_titel
            andrade.append("titel")
    if "aktiv" in form_data and str(form_data.get("aktiv")).strip() in ("0", "1"):
        ny_aktiv = int(str(form_data.get("aktiv")).strip())
        if ny_aktiv != p["aktiv"]:
            uppd["aktiv"] = ny_aktiv
            andrade.append("aktiv")
    mentor_andrad = False
    ny_mid = None
    if "mentor_id" in form_data and p["typ"] == "ELEV":
        raw = str(form_data.get("mentor_id") or "").strip()
        if raw:
            if not raw.isdigit() or not conn.execute(
                "SELECT 1 FROM person WHERE id = ? AND typ = 'PERSONAL' AND aktiv = 1", (int(raw),)
            ).fetchone():
                raise ValueError(("Vald mentor finns inte i registret.", "mentor_id"))
            ny_mid = int(raw)
        mentor_andrad = True
        andrade.append("mentor_id")

    with conn:
        if uppd:
            sql_set = ", ".join(f"{k} = ?" for k in uppd)
            conn.execute(f"UPDATE person SET {sql_set} WHERE id = ?", (*uppd.values(), pid))
        if mentor_andrad:
            conn.execute("DELETE FROM person_mentor WHERE elev_id = ? AND kalla IN ('MANUELL', 'IMPORT')", (pid,))
            if ny_mid is not None:
                conn.execute("INSERT OR IGNORE INTO person_mentor (elev_id, mentor_id, kalla) VALUES (?, ?, 'MANUELL')",
                             (pid, ny_mid))
        if andrade:
            logg(conn, aktor[0], "UPDATE", "person", pid,
                 efter=json.dumps({"typ": p["typ"], "kalla": p["kalla"], "andrade": sorted(set(andrade))}),
                 kanal=kanal, aktor_id=aktor[1])
    return {"ok": True, "andrade": sorted(set(andrade))}


def satt_person_aktiv(conn, pid: int, aktiv: bool, aktor=("ANVANDARE", None), kanal="ADMIN") -> int:
    """Aktivera eller inaktivera en person i skolregistret (t.ex. som slutat)."""
    p = conn.execute("SELECT id, typ, kalla, aktiv FROM person WHERE id = ?", (pid,)).fetchone()
    if not p:
        raise LookupError("Personen finns inte i registret.")
    ny = 1 if aktiv else 0
    if p["aktiv"] != ny:
        with conn:
            conn.execute("UPDATE person SET aktiv = ? WHERE id = ?", (ny, pid))
            if not ny:  # Personalingången stängs för den som har slutat (säkerhetsgranskningen pass 03)
                conn.execute("DELETE FROM porten WHERE lower(epost) IN (SELECT lower(epost) FROM person WHERE id = ? "
                             "AND epost IS NOT NULL)", (pid,))
            logg(conn, aktor[0], "UPDATE", "person", pid,
                 efter=json.dumps({"typ": p["typ"], "aktiv": ny}), kanal=kanal, aktor_id=aktor[1])
    return ny
