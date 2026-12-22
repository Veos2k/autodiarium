"""Omhändertagande av föremål i Personalingången (5 kap. 22–24 §§ skollagen, OF1–OF5, beslut av användaren 2026-12-06).
Enkel, minimalistisk ensidesdokumentation bakom Porten med lokalt AI-stöd för laglig grund, neutral rubrik och
saklig rapporttext."""
import json
import sys
import threading
import time
from datetime import date, timedelta

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response

_SENASTE = {}  # epost -> tidpunkter (högst 10 dokumentationer/timme per personal)
_SENASTE_LAS = threading.Lock()
_PER_TIMME = 10
_FORSLAG_SENASTE = {}  # epost -> tidpunkter (högst 30 AI-förslag/timme per personal)
_FORSLAG_LAS = threading.Lock()
_FORSLAG_PER_TIMME = 30
_MAX_FILER = 3
_UTAN_SPAR = {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}

GRUNDER = (
    ("STORANDE", "Störande för utbildningen"),
    ("KRANKANDE", "Kränkande"),
    ("FARA", "Fara för säkerheten"),
)
GRUND_TEXT = dict(GRUNDER)

ATERLAMNANDEN = (
    ("SKOLDAGENS_SLUT", "Återlämnas vid skoldagens slut"),
    ("VARDNADSHAVARE", "Efter vårdnadshavarkontakt (max 4 dagar)"),
    ("POLIS", "Misstänkt olagligt/farligt — rektor prövar polisanmälan"),
)
ATERLAMNANDE_TEXT = dict(ATERLAMNANDEN)


def _elev_ur_register(conn, pids):
    """Hämta valda aktiva, icke-skyddade elever (COALESCE(skydd, 0) = 0) i vald ordning."""
    ids = [int(x) for x in dict.fromkeys(pids) if str(x).isdecimal()][:5]
    if not ids:
        return []
    rader = {
        r["id"]: dict(r)
        for r in conn.execute(
            f"SELECT id, namn, klass FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 "
            f"AND id IN ({','.join('?' * len(ids))})",
            ids,
        )
    }
    return [rader[i] for i in ids if i in rader]


def foremal_sida(conn, s, v=None, fel=None, falt=None, status=200, klar=False, valda=(), **extra):
    """Rendera ensidesformuläret (eller kvittosidan) för omhändertaget föremål bakom Porten."""
    from . import api as api_mod, eht, porten as pt
    from .api import kvitto
    from .service import stockholm_now
    from .skolregister import ar_forskola, klass_ordning
    from .ui import render_template

    epost = s["epost"]
    namn = eht.anmal_namn(conn, epost)
    klasser = sorted(
        [dict(r) for r in conn.execute(
            "SELECT klass, COUNT(*) AS elever FROM person WHERE typ = 'ELEV' AND aktiv = 1 "
            "AND COALESCE(skydd, 0) = 0 AND COALESCE(klass, '') <> '' GROUP BY klass"
        ) if not ar_forskola(r["klass"], conn=conn)],
        key=lambda k: klass_ordning(k["klass"]),
    )
    idag = stockholm_now().date().isoformat()
    valda_rader = _elev_ur_register(conn, valda)
    html = render_template("lamna_in_foremal.html", {
        "active": None, "user": None, "porten": s, "hjalp": pt.hjalp_ctx(conn, s),
        "anmalare_namn": namn, "anmalare_epost": epost,
        "grunder": GRUNDER, "aterlamnanden": ATERLAMNANDEN,
        "klasser": klasser, "personval_url": "/lamna-in/anmal/personer", "valda": valda_rader,
        "idag": idag, "max_filer": _MAX_FILER, "max_mb": api_mod.MAX_FIL // 1_000_000,
        "v": {"foremal": "", "elev_namn": "", "beskrivning": "", "grund": "STORANDE",
              "aterlamnande": "VARDNADSHAVARE", "vh_informerad": "", "lamna_till_rektor": "", "datum": idag,
              "ai_rubrik": "", "ai_text": "", **(v or {})},
        "fel": fel, "fel_falt": falt, "klar": klar, **extra,
    })
    return Response(html, media_type="text/html", status_code=status,
                    headers={**_UTAN_SPAR, **kvitto(None), **({"X-Fel-Falt": falt} if falt else {})})


def registrera_rutter(app):
    from .api import MAX_FIL, get_db, get_store, kvitto

    @app.post("/lamna-in/foremal/forslag")
    async def foremal_ai_forslag(request: Request):
        """Lokal AI-förberedelse av dokumentation för omhändertaget föremål (OF3, beslut 2026-12-06).
        Kräver Porten-session (403 utan), sparar ingenting."""
        from . import formulera, inlamning as li, porten as pt

        conn = get_db()
        try:
            if not li.pa(conn):
                raise HTTPException(404, "Personalingången är inte påslagen. Kontakta registratorn.")
            s = pt.hitta(conn, request)
            if not s:
                raise HTTPException(403, "Öppna Personalingång med din e-postadress först.")
            nyckel = s["epost"].lower()
            nu_ts = time.time()
            with _FORSLAG_LAS:
                for k in [k for k, v_ in _FORSLAG_SENASTE.items() if not v_ or nu_ts - v_[-1] >= 3600]:
                    _FORSLAG_SENASTE.pop(k, None)
                senaste = [t for t in _FORSLAG_SENASTE.get(nyckel, []) if nu_ts - t < 3600]
                if len(senaste) >= _FORSLAG_PER_TIMME:
                    raise HTTPException(429, "Du har kört många AI-kontroller den senaste timmen. Försök igen om en stund.")
                _FORSLAG_SENASTE[nyckel] = senaste + [nu_ts]

            form = await request.form()
            beskrivning = str(form.get("beskrivning") or "").strip()
            foremal = " ".join(str(form.get("foremal") or "").split())[:80]
            elev_fritext = " ".join(str(form.get("elev_namn") or "").split())[:120]
            if len(beskrivning) < 10 or len(beskrivning) > 2000:
                raise HTTPException(400, "Skriv minst 10 tecken om vad som hände innan du kontrollerar texten med AI.",
                                    headers={"X-Fel-Falt": "beskrivning"})
            valda = _elev_ur_register(conn, form.getlist("person_id"))
            elev_namn = ", ".join(p["namn"] for p in valda) if valda else elev_fritext
            klass = valda[0]["klass"] if (valda and valda[0].get("klass")) else ""
        finally:
            conn.close()

        res = await formulera.foremal_utkast(beskrivning, foremal=foremal, klass=klass, elev_namn=elev_namn)
        return JSONResponse(res, headers={**_UTAN_SPAR, **kvitto(None)})

    @app.post("/lamna-in/foremal")
    async def foremal_skicka(request: Request):
        """Registrera skriftlig dokumentation av omhändertaget föremål enligt 5 kap. 22–24 §§ skollagen (OF1–OF4)."""
        from . import eht, epost as epost_mod, formulera, inlamning as li, porten as pt
        from .db import logg
        from .eht import _notis
        from .intake import ingest
        from .service import (
            arbetsdagar_fram, arende_skapa, fts_uppdatera,
            handling_koppla, pdf_fran_markdown, rektor_id, stockholm_now,
        )

        conn = get_db()
        try:
            if not li.pa(conn):
                raise HTTPException(404, "Personalingången är inte påslagen. Kontakta registratorn.")
            s = pt.hitta(conn, request)
            if not s:
                return pt.sida(conn, val="foremal", status=403)

            form = await request.form()
            nu = stockholm_now()
            idag = nu.date()
            valda_ids = form.getlist("person_id")
            valda = _elev_ur_register(conn, valda_ids)
            v = {
                "foremal": " ".join(str(form.get("foremal") or "").split())[:80],
                "elev_namn": " ".join(str(form.get("elev_namn") or "").split())[:120],
                "beskrivning": str(form.get("beskrivning") or "").strip(),
                "grund": str(form.get("grund") or "").strip(),
                "aterlamnande": str(form.get("aterlamnande") or "").strip(),
                "vh_informerad": "1" if form.get("vh_informerad") else "",
                "lamna_till_rektor": "1" if form.get("lamna_till_rektor") else "",
                "datum": str(form.get("datum") or idag.isoformat()).strip(),
                "ai_rubrik": " ".join(str(form.get("ai_rubrik") or "").split())[:80],
                "ai_text": str(form.get("ai_text") or "").strip()[:3000],
            }

            fel = falt = None
            status = 400
            handelse_dag = idag
            if not valda and not v["elev_namn"]:
                fel, falt = "Välj eleven i listan eller skriv elevens namn.", "elev"
            elif len(v["beskrivning"]) < 10 or len(v["beskrivning"]) > 2000:
                fel, falt = "Beskriv kort vad som omhändertogs och vad som hände (10–2000 tecken).", "beskrivning"
            elif v["grund"] not in GRUND_TEXT:
                fel, falt = "Välj grund enligt 5 kap. 22 § skollagen.", "grund"
            elif v["aterlamnande"] not in ATERLAMNANDE_TEXT:
                fel, falt = "Välj hur föremålet hanteras och återlämnas.", "aterlamnande"
            else:
                try:
                    handelse_dag = date.fromisoformat(v["datum"])
                    if handelse_dag > idag:
                        fel, falt = "Datumet kan inte ligga i framtiden.", "datum"
                except ValueError:
                    fel, falt = "Skriv ett giltigt datum (ÅÅÅÅ-MM-DD).", "datum"

            bilagor = []
            if not fel:
                for f in form.getlist("filer"):
                    if not hasattr(f, "read") or not (getattr(f, "filename", "") or "").strip():
                        continue
                    if len(bilagor) >= _MAX_FILER:
                        fel, falt = f"Du kan bifoga högst {_MAX_FILER} filer.", "filer"
                        break
                    data = await f.read(MAX_FIL + 1)
                    if len(data) > MAX_FIL:
                        fel, falt, status = (
                            f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.", "filer", 413,
                        )
                        break
                    if not data:
                        fel, falt = "En av de valda filerna är tom.", "filer"
                        break
                    bilagor.append((f.filename, f.content_type or "application/octet-stream", data))

            epost = s["epost"]
            nyckel = epost.lower()
            nu_ts = time.time()
            with _SENASTE_LAS:
                for k in [k for k, v_ in _SENASTE.items() if not v_ or nu_ts - v_[-1] >= 3600]:
                    _SENASTE.pop(k, None)
                senaste = [t for t in _SENASTE.get(nyckel, []) if nu_ts - t < 3600]
                if not fel and len(senaste) >= _PER_TIMME:
                    fel, falt, status = (
                        "Du har skickat många dokumentationer den senaste timmen. Försök igen om en stund.", "beskrivning", 429,
                    )
                elif not fel:
                    _SENASTE[nyckel] = senaste + [nu_ts]

            if fel:
                return foremal_sida(conn, s, v=v, fel=fel, falt=falt, status=status, valda=[p["id"] for p in valda])

            namn = eht.anmal_namn(conn, epost)
            upprattad_av = f"{namn} ({epost})"[:200]
            elev_vis = (
                ", ".join(p["namn"] + (f" ({p['klass']})" if p.get("klass") else "") for p in valda)
                if valda else v["elev_namn"]
            )
            elev_namn_ren = ", ".join(p["namn"] for p in valda) if valda else v["elev_namn"]
            klass = valda[0]["klass"] if (valda and valda[0].get("klass")) else ""
        finally:
            conn.close()

        # OF3: Använd godkänd AI-rubrik/text eller låt lokala AI:n automatiskt renskriva rapporten (utan DB-lås).
        foremal_etikett = v["foremal"]
        if v["ai_rubrik"] and v["ai_text"]:
            rubrik = formulera._saker_foremal_rubrik(v["ai_rubrik"], klass, elev_namn_ren)
            rapport_text = v["ai_text"]
        else:
            utkast = await formulera.foremal_utkast(
                v["beskrivning"], foremal=v["foremal"], klass=klass, elev_namn=elev_namn_ren, vanta=20,
            )
            rubrik = formulera._saker_foremal_rubrik(v["ai_rubrik"] or utkast["rubrik"], klass, elev_namn_ren)
            rapport_text = utkast["text"] or v["beskrivning"]
            if not foremal_etikett:
                foremal_etikett = utkast.get("foremal") or ""
        if not foremal_etikett:
            foremal_etikett = formulera._hitta_foremal(v["beskrivning"]) or formulera._hitta_foremal(rapport_text)

        # Beräkna lagstadgad frist (5 kap. 23 § skollagen).
        if v["aterlamnande"] == "VARDNADSHAVARE":
            frist_dag = (handelse_dag + timedelta(days=4)).isoformat()
            frist_text = f"Senast {frist_dag} (dag 4 efter omhändertagandet, efter vårdnadshavarkontakt)"
        elif v["aterlamnande"] == "POLIS":
            frist_dag = handelse_dag.isoformat()
            frist_text = "Tills Polismyndigheten prövat frågan om beslag (skyndsam anmälan av rektor, 5 kap. 23 § 2 st.)"
        else:
            frist_dag = handelse_dag.isoformat()
            frist_text = f"{frist_dag} vid skoldagens slut"

        md_rader = [
            "# Dokumentation av omhändertaget föremål",
            "",
            "Upprättad enligt 5 kap. 22–24 §§ skollagen via Personalingången.",
            "",
            f"- **Datum:** {handelse_dag.isoformat()} (registrerad {nu.strftime('%Y-%m-%d %H.%M')})",
            f"- **Genomförd av (personal):** {namn} ({epost})",
            f"- **Berörd elev:** {elev_vis}",
            f"- **Föremål:** {foremal_etikett or 'Angivet i redogörelsen'}",
            f"- **Laglig grund (5 kap. 22 §):** {GRUND_TEXT[v['grund']]}",
            f"- **Hantering (5 kap. 23 §):** {ATERLAMNANDE_TEXT[v['aterlamnande']]}",
            f"- **Återlämnande / frist:** {frist_text}",
            f"- **Vårdnadshavare informerad vid registrering:** {'Ja' if v['vh_informerad'] else 'Nej'}",
            "",
            "## Redogörelse",
            "",
            rapport_text,
            "",
        ]
        if not formulera._lika(rapport_text, v["beskrivning"]):
            md_rader += ["## Personalens ursprungliga anteckning", "", v["beskrivning"], ""]

        conn = get_db()
        try:
            from . import personal_uppgift
            aktor = ("SYSTEM", None)
            aid = arende_skapa(conn, rubrik, typ="OMHANDERTAGANDE", aktor=aktor)
            rektor = rektor_id(conn)
            nu_iso = nu.isoformat(timespec="seconds")
            # PU2 (beslut av användaren 2026-12-07): POLIS och valfri överlämning (lamna_till_rektor, oavsett
            # SKOLDAGENS_SLUT eller VARDNADSHAVARE) går till rektor; annars kvar hos rapporterande lärare på /lamna-in/mina.
            till_rektor = (v["aterlamnande"] == "POLIS") or bool(v["lamna_till_rektor"])
            anm_meta = json.dumps({
                "epost": epost.lower(),
                "namn": namn,
                "foremal": foremal_etikett,
                "grund": v["grund"],
                "handelse_dag": handelse_dag.isoformat(),
                "aterlamnande": v["aterlamnande"],
                "lamna_till_rektor": bool(v["lamna_till_rektor"]),
                "spar": "REKTOR" if till_rektor else "PERSONAL",
                "at": nu_iso,
            }, ensure_ascii=False)
            with conn:
                conn.execute(
                    "UPDATE arende SET tidsmal_at = ?, tilldelad_id = COALESCE(tilldelad_id, ?), "
                    "anmalan_data = ? WHERE id = ?",
                    (frist_dag, rektor if till_rektor else None, anm_meta, aid),
                )
                for p in valda:
                    cur_d = conn.execute(
                        "INSERT INTO arende_deltagare (arende_id, roll, namn, enhet, tillagd_av, tillagd_at, person_id) "
                        "VALUES (?, 'ELEV', ?, ?, NULL, ?, ?)",
                        (aid, p["namn"], p.get("klass"), nu_iso, p["id"]),
                    )
                    logg(conn, "SYSTEM", "CREATE", "arende_deltagare", cur_d.lastrowid,
                         efter=json.dumps({"roll": "ELEV", "enhet": p.get("klass"), "person_id": p["id"]}, ensure_ascii=False),
                         kanal="PERSONALPORTAL")
                personal_uppgift.lagg_till_personal_deltagare(
                    conn, aid, epost, namn=namn, aktor=aktor, kanal="PERSONALPORTAL",
                )
            store = get_store()
            hid = ingest(
                conn, store, pdf_fran_markdown("\n".join(md_rader)),
                f"omhandertagande_{handelse_dag.isoformat()}.pdf", "application/pdf",
                aktor=aktor, kanal="PERSONALPORTAL",
            )
            lagrum_json = json.dumps(["OSL 23:2 st.2"], ensure_ascii=False)
            # K5 (beslut av användaren 2026-12-06): process_kod lämnas NULL så bakgrunds-AI:n faktiskt klassar
            # handlingen och bilagorna (process, handlingstyp, taggar, larm, ai_sakerhet) med OSL 23:2 st.2 som golv.
            with conn:
                conn.execute(
                    "UPDATE handling SET allman_status = 'ALLMAN', process_kod = NULL, handlingstyp = NULL, "
                    "bevaras_till = NULL, riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, "
                    "kanal = 'PERSONALPORTAL', avsandare = NULL, upprattad_av = ?, beskrivning = ?, "
                    "sekretess_lagrum = ?, sekretess_falt = NULL, granskad_av = NULL, datum_osaker = 0 WHERE id = ?",
                    (nu_iso, upprattad_av, rubrik, lagrum_json, hid),
                )
                fts_uppdatera(conn, hid, rubrik)
            handling_koppla(conn, hid, aid, aktor=aktor)

            for filnamn, mime, data in bilagor:
                bhid = ingest(conn, store, data, filnamn, mime, aktor=aktor, kanal="PERSONALPORTAL")
                besk = "Fil bifogad till omhändertagande av föremål"
                with conn:
                    conn.execute(
                        "UPDATE handling SET allman_status = 'ALLMAN', process_kod = NULL, handlingstyp = NULL, "
                        "bevaras_till = NULL, riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, "
                        "kanal = 'PERSONALPORTAL', avsandare = NULL, upprattad_av = ?, beskrivning = ?, "
                        "sekretess_lagrum = ?, granskad_av = NULL, datum_osaker = 0 WHERE id = ?",
                        (nu_iso, upprattad_av, besk, lagrum_json, bhid),
                    )
                    fts_uppdatera(conn, bhid, besk)
                handling_koppla(conn, bhid, aid, aktor=aktor)

            # Lagstadgade uppgifter i arende_uppgift (5 kap. 23–24 §§ skollagen): till rektor eller rapporterande lärare.
            uppgifter = []
            if v["aterlamnande"] == "POLIS":
                uppgifter.append((
                    "Pröva skyndsam anmälan till Polismyndigheten om förverkande (5 kap. 23 § 2 st. skollagen)",
                    handelse_dag.isoformat(), "FOREMAL_POLIS",
                ))
            elif v["aterlamnande"] == "VARDNADSHAVARE":
                if not v["vh_informerad"]:
                    uppgifter.append((
                        "Informera vårdnadshavare om omhändertaget föremål (5 kap. 23 § skollagen)",
                        min(arbetsdagar_fram(nu, 1).strftime("%Y-%m-%d"), frist_dag), "FOREMAL_VH",
                    ))
                uppgifter.append((
                    "Återlämna omhändertaget föremål och dokumentera återlämnandet (senast dag 4, 5 kap. 23–24 §§ skollagen)",
                    frist_dag, "FOREMAL_ATERLAMNA",
                ))
            else:
                uppgifter.append((
                    "Återlämna omhändertaget föremål vid skoldagens slut (5 kap. 23–24 §§ skollagen)",
                    frist_dag, "FOREMAL_ATERLAMNA",
                ))

            if till_rektor:
                with conn:
                    if rektor:
                        for utext, udag, umall in uppgifter:
                            cur = conn.execute(
                                "INSERT INTO arende_uppgift (arende_id, text, ansvarig, tidsmal_at, skapad_av, skapad_at, mall) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                                (aid, utext, rektor, udag, rektor, nu_iso, umall),
                            )
                            logg(conn, "SYSTEM", "CREATE", "arende_uppgift", cur.lastrowid,
                                 efter=json.dumps({"mall": umall, "tidsmal_at": udag}, ensure_ascii=False),
                                 kanal="PERSONALPORTAL")
                    notis_kod = "foremal_polis" if v["aterlamnande"] == "POLIS" else "foremal_nytt"
                    for bes in conn.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1").fetchall():
                        _notis(conn, bes["id"], "BESLUTSFATTARE", notis_kod, f"/arenden/{aid}")
            else:
                for utext, udag, umall in uppgifter:
                    personal_uppgift.uppgift_lagg_till_personal(
                        conn, aid, utext, epost, udag, namn=namn, mall=umall,
                        aktor=aktor, kanal="PERSONALPORTAL", skicka_mejl=False, kontrollera_eht_tagen=False,
                    )

            with conn:
                for adm in conn.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' AND aktiv = 1").fetchall():
                    _notis(conn, adm["id"], "ADMIN", "foremal_nytt", f"/handlingar/{hid}")
                logg(
                    conn, "SYSTEM", "CREATE", "foremal_personal", aid,
                    efter=json.dumps({
                        "grund": v["grund"], "aterlamnande": v["aterlamnande"],
                        "till_rektor": till_rektor, "kanal": "PERSONALPORTAL",
                    }),
                    kanal="PERSONALPORTAL",
                )

            arende_nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()["arende_nr"]
            mejlat = False
            if epost_mod.installd():
                try:
                    from .eht import _lank
                    extra_rad = (
                        f"\nMarkera föremålet som återlämnat på din sida i Personalingång när du lämnat tillbaka det:\n"
                        f"{_lank('/lamna-in/mina')}\n"
                        if not till_rektor else
                        "\nÄrendet har lämnats över till rektorn för vidare hantering.\n"
                    )
                    epost_mod.skicka(
                        epost,
                        f"Kvitto: omhändertaget föremål dokumenterat ({arende_nr})",
                        f"Hej {namn}!\n\nDokumentationen enligt 5 kap. 22–24 §§ skollagen är sparad i diariet "
                        f"med ärendenummer {arende_nr}.\nFrist / hantering: {frist_text}.{extra_rad}",
                        avsandare="Omhändertaget föremål",
                    )
                    mejlat = True
                except Exception as e:  # noqa: BLE001 — kvittomejl får inte hindra registrerad dokumentation
                    print(f"foremal_personal: kvittomejl misslyckades: {type(e).__name__}: {e}", file=sys.stderr)

            return foremal_sida(
                conn, s, klar=True, arende_nr=arende_nr, frist_text=frist_text,
                ar_polis=(v["aterlamnande"] == "POLIS"), till_rektor=till_rektor, mejlat=mejlat,
            )
        finally:
            conn.close()
