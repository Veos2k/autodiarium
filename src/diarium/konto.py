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

from .db import logg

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


def lank_url(varde, bas=""):
    """Fullständig adress till engångslänken. Själva värdet är hemligheten, aldrig lösenordet (användaren 2026-10-12).

    Bara https utåt (spec 11). Undantaget är demon på den egna maskinen."""
    if bas and not bas.startswith("https://") and not bas.startswith(("http://127.0.0.1", "http://localhost")):
        raise ValueError("Länken måste vara https (användarens regelverk 2026-10-12).")
    return f"{bas.rstrip('/')}/aktivering/{varde}" if bas else f"/aktivering/{varde}"


def text_lank(namn, url, amne):
    """Texten i mailet med länken. Lösenordet nämns aldrig i mailet (användaren 2026-10-12)."""
    return (f"Hej {namn},\n\nKlicka den här engångslänken för {amne.lower()}:\n{url}\n\n"
            f"Länken gäller i {LANK_TIMMAR} timmar och bara en gång. Lösenord skickas aldrig i e-post.")


def text_kod(namn, kod):
    """Texten i mailet med den sexsiffriga koden."""
    return (f"Hej {namn},\n\nDin engångskod är: {kod}\n\n"
            f"Koden gäller i {KOD_MINUTER} minuter. Skriv koden på webbsidan där du hämtade den.\n\nSvara inte på mailet.")


# --- Steg 3: hitill kallar CLI och webben. Varje skrivning går hit (användaren 2026-10-12).

AMNE = {"LOSEN": "hämta lösenordet", "INLOGGNING": "bekräfta e-postadressen",
        "ATERHALL": "bekräfta e-postadressen"}
_KOLUMN = {"INLOGGNING": "epost_verifierad_at", "ATERHALL": "aterhall_verifierad_at"}


def senaste_kod(conn, anv_id, vilken):
    """Den senaste kodraden för en adress, även en utgången, låst eller använd. Läser bara (användaren 2026-10-12)."""
    return conn.execute("SELECT * FROM aktivering WHERE anvandare_id = ? AND typ = 'KOD' AND gjord_for = ?"
                        " ORDER BY id DESC", (anv_id, vilken)).fetchone()


def starta(conn, anv_id, vem):
    """Börja om från början: nollställ inloggningen, avsluta alla, skicka en ny engångslänk (spec 3 och 8).

    Identitet, roll, historik och data finns kvar – samma rad. Returen är länkens värde i klartext,
    som bara den som har öppen terminal skriver ut. Ingen commit (kallelsen ansvarar)."""
    from . import auth
    from . import epost
    if antal_sista_dygnet(conn, anv_id) >= MAX_PER_DAG:
        logg(conn, vem, "LANK_GRANS", "anvandare", anv_id)
        return None
    anv = conn.execute("SELECT id, namn, epost FROM anvandare WHERE id = ?", (anv_id,)).fetchone()
    if not anv:
        return None
    conn.execute("UPDATE anvandare SET losen_hash = NULL, token_hash = NULL, epost_verifierad_at = NULL,"
                 " aterhall_epost = NULL, aterhall_verifierad_at = NULL, aktiverad_at = NULL WHERE id = ?", (anv_id,))
    auth.avsluta_alla(conn, anv_id)
    varde = ny_lank()
    t = st_format(nu())
    conn.execute("INSERT INTO aktivering (anvandare_id, typ, epost, hash, gjord_for, skapad_at, foresl_at)"
                 " VALUES (?, 'LANK', ?, ?, 'LOSEN', ?, ?)", (anv_id, anv["epost"], varde_hash(varde), t, t))
    logg(conn, vem, "ATERSTALLNING_START", "anvandare", anv_id)
    if epost.installd():
        epost.skicka(anv["epost"], AMNE["LOSEN"], text_lank(anv["namn"],
                     lank_url(varde, os.environ.get("DIARIUM_PUBLIK_URL", "")), AMNE["LOSEN"]))
    return varde


def hitta_lank(conn, varde):
    """Länken som hör till värdet, om den är aktuell. Läser bara (användaren 2026-10-12)."""
    for rad in conn.execute("SELECT * FROM aktivering WHERE typ = 'LANK' AND hash = ?", (varde_hash(varde),)):
        if ar_aktuell(rad):
            return rad
    return None


def visa_losenord(conn, rad):
    """Endast efter ett klick: engånga länken, skapa lösenordet, visa det en gång (användaren 2026-10-12)."""
    forbrauka(conn, rad)
    l = slumpa_losenord()
    conn.execute("UPDATE anvandare SET losen_hash = ? WHERE id = ?", (losen_hash(l), rad["anvandare_id"]))
    logg(conn, "SYSTEM", "LOSENORD_HAMTAT", "anvandare", rad["anvandare_id"])
    return l


def skicka_verifiering(conn, anv, vilken):
    """Kod och länk till en av adresserna, i samma mejl (spec 2 steg 8 och 10). Returen är koden i klartext."""
    from . import epost
    if antal_sista_dygnet(conn, anv["id"]) >= MAX_PER_DAG:
        logg(conn, "SYSTEM", "LANK_GRANS", "anvandare", anv["id"])
        return None
    adress = anv["epost"] if vilken == "INLOGGNING" else anv["aterhall_epost"]
    kod, lank = ny_kod(), ny_lank()
    t = st_format(nu())
    for typ, v in (("KOD", kod), ("LANK", lank)):
        conn.execute("INSERT INTO aktivering (anvandare_id, typ, epost, hash, gjord_for, skapad_at, foresl_at)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?)", (anv["id"], typ, adress, varde_hash(v), vilken, t, t))
    if epost.installd():
        epost.skicka(adress, AMNE[vilken], text_kod(anv["namn"], kod) + "\n\n"
                     + text_lank(anv["namn"], lank_url(lank, os.environ.get("DIARIUM_PUBLIK_URL", "")), AMNE[vilken]))
    return kod


def verifiera(conn, anv_id, vilken):
    """Markera en adress som verifierad. När båda är verifierade är kontot aktiverat (användaren 2026-10-12)."""
    t = st_format(nu())
    conn.execute(f"UPDATE anvandare SET {_KOLUMN[vilken]} = ? WHERE id = ?", (t, anv_id))
    conn.execute("UPDATE aktivering SET forbrukad_at = ? WHERE anvandare_id = ? AND gjord_for = ?"
                 " AND forbrukad_at IS NULL", (t, anv_id, vilken))
    anv = conn.execute("SELECT epost_verifierad_at, aterhall_verifierad_at FROM anvandare WHERE id = ?",
                       (anv_id,)).fetchone()
    if anv["epost_verifierad_at"] and anv["aterhall_verifierad_at"]:
        conn.execute("UPDATE anvandare SET aktiverad_at = ? WHERE id = ?", (t, anv_id))
        logg(conn, "SYSTEM", "KONTO_AKTIVERAT", "anvandare", anv_id)


def prova_kod(conn, anv_id, vilken, kod):
    """Rätta koden mot den senaste aktuella. Fel räknas, tio försök dödar koden (användaren 2026-10-12).

    True = rätt (koden är använd och adressen är verifierad), annars False (fel, utgången eller låst)."""
    rad = senaste_kod(conn, anv_id, vilken)
    if rad is None or not ar_aktuell(rad):
        return False
    if not stammar_varde(rad, kod):
        raka_forsoek(conn, rad)
        return False
    forbrauka(conn, rad)
    verifiera(conn, anv_id, vilken)
    return True


def satt_aterhall(conn, anv_id, adress):
    """Återställningsadressen måste vara en annan än inloggningsadressen (användarens regelverk 2026-10-12)."""
    a = norm_epost(adress)
    anv = conn.execute("SELECT epost FROM anvandare WHERE id = ?", (anv_id,)).fetchone()
    if not a or a == norm_epost(anv["epost"]):
        raise ValueError("Återställningsadressen måste vara en annan än inloggningsadressen.")
    conn.execute("UPDATE anvandare SET aterhall_epost = ?, aterhall_verifierad_at = NULL WHERE id = ?", (a, anv_id))
    return a
