"""Lämna in en handling (/lamna-in) och registratorns sida /inlamningar (docs/plan/2026-11-19_lamna_in.md).
Logiken finns i inlamning.py."""
import json
import logging
import os
import re
import threading
import time
from urllib.parse import quote

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response

# Länken i adressen ska inte följa med till andra sidor eller sparas.
_UTAN_SPAR = {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}
_SENASTE = {}  # ip -> tidpunkter (i minnet), högst 10 inlämningar per timme (L1)
_SENASTE_LAS = threading.Lock()
PER_TIMME = 10
_OSAKRA_MIME = ("text/html", "image/svg+xml", "application/xhtml+xml", "text/xml", "application/xml")


async def bedom_alla(ids):
    """AI-stödet bedömer filerna efter svaret till personen (L4). Det som inte blir bedömt tar agentens slinga."""
    from . import inlamning
    from .api import get_db
    conn = get_db()
    try:
        for iid in ids:
            await inlamning.bedom(conn, iid)
    finally:
        conn.close()


def registrera_rutter(app):
    from . import inlamning as li
    from . import porten as pt
    from .api import MAX_FIL, get_db, kvitto, require_role
    from .store import get_store
    from .service import pdf_fran_markdown, stockholm_now
    from .skapa import KANALER_IN
    from .ui import render_template

    def _sida(conn, lage="form", status=200, background=None, porten=None, **ctx):
        # Inget kvitto överst: sidan säger själv vad som har hänt (rubriken), och i demon kommer inget mejl.
        # porten: sessionen bakom porten (P4); då syns hjälpen (P6) och adressen är låst (P5).
        from .eht import _anmal_doman, anmal_pa
        if porten:
            ctx["hjalp"] = pt.hjalp_ctx(conn, porten)
            if lage == "val" and "mina_sammanfattning" not in ctx:
                from .tjanst_rutter import mina_sammanfattning
                ctx["mina_vantar"], ctx["mina_sammanfattning"] = mina_sammanfattning(conn, porten["epost"])
        html = render_template("lamna_in.html", {"porten": porten,
            "active": None, "user": None, "lage": lage, "v": {}, "riktningar": li.RIKTNINGAR, "max_filer": li.MAX_FILER,
            "max_mb": MAX_FIL // 1_000_000, "max_text": li.MAX_TEXT, "doman": _anmal_doman(conn), "anmal": anmal_pa(conn),
            "lathund_pdf": li.LATHUND, "oppen_lathund": False, "lathund": li.lathund_delar(),
            "kanaler_in": KANALER_IN, "idag": stockholm_now().date().isoformat(), **ctx})
        return Response(html, media_type="text/html", status_code=status, headers={**_UTAN_SPAR, **kvitto(None)},
                        background=background)

    def _pa(conn):
        if not li.pa(conn):
            raise HTTPException(404, "Personalingången är inte påslagen. Kontakta registratorn.")

    @app.get("/lamna-in")
    async def lamna_in_sida(request: Request):
        """En sida för att lämna in (E1, docs/plan/2026-11-19_en_sida_samtal_notiser.md). Först väljer personen:
        något har hänt en elev (?val=elev, anmälan till elevhälsan) eller ett mejl, brev eller dokument (?val=fil,
        filerna till diariet, L1, och lathunden, L9). Är bara en väg påslagen visas den direkt."""
        from . import eht
        val = request.query_params.get("val", "")
        if "lathund" in request.query_params and not val:
            val = "fil"  # länken i mejlet när en fil inte sparades (L8)
        conn = get_db()
        try:
            if val in ("tjanst", "mina"):
                # Uppgifter ur diariet för arbetet (TJ1, docs/plan/2026-11-19_tjanstebehov.md), också bakom porten.
                s = pt.hitta(conn, request)
                if not s:
                    return pt.sida(conn, val=val)
                if val == "mina":
                    return Response(status_code=303, headers={"Location": "/lamna-in/mina", **_UTAN_SPAR, **kvitto(None)})
                from . import tjanst as tj
                from .tjanst_rutter import personens_sida
                nr = str(request.query_params.get("arende_nr") or "").strip()
                forifyll = {"arende_nr": nr} if (nr and tj.ARENDE_NR.fullmatch(nr)) else {}
                return personens_sida(conn, s, v=forifyll, forifylld_nr=forifyll.get("arende_nr") or "")
            if val == "klagomal":
                # Klagomål enbart för verifierad personal bakom porten (KP1–KP3, beslut av användaren 2026-12-04).
                _pa(conn)
                s = pt.hitta(conn, request)
                if not s:
                    return pt.sida(conn, val="klagomal")
                from .klagomal_rutter import personal_klagomal_sida
                return personal_klagomal_sida(conn, s)
            if val == "foremal":
                # Omhändertagande av föremål 5 kap. 22–24 §§ skollagen bakom porten (OF1–OF4, beslut 2026-12-06).
                _pa(conn)
                s = pt.hitta(conn, request)
                if not s:
                    return pt.sida(conn, val="foremal")
                from .foremal import foremal_sida
                return foremal_sida(conn, s)
            if val == "anteckning":
                # Tjänsteanteckning bakom porten med AI-stött tvåstegsflöde (TA1–TA6, beslut av användaren 2026-12-07).
                _pa(conn)
                s = pt.hitta(conn, request)
                if not s:
                    return pt.sida(conn, val="anteckning")
                from .anteckning_portal import anteckning_sida
                return anteckning_sida(conn, s)
            elev, fil = eht.anmal_pa(conn), li.pa(conn)
            if val in ("elev", "olycka", "oro") or (elev and not fil and val != "fil"):
                if not elev:
                    raise HTTPException(404, "Anmälan på webben är inte påslagen. Kontakta skolan.")
                vag = val if val in ("olycka", "oro") else "elev"
            elif val == "fil" or not elev:
                _pa(conn)
                vag = "fil"
            else:
                vag = "val"
            # Porten först (P1, docs/plan/2026-11-19_porten.md). Vägen följer med länken.
            s = pt.hitta(conn, request)
            if not s:
                return pt.sida(conn, val="lathund" if "lathund" in request.query_params else request.query_params.get("val", ""))
            if vag in ("elev", "olycka", "oro"):
                return eht.ANMAL_SIDA[0](request, conn, byt=fil, olycka=(vag == "olycka"), oro=(vag == "oro"))
            if vag == "fil":
                return _sida(conn, oppen_lathund="lathund" in request.query_params, byt=elev, porten=s)
            return _sida(conn, lage="val", porten=s)
        finally:
            conn.close()

    @app.post("/lamna-in/porten")
    async def lamna_in_porten(request: Request):
        """Porten (P2, P3): adressen prövas och personen får en länk med e-post. Elevernas adresser får aldrig en länk."""
        from . import eht, epost
        form = await request.form()
        conn = get_db()
        try:
            if not (li.pa(conn) or eht.anmal_pa(conn)):
                raise HTTPException(404, "Personalingången är inte påslagen. Kontakta registratorn.")
            val = str(form.get("val") or "")
            val = val if val in ("elev", "olycka", "oro", "fil", "klagomal", "foremal", "anteckning", "lathund", "tjanst", "mina") else ""
            a, fel = pt.prova(conn, form.get("epost"))
            if fel:
                return pt.sida(conn, fel=fel, epost=a, val=val, status=400, falt="epost")
            dator = request.client.host if request.client else "?"
            # Demon har ingen e-postserver: länken står på sidan (S6). I drift kommer den bara med e-post.
            demo = os.environ.get("DIARIUM_DEMO") == "1" and not epost.installd()
            kom_ihag = bool(form.get("kom_ihag"))
            try:
                mejlfel, kod = pt.skicka_lank_om_tillaten(conn, a, dator, val=val, mejla=not demo, kom_ihag=kom_ihag)
            except pt.ForManga:
                return pt.sida(conn, fel="Du har bett om många länkar den senaste timmen. Titta efter den senaste länken i "
                               "mejlen, eller försök igen om en timme.", epost=a, val=val, status=429, falt="epost")
            if mejlfel:
                return pt.sida(conn, fel="Mejlet med länken kunde inte skickas. Försök igen om en stund.", epost=a, val=val,
                               status=503)
            return pt.sida(conn, "skickat", epost=a, demo_lank=f"/lamna-in/oppna/{kod}" if demo else None)
        finally:
            conn.close()

    _GAMMAL = "Länken gäller inte längre. Skriv din e-postadress, så får du en ny."

    @app.get("/lamna-in/oppna/{kod}")
    async def lamna_in_oppna_sida(request: Request, kod: str):
        """Länken i mejlet visar bara knappen (P3): program som läser länkar i mejl ska inte förbruka den."""
        conn = get_db()
        try:
            rad = pt.lank(conn, kod)
            if not rad:
                return pt.sida(conn, fel=_GAMMAL, status=404)
            return pt.sida(conn, "oppna", kod_url=quote(kod, safe=""), kom_ihag=bool(rad["kom_ihag"]), epost=rad["epost"])
        finally:
            conn.close()

    @app.post("/lamna-in/oppna/{kod}")
    async def lamna_in_oppna(request: Request, kod: str):
        """Knappen: länken förbrukas och sessionen börjar i webbläsaren (P4, PU7)."""
        conn = get_db()
        try:
            rad = pt.lank(conn, kod)
            timmar = pt.KOM_IHAG_TIMMAR if (rad and rad["kom_ihag"]) else pt.TIMMAR
            res = pt.oppna(conn, kod)
            if not res:
                return pt.sida(conn, fel=_GAMMAL, status=404)
        finally:
            conn.close()
        sess, val = res
        dit = "/lamna-in" + {"elev": "?val=elev", "olycka": "?val=olycka", "oro": "?val=oro", "fil": "?val=fil",
                             "klagomal": "?val=klagomal", "foremal": "?val=foremal", "anteckning": "?val=anteckning",
                             "lathund": "?lathund=1", "tjanst": "?val=tjanst", "mina": "/mina"}.get(val, "")
        resp = Response(status_code=303, headers={"Location": dit, **_UTAN_SPAR, **kvitto(None)})
        pt.satt_kaka(resp, sess, timmar=timmar)
        return resp

    @app.post("/lamna-in/byt")
    async def lamna_in_byt(request: Request):
        """Byt e-postadress: sessionen och hjälpens meddelanden tas bort (P4, P7)."""
        conn = get_db()
        try:
            pt.avsluta(conn, request)
        finally:
            conn.close()
        resp = Response(status_code=303, headers={"Location": "/lamna-in", **_UTAN_SPAR, **kvitto(None)})
        resp.delete_cookie(pt.KAKA, path="/")
        return resp

    @app.post("/lamna-in/chat")
    async def lamna_in_chat(request: Request):
        """Fråga AI i Personalingången (G54): samma ström och samma svar som POST /api/chat, med porten_chatt:s
        verktyg och gränser. Fel är JSON med detail, som för /api/chat."""
        import httpx
        from . import chatt as _chatt, porten_chatt
        from .api import _chatt_html, _chatt_strom, TIMEOUT_TEXT, NERE_TEXT
        form = await request.form()
        conn = get_db()
        try:
            s = pt.hitta(conn, request)
            if not s:
                # Ett anrop från chatten får JSON (som /api/chat); en som öppnar adressen i webbläsaren får porten.
                if "text/event-stream" in request.headers.get("accept", "") or \
                        "application/json" in request.headers.get("accept", ""):
                    raise HTTPException(403, "Sidan är stängd. Ladda om sidan och skriv din e-postadress igen.")
                return pt.sida(conn, status=403)
            fraga = str(form.get("fraga") or "").strip()
            if not fraga or len(fraga) > pt.MAX_TEXT:
                raise HTTPException(400, f"Skriv en fråga (högst {pt.MAX_TEXT} tecken).", headers={"X-Fel-Falt": "fraga"})
            if pt.for_manga_fragor(conn, s["id"]):
                raise HTTPException(429, "Du har ställt många frågor. Fråga registratorn, eller försök igen om en timme.")
            falt = porten_chatt.falt_lista(form.get("falt"), conn)
            s = dict(s)
        finally:
            conn.close()
        try:
            historik = json.loads(str(form.get("historik") or "[]"))
        except ValueError:
            historik = []
        sida = str(form.get("sida") or "")[:300]
        steg = str(form.get("steg", ""))
        steg = steg if re.fullmatch(r"[A-Za-z0-9-]{8,64}", steg) else None
        anvandare = {"id": f"porten:{s['id']}", "inlogg": ""}

        async def svar_html(c):
            text, _n, effekt = await porten_chatt.svara(c, s, fraga, historik, sida=sida, falt=falt)
            return _chatt_html(text, effekt)

        if "text/event-stream" in request.headers.get("accept", "") and _chatt.strom_pa():
            return _chatt_strom(anvandare, fraga, historik, sida, steg=steg, svar_html=svar_html)
        conn = get_db()
        if steg:
            _chatt.pagaende_starta(steg, anvandare)
        steg_token = _chatt.STEG_ID.set((steg, anvandare["id"]) if steg else None)
        try:
            try:
                html = await svar_html(conn)
            except httpx.TimeoutException:
                if steg:
                    _chatt.pagaende_fel(steg, TIMEOUT_TEXT)
                return JSONResponse({"detail": TIMEOUT_TEXT}, status_code=504)
            except httpx.HTTPError:
                if steg:
                    _chatt.pagaende_fel(steg, NERE_TEXT)
                return JSONResponse({"detail": NERE_TEXT}, status_code=503)
            except Exception as e:
                from .agent import AiUpptagen
                if isinstance(e, AiUpptagen):
                    svar = str(e) or "AI-stödet är upptaget just nu. Försök igen om en stund."
                    if steg:
                        _chatt.pagaende_fel(steg, svar)
                    return JSONResponse({"detail": svar}, status_code=503)
                logging.getLogger(__name__).exception("personalingangens chatt")
                svar = "Något gick fel. Försök igen, eller fråga registratorn."
                if steg:
                    _chatt.pagaende_fel(steg, svar)
                return JSONResponse({"detail": svar}, status_code=500)
            if steg:
                _chatt.pagaende_klar(steg, html)
            return Response(html, media_type="text/html", headers=_UTAN_SPAR)
        finally:
            _chatt.STEG_ID.reset(steg_token)
            if steg:
                _chatt.steg_klar(steg)
            conn.close()

    @app.get("/lamna-in/chat/steg")
    async def lamna_in_chat_steg(request: Request):
        """Som GET /api/chat/steg: svaret efter ett sidbyte, bara för samma session i Personalingången."""
        from . import chatt as _chatt
        conn = get_db()
        try:
            s = pt.hitta(conn, request)
        finally:
            conn.close()
        sid = str(request.query_params.get("id", ""))
        if not s:
            return JSONResponse({"status": "saknas", "text": ""}, headers=_UTAN_SPAR)
        anvandare = {"id": f"porten:{s['id']}", "inlogg": ""}
        if request.query_params.get("svar") == "1":
            return JSONResponse(_chatt.pagaende_las(sid, anvandare), headers=_UTAN_SPAR)
        return JSONResponse({"text": _chatt.steg_las(sid, anvandare["id"])}, headers=_UTAN_SPAR)

    @app.post("/lamna-in")
    async def lamna_in_skicka(request: Request):
        """Första steget: filerna sparas som ett utkast. Bakom porten är adressen redan bekräftad (P5): personen kommer
        direkt till sidan där hen kontrollerar och lämnar in, utan ett mejl till (förut L2)."""
        from .eht import anmal_doman_krav
        form = await request.form()
        conn = get_db()
        try:
            _pa(conn)
            s = pt.hitta(conn, request)
            if not s:
                return pt.sida(conn, val="fil", status=403)
            _OTILLATNA_ANDELSER = frozenset({
                ".exe", ".bat", ".cmd", ".sh", ".msi", ".scr", ".com", ".ps1", ".vbs", ".dll",
            })
            filer, total = [], 0
            for f in form.getlist("filer"):
                if not hasattr(f, "read") or not (f.filename or "").strip():
                    continue
                ren_namn = os.path.basename(f.filename.strip().replace("\\", "/")).strip()[:120] or "fil"
                ext = os.path.splitext(ren_namn)[1].lower()
                if ext in _OTILLATNA_ANDELSER:
                    v, _, _ = li.las(form, [("x", b"x", None)])
                    return _sida(conn, v=v, fel=f"Filtypen {ext} kan inte lämnas in här. Spara filen som PDF eller bild i stället.",
                                 falt="filer", status=400, porten=s)
                if len(filer) >= li.MAX_FILER:  # fler läses inte in; las() säger att det är för många
                    filer.append((ren_namn, b"x", None))
                    break
                data = await f.read(MAX_FIL + 1)
                total += len(data)
                if len(data) > MAX_FIL or total > li.MAX_TOTAL:
                    v, _, _ = li.las(form, [("x", b"x", None)])
                    fel = (f"Filen {ren_namn} är för stor. Största storlek är {MAX_FIL // 1_000_000} MB."
                           if len(data) > MAX_FIL else
                           f"Filerna är för stora tillsammans. Lämna in högst {li.MAX_TOTAL // 1_000_000} MB åt gången.")
                    return _sida(conn, v=v, fel=fel, falt="filer", status=413, porten=s)
                filer.append((ren_namn, data, f.content_type))
            v, fel, falt = li.las(form, filer, doman=anmal_doman_krav(conn), epost=s["epost"])
            ip = request.client.host if request.client else "?"
            t = time.time()
            with _SENASTE_LAS:
                for k in [k for k, v_ in _SENASTE.items() if not v_ or t - v_[-1] >= 3600]:
                    _SENASTE.pop(k, None)
                senaste = [x for x in _SENASTE.get(ip, []) if t - x < 3600]
                if not fel and len(senaste) >= PER_TIMME:
                    fel, falt = "Du har lämnat in många gånger på kort tid. Försök igen om en timme, eller fråga registratorn.", None
                elif not fel:
                    _SENASTE[ip] = senaste + [t]
            if fel:
                return _sida(conn, v=v, fel=fel, falt=falt, status=400, porten=s)
            mejlfel, token = li.skapa_utkast(conn, v, filer, mejla=False)
            return Response(status_code=303, headers={"Location": f"/lamna-in/bekrafta/{quote(token, safe='')}",
                                                      **_UTAN_SPAR, **kvitto(None)})
        finally:
            conn.close()

    @app.get("/lamna-in/lathund.pdf")
    async def lamna_in_lathund(request: Request):
        """Lathunden för lärare som PDF, ur samma text som sidan (L9)."""
        conn = get_db()
        try:
            _pa(conn)
        finally:
            conn.close()
        return Response(pdf_fran_markdown(li.lathund_md()), media_type="application/pdf", headers={
            "Content-Disposition": "inline; filename=lathund-lamna-in.pdf", "Cache-Control": "no-cache"})

    @app.get("/lamna-in/bekrafta/{token}")
    async def lamna_in_bekrafta_sida(request: Request, token: str):
        """Länken i mejlet: filerna och knappen Lämna in. 404 för en länk som är använd eller för gammal."""
        conn = get_db()
        try:
            filer = li.hitta(conn, token) if li.pa(conn) else []
            s = pt.hitta(conn, request)
            if not filer or (s and (filer[0].get("epost") or "").lower() != (s["epost"] or "").lower()):
                return _sida(conn, "ogiltig", status=404)
            return _sida(conn, "bekrafta", filer=filer, token_url=quote(token, safe=""))
        finally:
            conn.close()

    @app.post("/lamna-in/bekrafta/{token}")
    async def lamna_in_bekrafta(request: Request, token: str):
        """Personen bekräftar: filerna väntar på AI-stödet, som bedömer dem efter svaret (L4). Personen får ett kvitto (E9)."""
        from starlette.background import BackgroundTask
        conn = get_db()
        try:
            filer = li.hitta(conn, token) if li.pa(conn) else []
            s = pt.hitta(conn, request)
            if not filer or (s and (filer[0].get("epost") or "").lower() != (s["epost"] or "").lower()):
                return _sida(conn, "ogiltig", status=404)
            ids = li.bekrafta(conn, token) if li.pa(conn) else []
            if not ids:
                return _sida(conn, "ogiltig", status=404)
            mejlat = not li.kvitto(conn, ids)  # E9: alltid ett kvitto
            return _sida(conn, "tack", antal=len(ids), mejlat=mejlat, background=BackgroundTask(bedom_alla, ids))
        finally:
            conn.close()

    @app.post("/lamna-in/avbryt/{token}")
    async def lamna_in_avbryt(request: Request, token: str):
        """Personen avbröt filinlämningen i bekräftelsesteget: utkastet raderas och personen återgår till /lamna-in."""
        conn = get_db()
        try:
            filer = li.hitta(conn, token) if li.pa(conn) else []
            s = pt.hitta(conn, request)
            if not filer or (s and (filer[0].get("epost") or "").lower() != (s["epost"] or "").lower()):
                return _sida(conn, "ogiltig", status=404)
            ids = li.kasta(conn, token) if li.pa(conn) else []
            if not ids:
                return _sida(conn, "ogiltig", status=404)
        finally:
            conn.close()
        return Response(status_code=303, headers={"Location": "/lamna-in", **_UTAN_SPAR, **kvitto(None)})

    def _samtal_sida(conn, s, action, fel=None, status=200):
        from . import samtal
        html = render_template("samtal.html", {"active": None, "user": None, "rubrik": "Samtal om det du lämnade in",
                                               **samtal.sidans_ctx(conn, s, action, fel=fel)})
        return Response(html, media_type="text/html", status_code=status, headers={**_UTAN_SPAR, **kvitto(None)})

    def _samtal_slut(status=200, klart=False, avslut=None, elev=False):
        html = render_template("samtal_slut.html", {"active": None, "user": None, "klart": klart, "avslut": avslut,
                                                    "elev": elev})
        return Response(html, media_type="text/html", status_code=status, headers={**_UTAN_SPAR, **kvitto(None)})

    async def _samtal_fil_post(conn, s, action, form, hamta_igen):
        from starlette.background import BackgroundTask
        from . import samtal
        klar = form.get("val") == "klar"
        text = str(form.get("meddelande") or "").strip()
        if len(text) > samtal.MAX_TEXT:
            return _samtal_sida(conn, s, action, fel=f"Skriv högst {samtal.MAX_TEXT} tecken i ett meddelande.", status=400)
        if not text and not klar:
            return _samtal_sida(conn, s, action, fel="Skriv något först, eller klicka Jag är klar.", status=400)
        if text and klar:
            samtal._lagg_till(conn, s["id"], "PERSON", text)
        elif text:
            klar = await samtal.svara(conn, s, text)
        if not klar:
            return _samtal_sida(conn, hamta_igen(conn) or s, action)
        # Assistentens sista ord syns på sidan efter samtalet (till exempel: anmäl det på elevvägen).
        ctx = samtal.sidans_ctx(conn, s, "")
        sista = [m for m in ctx["meddelanden"] if m["fran"] == "AI"][-1:]
        avslut = sista[0] if sista and form.get("val") != "klar" else None  # bara när assistenten avslutade
        ids = samtal.klart_fil(conn, s)
        resp = _samtal_slut(klart=True, avslut=avslut, elev=ctx["elev"])
        resp.background = BackgroundTask(bedom_alla, ids)
        return resp

    @app.get("/samtal/{kod}")
    async def samtal_sida(request: Request, kod: str):
        """Samtalet med AI-assistenten om filer som lämnades in (E5, samtal.py). Utan inloggning; länken i mejlet."""
        from . import samtal
        conn = get_db()
        try:
            s = samtal.hitta(conn, kod)
            return _samtal_sida(conn, s, f"/samtal/{kod}") if s else _samtal_slut(404)
        finally:
            conn.close()

    @app.post("/samtal/{kod}")
    async def samtal_skriv(request: Request, kod: str):
        """Ett meddelande i samtalet, eller Jag är klar. Klart: det personen skrev följer med filerna, som bedöms igen."""
        from . import samtal
        ip = request.client.host if request.client else "?"
        if samtal.for_manga(ip):
            return _samtal_slut(429)
        form = await request.form()
        conn = get_db()
        try:
            s = samtal.hitta(conn, kod)
            if not s:
                return _samtal_slut(404)
            return await _samtal_fil_post(conn, s, f"/samtal/{kod}", form, lambda c: samtal.hitta(c, kod))
        finally:
            conn.close()

    @app.get("/lamna-in/mina/samtal/{sid}")
    async def mina_samtal_sida(request: Request, sid: int):
        """Öppet samtal om inlämnade filer, öppnat direkt från /lamna-in/mina med verifierad porten-session (P1-EXT-02)."""
        from . import samtal
        conn = get_db()
        try:
            p = pt.hitta(conn, request)
            if not p:
                return pt.sida(conn, val="mina", status=403)
            s = samtal.hitta_for_epost(conn, sid, p["epost"])
            return _samtal_sida(conn, s, f"/lamna-in/mina/samtal/{sid}") if s else _samtal_slut(404)
        finally:
            conn.close()

    @app.post("/lamna-in/mina/samtal/{sid}")
    async def mina_samtal_skriv(request: Request, sid: int):
        """Svar i samtal om inlämnade filer via /lamna-in/mina (P1-EXT-02). Avslut ogiltigförklarar även mejllänken."""
        from . import samtal
        form = await request.form()
        conn = get_db()
        try:
            p = pt.hitta(conn, request)
            if not p:
                return pt.sida(conn, val="mina", status=403)
            ip = request.client.host if request.client else "?"
            if samtal.for_manga(ip):
                return _samtal_slut(429)
            s = samtal.hitta_for_epost(conn, sid, p["epost"])
            if not s:
                return _samtal_slut(404)
            return await _samtal_fil_post(conn, s, f"/lamna-in/mina/samtal/{sid}", form,
                                          lambda c: samtal.hitta_for_epost(c, sid, p["epost"]))
        finally:
            conn.close()

    @app.get("/inlamningar")
    async def inlamningar_sida(request: Request):
        """Det som registratorn ska bestämma om (L6), och de senaste besluten."""
        user = require_role(request, "ADMIN", "BESLUTSFATTARE")
        conn = get_db()
        try:
            from . import intake, samtal
            att = li.att_besluta(conn)
            for i in att:
                i["text"] = li.text_for(conn, i["id"])
                i["ej_sokbar"] = not intake.sokbar(i["filnamn"])
                # E5: samtalet med personen, för registratorn (namnen står kvar: sidan kräver inloggning).
                i["samtal"] = [r | {"vem": samtal.vem(conn, r["fran"]) if r["fran"] != "PERSON" else (i["namn"] or i["epost"])}
                               for r in samtal.rader(conn, i["samtal_id"])] if i["samtal_id"] else []
            vantar = li.vantar_pa_ai(conn)
            for v_rad in vantar:
                v_rad["ej_sokbar"] = not intake.sokbar(v_rad["filnamn"])
            html = render_template("inlamningar.html", {
                "active": None, "user": user, "att_besluta": att, "vantar_pa_ai": vantar, "vanta_min": li.VANTA_PA_AI_MINUTER,
                "beslutade": li.beslutade(conn), "forslag": li.FORSLAG, "riktningar": li.RIKTNINGAR,
                "kanaler": KANALER_IN, "dagar": li.SPARAS_DAGAR})
        finally:
            conn.close()
        return Response(html, media_type="text/html")

    @app.get("/inlamningar/{iid}/fil")
    async def inlamning_fil(request: Request, iid: int):
        """Filen som väntar på beslut. Alltid som nedladdning: den är inte granskad."""
        require_role(request, "ADMIN", "BESLUTSFATTARE")
        conn = get_db()
        try:
            f = li.fil(conn, iid)
        finally:
            conn.close()
        if not f:
            raise HTTPException(404, "Filen finns inte. Den kan redan vara beslutad.")
        data, namn, mime = f
        mime_ren = (mime or "application/octet-stream").split(";", 1)[0].strip().lower()
        if any(mime_ren == m or "html" in mime_ren or "svg" in mime_ren for m in _OSAKRA_MIME):
            mime_ren = "application/octet-stream"
        return Response(data, media_type=mime_ren, headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(namn)}",
            "Content-Security-Policy": "sandbox",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store"})

    def _beslut(fn):
        conn = get_db()
        try:
            return fn(conn)
        except LookupError:
            raise HTTPException(404, "Inlämningen finns inte.")
        except li.Beslutad as e:
            raise HTTPException(409, str(e))
        finally:
            conn.close()

    @app.post("/api/inlamningar/{iid}/diarifor")
    async def inlamning_diarifor(request: Request, iid: int):
        """Registratorn diarieför filen ändå (L6): en ny handling, som Skapa → Filer."""
        user = require_role(request, "ADMIN", "BESLUTSFATTARE")
        hid, fanns = _beslut(lambda c: li.diarifor(c, get_store(), iid, ("ANVANDARE", str(user["id"]))))
        text = ("Klart. Filen fanns redan i diariet och registrerades inte igen." if fanns else
                "Klart. Filen är diarieförd. AI-stödet föreslår uppgifterna, och du granskar dem i Att granska.")
        return JSONResponse({"handling_id": hid, "fanns": fanns}, headers=kvitto(text, **{"HX-Redirect": "/inlamningar"}))

    @app.post("/api/inlamningar/{iid}/avvisa")
    async def inlamning_avvisa(request: Request, iid: int):
        """Filen sparas inte (L7): personen får ett mejl med skälet, och filen tas bort."""
        user = require_role(request, "ADMIN", "BESLUTSFATTARE")
        form = await request.form()
        skal = " ".join(str(form.get("skal", "")).split())
        if not skal:
            raise HTTPException(400, "Skriv skälet. Det mejlas till den som lämnade in filen.", headers={"X-Fel-Falt": "skal"})
        if len(skal) > 1000:
            raise HTTPException(400, "Skriv högst 1000 tecken.", headers={"X-Fel-Falt": "skal"})
        fel, _ = _beslut(lambda c: li.avvisa(c, iid, skal, user))
        text = ("Klart. Filen sparas inte i diariet, och personen har fått ett mejl med skälet." if not fel else
                f"Klart. Filen sparas inte i diariet. Mejlet kunde inte skickas ({fel}). Berätta skälet för personen.")
        return JSONResponse({"mejlat": not fel}, headers=kvitto(text, **{"HX-Redirect": "/inlamningar"}))
