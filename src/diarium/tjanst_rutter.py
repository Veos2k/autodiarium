"""Vägarna för uppgifter ur diariet för arbetet (TJ1–TJ12, docs/plan/2026-11-19_tjanstebehov.md). Logiken finns i
tjanst.py. Personen är bakom porten på Lämna in (porten.py); rektorn och elevhälsan är inloggade."""
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response

_UTAN_SPAR = {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


def personens_sida(conn, s, lage="form", status=200, falt=None, **ctx):
    """Personens sida bakom porten: formuläret (GET /lamna-in?val=tjanst, TJ1, TJ2) eller Dina begäranden (TJ7)."""
    from . import porten as pt
    from . import tjanst as tj
    from .api import kvitto
    from .ui import render_template
    html = render_template("tjanst_lamna.html", {
        "active": None, "user": None, "porten": s, "hjalp": pt.hjalp_ctx(conn, s), "lage": lage,
        "uppdrag": tj.UPPDRAG, "max_text": tj.MAX_TEXT, "dagar": tj.OPPEN_DAGAR, "falt": falt, "v": {}, **ctx})
    return Response(html, media_type="text/html", status_code=status,
                    headers={**_UTAN_SPAR, **kvitto(None), **({"X-Fel-Falt": falt} if falt else {})})


def registrera_rutter(app):
    from . import porten as pt
    from . import tjanst as tj
    from .api import get_db, kvitto, require_role
    from .ui import render_template
    _personens = personens_sida

    @app.post("/lamna-in/tjanst")
    async def tjanst_skapa(request: Request):
        """Skapa en tjänstebegäran (TJ2). Bara bakom porten."""
        form = await request.form()
        conn = get_db()
        try:
            s = pt.hitta(conn, request)
            if not s:
                return pt.sida(conn, val="tjanst", status=403)
            v, fel, falt = tj.las(form)
            if fel:
                return _personens(conn, s, "form", status=400, falt=falt, fel=fel, v=v)
            if tj.for_manga(conn, s["epost"]):
                return _personens(conn, s, "form", status=429, falt="vad", v=v,
                                  fel="Du har skickat många begäranden i dag. Fråga rektorn direkt, eller försök i morgon.")
            tj.skapa(conn, s["epost"], v)
        finally:
            conn.close()
        return Response(status_code=303, headers={"Location": "/lamna-in/mina", **_UTAN_SPAR, **kvitto(None)})

    @app.get("/lamna-in/mina")
    async def tjanst_mina(request: Request):
        """Dina begäranden och de handlingar du har fått (TJ7)."""
        conn = get_db()
        try:
            s = pt.hitta(conn, request)
            if not s:
                return pt.sida(conn, val="mina")
            return _personens(conn, s, "mina", mina=tj.mina(conn, s["epost"]))
        finally:
            conn.close()

    @app.get("/lamna-in/mina/fil/{fil_id}")
    async def tjanst_fil(request: Request, fil_id: int):
        """En fil som personen har fått, så länge den är öppen. Varje öppning loggas (TJ8)."""
        from .store import get_store
        from .ui import fil_svar
        conn = get_db()
        try:
            s = pt.hitta(conn, request)
            if not s:
                raise HTTPException(403, "Sidan är stängd. Öppna Lämna in och skriv din e-postadress.")
            f = tj.fil_for(conn, s["epost"], fil_id)
            if not f:
                raise HTTPException(404, "Filen finns inte, eller går inte att öppna längre.")
            try:
                data = get_store().read(f["sha256"])
            except FileNotFoundError:
                raise HTTPException(404, "Filen är borttagen.")
            tj.oppnad(conn, f["tid"], f["handling_id"], fil_id)
        finally:
            conn.close()
        svar = fil_svar(dict(f), data)
        svar.headers.update(_UTAN_SPAR)
        return svar

    def _sida(user, conn, t, arende_nr=None, status=200):
        arende, handlingar = tj.handlingar_i(conn, arende_nr) if arende_nr else (None, [])
        html = render_template("tjanst.html", {
            "active": None, "user": user, "t": t, "uppdrag": tj.UPPDRAG, "status_text": tj.STATUS_TEXT,
            "personen": tj.personen(conn, t["epost"], arende_nr or t["arende_nr"]), "arende": arende,
            "handlingar": handlingar, "arende_nr": arende_nr or "", "rader": tj.rader(conn, t["id"]),
            "grunder": tj.GRUNDER, "niva_namn": tj.NIVA_NAMN, "dagar": tj.OPPEN_DAGAR})
        return Response(html, media_type="text/html", status_code=status)

    @app.get("/tjanst")
    async def tjanst_lista(request: Request):
        """Listan (TJ8): det som väntar och det som har lämnats ut, med när det öppnades."""
        user = require_role(request, "BESLUTSFATTARE", "EHT")
        conn = get_db()
        try:
            html = render_template("tjanst_lista.html", {"active": None, "user": user, "lista": tj.lista(conn, user),
                                                         "uppdrag": tj.UPPDRAG})
        finally:
            conn.close()
        return Response(html, media_type="text/html")

    @app.get("/tjanst/{tid}")
    async def tjanst_sida(request: Request, tid: int):
        """Pröva (TJ4–TJ6). Elevhälsan ser bara begäranden som väntar på den eller som den har prövat."""
        user = require_role(request, "BESLUTSFATTARE", "EHT")
        conn = get_db()
        try:
            t = tj.hamta(conn, tid)
            if not t:
                raise HTTPException(404, "Begäran finns inte.")
            if user["roll"] == "EHT" and not tj.for_elevhalsan(conn, tid):
                raise HTTPException(403, "Begäran väntar inte på elevhälsan. Rektorn prövar den.")
            nr = " ".join(str(request.query_params.get("arende_nr") or "").split()) or t["arende_nr"]
            if t["status"] != "NY" or user["roll"] != "BESLUTSFATTARE":
                nr = None
            return _sida(user, conn, t, nr)
        finally:
            conn.close()

    @app.get("/tjanst/{tid}/fil/{fil_id}")
    async def tjanst_provningsfil(request: Request, tid: int, fil_id: int):
        """Elevhälsan läser en handling som rektorn har skickat till den, innan den prövar (TJ6). Loggas."""
        from .db import logg
        from .store import get_store
        from .ui import fil_svar
        user = require_role(request, "BESLUTSFATTARE", "EHT")
        conn = get_db()
        try:
            f = tj.fil_for_provning(conn, tid, fil_id)
            if not f:
                raise HTTPException(404, "Filen finns inte i den här begäran.")
            try:
                data = get_store().read(f["sha256"])
            except FileNotFoundError:
                raise HTTPException(404, "Filen är borttagen.")
            with conn:
                logg(conn, "ANVANDARE", "TJANST_LAST", "tjanstebegaran", tid, kanal="WEBB", aktor_id=str(user["id"]),
                     efter=f'{{"fil_id": {fil_id}}}')
        finally:
            conn.close()
        svar = fil_svar(dict(f), data)
        svar.headers.update(_UTAN_SPAR)
        return svar

    @app.post("/api/tjanst/{tid}/beslut")
    async def tjanst_beslut(request: Request, tid: int):
        """Rektorns beslut: lämna ut valda handlingar, eller avslå med en förklaring (TJ4–TJ6)."""
        user = require_role(request, "BESLUTSFATTARE")
        form = await request.form()
        try:
            ids = [int(x) for x in form.getlist("handling_id")]
        except ValueError:
            raise HTTPException(400, "Välj handlingarna i listan.", headers={"X-Fel-Falt": "handling_id"})
        conn = get_db()
        try:
            status = tj.besluta(conn, tid, user, str(form.get("atgard") or ""), ids, bool(form.get("behov")),
                                str(form.get("skal") or ""))
        except LookupError as e:
            raise HTTPException(404, str(e))
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(400, e.args[0], headers={"X-Fel-Falt": e.args[1]})
        finally:
            conn.close()
        text = {"KLAR": "Klart. Personen har fått ett mejl och kan öppna handlingarna.",
                "ELEVHALSAN": "Klart. Elevhälsan prövar sina uppgifter. Resten väntar tills den har svarat.",
                "AVSLAGEN": "Klart. Personen har fått ett mejl och kan läsa förklaringen."}[status]
        return JSONResponse({"status": status}, headers=kvitto(text, **{"HX-Redirect": f"/tjanst/{tid}"}))

    @app.post("/api/tjanst/{tid}/elevhalsan")
    async def tjanst_elevhalsan(request: Request, tid: int):
        """Elevhälsan prövar sina egna uppgifter (TJ5, TJ6)."""
        user = require_role(request, "EHT")
        form = await request.form()
        conn = get_db()
        try:
            tj.elevhalsan(conn, tid, user, form)
        except LookupError as e:
            raise HTTPException(404, str(e))
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(400, e.args[0], headers={"X-Fel-Falt": e.args[1]})
        finally:
            conn.close()
        return JSONResponse({"ok": True}, headers=kvitto("Klart. Personen har fått ett mejl med svaret.",
                                                          **{"HX-Redirect": f"/tjanst/{tid}"}))
