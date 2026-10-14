"""Konto: e-post, lösenord, aktivering och återställning (användarens regelverk 2026-10-12).

Reglerna: lösenordet är sex slumpade ord från en svensk ordlista, det visas bara en gång,
skickas aldrig i e-post, och e-postadressen måste vara verifierad. Standardbiblioteket
räcker: hashlib.scrypt för hash, secrets för slump. Inget nytt paket (ponytail).
"""
import hashlib
import os
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone

ANTAL_ORD = 6                    # sex ord ger 2^60 (användaren 2026-10-12)
SKILJARE = "-"                   # bindestreck, som på Effs lista (användaren 2026-10-12)

LANK_TIMMAR = 24                 # engångslänk för inloggning (användaren 2026-10-12)
KOD_MINUTER = 30                 # engångskod (användaren 2026-10-12)
MAX_FORSOEK = 10                 # försök per konto, sparas i databasen (användaren 2026-10-12)
MAX_PER_DAG = 10                 # nya länkar per dygn (användaren 2026-10-12)

_INNEHALL = os.path.join(os.path.dirname(__file__), "content")
_ORDLISTA = None


def ordlista():
    """Svensk ordlista, ett ord per rad. Innehållet granskas av test_konto.py."""
    global _ORDLISTA
    if _ORDLISTA is None:
        with open(os.path.join(_INNEHALL, "ordlista.txt"), encoding="utf-8") as fh:
            _ORDLISTA = [rad for rad in fh.read().split() if rad]
    return _ORDLISTA


def slumpa_losenord():
    """Sex slumpade ord, ett åt gången. Returen är klartext: visa den, spara aldrig den."""
    return SKILJARE.join(secrets.choice(ordlista()) for _ in range(ANTAL_ORD))


def norm_epost(epost):
    """Gemener och NFC, som api.py. Används till alla jämförelser av e-post."""
    return unicodedata.normalize("NFC", (epost or "").strip().lower())


def losen_hash(losenord):
    """Saltat scrypt ur standardbiblioteket. Parametrar följer med strängen så att de går att verifiera."""
    salt = secrets.token_bytes(16)
    kraft = hashlib.scrypt(losenord.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024)
    return f"scrypt${2**15}${8}${1}${salt.hex()}${kraft.hex()}"


def stammer_losenord(losenord, sparad_hash):
    """Jämför klartext mot sparad hash, med konstant tid (annars läcker tiden)."""
    bitar = (sparad_hash or "").split("$")
    if len(bitar) != 6 or bitar[0] != "scrypt":
        return False
    _, n, r, p, salt_hex, hash_hex = bitar
    kraft = hashlib.scrypt(losenord.encode(), salt=bytes.fromhex(salt_hex), n=int(n), r=int(r), p=int(p),
                           maxmem=64 * 1024 * 1024)
    return secrets.compare_digest(kraft.hex(), hash_hex)


def varde_hash(v):
    """Länk och kod sparas bara som hash, aldrig rakt (användaren 2026-10-12)."""
    return hashlib.sha256(v.encode()).hexdigest()


def ny_lank():
    """Engångslänk. token_urlsafe ger 256 biter och går att skriva av till papper."""
    return secrets.token_urlsafe(32)


def ny_kod():
    """Sex siffror, var för sig sedda – inget mönster i ordningen (användaren 2026-10-12)."""
    return "".join(secrets.choice("0123456789") for _ in range(6))


def nu():
    return datetime.now(timezone.utc)


def st_format(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def tolka(st):
    return datetime.strptime(st, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def giltig_till(rad):
    """Når länken eller koden går ut, räknat från skapad_at (användaren 2026-10-12)."""
    skapad = tolka(rad["skapad_at"])
    if rad["typ"] == "LANK":
        return skapad + timedelta(hours=LANK_TIMMAR)
    return skapad + timedelta(minutes=KOD_MINUTER)


def ar_aktuell(rad):
    """Ej utgången, ej använd, ej stoppad på försök, och gjord för något."""
    if rad["forbrukad_at"] is not None or rad["foresl_at"] is None:
        return False
    if int(rad["forsoek"] or 0) >= MAX_FORSOEK:
        return False
    return giltig_till(rad) > nu()


def stammar_varde(rad, v):
    """Jämför värdet mot radens hash, konstant tid."""
    return secrets.compare_digest(varde_hash(v), rad["hash"])


def forbrauka(conn, rad):
    """Engångs: markera raden använd. Andra försöket får nej (användaren 2026-10-12)."""
    conn.execute("UPDATE aktivering SET forbrukad_at = ? WHERE id = ?", (st_format(nu()), rad["id"]))


def raka_forsoek(conn, rad):
    """Räkna försök per konto i databasen – det håller över en omstart (användaren 2026-10-12)."""
    conn.execute("UPDATE aktivering SET forsoek = forsoek + 1 WHERE id = ?", (rad["id"],))


def antal_sista_dygnet(conn, anvandare_id):
    """Hur många nya länkar har kontot fått det senaste dygnet? Max tio (användaren 2026-10-12)."""
    grans = st_format(nu() - timedelta(days=1))
    row = conn.execute(
        "SELECT COUNT(*) FROM aktivering WHERE anvandare_id = ? AND typ = 'LANK' AND skapad_at > ?",
        (anvandare_id, grans)).fetchone()
    return int(row[0] or 0)


def losen_krav():
    """Kraven som gäller lösligen på kontot: hash finns, båda e-postadresserna är verifierade."""
    return ("losen_hash", "epost_verifierad_at", "aterhall_verifierad_at")
