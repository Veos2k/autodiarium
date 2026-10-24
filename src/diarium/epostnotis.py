"""E-post när något väntar på en (användaren 2026-10-24: "en notis via e-post när något kommer upp som de måste agera
på och även en påminnelse varje dag om det är försenat").

Personen väljer själv under Mitt konto (anvandare.epost_ny, anvandare.epost_paminn). Underlaget är samma lista som
Väntar på dig (guide.att_gora). Mejlen säger bara hur många saker som väntar, i vilket steg, och länken: inga namn,
inga rubriker och inget innehåll, eftersom e-post kan läsas av fler och elevärenden omfattas av sekretess.

Schemat (backup._schema_loop) anropar schema_tick en gång i minuten. Nya saker mejlas högst var femte minut, samlade
i ett mejl. Påminnelsen om det försenade skickas en gång per arbetsdag, från kl. 7.30.
"""
import sys
import time
from datetime import time as klockslag

PAMINN_FRAN = klockslag(7, 30)
INTERVALL = 300  # sekunder mellan två kontroller av nya saker
_senast = [None]


def forbered(conn):
    """Tabellen över det som redan är mejlat: punkten (guide.att_gora id) per person."""
    conn.execute("CREATE TABLE IF NOT EXISTS epost_notis (anvandare_id INTEGER NOT NULL, punkt TEXT NOT NULL, "
                 "skickad_at TEXT NOT NULL, PRIMARY KEY (anvandare_id, punkt))")


def _punkter(conn, user, nu):
    from .guide import att_gora
    return att_gora(conn, user, nu)


def personer(conn, kolumn):
    """Aktiva personer med e-postadress som har valt kolumn (epost_ny eller epost_paminn)."""
    return [dict(r) for r in conn.execute(
        f"SELECT id, namn, epost, roll, far_besluta FROM anvandare WHERE aktiv = 1 AND {kolumn} = 1 "
        "AND epost IS NOT NULL AND epost != '' AND roll != 'REVISOR'")]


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


def _text(inledning, punkter, user):
    lank = _lank(user)
    return (f"Hej!\n\n{inledning}\n\n{_steg_text(punkter)}\n\n"
            + (f"Logga in och se vad det gäller: {lank}\n\n" if lank else "Logga in i Autodiarium och se vad det gäller.\n\n")
            + "Av hänsyn till sekretessen står inga namn eller rubriker i mejlet.\n"
            "Du ändrar vilka mejl du får under Mitt konto, E-post när något väntar.\n")


def nya(conn, nu, skicka):
    """Mejla varje person som har valt det om saker som har tillkommit sedan förra gången. Returnerar antal mejl."""
    forbered(conn)
    n = 0
    for user in personer(conn, "epost_ny"):
        punkter = _punkter(conn, user, nu)
        sedda = {r[0] for r in conn.execute("SELECT punkt FROM epost_notis WHERE anvandare_id = ?", (user["id"],))}
        nya_ = [p for p in punkter if p["id"] not in sedda]
        with conn:
            # Det som inte längre väntar glöms, så att det mejlas igen om det kommer tillbaka.
            kvar = {p["id"] for p in punkter}
            for gammal in sedda - kvar:
                conn.execute("DELETE FROM epost_notis WHERE anvandare_id = ? AND punkt = ?", (user["id"], gammal))
        if not nya_:
            continue
        ett = len(nya_) == 1
        try:
            skicka(user["epost"], "Något nytt väntar på dig i Autodiarium" if ett else f"{len(nya_)} nya saker väntar på dig i Autodiarium",
                   _text(("En ny sak väntar" if ett else f"{len(nya_)} nya saker väntar") + " på dig:", nya_, user))
        except Exception as e:  # noqa: BLE001  ett fel för en person stoppar inte de andra; nästa kontroll provar igen
            print(f"epostnotis: {type(e).__name__}", file=sys.stderr)
            continue
        with conn:
            conn.executemany("INSERT OR IGNORE INTO epost_notis (anvandare_id, punkt, skickad_at) VALUES (?, ?, ?)",
                             [(user["id"], p["id"], nu.isoformat()) for p in nya_])
        n += 1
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
        sena = [p for p in _punkter(conn, user, nu) if str(p.get("tid") or "").startswith("Försenad")]
        if sena:
            ett = len(sena) == 1
            try:
                skicka(user["epost"], "Påminnelse: " + ("en sak är försenad" if ett else f"{len(sena)} saker är försenade"),
                       _text(("En sak som väntar på dig är försenad" if ett else f"{len(sena)} saker som väntar på dig är försenade")
                             + ". Tidsmålet har passerat:", sena, user))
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
    conn.executemany("INSERT OR IGNORE INTO epost_notis (anvandare_id, punkt, skickad_at) VALUES (?, ?, ?)",
                     [(user_id, p["id"], nu.isoformat()) for p in _punkter(conn, dict(rad), nu)])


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
        n = paminn(conn, nu, partial(epost.skicka, avsandare="Påminnelse"))
        if _senast_nya[0] is None or time.monotonic() - _senast_nya[0] >= INTERVALL:
            _senast_nya[0] = time.monotonic()
            n += nya(conn, nu, partial(epost.skicka, avsandare="Väntar på dig"))
        return n
    finally:
        conn.close()


_senast_nya = [None]
