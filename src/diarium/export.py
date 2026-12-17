"""Export och import av diariet: en hel kopia i öppna format (JSON, CSV, originalfilerna),
med kontroll genom MANIFEST.sha256 och möjlighet att kryptera.

    # exportera allt
    DIARIUM_DB=data/diarium.db DIARIUM_STORE=data/objects diarium-export /mål
    # exportera krypterat
    diarium-export /mål --krypterad
    # kontrollera en export
    diarium-export --kontrollera /mål/export-2027-03-01T020000
    # läsa in en export (till exempel efter haveri)
    diarium-import /mål/export-2027-03-01T020000 --db ny/diarium.db --filer ny/objects

Exporten är i öppna format: varje tabell blir en JSON-fil, plus CSV för människor
(arenden.csv, handlingar.csv) och originalfilerna under filer/. MANIFEST.sha256
gör att man kan kontrollera att inget har ändrats sedan exporten.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sqlite3
import shutil
import sys
import tarfile
import tempfile
from datetime import datetime, timezone

from .sakerhetskopia import kryptera, dekryptera, krypterar_med, _logga
from .soklista import csv_cell
from .db import connect as db_connect, logg, verifiera_kedja
from .intake import handling_text
from . import signatur


def _sha256_fil(path):
    """Beräkna SHA-256 för en fil."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

FORMAT = "autodiarium-export"
VERSION = 1
HOPPA_OVER = {"session", "betrodd_webblasare"}


def tabeller(conn):
    """Alla vanliga tabeller, sorterade. sqlite-, fts- och virtuella tabeller hoppar vi över,
    liksom session (inloggningar följer aldrig med i en export)."""
    namn = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND sql NOT LIKE 'CREATE VIRTUAL%'")]
    return sorted([n for n in namn
                   if not n.startswith(("sqlite_", "fts_")) and n not in HOPPA_OVER])


def exportera(db_path, store, mal, krypterad=False, mottagare=None):
    """Exportera hela diariet till en mapp. Returnerar sökvägen till mappen (eller .gpg-filen)."""
    if krypterad and krypterar_med(mottagare) is None:
        # Den som sköter servern sätter DIARIUM_BACKUP_MOTTAGARE eller DIARIUM_BACKUP_LOSENFIL (se docs).
        raise OSError("Ingen krypteringsnyckel är inställd. Be den som sköter servern att lägga in en, "
                      "eller gör exporten utan kryptering.")

    tid = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%S")
    mapp = os.path.join(mal, f"export-{tid}")
    os.makedirs(mapp)

    # Ögonblicksbild av databasen (safe även när systemet är igång)
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = os.path.join(tmp, "snapshot.db")
        kalla = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        med_snapshot = sqlite3.connect(snapshot)
        med_snapshot.row_factory = sqlite3.Row
        kalla.backup(med_snapshot)
        kalla.close()
        if not krypterad:
            # Mejllösenordet hör inte hemma i en okrypterad export. Efter en återläsning skriver
            # systemadminen in det igen under Inställningar → E-post (slutgranskningen 2026-10-17).
            with med_snapshot:
                med_snapshot.execute("DELETE FROM installning WHERE nyckel = 'smtp_pass'")

        # Spara varje tabell som JSON
        os.makedirs(os.path.join(mapp, "tabeller"))
        antal = {}
        tabell_kolumner = {}
        for t in tabeller(med_snapshot):
            rader = [dict(r) for r in med_snapshot.execute(f"SELECT * FROM {t} ORDER BY rowid")]
            # Kontrollera att inga BLOB-värden snuck in (skall inte finnas i schemat)
            for rad in rader:
                for k, v in rad.items():
                    if isinstance(v, bytes):
                        raise ValueError(f"tabellen {t} har ett bytes-värde i {k} (id={rad.get('id')})")
            with open(os.path.join(mapp, "tabeller", f"{t}.json"), "w", encoding="utf-8") as f:
                json.dump(rader, f, ensure_ascii=False, indent=1)
            antal[t] = len(rader)
            tabell_kolumner[t] = [r[1] for r in med_snapshot.execute(f"PRAGMA table_info({t})")]

        # Kopiera filerna
        os.makedirs(os.path.join(mapp, "filer"))
        shas = [r[0] for r in med_snapshot.execute("SELECT DISTINCT sha256 FROM fil")]
        saknade = []
        for sha in shas:
            src = os.path.join(store, sha[:2], sha)
            dst = os.path.join(mapp, "filer", sha[:2], sha)
            if os.path.exists(src):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copyfile(src, dst)
                # Kontrollera att kopian stämmer
                if _sha256_fil(dst) != sha:
                    raise OSError(f"fil stämmer inte efter kopia: {sha}")
            else:
                saknade.append(sha)

        # CSV för människor
        os.makedirs(os.path.join(mapp, "csv"))
        _skriv_csv(med_snapshot, mapp)

        # Stäng snapshot innan vi skapar manifest (så filen inte är låst)
        med_snapshot.close()

    # export.json (efter att databasen är stängd)
    export_info = {
        "format": FORMAT,
        "version": VERSION,
        "skapad": tid,
        "tabeller": tabell_kolumner,
        "antal": antal,
        "antal_filer": len(shas) - len(saknade),
        "saknade_filer": saknade,
    }
    with open(os.path.join(mapp, "export.json"), "w", encoding="utf-8") as f:
        json.dump(export_info, f, ensure_ascii=False, indent=2)

    # README.md
    _skriv_readme(mapp, export_info)

    # MANIFEST.sha256 (sist, så att det täcker allt), och signaturen över allt
    _skriv_manifest(mapp)
    signatur.signera(mapp, db_path)

    # Logga i diariet
    _logga(db_path, "export", {"export": os.path.basename(mapp), "antal": antal, "krypterad": krypterad})

    if krypterad:
        with tempfile.TemporaryDirectory() as tmp:
            tar = os.path.join(tmp, "export.tar.gz")
            with tarfile.open(tar, "w:gz") as t:
                t.add(mapp, arcname=os.path.basename(mapp))
            blob = kryptera(tar, mapp + ".tar.gz.gpg", mottagare)
        shutil.rmtree(mapp)
        return blob
    return mapp


def _skriv_csv_fil(conn, mapp, filnamn, kol, query):
    """Skriv en CSV-fil med UTF-8 BOM, semikolon som avgränsare."""
    with open(os.path.join(mapp, "csv", filnamn), "w", encoding="utf-8", newline="") as f:
        f.write("\ufeff")
        writer = csv.writer(f, delimiter=";")
        writer.writerow(kol)
        for rad in conn.execute(query):
            writer.writerow([csv_cell(v) for v in rad])


def _skriv_csv(conn, mapp):
    """Skriv arenden.csv och handlingar.csv (delimitrat med ;, för Excel)."""
    # Arenden
    kol = ["arende_nr", "rubrik", "typ", "process_kod", "status",
           "oppnad_at", "avslutad_at", "sekretess_lagrum", "bevaras_till"]
    _skriv_csv_fil(conn, mapp, "arenden.csv", kol, f"SELECT {', '.join(kol)} FROM arende ORDER BY id")

    # Handlingar (med arende_nr via join och filer som lista av sha256)
    query = """
        SELECT h.id, a.arende_nr, h.lopnr, h.riktning, h.allman_status,
               h.inkom_at, h.upprattad_at, h.kanal, h.avsandare, h.mottagare,
               h.beskrivning, h.sekretess_lagrum, h.sekretess_falt, h.process_kod,
               h.granskad_av, h.granskad_at, h.bevaras_till, h.gallrad_at,
               GROUP_CONCAT(f.sha256, ' ') as filer
        FROM handling h
        LEFT JOIN arende a ON a.id = h.arende_id
        LEFT JOIN fil f ON f.handling_id = h.id
        GROUP BY h.id
        ORDER BY h.id
    """
    kol = ["id", "arende_nr", "lopnr", "riktning", "allman_status",
           "inkom_at", "upprattad_at", "kanal", "avsandare", "mottagare",
           "beskrivning", "sekretess_lagrum", "sekretess_falt", "process_kod",
           "granskad_av", "granskad_at", "bevaras_till", "gallrad_at", "filer"]
    _skriv_csv_fil(conn, mapp, "handlingar.csv", kol, query)


def _skriv_readme(mapp, info):
    """Skriv en README.md som beskriver exporten."""
    with open(os.path.join(mapp, "README.md"), "w", encoding="utf-8") as f:
        f.write("# Autodiarium-export\n\n")
        f.write(f"Exportad {info['skapad']} från diarium.\n\n")
        f.write(f"Format: {info['format']} v{info['version']}\n\n")
        f.write("## Mappstruktur\n\n")
        f.write("- `tabeller/` – en JSON-fil per databastabell\n")
        f.write("- `filer/` – originalfilerna (under sina sha256-namn)\n")
        f.write("- `csv/` – arenden.csv och handlingar.csv (läsbara för människor)\n")
        f.write("- `export.json` – metadata om exporten\n")
        f.write("- `MANIFEST.sha256` – kontrollsummor för alla filer\n\n")
        f.write("## Tabeller\n\n")
        for t, kolumner in info["tabeller"].items():
            f.write(f"### {t} ({info['antal'][t]} rader)\n\n")
            f.write(", ".join(kolumner))
            f.write("\n\n")
        f.write("## Kontroll\n\n")
        f.write("Kontrollera att inget har ändrats:\n\n")
        f.write("```\nsha256sum -c MANIFEST.sha256\n```\n\n")
        f.write("## Sekretess\n\n")
        f.write("Exporten innehåller personuppgifter och sekretessbelagd information.\n")
        f.write("Kryptera exporten innan den lämnar byggnaden (`diarium-export --krypterad`).\n")
        f.write("Tabellerna `installning` och `anvandare` innehåller hemligheter (till exempel `mcp_token` och\n")
        f.write("`token_hash`). Behandla exporten som ett lösenord.\n")
        f.write("En okrypterad export har inte mejllösenordet (`smtp_pass`). Skriv in det igen efter en återläsning.\n\n")
        f.write("## Återläsning\n\n")
        f.write("Läs tillbaka exporten i en ny databas:\n\n")
        f.write("```\ndiarium-import <mapp eller blob> --db ny.db --filer ny-mapp\n```\n\n")
        f.write("Tabellen `session` (inloggningar) exporteras aldrig.\n")


def _skriv_manifest(mapp):
    """Skriv MANIFEST.sha256: en rad per fil, sorterad, som sha256sum kan kontrollera."""
    rader = []
    for rot, _, filer in os.walk(mapp):
        for namn in filer:
            path = os.path.join(rot, namn)
            rel = os.path.relpath(path, mapp).replace(os.sep, "/")
            if rel in ("MANIFEST.sha256", signatur.NAMN):
                continue
            rader.append(f"{_sha256_fil(path)}  {rel}")
    rader.sort()
    with open(os.path.join(mapp, "MANIFEST.sha256"), "w", encoding="utf-8") as f:
        f.write("\n".join(rader) + "\n")


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _saker_relativ_sokvag(mapp, rel):
    """Returnera absolut sökväg inne i `mapp` om `rel` är en ren relativ sökväg utan traversal/symlink, annars None."""
    if not rel or "\\" in rel or rel.startswith("/") or os.path.isabs(rel):
        return None
    delar = rel.split("/")
    if any(d in ("", ".", "..") for d in delar):
        return None
    rot = os.path.realpath(mapp)
    path = os.path.join(mapp, *delar)
    if os.path.islink(path):
        return None
    real = os.path.realpath(path)
    if real != rot and not real.startswith(rot + os.sep):
        return None
    return path


def kontrollera_export(mapp):
    """Kontrollera att MANIFEST.sha256 stämmer överens med mappen. Returnerar dict med ok/fel."""
    fel = []
    manifest = os.path.join(mapp, "MANIFEST.sha256")
    if not os.path.exists(manifest):
        return {"ok": False, "fel": ["MANIFEST.sha256 saknas"], "antal_filer": 0}

    with open(manifest, encoding="utf-8") as f:
        rader = f.read().splitlines()
    sett = set()
    for rad in rader:
        if not rad.strip():
            continue
        if "  " not in rad:
            fel.append(f"felaktig rad i MANIFEST.sha256: {rad[:80]}")
            continue
        sha, rel = rad.split("  ", 1)
        path = _saker_relativ_sokvag(mapp, rel)
        if path is None:
            fel.append(f"ogiltig sökväg i MANIFEST.sha256: {rel[:80]}")
            continue
        if not os.path.exists(path):
            fel.append(f"saknas: {rel}")
            continue
        if _sha256_fil(path) != sha:
            fel.append(f"ändrad: {rel}")
        sett.add(rel)

    # Kontrollera att det inte finns okända filer
    for rot, _, filer in os.walk(mapp):
        for namn in filer:
            rel = os.path.relpath(os.path.join(rot, namn), mapp).replace(os.sep, "/")
            if rel in ("MANIFEST.sha256", signatur.NAMN):
                continue
            if rel not in sett:
                fel.append(f"okänd fil: {rel}")

    # Kontrollera export.json
    export_json = os.path.join(mapp, "export.json")
    if os.path.exists(export_json):
        try:
            with open(export_json, encoding="utf-8") as f:
                info = json.load(f)
        except (OSError, ValueError):
            fel.append("export.json är ogiltig")
        else:
            if info.get("format") != FORMAT or info.get("version") != VERSION:
                fel.append("felaktigt format eller version i export.json")
    else:
        fel.append("export.json saknas")

    return {"ok": not fel, "fel": fel, "antal_filer": len(sett)}


def importera(kalla, db_mal, store_mal, skriv_over=False, nyckel_db=None, godta_osignerad=False):
    """Läs en export in i en ny databas och filförråd. Kontrollerar alltid först, också signaturen mot nycklarna
    bredvid nyckel_db (standard db_mal): serverns egen och de i betrodda-nycklar."""
    kontroll = {"nyckel_db": nyckel_db or db_mal, "godta_osignerad": godta_osignerad}
    if os.path.exists(db_mal) and not skriv_over:
        raise OSError(f"{db_mal} finns redan. Lägg till --skriv-over om den ska ersättas.")

    # Packa upp blobben om det är en fil, annars använd mappen direkt
    med_mapp = None
    if os.path.isfile(kalla):
        with tempfile.TemporaryDirectory() as tmp:
            tar = os.path.join(tmp, "export.tar.gz")
            if kalla.endswith(".gpg"):
                dekryptera(kalla, tar)
            else:
                shutil.copy2(kalla, tar)
            med_mapp = os.path.join(tmp, "ut")
            os.makedirs(med_mapp, exist_ok=True)
            with tarfile.open(tar) as t:
                t.extractall(med_mapp, filter="data")
            # Hitta export-mappen inuti
            under = [d for d in sorted(os.listdir(med_mapp)) if d.startswith("export-")]
            if not under:
                raise OSError("Exporten innehåller ingen export-mapp.")
            med_mapp = os.path.join(med_mapp, under[0])
            return _importera_från_mapp(med_mapp, kalla, db_mal, store_mal, **kontroll)
    else:
        res = kontrollera_export(kalla)
        if not res["ok"]:
            raise OSError("Exporten stämmer inte med MANIFEST.sha256, den läses inte in: " + "; ".join(res["fel"][:5]))
        return _importera_från_mapp(kalla, kalla, db_mal, store_mal, **kontroll)


def _importera_från_mapp(mapp, kalla, db_mal, store_mal, nyckel_db, godta_osignerad):
    """Importera från en export-mapp (kontrollerad)."""
    res = kontrollera_export(mapp)
    if not res["ok"]:
        raise OSError("Exporten stämmer inte med MANIFEST.sha256, den läses inte in: " + "; ".join(res["fel"][:5]))
    if not godta_osignerad:
        signatur.kontrollera(mapp, nyckel_db, "Exporten")

    with open(os.path.join(mapp, "export.json"), encoding="utf-8") as f:
        info = json.load(f)
    antal = info["antal"]

    # Bygg databasen i en temporär fil först
    tmp_db = db_mal + ".import-tmp"
    if os.path.exists(tmp_db):
        os.remove(tmp_db)
    os.makedirs(os.path.dirname(os.path.abspath(tmp_db)) or ".", exist_ok=True)
    conn = db_connect(tmp_db)
    conn.execute("PRAGMA foreign_keys=OFF")

    try:
        # Kopiera filerna först (så att handling_text kan läsa dem vid FTS-rebuild)
        os.makedirs(store_mal, exist_ok=True)
        for rot, _, filer in os.walk(os.path.join(mapp, "filer")):
            for namn in filer:
                if not _SHA256_RE.fullmatch(namn):
                    raise OSError(f"ogiltigt filnamn i exporten: {namn}")
                src = os.path.join(rot, namn)
                dst = os.path.join(store_mal, namn[:2], namn)
                if not os.path.exists(dst):
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copyfile(src, dst)
                    # Kontrollera
                    if _sha256_fil(dst) != namn:
                        raise OSError(f"fil stämmer inte vid import: {namn}")
                    os.chmod(dst, 0o444)

        # Tabeller som modulerna skapar först när de används finns inte i schemat: skapa dem, annars går en
        # export med till exempel planen eller kalendariet inte att läsa in (fel hittat 2026-10-19).
        from . import ihp, kalendarium, lagkallor, soklista, styrdokument
        for modul in (ihp, kalendarium, lagkallor, soklista, styrdokument):
            modul.forbered(conn)

        # Importera varje tabell
        for t in info["tabeller"]:
            if t in HOPPA_OVER:
                continue
            kolumner = info["tabeller"][t]
            # Namnen kommer från exportens export.json och sätts in i SQL: bara tabeller som finns i schemat.
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (t,)).fetchone():
                raise OSError(f"okänd tabell i exporten: {t}")

            # Kontrollera att kolumnerna finns i det nya schemat
            info_rows = conn.execute(f"PRAGMA table_info({t})").fetchall()
            info_cols = {r[1] for r in info_rows}
            saknas = [k for k in kolumner if k not in info_cols]
            if saknas:
                raise OSError(f"tabellen {t} saknar kolumnerna: {', '.join(saknas)}")

            # Ta bort seed-raderna i process, tagg, installning
            if t in ("process", "tagg", "installning"):
                conn.execute(f"DELETE FROM {t}")

            # Läs rader och inserta
            rows_path = os.path.join(mapp, "tabeller", f"{t}.json")
            if os.path.exists(rows_path):
                with open(rows_path, encoding="utf-8") as f:
                    rader = json.load(f)
                for rad in rader:
                    plats = ", ".join(["?"] * len(kolumner))
                    conn.execute(
                        f"INSERT INTO {t} ({', '.join(kolumner)}) VALUES ({plats})",
                        [rad[k] for k in kolumner]
                    )

        # Bygg om FTS-indexet
        conn.execute("DELETE FROM fts_handling")
        gammal_store = os.environ.get("DIARIUM_STORE")
        os.environ["DIARIUM_STORE"] = store_mal
        try:
            for h in conn.execute("SELECT id, beskrivning FROM handling WHERE gallrad_at IS NULL").fetchall():
                conn.execute(
                    "INSERT INTO fts_handling(rowid, beskrivning, extraherad_text) VALUES (?, ?, ?)",
                    (h["id"], h["beskrivning"] or "", handling_text(conn, h["id"]))
                )
        finally:
            if gammal_store is not None:
                os.environ["DIARIUM_STORE"] = gammal_store
            else:
                os.environ.pop("DIARIUM_STORE", None)

        # Kontrollera loggkedjan
        ok, brott = verifiera_kedja(conn)
        if not ok:
            conn.close()
            raise OSError("Loggkedjan i exporten är bruten: " + "; ".join(brott[:5]))

        # Logga importen i den nya databasen
        with conn:
            logg(conn, "SYSTEM", "IMPORT", "export", None,
                 kanal="import",
                 efter=json.dumps({"kalla": os.path.basename(kalla), "antal": antal},
                                   ensure_ascii=False))
        conn.commit()
    except Exception:
        conn.close()
        if os.path.exists(tmp_db):
            os.remove(tmp_db)
        raise

    # Stäng och flytta databasen på plats
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("PRAGMA journal_mode=DELETE")
    conn.close()

    # Ta bort -wal och -shm filer som kan ha återkommit
    for suffix in ("-wal", "-shm"):
        p = tmp_db + suffix
        if os.path.exists(p):
            os.remove(p)

    # Skapa mål-mappen. En gammal databas kan ha kvar -wal/-shm; de hör inte till den nya filen
    # och skulle annars kunna läsas in i den. Stoppa servern innan en databas skrivs över.
    os.makedirs(os.path.dirname(os.path.abspath(db_mal)) or ".", exist_ok=True)
    for suffix in ("-wal", "-shm"):
        if os.path.exists(db_mal + suffix):
            os.remove(db_mal + suffix)
    os.replace(tmp_db, db_mal)

    return {"ok": True, "db": db_mal, "filer": store_mal, "antal": antal, "skapad": info.get("skapad"),
            "signatur": "inte kontrollerad" if godta_osignerad else "ok"}


def main_export(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    p = argparse.ArgumentParser(prog="diarium-export", description="Exportera diariet i öppna format.")
    p.add_argument("mal", nargs="?", help="mapp där exporten ska sparas")
    p.add_argument("--db", default=os.environ.get("DIARIUM_DB", "data/diarium.db"), help="sökväg till databasen")
    p.add_argument("--filer", default=os.environ.get("DIARIUM_STORE", "data/objects"), help="sökväg till filförrådet")
    p.add_argument("--krypterad", action="store_true", help="kryptera exporten med gpg")
    p.add_argument("--kontrollera", metavar="MAPP", help="kontrollera en export istället för att göra en")
    a = p.parse_args(argv)

    if a.kontrollera:
        res = kontrollera_export(a.kontrollera)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1

    if not a.mal:
        p.print_help()
        return 2

    mottagare = None
    if a.krypterad and os.path.exists(a.db):
        # Samma nyckel som sidan Säkerhetskopia (miljövariabeln gäller bara när sidan inte har någon)
        try:
            from . import backup
            c = db_connect(a.db)
            mottagare = backup.varde(c, "backup_mottagare") or None
            c.close()
        except Exception:
            mottagare = None
    try:
        mapp = exportera(a.db, a.filer, a.mal, a.krypterad, mottagare=mottagare)
    except OSError as e:
        print(str(e), file=sys.stderr)
        return 1

    print(mapp)
    return 0


def main_import(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    p = argparse.ArgumentParser(prog="diarium-import", description="Importera en diarium-export.")
    p.add_argument("kalla", help="export-mapp eller krypterad blob")
    p.add_argument("--db", required=True, help="sökväg till ny databas")
    p.add_argument("--filer", required=True, help="sökväg till nytt filförråd")
    p.add_argument("--skriv-over", action="store_true", dest="skriv_over", help="ersätt en databas som finns")
    p.add_argument("--godta-osignerad", action="store_true", dest="godta_osignerad",
                   help="läs in utan att kontrollera signaturen (en export från före signaturen, eller när den "
                        "gamla serverns publika nyckel är förlorad)")
    a = p.parse_args(argv)

    try:
        res = importera(a.kalla, a.db, a.filer, a.skriv_over, godta_osignerad=a.godta_osignerad)
    except OSError as e:
        print(str(e), file=sys.stderr)
        return 1

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0
