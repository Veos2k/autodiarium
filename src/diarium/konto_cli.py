"""`diarium-konto` – konto med e-post, lösenord, aktivering och återställning
(användarens regelverk 2026-10-12).

Kommandot täcker den första administratören och alla administratörskonton: skapa (nytt konto
eller återställning av ett befintligt), av- och återaktivera, lista och avsluta alla inloggningar.
Vanliga användare gör samma saker på webben. Databasen är DIARIUM_DB.
"""
import argparse
import os
import sqlite3
import sys

from . import konto
from .db import connect, logg, db_sokvag
from .epost import installd


def _rattighet(db_path):
    """Kommandot kräver att den som kör är ägaren till databasfilen eller root (användaren 2026-10-12)."""
    if os.geteuid() == 0:
        return True
    try:
        return os.stat(db_path).st_uid == os.geteuid()
    except OSError:
        return False


def _avsluta(conn, anv, orsak):
    from . import auth
    auth.avsluta_alla(conn, anv["id"])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="diarium-konto", description=__doc__.split("\n")[0],
                                 epilog="Databasen är DIARIUM_DB. Kräver att du är ägaren till filen eller root.")
    under = ap.add_subparsers(dest="val", required=True)
    for namn, hjalpa in [("init", "sätt upp kontodelen för den första administratören"),
                        ("skapa", "nytt konto eller återställ det befintliga och skicka engångslänk"),
                        ("avaktivera", "avaktivera kontot, ingen kan logga in"),
                        ("ateraktivera", "återaktivera kontot"),
                        ("lista", "visa kontona"),
                        ("avsluta-inloggning", "avsluta alla inloggningar för ett konto")]:
        p = under.add_parser(namn, help=hjalpa)
        if namn not in ("init", "lista"):
            p.add_argument("epost", help="e-postadressen till kontot")
        if namn == "skapa":
            p.add_argument("--namn", help="namnet på kontot (annars frågar kommandot)")
    args = ap.parse_args(argv)

    db_path = db_sokvag()
    if not os.path.exists(db_path):
        print(f"Hittar inte databasen: {db_path}")
        return 2
    if not _rattighet(db_path):
        print(f"Nej: du måste vara ägaren till {db_path} eller root (användarens regelverk 2026-10-12).")
        return 1
    conn = connect(db_path)
    conn.row_factory = sqlite3.Row
    return globals()["_val_" + args.val.replace("-", "_")](conn, args)


def _get(conn, epost):
    return conn.execute("SELECT * FROM anvandare WHERE lower(epost) = ?", (konto.norm_epost(epost),)).fetchone()


def _val_init(conn, args):
    print("Redo. Använd skapa för att göra det första kontot.")
    return 0


def _val_skapa(conn, args):
    """Nytt administratörskonto, eller återställning av det befintliga på samma rad (användaren 2026-10-12)."""
    epost = konto.norm_epost(args.epost)
    anv = _get(conn, epost)
    if anv:
        print("Kontot finns redan.")                       # samma rad: roll, historik och data finns kvar
    else:
        namn = (args.namn or input("Namn: ")).strip()
        conn.execute("INSERT INTO anvandare (namn, epost, roll) VALUES (?, ?, 'ADMIN')", (namn, epost))
        conn.commit()
        anv = _get(conn, epost)
    lank = konto.starta(conn, anv["id"], "SYSTEM")
    if lank is None:
        print("Redo: max tio nya länkar under det senaste dygnet.")
        return 1
    conn.commit()
    if installd():
        print(f"Skickar länk till {epost}.")
    else:
        print("Ingen e-postserver: länken visas här i stället (användaren 2026-10-12):")
        print(lank)
    print("Lösenordet hämtas med länken och visas bara en gång. Det skickas aldrig i e-post.")
    print("Kontot är inte klart förrän båda e-postadresserna är verifierade.")
    return 0


def _val_avaktivera(conn, args):
    anv = _get(conn, args.epost)
    if not anv:
        print("Hittar inget konto med den e-postadressen.")
        return 2
    conn.execute("UPDATE anvandare SET aktiv = 0 WHERE id = ?", (anv["id"],))
    _avsluta(conn, anv, "avaktiverat konto")
    logg(conn, "SYSTEM", "UPDATE", "anvandare", anv["id"], orsak="Avaktiverat konto")
    conn.commit()
    from .service import journal_lage
    journal_lage(conn)
    print("Avaktiverat. Ingen kan logga in, inga viktiga beslut fattas.")
    return 0


def _val_ateraktivera(conn, args):
    anv = _get(conn, args.epost)
    if not anv:
        print("Hittar inget konto med den e-postadressen.")
        return 2
    conn.execute("UPDATE anvandare SET aktiv = 1 WHERE id = ?", (anv["id"],))
    logg(conn, "SYSTEM", "UPDATE", "anvandare", anv["id"], orsak="Återaktiverat konto")
    conn.commit()
    from .service import journal_lage
    journal_lage(conn)
    print("Återaktiverat.")
    return 0


def _val_lista(conn, args):
    for row in conn.execute("SELECT id, namn, epost, roll, aktiv, epost_verifierad_at, aterhall_verifierad_at,"
                            " losen_hash IS NOT NULL AS har_losen FROM anvandare ORDER BY id"):
        print(f"{row['id']:>3}  {row['namn']:<24} {row['epost'] or '-':<32} {row['roll']:<15}"
              f" {'aktiv' if row['aktiv'] else 'Av':<6} epost={'ja' if row['epost_verifierad_at'] else 'nej'}"
              f" åter={'ja' if row['aterhall_verifierad_at'] else 'nej'}"
              f" lösen={'ja' if row['har_losen'] else 'nej'}")
    return 0


def _val_avsluta_inloggning(conn, args):
    anv = _get(conn, args.epost)
    if not anv:
        print("Hittar inget konto med den e-postadressen.")
        return 2
    _avsluta(conn, anv, "avslutar alla inloggningar")
    logg(conn, "SYSTEM", "UPDATE", "anvandare", anv["id"], orsak="Avslutar alla inloggningar")
    conn.commit()
    print("Alla inloggningar är avslutade.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
