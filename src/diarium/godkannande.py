"""Godkännanden: AI:n föreslår, en människa godkänner eller avslår.

Beslut av användaren 2026-09-27: AI:n gör aldrig en ändring själv. Den skapar
en begäran som systemadminen ser på sidan Säkerhetskopia och beslutar över.
"""
import json
import subprocess
from datetime import datetime, timezone

GILTIG_TIMMAR = 24
MAX_VANTANDE = 10

def begar(conn, typ, args, skal, skapad_av="AI"):
    """AI:n begär ett godkännande. Returnerar dict med godkannande_id."""
    from . import backup
    from .db import logg

    # Skäl är obligatoriskt.
    if not skal or not skal.strip():
        raise ValueError("Skriv varför, så att systemadminen kan pröva förslaget.")
    skal = skal.strip()[:1000]

    # Tak på hur många som får vänta.
    if len(vantande(conn)) >= MAX_VANTANDE:
        raise ValueError("Det väntar redan 10 förslag på godkännande. Vänta tills systemadminen har tagit ställning.")

    # Validera och bygga beskrivning.
    args = args or {}
    if typ == "INSTALLNING":
        nyckel = args["nyckel"]
        varde = args["varde"]
        if nyckel not in backup.NYCKLAR:
            raise ValueError("Okänd inställning.")
        ny = backup.validera(nyckel, varde)
        gammal = backup.varde(conn, nyckel)
        if ny == gammal:
            etikett = backup.NYCKLAR[nyckel][2]
            if nyckel in ("backup_pa", "backup_skicka", "provlas_pa"):
                ny_visad = "på" if ny == "1" else "av"
            else:
                ny_visad = ny
            raise ValueError(f"{etikett} är redan {ny_visad}.")
        args = {"nyckel": nyckel, "varde": ny}
        etikett = backup.NYCKLAR[nyckel][2]
        if nyckel in ("backup_pa", "backup_skicka", "provlas_pa"):
            gammal_visad = ("på" if gammal == "1" else "av") if gammal else "inget"
            ny_visad = "på" if ny == "1" else "av"
        else:
            gammal_visad = gammal or "inget"
            ny_visad = ny
        beskrivning = f"Ändra {etikett.lower()} från {gammal_visad} till {ny_visad}."
    elif typ == "NYCKEL":
        text = args["text"]
        if "PRIVATE KEY" in text:
            raise ValueError("Det här är en hemlig nyckel. Lägg bara in den publika nyckeln. Den hemliga ska aldrig finnas på servern.")
        if "BEGIN PGP PUBLIC KEY BLOCK" not in text:
            raise ValueError("Klistra in en publik nyckel som börjar med -----BEGIN PGP PUBLIC KEY BLOCK-----.")
        # Läs ut fingeravtryck och namn utan att importera.
        try:
            r = subprocess.run(
                ["gpg", "--batch", "--with-colons", "--import-options", "show-only", "--import"],
                input=text, capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            raise ValueError("GPG svarade inte. Kontrollera att programmet fungerar.")
        if r.returncode != 0:
            raise ValueError("Nyckeln gick inte att läsa.")
        fp = None
        namn = None
        for line in r.stdout.splitlines():
            f = line.split(":")
            if f[0] == "fpr" and not fp:
                fp = f[9]
            elif f[0] == "uid" and not namn:
                namn = f[9]
        if not fp:
            raise ValueError("Nyckeln gick inte att läsa.")
        # Importen tar med alla nycklar i texten: godkännandet visar en, så texten får bara ha en (säkerhetsgranskningen pass 03).
        if sum(line.startswith("pub:") for line in r.stdout.splitlines()) != 1:
            raise ValueError("Lägg in en nyckel i taget.")
        args = {"text": text, "fingeravtryck": fp}
        beskrivning = f"Lägg till den publika nyckeln {namn or 'okänd'} ({fp[-16:]}) på servern."
    elif typ == "ATERSTALL":
        kopia = args.get("kopia")
        if not kopia:
            raise ValueError("Välj en kopia i listan.")
        kopior = backup.kopior(conn)
        if not any(k["namn"] == kopia and k["typ"] == "KOPIA" for k in kopior):
            raise ValueError("Kopian finns inte i listan.")
        args = {"kopia": kopia}
        beskrivning = (f"Återställ diariet från kopian {kopia}. "
                       "Allt som har hänt i diariet efter kopian försvinner. "
                       "Först tas en kopia av diariet som det är nu, så att det går att ångra.")
    elif typ == "TA_BORT":
        namn = args.get("namn")
        if not namn:
            raise ValueError("Välj vilket paket som ska bort.")
        exporter = backup.exporter(conn)
        exp = next((e for e in exporter if e["namn"] == namn), None)
        if exp is None:
            raise ValueError("Paketet finns inte.")
        typ_text = {"EXPORT": "exporten", "EXPORT_KRYPTERAD": "krypterade exporten", "EARKIV": "arkivpaketet"}.get(exp["typ"], "paketet")
        args = {"namn": namn}
        beskrivning = f"Ta bort {typ_text} {namn}."
    elif typ == "RENSA":
        beskrivning = f"Ta bort kopior som är äldre än {backup.varde(conn, 'backup_dagar')} dagar, här och i molnet."
    else:
        raise ValueError("Okänd typ.")

    args_json = json.dumps(args, ensure_ascii=False)
    nu = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with conn:
        cur = conn.execute(
            "INSERT INTO godkannande (typ, args, beskrivning, skal, status, skapad_at, skapad_av) VALUES (?, ?, ?, ?, 'VANTAR', ?, ?)",
            (typ, args_json, beskrivning, skal, nu, skapad_av))
        gid = cur.lastrowid
        # Notis till systemadminen (säkerhetskopian är hens, 2026-10-03).
        from .service import stockholm_now
        conn.execute(
            "INSERT INTO notis (ts, roll, handling_id, skal, lank) VALUES (?, 'SYSADMIN', NULL, ?, '/sakerhetskopia#godkannanden')",
            (stockholm_now().isoformat(), f"AI föreslår: {beskrivning}"))
        logg(conn, "AI", "BEGAR", "godkannande", str(gid), aktor_id=skapad_av,  # "AI" eller "AI-extern" (pass 03)
             efter=json.dumps({"typ": typ, "beskrivning": beskrivning}, ensure_ascii=False))

    return {
        "godkannande_id": gid,
        "status": "VANTAR",
        "beskrivning": beskrivning,
        "sida": "/sakerhetskopia",
        "obs": "Inget är gjort ännu. Systemadminen måste godkänna förslaget på sidan Säkerhetskopia."
    }


def hamta(conn, gid):
    """Hämta ett godkännande som dict."""
    utga(conn)
    r = conn.execute("SELECT * FROM godkannande WHERE id = ?", (gid,)).fetchone()
    if r is None:
        return None
    return _row_to_dict(r)


def lista(conn, antal=20):
    """Lista godkännanden, nyast först."""
    utga(conn)
    rader = conn.execute("SELECT * FROM godkannande ORDER BY id DESC LIMIT ?", (antal,)).fetchall()
    return [_row_to_dict(r) for r in rader]


def vantande(conn):
    """Godkännanden som väntar, äldst först."""
    utga(conn)
    rader = conn.execute("SELECT * FROM godkannande WHERE status = 'VANTAR' ORDER BY id ASC").fetchall()
    return [_row_to_dict(r) for r in rader]


def utga(conn, nu=None):
    """Gör gamla väntande förslag utgångna. Returnerar antal."""
    if nu is None:
        nu = datetime.now(timezone.utc)
    grans = (nu - __import__("datetime").timedelta(hours=GILTIG_TIMMAR)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with conn:
        cur = conn.execute("UPDATE godkannande SET status = 'UTGANGEN' WHERE status = 'VANTAR' AND skapad_at < ?", (grans,))
        return cur.rowcount


def _row_to_dict(r):
    ut = dict(r)
    try:
        ut["args"] = json.loads(ut["args"]) if ut["args"] else None
    except (json.JSONDecodeError, TypeError):
        ut["args"] = None
    try:
        ut["resultat"] = json.loads(ut["resultat"]) if ut["resultat"] else None
    except (json.JSONDecodeError, TypeError):
        ut["resultat"] = None
    return ut


def godkann(db_path, store, gid, user, bekraftelse=""):
    """Systemadminen godkänner ett förslag. Gör ändringen i hens namn."""
    from . import backup
    from .db import connect, logg

    conn = connect(db_path)
    try:
        utga(conn)
        rad = conn.execute("SELECT * FROM godkannande WHERE id = ?", (gid,)).fetchone()
        if rad is None:
            raise ValueError("Förslaget finns inte.")
        d = _row_to_dict(rad)

        # Kontrollera ålder.
        skapad = datetime.strptime(d["skapad_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        nu = datetime.now(timezone.utc)
        if (nu - skapad).total_seconds() > GILTIG_TIMMAR * 3600:
            with conn:
                conn.execute("UPDATE godkannande SET status = 'UTGANGEN' WHERE id = ?", (gid,))
            raise ValueError("Förslaget har gått ut. Be AI:n föreslå det igen om det fortfarande behövs.")

        if d["status"] != "VANTAR":
            raise ValueError("Förslaget är redan beslutat.")

        # Återställning kräver extra bekräftelse.
        if d["typ"] == "ATERSTALL" and bekraftelse != "ÅTERSTÄLL":
            raise ValueError("Skriv ÅTERSTÄLL med stora bokstäver för att bekräfta.")

        args = d["args"] or {}
        aktor_id = str(user["id"])

        # Gör ändringen.
        if d["typ"] == "INSTALLNING":
            nyckel = args["nyckel"]
            varde = args["varde"]
            backup.spara(conn, nyckel, varde, user["id"])
            resultat = {"varde": varde}
            status = "UTFORD"
        elif d["typ"] == "NYCKEL":
            text = args["text"]
            fp = backup.importera_nyckel(text)
            logg(conn, "ANVANDARE", "CREATE", "gpg_nyckel", fp, aktor_id=aktor_id)
            resultat = {"fingeravtryck": fp}
            status = "UTFORD"
        elif d["typ"] == "TA_BORT":
            namn = args["namn"]
            backup.ta_bort_paket(conn, namn, user["id"])
            resultat = {}
            status = "UTFORD"
        elif d["typ"] in ("RENSA", "ATERSTALL"):
            jobbargs = {}
            if d["typ"] == "ATERSTALL":
                jobbargs["kopia"] = args["kopia"]
            jid = backup.starta_jobb(
                db_path, store, d["typ"], jobbargs, startad_av=aktor_id,
                vanta=__import__("os").environ.get("DIARIUM_JOBB_SYNKRONT") == "1")
            resultat = {"jobb_id": jid}
            status = "GODKAND"
        else:
            raise ValueError("Okänd typ.")

        nu_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with conn:
            conn.execute(
                "UPDATE godkannande SET status = ?, resultat = ?, beslutad_at = ?, beslutad_av = ? WHERE id = ?",
                (status, json.dumps(resultat, ensure_ascii=False), nu_str, aktor_id, gid))
            logg(conn, "ANVANDARE", "GODKANN", "godkannande", str(gid), aktor_id=aktor_id,
                 efter=json.dumps({"typ": d["typ"], "beskrivning": d["beskrivning"]}, ensure_ascii=False))
            # Markera notisen som läst.
            conn.execute("UPDATE notis SET lest = 1 WHERE lank = '/sakerhetskopia#godkannanden' AND skal = ?",
                         (f"AI föreslår: {d['beskrivning']}",))

        # Återställning ersätter hela databasen (inklusive denna tabell).
        # Skriv tillbaka raden så att beslutet finns kvar.
        if d["typ"] == "ATERSTALL":
            conn2 = connect(db_path)
            try:
                args_json = json.dumps(d["args"], ensure_ascii=False) if isinstance(d["args"], dict) else d["args"]
                conn2.execute("INSERT OR REPLACE INTO godkannande (id, typ, args, beskrivning, skal, status, "
                              "skapad_at, skapad_av, beslutad_at, beslutad_av, resultat) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                              (gid, d["typ"], args_json, d["beskrivning"], d["skal"], status,
                               d["skapad_at"], "AI", nu_str, aktor_id, json.dumps(resultat, ensure_ascii=False)))
                conn2.commit()
            finally:
                conn2.close()

    finally:
        conn.close()

    # Hamta den uppdaterade raden.
    conn = connect(db_path)
    try:
        return hamta(conn, gid)
    finally:
        conn.close()


def avsla(conn, gid, user, orsak=""):
    """Systemadminen avslår ett förslag."""
    from .db import logg

    utga(conn)
    rad = conn.execute("SELECT * FROM godkannande WHERE id = ?", (gid,)).fetchone()
    if rad is None:
        raise ValueError("Förslaget finns inte.")
    d = _row_to_dict(rad)
    if d["status"] != "VANTAR":
        raise ValueError("Förslaget är redan beslutat.")

    orsak = orsak.strip()[:500]
    nu_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with conn:
        conn.execute(
            "UPDATE godkannande SET status = 'AVSLAGEN', orsak = ?, beslutad_at = ?, beslutad_av = ? WHERE id = ?",
            (orsak, nu_str, str(user["id"]), gid))
        logg(conn, "ANVANDARE", "AVSLA", "godkannande", str(gid), aktor_id=str(user["id"]),
             efter=json.dumps({"typ": d["typ"], "beskrivning": d["beskrivning"]}, ensure_ascii=False))
        conn.execute("UPDATE notis SET lest = 1 WHERE lank = '/sakerhetskopia#godkannanden' AND skal = ?",
                     (f"AI föreslår: {d['beskrivning']}",))

    return hamta(conn, gid)
