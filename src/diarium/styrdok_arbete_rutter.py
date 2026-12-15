"""Styrelsens rum, vägarna (docs/plan/2026-12-14_styrelsens_rum.md): utcheckning, incheckning, versioner. Logiken
finns i styrdok_arbete.py."""
from fastapi import File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse, Response

ROLLER = ("ADMIN", "BESLUTSFATTARE", "HUVUDMAN")  # BESLUTSFATTARE: bara rektorns dokument (styrdokument.far_arbeta)


def registrera_rutter(app):
    from . import styrdok_arbete as sa, styrdokument as sd
    from .api import get_db, kvitto, require_role, require_sysadmin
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

    @app.post("/api/styrdokument/{nyckel}/be-om")
    async def styrdok_be_om(request: Request, nyckel: str):
        """Be den som har låset att släppa det (S3, B3): ett mejl till hen."""
        user = require_role(request, "ADMIN", "HUVUDMAN")
        namn, skickat = _gor(lambda conn: sa.be_om(conn, nyckel, user))
        text = (f"Klart. {namn} har fått ett mejl och ser din begäran på redigeringssidan." if skickat else
                f"Klart. {namn} ser din begäran på redigeringssidan. Inget mejl skickades: {namn} har ingen e-postadress "
                "i diariet, eller så är e-posten inte inställd.")
        return JSONResponse({"mejl": skickat}, headers={"HX-Refresh": "true", **kvitto(text)})

    @app.post("/api/styrdokument/{nyckel}/tvinga-slapp")
    async def styrdok_tvinga_slapp(request: Request, nyckel: str):
        """Systemadministratören släpper någon annans lås med ett skäl (S3, B4)."""
        user = require_sysadmin(request)
        form = await request.form()
        _gor(lambda conn: sa.tvinga_slapp(conn, nyckel, user, form.get("skal")))
        return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})

    @app.post("/api/styrdokument/{nyckel}/ladda-upp")
    async def styrdok_ladda_upp(request: Request, nyckel: str, file: UploadFile = File(None)):
        """En ny version ur en fil (S4). Kräver låset; personen har kvar dokumentet."""
        from .api import MAX_FIL
        from .store import get_store
        user = _anvandare(request, nyckel)
        form = await request.form()
        data = await file.read(MAX_FIL + 1) if file else b""
        if len(data) > MAX_FIL:
            raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
        nr = _gor(lambda conn: sa.ladda_upp(conn, get_store(), nyckel, user, data, file.filename if file else "",
                                            (file.content_type if file else "") or "", form.get("andring")))
        return JSONResponse({"version": nr}, headers={"HX-Refresh": "true"})

    @app.get("/installningar/styrdokument/{nyckel}/versioner/{nr}/fil")
    async def styrdok_version_fil(request: Request, nyckel: str, nr: int):
        """Originalfilen som en version laddades upp med (S4), som nedladdning."""
        from urllib.parse import quote
        from .store import get_store
        _anvandare(request, nyckel)
        sha, namn = _gor(lambda conn: sa.versionens_fil(conn, nyckel, nr))
        try:
            data = get_store().read(sha)
        except FileNotFoundError:
            raise HTTPException(404, "Filen finns inte.")
        return Response(data, media_type="application/octet-stream", headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(namn or 'version')}",
            "Content-Security-Policy": "sandbox; default-src 'none'", "Cache-Control": "no-store"})

    @app.post("/api/styrdokument/{nyckel}/kommentar")
    async def styrdok_kommentera(request: Request, nyckel: str):
        """En kommentar i dokumentets tråd (S5). Inget lås behövs."""
        user = require_role(request, *sa.KOMMENTERAR)
        form = await request.form()
        kid = _gor(lambda conn: sa.kommentera(conn, nyckel, user, form.get("text")))
        return JSONResponse({"id": kid}, headers={"HX-Refresh": "true"})

    @app.post("/api/styrdokument/kommentar/{kid}/klar")
    async def styrdok_kommentar_klar(request: Request, kid: int):
        """Markera en kommentar som klar (S5)."""
        user = require_role(request, *sa.KOMMENTERAR)
        _gor(lambda conn: sa.kommentar_klar(conn, kid, user))
        return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})

    @app.post("/api/styrdokument/{sid}/skriv-under")
    async def styrdok_skriv_under(request: Request, sid: int):
        """En ledamot skriver under dokumentet som är klart för beslut (S6, B5). När alla underskrifter finns
        registreras det och gäller."""
        from .db import db_sokvag
        from .store import get_store
        user = require_role(request, *sa.SKRIVER_UNDER)
        form = await request.form()
        hid = _gor(lambda conn: sa.skriv_under(conn, get_store(), sid, user, form.get("sammantrade"), form.get("paragraf"),
                                               form.get("bekraftar"), db_sokvag()))
        return JSONResponse({"handling_id": hid}, headers={"HX-Refresh": "true", **kvitto(
            "Klart. Alla har skrivit under. Dokumentet är registrerat och gäller nu." if hid else
            "Klart. Din underskrift är sparad. Dokumentet gäller när alla har skrivit under.")})

    @app.post("/api/installningar/styrdok-underskrifter")
    async def styrdok_antal_underskrifter(request: Request):
        """Hur många av styrelsens konton som skriver under i diariet innan dokumentet registreras (F2): 1 eller 2."""
        user = require_sysadmin(request)
        form = await request.form()
        _gor(lambda conn: sa.satt_antal_underskrifter(conn, form.get("antal"), user))
        return Response("Sparat.", media_type="text/html")

    @app.post("/api/styrdokument/{nyckel}/puls")
    async def styrdok_puls(request: Request, nyckel: str):
        """Redigeringssidan är öppen (var 60:e sekund): förläng låset. Har personen förlorat det: ett besked, och 286
        som stoppar pulsen (htmx)."""
        user = _anvandare(request, nyckel)
        las = _gor(lambda conn: sa.puls(conn, nyckel, user))
        html = render_template("_styrdok_puls.html", {"las": las})
        # X-Ingen-Omladdning: app.js laddar annars om sidan efter en POST, och då försvinner texten man skriver.
        return Response(html, media_type="text/html", status_code=200 if las else 286,
                        headers={"X-Ingen-Omladdning": "1", **kvitto(None)})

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
                "text": sa.arbetstext(conn, nyckel), "version": sa.senaste(conn, nyckel), "kalla": sa.kalla(conn, nyckel),
                "accept": sa.ACCEPT_VERSION})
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


def registrera_protokoll(app):
    """Styrelsens protokoll (S9, styrelse_protokoll.py)."""
    from . import huvudman_ansvar, styrelse_protokoll as sp
    from .api import MAX_FIL, get_db, require_role
    from .db import logg_las
    from .store import get_store
    from .ui import render_template

    def _gor(gor):
        conn = get_db()
        try:
            return gor(conn)
        except LookupError as e:
            raise HTTPException(404, str(e))
        except sp.Fel as e:
            raise HTTPException(400, e.args[1], headers={"X-Fel-Falt": e.args[0]})
        finally:
            conn.close()

    @app.get("/huvudman/protokoll")
    async def protokoll_sida(request: Request):
        """Styrelsens protokoll, med besluten om styrdokumenten som står i dem."""
        user = require_role(request, *huvudman_ansvar.STYRELSEN)
        conn = get_db()
        try:
            html = render_template("huvudman_protokoll.html", {
                "active": "huvudman", "user": user, "protokoll": sp.lista(conn), "beslut": sp.beslut_att_koppla(conn),
                "idag": sp.stockholm_now().date().isoformat()})
        finally:
            conn.close()
        return Response(html, media_type="text/html")

    @app.post("/api/styrelsen/protokoll")
    async def protokoll_ladda_upp(request: Request, file: UploadFile = File(None)):
        """Det underskrivna protokollet blir en handling i ärendet Styrelseprotokoll <år>."""
        user = require_role(request, *huvudman_ansvar.STYRELSEN)
        form = await request.form()
        data = await file.read(MAX_FIL + 1) if file else b""
        if len(data) > MAX_FIL:
            raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
        pid = _gor(lambda conn: sp.ladda_upp(conn, get_store(), user, form.get("sammantrade"), data,
                                             file.filename if file else None, (file.content_type if file else "") or "",
                                             form.get("bekraftar")))
        return JSONResponse({"id": pid}, headers={"HX-Refresh": "true"})

    @app.post("/api/styrelsen/protokoll/{pid}/beslut")
    async def protokoll_koppla(request: Request, pid: int):
        """Koppla ett styrdokuments beslut till en paragraf i protokollet."""
        user = require_role(request, *huvudman_ansvar.STYRELSEN)
        form = await request.form()
        _gor(lambda conn: sp.koppla(conn, pid, user, form.get("styrdokument_id"), form.get("paragraf")))
        return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})

    @app.get("/huvudman/protokoll/{pid}/fil")
    async def protokoll_fil(request: Request, pid: int):
        """Protokollets fil. Läsningen loggas, som andra filer."""
        from urllib.parse import quote
        user = require_role(request, *huvudman_ansvar.STYRELSEN)
        conn = get_db()
        try:
            try:
                sha, mime, namn = sp.fil(conn, pid)
            except LookupError as e:
                raise HTTPException(404, str(e))
            logg_las(conn, "styrelse_protokoll", pid, user)
        finally:
            conn.close()
        try:
            data = get_store().read(sha)
        except FileNotFoundError:
            raise HTTPException(404, "Filen finns inte.")
        visas = mime in ("application/pdf", "image/jpeg", "image/png")
        return Response(data, media_type=mime if visas else "application/octet-stream", headers={
            "Content-Disposition": f"{'inline' if visas else 'attachment'}; filename*=UTF-8''{quote(namn or 'protokoll')}",
            "Cache-Control": "no-store", **({} if mime == "application/pdf" else {"Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self'"})})


def registrera_arsrapport(app):
    """Årsrapporten för styrelsen (S10, styrelse_arsrapport.py)."""
    from . import huvudman_ansvar, styrelse_arsrapport
    from .api import get_db, require_role
    from .service import stockholm_now

    @app.get("/huvudman/arsrapport.pdf")
    async def arsrapport(request: Request):
        """Årsrapporten som PDF: ?ar=ÅÅÅÅ, standard i år. Bara antal."""
        require_role(request, *huvudman_ansvar.STYRELSEN)
        idag = stockholm_now().date()
        ar = request.query_params.get("ar") or str(idag.year)
        if not ar.isdecimal() or not 2000 <= int(ar) <= idag.year:
            raise HTTPException(400, "Välj ett år.", headers={"X-Fel-Falt": "ar"})
        conn = get_db()
        try:
            data = styrelse_arsrapport.pdf(conn, int(ar), idag)
        finally:
            conn.close()
        return Response(data, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="arsrapport-{ar}.pdf"', "Cache-Control": "no-store"})


def _aktiv(user):
    return {"ADMIN": "installningar", "HUVUDMAN": "huvudman"}.get(user["roll"], "eht")
