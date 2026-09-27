"""Inställningar för säkerhetskopian, sparas i diariet så att de går att ändra på webbsidan."""
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone

NYCKLAR = {
    "backup_mapp":      ("DIARIUM_BACKUP_MAPP", "", "Var kopiorna sparas"),
    "backup_pa":        (None, "1", "Ta en kopia varje natt"),
    "backup_tid":       (None, "02:00", "Klockslag för kopian"),
    "backup_dagar":     ("DIARIUM_BACKUP_DAGAR", "90", "Hur många dagar kopiorna sparas"),
    "backup_skicka":    (None, "1", "Skicka en krypterad kopia utanför huset"),
    "backup_fjarr":     ("DIARIUM_BACKUP_FJARR", "", "Molntjänst (rclone-mål)"),
    "backup_mottagare": ("DIARIUM_BACKUP_MOTTAGARE", "", "Nyckel att kryptera till"),
    "provlas_pa":       (None, "1", "Provläs varje vecka"),
    "provlas_dag":      (None, "6", "Veckodag för provläsningen"),
    "provlas_tid":      (None, "03:30", "Klockslag för provläsningen"),
    "export_mapp":      ("DIARIUM_EXPORT_MAPP", "", "Var exporter och arkivpaket sparas"),
    "gallringsjournal": ("DIARIUM_GALLRINGSJOURNAL", "", "Gallringsjournalen"),
}

KLOCKSLAG_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _tabell(conn, nyckel):
    """Värdet i tabellen, eller None."""
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()
    return r["varde"] if r else None


def installningar(conn):
    """Alla inställningar med var de kommer ifrån."""
    ut = {}
    for nyckel, (miljo, standard, _) in NYCKLAR.items():
        t = _tabell(conn, nyckel)
        if t is not None and t.strip():
            ut[nyckel] = {"varde": t.strip(), "kalla": "installning"}
        elif miljo:
            m = os.environ.get(miljo)
            if m and m.strip():
                ut[nyckel] = {"varde": m.strip(), "kalla": "miljo"}
            else:
                ut[nyckel] = {"varde": standard, "kalla": "standard"}
        else:
            ut[nyckel] = {"varde": standard, "kalla": "standard"}
    return ut


def varde(conn, nyckel):
    """Det effektiva värdet för en inställning."""
    return installningar(conn)[nyckel]["varde"]


def spara(conn, nyckel, varde, aktor_id):
    """Spara en inställning. Validerar, loggar och sparar."""
    if nyckel not in NYCKLAR:
        raise ValueError("Okänd inställning.")
    varde = str(varde).strip()
    gammal = _tabell(conn, nyckel)
    if gammal is not None and gammal.strip() == varde:
        return varde

    # Validera
    if nyckel in ("backup_tid", "provlas_tid"):
        if not KLOCKSLAG_RE.match(varde):
            raise ValueError("Skriv klockslaget som TT:MM, till exempel 02:00.")
    elif nyckel == "backup_dagar":
        if not varde.isdigit() or not (7 <= int(varde) <= 3650):
            raise ValueError("Välj mellan 7 och 3650 dagar.")
    elif nyckel == "provlas_dag":
        if varde not in ("0", "1", "2", "3", "4", "5", "6"):
            raise ValueError("Välj en veckodag från 0 (måndag) till 6 (söndag).")
    elif nyckel in ("backup_pa", "backup_skicka", "provlas_pa"):
        if varde not in ("0", "1"):
            raise ValueError("Välj 0 eller 1.")
    elif nyckel == "backup_mapp":
        if not os.path.isabs(varde):
            raise ValueError("Skriv en fullständig sökväg, till exempel /backup/kopior.")
        if ".." in os.path.normpath(varde).split(os.sep):
            raise ValueError("Sökvägen får inte innehålla ..")
        try:
            os.makedirs(varde, exist_ok=True)
        except PermissionError as e:
            raise ValueError(f"Servern kan inte skriva i {varde}. Välj en annan mapp eller be IT ge servern rätt att skriva där.") from e
        if not os.access(varde, os.W_OK):
            raise ValueError(f"Servern kan inte skriva i {varde}. Välj en annan mapp eller be IT ge servern rätt att skriva där.")
    elif nyckel == "export_mapp":
        if varde and not os.path.isabs(varde):
            raise ValueError("Skriv en fullständig sökväg, till exempel /backup/export.")
        if varde and ".." in os.path.normpath(varde).split(os.sep):
            raise ValueError("Sökvägen får inte innehålla ..")
        if varde:
            try:
                os.makedirs(varde, exist_ok=True)
            except PermissionError as e:
                raise ValueError(f"Servern kan inte skriva i {varde}. Välj en annan mapp eller be IT ge servern rätt att skriva där.") from e
            if not os.access(varde, os.W_OK):
                raise ValueError(f"Servern kan inte skriva i {varde}. Välj en annan mapp eller be IT ge servern rätt att skriva där.")
    elif nyckel == "gallringsjournal":
        if varde and not os.path.isabs(varde):
            raise ValueError("Skriv en fullständig sökväg till en fil.")
        if varde and ".." in os.path.normpath(varde).split(os.sep):
            raise ValueError("Sökvägen får inte innehålla ..")
        if varde:
            mapp = os.path.dirname(varde)
            try:
                os.makedirs(mapp, exist_ok=True)
            except PermissionError as e:
                raise ValueError(f"Servern kan inte skriva i {mapp}. Välj en annan mapp eller be IT ge servern rätt att skriva där.") from e
            if not os.access(mapp, os.W_OK):
                raise ValueError(f"Servern kan inte skriva i {mapp}. Välj en annan mapp eller be IT ge servern rätt att skriva där.")
    elif nyckel == "backup_fjarr":
        if varde and not re.fullmatch(r"^[A-Za-z0-9_.-]+:[^\s]*$", varde):
            raise ValueError("Skriv molntjänsten som namn:mapp, till exempel gdrive-krypterad:diarium.")
    elif nyckel == "backup_mottagare":
        if varde:
            # Kontrollera att nyckeln finns
            try:
                r = subprocess.run(
                    ["gpg", "--batch", "--list-keys", "--with-colons", varde],
                    capture_output=True, text=True, timeout=30)
                if r.returncode != 0:
                    raise ValueError("Nyckeln finns inte på servern. Lägg först till den publika nyckeln.")
            except subprocess.TimeoutExpired:
                raise ValueError("GPG svarade inte. Kontrollera att programmet fungerar.")

    # Spara
    from .db import logg
    with conn:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (nyckel, varde))
        logg(conn, "ANVANDARE", "UPDATE", "installning", nyckel,
             aktor_id=str(aktor_id), fore=gammal, efter=varde)
    return varde


def export_mapp(conn):
    """Var exporter och arkivpaket sparas."""
    m = varde(conn, "export_mapp")
    if m:
        return m
    bm = varde(conn, "backup_mapp")
    if bm:
        return os.path.join(bm, "export")
    return None


def journal_sokvag(conn):
    """Sökväg till gallringsjournalen."""
    j = varde(conn, "gallringsjournal")
    if j:
        return j
    bm = varde(conn, "backup_mapp")
    if bm:
        return os.path.join(bm, "gallringsjournal.jsonl")
    return None


# GPG-hjälp


def gpg_nycklar():
    """Publika nycklar som kan krypteras till."""
    try:
        r = subprocess.run(["gpg", "--batch", "--list-keys", "--with-colons"],
                           capture_output=True, text=True, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    if r.returncode != 0:
        return []
    nycklar = []
    primary_fp = None
    first_uid = None
    expiry = None
    in_key = False
    for line in r.stdout.splitlines():
        f = line.split(":")
        if f[0] == "pub":
            if primary_fp:
                # Slutför föregående nyckel
                try:
                    exp_dt = datetime.fromtimestamp(int(expiry), tz=timezone.utc)
                    giltig_till = exp_dt.strftime("%Y-%m-%d")
                except (ValueError, TypeError):
                    giltig_till = ""
                nycklar.append({"fingeravtryck": primary_fp, "namn": first_uid or "", "giltig_till": giltig_till})
            primary_fp = None
            first_uid = None
            expiry = f[6]
            in_key = True
        elif in_key and f[0] == "fpr" and not primary_fp:
            primary_fp = f[9]
        elif in_key and f[0] == "uid" and not first_uid:
            first_uid = f[9]
    if primary_fp:
        try:
            exp_dt = datetime.fromtimestamp(int(expiry), tz=timezone.utc)
            giltig_till = exp_dt.strftime("%Y-%m-%d")
        except (ValueError, TypeError):
            giltig_till = ""
        nycklar.append({"fingeravtryck": primary_fp, "namn": first_uid or "", "giltig_till": giltig_till})
    return nycklar


def importera_nyckel(text):
    """Lägg in en publik nyckel på servern. Returnerar fingeravtrycket."""
    if "PRIVATE KEY" in text:
        raise ValueError("Det här är en hemlig nyckel. Lägg bara in den publika nyckeln. Den hemliga ska aldrig finnas på servern.")
    if "BEGIN PGP PUBLIC KEY BLOCK" not in text:
        raise ValueError("Klistra in en publik nyckel som börjar med -----BEGIN PGP PUBLIC KEY BLOCK-----.")
    try:
        r = subprocess.run(["gpg", "--batch", "--import", "--import-options", "import-show", "--with-colons"],
                           input=text, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise ValueError("GPG svarade inte. Kontrollera att programmet fungerar.")
    if r.returncode != 0:
        raise ValueError("Kunde inte lägga in nyckeln: " + (r.stderr.strip()[:200] or r.stdout.strip()[:200]))
    # Hitta det första fingeravtrycket i resultatet
    for line in r.stdout.splitlines():
        if line.startswith("fpr:"):
            return line.split(":")[9]
    raise ValueError("Kunde inte hitta nyckeln efter importen.")


# Rclone-hjälp


def _rclone(args, timeout=60):
    """Kör rclone och returnera (returncode, text)."""
    if shutil.which("rclone") is None:
        return (None, "rclone finns inte på servern.")
    try:
        r = subprocess.run(["rclone"] + args, capture_output=True, text=True, timeout=timeout)
        return (r.returncode, r.stdout + r.stderr)
    except subprocess.TimeoutExpired:
        return (1, "Molntjänsten svarade inte inom en minut.")


def rclone_mal():
    """Listan över molnmål som är konfigurerade."""
    rc, text = _rclone(["listremotes"])
    if rc != 0 or rc is None:
        return []
    return [l.strip() for l in text.splitlines() if l.strip()]


def testa_molnet(fjarr):
    """Testa att man kan nå molnmålet."""
    rc, text = _rclone(["lsf", "--max-depth", "1", fjarr])
    if rc == 0:
        return {"ok": True, "text": "Kontakt med molntjänsten."}
    return {"ok": False, "text": text[-500:] if text else "Molntjänsten svarade inte."}


# Listning av kopior och exporter


def kopior(conn):
    """Säkerhetskopiorna i backup_mapp, nyast först."""
    mapp = varde(conn, "backup_mapp")
    if not mapp or not os.path.exists(mapp):
        return []
    resultat = []
    try:
        entiteter = os.listdir(mapp)
    except OSError:
        return []
    for namn in entiteter:
        if not namn.startswith("diarium-"):
            continue
        p = os.path.join(mapp, namn)
        stam = namn.split(".")[0]
        tid_str = stam[len("diarium-"):]
        try:
            tid = datetime.strptime(tid_str, "%Y-%m-%dT%H%M%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        iso = tid.strftime("%Y-%m-%dT%H:%M:%SZ")
        if os.path.isdir(p):
            # Mapp: kopia
            storlek = 0
            for rot, _, filer in os.walk(p):
                for f in filer:
                    fp = os.path.join(rot, f)
                    try:
                        storlek += os.path.getsize(fp)
                    except OSError:
                        pass
            ok = None
            kontollfil = os.path.join(p, "KONTROLL.json")
            if os.path.exists(kontollfil):
                try:
                    import json
                    with open(kontollfil, encoding="utf-8") as f:
                        ok = json.load(f).get("ok")
                except (OSError, ValueError, KeyError):
                    pass
            resultat.append({"namn": namn, "sokvag": p, "typ": "KOPIA", "tid": iso,
                            "storlek": storlek, "ok": ok})
        elif namn.endswith(".gpg") and os.path.isfile(p):
            # Blob
            try:
                storlek = os.path.getsize(p)
            except OSError:
                storlek = 0
            resultat.append({"namn": namn, "sokvag": p, "typ": "BLOB", "tid": iso,
                            "storlek": storlek, "ok": None})
    resultat.sort(key=lambda k: k["tid"], reverse=True)
    return resultat


def exporter(conn):
    """Exporter och arkiv i export_mapp, nyast först."""
    mapp = export_mapp(conn)
    if not mapp or not os.path.exists(mapp):
        return []
    resultat = []
    try:
        entiteter = os.listdir(mapp)
    except OSError:
        return []
    for namn in entiteter:
        p = os.path.join(mapp, namn)
        if namn.startswith("export-") and os.path.isdir(p):
            typ = "EXPORT"
            try:
                mtime = os.path.getmtime(p)
            except OSError:
                mtime = 0
            tid = datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            storlek = 0
            for rot, _, filer in os.walk(p):
                for f in filer:
                    fp = os.path.join(rot, f)
                    try:
                        storlek += os.path.getsize(fp)
                    except OSError:
                        pass
            resultat.append({"namn": namn, "sokvag": p, "typ": typ, "tid": tid,
                            "storlek": storlek, "ok": None})
        elif namn.startswith("export-") and namn.endswith(".tar.gz.gpg") and os.path.isfile(p):
            typ = "EXPORT_KRYPTERAD"
            try:
                mtime = os.path.getmtime(p)
            except OSError:
                mtime = 0
            tid = datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            try:
                storlek = os.path.getsize(p)
            except OSError:
                storlek = 0
            resultat.append({"namn": namn, "sokvag": p, "typ": typ, "tid": tid,
                            "storlek": storlek, "ok": None})
        elif namn.startswith("autodiarium-") and not namn.endswith(".tmp") and os.path.isdir(p):
            typ = "EARKIV"
            try:
                mtime = os.path.getmtime(p)
            except OSError:
                mtime = 0
            tid = datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            storlek = 0
            for rot, _, filer in os.walk(p):
                for f in filer:
                    fp = os.path.join(rot, f)
                    try:
                        storlek += os.path.getsize(fp)
                    except OSError:
                        pass
            resultat.append({"namn": namn, "sokvag": p, "typ": typ, "tid": tid,
                            "storlek": storlek, "ok": None})
    resultat.sort(key=lambda k: k["tid"], reverse=True)
    return resultat
