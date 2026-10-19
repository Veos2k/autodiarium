"""Vägar in i diariet (källor). Uppladdning i Skapa, e-post och skannermapp finns i dag.
De andra är platshållare: de visas i Skapa och Inställningar som "Kommer senare" och kan byggas ut en i taget.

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


KALLOR = [Uppladdning(), Epost(), Skanner(), GoogleDrive(), GoogleChat(), InfoMentor(), Nextcloud()]

STATUS_TEXT = {"AKTIV": "Aktiv", "EJ_INSTALLD": "Inte inställd", "KOMMER": "Kommer senare"}


def lista(conn=None):
    """Källorna för sidorna: id, namn, beskrivning, status och statustext."""
    KALLOR[2].conn = conn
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
    sokvag = os.path.normpath(sokvag)
    if sokvag in _FORBJUDNA or "/." in sokvag:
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


def bladdra(sokvag):
    """Mapparna i en mapp på servern, för dialogen Välj mapp. Dolda mappar visas inte."""
    sokvag = os.path.normpath((sokvag or "").strip() or os.environ.get("DIARIUM_MAPP_START") or "/")
    if not sokvag.startswith("/") or not os.path.isdir(sokvag):
        raise ValueError("Mappen finns inte.")
    try:
        namn = sorted((n for n in os.listdir(sokvag) if not n.startswith(".")
                       and os.path.isdir(os.path.join(sokvag, n))), key=str.lower)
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
