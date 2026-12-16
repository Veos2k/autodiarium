"""Delegation, styrdokument och kalendarium — API-rutter (/api/delegation/..., /api/styrdokument/..., /kalendarium.ics,
/api/kalendarium/...). Logiken finns i delegation.py, styrdokument.py och kalendarium.py.
Flyttat ur api.py 2026-11-22 som ett steg i att dela upp de stora modulerna efter område (analysen 2026-11-02, 4.1)."""
from fastapi import File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response


def registrera_rutter(app):
    from .api import MAX_FIL, get_db, get_store, kvitto, require_role

    @app.post("/api/delegation")
    async def delegation_utkast_endpoint(request: Request):
        """Registratorn gör ett utkast till delegationsbeslut: vilka som ska få besluta om maskning och avslag."""
        user = require_role(request, "ADMIN")
        form = await request.form()
        from . import delegation
        conn = get_db()
        try:
            try:
                did = delegation.skapa_utkast(conn, form.getlist("person_ids"), form.get("galler_fran"), user)
            except ValueError as e:
                raise HTTPException(400, str(e))
            return JSONResponse({"id": did}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.get("/api/delegation/{id}/pdf")
    async def delegation_pdf_endpoint(request: Request, id: int):
        """Utkastet som PDF, för underskrift."""
        require_role(request, "ADMIN")
        from . import delegation
        conn = get_db()
        try:
            try:
                data = delegation.utkast_pdf(conn, id)
            except LookupError as e:
                raise HTTPException(404, str(e))
            return Response(data, media_type="application/pdf",
                            headers={"Content-Disposition": f'attachment; filename="delegationsbeslut-utkast-{id}.pdf"'})
        finally:
            conn.close()

    @app.post("/api/delegation/{id}/underskriven")
    async def delegation_registrera_endpoint(request: Request, id: int, file: UploadFile = File(None)):
        """Registrera det skannade, underskrivna beslutet. Först då får personerna besluta."""
        user = require_role(request, "ADMIN")
        form = await request.form()
        data = await file.read(MAX_FIL + 1) if file else b""
        if len(data) > MAX_FIL:
            raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
        from . import delegation
        conn = get_db()
        try:
            try:
                hid = delegation.registrera(conn, get_store(), id, data, file.filename if file else None,
                                            (file.content_type if file else "") or "", user, form.get("bekraftar") == "1")
            except LookupError as e:
                raise HTTPException(404, str(e))
            except ValueError as e:
                raise HTTPException(400, str(e))
            from . import styrdokument
            styrdokument.kopiera_tyst(conn, get_store())  # kopian på filservern (användaren 2026-11-03)
            return JSONResponse({"handling_id": hid}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/delegation/fardigt")
    async def delegation_fardigt_endpoint(request: Request, file: UploadFile = File(None)):
        """Registrera ett redan underskrivet delegationsbeslut direkt utan utkast/kontrollkod (K5, 2026-12-14)."""
        user = require_role(request, "ADMIN", "SYSADMIN")
        form = await request.form()
        data = await file.read(MAX_FIL + 1) if file else b""
        if len(data) > MAX_FIL:
            raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
        from . import delegation
        conn = get_db()
        try:
            try:
                hid = delegation.registrera_fardigt(
                    conn, get_store(), form.getlist("person_ids"), form.get("galler_fran"),
                    data, file.filename if file else None, (file.content_type if file else "") or "",
                    user, form.get("bekraftar") == "1",
                )
            except ValueError as e:
                raise HTTPException(400, str(e))
            from . import styrdokument
            styrdokument.kopiera_tyst(conn, get_store())
            return JSONResponse({"handling_id": hid}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/delegation/{id}/ta-bort")
    async def delegation_ta_bort_endpoint(request: Request, id: int):
        user = require_role(request, "ADMIN")
        from . import delegation
        conn = get_db()
        try:
            try:
                delegation.ta_bort_utkast(conn, id, user)
            except LookupError as e:
                raise HTTPException(404, str(e))
            return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    # --- Styrdokument: utkast, PDF för underskrift och registrering (användaren 2026-10-18) ---

    def _sd_far(conn, user, sid):
        """Rektorn får bara utkasten av sina egna dokument (S1). Okänt id: 404 längre fram, som förut."""
        from . import styrdokument
        nyckel = styrdokument.nyckel_for(conn, sid)
        if nyckel and not styrdokument.far_arbeta(user, nyckel):
            raise HTTPException(403, "Bara styrelsen och registratorn arbetar med det här styrdokumentet.")

    @app.post("/api/styrdokument/{nyckel}/utkast")
    async def styrdokument_utkast_endpoint(request: Request, nyckel: str):
        """Registratorn gör ett utkast av texten, för underskrift."""
        from . import styrdokument
        user = require_role(request, "ADMIN", "BESLUTSFATTARE", "HUVUDMAN")
        if nyckel in ("ihp", "delegation"):
            raise HTTPException(404, "Dokumentet finns inte.")
        if not styrdokument.far_arbeta(user, nyckel):  # rektorn: bara planen mot kränkande behandling (S1)
            raise HTTPException(403, "Bara styrelsen och registratorn arbetar med det här styrdokumentet.")
        form = await request.form()
        conn = get_db()
        try:
            from . import styrdok_arbete
            las = styrdok_arbete.las(conn, nyckel)
            if las and las["anvandare_id"] != user["id"]:  # B2: ingen annan ändrar medan dokumentet är utcheckat
                raise HTTPException(409, f"Dokumentet är utcheckat av {las['namn']} till {las['till_text']}.")
            text = str(form.get("text", ""))[:100_000]
            try:
                # "Klar för beslut" (styrelsens rum S6) fryser den senaste versionen när texten är dess.
                sid = styrdokument.skapa_utkast(conn, nyckel, text, user, val=form.get("val") or None,
                                                version_nr=styrdok_arbete.versionsnummer(conn, nyckel, text))
            except LookupError as e:
                raise HTTPException(404, str(e))
            except styrdokument.ValSaknas as e:
                raise HTTPException(400, str(e), headers={"X-Fel-Falt": "val"})
            except ValueError as e:
                raise HTTPException(400, str(e), headers={"X-Fel-Falt": "text"})
            kv = (kvitto("Klart. Dokumentet är klart för beslut. Styrelsen skriver under på dokumentets sida.")
                  if styrdok_arbete.i_appen(nyckel) and user["roll"] in styrdok_arbete.KOMMENTERAR else {})
            return JSONResponse({"id": sid}, headers={"HX-Refresh": "true", **kv})
        finally:
            conn.close()

    @app.get("/api/styrdokument/{id}/pdf")
    async def styrdokument_pdf_endpoint(request: Request, id: int):
        from . import styrdokument
        user = require_role(request, "ADMIN", "BESLUTSFATTARE", "HUVUDMAN")
        conn = get_db()
        try:
            _sd_far(conn, user, id)
            try:
                data = styrdokument.pdf(conn, id)
            except LookupError as e:
                raise HTTPException(404, str(e))
            return Response(data, media_type="application/pdf",
                            headers={"Content-Disposition": f'attachment; filename="styrdokument-utkast-{id}.pdf"'})
        finally:
            conn.close()

    @app.post("/api/styrdokument/{id}/underskriven")
    async def styrdokument_registrera_endpoint(request: Request, id: int, file: UploadFile = File(None)):
        """Registrera det underskrivna dokumentet (skannat eller digitalt signerat). Först då gäller det."""
        from . import styrdokument
        user = require_role(request, "ADMIN", "BESLUTSFATTARE", "HUVUDMAN")
        form = await request.form()
        data = await file.read(MAX_FIL + 1) if file else b""
        if len(data) > MAX_FIL:
            raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
        conn = get_db()
        try:
            _sd_far(conn, user, id)
            try:
                beslut_hid = beslut_aid = paragraf = None
                if user["roll"] != "HUVUDMAN" and form.get("beslut_ref"):
                    beslut_hid, beslut_aid, paragraf = styrdokument._tolka_beslut_ref(
                        conn, form.get("beslut_ref"), form.get("beslut_paragraf"),
                    )
                hid = styrdokument.registrera(
                    conn, get_store(), id, data, file.filename if file else None,
                    (file.content_type if file else "") or "", user, form.get("bekraftar") == "1",
                    beslut_handling_id=beslut_hid, beslut_arende_id=beslut_aid, beslut_paragraf=paragraf,
                )
            except LookupError as e:
                raise HTTPException(404, str(e))
            except ValueError as e:
                raise HTTPException(400, str(e))
            styrdokument.kopiera_tyst(conn, get_store())  # kopian på filservern (användaren 2026-11-03)
            return JSONResponse({"handling_id": hid}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/styrdokument/{id}/ta-bort")
    async def styrdokument_ta_bort_endpoint(request: Request, id: int):
        from . import styrdokument
        user = require_role(request, "ADMIN", "BESLUTSFATTARE", "HUVUDMAN")
        conn = get_db()
        try:
            _sd_far(conn, user, id)
            try:
                styrdokument.ta_bort(conn, id, user)
            except LookupError as e:
                raise HTTPException(404, str(e))
            return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.get("/kalendarium.ics")
    async def kalendarium_ics(request: Request):
        """Kalendariet som .ics-fil till styrelsens kalender, med påminnelser."""
        from . import kalendarium, epost
        require_role(request, "ADMIN", "BESLUTSFATTARE")
        conn = get_db()
        try:
            text = kalendarium.ics(conn, (epost.publik_url() or "").rstrip("/"))
        finally:
            conn.close()
        return Response(text, media_type="text/calendar; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="kalendarium.ics"'})

    @app.post("/api/kalendarium")
    async def kalendarium_lagg_till(request: Request):
        """Lägg till en egen händelse, till exempel ett avtal som ska förnyas."""
        from . import kalendarium
        user = require_role(request, "ADMIN")
        form = await request.form()
        conn = get_db()
        try:
            try:
                kalendarium.lagg_till(conn, form.get("titel"), form.get("datum"), form.get("upprepa"), form.get("paminn"),
                                      form.get("beskrivning"), user)
            except ValueError as e:
                raise HTTPException(400, str(e))
            return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/kalendarium/{id}/klar")
    async def kalendarium_klar(request: Request, id: int):
        """Klar: en upprepad händelse flyttas till nästa gång, en enstaka tas bort."""
        from . import kalendarium
        user = require_role(request, "ADMIN")
        conn = get_db()
        try:
            try:
                kalendarium.klar(conn, id, user)
            except LookupError as e:
                raise HTTPException(404, str(e))
            return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/kalendarium/{id}/ta-bort")
    async def kalendarium_ta_bort(request: Request, id: int):
        from . import kalendarium
        user = require_role(request, "ADMIN")
        conn = get_db()
        try:
            try:
                kalendarium.ta_bort(conn, id, user)
            except LookupError as e:
                raise HTTPException(404, str(e))
            return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/kalendarium/arkivmyndighet")
    async def kalendarium_arkivmyndighet(request: Request):
        """Markera samråd med kommunens arkivmyndighet som klart eller ångra (PM3)."""
        from . import kalendarium
        user = require_role(request, "ADMIN")
        form = await request.form()
        klar = str(form.get("klar", "1")) == "1"
        conn = get_db()
        try:
            kalendarium.arkivmyndighet_spara(conn, klar, form.get("notering", ""), user)
            return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/delegation/aterkallelse")
    async def delegation_aterkallelse_endpoint(request: Request):
        """Avregistrera: lägg personen i utkastet till beslut om återkallelse. Rätten ligger kvar tills beslutet är registrerat."""
        user = require_role(request, "ADMIN")
        form = await request.form()
        from . import delegation
        conn = get_db()
        try:
            try:
                did = delegation.aterkallelse_lagg_till(conn, int(form.get("person_id") or 0), user)
            except ValueError as e:
                raise HTTPException(400, str(e))
            return JSONResponse({"id": did}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.get("/api/delegation/aterkallelse/{id}/pdf")
    async def delegation_aterkallelse_pdf_endpoint(request: Request, id: int):
        """Utkastet till återkallelse som PDF, för underskrift."""
        require_role(request, "ADMIN")
        from . import delegation
        conn = get_db()
        try:
            try:
                data = delegation.utkast_pdf(conn, id, "ATERKALLELSE")
            except LookupError as e:
                raise HTTPException(404, str(e))
            return Response(data, media_type="application/pdf",
                            headers={"Content-Disposition": f'attachment; filename="aterkallelse-utkast-{id}.pdf"'})
        finally:
            conn.close()

    @app.post("/api/delegation/aterkallelse/{id}/underskriven")
    async def delegation_aterkallelse_registrera_endpoint(request: Request, id: int, file: UploadFile = File(None)):
        """Registrera det skannade, underskrivna beslutet om återkallelse. Först då förlorar personerna rätten."""
        user = require_role(request, "ADMIN")
        form = await request.form()
        data = await file.read(MAX_FIL + 1) if file else b""
        if len(data) > MAX_FIL:
            raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
        from . import delegation
        conn = get_db()
        try:
            try:
                hid = delegation.registrera_aterkallelse(conn, get_store(), id, data, file.filename if file else None,
                                                         (file.content_type if file else "") or "", user, form.get("bekraftar") == "1")
            except LookupError as e:
                raise HTTPException(404, str(e))
            except ValueError as e:
                raise HTTPException(400, str(e))
            return JSONResponse({"handling_id": hid}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/delegation/aterkallelse/{id}/ta-bort")
    async def delegation_aterkallelse_ta_bort_endpoint(request: Request, id: int):
        user = require_role(request, "ADMIN")
        from . import delegation
        conn = get_db()
        try:
            try:
                delegation.ta_bort_utkast(conn, id, user, "ATERKALLELSE")
            except LookupError as e:
                raise HTTPException(404, str(e))
            return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()
