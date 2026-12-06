"""Statistiksidor och nedladdning för diariet (/statistik, /statistik/export) och elevhälsan
(/eht/statistik, /eht/statistik/export). Flyttat ur ui.py 2026-11-22 som ett steg i att dela upp de stora modulerna
efter område (analysen 2026-11-02, 4.1)."""
from datetime import date as _date, datetime, timedelta
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.responses import Response


def registrera_rutter(app, require_user):
    from .api import get_db
    from .ui import datum_param, render_template

    def _eht_user(request):
        user = require_user(request)
        if user["roll"] not in ("EHT", "BESLUTSFATTARE"):
            raise HTTPException(403, "Bara elevhälsoteamet och rektorn arbetar i EHT.")
        return user

    VERKSAMHET_VAL = (("", "Alla verksamheter"), ("forskola", "Förskola"),
                      ("fritidshem", "Fritidshem"), ("grundskola", "Grundskola"))

    def _statistik_urval(request):
        """Rollen och urvalet för diariets statistik: (user, skala, fran, till, verksamhet)."""
        user = require_user(request)
        if user["roll"] not in ("ADMIN", "REVISOR", "BESLUTSFATTARE") and not user.get("sysadmin"):
            raise HTTPException(403, "Statistiken är för registratorn, rektorn (beslutsfattaren), revisorn och systemadministratören.")
        qp = request.query_params
        skala = qp.get("skala", "manad")
        if skala not in ("vecka", "manad", "kvartal", "lasar", "ar"):
            skala = "manad"
        verksamhet = qp.get("verksamhet", "")
        if verksamhet not in {k for k, _ in VERKSAMHET_VAL}:
            verksamhet = ""
        nu = datetime.now()
        till = datum_param(qp.get("till"), nu.strftime("%Y-%m-%d"))
        fran = datum_param(qp.get("fran"), (nu - timedelta(days=365)).strftime("%Y-%m-%d"))
        return user, skala, fran, till, verksamhet

    def _statistik_data(skala, fran, till, verksamhet=""):
        """Allt som statistiksidan visar, och som Ladda ner lägger i filen (samma siffror, användaren 2026-11-02)."""
        from .eht_statistik import ett_ar_innan
        from .statistik import handlingar_per_period, handlingar_per_process, kanal_fordelning, \
            begaran_per_period, handlangningstid, tidsmal_andel, utfall_fordelning, sekretess_andel, \
            arenden_status, granskningstid, gallring_per_period, krankande_per_period
        from .diagram import stapel, ring, period_kort
        fjol_fran = ett_ar_innan(_date.fromisoformat(fran)).isoformat()
        fjol_till = ett_ar_innan(_date.fromisoformat(till)).isoformat()
        v = verksamhet or None
        conn = get_db()
        try:
            m1 = handlingar_per_period(conn, fran, till, skala, verksamhet=v)
            m2 = handlingar_per_process(conn, fran, till, verksamhet=v)
            m3 = kanal_fordelning(conn, fran, till, verksamhet=v)
            m4 = begaran_per_period(conn, fran, till, skala)
            m5 = handlangningstid(conn, fran, till)
            m6 = tidsmal_andel(conn, fran, till)
            m7 = utfall_fordelning(conn, fran, till)
            m8 = sekretess_andel(conn, fran, till, verksamhet=v)
            m9 = arenden_status(conn)
            m10 = granskningstid(conn, fran, till, verksamhet=v)
            m12 = gallring_per_period(conn, fran, till, skala, verksamhet=v)
            m13 = krankande_per_period(conn, fran, till, skala, verksamhet=v)
            # Jämförelse med samma period ett år tidigare (analysen 2026-11-02, 6.2).
            f_m1 = handlingar_per_period(conn, fjol_fran, fjol_till, skala, verksamhet=v)
            f_m6 = tidsmal_andel(conn, fjol_fran, fjol_till)
            f_m8 = sekretess_andel(conn, fjol_fran, fjol_till, verksamhet=v)
            f_m12 = gallring_per_period(conn, fjol_fran, fjol_till, skala, verksamhet=v)
            f_m13 = krankande_per_period(conn, fjol_fran, fjol_till, skala, verksamhet=v)
        finally:
            conn.close()
        fjol = {
            "fran": fjol_fran,
            "till": fjol_till,
            "inkomna": sum(f_m1["serier"][0][1]),
            "upprattade": sum(f_m1["serier"][1][1]),
            "nya_handlingar": sum(f_m1["serier"][0][1]) + sum(f_m1["serier"][1][1]),
            "begaran_total": f_m6["total"],
            "begaran_pct": f_m6["pct"],
            "sekretess_pct": f_m8["pct"],
            "sekretess_med": f_m8["med"],
            "sekretess_total": f_m8["total"],
            "gallrade": sum(f_m12["values"]),
            "krankande": sum(f_m13["values"]),
        }
        from .ui import KODER
        jamfor = f"{fjol_fran} – {fjol_till}"
        m3_delar_map = {}
        for k, antal in m3["delar"]:
            namn = KODER.get(k, k)
            m3_delar_map[namn] = m3_delar_map.get(namn, 0) + antal
        m3_delar = list(m3_delar_map.items())
        d1 = stapel(m1["serier"], m1["labels"], "Handlingar per period", staplad=False, rubrik=False)
        d2 = stapel([("Process", [d[1] for d in m2["delar"]])],
                    ["Utan process" if d[0] == "Ej process" else d[0] for d in m2["delar"]],
                    "Handlingar per process", liggande=False, rubrik=False, bredd=380)
        d3 = ring(m3_delar, "Kanal")
        d4 = stapel(m4["serier"], m4["labels"], "Begäranden per period", staplad=False, rubrik=False)
        d12 = stapel([("Gallrade", m12["values"])], m12["labels"], "Gallrade handlingar per period", rubrik=False, bredd=380)
        d13 = stapel([("Kränkande behandling", m13["values"])], m13["labels"], "Kränkande behandling per period",
                     rubrik=False, bredd=380)
        d9 = stapel([("Öppna ärenden", list(m9["aldre"].values()))], [f"{k} dagar" for k in m9["aldre"]],
                    "Öppna ärenden efter ålder", rubrik=False, bredd=380)

        def _period(lbl):  # i tabellerna: okt 2026, v. 42 2026
            t, ar = period_kort(lbl)
            return f"{t} {ar}" if ar else t

        def _rader(labels, serier):
            return [[_period(lbl)] + [v[i] if i < len(v) else 0 for _, v in serier] for i, lbl in enumerate(labels)]

        kpi = [
            {"tal": sum(m1["serier"][0][1]) + sum(m1["serier"][1][1]), "etikett": "Nya handlingar",
             "text": f"med datum under perioden · ett år tidigare: {fjol['nya_handlingar']}"},
            {"tal": m6["total"], "etikett": "Begäranden",
             "text": (f"{m6['pct']} % klara inom tidsmålet" if m6["bedomda"] else "ingen klar än")
             + f" · ett år tidigare: {fjol['begaran_total']}"},
            {"tal": f"{m8['pct']} %", "etikett": "Handlingar med sekretess",
             "text": f"{m8['med']} av {m8['total']} · ett år tidigare: {fjol['sekretess_pct']} %"},
            {"tal": m9["status"].get("OPPEN", 0), "etikett": "Öppna ärenden", "text": f"{m9['status'].get('AVSLUTAD', 0)} avslutade"},
        ]
        skala_namn = {"vecka": "vecka", "manad": "månad", "kvartal": "kvartal", "lasar": "läsår", "ar": "år"}[skala]
        return {
            "skala": skala, "fran": fran, "till": till, "kpi": kpi, "fjol": fjol, "jamfor": jamfor,
            "d1": d1, "m1_labels": m1["labels"], "m1_serier": m1["serier"],
            "d2": d2, "m2_delar": m2["delar"],
            "d3": d3, "m3_delar": m3_delar,
            "d4": d4, "m4_labels": m4["labels"], "m4_serier": m4["serier"],
            "d12": d12, "m12_labels": m12["labels"],
            "d13": d13, "m13_labels": m13["labels"], "d9": d9,
            "m1_rader": _rader(m1["labels"], m1["serier"]), "m4_rader": _rader(m4["labels"], m4["serier"]),
            "m12_rader": _rader(m12["labels"], [("", m12["values"])]),
            "m13_rader": _rader(m13["labels"], [("", m13["values"])]),
            "m9_rader": [(f"{k} dagar", v) for k, v in m9["aldre"].items()],
            "m1_summa": {"inkomna": sum(m1["serier"][0][1]), "upprattade": sum(m1["serier"][1][1])},
            "m12_summa": sum(m12["values"]),
            "m13_summa": sum(m13["values"]),
            "skala_namn": skala_namn,
            "period_text": f"från {fran} till {till}",
            "m5": m5, "m6": m6, "m7": m7, "m8": m8, "m9": m9, "m10": m10,
            "matt": {"handlingar_per_period": m1, "handlingar_per_process": m2, "kanal_fordelning": m3,
                     "begaran_per_period": m4, "handlangningstid": m5, "tidsmal_andel": m6, "utfall_fordelning": m7,
                     "sekretess_andel": m8, "arenden_status": m9, "granskningstid": m10, "gallring_per_period": m12,
                     "krankande_per_period": m13, "fjol": fjol},
        }

    def _statistik_rapport(c):
        """Sidan som en rapport, del för del i samma ordning (statistik_rapport)."""
        from . import statistik_rapport as R
        T = R.tabell
        utfall = [(n, a) for n, a in c["m7"]["delar"]]
        return R.rapport(
            "Statistik för diariet",
            f"{c['fran']} – {c['till']}, per {c['skala_namn']} (jämfört med {c['jamfor']})", "",
            [(k["etikett"], k["tal"], k["text"]) for k in c["kpi"]],
            [R.del_(f"Handlingar per {c['skala_namn']}",
                    f"{c['m1_summa']['inkomna']} inkomna och {c['m1_summa']['upprattade']} upprättade handlingar "
                    f"{c['period_text']} (samma period ett år tidigare, {c['jamfor']}: {c['fjol']['nya_handlingar']}). "
                    "Räknat på handlingens datum, inte på när den registrerades. Gallrade och makulerade handlingar räknas inte.",
                    c["d1"], [T("Handlingar per period", ["Period"] + [n for n, _ in c["m1_serier"]], c["m1_rader"])]),
             R.del_("Per process", None, c["d2"], [T("Handlingar per process", ["Process", "Antal"], c["m2_delar"])]),
             R.del_("Hur handlingarna kom in", None, c["d3"], [T("Kanal", ["Kanal", "Antal"], c["m3_delar"])]),
             R.del_("Begäranden om allmänna handlingar och personuppgifter", None, c["d4"],
                    [T("Begäranden per period", ["Period"] + [n for n, _ in c["m4_serier"]], c["m4_rader"]),
                     T("Utfall", ["Utfall", "Antal"], utfall) if utfall else None],
                    [("Klara inom tidsmålet", (f"{c['m6']['pct']} % ({c['m6']['inom']} av {c['m6']['bedomda']} som är klara eller försenade)"
                                              if c["m6"]["bedomda"] else "–")),
                     ("Handläggningstid, median (dagar)", c["m5"]["median"] if utfall else "–"),
                     ("Nio av tio klara inom (dagar)", c["m5"]["p90"] if utfall else "–")]),
             R.del_("Ärenden", f"{c['m9']['status'].get('OPPEN', 0)} öppna och {c['m9']['status'].get('AVSLUTAD', 0)} "
                               "avslutade. Så länge har de öppna varit öppna:", c["d9"],
                    [T("Ålder på öppna ärenden", ["Ålder", "Antal"], c["m9_rader"])]),
             R.del_("Sekretess och granskning", None, None,
                    [T("Vanligaste lagrum", ["Lagrum", "Antal"], c["m8"].get("top_lagrum") or []) if c["m8"].get("top_lagrum") else None],
                    [("Handlingar med sekretessmarkering", f"{c['m8']['pct']} % ({c['m8']['med']} av {c['m8']['total']})"),
                     ("Från intag till granskad, median (dagar)", c["m10"]["median"])]),
             R.del_("Handlingar om kränkande behandling",
                    f"{c['m13_summa']} under perioden (ett år tidigare: {c['fjol']['krankande']}). Handlingar i ärenden om "
                    "kränkande behandling och handlingar med ämnet Kränkande behandling.", c["d13"],
                    [T("Kränkande behandling per period", ["Period", "Handlingar"], c["m13_rader"])]),
             R.del_("Gallrade handlingar",
                    f"{c['m12_summa']} under perioden (ett år tidigare: {c['fjol']['gallrade']}).", c["d12"],
                    [T("Gallrade handlingar per period", ["Period", "Gallrade"], c["m12_rader"])])])

    @app.get("/statistik")
    async def statistik_page(request: Request):
        """Statistik: aggregerade nyckeltal. Rollerna REVISOR, BESLUTSFATTARE och SYSADMIN."""
        from .statistik_rapport import FORMAT, SIDAN
        user, skala, fran, till, verksamhet = _statistik_urval(request)
        c = _statistik_data(skala, fran, till, verksamhet)
        html = render_template("statistik.html", {
            **c, "active": "statistik", "user": user, "ladda_ner": [(f, FORMAT[f][0]) for f in SIDAN],
            "skala_val": [("vecka", "Vecka"), ("manad", "Månad"), ("kvartal", "Kvartal"), ("lasar", "Läsår"), ("ar", "År")],
            "verksamhet": verksamhet, "verksamhet_val": VERKSAMHET_VAL,
        })
        return Response(html, media_type="text/html")

    @app.get("/statistik/export")
    async def statistik_export(request: Request):
        """Ladda ner statistiken: allt som sidan visar för urvalet (alla diagram, tabeller och nyckeltal), som Excel,
        CSV, PDF, PowerPoint, JSON, SVG eller PNG (användaren 2026-11-02)."""
        from . import statistik_rapport as R
        _user, skala, fran, till, verksamhet = _statistik_urval(request)
        format_ = request.query_params.get("format", "csv")
        if format_ not in R.FORMAT:
            raise HTTPException(400, f"Okänt format: {format_}")
        c = _statistik_data(skala, fran, till, verksamhet)
        innehall, mime = R.fil(_statistik_rapport(c), format_, extra_json={"matt": c["matt"]})
        return Response(innehall, media_type=mime, headers={
            "Content-Disposition": f'attachment; filename="statistik-{skala}-{fran}-{till}.{format_}"'})

    def _eht_statistik_data(request):
        """Urvalet och alla mått för elevhälsans statistik: samma för sidan och för Ladda ner."""
        from .service import ELEVARENDE_TYPER, ARENDE_TYPER, stockholm_now
        from . import eht_statistik as ES
        from .diagram import stapel, period_kort
        user = _eht_user(request)
        idag = stockholm_now().date()
        qp = request.query_params
        skala = qp.get("skala", "manad")
        if skala not in ("vecka", "manad", "kvartal", "lasar", "ar"):
            skala = "manad"
        s_fran, s_till = ES.standard_period(idag)
        till = _date.fromisoformat(datum_param(qp.get("till"), s_till.isoformat()))
        fran = _date.fromisoformat(datum_param(qp.get("fran"), s_fran.isoformat()))
        if fran > till:
            fran, till = till, fran
        if fran.year < 2000 or till.year < 2000:
            fran, till = s_fran, s_till
        conn = get_db()
        try:
            typ_namn = {k: ARENDE_TYPER[k] for k in ELEVARENDE_TYPER}
            mojliga = ES.urval_val(ES.elever_per_arende(conn, ELEVARENDE_TYPER))
            urval = {"arskurs": [x for x in qp.getlist("ak") if x in mojliga["arskurs"]],
                     "klass": [x for x in qp.getlist("klass") if x in mojliga["klass"]],
                     "kon": [x for x in qp.getlist("kon") if x in mojliga["kon"]]}
            if urval["arskurs"]:
                mojliga["klass"] = [k for k in mojliga["klass"] if ES.arskurs(k) in urval["arskurs"] or k in urval["klass"]]
            s = ES.berakna(conn, fran, till, skala, idag, ELEVARENDE_TYPER, typ_namn, urval)
        finally:
            conn.close()
        skala_namn = {"vecka": "vecka", "manad": "månad", "kvartal": "kvartal", "lasar": "läsår", "ar": "år"}[skala]
        jamfor = f"{s['fjol_fran']} – {s['fjol_till']}"
        s["per_period"] = [[" ".join(x for x in period_kort(r[0]) if x)] + r[1:] for r in s["per_period"]]
        d_typ = stapel([("Perioden", [r["antal"] for r in s["per_typ"]]), ("Ett år tidigare", [r["fjol"] for r in s["per_typ"]])],
                       [r["typ"] for r in s["per_typ"]], "Nya elevärenden per sort", rubrik=False, bredd=900)
        d_period = stapel(s["serier"], s["labels"], f"Nya elevärenden per {skala_namn}", staplad=True, rubrik=False,
                          bredd=900)
        ak_skola = [x for x in urval["arskurs"] if x not in ("Förskola", "Fritidshem")]
        ak_ovrig = [x for x in urval["arskurs"] if x in ("Förskola", "Fritidshem")]
        ak_delar = (["årskurs " + " eller ".join(ak_skola)] if ak_skola else []) + ak_ovrig
        delar = ([" eller ".join(ak_delar)] if ak_delar else []) \
            + (["klass " + " eller ".join(urval["klass"])] if urval["klass"] else []) \
            + ([" eller ".join(ES.KON_URVAL[k].lower() for k in urval["kon"])] if urval["kon"] else [])
        period_text = f"från {fran} till {till}"
        lasar = ES.lasar_for(idag)
        snabb = [("Det här läsåret", _date(lasar, 7, 1), idag), ("Förra läsåret", _date(lasar - 1, 7, 1), _date(lasar, 6, 30)),
                 ("Senaste 12 månaderna", ES.ett_ar_innan(idag), idag)]
        urval_qs = [("ak", x) for x in urval["arskurs"]] + [("klass", x) for x in urval["klass"]] + [("kon", x) for x in urval["kon"]]
        period_qs = urlencode([("skala", skala), ("fran", fran.isoformat()), ("till", till.isoformat())])
        return {
            "user": user, "s": s, "val": mojliga, "urval": urval, "kon_namn": ES.KON_URVAL,
            "har_urval": bool(delar), "urval_text": (", ".join(delar) if delar else "alla elever") + ", " + period_text,
            "urval_kort": ", ".join(delar) if delar else "alla elever",
            "skala": skala, "skala_namn": skala_namn, "fran": fran.isoformat(), "till": till.isoformat(),
            "period_text": period_text, "jamfor": jamfor, "d_typ": d_typ, "d_period": d_period,
            "snabb": [(t, urlencode([("skala", skala), ("fran", f.isoformat()), ("till", x.isoformat())] + urval_qs))
                      for t, f, x in snabb],
            "period_qs": period_qs, "alla_qs": urlencode([("skala", skala), ("fran", fran.isoformat()), ("till", till.isoformat())] + urval_qs),
        }

    def _eht_statistik_rapport(c):
        """Elevhälsans statistik som en rapport, del för del i sidans ordning (statistik_rapport)."""
        from . import statistik_rapport as R
        T, s = R.tabell, c["s"]
        lag = [[r["text"], r["i_tid"], r["sent"], r["forsenad"], r["pagar"], "–" if r["andel"] is None else f"{r['andel']} %"]
               for r in s["lagkrav"]]
        return R.rapport(
            "Statistik för elevhälsan", f"{c['fran']} – {c['till']}, per {c['skala_namn']}",
            c["urval_kort"],
            [("Öppna elevärenden", s["oppna"], "just nu"), ("Försenade uppgifter", s["sena_nu"], "tidsmålet har passerat, just nu"),
             ("Nya elevärenden", s["nya"], f"{c['period_text']} · samma period ett år tidigare: {s['nya_fjol']}"),
             ("Uppgifter gjorda i tid", "–" if s["i_tid_andel"] is None else f"{s['i_tid_andel']} %", "av lagens steg")],
            [R.del_("Gör skolan det lagen kräver i tid?", None, None,
                    [T("Lagens steg", ["Steg", "I tid", "Sent", "Försenade nu", "Pågår", "Andel i tid"], lag)]),
             R.del_("Nya elevärenden per sort", None, c["d_typ"] if s["per_typ"] else None,
                    [T("Per sort", ["Sort", "Perioden", f"Ett år tidigare ({c['jamfor']})"],
                       [[r["typ"], r["antal"], r["fjol"]] for r in s["per_typ"]])]),
             R.del_(f"Nya elevärenden per {c['skala_namn']}", None, c["d_period"],
                    [T("Över tiden", ["Period"] + [n for n, _ in s["serier"]] + ["Totalt"], s["per_period"])]),
             R.del_("Var och hur kränkningarna sker", None, None,
                    [T("Var", ["Plats", "Antal"], s["platser"]), T("Hur", ["Form", "Antal"], s["former"])]),
             R.del_("Eleverna och tiden", None, None,
                    [T("Elevärenden per klass", ["Klass", "Elevärenden"], s["klasser"]),
                     T("Elevärenden per kön", ["Kön", "Elevärenden"], s["kon"]),
                     T("Från öppnat till avslutat (median, dagar)", ["Sort", "Dagar", "Avslutade"],
                       [[r["typ"], r["median"], r["antal"]] for r in s["tid"]])])])

    @app.get("/eht/statistik")
    async def eht_statistik_sida(request: Request):
        """Statistik för elevhälsan, det viktigaste först (användaren 2026-10-24). Bara antal, inga namn."""
        from .statistik_rapport import FORMAT, SIDAN
        c = _eht_statistik_data(request)
        html = render_template("eht_statistik.html", {
            **c, "active": "eht-statistik", "ladda_ner": [(f, FORMAT[f][0]) for f in SIDAN],
            "skala_val": [("vecka", "Vecka"), ("manad", "Månad"), ("kvartal", "Kvartal"), ("lasar", "Läsår"), ("ar", "År")]})
        return Response(html, media_type="text/html")

    @app.get("/eht/statistik/export")
    async def eht_statistik_export(request: Request):
        """Ladda ner elevhälsans statistik för urvalet: allt som sidan visar (användaren 2026-11-02). Bara antal."""
        from . import statistik_rapport as R
        format_ = request.query_params.get("format", "xlsx")
        if format_ not in R.FORMAT:
            _eht_user(request)
            raise HTTPException(400, f"Okänt format: {format_}")
        c = _eht_statistik_data(request)
        innehall, mime = R.fil(_eht_statistik_rapport(c), format_)
        return Response(innehall, media_type=mime, headers={
            "Content-Disposition": f'attachment; filename="elevhalsan-statistik-{c["fran"]}-{c["till"]}.{format_}"'})
