"""Installationens namn och logotyp (varumärke, beslut av användaren 2026-11-22).

Systemadministratören kan ge installationen ett eget namn och ladda upp en egen logotyp (PNG, JPEG eller WebP,
högst 2 MB) under Inställningar → Utseende. Logotypens byte sparas i det innehållsadresserade fillagret (Store) så
att den följer med säkerhetskopior automatiskt; i databasen sparas bara sha256 och validerad medietyp. SVG tillåts
inte som uppladdning för att undvika skriptinjektion.
"""
import json
import time

NYCKEL_NAMN = "varumarke_namn"
NYCKEL_LOGGA_SHA = "varumarke_logga_sha"
NYCKEL_LOGGA_MIME = "varumarke_logga_mime"

STANDARD_NAMN = "Autodiarium"
MAX_NAMN = 60
MAX_LOGGA_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_DIM = 4096
TILLATNA_MIME = {
    "image/png": "png",
    "image/jpeg": "jpeg",
    "image/webp": "webp",
}

_CACHE = {}  # db_sokvag -> (tid, dict)


def giltigt_namn(namn):
    """Felet som text, eller None. Tomt namn återställer till Autodiarium."""
    if not namn:
        return None
    if len(namn) > MAX_NAMN:
        return f"Namnet får vara högst {MAX_NAMN} tecken."
    if any(ord(ch) < 32 or ch in "<>" for ch in namn):
        return "Namnet innehåller ogiltiga tecken."
    return None


def _sniffa_mime(data):
    """Bestäm bildformat från filens magiska byte (lita aldrig på filändelse eller Content-Type)."""
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(data) >= 3 and data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def validera_logga(data):
    """Validera en uppladdad logotyp och returnera (mime, data). Kastar ValueError (400) eller OverflowError (413)."""
    if not data:
        raise ValueError("Välj en bildfil att ladda upp.")
    if len(data) > MAX_LOGGA_BYTES:
        raise OverflowError("Logotypen får vara högst 2 MB.")
    mime = _sniffa_mime(data)
    if mime not in TILLATNA_MIME:
        raise ValueError("Logotypen måste vara en PNG-, JPEG- eller WebP-bild.")
    import pymupdf
    try:
        with pymupdf.open(stream=data, filetype=TILLATNA_MIME[mime]) as doc:
            if doc.page_count < 1:
                raise ValueError("Bildfilen kunde inte läsas.")
            rect = doc[0].rect
            if rect.width <= 0 or rect.height <= 0 or rect.width > MAX_DIM or rect.height > MAX_DIM:
                raise ValueError(f"Bilden får vara högst {MAX_DIM}×{MAX_DIM} pixlar.")
    except ValueError:
        raise
    except Exception:
        raise ValueError("Bildfilen verkar vara skadad och kunde inte läsas.")
    return mime, data


def _las(conn):
    rader = dict(conn.execute(
        "SELECT nyckel, varde FROM installning WHERE nyckel IN (?, ?, ?, 'huvudman_namn')",
        (NYCKEL_NAMN, NYCKEL_LOGGA_SHA, NYCKEL_LOGGA_MIME),
    ).fetchall())
    eget_namn = " ".join(str(rader.get(NYCKEL_NAMN) or "").split())[:MAX_NAMN]
    huvudman_namn = " ".join(str(rader.get("huvudman_namn") or "").split())[:MAX_NAMN]
    skol_namn = eget_namn or huvudman_namn
    if skol_namn.lower() == STANDARD_NAMN.lower():
        skol_namn = ""
    sha = (rader.get(NYCKEL_LOGGA_SHA) or "").strip()
    mime = (rader.get(NYCKEL_LOGGA_MIME) or "").strip()
    if not (len(sha) == 64 and all(c in "0123456789abcdef" for c in sha) and mime in TILLATNA_MIME):
        sha, mime = "", ""
    return {
        "namn": eget_namn or STANDARD_NAMN,
        "eget_namn": eget_namn,
        "skol_namn": skol_namn,
        "har_logga": bool(sha),
        "logga_sha": sha,
        "logga_mime": mime,
    }


def hamta(conn=None):
    """Aktuellt namn och logotyp för installationen. Utan conn: cachat i högst 30 sekunder per databas."""
    if conn is not None:
        return _las(conn)
    from .db import connect, db_sokvag
    sokvag = db_sokvag()
    at, varde = _CACHE.get(sokvag, (0.0, None))
    if varde is None or time.monotonic() - at > 30:
        c = connect(sokvag)
        try:
            varde = _las(c)
        except Exception:
            varde = {"namn": STANDARD_NAMN, "eget_namn": "", "skol_namn": "", "har_logga": False, "logga_sha": "", "logga_mime": ""}
        finally:
            c.close()
        _CACHE[sokvag] = (time.monotonic(), varde)
    return dict(varde)


def glom():
    """Rensa cachen efter att namn eller logotyp har ändrats."""
    _CACHE.clear()


def logga_bytes(conn, store):
    """Hämta (data, mime, sha) för installationens uppladdade logotyp, eller None."""
    info = _las(conn)
    if not info["har_logga"]:
        return None
    try:
        data = store.read(info["logga_sha"])
    except (FileNotFoundError, ValueError):
        return None
    return data, info["logga_mime"], info["logga_sha"]


def spara(conn, store, user, *, namn=None, logga_data=None, ta_bort_logga=False):
    """Spara installationens namn och/eller logotyp. Validerar före skrivning och loggar ändringarna."""
    from .db import logg
    ny_mime = None
    ny_sha = None
    if namn is not None:
        namn = " ".join(str(namn).split())
        fel = giltigt_namn(namn)
        if fel:
            raise ValueError(fel, "varumarke_namn")
    if logga_data is not None and not ta_bort_logga:
        try:
            ny_mime, ren_data = validera_logga(logga_data)
        except ValueError as e:
            raise ValueError(str(e), "logga")
        ny_sha = store.write(ren_data)

    fore = _las(conn)
    aktor_id = str(user["id"])
    with conn:
        if namn is not None and namn != fore["eget_namn"]:
            if namn:
                conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (NYCKEL_NAMN, namn))
            else:
                conn.execute("DELETE FROM installning WHERE nyckel = ?", (NYCKEL_NAMN,))
            logg(conn, "ANVANDARE", "UPDATE" if namn else "DELETE", "installning", NYCKEL_NAMN,
                 aktor_id=aktor_id, fore=fore["eget_namn"] or None, efter=namn or None)
        if ta_bort_logga and fore["har_logga"]:
            conn.execute("DELETE FROM installning WHERE nyckel IN (?, ?)", (NYCKEL_LOGGA_SHA, NYCKEL_LOGGA_MIME))
            logg(conn, "ANVANDARE", "DELETE", "installning", NYCKEL_LOGGA_SHA,
                 aktor_id=aktor_id, fore=json.dumps({"sha256": fore["logga_sha"][:12], "mime": fore["logga_mime"]}))
        elif ny_sha is not None and (ny_sha != fore["logga_sha"] or ny_mime != fore["logga_mime"]):
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (NYCKEL_LOGGA_SHA, ny_sha))
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (NYCKEL_LOGGA_MIME, ny_mime))
            logg(conn, "ANVANDARE", "UPDATE", "installning", NYCKEL_LOGGA_SHA, aktor_id=aktor_id,
                 fore=json.dumps({"sha256": fore["logga_sha"][:12], "mime": fore["logga_mime"]}) if fore["har_logga"] else None,
                 efter=json.dumps({"sha256": ny_sha[:12], "mime": ny_mime}))
    glom()
    return _las(conn)
