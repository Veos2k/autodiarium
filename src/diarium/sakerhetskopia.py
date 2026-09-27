"""Säkerhetskopia av diariet: en hel kopia av databasen och alla filer, med kontroll,
kryptering för lagring utanför huset och återläsning.

    # varje natt: kopia till en annan disk i huset, krypterad blob till molnet, och rensning
    DIARIUM_DB=... DIARIUM_STORE=... diarium-sakerhetskopia /mapp/för/kopior --blob --ladda-upp --rensa

    diarium-sakerhetskopia --kontrollera /mapp/för/kopior/diarium-2027-03-01T020000
    diarium-sakerhetskopia --aterlas <kopia eller blob> --db /ny/diarium.db --filer /ny/objects

Databasen kopieras med SQLite:s backup-funktion. Det ger en hel kopia även när systemet är igång
(att kopiera filen direkt kan ge en trasig kopia). Filerna är skrivskyddade och heter efter sin
kontrollsumma, så de kopieras bara en gång och kan kontrolleras efteråt.

Kopian i huset är okrypterad och ska ligga på en disk som bara systemadministratören når.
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
from datetime import datetime, timedelta, timezone

DAGAR = int(os.environ.get("DIARIUM_BACKUP_DAGAR", "90"))


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _kor(argv, **kw):
    """Kör ett program och ge ett begripligt fel om det saknas eller misslyckas."""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, **kw)
    except FileNotFoundError:
        raise OSError(f"Programmet {argv[0]} finns inte på servern. Installera det först.")
    if r.returncode != 0:
        raise OSError(f"{argv[0]} misslyckades: {(r.stderr or r.stdout).strip()[:500]}")
    return r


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
    filer = [r[0] for r in c.execute("SELECT DISTINCT sha256 FROM fil")]
    c.close()
    for sha in filer:
        p = os.path.join(mapp, "filer", sha[:2], sha)
        if not os.path.exists(p):
            fel.append(f"fil saknas: {sha}")
        elif _sha(p) != sha:
            fel.append(f"fil har ändrats: {sha}")
    return {"ok": not fel, "antal_filer": len(filer), "fel": fel[:50], "antal_fel": len(fel)}


def _logga(db_path, vad, uppgifter):
    """Skriv en rad i diariets logg. Går det inte ska kopian ändå bli av."""
    try:
        from .db import logg
        c = sqlite3.connect(db_path)
        c.row_factory = sqlite3.Row
        with c:
            logg(c, "SYSTEM", "EXPORT", "backup", None, kanal=vad,
                 efter=json.dumps(uppgifter, ensure_ascii=False))
        c.close()
    except Exception as e:  # loggen får inte stoppa säkerhetskopian
        print(f"varning: kunde inte logga {vad}: {e}", file=sys.stderr)


def ta_kopia(db_path, store, mal):
    """Gör en ny kopia i en ny undermapp till `mal`. Returnerar (mapp, resultat av kontrollen)."""
    tid = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%S")
    mapp = os.path.join(mal, f"diarium-{tid}")
    os.makedirs(os.path.join(mapp, "filer"))
    kalla = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    kopia = sqlite3.connect(os.path.join(mapp, "diarium.db"))
    with kopia:
        kalla.backup(kopia)
    shas = [r[0] for r in kopia.execute("SELECT DISTINCT sha256 FROM fil")]
    kalla.close()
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
    _logga(db_path, "sakerhetskopia", {"kopia": os.path.basename(mapp), "antal_filer": res["antal_filer"],
                                       "ok": res["ok"]})
    return mapp, res


def krypterar_med():
    """Hur blobben krypteras: mottagarnyckel, lösenord, eller ingenting (då görs ingen blob)."""
    if os.environ.get("DIARIUM_BACKUP_MOTTAGARE"):
        return "MOTTAGARE"
    if os.environ.get("DIARIUM_BACKUP_LOSENFIL"):
        return "LOSENORD"
    return None


def kryptera(kalla, ut):
    """Kryptera en fil med gpg (AES-256). Returnerar sökvägen till den krypterade filen."""
    satt = krypterar_med()
    if satt == "MOTTAGARE":
        _kor(["gpg", "--batch", "--yes", "--trust-model", "always", "--cipher-algo", "AES256",
              "--recipient", os.environ["DIARIUM_BACKUP_MOTTAGARE"],
              "--output", ut, "--encrypt", kalla])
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


def gor_blob(mapp, ut=None):
    """Packa ihop en kopia till en enda krypterad fil, gjord för lagring utanför huset."""
    ut = ut or mapp + ".tar.gz.gpg"
    with tempfile.TemporaryDirectory() as tmp:
        tar = os.path.join(tmp, "kopia.tar.gz")
        with tarfile.open(tar, "w:gz") as t:
            t.add(mapp, arcname=os.path.basename(mapp))
        kryptera(tar, ut)
    return ut


def ladda_upp(fil, fjarr=None):
    """Kopiera blobben till molnet med rclone. Bara krypterade filer skickas."""
    fjarr = fjarr or os.environ.get("DIARIUM_BACKUP_FJARR")
    if not fjarr:
        raise OSError("Inget mål. Sätt DIARIUM_BACKUP_FJARR, till exempel gdrive:diarium.")
    if not fil.endswith(".gpg"):
        raise OSError("Bara krypterade filer (.gpg) får lämna huset.")
    _kor(["rclone", "copy", "--no-traverse", fil, fjarr])
    return fjarr


def rensa(mal, dagar=None, fjarr=None):
    """Ta bort kopior som är äldre än `dagar`, i huset och i molnet.
    Det behövs för att gallring och radering ska få effekt även i kopiorna."""
    dagar = DAGAR if dagar is None else dagar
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
        _kor(["rclone", "delete", "--drive-use-trash=false", "--min-age", f"{dagar}d", fjarr])
    return bort


def aterlas(kalla, db_mal, store_mal, skriv_over=False):
    """Läs tillbaka en kopia eller en blob till en databas och ett filförråd.
    Kontrollerar alltid kopian först. Skriver inte över något som finns, om du inte säger till."""
    if os.path.exists(db_mal) and not skriv_over:
        raise OSError(f"{db_mal} finns redan. Lägg till --skriv-over om den ska ersättas.")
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
        os.makedirs(os.path.dirname(os.path.abspath(db_mal)) or ".", exist_ok=True)
        os.makedirs(store_mal, exist_ok=True)
        shutil.copy2(os.path.join(mapp, "diarium.db"), db_mal)
        for rot, _, filer in os.walk(os.path.join(mapp, "filer")):
            for namn in filer:
                ut = os.path.join(store_mal, namn[:2], namn)
                os.makedirs(os.path.dirname(ut), exist_ok=True)
                if not os.path.exists(ut):
                    shutil.copy2(os.path.join(rot, namn), ut)
    _logga(db_mal, "aterlasning", {"kalla": os.path.basename(kalla), "antal_filer": res["antal_filer"]})
    return {"db": db_mal, "filer": store_mal, **res}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    p = argparse.ArgumentParser(prog="diarium-sakerhetskopia", description="Säkerhetskopia, blob och återläsning.")
    p.add_argument("mal", nargs="?", help="mapp för kopior")
    p.add_argument("--kontrollera", metavar="KOPIA", help="kontrollera en kopia som redan finns")
    p.add_argument("--blob", action="store_true", help="packa ihop kopian till en krypterad fil")
    p.add_argument("--ladda-upp", action="store_true", dest="ladda_upp", help="skicka blobben med rclone")
    p.add_argument("--rensa", action="store_true", help="ta bort kopior som är äldre än --dagar")
    p.add_argument("--dagar", type=int, default=DAGAR, help=f"hur länge kopior sparas (standard {DAGAR})")
    p.add_argument("--aterlas", metavar="KALLA", help="läs tillbaka en kopia eller en blob")
    p.add_argument("--db", help="databas att läsa tillbaka till")
    p.add_argument("--filer", help="filförråd att läsa tillbaka till")
    p.add_argument("--skriv-over", action="store_true", dest="skriv_over", help="ersätt en databas som finns")
    a = p.parse_args(argv)

    if a.kontrollera:
        res = kontrollera(a.kontrollera)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1

    if a.aterlas:
        if not a.db or not a.filer:
            print("Säg vart: --db /sökväg/diarium.db --filer /sökväg/objects", file=sys.stderr)
            return 2
        try:
            res = aterlas(a.aterlas, a.db, a.filer, a.skriv_over)
        except OSError as e:
            print(str(e), file=sys.stderr)
            return 1
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    db = os.environ.get("DIARIUM_DB", "data/diarium.db")
    store = os.environ.get("DIARIUM_STORE", "data/objects")
    if not a.mal or not os.path.exists(db):
        p.print_help()
        return 2
    os.makedirs(a.mal, exist_ok=True)
    mapp, res = ta_kopia(db, store, a.mal)
    svar = {"kopia": mapp, **res}
    try:
        if a.blob or a.ladda_upp:
            svar["blob"] = gor_blob(mapp)
        if a.ladda_upp:
            svar["skickad_till"] = ladda_upp(svar["blob"])
        if a.rensa:
            svar["borttagna"] = rensa(a.mal, a.dagar)
    except OSError as e:
        svar["fel_efter_kopian"] = str(e)
        print(json.dumps(svar, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(svar, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
