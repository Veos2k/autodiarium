"""Styrelsens rum, vägarna (docs/plan/2026-12-14_styrelsens_rum.md): utcheckning, incheckning, versioner. Logiken
finns i styrdok_arbete.py."""
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

ROLLER = ("ADMIN", "BESLUTSFATTARE", "HUVUDMAN")  # BESLUTSFATTARE: bara rektorns dokument (styrdokument.far_arbeta)


def registrera_rutter(app):
    from . import styrdok_arbete as sa, styrdokument as sd
    from .api import get_db, kvitto, require_role
    from .ui import render_template

    def _sida(nyckel):
        return f"/installningar/styrdokument/{nyckel}"

    def _anvandare(request, nyckel):
        user = require_role(request, *ROLLER)
        if not sd.far_arbeta(user, nyckel):
            raise HTTPException(403, "Bara styrelsen, registratorn och systemadministratören arbetar med styrdokumenten.")
        return user

    def _gor(gor):
        """Kör gor(conn) och gör om felen till svar: 404, 409 och 400 med fältet."""
        conn = get_db()
        try:
            return gor(conn)
        except LookupError as e:
            raise HTTPException(404, str(e))
        except sa.Upptaget as e:
            raise HTTPException(409, str(e))
        except sa.Fel as e:
            raise HTTPException(400, e.args[1], headers={"X-Fel-Falt": e.args[0]})
        finally:
            conn.close()

    @app.post("/api/styrdokument/{nyckel}/checka-ut")
    async def styrdok_checka_ut(request: Request, nyckel: str):
        """Ta låset och öppna redigeringssidan (S2)."""
        user = _anvandare(request, nyckel)
        _gor(lambda conn: sa.checka_ut(conn, nyckel, user))
        return JSONResponse({"ok": True}, headers={"HX-Redirect": _sida(nyckel) + "/redigera"})

    @app.post("/api/styrdokument/{nyckel}/checka-in")
    async def styrdok_checka_in(request: Request, nyckel: str):
        """Spara texten som en ny version om den har ändrats, och släpp låset."""
        user = _anvandare(request, nyckel)
        form = await request.form()
        nr = _gor(lambda conn: sa.checka_in(conn, nyckel, user, form.get("text"), form.get("andring")))
        return JSONResponse({"version": nr}, headers={"HX-Redirect": _sida(nyckel), **({} if nr else kvitto(
            "Klart. Inget var ändrat, så ingen ny version sparades. Dokumentet är incheckat."))})

    @app.post("/api/styrdokument/{nyckel}/slapp")
    async def styrdok_slapp(request: Request, nyckel: str):
        """Släpp låset utan att spara."""
        user = _anvandare(request, nyckel)
        _gor(lambda conn: sa.slapp(conn, nyckel, user))
        return JSONResponse({"ok": True}, headers={"HX-Redirect": _sida(nyckel)})

    @app.post("/api/styrdokument/{nyckel}/puls")
    async def styrdok_puls(request: Request, nyckel: str):
        """Redigeringssidan är öppen (var 60:e sekund): förläng låset. Har personen förlorat det: ett besked, och 286
        som stoppar pulsen (htmx)."""
        user = _anvandare(request, nyckel)
        las = _gor(lambda conn: sa.puls(conn, nyckel, user))
        html = render_template("_styrdok_puls.html", {"las": las})
        return Response(html, media_type="text/html", status_code=200 if las else 286)

    @app.get("/installningar/styrdokument/{nyckel}/redigera")
    async def styrdok_redigera(request: Request, nyckel: str):
        """Redigeringssidan, bara för den som har checkat ut dokumentet. Andra skickas till dokumentets sida."""
        user = _anvandare(request, nyckel)
        conn = get_db()
        try:
            try:
                sa.kontrollera(conn, nyckel)
            except LookupError as e:
                raise HTTPException(404, str(e))
            las = sa.las(conn, nyckel)
            if not las or las["anvandare_id"] != user["id"]:
                return RedirectResponse(_sida(nyckel), status_code=303)
            html = render_template("styrdokument_redigera.html", {
                "active": _aktiv(user), "user": user, "nyckel": nyckel, "titel": sd.titel(conn, nyckel), "las": las,
                "text": sa.arbetstext(conn, nyckel), "version": sa.senaste(conn, nyckel), "kalla": sa.kalla(conn, nyckel)})
        finally:
            conn.close()
        return Response(html, media_type="text/html")

    @app.get("/installningar/styrdokument/{nyckel}/versioner")
    async def styrdok_versioner(request: Request, nyckel: str):
        """Alla versioner av dokumentet och skillnaden mot den förra."""
        user = _anvandare(request, nyckel)
        conn = get_db()
        try:
            try:
                sa.kontrollera(conn, nyckel)
            except LookupError as e:
                raise HTTPException(404, str(e))
            html = render_template("styrdokument_versioner.html", {
                "active": _aktiv(user), "user": user, "nyckel": nyckel, "titel": sd.titel(conn, nyckel),
                "versioner": sa.versioner(conn, nyckel)})
        finally:
            conn.close()
        return Response(html, media_type="text/html")


def _aktiv(user):
    return {"ADMIN": "installningar", "HUVUDMAN": "huvudman"}.get(user["roll"], "eht")
