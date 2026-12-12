"""Signatur på säkerhetskopior och exporter: visar att det här diariet gjorde dem (säkerhetsgranskningen pass 03,
punkt 32). Plan: docs/plan/2026-12-11_signerade_sakerhetskopior.md.

Nyckeln är en fil bredvid databasen. Den som kommer åt den kommer också åt databasen, och behöver då ingen falsk kopia.
Den följer aldrig med en kopia eller export."""
import hashlib
import hmac
import os
import secrets

NAMN = "SIGNATUR"
NYCKELFIL = "kopia-nyckel"


def nyckelfil(db_path):
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), NYCKELFIL)


def _nyckel(db_path, skapa=False):
    p = nyckelfil(db_path)
    if not os.path.exists(p):
        if not skapa:
            return None
        tmp = f"{p}.{secrets.token_hex(4)}"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32) + "\n")
        try:
            os.link(tmp, p)  # två som skapar samtidigt: den första vinner, båda läser samma nyckel
        except FileExistsError:
            pass
        finally:
            os.remove(tmp)
    with open(p, "rb") as f:
        return f.read().strip()


def nyckel_id(db_path, skapa=False):
    """Ett kort id för nyckeln, sparat i kopians KONTROLL.json (plan 2026-12-11_nyckelstatus_och_namngivna_elever, N1).
    Listan och Idag jämför det med serverns nyckel utan att läsa om alla filer i kopian. Id:t är en hash med en fast
    text före, så det avslöjar inte nyckeln. None om nyckeln inte finns."""
    nyckel = _nyckel(db_path, skapa=skapa)
    return hashlib.sha256(b"autodiarium kopia-nyckel id\n" + nyckel).hexdigest()[:16] if nyckel else None


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _innehall(mapp):
    """sha256 och sökväg för varje fil i mappen utom signaturen, sorterat."""
    rader = []
    for rot, _, filer in os.walk(mapp):
        for namn in filer:
            path = os.path.join(rot, namn)
            rel = os.path.relpath(path, mapp).replace(os.sep, "/")
            if rel != NAMN:
                rader.append(f"{_sha(path)}  {rel}\n")
    return "".join(sorted(rader)).encode()


def _berakna(mapp, nyckel):
    return hmac.new(nyckel, _innehall(mapp), hashlib.sha256).hexdigest()


def signera(mapp, db_path):
    """Skriv SIGNATUR i mappen med diariets nyckel (skapas om den saknas)."""
    with open(os.path.join(mapp, NAMN), "w", encoding="utf-8") as f:
        f.write(_berakna(mapp, _nyckel(db_path, skapa=True)) + "\n")


def kontrollera(mapp, nyckel_path, vad="Kopian"):
    """Kasta OSError om mappen inte är signerad med nyckeln i nyckel_path."""
    if not os.path.exists(nyckel_path):
        raise OSError(f"Det finns ingen nyckel att kontrollera {vad.lower()} med ({nyckel_path}). Lägg filen "
                      "kopia-nyckel från den gamla servern bredvid databasen, eller läs in med --godta-osignerad om du "
                      "vet var den kommer ifrån.")
    sig = os.path.join(mapp, NAMN)
    if not os.path.exists(sig):
        raise OSError(f"{vad} är inte signerad, så det går inte att se att den är gjord av det här diariet. "
                      "Den läses inte in.")
    with open(nyckel_path, "rb") as f:
        nyckel = f.read().strip()
    with open(sig, encoding="utf-8") as f:
        sparad = f.read().strip()
    if not hmac.compare_digest(sparad, _berakna(mapp, nyckel)):
        raise OSError(f"{vad} är ändrad eller inte gjord av det här diariet. Den läses inte in.")
