"""Statistik för elevhälsan (användaren 2026-10-24: "Skapa en statistiksida för EHT också. Den viktigaste
statistiken först"). Sidan /eht/statistik, för elevhälsoteamet och rektorn.

Bara antal, andelar och tider: inga namn, inga rubriker. Ordningen är den som svarar på de viktigaste frågorna först:
1. Hur läget är nu (öppna ärenden, försenade uppgifter).
2. Om skolan gör det lagen kräver i tid (informera rektorn, anmäla till huvudmannen, utreda, följa upp).
3. Hur många ärenden som kommer in, av vilken sort, jämfört med förra läsåret, och när under året.
4. Var och hur kränkningarna sker (från Informera rektorn), så att skolan kan förebygga.
5. Klasserna, och hur lång tid ett ärende tar.
"""
import json
from datetime import date, datetime
from statistics import median

from .eht_mallar import SORT

# Lagkraven, i den ordning de kommer i ett ärende. (sort i eht_mallar.SORT, text på sidan)
LAGKRAV = [("informera", "Informera rektorn eller dokumentera"), ("anmala", "Anmäla till huvudmannen"),
           ("utreda", "Utreda"), ("besluta", "Besluta åtgärder"), ("folja", "Följa upp"), ("svara", "Bekräfta och svara")]
MANADER = ["aug", "sep", "okt", "nov", "dec", "jan", "feb", "mar", "apr", "maj", "jun", "jul"]


def lasar_for(d):
    """Läsåret som ett datum hör till: året det börjar (1 juli)."""
    return d.year if d.month >= 7 else d.year - 1


def lasar_text(ar):
    return f"{ar}/{str(ar + 1)[-2:]}"


def _dag(s):
    return datetime.fromisoformat(str(s)[:10]).date() if s else None


def _i_lasar(s, ar):
    d = _dag(s)
    return bool(d) and date(ar, 7, 1) <= d <= date(ar + 1, 6, 30)


def lasar_val(conn, typer, idag):
    ar = {lasar_for(idag)}
    for (s,) in conn.execute(f"SELECT oppnad_at FROM arende WHERE typ IN ({','.join('?' * len(typer))})", typer):
        if _dag(s):
            ar.add(lasar_for(_dag(s)))
    return sorted(ar, reverse=True)


def berakna(conn, ar, idag, typer, typ_namn):
    """Alla mått för läsåret ar (som börjar 1 juli ar). Returnerar en dict som mallen visar."""
    q = ",".join("?" * len(typer))
    arenden = [dict(r) for r in conn.execute(
        f"SELECT id, typ, status, oppnad_at, avslutad_at FROM arende WHERE typ IN ({q})", typer)]
    uppg = [dict(r) for r in conn.execute(
        f"SELECT u.arende_id, u.mall, u.tidsmal_at, u.klar_at, u.data, a.typ FROM arende_uppgift u "
        f"JOIN arende a ON a.id = u.arende_id WHERE a.typ IN ({q})", typer)]
    i_ar = [a for a in arenden if _i_lasar(a["oppnad_at"], ar)]
    ids = {a["id"] for a in i_ar}
    # Samma tid förra läsåret: fram till samma dag, så att jämförelsen är rättvis mitt i läsåret.
    slut = min(idag, date(ar + 1, 6, 30))
    fjol_slut = date(slut.year - 1, slut.month, min(slut.day, 28))
    fjol = [a for a in arenden if _dag(a["oppnad_at"]) and date(ar - 1, 7, 1) <= _dag(a["oppnad_at"]) <= fjol_slut]

    # 1. Läget nu (oberoende av läsår).
    oppna = sum(1 for a in arenden if a["status"] == "OPPEN")
    oppna_ids = {a["id"] for a in arenden if a["status"] == "OPPEN"}
    sena_nu = sum(1 for u in uppg if not u["klar_at"] and u["arende_id"] in oppna_ids and _dag(u["tidsmal_at"])
                  and _dag(u["tidsmal_at"]) < idag)

    # 2. Lagkraven i tid (uppgifterna i läsårets ärenden).
    lag = {s: {"text": t, "i_tid": 0, "sent": 0, "forsenad": 0, "pagar": 0} for s, t in LAGKRAV}
    for u in uppg:
        if u["arende_id"] not in ids:
            continue
        sort = SORT.get(u["mall"] or "", (None,))[0]
        if sort not in lag:
            continue
        mal, klar = _dag(u["tidsmal_at"]), _dag(u["klar_at"])
        if klar:
            lag[sort]["i_tid" if not mal or klar <= mal else "sent"] += 1
        elif mal and mal < idag:
            lag[sort]["forsenad"] += 1
        else:
            lag[sort]["pagar"] += 1
    lagkrav = []
    for s, _ in LAGKRAV:
        r = lag[s]
        klara = r["i_tid"] + r["sent"]
        if klara + r["forsenad"] + r["pagar"]:
            r["andel"] = round(100 * r["i_tid"] / (klara + r["forsenad"])) if klara + r["forsenad"] else None
            lagkrav.append(r)
    alla_klara = sum(r["i_tid"] + r["sent"] + r["forsenad"] for r in lagkrav)
    i_tid_andel = round(100 * sum(r["i_tid"] for r in lagkrav) / alla_klara) if alla_klara else None

    # 3. Nya ärenden per sort, jämfört med samma tid förra läsåret, och per månad.
    per_typ = []
    for t in typer:
        n, f = sum(1 for a in i_ar if a["typ"] == t), sum(1 for a in fjol if a["typ"] == t)
        if n or f:
            per_typ.append({"typ": typ_namn.get(t, t), "antal": n, "fjol": f})
    per_typ.sort(key=lambda r: -r["antal"])
    manad = [0] * 12
    for a in i_ar:
        manad[(_dag(a["oppnad_at"]).month - 8) % 12] += 1

    # 4. Var och hur kränkningarna sker (det som skrevs i Informera rektorn).
    platser, former = {}, {}
    for u in uppg:
        if u["arende_id"] not in ids or u["mall"] != "INFORMERA_REKTOR" or not u["data"]:
            continue
        try:
            d = json.loads(u["data"])
        except ValueError:
            continue
        v = d.get("varden") or d.get("utkast") or {}
        if v.get("plats"):
            platser[v["plats"]] = platser.get(v["plats"], 0) + 1
        for f in v.get("former") or []:
            former[f] = former.get(f, 0) + 1

    # 5. Klasserna (elever i läsårets ärenden) och hur lång tid ett ärende tar (öppnat till avslutat).
    klasser = {}
    if ids:
        for kl, n in conn.execute(
                "SELECT COALESCE(pe.klass, d.enhet) AS k, COUNT(DISTINCT d.arende_id) FROM arende_deltagare d "
                "LEFT JOIN person pe ON pe.id = d.person_id WHERE d.roll = 'ELEV' AND d.arende_id IN "
                f"({','.join('?' * len(ids))}) GROUP BY k", list(ids)):
            if kl:
                klasser[kl] = n
    tider = {}
    for a in i_ar:
        if a["avslutad_at"]:
            tider.setdefault(a["typ"], []).append((_dag(a["avslutad_at"]) - _dag(a["oppnad_at"])).days)
    tid = [{"typ": typ_namn.get(t, t), "median": round(median(v)), "antal": len(v)} for t, v in tider.items()]
    alla_tider = [x for v in tider.values() for x in v]

    return {
        "oppna": oppna, "sena_nu": sena_nu, "nya": len(i_ar), "nya_fjol": len(fjol), "i_tid_andel": i_tid_andel,
        "avslutade": sum(1 for a in i_ar if a["status"] == "AVSLUTAD"),
        "median_dagar": round(median(alla_tider)) if alla_tider else None,
        "lagkrav": lagkrav, "per_typ": per_typ, "manad": list(zip(MANADER, manad)),
        "platser": sorted(platser.items(), key=lambda x: -x[1]), "former": sorted(former.items(), key=lambda x: -x[1]),
        "klasser": sorted(klasser.items()), "tid": sorted(tid, key=lambda r: r["typ"]),
    }
