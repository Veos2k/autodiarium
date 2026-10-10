"""Vägar in i diariet (källor). Uppladdning i Skapa, e-post och skannermapp finns i dag.
De andra är platshållare: de visas i Skapa och Inställningar som "Kommer senare" och kan byggas ut en i taget.

Så lägger en utvecklare till en källa:
1. Skriv en underklass till Kalla med hamta(), som ger nya filer som (filnamn, bytes, mime, metadata).
2. Sätt status = "AKTIV" när den är klar, och kör den från watch.py (samma mönster som poll_folder och poll_imap).
3. Varje fil går via intake.ingest(). Ingen källa får ändra eller radera något i diariet.
"""
import os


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
        return "AKTIV" if all(os.environ.get(k) for k in ("IMAP_HOST", "IMAP_USER", "IMAP_PASS")) else "EJ_INSTALLD"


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


# --- Inlämningsmappar (användaren 2026-10-10) -------------------------------------------------------------------
# En inlämningsmapp är en mapp där skannern eller personalen lägger filer som ska in i diariet. diarium-watch hämtar
# allt som läggs där, registrerar det och flyttar filen till undermappen done/. Där tas den bort efter SPARA_DAGAR.
# Diariet är det enda stället där handlingen finns: mappen är ingen förvaring, och ingen mappstruktur byggs.
import json  # noqa: E402
import re  # noqa: E402

MAPP_TYPER = {"SKANNER": "Inkommet, till exempel skannade brev",
              "EGEN": "Skolans egna dokument, till exempel tjänsteanteckningar"}
SPARA_DAGAR = 30
MAX_MAPPAR = 10
# Systemets egna mappar och systemmappar kan inte vara inlämningsmappar.
_FORBJUDNA = ("/", "/bin", "/boot", "/dev", "/etc", "/lib", "/lib64", "/proc", "/root", "/run", "/sbin", "/sys",
              "/usr", "/var", "/home", "/tmp")


def mappar(conn):
    """Inlämningsmapparna i Inställningar: [{"sokvag", "typ", "typ_text"}]."""
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'inlamningsmappar'").fetchone()
    try:
        lista = json.loads(r[0]) if r and r[0] else []
    except ValueError:
        lista = []
    return [{**m, "typ_text": MAPP_TYPER.get(m.get("typ"), "")} for m in lista
            if isinstance(m, dict) and m.get("sokvag") and m.get("typ") in MAPP_TYPER]


def lage(conn):
    """När diarium-watch senast gick igenom varje mapp: {sokvag: {"at", "antal", "fel"}}."""
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'inlamningsmappar_lage'").fetchone()
    try:
        return json.loads(r[0]) if r and r[0] else {}
    except ValueError:
        return {}


def _spara(conn, lista, user, fore):
    from .db import logg
    ny = json.dumps([{"sokvag": m["sokvag"], "typ": m["typ"]} for m in lista], ensure_ascii=False)
    with conn:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('inlamningsmappar', ?)", (ny,))
        logg(conn, "ANVANDARE", "UPDATE", "installning", "inlamningsmappar", aktor_id=str(user["id"]),
             fore=json.dumps([{"sokvag": m["sokvag"], "typ": m["typ"]} for m in fore], ensure_ascii=False), efter=ny)


def mapp_lagg_till(conn, sokvag, typ, user):
    """Lägg till en inlämningsmapp. ValueError med ett begripligt fel."""
    sokvag = (sokvag or "").strip()
    if typ not in MAPP_TYPER:
        raise ValueError("Välj vad som läggs i mappen.")
    if not sokvag.startswith("/") or re.search(r"[\x00-\x1f]", sokvag) or len(sokvag) > 400:
        raise ValueError("Skriv hela sökvägen till mappen, till exempel /srv/diarium/inlamning.")
    sokvag = os.path.normpath(sokvag)
    if sokvag in _FORBJUDNA or "/." in sokvag:
        raise ValueError("Välj en egen mapp för inlämningen, inte en systemmapp.")
    egna = [os.environ.get(k) for k in ("DIARIUM_DB", "DIARIUM_STORE")]
    for e in filter(None, egna):
        e = os.path.normpath(os.path.dirname(e) if e.endswith(".db") else e)
        if sokvag == e or sokvag.startswith(e + "/") or e.startswith(sokvag + "/"):
            raise ValueError("Mappen får inte ligga i diariets egen databas- eller filmapp.")
    fore = mappar(conn)
    if any(m["sokvag"] == sokvag for m in fore):
        raise ValueError("Mappen finns redan i listan.")
    if any(sokvag.startswith(m["sokvag"] + "/") or m["sokvag"].startswith(sokvag + "/") for m in fore):
        raise ValueError("En inlämningsmapp kan inte ligga i en annan.")
    if len(fore) >= MAX_MAPPAR:
        raise ValueError(f"Högst {MAX_MAPPAR} inlämningsmappar.")
    _spara(conn, fore + [{"sokvag": sokvag, "typ": typ}], user, fore)
    return sokvag


def mapp_ta_bort(conn, sokvag, user):
    """Ta bort en inlämningsmapp ur listan. Filerna i mappen rörs inte."""
    fore = mappar(conn)
    kvar = [m for m in fore if m["sokvag"] != sokvag]
    if len(kvar) == len(fore):
        raise ValueError("Mappen finns inte i listan.")
    _spara(conn, kvar, user, fore)
