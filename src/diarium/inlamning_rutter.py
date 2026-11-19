"""Lämna in en handling (/lamna-in) och registratorns sida /inlamningar (docs/plan/2026-11-19_lamna_in.md).
Logiken finns i inlamning.py."""
import os
import time
from urllib.parse import quote

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response

# Länken i adressen ska inte följa med till andra sidor eller sparas.
_UTAN_SPAR = {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}
_SENASTE = {}  # ip -> tidpunkter (i minnet), högst 10 inlämningar per timme (L1)
PER_TIMME = 10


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
    from .api import MAX_FIL, get_db, kvitto, require_role
    from .store import get_store
    from .service import pdf_fran_markdown, stockholm_now
    from .skapa import KANALER_IN
    from .ui import render_template

    def _lathund_utan_rubrik():
        # Rubriken står i summary på sidan.
        import re
        return re.sub(r"\A# .*\n+", "", li.lathund_md())

    def _sida(conn, lage="form", status=200, background=None, **ctx):
        # Inget kvitto överst: sidan säger själv vad som har hänt (rubriken), och i demon kommer inget mejl.
        from .eht import _anmal_doman, anmal_pa
        html = render_template("lamna_in.html", {
            "active": None, "user": None, "lage": lage, "v": {}, "riktningar": li.RIKTNINGAR, "max_filer": li.MAX_FILER,
            "max_mb": MAX_FIL // 1_000_000, "max_text": li.MAX_TEXT, "doman": _anmal_doman(conn), "anmal": anmal_pa(conn),
            "lathund_pdf": li.LATHUND, "oppen_lathund": False, "lathund": _lathund_utan_rubrik(),
            "kanaler_in": KANALER_IN, "idag": stockholm_now().date().isoformat(), **ctx})
        return Response(html, media_type="text/html", status_code=status, headers={**_UTAN_SPAR, **kvitto(None)},
                        background=background)

    def _pa(conn):
        if not li.pa(conn):
            raise HTTPException(404, "Sidan för att lämna in är inte påslagen. Kontakta registratorn.")

    @app.get("/lamna-in")
    async def lamna_in_sida(request: Request):
        """Formuläret där personalen lämnar in en fil till diariet, utan konto (L1), och lathunden (L9)."""
        conn = get_db()
        try:
            _pa(conn)
            return _sida(conn, oppen_lathund="lathund" in request.query_params)
        finally:
            conn.close()

    @app.post("/lamna-in")
    async def lamna_in_skicka(request: Request):
        """Första steget: filerna sparas som ett utkast och personen får en länk för att bekräfta sin e-post (L2)."""
        from . import epost
        from .eht import anmal_doman_krav
        form = await request.form()
        conn = get_db()
        try:
            _pa(conn)
            filer, total = [], 0
            for f in form.getlist("filer"):
                if not hasattr(f, "read") or not (f.filename or "").strip():
                    continue
                if len(filer) >= li.MAX_FILER:  # fler läses inte in; las() säger att det är för många
                    filer.append((f.filename.strip()[:200], b"x", None))
                    break
                data = await f.read(MAX_FIL + 1)
                total += len(data)
                if len(data) > MAX_FIL or total > li.MAX_TOTAL:
                    v, _, _ = li.las(form, [("x", b"x", None)])
                    fel = (f"Filen {f.filename} är för stor. Största storlek är {MAX_FIL // 1_000_000} MB."
                           if len(data) > MAX_FIL else
                           f"Filerna är för stora tillsammans. Lämna in högst {li.MAX_TOTAL // 1_000_000} MB åt gången.")
                    return _sida(conn, v=v, fel=fel, falt="filer", status=413)
                filer.append((f.filename.strip()[:200], data, f.content_type))
            v, fel, falt = li.las(form, filer, doman=anmal_doman_krav(conn))
            ip = request.client.host if request.client else "?"
            t = time.time()
            senaste = [x for x in _SENASTE.get(ip, []) if t - x < 3600]
            if not fel and len(senaste) >= PER_TIMME:
                fel, falt = "Du har lämnat in många gånger på kort tid. Försök igen om en timme, eller fråga registratorn.", None
            if fel:
                return _sida(conn, v=v, fel=fel, falt=falt, status=400)
            _SENASTE[ip] = senaste + [t]
            # Demon har ingen e-postserver: länken visas på sidan i stället (S6). I drift kommer den bara med e-post.
            demo = os.environ.get("DIARIUM_DEMO") == "1" and not epost.installd()
            mejlfel, token = li.skapa_utkast(conn, v, filer, mejla=not demo)
            if mejlfel:
                return _sida(conn, v=v, fel="Mejlet med länken kunde inte skickas. Försök igen om en stund, eller fråga "
                             "registratorn.", status=503)
            return _sida(conn, "skickat", epost=v["epost"], timmar=li.GILTIG_TIMMAR,
                         demo_lank=f"/lamna-in/bekrafta/{token}" if demo else None)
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
            if not filer:
                return _sida(conn, "ogiltig", status=404)
            return _sida(conn, "bekrafta", filer=filer, token_url=quote(token, safe=""))
        finally:
            conn.close()

    @app.post("/lamna-in/bekrafta/{token}")
    async def lamna_in_bekrafta(request: Request, token: str):
        """Personen bekräftar: filerna väntar på AI-stödet, som bedömer dem efter svaret (L4)."""
        from starlette.background import BackgroundTask
        conn = get_db()
        try:
            ids = li.bekrafta(conn, token) if li.pa(conn) else []
            if not ids:
                return _sida(conn, "ogiltig", status=404)
            return _sida(conn, "tack", antal=len(ids), background=BackgroundTask(bedom_alla, ids))
        finally:
            conn.close()

    @app.get("/inlamningar")
    async def inlamningar_sida(request: Request):
        """Det som registratorn ska bestämma om (L6), och de senaste besluten."""
        user = require_role(request, "ADMIN", "BESLUTSFATTARE")
        conn = get_db()
        try:
            att = li.att_besluta(conn)
            for i in att:
                i["text"] = li.text_for(conn, i["id"])
            html = render_template("inlamningar.html", {
                "active": None, "user": user, "att_besluta": att, "beslutade": li.beslutade(conn),
                "forslag": li.FORSLAG, "riktningar": li.RIKTNINGAR, "kanaler": KANALER_IN, "dagar": li.SPARAS_DAGAR})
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
        return Response(data, media_type=mime or "application/octet-stream", headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(namn)}", "X-Content-Type-Options": "nosniff",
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
