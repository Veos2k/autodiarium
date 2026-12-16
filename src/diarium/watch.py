"""Intake: kollar inlämningsmapparna var 30:e sekund och vakar på IMAP efter mejl som kommer in."""
import json
import os
import re
import time
import shutil
import threading
import email
import email.policy
import imaplib
import ssl

from .db import connect
from .store import get_store
from .intake import ingest
from .epost import eget_utskick
from . import epost_filter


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
    """Ta bort filer i hamtat/ (eller done/) som är äldre än SPARA_DAGAR. De finns kvar i diariet."""
    from .kallor import SPARA_DAGAR
    grans = time.time() - (dagar if dagar is not None else SPARA_DAGAR) * 86400
    borta = 0
    for namn in os.listdir(done_dir) if os.path.isdir(done_dir) else []:
        p = os.path.join(done_dir, namn)
        if os.path.isfile(p) and os.path.getmtime(p) < grans:
            os.remove(p)
            borta += 1
    return borta



MAX_FIL = int(os.environ.get("DIARIUM_MAX_FIL", 50_000_000))  # byte per fil, samma som uppladdningen

def poll_folder(scan_dir, kanal="SKANNER", behall=False, beskrivning=None, done="done", fel=None):
    """Hämta nya filer i en inlämningsmapp. En fil som ändrats de senaste VILA sekunderna lämnas till nästa varv.
    Alla filtyper registreras. kanal EGEN: mappen för skolans egna dokument. AI-stödet ser det som en ledtråd till
    att handlingen är upprättad, till exempel en tjänsteanteckning (användaren 2026-10-10). beskrivning: vad som
    läggs i mappen, sparas i handlingen som en ledtråd till AI-stödet.

    Samma fil registreras aldrig två gånger: varje fil som läses sparas i mapp_fil (sökväg, storlek, tid och
    innehåll), och en fil med samma innehåll som en tidigare registreras inte (användaren 2026-10-19).
    behall=True: filerna ligger kvar i mappen. Annars flyttas de till undermappen done (hamtat/ för mapparna i
    Inställningar) och tas bort därifrån efter SPARA_DAGAR. Diariets egna skyltfiler hämtas aldrig. fel: en lista
    som får en rad per fil som inte gick att läsa in. Returnerar antalet nya handlingar."""
    import hashlib
    import mimetypes
    from datetime import datetime, timezone
    from .skapa import dublett
    from .kallor import SKYLTAR
    done_dir = os.path.join(scan_dir, done)
    if not behall:
        os.makedirs(done_dir, exist_ok=True)

    conn = connect(os.environ.get("DIARIUM_DB", "data/diarium.db"))
    store = get_store()
    antal = 0
    try:
        for filename in sorted(os.listdir(scan_dir)):
            filepath = os.path.join(scan_dir, filename)
            # En symbolisk länk läses inte: den kan peka på vilken fil som helst som tjänsten får läsa (pass 03).
            if os.path.islink(filepath) or not os.path.isfile(filepath) or _HOPPA.search(filename) or filename in SKYLTAR:
                continue
            st = os.stat(filepath)
            if time.time() - st.st_mtime < VILA:
                continue
            sedd = conn.execute("SELECT storlek, mtime FROM mapp_fil WHERE sokvag = ?", (filepath,)).fetchone()
            if behall and sedd and sedd[0] == st.st_size and sedd[1] == st.st_mtime:
                continue  # oförändrad sedan förra varvet: läses inte igen
            try:
                if st.st_size > MAX_FIL:  # läses aldrig in i minnet (säkerhetsgranskningen 2026-10-21)
                    raise ValueError(f"filen är större än {MAX_FIL // 1_000_000} MB")
                with os.fdopen(os.open(filepath, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
                    data = f.read()
                if not data:
                    continue
                sha = hashlib.sha256(data).hexdigest()
                hid = None
                tidigare = conn.execute("SELECT 1 FROM mapp_fil WHERE sha256 = ? LIMIT 1", (sha,)).fetchone()
                if not tidigare and not dublett(conn, data):
                    lag = filename.lower()
                    mime = ("application/eml" if lag.endswith(".eml") else
                            mimetypes.guess_type(filename)[0] or "application/octet-stream")
                    hid = ingest(conn, store, data, filename, mime, aktor=("SYSTEM", "watcher"),
                                 kanal=kanal if kanal == "EGEN" or mime != "application/eml" else None)
                    if beskrivning:
                        with conn:
                            conn.execute("UPDATE handling SET inlamning = ? WHERE id = ?", (beskrivning, hid))
                    antal += 1
                    print(f"Ingested: {filename}")
                with conn:
                    conn.execute("INSERT OR REPLACE INTO mapp_fil (sokvag, storlek, mtime, sha256, handling_id, hamtad_at) "
                                 "VALUES (?, ?, ?, ?, ?, ?)", (filepath, st.st_size, st.st_mtime, sha, hid,
                                                               datetime.now(timezone.utc).isoformat(timespec="seconds")))
                if not behall:
                    _flytta_klar(filepath, done_dir)
            except Exception as e:
                print(f"Error ingesting {filename}: {e}")
                if fel is not None:
                    fel.append(f"{filename} gick inte att läsa in: {str(e)[:150]}")
        if not behall:
            rensa_klara(done_dir)
    finally:
        conn.close()
    return antal


def _dags(m, fore, nu):
    """Ska mappen kontrolleras nu? Utan tid: varje varv. Med tid (tt:mm): en gång om dagen, vid eller efter tiden."""
    if not m["aktiv"]:
        return False
    if not m["tid"]:
        return True
    return nu.strftime("%H:%M") >= m["tid"] and fore.get("dag") != nu.date().isoformat()


def _hande(lista, text, at):
    """Lägg till en händelse i dygnslistan, en gång per text. Högst 20 per dygn."""
    if text and not any(h["text"] == text for h in lista) and len(lista) < 20:
        lista.append({"at": at, "text": text})


def poll_mappar(nu=None):
    """Gå igenom inlämningsmapparna i Inställningar och spara läget, så att sidan visar när det senast gick, hur
    många filer som hämtades och dygnsstatistiken (inlästa och fel i dag). En mapp som har tagits bort skapas igen.
    Sist skrivs skyltfilerna och indexfilen (kallor.skylta)."""
    import json
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    from .kallor import mappar, lage, HAMTAT, idag, skylta
    db = os.environ.get("DIARIUM_DB", "data/diarium.db")
    nu = nu or datetime.now(ZoneInfo("Europe/Stockholm"))
    datum = nu.date().isoformat()
    conn = connect(db)
    try:
        lista, nu_lage = mappar(conn), lage(conn)
    finally:
        conn.close()
    nytt = {}
    for m in lista:
        fore = nu_lage.get(m["sokvag"]) or {}
        if not _dags(m, fore, nu):
            nytt[m["sokvag"]] = fore
            continue
        at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        rad = dict(fore, at=at, antal=0, fel=None)
        d = rad["idag"] = idag(fore, datum)
        if m["tid"]:
            rad["dag"] = datum
        filfel = []
        try:
            if not os.path.isdir(m["sokvag"]):
                if os.path.exists(m["sokvag"]):
                    raise NotADirectoryError("Sökvägen är inte en mapp.")
                try:
                    os.mkdir(m["sokvag"])  # bara den sista mappen: är en nätverksdisk borta skapas inget lokalt
                except OSError as e:
                    raise FileNotFoundError(f"Mappen finns inte och gick inte att skapa igen ({e.strerror}).")
                _hande(d["notiser"], "Mappen fanns inte. Den skapades igen.", at)
            if not os.access(m["sokvag"], os.R_OK | os.W_OK | os.X_OK):
                raise PermissionError("Mappen går inte att komma åt: diarium-watch saknar rätt att läsa eller skriva.")
            rad["antal"] = poll_folder(m["sokvag"], kanal=m["kanal"], behall=m["behall"],
                                       beskrivning=m["beskrivning"], done=HAMTAT, fel=filfel)
            if os.path.isdir(os.path.join(m["sokvag"], "done")):
                rensa_klara(os.path.join(m["sokvag"], "done"))  # mappar från före 2026-10-19
            if rad["antal"]:
                rad["senast_nya_at"], rad["senast_nya_antal"] = rad["at"], rad["antal"]
            rad["totalt"] = fore.get("totalt", 0) + rad["antal"]
            d["inlasta"] += rad["antal"]
        except Exception as e:
            rad["fel"] = str(e)[:200]
            _hande(d["fel"], rad["fel"], at)
        for t in filfel:
            _hande(d["fel"], t, at)
        if filfel and not rad["fel"]:
            rad["fel_filer"] = len(filfel)
        else:
            rad.pop("fel_filer", None)
        nytt[m["sokvag"]] = rad
    conn = connect(db)
    try:
        with conn:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('inlamningsmappar_lage', ?)",
                         (json.dumps(nytt, ensure_ascii=False),))
        skylta(conn, lista, nytt, datum)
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
            if _for_stort(imap.fetch(msg_id, "(RFC822.SIZE)")):
                print(f"Skipped IMAP {msg_id}: larger than {MAX_FIL // 1_000_000} MB")
                continue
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
                if eget_utskick(msg):  # diariets eget mejl registreras aldrig (användaren 2026-11-02)
                    imap.store(msg_id, "+FLAGS", r"\Seen")
                    continue
                utslag, orsak = epost_filter.bedom_mejl(conn, msg)
                if utslag == "IGNORERA":
                    epost_filter.rakna_ignorerat(conn)
                    imap.store(msg_id, "+FLAGS", r"\Seen")
                    print(f"Skipped filtered IMAP: {message_id or 'unknown'} ({orsak})")
                    continue
                if utslag == "KARANTAN":
                    epost_filter.lagg_i_karantan(conn, store, raw, msg, orsak, inkom_at=inkom)
                    imap.store(msg_id, "+FLAGS", r"\Seen")
                    print(f"Quarantined IMAP: {message_id or 'unknown'} ({orsak})")
                    continue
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


def _imap_start(conn, imap):
    """Var vi var i brevlådan: det senaste uid vi läst. Första gången sätts det till UIDNEXT - 1, så att den
    gamla brevlådan aldrig importeras (användaren 2026-10-15)."""
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'imap_senaste_uid'").fetchone()
    if rad:
        return int(rad["varde"])
    senaste = int(imap.response("UIDNEXT")[1][0]) - 1
    with conn:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('imap_senaste_uid', ?)",
                     (str(senaste),))
    return senaste


def _for_stort(svar):
    """Är mejlet större än MAX_FIL, enligt svaret på FETCH (RFC822.SIZE)?"""
    status, data = svar
    m = re.search(rb"RFC822\.SIZE (\d+)", data[0] if status == "OK" and data and isinstance(data[0], bytes) else b"")
    return bool(m) and int(m[1]) > MAX_FIL


def _hoppade(conn):
    """Ett mejl hoppades över. Systemadminen ser det på Idag i 7 dagar (slutgranskningen M11). Bara tiden sparas."""
    from datetime import datetime, timezone
    hoppade = json.loads((conn.execute("SELECT varde FROM installning WHERE nyckel = 'imap_hoppade'")
                          .fetchone() or ["[]"])[0] or "[]")
    hoppade = (hoppade + [datetime.now(timezone.utc).isoformat(timespec="seconds")])[-50:]
    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('imap_hoppade', ?)", (json.dumps(hoppade),))


def _imap_hamta(conn, store, imap, senaste):
    """Registrera mejl med uid större än senaste, som poll_imap gör. Returnerar (senaste, antal nya).

    IMAP svarar med det sista mejlet även om intervallet går utanför, därför hoppar vi över uid <= senaste."""
    nya = 0
    status, svar = imap.uid("search", None, f"UID {senaste + 1}:*")
    if status != "OK" or not svar or not svar[0]:
        return senaste, 0
    for uid in [u.decode() for u in svar[0].split()]:
        if int(uid) <= senaste:
            continue
        if _for_stort(imap.uid("fetch", uid, "(RFC822.SIZE)")):
            # Läses aldrig in i minnet (säkerhetsgranskningen pass 03). Mejlet ligger kvar oläst i brevlådan, och
            # systemadminen ser på Idag att ett mejl hoppades över.
            print(f"Skipped IMAP uid {uid}: larger than {MAX_FIL // 1_000_000} MB")
            with conn:
                _hoppade(conn)
            senaste = int(uid)
            with conn:
                conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('imap_senaste_uid', ?)",
                             (str(senaste),))
            continue
        status, data = imap.uid("fetch", uid, "(INTERNALDATE BODY.PEEK[])")
        if status != "OK" or not data or not data[0]:
            continue
        inkom = mottagen(data[0][0])
        raw = data[0][1]
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        msg = email.message_from_bytes(raw, policy=email.policy.default)
        message_id = msg.get("Message-ID")
        try:
            if eget_utskick(msg):
                # Diariets eget mejl (till exempel ett kvitto till en anmälare med skolans adress): ett
                # funktionsdokument, registreras inte (användaren 2026-11-02).
                imap.uid("store", uid, "+FLAGS", r"\Seen")
                print(f"Skipped own IMAP: {message_id or 'unknown'}")
            else:
                utslag, orsak = epost_filter.bedom_mejl(conn, msg)
                if utslag == "IGNORERA":
                    epost_filter.rakna_ignorerat(conn)
                    imap.uid("store", uid, "+FLAGS", r"\Seen")
                    print(f"Skipped filtered IMAP: {message_id or 'unknown'} ({orsak})")
                elif utslag == "KARANTAN":
                    epost_filter.lagg_i_karantan(conn, store, raw, msg, orsak, inkom_at=inkom)
                    imap.uid("store", uid, "+FLAGS", r"\Seen")
                    print(f"Quarantined IMAP: {message_id or 'unknown'} ({orsak})")
                else:
                    ingest(conn, store, raw, f"imap-{message_id or 'unknown'}.eml", "application/eml",
                           aktor=("SYSTEM", "imap"), inkom=inkom)
                    imap.uid("store", uid, "+FLAGS", r"\Seen")
                    print(f"Ingested IMAP: {message_id or 'unknown'}")
                    nya += 1
        except Exception as e:
            # Gick det inte att registrera mejlet flyttar vi inte fram senaste: nästa varv försöker igen.
            # Efter tre försök hoppar vi över det, så att ett trasigt mejl inte stoppar alla andra
            # (slutgranskningen 2026-10-17). Mejlet ligger kvar oläst i brevlådan.
            nyckel = f"imap_fel_{uid}"
            forsok = int((conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()
                          or ["0"])[0] or 0) + 1
            print(f"Error ingesting IMAP {message_id} (försök {forsok}): {e}")
            with conn:
                if forsok < 3:
                    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (nyckel, str(forsok)))
                    return senaste, nya
                conn.execute("DELETE FROM installning WHERE nyckel = ?", (nyckel,))
                _hoppade(conn)
        senaste = int(uid)
        # Spara var vi är efter varje mejl. Annars läses samma mejl in igen efter en omstart.
        with conn:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('imap_senaste_uid', ?)",
                         (str(senaste),))
    return senaste, nya


def _imap_lage(conn, antal, fel, ansluten):
    """Skriv mailkällans läge till inställningstabellen, så att sidan kan visa det. Aldrig lösenord eller mejl."""
    from datetime import datetime, timezone
    rad = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "antal": antal, "fel": fel,
           "ansluten": ansluten}
    with conn:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('imap_lage', ?)",
                     (json.dumps(rad, ensure_ascii=False),))


def _idle(imap, sekunder=60):
    """Vänta med IMAP IDLE tills servern säger att något har hänt, högst sekunder. True om servern hörde av sig.

    Vi väntar med select och inte med en tidsgräns på uttaget: efter en tidsgräns går uttaget inte att läsa från
    igen (OSError: cannot read from timed out object). Efter högst en minut läser vi brevlådan ändå, så ett mejl
    kommer in även om servern inte säger till."""
    import select

    def rad():
        # Stänger servern förbindelsen ger readline b"" varje gång. Förut snurrade slingan då i all evighet och
        # tog en hel kärna (sett 2026-11-05: fläkten gick). Nu blir det ett fel, och imap_vakt kopplar upp igen.
        r = imap.readline()
        if not r:
            raise imaplib.IMAP4.abort("IMAP-servern stängde förbindelsen")
        return r

    tag = imap._new_tag()
    imap.send(tag + b" IDLE\r\n")
    while not rad().startswith(b"+"):
        pass
    nytt = bool(select.select([imap.sock], [], [], sekunder)[0])
    imap.send(b"DONE\r\n")
    while not rad().startswith(tag):
        pass
    return nytt


def imap_vakt():
    """Vaka på mailkällan: hämta mejl som kommer in och vänta sedan med IMAP IDLE. Körs i en tråd från main().

    Kontot läses om för varje varv, så att det går att stänga av på webben. Ett fel skriver vi och väntar 30 s
    med, sedan kopplar vi upp igen. Läget syns som imap_lage."""
    from . import epost
    conn = connect(os.environ.get("DIARIUM_DB", "data/diarium.db"))
    store = get_store()
    antal, fel = 0, None
    while True:
        konto = epost.imap_konto()
        if not konto:
            time.sleep(30)
            continue
        try:
            imap = imaplib.IMAP4_SSL(konto[0], ssl_context=ssl.create_default_context(), timeout=60)
            imap.login(konto[1], konto[2])
            imap.select("INBOX")
            senaste = _imap_start(conn, imap)
            while epost.imap_konto():
                senaste, nya = _imap_hamta(conn, store, imap, senaste)
                antal, fel = antal + nya, None
                _imap_lage(conn, antal, fel, True)
                _idle(imap)  # nytt mejl eller en minut: hämta igen
            imap.logout()
        except Exception as e:
            fel = str(e)[:200]
            print(f"IMAP error: {e}")
            _imap_lage(conn, antal, fel, False)
            time.sleep(30)


def aktivera_delegation():
    """Ett registrerat delegationsbeslut med ett senare datum sätts i kraft den dagen (delegation.aktivera_vantande)."""
    from . import delegation
    conn = connect(os.environ.get("DIARIUM_DB", "data/diarium.db"))
    try:
        for did in delegation.aktivera_vantande(conn):
            print(f"Delegationsbeslut {did} gäller från i dag")
    finally:
        conn.close()


def main(argv=None):
    """Main watcher loop."""
    import argparse
    argparse.ArgumentParser(
        prog="diarium-watch",
        description="Hämtar filer i skannermappen var 30:e sekund (DIARIUM_SCAN_DIR) och mejl som kommer in, direkt "
                    "(IMAP IDLE, med IMAP_HOST, IMAP_USER, IMAP_PASS eller Inställningar -> E-post). Skolans egna dokument, till exempel tjänsteanteckningar, läggs i "
                    "DIARIUM_EGNA_DIR. Databasen är DIARIUM_DB och filförrådet DIARIUM_STORE.").parse_args(argv)
    from .loggtid import tidsstampla
    tidsstampla()
    scan_dir = os.environ.get("DIARIUM_SCAN_DIR")
    egna_dir = os.environ.get("DIARIUM_EGNA_DIR")
    for d in (scan_dir, egna_dir):
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)

    print(f"Watcher started. Scan dir: {scan_dir}")
    threading.Thread(target=imap_vakt, daemon=True).start()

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
        try:
            aktivera_delegation()
        except Exception as e:
            print(f"Delegation error: {e}")

        # ponytail: mapparna pollas, ingen inotify
        time.sleep(30)


if __name__ == "__main__":
    main()
