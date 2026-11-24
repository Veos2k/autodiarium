"""Sidor och API för överklagande och korshänvisningar mellan ärenden. Logiken finns i overklagande.py."""
from fastapi import Request, HTTPException
from fastapi.responses import Response, JSONResponse


def registrera_rutter(app):
    from . import overklagande as ov
    from .api import get_db, get_user, kvitto, MAX_FIL, steg_bekrafta, get_store
    from . import datumformat as df

    def ui_user(request):
        """Som på de andra sidorna: inloggad användare med sitt datumformat, annars None (då skickas hen till inloggningen)."""
        from .auth import anvandare
        conn = get_db()
        try:
            user = anvandare(conn, request)
            if user:
                rad = conn.execute("SELECT datumformat FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
                user["datumformat"] = rad["datumformat"] if rad and rad["datumformat"] else df.STANDARD
                df.datumformat_var.set(df.webblasar_var.get() if user["datumformat"] == "AUTO" else user["datumformat"])
            return user
        finally:
            conn.close()

    def fel(e):
        """Fel från logiken blir ett svar med en text som personen kan läsa."""
        if isinstance(e, PermissionError):
            return HTTPException(403, str(e))
        if isinstance(e, LookupError):
            return HTTPException(404, str(e))
        return HTTPException(400, str(e))

    async def fil_fran(form, falt="fil"):
        f = form.get(falt)
        if not f or not hasattr(f, "read") or not (f.filename or "").strip():
            return b"", "", ""
        data = await f.read(MAX_FIL + 1)
        if len(data) > MAX_FIL:
            raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
        return data, f.filename, f.content_type or ""

    def till_arendet(oid, conn, text, ankare="overklagande"):
        a = conn.execute("SELECT arende_id FROM overklagande WHERE id = ?", (oid,)).fetchone()[0]
        return JSONResponse({"ok": True}, headers=kvitto(text, **{"HX-Redirect": f"/arenden/{a}#{ankare}"}))

    # ---- Registrera överklagandet ----

    @app.get("/begaran/{id}/overklaga")
    async def overklaga_sida(request: Request, id: int):
        from .ui import render_template
        from . import skapa
        user = ui_user(request)
        if not user:
            return Response(status_code=303, headers={"Location": "/inlogg"})
        if user["roll"] != "ADMIN":
            raise HTTPException(403, "Bara registratorn registrerar ett överklagande.")
        conn = get_db()
        try:
            b = conn.execute("SELECT b.id, b.arende_id, b.status, a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id "
                             "WHERE b.id = ?", (id,)).fetchone()
            if not b:
                raise HTTPException(404, "Begäran finns inte.")
            beslut, orsak = ov.kan_registrera(conn, id)
            beslut = dict(beslut) if beslut else None
            if beslut:
                beslut["typ_text"] = ov.BESLUT_TYPNAMN.get(beslut["typ"], beslut["typ"])
            html = render_template("overklaga.html", {
                "active": "begaran", "user": user, "b": dict(b), "beslut": beslut, "orsak": orsak,
                "fick_del": ov.forslag_fick_del(conn, id), "idag": ov._idag().isoformat(), "kanaler": skapa.KANALER_IN})
        finally:
            conn.close()
        return Response(html, media_type="text/html")

    @app.post("/api/begaran/{id}/overklagande")
    async def overklagande_registrera(request: Request, id: int):
        user = get_user(request)
        if user["roll"] != "ADMIN":
            raise HTTPException(403, "Bara registratorn registrerar ett överklagande.")
        form = await request.form()
        data, namn, mime = await fil_fran(form)
        conn = get_db()
        try:
            try:
                oid, aid = ov.registrera(conn, get_store(), id, user, data, namn, mime, form.get("kom_in"),
                                         form.get("fick_del"), str(form.get("kanal") or "BREV"))
            except (ValueError, LookupError, PermissionError) as e:
                raise fel(e)
            return JSONResponse({"overklagande_id": oid, "arende_id": aid}, headers=kvitto(
                "Klart. Överklagandet är registrerat i ett nytt ärende.", **{"HX-Redirect": f"/arenden/{aid}#overklagande"}))
        finally:
            conn.close()

    # ---- Rättidsprövning, yttrande, paket, avvisning ----

    @app.post("/api/overklaganden/{id}/rattidsprovning")
    async def overklagande_rattidsprovning(request: Request, id: int):
        user = get_user(request)
        form = await request.form()
        conn = get_db()
        try:
            try:
                ov.spara_rattidsprovning(conn, id, user, form.get("fick_del"), form.get("hanvisning_fel") == "1",
                                         form.get("kr_inkom") == "1", form.get("kr_inkom_at"))
            except (ValueError, LookupError, PermissionError) as e:
                raise fel(e)
            return till_arendet(id, conn, "Klart. Rättidsprövningen är uppdaterad.")
        finally:
            conn.close()

    @app.post("/api/overklaganden/{id}/yttrande")
    async def overklagande_yttrande(request: Request, id: int):
        user = get_user(request)
        form = await request.form()
        conn = get_db()
        try:
            try:
                ov.spara_yttrande(conn, id, user, form.get("beslutet"), form.get("asikt"), form.get("skal"))
            except (ValueError, LookupError, PermissionError) as e:
                raise fel(e)
            return till_arendet(id, conn, "Klart. Utkastet till yttrande är sparat. Det blir en handling när du gör paketet.",
                                "yttrande")
        finally:
            conn.close()

    @app.get("/api/overklaganden/{id}/yttrande.pdf")
    async def overklagande_yttrande_pdf(request: Request, id: int):
        """Utkastet till yttrande som PDF, för att läsa igenom."""
        user = get_user(request)
        if not user.get("kan_besluta"):
            raise HTTPException(403, "Bara den som har delegation får göra det här.")
        conn = get_db()
        try:
            try:
                o = ov.hamta(conn, id)
            except LookupError as e:
                raise fel(e)
            o.update({"yttrande_beslutet": o["yttrande_beslutet"] or ov.yttrande_forslag(conn, o)})
            return Response(ov.yttrande_pdf(conn, o, user), media_type="application/pdf",
                            headers={"Content-Disposition": f'inline; filename="yttrande-utkast-{id}.pdf"'})
        finally:
            conn.close()

    @app.post("/api/overklaganden/{id}/paket")
    async def overklagande_paket(request: Request, id: int):
        user = get_user(request)
        conn = get_db()
        try:
            try:
                ov.skapa_paket(conn, get_store(), id, user)
            except (ValueError, LookupError, PermissionError) as e:
                raise fel(e)
            return till_arendet(id, conn, "Klart. Paketet till kammarrätten är klart. Skicka det skyndsamt.", "paket")
        finally:
            conn.close()

    @app.post("/api/overklaganden/{id}/avvisa")
    async def overklagande_avvisa(request: Request, id: int):
        user = get_user(request)
        form = await request.form()
        if not user.get("kan_besluta"):
            raise HTTPException(403, "Bara den som har delegation får avvisa ett överklagande.")
        # Ett beslut: i webben räcker bekräftelse-rutan (användaren 2026-10-12), ett program visar sin kod.
        steg_bekrafta(request, user, str(form.get("step_up") or ""))
        conn = get_db()
        try:
            try:
                ov.avvisa(conn, get_store(), id, user)
            except (ValueError, LookupError, PermissionError) as e:
                raise fel(e)
            return till_arendet(id, conn, "Klart. Överklagandet är avvisat. Skicka beslutet till den som överklagade.")
        finally:
            conn.close()

    # ---- Ompröva beslutet ----

    @app.post("/api/overklaganden/{id}/omprovning")
    async def overklagande_omprovning_starta(request: Request, id: int):
        """Börja pröva beslutet på nytt: beslutet fattas på sidan Beslut."""
        user = get_user(request)
        conn = get_db()
        try:
            try:
                ov.starta_omprovning(conn, id, user)
                begaran_id = ov.hamta(conn, id)["begaran_id"]
            except (ValueError, LookupError, PermissionError) as e:
                raise fel(e)
            return JSONResponse({"ok": True}, headers=kvitto(
                "Klart. Omprövningen är påbörjad. Fatta det nya beslutet här. Det får inte fördröja överlämnandet.",
                **{"HX-Redirect": f"/beslut/{begaran_id}"}))
        finally:
            conn.close()

    @app.post("/api/overklaganden/{id}/omprovning/avbryt")
    async def overklagande_omprovning_avbryt(request: Request, id: int):
        user = get_user(request)
        conn = get_db()
        try:
            try:
                ov.avbryt_omprovning(conn, id, user)
            except (ValueError, LookupError, PermissionError) as e:
                raise fel(e)
            return till_arendet(id, conn, "Klart. Omprövningen är avbruten. Beslutet är som förut.")
        finally:
            conn.close()

    @app.post("/api/overklaganden/{id}/kammarratt-underrattad")
    async def overklagande_kammarratt_underrattad(request: Request, id: int):
        user = get_user(request)
        conn = get_db()
        try:
            try:
                ov.kammarratt_underrattad(conn, id, user)
            except (ValueError, LookupError, PermissionError) as e:
                raise fel(e)
            return till_arendet(id, conn, "Klart. Det är markerat att kammarrätten är underrättad.")
        finally:
            conn.close()

    @app.post("/api/overklaganden/{id}/malnummer")
    async def overklagande_malnummer(request: Request, id: int):
        """Spara domstolens målnummer på överklagandet (P2-EXT-06)."""
        user = get_user(request)
        form = await request.form()
        conn = get_db()
        try:
            try:
                ov.spara_malnummer(conn, id, user, form.get("malnummer"))
            except (ValueError, LookupError, PermissionError) as e:
                if isinstance(e, ValueError):
                    raise HTTPException(400, str(e), headers={"X-Fel-Falt": "malnummer"})
                raise fel(e)
            return till_arendet(id, conn, "Klart. Domstolens målnummer är sparat.", "overklagande")
        finally:
            conn.close()

    # ---- Domen ----

    @app.post("/api/overklaganden/{id}/dom")
    async def overklagande_dom(request: Request, id: int):
        user = get_user(request)
        form = await request.form()
        data, namn, mime = await fil_fran(form)
        conn = get_db()
        try:
            try:
                ov.registrera_dom(conn, get_store(), id, user, data, namn, mime, form.get("utfall"), form.get("datum"),
                                  str(form.get("kanal") or "BREV"), malnummer=form.get("malnummer"))
            except (ValueError, LookupError, PermissionError) as e:
                raise fel(e)
            return till_arendet(id, conn, "Klart. Domen är registrerad.", "overklagande")
        finally:
            conn.close()

    @app.post("/api/overklaganden/{id}/dom-atgardad")
    async def overklagande_dom_atgardad(request: Request, id: int):
        user = get_user(request)
        conn = get_db()
        try:
            try:
                ov.dom_atgardad(conn, id, user)
                begaran_id = ov.hamta(conn, id)["begaran_id"]
            except (ValueError, LookupError, PermissionError) as e:
                raise fel(e)
            return JSONResponse({"ok": True}, headers=kvitto("Klart. Det är markerat att domen är följd.",
                                                             **{"HX-Redirect": f"/begaran/{begaran_id}#overklagande"}))
        finally:
            conn.close()

    # ---- Korshänvisningar ----

    @app.post("/api/arenden/{id}/lank")
    async def arende_lank_lagg_till(request: Request, id: int):
        user = get_user(request)
        form = await request.form()
        conn = get_db()
        try:
            try:
                ov.lanka(conn, id, form.get("arende_nr"), user)
            except (ValueError, LookupError, PermissionError) as e:
                raise fel(e)
            return JSONResponse({"ok": True}, headers=kvitto("Klart. Ärendena hör nu ihop.", **{"HX-Redirect": f"/arenden/{id}#hor-ihop"}))
        finally:
            conn.close()

    @app.post("/api/arenden/{id}/lank/{lank_id}/ta-bort")
    async def arende_lank_ta_bort(request: Request, id: int, lank_id: int):
        user = get_user(request)
        conn = get_db()
        try:
            try:
                ov.lank_ta_bort(conn, id, lank_id, user)
            except (ValueError, LookupError, PermissionError) as e:
                raise fel(e)
            return JSONResponse({"ok": True}, headers=kvitto("Klart. Kopplingen är borttagen.", **{"HX-Redirect": f"/arenden/{id}#hor-ihop"}))
        finally:
            conn.close()
