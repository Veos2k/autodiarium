"""Inställningar för säkerhetskopian, sparas i diariet så att de går att ändra på webbsidan."""
import os
import sys
import re
import shutil
import subprocess
from datetime import datetime, timezone

NYCKLAR = {
    "backup_mapp":      ("DIARIUM_BACKUP_MAPP", "", "Var kopiorna sparas"),
    "backup_pa":        (None, "1", "Ta en kopia varje natt"),
    "backup_tid":       (None, "02:00", "Klockslag för kopian"),
    "backup_dagar":     ("DIARIUM_BACKUP_DAGAR", "90", "Hur många dagar kopiorna sparas"),
    "backup_skicka":    (None, "0", "Skicka en krypterad kopia utanför huset"),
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


def _effektivt(nyckel, tabell_varde):
    """Härled (varde, kalla) för en inställning ur tabellvärde, miljövariabel eller standard."""
    miljo, standard, _ = NYCKLAR[nyckel]
    if tabell_varde is not None and tabell_varde.strip():
        return {"varde": tabell_varde.strip(), "kalla": "installning"}
    if miljo:
        m = os.environ.get(miljo)
        if m and m.strip():
            return {"varde": m.strip(), "kalla": "miljo"}
    return {"varde": standard, "kalla": "standard"}


def installningar(conn):
    """Alla inställningar med var de kommer ifrån (en enda SQL-fråga)."""
    ph = ",".join("?" * len(NYCKLAR))
    sparade = {r["nyckel"]: r["varde"] for r in conn.execute(
        f"SELECT nyckel, varde FROM installning WHERE nyckel IN ({ph})", tuple(NYCKLAR)
    )}
    ut = {nyckel: _effektivt(nyckel, sparade.get(nyckel)) for nyckel in NYCKLAR}
    # Utan eget val skickas kopian ut när molntjänst och nyckel finns. Rutan är inte ikryssad när inget är inställt
    # (G40, rut-sam-U13).
    if ut["backup_skicka"]["kalla"] == "standard" and ut["backup_fjarr"]["varde"] and ut["backup_mottagare"]["varde"]:
        ut["backup_skicka"]["varde"] = "1"
    return ut


def varde(conn, nyckel):
    """Det effektiva värdet för en enskild inställning (en SQL-fråga)."""
    if nyckel == "backup_skicka":
        rader = {r["nyckel"]: r["varde"] for r in conn.execute(
            "SELECT nyckel, varde FROM installning WHERE nyckel IN ('backup_skicka', 'backup_fjarr', 'backup_mottagare')"
        )}
        rad = _effektivt("backup_skicka", rader.get("backup_skicka"))
        if (rad["kalla"] == "standard"
                and _effektivt("backup_fjarr", rader.get("backup_fjarr"))["varde"]
                and _effektivt("backup_mottagare", rader.get("backup_mottagare"))["varde"]):
            return "1"
        return rad["varde"]
    return _effektivt(nyckel, _tabell(conn, nyckel))["varde"]


def validera(nyckel, varde):
    """Validera en inställningsvärde. Returnerar det normaliserade värdet."""
    if nyckel not in NYCKLAR:
        raise ValueError("Okänd inställning.")
    varde = str(varde).strip()
    if nyckel in ("backup_tid", "provlas_tid"):
        if not KLOCKSLAG_RE.match(varde):
            raise ValueError("Skriv klockslaget som TT:MM, till exempel 02:00.")
    elif nyckel == "backup_dagar":
        if not varde.isdecimal() or not (7 <= int(varde) <= 3650):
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
    elif nyckel == "export_mapp":
        if varde and not os.path.isabs(varde):
            raise ValueError("Skriv en fullständig sökväg, till exempel /backup/export.")
        if varde and ".." in os.path.normpath(varde).split(os.sep):
            raise ValueError("Sökvägen får inte innehålla ..")
    elif nyckel == "gallringsjournal":
        if varde and not os.path.isabs(varde):
            raise ValueError("Skriv en fullständig sökväg till en fil.")
        if varde and ".." in os.path.normpath(varde).split(os.sep):
            raise ValueError("Sökvägen får inte innehålla ..")
    elif nyckel == "backup_fjarr":
        # Får inte börja med "-": värdet ges till rclone som argument och ska aldrig kunna läsas som en flagga.
        if varde and not re.fullmatch(r"^[A-Za-z0-9_.][A-Za-z0-9_.-]*:[^\s]*$", varde):
            raise ValueError("Skriv molntjänsten som namn:mapp, till exempel gdrive-krypterad:diarium.")
    elif nyckel == "backup_mottagare":
        if varde:
            # Bara formatet: tomt, 8-40 hex-tecken eller e-postliknande
            om_hex = re.fullmatch(r"[0-9a-fA-F]{8,40}", varde)
            om_mail = re.fullmatch(r"[^\s@-][^\s@]*@[^\s@]+\.[^\s@]+", varde)
            if not (om_hex or om_mail):
                raise ValueError("Skriv nyckelns fingeravtryck (hex) eller e-postadressen.")
    return varde


def spara(conn, nyckel, varde, aktor_id):
    """Spara en inställning. Validerar, loggar och sparar."""
    varde = validera(nyckel, varde)
    gammal = _tabell(conn, nyckel)
    if gammal is not None and gammal.strip() == varde:
        return varde

    # Filsystem- och GPG-kontroller
    if nyckel == "backup_mapp":
        try:
            os.makedirs(varde, exist_ok=True)
        except PermissionError as e:
            raise ValueError(f"Servern kan inte skriva i {varde}. Välj en annan mapp eller be IT ge servern rätt att skriva där.") from e
        if not os.access(varde, os.W_OK):
            raise ValueError(f"Servern kan inte skriva i {varde}. Välj en annan mapp eller be IT ge servern rätt att skriva där.")
    elif nyckel == "export_mapp":
        if varde:
            try:
                os.makedirs(varde, exist_ok=True)
            except PermissionError as e:
                raise ValueError(f"Servern kan inte skriva i {varde}. Välj en annan mapp eller be IT ge servern rätt att skriva där.") from e
            if not os.access(varde, os.W_OK):
                raise ValueError(f"Servern kan inte skriva i {varde}. Välj en annan mapp eller be IT ge servern rätt att skriva där.")
    elif nyckel == "gallringsjournal":
        if varde:
            mapp = os.path.dirname(varde)
            try:
                os.makedirs(mapp, exist_ok=True)
            except PermissionError as e:
                raise ValueError(f"Servern kan inte skriva i {mapp}. Välj en annan mapp eller be IT ge servern rätt att skriva där.") from e
            if not os.access(mapp, os.W_OK):
                raise ValueError(f"Servern kan inte skriva i {mapp}. Välj en annan mapp eller be IT ge servern rätt att skriva där.")
    elif nyckel == "backup_mottagare":
        if varde:
            # Kontrollera att nyckeln finns
            try:
                r = subprocess.run(
                    ["gpg", "--batch", "--list-keys", "--with-colons", "--", varde],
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
    """Testa att man kan nå molnmålet. Mappen skapas först om den inte finns (förut misslyckades testet före den
    första kopian, med "directory not found")."""
    rc, text = _rclone(["mkdir", "--", fjarr])
    if rc != 0:
        return {"ok": False, "text": text[-500:] if text else "Molntjänsten svarade inte."}
    rc, text = _rclone(["lsf", "--max-depth", "1", "--", fjarr])
    if rc == 0:
        return {"ok": True, "text": "Kontakt med molntjänsten."}
    return {"ok": False, "text": text[-500:] if text else "Molntjänsten svarade inte."}


# Listning av kopior och exporter (med cachad mappstorlek: analysen 2026-11-02, 3.3)
_STORLEK_CACHE = {}  # (realpath, mtime_ns) -> bytes


def _berakna_mapp_storlek(p):
    storlek = 0
    for rot, _, filer in os.walk(p):
        for f in filer:
            fp = os.path.join(rot, f)
            try:
                storlek += os.path.getsize(fp)
            except OSError:
                pass
    return storlek


def _ladda_sparade_storlekar(conn):
    try:
        rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'paket_storlekar'").fetchone()
        data = json.loads(rad[0]) if rad and rad[0] else {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _spara_mapp_storlek(conn_eller_db, p):
    """Beräkna och spara storleken för en färdig kopia/export/earkiv-mapp i installning.paket_storlekar."""
    if not p or not os.path.isdir(p):
        return 0
    try:
        nyckel = os.path.realpath(p)
        mtime = os.stat(p).st_mtime_ns
    except OSError:
        return 0
    storlek = _berakna_mapp_storlek(p)
    _STORLEK_CACHE[(nyckel, mtime)] = storlek
    stang = isinstance(conn_eller_db, str)
    if stang:
        from .db import connect
        conn = connect(conn_eller_db)
    else:
        conn = conn_eller_db
    try:
        sparade = _ladda_sparade_storlekar(conn)
        sparade[nyckel] = [mtime, storlek]
        # Rensa poster som inte längre finns kvar på disk.
        sparade = {k: v for k, v in sparade.items() if os.path.exists(k)}
        with conn:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('paket_storlekar', ?)",
                         (json.dumps(sparade, ensure_ascii=False),))
    finally:
        if stang:
            conn.close()
    return storlek


def _mapp_storlek(p, sparade):
    try:
        nyckel = os.path.realpath(p)
        mtime = os.stat(p).st_mtime_ns
    except OSError:
        return 0
    if (nyckel, mtime) in _STORLEK_CACHE:
        return _STORLEK_CACHE[(nyckel, mtime)]
    post = sparade.get(nyckel)
    if isinstance(post, list) and len(post) == 2 and post[0] == mtime and isinstance(post[1], int):
        _STORLEK_CACHE[(nyckel, mtime)] = post[1]
        return post[1]
    storlek = _berakna_mapp_storlek(p)
    _STORLEK_CACHE[(nyckel, mtime)] = storlek
    return storlek


def _db_path(conn):
    return conn.execute("PRAGMA database_list").fetchone()[2]


def _kontroll(mapp, db_path):
    """(ok, nyckel) för en kopia i huset utan att läsa om filerna: ok ur KONTROLL.json (kontrollen när kopian togs),
    nyckel ur signatur.status (plan 2026-12-11_nyckelstatus_och_namngivna_elever, N2 och 1.2–1.3). Annars syns en kopia
    som inte går att läsa tillbaka här först när någon försöker återställa."""
    try:
        with open(os.path.join(mapp, "KONTROLL.json"), encoding="utf-8") as f:
            ok = json.load(f).get("ok")
    except (OSError, ValueError):
        ok = None
    return ok, signatur.status(mapp, db_path)


def senaste_kopians_nyckel(conn):
    """Nyckelstatus för den senaste kopian i huset (N3), eller None. Läser bara en kopia: Idag ska vara snabb."""
    mapp = varde(conn, "backup_mapp")
    senaste = sakerhetskopia.senaste_kopia(mapp) if mapp else None
    return _kontroll(senaste, _db_path(conn))[1] if senaste and os.path.isdir(senaste) else None


def kopior(conn):
    """Säkerhetskopiorna i backup_mapp, nyast först."""
    mapp = varde(conn, "backup_mapp")
    if not mapp or not os.path.exists(mapp):
        return []
    sparade = _ladda_sparade_storlekar(conn)
    db_path = _db_path(conn)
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
            storlek = _mapp_storlek(p, sparade)
            ok, nyckel = _kontroll(p, db_path)
            resultat.append({"namn": namn, "sokvag": p, "typ": "KOPIA", "tid": iso,
                            "storlek": storlek, "ok": ok, "nyckel": nyckel})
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
    sparade = _ladda_sparade_storlekar(conn)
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
            storlek = _mapp_storlek(p, sparade)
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
        elif namn.startswith("utdrag-") and namn.endswith((".zip", ".xlsx")) and os.path.isfile(p):
            try:
                mtime, storlek = os.path.getmtime(p), os.path.getsize(p)
            except OSError:
                mtime, storlek = 0, 0
            tid = datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            m = re.match(r"utdrag-[^-]+-\d\d-\d\dT\d+-(\d{4}-\d\d-\d\d)-(\d{4}-\d\d-\d\d)-(maskat|omaskat)\.", namn)
            resultat.append({"namn": namn, "sokvag": p, "typ": "UTDRAG", "tid": tid, "storlek": storlek, "ok": None,
                             "period": f"{m[1]} – {m[2]}" if m else "", "maskat": bool(m) and m[3] == "maskat",
                             "excel": namn.endswith(".xlsx")})
        elif namn.startswith("autodiarium-") and not namn.endswith(".tmp") and os.path.isdir(p):
            typ = "EARKIV"
            try:
                mtime = os.path.getmtime(p)
            except OSError:
                mtime = 0
            tid = datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            storlek = _mapp_storlek(p, sparade)
            resultat.append({"namn": namn, "sokvag": p, "typ": typ, "tid": tid,
                            "storlek": storlek, "ok": None})
    resultat.sort(key=lambda k: k["tid"], reverse=True)
    return resultat


import json
import threading
import time
import fcntl
import tempfile
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import sakerhetskopia
from . import export
from . import signatur
from . import earkiv

JOBBTYPER = {"KOPIA": "Ta en kopia", "PROVLAS": "Provläs en kopia", "EXPORT": "Gör en export",
             "EARKIV": "Gör ett arkivpaket", "RENSA": "Ta bort gamla kopior", "TESTA_MOLN": "Testa molntjänsten",
             "ATERSTALL": "Återställ diariet från en kopia", "UTDRAG": "Gör ett utdrag för en period"}

_kor_lock = threading.Lock()
_schema_trad_startad = False


def _uppdatera(db_path, jobb_id, **falt):
    """Uppdatera ett jobb och spara."""
    from .db import connect
    conn = connect(db_path)
    try:
        uppsattningar = ", ".join(f"{k} = ?" for k in falt)
        rad = tuple(falt[k] for k in falt) + (jobb_id,)
        conn.execute(f"UPDATE jobb SET {uppsattningar} WHERE id = ?", rad)
        conn.commit()
    finally:
        conn.close()


def starta_jobb(db_path, store, typ, args=None, startad_av="?", vanta=False, nu=None):
    """Starta ett jobb. Om samma typ redan väntar eller körs returneras dess id."""
    if typ not in JOBBTYPER:
        raise ValueError("Okänt jobb.")
    from .db import connect
    conn = connect(db_path)
    try:
        # Kontrollera och lägg in i samma låsta transaktion: annars kan två samtidiga anrop båda se "inget jobb"
        # och skapa två (granskningen 2026-12-16, fynd 3).
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        rad = conn.execute("SELECT id FROM jobb WHERE typ = ? AND status IN ('VANTAR', 'KOR') ORDER BY id DESC LIMIT 1",
                          (typ,)).fetchone()
        if rad:
            conn.rollback()
            return rad[0]
        # Skapa nytt jobb
        if nu is not None:
            skapad_at = nu.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            skapad_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        args_json = json.dumps(args or {}, ensure_ascii=False)
        jobb_id = conn.execute(
            "INSERT INTO jobb (typ, status, skapad_at, startad_av, args) VALUES (?, 'VANTAR', ?, ?, ?)",
            (typ, skapad_at, startad_av, args_json)).lastrowid
        conn.commit()
    finally:
        conn.close()
    if vanta:
        _kor(db_path, store, jobb_id)
    else:
        t = threading.Thread(target=_kor, args=(db_path, store, jobb_id), daemon=True)
        t.start()
    return jobb_id


def jobb(conn, jobb_id):
    """Hämta ett jobb med id."""
    r = conn.execute("SELECT * FROM jobb WHERE id = ?", (jobb_id,)).fetchone()
    if r is None:
        return None
    ut = dict(r)
    try:
        ut["args"] = json.loads(ut["args"]) if ut["args"] else None
    except (json.JSONDecodeError, TypeError):
        ut["args"] = None
    try:
        ut["resultat"] = json.loads(ut["resultat"]) if ut["resultat"] else None
    except (json.JSONDecodeError, TypeError):
        ut["resultat"] = None
    ut["namn"] = JOBBTYPER.get(ut["typ"], ut["typ"])
    return ut


def aktivt_jobb(conn):
    """Senaste jobbet som väntar eller körs."""
    r = conn.execute("SELECT * FROM jobb WHERE status IN ('VANTAR', 'KOR') ORDER BY id DESC LIMIT 1").fetchone()
    if r is None:
        return None
    ut = dict(r)
    try:
        ut["args"] = json.loads(ut["args"]) if ut["args"] else None
    except (json.JSONDecodeError, TypeError):
        ut["args"] = None
    try:
        ut["resultat"] = json.loads(ut["resultat"]) if ut["resultat"] else None
    except (json.JSONDecodeError, TypeError):
        ut["resultat"] = None
    ut["namn"] = JOBBTYPER.get(ut["typ"], ut["typ"])
    return ut


def senaste_jobb(conn, antal=10):
    """Senaste jobben."""
    rader = conn.execute("SELECT * FROM jobb ORDER BY id DESC LIMIT ?", (antal,)).fetchall()
    ut = []
    for r in rader:
        d = dict(r)
        try:
            d["args"] = json.loads(d["args"]) if d["args"] else None
        except (json.JSONDecodeError, TypeError):
            d["args"] = None
        try:
            d["resultat"] = json.loads(d["resultat"]) if d["resultat"] else None
        except (json.JSONDecodeError, TypeError):
            d["resultat"] = None
        d["namn"] = JOBBTYPER.get(d["typ"], d["typ"])
        ut.append(d)
    return ut


def _kor(db_path, store, jobb_id):
    """Kör ett jobb. Bara ett i taget, även mellan processer."""
    global _kor_lock
    lockfil = open(db_path + ".jobb.lock", "a")
    try:
        _kor_lock.acquire()
        fcntl.flock(lockfil.fileno(), fcntl.LOCK_EX)
        try:
            _kor_innen(db_path, store, jobb_id)
        except Exception as e:
            _uppdatera(db_path, jobb_id, status="FEL", klar_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        fel=str(e))
    finally:
        fcntl.flock(lockfil.fileno(), fcntl.LOCK_UN)
        lockfil.close()
        _kor_lock.release()


def _kor_innen(db_path, store, jobb_id):
    """Jobbets kropp, när låset är taget."""
    from .db import connect
    conn = connect(db_path)
    try:
        j = dict(conn.execute("SELECT * FROM jobb WHERE id = ?", (jobb_id,)).fetchone())
        if j["status"] == "KOR":
            return  # redan kört
        typ = j["typ"]
        args = json.loads(j["args"]) if j["args"] else {}
        nu_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn.execute("UPDATE jobb SET status = 'KOR', startad_at = ? WHERE id = ?", (nu_str, jobb_id))
        conn.commit()
        # Kör jobbet
        if typ == "KOPIA":
            _jobb_kopia(db_path, store, jobb_id, args)
        elif typ == "PROVLAS":
            _jobb_provlas(db_path, store, jobb_id, args)
        elif typ == "EXPORT":
            _jobb_export(db_path, store, jobb_id, args)
        elif typ == "EARKIV":
            _jobb_earkiv(db_path, store, jobb_id, args)
        elif typ == "RENSA":
            _jobb_rensa(db_path, store, jobb_id, args)
        elif typ == "TESTA_MOLN":
            _jobb_testa_moln(db_path, store, jobb_id, args)
        elif typ == "ATERSTALL":
            _jobb_aterstall(db_path, store, jobb_id, args, j["startad_av"])
        elif typ == "UTDRAG":
            _jobb_utdrag(db_path, store, jobb_id, args, j["startad_av"])
        else:
            raise ValueError("Okänd jobbtyp.")
    finally:
        conn.close()


def _steg(db_path, jobb_id, text):
    """Uppdatera stegfältet och spara."""
    _uppdatera(db_path, jobb_id, steg=text)


def _klar(db_path, jobb_id, resultat):
    """Markera jobbet som klart."""
    nu_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _uppdatera(db_path, jobb_id, status="KLAR", klar_at=nu_str,
                resultat=json.dumps(resultat, ensure_ascii=False))


def _jobb_kopia(db_path, store, jobb_id, args):
    """Ta en kopia av diariet."""
    from .db import connect
    conn = connect(db_path)
    try:
        mapp = varde(conn, "backup_mapp")
        if not mapp:
            raise ValueError("Välj först var kopiorna ska sparas (Säkerhetskopia → Inställningar).")
        skicka = varde(conn, "backup_skicka")
        fjarr = varde(conn, "backup_fjarr")
        mottagare = varde(conn, "backup_mottagare")
        dagar = varde(conn, "backup_dagar")
    finally:
        conn.close()

    _steg(db_path, jobb_id, "Tar en kopia av databasen och filerna")
    kopia, res = sakerhetskopia.ta_kopia(db_path, store, mapp)
    if not res["ok"]:
        raise OSError(f"Kopian blev inte hel: {'; '.join(res['fel'][:3])}")
    _spara_mapp_storlek(db_path, kopia)
    resultat = {"kopia": os.path.basename(kopia), "ok": res["ok"], "antal_filer": res["antal_filer"]}

    if skicka == "1" and fjarr and mottagare:
        _steg(db_path, jobb_id, "Krypterar kopian")
        blob = sakerhetskopia.gor_blob(kopia, mottagare=mottagare)
        _steg(db_path, jobb_id, "Skickar till molnet")
        sakerhetskopia.ladda_upp(blob, fjarr)
        sakerhetskopia._logga_atgard(db_path, "EXPORT", "uppladdning", {"blob": os.path.basename(blob), "fjarr": fjarr})
        resultat["blob"] = os.path.basename(blob)
        resultat["skickad_till"] = fjarr
    elif skicka == "1":
        resultat["varning"] = "Kopian skickades inte utanför huset: välj molntjänst och nyckel."

    _steg(db_path, jobb_id, "Tar bort gamla kopior")
    borttagna = sakerhetskopia.rensa(mapp, int(dagar), fjarr or None) + _rensa_paket(db_path, int(dagar))
    sakerhetskopia._logga_atgard(db_path, "DELETE", "rensning", {"borttagna": borttagna, "dagar": dagar})
    resultat["borttagna"] = borttagna
    _klar(db_path, jobb_id, resultat)


def _jobb_provlas(db_path, store, jobb_id, args):
    """Provläs en kopia."""
    from .db import connect
    conn = connect(db_path)
    try:
        mapp = varde(conn, "backup_mapp")
    finally:
        conn.close()

    kopia_namn = args.get("kopia")
    if kopia_namn:
        # Kontrollera att den finns i listan
        conn = connect(db_path)
        try:
            if not any(k["namn"] == kopia_namn and k["typ"] == "KOPIA" for k in kopior(conn)):
                raise ValueError("Kopian finns inte.")
        finally:
            conn.close()
        kopia_path = os.path.join(mapp, kopia_namn)
    else:
        kopia_path = sakerhetskopia.senaste_kopia(mapp)
        if kopia_path is None:
            raise ValueError("Det finns ingen kopia att provläsa. Ta en kopia först.")

    _steg(db_path, jobb_id, "Läser tillbaka kopian och kontrollerar den")
    res = sakerhetskopia.provlas(kopia_path, db_path)
    resultat = dict(res)
    if not res["ok"]:
        raise OSError("Provläsningen misslyckades: " + "; ".join(res["fel"][:3]))
    _klar(db_path, jobb_id, resultat)


def _jobb_export(db_path, store, jobb_id, args):
    """Gör en export."""
    from .db import connect
    conn = connect(db_path)
    try:
        exp_mapp = export_mapp(conn)
        if not exp_mapp:
            raise ValueError("Välj först var exporterna ska sparas (Säkerhetskopia → Inställningar).")
        mottagare = varde(conn, "backup_mottagare")
    finally:
        conn.close()

    _steg(db_path, jobb_id, "Gör exporten")
    path = export.exportera(db_path, store, exp_mapp,
                            krypterad=bool(args.get("krypterad", True)),
                            mottagare=mottagare or None)
    if os.path.isdir(path):
        _spara_mapp_storlek(db_path, path)
    resultat = {"sokvag": path, "namn": os.path.basename(path)}
    _klar(db_path, jobb_id, resultat)


def _jobb_earkiv(db_path, store, jobb_id, args):
    """Gör ett arkivpaket."""
    from .db import connect
    conn = connect(db_path)
    try:
        exp_mapp = export_mapp(conn)
        if not exp_mapp:
            raise ValueError("Välj först var arkivpaketen ska sparas (Säkerhetskopia → Inställningar).")
    finally:
        conn.close()

    _steg(db_path, jobb_id, "Bygger arkivpaketet")
    path = earkiv.skapa_sip(db_path, store, exp_mapp, ar=args.get("ar"), pdfa=args.get("pdfa", True),
                           fran=args.get("fran"), till=args.get("till"))
    if os.path.isdir(path):
        _spara_mapp_storlek(db_path, path)
    _steg(db_path, jobb_id, "Kontrollerar paketet med de officiella verktygen")
    officiell = earkiv.officiell_validering(path)
    resultat = {"sokvag": path, "namn": os.path.basename(path), "officiell": officiell}
    _klar(db_path, jobb_id, resultat)


def _jobb_utdrag(db_path, store, jobb_id, args, startad_av):
    """Gör ett utdrag för en period, med eller utan maskning (utdrag.py, användaren 2026-11-02)."""
    from .db import connect
    from . import utdrag
    conn = connect(db_path)
    try:
        exp_mapp = export_mapp(conn)
        if not exp_mapp:
            raise ValueError("Välj först var exporterna ska sparas (Säkerhetskopia → Inställningar).")
    finally:
        conn.close()
    _steg(db_path, jobb_id, "Gör utdraget" + (" och maskar" if args.get("maskning", True) else ""))
    path = utdrag.skapa(db_path, store, exp_mapp, args["fran"], args["till"], maskning=args.get("maskning", True),
                        format_=args.get("format", "paket"), aktor_id=startad_av, anledning=args.get("anledning"))
    _klar(db_path, jobb_id, {"sokvag": path, "namn": os.path.basename(path)})


def _rensa_paket(db_path, dagar):
    """Ta bort exporter, utdrag och arkivpaket som är äldre än `dagar`. De har kvar det som har gallrats i diariet, och
    togs förut aldrig bort (beslut av användaren 2026-12-23, SK3). Returnerar namnen."""
    from .db import connect
    gransen = (datetime.now(timezone.utc) - timedelta(days=min(max(dagar, 7), 3650))).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = connect(db_path)
    try:
        gamla = [e["namn"] for e in exporter(conn) if e["tid"] < gransen]
        for namn in gamla:
            ta_bort_paket(conn, namn)
        return gamla
    finally:
        conn.close()


def _jobb_rensa(db_path, store, jobb_id, args):
    """Ta bort gamla kopior."""
    from .db import connect
    conn = connect(db_path)
    try:
        mapp = varde(conn, "backup_mapp")
        fjarr = varde(conn, "backup_fjarr")
        dagar = varde(conn, "backup_dagar")
    finally:
        conn.close()

    _steg(db_path, jobb_id, "Tar bort gamla kopior")
    borttagna = sakerhetskopia.rensa(mapp, int(dagar), fjarr or None) + _rensa_paket(db_path, int(dagar))
    resultat = {"borttagna": borttagna}
    _klar(db_path, jobb_id, resultat)


def _jobb_testa_moln(db_path, store, jobb_id, args):
    """Testa molntjänsten."""
    from .db import connect
    conn = connect(db_path)
    try:
        fjarr = varde(conn, "backup_fjarr")
    finally:
        conn.close()

    if not fjarr:
        raise ValueError("Välj först en molntjänst.")
    _steg(db_path, jobb_id, "Testar molntjänsten")
    res = testa_molnet(fjarr)
    if not res["ok"]:
        raise OSError(res["text"])
    _klar(db_path, jobb_id, res)


_ATKOMST = ("anvandare", "anvandare_roll", "session", "betrodd_webblasare", "aktivering", "inlogg_steg2", "jobb")


def _las_atkomst(conn):
    """Kontona, inloggningarna, jobben, de skyddade personuppgifterna och de öppna hämtlänkarna som gäller nu."""
    ut = {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t}")] for t in _ATKOMST}
    ut["person"] = [dict(r) for r in conn.execute("SELECT id, kalla, extern_id, aktiv, skydd, slutade_at FROM person")]
    from .service import diarium_id
    ut["diarium"] = diarium_id(conn)
    ut["lankar"] = [dict(r) for r in conn.execute("SELECT token, antal FROM utlamning_lank WHERE aterkallad_at IS NULL")]
    return ut


def _satt_atkomst(conn, nu):
    """Sätt det som gäller nu (_las_atkomst) i den inlästa kopian: en återställning gäller innehållet, inte vem som får
    logga in. Ett konto som stängdes efter kopian öppnas inte igen, och en elev som har fått skyddade personuppgifter
    behåller markeringen (beslut av användaren 2026-12-23, SK1). Beslutsrätten följer inte med ett nytt konto:
    delegationsbeslutet kan saknas i kopian. Anropas i en transaktion.

    En export från en annan server (flytt till en ny server) har sina egna konton. Då följer bara jobben med, och
    inloggningarna för samma person på samma id."""
    from .service import diarium_id
    def in_i(tabell, rader):
        for r in rader:
            conn.execute(f"INSERT INTO {tabell} ({', '.join(r)}) VALUES ({', '.join('?' * len(r))})", tuple(r.values()))
    conn.execute("PRAGMA defer_foreign_keys = ON")  # en ställföreträdare kan stå efter den hen ersätter
    if diarium_id(conn) != nu["diarium"]:
        namn = {(r["id"], r["namn"]) for r in conn.execute("SELECT id, namn FROM anvandare")}
        samma = {r["id"] for r in nu["anvandare"] if (r["id"], r["namn"]) in namn}
        conn.execute("DELETE FROM jobb")
        in_i("jobb", nu["jobb"])
        in_i("session", [s for s in nu["session"] if s["anvandare_id"] in samma])
        return
    i_kopian = {r["id"]: r for r in conn.execute("SELECT id, far_besluta, delegation_ref FROM anvandare").fetchall()}
    for t in _ATKOMST[1:]:
        conn.execute(f"DELETE FROM {t}")
    for r in nu["anvandare"]:
        gammal = i_kopian.pop(r["id"], None)
        r = {**r, "far_besluta": min(r["far_besluta"], gammal["far_besluta"]) if gammal else 0,
             "delegation_ref": gammal["delegation_ref"] if gammal else None}
        if gammal:
            conn.execute(f"UPDATE anvandare SET {', '.join(k + ' = ?' for k in r)} WHERE id = ?", (*r.values(), r["id"]))
        else:
            in_i("anvandare", [r])
    for i in i_kopian:  # kontot är borttaget
        conn.execute("UPDATE anvandare SET aktiv = 0, far_besluta = 0, epost = NULL, aterhall_epost = NULL, "
                     "losen_hash = NULL, token_hash = NULL WHERE id = ?", (i,))
    for t in _ATKOMST[1:]:
        in_i(t, nu[t])
    conn.executemany("UPDATE person SET aktiv = ?, skydd = ?, slutade_at = ? WHERE id = ? AND kalla = ? AND extern_id IS ?",
                     [(p["aktiv"], p["skydd"], p["slutade_at"], p["id"], p["kalla"], p["extern_id"]) for p in nu["person"]])
    conn.executemany("UPDATE utlamning_lank SET aterkallad_at = NULL, antal = ? WHERE token = ?",
                     [(x["antal"], x["token"]) for x in nu["lankar"]])


def _jobb_aterstall(db_path, store, jobb_id, args, startad_av):
    """Återställ diariet från en kopia."""
    from .db import connect, logg
    conn = connect(db_path)
    try:
        mapp = varde(conn, "backup_mapp")
        if not mapp:
            raise ValueError("Välj först var kopiorna ska sparas (Säkerhetskopia → Inställningar).")
    finally:
        conn.close()

    kopia_namn = args.get("kopia")
    export_namn = args.get("export")  # eller en hel export (användaren 2026-11-02: import i hela systemet)
    if not kopia_namn and not export_namn:
        raise ValueError("Välj en kopia i listan.")

    conn = connect(db_path)
    try:
        kopior_lista = kopior(conn) if kopia_namn else []
        exp = next((e for e in exporter(conn) if e["namn"] == export_namn and e["typ"] in ("EXPORT", "EXPORT_KRYPTERAD")),
                   None) if export_namn else None
    finally:
        conn.close()
    if export_namn:
        if exp is None:
            raise ValueError("Välj en hel export i listan (ett utdrag eller ett arkivpaket går inte att läsa in).")
    else:
        # Kontrollera att kopian finns och är en KOPIA-mapp
        kopia = None
        for k in kopior_lista:
            if k["namn"] == kopia_namn and k["typ"] == "KOPIA":
                kopia = k
                break
        if kopia is None:
            raise ValueError("Välj en kopia i listan. En krypterad kopia kan bara läsas på en dator som har den hemliga nyckeln.")

    # Steg 1: Ta en kopia av diariet som det är nu (för ångra)
    _steg(db_path, jobb_id, "Tar en kopia av diariet som det är nu, så att det går att ångra")
    nu_kopia, nu_res = sakerhetskopia.ta_kopia(db_path, store, mapp)
    if not nu_res["ok"]:
        raise OSError("Kunde inte ta en säkerhetskopia före återställningen.")
    sakerhetskopia_fore = os.path.basename(nu_kopia)
    resultat = {"sakerhetskopia_fore": sakerhetskopia_fore}

    # Steg 2: Läs in den valda kopian eller exporten (exporten kontrolleras mot MANIFEST.sha256 och loggkedjan)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_db = os.path.join(tmp, "d.db")
        if export_namn:
            _steg(db_path, jobb_id, "Kontrollerar och läser in exporten")
            imp = export.importera(exp["sokvag"], tmp_db, store, skriv_over=True, nyckel_db=db_path)
            # Som för en kopia: gallringar och makuleringar efter exporten görs om (säkerhetsgranskningen pass 03).
            # En export utan tid räknas som äldst möjlig, så att hela journalen görs om.
            gallrat, varning = sakerhetskopia.aterspela_journal(tmp_db, store, imp.get("skapad") or "1970-01-01T000000")
            aterlas_res = {"gallrat_igen": gallrat, "varning": varning}
        else:
            _steg(db_path, jobb_id, "Läser in den valda kopian")
            aterlas_res = sakerhetskopia.aterlas(os.path.join(mapp, kopia_namn), tmp_db, store,
                                                 nyckel_db=db_path)
        resultat["gallrat_igen"] = aterlas_res.get("gallrat_igen", [])

        # Steg 3: Spara konton, sessioner och jobb från den levande databasen
        levande_conn = connect(db_path)
        try:
            atkomst = _las_atkomst(levande_conn)
            # Förslagen från AI och besluten om dem är inte handlingar, men de ska finnas kvar
            # (också beslutet att återställa, som annars skulle försvinna med den gamla databasen).
            godk_kol = [r[1] for r in levande_conn.execute("PRAGMA table_info(godkannande)")]
            godkannanden = levande_conn.execute("SELECT * FROM godkannande").fetchall() if godk_kol else []
            # Säkerhetskopians egna inställningar (mapp, tider, molntjänst, nyckel) gäller systemet, inte innehållet.
            # En återställning ska inte flytta kopiorna till en gammal mapp eller byta nyckel.
            # Loggraderna som säger när kopian togs, skickades och provlästes finns bara i den levande loggen
            # (kopian togs före dem). Utan dem skulle läget efter återställningen visa gamla tider.
            senaste_loggar = []
            for kanal in ("sakerhetskopia", "uppladdning", "provlasning"):
                rad = levande_conn.execute(
                    "SELECT ts, aktor_typ, aktor_id, atgard, tabell, rad_id, efter FROM audit_logg WHERE kanal = ? "
                    "ORDER BY id DESC LIMIT 1", (kanal,)).fetchone()
                if rad:
                    senaste_loggar.append((kanal, tuple(rad)))
            behall = list(NYCKLAR) + ["schema_senast", "mcp_token", "mcp_token_extern"]  # nycklarna följer inte med kopian (pass 03)
            # En okrypterad export har inte mejllösenordet (export.py): behåll det som gäller nu.
            smtp = levande_conn.execute("SELECT varde FROM installning WHERE nyckel = 'smtp_pass'").fetchone() \
                if export_namn else None
            backup_inst = levande_conn.execute(
                f"SELECT nyckel, varde FROM installning WHERE nyckel IN ({', '.join('?' * len(behall))})", behall).fetchall()
        finally:
            levande_conn.close()

        # Steg 4: Sätt tillbaka konton, sessioner, jobb och inställningar i den inlästa kopian. Allt görs i kopian,
        # så att ett fel här lämnar diariet orört (slutgranskningen 2026-10-17).
        conn = connect(tmp_db)
        try:
            with conn:
                _satt_atkomst(conn, atkomst)
                for kanal, (ts, aktor_typ, aktor_id, atgard, tabell, rad_id, efter) in senaste_loggar:
                    try:
                        uppg = json.loads(efter) if efter else {}
                    except ValueError:
                        uppg = {}
                    uppg = {**uppg, "ursprunglig_ts": ts, "fore_aterstallning": True}
                    logg(conn, aktor_typ, atgard, tabell, rad_id, kanal=kanal, aktor_id=aktor_id,
                         efter=json.dumps(uppg, ensure_ascii=False))
                behall = list(NYCKLAR) + ["schema_senast", "mcp_token", "mcp_token_extern"]  # nycklarna följer inte med kopian (pass 03)
                conn.execute(f"DELETE FROM installning WHERE nyckel IN ({', '.join('?' * len(behall))})", behall)
                for rad in backup_inst:
                    conn.execute("INSERT INTO installning (nyckel, varde) VALUES (?, ?)", (rad[0], rad[1]))
                if smtp and not conn.execute("SELECT 1 FROM installning WHERE nyckel = 'smtp_pass'").fetchone():
                    conn.execute("INSERT INTO installning (nyckel, varde) VALUES ('smtp_pass', ?)", (smtp[0],))
                if godk_kol:
                    conn.execute("DELETE FROM godkannande")
                    for g in godkannanden:
                        conn.execute(f"INSERT INTO godkannande ({', '.join(godk_kol)}) VALUES ({', '.join('?' * len(godk_kol))})",
                                     tuple(g))
                # Alla andra VANTAR/KOR-jobb -> FEL (säkert)
                conn.execute("UPDATE jobb SET status='FEL', fel='Avbröts av återställningen.' WHERE status IN ('VANTAR', 'KOR') AND id != ?",
                            (jobb_id,))
                # Logga återställningen
                logg(conn, "ANVANDARE" if str(startad_av).isdecimal() else "SYSTEM",
                    "UPDATE", "backup", None,
                    kanal="aterstallning", aktor_id=startad_av,
                    efter=json.dumps({"kopia": kopia_namn or None, "export": export_namn or None,
                                     "sakerhetskopia_fore": sakerhetskopia_fore,
                                     "gallrat_igen": aterlas_res.get("gallrat_igen", [])},
                                    ensure_ascii=False))
        finally:
            conn.close()

        # Steg 5: Kopiera tillbaka till levande databasen, som sista steg och i ett svep
        import sqlite3
        src = sqlite3.connect(tmp_db)
        dst = sqlite3.connect(db_path)
        src.backup(dst)
        src.close()
        dst.close()
        # Nästa återläsning av samma kopia utgår från det som gäller nu.
        from .service import journal_lage
        conn = connect(db_path)
        try:
            journal_lage(conn)
        finally:
            conn.close()

    resultat["kopia" if kopia_namn else "export"] = kopia_namn or export_namn
    _klar(db_path, jobb_id, resultat)



EXPORT_ZIP_MAX_OKOMPRIMERAT = 2 * 1024 * 1024 * 1024  # 2 GB okomprimerat tak för uppladdade zip-exporter
EXPORT_ZIP_MAX_FILER = 50_000


def _packa_upp_zip(kalla, tmp):
    """Packa upp en uppladdad zip-export med skydd mot zip-bomber, symboliska länkar och sökvägsutbrott."""
    import stat
    import zipfile
    from pathlib import PurePosixPath

    rot = os.path.realpath(tmp)
    total = 0
    with zipfile.ZipFile(kalla) as z:
        infos = z.infolist()
        if len(infos) > EXPORT_ZIP_MAX_FILER:
            raise ValueError("Exportfilen innehåller för många filer.")
        for info in infos:
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError("Exportfilen innehåller en otillåten filtyp (symbolisk länk).")
            namn = info.filename.replace("\\", "/")
            delar = PurePosixPath(namn).parts
            if not delar or namn.startswith("/") or any(d in ("..", "/") for d in delar):
                raise ValueError("Exportfilen innehåller en otillåten sökväg.")
            mal = os.path.realpath(os.path.join(rot, *delar))
            if mal != rot and not mal.startswith(rot + os.sep):
                raise ValueError("Exportfilen innehåller en otillåten sökväg.")
            if info.is_dir():
                os.makedirs(mal, exist_ok=True)
                continue
            if info.file_size > EXPORT_ZIP_MAX_OKOMPRIMERAT or total + info.file_size > EXPORT_ZIP_MAX_OKOMPRIMERAT:
                raise ValueError("Exportfilen är för stor när den packas upp.")
            os.makedirs(os.path.dirname(mal), exist_ok=True)
            with z.open(info, "r") as src, open(mal, "wb") as dst:
                while chunk := src.read(65536):
                    total += len(chunk)
                    if total > EXPORT_ZIP_MAX_OKOMPRIMERAT:
                        raise ValueError("Exportfilen är för stor när den packas upp.")
                    dst.write(chunk)


def ta_emot_export(conn, filnamn, kalla, aktor_id):
    """Ta emot en uppladdad export (analysen 2026-11-02, 2.2) och lägg den i exportmappen. Där går den att läsa in som
    en export som gjordes här (Läs in den här exporten: kontroll och en kopia först). En krypterad export
    (export-….tar.gz.gpg) sparas som den är. En okrypterad export kommer som tar.gz (som Ladda ner ger) eller zip med
    mappen export-…; den packas upp och kontrolleras mot MANIFEST.sha256 innan den sparas. Returnerar namnet."""
    import tarfile
    import zipfile
    from .db import logg
    mapp = export_mapp(conn)
    if not mapp:
        raise ValueError("Välj först var kopiorna ska sparas (Säkerhetskopia → Inställningar).")
    os.makedirs(mapp, exist_ok=True)
    namn = os.path.basename(str(filnamn or "").replace("\\", "/"))
    if re.fullmatch(r"export-[\w.-]+\.tar\.gz\.gpg", namn):
        mal = os.path.join(mapp, namn)
        if os.path.exists(mal):
            raise ValueError("Det finns redan en export med det namnet.")
        shutil.copyfile(kalla, mal)
    elif namn.endswith((".tar.gz", ".tgz", ".zip")):
        with tempfile.TemporaryDirectory(dir=mapp, prefix=".uppladdad-") as tmp:
            try:
                if namn.endswith(".zip"):
                    _packa_upp_zip(kalla, tmp)
                else:
                    with tarfile.open(kalla) as t:
                        t.extractall(tmp, filter="data")
            except (zipfile.BadZipFile, tarfile.TarError, OSError) as e:
                raise ValueError(f"Filen gick inte att packa upp ({type(e).__name__}).")
            under = [d for d in os.listdir(tmp) if d.startswith("export-") and os.path.isdir(os.path.join(tmp, d))]
            if len(under) != 1 or not re.fullmatch(r"export-[\w.-]+", under[0]):
                raise ValueError("Filen har ingen mapp export-…: det är inte en hel export.")
            res = export.kontrollera_export(os.path.join(tmp, under[0]))
            if not res["ok"]:
                raise ValueError("Exporten stämmer inte med sina kontrollsummor och sparas inte: " + "; ".join(res["fel"][:3]))
            # Systemadministratören har laddat upp den inloggad, så diariet signerar den (plan 2026-12-11, S4).
            signatur.signera(os.path.join(tmp, under[0]), conn.execute("PRAGMA database_list").fetchone()[2])
            namn = under[0]
            mal = os.path.join(mapp, namn)
            if os.path.exists(mal):
                raise ValueError("Det finns redan en export med det namnet.")
            os.rename(os.path.join(tmp, namn), mal)
            _spara_mapp_storlek(conn, mal)
    else:
        raise ValueError("Välj en export: filen export-….tar.gz från Ladda ner, en zip-fil med mappen export-…, "
                         "eller en krypterad export-….tar.gz.gpg.")
    os.utime(mal)  # sparas lika länge som en export som gjordes här (_rensa_paket), också när paketet är gammalt
    with conn:
        logg(conn, "ANVANDARE", "CREATE", "backup", None, kanal="export", aktor_id=str(aktor_id),
             efter=json.dumps({"namn": namn, "uppladdad": True}))
    return namn


def ta_bort_paket(conn, namn, aktor_id=None):
    """Ta bort ett export- eller arkivpaket. Loggas. Utan aktor_id: den dagliga rensningen (_rensa_paket)."""
    paket_lista = exporter(conn)
    exp = next((e for e in paket_lista if e["namn"] == namn), None)
    if exp is None:
        raise ValueError("Paketet finns inte.")
    sokvag = exp["sokvag"]
    # Gör filerna skrivbara innan borttagning.
    if os.path.isdir(sokvag):
        for root, dirs, files in os.walk(sokvag):
            for f in files:
                fp = os.path.join(root, f)
                try:
                    os.chmod(fp, 0o644)
                except OSError:
                    pass
        shutil.rmtree(sokvag)
    else:
        try:
            os.chmod(sokvag, 0o644)
        except OSError:
            pass
        os.unlink(sokvag)
    from .db import logg
    with conn:
        logg(conn, "ANVANDARE" if aktor_id else "SYSTEM", "DELETE", "backup", None, kanal="export",
             aktor_id=str(aktor_id) if aktor_id else None, efter=json.dumps({"namn": namn}))

# Schemat
SE = ZoneInfo("Europe/Stockholm")


def _senaste_tillfalle(nu, tid, veckodag=None):
    """Senaste tidpunkt <= nu med klockslag tid (och veckodag om angivet)."""
    h, m = map(int, tid.split(":"))
    # Gör nu till lokal tid för att jämföra
    nu_se = nu.astimezone(SE)
    # Bygg ett datum med rätt klockslag samma dag
    kandidat = nu_se.replace(hour=h, minute=m, second=0, microsecond=0)
    # Om klockslaget är i framtiden idag, ta igår
    if kandidat > nu_se:
        kandidat = kandidat - timedelta(days=1)
    if veckodag is not None:
        # Gå bakåt tills rätt veckodag (0=måndag)
        while kandidat.weekday() != veckodag:
            kandidat = kandidat - timedelta(days=1)
    return kandidat


def nasta_tider(conn, nu=None):
    """Nästa tidpunkt för kopia och provläsning."""
    nu = nu or datetime.now(SE)
    if nu.tzinfo is None:
        nu = nu.replace(tzinfo=SE)

    backup_pa = varde(conn, "backup_pa")
    backup_tid = varde(conn, "backup_tid")
    provlas_pa = varde(conn, "provlas_pa")
    provlas_tid = varde(conn, "provlas_tid")
    provlas_dag = varde(conn, "provlas_dag")
    mapp = varde(conn, "backup_mapp")

    ut = {"kopia": None, "provlas": None}

    if backup_pa == "1" and mapp:
        # Nästa kopia: nästa gång backup_tid sker
        h, m = map(int, backup_tid.split(":"))
        nu_se = nu.astimezone(SE)
        kandidat = nu_se.replace(hour=h, minute=m, second=0, microsecond=0)
        if kandidat <= nu_se:
            kandidat = kandidat + timedelta(days=1)
        ut["kopia"] = kandidat

    if provlas_pa == "1" and mapp:
        h, m = map(int, provlas_tid.split(":"))
        veckodag = int(provlas_dag)
        nu_se = nu.astimezone(SE)
        kandidat = nu_se.replace(hour=h, minute=m, second=0, microsecond=0)
        # Gå framåt tills rätt veckodag
        while kandidat.weekday() != veckodag:
            kandidat = kandidat + timedelta(days=1)
        if kandidat <= nu_se:
            kandidat = kandidat + timedelta(days=7)
        ut["provlas"] = kandidat

    return ut


def schema_tick(db_path, store, nu=None, vanta=False):
    """Kör schemat: börjar jobben som ska göras nu."""
    if nu is None:
        nu = datetime.now(SE)
    if nu.tzinfo is None:
        nu = nu.replace(tzinfo=SE)

    startade = []

    # Spara schema_senast
    nu_str = nu.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    from .db import connect
    conn = connect(db_path)
    try:
        with conn:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('schema_senast', ?)",
                        (nu_str,))
    finally:
        conn.close()

    # Kontrollera om kopia behövs
    conn = connect(db_path)
    try:
        backup_pa = varde(conn, "backup_pa")
        backup_tid = varde(conn, "backup_tid")
        mapp = varde(conn, "backup_mapp")
    finally:
        conn.close()

    if backup_pa == "1" and mapp:
        slot = _senaste_tillfalle(nu, backup_tid)
        slot_str = slot.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn = connect(db_path)
        try:
            # Finns det redan ett KOPIA-jobb som skapades efter slot?
            r = conn.execute("SELECT id FROM jobb WHERE typ = 'KOPIA' AND skapad_at >= ? LIMIT 1",
                            (slot_str,)).fetchone()
            if r is None:
                jid = starta_jobb(db_path, store, "KOPIA", {}, "SCHEMA", vanta=vanta, nu=nu)
                startade.append(jid)
        finally:
            conn.close()

    # Kontrollera om provläsning behövs
    conn = connect(db_path)
    try:
        provlas_pa = varde(conn, "provlas_pa")
        provlas_tid = varde(conn, "provlas_tid")
        provlas_dag = varde(conn, "provlas_dag")
        mapp2 = varde(conn, "backup_mapp")
    finally:
        conn.close()

    if provlas_pa == "1" and mapp2:
        slot = _senaste_tillfalle(nu, provlas_tid, int(provlas_dag))
        slot_str = slot.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn = connect(db_path)
        try:
            r = conn.execute("SELECT id FROM jobb WHERE typ = 'PROVLAS' AND skapad_at >= ? LIMIT 1",
                            (slot_str,)).fetchone()
            if r is None:
                jid = starta_jobb(db_path, store, "PROVLAS", {}, "SCHEMA", vanta=vanta, nu=nu)
                startade.append(jid)
        finally:
            conn.close()

    return startade


def _schema_loop(db_path, store):
    """Traden som kör schemat."""
    # Markera gamla fastklossade jobb som FEL
    from .db import connect
    conn = connect(db_path)
    try:
        grans = (datetime.now(timezone.utc) - timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with conn:
            conn.execute("UPDATE jobb SET status='FEL', fel='Avbröts: servern startades om.', klar_at=? WHERE status IN ('VANTAR', 'KOR') AND skapad_at < ?",
                        (datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), grans))
    finally:
        conn.close()

    while True:
        try:
            schema_tick(db_path, store)
        except Exception as e:  # schemat får aldrig dö, men felet ska synas i serverns logg
            print(f"schemat för säkerhetskopian: {e}", file=sys.stderr)
        try:
            from . import lagkallor  # lagwikin kontrolleras mot lagtexten en eller två gånger per år
            lagkallor.schema_tick(db_path)
        except Exception as e:
            print(f"schemat för lagwikin: {e}", file=sys.stderr)
        try:
            from . import epostnotis  # e-post när något väntar, och påminnelse om det försenade (2026-10-24)
            epostnotis.schema_tick(db_path)
        except Exception as e:
            print(f"e-posten om det som väntar: {e}", file=sys.stderr)
        try:
            from . import kalendarium  # påminnelser om översyn och avtal (användaren 2026-10-18)
            kalendarium.schema_tick(db_path)
        except Exception as e:
            print(f"påminnelserna i kalendariet: {e}", file=sys.stderr)
        try:
            from . import diariemapp  # diariemappen på filservern: i en egen tråd, aldrig i tabellen jobb (03-spec §7.3)
            diariemapp.schema_tick(db_path, store)
        except Exception as e:
            print(f"diariemappen: {e}", file=sys.stderr)
        time.sleep(60)


def starta_schema_trad(db_path, store):
    """Starta schematraden. Returnerar False om DIARIUM_SCHEMA=0."""
    global _schema_trad_startad
    if os.environ.get("DIARIUM_SCHEMA") == "0":
        return False
    if _schema_trad_startad:
        return True
    _schema_trad_startad = True
    t = threading.Thread(target=_schema_loop, args=(db_path, store), daemon=True)
    t.start()
    return True


def schema_kor(conn, nu=None):
    """Har schemat för kopian och provläsningen gått de senaste fem minuterna? None när inget ska köras (ingen
    mapp, eller både kopian och provläsningen är avstängda). Används av sidan och av /halsa."""
    if not ((varde(conn, "backup_pa") == "1" or varde(conn, "provlas_pa") == "1") and varde(conn, "backup_mapp")):
        return None
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'schema_senast'").fetchone()
    try:
        senast = datetime.strptime(r[0], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False
    return ((nu or datetime.now(timezone.utc)) - senast).total_seconds() <= 300


def oversikt(conn, nu=None):
    """Allt som webbsidan behöver i ett anrop."""
    from . import sakerhetskopia as sk

    status = sk.status(conn, nu)

    varningar = list(status["varningar"])

    conn2 = conn
    mapp = varde(conn2, "backup_mapp")
    backup_skicka = varde(conn2, "backup_skicka")
    fjarr = varde(conn2, "backup_fjarr")
    mottagare = varde(conn2, "backup_mottagare")

    # schema_senast
    r = conn2.execute("SELECT varde FROM installning WHERE nyckel = 'schema_senast'").fetchone()
    schema_senast = r[0] if r else None

    # Extra varningar
    if not mapp:
        varningar.append("Välj var kopiorna ska sparas. Utan det tas ingen kopia.")
    else:
        # Samma disk?
        from .db import db_sokvag
        db_path = db_sokvag()
        try:
            if os.stat(db_path).st_dev == os.stat(mapp).st_dev:
                varningar.append("Kopiorna ligger på samma disk som diariet. Går disken sönder förlorar du båda. Välj en mapp på en annan disk.")
        except OSError:
            pass

    # Schemat körs?
    schema_igang = schema_kor(conn2, nu)
    if schema_igang is False:
        varningar.append("Schemat körs inte: kopian tas inte av sig själv. Starta om webbservern, eller se hjälpen.")
    schema_igang = bool(schema_igang)

    # Uppladdningen: en varning räcker. Är den avstängd, eller saknas molntjänst och nyckel, säger nästa varning det.
    if backup_skicka != "1" or not fjarr or not mottagare:
        varningar = [v for v in varningar if "uppladdning" not in v.lower()]

    # Skickas ut?
    # Varna också när ingen har valt något än (rutan är då av, G40); inte när någon har stängt av det själv.
    eget_val = installningar(conn2)["backup_skicka"]["kalla"] != "standard"
    if (backup_skicka == "1" or not eget_val) and (not fjarr or not mottagare):
        varningar.append("Ingen kopia skickas utanför huset: välj molntjänst och nyckel.")

    # Senaste jobbet misslyckades?
    senaste = senaste_jobb(conn2, 1)
    if senaste and senaste[0]["status"] == "FEL":
        varningar.append(f"Det senaste jobbet misslyckades: {senaste[0]['namn']} – {senaste[0]['fel']}")

    return {
        "kopia": status["kopia"],
        "uppladdning": status["uppladdning"],
        "provlasning": status["provlasning"],
        "varningar": varningar,
        "nasta": nasta_tider(conn2, nu),
        "aktivt_jobb": aktivt_jobb(conn2),
        "senaste_jobb": senaste_jobb(conn2, 10),
        "installningar": installningar(conn2),
        "schema_igang": schema_igang,
        "schema_senast": schema_senast,
    }


def oversikt_json(conn, nu=None):
    """Oversikt som JSON-serialiserbar dict, för MCP och chatten."""
    o = oversikt(conn, nu)

    def _tid(t):
        return t  # _rengor gör om tiderna till lokal tid

    def _rengor(obj):
        """Gör en dict lista JSON-serialiserbar. Alla tider blir svensk lokal tid, så att AI:n inte räknar fel på tidszonen."""
        if isinstance(obj, datetime):
            return (obj.astimezone(SE) if obj.tzinfo else obj).strftime("%Y-%m-%d %H:%M")
        if isinstance(obj, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})", obj):
            try:
                return datetime.fromisoformat(obj.replace("Z", "+00:00")).astimezone(SE).strftime("%Y-%m-%d %H:%M")
            except ValueError:
                return obj
        if isinstance(obj, dict):
            return {k: _rengor(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_rengor(v) for v in obj]
        return obj

    # Skapa en kopia av varje dict i senaste_jobb med bara de fälten vi vill ha
    jobb_ut = []
    for j in o.get("senaste_jobb", [])[:5]:
        res = j.get("resultat") or {}
        if isinstance(res, dict):
            # Kort version av resultatet
            res_kort = {}
            for k, v in res.items():
                if isinstance(v, str) and len(v) > 200:
                    res_kort[k] = v[:200]
                else:
                    res_kort[k] = v
        else:
            res_kort = res
        jobb_ut.append({
            "id": j.get("id"),
            "namn": j.get("namn"),
            "typ": j.get("typ"),
            "status": j.get("status"),
            "skapad_at": _tid(j.get("skapad_at")),
            "klar_at": _tid(j.get("klar_at")),
            "fel": j.get("fel"),
            "resultat": res_kort,
        })

    # installningar: bara värdena
    inst = {}
    for k, v in o.get("installningar", {}).items():
        if isinstance(v, dict):
            inst[k] = v.get("varde", "")
        else:
            inst[k] = v

    ut = {
        "kopia": o.get("kopia"),
        "uppladdning": o.get("uppladdning"),
        "provlasning": o.get("provlasning"),
        "varningar": o.get("varningar", []),
        "nasta": o.get("nasta"),
        "aktivt_jobb": o.get("aktivt_jobb"),
        "senaste_jobb": jobb_ut,
        "installningar": inst,
        "sida": "/sakerhetskopia",
        "hjalp": "/hjalp/handbok/sakerhetskopia",
    }
    # Förslag från AI-agenten som väntar på registratorns godkännande (godkänns bara på sidan).
    try:
        from . import godkannande
        ut["forslag_fran_ai"] = [{"id": g["id"], "beskrivning": g["beskrivning"], "skal": g["skal"],
                                  "skapad_at": g["skapad_at"]} for g in godkannande.vantande(conn)]
    except Exception:  # tabellen saknas i mycket gamla databaser
        ut["forslag_fran_ai"] = []
    return _rengor(ut)
