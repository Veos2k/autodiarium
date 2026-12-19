"""Styrdokumenten utåt (användaren 2026-11-03): den öppna sidan /styrdokument med de gällande dokumenten, att ladda upp
ett dokument som redan är underskrivet, publiceringen av personuppgiftsbiträdesavtalet och mappen på filservern.
Logiken finns i styrdokument.py; utkastet och underskriften i api.py."""
import re
from urllib.parse import quote

from fastapi import File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response

# Den öppna sidan går att läsa utan inloggning. Den gäller bara dokument som är underskrivna och gäller.
_OPPEN = {"Cache-Control": "no-cache"}


def registrera_rutter(app):
    from . import styrdokument as sd
    from .api import MAX_FIL, get_db, get_user, require_role, require_sysadmin
    from .store import get_store
    from .ui import VISAS_I_WEBBLASAREN, render_template

    def _anvandare(request):
        try:
            return get_user(request)
        except HTTPException:
            return None

    def _ett(conn, nyckel):
        d = next((x for x in sd.gallande_alla(conn) if x["nyckel"] == nyckel), None)
        if not d or not d["publik"]:
            raise HTTPException(404, "Dokumentet finns inte på den öppna sidan. Du kan begära att få ta del av det hos skolan.")
        return d

    @app.get("/styrdokument")
    async def styrdokument_oppen(request: Request):
        """Skolans gällande styrdokument, för alla. Inloggad i diariet ser man också vägen till handlingen."""
        from . import bladdra
        user = _anvandare(request)
        conn = get_db()
        try:
            dok = sd.gallande_alla(conn)
            portal = bladdra.portal_pa(conn)
        finally:
            conn.close()
        diariet = bool(user) and user["roll"] not in ("EHT", "HUVUDMAN")
        html = render_template("styrdokument_oppen.html", {
            "active": None, "user": user,
            "dok": dok, "diariet": diariet, "portal": portal, "admin": bool(user) and user["roll"] == "ADMIN"})
        return Response(html, media_type="text/html", headers=_OPPEN)

    @app.get("/styrdokument/styrelsepaket.zip")
    async def styrdokument_styrelsepaket(request: Request):
        """Ladda ner samlat styrelsepaket (ZIP) med aktuella 2027-styrdokument och mallutkast (P4-EXT-03)."""
        user = require_role(request, "ADMIN", "BESLUTSFATTARE", "HUVUDMAN")
        conn = get_db()
        try:
            data, filnamn = sd.styrelsepaket_zip(conn, get_store())
        finally:
            conn.close()
        return Response(
            data,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{filnamn}"',
                "Cache-Control": "no-store",
            },
        )

    @app.get("/styrdokument/{nyckel}")
    async def styrdokument_oppen_ett(request: Request, nyckel: str):
        """Ett gällande styrdokument: texten som styrelsen skrev under, och det underskrivna dokumentet."""
        conn = get_db()
        try:
            d = _ett(conn, nyckel)
        finally:
            conn.close()
        # Rubriken står redan på sidan; texten börjar med den.
        text = re.sub(r"\A\s*# .*\n", "", d["text_md"], count=1)
        html = render_template("styrdokument_oppen_ett.html", {"active": None, "user": _anvandare(request), "d": d,
                                                               "text": text})
        return Response(html, media_type="text/html", headers=_OPPEN)

    @app.get("/styrdokument/{nyckel}/fil")
    async def styrdokument_oppen_fil(request: Request, nyckel: str):
        """Det underskrivna dokumentet, som det registrerades i diariet."""
        conn = get_db()
        try:
            d = _ett(conn, nyckel)
            if not d["fil"]:
                raise HTTPException(404, "Filen finns inte.")
            try:
                data = get_store().read(d["fil"]["sha256"])
            except FileNotFoundError:
                raise HTTPException(404, "Filen finns inte.")
        finally:
            conn.close()
        mime = d["fil"]["mime"] or "application/octet-stream"
        visas = mime in VISAS_I_WEBBLASAREN
        namn = sd.kopians_namn(d)  # titeln och datumet, inte filnamnet vid uppladdningen
        huvud = {"Content-Disposition": f"{'inline' if visas else 'attachment'}; filename*=UTF-8''{quote(namn)}", **_OPPEN}
        if mime != "application/pdf":
            huvud["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'"
        return Response(data, media_type=mime if visas else "application/octet-stream", headers=huvud)

    @app.post("/api/styrdokument/{nyckel}/fardigt")
    async def styrdokument_fardigt(request: Request, nyckel: str, file: UploadFile = File(None)):
        """Registrera ett styrdokument som redan är skrivet och underskrivet, utan att skriva det i diariet."""
        user = require_role(request, "ADMIN", "BESLUTSFATTARE", "HUVUDMAN")
        if not sd.far_arbeta(user, nyckel):  # rektorn: bara planen mot kränkande behandling (S1)
            raise HTTPException(403, "Bara styrelsen och registratorn arbetar med det här styrdokumentet.")
        form = await request.form()
        data = await file.read(MAX_FIL + 1) if file else b""
        if len(data) > MAX_FIL:
            raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
        conn = get_db()
        try:
            try:
                hid = sd.registrera_fardigt(conn, get_store(), nyckel, data, file.filename if file else None,
                                            (file.content_type if file else "") or "", user, form.get("bekraftar") == "1",
                                            val=form.get("val") or None,
                                            beslut_ref=form.get("beslut_ref") or None,
                                            beslut_paragraf=form.get("beslut_paragraf") or None)
            except LookupError as e:
                raise HTTPException(404, str(e))
            except sd.ValSaknas as e:
                raise HTTPException(400, str(e), headers={"X-Fel-Falt": "val"})
            except ValueError as e:
                raise HTTPException(400, str(e))
            sd.kopiera_tyst(conn, get_store())
            return JSONResponse({"handling_id": hid}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/styrdokument/{nyckel}/koppla-handling")
    async def styrdokument_koppla_handling(request: Request, nyckel: str):
        """Koppla en redan registrerad handling i diariet som gällande styrdokument (SK1, 2026-12-16)."""
        user = require_role(request, "ADMIN", "BESLUTSFATTARE")
        if not sd.far_koppla(user, nyckel):
            raise HTTPException(403, "Bara registratorn kopplar befintliga handlingar till det här styrdokumentet.")
        form = await request.form()
        raw_hid = str(form.get("handling_id") or "").strip()
        if not raw_hid.isdecimal():
            raise HTTPException(400, "Välj vilken handling som ska kopplas.", headers={"X-Fel-Falt": "sd-koppla-handling"})
        conn = get_db()
        try:
            try:
                hid = sd.koppla_befintlig_handling(
                    conn, get_store(), nyckel, int(raw_hid), user,
                    bekraftar=form.get("bekraftar") == "1",
                    val=form.get("val") or None,
                    beslut_ref=form.get("beslut_ref") or None,
                    beslut_paragraf=form.get("beslut_paragraf") or None,
                )
            except LookupError as e:
                raise HTTPException(404, str(e))
            except sd.ValSaknas as e:
                raise HTTPException(400, str(e), headers={"X-Fel-Falt": "val"})
            except ValueError as e:
                raise HTTPException(400, str(e))
            sd.kopiera_tyst(conn, get_store())
            return JSONResponse({"handling_id": hid}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.get("/api/styrdokument/sok-beslut")
    async def styrdokument_sok_beslut(request: Request, q: str = ""):
        """Sök bland alla handlingar och ärenden efter ett signerat protokoll eller beslutsärende (2026-12-17).
        HUVUDMAN ser bara registrerade styrelseprotokoll."""
        user = require_role(request, "ADMIN", "BESLUTSFATTARE", "HUVUDMAN")
        conn = get_db()
        try:
            res = sd.sok_beslut_kandidater(conn, q=q, endast_protokoll=(user["roll"] == "HUVUDMAN"))
        finally:
            conn.close()
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    @app.get("/api/styrdokument/sok-handling")
    async def styrdokument_sok_handling(request: Request, nyckel: str = "", q: str = ""):
        """Sök bland alla uppladdade handlingar (med originalfil) för att koppla styrdokument eller egen IHP (2026-12-17)."""
        user = require_role(request, "ADMIN", "BESLUTSFATTARE")
        conn = get_db()
        try:
            if nyckel == "delegation" or (nyckel != "ihp" and not sd.titel(conn, nyckel)):
                raise HTTPException(404, "Dokumentet finns inte.")
            if nyckel == "ihp":
                if user["roll"] != "ADMIN":
                    raise HTTPException(403, "Bara registratorn söker handlingar till informationshanteringsplanen.")
            elif not sd.far_koppla(user, nyckel):
                raise HTTPException(403, "Bara registratorn söker handlingar till det här styrdokumentet.")
            res = sd.sok_handling_kandidater(conn, nyckel, q=q)
        finally:
            conn.close()
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    @app.post("/api/styrdokument/{nyckel}/sok-handlingar")
    async def styrdokument_sok_handlingar(request: Request, nyckel: str):
        """Låt AI-stödet söka fram befintliga handlingar i diariet som matchar styrdokumentet eller IHP (SK2)."""
        import asyncio
        from html import escape
        user = require_role(request, "ADMIN", "BESLUTSFATTARE")
        if nyckel == "ihp":
            if user["roll"] != "ADMIN":
                raise HTTPException(403, "Bara registratorn söker handlingar till informationshanteringsplanen.")
        elif not sd.far_koppla(user, nyckel):
            raise HTTPException(403, "Bara registratorn söker handlingar till det här styrdokumentet.")

        def _kor():
            conn = get_db()
            try:
                return sd.sok_passande_handlingar(conn, nyckel)
            finally:
                conn.close()

        try:
            res = await asyncio.to_thread(_kor)
        except LookupError as e:
            raise HTTPException(404, str(e))

        mal_id = "ihp-egen-handling" if nyckel == "ihp" else "sd-koppla-handling"
        delar = [f'<p class="notis" role="status">{escape(res["meddelande"])}</p>']
        if res["traffar"]:
            delar.append('<ul class="sd-ai-lista" id="sd-ai-traff-lista">')
            for t in res["traffar"]:
                titel_rad = escape(t["beskrivning"] or t["filnamn"] or f"Handling {t['id']}")
                etikett = f"{t['diarienr']} – {t['beskrivning'] or t['filnamn'] or ('Handling ' + str(t['id']))}"
                if t.get("process_kod"):
                    etikett += f" ({t['process_kod']})"
                if t.get("fore_2027"):
                    etikett += " [Från före 2027]"
                fil_rad = f' <small>({escape(t["filnamn"])})</small>' if t["filnamn"] and t["filnamn"] != t["beskrivning"] else ""
                fore_rad = ' <span class="badge badge-varning">Från före 2027</span>' if t.get("fore_2027") else ""
                koppl_rad = f' <span class="badge">Redan kopplad till {escape(t["kopplad_till"])}</span>' if t.get("kopplad_till") else ""
                delar.append(
                    f'<li class="sd-ai-rad"><div class="sd-ai-info">'
                    f'<strong>{escape(t["diarienr"])}</strong>: {titel_rad}{fil_rad}{fore_rad}{koppl_rad}'
                    f'<br><small>{escape(t["skal"])}</small>'
                    f'</div><div class="sd-ai-knappar">'
                    f'<a class="knapp sekundar liten" href="/handlingar/{t["id"]}" target="_blank" rel="noopener">Öppna</a>'
                    f'<button type="button" class="liten" data-valj-handling="{t["id"]}" '
                    f'data-valj-etikett="{escape(etikett)}" data-valj-url="/handlingar/{t["id"]}" '
                    f'data-valj-mal="{mal_id}">Välj i formuläret</button>'
                    f'</div></li>'
                )
            delar.append("</ul>")
        return Response(
            "".join(delar),
            media_type="text/html",
            headers={
                "X-Ingen-Omladdning": "1",
                "X-Klart": "-",
                "X-AI-Klar-Text": quote(res["meddelande"], safe=""),
                "Cache-Control": "no-store",
            },
        )

    @app.post("/api/styrdokument/{nyckel}/publicera")
    async def styrdokument_publicera(request: Request, nyckel: str):
        """Visa personuppgiftsbiträdesavtalet på den öppna sidan, eller inte (av från början)."""
        user = require_role(request, "ADMIN")
        form = await request.form()
        if form.get("publicera") not in ("pa", "av"):
            raise HTTPException(400, "Välj om dokumentet ska visas på den öppna sidan.")
        conn = get_db()
        try:
            try:
                sd.satt_publicering(conn, nyckel, form.get("publicera") == "pa", user)
            except LookupError as e:
                raise HTTPException(404, str(e))
            sd.kopiera_tyst(conn, get_store())
        finally:
            conn.close()
        return Response("Sparat.", media_type="text/html")

    @app.post("/api/installningar/styrdokument-mapp")
    async def styrdokument_mapp(request: Request):
        """Mappen på filservern för kopiorna. Tom: inga kopior. Väljs när systemet installeras (systemadminen)."""
        from .db import logg
        user = require_sysadmin(request)
        form = await request.form()
        sokvag = str(form.get("sokvag") or "").strip()
        conn = get_db()
        try:
            if sokvag:
                try:
                    sokvag = sd.kontrollera_mapp(conn, sokvag)
                except ValueError as e:
                    raise HTTPException(400, str(e), headers={"X-Fel-Falt": "sokvag"})
            fore = sd._installning(conn, "styrdokument_mapp")
            if fore != sokvag:
                with conn:
                    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('styrdokument_mapp', ?)", (sokvag,))
                    logg(conn, "ANVANDARE", "UPDATE", "installning", "styrdokument_mapp", aktor_id=str(user["id"]),
                         fore=fore, efter=sokvag)
            if not sokvag:
                return Response("Sparat. Inga kopior sparas på filservern.", media_type="text/html")
            try:
                nya = sd.kopiera_till_mappen(conn, get_store())
            except OSError:
                raise HTTPException(
                    400,
                    "Kopiorna kunde inte sparas i mappen. Kontrollera att mappen finns och att servern får skriva där.",
                    headers={"X-Fel-Falt": "sokvag"},
                )
            with conn:
                conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('styrdokument_mapp_fel', '')")
        finally:
            conn.close()
        return Response(f"Sparat. {nya} {'ny fil' if nya == 1 else 'nya filer'} i mappen.", media_type="text/html")

    # --- Konsekvensbedömningar för skolans behandlingar (dpia.py, docs/plan/2026-12-09_konsekvensbedomningar.md) ---

    @app.get("/installningar/konsekvensbedomningar")
    async def konsekvensbedomningar_sida(request: Request):
        """Skolans behandlingar av personuppgifter, om var och en kräver en konsekvensbedömning, och förslagen."""
        from . import dpia
        user = require_role(request, "ADMIN")
        conn = get_db()
        try:
            lage = {d["nyckel"]: d for d in sd.oversikt(conn)}
            html = render_template("konsekvensbedomningar.html", {
                "active": "installningar", "user": user, "diariet": dpia.DIARIET, "behandlingar": dpia.lista(conn),
                "forslag": dpia.forslag_kvar(conn), "kriterier": dpia.KRITERIER, "lage": lage, "dpia": dpia})
        finally:
            conn.close()
        return Response(html, media_type="text/html")

    def _behandling_svar(gor):
        conn = get_db()
        try:
            try:
                gor(conn)
            except LookupError as e:
                raise HTTPException(404, str(e))
            except RuntimeError as e:
                raise HTTPException(409, str(e))
            except ValueError as e:
                raise HTTPException(400, e.args[1], headers={"X-Fel-Falt": e.args[0]})
        finally:
            conn.close()
        return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})

    async def _falt(request):
        form = await request.form()
        return {**{k: str(form.get(k) or "") for k in ("namn", "system", "beskrivning", "dpia", "motivering")},
                "kriterier": form.getlist("kriterier")}

    @app.post("/api/behandlingar")
    async def behandling_ny(request: Request):
        from . import dpia
        user = require_role(request, "ADMIN")
        falt = await _falt(request)
        return _behandling_svar(lambda conn: dpia.ny(conn, user, falt))

    @app.post("/api/behandlingar/forslag/{nyckel}")
    async def behandling_forslag(request: Request, nyckel: str):
        from . import dpia
        user = require_role(request, "ADMIN")
        return _behandling_svar(lambda conn: dpia.lagg_till_forslag(conn, user, nyckel))

    @app.post("/api/behandlingar/{bid}")
    async def behandling_andra(request: Request, bid: int):
        from . import dpia
        user = require_role(request, "ADMIN")
        falt = await _falt(request)
        return _behandling_svar(lambda conn: dpia.andra(conn, user, bid, falt))

    @app.post("/api/behandlingar/{bid}/ta-bort")
    async def behandling_ta_bort(request: Request, bid: int):
        from . import dpia
        user = require_role(request, "ADMIN")
        return _behandling_svar(lambda conn: dpia.ta_bort(conn, user, bid))

    @app.post("/api/behandlingar/{bid}/ai")
    async def behandling_ai(request: Request, bid: int):
        """AI-stödet skriver ett utkast till konsekvensbedömningen, i bakgrunden."""
        from . import dpia
        from .db import db_sokvag
        user = require_role(request, "ADMIN")
        try:
            dpia.starta_ai(db_sokvag(), bid, user)
        except LookupError as e:
            raise HTTPException(404, str(e))
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        return JSONResponse({"jobb": f"dpia:{bid}"}, headers={"HX-Refresh": "true"})
