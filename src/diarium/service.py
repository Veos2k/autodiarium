"""Servicelager: klassa, arende, begäran, gallra, rättelse.

Innehåller alla server-side valideringar och affärsregler.
"""
import sqlite3
import json
import re
import time
from datetime import datetime, timedelta, timezone

from .db import logg, get_last_hash
from .katalog import LAGRUM, IHP


def nu():
    """Nuvarande tid i ISO format (Europe/Stockholm)."""
    # ponytail: använd UTC och konvertera vid display. Sverige är CET/CEST.
    # För R1-gränsen (2027-01-01 00:00 Stockholm) behöver vi korrekt tidszon.
    return datetime.now(timezone.utc)


def stockholm_now():
    """Nuvarande tid i Europe/Stockholm."""
    # ponytail: stdlib datetime har inget zoneinfo i alla versioner,
    # men 3.12+ har det.
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Europe/Stockholm"))


def fore_2027(t):
    """R1: Är tiden före 2027-01-01 00:00 Stockholm?"""
    from zoneinfo import ZoneInfo
    stock = datetime(2027, 1, 1, 0, 0, 0, tzinfo=ZoneInfo("Europe/Stockholm"))
    if t.tzinfo is None:
        # Assume Stockholm if naive
        t = t.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
    return t.astimezone(ZoneInfo("Europe/Stockholm")) < stock


PERSONNUMMER_RE = re.compile(r"\d{10}(-?\d{1,4})?|\d{8}(-?\d{1,4})?")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def validate_beskrivning(beskrivning):
    """Validera att beskrivningen följer reglerna."""
    fel = []
    if len(beskrivning) > 80:
        fel.append("beskrivning > 80 tecken")
    if PERSONNUMMER_RE.search(beskrivning):
        fel.append("beskrivning innehåller personnummer")
    if EMAIL_RE.search(beskrivning):
        fel.append("beskrivning innehåller e-postadress")
    return fel


def klassa(conn, handling_id, avsikt, allman_status, process_kod,
           riktning, datum, avsandare, mottagare, beskrivning,
           sekretess_lagrum=None, sekretess_falt=None,
           motivering=None):
    """Klassa en handling. Server-side validering av allt."""
    # Hämta handlingen
    row = conn.execute(
        "SELECT id, granskad_av, inkom_at, upprattad_at FROM handling WHERE id = ?",
        (handling_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"handling {handling_id} finns inte")

    # Redan granskad?
    if row[1] is not None:
        raise ValueError("handlingen är redan granskad")

    # R1: FORE_2027 check
    inkom_at = row[2] or row[3]
    if inkom_at:
        dt = datetime.fromisoformat(inkom_at)
        if fore_2027(dt):
            allman_status = "FORE_2027"

    # Validera beskrivning
    fel = validate_beskrivning(beskrivning)
    if fel:
        raise ValueError("beskrivning ogiltig: " + "; ".join(fel))

    # Validera lagrum
    for lr in (sekretess_lagrum or []):
        if lr not in LAGRUM:
            raise ValueError(f"okänt lagrum: {lr}")

    # Validera process_kod
    if process_kod not in IHP:
        raise ValueError(f"okänd process_kod: {process_kod}")

    # Uppdatera handlingen
    conn.execute("""
        UPDATE handling SET
            allman_status = ?,
            process_kod = ?,
            riktning = ?,
            avsandare = ?,
            mottagare = ?,
            beskrivning = ?,
            sekretess_lagrum = ?,
            sekretess_falt = ?,
            inkom_at = ?,
            upprattad_at = ?
        WHERE id = ?
    """, (
        allman_status, process_kod, riktning, avsandare, mottagare,
        beskrivning,
        json.dumps(sekretess_lagrum) if sekretess_lagrum else None,
        json.dumps(sekretess_falt) if sekretess_falt else None,
        inkom_at if inkom_at else datum,
        None if inkom_at else datum,
        handling_id
    ))
    conn.commit()

    # Logga
    logg(conn, "SYSTEM", "UPDATE", "handling", handling_id,
         efter=json.dumps({"status": allman_status, "process": process_kod}))
    return handling_id


def arende_skapa(conn, rubrik, typ="ARENDE", process_kod=None):
    """Skapa nytt ärende med sekventiellt nummer per år."""
    # Validera rubrik (samma regler som beskrivning)
    fel = validate_beskrivning(rubrik)
    if fel:
        raise ValueError("rubrik ogiltig: " + "; ".join(fel))

    # Hämta eller skapa samlingsärende för processen
    if process_kod:
        process = IHP.get(process_kod)
        if process:
            bevaras_ar = process.get("bevarandetid_ar", 7)
        else:
            bevaras_ar = 7
    else:
        bevaras_ar = 7

    # Sekventiellt nummer: YYYY-NNNN
    year = stockholm_now().year
    row = conn.execute(
        "SELECT COALESCE(MAX(CAST(SUBSTR(arende_nr, 6) AS INTEGER)), 0) "
        "FROM arende WHERE arende_nr LIKE ?",
        (f"{year}-%",)
    ).fetchone()
    seq = row[0] + 1
    arende_nr = f"{year}-{seq:04d}"

    conn.execute("""
        INSERT INTO arende (arende_nr, rubrik, typ, process_kod, oppnad_at,
            bevaras_till)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        arende_nr, rubrik, typ, process_kod,
        stockholm_now().isoformat(),
        (stockholm_now() + timedelta(days=365 * bevaras_ar)).strftime("%Y-%m-%d")
    ))
    conn.commit()

    arende_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    logg(conn, "SYSTEM", "CREATE", "arende", arende_id,
         efter=json.dumps({"nr": arende_nr, "typ": typ}))
    return arende_id


def handling_koppla(conn, handling_id, arende_id):
    """Koppla en handling till ett ärende."""
    conn.execute(
        "UPDATE handling SET arende_id = ? WHERE id = ?",
        (arende_id, handling_id)
    )
    conn.commit()
    logg(conn, "SYSTEM", "UPDATE", "handling", handling_id,
         efter=json.dumps({"arende_id": arende_id}))


def arende_avsluta(conn, arende_id, motivering):
    """Avsluta ett ärende."""
    conn.execute("""
        UPDATE arende SET status = 'AVSLUTAD', avslutad_at = ?
        WHERE id = ?
    """, (stockholm_now().isoformat(), arende_id))
    conn.commit()
    logg(conn, "SYSTEM", "UPDATE", "arende", arende_id,
         efter=json.dumps({"status": "AVSLUTAD", "motivering": motivering}))


def begaran_skapa(conn, kalla_handling_id=None, text="", kanal="MEJL",
                  typ="TF"):
    """Skapa begäran med tidsmål.

    tidsmal: 1 arbetsdag (enkla), 5 (omfattande). FULL = samma dag.
    """
    from zoneinfo import ZoneInfo
    now = stockholm_now()

    # Bestäm tidsmål
    lage = "MINDRE"
    row = conn.execute(
        "SELECT varde FROM installning WHERE nyckel = 'lage'"
    ).fetchone()
    if row:
        lage = row[0]

    if lage == "FULL":
        tidsmal = now
    else:
        # Standard 1 arbetsdag. 5 för omfattande (bestäms av AI).
        # För MVP: alltid 1 arbetsdag.
        # ponytail: arbetsdagar = +1 dag (enkel approximation)
        tidsmal = now + timedelta(days=1)

    conn.execute("""
        INSERT INTO begaran (mottagen_at, kanal, begaran_text, tidsmal_at)
        VALUES (?, ?, ?, ?)
    """, (now.isoformat(), kanal, text, tidsmal.isoformat()))
    conn.commit()

    begaran_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    logg(conn, "SYSTEM", "CREATE", "begaran", begaran_id,
         efter=json.dumps({"typ": typ, "kanal": kanal}))
    return begaran_id


def gallra(conn, handling_ids, beslut_id):
    """Gallra handlingar. Kräver beslut_id. Refuserar om bevaras_till ej passerat."""
    if not beslut_id:
        raise ValueError("beslut_id krävs för gallring")

    # Verifiera att beslutet finns
    row = conn.execute(
        "SELECT id FROM beslut WHERE id = ?", (beslut_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"beslut {beslut_id} finns inte")

    for hid in handling_ids:
        row = conn.execute(
            "SELECT id, bevaras_till, gallrad_at FROM handling WHERE id = ?",
            (hid,)
        ).fetchone()
        if row is None:
            raise ValueError(f"handling {hid} finns inte")
        hid, bevaras_till, gallrad_at = row

        if gallrad_at:
            raise ValueError(f"handling {hid} är redan gallrad")

        if bevaras_till:
            dt = datetime.fromisoformat(bevaras_till)
            if dt.tzinfo is None:
                from zoneinfo import ZoneInfo
                dt = dt.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
            if stockholm_now() < dt:
                raise ValueError(
                    f"handling {hid} kan inte gallras före bevaras_till {bevaras_till}"
                )

    # Markera som gallrad (tombstone, radera inte)
    for hid in handling_ids:
        conn.execute(
            "UPDATE handling SET gallrad_at = ? WHERE id = ?",
            (stockholm_now().isoformat(), hid)
        )
    conn.commit()

    logg(conn, "SYSTEM", "DELETE", "handling", str(handling_ids),
         orsak=f"beslut {beslut_id}")


def rattelse_foresla(conn, handling_id, falt, nytt_varde, orsak):
    """Föreslå rättelse på en granskad rad. Kräver mänskligt godkännande."""
    row = conn.execute(
        "SELECT id, granskad_av FROM handling WHERE id = ?", (handling_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"handling {handling_id} finns inte")
    if row[1] is None:
        raise ValueError("rättelse kräver granskad handling")

    # Sparas som förslag i audit_logg
    logg(conn, "SYSTEM", "UPDATE", "handling", handling_id,
         fore=json.dumps({falt: None}),
         efter=json.dumps({falt: nytt_varde}),
         orsak=orsak)


def rattelse_godkann(conn, handling_id, falt, nytt_varde, orsak,
                    godkannande_av):
    """Godkänn rättelse. Kräver obligatorisk orsak."""
    if not orsak:
        raise ValueError("orsak är obligatorisk för rättelse")

    old_row = conn.execute(
        "SELECT * FROM handling WHERE id = ?", (handling_id,)
    ).fetchone()

    conn.execute(
        f"UPDATE handling SET `{falt}` = ? WHERE id = ?",
        (nytt_varde, handling_id)
    )
    conn.commit()

    logg(conn, "SYSTEM", "UPDATE", "handling", handling_id,
         fore=json.dumps({falt: None}),
         efter=json.dumps({falt: nytt_varde}),
         orsak=orsak)
