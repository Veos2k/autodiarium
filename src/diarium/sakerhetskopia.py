"""Säkerhetskopia av diariet: en hel kopia av databasen och alla filer, med kontroll,
kryptering för lagring utanför huset och återläsning.

    # varje natt: kopia till en annan disk i huset, krypterad blob till molnet, och rensning
    DIARIUM_DB=... DIARIUM_STORE=... diarium-sakerhetskopia /mapp/för/kopior --blob --ladda-upp --rensa

    diarium-sakerhetskopia --kontrollera /mapp/för/kopior/diarium-2027-03-01T020000
    diarium-sakerhetskopia --aterlas <kopia eller blob> --db /ny/diarium.db --filer /ny/objects

Databasen kopieras med SQLite:s backup-funktion. Det ger en hel kopia även när systemet är igång
(att kopiera filen direkt kan ge en trasig kopia). Filerna är skrivskyddade och heter efter sin
kontrollsumma, så de kopieras bara en gång och kan kontrolleras efteråt.

Kopian i huset är okrypterad och ska ligga på en disk som bara systemadminen når.
Blobben är krypterad med gpg (AES-256) och är gjord för att läggas hos en molntjänst.
Använd helst en mottagarnyckel (DIARIUM_BACKUP_MOTTAGARE): då finns bara den publika nyckeln
på servern, och den som tar sig in på servern kan inte läsa gamla kopior.

Inställningar (miljövariabler):
    DIARIUM_BACKUP_MOTTAGARE  gpg-nyckel att kryptera till, till exempel 0xA1B2C3D4 eller backup@skolan.se
    DIARIUM_BACKUP_LOSENFIL   fil med lösenord, används om det inte finns någon mottagarnyckel
    DIARIUM_BACKUP_FJARR      mål för rclone, till exempel gdrive-krypterad:diarium
    DIARIUM_BACKUP_DAGAR      hur länge kopior sparas, standard 90 (så att gallring får effekt)
"""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timedelta, timezone

from . import signatur

_d = os.environ.get("DIARIUM_BACKUP_DAGAR", "90").strip()
DAGAR = int(_d) if _d.isdecimal() else 90  # ett felskrivet värde fick hela modulen att krascha


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


KOMMANDO_TIMEOUT = 600  # sekunder för gpg/rclone så ett hängande program inte låser jobbet
# Att skicka en stor kopia till molnet kan ta timmar på en långsam lina; då är 10 minuter för kort (seniorn 2026-11-20).
MOLN_TIMEOUT = 6 * 3600


def _kor(argv, timeout=KOMMANDO_TIMEOUT, **kw):
    """Kör ett program och ge ett begripligt fel om det saknas, tar för lång tid eller misslyckas."""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, **kw)
    except FileNotFoundError:
        raise OSError(f"Programmet {argv[0]} finns inte på servern. Installera det först.")
    except subprocess.TimeoutExpired:
        raise OSError(f"{argv[0]} svarade inte inom {timeout} sekunder.")
    if r.returncode != 0:
        raise OSError(f"{argv[0]} misslyckades: {(r.stderr or r.stdout).strip()[:500]}")
    return r


def _parse_efter(rad):
    """Läs ut efter-fältet från en loggrad."""
    try:
        return json.loads(rad[1]) if rad[1] else {}
    except (TypeError, ValueError):
        return {}


def kontrollera(mapp):
    """Kontrollera en kopia: databasen är hel, loggkedjan är obruten och varje fil finns med rätt innehåll."""
    from .db import verifiera_kedja
    fel = []
    db = os.path.join(mapp, "diarium.db")
    if not os.path.exists(db):
        return {"ok": False, "fel": ["diarium.db saknas"]}
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    hel = c.execute("PRAGMA integrity_check").fetchone()[0]
    if hel != "ok":
        fel.append(f"databasen är skadad: {hel}")
    kedja_ok, brott = verifiera_kedja(c)
    if not kedja_ok:
        fel.append(f"loggkedjan är bruten vid rad {brott}")
    # Filer som bara hör till gallrade handlingar är borttagna ur förrådet, så de ska inte finnas i kopian.
    filer = [r[0] for r in c.execute(
        "SELECT DISTINCT f.sha256 FROM fil f LEFT JOIN handling h ON h.id = f.handling_id "
        "WHERE h.id IS NULL OR h.gallrad_at IS NULL")]
    c.close()
    for sha in filer:
        p = os.path.join(mapp, "filer", sha[:2], sha)
        if not os.path.exists(p):
            fel.append(f"fil saknas: {sha}")
        elif _sha(p) != sha:
            fel.append(f"fil har ändrats: {sha}")
    return {"ok": not fel, "antal_filer": len(filer), "fel": fel[:50], "antal_fel": len(fel)}


def _logga_atgard(db_path, atgard, kanal, uppgifter):
    """Skriv en rad i diariets logg. Går det inte ska kopian ändå bli av."""
    try:
        from .db import logg
        c = sqlite3.connect(db_path)
        c.row_factory = sqlite3.Row
        with c:
            logg(c, "SYSTEM", atgard, "backup", None, kanal=kanal,
                 efter=json.dumps(uppgifter, ensure_ascii=False))
        c.close()
    except Exception as e:  # loggen får inte stoppa säkerhetskopian
        print(f"varning: kunde inte logga {kanal}: {e}", file=sys.stderr)


def _logga(db_path, vad, uppgifter):
    """Skriv en rad i diariets logg. Går det inte ska kopian ändå bli av."""
    _logga_atgard(db_path, "EXPORT", vad, uppgifter)


def _nu():
    return datetime.now(timezone.utc)


def ta_kopia(db_path, store, mal):
    """Gör en ny kopia i en ny undermapp till `mal`. Returnerar (mapp, resultat av kontrollen)."""
    # Namnet har sekunder. Två kopior samma sekund får vänta på nästa sekund i stället för att krocka.
    while True:
        tid = _nu().strftime("%Y-%m-%dT%H%M%S")
        mapp = os.path.join(mal, f"diarium-{tid}")
        if not os.path.exists(mapp):
            break
        time.sleep(0.2)
    os.makedirs(os.path.join(mapp, "filer"))
    kalla = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    kopia = sqlite3.connect(os.path.join(mapp, "diarium.db"))
    with kopia:
        kalla.backup(kopia)
    shas = [r[0] for r in kopia.execute("SELECT DISTINCT sha256 FROM fil")]
    kalla.close()
    # En fil utan -wal och -shm: de ändras när kopian öppnas och skulle bryta signaturen, och återläsningen tar bara
    # med diarium.db.
    kopia.execute("PRAGMA journal_mode=DELETE")
    kopia.close()
    # Filerna ändras aldrig. En tidigare kopia i samma mål återanvänds med hårda länkar när det går.
    tidigare = sorted(d for d in os.listdir(mal) if d.startswith("diarium-") and d != os.path.basename(mapp))
    for sha in shas:
        ut = os.path.join(mapp, "filer", sha[:2], sha)
        os.makedirs(os.path.dirname(ut), exist_ok=True)
        gammal = os.path.join(mal, tidigare[-1], "filer", sha[:2], sha) if tidigare else None
        if gammal and os.path.exists(gammal):
            try:
                os.link(gammal, ut)
                continue
            except OSError:
                pass
        src = os.path.join(store, sha[:2], sha)
        if os.path.exists(src):
            shutil.copy2(src, ut)
    res = kontrollera(mapp)
    with open(os.path.join(mapp, "KONTROLL.json"), "w", encoding="utf-8") as f:
        json.dump({"tid": tid, **res}, f, ensure_ascii=False, indent=2)
    signatur.signera(mapp, db_path)
    _logga(db_path, "sakerhetskopia", {"kopia": os.path.basename(mapp), "antal_filer": res["antal_filer"],
                                       "ok": res["ok"]})
    return mapp, res


def krypterar_med(mottagare=None):
    """Hur blobben krypteras: mottagarnyckel, lösenord, eller ingenting (då görs ingen blob)."""
    if mottagare:
        return "MOTTAGARE"
    if os.environ.get("DIARIUM_BACKUP_MOTTAGARE"):
        return "MOTTAGARE"
    if os.environ.get("DIARIUM_BACKUP_LOSENFIL"):
        return "LOSENORD"
    return None


def kryptera(kalla, ut, mottagare=None):
    """Kryptera en fil med gpg (AES-256). Returnerar sökvägen till den krypterade filen."""
    satt = krypterar_med(mottagare)
    if satt == "MOTTAGARE":
        mott = mottagare or os.environ["DIARIUM_BACKUP_MOTTAGARE"]
        if mott.startswith("-"):
            raise OSError("Ogiltig mottagarnyckel.")
        _kor(["gpg", "--batch", "--yes", "--trust-model", "always", "--cipher-algo", "AES256",
              "--recipient", mott,
              "--output", ut, "--encrypt", "--", kalla])
    elif satt == "LOSENORD":
        losen = os.environ["DIARIUM_BACKUP_LOSENFIL"]
        if not os.path.exists(losen):
            raise OSError(f"Lösenordsfilen {losen} finns inte.")
        if os.stat(losen).st_mode & 0o077:
            raise OSError(f"Lösenordsfilen {losen} får bara läsas av sin ägare. Kör: chmod 600 {losen}")
        _kor(["gpg", "--batch", "--yes", "--symmetric", "--cipher-algo", "AES256",
              "--s2k-mode", "3", "--s2k-count", "65011712", "--s2k-digest-algo", "SHA512",
              "--passphrase-file", losen, "--output", ut, kalla])
    else:
        raise OSError("Ingen nyckel. Sätt DIARIUM_BACKUP_MOTTAGARE eller DIARIUM_BACKUP_LOSENFIL.")
    os.chmod(ut, 0o600)
    return ut


def dekryptera(kalla, ut):
    """Läs upp en krypterad blob. Kräver den hemliga nyckeln eller lösenordet."""
    argv = ["gpg", "--batch", "--yes", "--output", ut]
    losen = os.environ.get("DIARIUM_BACKUP_LOSENFIL")
    if losen and os.path.exists(losen):
        argv += ["--passphrase-file", losen]
    _kor(argv + ["--decrypt", kalla])
    return ut


def gor_blob(mapp, ut=None, mottagare=None):
    """Packa ihop en kopia till en enda krypterad fil, gjord för lagring utanför huset."""
    ut = ut or mapp + ".tar.gz.gpg"
    with tempfile.TemporaryDirectory() as tmp:
        tar = os.path.join(tmp, "kopia.tar.gz")
        with tarfile.open(tar, "w:gz") as t:
            t.add(mapp, arcname=os.path.basename(mapp))
        kryptera(tar, ut, mottagare)
    return ut


def ladda_upp(fil, fjarr=None):
    """Kopiera blobben till molnet med rclone. Bara krypterade filer skickas."""
    fjarr = fjarr or os.environ.get("DIARIUM_BACKUP_FJARR")
    if not fjarr:
        raise OSError("Inget mål. Sätt DIARIUM_BACKUP_FJARR, till exempel gdrive:diarium.")
    if not fil.endswith(".gpg"):
        raise OSError("Bara krypterade filer (.gpg) får lämna huset.")
    _kor(["rclone", "copy", "--no-traverse", "--", fil, fjarr], timeout=MOLN_TIMEOUT)
    return fjarr


def rensa(mal, dagar=None, fjarr=None):
    """Ta bort kopior som är äldre än `dagar`, i huset och i molnet.
    Det behövs för att gallring och radering ska få effekt även i kopiorna."""
    dagar = DAGAR if dagar is None else dagar
    # Samma gränser som sidan Säkerhetskopia: 0 dagar tog bort alla kopior (slutgranskningen 2026-10-17).
    dagar = min(max(int(dagar), 7), 3650)
    gransen = datetime.now(timezone.utc) - timedelta(days=dagar)
    bort = []
    for namn in sorted(os.listdir(mal)):
        if not namn.startswith("diarium-"):
            continue
        stam = namn.split(".")[0]
        try:
            nar = datetime.strptime(stam[len("diarium-"):], "%Y-%m-%dT%H%M%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if nar >= gransen:
            continue
        p = os.path.join(mal, namn)
        shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
        bort.append(namn)
    fjarr = fjarr or os.environ.get("DIARIUM_BACKUP_FJARR")
    if fjarr:
        # Google Drive lägger annars filerna i papperskorgen, och de finns kvar cirka 30 dagar till.
        # Andra lagringstjänster bryr sig inte om flaggan.
        _kor(["rclone", "delete", "--drive-use-trash=false", "--min-age", f"{dagar}d", "--", fjarr], timeout=MOLN_TIMEOUT)
    return bort


def senaste_kopia(mal):
    """Den senaste kopian i `mal`, mapp eller blob. Mapp föredras framför blob vid samma tid."""
    if not os.path.exists(mal):
        return None
    kandidater = []
    for namn in os.listdir(mal):
        if not namn.startswith("diarium-"):
            continue
        stam = namn.split(".")[0]
        tid_str = stam[len("diarium-"):]
        try:
            tid = datetime.strptime(tid_str, "%Y-%m-%dT%H%M%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        kandidater.append((tid, namn))
    if not kandidater:
        return None
    # Servern har oftast bara den publika nyckeln och kan inte läsa en krypterad blob.
    # Därför gäller den nyaste mappen. En blob tas bara om det inte finns någon mapp alls.
    mappar = [(tid, namn) for tid, namn in kandidater if os.path.isdir(os.path.join(mal, namn))]
    val = max(mappar or kandidater)
    return os.path.join(mal, val[1])


def provlas(kalla, db_path):
    """Kontrollera en kopia eller blob: läs den tillbaka till en temporär plats och verifiera."""
    from .db import verifiera_kedja
    from .store import Store
    uppgifter = {"kalla": os.path.basename(kalla.rstrip("/")), "ok": False, "kedja_ok": False,
                 "antal_handlingar": 0, "antal_filer": 0, "fel": [], "manuell": False}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            aterlas(kalla, os.path.join(tmp, "diarium.db"), os.path.join(tmp, "objects"),
                    nyckel_db=db_path)
            conn = sqlite3.connect(os.path.join(tmp, "diarium.db"))
            conn.row_factory = sqlite3.Row
            kedja_ok, brott = verifiera_kedja(conn)
            uppgifter["kedja_ok"] = kedja_ok
            uppgifter["antal_handlingar"] = conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
            # Räkna filer som finns i kopian och läses tillbaka med rätt sha256
            shas = [r[0] for r in conn.execute("SELECT DISTINCT sha256 FROM fil")]
            # Gallrade handlingars filer är borttagna ur förrådet, så de saknas med rätta i kopian.
            gallrade = {r[0] for r in conn.execute("SELECT id FROM handling WHERE gallrad_at IS NOT NULL")}
            store = Store(os.path.join(tmp, "objects"))
            antal_filer = 0
            for sha in shas:
                # Skippa filer som bara hör till gallrade handlingar
                rows = conn.execute("SELECT handling_id FROM fil WHERE sha256 = ?", (sha,)).fetchall()
                if rows and all(r[0] in gallrade for r in rows):
                    continue
                p = os.path.join(tmp, "objects", sha[:2], sha)
                if not os.path.exists(p):
                    uppgifter["fel"].append(f"fil saknas: {sha}")
                    continue
                try:
                    store.read(sha)
                    antal_filer += 1
                except ValueError:
                    uppgifter["fel"].append(f"fil har ändrats: {sha}")
            uppgifter["antal_filer"] = antal_filer
            uppgifter["ok"] = not uppgifter["fel"] and kedja_ok
            conn.close()
    except (OSError, ValueError) as e:
        uppgifter["fel"].append(str(e))
    uppgifter["fel"] = uppgifter["fel"][:5]
    _logga_atgard(db_path, "KONTROLL", "provlasning", uppgifter)
    return {"ok": uppgifter["ok"], "kedja_ok": uppgifter["kedja_ok"],
            "antal_handlingar": uppgifter["antal_handlingar"],
            "antal_filer": uppgifter["antal_filer"],
            "fel": uppgifter["fel"], "kalla": os.path.basename(kalla.rstrip("/"))}


def status(conn, nu=None):
    """Status för inställningssidan: senaste kopian, uppladdning, provläsning och varningar."""
    nu = nu or datetime.now(timezone.utc)
    kopia = None
    uppladdning = None
    provlasning = None
    varningar = []

    # Senaste kopian
    rad = conn.execute("SELECT ts, efter FROM audit_logg WHERE kanal = 'sakerhetskopia' ORDER BY id DESC LIMIT 1").fetchone()
    if rad:
        efter = _parse_efter(rad)
        # Efter en återställning skrivs raden om, med den ursprungliga tiden i ursprunglig_ts.
        kopia = {"ts": efter.get("ursprunglig_ts") or rad[0], "ok": efter.get("ok", False), "antal_filer": efter.get("antal_filer")}
    else:
        varningar.append("Ingen säkerhetskopia har tagits.")

    # Senaste uppladdningen
    rad = conn.execute("SELECT ts, efter FROM audit_logg WHERE kanal = 'uppladdning' ORDER BY id DESC LIMIT 1").fetchone()
    if rad:
        efter = _parse_efter(rad)
        uppladdning = {"ts": efter.get("ursprunglig_ts") or rad[0], "fjarr": efter.get("fjarr")}

    # Senaste provläsningen
    rad = conn.execute("SELECT ts, efter FROM audit_logg WHERE kanal = 'provlasning' ORDER BY id DESC LIMIT 1").fetchone()
    if rad:
        efter = _parse_efter(rad)
        provlasning = {"ts": efter.get("ursprunglig_ts") or rad[0], "ok": efter.get("ok"), "manuell": efter.get("manuell"),
                        "kalla": efter.get("kalla"), "notering": efter.get("notering")}
    else:
        varningar.append("Ingen provläsning är gjord.")

    # Varningar
    if kopia:
        try:
            ts = datetime.strptime(kopia["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            if (nu - ts).total_seconds() > 36 * 3600:
                varningar.append("Den senaste säkerhetskopian är äldre än ett dygn.")
            if not kopia["ok"]:
                varningar.append("Den senaste säkerhetskopian är inte hel.")
        except (ValueError, TypeError):
            pass
    else:
        pass  # "Ingen kopia" varningen är redan lagd till

    if provlasning:
        try:
            ts = datetime.strptime(provlasning["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            if (nu - ts).total_seconds() > 183 * 24 * 3600:
                varningar.append("Det är mer än ett halvår sedan den senaste provläsningen.")
            if provlasning["ok"] is False:
                varningar.append("Den senaste provläsningen misslyckades.")
        except (ValueError, TypeError):
            pass
    else:
        pass  # "Ingen provläsning" varningen är redan lagd till

    # Finns kopia men ingen uppladdning?
    if kopia and uppladdning is None:
        varningar.append("Ingen uppladdning är gjord.")

    return {"kopia": kopia, "uppladdning": uppladdning, "provlasning": provlasning,
            "varningar": varningar}


def stang_gammal_atkomst(conn):
    """Kopians inloggningar, betrodda webbläsare, engångslänkar och hämtlänkar gäller inte efter en återläsning: de kan ha
    avslutats eller återkallats efter att kopian togs (SK2)."""
    with conn:
        for tabell in ("session", "betrodd_webblasare", "aktivering", "inlogg_steg2", "porten_rad", "porten"):
            conn.execute(f"DELETE FROM {tabell}")
        conn.execute("UPDATE utlamning_lank SET aterkallad_at = ? WHERE aterkallad_at IS NULL", (_nu().isoformat(),))


def _satt_lage(conn, lage):
    """Kontona och de skyddade personuppgifterna som de var enligt journalen (service.journal_lage). En beslutsrätt tas
    bort men ges aldrig: delegationsbeslutet kan saknas i kopian."""
    konton = {k["id"]: k for k in lage["konton"]}
    with conn:
        for (i,) in conn.execute("SELECT id FROM anvandare").fetchall():
            k = konton.get(i)
            if k is None:  # kontot togs bort efter kopian
                conn.execute("UPDATE anvandare SET aktiv = 0, far_besluta = 0, epost = NULL, aterhall_epost = NULL, "
                             "losen_hash = NULL, token_hash = NULL WHERE id = ?", (i,))
                continue
            conn.execute("UPDATE anvandare SET aktiv = ?, roll = ?, far_besluta = MIN(far_besluta, ?) WHERE id = ?",
                         (k["aktiv"], k["roll"], k["far_besluta"], i))
            conn.execute("DELETE FROM anvandare_roll WHERE anvandare_id = ?", (i,))
            conn.executemany("INSERT INTO anvandare_roll (anvandare_id, roll) VALUES (?, ?)",
                             [(i, r) for r in k["roller"] if r != k["roll"]])
        conn.execute("UPDATE person SET skydd = id IN (SELECT value FROM json_each(?))", (json.dumps(lage["skydd"]),))


def aterspela_journal(db_mal, store_mal, kop_tid, journal=None):
    """Gör om gallringar och makuleringar i gallringsjournalen som skett efter kop_tid ("%Y-%m-%dT%H%M%S"), och sätt
    kontona och de skyddade personuppgifterna som de var senast.
    Returnerar (gallrade handlingar, varning eller None). Används för både kopior och exporter."""
    kop_dt = datetime.strptime(kop_tid, "%Y-%m-%dT%H%M%S")
    from . import service
    from .db import connect as db_connect
    from .store import Store
    gallrings_journal = journal if journal is not None else service.gallringsjournal_sokvag()
    gallrat_igen = []
    varning = None
    lage = None
    conn = db_connect(db_mal)
    try:
        stang_gammal_atkomst(conn)
    finally:
        conn.close()
    if not os.path.exists(gallrings_journal):
        gallrat_igen = []
        varning = f"Ingen gallringsjournal hittades ({gallrings_journal}). Kontrollera att inget har gallrats sedan kopian togs."
    else:
        trasiga = 0
        conn = db_connect(db_mal)
        try:
            eget_id = service.diarium_id(conn)
            with open(gallrings_journal, encoding="utf-8") as f:
                for rad in f:
                    rad = rad.strip()
                    if not rad:
                        continue
                    try:
                        entry = json.loads(rad)
                    except json.JSONDecodeError:
                        trasiga += 1
                        continue
                    ts = entry.get("ts")
                    if not ts or entry.get("diarium", eget_id) != eget_id:
                        continue
                    entry_dt = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")
                    # Samma sekund som kopian räknas som efter: att gallra igen skadar inte.
                    if entry_dt < kop_dt:
                        continue
                    lage = entry.get("lage") or lage
                    for vad, vilka in (entry.get("personer") or {}).items():
                        from .skolregister_gallring import ta_bort
                        with conn:
                            ta_bort(conn, vilka, vad == "allt", f"gallring igen efter återläsning (journal {ts})", ("SYSTEM", None))
                    # Hitta handlingar som finns i dbn och inte är gallrade
                    ids = []
                    for hid in entry.get("handling_ids", []):
                        h = conn.execute("SELECT gallrad_at FROM handling WHERE id = ?", (hid,)).fetchone()
                        if h is not None and h["gallrad_at"] is None:
                            ids.append(hid)
                    if not ids:
                        continue
                    service._verkstall_gallring(conn, ids,
                        f"{'makulering' if entry.get('makulering') else 'gallring'} igen efter återläsning "
                        f"(journal {ts}, beslut {entry.get('beslut_id')})",
                        ("SYSTEM", None), Store(store_mal))
                    if entry.get("makulering"):
                        with conn:
                            for hid in ids:
                                conn.execute("UPDATE handling SET makulerad_at = ?, makulerad_orsak = ? WHERE id = ?",
                                             (ts, json.dumps(entry["makulering"], ensure_ascii=False), hid))
                    else:
                        from .gallring import gallra_arbetstext
                        with conn:
                            gallra_arbetstext(conn, ids, f"gallring igen efter återläsning (journal {ts})", ("SYSTEM", None))
                    gallrat_igen.extend(ids)
            if lage:
                _satt_lage(conn, lage)
                if not conn.execute("SELECT 1 FROM anvandare a WHERE a.aktiv = 1 AND (a.roll = 'SYSADMIN' OR EXISTS (SELECT 1 "
                                    "FROM anvandare_roll r WHERE r.anvandare_id = a.id AND r.roll = 'SYSADMIN'))").fetchone():
                    varning = "Ingen aktiv systemadmin finns i kopian. Aktivera ett konto med diarium-konto."
        finally:
            conn.close()
        gallrat_igen = sorted(gallrat_igen)
        if trasiga:
            varning = " ".join(filter(None, (varning, f"{trasiga} trasig(e) rad(er) i gallringsjournalen.")))
    return gallrat_igen, varning


def aterlas(kalla, db_mal, store_mal, skriv_over=False, journal=None, nyckel_db=None, godta_osignerad=False):
    """Läs tillbaka en kopia eller en blob till en databas och ett filförråd.
    Kontrollerar alltid kopian först, också signaturen mot nycklarna bredvid nyckel_db (standard db_mal): serverns egen
    och de i betrodda-nycklar.
    Skriver inte över något som finns, om du inte säger till.
    Gör om gallringar som skett efter att kopian togs (gallringsjournalen)."""
    if os.path.exists(db_mal) and not skriv_over:
        raise OSError(f"{db_mal} finns redan. Lägg till --skriv-over om den ska ersättas.")
    kop_tid = None
    with tempfile.TemporaryDirectory() as tmp:
        mapp = kalla
        if os.path.isfile(kalla):
            tar = os.path.join(tmp, "kopia.tar.gz")
            if kalla.endswith(".gpg"):
                dekryptera(kalla, tar)
            else:
                shutil.copy2(kalla, tar)
            with tarfile.open(tar) as t:
                t.extractall(os.path.join(tmp, "ut"), filter="data")  # filter=data: inga sökvägar ut ur mappen
            inne = [d for d in sorted(os.listdir(os.path.join(tmp, "ut"))) if d.startswith("diarium-")]
            if not inne:
                raise OSError("Blobben innehåller ingen kopia.")
            mapp = os.path.join(tmp, "ut", inne[0])
        res = kontrollera(mapp)
        if not res["ok"]:
            raise OSError("Kopian är inte hel, den läses inte tillbaka: " + "; ".join(res["fel"][:5]))
        if not godta_osignerad:
            signatur.kontrollera(mapp, nyckel_db or db_mal)
        # Läs koptid från KONTROLL.json, annars från mappnamnet
        kont = os.path.join(mapp, "KONTROLL.json")
        if os.path.exists(kont):
            with open(kont, encoding="utf-8") as f:
                kop_tid = json.load(f).get("tid")
        if kop_tid is None:
            kop_tid = os.path.basename(mapp)[len("diarium-"):]
        os.makedirs(os.path.dirname(os.path.abspath(db_mal)) or ".", exist_ok=True)
        os.makedirs(store_mal, exist_ok=True)
        shutil.copy2(os.path.join(mapp, "diarium.db"), db_mal)
        for rot, _, filer in os.walk(os.path.join(mapp, "filer")):
            for namn in filer:
                ut = os.path.join(store_mal, namn[:2], namn)
                os.makedirs(os.path.dirname(ut), exist_ok=True)
                if not os.path.exists(ut):
                    shutil.copy2(os.path.join(rot, namn), ut)
    # Gör om gallringar som skett efter koptiden
    gallrat_igen, varning = aterspela_journal(db_mal, store_mal, kop_tid, journal)
    _logga(db_mal, "aterlasning", {"kalla": os.path.basename(kalla), "antal_filer": res["antal_filer"],
                                  "gallrat_igen": gallrat_igen})
    return {"db": db_mal, "filer": store_mal, "gallrat_igen": gallrat_igen, "varning": varning, **res,
            "signatur": "inte kontrollerad" if godta_osignerad else "ok"}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    p = argparse.ArgumentParser(prog="diarium-sakerhetskopia", description="Säkerhetskopia, blob och återläsning.")
    p.add_argument("mal", nargs="?", help="mapp för kopior")
    p.add_argument("--kontrollera", metavar="KOPIA", help="kontrollera en kopia som redan finns")
    p.add_argument("--blob", action="store_true", help="packa ihop kopian till en krypterad fil")
    p.add_argument("--ladda-upp", action="store_true", dest="ladda_upp", help="skicka blobben med rclone")
    p.add_argument("--rensa", action="store_true", help="ta bort kopior som är äldre än --dagar")
    p.add_argument("--dagar", type=int, default=None,
                   help=f"hur länge kopior sparas (standard: inställningen på sidan Säkerhetskopia, annars {DAGAR})")
    p.add_argument("--provlas", metavar="KALLA", help="kontrollera en kopia (läs tillbaka och verifiera)")
    p.add_argument("--provlas-senaste", metavar="MAL", help="kontrollera den senaste kopian i en mapp")
    p.add_argument("--aterlas", metavar="KALLA", help="läs tillbaka en kopia eller en blob")
    p.add_argument("--db", help="databas att läsa tillbaka till")
    p.add_argument("--filer", help="filförråd att läsa tillbaka till")
    p.add_argument("--skriv-over", action="store_true", dest="skriv_over", help="ersätt en databas som finns")
    p.add_argument("--godta-osignerad", action="store_true", dest="godta_osignerad",
                   help="läs tillbaka utan att kontrollera signaturen (en kopia från före signaturen, eller när den "
                        "gamla serverns publika nyckel är förlorad)")
    p.add_argument("--journal", help="sökväg till gallringsjournalen (standard bredvid databasen)")
    p.add_argument("--publik-nyckel", action="store_true", dest="publik_nyckel",
                   help="skriv ut serverns publika nyckel för signaturen (spara den, den behövs på en ny server)")
    p.add_argument("--schema", action="store_true", help="kör det som schemat säger (säkerhetskopian och lagwikins kontroll, enligt inställningarna i diariet)")
    a = p.parse_args(argv)

    if a.schema:
        db = os.environ.get("DIARIUM_DB", "data/diarium.db")
        store = os.environ.get("DIARIUM_STORE", "data/objects")
        from . import backup, lagkallor
        startade = backup.schema_tick(db, store, vanta=True)
        # Lagwikins kontroll mot lagtexten hör till samma schema (webbservern kör båda när DIARIUM_SCHEMA inte är 0)
        lagkallor.schema_tick(db, vanta=True)
        from . import diariemapp  # diariemappen på filservern (03-spec §7.3)
        diariemapp.schema_tick(db, store, vanta=True)
        print(json.dumps({"startade": startade}, ensure_ascii=False))
        return 0

    if a.publik_nyckel:
        # Skapas här om den saknas, så att skolan kan spara nyckeln redan när servern sätts upp.
        print(signatur.publik_nyckel(os.environ.get("DIARIUM_DB", "data/diarium.db"), skapa=True))
        return 0

    if a.provlas:
        db = os.environ.get("DIARIUM_DB", "data/diarium.db")
        res = provlas(a.provlas, db)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1

    if a.provlas_senaste:
        db = os.environ.get("DIARIUM_DB", "data/diarium.db")
        kopia = senaste_kopia(a.provlas_senaste)
        if kopia is None:
            print("Ingen kopia i MAL", file=sys.stderr)
            return 1
        res = provlas(kopia, db)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1

    if a.kontrollera:
        res = kontrollera(a.kontrollera)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1

    if a.aterlas:
        if not a.db or not a.filer:
            print("Säg vart: --db /sökväg/diarium.db --filer /sökväg/objects", file=sys.stderr)
            return 2
        try:
            res = aterlas(a.aterlas, a.db, a.filer, a.skriv_over, journal=a.journal, godta_osignerad=a.godta_osignerad)
        except OSError as e:
            print(str(e), file=sys.stderr)
            return 1
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    db = os.environ.get("DIARIUM_DB", "data/diarium.db")
    store = os.environ.get("DIARIUM_STORE", "data/objects")
    # Samma inställningar som sidan Säkerhetskopia (miljövariablerna gäller bara när sidan inte har något värde)
    mottagare = fjarr = None
    if os.path.exists(db):
        try:
            from .db import connect
            from . import backup
            conn = connect(db)
            a.mal = a.mal or backup.varde(conn, "backup_mapp") or None
            mottagare = backup.varde(conn, "backup_mottagare") or None
            fjarr = backup.varde(conn, "backup_fjarr") or None
            if a.dagar is None and str(backup.varde(conn, "backup_dagar")).isdecimal():
                a.dagar = int(backup.varde(conn, "backup_dagar"))
            conn.close()
        except Exception:
            pass
    if a.dagar is None:
        a.dagar = DAGAR
    if not a.mal or not os.path.exists(db):
        p.print_help()
        return 2
    os.makedirs(a.mal, exist_ok=True)
    mapp, res = ta_kopia(db, store, a.mal)
    svar = {"kopia": mapp, **res}
    try:
        if a.blob or a.ladda_upp:
            svar["blob"] = gor_blob(mapp, mottagare=mottagare)
        if a.ladda_upp:
            svar["skickad_till"] = ladda_upp(svar["blob"], fjarr)
            _logga_atgard(db, "EXPORT", "uppladdning", {"blob": os.path.basename(svar["blob"]), "fjarr": svar["skickad_till"]})
        if a.rensa:
            borttagna = rensa(a.mal, a.dagar, fjarr)
            svar["borttagna"] = borttagna
            _logga_atgard(db, "DELETE", "rensning", {"borttagna": borttagna, "dagar": a.dagar})
    except OSError as e:
        svar["fel_efter_kopian"] = str(e)
        print(json.dumps(svar, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(svar, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
