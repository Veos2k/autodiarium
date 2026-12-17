"""Semesterläge och ställföreträdare (P2-EXT-01).

En användare (eller administratör under Användare) kan ange att personen är frånvarande till och med ett datum
och utse en ställföreträdare (ersättare). Medan frånvaron gäller styrs uppgifter i Att göra, e-postnotiser och
rektorsroutning (service.rektor_id) till ersättaren, och en banderoll visas på Idag för båda.

Ersättaren får ALDRIG mer behörighet än sin egen roll och sitt eget delegationsbeslut (delegation.kan_besluta).
"""
from __future__ import annotations

import json
import re
from datetime import date

from .db import logg

FRANVARO_ROLLER = ("SYSADMIN", "ADMIN", "BESLUTSFATTARE", "EHT")
_ISO_DAG = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class FranvaroFel(ValueError):
    """Fel i frånvaroformuläret, med utpekat fält för X-Fel-Falt."""

    def __init__(self, text: str, falt: str):
        super().__init__(text)
        self.falt = falt


def _idag(idag=None) -> date:
    if isinstance(idag, date):
        return idag
    from .service import stockholm_now
    return stockholm_now().date()


def ar_franvarande(rad, idag=None) -> bool:
    """Sant om användarraden har ett aktivt semesterläge i dag (franvarande_till >= idag)."""
    if not rad:
        return False
    till = rad["franvarande_till"] if hasattr(rad, "keys") else None
    if not till or not _ISO_DAG.match(str(till)):
        return False
    return str(till) >= _idag(idag).isoformat()


def aktiv_ersattare(conn, user_id: int, idag=None):
    """Aktiv ställföreträdare för user_id om personen är frånvarande i dag, annars None.
    Följer högst två led med cykelskydd så att kedjor aldrig fastnar."""
    if not user_id:
        return None
    dag = _idag(idag).isoformat()
    sedda = {int(user_id)}
    aktuell = int(user_id)
    hittad = None
    for _ in range(3):
        rad = conn.execute(
            "SELECT id, franvarande_till, ersattare_id FROM anvandare WHERE id = ? AND aktiv = 1",
            (aktuell,),
        ).fetchone()
        if not rad or not rad["franvarande_till"] or rad["franvarande_till"] < dag or not rad["ersattare_id"]:
            break
        nasta_id = int(rad["ersattare_id"])
        if nasta_id in sedda:
            break
        sedda.add(nasta_id)
        from .auth import har_nagon_roll
        ers = conn.execute(
            "SELECT id, namn, epost, roll, far_besluta, franvarande_till, ersattare_id "
            "FROM anvandare WHERE id = ? AND aktiv = 1",
            (nasta_id,),
        ).fetchone()
        if not ers or not har_nagon_roll(conn, ers["id"], FRANVARO_ROLLER, ers["roll"]):
            break
        hittad = dict(ers)
        if not ers["franvarande_till"] or ers["franvarande_till"] < dag:
            break
        aktuell = nasta_id
    return hittad


def ersatter_lista(conn, deputy_id: int, idag=None) -> list[dict]:
    """Aktiva användare som är frånvarande i dag och har deputy_id som ställföreträdare."""
    if not deputy_id:
        return []
    dag = _idag(idag).isoformat()
    rader = conn.execute(
        "SELECT id, namn, roll, franvarande_till FROM anvandare "
        "WHERE aktiv = 1 AND ersattare_id = ? AND franvarande_till IS NOT NULL AND franvarande_till >= ? "
        "ORDER BY namn",
        (int(deputy_id), dag),
    ).fetchall()
    return [dict(r) for r in rader if int(r["id"]) != int(deputy_id)]


def status_for(conn, user_id: int, idag=None) -> dict:
    """Sammanfattning av semesterläget för Idag-banderollen och Mitt konto."""
    dag = _idag(idag).isoformat()
    rad = conn.execute(
        "SELECT id, roll, franvarande_till, ersattare_id FROM anvandare WHERE id = ?",
        (int(user_id),),
    ).fetchone()
    franvarande = bool(rad and rad["franvarande_till"] and rad["franvarande_till"] >= dag)
    ersattare = aktiv_ersattare(conn, user_id, idag) if franvarande else None
    ersatter = ersatter_lista(conn, user_id, idag)
    return {
        "franvarande": franvarande,
        "till": rad["franvarande_till"] if franvarande else None,
        "ersattare_id": rad["ersattare_id"] if franvarande else None,
        "ersattare": (
            {"id": ersattare["id"], "namn": ersattare["namn"], "roll": ersattare["roll"]}
            if ersattare
            else None
        ),
        "ersatter": ersatter,
    }


def kandidater(conn, utom_id: int) -> list[dict]:
    """Aktiva kollegor som kan väljas som ställföreträdare (aldrig personen själv, aldrig REVISOR/HUVUDMAN).
    Alla roller kontot har räknas (granskningen 2026-12-17, M3)."""
    from .auth import roller_villkor
    villkor, roller = roller_villkor("u", FRANVARO_ROLLER)
    rader = conn.execute(
        f"SELECT u.id, u.namn, u.roll FROM anvandare u WHERE u.aktiv = 1 AND u.id != ? AND {villkor} ORDER BY u.namn",
        (int(utom_id), *roller),
    ).fetchall()
    return [dict(r) for r in rader]


def spara(conn, target_id: int, till: str | None, ersattare_id, aktor_id: int, kanal: str = "konto/franvaro", idag=None):
    """Spara eller rensa semesterläge och ställföreträdare. Loggar utan personnamn."""
    from .auth import har_nagon_roll
    rad = conn.execute(
        "SELECT id, roll, aktiv, franvarande_till, ersattare_id FROM anvandare WHERE id = ?",
        (int(target_id),),
    ).fetchone()
    if not rad:
        raise LookupError("Användaren finns inte.")
    if not har_nagon_roll(conn, rad["id"], FRANVARO_ROLLER, rad["roll"]):
        raise FranvaroFel("Semesterläge gäller inte den här rollen.", "franvarande_till")

    till_str = str(till or "").strip()
    if not till_str:
        ny_till = None
        ny_ers = None
    else:
        if not _ISO_DAG.match(till_str):
            raise FranvaroFel("Skriv datumet som ÅÅÅÅ-MM-DD, till exempel 2027-07-15.", "franvarande_till")
        try:
            d = date.fromisoformat(till_str)
        except ValueError:
            raise FranvaroFel("Datumet finns inte i kalendern.", "franvarande_till")
        if d < _idag(idag):
            raise FranvaroFel("Datumet har redan passerat. Välj i dag eller senare.", "franvarande_till")
        ny_till = d.isoformat()
        ers_raw = str(ersattare_id or "").strip()
        if not ers_raw:
            raise FranvaroFel("Välj en ställföreträdare när semesterläge är aktivt.", "ersattare_id")
        if not ers_raw.isdigit():
            raise FranvaroFel("Välj en ställföreträdare i listan.", "ersattare_id")
        ny_ers = int(ers_raw)
        if ny_ers == int(target_id):
            raise FranvaroFel("Du kan inte välja samma person som ställföreträdare.", "ersattare_id")
        ers = conn.execute(
            "SELECT id, roll, aktiv FROM anvandare WHERE id = ?",
            (ny_ers,),
        ).fetchone()
        if not ers or not ers["aktiv"] or not har_nagon_roll(conn, ers["id"], FRANVARO_ROLLER, ers["roll"]):
            raise FranvaroFel("Välj en aktiv kollega i listan.", "ersattare_id")

    fore = {"franvarande_till": rad["franvarande_till"], "ersattare_id": rad["ersattare_id"]}
    efter = {"franvarande_till": ny_till, "ersattare_id": ny_ers}
    with conn:
        conn.execute(
            "UPDATE anvandare SET franvarande_till = ?, ersattare_id = ? WHERE id = ?",
            (ny_till, ny_ers, int(target_id)),
        )
        logg(
            conn,
            "ANVANDARE",
            "UPDATE",
            "anvandare",
            int(target_id),
            fore=json.dumps(fore, ensure_ascii=False),
            efter=json.dumps(efter, ensure_ascii=False),
            kanal=kanal,
            aktor_id=str(aktor_id),
        )
    return efter
