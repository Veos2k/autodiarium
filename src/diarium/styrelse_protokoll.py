"""Styrelsens protokoll (styrelsens rum S9, docs/plan/2026-12-14_styrelsens_rum.md). Det underskrivna protokollet blir
en upprättad handling i ärendet "Styrelseprotokoll <år>" (IHP 1.1, bevaras). Protokollets paragrafer kopplas till
styrdokumentens beslut: de som styrelsen skrev under i diariet med samma sammanträde kopplas av sig själva, andra för
hand. Registratorn granskar handlingen som vanligt (sekretess, personuppgifter)."""
import json
from datetime import date

from .db import logg
from .service import berakna_bevaras_till, fts_uppdatera, stockholm_now

PROCESS = "1.1"
TYP = "Protokoll och beslut (styrelse, utskott, arbetsgrupper)"
FILTYPER = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
            "application/vnd.oasis.opendocument.text": ".odt"}


class Fel(ValueError):
    """ValueError(fält, text): 400 med X-Fel-Falt."""


def _arende(conn, ar, user):
    """Ärendet "Styrelseprotokoll <år>", som skapas första gången."""
    from .service import arende_skapa
    rubrik = f"Styrelseprotokoll {ar}"
    r = conn.execute("SELECT id FROM arende WHERE rubrik = ? AND typ = 'ARENDE' ORDER BY id LIMIT 1", (rubrik,)).fetchone()
    if r:
        return r[0]
    return arende_skapa(conn, rubrik, typ="ARENDE", process_kod=PROCESS, aktor=("ANVANDARE", str(user["id"])))


def ladda_upp(conn, store, user, sammantrade, data, filnamn, mime, bekraftar):
    """Registrera det underskrivna protokollet. Returnerar protokollets id."""
    from .intake import ingest
    from .service import handling_koppla
    try:
        dag = date.fromisoformat(str(sammantrade or ""))
    except ValueError:
        raise Fel("sammantrade", "Skriv sammanträdets datum.")
    if dag > stockholm_now().date():
        raise Fel("sammantrade", "Sammanträdet kan inte vara senare än i dag.")
    if not data:
        raise Fel("file", "Välj filen med protokollet.")
    if mime not in FILTYPER or (mime == "application/pdf" and not data.startswith(b"%PDF-")):
        raise Fel("file", "Protokollet ska vara en PDF, ett Word-dokument (DOCX eller ODT) eller en bild (JPG eller PNG).")
    if str(bekraftar or "") != "1":
        raise Fel("bekraftar", "Bekräfta att protokollet är justerat och underskrivet.")
    aid = _arende(conn, dag.year, user)
    hid = ingest(conn, store, data, filnamn or f"styrelseprotokoll-{dag.isoformat()}{FILTYPER[mime]}", mime,
                 aktor=("ANVANDARE", str(user["id"])))
    nu = stockholm_now().isoformat()
    beskr = f"Styrelseprotokoll {dag.isoformat()}"
    with conn:
        conn.execute("UPDATE handling SET riktning = 'UPPRATTAD', allman_status = 'ALLMAN', kanal = 'EGEN', inkom_at = NULL, "
                     "upprattad_at = ?, avsandare = 'Styrelsen', beskrivning = ?, process_kod = ?, handlingstyp = ?, "
                     "bevaras_till = ? WHERE id = ?",
                     (nu, beskr, PROCESS, TYP, berakna_bevaras_till(conn, PROCESS, nu, TYP), hid))
        fts_uppdatera(conn, hid, beskr)
    handling_koppla(conn, hid, aid, aktor=("ANVANDARE", str(user["id"])))
    with conn:
        pid = conn.execute("INSERT INTO styrelse_protokoll (sammantrade, handling_id, skapad_at, skapad_av) VALUES (?, ?, ?, ?)",
                           (dag.isoformat(), hid, nu, user["id"])).lastrowid
        # Besluten som styrelsen skrev under i diariet med det här sammanträdet (styrdok_arbete.skriv_under).
        for r in conn.execute("SELECT DISTINCT u.styrdokument_id, u.paragraf FROM styrdok_underskrift u JOIN styrdokument s "
                              "ON s.id = u.styrdokument_id WHERE u.sammantrade = ? AND s.status IN ('GALLER', 'ERSATT')",
                              (dag.isoformat(),)).fetchall():
            conn.execute("INSERT OR IGNORE INTO styrelse_protokoll_beslut (protokoll_id, styrdokument_id, paragraf) "
                         "VALUES (?, ?, ?)", (pid, r[0], r[1]))
        logg(conn, "ANVANDARE", "CREATE", "styrelse_protokoll", pid, aktor_id=str(user["id"]),
             efter=json.dumps({"sammantrade": dag.isoformat(), "handling_id": hid}))
    return pid


def koppla(conn, pid, user, styrdokument_id, paragraf):
    """Koppla ett styrdokuments beslut till en paragraf i protokollet."""
    if not conn.execute("SELECT 1 FROM styrelse_protokoll WHERE id = ?", (pid,)).fetchone():
        raise LookupError("Protokollet finns inte.")
    try:
        sid = int(styrdokument_id)
    except (TypeError, ValueError):
        raise Fel("styrdokument_id", "Välj beslutet.")
    if not conn.execute("SELECT 1 FROM styrdokument WHERE id = ? AND status IN ('GALLER', 'ERSATT')", (sid,)).fetchone():
        raise Fel("styrdokument_id", "Välj ett beslut som är registrerat.")
    paragraf = " ".join(str(paragraf or "").split())
    if not paragraf or len(paragraf) > 20:
        raise Fel("paragraf", "Skriv paragrafen kort, till exempel § 4.")
    with conn:
        conn.execute("INSERT OR REPLACE INTO styrelse_protokoll_beslut (protokoll_id, styrdokument_id, paragraf) VALUES (?, ?, ?)",
                     (pid, sid, paragraf))
        logg(conn, "ANVANDARE", "UPDATE", "styrelse_protokoll", pid, aktor_id=str(user["id"]),
             efter=json.dumps({"styrdokument": sid, "paragraf": paragraf}, ensure_ascii=False))


def lista(conn):
    """Protokollen, nyast först, med besluten: [{id, sammantrade, handling_id, beslut: [{nyckel, titel, paragraf}]}]."""
    from . import styrdokument
    ut = []
    for p in conn.execute("SELECT * FROM styrelse_protokoll ORDER BY sammantrade DESC, id DESC").fetchall():
        beslut = [{"nyckel": b["nyckel"], "titel": styrdokument.titel(conn, b["nyckel"]) or b["nyckel"], "paragraf": b["paragraf"]}
                  for b in conn.execute("SELECT s.nyckel, b.paragraf FROM styrelse_protokoll_beslut b JOIN styrdokument s "
                                        "ON s.id = b.styrdokument_id WHERE b.protokoll_id = ? ORDER BY b.paragraf", (p["id"],))]
        ut.append({**dict(p), "beslut": beslut})
    return ut


def beslut_att_koppla(conn):
    """Registrerade styrdokument att välja bland: [(id, text)], nyast först."""
    from . import styrdokument
    return [(r["id"], f"{styrdokument.titel(conn, r['nyckel']) or r['nyckel']} (registrerat {(r['registrerad_at'] or '')[:10]})")
            for r in conn.execute("SELECT id, nyckel, registrerad_at FROM styrdokument WHERE status IN ('GALLER', 'ERSATT') "
                                  "ORDER BY registrerad_at DESC LIMIT 100")]


def for_styrdokument(conn, sid):
    """Protokollet och paragrafen där beslutet om styrdokumentet står, eller None."""
    r = conn.execute("SELECT p.id, p.sammantrade, b.paragraf FROM styrelse_protokoll_beslut b JOIN styrelse_protokoll p "
                     "ON p.id = b.protokoll_id WHERE b.styrdokument_id = ? ORDER BY p.id DESC LIMIT 1", (sid,)).fetchone()
    return dict(r) if r else None


def fil(conn, pid):
    """(sha256, mime, filnamn) för protokollets fil, eller LookupError."""
    r = conn.execute("SELECT f.sha256, f.mime, f.ursprungsnamn FROM styrelse_protokoll p JOIN fil f ON f.handling_id = p.handling_id "
                     "AND f.roll = 'ORIGINAL' WHERE p.id = ? ORDER BY f.id LIMIT 1", (pid,)).fetchone()
    if not r:
        raise LookupError("Protokollet finns inte.")
    return r[0], r[1], r[2]
