"""Personaluppgifter i ärenden bakom Porten (PU1–PU6, docs/plan/2026-12-07_personal_uppgifter_och_foremal.md,
beslut av användaren 2026-12-07).

Personal med enbart skolans e-postadress (utan diarieinloggning) kan tilldelas uppgifter i ärenden (Omhändertaget
föremål, Kränkning, Olycksfall, Skador m.fl.), se en strikt OSL-säker vy under /lamna-in/mina (Att göra + Historik),
få påminnelser via e-post (alltid utan elevnamn och känslig text) och klarmarkera med valfri kort anteckning som
diarieförs som en UPPRATTAD handling i ärendet.
"""
import json
import re
import sys
import time
from datetime import date, datetime, timedelta

from .service import (
    ARENDE_TYPER,
    ELEVARENDE_TYPER,
    ArendeStangt,
    ar_arbetsdag,
    arende_avsluta,
    arv_fran_arendet,
    fts_uppdatera,
    handling_koppla,
    pdf_fran_markdown,
    rektor_id,
    stockholm_now,
    uppgift_text,
)

MAX_INSTRUKTION = 500
MAX_SVAR = 2000
# En person som är borttagen ur skolregistret ser inte, gör inte och påminns inte om sina uppgifter (säkerhetsgranskningen pass 03).
_AKTIV = "AND NOT EXISTS (SELECT 1 FROM person p WHERE p.id = u.ansvarig_person_id AND p.aktiv = 0) "
_SENAST_PAMINT = [0.0]


def personal_kandidater(conn):
    """Aktiva anställda i skolregistret med giltig e-postadress (aldrig elev@), sorterade efter namn."""
    from . import porten as pt
    ut = []
    for r in conn.execute(
        "SELECT id, namn, epost, titel, enhet FROM person "
        "WHERE aktiv = 1 AND typ = 'PERSONAL' AND COALESCE(TRIM(epost), '') != '' ORDER BY namn, id"
    ).fetchall():
        ep, fel = pt.prova(conn, r["epost"])
        if not fel:
            ut.append({
                "id": r["id"],
                "namn": r["namn"],
                "epost": ep,
                "titel": r["titel"] or "",
                "enhet": r["enhet"] or "",
            })
    return ut


def hitta_personal_med_epost(conn, epost):
    """Slå upp en aktiv personalrad ur person-tabellen utifrån e-postadress (skiftlägesokänsligt)."""
    ep = (epost or "").strip().lower()
    if not ep:
        return None
    r = conn.execute(
        "SELECT id, namn, epost, titel, enhet FROM person WHERE typ = 'PERSONAL' AND lower(epost) = ? ORDER BY aktiv DESC, id LIMIT 1",
        (ep,),
    ).fetchone()
    return dict(r) if r else None


def tolka_personal_ansvarig(conn, raw):
    """Tolka 'person:<id>' eller 'epost:<adress>' -> (epost, person_id, namn). Kastar ValueError vid ogiltig mottagare."""
    from . import eht, porten as pt
    s = str(raw or "").strip()
    if s.startswith("person:"):
        pid_str = s.split(":", 1)[1].strip()
        if not pid_str.isdecimal():
            raise ValueError("Välj vem som ska göra uppgiften.")
        p = conn.execute(
            "SELECT id, typ, aktiv, namn, epost FROM person WHERE id = ?",
            (int(pid_str),),
        ).fetchone()
        if not p or p["typ"] != "PERSONAL" or not p["aktiv"]:
            raise ValueError("Bara aktiv personal kan få en uppgift.")
        ep, fel = pt.prova(conn, p["epost"])
        if fel:
            raise ValueError(fel)
        return ep, p["id"], p["namn"]
    if s.startswith("epost:"):
        raw_ep = s.split(":", 1)[1].strip()
        ep, fel = pt.prova(conn, raw_ep)
        if fel:
            raise ValueError(fel)
        p = hitta_personal_med_epost(conn, ep)
        namn = p["namn"] if p else eht.anmal_namn(conn, ep)
        return ep, (p["id"] if p else None), namn
    raise ValueError("Välj vem som ska göra uppgiften.")


def lagg_till_personal_deltagare(conn, arende_id, epost, person_id=None, namn=None,
                                 aktor=("SYSTEM", None), kanal="arende_deltagare"):
    """Lägg till personalen som deltagare (roll='PERSONAL') i ärendet om den inte redan finns där.
    Loggar alltid utan personnamn (AGENTS.md 5)."""
    from . import eht
    from .db import logg
    ep = (epost or "").strip().lower()
    if person_id is None and ep:
        p = hitta_personal_med_epost(conn, ep)
        if p:
            person_id = p["id"]
            namn = namn or p["namn"]
    namn = " ".join(str(namn or eht.anmal_namn(conn, ep)).split())[:200]
    if not namn:
        return None
    if person_id is not None:
        if conn.execute(
            "SELECT 1 FROM arende_deltagare WHERE arende_id = ? AND roll = 'PERSONAL' AND person_id = ?",
            (arende_id, person_id),
        ).fetchone():
            return None
    if conn.execute(
        "SELECT 1 FROM arende_deltagare WHERE arende_id = ? AND roll = 'PERSONAL' AND lower(namn) = lower(?)",
        (arende_id, namn),
    ).fetchone():
        return None
    nu_iso = stockholm_now().isoformat(timespec="seconds")
    cur = conn.execute(
        "INSERT INTO arende_deltagare (arende_id, roll, namn, enhet, tillagd_av, tillagd_at, person_id) "
        "VALUES (?, 'PERSONAL', ?, NULL, ?, ?, ?)",
        (arende_id, namn, int(aktor[1]) if str(aktor[1] or "").isdigit() else None, nu_iso, person_id),
    )
    logg(
        conn, aktor[0], "CREATE", "arende_deltagare", cur.lastrowid,
        efter=json.dumps({"roll": "PERSONAL", **({"person_id": person_id} if person_id else {})}, ensure_ascii=False),
        kanal=kanal, aktor_id=aktor[1],
    )
    return cur.lastrowid


def _mejla_neutral(epost, amne, brodtext, avsandare="Autodiarium"):
    """Skicka e-post best-effort via eht._mejla (lätt att mocka i tester via anmal_hjalp.falsk_post)."""
    from .eht import _mejla
    try:
        return _mejla(epost, amne, brodtext, avsandare=avsandare)
    except Exception as e:  # noqa: BLE001
        print(f"personal_uppgift mejl: {type(e).__name__}: {e}", file=sys.stderr)
        return str(e)


def uppgift_lagg_till_personal(
    conn,
    arende_id,
    text,
    epost,
    tidsmal_at,
    *,
    person_id=None,
    namn=None,
    instruktion=None,
    mall=None,
    aktor=("SYSTEM", None),
    kanal="arende_uppgift",
    skicka_mejl=True,
    kontrollera_eht_tagen=True,
):
    """Lägg till en uppgift i ärendet till personal bakom Porten (PU3).
    Validerar e-post med porten.prova, lägger till personalen som deltagare och skickar ett OSL-säkert direktmejl."""
    from . import eht, porten as pt
    from .db import logg
    from .eht import _lank

    a = conn.execute("SELECT id, typ, status, arende_nr, tilldelad_id FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if not a:
        raise LookupError("arende")
    if a["status"] == "AVSLUTAD":
        raise ArendeStangt("Ärendet är avslutat.")
    if kontrollera_eht_tagen and a["typ"] in ELEVARENDE_TYPER and not a["tilldelad_id"] and not conn.execute(
        "SELECT 1 FROM arende_uppgift WHERE arende_id = ?", (arende_id,)
    ).fetchone():
        raise ArendeStangt(
            "Ingen har tagit ärendet än. Uppgifterna kommer när någon tar ärendet; lägg till fler uppgifter efter det."
        )

    text = " ".join(str(text or "").split())[:200]
    if not text:
        raise ValueError("Skriv vad som ska göras.")
    tidsmal_at = str(tidsmal_at or "").strip()
    if not tidsmal_at:
        raise ValueError("Ange vilken dag uppgiften ska vara klar.")
    try:
        datetime.strptime(tidsmal_at, "%Y-%m-%d")
    except ValueError:
        raise ValueError("Ange dagen som ÅÅÅÅ-MM-DD.")

    ep, fel = pt.prova(conn, epost)
    if fel:
        raise ValueError(fel)
    if person_id is None:
        p = hitta_personal_med_epost(conn, ep)
        if p:
            person_id = p["id"]
            namn = namn or p["namn"]
    namn = " ".join(str(namn or eht.anmal_namn(conn, ep)).split())[:200]
    instr = " ".join(str(instruktion or "").split())[:MAX_INSTRUKTION] or None
    nu_iso = stockholm_now().isoformat(timespec="seconds")
    skapad_av = int(aktor[1]) if str(aktor[1] or "").isdigit() else None

    with conn:
        cur = conn.execute(
            "INSERT INTO arende_uppgift "
            "(arende_id, text, ansvarig, tidsmal_at, skapad_av, skapad_at, mall, "
            "ansvarig_epost, ansvarig_person_id, ansvarig_namn, instruktion) "
            "VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?)",
            (arende_id, text, tidsmal_at, skapad_av, nu_iso, mall, ep, person_id, namn, instr),
        )
        uid = cur.lastrowid
        lagg_till_personal_deltagare(conn, arende_id, ep, person_id=person_id, namn=namn, aktor=aktor, kanal=kanal)
        # Noll personnamn och ingen fritext i elevärende i audit_logg (AGENTS.md 5).
        logg(
            conn, aktor[0], "CREATE", "arende_uppgift", uid,
            efter=json.dumps({
                "text": "i ärendet" if a["typ"] in ELEVARENDE_TYPER else text,
                "personal": True,
                **({"person_id": person_id} if person_id else {}),
                **({"mall": mall} if mall else {}),
                "tidsmal_at": tidsmal_at,
            }, ensure_ascii=False),
            kanal=kanal, aktor_id=aktor[1],
        )

    if skicka_mejl:
        typ_etikett = ARENDE_TYPER.get(a["typ"], a["typ"])
        mejlfel = _mejla_neutral(
            ep,
            f"Ny uppgift i ärende {a['arende_nr']}",
            f"Hej!\n\nDu har fått en uppgift i ärende {a['arende_nr']} ({typ_etikett}).\n"
            f"Klar senast: {tidsmal_at}.\n\n"
            f"Öppna din sida i Personalingång för att läsa uppgiften och markera den som gjord:\n"
            f"{_lank('/lamna-in/mina')}\n\n"
            "Av hänsyn till sekretessen står inga elevnamn eller detaljer i mejlet.\n",
        )
        if not mejlfel:
            with conn:
                conn.execute("UPDATE arende_uppgift SET ny_notis_at = ? WHERE id = ?", (nu_iso, uid))
    return uid


def _tid_badge(tidsmal_at, idag):
    """Kort tidsindikator för en öppen personaluppgift."""
    if not tidsmal_at:
        return "", ""
    try:
        dag = date.fromisoformat(str(tidsmal_at)[:10])
    except ValueError:
        return "", ""
    diff = (dag - idag).days
    if diff < 0:
        dagar = abs(diff)
        return f"Försenad {dagar} {'dag' if dagar == 1 else 'dagar'}", "badge-varning"
    if diff == 0:
        return "Klar i dag", "badge-vantar"
    if diff == 1:
        return "Klar i morgon", "badge-vantar"
    return f"Klar senast {dag.isoformat()}", ""


_EPOST_TAGG = re.compile(r"\(([^()]*@[^()]*)\)\s*$")
_FOREMAL_RAD = re.compile(r"^\s*[-•*]?\s*Föremål:\s*(.+)$", re.MULTILINE)


def _ar_egen_handling_rad(conn, ep, row):
    """Strikt OSL-ägandekontroll (PU10): sant ENDAST om handlingen tillhör ett ÖPPET ärende,
    inte är gallrad/makulerad/begränsad/spärrad (25 kap. OSL) och faktiskt är inskickad av `ep`."""
    from . import tjanst as tj
    if not ep or not row or not row["arende_id"] or row["arende_status"] != "OPPEN":
        return False
    if row["gallrad_at"] is not None or row["makulerad_at"] is not None or row["begransad_at"] is not None:
        return False
    if tj.niva(row["sekretess_lagrum"], row["arende_typ"]) == tj.SPARRAD:
        return False

    hid = row["id"]
    # A. Svarshandling på en uppgift: endast den som faktiskt klarmarkerade uppgiften äger handlingen.
    svar_r = conn.execute(
        "SELECT klar_av_epost FROM arende_uppgift WHERE svar_handling_id = ? LIMIT 1",
        (hid,),
    ).fetchone()
    if svar_r is not None:
        return (svar_r["klar_av_epost"] or "").strip().lower() == ep

    # B. Inlämnad fil via /lamna-in?val=fil: endast den som lämnade in filen äger handlingen.
    inl_r = conn.execute(
        "SELECT epost FROM inlamning WHERE handling_id = ? LIMIT 1",
        (hid,),
    ).fetchone()
    if inl_r is not None:
        return (inl_r["epost"] or "").strip().lower() == ep

    # C/D. Personalportalen (anmälan, föremål, klagomål, komplettering, uppföljning, bifogad fil).
    if row["kanal"] != "PERSONALPORTAL":
        return False
    uppr = (row["upprattad_av"] or "").strip()
    m = _EPOST_TAGG.search(uppr)
    if m:
        return m.group(1).strip().lower() == ep
    anm = json.loads(row["anmalan_data"] or "{}") if row["anmalan_data"] else {}
    return (anm.get("epost") or "").strip().lower() == ep


def _egen_handling_etikett(beskrivning, arende_typ, lopnr, antal_i_arende, datum):
    """Neutral, kort svensk knapptext utan risk för personuppgifter."""
    b = (beskrivning or "").lower()
    if "återkoppling" in b:
        bas = "Din återkoppling"
    elif "återlämnat" in b:
        bas = "Återlämningsdokumentation"
    elif "komplettering" in b:
        bas = "Din komplettering"
    elif "uppföljning" in b:
        bas = "Din uppföljning"
    elif "tjänsteanteckning" in b or "telefonsamtal" in b:
        bas = "Din tjänsteanteckning"
    elif "bifogad" in b:
        bas = "Din bifogade fil"
    elif arende_typ == "OMHANDERTAGANDE":
        bas = "Din dokumentation"
    elif arende_typ in ("KLAGOMAL_SKOLA", "KLAGOMAL"):
        bas = "Ditt klagomål"
    elif arende_typ in ("KRANKNING", "ORO", "OLYCKA") or "anmälan" in b or "olycksfall" in b:
        bas = "Din anmälan"
    else:
        bas = lopnr or "Din inlämnade handling"
    return f"{bas} ({datum})" if (antal_i_arende > 1 and datum) else bas


def ar_egen_oppen_handling(conn, epost, handling_id):
    """Returnera handling-rad (dict) om `epost` får se den egna handlingen i öppet ärende (PU10), annars None."""
    ep = (epost or "").strip().lower()
    if not ep:
        return None
    row = conn.execute(
        "SELECT h.id, h.arende_id, h.lopnr, h.beskrivning, h.riktning, h.kanal, h.upprattad_av, "
        "h.sekretess_lagrum, h.gallrad_at, h.makulerad_at, h.begransad_at, "
        "a.status AS arende_status, a.typ AS arende_typ, a.arende_nr, a.anmalan_data "
        "FROM handling h JOIN arende a ON a.id = h.arende_id WHERE h.id = ?",
        (handling_id,),
    ).fetchone()
    return dict(row) if _ar_egen_handling_rad(conn, ep, row) else None


def egen_handling_visning(conn, epost, handling_id):
    """Handlingen med sidantal/text för bildvisning bakom Porten (PU10). Returnerar None om obehörig eller avslutat ärende."""
    from . import tjanst as tj
    from .store import get_store
    if not ar_egen_oppen_handling(conn, epost, handling_id):
        return None
    h = dict(conn.execute(
        "SELECT h.id, h.arende_id, h.lopnr, h.beskrivning, h.riktning, "
        "COALESCE(h.inkom_at, h.upprattad_at) AS datum, h.process_kod, p.namn AS process_namn, a.arende_nr "
        "FROM handling h JOIN arende a ON a.id = h.arende_id "
        "LEFT JOIN process p ON p.kod = h.process_kod WHERE h.id = ?",
        (handling_id,),
    ).fetchone())
    h["riktning_namn"] = {"INKOMMEN": "Inkommen", "UPPRATTAD": "Upprättad"}.get(h.get("riktning") or "", h.get("riktning") or "")
    h["oppen_till"] = None
    h["filer"] = []
    store = get_store()
    for f in tj.visningsfiler(conn, handling_id):
        rad = conn.execute("SELECT sha256, mime, extraherad_text FROM fil WHERE id = ?", (f["id"],)).fetchone()
        try:
            sidor = tj._antal_sidor(store.read(rad["sha256"]), rad["mime"])
        except FileNotFoundError:
            continue
        h["filer"].append({**f, "sidor": sidor, "text": None if sidor else (rad["extraherad_text"] or "")})
    return h


def egen_handling_fil(conn, epost, handling_id, fil_id):
    """Filen om den tillhör en egen öppen handling för `epost`; annars None (PU10)."""
    if not ar_egen_oppen_handling(conn, epost, handling_id):
        return None
    return conn.execute(
        "SELECT * FROM fil WHERE id = ? AND handling_id = ? AND roll != 'OCR'",
        (fil_id, handling_id),
    ).fetchone()


def egen_handling_oppnad(conn, handling_id, arende_id):
    """Logga visning av egen handling i audit_logg — alltid utan personnamn och e-postadress (PU10)."""
    from .db import logg
    with conn:
        logg(
            conn, "SYSTEM", "EGEN_HANDLING_OPPNAD", "handling", handling_id,
            kanal="PERSONALPORTAL", efter=json.dumps({"arende_id": arende_id}),
        )


def egna_oppna_handlingar_per_arende(conn, epost):
    """Gruppera alla egna visningsbara handlingar i öppna ärenden per arende_id (samma regel som ar_egen_oppen_handling)."""
    ep = (epost or "").strip().lower()
    if not ep:
        return {}
    rader = conn.execute(
        "SELECT h.id, h.arende_id, h.lopnr, h.beskrivning, h.kanal, h.upprattad_av, "
        "COALESCE(h.inkom_at, h.upprattad_at) AS datum, h.sekretess_lagrum, "
        "h.gallrad_at, h.makulerad_at, h.begransad_at, "
        "a.status AS arende_status, a.typ AS arende_typ, a.anmalan_data "
        "FROM handling h JOIN arende a ON a.id = h.arende_id "
        "WHERE a.status = 'OPPEN' AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND h.begransad_at IS NULL "
        "  AND ("
        "    h.kanal = 'PERSONALPORTAL' "
        "    OR EXISTS (SELECT 1 FROM arende_uppgift u WHERE u.svar_handling_id = h.id AND lower(COALESCE(u.klar_av_epost, '')) = ?) "
        "    OR EXISTS (SELECT 1 FROM inlamning i WHERE i.handling_id = h.id AND lower(COALESCE(i.epost, '')) = ?)"
        "  ) "
        "ORDER BY h.id",
        (ep, ep),
    ).fetchall()
    per_aid = {}
    for r in rader:
        if _ar_egen_handling_rad(conn, ep, r):
            per_aid.setdefault(r["arende_id"], []).append(dict(r))
    ut = {}
    for aid, lista in per_aid.items():
        n = len(lista)
        ut[aid] = [
            {
                "id": h["id"],
                "lopnr": h["lopnr"] or "",
                "datum": (h["datum"] or "")[:10],
                "etikett": _egen_handling_etikett(h["beskrivning"], h["arende_typ"], h["lopnr"], n, (h["datum"] or "")[:10]),
            }
            for h in lista
        ]
    return ut


def _foremal_etikett(conn, anm, egna_handlingar=()):
    """Hämta neutral föremålsetikett (t.ex. Mobiltelefon, Vape, Snus) från anmalan_data eller säkert ur
    den egna dokumentationens rad '- Föremål:' för äldre öppna ärenden (PU9). Aldrig fritextbeskrivningen."""
    etikett = " ".join(str((anm or {}).get("foremal") or "").split())[:80]
    if etikett:
        return etikett
    for h in egna_handlingar[:2]:
        rad = conn.execute(
            "SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll != 'OCR' "
            "AND COALESCE(extraherad_text, '') != '' ORDER BY id LIMIT 1",
            (h["id"],),
        ).fetchone()
        if not rad:
            continue
        m = _FOREMAL_RAD.search(rad["extraherad_text"] or "")
        if m:
            val = " ".join(m.group(1).split())[:80]
            if val and val.lower() != "angivet i redogörelsen":
                return val
    return ""


def _andra_handlingar_per_arende(conn, arende_ids, egna_h):
    """Räkna aktiva, icke-spärrade handlingar i respektive öppet ärende som personalen INTE själv skickat in."""
    from . import tjanst as tj
    ids = sorted({int(i) for i in arende_ids if i})
    if not ids:
        return {}
    egna_ids = {h["id"] for lista in egna_h.values() for h in lista}
    antal = {i: 0 for i in ids}
    q = ",".join("?" * len(ids))
    for r in conn.execute(
        f"SELECT h.id, h.arende_id, h.sekretess_lagrum, a.typ AS arende_typ "
        f"FROM handling h JOIN arende a ON a.id = h.arende_id "
        f"WHERE h.arende_id IN ({q}) AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND h.begransad_at IS NULL",
        ids,
    ).fetchall():
        if r["id"] in egna_ids:
            continue
        if tj.niva(r["sekretess_lagrum"], r["arende_typ"]) == tj.SPARRAD:
            continue
        antal[r["arende_id"]] = antal.get(r["arende_id"], 0) + 1
    return antal


def _typ_etikett(typ):
    """Tydlig svensk ärendetypsetikett på /lamna-in/mina ('Ärende' i stället för nakna 'Allmän')."""
    if typ == "ARENDE":
        return "Ärende"
    return ARENDE_TYPER.get(typ, typ)


def mina_uppgifter(conn, epost):
    """OSL-säkert underlag för /lamna-in/mina (PU5, PU9–PU12): öppna uppgifter, klarmarkerade uppgifter,
    pågående ärenden (med egna öppna handlingar) och historik. Aldrig elevnamn, aldrig obehöriga handlingar,
    aldrig ordet 'AI' i statustexter."""
    from .foremal import ATERLAMNANDE_TEXT
    ep = (epost or "").strip().lower()
    if not ep:
        return {"oppna": [], "klara": [], "pagaende_arenden": [], "avslutade_arenden": [], "egna_arenden": [], "egna_h": {}}
    idag = stockholm_now().date()
    egna_h = egna_oppna_handlingar_per_arende(conn, ep)

    oppna_rader = conn.execute(
        "SELECT u.id, u.arende_id, u.text, u.tidsmal_at, u.mall, u.instruktion, u.skapad_at, "
        "u.paminnelse_at, u.eskalerad_at, a.arende_nr, a.typ, a.anmalan_data "
        "FROM arende_uppgift u JOIN arende a ON a.id = u.arende_id "
        "WHERE lower(u.ansvarig_epost) = ? AND u.klar_at IS NULL AND a.status = 'OPPEN' " + _AKTIV +
        "ORDER BY u.tidsmal_at, u.id",
        (ep,),
    ).fetchall()

    # Kolla vilka ärenden som även har en öppen FOREMAL_VH-uppgift (så läraren kan bocka av båda i ett steg).
    oppna_vh_arenden = {r["arende_id"] for r in oppna_rader if r["mall"] == "FOREMAL_VH"}
    oppna_uppgift_aids = {r["arende_id"] for r in oppna_rader}

    # Egna registrerade eller medverkande ärenden (anmälningar, föremål, klagomål, egna svar/filer) – enbart neutral metadata.
    arende_rader = conn.execute(
        "SELECT a.id, a.arende_nr, a.typ, a.status, a.oppnad_at, a.avslutad_at, a.anmalan_data "
        "FROM arende a "
        "WHERE lower(COALESCE(json_extract(a.anmalan_data, '$.epost'), '')) = ? "
        "   OR EXISTS (SELECT 1 FROM handling h WHERE h.arende_id = a.id AND h.kanal = 'PERSONALPORTAL' "
        "              AND lower(COALESCE(h.upprattad_av, '')) LIKE ?) "
        "   OR EXISTS (SELECT 1 FROM arende_uppgift u WHERE u.arende_id = a.id AND lower(COALESCE(u.klar_av_epost, '')) = ?) "
        "ORDER BY a.id DESC LIMIT 40",
        (ep, f"%({ep})", ep),
    ).fetchall()

    alla_oppna_aids = (
        {r["arende_id"] for r in oppna_rader}
        | {r["id"] for r in arende_rader if r["status"] == "OPPEN"}
        | set(egna_h.keys())
    )
    andra_per_aid = _andra_handlingar_per_arende(conn, alla_oppna_aids, egna_h)

    oppna = []
    for r in oppna_rader:
        anm = json.loads(r["anmalan_data"] or "{}") if r["anmalan_data"] else {}
        tid_text, tid_klass = _tid_badge(r["tidsmal_at"], idag)
        ar_aterlamna = r["mall"] == "FOREMAL_ATERLAMNA"
        egna_docs = egna_h.get(r["arende_id"], [])
        ar_foremal = r["typ"] == "OMHANDERTAGANDE"
        foremal_label = _foremal_etikett(conn, anm, egna_docs) if ar_foremal else ""
        ater_typ = anm.get("aterlamnande") or ""
        har_andra = andra_per_aid.get(r["arende_id"], 0) > 0
        oppna.append({
            "id": r["id"],
            "arende_id": r["arende_id"],
            "arende_nr": r["arende_nr"],
            "typ": r["typ"],
            "typ_text": _typ_etikett(r["typ"]),
            "text": uppgift_text(r["text"]),
            "instruktion": r["instruktion"] or "",
            "tidsmal_at": r["tidsmal_at"] or "",
            "skapad_at": r["skapad_at"] or "",
            "mall": r["mall"] or "",
            "ar_aterlamna": ar_aterlamna,
            "ar_foremal": ar_foremal,
            "foremal": foremal_label,
            "aterlamnande_typ": ater_typ,
            "aterlamnande_text": ATERLAMNANDE_TEXT.get(ater_typ, "") if ar_foremal else "",
            "har_oppen_vh": ar_aterlamna and (r["arende_id"] in oppna_vh_arenden),
            "eskalerad": bool(r["eskalerad_at"]),
            "tid_text": tid_text,
            "tid_klass": tid_klass,
            "egna_handlingar": egna_docs,
            "har_andra_handlingar": har_andra,
            "kan_begara_handlingar": har_andra or (not ar_foremal),
        })

    klara = []
    for r in conn.execute(
        "SELECT u.id, u.arende_id, u.text, u.tidsmal_at, u.mall, u.klar_at, u.svar_text, "
        "a.arende_nr, a.typ, a.status AS arende_status "
        "FROM arende_uppgift u JOIN arende a ON a.id = u.arende_id "
        "WHERE (lower(u.ansvarig_epost) = ? OR lower(u.klar_av_epost) = ?) AND u.klar_at IS NOT NULL "
        "ORDER BY u.klar_at DESC, u.id DESC LIMIT 50",
        (ep, ep),
    ).fetchall():
        klara.append({
            "id": r["id"],
            "arende_nr": r["arende_nr"],
            "typ": r["typ"],
            "typ_text": _typ_etikett(r["typ"]),
            "text": uppgift_text(r["text"]),
            "mall": r["mall"] or "",
            "klar_at": r["klar_at"] or "",
            "svar_text": r["svar_text"] or "",
            "arende_status": r["arende_status"],
        })

    pagaende_arenden = []
    avslutade_arenden = []
    sedda_aid = set()
    for r in arende_rader:
        if r["id"] in sedda_aid:
            continue
        sedda_aid.add(r["id"])
        anm = json.loads(r["anmalan_data"] or "{}") if r["anmalan_data"] else {}
        egna_docs = egna_h.get(r["id"], [])
        ar_foremal = r["typ"] == "OMHANDERTAGANDE"
        foremal_label = _foremal_etikett(conn, anm, egna_docs) if ar_foremal else ""
        har_andra = andra_per_aid.get(r["id"], 0) > 0
        post = {
            "id": r["id"],
            "arende_nr": r["arende_nr"],
            "typ": r["typ"],
            "typ_text": _typ_etikett(r["typ"]),
            "status": r["status"],
            "status_text": "Avslutat" if r["status"] == "AVSLUTAD" else "Pågår",
            "oppnad_at": r["oppnad_at"] or "",
            "avslutad_at": r["avslutad_at"] or "",
            "foremal": foremal_label,
            "egna_handlingar": egna_docs,
            "har_andra_handlingar": har_andra,
            "kan_begara_handlingar": har_andra or (not ar_foremal),
            "har_oppen_uppgift": r["id"] in oppna_uppgift_aids,
        }
        if r["status"] == "OPPEN":
            pagaende_arenden.append(post)
        else:
            avslutade_arenden.append(post)

    return {
        "oppna": oppna,
        "klara": klara,
        "pagaende_arenden": pagaende_arenden,
        "avslutade_arenden": avslutade_arenden,
        "egna_arenden": pagaende_arenden + avslutade_arenden,
        "egna_h": egna_h,
    }


def _notis_handlaggare(conn, u, skal):
    """Skicka notis till ärendets handläggare/ansvarig (eller EHT/ADMIN om ingen ansvarig) när personal klarmarkerat."""
    from .eht import _notis
    aid = u["arende_id"]
    with conn:
        if u["typ"] in ELEVARENDE_TYPER:
            lank = f"/eht/arenden/{aid}#eht-uppgifter"
            if u["tilldelad_id"]:
                roll = (conn.execute("SELECT roll FROM anvandare WHERE id = ?", (u["tilldelad_id"],)).fetchone() or ["EHT"])[0]
                _notis(conn, u["tilldelad_id"], roll, skal, lank)
            else:
                for r in conn.execute("SELECT id FROM anvandare WHERE aktiv = 1 AND roll = 'EHT'").fetchall():
                    _notis(conn, r["id"], "EHT", skal, lank)
        else:
            lank = f"/arenden/{aid}#uppgifter-lista"
            if u["tilldelad_id"]:
                roll = (conn.execute("SELECT roll FROM anvandare WHERE id = ?", (u["tilldelad_id"],)).fetchone() or ["ADMIN"])[0]
                _notis(conn, u["tilldelad_id"], roll, skal, lank)
            else:
                for r in conn.execute("SELECT id FROM anvandare WHERE aktiv = 1 AND roll = 'ADMIN'").fetchall():
                    _notis(conn, r["id"], "ADMIN", skal, lank)


def klarmarkera(conn, store, uppgift_id, epost, svar_text="", vh_informerad=False):
    """Personal klarmarkerar sin egen uppgift bakom Porten (PU2, PU5, PU6).
    - LookupError om uppgiften inte finns eller tillhör någon annan (404).
    - ValueError om uppgiften redan är gjord eller ärendet är avslutat (409).
    - Skapar UPPRATTAD handling för återlämnat föremål eller när anteckning skrivs.
    - Auto-avslutar personalägt OMHANDERTAGANDE-ärende när alla uppgifter är klara."""
    from . import eht
    from .db import logg
    from .intake import ingest

    ep = (epost or "").strip().lower()
    if not ep:
        raise LookupError("uppgift")
    u = conn.execute(
        "SELECT u.*, a.arende_nr, a.typ, a.status AS arende_status, a.tilldelad_id "
        "FROM arende_uppgift u JOIN arende a ON a.id = u.arende_id "
        "WHERE u.id = ? AND lower(COALESCE(u.ansvarig_epost, '')) = ?" + _AKTIV,
        (uppgift_id, ep),
    ).fetchone()
    if not u:
        raise LookupError("Uppgiften finns inte.")
    if u["klar_at"]:
        raise ValueError("Uppgiften är redan markerad som gjord.")
    if u["arende_status"] != "OPPEN":
        raise ValueError("Ärendet är redan avslutat.")

    svar = str(svar_text or "").strip()[:MAX_SVAR]
    nu = stockholm_now()
    nu_iso = nu.isoformat(timespec="seconds")
    namn = u["ansvarig_namn"] or eht.anmal_namn(conn, ep)
    upprattad_av = f"{namn} ({ep})"[:200]
    ar_aterlamna = u["mall"] == "FOREMAL_ATERLAMNA"

    # Skapa UPPRATTAD PDF-handling vid återlämnande (5 kap. 24 § skollagen) eller när personalen skrev en anteckning.
    svar_hid = None
    if ar_aterlamna or svar:
        if ar_aterlamna:
            rubrik = "Dokumentation av återlämnat föremål"
            filnamn = f"aterlamnande_{nu.strftime('%Y-%m-%d')}.pdf"
            md_rader = [
                "# Dokumentation av återlämnat föremål",
                "",
                "Upprättad enligt 5 kap. 23–24 §§ skollagen via Personalingången.",
                "",
                f"- **Ärende:** {u['arende_nr']}",
                f"- **Återlämnat / registrerat:** {nu.strftime('%Y-%m-%d %H.%M')}",
                f"- **Dokumenterat av (personal):** {namn} ({ep})",
            ]
            if vh_informerad:
                md_rader.append("- **Vårdnadshavare informerad:** Ja")
            if svar:
                md_rader += ["", "## Anteckning", "", svar, ""]
            else:
                md_rader += ["", "Föremålet har markerats som återlämnat av personalen.", ""]
        else:
            rubrik = "Återkoppling från personal på uppgift"
            filnamn = f"uppgift_svar_{nu.strftime('%Y-%m-%d')}.pdf"
            md_rader = [
                "# Återkoppling från personal på uppgift",
                "",
                "Upprättad av personal via Personalingången.",
                "",
                f"- **Ärende:** {u['arende_nr']}",
                f"- **Uppgift:** {u['text']}",
                f"- **Klarmarkerad:** {nu.strftime('%Y-%m-%d %H.%M')}",
                f"- **Utförd av (personal):** {namn} ({ep})",
                "",
                "## Redogörelse",
                "",
                svar,
                "",
            ]
        svar_hid = ingest(
            conn, store, pdf_fran_markdown("\n".join(md_rader)), filnamn, "application/pdf",
            aktor=("SYSTEM", None), kanal="PERSONALPORTAL",
        )
        with conn:
            conn.execute(
                "UPDATE handling SET allman_status = 'ALLMAN', riktning = 'UPPRATTAD', upprattad_at = ?, "
                "inkom_at = NULL, kanal = 'PERSONALPORTAL', avsandare = NULL, upprattad_av = ?, "
                "beskrivning = ?, datum_osaker = 0 WHERE id = ?",
                (nu_iso, upprattad_av, rubrik, svar_hid),
            )
            if u["typ"] == "OMHANDERTAGANDE":
                conn.execute(
                    "UPDATE handling SET sekretess_lagrum = ? WHERE id = ?",
                    (json.dumps(["OSL 23:2 st.2"], ensure_ascii=False), svar_hid),
                )
            fts_uppdatera(conn, svar_hid, rubrik)
        handling_koppla(conn, svar_hid, u["arende_id"], aktor=("SYSTEM", None))
        if u["typ"] != "OMHANDERTAGANDE":
            arv_fran_arendet(conn, svar_hid, u["arende_id"])

    with conn:
        # Lås raden atomiskt (klar_at IS NULL) mot dubbla samtidiga klick.
        n = conn.execute(
            "UPDATE arende_uppgift SET klar_at = ?, klar_av = NULL, klar_av_epost = ?, "
            "svar_text = ?, svar_handling_id = ? WHERE id = ? AND klar_at IS NULL",
            (nu_iso, ep, svar or None, svar_hid, uppgift_id),
        ).rowcount
        if not n:
            raise ValueError("Uppgiften är redan markerad som gjord.")
        logg(
            conn, "SYSTEM", "UPDATE", "arende_uppgift", uppgift_id,
            fore=json.dumps({"klar_at": None}, ensure_ascii=False),
            efter=json.dumps({
                "klar_at": nu_iso,
                "personal": True,
                **({"svar_handling_id": svar_hid} if svar_hid else {}),
            }, ensure_ascii=False),
            kanal="PERSONALPORTAL",
        )
        # Om läraren vid återlämnande även kryssade i "Vårdnadshavare har informerats" -> klarmarkera öppen FOREMAL_VH.
        if ar_aterlamna and vh_informerad:
            for vh_row in conn.execute(
                "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'FOREMAL_VH' "
                "AND lower(COALESCE(ansvarig_epost, '')) = ? AND klar_at IS NULL",
                (u["arende_id"], ep),
            ).fetchall():
                conn.execute(
                    "UPDATE arende_uppgift SET klar_at = ?, klar_av = NULL, klar_av_epost = ? WHERE id = ?",
                    (nu_iso, ep, vh_row["id"]),
                )
                logg(
                    conn, "SYSTEM", "UPDATE", "arende_uppgift", vh_row["id"],
                    fore=json.dumps({"klar_at": None}, ensure_ascii=False),
                    efter=json.dumps({"klar_at": nu_iso, "personal": True, "via": "FOREMAL_ATERLAMNA"}, ensure_ascii=False),
                    kanal="PERSONALPORTAL",
                )
        # Om en eskalerad rektorsuppgift fanns för samma föremål som nu återlämnats -> markera den klar med notis.
        if ar_aterlamna:
            for esk_row in conn.execute(
                "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'FOREMAL_ESKALERAD' AND klar_at IS NULL",
                (u["arende_id"],),
            ).fetchall():
                conn.execute(
                    "UPDATE arende_uppgift SET klar_at = ?, klar_av_epost = ? WHERE id = ?",
                    (nu_iso, ep, esk_row["id"]),
                )
                logg(
                    conn, "SYSTEM", "UPDATE", "arende_uppgift", esk_row["id"],
                    fore=json.dumps({"klar_at": None}, ensure_ascii=False),
                    efter=json.dumps({"klar_at": nu_iso, "personal": True, "via": "FOREMAL_ATERLAMNA"}, ensure_ascii=False),
                    kanal="PERSONALPORTAL",
                )

    # Auto-avslut för personalägt OMHANDERTAGANDE när alla uppgifter är klara (och inte POLIS).
    avslutad = False
    if u["typ"] == "OMHANDERTAGANDE":
        kvar = conn.execute(
            "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL",
            (u["arende_id"],),
        ).fetchone()[0]
        ar_polis = bool(conn.execute(
            "SELECT 1 FROM arende_uppgift WHERE arende_id = ? AND mall = 'FOREMAL_POLIS'",
            (u["arende_id"],),
        ).fetchone())
        if kvar == 0 and not ar_polis:
            arende_avsluta(
                conn, u["arende_id"],
                "Omhändertaget föremål återlämnat och dokumenterat av personal.",
                aktor=("SYSTEM", None),
            )
            avslutad = True

    if not avslutad or u["tilldelad_id"]:
        _notis_handlaggare(conn, u, "personal_uppgift_klar")

    return {"id": uppgift_id, "svar_handling_id": svar_hid, "avslutad": avslutad, "arende_nr": u["arende_nr"]}


def _eskalera_foremal_till_rektor(conn, r, nu_iso, anledning_text):
    """Eskalera ett ej återlämnat föremål till rektor: tilldela ärendet, skapa rektorsuppgift, skicka notis & mejl."""
    from .db import logg
    from .eht import _lank, _notis

    aid = r["arende_id"]
    rektor = rektor_id(conn)
    idag = nu_iso[:10]
    with conn:
        if rektor:
            conn.execute(
                "UPDATE arende SET tilldelad_id = COALESCE(tilldelad_id, ?) WHERE id = ?",
                (rektor, aid),
            )
            if not conn.execute(
                "SELECT 1 FROM arende_uppgift WHERE arende_id = ? AND mall = 'FOREMAL_ESKALERAD' AND klar_at IS NULL",
                (aid,),
            ).fetchone():
                cur = conn.execute(
                    "INSERT INTO arende_uppgift (arende_id, text, ansvarig, tidsmal_at, skapad_av, skapad_at, mall) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'FOREMAL_ESKALERAD')",
                    (aid, anledning_text, rektor, idag, rektor, nu_iso),
                )
                logg(
                    conn, "SYSTEM", "CREATE", "arende_uppgift", cur.lastrowid,
                    efter=json.dumps({"mall": "FOREMAL_ESKALERAD", "tidsmal_at": idag}, ensure_ascii=False),
                    kanal="PERSONALPORTAL",
                )
        for bes in conn.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1").fetchall():
            _notis(conn, bes["id"], "BESLUTSFATTARE", "foremal_ej_aterlamnat", f"/arenden/{aid}")
        conn.execute(
            "UPDATE arende_uppgift SET eskalerad_at = ?, paminnelse_at = COALESCE(paminnelse_at, ?) WHERE id = ?",
            (nu_iso, nu_iso, r["id"]),
        )
        logg(
            conn, "SYSTEM", "UPDATE", "arende_uppgift", r["id"],
            efter=json.dumps({"eskalerad_at": nu_iso, "mall": r["mall"]}, ensure_ascii=False),
            kanal="PERSONALPORTAL",
        )
    _mejla_neutral(
        r["ansvarig_epost"],
        f"Rektor har underrättats: omhändertaget föremål ej markerat återlämnat ({r['arende_nr']})",
        f"Hej!\n\nFöremålet i ärende {r['arende_nr']} är ännu inte markerat som återlämnat.\n"
        "Rektorn har nu fått en notis för att följa upp att lagens återlämningsfrist (5 kap. 23 § skollagen) hålls.\n\n"
        f"Har du redan lämnat tillbaka föremålet? Markera det som återlämnat här:\n{_lank('/lamna-in/mina')}\n\n"
        "Av hänsyn till sekretessen står inga elevnamn i mejlet.\n",
        avsandare="Omhändertaget föremål",
    )


def paminn(conn, nu=None, tvinga=False):
    """Påminnelser och eskalering för personaluppgifter bakom Porten (PU4, körs i agent.py högst 1 gång/15 min).
    Returnerar antal skickade påminnelser/eskaleringar."""
    from .eht import _lank
    if not tvinga and time.monotonic() - _SENAST_PAMINT[0] < 900:
        return 0
    _SENAST_PAMINT[0] = time.monotonic()
    nu = nu or stockholm_now()
    idag = nu.date()
    idag_str = idag.isoformat()
    nu_iso = nu.isoformat(timespec="seconds")
    n = 0

    rader = conn.execute(
        "SELECT u.id, u.arende_id, u.text, u.tidsmal_at, u.mall, u.ansvarig_epost, "
        "u.paminnelse_at, u.eskalerad_at, a.arende_nr, a.typ, a.anmalan_data "
        "FROM arende_uppgift u JOIN arende a ON a.id = u.arende_id "
        "WHERE u.ansvarig_epost IS NOT NULL AND u.klar_at IS NULL AND a.status = 'OPPEN' " + _AKTIV +
        "ORDER BY u.tidsmal_at, u.id"
    ).fetchall()

    for r in rader:
        if not r["tidsmal_at"]:
            continue
        try:
            frist = date.fromisoformat(str(r["tidsmal_at"])[:10])
        except ValueError:
            continue
        anm = json.loads(r["anmalan_data"] or "{}") if r["anmalan_data"] else {}
        ater_typ = anm.get("aterlamnande") or ""

        # 1. Omhändertaget föremål — SKOLDAGENS_SLUT (beslut 2026-12-07):
        #    Påminn läraren kl. 16.00 samma dag; eskalera till rektor kl. 08.00 nästa arbetsdag.
        if r["mall"] == "FOREMAL_ATERLAMNA" and ater_typ == "SKOLDAGENS_SLUT":
            if idag == frist and nu.hour >= 16 and not r["paminnelse_at"]:
                fel = _mejla_neutral(
                    r["ansvarig_epost"],
                    f"Påminnelse: markera omhändertaget föremål som återlämnat ({r['arende_nr']})",
                    f"Hej!\n\nDu registrerade ett omhändertaget föremål i ärende {r['arende_nr']} som ska återlämnas "
                    "vid skoldagens slut (5 kap. 23 § skollagen).\n\n"
                    f"Markera föremålet som återlämnat på din sida i Personalingång:\n{_lank('/lamna-in/mina')}\n\n"
                    "Om det inte är markerat som återlämnat i morgon bitti kl. 08.00 underrättas rektorn automatiskt.\n"
                    "Av hänsyn till sekretessen står inga elevnamn i mejlet.\n",
                    avsandare="Omhändertaget föremål",
                )
                if not fel:
                    with conn:
                        conn.execute("UPDATE arende_uppgift SET paminnelse_at = ? WHERE id = ?", (nu_iso, r["id"]))
                    n += 1
            elif idag > frist and ar_arbetsdag(idag) and nu.hour >= 8 and not r["eskalerad_at"]:
                _eskalera_foremal_till_rektor(
                    conn, r, nu_iso,
                    "Följ upp ej återlämnat föremål (skulle återlämnas vid skoldagens slut, 5 kap. 23 § skollagen)",
                )
                n += 1
            continue

        # 2. Omhändertaget föremål — VARDNADSHAVARE (max 4 dagar, beslut 2026-12-07):
        #    Eskalera automatiskt till rektor dag 3–4 (senast 1 dag före lagens 4-dagarsfrist) från kl. 08.00.
        if r["mall"] == "FOREMAL_ATERLAMNA" and ater_typ == "VARDNADSHAVARE":
            if idag >= frist - timedelta(days=1) and nu.hour >= 8 and not r["eskalerad_at"]:
                _eskalera_foremal_till_rektor(
                    conn, r, nu_iso,
                    f"Följ upp omhändertaget föremål före 4-dagarsgränsen (senast {frist.isoformat()}, 5 kap. 23 § skollagen)",
                )
                n += 1
            continue

        # 3. FOREMAL_VH och alla övriga personaluppgifter (Kränkning, Olycksfall, Skador m.fl.):
        #    Daglig påminnelse på arbetsdagar från kl. 08.00 när tidsmal_at <= idag (eller kl. 16.00 dag 1 för FOREMAL_VH).
        senast_dag = str(r["paminnelse_at"] or "")[:10]
        if senast_dag >= idag_str:
            continue
        if r["mall"] == "FOREMAL_VH":
            dags = (idag == frist and nu.hour >= 16) or (idag > frist and ar_arbetsdag(idag) and nu.hour >= 8)
        else:
            dags = idag >= frist and ar_arbetsdag(idag) and nu.hour >= 8
        if not dags:
            continue
        typ_etikett = ARENDE_TYPER.get(r["typ"], r["typ"])
        status_rad = (
            f"Tidsmålet ({frist.isoformat()}) har passerat."
            if idag > frist
            else f"Uppgiften ska vara klar i dag ({frist.isoformat()})."
        )
        fel = _mejla_neutral(
            r["ansvarig_epost"],
            f"Påminnelse: uppgift i ärende {r['arende_nr']}",
            f"Hej!\n\nDu har en öppen uppgift i ärende {r['arende_nr']} ({typ_etikett}). {status_rad}\n\n"
            f"Öppna din sida i Personalingång för att se uppgiften och markera den som gjord:\n"
            f"{_lank('/lamna-in/mina')}\n\n"
            "Av hänsyn till sekretessen står inga elevnamn eller detaljer i mejlet.\n",
        )
        if not fel:
            with conn:
                conn.execute("UPDATE arende_uppgift SET paminnelse_at = ? WHERE id = ?", (nu_iso, r["id"]))
            n += 1
    return n
