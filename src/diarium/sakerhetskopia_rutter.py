"""Säkerhetskopians API: inställningar, jobb, nyckeln, paketen, uppladdade exporter och AI-förslagen (bara
systemadministratören). Logiken finns i backup.py, sakerhetskopia.py och godkannande.py. Flyttat ur api.py
2026-11-03, som ett första steg i att dela upp de stora modulerna efter område (analysen 2026-11-02, 4.1)."""
import os
import re

from fastapi import File, HTTPException, Request, UploadFile
from fastapi.responses import Response


def registrera_rutter(app):
    from . import backup
    from .api import _via_chatten, get_db, kvitto, require_sysadmin, steg_bekrafta
    from .db import db_sokvag, logg

    @app.post("/api/sakerhetskopia/installning")
    async def sakerhetskopia_installning_post(request: Request):
        """Spara en eller flera säkerhetskopia-inställningar (bara systemadminen)."""
        user = require_sysadmin(request)
        form = await request.form()
        conn = get_db()
        try:
            from . import backup
            for nyckel in backup.NYCKLAR:
                if nyckel not in form:
                    continue
                # For checkboxes: getlist returns ["0", "1"] if checked, ["0"] if unchecked
                values = form.getlist(nyckel)
                if not values:
                    continue
                # Sista värdet gäller (en ikryssad ruta kommer efter det dolda "0").
                varde = str(values[-1]).strip()
                # Formuläret skickar alla fält. Bara det som har ändrats sparas och loggas, så att värden från
                # serverns inställningsfil inte skrivs in i diariet i onödan.
                if varde == backup.varde(conn, nyckel):
                    continue
                try:
                    backup.spara(conn, nyckel, varde, user["id"])
                except ValueError as e:
                    raise HTTPException(400, str(e))
            _via_chatten(conn, form, user, "installning", None)
            is_htmx = request.headers.get("hx-request") == "true"
            if is_htmx:
                from datetime import datetime
                from fastapi.responses import HTMLResponse
                tid = datetime.now().strftime("%H.%M")
                return HTMLResponse(f"Sparat kl. {tid}.", status_code=200)
            return Response(status_code=204, headers={"HX-Redirect": "/sakerhetskopia"})
        finally:
            conn.close()


    def _period_ur(form, kravs):
        """Från och till (ISO-datum) ur formuläret. Tomma: (None, None), eller 400 när perioden krävs."""
        from datetime import date as _date
        ut = []
        for k in ("fran", "till"):
            v = str(form.get(k, "")).strip()
            try:
                ut.append(_date.fromisoformat(v).isoformat() if v else None)
            except ValueError:
                raise HTTPException(400, "Skriv datumen som ÅÅÅÅ-MM-DD.")
        if kravs and not all(ut):
            raise HTTPException(400, "Välj både från och till.")
        if all(ut) and ut[0] > ut[1]:
            ut.reverse()
        return ut[0], ut[1]


    @app.post("/api/sakerhetskopia/jobb")
    async def sakerhetskopia_jobb_post(request: Request):
        """Starta ett backup-jobb (bara systemadminen)."""
        user = require_sysadmin(request)
        form = await request.form()
        typ = str(form.get("typ", "")).strip()
        if typ not in backup.JOBBTYPER:
            raise HTTPException(400, "Okänt jobb.")
    
        kopia = str(form.get("kopia", "")).strip()
        krypterad = str(form.get("krypterad", "1")).strip()
        ar_str = str(form.get("ar", "")).strip()
        pdfa = str(form.get("pdfa", "1")).strip()
        bekraftelse = str(form.get("bekraftelse", "")).strip()
        via = str(form.get("via", "")).strip()
    
        # ATERSTALL validation
        if typ == "ATERSTALL":
            if via == "chatten":
                raise HTTPException(400, "Återställningen görs på sidan Säkerhetskopia, inte i chatten.")
            if bekraftelse != "ÅTERSTÄLL":
                raise HTTPException(400, "Skriv ÅTERSTÄLL med stora bokstäver för att bekräfta.")
            export_namn = str(form.get("export", "")).strip()
            val_namn = export_namn or kopia
            if not val_namn or "/" in val_namn or "\\" in val_namn or ".." in val_namn or not re.fullmatch(r"[A-Za-z0-9._-]+", val_namn):
                raise HTTPException(400, "Ogiltigt namn på säkerhetskopia eller export.")
            steg_bekrafta(request, user, form.get("step_up"))
    
        # Build args
        args = {}
        if typ == "PROVLAS" and kopia:
            args["kopia"] = kopia
        elif typ == "EXPORT":
            args["krypterad"] = krypterad == "1"
        elif typ == "EARKIV":
            args["ar"] = int(ar_str) if ar_str.isdecimal() else None
            args["pdfa"] = pdfa == "1"
            args["fran"], args["till"] = _period_ur(form, kravs=False)
        elif typ == "ATERSTALL":
            export_namn = str(form.get("export", "")).strip()
            if export_namn:  # en hel export i stället för en kopia (användaren 2026-11-02)
                args = {"export": export_namn}
            else:
                args["kopia"] = kopia
        elif typ == "UTDRAG":
            from .utdrag import FORMAT as UTDRAG_FORMAT
            args["fran"], args["till"] = _period_ur(form, kravs=True)
            args["format"] = str(form.get("format", "paket"))
            if args["format"] not in UTDRAG_FORMAT:
                raise HTTPException(400, "Välj ett format.")
            maskning = str(form.get("maskning", ""))
            if maskning not in ("1", "0"):
                raise HTTPException(400, "Välj med eller utan maskning.")
            args["maskning"] = maskning == "1"
            anledning = str(form.get("anledning", "")).strip()[:500]
            if not args["maskning"] and not anledning:
                raise HTTPException(400, "Skriv varför utdraget görs utan maskning.",
                                    headers={"X-Fel-Falt": "anledning"})
            if anledning:
                args["anledning"] = anledning
    
        # Resolve db_path like get_db() does
        db_path = db_sokvag()
        store = os.environ.get("DIARIUM_STORE", "data/objects")
    
        conn = get_db()
        try:
            jid = backup.starta_jobb(db_path, store, typ, args, startad_av=str(user["id"]),
                                    vanta=os.environ.get("DIARIUM_JOBB_SYNKRONT") == "1")
            _via_chatten(conn, form, user, "jobb", jid)
            if request.headers.get("HX-Request"):
                vad = {"KOPIA": "Kopian är startad", "PROVLAS": "Provläsningen är startad", "EXPORT": "Exporten är startad",
                       "EARKIV": "Arkivpaketet görs nu", "RENSA": "Gamla kopior tas bort nu",
                       "TESTA_MOLN": "Molntjänsten testas nu", "ATERSTALL": "Återställningen är startad",
                       "UTDRAG": "Utdraget görs nu"}.get(typ, "Jobbet är startat")
                return Response(status_code=204, headers=kvitto(
                    f"{vad}. Du ser hur det går under Gör nu.", **{"HX-Redirect": f"/sakerhetskopia?jobb={jid}#gor-nu"}))
            return {"jobb_id": jid}
        finally:
            conn.close()


    @app.post("/api/sakerhetskopia/nyckel")
    async def sakerhetskopia_nyckel_post(request: Request):
        """Lägg till en publik GPG-nyckel (bara systemadminen)."""
        user = require_sysadmin(request)
        form = await request.form()
        text = str(form.get("text", "")).strip()
        conn = get_db()
        try:
            from . import backup
            try:
                fp = backup.importera_nyckel(text)
            except ValueError as e:
                raise HTTPException(400, str(e))
            with conn:
                logg(conn, "ANVANDARE", "CREATE", "gpg_nyckel", fp, aktor_id=str(user["id"]))
            return Response(status_code=204, headers={"HX-Redirect": "/sakerhetskopia#backup-installningar"})
        finally:
            conn.close()


    @app.post("/api/sakerhetskopia/ta-bort")
    async def sakerhetskopia_ta_bort_post(request: Request):
        """Ta bort en export eller ett arkivpaket (bara systemadminen)."""
        user = require_sysadmin(request)
        form = await request.form()
        namn = str(form.get("namn", "")).strip()
        conn = get_db()
        try:
            from . import backup
            try:
                backup.ta_bort_paket(conn, namn, user["id"])
            except ValueError:
                raise HTTPException(404, "Paketet finns inte.")
            return Response(status_code=204, headers={"HX-Redirect": "/sakerhetskopia#exporter"})
        finally:
            conn.close()


    @app.post("/api/sakerhetskopia/ladda-upp-export")
    async def sakerhetskopia_ladda_upp_export(request: Request, fil: UploadFile = File(None)):
        """Ladda upp en hel export (bara systemadminen; analysen 2026-11-02, 2.2). Den sparas i exportmappen och läses
        in med Läs in den här exporten, som en export som gjordes här: kontroll och en kopia först."""
        user = require_sysadmin(request)
        if fil is None or not fil.filename:
            raise HTTPException(400, "Välj en fil med en export.")
        import shutil
        import tempfile
        with tempfile.NamedTemporaryFile(prefix="diarium-export-", delete=True) as tmp:
            shutil.copyfileobj(fil.file, tmp)
            tmp.flush()
            conn = get_db()
            try:
                from . import backup
                try:
                    namn = backup.ta_emot_export(conn, fil.filename, tmp.name, user["id"])
                except ValueError as e:
                    raise HTTPException(400, str(e))
            finally:
                conn.close()
        if request.headers.get("HX-Request"):
            return Response(status_code=204, headers={"HX-Redirect": "/sakerhetskopia#exporter"})
        return {"namn": namn}


    @app.post("/api/sakerhetskopia/godkannande/{gid}/godkann")
    async def sakerhetskopia_godkannande_godkann(request: Request, gid: int):
        """Systemadminen godkänner ett AI-förslag."""
        user = require_sysadmin(request)
        form = dict(await request.form())
        via = str(form.get("via", "")).strip()
        if via == "chatten":
            raise HTTPException(400, "Förslag från AI godkänns på sidan Säkerhetskopia, inte i chatten.")
        bekraftelse = str(form.get("bekraftelse", "")).strip()
        db_path = db_sokvag()
        store = os.environ.get("DIARIUM_STORE", "data/objects")
        try:
            from .godkannande import godkann
            godkann(db_path, store, gid, user, bekraftelse)
        except ValueError as e:
            raise HTTPException(400, str(e))
        if request.headers.get("HX-Request"):
            return Response(status_code=204, headers={"HX-Redirect": "/sakerhetskopia#godkannanden"})
        return {"ok": True}


    @app.post("/api/sakerhetskopia/godkannande/{gid}/avsla")
    async def sakerhetskopia_godkannande_avsla(request: Request, gid: int):
        """Systemadminen avslår ett AI-förslag."""
        user = require_sysadmin(request)
        form = dict(await request.form())
        via = str(form.get("via", "")).strip()
        if via == "chatten":
            raise HTTPException(400, "Förslag från AI godkänns på sidan Säkerhetskopia, inte i chatten.")
        orsak = str(form.get("orsak", "")).strip()
        conn = get_db()
        try:
            from .godkannande import avsla
            avsla(conn, gid, user, orsak)
        except ValueError as e:
            raise HTTPException(400, str(e))
        finally:
            conn.close()
        if request.headers.get("HX-Request"):
            return Response(status_code=204, headers={"HX-Redirect": "/sakerhetskopia#godkannanden"})
        return {"ok": True}
