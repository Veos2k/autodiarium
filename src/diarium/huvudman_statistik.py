"""Statistik för styrelsen (docs/plan/2026-11-15_styrelsens_statistik.md, användaren 2026-11-15). Sidan
/huvudman/statistik och filen under Ladda ner.

Styrelsen är huvudman: den följer upp och styr. Måtten svarar på det styrelsen behöver veta, det viktigaste först: vad
som väntar på styrelsen, vad som kommer in jämfört med året innan, om skolan och styrelsen gör det lagen kräver i tid,
och vad utfallet blev. Bara antal, andelar och dagar (ST6): inga namn, rubriker, fritexter eller alias, och ingen
fördelning per klass, kön eller årskurs.
"""
from datetime import date, datetime
from statistics import median
from zoneinfo import ZoneInfo

from . import eht_statistik as ES

STHLM = ZoneInfo("Europe/Stockholm")
SKALOR = {"vecka": "vecka", "manad": "månad", "kvartal": "kvartal", "lasar": "läsår", "ar": "år"}
ANMALAN_SORT = {"KRANKNING": "Kränkande behandling", "FRANVARO": "Frånvaro", "LARM": "Larm"}
BEDOMNING_KORT = {"RACKER": "Räcker", "RACKER_INTE": "Räcker inte", "BRIST": "Brist i verksamheten"}
# Det som väntar på styrelsen (huvudman_ansvar.att_gora), i den ordning det står på sidan.
GORA = (("Bedöma", "Att bedöma", "/huvudman#att-gora"),
        ("Läsa", "Anmälningar och larm att läsa", "/huvudman#att-gora"),
        ("Försenat", "Redovisningar från rektorn som är sena", "/huvudman#att-gora"),
        ("Klagomål", "Klagomål där styrelsen har nästa steg", "/klagomal"),
        ("Personuppgiftsincident", "Incidenter där steget om IMY inte är gjort", "/huvudman#incidenter"))
KANAL_ORDNING = ("E-post", "Brev", "Webbformulär", "Telefon", "Möte", "")
BEGARAN_SORT = {"BEGARAN_TF": "Allmänna handlingar", "BEGARAN_GDPR": "Registerutdrag (GDPR)"}


def _dag(v):
    """Dagen (svensk tid) för en tid ur databasen, eller None."""
    if not v:
        return None
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        try:
            return date.fromisoformat(str(v)[:10])
        except ValueError:
            return None
    return t.astimezone(STHLM).date() if t.tzinfo else t.date()


def _dagar(fran, till):
    a, b = _dag(fran), _dag(till)
    return (b - a).days if a and b and b >= a else None


def _median(tal):
    tal = [t for t in tal if t is not None]
    return round(median(tal)) if tal else None


def _andel(del_, hela):
    return round(100 * del_ / hela) if hela else None


def _i(v, fran, till):
    d = _dag(v)
    return d is not None and fran <= d <= till


def _i_tid(klar, senast, idag):
    """i_tid, sent, forsenad eller pagar, för ett steg med en sista dag."""
    k, s = _dag(klar), _dag(senast)
    if k:
        return "i_tid" if not s or k <= s else "sent"
    return "forsenad" if s and s < idag else "pagar"


def _tidrad(text, raknat):
    klara = raknat["i_tid"] + raknat["sent"]
    alla = klara + raknat["forsenad"] + raknat["pagar"]
    return {"text": text, **raknat, "alla": alla, "andel": _andel(raknat["i_tid"], klara + raknat["forsenad"])}


def _rakna(par, idag):
    r = {"i_tid": 0, "sent": 0, "forsenad": 0, "pagar": 0}
    for klar, senast in par:
        r[_i_tid(klar, senast, idag)] += 1
    return r


def _serier(rader, namn, skala, fran, till):
    """rader: [(datum, sort)] -> (labels, [(namn, värden)]) med en serie per sort i namn."""
    from .statistik import serie, serie_labels
    labels = serie_labels(fran, till, skala)
    ut = []
    for k, n in namn.items():
        s = dict(serie([(d, 1) for d, sort in rader if sort == k], skala, fran, till))
        ut.append((n, [s.get(lbl, 0) for lbl in labels]))
    return labels, ut


def _gora(conn):
    from . import huvudman_ansvar
    alla = huvudman_ansvar.att_gora(conn)
    rader = []
    for sort, text, lank in GORA:
        n = sum(1 for x in alla if x["sort"] == sort)
        if n:
            rader.append({"sort": sort, "text": text, "antal": n, "lank": lank,
                          "aldst": min((_dag(x["sedan"]).isoformat() for x in alla
                                        if x["sort"] == sort and _dag(x["sedan"])), default=None)})
    return {"antal": len(alla), "rader": rader}


def _anmalningar(conn, fran, till, fjol_fran, fjol_till, skala, idag):
    rader = [dict(r) for r in conn.execute("SELECT id, sort, skickad_at, sedd_at FROM huvudman_anmalan")]
    i_per = [r for r in rader if _i(r["skickad_at"], fran, till)]
    fjol = [r for r in rader if _i(r["skickad_at"], fjol_fran, fjol_till)]
    per_sort = [{"sort": n, "antal": sum(1 for r in i_per if r["sort"] == k), "fjol": sum(1 for r in fjol if r["sort"] == k)}
                for k, n in ANMALAN_SORT.items()]
    labels, serier = _serier([(r["skickad_at"], r["sort"]) for r in i_per], ANMALAN_SORT, skala, fran, till)
    ids = {r["id"] for r in i_per}
    steg = [dict(s) for s in conn.execute("SELECT anmalan_id, sort, bedomning, senast, svar_at, skapad_at "
                                          "FROM huvudman_steg ORDER BY id")]
    begaran = [s for s in steg if s["sort"] == "BEGARAN" and s["anmalan_id"] in ids]
    bedom = [s for s in steg if s["sort"] == "BEDOMNING" and s["anmalan_id"] in ids]
    forsta = {}
    for s in bedom:
        forsta.setdefault(s["anmalan_id"], s["skapad_at"])
    skickad = {r["id"]: r["skickad_at"] for r in i_per}
    return {
        "antal": len(i_per), "fjol": len(fjol), "per_sort": per_sort, "labels": labels, "serier": serier,
        "per_period": [[lbl] + [v[i] for _, v in serier] + [sum(v[i] for _, v in serier)] for i, lbl in enumerate(labels)],
        "lasta": sum(1 for r in i_per if r["sedd_at"]), "lasa_dagar": _median(_dagar(r["skickad_at"], r["sedd_at"]) for r in i_per),
        "redovisning": _tidrad("Rektorns redovisningar", _rakna([(s["svar_at"], s["senast"]) for s in begaran], idag)),
        "bedomningar": [(BEDOMNING_KORT[k], sum(1 for s in bedom if s["bedomning"] == k)) for k in BEDOMNING_KORT],
        "bedomda": len(forsta), "bedoma_dagar": _median(_dagar(skickad[a], t) for a, t in forsta.items()),
    }


def _krankning(conn, fran, till, skala, idag):
    s = ES.berakna(conn, fran, till, skala, idag, ("KRANKNING",), {"KRANKNING": "Kränkande behandling"})
    flera = conn.execute(
        "SELECT COUNT(*) FROM (SELECT d.person_id FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id "
        "WHERE a.typ = 'KRANKNING' AND d.roll = 'ELEV' AND d.person_id IS NOT NULL "
        "AND COALESCE(d.del_roll, 'UTSATT') = 'UTSATT' AND substr(a.oppnad_at, 1, 10) BETWEEN ? AND ? "
        "GROUP BY d.person_id HAVING COUNT(DISTINCT a.id) > 1)", (fran.isoformat(), till.isoformat())).fetchone()[0]
    tid = s["tid"][0] if s["tid"] else {"median": None, "antal": 0}
    anm = next((r for r in s["lagkrav"] if r["text"] == dict(ES.LAGKRAV)["anmala"]), None)
    return {"oppna": s["oppna"], "nya": s["nya"], "fjol": s["nya_fjol"], "lagkrav": s["lagkrav"],
            "i_tid_andel": s["i_tid_andel"], "platser": s["platser"], "former": s["former"],
            "tid_median": tid["median"], "avslutade": tid["antal"], "flera": flera, "anmala": anm}


def _klagomal(conn, fran, till, fjol_fran, fjol_till, skala, idag):
    from .klagomal import BESLUT
    alla = [dict(r) for r in conn.execute(
        "SELECT k.*, a.status, a.oppnad_at FROM klagomal k JOIN arende a ON a.id = k.arende_id WHERE a.typ = 'KLAGOMAL'")]
    for k in alla:
        k["datum"] = k["inkom_at"] or k["oppnad_at"]
    i_per = [k for k in alla if _i(k["datum"], fran, till)]
    fjol = [k for k in alla if _i(k["datum"], fjol_fran, fjol_till)]
    labels, serier = _serier([(k["datum"], "K") for k in i_per], {"K": "Klagomål"}, skala, fran, till)
    kanaler = [(x or "Inte angivet", sum(1 for k in i_per if (k["kanal"] or "") == x)) for x in KANAL_ORDNING]
    oppna = [k for k in alla if k["status"] != "AVSLUTAD"]
    brist = [k for k in i_per if k["beslut_typ"] == "BRIST"]
    return {
        "antal": len(i_per), "fjol": len(fjol), "labels": labels, "serier": serier,
        "per_period": [[lbl, serier[0][1][i]] for i, lbl in enumerate(labels)],
        "kanaler": [(n, a) for n, a in kanaler if a],
        "kvitterade": sum(1 for k in i_per if k["bekraftad_at"]),
        "kvitto_dagar": _median(_dagar(k["datum"], k["bekraftad_at"]) for k in i_per if k["bekraftad_at"]),
        "beslutade": sum(1 for k in i_per if k["beslut_at"]),
        "beslut_dagar": _median(_dagar(k["datum"], k["beslut_at"]) for k in i_per if k["beslut_at"]),
        "utfall": [(BESLUT[t], sum(1 for k in i_per if k["beslut_typ"] == t)) for t in BESLUT]
                  + [("Inget beslut än", sum(1 for k in i_per if not k["beslut_typ"]))],
        "besked": sum(1 for k in i_per if k["aterkoppling_at"]),
        "tider": [_tidrad("Rektorns yttrande", _rakna([(k["yttrande_at"], k["yttrande_senast"]) for k in i_per
                                                        if k["yttrande_begart_at"]], idag)),
                  _tidrad("Återrapport om bristen", _rakna([(k["atgardad_at"], k["atgard_senast"]) for k in brist], idag))],
        "brist": len(brist), "atgard_bedomd": sum(1 for k in brist if k["atgard_bedomd_at"]),
        "oppna": len(oppna), "aldst_dagar": max((_dagar(k["datum"], idag.isoformat()) or 0 for k in oppna), default=None),
    }


def _handlingar(conn, fran, till, fjol_fran, fjol_till, idag):
    from .overklagande import UTFALL
    beg = [dict(r) for r in conn.execute(
        "SELECT b.id, b.arende_id, b.mottagen_at, b.tidsmal_at, b.status, b.expedierad_at, b.lamnad_at, a.typ, "
        "a.avslutad_at FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.status <> 'MAKULERAD'")]
    beslut = {}
    for r in conn.execute("SELECT arende_id, typ, beslutat_at FROM beslut WHERE typ IN ('UTLAMNANDE', 'DELVIS_AVSLAG', 'AVSLAG') "
                          "ORDER BY beslutat_at"):
        beslut.setdefault(r["arende_id"], dict(r))
    sorter = []
    i_per_alla = []
    for typ, namn in BEGARAN_SORT.items():
        i_per = [b for b in beg if b["typ"] == typ and _i(b["mottagen_at"], fran, till)]
        i_per_alla += i_per
        par = []
        for b in i_per:
            bs = beslut.get(b["arende_id"])
            klar = b["expedierad_at"] or b["lamnad_at"] or (bs or {}).get("beslutat_at") or b["avslutad_at"]
            b["klar"] = klar
            par.append((klar, b["tidsmal_at"]))
        rad = _tidrad(namn, _rakna(par, idag))
        rad["fjol"] = sum(1 for b in beg if b["typ"] == typ and _i(b["mottagen_at"], fjol_fran, fjol_till))
        rad["dagar"] = _median(_dagar(b["mottagen_at"], b["klar"]) for b in i_per if b["klar"])
        sorter.append(rad)
    ids = {b["arende_id"] for b in i_per_alla}
    avslag = sum(1 for a, bs in beslut.items() if a in ids and bs["typ"] == "AVSLAG")
    delvis = sum(1 for a, bs in beslut.items() if a in ids and bs["typ"] == "DELVIS_AVSLAG")
    klara = sum(1 for b in i_per_alla if b["klar"])
    utfall = [("Lämnades ut helt", max(klara - avslag - delvis, 0)), ("Delvis avslag", delvis), ("Avslag", avslag)]
    ov = [dict(r) for r in conn.execute("SELECT inkom_at, status, dom_utfall FROM overklagande")]
    ov_per = [o for o in ov if _i(o["inkom_at"], fran, till)]
    inc = [dict(r) for r in conn.execute(
        "SELECT a.oppnad_at, a.tidsmal_at, (SELECT klar_at FROM arende_uppgift u WHERE u.arende_id = a.id "
        "AND u.mall = 'IMY_72H' ORDER BY u.id LIMIT 1) AS klar_at FROM arende a WHERE a.typ = 'PU_INCIDENT'")]
    inc_per = [i for i in inc if _i(i["oppnad_at"], fran, till)]
    rakna_inc = {"i_tid": 0, "sent": 0, "forsenad": 0, "pagar": 0}
    for i in inc_per:
        k = i["klar_at"]
        try:
            mal = datetime.fromisoformat(i["tidsmal_at"]) if i["tidsmal_at"] else None
            kt = datetime.fromisoformat(k) if k else None
        except ValueError:
            mal = kt = None
        if kt:
            rakna_inc["i_tid" if not mal or kt <= mal else "sent"] += 1
        else:
            rakna_inc["forsenad" if mal and mal < datetime.now(STHLM) else "pagar"] += 1
    return {
        "sorter": sorter, "antal": len(i_per_alla), "utfall": utfall if klara else [],
        "overklagade": len(ov_per),
        "domar": [("Kammarrätten: " + UTFALL.get(k, k).lower(), sum(1 for o in ov_per if o["dom_utfall"] == k))
                  for k in dict.fromkeys(o["dom_utfall"] for o in ov_per if o["dom_utfall"])],
        "incidenter": len(inc_per), "imy": _tidrad("Anmäla till IMY eller skriva varför inte, inom 72 timmar", rakna_inc),
    }


def _diariet(conn, fran, till):
    from .statistik import dagens_slut
    r = conn.execute(
        "SELECT SUM(riktning = 'INKOMMEN'), SUM(riktning = 'UPPRATTAD') FROM handling WHERE gallrad_at IS NULL "
        "AND process_kod IS NOT NULL AND COALESCE(inkom_at, upprattad_at) >= ? AND COALESCE(inkom_at, upprattad_at) <= ?",
        (fran.isoformat(), dagens_slut(till.isoformat()))).fetchone()
    vantar = conn.execute("SELECT COUNT(*) FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL "
                          "AND granskad_av IS NULL").fetchone()[0]
    return {"inkomna": r[0] or 0, "upprattade": r[1] or 0, "vantar": vantar}


def berakna(conn, fran, till, skala, idag):
    """Alla mått för perioden fran–till (date), och läget just nu. Jämförelsen är samma period ett år tidigare."""
    fjol_fran, fjol_till = ES.ett_ar_innan(fran), ES.ett_ar_innan(till)
    s = {"gora": _gora(conn),
         "anm": _anmalningar(conn, fran, till, fjol_fran, fjol_till, skala, idag),
         "kr": _krankning(conn, fran, till, skala, idag),
         "kl": _klagomal(conn, fran, till, fjol_fran, fjol_till, skala, idag),
         "ha": _handlingar(conn, fran, till, fjol_fran, fjol_till, idag),
         "di": _diariet(conn, fran, till),
         "fjol_fran": fjol_fran.isoformat(), "fjol_till": fjol_till.isoformat()}
    tider = [s["kr"]["anmala"]] if s["kr"]["anmala"] else []
    tider += [s["anm"]["redovisning"]] + s["kl"]["tider"] + s["ha"]["sorter"] + [s["ha"]["imy"]]
    i_tid = sum(t["i_tid"] for t in tider)
    bedomda = sum(t["i_tid"] + t["sent"] + t["forsenad"] for t in tider)
    s["i_tid_andel"], s["forsenade_nu"] = _andel(i_tid, bedomda), sum(t["forsenad"] for t in tider)
    s["sammanfattning"] = sammanfattning(s)
    return s


def _antal(n, en, flera):
    return f"{n} {en if n == 1 else flera}"


def _jamfor(n, fjol):
    if n == fjol:
        return "lika många som samma period ett år tidigare"
    return f"{abs(n - fjol)} {'fler' if n > fjol else 'färre'} än samma period ett år tidigare ({fjol})"


def sammanfattning(s):
    """ST3: perioden i några meningar, med fasta texter (ingen AI)."""
    m = []
    a, kr, kl, ha = s["anm"], s["kr"], s["kl"], s["ha"]
    krank = next(r for r in a["per_sort"] if r["sort"] == ANMALAN_SORT["KRANKNING"])
    m.append(f"Styrelsen fick {_antal(krank['antal'], 'anmälan', 'anmälningar')} om kränkande behandling, "
             f"{_jamfor(krank['antal'], krank['fjol'])}.")
    if kr["anmala"] and kr["anmala"]["i_tid"] + kr["anmala"]["sent"]:
        r = kr["anmala"]
        m.append(f"Rektorn anmälde {r['i_tid']} av {r['i_tid'] + r['sent']} till huvudmannen i tid.")
    ovr = [r for r in a["per_sort"] if r["sort"] != krank["sort"] and r["antal"]]
    if ovr:
        m.append("Dessutom kom " + " och ".join(
            _antal(r["antal"], "anmälan om frånvaro" if r["sort"] == "Frånvaro" else "larm",
                   "anmälningar om frånvaro" if r["sort"] == "Frånvaro" else "larm") for r in ovr) + ".")
    m.append(f"{_antal(kl['antal'], 'klagomål', 'klagomål').capitalize()} kom in, {_jamfor(kl['antal'], kl['fjol'])}."
             if kl["antal"] or kl["fjol"] else "Inga klagomål kom in.")
    if kl["antal"]:
        m.append(f"{kl['kvitterade']} har fått ett kvitto och {kl['beslutade']} har ett beslut"
                 + (f". Styrelsen konstaterade brist i {kl['brist']}" if kl["brist"] else "") + ".")
    if ha["antal"]:
        m.append(f"{_antal(ha['antal'], 'begäran', 'begäranden').capitalize()} om allmänna handlingar eller "
                 f"registerutdrag kom in.")
    if ha["incidenter"]:
        m.append(f"{_antal(ha['incidenter'], 'personuppgiftsincident', 'personuppgiftsincidenter').capitalize()} "
                 f"registrerades.")
    if s["forsenade_nu"]:
        m.append(f"Just nu är {s['forsenade_nu']} {'steg försenat' if s['forsenade_nu'] == 1 else 'steg försenade'}: "
                 "sista dagen har passerat.")
    g = s["gora"]["antal"]
    m.append(f"{_antal(g, 'sak', 'saker').capitalize()} väntar på styrelsen just nu." if g
             else "Inget väntar på styrelsen just nu.")
    return m


# --- Sidan och filen ------------------------------------------------------------------------------------------------
SNABBVAL = ("Det här läsåret", "Förra läsåret", "Det här året", "Förra året", "Senaste 12 månaderna")


def _datum(v, standard):
    try:
        return date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return standard


def vy(conn, qp, idag):
    """ST2: urvalet ur adressen (qp), alla mått och diagrammen. Samma för sidan och för Ladda ner."""
    from urllib.parse import urlencode
    from .diagram import period_kort, ring, stapel
    skala = qp.get("skala", "manad")
    if skala not in SKALOR:
        skala = "manad"
    lasar = ES.lasar_for(idag)
    fran = _datum(qp.get("fran"), date(lasar, 7, 1))
    till = _datum(qp.get("till"), idag)
    if fran > till:
        fran, till = till, fran
    s = berakna(conn, fran, till, skala, idag)
    namn = SKALOR[skala]
    kort = lambda lbl: " ".join(x for x in period_kort(lbl) if x)
    for d in (s["anm"], s["kl"]):
        d["per_period"] = [[kort(r[0])] + r[1:] for r in d["per_period"]]
    anm_serier = [x for x in s["anm"]["serier"] if any(x[1])] or s["anm"]["serier"][:1]
    snabb = [(SNABBVAL[0], date(lasar, 7, 1), idag), (SNABBVAL[1], date(lasar - 1, 7, 1), date(lasar, 6, 30)),
             (SNABBVAL[2], date(idag.year, 1, 1), idag), (SNABBVAL[3], date(idag.year - 1, 1, 1), date(idag.year - 1, 12, 31)),
             (SNABBVAL[4], ES.ett_ar_innan(idag), idag)]
    period_text = f"{fran.isoformat()} – {till.isoformat()}"
    return {
        "s": s, "skala": skala, "skala_namn": namn, "fran": fran.isoformat(), "till": till.isoformat(),
        "period_text": period_text, "jamfor": f"{s['fjol_fran']} – {s['fjol_till']}",
        "qs": urlencode([("skala", skala), ("fran", fran.isoformat()), ("till", till.isoformat())]),
        "snabb": [(t, urlencode([("skala", skala), ("fran", f.isoformat()), ("till", x.isoformat())]),
                   f == fran and x == till) for t, f, x in snabb],
        "d_anm": stapel(anm_serier, s["anm"]["labels"], f"Anmälningar till huvudmannen per {namn}", staplad=True,
                        rubrik=False, bredd=900),
        "d_kl": stapel(s["kl"]["serier"], s["kl"]["labels"], f"Klagomål per {namn}", rubrik=False, bredd=900),
        "d_utfall": ring([x for x in s["kl"]["utfall"] if x[1]], "Klagomålens beslut"),
        "d_bedom": ring(s["anm"]["bedomningar"], "Styrelsens bedömningar"),
    }


def _tidtabell(R, rubrik, rader):
    return R.tabell(rubrik, ["Steg", "I tid", "Sent", "Försenade nu", "Pågår", "Andel i tid"],
                    [[r["text"], r["i_tid"], r["sent"], r["forsenad"], r["pagar"],
                      "–" if r["andel"] is None else f"{r['andel']} %"] for r in rader])


def _streck(v, enhet=""):
    return "–" if v is None else f"{v}{enhet}"


def nyckeltal(c):
    """ST4: [(etikett, tal, text)], samma på sidan och i filen."""
    s = c["s"]
    krank = next(r for r in s["anm"]["per_sort"] if r["sort"] == ANMALAN_SORT["KRANKNING"])
    return [("Väntar på styrelsen", s["gora"]["antal"], "just nu"),
            ("Anmälningar om kränkande behandling", krank["antal"], f"ett år tidigare: {krank['fjol']}"),
            ("Klagomål", s["kl"]["antal"], f"ett år tidigare: {s['kl']['fjol']}"),
            ("Lagens steg i tid", _streck(s["i_tid_andel"], " %"),
             (f"{s['forsenade_nu']} {'försenat' if s['forsenade_nu'] == 1 else 'försenade'} just nu"
              if s["forsenade_nu"] else "inget försenat just nu"))]


def rapport(c):
    """ST7: sidan som en rapport (statistik_rapport), del för del i samma ordning."""
    from . import statistik_rapport as R
    T, s = R.tabell, c["s"]
    a, kr, kl, ha, di = s["anm"], s["kr"], s["kl"], s["ha"], s["di"]
    return R.rapport(
        "Statistik för styrelsen", f"{c['period_text']}, per {c['skala_namn']}", "hela verksamheten",
        nyckeltal(c),
        [R.del_("Sammanfattning", " ".join(s["sammanfattning"])),
         R.del_("Att göra för styrelsen just nu", None, None,
                [T("Att göra", ["Vad", "Antal", "Äldst sedan"],
                   [[r["text"], r["antal"], _streck(r["aldst"])] for r in s["gora"]["rader"]])]),
         R.del_("Anmälningar till huvudmannen", None, c["d_anm"],
                [T("Per sort", ["Sort", "Perioden", f"Ett år tidigare ({c['jamfor']})"],
                   [[r["sort"], r["antal"], r["fjol"]] for r in a["per_sort"]]),
                 T(f"Per {c['skala_namn']}", ["Period"] + [n for n, _ in a["serier"]] + ["Totalt"], a["per_period"]),
                 _tidtabell(R, "Styrelsens begäran om redovisning", [a["redovisning"]]),
                 T("Styrelsens bedömningar", ["Bedömning", "Antal"], a["bedomningar"])],
                [("Lästa av styrelsen", f"{a['lasta']} av {a['antal']}"),
                 ("Dagar till läst (median)", _streck(a["lasa_dagar"])),
                 ("Dagar till styrelsens bedömning (median)", _streck(a["bedoma_dagar"]))]),
         R.del_("Kränkande behandling i skolan", None, None,
                [_tidtabell(R, "Lagens steg", kr["lagkrav"]),
                 T("Var", ["Plats", "Antal"], kr["platser"]), T("Hur", ["Form", "Antal"], kr["former"])],
                [("Nya ärenden", kr["nya"]), ("Ett år tidigare", kr["fjol"]), ("Öppna just nu", kr["oppna"]),
                 ("Dagar från öppnat till avslutat (median)", _streck(kr["tid_median"])),
                 ("Elever som är utsatta i fler än ett ärende", kr["flera"])]),
         R.del_("Klagomål", None, c["d_kl"],
                [T("Hur klagomålen kom in", ["Kanal", "Antal"], kl["kanaler"]),
                 T("Beslut", ["Beslut", "Antal"], kl["utfall"]),
                 _tidtabell(R, "Rektorns steg i tid", kl["tider"])],
                [("Kom in", kl["antal"]), ("Har fått ett kvitto", kl["kvitterade"]),
                 ("Dagar till kvitto (median)", _streck(kl["kvitto_dagar"])), ("Har ett beslut", kl["beslutade"]),
                 ("Dagar till beslut (median)", _streck(kl["beslut_dagar"])), ("Klaganden har fått besked", kl["besked"]),
                 ("Öppna just nu", kl["oppna"]), ("Äldsta öppna, dagar", _streck(kl["aldst_dagar"]))]),
         R.del_("Allmänna handlingar och personuppgifter", None, None,
                [T("Begäran", ["Sort", "Kom in", "Ett år tidigare", "I tid", "Sent", "Försenade nu", "Pågår",
                               "Dagar (median)"],
                   [[r["text"], r["alla"], r["fjol"], r["i_tid"], r["sent"], r["forsenad"], r["pagar"], _streck(r["dagar"])]
                    for r in ha["sorter"]]),
                 T("Utfall", ["Utfall", "Antal"], ha["utfall"]),
                 _tidtabell(R, "Personuppgiftsincidenter", [ha["imy"]])],
                [("Överklagade beslut", ha["overklagade"]), ("Personuppgiftsincidenter", ha["incidenter"])]),
         R.del_("Diariet", None, None, (),
                [("Inkomna handlingar", di["inkomna"]), ("Upprättade handlingar", di["upprattade"]),
                 ("Väntar på granskning just nu", di["vantar"])])])
