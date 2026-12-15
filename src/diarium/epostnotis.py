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
    # Styrelsens rum S7 (docs/plan/2026-12-14_styrelsens_rum.md): styrelsens konton (HUVUDMAN).
    "styrdok_underskrift": "Styrdokument som väntar på din underskrift",
    "styrdok_oversyn": "Styrdokument att se över, eller som saknas",
    "styrdok_kommentar": "Nya kommentarer på styrdokument",
}
STYRELSE_SORTER = ["styrdok_underskrift", "styrdok_oversyn", "styrdok_kommentar"]
_INKOMMET = {"granska", "inlamningar", "rattelser", "taggar"}


def sort_for(punkt):
    """Sorten för en punkt i Väntar på dig (guide.att_gora)."""
    i = str(punkt.get("id") or "")
    if i.startswith("sd-skriv-"):
        return "styrdok_underskrift"
    if i.startswith(("sd-oversyn-", "sd-saknas-")):
        return "styrdok_oversyn"
    if i.startswith("sd-komm-"):
        return "styrdok_kommentar"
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
        return [k for k in SORTER if k != "system" and k not in STYRELSE_SORTER]
    if roll == "HUVUDMAN":
        return STYRELSE_SORTER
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
    """Det som väntar på personen. Styrelsen: Att besluta i styrdokumenten (S7); väntan på andras underskrifter mejlas inte."""
    if user["roll"] == "HUVUDMAN":
        from .styrdok_arbete import att_besluta
        return [{"id": p["id"], "fas": "styrdok", "text": p["text"], "url": p["lank"], "tid": ""}
                for p in att_besluta(conn, user) if not p["id"].startswith("sd-vantar-")]
    from .guide import att_gora
    return att_gora(conn, user, nu)


def personer(conn, kolumn, nu=None):
    """Aktiva personer med e-postadress som får mejlen i kolumn (epost_ny eller epost_paminn). epost_ny gäller också
    den som inte själv har valt (E7). Personer med aktivt semesterläge och ställföreträdare hoppas över; deras
    ställföreträdare tas med så att notiserna går fram under frånvaron (P2-EXT-01)."""
    from . import semesterlage
    dag = nu.date() if nu else None
    villkor = "(epost_ny = 1 OR epost_valt = 0)" if kolumn == "epost_ny" else f"{kolumn} = 1"
    rader = [dict(r) | {"sysadmin": r["roll"] == "SYSADMIN"} for r in conn.execute(
        f"SELECT id, namn, epost, roll, far_besluta, epost_valt, epost_sorter, franvarande_till, ersattare_id "
        f"FROM anvandare WHERE aktiv = 1 AND {villkor} "
        "AND epost IS NOT NULL AND epost != '' AND roll != 'REVISOR'")]
    ut, sedda = [], set()
    for r in rader:
        ers = semesterlage.aktiv_ersattare(conn, r["id"], dag)
        if ers:
            # Frånvarande användare mejlas inte; se till att ersättaren ingår om hen har e-postadress.
            if ers.get("epost") and ers["id"] not in sedda:
                ers_rad = conn.execute(
                    "SELECT id, namn, epost, roll, far_besluta, epost_valt, epost_sorter, franvarande_till, ersattare_id "
                    "FROM anvandare WHERE id = ? AND aktiv = 1 AND epost IS NOT NULL AND epost != '' "
                    "AND roll != 'REVISOR'",
                    (ers["id"],),
                ).fetchone()
                if ers_rad:
                    sedda.add(ers["id"])
                    ut.append(dict(ers_rad) | {"sysadmin": ers_rad["roll"] == "SYSADMIN"})
            continue
        if r["id"] not in sedda:
            sedda.add(r["id"])
            ut.append(r)
    return ut


def _lank(user):
    from . import epost
    bas = (epost.publik_url() or "").rstrip("/")
    return f"{bas}{ {'EHT': '/eht', 'HUVUDMAN': '/huvudman'}.get(user['roll'], '/') }" if bas else ""


def _steg_text(punkter):
    from .guide import FAS_NAMN
    FASER = {**FAS_NAMN, "styrdok": "Styrdokument"}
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
    for user in personer(conn, "epost_ny", nu=nu):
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
    for user in personer(conn, "epost_paminn", nu=nu):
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


def vecka(conn, nu, skicka):
    """Frivilligt veckomejl på måndag morgon från kl. 7.30 (docs/plan/2026-11-02_analys_hela_tjansten.md, 5.3).
    Skickar bara antal och länk, aldrig namn eller rubriker. Returnerar antal mejl."""
    if nu.weekday() != 0 or nu.time() < PAMINN_FRAN:
        return 0
    from . import assistent
    from .service import ELEVARENDE_TYPER
    iso = nu.isocalendar()
    vecka_nyckel = f"{iso.year}-W{iso.week:02d}"
    n = 0
    for user in personer(conn, "epost_vecka", nu=nu):
        if (conn.execute("SELECT epost_vecka_at FROM anvandare WHERE id = ?", (user["id"],)).fetchone()[0] or "") >= vecka_nyckel:
            continue
        punkter = _punkter(conn, user, nu)
        sena = [p for p in punkter if str(p.get("tid") or "").startswith("Försenad")]
        rader = [f"- Väntar på dig just nu: {len(punkter)}"]
        if sena:
            rader.append(f"- Försenade: {len(sena)}")
        if punkter:
            rader.append(_steg_text(punkter))
        if user["roll"] in ("EHT", "BESLUTSFATTARE"):
            ph = ",".join("?" * len(ELEVARENDE_TYPER))
            oppna = conn.execute(f"SELECT COUNT(*) FROM arende WHERE status = 'OPPEN' AND typ IN ({ph})",
                                 ELEVARENDE_TYPER).fetchone()[0]
            utan = conn.execute(f"SELECT COUNT(*) FROM arende WHERE status = 'OPPEN' AND tilldelad_id IS NULL AND typ IN ({ph})",
                                ELEVARENDE_TYPER).fetchone()[0]
            rader.append(f"- Öppna elevärenden på skolan: {oppna}" + (f" (varav {utan} utan ansvarig)" if utan else ""))
        lank = _lank(user)
        text = assistent.signera(
            f"Hej!\n\nHär är din veckosammanfattning från Autodiarium (vecka {iso.week}):\n\n"
            + "\n".join(rader) + "\n\n"
            + (f"Logga in och se läget: {lank}\n\n" if lank else "Logga in i Autodiarium och se läget.\n\n")
            + "Av hänsyn till sekretessen står inga namn eller rubriker i mejlet.\n"
            "Du slår av veckosammanfattningen under Mitt konto, E-post när något väntar.", conn)
        try:
            skicka(user["epost"], f"Veckosammanfattning från Autodiarium (vecka {iso.week})", text)
        except Exception as e:  # noqa: BLE001
            print(f"epostnotis: {type(e).__name__}", file=sys.stderr)
            continue
        n += 1
        with conn:
            conn.execute("UPDATE anvandare SET epost_vecka_at = ? WHERE id = ?", (vecka_nyckel, user["id"]))
    return n


def provlas_larm(conn, nu, skicka):
    """Analysen 2026-11-02 (5.2): mejla systemadministratören när provläsningen har misslyckats två gånger i rad.
    Skickar bara en gång för samma misslyckade körning; en lyckad provläsning återställer."""
    rader = conn.execute(
        "SELECT id, status FROM jobb WHERE typ = 'PROVLAS' AND status IN ('KLAR', 'FEL') ORDER BY id DESC LIMIT 2"
    ).fetchall()
    if len(rader) < 2 or not all(r["status"] == "FEL" for r in rader):
        return 0
    senaste_id = str(rader[0]["id"])
    redan = conn.execute("SELECT varde FROM installning WHERE nyckel = 'provlas_larm_jobb_id'").fetchone()
    if redan and redan[0] == senaste_id:
        return 0
    from . import assistent, epost
    bas = (epost.publik_url() or "").rstrip("/")
    lank = f"{bas}/sakerhetskopia" if bas else "/sakerhetskopia"
    mottagare = conn.execute(
        "SELECT id, epost FROM anvandare WHERE aktiv = 1 AND roll = 'SYSADMIN' AND epost IS NOT NULL AND epost != ''"
    ).fetchall()
    if not mottagare:
        return 0
    text = assistent.signera(
        "Hej!\n\nProvläsningen av säkerhetskopian har misslyckats två gånger i rad.\n\n"
        f"Logga in som systemadministratör och kontrollera säkerhetskopian: {lank}\n\n"
        "Av hänsyn till sekretessen står inga detaljer ur diariet i mejlet.", conn)
    n = 0
    for m in mottagare:
        try:
            skicka(m["epost"], "Varning: provläsningen av säkerhetskopian har misslyckats två gånger", text)
        except Exception as e:  # noqa: BLE001
            print(f"epostnotis: {type(e).__name__}", file=sys.stderr)
            continue
        n += 1
    if n:
        with conn:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('provlas_larm_jobb_id', ?)",
                         (senaste_id,))
    return n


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
        skicka = partial(epost.skicka, avsandare=avs)
        n = paminn(conn, nu, skicka) + vecka(conn, nu, skicka) + provlas_larm(conn, nu, skicka)
        if _senast_nya[0] is None or time.monotonic() - _senast_nya[0] >= INTERVALL:
            _senast_nya[0] = time.monotonic()
            n += nya(conn, nu, skicka)
        return n
    finally:
        conn.close()


_senast_nya = [None]
