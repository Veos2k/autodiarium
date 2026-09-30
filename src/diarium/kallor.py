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
    id, namn, kanal = "SKANNER", "Skannermapp", "SKANNER"
    beskrivning = "Det som skannas till en viss mapp hämtas automatiskt."

    @property
    def status(self):
        return "AKTIV" if os.environ.get("DIARIUM_SCAN_DIR") else "EJ_INSTALLD"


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


def lista():
    """Källorna för sidorna: id, namn, beskrivning, status och statustext."""
    return [{"id": k.id, "namn": k.namn, "beskrivning": k.beskrivning, "status": k.status,
             "status_text": STATUS_TEXT[k.status]} for k in KALLOR]
