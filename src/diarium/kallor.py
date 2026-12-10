"""Vägar in i diariet (källor). Uppladdning i Skapa, e-post och skannermapp finns i dag.
De andra är platshållare: de visas inte för användaren (Inställningar visar bara vägar som finns, 2026-11-14) och kan
byggas ut en i taget.

Så lägger en utvecklare till en källa:
1. Skriv en underklass till Kalla med hamta(), som ger nya filer som (filnamn, bytes, mime, metadata).
2. Sätt status = "AKTIV" när den är klar, och kör den från watch.py (samma mönster som poll_folder och poll_imap).
3. Varje fil går via intake.ingest(). Ingen källa får ändra eller radera något i diariet.
"""
import os

from . import epost


class Kalla:
    id = ""
    namn = ""
    beskrivning = ""
    kanal = "INTAKE"  # koden som sparas i handling.kanal
    status = "KOMMER"  # AKTIV, EJ_INSTALLD eller KOMMER

    def aktiv(self):
        return self.status == "AKTIV"

    def hamta(self):
        """Nya filer från källan: lista med (filnamn, data, mime, metadata). Platshållare gör ingenting."""
        raise NotImplementedError(f"Källan {self.namn} är inte byggd än.")


class Uppladdning(Kalla):
    id, namn, kanal, status = "UPPLADDNING", "Uppladdning i Skapa", "UPLOAD", "AKTIV"
    beskrivning = "Dra in filer eller välj dem på datorn. Alla filtyper sparas."


class Epost(Kalla):
    id, namn, kanal = "EPOST", "E-post till diariets adress", "MEJL"
    beskrivning = "Mejl till diariets adress (till exempel arkiv@) hämtas automatiskt, med bilagor."

    @property
    def status(self):
        return "AKTIV" if epost.imap_konto() else "EJ_INSTALLD"


class Skanner(Kalla):
    id, namn, kanal = "SKANNER", "Inlämningsmappar", "SKANNER"
    beskrivning = ("Filer som läggs i en inlämningsmapp, till exempel från skannern eller från personalen, hämtas "
                   "automatiskt. Mapparna väljs i Inställningar.")
    conn = None  # sätts av lista(conn) så att mapparna i Inställningar räknas

    @property
    def status(self):
        if os.environ.get("DIARIUM_SCAN_DIR") or os.environ.get("DIARIUM_EGNA_DIR"):
            return "AKTIV"
        return "AKTIV" if self.conn is not None and mappar(self.conn) else "EJ_INSTALLD"


class LamnaIn(Kalla):
    id, namn, kanal = "LAMNA_IN", "Lämna in (personalen)", "INLAMNING"
    beskrivning = ("Personalen lämnar in filer utan konto på Personalingång. AI-stödet bedömer först om de ska sparas; "
                   "det som inte ska sparas bestämmer registratorn om.")
    conn = None

    @property
    def status(self):
        from .inlamning import pa
        return "AKTIV" if self.conn is None or pa(self.conn) else "AVSTANGD"


class GoogleDrive(Kalla):
    id, namn, kanal = "GOOGLE_DRIVE", "Google Drive-mapp", "GOOGLE_DRIVE"
    beskrivning = "Filer som läggs i en delad mapp i Google Drive."


class GoogleChat(Kalla):
    id, namn, kanal = "GOOGLE_CHAT", "Google Chat", "GOOGLE_CHAT"
    beskrivning = "Meddelanden och filer i ett utvalt chattutrymme."


class InfoMentor(Kalla):
    id, namn, kanal = "INFOMENTOR", "InfoMentor", "INFOMENTOR"
    beskrivning = "Meddelanden från vårdnadshavare och dokument från lärplattformen."


class Nextcloud(Kalla):
    id, namn, kanal = "NEXTCLOUD", "Nextcloud-mapp", "NEXTCLOUD"
    beskrivning = "Filer som läggs i en delad mapp i Nextcloud."


KALLOR = [Uppladdning(), Epost(), Skanner(), LamnaIn(), GoogleDrive(), GoogleChat(), InfoMentor(), Nextcloud()]

STATUS_TEXT = {"AKTIV": "Aktiv", "EJ_INSTALLD": "Inte inställd", "KOMMER": "Kommer senare", "AVSTANGD": "Stängd"}


def lista(conn=None):
    """Källorna för sidorna: id, namn, beskrivning, status och statustext."""
    KALLOR[2].conn = conn
    KALLOR[3].conn = conn
    return [{"id": k.id, "namn": k.namn, "beskrivning": k.beskrivning, "status": k.status,
             "status_text": STATUS_TEXT[k.status]} for k in KALLOR]


# --- Inlämningsmappar (användaren 2026-10-10, 2026-10-19) -------------------------------------------------------
# En inlämningsmapp är en mapp där skannern eller personalen lägger filer som ska in i diariet. diarium-watch hämtar
# filerna och registrerar dem. Varje mapp har en beskrivning (vad som läggs där, en ledtråd till AI-stödet), kan
# hämtas hela tiden eller en gång om dagen vid en viss tid, kan vara aktiv eller pausad, och behåller filerna eller
# flyttar dem till undermappen hamtat/, där de tas bort efter SPARA_DAGAR. Samma fil registreras aldrig två gånger.
import json  # noqa: E402
import re  # noqa: E402

# Äldre mappar hade en typ i stället för en beskrivning.
MAPP_TYPER = {"SKANNER": "Inkommet, till exempel skannade brev",
              "EGEN": "Skolans egna dokument, till exempel tjänsteanteckningar"}
SPARA_DAGAR = 7  # hämtade filer ligger kvar en vecka i hamtat/ (användaren 2026-10-19)
HAMTAT = "hamtat"
# Systemets egna mappar och systemmappar kan inte vara inlämningsmappar.
_FORBJUDNA = ("/", "/bin", "/boot", "/dev", "/etc", "/lib", "/lib64", "/proc", "/root", "/run", "/sbin", "/sys",
              "/usr", "/var", "/home", "/tmp")
# Mappar där inget under heller får vara inlämningsmapp (där ligger systemets filer och hemligheter).
_SYSTEM = ("/bin", "/boot", "/dev", "/etc", "/lib", "/lib64", "/proc", "/root", "/run", "/sbin", "/sys", "/usr")
_TID = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _mapp(m):
    """En mapp med alla fält, också för mappar som sparades före 2026-10-19."""
    typ = m.get("typ") if m.get("typ") in MAPP_TYPER else None
    return {"sokvag": m["sokvag"], "beskrivning": m.get("beskrivning") or MAPP_TYPER.get(typ, ""),
            "kanal": "EGEN" if typ == "EGEN" else m.get("kanal") or ("SKANNER" if typ else "UPPLADDNING"),
            "tid": m.get("tid") or "", "behall": bool(m.get("behall")), "aktiv": m.get("aktiv", True) is not False}


def mappar(conn):
    """Inlämningsmapparna i Inställningar: [{"sokvag", "beskrivning", "kanal", "tid", "behall", "aktiv"}]."""
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'inlamningsmappar'").fetchone()
    try:
        lista = json.loads(r[0]) if r and r[0] else []
    except ValueError:
        lista = []
    return [_mapp(m) for m in lista if isinstance(m, dict) and m.get("sokvag")]


def lage(conn):
    """När diarium-watch senast gick igenom varje mapp: {sokvag: {"at", "antal", "fel", "senast_nya_at",
    "senast_nya_antal", "dag"}}. antal: nya filer vid den senaste kontrollen."""
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'inlamningsmappar_lage'").fetchone()
    try:
        return json.loads(r[0]) if r and r[0] else {}
    except ValueError:
        return {}


def _spara(conn, lista, user, fore):
    from .db import logg
    ny = json.dumps(lista, ensure_ascii=False)
    with conn:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('inlamningsmappar', ?)", (ny,))
        logg(conn, "ANVANDARE", "UPDATE", "installning", "inlamningsmappar", aktor_id=str(user["id"]),
             fore=json.dumps(fore, ensure_ascii=False), efter=ny)


def _kontrollera(beskrivning, tid):
    beskrivning = " ".join(str(beskrivning or "").split())
    if not beskrivning:
        raise ValueError("Beskriv vad som läggs i mappen.")
    if len(beskrivning) > 300:
        raise ValueError("Beskrivningen får vara högst 300 tecken.")
    tid = str(tid or "").strip()
    if tid and not _TID.match(tid):
        raise ValueError("Skriv tiden som tt:mm, till exempel 18:00, eller lämna fältet tomt.")
    return beskrivning, tid


def kontrollera_sokvag(sokvag):
    """Normaliserad sökväg som får vara inlämningsmapp, annars ValueError."""
    sokvag = (sokvag or "").strip()
    if not sokvag.startswith("/") or re.search(r"[\x00-\x1f]", sokvag) or len(sokvag) > 400:
        raise ValueError("Välj mappen, eller skriv hela sökvägen, till exempel /srv/diarium/inlamning.")
    # realpath: "//etc" och symboliska länkar blir den mapp som faktiskt läses (säkerhetsgranskningen pass 03).
    sokvag = os.path.realpath(sokvag)
    if (sokvag in _FORBJUDNA or "/." in sokvag or os.path.dirname(sokvag) == "/home"
            or any(sokvag.startswith(s + "/") for s in _SYSTEM)):
        raise ValueError("Välj en egen mapp för inlämningen, inte en systemmapp.")
    egna = [os.environ.get(k) for k in ("DIARIUM_DB", "DIARIUM_STORE")]
    for e in filter(None, egna):
        e = os.path.normpath(os.path.dirname(e) if e.endswith(".db") else e)
        if sokvag == e or sokvag.startswith(e + "/") or e.startswith(sokvag + "/"):
            raise ValueError("Mappen får inte ligga i diariets egen databas- eller filmapp.")
    return sokvag


def mapp_lagg_till(conn, sokvag, user, beskrivning="", tid="", behall=False, typ=None):
    """Lägg till en inlämningsmapp. ValueError med ett begripligt fel. typ: bara för äldre anrop (SKANNER, EGEN)."""
    if typ and not beskrivning:
        if typ not in MAPP_TYPER:
            raise ValueError("Beskriv vad som läggs i mappen.")
        beskrivning = MAPP_TYPER[typ]
    beskrivning, tid = _kontrollera(beskrivning, tid)
    sokvag = kontrollera_sokvag(sokvag)
    fore = mappar(conn)
    if any(m["sokvag"] == sokvag for m in fore):
        raise ValueError("Mappen finns redan i listan.")
    if any(sokvag.startswith(m["sokvag"] + "/") or m["sokvag"].startswith(sokvag + "/") for m in fore):
        raise ValueError("En inlämningsmapp kan inte ligga i en annan.")
    ny = {"sokvag": sokvag, "beskrivning": beskrivning, "kanal": "EGEN" if typ == "EGEN" else
          ("SKANNER" if typ == "SKANNER" else "UPPLADDNING"), "tid": tid, "behall": bool(behall), "aktiv": True}
    _spara(conn, fore + [ny], user, fore)
    if sokvag in tidigare(conn):
        _spara_tidigare(conn, [p for p in tidigare(conn) if p != sokvag])
    return sokvag


def mapp_andra(conn, sokvag, user, **nya):
    """Ändra en mapp: beskrivning, tid, behall eller aktiv."""
    fore = mappar(conn)
    m = next((x for x in fore if x["sokvag"] == sokvag), None)
    if m is None:
        raise ValueError("Mappen finns inte i listan.")
    efter = dict(m, **{k: v for k, v in nya.items() if k in ("beskrivning", "tid", "behall", "aktiv")})
    efter["beskrivning"], efter["tid"] = _kontrollera(efter["beskrivning"], efter["tid"])
    efter["behall"], efter["aktiv"] = bool(efter["behall"]), bool(efter["aktiv"])
    _spara(conn, [efter if x["sokvag"] == sokvag else x for x in fore], user, fore)
    return efter


def mapp_ta_bort(conn, sokvag, user):
    """Ta bort en inlämningsmapp ur listan. Filerna i mappen rörs inte."""
    fore = mappar(conn)
    kvar = [m for m in fore if m["sokvag"] != sokvag]
    if len(kvar) == len(fore):
        raise ValueError("Mappen finns inte i listan.")
    _spara(conn, kvar, user, fore)
    _spara_tidigare(conn, tidigare(conn) + [sokvag])  # mappen får filen "bevakar inte"


def bladdra(sokvag):
    """Mapparna i en mapp på servern, för dialogen Välj mapp. Dolda mappar visas inte."""
    sokvag = os.path.normpath((sokvag or "").strip() or os.environ.get("DIARIUM_MAPP_START") or "/")
    if not sokvag.startswith("/") or not os.path.isdir(sokvag):
        raise ValueError("Mappen finns inte.")
    try:
        # scandir ger filtypen utan extra anrop per post – snabbt även på nätverksdiskar.
        namn = sorted((e.name for e in os.scandir(sokvag) if not e.name.startswith(".") and e.is_dir()), key=str.lower)
    except OSError:
        raise ValueError("Mappen går inte att läsa.")
    try:
        kontrollera_sokvag(sokvag)
        kan = True
    except ValueError:
        kan = False
    return {"sokvag": sokvag, "foralder": os.path.dirname(sokvag) if sokvag != "/" else None,
            "mappar": namn[:500], "kan_valjas": kan}


def skapa_mapp(foralder, namn):
    """Skapa en ny mapp i dialogen Välj mapp. Returnerar sökvägen."""
    namn = str(namn or "").strip()
    if not namn or "/" in namn or namn.startswith(".") or len(namn) > 100 or re.search(r"[\x00-\x1f]", namn):
        raise ValueError("Skriv ett namn på mappen, utan snedstreck.")
    ny = os.path.join(os.path.normpath(foralder or "/"), namn)
    kontrollera_sokvag(ny)
    try:
        os.makedirs(ny, exist_ok=False)
    except FileExistsError:
        raise ValueError("Det finns redan en mapp med det namnet.")
    except OSError as e:
        raise ValueError(f"Mappen gick inte att skapa: {e.strerror}.")
    return ny


# --- Skyltfiler och indexfil (användaren 2026-10-19) -----------------------------------------------------------
# I varje inlämningsmapp ligger en textfil vars namn säger om diariet bevakar mappen. I mappen ovanför (roten för
# inlämningen) ligger en indexfil som beskriver alla mappar och de andra vägarna in i diariet. Det hjälper den som
# inte har ett konto. diarium-watch skriver filerna varje varv: tar någon bort en fil skapas den igen. Systemet tar
# aldrig bort dem, utom att filen för en bevakad mapp byts mot filen för en obevakad, och tvärtom.
SKYLT_PA = "_DIARIET BEVAKAR MAPPEN.txt"
SKYLT_AV = "_DIARIET BEVAKAR INTE MAPPEN.txt"
INDEX = "_LÄS MIG - lämna handlingar till diariet.txt"
SKYLTAR = {SKYLT_PA, SKYLT_AV, INDEX}


def tidigare(conn):
    """Mappar som har tagits bort ur listan. De får filen "bevakar inte" så länge de finns kvar."""
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'inlamningsmappar_tidigare'").fetchone()
    try:
        return [p for p in json.loads(r[0]) if isinstance(p, str)] if r and r[0] else []
    except ValueError:
        return []


def _spara_tidigare(conn, lista):
    with conn:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('inlamningsmappar_tidigare', ?)",
                     (json.dumps(sorted(set(lista)), ensure_ascii=False),))


def index_rot(sokvagar):
    """Mappen där indexfilen ligger: den gemensamma mappen ovanför inlämningsmapparna. None om den är en systemmapp
    (till exempel / när mapparna ligger på helt olika ställen)."""
    if not sokvagar:
        return None
    rot = os.path.commonpath([os.path.dirname(p) for p in sokvagar])
    return None if rot in _FORBJUDNA else rot


def _tid_text(m):
    return f"en gång om dagen, kl. {m['tid'].replace(':', '.').zfill(8)}" if m["tid"] else "hela tiden (ungefär varje halvminut)"  # zfill: 8.00 -> 08.00


def _efter_text(m):
    if m["behall"]:
        return "Filerna ligger kvar i mappen. Samma fil registreras bara en gång."
    return (f"Filerna flyttas till undermappen \"{HAMTAT}\" och tas bort därifrån efter {SPARA_DAGAR} dagar. "
            "Handlingarna finns kvar i diariet.")


def _klocka(iso):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    try:
        return datetime.fromisoformat(iso).astimezone(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return ""


def idag(rad, datum):
    """Dygnsstatistiken för en mapp: {"inlasta", "fel": [{"at", "text"}], "notiser": [...]}, tom om den är gammal."""
    d = (rad or {}).get("idag") or {}
    return d if d.get("datum") == datum else {"datum": datum, "inlasta": 0, "fel": [], "notiser": []}


def _lage_text(m, rad, datum):
    rad = rad or {}
    d = idag(rad, datum)
    rader = [f"Senast kontrollerad: {_klocka(rad.get('at')) or 'inte än'}",
             f"Inlästa i dag: {d['inlasta']}" + (f" (fel i dag: {len(d['fel'])})" if d["fel"] else "")]
    if rad.get("fel"):
        rader.append(f"Fel vid senaste kontrollen: {rad['fel']}")
    return rader


def _uppgift(conn, nyckel):
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()
    return (r[0] or "").strip() if r else ""


def _andra_vagar(conn):
    rader = []
    epost_adress = _uppgift(conn, "huvudman_epost") or (epost.imap_konto() or ("", ""))[1]
    if epost_adress:
        rader.append(f"- Mejl: skicka handlingen till {epost_adress}. Mejlet och eventuella bilagor registreras i diariet.")
    rader.append("- Ladda upp filen i Autodiarium, själv eller med hjälp av någon som har ett konto.")
    rader.append("- Lämna handlingen på papper eller digitalt till någon som kan registrera den i systemet, "
                 "till exempel ledningen eller IT-ansvarig.")
    return rader


def _text_pa(conn, m, rad, datum, rot):
    namn = _uppgift(conn, "huvudman_namn")
    t = ["DIARIET BEVAKAR DEN HÄR MAPPEN", "",
         "Filer som läggs här registreras i diariet" + (f" hos {namn}" if namn else "") + ".", "",
         f"Vad som läggs här: {m['beskrivning']}",
         f"När mappen kontrolleras: {_tid_text(m)}",
         f"Efter hämtningen: {_efter_text(m)}", ""]
    t += _lage_text(m, rad, datum) + ["", "Bra att veta:",
         "- Du kan lämna filer av alla typer, till exempel PDF, Word, bilder och sparade mejl (.eml).",
         "- Lägg filerna direkt i mappen. Filer i undermappar hämtas inte.",
         "- En fil hämtas först när den har legat stilla i några sekunder. Tillfälliga filer (.tmp, .part) "
         "och filer som börjar med punkt hämtas inte.",
         "- Handlingar i diariet kan bli allmänna handlingar som vem som helst kan begära ut.",
         "- Den här filen skapas av diariet och registreras aldrig. Tar du bort den, skapas en ny."]
    if rot and os.path.dirname(m["sokvag"]) == rot:
        t.append(f'- I mappen ovanför finns "{INDEX}" med alla mappar och andra sätt att lämna handlingar.')
    return t


def _text_av(conn, sokvag, pausad, rot):
    t = ["DIARIET BEVAKAR INTE DEN HÄR MAPPEN", "",
         "Filer som läggs här kommer INTE in i diariet.", "",
         ("Mappen är pausad i diariet. Den hämtas igen när systemadministratören slår på den. Filer som redan "
          "ligger här hämtas då." if pausad else "Mappen är borttagen ur diariets lista över inlämningsmappar."), "",
         "Så lämnar du handlingar i stället:"]
    if rot:
        t.append(f'- Se "{INDEX}" i mappen ovanför: där står vilka mappar som bevakas.')
    t += _andra_vagar(conn)
    t += ["", "Den här filen skapas av diariet. Tar du bort den, skapas en ny."]
    return t


def _text_index(conn, rot, lista, nu_lage, borta, datum):
    namn = _uppgift(conn, "huvudman_namn")
    t = ["LÄMNA HANDLINGAR TILL DIARIET" + (f" – {namn}" if namn else ""), "",
         "Här finns mapparna som diariet hämtar filer från. Lägg filen i den mapp som passar.",
         "Allt som hämtas registreras i diariet och kan bli en allmän handling.", "", "MAPPAR", ""]
    for m in sorted(lista, key=lambda x: x["sokvag"]):
        rel = os.path.relpath(m["sokvag"], rot)
        if m["aktiv"]:
            t += [f"{rel}/  (bevakas)", f"  Vad som läggs här: {m['beskrivning']}",
                  f"  Kontrolleras: {_tid_text(m)}", f"  {_efter_text(m)}"]
            t += ["  " + r for r in _lage_text(m, nu_lage.get(m["sokvag"]), datum)]
        else:
            t += [f"{rel}/  (PAUSAD: lägg inga filer här just nu)", f"  Vad som läggs här: {m['beskrivning']}"]
        t.append("")
    for p in sorted(borta):
        if os.path.dirname(p) == rot or p.startswith(rot + "/"):
            t += [f"{os.path.relpath(p, rot)}/  (BEVAKAS INTE: lägg inga filer här)", ""]
    t += ["ANDRA SÄTT ATT LÄMNA HANDLINGAR", ""] + _andra_vagar(conn)
    url = os.environ.get("DIARIUM_PUBLIK_URL", "").strip()
    if url:
        t += ["", f"Diariet på webben: {url}"]
    t += ["", "Den här filen skapas av diariet och registreras aldrig. Tar du bort den, skapas en ny."]
    return t


def _skriv(mapp, namn, rader):
    """Skriv en textfil om innehållet har ändrats. Skrivs först till en dold fil, som inte hämtas."""
    p = os.path.join(mapp, namn)
    text = "\r\n".join(rader) + "\r\n"
    try:
        with open(p, "rb") as f:
            if f.read() == text.encode("utf-8-sig"):
                return
    except OSError:
        pass
    tmp = os.path.join(mapp, "." + namn + ".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        f.write(text)
    os.replace(tmp, p)


def _bort(mapp, namn):
    try:
        os.remove(os.path.join(mapp, namn))
    except FileNotFoundError:
        pass


def skylta(conn, lista, nu_lage, datum):
    """Skriv skyltfilerna i mapparna och indexfilen i roten. Fel (till exempel utan skrivrätt) hoppas över."""
    borta = [p for p in tidigare(conn) if p not in {m["sokvag"] for m in lista}]
    rot = index_rot([m["sokvag"] for m in lista] + borta)
    jobb = [(m["sokvag"], SKYLT_PA, SKYLT_AV, _text_pa(conn, m, nu_lage.get(m["sokvag"]), datum, rot))
            if m["aktiv"] else (m["sokvag"], SKYLT_AV, SKYLT_PA, _text_av(conn, m["sokvag"], True, rot))
            for m in lista]
    jobb += [(p, SKYLT_AV, SKYLT_PA, _text_av(conn, p, False, rot)) for p in borta]
    for mapp, namn, gammal, rader in jobb:
        if not os.path.isdir(mapp):
            continue
        try:
            _skriv(mapp, namn, rader)
            _bort(mapp, gammal)
        except OSError as e:
            print(f"Skyltfil i {mapp}: {e}")
    if rot and os.path.isdir(rot):
        try:
            _skriv(rot, INDEX, _text_index(conn, rot, lista, nu_lage, borta, datum))
        except OSError as e:
            print(f"Indexfil i {rot}: {e}")
    return rot
