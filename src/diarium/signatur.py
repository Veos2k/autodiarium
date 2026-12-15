"""Signatur på säkerhetskopior och exporter: visar att det här diariet, eller ett diarium som skolan litar på, gjorde
dem (säkerhetsgranskningen pass 03, punkt 32). Planer: docs/plan/2026-12-11_signerade_sakerhetskopior.md och
docs/plan/2026-12-11_nyckelstatus_och_namngivna_elever.md (1.2 och 1.3).

Varför ett nyckelpar (Ed25519) och inte en hemlig nyckel (HMAC, som före 2026-12-12): för att kontrollera en kopia räcker
den publika nyckeln, och den är inte hemlig. Skolan kan spara den var som helst, till exempel utskriven i pärmen. Går
servern förlorad läggs den gamla publika nyckeln i mappen betrodda-nycklar på den nya servern, och de gamla kopiorna
går att kontrollera. Med HMAC behövde den hemliga nyckeln sparas lika säkert som backupnyckeln, och fanns den inte kvar
återstod bara --godta-osignerad, som stänger av skyddet just när det behövs.

Den privata nyckeln är en fil bredvid databasen. Den som kommer åt den kommer också åt databasen, och behöver då ingen
falsk kopia. Den följer aldrig med en kopia eller export. Nycklar läggs i betrodda-nycklar bara på servern, aldrig från
webbsidan: annars kan den som tar över ett konto lägga till sin egen nyckel och sedan plantera en kopia."""
import base64
import binascii
import hashlib
import hmac
import json
import os
import secrets

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

NAMN = "SIGNATUR"
NYCKELFIL = "kopia-signeringsnyckel"
BETRODDA = "betrodda-nycklar"
# Kopior signerade med HMAC före 2026-12-12. Kontrolleras fortfarande med den här filen om den finns. Kan tas bort när
# inga sådana kopior finns kvar: de sparas i 90 dagar, så efter 2027-03-13.
GAMMAL_NYCKELFIL = "kopia-nyckel"


def _bredvid(db_path, namn):
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), namn)


def nyckelfil(db_path):
    return _bredvid(db_path, NYCKELFIL)


def betrodda_mapp(db_path):
    return _bredvid(db_path, BETRODDA)


def _skapa(p, innehall):
    tmp = f"{p}.{secrets.token_hex(4)}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(innehall)
    try:
        os.link(tmp, p)  # två som skapar samtidigt: den första vinner, båda läser samma nyckel
    except FileExistsError:
        pass
    finally:
        os.remove(tmp)


def _privat(db_path, skapa=False):
    p = nyckelfil(db_path)
    if not os.path.exists(p):
        if not skapa:
            return None
        _skapa(p, Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    with open(p, "rb") as f:
        return serialization.load_pem_private_key(f.read(), password=None)


def _text(publik):
    return base64.b64encode(publik.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()


def publik_nyckel(db_path, skapa=False):
    """Serverns publika nyckel som en rad text (44 tecken), eller None. Den är inte hemlig."""
    privat = _privat(db_path, skapa=skapa)
    return _text(privat.public_key()) if privat else None


def betrodda(db_path):
    """{publik nyckel: filnamn} för nycklarna i betrodda-nycklar. En nyckel per rad; tomma rader och # hoppas över."""
    mapp, ut = betrodda_mapp(db_path), {}
    for namn in sorted(os.listdir(mapp)) if os.path.isdir(mapp) else []:
        p = os.path.join(mapp, namn)
        if os.path.isfile(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                for rad in f:
                    if rad.strip() and not rad.lstrip().startswith("#"):
                        ut.setdefault(rad.strip(), namn)
    return ut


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


def signera(mapp, db_path):
    """Skriv SIGNATUR i mappen: "ed25519 <publik nyckel> <signatur>". Nyckelparet skapas om det saknas.
    Den publika nyckeln står i filen så att listan kan visa vilken nyckel som gjorde kopian utan att läsa om filerna.
    Den gör inte kopian betrodd: det avgör serverns egen nyckel och betrodda-nycklar."""
    privat = _privat(db_path, skapa=True)
    sig = base64.b64encode(privat.sign(_innehall(mapp))).decode()
    with open(os.path.join(mapp, NAMN), "w", encoding="utf-8") as f:
        f.write(f"ed25519 {_text(privat.public_key())} {sig}\n")


def _las(mapp):
    try:
        with open(os.path.join(mapp, NAMN), encoding="utf-8") as f:
            return f.read().split()
    except OSError:
        return None


def _gammalt_id(db_path):
    p = _bredvid(db_path, GAMMAL_NYCKELFIL)
    if not os.path.exists(p):
        return None
    with open(p, "rb") as f:
        return hashlib.sha256(b"autodiarium kopia-nyckel id\n" + f.read().strip()).hexdigest()[:16]


def status(mapp, db_path):
    """Vilken nyckel som signerade kopian, utan att läsa om filerna (det görs vid återläsning):
    HAR = serverns egen nyckel, BETRODD = en nyckel i betrodda-nycklar, ANNAN = en okänd nyckel (vägras),
    OSIGNERAD (vägras), SIGNERAD = HMAC-signerad före nyckel-id fanns (nyckeln prövas vid återläsning)."""
    delar = _las(mapp)
    if not delar:
        return "OSIGNERAD"
    if delar[0] == "ed25519" and len(delar) == 3:
        if delar[1] == publik_nyckel(db_path):
            return "HAR"
        return "BETRODD" if delar[1] in betrodda(db_path) else "ANNAN"
    try:  # HMAC: KONTROLL.json fick ett id för nyckeln 2026-12-11 (N1)
        with open(os.path.join(mapp, "KONTROLL.json"), encoding="utf-8") as f:
            gammalt = json.load(f).get("nyckel_id")
    except (OSError, ValueError):
        gammalt = None
    if not gammalt:
        return "SIGNERAD"
    return "HAR" if gammalt == _gammalt_id(db_path) else "ANNAN"


def kontrollera(mapp, db_path, vad="Kopian"):
    """Kasta OSError om mappen inte är signerad med serverns nyckel eller en betrodd nyckel. db_path: databasen som
    nycklarna ligger bredvid (vid en provläsning den levande databasen, inte den tillfälliga)."""
    delar = _las(mapp)
    if not delar:
        raise OSError(f"{vad} är inte signerad, så det går inte att se att den är gjord av det här diariet. "
                      "Den läses inte in.")
    if delar[0] == "ed25519" and len(delar) == 3:
        egen = publik_nyckel(db_path)
        if delar[1] != egen and delar[1] not in betrodda(db_path):
            raise OSError(f"{vad} är ändrad eller inte gjord av det här diariet: den är signerad med en nyckel som "
                          f"servern inte litar på ({delar[1]}). Är den gjord på en server som skolan har haft, lägg den "
                          f"serverns publika nyckel i {betrodda_mapp(db_path)}. Den läses inte in.")
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(delar[1], validate=True)).verify(
                base64.b64decode(delar[2], validate=True), _innehall(mapp))
            return
        except (InvalidSignature, ValueError, binascii.Error):
            raise OSError(f"{vad} är ändrad eller inte gjord av det här diariet. Den läses inte in.") from None
    gammal = _bredvid(db_path, GAMMAL_NYCKELFIL)
    if not os.path.exists(gammal):
        raise OSError(f"{vad} är signerad på det gamla sättet (före 2026-12-12) och det finns ingen nyckel att "
                      f"kontrollera den med ({gammal}). Lägg filen kopia-nyckel från den gamla servern bredvid "
                      "databasen, eller läs in med --godta-osignerad om du vet var den kommer ifrån.")
    with open(gammal, "rb") as f:
        nyckel = f.read().strip()
    if not hmac.compare_digest(delar[0], hmac.new(nyckel, _innehall(mapp), hashlib.sha256).hexdigest()):
        raise OSError(f"{vad} är ändrad eller inte gjord av det här diariet. Den läses inte in.")


# --- Styrdokument som styrelsen skrev under i diariet (docs/plan/2026-12-14_styrelsens_rum.md S6) ---------------------
def signera_data(data, db_path):
    """Signera filens innehåll med serverns nyckel, samma nyckel som säkerhetskopiorna. Returnerar raden
    "ed25519 <publik nyckel> <signatur>"."""
    privat = _privat(db_path, skapa=True)
    return f"ed25519 {_text(privat.public_key())} {base64.b64encode(privat.sign(data)).decode()}"


def kontrollera_data(data, rad, db_path):
    """Stämmer signaturen (signera_data) med innehållet, och är nyckeln serverns egen eller betrodd?"""
    delar = str(rad or "").split()
    if len(delar) != 3 or delar[0] != "ed25519":
        return False
    if delar[1] != publik_nyckel(db_path) and delar[1] not in betrodda(db_path):
        return False
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(delar[1], validate=True)).verify(
            base64.b64decode(delar[2], validate=True), data)
    except (InvalidSignature, ValueError, binascii.Error):
        return False
    return True
