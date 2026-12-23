"""Skolregistret när någon slutar (beslut av användaren 2026-12-23, GR1-GR5 i
docs/plan/2026-12-23_elevregister_lasar_och_gallring.md).

Kontaktuppgifterna visas inte när personen har slutat och inte är med i ett öppet elevärende. Uppgifterna tas bort på
sidan Gallring när tiden i den fastställda informationshanteringsplanen har gått ut. Den som är med i ett ärende som
finns kvar har kvar namn, senaste klass och id: två med samma namn blandas inte ihop, och ett registerutdrag är helt.
Vårdnadshavarna följer med sitt sista barn. Läsårets klasslistor (klasslistor.py) bevaras.
"""
from datetime import date

from .ihp import SKOLREGISTER

PROCESS = "3.1"
NAMN, KONTAKT = SKOLREGISTER

_I_ARENDE = ("SELECT person_id FROM arende_deltagare WHERE person_id IS NOT NULL {0} UNION "
             "SELECT ansvarig_person_id FROM arende_uppgift WHERE ansvarig_person_id IS NOT NULL {0}")
_I_OPPET = _I_ARENDE.format("AND arende_id IN (SELECT id FROM arende WHERE status = 'OPPEN')")


def _mangd(conn, sql):
    return {r[0] for r in conn.execute(sql)}


def _barn(conn, pid):
    return [r[0] for r in conn.execute("SELECT elev_id FROM person_vardnadshavare WHERE vh_id = ?", (pid,))]


def _vardnadshavare(conn, pid):
    return [r[0] for r in conn.execute("SELECT vh_id FROM person_vardnadshavare WHERE elev_id = ?", (pid,))]


def kontakt_visas(conn, pid):
    """Behövs personens kontaktuppgifter? Ja för den som går eller arbetar på skolan, och så länge ett elevärende är
    öppet. En vårdnadshavares uppgifter behövs så länge något barns gör det."""
    grupp = _barn(conn, pid) or [pid]
    q = ",".join("?" * len(grupp))
    if conn.execute(f"SELECT 1 FROM person WHERE aktiv = 1 AND id IN ({q})", grupp).fetchone():
        return True
    return bool({pid, *grupp} & _mangd(conn, _I_OPPET))


def tider(conn):
    """{NAMN: år, KONTAKT: år} ur den fastställda planen. None: bevaras. Utan rad i planen saknas nyckeln, och då tas
    inget bort."""
    from . import ihp
    if not ihp.gallande(conn):
        return {}
    ut = {}
    for t in ihp.planens_typer(conn, PROCESS):
        if t.get("namn") in (NAMN, KONTAKT):
            ar = t["bevarande"] if isinstance(t.get("bevarande"), int) else None
            if ar is not None and ar < ihp.MIN_AR and not ihp.har_kommun_stod(conn, PROCESS, t["namn"]):
                ar = ihp.MIN_AR
            ut[t["namn"]] = ar
    return ut


def _passerat(dag, ar, idag):
    d = date.fromisoformat(dag[:10])
    return ar is not None and (d.year + ar, d.month, d.day) <= (idag.year, idag.month, idag.day)


def _hinder(conn, p, oppna, begaran):
    """Varför uppgifterna behövs än, eller None. Vårdnadshavarna räknas med: de försvinner med sitt barn."""
    ids = [p["id"], *_vardnadshavare(conn, p["id"])]
    if oppna & set(ids):
        return "Är med i ett öppet ärende"
    q = ",".join("?" * len(ids))
    stopp = conn.execute(f"SELECT a.arende_nr FROM arende a JOIN arende_deltagare d ON d.arende_id = a.id "
                         f"WHERE a.gallringsstopp_at IS NOT NULL AND d.person_id IN ({q})", ids).fetchone()
    if stopp:
        return f"Gallringsstopp på ärende {stopp[0]}"
    for namn, epost in conn.execute(f"SELECT lower(namn), lower(COALESCE(epost, '')) FROM person WHERE id IN ({q})", ids):
        if any(namn in b or (epost and epost in b) for b in begaran):
            return "Nämns i en öppen begäran"
    return None


def kandidater_och_stoppade(conn, now=None):
    """(kandidater, stoppade): personer som har slutat och vars tid har gått ut. Varje rad: id, typ, namn, klass, titel,
    skydd, slutade_at, allt (hela raden kan tas bort) och för de stoppade hinder."""
    from .service import effektivt_lage, stockholm_now
    now = now or stockholm_now()
    tid = tider(conn)
    if not tid or (effektivt_lage(conn, now) == "FULL" and not conn.execute(
            "SELECT 1 FROM process WHERE kod = ? AND COALESCE(gallringsbeslut_ref, '') != ''", (PROCESS,)).fetchone()):
        return [], []
    i_arende, oppna = _mangd(conn, _I_ARENDE.format("")), _mangd(conn, _I_OPPET)
    begaran = [r[0].lower() for r in conn.execute(
        "SELECT COALESCE(begaran_text, '') || ' ' || COALESCE(sokande, '') || ' ' || COALESCE(sokande_kontakt, '') "
        "FROM begaran WHERE status IN ('NY', 'BESLUTAD')")]
    kand, stopp = [], []
    for r in conn.execute(
            "SELECT id, typ, namn, klass, titel, skydd, slutade_at, (epost IS NOT NULL OR telefon IS NOT NULL OR kon IS NOT NULL "
            "OR extern_id IS NOT NULL OR id IN (SELECT elev_id FROM person_vardnadshavare UNION SELECT elev_id FROM person_mentor "
            "UNION SELECT mentor_id FROM person_mentor)) AS kontakt FROM person p WHERE aktiv = 0 AND slutade_at IS NOT NULL "
            "AND id NOT IN (SELECT vh_id FROM person_vardnadshavare) ORDER BY slutade_at, klass, namn").fetchall():
        p = dict(r)
        namn_ut = _passerat(p["slutade_at"], tid.get(NAMN), now.date())
        p["allt"] = namn_ut and p["id"] not in i_arende
        if not p["allt"] and not (p.pop("kontakt") and (namn_ut or _passerat(p["slutade_at"], tid.get(KONTAKT), now.date()))):
            continue
        hinder = _hinder(conn, p, oppna, begaran)
        (stopp if hinder else kand).append({**p, "hinder": hinder} if hinder else p)
    return kand, stopp


def forsta_dag(conn):
    """Dagen då den första personen som har slutat kan gallras (Kalendariet), eller None."""
    ar = [a for a in tider(conn).values() if a is not None]
    r = conn.execute("SELECT MIN(slutade_at) FROM person WHERE aktiv = 0 AND (extern_id IS NOT NULL OR epost IS NOT NULL "
                     "OR telefon IS NOT NULL OR kon IS NOT NULL)").fetchone()[0]
    if not ar or not r:
        return None
    d = date.fromisoformat(r[:10])
    return d.replace(year=d.year + min(ar), day=min(d.day, 28) if d.month == 2 else d.day)


def ta_bort(conn, ids, allt, orsak, aktor):
    """Ta bort kontaktuppgifterna, och med allt hela raden för den som inte är med i något ärende. Körs vid gallringen, och
    igen när en äldre kopia läses in (GR5). Kör i anroparens transaktion."""
    from .db import logg
    i_arende = _mangd(conn, _I_ARENDE.format(""))

    def en(pid, hela):
        conn.execute("DELETE FROM person_vardnadshavare WHERE ? IN (elev_id, vh_id)", (pid,))
        conn.execute("DELETE FROM person_mentor WHERE ? IN (elev_id, mentor_id)", (pid,))
        if hela and pid not in i_arende:
            conn.execute("DELETE FROM huvudman_alias WHERE person_id = ?", (pid,))
            conn.execute("DELETE FROM person WHERE id = ?", (pid,))
        else:
            conn.execute("UPDATE person SET epost = NULL, telefon = NULL, kon = NULL, extern_id = NULL, aktiv = 0 WHERE id = ?", (pid,))
    for pid in ids:
        vuxna = _vardnadshavare(conn, pid)
        en(pid, allt)
        for v in vuxna:
            if not _barn(conn, v):
                en(v, True)
    if ids:
        logg(conn, aktor[0], "DELETE", "person", str(list(ids)), orsak=orsak, aktor_id=aktor[1],
             efter='{"gallrat": "%s"}' % ("allt" if allt else "kontaktuppgifter"))
