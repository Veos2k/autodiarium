"""Statistik för elevhälsan (användaren 2026-10-24: "Skapa en statistiksida för EHT också. Den viktigaste
statistiken först"). Sidan /eht/statistik, för elevhälsoteamet och rektorn.

Bara antal, andelar och tider: inga namn, inga rubriker. Ordningen är den som svarar på de viktigaste frågorna först:
1. Hur läget är nu (öppna ärenden, försenade uppgifter).
2. Om skolan gör det lagen kräver i tid (informera rektorn, anmäla till huvudmannen, utreda, följa upp).
3. Hur många ärenden som kommer in, av vilken sort, jämfört med samma period ett år tidigare, och över tiden.
4. Var och hur kränkningarna sker (från Dokumentera vad som hände), så att skolan kan förebygga.
5. Klasserna, och hur lång tid ett ärende tar.
"""
import json
from datetime import date, datetime
from statistics import median

from .eht_mallar import SORT

# Lagkraven, i den ordning de kommer i ett ärende. (sort i eht_mallar.SORT, text på sidan)
LAGKRAV = [("informera", "Dokumentera vad som hände"), ("anmala", "Anmäla till huvudman"),
           ("utreda", "Utreda"), ("besluta", "Besluta åtgärder"), ("folja", "Följa upp"), ("svara", "Bekräfta och svara")]


def lasar_for(d):
    """Läsåret som ett datum hör till: året det börjar (1 juli)."""
    return d.year if d.month >= 7 else d.year - 1


def lasar_text(ar):
    return f"{ar}/{str(ar + 1)[-2:]}"


def _dag(s):
    return datetime.fromisoformat(str(s)[:10]).date() if s else None


# Urvalet (användaren 2026-10-24: "begränsas med avseende på klass, kön, årskurs ... i olika kombinationer").
# Inom en sort betyder flera val "eller" (årskurs 7 eller 8); mellan sorterna "och" (årskurs 8 och flickor).
KON_URVAL = {"FLICKA": "Flickor", "POJKE": "Pojkar", "ANNAT": "Annat", "SAKNAS": "Uppgift saknas"}
# Små tal visas exakt (användaren 2026-11-04): förut stod 1–4 som "färre än 5" per klass och kön (analysen 2026-11-02,
# 1.2). Risken att knyta en elev till en händelse är liten, och värdet av de exakta talen väger tyngre.


def arskurs(klass, enhet=None, conn=None):
    """Årskursen eller verksamheten ur klassens/avdelningens namn: "8A" -> "8", "F-klass" -> "F",
    "Förskola Ekorren" -> "Förskola", "Fritidshem" -> "Fritidshem". None om den inte går att läsa."""
    import re
    from .skolregister import verksamhet_for, _FORSKOLEKLASS_RE
    v = verksamhet_for(klass, enhet, conn)
    if v == "FORSKOLA":
        return "Förskola"
    if v == "FRITIDSHEM":
        return "Fritidshem"
    k = str(klass or "").strip()
    if _FORSKOLEKLASS_RE.match(k):
        return "F"
    m = re.match(r"^\s*([1-9])(?:\b|[A-Za-zÅÄÖåäö])", k)
    return m.group(1) if m else None


def elever_per_arende(conn, typer):
    """{ärende: [(klass, årskurs, kön), ...]} för eleverna i elevärendena."""
    q = ",".join("?" * len(typer))
    ut = {}
    for aid, klass, kon, enhet in conn.execute(
            "SELECT d.arende_id, d.enhet, pe.kon, d.klass_enhet FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id "
            f"LEFT JOIN person pe ON pe.id = d.person_id WHERE d.roll = 'ELEV' AND a.typ IN ({q})", typer):
        ut.setdefault(aid, []).append((klass, arskurs(klass, enhet, conn), kon or "SAKNAS"))
    return ut


def urval_val(elever):
    """Det som går att välja: årskurser, klasser och kön som finns bland eleverna i ärendena."""
    alla = [e for v in elever.values() for e in v]
    ak = sorted(
        {e[1] for e in alla if e[1]},
        key=lambda x: (0 if x == "Förskola" else (1 if x == "F" else (2 if x.isdigit() else 3)),
                       int(x) if x.isdigit() else 0, x),
    )
    return {"arskurs": ak, "klass": sorted({e[0] for e in alla if e[0]}),
            "kon": [k for k in KON_URVAL if any(e[2] == k for e in alla)]}


def i_urval(elever, urval):
    """Ärendena (id) där minst en elev passar hela urvalet. None: inget urval, alla ärenden räknas."""
    if not any(urval.values()):
        return None
    return {aid for aid, lista in elever.items() if any(
        (not urval["arskurs"] or e[1] in urval["arskurs"]) and (not urval["klass"] or e[0] in urval["klass"])
        and (not urval["kon"] or e[2] in urval["kon"]) for e in lista)}


def ett_ar_innan(d):
    """Samma dag ett år tidigare (29 februari blir 28 februari)."""
    try:
        return d.replace(year=d.year - 1)
    except ValueError:
        return d.replace(year=d.year - 1, day=28)


def standard_period(idag):
    """Från början av det här läsåret (1 juli) till i dag."""
    return date(lasar_for(idag), 7, 1), idag


def berakna(conn, fran, till, skala, idag, typer, typ_namn, urval=None):
    """Alla mått för ärendena som öppnades från och med fran till och med till (date). skala: vecka, manad, kvartal,
    lasar eller ar, för diagrammet över tiden (användaren 2026-11-02: "Visa per" och "Från–Till" som diariets
    statistik; förut ett eller flera läsår). Jämförelsen är samma period ett år tidigare. urval: {"arskurs": [...],
    "klass": [...], "kon": [...]}. Returnerar en dict som mallen visar."""
    from .statistik import bucket, serie_labels
    q = ",".join("?" * len(typer))
    arenden = [dict(r) for r in conn.execute(
        f"SELECT id, typ, status, oppnad_at, avslutad_at FROM arende WHERE typ IN ({q}) AND ersatt_av IS NULL", typer)]
    uppg = [dict(r) for r in conn.execute(
        f"SELECT u.arende_id, u.mall, u.tidsmal_at, u.klar_at, u.data, a.typ FROM arende_uppgift u "
        f"JOIN arende a ON a.id = u.arende_id WHERE a.typ IN ({q})", typer)]
    elever = elever_per_arende(conn, typer)
    valda = i_urval(elever, urval or {"arskurs": [], "klass": [], "kon": []})
    if valda is not None:
        arenden = [a for a in arenden if a["id"] in valda]
        uppg = [u for u in uppg if u["arende_id"] in valda]
    i_per = [a for a in arenden if _dag(a["oppnad_at"]) and fran <= _dag(a["oppnad_at"]) <= till]
    ids = {a["id"] for a in i_per}
    fjol_fran, fjol_till = ett_ar_innan(fran), ett_ar_innan(till)
    fjol = [a for a in arenden if _dag(a["oppnad_at"]) and fjol_fran <= _dag(a["oppnad_at"]) <= fjol_till]

    # 1. Läget nu (oberoende av perioden).
    oppna = sum(1 for a in arenden if a["status"] == "OPPEN")
    oppna_ids = {a["id"] for a in arenden if a["status"] == "OPPEN"}
    sena_nu = sum(1 for u in uppg if not u["klar_at"] and u["arende_id"] in oppna_ids and _dag(u["tidsmal_at"])
                  and _dag(u["tidsmal_at"]) < idag)

    # 2. Lagkraven i tid (uppgifterna i periodens ärenden).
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

    # 3. Nya ärenden per sort, jämfört med samma period ett år tidigare, och över tiden (en serie per sort).
    per_typ = []
    for t in typer:
        n, f = sum(1 for a in i_per if a["typ"] == t), sum(1 for a in fjol if a["typ"] == t)
        if n or f:
            per_typ.append({"typ": typ_namn.get(t, t), "kod": t, "antal": n, "fjol": f})
    per_typ.sort(key=lambda r: -r["antal"])
    labels = serie_labels(fran, till, skala)
    plats = {lbl: i for i, lbl in enumerate(labels)}
    over_tid = {r["kod"]: [0] * len(labels) for r in per_typ if r["antal"]}
    for a in i_per:
        i = plats.get(bucket(_dag(a["oppnad_at"]), skala))
        if i is not None and a["typ"] in over_tid:
            over_tid[a["typ"]][i] += 1
    serier = [(r["typ"], over_tid[r["kod"]]) for r in per_typ if r["kod"] in over_tid]

    # 4. Var och hur kränkningarna sker (det som skrevs i Dokumentera vad som hände, förut Informera rektorn).
    platser, former, dok = {}, {}, set()
    for u in uppg:
        if u["arende_id"] not in ids or u["mall"] != "INFORMERA_REKTOR" or not u["data"]:
            continue
        try:
            d = json.loads(u["data"])
        except ValueError:
            continue
        v = d.get("varden") or d.get("utkast") or {}
        dok.add(u["arende_id"])
        if v.get("plats"):
            platser[v["plats"]] = platser.get(v["plats"], 0) + 1
        for f in v.get("former") or []:
            former[f] = former.get(f, 0) + 1
    # En enstaka kränkning som anmälaren hanterade själv har inget steg Dokumentera: där räknas AI-stödets sortering av
    # anmälan (eht_vanlig, användaren 2026-11-01).
    utan = [i for i in ids if i not in dok]
    for (aid, data) in conn.execute(f"SELECT id, anmalan_data FROM arende WHERE id IN ({','.join('?' * len(utan))}) "
                                    "AND json_extract(anmalan_data, '$.spar') IS NOT NULL", utan).fetchall() if utan else []:
        v = json.loads(data or "{}")
        if v.get("plats"):
            platser[v["plats"]] = platser.get(v["plats"], 0) + 1
        for f in (v["former"] if isinstance(v.get("former"), list) else []):
            former[f] = former.get(f, 0) + 1

    # 5. Klasserna och könen (elever i periodens ärenden), och hur lång tid ett ärende tar (öppnat till avslutat).
    # Klassen är den som eleven gick i då (LA1), med läsåret om det inte är det här: 9A är nya elever varje år.
    from .skolregister import klass_da
    klasser, kon = {}, {}
    for a in i_per:
        aid = a["id"]
        for kl in {e[0] for e in elever.get(aid, []) if e[0]}:
            kl = klass_da(kl, a["oppnad_at"], idag)
            klasser[kl] = klasser.get(kl, 0) + 1
        for k in {e[2] for e in elever.get(aid, [])}:
            kon[k] = kon.get(k, 0) + 1
    tider = {}
    for a in i_per:
        if a["avslutad_at"]:
            tider.setdefault(a["typ"], []).append((_dag(a["avslutad_at"]) - _dag(a["oppnad_at"])).days)
    tid = [{"typ": typ_namn.get(t, t), "median": round(median(v)), "antal": len(v)} for t, v in tider.items()]
    alla_tider = [x for v in tider.values() for x in v]

    return {
        "oppna": oppna, "sena_nu": sena_nu, "nya": len(i_per), "nya_fjol": len(fjol), "i_tid_andel": i_tid_andel,
        "fjol_fran": fjol_fran, "fjol_till": fjol_till,
        "avslutade": sum(1 for a in i_per if a["status"] == "AVSLUTAD"),
        "median_dagar": round(median(alla_tider)) if alla_tider else None,
        "lagkrav": lagkrav, "per_typ": per_typ, "labels": labels, "serier": serier,
        "per_period": [[lbl] + [v[i] for _, v in serier] + [sum(v[i] for _, v in serier)] for i, lbl in enumerate(labels)],
        "platser": sorted(platser.items(), key=lambda x: -x[1]), "former": sorted(former.items(), key=lambda x: -x[1]),
        "klasser": sorted(klasser.items()),
        "kon": [(KON_URVAL[k], kon[k]) for k in KON_URVAL if k in kon],
        "tid": sorted(tid, key=lambda r: r["typ"]),
    }


def plan_sammanfattning(conn, idag=None, min_antal=5):
    """Anonymiserad årssammanfattning från EHT-statistiken som underlag till plan mot kränkande behandling (P3-EXT-06).

    Visar enbart aggregerade antal för de senaste 12 månaderna (ett läsår bakåt). Fördelningar per plats, form eller
    klass med färre än min_antal (5) ärenden undertrycks för att skydda enskilda elever.
    """
    from .service import ARENDE_TYPER, ELEVARENDE_TYPER, stockholm_now
    idag = idag or stockholm_now().date()
    fran = ett_ar_innan(idag)
    till = idag
    s = berakna(conn, fran, till, "manad", idag, ELEVARENDE_TYPER, ARENDE_TYPER)
    kr = next((r for r in s["per_typ"] if r["kod"] == "KRANKNING"), None)
    platser_synliga = [(k, n) for k, n in s["platser"] if n >= min_antal]
    platser_dolda = sum(n for _, n in s["platser"] if n < min_antal)
    former_synliga = [(k, n) for k, n in s["former"] if n >= min_antal]
    former_dolda = sum(n for _, n in s["former"] if n < min_antal)
    klasser_synliga = [(k, n) for k, n in s["klasser"] if n >= min_antal]
    klasser_dolda = sum(1 for _, n in s["klasser"] if n < min_antal)
    return {
        "fran": fran.isoformat(),
        "till": till.isoformat(),
        "lasar": lasar_text(lasar_for(idag)),
        "min_antal": min_antal,
        "antal_totalt": s["nya"],
        "antal_totalt_fjol": s["nya_fjol"],
        "antal_krankning": kr["antal"] if kr else 0,
        "antal_krankning_fjol": kr["fjol"] if kr else 0,
        "i_tid_andel": s["i_tid_andel"],
        "platser": platser_synliga,
        "platser_dolda": platser_dolda,
        "former": former_synliga,
        "former_dolda": former_dolda,
        "klasser": klasser_synliga,
        "klasser_dolda": klasser_dolda,
    }
