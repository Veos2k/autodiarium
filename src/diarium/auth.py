"""Inloggning: sessioner i databasen och spärr mot gissning av koder.

Cookien innehåller aldrig användarens kod, bara ett slumpat sessions-id. Databasen sparar bara
sessions-id:ts hash. En session upphör efter en tid utan aktivitet och efter en arbetsdag, och när
användaren loggar ut eller inaktiveras. API-klienter (MCP, skript) använder fortfarande Bearer-kod.
"""
import hashlib
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

INAKTIV_MINUTER = 120          # utloggning efter två timmar utan aktivitet
MAX_TIMMAR = 12                # ny inloggning varje arbetsdag
FORSOK = 10                    # misslyckade försök … (flera på skolans nät delar ofta samma adress)
FONSTER_S = 15 * 60            # … inom 15 minuter ger spärr
SPARR_S = 15 * 60

def _h(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _nu():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def skapa(conn, anvandare_id):
    """Ny session. Returnerar sessions-id till cookien (sparas bara som hash)."""
    sid = secrets.token_urlsafe(32)
    nu = _iso(_nu())
    with conn:
        conn.execute("DELETE FROM session WHERE skapad_at < ?", (_iso(_nu() - timedelta(hours=MAX_TIMMAR)),))
        conn.execute("INSERT INTO session (id_hash, anvandare_id, skapad_at, senast_at) VALUES (?, ?, ?, ?)",
                     (_h(sid), anvandare_id, nu, nu))
    return sid


def avsluta(conn, sid):
    if not sid:
        return
    with conn:
        conn.execute("DELETE FROM session WHERE id_hash = ?", (_h(sid),))


def avsluta_alla(conn, anvandare_id, utom=None):
    """Logga ut användaren överallt (vid inaktivering eller ny kod), utom sessionen `utom`. Ingen commit."""
    conn.execute("DELETE FROM session WHERE anvandare_id = ? AND id_hash IS NOT ?",
                 (anvandare_id, _h(utom) if utom else None))


def fran_session(conn, sid):
    """Användaren för ett sessions-id, eller None om sessionen saknas eller har gått ut."""
    if not sid:
        return None
    try:
        rad = conn.execute(
            "SELECT s.id_hash, s.skapad_at, s.senast_at, a.id, a.namn, a.roll, a.aktiv, "
            "a.far_besluta, a.delegation_ref FROM session s "
            "JOIN anvandare a ON a.id = s.anvandare_id WHERE s.id_hash = ? AND a.aktiv = 1",
            (_h(sid),)).fetchone()
    except Exception:
        return None
    if not rad:
        return None
    nu = _nu()
    skapad = datetime.strptime(rad["skapad_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    senast = datetime.strptime(rad["senast_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    if nu - senast > timedelta(minutes=INAKTIV_MINUTER) or nu - skapad > timedelta(hours=MAX_TIMMAR):
        with conn:
            conn.execute("DELETE FROM session WHERE id_hash = ?", (rad["id_hash"],))
        return None
    if (nu - senast).total_seconds() > 60:
        with conn:
            conn.execute("UPDATE session SET senast_at = ? WHERE id_hash = ?", (_iso(nu), rad["id_hash"]))
    return _med_roll({"id": rad["id"], "namn": rad["namn"], "roll": rad["roll"], "aktiv": rad["aktiv"],
                      "far_besluta": rad["far_besluta"], "delegation_ref": rad["delegation_ref"],
                      # Märke för den här inloggningen (hash av hashen): chatten i webbläsaren hör till en inloggning.
                      "inlogg": _h(rad["id_hash"])[:16]})


def fran_kod(conn, kod):
    """Användaren för en inloggningskod (Bearer eller inloggningsformulär)."""
    if not kod:
        return None
    rad = conn.execute("SELECT id, namn, roll, aktiv, far_besluta, delegation_ref "
                       "FROM anvandare WHERE token_hash = ? AND aktiv = 1",
                       (_h(kod),)).fetchone()
    if not rad:
        return None
    return _med_roll(dict(rad))


def _med_roll(user):
    """Systemadministratören gör allt som registratorn gör (roll ADMIN) och dessutom det som gäller hela systemet:
    användare och roller, säkerhetskopior och systemets tema (användarens beslut 2026-10-03).
    rollkod är rollen i databasen. sysadmin är sant bara för systemadministratören."""
    from .delegation import kan_besluta
    user["rollkod"] = user["roll"]
    user["sysadmin"] = user["roll"] == "SYSADMIN"
    if user["sysadmin"]:
        user["roll"] = "ADMIN"
    user["kan_besluta"] = kan_besluta(user["roll"], user["far_besluta"])
    return user


def adress(request):
    """Klientens adress (spärren räknar per adress)."""
    return request.client.host if request.client else "okänd"


def anvandare(conn, request):
    """Bearer-kod (API-klienter) eller sessionscookie (webbläsaren).

    En felaktig Bearer-kod räknas i samma spärr som inloggningsformuläret, så att koder inte kan gissas via API:t."""
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        nyckel = adress(request)
        if SPARR.spärrad(nyckel):
            return None
        user = fran_kod(conn, auth[7:])
        if user is None:
            SPARR.misslyckad(nyckel)
        return user
    return fran_session(conn, request.cookies.get("token"))


class Sparr:
    """Räknar misslyckade inloggningar per adress. Finns i minnet: en omstart nollställer."""

    def __init__(self):
        self._fel = {}
        self._las = threading.Lock()

    def _rensa(self, nyckel, nu):
        self._fel[nyckel] = [t for t in self._fel.get(nyckel, []) if nu - t < max(FONSTER_S, SPARR_S)]

    def spärrad(self, nyckel):
        """Sekunder kvar av spärren, eller 0."""
        nu = time.monotonic()
        with self._las:
            self._rensa(nyckel, nu)
            fel = [t for t in self._fel[nyckel] if nu - t < FONSTER_S]
            if len(fel) >= FORSOK:
                return int(SPARR_S - (nu - fel[-1])) + 1
        return 0

    def misslyckad(self, nyckel):
        """Registrera ett fel. Sant om detta fel gav spärr."""
        nu = time.monotonic()
        with self._las:
            self._rensa(nyckel, nu)
            self._fel[nyckel].append(nu)
            return len([t for t in self._fel[nyckel] if nu - t < FONSTER_S]) == FORSOK

    def lyckad(self, nyckel):
        """Används inte vid inloggning: då kunde den som har en giltig kod nollställa spärren och gissa vidare."""
        with self._las:
            self._fel.pop(nyckel, None)


SPARR = Sparr()
