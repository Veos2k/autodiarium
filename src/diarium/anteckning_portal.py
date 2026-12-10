"""Tjänsteanteckning i Personalingången bakom Porten (TA1–TA6, beslut av användaren 2026-12-07).
Tvåstegsflöde: personalen skriver anteckningen först, lokalt AI-stöd föreslår saklig formulering, fyller i fält som
framgår och markerar tydligt obligatoriska fält som saknas innan handlingen sparas i diariet."""
import json
import sys
import threading
import time
from datetime import date

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response

_SENASTE = {}  # epost -> tidpunkter (högst 10 tjänsteanteckningar/timme per personal)
_SENASTE_LAS = threading.Lock()
_PER_TIMME = 10
_FORSLAG_SENASTE = {}  # epost -> tidpunkter (högst 30 AI-analyser/timme per personal)
_FORSLAG_LAS = threading.Lock()
_FORSLAG_PER_TIMME = 30


def _rakna_forslag(epost):
    """Högst _FORSLAG_PER_TIMME AI-analyser i timmen per e-postadress, annars 429."""
    nyckel = epost.lower()
    nu_ts = time.time()
    with _FORSLAG_LAS:
        for k in [k for k, v_ in _FORSLAG_SENASTE.items() if not v_ or nu_ts - v_[-1] >= 3600]:
            _FORSLAG_SENASTE.pop(k, None)
        senaste = [t for t in _FORSLAG_SENASTE.get(nyckel, []) if nu_ts - t < 3600]
        if len(senaste) >= _FORSLAG_PER_TIMME:
            raise HTTPException(429, "Du har kört många AI-kontroller den senaste timmen. Försök igen om en stund.")
        _FORSLAG_SENASTE[nyckel] = senaste + [nu_ts]
_UTAN_SPAR = {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}

_FALT_ETIKETT = {
    "typ": "Vad gäller det?",
    "datum": "Datum",
    "klockslag": "Klockslag",
    "rubrik": "Rubrik",
    "med_vem": "Deltagare",
    "nasta_steg": "Överenskommelse / nästa steg",
}


def _egna_oppna_arenden(conn, epost):
    """Öppna ärenden som personalen redan deltar i på Min sida (med neutral diarierubrik för att skilja dem åt)."""
    from . import personal_uppgift
    pu = personal_uppgift.mina_uppgifter(conn, epost)
    rader = pu.get("pagaende_arenden") or []
    ids = [a["id"] for a in rader if a.get("id")]
    rubriker = (
        {
            r["id"]: (r["rubrik"] or "").strip()
            for r in conn.execute(
                f"SELECT id, rubrik FROM arende WHERE id IN ({','.join('?' * len(ids))})", ids
            )
        }
        if ids else {}
    )
    ut = []
    for a in rader:
        if a.get("id") and a.get("arende_nr"):
            ut.append({
                "id": a["id"],
                "arende_nr": a["arende_nr"],
                "typ_namn": a.get("typ_text") or a.get("typ_namn") or "Ärende",
                "rubrik": rubriker.get(a["id"]) or "",
                "foremal": a.get("foremal") or "",
            })
    return ut


def anteckning_sida(conn, s, v=None, steg=1, ai=None, saknade=None, valda=(), fel=None, falt=None, status=200, klar=False, **extra):
    """Rendera tjänsteanteckningsformuläret (eller kvittosidan) bakom Porten."""
    from . import eht, porten as pt, skapa
    from .api import kvitto
    from .service import stockholm_now
    from .ui import render_template

    epost = s["epost"]
    namn = eht.anmal_namn(conn, epost)
    nu = stockholm_now()
    idag = nu.date().isoformat()
    nu_tid = nu.strftime("%H:%M")
    egna_arenden = [] if klar else _egna_oppna_arenden(conn, epost)
    klasser = [] if klar else skapa.elev_klasser(conn)
    valda_rader = [] if klar else skapa.valda_elever(conn, valda, bara_ej_skydd=True)
    saknade_lista = list(saknade or [])
    html = render_template("lamna_in_anteckning.html", {
        "active": None, "user": None, "porten": s, "hjalp": pt.hjalp_ctx(conn, s),
        "anmalare_namn": namn, "anmalare_epost": epost,
        "anteckningar": skapa.ANTECKNINGAR,
        "egna_arenden": egna_arenden,
        "klasser": klasser,
        "valda": valda_rader,
        "personval_url": "/lamna-in/anmal/personer",
        "idag": idag,
        "nu_tid": nu_tid,
        "steg": steg,
        "ai": ai,
        "saknade": saknade_lista,
        "saknade_etiketter": [_FALT_ETIKETT[f] for f in saknade_lista if f in _FALT_ETIKETT],
        "v": {
            "text": "", "typ": "", "rubrik": "", "datum": "", "klockslag": "",
            "med_vem": "", "nasta_steg": "", "arende_id": "", **(v or {}),
        },
        "fel": fel, "fel_falt": falt, "klar": klar, **extra,
    })
    return Response(
        html, media_type="text/html", status_code=status,
        headers={**_UTAN_SPAR, **kvitto(None), **({"X-Fel-Falt": falt} if falt else {})},
    )


def registrera_rutter(app):
    from .api import get_db, get_store, kvitto

    @app.post("/lamna-in/anteckning/forslag")
    async def anteckning_ai_forslag(request: Request):
        """Lokal AI-analys av tjänsteanteckning i Personalingången (TA3, TA5). Kräver Porten-session, sparar inget."""
        from . import formulera, inlamning as li, porten as pt, skapa
        from .service import stockholm_now

        conn = get_db()
        try:
            if not li.pa(conn):
                raise HTTPException(404, "Personalingången är inte påslagen. Kontakta registratorn.")
            s = pt.hitta(conn, request)
            if not s:
                raise HTTPException(403, "Öppna Personalingång med din e-postadress först.")
            _rakna_forslag(s["epost"])
            form = await request.form()
            text = str(form.get("text") or "").strip()
            if len(text) < 5 or len(text) > 8000:
                raise HTTPException(
                    400, "Skriv minst 5 tecken i anteckningen innan AI analyserar den.",
                    headers={"X-Fel-Falt": "text"},
                )
            elever = skapa.formatera_elever(skapa.valda_elever(conn, form.getlist("person_id"), bara_ej_skydd=True))
            idag = stockholm_now().date().isoformat()
        finally:
            conn.close()

        res = await formulera.anteckning_utkast(text, idag=idag, valda_elever=elever, personalingang=True)
        return JSONResponse(res, headers={**_UTAN_SPAR, **kvitto(None)})

    @app.post("/lamna-in/anteckning")
    async def anteckning_skicka(request: Request):
        """Tvåstegs-inlämning av tjänsteanteckning bakom Porten (TA1, TA4, TA5, TA6)."""
        from . import eht, epost as epost_mod, formulera, inlamning as li, porten as pt, skapa
        from .db import logg
        from .eht import _notis
        from .intake import ingest
        from .service import fts_uppdatera, handling_koppla, pdf_fran_markdown, stockholm_now, validate_beskrivning

        conn = get_db()
        try:
            if not li.pa(conn):
                raise HTTPException(404, "Personalingången är inte påslagen. Kontakta registratorn.")
            s = pt.hitta(conn, request)
            if not s:
                return pt.sida(conn, val="anteckning", status=403)

            form = await request.form()
            nu = stockholm_now()
            idag = nu.date()
            steg = str(form.get("steg") or "2").strip()
            valda_ids = form.getlist("person_id")
            elever = skapa.valda_elever(conn, valda_ids, bara_ej_skydd=True)
            v = {
                "text": str(form.get("text") or "").strip(),
                "typ": str(form.get("typ") or "").strip(),
                "rubrik": " ".join(str(form.get("rubrik") or "").split()),
                "datum": str(form.get("datum") or "").strip(),
                "klockslag": str(form.get("klockslag") or "").strip()[:10],
                "med_vem": " ".join(str(form.get("med_vem") or "").split())[:200],
                "nasta_steg": str(form.get("nasta_steg") or "").strip()[:2000],
                "arende_id": str(form.get("arende_id") or "").strip(),
            }

            # Steg 1 (fungerar också utan JavaScript): analysera med AI och visa steg 2 med förslag & saknade fält.
            if steg == "1":
                if len(v["text"]) < 5 or len(v["text"]) > 8000:
                    return anteckning_sida(
                        conn, s, v=v, steg=1, valda=[p["id"] for p in elever],
                        fel="Skriv vad som sades eller hände (minst 5 tecken).", falt="text", status=400,
                    )
                _rakna_forslag(s["epost"])  # samma tak som Låt AI-stödet kontrollera (säkerhetsgranskningen pass 03)
                elev_strangar = skapa.formatera_elever(elever)
                conn.close()
                conn = None
                ai_res = await formulera.anteckning_utkast(
                    v["text"], idag=idag.isoformat(), valda_elever=elev_strangar, personalingang=True,
                )
                v_fylld = {
                    "text": v["text"],
                    "typ": ai_res["typ"],
                    "rubrik": ai_res["rubrik"],
                    "datum": ai_res["datum"],
                    "klockslag": ai_res["klockslag"],
                    "med_vem": ai_res["med_vem"],
                    "nasta_steg": ai_res["nasta_steg"],
                    "arende_id": v["arende_id"],
                }
                conn = get_db()
                return anteckning_sida(
                    conn, s, v=v_fylld, steg=2, ai=ai_res, saknade=ai_res["saknade"],
                    valda=[p["id"] for p in elever], status=200,
                )

            # Steg 2: validera alla obligatoriska basuppgifter (TA10) och spara i diariet.
            fel = falt = None
            status = 400
            handelse_dag = idag
            klockslag_norm = ""
            saknade = [
                f for f in ("typ", "datum", "klockslag", "rubrik", "med_vem", "nasta_steg")
                if not v[f]
            ]

            if len(v["text"]) < 5 or len(v["text"]) > 8000:
                fel, falt = "Skriv vad som sades eller hände (5–8000 tecken).", "text"
            elif v["typ"] not in skapa.ANTECKNINGAR:
                fel, falt = "Välj vad anteckningen gäller.", "typ"
            elif not v["datum"]:
                fel, falt = "Ange vilket datum samtalet, mötet eller besöket ägde rum.", "datum"
            else:
                try:
                    handelse_dag = date.fromisoformat(v["datum"])
                    if handelse_dag > idag:
                        fel, falt = "Datumet kan inte ligga i framtiden.", "datum"
                except ValueError:
                    fel, falt = "Skriv ett giltigt datum (ÅÅÅÅ-MM-DD).", "datum"

            if not fel:
                if not v["klockslag"]:
                    fel, falt = "Ange vilket klockslag samtalet, mötet eller besöket ägde rum (tt:mm).", "klockslag"
                else:
                    try:
                        klockslag_norm = skapa.normalisera_klockslag(v["klockslag"])
                        v["klockslag"] = klockslag_norm
                    except ValueError as e:
                        fel, falt = str(e), "klockslag"
            if not fel:
                if not v["rubrik"]:
                    fel, falt = "Skriv en neutral rubrik (högst 80 tecken, inga namn).", "rubrik"
                elif len(v["rubrik"]) > 80:
                    fel, falt = "Rubriken får vara högst 80 tecken.", "rubrik"
                elif validate_beskrivning(v["rubrik"]):
                    fel, falt = "Rubriken får inte innehålla personnummer eller otillåtna uppgifter.", "rubrik"
                elif not v["med_vem"]:
                    fel, falt = "Ange vilka som deltog i samtalet eller händelsen.", "med_vem"
                elif not v["nasta_steg"]:
                    fel, falt = "Ange vad ni kom överens om (nästa steg), eller välj Ingen särskild överenskommelse.", "nasta_steg"

            epost = s["epost"]
            koppla_aid = None
            koppla_nr = ""
            if not fel and v["arende_id"]:
                if not v["arende_id"].isdecimal():
                    fel, falt = "Välj ett av dina pågående ärenden, eller lämna fältet tomt.", "arende_id"
                else:
                    tillatna = {str(a["id"]): a["arende_nr"] for a in _egna_oppna_arenden(conn, epost)}
                    if v["arende_id"] not in tillatna:
                        fel, falt = "Du kan bara koppla tjänsteanteckningen till ett eget pågående ärende.", "arende_id"
                    else:
                        koppla_aid = int(v["arende_id"])
                        koppla_nr = tillatna[v["arende_id"]]

            nyckel = epost.lower()
            nu_ts = time.time()
            with _SENASTE_LAS:
                for k in [k for k, v_ in _SENASTE.items() if not v_ or nu_ts - v_[-1] >= 3600]:
                    _SENASTE.pop(k, None)
                senaste = [t for t in _SENASTE.get(nyckel, []) if nu_ts - t < 3600]
                if not fel and len(senaste) >= _PER_TIMME:
                    fel, falt, status = (
                        "Du har sparat många tjänsteanteckningar den senaste timmen. Försök igen om en stund.",
                        "text", 429,
                    )
                elif not fel:
                    _SENASTE[nyckel] = senaste + [nu_ts]

            if fel:
                return anteckning_sida(
                    conn, s, v=v, steg=2, saknade=saknade, valda=[p["id"] for p in elever],
                    fel=fel, falt=falt, status=status,
                )

            namn = eht.anmal_namn(conn, epost)
            upprattad_av = f"{namn} ({epost})"[:200]
            datum_iso = handelse_dag.isoformat()
            nar = f"{datum_iso}T{klockslag_norm}:00"
            elev_lista = skapa.formatera_elever(elever)
            elev_rad = (
                f"{'Berörd elev' if len(elev_lista) == 1 else 'Berörda elever'}: {', '.join(elev_lista)}\n\n"
                if elev_lista else ""
            )
            md = (
                f"# {v['rubrik']}\n\n"
                f"Tjänsteanteckning: {skapa.ANTECKNINGAR[v['typ']].lower()}\n\n"
                f"Datum: {datum_iso} kl. {klockslag_norm}\n\n"
                f"Antecknad av: {namn} ({epost})\n\n"
                + elev_rad
                + f"Deltagare: {v['med_vem']}\n\n"
                + "## Sakuppgifter / redogörelse\n\n"
                + v["text"]
                + "\n\n## Överenskommelse / nästa steg\n\n"
                + v["nasta_steg"]
            )
            pdf = pdf_fran_markdown(md)
            aktor = ("SYSTEM", None)
            store = get_store()
            hid = ingest(
                conn, store, pdf, f"tjansteanteckning_{datum_iso}.pdf", "application/pdf",
                aktor=aktor, kanal="PERSONALPORTAL",
            )
            # K5 / TA6: process_kod lämnas NULL och ai_vantar=1 så bakgrunds-AI klassar process, handlingstyp,
            # taggar och ev. sekretess (OSL 21:1 / 23:2) inför registratorns granskning.
            with conn:
                conn.execute(
                    "UPDATE handling SET allman_status = 'ALLMAN', riktning = 'UPPRATTAD', upprattad_at = ?, "
                    "inkom_at = NULL, kanal = 'PERSONALPORTAL', beskrivning = ?, avsandare = NULL, mottagare = NULL, "
                    "upprattad_av = ?, datum_osaker = 0, process_kod = NULL, handlingstyp = NULL, "
                    "bevaras_till = NULL, granskad_av = NULL, ai_vantar = 1 WHERE id = ?",
                    (nar, v["rubrik"], upprattad_av, hid),
                )
                fts_uppdatera(conn, hid, v["rubrik"])
                for adm in conn.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' AND aktiv = 1").fetchall():
                    _notis(conn, adm["id"], "ADMIN", "anteckning_personal", f"/handlingar/{hid}")
                logg(
                    conn, "SYSTEM", "CREATE", "anteckning_personal", hid,
                    efter=json.dumps({
                        "typ": v["typ"], "datum": datum_iso, "klockslag": klockslag_norm,
                        "kopplad_arende": bool(koppla_aid), "kanal": "PERSONALPORTAL",
                    }, ensure_ascii=False),
                    orsak="Tjänsteanteckning via Personalingången",
                    kanal="PERSONALPORTAL",
                )
            if koppla_aid:
                handling_koppla(conn, hid, koppla_aid, aktor=aktor)

            lopnr = conn.execute("SELECT lopnr FROM handling WHERE id = ?", (hid,)).fetchone()["lopnr"]
            mejlat = False
            if epost_mod.installd():
                try:
                    from .eht import _lank
                    koppl_rad = f"\nKopplad till ärende {koppla_nr}. Du hittar den under Min sida:\n{_lank('/lamna-in/mina')}\n" if koppla_nr else "\n"
                    epost_mod.skicka(
                        epost,
                        f"Kvitto: tjänsteanteckning sparad ({lopnr})",
                        f"Hej {namn}!\n\nDin tjänsteanteckning \"{v['rubrik']}\" ({datum_iso} kl. {klockslag_norm}) är sparad i diariet "
                        f"med nummer {lopnr}. Registratorn granskar klassificering och eventuell sekretess.{koppl_rad}",
                        avsandare="Tjänsteanteckning",
                    )
                    mejlat = True
                except Exception as e:  # noqa: BLE001 — kvittomejl får inte hindra sparad handling
                    print(f"anteckning_personal: kvittomejl misslyckades: {type(e).__name__}: {e}", file=sys.stderr)

            return anteckning_sida(
                conn, s, klar=True, lopnr=lopnr, rubrik=v["rubrik"], datum_vis=datum_iso,
                klockslag_vis=klockslag_norm, typ_text=skapa.ANTECKNINGAR[v["typ"]],
                arende_nr=koppla_nr, mejlat=mejlat,
            )
        finally:
            if conn is not None:
                conn.close()
