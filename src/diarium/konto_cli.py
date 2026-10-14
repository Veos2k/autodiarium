"""`diarium-konto` – konto med e-post, lösenord, aktivering och återställning
(användarens regelverk 2026-10-12).

Kommandot täcker den första administratören och alla administratörskonton: skapa, sätt
lösenord, verifiera e-post, av- och återaktivera, lista och avsluta alla inloggningar.
Vanliga användare gör samma saker på webben. Databasen är DIARIUM_DB.
"""
import argparse
import os
import sqlite3
import sys

from . import konto
from .db import connect, logg, db_sokvag
from .epost import skicka


def _rattighet(db_path):
    """Kommandot kräver att den som kör är ägaren till databasfilen eller root (användaren 2026-10-12)."""
    if os.geteuid() == 0:
        return True
    try:
        return os.stat(db_path).st_uid == os.geteuid()
    except OSError:
        return False


def _epost_klar(conn, anv):
    """Kontot är inte klart förrän båda adresserna är verifierade (användaren 2026-10-12)."""
    return bool(anv["epost_verifierad_at"] and anv["aterhall_verifierad_at"])


def _avsluta(conn, anv, orsak):
    from . import auth
    auth.avsluta_alla(conn, anv["id"])


def _skapa_lank(conn, anv, gjord_for, amne):
    """Skicka engångslänk. Värdet sparas bara som hash; klartext syns bara i länken (användaren 2026-10-12)."""
    if konto.antal_sista_dygnet(conn, anv["id"]) >= konto.MAX_PER_DAG:
        print("Redo: max tio nya länkar under det senaste dygnet.")
        return None
    varde = konto.ny_lank()
    nu = konto.st_format(konto.nu())
    conn.execute("INSERT INTO aktivering (anvandare_id, typ, epost, hash, gjord_for, skapad_at, foresl_at)"
                 " VALUES (?, 'LANK', ?, ?, ?, ?, ?)", (anv["id"], anv["aterhall_epost"] or anv["epost"],
                 konto.varde_hash(varde), gjord_for, nu, nu))
    text = (f"Hej {anv['namn']},\n\nKlicka den här engångslänken för {amne.lower()}:\n{varde}\n\n"
            f"Länken gäller i {konto.LANK_TIMMAR} timmar och bara en gång. Lösenord skickas aldrig i e-post.")
    if os.environ.get("DIARIUM_SMTP_HOST"):
        skicka(anv["aterhall_epost"] or anv["epost"], amne, text)
        print(f"Skickar länk till {anv['aterhall_epost'] or anv['epost']}.")
    else:
        print("Ingen e-postserver: länken visas här i stället (användaren 2026-10-12):")
        print(varde)
    return varde


def main(argv=None):
    ap = argparse.ArgumentParser(prog="diarium-konto", description=__doc__.split("\n")[0],
                                 epilog="Databasen är DIARIUM_DB. Kräver att du är ägaren till filen eller root.")
    under = ap.add_subparsers(dest="val", required=True)
    for namn, hjalpa in [("init", "sätt upp kontodelen för den första administratören"),
                        ("skapa", "nytt konto och skicka engångslänk"),
                        ("losenord", "sätt nytt lösenord, visa det en gång, avsluta alla inloggningar"),
                        ("verifiera-epost", "verifiera en e-postadress"),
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
    epost = konto.norm_epost(args.epost)
    if _get(conn, epost):
        print("Kontot finns redan.")
        return 0
    namn = (args.namn or input("Namn: ")).strip()
    password = konto.slumpa_losenord()
    nu = konto.st_format(konto.nu())
    conn.execute("INSERT INTO anvandare (namn, epost, roll, losen_hash, aktiverad_at) VALUES (?, ?, 'ADMIN', ?, NULL)",
                 (namn, epost, konto.losen_hash(password)))
    conn.commit()
    print(f"Lösenord (visas en gång, spara det nu): {password}")
    print("Kontot är inte klart förrän båda e-postadresserna är verifierade.")
    print("Skicka länk: diarium-konto verifiera-epost " + epost)
    return 0


def _val_losenord(conn, args):
    anv = _get(conn, args.epost)
    if not anv:
        print("Hittar inget konto med den e-postadressen.")
        return 2
    password = konto.slumpa_losenord()
    conn.execute("UPDATE anvandare SET losen_hash = ? WHERE id = ?", (konto.losen_hash(password), anv["id"]))
    _avsluta(conn, anv, "nytt lösenord")
    logg(conn, "SYSTEM", "UPDATE", "anvandare", anv["id"], orsak="Nytt lösenord via kommandot")
    conn.commit()
    print(f"Nytt lösenord (visas en gång): {password}")
    print("Alla inloggningar avslutade (användarens regelverk 2026-10-12).")
    if not _epost_klar(conn, anv):
        print("Kontot är inte klart: båda e-postadresserna måste vara verifierade.")
    return 0


def _val_verifiera_epost(conn, args):
    anv = _get(conn, args.epost)
    if not anv:
        print("Hittar inget konto med den e-postadressen.")
        return 2
    lank = _skapa_lank(conn, anv, "ATERHALL", "verifiera e-postadressen")
    if lank is None:
        return 1
    conn.commit()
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
