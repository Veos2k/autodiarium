"""Säkerhetskopia av diariet: en konsekvent kopia av databasen och alla filer, med kontroll.

    DIARIUM_DB=... DIARIUM_STORE=... diarium-sakerhetskopia /mapp/för/kopior
    diarium-sakerhetskopia --kontrollera /mapp/för/kopior/diarium-2027-03-01T0200

Databasen kopieras med SQLite:s backup-funktion. Det ger en hel kopia även när systemet är igång
(att kopiera filen direkt kan ge en trasig kopia). Filerna är skrivskyddade och heter efter sin
kontrollsumma, så de kopieras bara en gång och kan kontrolleras efteråt.
Kopian är inte krypterad. Kryptera den när den flyttas till en annan plats (se handboken).
"""
import hashlib
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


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
    return mapp, res


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) == 2 and argv[0] == "--kontrollera":
        res = kontrollera(argv[1])
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    db = os.environ.get("DIARIUM_DB", "data/diarium.db")
    store = os.environ.get("DIARIUM_STORE", "data/objects")
    if len(argv) != 1 or not os.path.exists(db):
        print("Så här: DIARIUM_DB=/sökväg/diarium.db DIARIUM_STORE=/sökväg/filer diarium-sakerhetskopia /mapp/för/kopior\n"
              "        diarium-sakerhetskopia --kontrollera /mapp/för/kopior/diarium-<tid>")
        return 2
    os.makedirs(argv[0], exist_ok=True)
    mapp, res = ta_kopia(db, store, argv[0])
    print(json.dumps({"kopia": mapp, **res}, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
