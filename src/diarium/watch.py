"""Intake watcher: polls scanner folder and IMAP."""
import os
import re
import time
import shutil
import email
import email.policy
import imaplib
import ssl

from .db import connect
from .store import get_store
from .intake import ingest


VILA = 10  # sekunder: en fil som ändrats nyss kan skannern fortfarande skriva, den tas nästa varv


# Filer som inte ska registreras: dolda filer och filer som ett program skriver just nu.
_HOPPA = re.compile(r"^(\.|~\$)|\.(tmp|part|crdownload|swp|lock)$|^(thumbs\.db|desktop\.ini)$", re.I)


def _flytta_klar(filepath, done_dir):
    """Flytta filen till done/ (ett nytt namn om namnet finns). Tiden sätts till nu: done/ töms efter SPARA_DAGAR."""
    namn = os.path.basename(filepath)
    mal = os.path.join(done_dir, namn)
    n = 1
    while os.path.exists(mal):
        stam, ext = os.path.splitext(namn)
        mal = os.path.join(done_dir, f"{stam} ({n}){ext}")
        n += 1
    shutil.move(filepath, mal)
    os.utime(mal, None)


def rensa_klara(done_dir, dagar=None):
    """Ta bort filer i done/ som är äldre än SPARA_DAGAR. De finns kvar i diariet."""
    from .kallor import SPARA_DAGAR
    grans = time.time() - (dagar if dagar is not None else SPARA_DAGAR) * 86400
    borta = 0
    for namn in os.listdir(done_dir) if os.path.isdir(done_dir) else []:
        p = os.path.join(done_dir, namn)
        if os.path.isfile(p) and os.path.getmtime(p) < grans:
            os.remove(p)
            borta += 1
    return borta


def poll_folder(scan_dir, kanal="SKANNER"):
    """Hämta nya filer i en inlämningsmapp. En fil som ändrats de senaste VILA sekunderna lämnas till nästa varv.
    Alla filtyper registreras. kanal EGEN: mappen för skolans egna dokument. AI-stödet ser det som en ledtråd till
    att handlingen är upprättad, till exempel en tjänsteanteckning (användaren 2026-10-10).
    En fil som redan finns i diariet (samma innehåll) registreras inte igen. Returnerar antalet nya handlingar."""
    import mimetypes
    from .skapa import dublett
    done_dir = os.path.join(scan_dir, "done")
    os.makedirs(done_dir, exist_ok=True)

    conn = connect(os.environ.get("DIARIUM_DB", "data/diarium.db"))
    store = get_store()
    antal = 0
    try:
        for filename in sorted(os.listdir(scan_dir)):
            filepath = os.path.join(scan_dir, filename)
            if not os.path.isfile(filepath) or _HOPPA.search(filename):
                continue
            if time.time() - os.path.getmtime(filepath) < VILA:
                continue
            try:
                with open(filepath, "rb") as f:
                    data = f.read()
                if not data:
                    continue
                if not dublett(conn, data):
                    lag = filename.lower()
                    mime = ("application/eml" if lag.endswith(".eml") else
                            mimetypes.guess_type(filename)[0] or "application/octet-stream")
                    ingest(conn, store, data, filename, mime, aktor=("SYSTEM", "watcher"),
                           kanal=kanal if kanal == "EGEN" or mime != "application/eml" else None)
                    antal += 1
                    print(f"Ingested: {filename}")
                _flytta_klar(filepath, done_dir)
            except Exception as e:
                print(f"Error ingesting {filename}: {e}")
        rensa_klara(done_dir)
    finally:
        conn.close()
    return antal


def poll_mappar():
    """Gå igenom inlämningsmapparna i Inställningar och spara läget, så att sidan visar när det senast gick."""
    import json
    from datetime import datetime, timezone
    from .kallor import mappar, lage
    db = os.environ.get("DIARIUM_DB", "data/diarium.db")
    conn = connect(db)
    try:
        lista, nu_lage = mappar(conn), lage(conn)
    finally:
        conn.close()
    nytt = {}
    for m in lista:
        fore = nu_lage.get(m["sokvag"]) or {}
        rad = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "antal": fore.get("antal", 0), "fel": None}
        try:
            if not os.path.isdir(m["sokvag"]):
                raise FileNotFoundError("Mappen finns inte eller går inte att läsa.")
            rad["antal"] += poll_folder(m["sokvag"], kanal=m["typ"])
        except Exception as e:
            rad["fel"] = str(e)[:200]
        nytt[m["sokvag"]] = rad
    conn = connect(db)
    try:
        with conn:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('inlamningsmappar_lage', ?)",
                         (json.dumps(nytt, ensure_ascii=False),))
    finally:
        conn.close()


def mottagen(svarsrad):
    """När skolans e-postserver tog emot mejlet (IMAP INTERNALDATE), som ISO-tid. None om det saknas.

    Det är då mejlet kom in till skolan. Mejlets Date-rubrik är avsändarens klocka och kan vara fel."""
    from datetime import datetime
    if isinstance(svarsrad, bytes):
        svarsrad = svarsrad.decode("ascii", "replace")
    m = re.search(r'INTERNALDATE "([^"]+)"', svarsrad or "")
    if not m:
        return None
    manader = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    d = re.match(r"\s*(\d{1,2})-([A-Za-z]{3})-(\d{4}) (\d{2}):(\d{2}):(\d{2}) ([+-]\d{4})", m.group(1))
    if not d or d.group(2).title() not in manader:
        return None
    try:
        return datetime.strptime(f"{d.group(3)}-{manader.index(d.group(2).title()) + 1:02d}-{int(d.group(1)):02d} "
                                 f"{d.group(4)}:{d.group(5)}:{d.group(6)} {d.group(7)}", "%Y-%m-%d %H:%M:%S %z").isoformat()
    except ValueError:
        return None


def poll_imap():
    """Poll IMAP for unseen messages."""
    host = os.environ.get("IMAP_HOST")
    user = os.environ.get("IMAP_USER")
    password = os.environ.get("IMAP_PASS")

    if not all([host, user, password]):
        return

    conn = connect(os.environ.get("DIARIUM_DB", "data/diarium.db"))
    store = get_store()

    try:
        imap = imaplib.IMAP4_SSL(host, ssl_context=ssl.create_default_context())  # kontrollera certifikatet
        imap.login(user, password)
        imap.select("INBOX")

        status, messages = imap.search(None, "UNSEEN")
        if status != "OK" or not messages[0]:
            return

        for msg_id in messages[0].split():
            status, msg_data = imap.fetch(msg_id, "(INTERNALDATE RFC822)")
            if status != "OK" or not msg_data or not msg_data[0]:
                continue

            inkom = mottagen(msg_data[0][0])
            raw = msg_data[0][1]
            if isinstance(raw, str):
                raw = raw.encode("utf-8")
            # Mejlet sparas byte för byte som det kom (förut avkodades det som UTF-8, och då förstördes mejl i
            # andra teckenkodningar och bilagor som inte var base64).
            msg = email.message_from_bytes(raw, policy=email.policy.default)
            message_id = msg.get("Message-ID")

            try:
                ingest(conn, store, raw, f"imap-{message_id or 'unknown'}.eml",
                       "application/eml", aktor=("SYSTEM", "imap"), inkom=inkom)
                # Mark as seen
                imap.store(msg_id, "+FLAGS", r"\Seen")
                print(f"Ingested IMAP: {message_id or 'unknown'}")
            except Exception as e:
                print(f"Error ingesting IMAP {message_id}: {e}")

        imap.logout()
    except Exception as e:
        print(f"IMAP error: {e}")
    finally:
        conn.close()


def main(argv=None):
    """Main watcher loop."""
    import argparse
    argparse.ArgumentParser(
        prog="diarium-watch",
        description="Hämta nya handlingar var 30:e sekund: filer i skannermappen (DIARIUM_SCAN_DIR) och olästa mejl "
                    "(IMAP_HOST, IMAP_USER, IMAP_PASS). Skolans egna dokument, till exempel tjänsteanteckningar, läggs i "
                    "DIARIUM_EGNA_DIR. Databasen är DIARIUM_DB och filförrådet DIARIUM_STORE.").parse_args(argv)
    scan_dir = os.environ.get("DIARIUM_SCAN_DIR")
    egna_dir = os.environ.get("DIARIUM_EGNA_DIR")
    for d in (scan_dir, egna_dir):
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)

    print(f"Watcher started. Scan dir: {scan_dir}")

    while True:
        # Poll folder
        if scan_dir:
            try:
                poll_folder(scan_dir)
            except Exception as e:
                print(f"Folder poll error: {e}")
        if egna_dir:
            try:
                poll_folder(egna_dir, kanal="EGEN")
            except Exception as e:
                print(f"Egna dokument poll error: {e}")
        # Inlämningsmapparna i Inställningar
        try:
            poll_mappar()
        except Exception as e:
            print(f"Inlämningsmappar poll error: {e}")

        # Poll IMAP
        try:
            poll_imap()
        except Exception as e:
            print(f"IMAP poll error: {e}")

        # ponytail: poll, no IMAP IDLE
        time.sleep(30)


if __name__ == "__main__":
    main()
