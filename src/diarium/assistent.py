"""AI-assistentens namn och märkning (docs/plan/2026-11-19_en_sida_samtal_notiser.md, E6 och E8).

Användaren 2026-11-19: mejlen från AI:n ska vara märkta, avsändaren ska säga att det är en AI, och mejlen ska vara
"signerade" av AI:n. Systemadministratören kan ge AI:n ett namn; det visas då med en upplysning om att det är en AI,
till exempel "Alba (AI)". Utan namn heter den AI-assistenten.
"""
import re
import time

NYCKEL = "ai_namn"
MAX = 30
_MONSTER = re.compile(r"[A-Za-zÅÄÖåäöÉéÜüÆæØø][A-Za-zÅÄÖåäöÉéÜüÆæØø \-]*")
_CACHE = {}  # databasens sökväg -> (tid, namn)


def giltigt(namn):
    """Felet som text, eller None. Tomt namn är giltigt (AI-assistenten)."""
    if not namn:
        return None
    if len(namn) > MAX or not _MONSTER.fullmatch(namn):
        return f"Skriv ett namn med bara bokstäver, mellanslag och bindestreck, högst {MAX} tecken."
    if re.search(r"\bAI\b", namn, re.IGNORECASE):
        return "Skriv bara namnet. Att det är en AI läggs till av sig självt."
    return None


def namn(conn=None):
    """Namnet som systemadministratören har valt, eller "". Utan conn: från databasen, högst 30 sekunder gammalt."""
    if conn is not None:
        r = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (NYCKEL,)).fetchone()
        return " ".join(str(r[0] if r else "").split())
    from .db import connect, db_sokvag
    sokvag = db_sokvag()
    at, varde = _CACHE.get(sokvag, (0.0, None))
    if varde is None or time.monotonic() - at > 30:
        c = connect(sokvag)
        try:
            varde = namn(c)
        except Exception:  # noqa: BLE001  en databas utan tabellen (före init) har inget namn
            varde = ""
        finally:
            c.close()
        _CACHE[sokvag] = (time.monotonic(), varde)
    return varde


def glom():
    """Efter att namnet har ändrats."""
    _CACHE.clear()


def visning(conn=None):
    """"Alba (AI)", eller "AI-assistenten" utan namn."""
    n = namn(conn)
    return f"{n} (AI)" if n else "AI-assistenten"


def knapp(conn=None):
    """Texten efter Fråga på chattknappen: "AI", eller "Alba (AI)"."""
    n = namn(conn)
    return f"{n} (AI)" if n else "AI"


def avsandare(conn=None):
    """Avsändarens namn i inkorgen (E8), som epost.skicka använder som det är."""
    from .epost import HeltNamn
    return HeltNamn(f"{visning(conn)} via Autodiarium")


def signera(text, conn=None):
    """Mejlets text med assistentens underskrift sist."""
    return text.rstrip() + "\n\n" + underskrift(conn) + "\n"


def underskrift(conn=None):
    """Underskriften sist i assistentens mejl (E8)."""
    n = namn(conn)
    return "Hälsningar\n" + (f"{n} (AI-assistent i Autodiarium)" if n else "AI-assistenten i Autodiarium")
