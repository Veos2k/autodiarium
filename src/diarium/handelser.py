"""Sedan sist: vad andra användare har gjort sedan personens förra inloggning (ur loggen)."""
import json
import re

from .service import _utc, diarienummer


def _klipp(text, langd=80):
    text = (text or "").strip()
    return text[:langd] + "…" if len(text) > langd else text


def _handling(conn, hid):
    h = conn.execute("SELECT h.id, h.beskrivning, h.sekretess_falt, h.lopnr, a.arende_nr FROM handling h "
                     "LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = ?", (hid,)).fetchone()
    if not h:
        return None
    # Beskrivningen är alltid neutral. Bara äldre handlingar kan ha den dold: då visas bara numret.
    dold = "beskrivning" in json.loads(h["sekretess_falt"] or "[]") or not (h["beskrivning"] or "").strip()
    return f"handling {diarienummer(h['lopnr'], h['arende_nr']) or h['id']}" + ("" if dold else f": {_klipp(h['beskrivning'])}"), f"/handlingar/{h['id']}"


def _arende(conn, aid):
    a = conn.execute("SELECT id, arende_nr, rubrik, typ FROM arende WHERE id = ?", (aid,)).fetchone()
    if not a:
        return None
    if (a["typ"] or "").startswith("BEGARAN"):
        b = conn.execute("SELECT id FROM begaran WHERE arende_id = ?", (a["id"],)).fetchone()
        return (f"begäran {a['arende_nr']}", f"/begaran/{b['id']}") if b else None
    return f"ärende {a['arende_nr']}" + (f": {_klipp(a['rubrik'])}" if a["rubrik"] else ""), f"/arenden/{a['id']}"


def _begaran(conn, bid):
    b = conn.execute("SELECT b.id, a.arende_nr FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id WHERE b.id = ?",
                     (bid,)).fetchone()
    return (f"begäran {b['arende_nr'] or b['id']}", f"/begaran/{b['id']}") if b else None


def _via(conn, sql, rad_id, slag):
    """Slå upp en rad som pekar på en begäran (begaran_id) eller handling (handling_id)."""
    r = conn.execute(sql, (rad_id,)).fetchone()
    return slag(conn, r[0]) if r and r[0] is not None else None


def _beslut(conn, rad_id):
    r = conn.execute("SELECT b.id FROM beslut s JOIN begaran b ON b.arende_id = s.arende_id WHERE s.id = ?", (rad_id,)).fetchone()
    return _begaran(conn, r[0]) if r else None


def _anvandare(conn, rad_id):
    r = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (rad_id,)).fetchone()
    return (f"användaren {r[0]}", INSTALLNINGAR) if r else None


def _tagg(conn, rad_id):
    r = conn.execute("SELECT namn FROM tagg WHERE id = ?", (rad_id,)).fetchone()
    return (f"taggen {r[0]}", INSTALLNINGAR) if r else None


def _maskning(conn, rad_id):
    return _via(conn, "SELECT f.handling_id FROM maskning m JOIN fil f ON f.id = m.fil_id WHERE m.id = ?", rad_id, _handling)


def _rattelse(conn, rad_id):
    r = conn.execute("SELECT handling_id FROM rattelse WHERE id = ?", (rad_id,)).fetchone()
    return _handling(conn, r[0]) if r and r[0] is not None else None


def _overklagande(conn, rad_id):
    r = conn.execute("SELECT begaran_id FROM overklagande WHERE id = ?", (rad_id,)).fetchone()
    return _begaran(conn, r[0]) if r and r[0] is not None else None


def _elev(conn, lank):
    """Gäller länken ett elevärende eller en handling i ett (säkerhetsgranskningen pass 03)?"""
    from .service import ELEVARENDE_TYPER
    from .soklista import elev_handling
    m = re.fullmatch(r"/(arenden|handlingar)/(\d+)", lank or "")
    if not m:
        return False
    if m[1] == "handlingar":
        return elev_handling(conn, int(m[2]))
    typ = conn.execute("SELECT typ FROM arende WHERE id = ?", (int(m[2]),)).fetchone()
    return bool(typ) and typ[0] in ELEVARENDE_TYPER


INSTALLNINGAR = "/installningar"  # bara registratorn kan öppna sidan: andra får händelsen utan länk


# (tabell, åtgärd) -> (standardverb, uppslag av vad det gäller). Allt annat (inloggning, läsning, chatt, filer ...) visas inte.
HANDELSER = {
    ("handling", "CREATE"): ("registrerade", _handling),
    ("handling", "UPDATE"): ("ändrade", _handling),
    ("arende", "CREATE"): ("skapade", _arende),
    ("arende", "UPDATE"): ("ändrade", _arende),
    ("begaran", "CREATE"): ("registrerade", _begaran),
    ("begaran", "UPDATE"): ("ändrade", _begaran),
    ("beslut", "CREATE"): ("fattade beslut i", _beslut),
    ("beslut", "DECIDE"): ("fattade beslut i", _beslut),
    ("begaran_kommentar", "CREATE"): ("kommenterade", lambda c, i: _via(c, "SELECT begaran_id FROM begaran_kommentar WHERE id = ?", i, _begaran)),
    ("utlamning_lank", "CREATE"): ("skapade en hämtlänk i", lambda c, i: _via(c, "SELECT begaran_id FROM utlamning_lank WHERE id = ?", i, _begaran)),
    ("maskning", "CREATE"): ("maskade en fil i", _maskning),
    ("maskning", "UPDATE"): ("ändrade maskningen i", _maskning),
    ("delegation", "CREATE"): ("gjorde ett utkast till delegationsbeslut", lambda c, i: ("", INSTALLNINGAR)),
    ("delegation", "UPDATE"): ("ändrade vem som får besluta", lambda c, i: ("", INSTALLNINGAR)),
    ("anvandare", "CREATE"): ("lade till", _anvandare),
    ("anvandare", "UPDATE"): ("ändrade", _anvandare),
    ("tagg", "CREATE"): ("skapade", _tagg),
    ("tagg", "UPDATE"): ("ändrade", _tagg),
    ("rattelse", "UPDATE"): ("ändrade rättelsen i", _rattelse),
    ("overklagande", "UPDATE"): ("ändrade", _overklagande),
}


# Fält som betyder mycket om de ändras: svenska substantiv i bestämd form.
# Används när _verb ser vilka fält som har ändrats i en UPDATE.
FALT_SVERSKA = {
    "beskrivning": "beskrivningen",
    "datum": "datumet",
    "riktning": "riktningen",
    "allman_status": "om handlingen är allmän",
    "process_kod": "processen",
    "process": "processen",
    "kanal": "kanalen",
    "avsandare": "avsändaren",
    "mottagare": "mottagaren",
    "rubrik": "rubriken",
    "status": "statusen",
    "tilldelad_id": "vem som är ansvarig",
    "onskad_form": "önskad form",
    "sokord": "sökorden",
    "taggar": "taggarna",
    "sekretess_lagrum": "sekretessmarkeringen",
    "sekretess_falt": "de dolda fälten",
    }


def _verb(tabell, atgard, fore, efter, orsak, standard):
    """Gissa ett tydligt verb från vad som faktiskt ändrades.
    Om inget går att säga: standard (t.ex. 'ändrade')."""
    try:
        efter_d = json.loads(efter) if efter else {}
    except (json.JSONDecodeError, TypeError):
        efter_d = {}
    try:
        fore_d = json.loads(fore) if fore else {}
    except (json.JSONDecodeError, TypeError):
        fore_d = {}

    if tabell == "handling":
        if atgard == "CREATE":
            if orsak and "Tjänsteanteckning" in orsak:
                return "skrev en tjänsteanteckning, {}"
            if orsak and "Registrerad i Skapa" in orsak:
                return "registrerade"
            # Skapa via Skapa med svar på begäran?
            if isinstance(efter_d, dict) and "svar_pa_begaran" in efter_d:
                return "skrev svar i"
            return standard
        # UPDATE
        if orsak and "Tjänsteanteckning" in orsak:
            return "skrev en tjänsteanteckning, {}"
        if isinstance(efter_d, dict):
            # Granskad/godkänd?
            if "granskad_av" in efter_d and efter_d["granskad_av"]:
                return "granskade och godkände"
            # Kopplad/okopplad från ärende?
            if "arende_id" in efter_d:
                if efter_d["arende_id"] is not None:
                    return "lade {} i ett ärende"
                return "tog {} ur ärendet"
            # Sekretess?
            if "sekretess_lagrum" in efter_d or "sekretess_falt" in efter_d:
                return "ändrade sekretessmarkeringen på"
            # Taggar?
            if "taggar" in efter_d:
                return "ändrade taggarna på"
            # Makulerad?
            if "makulerad" in efter_d:
                return "makulerade felregistreringen {}"
            # Allmän status / process?
            if "status" in efter_d and "process" in efter_d:
                return "ändrade klassningen av"
            # Specifika fält: 1-2 fält -> namnge, 3+ -> allmänt
            nycklar = [k for k in efter_d.keys() if k not in ("arende_forslag",)]
            if len(nycklar) == 1:
                f = nycklar[0]
                if f in FALT_SVERSKA:
                    return f"ändrade {FALT_SVERSKA[f]} på"
                return standard
            if len(nycklar) == 2 and all(f in FALT_SVERSKA for f in nycklar):
                return f"ändrade {FALT_SVERSKA[nycklar[0]]} och {FALT_SVERSKA[nycklar[1]]} på"
            if len(nycklar) >= 3:
                return "ändrade uppgifterna i"
    elif tabell == "arende":
        if atgard == "CREATE":
            return standard
        # UPDATE
        if isinstance(efter_d, dict):
            if "status" in efter_d:
                if efter_d["status"] == "AVSLUTAD":
                    return "avslutade"
                if efter_d["status"] == "OPPEN":
                    return "öppnade igen"
            if "rubrik" in efter_d:
                return "ändrade rubriken på"
    elif tabell == "begaran":
        if atgard == "CREATE":
            return standard
        # UPDATE
        if isinstance(efter_d, dict):
            if "status" in efter_d:
                if efter_d["status"] == "EXPEDIERAD":
                    return "skickade beslutet i"
            if "tilldelad_id" in efter_d:
                if efter_d["tilldelad_id"]:
                    # Jämför med fore: blev den tilldelad eller avtilldelad?
                    if "tilldelad_id" in fore_d and not fore_d["tilldelad_id"]:
                        return "tog över"
                    return "tilldelade"
                return "tog bort ansvarig i"
            if "legitimation_kontrollerad" in efter_d and efter_d.get("legitimation_kontrollerad"):
                return "kontrollerade legitimationen i"
            if "provning" in efter_d:
                return "prövade handlingarna i"
            if "onskad_form" in efter_d:
                return "ändrade önskad form i"
            if "sokord" in efter_d:
                return "ändrade sökorden i"
            if "postadress" in efter_d:
                return "ändrade postadressen i"
            if "ombud_namn" in efter_d:
                return "ändrade ombudsuppgifterna i"
            if "fullmakt_handling_id" in efter_d or "fullmakt_kontrollerad" in efter_d:
                return "ändrade fullmaktsuppgifterna i"
            if "lagt_till" in efter_d:
                return "lade handlingar i"
            if "tog_bort" in efter_d:
                return "tog bort en handling i"
            if "mottagningsbevis_at" in efter_d:
                return "registrerade mottagningsbevis i"
    elif tabell == "anvandare":
        if atgard == "CREATE":
            return standard
        # UPDATE
        if isinstance(efter_d, dict):
            if "aktiv" in efter_d:
                if efter_d["aktiv"] == 0:
                    return "stängde av"
                return "aktiverade"
            if "roll" in efter_d:
                return "bytte roll för"
            if "far_besluta" in efter_d:
                return "ändrade beslutsrätten för"
            if "tema" in efter_d:
                return "ändrade tema för"
            if "datumformat" in efter_d:
                return "ändrade datumformat för"
    elif tabell == "delegation":
        if atgard == "CREATE":
            return "gjorde ett utkast till delegationsbeslut"
        # UPDATE
        if isinstance(efter_d, dict):
            if "status" in efter_d:
                if efter_d["status"] == "GALLER":
                    return "registrerade ett delegationsbeslut"
                if efter_d["status"] == "BORTTAGET":
                    return "tog bort ett utkast till delegationsbeslut"
            if "typ" in efter_d and efter_d["typ"] == "ATERKALLELSE":
                if "status" in efter_d and efter_d["status"] == "REGISTRERAD":
                    return "registrerade en återkallelse"
    elif tabell == "tagg":
        if atgard == "CREATE":
            return "skapade"
        # UPDATE
        if isinstance(efter_d, dict):
            if "godkand" in efter_d:
                if efter_d["godkand"]:
                    return "godkände"
                return "avböjde"
    elif tabell == "maskning":
        if atgard == "CREATE":
            return "maskade en fil i"
        # UPDATE
        if isinstance(efter_d, dict):
            if "status" in efter_d:
                if efter_d["status"] == "GODKAND":
                    return "godkände maskningen i"
                if efter_d["status"] == "AVSLAGEN":
                    return "avböjde maskningen i"
                if efter_d["status"] == "BORTTAGEN":
                    return "tog bort maskningen i"
    elif tabell == "rattelse":
        if isinstance(efter_d, dict):
            if "status" in efter_d:
                if efter_d["status"] == "GODKAND":
                    return "godkände en rättelse i"
                if efter_d["status"] == "AVSLAGEN":
                    return "avböjde en rättelse i"
    elif tabell == "overklagande":
        # Behåll standard "ändrade"
        pass

    return standard


def andras_handelser(conn, user, fran):
    """Andra användares händelser efter fran (UTC-text), nyast först, i samma form som notiserna: {ts, skal, lank}.
    Samma person, objekt och verb visas en gång (den senaste)."""
    namn = {str(r[0]): r[1] for r in conn.execute("SELECT id, namn FROM anvandare")}
    ut, sedda, obj_cache, elev_cache = [], set(), {}, {}
    utan_elev = user["roll"] in ("REVISOR", "HUVUDMAN")  # som auth.eht_grind: elevärendena syns inte för dem
    for r in conn.execute("SELECT ts, aktor_id, tabell, rad_id, atgard, fore, efter, orsak FROM audit_logg "
                          "WHERE aktor_typ = 'ANVANDARE' AND aktor_id != ? ORDER BY id DESC LIMIT 1000",
                          (str(user["id"]),)):
        if _utc(r["ts"]) <= fran:
            break
        typ = HANDELSER.get((r["tabell"], r["atgard"]))
        if not typ:
            continue
        # Tydligare verb: se vad som faktiskt ändrades i efter/fore.
        verb = _verb(r["tabell"], r["atgard"], r["fore"], r["efter"], r["orsak"], typ[0])
        # Dedup på (person, objekt, verb) så att olika åtgärder på samma rad syns.
        nyckel = (r["aktor_id"], r["tabell"], r["rad_id"], verb)
        # En tjänsteanteckning registreras och fylls i som två steg: visa den en gång.
        if verb == "registrerade" and (r["aktor_id"], r["tabell"], r["rad_id"], "skrev en tjänsteanteckning, {}") in sedda:
            continue
        if nyckel in sedda:
            continue
        sedda.add(nyckel)
        nyckel_obj = (r["tabell"], r["atgard"], r["rad_id"])
        if nyckel_obj not in obj_cache:
            obj_cache[nyckel_obj] = typ[1](conn, r["rad_id"])
        vad = obj_cache[nyckel_obj]
        if vad and utan_elev:
            if vad[1] not in elev_cache:
                elev_cache[vad[1]] = _elev(conn, vad[1])
            if elev_cache[vad[1]]:
                continue
        if vad:
            lank = None if vad[1] == INSTALLNINGAR and user["roll"] != "ADMIN" else vad[1]
            # Verbet kan ange var objektet står ("lade {} i ett ärende"), annars står det sist.
            vad_text = verb.format(vad[0]) if "{}" in verb else f"{verb} {vad[0]}".strip()
            ut.append({"ts": r["ts"], "skal": f"{namn.get(r['aktor_id'], 'En användare')} {vad_text}", "lank": lank})
    return ut
