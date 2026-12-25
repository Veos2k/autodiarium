"""Inloggning: sessioner i databasen och spärr mot gissning av koder.

Cookien innehåller aldrig användarens kod, bara ett slumpat sessions-id. Databasen sparar bara
sessions-id:ts hash. En session upphör efter en tid utan aktivitet och efter en arbetsdag, och när
användaren loggar ut eller inaktiveras. API-klienter (MCP, skript) använder fortfarande Bearer-kod.
"""
import os
import re
import hashlib
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone

INAKTIV_MINUTER = 120          # utloggning efter två timmar utan aktivitet
MAX_TIMMAR = 12                # ny inloggning varje arbetsdag
LANG_DAGAR = 7                 # "Håll mig inloggad i 7 dagar" (beslut av användaren 2026-12-17)
FORSOK = 10                    # misslyckade försök … (flera på skolans nät delar ofta samma adress)
FONSTER_S = 15 * 60            # … inom 15 minuter ger spärr
SPARR_S = 15 * 60

def _h(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def kod_hash(kod):
    """Hashen av en inloggningskod i anvandare.token_hash. Med DIARIUM_KOD_NYCKEL är det en HMAC med nyckeln, så att
    en läckt databas eller säkerhetskopia inte räcker för att gissa svaga koder (slutgranskningen M15, 2026-10-17).
    Nyckeln ligger utanför databasen. Utan nyckel: SHA-256 som förut."""
    import hmac
    nyckel = os.environ.get("DIARIUM_KOD_NYCKEL", "")
    if not nyckel:
        return _h(kod)
    return hmac.new(nyckel.encode("utf-8"), kod.encode("utf-8"), hashlib.sha256).hexdigest()


def rad_for_kod(conn, kod, kolumner="id"):
    """Aktiv användare för en kod. En gammal SHA-256-hash byts mot den nya vid första inloggningen efter att
    DIARIUM_KOD_NYCKEL har satts."""
    sql = f"SELECT {kolumner} FROM anvandare WHERE token_hash = ? AND aktiv = 1"
    rad = conn.execute(sql, (kod_hash(kod),)).fetchone()
    if rad is None and kod_hash(kod) != _h(kod):
        rad = conn.execute(sql, (_h(kod),)).fetchone()
        if rad is not None:
            with conn:
                conn.execute("UPDATE anvandare SET token_hash = ? WHERE token_hash = ?", (kod_hash(kod), _h(kod)))
    return rad


def _nu():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def skapa(conn, anvandare_id, kom_ihag=False):
    """Ny session. Returnerar sessions-id till cookien (sparas bara som hash).
    Med kom_ihag=True gäller sessionen i LANG_DAGAR (7 dygn) utan inaktivitetsutloggning."""
    sid = secrets.token_urlsafe(32)
    nu_dt = _nu()
    nu = _iso(nu_dt)
    utgar = _iso(nu_dt + timedelta(days=LANG_DAGAR)) if kom_ihag else None
    with conn:
        conn.execute(
            "DELETE FROM session WHERE (utgar_at IS NULL AND skapad_at < ?) "
            "OR (utgar_at IS NOT NULL AND utgar_at < ?)",
            (_iso(nu_dt - timedelta(hours=MAX_TIMMAR)), nu),
        )
        conn.execute(
            "INSERT INTO session (id_hash, anvandare_id, skapad_at, senast_at, utgar_at) VALUES (?, ?, ?, ?, ?)",
            (_h(sid), anvandare_id, nu, nu, utgar),
        )
    return sid


def avsluta(conn, sid):
    if not sid:
        return
    with conn:
        conn.execute("DELETE FROM session WHERE id_hash = ?", (_h(sid),))


def avsluta_alla(conn, anvandare_id, utom=None):
    """Logga ut användaren överallt (vid inaktivering, nytt lösenord eller Logga ut överallt), utom sessionen `utom`.
    Rensar också sparade betrodda webbläsare för 2FA så att en borttappad enhet aldrig kan hoppa över kod. Ingen commit."""
    conn.execute("DELETE FROM session WHERE anvandare_id = ? AND id_hash IS NOT ?",
                 (anvandare_id, _h(utom) if utom else None))
    try:
        conn.execute("DELETE FROM betrodd_webblasare WHERE anvandare_id = ?", (anvandare_id,))
    except Exception:
        pass


_ROLL_ORDNING = ("SYSADMIN", "ADMIN", "BESLUTSFATTARE", "REVISOR", "EHT", "HUVUDMAN")


def anvandarens_roller(conn, anvandare_id, primar_roll=None):
    """Alla roller användaren har, i fast ordning (beslut av användaren 2026-12-16): primärrollen i anvandare.roll
    plus eventuella extra roller i anvandare_roll."""
    roller = set()
    if primar_roll:
        roller.add(primar_roll)
    else:
        r = conn.execute("SELECT roll FROM anvandare WHERE id = ?", (anvandare_id,)).fetchone()
        if r and r["roll"]:
            roller.add(r["roll"])
    try:
        for r in conn.execute("SELECT roll FROM anvandare_roll WHERE anvandare_id = ?", (anvandare_id,)):
            if r["roll"]:
                roller.add(r["roll"])
    except sqlite3.OperationalError as e:
        # En mycket gammal databas kan sakna anvandare_roll innan migreringen. Andra databasfel får inte döljas:
        # då skulle kontot tyst få bara primärrollen (granskningen 2026-12-17, L3).
        if "no such table" not in str(e):
            raise
    return [x for x in _ROLL_ORDNING if x in roller]


def har_nagon_roll(conn, anvandare_id, roller, primar_roll=None):
    """Sant om kontot har någon av rollerna, som primärroll eller extra roll."""
    return bool(set(anvandarens_roller(conn, anvandare_id, primar_roll)) & set(roller))


def roller_villkor(alias, roller):
    """SQL-villkor och parametrar för att välja användare (tabellalias) som har någon av rollerna, som primärroll
    eller extra roll. Rollerna är interna konstanter, inte indata."""
    marks = ",".join("?" * len(roller))
    sql = (f"({alias}.roll IN ({marks}) OR EXISTS (SELECT 1 FROM anvandare_roll ar "
           f"WHERE ar.anvandare_id = {alias}.id AND ar.roll IN ({marks})))")
    return sql, tuple(roller) + tuple(roller)


def demo_last():
    """Demon med inloggning utan kod kan ligga öppet på internet. Där finns ingen systemadministratör, och ingen byter
    e-postserver eller skolregister: de vägarna når datorn och nätet bakom demon (granskningen 2026-12-22).
    DIARIUM_DEMO_SYSADMIN=1 öppnar dem i en demo som bara nås från den egna datorn."""
    return os.environ.get("DIARIUM_DEMO") == "1" and os.environ.get("DIARIUM_DEMO_SYSADMIN") != "1"


def demo_sparrad(epost, roller):
    """Ett demokonto (utan e-postadress) med rollen systemadmin, i en demo som är låst."""
    return demo_last() and not epost and "SYSADMIN" in roller


def fran_session(conn, sid):
    """Användaren för ett sessions-id, eller None om sessionen saknas eller har gått ut."""
    if not sid:
        return None
    try:
        rad = conn.execute(
            "SELECT s.id_hash, s.skapad_at, s.senast_at, s.utgar_at, s.visa_som, s.aktiv_roll, a.id, a.namn, a.roll, a.aktiv, "
            "a.far_besluta, a.delegation_ref, a.epost FROM session s "
            "JOIN anvandare a ON a.id = s.anvandare_id WHERE s.id_hash = ? AND a.aktiv = 1",
            (_h(sid),)).fetchone()
    except Exception:
        return None
    if not rad:
        return None
    nu = _nu()
    skapad = datetime.strptime(rad["skapad_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    senast = datetime.strptime(rad["senast_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    if rad["utgar_at"]:
        utgar = datetime.strptime(rad["utgar_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        utgangen = nu > utgar
    else:
        utgangen = nu - senast > timedelta(minutes=INAKTIV_MINUTER) or nu - skapad > timedelta(hours=MAX_TIMMAR)
    if utgangen:
        with conn:
            conn.execute("DELETE FROM session WHERE id_hash = ?", (rad["id_hash"],))
        return None
    if (nu - senast).total_seconds() > 60:
        with conn:
            conn.execute("UPDATE session SET senast_at = ? WHERE id_hash = ?", (_iso(nu), rad["id_hash"]))
    roller = anvandarens_roller(conn, rad["id"], rad["roll"])
    if demo_sparrad(rad["epost"], roller):
        return None
    aktiv_roll = rad["aktiv_roll"] if rad["aktiv_roll"] in roller else rad["roll"]
    user = _med_roll({"id": rad["id"], "namn": rad["namn"], "roll": aktiv_roll, "primar_roll": rad["roll"],
                      "roller": roller, "aktiv": rad["aktiv"],
                      "far_besluta": rad["far_besluta"], "delegation_ref": rad["delegation_ref"],
                      # Märke för den här inloggningen (hash av hashen): chatten i webbläsaren hör till en inloggning.
                      "inlogg": _h(rad["id_hash"])[:16]})
    if rad["visa_som"] and user["sysadmin"]:
        return _som(conn, user, rad["visa_som"]) or user
    return user


def _som(conn, sysadmin, anvandar_id):
    """Systemadministratören ser Autodiarium som en annan användare ser det (användaren 2026-10-23): samma sidor och
    samma rättigheter att läsa, men inget kan ändras (anvandare stoppar allt utom att läsa). visa_som_av säger vem
    som egentligen tittar; loggen skriver systemadministratören som den som läste (db.VISA_SOM_AV)."""
    mal = conn.execute("SELECT id, namn, roll, aktiv, far_besluta, delegation_ref FROM anvandare WHERE id = ? AND aktiv = 1",
                       (anvandar_id,)).fetchone()
    if not mal or mal["id"] == sysadmin["id"]:
        return None
    # Visa som visar målets alla roller, men agerar i målets primärroll (granskningen 2026-12-17, L3).
    som = _med_roll({**dict(mal), "primar_roll": mal["roll"],
                     "roller": anvandarens_roller(conn, mal["id"], mal["roll"])})
    som["inlogg"] = sysadmin["inlogg"]
    som["visa_som_av"] = {"id": sysadmin["id"], "namn": sysadmin["namn"]}
    return som


# Vägen som avslutar "visa som". Den är öppen också när man ser Autodiarium som någon annan.
VISA_SOM_VAG = "/api/visa-som"


def visa_som_grind(user, request):
    """Medan systemadministratören ser Autodiarium som någon annan kan inget ändras: bara GET och HEAD, och vägen
    tillbaka. Loggen skriver systemadministratören, inte den hen ser som."""
    from .db import VISA_SOM_AV
    VISA_SOM_AV.set(user["visa_som_av"]["id"] if user and user.get("visa_som_av") else None)
    if not user or not user.get("visa_som_av"):
        return user
    if request.method in ("GET", "HEAD") or request.scope.get("path") == VISA_SOM_VAG:
        return user
    from fastapi import HTTPException
    raise HTTPException(403, f"Du ser Autodiarium som {user['namn']}. Inget kan ändras. Gå tillbaka till dig själv först.")


def fran_kod(conn, kod):
    """Användaren för en inloggningskod (Bearer eller inloggningsformulär).

    Bearer-klienter har ingen session och kan inte byta aktiv roll. De agerar med kontots primärroll i vägarnas
    behörighetsgrindar; alla roller kontot har finns i ``roller`` och räknas när en uppgift gäller behörighet, till
    exempel ansvarig och ställföreträdare (granskningen 2026-12-17, L3)."""
    if not kod:
        return None
    rad = rad_for_kod(conn, kod, "id, namn, roll, aktiv, far_besluta, delegation_ref, epost")
    if not rad:
        return None
    roller = anvandarens_roller(conn, rad["id"], rad["roll"])
    if demo_sparrad(rad["epost"], roller):
        return None
    rad = {k: rad[k] for k in rad.keys() if k != "epost"}
    return _med_roll({**rad, "primar_roll": rad["roll"], "roller": roller})


def _med_roll(user):
    """Systemadminen gör allt som registratorn gör (roll ADMIN) och dessutom det som gäller hela systemet:
    användare och roller, säkerhetskopior och systemets tema (användarens beslut 2026-10-03).
    rollkod är rollen i databasen. sysadmin är sant bara för systemadminen."""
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

    En felaktig Bearer-kod räknas i samma spärr som inloggningsformuläret, så att koder inte kan gissas via API:t.
    En EHT-användare släpps bara till sina egna vägar (eht_grind)."""
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        nyckel = adress(request)
        if kod_sparrad(nyckel):
            return None
        user = fran_kod(conn, auth[7:])
        if user is None:
            kod_fel(nyckel)
        return revisor_grind(conn, eht_grind(user, request), request)
    return revisor_grind(conn, eht_grind(visa_som_grind(fran_session(conn, request.cookies.get("token")), request), request),
                         request)


_REV_ARENDE = re.compile(r"^/(api/)?arenden/(\d+)(/|$)")
_REV_HANDLING = re.compile(r"^/(api/)?handlingar/(\d+)(/|$)")
_REV_FIL = re.compile(r"^/(api/)?filer/(\d+)(/|$)")
def _som_tal(text):
    """Läser routern texten som ett tal?"""
    from urllib.parse import unquote
    try:
        int(unquote(text))
        return True
    except ValueError:
        return False


# Numret som vägen läser. Routern gör om "+12", "12 " och "1_2" till 12, så spärren godtar bara siffror (pass 03).
_REV_NUMMER = re.compile(r"^/(api/)?(arenden|handlingar|filer)/([^/]+)")


def revisor_grind(conn, user, request):
    """Revisorn kommer inte åt ett elevärende, dess handlingar eller filer direkt (användaren 2026-10-25): elevärendena
    finns bara anonymiserade under /elevarenden. Ett elevärende skickar dit; en handling eller fil finns inte (404)."""
    if not user or user.get("roll") != "REVISOR":
        return user
    from fastapi import HTTPException
    from .soklista import elev_handling, elev_sql
    path = request.scope.get("path", "")
    m = _REV_NUMMER.match(path)
    if m and not re.fullmatch(r"\d+", m[3]) and _som_tal(m[3]):
        raise HTTPException(404, "Sidan finns inte.")
    m = _REV_ARENDE.match(path)
    if m and conn.execute(f"SELECT 1 FROM arende WHERE id = ? AND id IN {elev_sql()}", (int(m[2]),)).fetchone():
        if m[1]:
            raise HTTPException(404, "Ärendet finns inte.")
        from .eht_anonym import GODKAND_SQL
        anonym = conn.execute(f"SELECT 1 FROM arende WHERE id = ? AND {GODKAND_SQL}", (int(m[2]),)).fetchone()
        raise HTTPException(303, None, headers={"Location": f"/elevarenden/{m[2]}" if anonym else "/elevarenden"})
    m = _REV_HANDLING.match(path)
    if m and elev_handling(conn, int(m[2])):
        raise HTTPException(404, "Handlingen finns inte.")
    m = _REV_FIL.match(path)
    if m:
        f = conn.execute("SELECT handling_id FROM fil WHERE id = ?", (int(m[2]),)).fetchone()
        if f and f[0] and elev_handling(conn, f[0]):
            raise HTTPException(404, "Filen finns inte.")
    return user


# Elevhälsoteamet (EHT) ser och beslutar aldrig något i diariet (användaren 2026-10-21, docs/plan/2026-10-21_eht.md E1).
# Allt som inte står här är stängt för EHT, också vägar som läggs till senare. Elevärendevägarna i api.py kontrollerar
# dessutom att ärendet är ett elevärende.
EHT_VAGAR = re.compile(
    r"^/(eht(/.*)?"
    r"|api/eht/.*|api/formulera|api/skapa/anteckning/forslag|api/chat(/steg)?|api/ai/aktivitet|api/sidhjalp|wiki(/[\w-]+)?"
    r"|api/arenden"
    r"|tjanst(/\d+(/fil/\d+)?)?|api/tjanst/\d+/(beslut|urval(/\d+)?)"
    r"|api/arenden/\d+/(deltagare(/\d+/(andra|ta-bort))?|uppgift|uppgift/\d+/klar|tilldela|avsluta)"
    r"|mitt-konto|api/konto/(tema|rorelse|loggut-overallt|notiser|oppna-delar|nytt-losenord|franvaro)|api/visa-som|api/byta-roll|api/tur(/klar)?"
    r"|plan-mot-krankande-behandling|styrdokument(/[a-z_0-9]+(/fil)?)?"
    r"|hjalp|hjalp/handbok/eht"
    r"|loggut|epost-verifiera(/skicka|/kod)?|tema\.css|varumarke/logga)$")


# Huvudmannen (rollen HUVUDMAN, 2026-10-24 kväll) ser bara anmälningarna och larmen till huvudmannen, och sitt konto.
# Klagomålen till huvudmannen (användaren 2026-11-10): sidan, ärendet och stegen i processen.
# Avgränsad Skapa för att registrera ett nytt klagomål till huvudman (beslut av användaren 2026-11-22).
HUVUDMAN_VAGAR = re.compile(
    r"^/(huvudman(/\d+|/personer(/[a-z]+-\d+)?|/statistik(/export)?|/delegationsbeslut|/sok|/tillsyn|/protokoll(/\d+/fil)?|/arsrapport\.pdf)?|klagomal(/\d+(/fil/\d+)?)?|skapa|api/klagomal(/analysera)?|api/ai/aktivitet"
    r"|api/huvudman/\d+/(last|begaran|bedomning|visa-personal|sjalv-jav)"
    r"|api/klagomal/\d+/(falt|steg|fraga|jav|handelse|sjalv-jav)"
    r"|api/klagomal/\d+/(fraga|jav|handelse)/\d+/(svar|ta-bort)"
    # Ladda upp en ny fil i ett klagomål, och läsa filerna i klagomålets handlingar (klagomal/N/fil/N). Att koppla en
    # handling som redan finns i diariet gör registratorn eller rektorn (beslut B6 2026-11-11).
    r"|api/arenden/\d+/bilaga"
    r"|elevarenden(/\d+)?|wiki(/[\w-]+)?|sa-arbetar-vi"
    r"|mitt-konto|api/konto/(tema|rorelse|loggut-overallt|notiser|oppna-delar|nytt-losenord)|api/visa-som|api/byta-roll|api/tur(/klar)?"
    r"|plan-mot-krankande-behandling|styrdokument(/styrelsepaket\.zip|/[a-z_0-9]+(/fil)?)?"
    # Styrelsens rum (docs/plan/2026-12-14_styrelsens_rum.md, B1): styrelsen arbetar med styrdokumenten.
    r"|installningar/styrdokument(/[a-z_0-9]+(/redigera|/versioner(/\d+/fil)?)?)?"
    r"|api/styrdokument/[a-z_0-9]+/(utkast|fardigt|checka-ut|checka-in|slapp|puls|be-om|ladda-upp|kommentar)"
    r"|api/styrdokument/sok-beslut|api/styrdokument/kommentar/\d+/klar|api/styrelsen/protokoll(/\d+/beslut)?"
    r"|api/styrdokument/\d+/(pdf|underskriven|ta-bort|skriv-under)"
    r"|hjalp|hjalp/handbok/huvudman"
    r"|loggut|epost-verifiera(/skicka|/kod)?|tema\.css|varumarke/logga)$")


ROLL_ARBETAR = {
    "EHT": "Elevhälsoteamet arbetar i Elevärenden. Där finns ärendena, uppgifterna och sökningen.",
    "HUVUDMAN": "Huvudmannen arbetar på sin egen sida: anmälningarna till huvudmannen och klagomålen.",
}


def eht_far(path):
    """Får en EHT-användare använda vägen?"""
    return bool(EHT_VAGAR.match(path or ""))


def eht_grind(user, request):
    """Släpp igenom användaren, utom en EHT-användare på en väg utanför EHT_VAGAR: en sida skickar till /eht,
    ett API-anrop får 403."""
    from .soklista import MED_ERSATTA, SKYDDA_INNEHALL, UTAN_ELEVARENDEN
    roll = user.get("roll") if user else None
    # Elevärendena bara anonymiserade för REVISOR/HUVUDMAN (2026-10-25); revisorn ser inte innehållet (2026-11-18).
    # Återställ uttryckligen för andra roller så ett återanvänt sammanhang aldrig ärver flaggorna.
    UTAN_ELEVARENDEN.set(roll in ("REVISOR", "HUVUDMAN"))
    SKYDDA_INNEHALL.set(roll == "REVISOR")
    MED_ERSATTA.set(roll == "REVISOR")
    if not user or roll not in ("EHT", "HUVUDMAN"):
        return user
    path = request.scope.get("path", "")
    huvudman = user["roll"] == "HUVUDMAN"
    if (HUVUDMAN_VAGAR if huvudman else EHT_VAGAR).match(path or ""):
        return user
    from fastapi import HTTPException
    if path.startswith("/api/"):
        raise HTTPException(403, "Huvudmannen ser bara anmälningarna, klagomålen, statistiken och anonymiserade elevärenden." if huvudman
                            else "Elevhälsoteamet arbetar bara i EHT.")
    if path in ("", "/"):  # startsidan: rollens egen startsida
        raise HTTPException(303, None, headers={"Location": "/huvudman" if huvudman else "/eht"})
    # Andra sidor: samma förklaring som revisorn får, inte en tyst omdirigering (S4, docs/plan/2026-11-13_sex_beslut.md).
    raise HTTPException(403, ROLL_ARBETAR["HUVUDMAN" if huvudman else "EHT"])


class Sparr:
    """Räknar misslyckade inloggningar per adress. Finns i minnet: en omstart nollställer."""

    def __init__(self, forsok=FORSOK):
        self.forsok = forsok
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
            if len(fel) >= self.forsok:
                return int(SPARR_S - (nu - fel[-1])) + 1
        return 0

    def misslyckad(self, nyckel):
        """Registrera ett fel. Sant om detta fel gav spärr."""
        nu = time.monotonic()
        with self._las:
            self._rensa(nyckel, nu)
            self._fel[nyckel].append(nu)
            return len([t for t in self._fel[nyckel] if nu - t < FONSTER_S]) == self.forsok

    def lyckad(self, nyckel):
        """Används inte vid inloggning: då kunde den som har en giltig kod nollställa spärren och gissa vidare."""
        with self._las:
            self._fel.pop(nyckel, None)


SPARR = Sparr()
# Fel inloggningskoder från alla adresser tillsammans. Spärren per adress räcker inte mot den som har många adresser
# (säkerhetsgranskningen pass 03). Gränsen är hög, så att en enskild person inte kan stänga ute programmen.
KODER_TOTALT = 100
SPARR_KOD = Sparr(KODER_TOTALT)


def kod_sparrad(nyckel):
    """Sekunder kvar av spärren för en kod från adressen, eller 0."""
    return SPARR.spärrad(nyckel) or SPARR_KOD.spärrad("alla")


def kod_fel(nyckel):
    """En fel kod. Sant om felet gav spärr för adressen."""
    SPARR_KOD.misslyckad("alla")
    return SPARR.misslyckad(nyckel)
