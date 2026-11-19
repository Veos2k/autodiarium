"""E-post när något väntar på en (användaren 2026-10-24: "en notis via e-post när något kommer upp som de måste agera
på och även en påminnelse varje dag om det är försenat").

Personen väljer själv under Mitt konto (anvandare.epost_ny, anvandare.epost_paminn). Underlaget är samma lista som
Väntar på dig (guide.att_gora). Mejlen säger bara hur många saker som väntar, i vilket steg, och länken: inga namn,
inga rubriker och inget innehåll, eftersom e-post kan läsas av fler och elevärenden omfattas av sekretess.

Schemat (backup._schema_loop) anropar schema_tick en gång i minuten. Nya saker mejlas inom en minut, samlade i ett
mejl. Påminnelsen om det försenade skickas en gång per arbetsdag, från kl. 7.30.

Användaren 2026-11-19 (docs/plan/2026-11-19_en_sida_samtal_notiser.md, E7 och E8): personen väljer också vilka sorter
som mejlas (anvandare.epost_sorter, tomt = alla). Mejlet om nya saker är på för den som inte själv har valt
(anvandare.epost_valt = 0); första gången räknas det som redan väntar som sett (raden START), så att ingen får mejl
om gamla saker. Mejlen kommer från AI-assistenten (assistent.py) och har dess underskrift.
"""
import json
import re
import sys
import time
from datetime import time as klockslag

PAMINN_FRAN = klockslag(7, 30)
INTERVALL = 60  # sekunder mellan två kontroller av nya saker (förut 300; användaren 2026-11-19: "fast")
_senast = [None]
START = "__start__"  # personen har fått sin utgångspunkt: det som väntade då mejlas inte
# Sorterna som personen väljer bland (E7), i den ordning de visas.
SORTER = {
    "inkommet": "Nya handlingar och inlämnade filer att granska",
    "begaran": "Begäran om allmänna handlingar eller personuppgifter",
    "arende": "Ärenden, klagomål och uppgifter",
    "elevarende": "Elevärenden",
    "overklagande": "Överklaganden",
    "system": "Systemet: säkerhetskopior, e-post och annat som behöver ses över",
    "ovrigt": "Annat, till exempel styrelsens beslut och styrdokument",
}
_INKOMMET = {"granska", "inlamningar", "rattelser", "taggar"}


def sort_for(punkt):
    """Sorten för en punkt i Väntar på dig (guide.att_gora)."""
    i = str(punkt.get("id") or "")
    if punkt.get("fas") == "system":
        return "system"
    if punkt.get("fas") == "eht":
        return "elevarende"
    if re.match(r"b\d", i):
        return "begaran"
    if re.match(r"o\d", i):
        return "overklagande"
    if i in _INKOMMET:
        return "inkommet"
    if re.match(r"[auk]\d", i):
        return "arende"
    return "ovrigt"


def sorter_for_roll(roll, sysadmin=False):
    """Sorterna som rollen kan få, för valet under Mitt konto."""
    if sysadmin or roll == "SYSADMIN":
        return ["system"]
    if roll == "EHT":
        return ["elevarende"]
    if roll in ("ADMIN", "BESLUTSFATTARE"):
        return [k for k in SORTER if k != "system"]
    return []


def valda_sorter(user):
    """Sorterna personen har valt. Tomt eller okänt: alla som rollen kan få."""
    alla = sorter_for_roll(user.get("roll"), user.get("sysadmin"))
    try:
        valda = json.loads(user.get("epost_sorter") or "null")
    except ValueError:
        valda = None
    return alla if not isinstance(valda, list) else [s for s in alla if s in valda]


def forbered(conn):
    """Tabellen över det som redan är mejlat: punkten (guide.att_gora id) per person."""
    conn.execute("CREATE TABLE IF NOT EXISTS epost_notis (anvandare_id INTEGER NOT NULL, punkt TEXT NOT NULL, "
                 "skickad_at TEXT NOT NULL, PRIMARY KEY (anvandare_id, punkt))")


def _punkter(conn, user, nu):
    from .guide import att_gora
    return att_gora(conn, user, nu)


def personer(conn, kolumn):
    """Aktiva personer med e-postadress som får mejlen i kolumn (epost_ny eller epost_paminn). epost_ny gäller också
    den som inte själv har valt (E7)."""
    villkor = "(epost_ny = 1 OR epost_valt = 0)" if kolumn == "epost_ny" else f"{kolumn} = 1"
    return [dict(r) | {"sysadmin": r["roll"] == "SYSADMIN"} for r in conn.execute(
        f"SELECT id, namn, epost, roll, far_besluta, epost_valt, epost_sorter FROM anvandare WHERE aktiv = 1 AND {villkor} "
        "AND epost IS NOT NULL AND epost != '' AND roll NOT IN ('REVISOR', 'HUVUDMAN')")]


def _lank(user):
    from . import epost
    bas = (epost.publik_url() or "").rstrip("/")
    return f"{bas}{'/eht' if user['roll'] == 'EHT' else '/'}" if bas else ""


def _steg_text(punkter):
    from .guide import FAS_NAMN as FASER
    antal = {}
    for p in punkter:
        antal[p["fas"]] = antal.get(p["fas"], 0) + 1
    return "\n".join(f"- {FASER[f]}: {n}" for f, n in antal.items())


def _text(inledning, punkter, user, conn=None):
    from . import assistent
    lank = _lank(user)
    return assistent.signera(
        f"Hej!\n\n{inledning}\n\n{_steg_text(punkter)}\n\n"
        + (f"Logga in och se vad det gäller: {lank}\n\n" if lank else "Logga in i Autodiarium och se vad det gäller.\n\n")
        + "Av hänsyn till sekretessen står inga namn eller rubriker i mejlet.\n"
        "Du ändrar vilka mejl du får under Mitt konto, E-post när något väntar.", conn)


def nya(conn, nu, skicka):
    """Mejla varje person som får det om saker som har tillkommit sedan förra gången, av de sorter hen har valt.
    Returnerar antal mejl."""
    forbered(conn)
    n = 0
    for user in personer(conn, "epost_ny"):
        punkter = _punkter(conn, user, nu)
        sedda = {r[0] for r in conn.execute("SELECT punkt FROM epost_notis WHERE anvandare_id = ?", (user["id"],))}
        if not user["epost_valt"] and START not in sedda:
            # Första gången för den som inte själv har valt: det som väntar nu är utgångspunkten (E7).
            with conn:
                conn.executemany("INSERT OR IGNORE INTO epost_notis (anvandare_id, punkt, skickad_at) VALUES (?, ?, ?)",
                                 [(user["id"], p, nu.isoformat()) for p in [START] + [p["id"] for p in punkter]])
            continue
        nya_ = [p for p in punkter if p["id"] not in sedda]
        with conn:
            # Det som inte längre väntar glöms, så att det mejlas igen om det kommer tillbaka.
            kvar = {p["id"] for p in punkter} | {START}
            for gammal in sedda - kvar:
                conn.execute("DELETE FROM epost_notis WHERE anvandare_id = ? AND punkt = ?", (user["id"], gammal))
        if not nya_:
            continue
        sorter = valda_sorter(user)
        mejla = [p for p in nya_ if sort_for(p) in sorter]
        if mejla:
            ett = len(mejla) == 1
            try:
                skicka(user["epost"], "Något nytt väntar på dig i Autodiarium" if ett else f"{len(mejla)} nya saker väntar på dig i Autodiarium",
                       _text(("En ny sak väntar" if ett else f"{len(mejla)} nya saker väntar") + " på dig:", mejla, user, conn))
            except Exception as e:  # noqa: BLE001  ett fel för en person stoppar inte de andra; nästa kontroll provar igen
                print(f"epostnotis: {type(e).__name__}", file=sys.stderr)
                continue
            n += 1
        # Också det som inte mejlades (en sort personen inte har valt) räknas som sett, så att det inte mejlas senare.
        with conn:
            conn.executemany("INSERT OR IGNORE INTO epost_notis (anvandare_id, punkt, skickad_at) VALUES (?, ?, ?)",
                             [(user["id"], p["id"], nu.isoformat()) for p in nya_])
    return n


def paminn(conn, nu, skicka):
    """En gång per arbetsdag från kl. 7.30: påminn om det som är försenat. Returnerar antal mejl."""
    from .service import ar_arbetsdag
    if not ar_arbetsdag(nu.date()) or nu.time() < PAMINN_FRAN:
        return 0
    dag = nu.date().isoformat()
    n = 0
    for user in personer(conn, "epost_paminn"):
        if (conn.execute("SELECT epost_paminn_at FROM anvandare WHERE id = ?", (user["id"],)).fetchone()[0] or "") >= dag:
            continue
        sorter = valda_sorter(user)
        sena = [p for p in _punkter(conn, user, nu) if str(p.get("tid") or "").startswith("Försenad") and sort_for(p) in sorter]
        if sena:
            ett = len(sena) == 1
            try:
                skicka(user["epost"], "Påminnelse: " + ("en sak är försenad" if ett else f"{len(sena)} saker är försenade"),
                       _text(("En sak som väntar på dig är försenad" if ett else f"{len(sena)} saker som väntar på dig är försenade")
                             + ". Tidsmålet har passerat:", sena, user, conn))
            except Exception as e:  # noqa: BLE001
                print(f"epostnotis: {type(e).__name__}", file=sys.stderr)
                continue
            n += 1
        with conn:
            conn.execute("UPDATE anvandare SET epost_paminn_at = ? WHERE id = ?", (dag, user["id"]))
    return n


def markera_sett(conn, user_id, nu):
    """När personen slår på mejlen räknas det som redan väntar som sett: bara det som kommer härefter mejlas."""
    forbered(conn)
    rad = conn.execute("SELECT id, namn, epost, roll, far_besluta FROM anvandare WHERE id = ?", (user_id,)).fetchone()
    if not rad:
        return
    user = dict(rad) | {"sysadmin": rad["roll"] == "SYSADMIN"}
    conn.executemany("INSERT OR IGNORE INTO epost_notis (anvandare_id, punkt, skickad_at) VALUES (?, ?, ?)",
                     [(user_id, p, nu.isoformat()) for p in [START] + [p["id"] for p in _punkter(conn, user, nu)]])


def schema_tick(db_path):
    from .db import connect
    from . import epost
    from .service import stockholm_now
    if (_senast[0] is not None and time.monotonic() - _senast[0] < 60) or not epost.installd():
        return 0
    _senast[0] = time.monotonic()
    conn = connect(db_path)
    try:
        nu = stockholm_now()
        from functools import partial
        from . import assistent
        avs = assistent.avsandare(conn)  # mejlen kommer från AI-assistenten (E8)
        n = paminn(conn, nu, partial(epost.skicka, avsandare=avs))
        if _senast_nya[0] is None or time.monotonic() - _senast_nya[0] >= INTERVALL:
            _senast_nya[0] = time.monotonic()
            n += nya(conn, nu, partial(epost.skicka, avsandare=avs))
        return n
    finally:
        conn.close()


_senast_nya = [None]
