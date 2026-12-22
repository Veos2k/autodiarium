"""Vägarna för uppgifter ur diariet för arbetet (TJ1–TJ12, docs/plan/2026-11-19_tjanstebehov.md). Logiken finns i
tjanst.py. Personen är bakom porten på Lämna in (porten.py); registratorn, rektorn och elevhälsan är inloggade och
prövar (beslut av användaren 2026-11-20). Det som lämnas ut visas bara som bilder av sidorna: ingen nedladdning."""
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response

_UTAN_SPAR = {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


_INLAMNING_STATUS = {
    "VANTAR_AI": ("Mottagen – väntar på registrator", "badge-vantar"),
    "BEDOMD": ("Mottagen – väntar på registrator", "badge-vantar"),
    "REGISTRERAD": ("Registrerad", ""),
    "FANNS": ("Fanns redan i diariet", ""),
    "AVVISAD": ("Inte registrerad", "badge-varning"),
}


def mina_data(conn, epost):
    """Samlat underlag för /lamna-in/mina (P1-EXT-02 + PU5 + PU9–PU12): öppna uppgifter, öppna frågor,
    pågående ärenden (med egna öppna handlingar), inlämnade filer, tjänstebegäranden och historik.
    Aldrig några elevnamn och aldrig ordet 'AI' i statustexter."""
    from . import eht_komplettera, personal_uppgift, samtal, tjanst as tj
    ep = (epost or "").strip().lower()
    pu = personal_uppgift.mina_uppgifter(conn, ep)
    egna_h = pu["egna_h"]
    egna_h_ids = {h["id"] for lista in egna_h.values() for h in lista}
    inlamningar = []
    for r in conn.execute(
        "SELECT i.id, i.status, i.filnamn, i.inlamnad_at, i.beslut_at, i.beslut_skal, "
        "i.handling_id, h.lopnr, a.arende_nr, a.status AS arende_status "
        "FROM inlamning i LEFT JOIN handling h ON h.id = i.handling_id LEFT JOIN arende a ON a.id = h.arende_id "
        "WHERE lower(i.epost) = ? AND i.status != 'UTKAST' ORDER BY i.id DESC LIMIT 50",
        (ep,),
    ).fetchall():
        etikett, klass = _INLAMNING_STATUS.get(r["status"], ("Mottagen – väntar på registrator", "badge-vantar"))
        if r["status"] == "REGISTRERAD" and r["lopnr"]:
            etikett = f"Registrerad ({r['lopnr']})"
        elif r["status"] == "FANNS" and r["lopnr"]:
            etikett = f"Fanns redan i diariet ({r['lopnr']})"
        hid = r["handling_id"]
        inlamningar.append(dict(r) | {
            "status_text": etikett,
            "status_klass": klass,
            "egen_handling_id": hid if (hid and hid in egna_h_ids) else None,
        })
    eht_fragor = [
        k | {"egna_handlingar": egna_h.get(k.get("arende_id"), [])}
        for k in eht_komplettera.oppna_for_epost(conn, ep)
    ]
    return {
        "mina": tj.mina(conn, epost),
        "inlamningar": inlamningar,
        "fil_samtal": samtal.oppna_fil_for_epost(conn, ep),
        "eht_fragor": eht_fragor,
        "uppgifter_oppna": pu["oppna"],
        "uppgifter_klara": pu["klara"],
        "pagaende_arenden": pu["pagaende_arenden"],
        "avslutade_arenden": pu["avslutade_arenden"],
        "egna_arenden": pu["egna_arenden"],
    }


def mina_sammanfattning(conn, epost):
    """(det som väntar på personen, hela statusraden) för /lamna-in (P1-SLIM-06 + PU5; D8 2026-12-22: det som väntar står
    överst på sidan). Utan ordet 'AI'."""
    d = mina_data(conn, epost)
    delar = []
    n_upp = len(d["uppgifter_oppna"])
    if n_upp:
        delar.append(f"{n_upp} {'uppgift' if n_upp == 1 else 'uppgifter'} att göra")
    n_fragor = len(d["fil_samtal"]) + len(d["eht_fragor"])
    if n_fragor:
        delar.append(f"{n_fragor} {'fråga' if n_fragor == 1 else 'frågor'} väntar")
    vantar = " · ".join(delar)
    n_filer = len(d["inlamningar"])
    if n_filer:
        delar.append(f"{n_filer} {'inlämnad fil' if n_filer == 1 else 'inlämnade filer'}")
    n_tjanst = sum(1 for t in d["mina"] if t["status"] in ("NY", "ELEVHALSAN") or t.get("oppen"))
    if n_tjanst:
        delar.append(f"{n_tjanst} {'begäran' if n_tjanst == 1 else 'begäranden'}")
    return vantar, " · ".join(delar)


def personens_sida(conn, s, lage="form", status=200, falt=None, v=None, **ctx):
    """Personens sida bakom porten: formuläret (GET /lamna-in?val=tjanst, TJ1, TJ2, PU11) eller Min sida (TJ7, PU5, PU12)."""
    from . import porten as pt
    from . import tjanst as tj
    from .api import kvitto
    from .ui import render_template
    html = render_template("tjanst_lamna.html", {
        "active": None, "user": None, "porten": s, "hjalp": pt.hjalp_ctx(conn, s), "lage": lage,
        "uppdrag": tj.UPPDRAG, "max_text": tj.MAX_TEXT, "dagar": tj.OPPEN_DAGAR, "ar": tj._nu().year,
        "falt": falt, "v": v or {}, **ctx})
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
        """Min sida bakom Porten (TJ7 + P1-EXT-02 + PU5): uppgifter att göra, öppna frågor, inlämnade filer,
        tjänstebegäranden och historik."""
        conn = get_db()
        try:
            s = pt.hitta(conn, request)
            if not s:
                return pt.sida(conn, val="mina")
            return _personens(
                conn, s, "mina",
                just_klar=(request.query_params.get("klar") == "1"),
                **mina_data(conn, s["epost"]),
            )
        finally:
            conn.close()

    @app.post("/lamna-in/mina/uppgift/{uid}/klar")
    async def mina_uppgift_klar(request: Request, uid: int):
        """Personal klarmarkerar sin egen uppgift (t.ex. återlämnat föremål eller ärendeuppgift) bakom Porten (PU2, PU5, PU6)."""
        from . import personal_uppgift
        from .store import get_store
        conn = get_db()
        try:
            s = pt.hitta(conn, request)
            if not s:
                raise HTTPException(403, "Öppna Personalingång med din e-postadress först.")
            form = await request.form()
            try:
                personal_uppgift.klarmarkera(
                    conn, get_store(), uid, s["epost"],
                    svar_text=str(form.get("svar_text") or ""),
                    vh_informerad=bool(form.get("vh_informerad")),
                )
            except LookupError as e:
                raise HTTPException(404, str(e))
            except ValueError as e:
                raise HTTPException(409, str(e))
        finally:
            conn.close()
        return Response(
            status_code=303,
            headers={"Location": "/lamna-in/mina?klar=1", **_UTAN_SPAR, **kvitto("Klart. Uppgiften är markerad som gjord.")},
        )

    @app.get("/lamna-in/mina/visa/{tid}/{handling_id}")
    async def tjanst_visa(request: Request, tid: int, handling_id: int):
        """En handling som personen har fått, som bilder av sidorna, så länge den är öppen (TJ7, TJ8). Ingen nedladdning
        (beslut av användaren 2026-11-20). Varje visning loggas, utan namn och adress."""
        conn = get_db()
        try:
            s = pt.hitta(conn, request)
            if not s:
                raise HTTPException(403, "Sidan är stängd. Öppna Personalingång och skriv din e-postadress.")
            h = tj.visning(conn, s["epost"], tid, handling_id)
            if not h:
                raise HTTPException(404, "Handlingen finns inte, eller går inte att öppna längre.")
            # En länk från en annan webbplats räknas inte som att personen öppnade handlingen (säkerhetsgranskningen pass 03).
            if request.headers.get("sec-fetch-site") != "cross-site":
                tj.oppnad(conn, tid, handling_id)
            html = render_template("tjanst_visa.html", {
                "active": None, "user": None, "porten": s, "hjalp": pt.hjalp_ctx(conn, s),
                "h": h, "tid": tid, "bild_bas": f"/lamna-in/mina/sida/{tid}", "ar_egen": False,
            })
        finally:
            conn.close()
        return Response(html, media_type="text/html", headers={**_UTAN_SPAR, **kvitto(None)})

    @app.get("/lamna-in/mina/sida/{tid}/{fil_id}/{n}.png")
    async def tjanst_sida_bild(request: Request, tid: int, fil_id: int, n: int):
        """En sida som bild, i den handling som personen har fått, så länge den är öppen."""
        from .store import get_store
        conn = get_db()
        try:
            s = pt.hitta(conn, request)
            f = tj.fil_for(conn, s["epost"], tid, fil_id) if s else None
            if not f:
                raise HTTPException(404, "Sidan finns inte, eller går inte att öppna längre.")
            try:
                data = get_store().read(f["sha256"])
            except FileNotFoundError:
                raise HTTPException(404, "Filen är borttagen.")
        finally:
            conn.close()
        png = tj.sida_som_bild(data, f["mime"], n)
        if png is None:
            raise HTTPException(404, "Sidan finns inte.")
        return Response(png, media_type="image/png", headers={**_UTAN_SPAR, "Content-Disposition": "inline"})

    @app.get("/lamna-in/mina/handling/{handling_id}")
    async def mina_egen_handling_visa(request: Request, handling_id: int):
        """Visa en egen inskickad handling som sidbilder medan ärendet pågår (PU10, beslut av användaren 2026-12-07).
        Ingen nedladdning, Cache-Control: no-store, loggas i audit_logg utan namn och adress."""
        from . import personal_uppgift
        conn = get_db()
        try:
            s = pt.hitta(conn, request)
            if not s:
                raise HTTPException(403, "Sidan är stängd. Öppna Personalingång och skriv din e-postadress.")
            h = personal_uppgift.egen_handling_visning(conn, s["epost"], handling_id)
            if not h:
                raise HTTPException(404, "Handlingen finns inte, eller går inte att öppna längre.")
            personal_uppgift.egen_handling_oppnad(conn, handling_id, h["arende_id"])
            html = render_template("tjanst_visa.html", {
                "active": None, "user": None, "porten": s, "hjalp": pt.hjalp_ctx(conn, s),
                "h": h, "tid": None, "bild_bas": f"/lamna-in/mina/handling/{handling_id}/sida", "ar_egen": True,
            })
        finally:
            conn.close()
        return Response(html, media_type="text/html", headers={**_UTAN_SPAR, **kvitto(None)})

    @app.get("/lamna-in/mina/handling/{handling_id}/sida/{fil_id}/{n}.png")
    async def mina_egen_handling_bild(request: Request, handling_id: int, fil_id: int, n: int):
        """En sida som bild för en egen inskickad handling medan ärendet pågår (PU10)."""
        from . import personal_uppgift
        from .store import get_store
        conn = get_db()
        try:
            s = pt.hitta(conn, request)
            f = personal_uppgift.egen_handling_fil(conn, s["epost"], handling_id, fil_id) if s else None
            if not f:
                raise HTTPException(404, "Sidan finns inte, eller går inte att öppna längre.")
            try:
                data = get_store().read(f["sha256"])
            except FileNotFoundError:
                raise HTTPException(404, "Filen är borttagen.")
        finally:
            conn.close()
        png = tj.sida_som_bild(data, f["mime"], n)
        if png is None:
            raise HTTPException(404, "Sidan finns inte.")
        return Response(png, media_type="image/png", headers={**_UTAN_SPAR, "Content-Disposition": "inline"})

    def _sida(user, conn, t, q="", utan_arende=False, status=200):
        """Sidan: begäran, urvalet med AI-stödets förslag (TJ15), sökningen (TJ16) och det som har lämnats ut."""
        vantar = t["status"] in tj.VANTAR
        roll = user["roll"]
        urval = tj.urval(conn, t["id"], roll=roll) if vantar else []
        traffar = tj.sok(conn, q, utan_arende=utan_arende, roll=roll) if (vantar and (q or utan_arende)) else []
        for h in traffar:
            for f in h.get("filer") or ():
                f["k"] = tj.fil_signatur(user["id"], t["id"], f["id"])
        html = render_template("tjanst.html", {
            "active": None, "user": user, "t": t, "uppdrag": tj.UPPDRAG, "status_text": tj.STATUS_TEXT,
            "personen": tj.personen(conn, t["epost"], t["arende_nr"]), "ai": tj.ai_lage(conn, t["id"]),
            "urval": urval, "valda": {u["handling_id"] for u in urval if u["vald"]}, "q": q,
            "utan_arende": utan_arende, "traffar": traffar,
            "inget_arende": bool(q and not utan_arende and tj.ARENDE_NR.fullmatch(q) and not tj.handlingar_i(conn, q, roll=roll)[0]),
            "rader": tj.rader(conn, t["id"], roll=roll), "niva_namn": tj.NIVA_NAMN, "dagar": tj.OPPEN_DAGAR})
        return Response(html, media_type="text/html", status_code=status)

    @app.get("/tjanst")
    async def tjanst_lista(request: Request):
        """Listan (TJ8): det som väntar och det som har lämnats ut, med när det öppnades."""
        user = require_role(request, *tj.ROLLER)
        conn = get_db()
        try:
            html = render_template("tjanst_lista.html", {"active": None, "user": user, "lista": tj.lista(conn, roll=user["roll"]),
                                                         "uppdrag": tj.UPPDRAG})
        finally:
            conn.close()
        return Response(html, media_type="text/html")

    @app.get("/tjanst/{tid}")
    async def tjanst_sida(request: Request, tid: int):
        """Pröva och lämna ut i ett steg (TJ4–TJ6): registratorn, rektorn eller elevhälsan."""
        user = require_role(request, *tj.ROLLER)
        conn = get_db()
        try:
            t = tj.hamta(conn, tid)
            if not t:
                raise HTTPException(404, "Begäran finns inte.")
            # Sökningen (TJ16). ?arende_nr= är samma sak som en sökning på numret. ?utan_arende=1 visar fristående
            # handlingar utan ärende (användaren 2026-11-21). Utan sökning och utan urval visas ärendet som personen
            # angav, så att det finns något att börja med.
            p = request.query_params
            q = " ".join(str(p.get("q") or p.get("arende_nr") or "").split())
            utan_arende = p.get("utan_arende") == "1"
            if not q and not utan_arende and "q" not in p and not tj.urval(conn, tid, roll=user["roll"]):
                q = t["arende_nr"] or ""
            return _sida(user, conn, t, q, utan_arende=utan_arende)
        finally:
            conn.close()

    @app.get("/tjanst/{tid}/fil/{fil_id}")
    async def tjanst_provningsfil(request: Request, tid: int, fil_id: int):
        """Den som prövar läser handlingen innan beslutet (TJ6). Bara medan begäran väntar på svar, bara filer
        som ingår i urvalet/ärendet eller en signerad träfflänk, och för EHT bara elevärenden / 23 kap. 2 § OSL."""
        from .db import logg
        from .store import get_store
        from .ui import fil_svar
        user = require_role(request, *tj.ROLLER)
        godkand_traff = tj.fil_signatur_giltig(user["id"], tid, fil_id, request.query_params.get("k", ""))
        conn = get_db()
        try:
            f = tj.fil_att_lasa(conn, tid, fil_id, roll=user["roll"], godkand_traff=godkand_traff)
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

    @app.post("/api/tjanst/{tid}/urval")
    async def tjanst_lagg_till(request: Request, tid: int):
        """Lägg till en eller flera träffar från sökningen i urvalet, ikryssade (TJ16)."""
        user = require_role(request, *tj.ROLLER)
        form = await request.form()
        try:
            ids = [int(x) for x in form.getlist("handling_id")]
        except ValueError:
            raise HTTPException(400, "Välj handlingarna i listan.", headers={"X-Fel-Falt": "handling_id"})
        conn = get_db()
        try:
            n = tj.lagg_till(conn, tid, ids, roll=user["roll"])
        except PermissionError as e:
            raise HTTPException(403, str(e))
        except LookupError as e:
            raise HTTPException(404, str(e))
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(400, e.args[0], headers={"X-Fel-Falt": e.args[1]})
        finally:
            conn.close()
        return JSONResponse({"antal": n}, headers=kvitto(
            "Klart. " + ("Handlingen ligger" if n == 1 else f"{n} handlingar ligger") + " i urvalet, ikryssade."))

    @app.post("/api/tjanst/{tid}/urval/{hid}")
    async def tjanst_markera(request: Request, tid: int, hid: int):
        """Kryssa i eller ur en handling i urvalet (TJ15). Formulärets ikryssade rutor följer med (htmx): finns
        handlingen bland dem är den ikryssad. Sparas direkt, utan omladdning och utan kvitto."""
        user = require_role(request, *tj.ROLLER)
        form = await request.form()
        vald = str(hid) in {str(x) for x in form.getlist("handling_id")}
        conn = get_db()
        try:
            tj.markera(conn, tid, hid, vald, roll=user["roll"])
        except PermissionError as e:
            raise HTTPException(403, str(e))
        except LookupError as e:
            raise HTTPException(404, str(e))
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(400, e.args[0], headers={"X-Fel-Falt": e.args[1]})
        finally:
            conn.close()
        return Response(status_code=204, headers={"X-Ingen-Omladdning": "1", **kvitto(None)})

    @app.post("/api/tjanst/{tid}/beslut")
    async def tjanst_beslut(request: Request, tid: int):
        """Beslutet: lämna ut valda handlingar, eller avslå med en förklaring (TJ4–TJ6)."""
        user = require_role(request, *tj.ROLLER)
        form = await request.form()
        try:
            ids = [int(x) for x in form.getlist("handling_id")]
        except ValueError:
            raise HTTPException(400, "Välj handlingarna i listan.", headers={"X-Fel-Falt": "handling_id"})
        conn = get_db()
        try:
            status = tj.besluta(conn, tid, user, str(form.get("atgard") or ""), ids, bool(form.get("behov")),
                                str(form.get("skal") or ""))
        except PermissionError as e:
            raise HTTPException(403, str(e))
        except LookupError as e:
            raise HTTPException(404, str(e))
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(400, e.args[0], headers={"X-Fel-Falt": e.args[1]})
        finally:
            conn.close()
        text = {"KLAR": f"Klart. Personen har fått ett mejl och kan visa handlingarna i {tj.OPPEN_DAGAR} dagar.",
                "AVSLAGEN": "Klart. Personen har fått ett mejl och kan läsa förklaringen."}[status]
        return JSONResponse({"status": status}, headers=kvitto(text, **{"HX-Redirect": f"/tjanst/{tid}"}))
