"""Statistik: aggregerade nyckeltal för revisor, beslutsfattare och systemadministrator.

Bara aggregering - inga personuppgifter, namn, avsändare eller beskrivning visas här.
Alla funktioner tar conn som första argument (rengör efter dig).
"""
from datetime import datetime, date
import math
from zoneinfo import ZoneInfo

STHLM = ZoneInfo("Europe/Stockholm")



def dagens_slut(till):
    """Övre gräns för datumet till, som text. Tidsstämplar sparas som 2026-10-15T08:31:00+02:00 och jämförs som text.
    "~" sorterar efter både "T" och mellanslag, så hela dagen kommer med (slutgranskningen 2026-10-17)."""
    return till + "~"

def bucket(datum, skala):
    """Datum (str eller date/datetime) -> bucket-label för skalan.

    skalor: vecka, manad, kvartal, lasar, ar
    """
    if isinstance(datum, (date, datetime)):
        d = datum
    else:
        try:
            d = datetime.fromisoformat(datum.replace("Z", "+00:00")).astimezone(STHLM).date()
        except ValueError:
            d = datetime.fromisoformat(datum).date()

    if skala == "ar":
        return str(d.year)
    elif skala == "manad":
        return d.strftime("%Y-%m")
    elif skala == "vecka":
        # ISO-vecka, på svenska (användaren 2026-10-25: "veckor förkortat W istället för v."): 2026 v. 42
        iso = d.isocalendar()
        return f"{iso[0]} v. {iso[1]}"
    elif skala == "kvartal":
        q = (d.month - 1) // 3 + 1
        return f"{d.year} K{q}"
    elif skala == "lasar":
        # Läsår: 1 juli - 30 juni. Label: 2026/27 (startår/slutår)
        if d.month >= 7:
            start = d.year
        else:
            start = d.year - 1
        return f"{start}/{start + 1}"
    else:
        raise ValueError(f"Okänd skala: {skala}")


def serie_labels(fran, till, skala):
    """Generera alla bucket-labels mellan från och till (inklusive). Fyller luckor."""
    # Parse dates
    d_fran = datetime.fromisoformat(fran).date() if isinstance(fran, str) else fran
    d_till = datetime.fromisoformat(till).date() if isinstance(till, str) else till

    labels = []
    # Generate buckets by iterating days (simpler, data is small)
    from datetime import timedelta
    d = d_fran
    seen = set()
    while d <= d_till:
        lbl = bucket(d, skala)
        if lbl not in seen:
            seen.add(lbl)
            labels.append(lbl)
        d += timedelta(days=1)
    return labels


def serie(rader, skala, fran, till):
    """Rader med datum-fält -> serier med 0-fill för tomma buckets.

    rader: (datum, värde)-tupler (så skickar statistik-måtten dem) eller dicts med "datum" och "value"
    Returnerar: list of (label, value)
    """
    # Bucket the values
    tall = {}
    for r in rader:
        datum, varde = (r["datum"], r.get("value", 1)) if isinstance(r, dict) else r
        lbl = bucket(datum, skala)
        tall[lbl] = tall.get(lbl, 0) + varde

    # Generate all labels in range
    labels = serie_labels(fran, till, skala)

    return [(lbl, tall.get(lbl, 0)) for lbl in labels]


def _verk_sql(verksamhet, alias="handling"):
    """SQL-villkor och parametrar för valfritt verksamhetsurval (via verksamhetstaggar)."""
    from .soklista import VERKSAMHET_TAGGAR
    if not verksamhet or verksamhet not in VERKSAMHET_TAGGAR:
        return "", ()
    slugs = VERKSAMHET_TAGGAR[verksamhet]
    return (
        f" AND EXISTS (SELECT 1 FROM handling_tagg ht_v JOIN tagg tg_v ON tg_v.id = ht_v.tagg_id "
        f"WHERE ht_v.handling_id = {alias}.id AND tg_v.slug IN ({','.join('?' * len(slugs))}))",
        tuple(slugs),
    )


def handlingar_per_period(conn, fran, till, skala, verksamhet=None):
    """Mått 1: Handlingar per period (inkomna vs upprättade)."""
    vsql, vpar = _verk_sql(verksamhet, "handling")
    r = conn.execute(
        "SELECT riktning, COALESCE(inkom_at, upprattad_at) AS datum FROM handling "
        f"WHERE gallrad_at IS NULL AND makulerad_at IS NULL AND COALESCE(inkom_at, upprattad_at) >= ? AND COALESCE(inkom_at, upprattad_at) <= ?{vsql} "
        "ORDER BY datum",
        (fran, dagens_slut(till), *vpar))
    rader = [dict(row) for row in r.fetchall()]
    ink = [(row["datum"], 1) for row in rader if row["riktning"] == "INKOMMEN"]
    upp = [(row["datum"], 1) for row in rader if row["riktning"] == "UPPRATTAD"]
    ink_serie = serie(ink, skala, fran, till)
    upp_serie = serie(upp, skala, fran, till)
    labels = [lbl for lbl, _ in ink_serie]
    return {
        "labels": labels,
        "serier": [
            ("Inkomna", [v for _, v in ink_serie]),
            ("Upprättade", [v for _, v in upp_serie]),
        ],
    }


def handlingar_per_process(conn, fran, till, verksamhet=None):
    """Mått 2: Handlingar per process, top 8 + Övrigt."""
    vsql, vpar = _verk_sql(verksamhet, "handling")
    r = conn.execute(
        "SELECT process_kod, COUNT(*) AS antal FROM handling "
        f"WHERE gallrad_at IS NULL AND makulerad_at IS NULL AND COALESCE(inkom_at, upprattad_at) >= ? AND COALESCE(inkom_at, upprattad_at) <= ?{vsql} "
        "GROUP BY process_kod ORDER BY antal DESC",
        (fran, dagens_slut(till), *vpar))
    rows = [dict(row) for row in r.fetchall()]
    top = rows[:8]
    ovrigt = sum(row["antal"] for row in rows[8:])
    delar = [(row["process_kod"] or "Ej process", row["antal"]) for row in top]
    if ovrigt:
        delar.append(("Övrigt", ovrigt))
    return {"delar": delar}


def kanal_fordelning(conn, fran, till, verksamhet=None):
    """Mått 3: Kanal-fördelning."""
    vsql, vpar = _verk_sql(verksamhet, "handling")
    r = conn.execute(
        "SELECT kanal, COUNT(*) AS antal FROM handling "
        f"WHERE gallrad_at IS NULL AND makulerad_at IS NULL AND COALESCE(inkom_at, upprattad_at) >= ? AND COALESCE(inkom_at, upprattad_at) <= ?{vsql} "
        "GROUP BY kanal ORDER BY antal DESC",
        (fran, dagens_slut(till), *vpar))
    rows = [dict(row) for row in r.fetchall()]
    return {"delar": [(row["kanal"] or "Okänd kanal", row["antal"]) for row in rows]}


def begaran_per_period(conn, fran, till, skala):
    """Mått 4: Begäranden per period."""
    r = conn.execute(
        "SELECT a.typ, b.mottagen_at FROM begaran b "
        "JOIN arende a ON a.id = b.arende_id "
        "WHERE b.mottagen_at >= ? AND b.mottagen_at <= ?",
        (fran, dagens_slut(till)))
    rader = [dict(row) for row in r.fetchall()]
    tf = [(row["mottagen_at"], 1) for row in rader if row["typ"] == "BEGARAN_TF"]
    gdpr = [(row["mottagen_at"], 1) for row in rader if row["typ"] == "BEGARAN_GDPR"]
    tf_serie = serie(tf, skala, fran, till)
    gdpr_serie = serie(gdpr, skala, fran, till)
    labels = [lbl for lbl, _ in tf_serie]
    return {
        "labels": labels,
        "serier": [
            ("Offentlighetsprincipen", [v for _, v in tf_serie]),
            ("GDPR", [v for _, v in gdpr_serie]),
        ],
    }


def _begaranden(conn, fran, till):
    """Begärandena som kom in under perioden (inte makulerade), med när de blev klara och beslutets typ.
    Klar: samma regel som i huvudmannens statistik (huvudman_statistik._data). En begäran som avslutas utan beslut
    (Inga handlingar finns) är också klar (G20, genomgång 2026-12-05)."""
    rader = conn.execute(
        "SELECT b.mottagen_at, b.tidsmal_at, b.status, "
        "COALESCE(b.expedierad_at, b.lamnad_at, bs.beslutat_at, a.avslutad_at) AS klar, bs.typ AS beslut "
        "FROM begaran b JOIN arende a ON a.id = b.arende_id "
        "LEFT JOIN beslut bs ON bs.id = (SELECT id FROM beslut WHERE arende_id = b.arende_id "
        "AND typ IN ('UTLAMNANDE', 'DELVIS_AVSLAG', 'AVSLAG') ORDER BY beslutat_at LIMIT 1) "
        "WHERE b.mottagen_at >= ? AND b.mottagen_at <= ? AND b.status <> 'MAKULERAD'",
        (fran, dagens_slut(till)))
    return [dict(r) for r in rader]


def handlangningstid(conn, fran, till):
    """Mått 5: Handläggningstid (median, p90) i dagar, för begäranden som är klara."""
    def tid(v):
        t = datetime.fromisoformat(v)
        return t if t.tzinfo else t.replace(tzinfo=STHLM)
    dagar = sorted((tid(b["klar"]) - tid(b["mottagen_at"])).total_seconds() / 86400
                   for b in _begaranden(conn, fran, till) if b["klar"])
    if not dagar:
        return {"median": 0, "p90": 0}
    n = len(dagar)
    median = dagar[n // 2] if n % 2 else (dagar[n // 2 - 1] + dagar[n // 2]) / 2
    p90 = dagar[max(0, math.ceil(n * 0.9) - 1)]
    return {"median": round(median), "p90": round(p90)}


def tidsmal_andel(conn, fran, till):
    """Mått 6: Andel klara inom tidsmålet, av dem som är klara eller försenade. En begäran som pågår och inte är sen
    räknas inte (G20, genomgång 2026-12-05: förut räknades den som sen). Samma regel som huvudmannens statistik."""
    from .huvudman_statistik import _status
    idag = datetime.now(STHLM).date()
    beg = _begaranden(conn, fran, till)
    status = [_status(b["klar"], b["tidsmal_at"], idag) for b in beg]
    inom = status.count("i_tid")
    bedomda = len(status) - status.count("pagar")
    pct = int(inom / bedomda * 100) if bedomda else None
    return {"pct": pct, "total": len(beg), "inom": inom, "bedomda": bedomda}


def utfall_fordelning(conn, fran, till):
    """Mått 7: Utfall (utlämnat allt, med maskning, avslag, inga handlingar fanns)."""
    namn = {"UTLAMNANDE": "Utlämnat allt", "DELVIS_AVSLAG": "Med maskning", "AVSLAG": "Avslag"}
    antal = {}
    for b in _begaranden(conn, fran, till):
        if b["beslut"]:
            utfall = namn[b["beslut"]]
        elif b["status"] == "EXPEDIERAD":
            utfall = "Inga handlingar fanns"  # svaret skickades utan beslut (begaran_inga_handlingar)
        else:
            continue
        antal[utfall] = antal.get(utfall, 0) + 1
    return {"delar": [(n, antal[n]) for n in (*namn.values(), "Inga handlingar fanns") if n in antal]}


def sekretess_andel(conn, fran, till, verksamhet=None):
    """Mått 8: Andel handlingar med sekretessmarkering."""
    vsql, vpar = _verk_sql(verksamhet, "handling")
    r = conn.execute(
        "SELECT COUNT(*) AS total, "
        "SUM(CASE WHEN COALESCE(sekretess_lagrum, '[]') != '[]' THEN 1 ELSE 0 END) AS med "
        "FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL "
        f"AND COALESCE(inkom_at, upprattad_at) >= ? AND COALESCE(inkom_at, upprattad_at) <= ?{vsql}",
        (fran, dagens_slut(till), *vpar))
    row = r.fetchone()
    total = row[0] or 0
    med = row[1] or 0
    pct = int(med / total * 100) if total else 0
    # Top lagrum
    r2 = conn.execute(
        "SELECT j.value AS lagrum, COUNT(*) AS antal FROM handling "
        "JOIN json_each(COALESCE(sekretess_lagrum, '[]')) j ON 1=1 "
        "WHERE gallrad_at IS NULL AND makulerad_at IS NULL AND COALESCE(sekretess_lagrum, '[]') != '[]' "
        f"AND COALESCE(inkom_at, upprattad_at) >= ? AND COALESCE(inkom_at, upprattad_at) <= ?{vsql} "
        "GROUP BY j.value ORDER BY antal DESC LIMIT 5",
        (fran, dagens_slut(till), *vpar))
    top = [(row["lagrum"], row["antal"]) for row in r2.fetchall()]
    return {"pct": pct, "total": total, "med": med, "top_lagrum": top}


def arenden_status(conn):
    """Mått 9: Öppna vs avslutade ärenden, ålder på öppna."""
    r = conn.execute(
        "SELECT status, COUNT(*) AS antal FROM arende WHERE ersatt_av IS NULL GROUP BY status")
    status = {row["status"]: row["antal"] for row in r.fetchall()}
    # Age of open cases
    r2 = conn.execute(
        "SELECT julianday(CURRENT_TIMESTAMP) - julianday(oppnad_at) AS alder "
        "FROM arende WHERE status = 'OPPEN'")
    aldre = [row[0] for row in r2.fetchall()]
    buckets = {"0-30": 0, "31-90": 0, "91-365": 0, ">365": 0}
    for a in aldre:
        if a <= 30:
            buckets["0-30"] += 1
        elif a <= 90:
            buckets["31-90"] += 1
        elif a <= 365:
            buckets["91-365"] += 1
        else:
            buckets[">365"] += 1
    return {"status": status, "aldre": buckets}


def granskningstid(conn, fran, till, verksamhet=None):
    """Mått 10: Tid från intag till granskad (median)."""
    vsql, vpar = _verk_sql(verksamhet, "handling")
    r = conn.execute(
        "SELECT julianday(granskad_at) - julianday(COALESCE(inkom_at, upprattad_at)) AS dagar "
        "FROM handling WHERE granskad_at IS NOT NULL "
        f"AND COALESCE(inkom_at, upprattad_at) >= ? AND COALESCE(inkom_at, upprattad_at) <= ?{vsql}",
        (fran, dagens_slut(till), *vpar))
    dagar = [row[0] for row in r.fetchall() if row[0] is not None]
    if not dagar:
        return {"median": 0}
    dagar.sort()
    n = len(dagar)
    median = dagar[n // 2] if n % 2 else (dagar[n // 2 - 1] + dagar[n // 2]) / 2
    return {"median": round(median)}


def gallring_per_period(conn, fran, till, skala, verksamhet=None):
    """Mått 12: Gallrade handlingar per period."""
    vsql, vpar = _verk_sql(verksamhet, "handling")
    r = conn.execute(
        f"SELECT gallrad_at FROM handling WHERE gallrad_at >= ? AND gallrad_at <= ?{vsql}",
        (fran, dagens_slut(till), *vpar))
    rader = [(row[0], 1) for row in r.fetchall()]
    serie_data = serie(rader, skala, fran, till)
    return {"labels": [lbl for lbl, _ in serie_data], "values": [v for _, v in serie_data]}


def krankande_per_period(conn, fran, till, skala, verksamhet=None):
    """Mått 13: Handlingar om kränkande behandling per period: i ett ärende om kränkande behandling, eller med ämnet
    Kränkande behandling eller Larm kränkning. En handling räknas en gång, också med flera taggar (2026-10-25).
    G22 (genomgång 2026-12-05): förut räknades hela process 3.3 (Elevhälsa, också frånvaro) med, och larmtaggen
    var felstavad."""
    vsql, vpar = _verk_sql(verksamhet, "h")
    r = conn.execute(
        "SELECT COALESCE(h.inkom_at, h.upprattad_at) AS datum FROM handling h "
        "WHERE (h.arende_id IN (SELECT id FROM arende WHERE typ = 'KRANKNING') "
        "OR EXISTS (SELECT 1 FROM handling_tagg ht JOIN tagg t ON t.id = ht.tagg_id "
        "WHERE ht.handling_id = h.id AND t.slug IN ('krankande-behandling', 'larm-krankning'))) "
        "AND gallrad_at IS NULL AND makulerad_at IS NULL "
        f"AND COALESCE(h.inkom_at, h.upprattad_at) >= ? AND COALESCE(h.inkom_at, h.upprattad_at) <= ?{vsql}",
        (fran, dagens_slut(till), *vpar))
    rader = [(row[0], 1) for row in r.fetchall()]
    serie_data = serie(rader, skala, fran, till)
    return {"labels": [lbl for lbl, _ in serie_data], "values": [v for _, v in serie_data]}


def alla_maten(conn, fran, till, skala):
    """Alla mått som en dict (för export)."""
    return {
        "handlingar_per_period": handlingar_per_period(conn, fran, till, skala),
        "handlingar_per_process": handlingar_per_process(conn, fran, till),
        "kanal_fordelning": kanal_fordelning(conn, fran, till),
        "began_per_period": begaran_per_period(conn, fran, till, skala),
        "handlangningstid": handlangningstid(conn, fran, till),
        "tidsmal_andel": tidsmal_andel(conn, fran, till),
        "utfall_fordelning": utfall_fordelning(conn, fran, till),
        "sekretess_andel": sekretess_andel(conn, fran, till),
        "arenden_status": arenden_status(conn),
        "granskningstid": granskningstid(conn, fran, till),
        "gallring_per_period": gallring_per_period(conn, fran, till, skala),
        "krankande_per_period": krankande_per_period(conn, fran, till, skala),
    }
