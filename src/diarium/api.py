"""Human API (/api endpoints).

FastAPI app för människor. Auth: bearer token mot anvandare.token_hash.
"""
import hmac
import json
import logging
import os
import re
import io
import sys

import httpx
from fastapi import FastAPI, Request, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, Response, JSONResponse, StreamingResponse

from .db import connect, logg, db_sokvag
from .service import (
    granska, arende_skapa, handling_koppla,
    arende_avsluta, begaran_skapa, begaran_lagg_till, begaran_ta_bort,
    begaran_kommentera, notiser_lasta,
    begaran_uppgifter,
    rattelse_godkann, BegaranLast,
    handling_hamta, stockholm_now, handling_andra
)
from .intake import ingest
from .store import get_store


def check_roles(conn):
    """Check that there are at least 2 ADMIN (or SYSADMIN, who can do the same) and 2 BESLUTSFATTARE."""
    admin_count = conn.execute(
        "SELECT COUNT(*) FROM anvandare WHERE roll IN ('SYSADMIN', 'ADMIN') AND aktiv = 1"
    ).fetchone()[0]
    besluts_count = conn.execute(
        "SELECT COUNT(*) FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1"
    ).fetchone()[0]
    if admin_count < 2:
        print(f"WARNING: Only {admin_count} active ADMIN users (need 2)")
    if besluts_count < 2:
        print(f"WARNING: Only {besluts_count} active BESLUTSFATTARE users (need 2)")


# (Startup check after get_db is defined)

# (CSRF middleware added after app is created)

class CSRFMiddleware:
    """CSRF protection for cookie-authenticated POST/PUT requests."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "")
        if method not in ("POST", "PUT", "DELETE", "PATCH"):
            await self.app(scope, receive, send)
            return

        # Check if cookie-authenticated
        headers = dict(scope.get("headers", []))
        # Inloggningen saknar CSRF-kod. En annan webbplats får ändå inte skicka formuläret: då kunde den logga in
        # besökaren på sitt eget konto (säkerhetsgranskningen pass 03). Webbläsaren anger varifrån formuläret kom.
        vag = scope.get("path", "")
        if (headers.get(b"sec-fetch-site") == b"cross-site"
                and (vag in ("/inlogg", "/glomt") or vag.startswith(("/inlogg/", "/aktivering/", "/lamna-in/oppna/")))):
            await send({"type": "http.response.start", "status": 403,
                        "headers": [[b"content-type", b"application/json"]]})
            await send({"type": "http.response.body", "body": json.dumps(
                {"detail": "Logga in från diariets egen sida."}, ensure_ascii=False).encode("utf-8")})
            return
        auth = None
        for k, v in scope.get("headers", []):
            if k == b"authorization":
                auth = v.decode("utf-8")

        # Bearer header requests are exempt
        if auth and auth.startswith("Bearer "):
            await self.app(scope, receive, send)
            return

        # Check for cookie auth. Alla Cookie-rubriker räknas (en klient kan skicka flera).
        cookie_header = "; ".join(v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"cookie") or None

        # Inloggningen kräver ingen CSRF-kod: en gammal sessionscookie får inte hindra ny inloggning.
        path = scope.get("path")
        # /hamta/ är den öppna sidan där personen hämtar sina handlingar. Den ändrar inget i en inloggad session.
        if (path == "/inlogg" or path == "/inlogg/demo" or path.startswith("/hamta/") or path == "/oppet/begar"
                or path == "/klagomal/lamna" or path == "/anmal"
                or path.startswith("/anmal/") or path == "/lamna-in" or path.startswith("/lamna-in/") or path.startswith("/komplettera/")
                or path.startswith("/samtal/")
                or path == "/glomt" or path.startswith("/aktivering/") or path.startswith("/inlogg/") or not cookie_header
                or "token=" not in cookie_header):
            # Not cookie-authenticated, let through
            await self.app(scope, receive, send)
            return

        # Cookie-authenticated: check CSRF
        # Accept X-CSRF header or csrf form field
        csrf_header = None
        body_chunks = None
        for k, v in scope.get("headers", []):
            if k == b"x-csrf":
                csrf_header = v.decode("utf-8")

        content_type = headers.get(b"content-type", b"").decode("latin-1").lower()
        if not csrf_header and content_type.startswith("application/x-www-form-urlencoded"):
            # Check form body for csrf field. Bara ett litet formulär läses in före kontrollen (säkerhetsgranskningen pass 03).
            body_chunks, storlek = [], 0
            while True:
                message = await receive()
                if message["type"] == "http.request":
                    body_chunks.append(message.get("body", b""))
                    storlek += len(body_chunks[-1])
                    if storlek > 1_000_000:
                        await send({"type": "http.response.start", "status": 413,
                                    "headers": [[b"content-type", b"application/json"]]})
                        await send({"type": "http.response.body", "body": json.dumps(
                            {"detail": "Formuläret är för stort."}, ensure_ascii=False).encode("utf-8")})
                        return
                if not message.get("more_body", False):
                    break
            body = b"".join(body_chunks)
            if b"csrf=" in body:
                import urllib.parse
                params = urllib.parse.parse_qs(body.decode("utf-8", errors="ignore"))
                if "csrf" in params:
                    csrf_header = params["csrf"][0]

        # Get csrf cookie
        csrf_cookie = None
        if cookie_header:
            for part in cookie_header.split(";"):
                part = part.strip()
                if part.startswith("csrf="):
                    csrf_cookie = part[5:]

        import hmac
        if not csrf_header or not csrf_cookie or not hmac.compare_digest(csrf_header, csrf_cookie):
            response = {
                "type": "http.response.start",
                "status": 403,
                "headers": [[b"content-type", b"application/json"]],
            }
            await send(response)
            await send({
                "type": "http.response.body",
                # Samma form som andra fel (detail), så att sidan visar texten (användaren 2026-10-23).
                "body": json.dumps({"detail": "Sidan är för gammal, eller så har du loggat in igen i en annan flik. "
                                              "Ladda om sidan och försök igen."}, ensure_ascii=False).encode("utf-8"),
            })
            return

        if body_chunks is None:
            await self.app(scope, receive, send)
            return

        # Kroppen är redan läst: spela upp den igen för appen.
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)

# Ingen öppen API-dokumentation: /docs, /redoc och /openapi.json visade alla vägar för vem som helst
# (slutgranskningen 2026-10-17). Referensen finns i docs/reference/http-api.md.
def _starta_schema():
    """Starta schematraden för säkerhetskopia."""
    if os.environ.get("DIARIUM_DEMO") == "1":
        import logging
        logging.getLogger("diarium").warning(
            "DIARIUM_DEMO=1: inloggningssidan har knappar som loggar in som vilken användare som helst utan kod. "
            "Bara för demo med påhittade uppgifter. Sätt aldrig DIARIUM_DEMO i drift.")
    from . import backup
    db_path = db_sokvag()
    store = os.environ.get("DIARIUM_STORE", "data/objects")
    backup.starta_schema_trad(db_path, store)


from contextlib import asynccontextmanager  # noqa: E402


@asynccontextmanager
async def _lifespan(_app):
    _starta_schema()
    yield


app = FastAPI(title="Autodiarium API", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_lifespan)

MAX_FIL = int(os.environ.get("DIARIUM_MAX_FIL", 50_000_000))  # byte per uppladdad fil

# Sidor får bara köra skript från servern själv. Filer från avsändare kan aldrig köra skript här.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


class SakerhetsHuvuden:
    """Säkerhetsrubriker på alla svar. CSP bara på HTML (webbläsarens PDF-visare ska fungera)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def skicka(msg):
            if msg["type"] == "http.response.start":
                h = list(msg.get("headers", []))
                namn = {k.lower() for k, _ in h}
                # X-XSS-Protection: 0 stänger av webbläsarnas gamla XSS-filter, som själv gick att missbruka (OWASP).
                extra = [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"),
                         (b"referrer-policy", b"same-origin"), (b"x-xss-protection", b"0")]
                typ = dict(h).get(b"content-type", b"")
                if typ.startswith(b"text/html"):
                    extra.append((b"content-security-policy", CSP.encode()))
                elif typ.startswith(b"application/json"):
                    extra.append((b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"))
                if not scope.get("path", "").startswith("/static/"):
                    # Handlingar, exporter och sidor ska inte ligga kvar i webbläsarens cache (delade datorer).
                    extra.append((b"cache-control", b"no-store"))
                elif b"v=" in scope.get("query_string", b"") and b"cache-control" not in namn:
                    # Versionerad statisk fil (ui.statisk: ?v=<filens version>): ändras aldrig under samma adress, så
                    # webbläsaren behöver inte fråga igen (granskningen, snabbhet 2026-10-23).
                    extra.append((b"cache-control", b"public, max-age=31536000, immutable"))
                if os.environ.get("DIARIUM_HTTPS", "") == "1":
                    extra.append((b"strict-transport-security", b"max-age=31536000"))
                msg["headers"] = h + [(k, v) for k, v in extra if k not in namn]
            await send(msg)

        await self.app(scope, receive, skicka)

# Add CSRF middleware
app.add_middleware(CSRFMiddleware)
app.add_middleware(SakerhetsHuvuden)


class DatumformatMiddleware:
    """Sätt datumformatet för varje request, baserat på användarens val eller Accept-Language."""

    def __init__(self, app):
        self.app = app
        from . import datumformat as df
        self.df = df

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # Sätt datumformatet baserat på Accept-Language
        accept = ""
        for k, v in scope.get("headers", []):
            if k == b"accept-language":
                accept = v.decode("utf-8")
                break
        # Webbläsaren vet bäst (språk, land och tidszon): app.js sparar sitt val i kakan datumformat_auto.
        kaka = ""
        for k, v in scope.get("headers", []):
            if k == b"cookie":
                for del_ in v.decode("latin-1").split(";"):
                    namn, _, varde = del_.strip().partition("=")
                    if namn == "datumformat_auto":
                        kaka = varde
        # Standard är svenskt datum. Webbläsarens förslag sparas och används bara om personen har valt Automatiskt.
        token_w = self.df.webblasar_var.set(self.df.fran_webblasaren(kaka) or self.df.upplost("AUTO", accept))
        token = self.df.datumformat_var.set(self.df.STANDARD)
        try:
            await self.app(scope, receive, send)
        finally:
            self.df.datumformat_var.reset(token)
            self.df.webblasar_var.reset(token_w)


app.add_middleware(DatumformatMiddleware)


class KlartMiddleware:
    """Lägger ett kvitto på varje lyckad ändring (se guide.KLART_API): rubriken X-Klart för sidans skript,
    och en kort kaka (klart) så att kvittot syns också när sidan laddas om eller byts. Texten är URL-kodad."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in ("POST", "PUT", "DELETE", "PATCH"):
            await self.app(scope, receive, send)
            return
        from .guide import klart_text
        text = klart_text(scope["method"], scope.get("path", ""))
        if not text:
            await self.app(scope, receive, send)
            return
        from urllib.parse import quote
        varde = quote(text)

        async def skicka(message):
            if message["type"] == "http.response.start" and 200 <= message["status"] < 400:
                # En åtgärd som kan göra olika saker (till exempel Kommentera, som också används av "Jag tar den")
                # sätter själv sitt kvitto med kvitto(). Då gäller det. Värdet "-" betyder: inget kvitto.
                headers = [(k, v) for k, v in message.get("headers", [])]
                egen = next((v for k, v in headers if k.lower() == b"x-klart"), None)
                headers = [(k, v) for k, v in headers if k.lower() != b"x-klart"]
                slutligt = egen.decode("latin-1") if egen is not None else varde
                if slutligt != "-":
                    headers.append((b"x-klart", slutligt.encode("latin-1")))
                    headers.append((b"set-cookie", f"klart={slutligt}; Path=/; Max-Age=60; SameSite=Strict".encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, skicka)


app.add_middleware(KlartMiddleware)

# GZip-komprimering av stora svar (JS, CSS, HTML). Starlette exkluderar text/event-stream (SSE) som standard (P4-11).
from starlette.middleware.gzip import GZipMiddleware  # noqa: E402
app.add_middleware(GZipMiddleware, minimum_size=1000)


def kvitto(text, **headers):
    """Svarsrubriker med ett eget kvitto (se KlartMiddleware). kvitto(None) betyder: inget kvitto."""
    from urllib.parse import quote
    return {**headers, "X-Klart": quote(text) if text else "-"}


def get_db():
    path = db_sokvag()
    os.makedirs(os.path.dirname(path), exist_ok=True)

    return connect(path)


def get_user(request):
    """Hämta användare från Bearer-header eller sessionscookie (cookie-POST skyddas av CSRFMiddleware)."""
    from .auth import anvandare
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer ") and not request.cookies.get("token"):
        raise HTTPException(401, "Du är inte inloggad.")
    conn = get_db()
    try:
        user = anvandare(conn, request)
        if not user:
            raise HTTPException(401, "Inloggningen gäller inte längre. Logga in igen.")
        # Ett konto med lösenord är inte använbart förrän båda e-postadresserna är bekräftade (spec 2 och 8).
        # Systemadmin i "visa som" måste alltid kunna avsluta visningen även om mål-kontot inte är aktiverat än.
        if not user.get("visa_som_av"):
            rad = conn.execute("SELECT losen_hash, aktiverad_at FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
            if rad and rad["losen_hash"] and not rad["aktiverad_at"]:
                raise HTTPException(403, "Kontot är inte klart. Bekräfta e-postadresserna först: /epost-verifiera")
        return user
    finally:
        conn.close()


async def las_data(request):
    """JSON från API-klienter, formulärfält från webbsidan."""
    if request.headers.get("content-type", "").startswith("application/json"):
        return await request.json()
    return dict(await request.form())


@app.post("/api/installningar/inlamningsmappar")
async def inlamningsmapp_lagg_till(request: Request):
    """Lägg till en inlämningsmapp som diarium-watch hämtar filer ur (användaren 2026-10-10, 2026-10-19)."""
    from .kallor import mapp_lagg_till
    user = require_sysadmin(request)  # en mapp på servern: systemadminens sak
    form = await request.form()
    conn = get_db()
    try:
        mapp_lagg_till(conn, str(form.get("sokvag", "")), user, beskrivning=str(form.get("beskrivning", "")),
                       tid=str(form.get("tid", "")), behall=form.get("behall") == "1", typ=form.get("typ") or None)
    except ValueError as e:
        falt = ("mapp-beskrivning" if "Beskriv" in str(e) else "mapp-tid" if "tt:mm" in str(e) else "mapp-sokvag")
        raise HTTPException(400, str(e), headers={"X-Fel-Falt": falt})
    finally:
        conn.close()
    return Response(status_code=201, headers={"HX-Redirect": "/installningar#inlamningsmappar"})  # tillbaka till vyn


@app.post("/api/installningar/inlamningsmappar/andra")
async def inlamningsmapp_andra(request: Request):
    """Ändra en inlämningsmapp: aktiv eller pausad, tid, behåll filerna och beskrivning. Sparas direkt."""
    from .kallor import mapp_andra
    user = require_sysadmin(request)
    form = await request.form()
    nya = {"aktiv": form.get("aktiv") == "1", "behall": form.get("behall") == "1"}
    for k in ("beskrivning", "tid"):
        if k in form:
            nya[k] = str(form.get(k))
    conn = get_db()
    try:
        m = mapp_andra(conn, str(form.get("sokvag", "")), user, **nya)
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _Zi
    return Response(content=f"Sparat kl. {_dt.now(_Zi('Europe/Stockholm')).strftime('%H.%M')}. "
                    + ("Mappen är aktiv." if m["aktiv"] else "Mappen är pausad."), media_type="text/html")


@app.get("/api/installningar/inlamningsmappar/bladdra")
async def inlamningsmapp_bladdra(request: Request):
    """Mapparna på servern, för dialogen Välj mapp."""
    from .kallor import bladdra
    require_sysadmin(request)
    try:
        return JSONResponse(bladdra(request.query_params.get("sokvag", "")))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/installningar/inlamningsmappar/ny-mapp")
async def inlamningsmapp_ny_mapp(request: Request):
    """Skapa en ny mapp på servern i dialogen Välj mapp."""
    from .kallor import skapa_mapp
    require_sysadmin(request)
    form = await request.form()
    try:
        return JSONResponse({"sokvag": skapa_mapp(str(form.get("foralder", "")), str(form.get("namn", "")))})
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/installningar/inlamningsmappar/ta-bort")
async def inlamningsmapp_ta_bort(request: Request):
    """Ta bort en inlämningsmapp ur listan. Filerna i mappen rörs inte."""
    from .kallor import mapp_ta_bort
    user = require_sysadmin(request)
    form = await request.form()
    conn = get_db()
    try:
        mapp_ta_bort(conn, str(form.get("sokvag", "")), user)
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()
    return Response(status_code=204, headers={"HX-Refresh": "true"})  # samma sida: HX-Redirect med bara #ankare laddar inte om


@app.get("/api/installningar/huvudman/hamta")
async def installningar_huvudman_hamta(request: Request):
    """Hämta förslag till huvudmannens uppgifter från Skolverkets register och skolans webbplats (användaren
    2026-10-23). Inget sparas: fragmentet visar förslagen, och knappen fyller i formuläret (som sparar sig självt)."""
    from .huvudman_hamta import hamta
    from .ui import UPPGIFTER, render_template
    require_role(request, "ADMIN")
    form = request.query_params  # en GET: inget ändras, och sidan laddas inte om (app.js)
    text = str(form.get("orgnr", ""))[:40]
    skolenhet = str(form.get("skolenhet", ""))
    skolenhet = skolenhet if re.fullmatch(r"\d{8}", skolenhet) else None
    conn = get_db()
    try:
        nu = {r[0]: r[1] for r in conn.execute("SELECT nyckel, varde FROM installning WHERE nyckel LIKE 'huvudman_%'")}
        from .huvudman_hamta import brave_nyckel
        nyckel = brave_nyckel(conn)
    finally:
        conn.close()
    svar = await hamta(text, skolenhet, nyckel)
    etikett = {n: e for n, _, e in UPPGIFTER}
    # Har huvudmannen skolor väljer man skola först, och tabellen kommer sedan (användaren 2026-10-24: att välja
    # skola efter att ha bockat ur ritade om tabellen, och allt var ibockat igen).
    valj_skola = bool(svar.get("skolor")) and not svar.get("skolenhet") and form.get("hela") != "1"
    rader = [] if valj_skola else [
        {"nyckel": k, "etikett": etikett[k], "varde": v, "kalla": kalla, "nu": nu.get(k) or ""}
        for k, (v, kalla) in svar["forslag"].items() if k in etikett and v]
    html = render_template("_huvudman_forslag.html", {"svar": svar, "rader": rader, "orgnr": text})
    return Response(html, media_type="text/html")  # också ett fel visas i fragmentet, vid sökrutan


@app.post("/api/installningar/ai-namn")
async def installningar_ai_namn(request: Request):
    """AI-assistentens namn (E6, docs/plan/2026-11-19_en_sida_samtal_notiser.md). Bara systemadministratören. Tomt:
    AI-assistenten. Namnet visas alltid med "(AI)" efter."""
    from . import assistent
    user = require_sysadmin(request)
    form = await request.form()
    val = " ".join(str(form.get("ai_namn", "")).split())
    fel = assistent.giltigt(val)
    if fel:
        raise HTTPException(400, fel, headers={"X-Fel-Falt": "ai_namn"})
    conn = get_db()
    try:
        with conn:
            fore = assistent.namn(conn)
            if fore != val:
                if val:
                    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (assistent.NYCKEL, val))
                else:
                    conn.execute("DELETE FROM installning WHERE nyckel = ?", (assistent.NYCKEL,))
                logg(conn, "ANVANDARE", "UPDATE" if val else "DELETE", "installning", assistent.NYCKEL,
                     aktor_id=str(user["id"]), fore=fore or None, efter=val or None)
            visas = assistent.visning(conn)
    finally:
        conn.close()
    assistent.glom()
    return Response(f"Sparat. AI-assistenten heter nu {visas}.", media_type="text/plain")


@app.post("/api/installningar/uppgifter")
async def installningar_uppgifter_post(request: Request):
    """Spara huvudmannens uppgifter (endast ADMIN)."""
    user = require_role(request, "ADMIN")
    body = dict(await request.form())
    conn = get_db()
    try:
        with conn:
            from .ui import UPPGIFTER
            mal_andrat = False
            for key in [n for n, _, _ in UPPGIFTER] + ["avgift_kopia_kr_per_sida", "avgift_fri_sidor", "avgift_grund_kr", "swish_nummer",
                                                       "betalsatt_avgift",
                                                       "mal_utan_sekretess_dagar", "mal_med_sekretess_dagar", "kammarratt",
                                                       "ai_arbetstid_fran", "ai_arbetstid_till", "sekretess_tid", "portal",
                                                       "auto_godkann"]:
                if key not in body:
                    continue
                if key == "auto_godkann":
                    # AI-stödets förslag godkänns automatiskt (användaren 2026-10-22). Av som standard. En människa
                    # kontrollerar ändå allt innan det lämnas ut eller syns i det öppna diariet.
                    val = str(body[key])
                    if val not in ("av", "pa"):
                        raise HTTPException(400, "Välj av eller på.", headers={"X-Fel-Falt": key})
                    fore = conn.execute("SELECT varde FROM installning WHERE nyckel = 'auto_godkann'").fetchone()
                    if (fore["varde"] if fore else "av") == val:
                        continue
                    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('auto_godkann', ?)", (val,))
                    logg(conn, "ANVANDARE", "UPDATE", "installning", "auto_godkann", aktor_id=str(user["id"]),
                         fore=fore["varde"] if fore else "av", efter=val)
                    continue
                if key == "portal":
                    # Det öppna diariet för allmänheten, utan inloggning (användaren 2026-10-10). Av som standard.
                    val = str(body[key])
                    if val not in ("av", "pa"):
                        raise HTTPException(400, "Välj av eller på.", headers={"X-Fel-Falt": key})
                    fore = conn.execute("SELECT varde FROM installning WHERE nyckel = 'portal'").fetchone()
                    if (fore["varde"] if fore else "av") == val:
                        continue
                    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', ?)", (val,))
                    logg(conn, "ANVANDARE", "UPDATE", "installning", "portal", aktor_id=str(user["id"]),
                         fore=fore["varde"] if fore else "av", efter=val)
                    continue
                if key == "sekretess_tid":
                    # När AI-stödet prövar sekretessen i nya handlingar: direkt vid intaget (standard) eller bara under
                    # arbetstiden, till exempel natten (användaren 2026-10-09).
                    val = str(body[key])
                    if val not in ("direkt", "arbetstid"):
                        raise HTTPException(400, "Välj direkt eller under arbetstiden.", headers={"X-Fel-Falt": key})
                    fore = conn.execute("SELECT varde FROM installning WHERE nyckel = 'sekretess_tid'").fetchone()
                    if (fore["varde"] if fore else "direkt") == val:
                        continue
                    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('sekretess_tid', ?)", (val,))
                    logg(conn, "ANVANDARE", "UPDATE", "installning", "sekretess_tid", aktor_id=str(user["id"]),
                         fore=fore["varde"] if fore else "direkt", efter=val)
                    continue
                if key == "kammarratt":
                    # Kammarrätten för överklaganden: tomt = standardvärdet (Kammarrätten i Stockholm).
                    from .service import KAMMARRATTER
                    val = " ".join(str(body[key]).split())
                    if val and val not in KAMMARRATTER:
                        raise HTTPException(400, "Välj en av Sveriges fyra kammarrätter.",
                                            headers={"X-Fel-Falt": "kammarratt"})
                    fore = conn.execute("SELECT varde FROM installning WHERE nyckel = 'kammarratt'").fetchone()
                    if (fore["varde"] if fore else "") == val:
                        continue
                    if val:
                        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('kammarratt', ?)", (val,))
                    else:
                        conn.execute("DELETE FROM installning WHERE nyckel = 'kammarratt'")
                    logg(conn, "ANVANDARE", "UPDATE" if val else "DELETE", "installning", "kammarratt", aktor_id=str(user["id"]),
                         fore=fore["varde"] if fore else None, efter=val or None)
                    continue
                if key.startswith("mal_"):
                    # Skolans tidsmål i arbetsdagar: 0 = samma arbetsdag. Tomt = standardvärdet.
                    val = str(body[key]).strip()
                    if val and not (re.fullmatch(r"[0-9]{1,2}", val) and int(val) <= 30):
                        raise HTTPException(400, "Skriv ett antal arbetsdagar mellan 0 och 30. 0 betyder samma arbetsdag.",
                                            headers={"X-Fel-Falt": key})
                    fore = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (key,)).fetchone()
                    val = str(int(val)) if val else None
                    if (fore["varde"] if fore else None) == val:
                        continue
                    if val is None:
                        conn.execute("DELETE FROM installning WHERE nyckel = ?", (key,))
                    else:
                        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (key, val))
                    logg(conn, "ANVANDARE", "UPDATE" if val else "DELETE", "installning", key, aktor_id=str(user["id"]),
                         fore=fore["varde"] if fore else None, efter=val)
                    mal_andrat = True
                    continue
                if key.startswith("ai_arbetstid"):
                    # AI-stödets arbetstid: HH:MM, svensk tid. Fran > till = går över midnatt. Fran == till = dygnet runt.
                    val = str(body[key]).strip()
                    if val and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", val):
                        raise HTTPException(400, "Skriv tiden som timme och minut, till exempel 22:00.",
                                            headers={"X-Fel-Falt": key})
                    fore = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (key,)).fetchone()
                    if (fore["varde"] if fore else None) == val:
                        continue
                    if val:
                        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (key, val))
                    else:
                        conn.execute("DELETE FROM installning WHERE nyckel = ?", (key,))
                    logg(conn, "ANVANDARE", "UPDATE" if val else "DELETE", "installning", key, aktor_id=str(user["id"]),
                         fore=fore["varde"] if fore else None, efter=val or None)
                    continue
                if key == "swish_nummer" and not re.fullmatch(r"[0-9 \-]{0,20}", str(body[key]).strip()):
                    raise HTTPException(400, "Swishnumret får bara ha siffror, till exempel 123 456 78 90.",
                                        headers={"X-Fel-Falt": "swish_nummer"})
                if key == "betalsatt_avgift":
                    val = " ".join(str(body[key]).split())[:200]
                    fore = conn.execute("SELECT varde FROM installning WHERE nyckel = 'betalsatt_avgift'").fetchone()
                    if (fore["varde"] if fore else "") == val:
                        continue
                    if val:
                        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('betalsatt_avgift', ?)", (val,))
                    else:
                        conn.execute("DELETE FROM installning WHERE nyckel = 'betalsatt_avgift'")
                    logg(conn, "ANVANDARE", "UPDATE" if val else "DELETE", "installning", "betalsatt_avgift",
                         aktor_id=str(user["id"]), fore=fore["varde"] if fore else None, efter=val or None)
                    continue
                if key in ("huvudman_dso_epost", "huvudman_epost"):
                    val = str(body[key]).strip()
                    if val and (" " in val or val.count("@") != 1 or "." not in val.split("@")[1]):
                        raise HTTPException(400, "E-postadressen ser inte rätt ut.", headers={"X-Fel-Falt": key})
                val = str(body[key]).strip().replace(",", ".") if key.startswith("avgift") else str(body[key]).strip()
                if key.startswith("avgift") and val:
                    try:
                        if (int(val) if key == "avgift_fri_sidor" else float(val)) < 0:
                            raise ValueError
                    except ValueError:
                        # Felet visas vid fältet (nattestet 2026-10-03).
                        raise HTTPException(400, "Antal fria sidor ska vara ett heltal, till exempel 5."
                                            if key == "avgift_fri_sidor" else
                                            "Avgiften ska vara ett tal, till exempel 2 eller 2.50.",
                                            headers={"X-Fel-Falt": key})
                fore = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (key,)).fetchone()
                if key.startswith("avgift") and not val:
                    if fore:
                        conn.execute("DELETE FROM installning WHERE nyckel = ?", (key,))
                        logg(conn, "ANVANDARE", "DELETE", "installning", key, aktor_id=str(user["id"]),
                             fore=fore["varde"], efter=None)
                    continue
                fore = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (key,)).fetchone()
                if fore and fore["varde"] == val:
                    continue
                conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (key, val))
                logg(conn, "ANVANDARE", "UPDATE", "installning", key, aktor_id=str(user["id"]),
                     fore=fore["varde"] if fore else None, efter=val)
            if mal_andrat:
                from .service import tidsmal_uppdatera_alla_oppna
                tidsmal_uppdatera_alla_oppna(conn, ("ANVANDARE", str(user["id"])))
        if "huvudman_namn" in body:
            from . import varumarke
            varumarke.glom()
        is_htmx = request.headers.get("hx-request") == "true"
        if is_htmx:
            from datetime import datetime
            from fastapi.responses import HTMLResponse
            tid = datetime.now().strftime("%H.%M")
            return HTMLResponse(f"Sparat kl. {tid}.", status_code=200)
        return Response(status_code=204, headers={"HX-Redirect": "/installningar"})
    finally:
        conn.close()


EPOST_NYCKLAR = ("smtp_host", "smtp_port", "smtp_user", "smtp_pass", "smtp_from", "publik_url",
                 "imap_pa", "imap_host", "epost_karantan_pa")


def _epost_fel(nyckel, val):
    """Ett fält i e-postformuläret. Returnerar felet, eller None när värdet går att spara."""
    if nyckel == "smtp_port" and val and not (val.isdigit() and 1 <= int(val) <= 65535):
        return "Porten ska vara ett nummer mellan 1 och 65535, till exempel 587.", nyckel
    if nyckel == "publik_url" and val:
        from . import konto
        try:
            konto.lank_url("x", val)  # samma regel som i mejlen: bara https utåt
        except ValueError:
            return ("Adressen ska börja på https://. Bara den egna datorn får vara http.", nyckel)
    return None


@app.post("/api/installningar/epost")
async def installningar_epost_post(request: Request):
    """Spara e-postinställningarna (användaren 2026-10-14). Ett miljövariabel på servern vinner alltid.
    Tomt lösenordsfält betyder att det sparade behålls – det visas aldrig igen."""
    user = require_role(request, "ADMIN", "SYSADMIN")
    _inte_i_demon()
    body = dict(await request.form())
    for nyckel in EPOST_NYCKLAR:  # validera alla först: ett feligt fält sparar ingenting
        if nyckel not in body:
            continue
        fel = _epost_fel(nyckel, str(body[nyckel]).strip())
        if fel:
            raise HTTPException(400, fel[0], headers={"X-Fel-Falt": fel[1]})
    conn = get_db()
    try:
        with conn:
            for nyckel in EPOST_NYCKLAR:
                if nyckel not in body:
                    continue
                val = str(body[nyckel]).strip()
                if nyckel == "smtp_pass":
                    val = val.replace(" ", "")  # Google visar applösenordet i grupper med mellanslag
                if nyckel == "smtp_pass" and not val and not body.get("smtp_pass_ta_bort"):
                    continue  # tomt = behåll det som redan står
                fore = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()
                if (fore["varde"] if fore else "") == val:
                    continue
                if nyckel == "imap_pa" and val == "1":
                    # Påslaget nu: bara mejl som kommer härefter läses in, inte det som kom medan det var av.
                    conn.execute("DELETE FROM installning WHERE nyckel = 'imap_senaste_uid'")
                if val:
                    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (nyckel, val))
                elif fore:
                    conn.execute("DELETE FROM installning WHERE nyckel = ?", (nyckel,))
                else:
                    continue
                # Lösenordet skrivs aldrig i loggen, bara att det ändrades. De andra nycklarna är inga hemligheter.
                hemligt = nyckel == "smtp_pass"
                logg(conn, "ANVANDARE", "UPDATE" if val else "DELETE", "installning", nyckel, aktor_id=str(user["id"]),
                     fore=None if hemligt else (fore["varde"] if fore else None),
                     efter="satt" if hemligt and val else (None if hemligt else (val or None)))
    finally:
        conn.close()
    if request.headers.get("hx-request") == "true":
        from datetime import datetime
        from fastapi.responses import HTMLResponse
        return HTMLResponse(f"Sparat kl. {datetime.now().strftime('%H.%M')}.")
    return Response(status_code=204, headers={"HX-Redirect": "/installningar#epost"})


@app.post("/api/installningar/epost/prov")
async def installningar_epost_prov_post(request: Request):
    """Prova e-postinställningarna: skicka ett mejl till den inloggades egen adress (användaren 2026-10-14)."""
    from . import epost
    user = require_role(request, "ADMIN", "SYSADMIN")
    _inte_i_demon()
    if not epost.installd():
        raise HTTPException(409, "Ingen e-postserver inställd. Fyll i E-postserver ovan och klicka Bekräfta ändringarna först.")
    conn = get_db()
    try:
        rad = conn.execute("SELECT epost FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
    finally:
        conn.close()
    form = await request.form()
    till = str(form.get("till") or "").strip() or str((rad["epost"] if rad else "") or "")
    if "@" not in till:
        raise HTTPException(400, "Skriv adressen som provmejlet ska till.", headers={"X-Fel-Falt": "prov_till"})
    text = "Det här är ett provmejl från Autodiarium. E-postinställningarna fungerar."
    import asyncio
    try:
        # I en egen tråd med tidsgräns: en server som inte svarar får inte låsa hela webbservern (2026-10-15).
        await asyncio.wait_for(asyncio.to_thread(epost.skicka, till, "Provmejl från Autodiarium", text, avsandare="Provmejl"), 20)
    except asyncio.TimeoutError:
        raise HTTPException(504, f"E-postservern {epost.varde('host')} svarade inte inom 20 sekunder. "
                                 "Kontrollera servernamnet – för Gmail är det smtp.gmail.com.")
    except OSError as e:
        raise HTTPException(502, f"E-postservern svarade: {e}")  # aldrig lösenordet
    from fastapi.responses import HTMLResponse
    from html import escape
    return HTMLResponse(f'<p class="notis klar" role="status">Provmejlet är skickat till {escape(till)}. '
                        'Titta i inkorgen – och i skräpposten om det inte syns.</p>')


@app.post("/api/epost-filter/karantan/slang-alla")
async def epost_karantan_slang_alla(request: Request):
    """Släng alla väntande bortsorterade mejl utan diarienummer (EF3, beslut av användaren 2026-12-16)."""
    user = require_role(request, "ADMIN", "SYSADMIN")
    from . import epost_filter
    conn = get_db()
    try:
        antal = epost_filter.slang_alla_karantan(conn, get_store(), aktor_id=user["id"])
    finally:
        conn.close()
    msg = (f"Klart. {antal} {'bortsorterat mejl slängdes' if antal == 1 else 'bortsorterade mejl slängdes'}."
           if antal else "Det fanns inga bortsorterade mejl kvar.")
    return Response(status_code=204, headers=kvitto(msg, **{"HX-Refresh": "true"}))


@app.post("/api/epost-filter/karantan/{id}/slang")
async def epost_karantan_slang(request: Request, id: int):
    """Släng ett bortsorterat mejl utan diarienummer (EF3, beslut av användaren 2026-12-16)."""
    user = require_role(request, "ADMIN", "SYSADMIN")
    from . import epost_filter
    conn = get_db()
    try:
        epost_filter.slang_karantan(conn, get_store(), id, aktor_id=user["id"], ignorera_avsandare=False)
    except LookupError:
        raise HTTPException(404, "Mejlet finns inte längre i listan.")
    finally:
        conn.close()
    return Response(status_code=204, headers=kvitto("Klart. Mejlet är slängt utan diarienummer.", **{"HX-Refresh": "true"}))


@app.post("/api/epost-filter/karantan/{id}/slang-ignorera")
async def epost_karantan_slang_ignorera(request: Request, id: int):
    """Släng ett bortsorterat mejl och ignorera avsändaren framöver (EF1/EF3, beslut av användaren 2026-12-16)."""
    user = require_role(request, "ADMIN", "SYSADMIN")
    from . import epost_filter
    conn = get_db()
    try:
        res = epost_filter.slang_karantan(conn, get_store(), id, aktor_id=user["id"], ignorera_avsandare=True)
    except LookupError:
        raise HTTPException(404, "Mejlet finns inte längre i listan.")
    finally:
        conn.close()
    msg = ("Klart. Mejlet är slängt och avsändaren ignoreras automatiskt framöver."
           if res["ignorerad"] else "Klart. Mejlet är slängt.")
    return Response(status_code=204, headers=kvitto(msg, **{"HX-Refresh": "true"}))


@app.post("/api/epost-filter/karantan/{id}/ta-in")
async def epost_karantan_ta_in(request: Request, id: int):
    """Ta in ett bortsorterat mejl i diariet som en vanlig handling (EF3, beslut av användaren 2026-12-16)."""
    user = require_role(request, "ADMIN", "SYSADMIN")
    from . import epost_filter
    conn = get_db()
    try:
        hid = epost_filter.ta_in_karantan(conn, get_store(), id, aktor_id=user["id"])
    except LookupError:
        raise HTTPException(404, "Mejlet finns inte längre i listan.")
    finally:
        conn.close()
    return Response(status_code=204, headers=kvitto(
        "Klart. Mejlet är registrerat i diariet och ligger nu under Att granska.",
        **{"HX-Refresh": "true", "X-Handling-Id": str(hid)},
    ))


@app.post("/api/epost-filter/regler")
async def epost_filter_regel_lagg_till(request: Request):
    """Lägg till en ignoreringsregel för inkommande e-post (EF1, beslut av användaren 2026-12-16)."""
    user = require_role(request, "ADMIN", "SYSADMIN")
    from . import epost_filter
    form = await request.form()
    typ = str(form.get("typ") or "").strip()
    varde = str(form.get("varde") or "").strip()
    notering = str(form.get("notering") or "").strip()
    conn = get_db()
    try:
        epost_filter.lagg_till_regel(conn, typ, varde, notering=notering, aktor_id=user["id"])
    except ValueError as e:
        falt = "epost-regel-typ" if typ not in epost_filter.REGEL_TYPER else "epost-regel-varde"
        raise HTTPException(400, str(e), headers={"X-Fel-Falt": falt})
    finally:
        conn.close()
    return Response(status_code=204, headers=kvitto("Klart. Ignoreringsregeln är sparad.", **{"HX-Refresh": "true"}))


@app.post("/api/epost-filter/regler/ta-bort")
async def epost_filter_regel_ta_bort(request: Request):
    """Ta bort en ignoreringsregel för inkommande e-post (EF1, beslut av användaren 2026-12-16)."""
    user = require_role(request, "ADMIN", "SYSADMIN")
    from . import epost_filter
    form = await request.form()
    typ = str(form.get("typ") or "").strip()
    varde = str(form.get("varde") or "").strip()
    conn = get_db()
    try:
        borttagen = epost_filter.ta_bort_regel(conn, typ, varde, aktor_id=user["id"])
    finally:
        conn.close()
    if not borttagen:
        raise HTTPException(404, "Regeln hittades inte.")
    return Response(status_code=204, headers=kvitto("Klart. Ignoreringsregeln är borttagen.", **{"HX-Refresh": "true"}))


SKOLREGISTER_NYCKLAR = ("google_admin", "google_elev_ou", "google_personal_ou", "google_mentor_prefix",
                         "eht_huvudman_epost", "eht_anmal_doman", "lamna_in", "eht_anmalan")


def _skolregister_fel(nyckel, val):
    """Ett fält i skolregisterformuläret. Returnerar felet, eller None när värdet går att spara."""
    if nyckel in ("google_admin", "eht_huvudman_epost") and val:
        if val.count("@") != 1 or "." not in val.split("@")[1] or " " in val:
            return "E-postadressen ser inte rätt ut.", nyckel
    # Anmälan bara från adresser på skolans domän (användaren 2026-11-01), till exempel skolan.se.
    if nyckel == "eht_anmal_doman" and val and not re.fullmatch(r"@?[a-z0-9-]+(\.[a-z0-9-]+)+", val.lower()):
        return "Skriv bara domänen, till exempel skolan.se.", nyckel
    if nyckel in ("lamna_in", "eht_anmalan") and val not in ("pa", "av"):
        return "Välj öppen eller stängd.", nyckel
    if nyckel in ("google_elev_ou", "google_personal_ou") and val and not val.startswith("/"):
        return "Organisationenheten börjar med ett snedstreck, till exempel /Elever.", nyckel
    return None


def _spara_skolregister(conn, nyckel, val, user):
    """Spara en inställning i skolregistret och logga ändringen.

    Hemliga värden (nyckeln) skrivs aldrig i loggen: db.logg skriver bara "satt" för dem.
    """
    fore = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()
    fore_varde = fore["varde"] if fore else None
    if (fore_varde or "") == val:
        return  # inget nytt att spara
    if val:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (nyckel, val))
    elif fore:
        conn.execute("DELETE FROM installning WHERE nyckel = ?", (nyckel,))
    else:
        return
    logg(conn, "ANVANDARE", "UPDATE" if val else "DELETE", "installning", nyckel, aktor_id=str(user["id"]),
         fore=fore_varde, efter=val or None)


@app.post("/api/installningar/skolregister")
async def installningar_skolregister_post(request: Request):
    """Spara skolregistrets inställningar (ADMIN, SYSADMIN).

    Nyckeln visas aldrig igen och skrivs aldrig i loggen. Tomt nyckelfält betyder att den sparade behålls.
    """
    user = require_role(request, "ADMIN", "SYSADMIN")
    _inte_i_demon()
    from . import skolregister
    body = dict(await request.form())
    # Validera allt först: ett feligt fält sparar ingenting.
    for nyckel in SKOLREGISTER_NYCKLAR:
        if nyckel not in body:
            continue
        fel = _skolregister_fel(nyckel, str(body[nyckel]).strip())
        if fel:
            raise HTTPException(400, fel[0], headers={"X-Fel-Falt": fel[1]})
    nyckel_text = str(body.get("google_nyckel") or "").strip()
    if nyckel_text:
        try:
            skolregister.las_nyckel(nyckel_text)  # kontrollera att det är en nyckel för ett tjänstekonto
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "google_nyckel"})
    conn = get_db()
    try:
        with conn:
            for nyckel in SKOLREGISTER_NYCKLAR:
                if nyckel not in body:
                    continue
                _spara_skolregister(conn, nyckel, str(body[nyckel]).strip(), user)
            if nyckel_text:
                _spara_skolregister(conn, "google_nyckel", nyckel_text, user)
            elif body.get("google_nyckel_ta_bort"):
                _spara_skolregister(conn, "google_nyckel", "", user)
    finally:
        conn.close()
    if request.headers.get("hx-request") == "true":
        from datetime import datetime
        from fastapi.responses import HTMLResponse
        return HTMLResponse(f"Sparat kl. {datetime.now().strftime('%H.%M')}.")
    return Response(status_code=204, headers={"HX-Redirect": "/installningar#skolregister"})


@app.post("/api/installningar/skolregister/hamta")
async def installningar_skolregister_hamta_post(request: Request):
    """Hämta skolregistret från Google Workspace nu (ADMIN, SYSADMIN).

    Hämtningen sker i en egen tråd med en egen databasanslutning, så att en långsam server inte låser webben.
    """
    require_role(request, "ADMIN", "SYSADMIN")
    _inte_i_demon()
    import asyncio
    from . import skolregister

    def _synka():
        from .db import connect, db_sokvag
        conn = connect(db_sokvag())
        try:
            return skolregister.synka(conn)
        finally:
            conn.close()

    try:
        antal = await asyncio.wait_for(asyncio.to_thread(_synka), 120)
    except asyncio.TimeoutError:
        raise HTTPException(504, "Google svarade inte inom två minuter. Prova igen om en stund.")
    except ValueError as e:
        raise HTTPException(409, str(e))  # inställningarna saknas (t.ex. ingen nyckel)
    except skolregister.RegisterFel as e:
        raise HTTPException(502, str(e))
    from fastapi.responses import HTMLResponse
    antal = antal or {}
    return HTMLResponse(f'<p class="notis klar" role="status">Hämtat: {antal.get("elever", 0)} elever, '
                        f'{antal.get("personal", 0)} i personalen och {antal.get("mentorspar", 0)} '
                        'mentorskopplingar.</p>')


MAX_INFOMENTOR = 5 * 1024 * 1024  # byte per importerad InfoMentor-fil


@app.post("/api/installningar/infomentor")
async def installningar_infomentor_post(request: Request):
    """Importera vårdnadshavare från InfoMentor (ADMIN, SYSADMIN).

    Skolan exporterar klasslistan med vårdnadshavare (CSV eller Excel) och laddar upp den här.
    Eleverna matchas mot skolregistret: först e-posten, annars namnet och klassen. En rad som
    inte passar någon elev hoppas över och skrivs ut i kvittot (med radnummer, aldrig med namn).
    """
    user = require_role(request, "ADMIN", "SYSADMIN")
    from . import infomentor
    form = await request.form()
    fil = form.get("fil")
    if fil is None or not hasattr(fil, "filename"):
        raise HTTPException(400, "Välj en fil med vårdnadshavare (CSV eller Excel).", headers={"X-Fel-Falt": "fil"})
    data = await fil.read(MAX_INFOMENTOR + 1)
    if len(data) > MAX_INFOMENTOR:
        raise HTTPException(413, "Filen är för stor. Största tillåtna storlek är 5 MB.")
    try:
        rader = infomentor.las_fil(data, getattr(fil, "filename", "") or "")
    except ValueError as e:
        raise HTTPException(400, str(e), headers={"X-Fel-Falt": "fil"})
    conn = get_db()
    try:
        antal = infomentor.importera(conn, rader, aktor=("ANVANDARE", str(user["id"])))
    except ValueError as e:
        raise HTTPException(400, str(e), headers={"X-Fel-Falt": "fil"})
    finally:
        conn.close()
    problem = antal.get("rader") or []
    hoppat = ""
    if problem:
        hoppat = (" Raderna " + ", ".join(str(r) for r in problem) + " hoppades över "
                  "(okänd elev, eller flera elever har samma namn).")
    from fastapi.responses import HTMLResponse
    return HTMLResponse(f'<p class="notis klar" role="status">Importerat: '
                        f'{antal.get("vardnadshavare", 0)} vårdnadshavare och '
                        f'{antal.get("kopplingar", 0)} kopplingar till '
                        f'{antal.get("elever", 0)} elever.{hoppat}</p>')


@app.post("/api/installningar/skolregister/importera")
async def installningar_skolregister_importera_post(request: Request):
    """Importera barn, elever, personal, vårdnadshavare och mentorer från CSV eller Excel (ADMIN, SYSADMIN).

    Additivt som standard så att flera listor (t.ex. förskola + F–3) kan laddas upp efter varandra.
    Rör aldrig rader från Google Workspace eller manuellt tillagda personer.
    """
    user = require_role(request, "ADMIN", "SYSADMIN")
    from fastapi.responses import HTMLResponse, RedirectResponse
    from . import skolregister_import as SI
    from .ui import render_template
    form = await request.form()
    fil = form.get("fil")
    if fil is None or not hasattr(fil, "filename"):
        raise HTTPException(400, "Välj en CSV- eller Excel-fil att importera.", headers={"X-Fel-Falt": "fil"})
    data = await fil.read(SI.MAX_FIL + 1)
    if len(data) > SI.MAX_FIL:
        raise HTTPException(413, "Filen är för stor. Största tillåtna storlek är 5 MB.")
    try:
        rader = SI.las_fil(data, getattr(fil, "filename", "") or "")
    except ValueError as e:
        raise HTTPException(400, str(e), headers={"X-Fel-Falt": "fil"})
    ersatt = str(form.get("ersatt_import") or "").strip() in ("1", "true", "on")
    conn = get_db()
    try:
        antal = SI.importera_skolregister(conn, rader, ersatt_import=ersatt, aktor=("ANVANDARE", str(user["id"])),
                                          svar={k: v for k, v in form.items() if k.startswith("elev_")})
    except SI.BehoverSvar as e:
        # Filen ligger kvar i formuläret: svaren och filen skickas tillsammans. Inget sparas på servern.
        if request.headers.get("hx-request") != "true":
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "fil"})
        return HTMLResponse(render_template("_import_fragor.html", {"fragor": e.fragor}),
                            headers=kvitto(None, **{"X-Ingen-Omladdning": "1"}))
    except ValueError as e:
        raise HTTPException(400, str(e), headers={"X-Fel-Falt": "fil"})
    finally:
        conn.close()
    if request.headers.get("hx-request") == "true":
        delar = [f'{antal["elever"]} barn/elever', f'{antal["personal"]} i personalen']
        if antal["vardnadshavare"]:
            delar.append(f'{antal["vardnadshavare"]} vårdnadshavare')
        if antal["mentorspar"]:
            delar.append(f'{antal["mentorspar"]} mentorskopplingar')
        if antal["inaktiverade"]:
            delar.append(f'{antal["inaktiverade"]} inaktiverade')
        return HTMLResponse(f'<p class="notis klar" role="status">Importerat: {", ".join(delar)}.</p>')
    if "text/html" in (request.headers.get("accept") or "").lower():
        return RedirectResponse("/installningar#skolregister", status_code=303)
    return JSONResponse(antal)


@app.post("/api/installningar/skolregister/klasslistor")
async def installningar_klasslistor_post(request: Request):
    """Spara läsårets klasslistor som en handling i diariet (klasslistor.py). Bara registratorn."""
    user = require_role(request, "ADMIN")
    from . import klasslistor
    conn = get_db()
    try:
        ids = klasslistor.spara(conn, get_store(), user)
    except ValueError as e:
        raise HTTPException(409, str(e))
    finally:
        conn.close()
    return {"handlingar": ids}


@app.post("/api/installningar/skolregister/person")
async def installningar_skolregister_person_post(request: Request):
    """Lägg till en enskild person (barn/elev eller personal) i skolregistret för hand (ADMIN, SYSADMIN)."""
    user = require_role(request, "ADMIN", "SYSADMIN")
    from fastapi.responses import RedirectResponse
    from . import skolregister_import as SI
    form = await request.form()
    conn = get_db()
    try:
        try:
            pid = SI.skapa_person_manuell(
                conn,
                typ=form.get("typ") or "ELEV",
                namn=form.get("namn"),
                klass=form.get("klass") or form.get("avdelning"),
                enhet=form.get("enhet"),
                titel=form.get("titel"),
                epost=form.get("epost"),
                telefon=form.get("telefon"),
                kon=form.get("kon"),
                mentor_id=form.get("mentor_id"),
                aktor=("ANVANDARE", str(user["id"])),
                kanal="ADMIN",
            )
        except ValueError as e:
            msg, falt = e.args[0] if isinstance(e.args[0], tuple) else (str(e), "namn")
            raise HTTPException(400, msg, headers={"X-Fel-Falt": falt})
        if request.headers.get("hx-request") == "true":
            return JSONResponse({"id": pid}, headers={"HX-Redirect": "/installningar#skolregister"})
        if "text/html" in (request.headers.get("accept") or "").lower():
            return RedirectResponse("/installningar#skolregister", status_code=303)
        return JSONResponse({"id": pid})
    finally:
        conn.close()


@app.post("/api/installningar/skolregister/person/{pid}/aktiv")
async def installningar_skolregister_person_aktiv_post(request: Request, pid: int):
    """Aktivera eller inaktivera en person i skolregistret (ADMIN, SYSADMIN)."""
    user = require_role(request, "ADMIN", "SYSADMIN")
    from . import skolregister_import as SI
    form = await request.form()
    raw = str(form.get("aktiv") or "").strip()
    if raw not in ("0", "1"):
        raise HTTPException(400, "Ange aktiv 0 eller 1.", headers={"X-Fel-Falt": "aktiv"})
    conn = get_db()
    try:
        try:
            ny = SI.satt_person_aktiv(conn, pid, raw == "1", aktor=("ANVANDARE", str(user["id"])), kanal="ADMIN")
        except LookupError as e:
            raise HTTPException(404, str(e))
        return JSONResponse({"ok": True, "aktiv": ny}, headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/installningar/provlasning")
async def installningar_provlasning_post(request: Request):
    """Systemadminen registrerar en provläsning som gjorts för hand (utanför servern)."""
    user = require_sysadmin(request)
    form = dict(await request.form())
    notering = str(form.get("notering", "")).strip()[:500]
    if not notering:
        raise HTTPException(400, "Skriv vad du läste tillbaka.")
    conn = get_db()
    try:
        with conn:
            logg(conn, "ANVANDARE", "KONTROLL", "backup", None, kanal="provlasning",
                 aktor_id=str(user["id"]),
                 efter=json.dumps({"ok": True, "manuell": True, "notering": notering, "kalla": None},
                                   ensure_ascii=False))
    finally:
        conn.close()
    return Response(status_code=204, headers={"HX-Redirect": "/sakerhetskopia#del-kopior"})


def check_step_up(request, user):
    """Step-up via headern X-Step-Up (API-klienter)."""
    h = request.headers.get("x-step-up", "")
    if not check_step_up_token(user, h[7:] if h.startswith("Bearer ") else h):
        raise HTTPException(403, "Fel inloggningskod. Försök igen.")
    return True


def steg_bekrafta(request, user, kod):
    """Bekräftelse vid ett beslut (användaren 2026-10-12). En människa i webben loggar in med e-post
    och lösenord och bekräftar beslutet med rutan – ingen kod i formuläret. Ett program (API, MCP,
    AI-stödet) har ingen ruta, så det måste fortfarande visa sin kod."""
    if not request.headers.get("authorization"):
        return True
    kod = kod or request.headers.get("x-step-up", "")
    if kod.startswith("Bearer "):
        kod = kod[7:]
    if not check_step_up_token(user, kod or ""):
        raise HTTPException(403, "Koden stämmer inte. Ett program bekräftar beslutet med sin egen inloggningskod.",
                            headers={"X-Fel-Falt": "step_up"})
    return True


def check_step_up_token(user, kod):
    """Verify step-up token against user. Felaktiga koder räknas per användare, så att en övertagen
    session inte kan gissa fram personens kod."""
    from .auth import SPARR
    if not kod:
        return False
    nyckel = f"step-up:{user['id']}"
    if SPARR.spärrad(nyckel):
        return False
    conn = get_db()
    try:
        from .auth import rad_for_kod
        row = rad_for_kod(conn, kod)
    finally:
        conn.close()
    ok = row is not None and row["id"] == user["id"]
    if not ok:
        SPARR.misslyckad(nyckel)
    return ok


def require_role(request, *roles):
    """Kontrollera att användaren har en av rollerna."""
    user = get_user(request)
    if user["roll"] not in roles:
        raise HTTPException(403, behorighet_text(user, roles))
    return user


_ROLL_VEM = {"SYSADMIN": "systemadministratören", "ADMIN": "registratorn", "BESLUTSFATTARE": "rektorn (beslutsfattaren)",
             "REVISOR": "revisorn", "EHT": "elevhälsoteamet", "HUVUDMAN": "huvudman"}


def behorighet_text(user, roles):
    """Ett 403 som säger varför och vem som får (användaren 2026-10-23: "ett 403 säger inget, alla kommer att höra av
    sig och säga att systemet är trasigt")."""
    vem = [_ROLL_VEM[r] for r in dict.fromkeys(roles) if r in _ROLL_VEM and not (r == "SYSADMIN" and "ADMIN" in roles)]
    if "ADMIN" in roles:  # registratorn och systemadministratören står efter varandra, med ett "och" i listan (C11)
        i = vem.index("registratorn")
        vem[i:i + 1] = ["registratorn", "systemadministratören"]
    lista = ", ".join(vem[:-1]) + (" och " if len(vem) > 1 else "") + vem[-1] if vem else "en annan roll"
    du = ROLLNAMN.get(user.get("rollkod") or user.get("roll"), "")
    return f"Det här gör {lista}. Du är inloggad som {du}." if du else f"Det här gör {lista}."


def _inte_i_demon():
    from .auth import demo_last
    if demo_last():
        raise HTTPException(403, "Det här går inte att ändra i den öppna demon.")


def require_sysadmin(request):
    """Det som gäller hela systemet: användare och roller, säkerhetskopior, systemets tema (2026-10-03)."""
    user = get_user(request)
    if not user.get("sysadmin"):
        raise HTTPException(403, "Det här gör bara systemadministratören: användare, roller, säkerhetskopior och systemets tema.")
    return user


@app.get("/api/idag")
async def idag(request: Request):
    """Ogranskade handlingar och öppna begäranden med tidsmål."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    conn = get_db()
    try:
        ogranskade = conn.execute("""
            SELECT h.id, h.inkom_at, h.beskrivning, h.avsandare
            FROM handling h
            WHERE h.granskad_av IS NULL AND h.allman_status != 'EJ_ALLMAN' AND h.gallrad_at IS NULL
            ORDER BY h.inkom_at DESC
        """).fetchall()

        begaraner = conn.execute("""
            SELECT b.id, b.arende_id, b.mottagen_at, b.tidsmal_at, b.status,
                   b.begaran_text
            FROM begaran b
            WHERE b.status IN ('NY', 'BESLUTAD')
            ORDER BY b.tidsmal_at ASC
        """).fetchall()

        return {
            "ogranskade": [dict(r) for r in ogranskade],
            "begaraner": [dict(r) for r in begaraner]
        }
    finally:
        conn.close()


@app.post("/api/granska")
async def granska_endpoint(request: Request):
    """Godkänn AI:ns ordning för en eller flera handlingar."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    
    # Accept both JSON and form data
    if request.headers.get("content-type", "").startswith("application/json"):
        body = await request.json()
        handling_ids = body.get("handling_ids", [])
        form = {}
    else:
        form = await request.form()
        handling_ids = form.getlist("handling_ids")

    conn = get_db()
    try:
        if not handling_ids:
            raise HTTPException(400, "Markera minst en handling.")
        try:
            handling_ids = [int(x) for x in handling_ids]
        except ValueError:
            raise HTTPException(400, "Ogiltig handling.")
        klara, kvar = granska(conn, handling_ids, user["namn"])
        # Handlingar som måste öppnas först (användaren 2026-11-09; förut gick Godkänn markerade förbi kravet).
        varfor = []
        if "larm" in kvar.values():
            varfor.append("AI-stödet har larmat och sekretessen är inte prövad än")
        if "begaran" in kvar.values():
            varfor.append("AI-stödet tror att det är en begäran, och någon behöver svara ja eller nej")
        if "process" in kvar.values():
            varfor.append("processen saknas")
        oppna = (" och ".join(varfor) + ". Öppna handlingen och godkänn den där.") if varfor else ""
        if not klara and kvar:
            raise HTTPException(409, ("Handlingen är inte godkänd: " if len(kvar) == 1 else
                                      "Handlingarna är inte godkända: ") + oppna)
        if not klara:
            raise HTTPException(400, "Handlingen finns inte, är redan godkänd, eller är gallrad eller makulerad.")
        for hid in klara:
            _via_chatten(conn, form, user, "handling", hid)
        if kvar:
            en = len(klara) == 1
            return JSONResponse({"granskade": len(klara), "kvar": len(kvar)}, headers=kvitto(
                f"Klart. {len(klara)} {'handling är godkänd' if en else 'handlingar är godkända'}. "
                f"{len(kvar)} står kvar: {oppna}", **{"HX-Refresh": "true"}))
        if len(klara) > 1:  # G18: kvittot i KLART_API talar om en handling
            return JSONResponse({"granskade": len(klara)},
                                headers=kvitto(f"Klart. {len(klara)} handlingar är granskade och godkända."))
        return {"granskade": len(klara)}
    finally:
        conn.close()


@app.post("/api/upload")
async def upload(request: Request):
    """Snabb uppladdning (drop)."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")  # registratorn och beslutsfattaren registrerar
    form = await request.form()
    file = form.get("file")
    if not file or not hasattr(file, "read"):
        raise HTTPException(400, "Välj en fil.")
    data = await file.read(MAX_FIL + 1)
    if len(data) > MAX_FIL:
        raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
    if not data:
        raise HTTPException(400, "Filen är tom.")
    filnamn = file.filename if file.filename else "fil-utan-namn"

    def _gor_ingest():
        conn = get_db()
        try:
            store = get_store()
            hid = ingest(conn, store, data, filnamn, file.content_type or "application/octet-stream",
                         aktor=("ANVANDARE", str(user["id"])))
            from .ai_narvaro import jobb_handling, jobb_header
            hdrs = jobb_header(jobb_handling(conn, hid, user["roll"]))
            return hid, hdrs
        finally:
            conn.close()

    import asyncio
    hid, hdrs = await asyncio.to_thread(_gor_ingest)
    # Från webbsidan: gå direkt till den nya handlingen, så att registratorn kan fylla i uppgifterna.
    from fastapi.responses import JSONResponse
    if request.headers.get("hx-request"):
        hdrs["HX-Redirect"] = f"/handlingar/{hid}"
    return JSONResponse({"handling_id": hid}, headers=hdrs or None)


# ---------- Skapa: nya handlingar och ärenden ----------

def _skapa_datum(varde):
    """Ett datum från formuläret (ÅÅÅÅ-MM-DD), inte i framtiden. Tomt blir None (i dag)."""
    from datetime import date
    from .service import stockholm_now
    varde = str(varde or "").strip()
    if not varde:
        return None
    try:
        d = date.fromisoformat(varde)
    except ValueError:
        raise HTTPException(400, "Skriv datumet som år-månad-dag, till exempel 2027-03-14.")
    if d > stockholm_now().date():
        raise HTTPException(400, "Datumet kan inte vara i framtiden.")
    return d.isoformat()


@app.post("/api/skapa/filer")
async def skapa_filer(request: Request):
    """Registrera en eller flera filer som nya handlingar. Alla filtyper sparas oförändrade."""
    from . import skapa
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")  # registratorn och beslutsfattaren registrerar
    form = await request.form()
    filer = [f for f in form.getlist("filer") if hasattr(f, "read") and (f.filename or "").strip()]
    if not filer:
        raise HTTPException(400, "Välj minst en fil.")
    if len(filer) > skapa.MAX_FILER:
        raise HTTPException(400, f"Högst {skapa.MAX_FILER} filer åt gången.")
    riktning = str(form.get("riktning", "")).strip()
    kanal = str(form.get("kanal", "") or "UPLOAD").strip()
    datum = _skapa_datum(form.get("datum"))
    # Från ärendesidan: filerna läggs direkt i det ärendet.
    arende_id = str(form.get("arende_id", "")).strip()
    if arende_id and not arende_id.isdecimal():
        raise HTTPException(400, "Ogiltigt ärende.")
    innehall = []
    for f in filer:
        data = await f.read(MAX_FIL + 1)
        if len(data) > MAX_FIL:
            raise HTTPException(413, f"Filen {f.filename} är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
        if not data:
            raise HTTPException(400, f"Filen {f.filename} är tom.")
        innehall.append((f.filename, data, f.content_type))
    conn = get_db()
    try:
        if arende_id:
            ar_ = conn.execute("SELECT status FROM arende WHERE id = ?", (int(arende_id),)).fetchone()
            if not ar_ or ar_["status"] != "OPPEN":
                raise HTTPException(409, "Ärendet är avslutat. Öppna det igen först, eller välj ett annat ärende.")
        nya, fanns = [], []
        for namn, data, mime in innehall:
            try:
                hid, dubl = skapa.registrera_fil(conn, get_store(), data, namn, mime, user, riktning, datum, kanal)
            except ValueError as e:
                raise HTTPException(400, str(e))
            if hid:
                nya.append(hid)
            elif dubl not in fanns:
                fanns.append(dubl)
        from .ai_narvaro import jobb_ai_ko, jobb_handling, jobb_header
        ai_jobb = [jobb_handling(conn, hid, user["roll"]) for hid in nya[:5]]
        if len(nya) > 5:
            ai_jobb.append(jobb_ai_ko(conn, user["roll"]))
        ai_hdr = jobb_header(ai_jobb)
        if arende_id:
            from .service import handling_koppla as _koppla
            for hid in nya:
                _koppla(conn, hid, int(arende_id), aktor=("ANVANDARE", str(user["id"])))
            svar = (f"Klart. {len(nya)} {'handling ligger' if len(nya) == 1 else 'handlingar ligger'} nu i ärendet. Granska "
                    f"{'den' if len(nya) == 1 else 'dem'} i listan." if nya else None)
            if fanns:
                svar = (svar + " " if svar else "") + f"{len(fanns)} {'fil fanns' if len(fanns) == 1 else 'filer fanns'} redan i diariet och registrerades inte igen."
            return JSONResponse({"nya": nya, "fanns": fanns},
                                headers=kvitto(svar or "Inget registrerades: filen fanns redan i diariet.",
                                               **{"HX-Redirect": f"/arenden/{arende_id}#handlingar", **ai_hdr}))
        q = "nya=" + ",".join(map(str, nya)) + ("&fanns=" + ",".join(map(str, fanns)) if fanns else "")
        # Kvittot säger vad som hände (fel hittat 2026-09-28: "Klart" fast filen redan fanns och inget registrerades).
        if nya and not fanns:
            svar = f"Klart. {len(nya)} {'fil är registrerad' if len(nya) == 1 else 'filer är registrerade'} som {'ny handling' if len(nya) == 1 else 'nya handlingar'}."
        elif nya:
            svar = f"{len(nya)} {'fil är registrerad' if len(nya) == 1 else 'filer är registrerade'}. {len(fanns)} fanns redan och registrerades inte igen."
        else:
            svar = None  # sidan säger själv att filen redan fanns
        return JSONResponse({"nya": nya, "fanns": fanns}, headers=kvitto(svar, **{"HX-Redirect": f"/skapa?{q}#steg2", **ai_hdr}))
    finally:
        conn.close()


@app.get("/api/skapa/anteckning/elever")
async def skapa_anteckning_elever(request: Request):
    """Sök och bläddra fram icke-skyddade elevers namn och klass vid tjänsteanteckning i diariet (TA8).
    Tillåts för ADMIN och BESLUTSFATTARE (EHT använder sin egen /eht/personer/val?ny=1); visar aldrig skydd=1."""
    from .soklista import forbered
    from .ui import render_template

    require_role(request, "ADMIN", "BESLUTSFATTARE")
    q = " ".join(str(request.query_params.get("q", "")).split())[:80]
    klass = str(request.query_params.get("klass", "")).strip()[:20]
    conn = get_db()
    try:
        forbered(conn)
        traffar = []
        if klass:
            traffar = [dict(r) for r in conn.execute(
                "SELECT p.id, p.namn, p.klass FROM person p "
                "WHERE p.aktiv = 1 AND p.typ = 'ELEV' AND COALESCE(p.skydd, 0) = 0 AND p.klass = ? "
                "ORDER BY p.namn LIMIT 60",
                (klass,),
            )]
            html = render_template("_eht_elevval.html", {"traffar": traffar, "q": "", "klass": klass})
            return Response(html, media_type="text/html")
        if len(q) >= 2:
            esc = "%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            traffar = [dict(r) for r in conn.execute(
                "SELECT p.id, p.namn, p.klass FROM person p "
                "WHERE p.aktiv = 1 AND p.typ = 'ELEV' AND COALESCE(p.skydd, 0) = 0 "
                "AND (ulower(p.namn) LIKE ? ESCAPE '\\' OR ulower(p.klass) = ?) "
                "ORDER BY p.klass, p.namn LIMIT 20",
                (esc, q.lower()),
            )]
        html = render_template("_eht_elevval.html", {"traffar": traffar, "q": q, "klass": ""})
        return Response(html, media_type="text/html")
    finally:
        conn.close()


@app.post("/api/skapa/anteckning/forslag")
async def skapa_anteckning_forslag(request: Request):
    """Lokal AI-analys av tjänsteanteckning (TA3, TA5, TA9): föreslår formulering med bevarade personnamn, fyller i fält och markerar saknade."""
    from . import formulera, skapa
    from .service import stockholm_now

    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "EHT")
    form = await request.form()
    text = str(form.get("text") or "").strip()
    if len(text) < 5 or len(text) > 8000:
        raise HTTPException(400, "Skriv minst 5 tecken i anteckningen innan AI analyserar den.",
                            headers={"X-Fel-Falt": "text"})
    med_process = str(form.get("med_process") or "").strip() == "1" and user["roll"] != "EHT"
    pids = form.getlist("person_id")
    processer = []
    valda_elever = []
    if med_process or pids:
        conn = get_db()
        try:
            if med_process:
                processer = [(r["kod"], r["namn"]) for r in conn.execute("SELECT kod, namn FROM process ORDER BY kod")]
            if pids:
                valda_elever = skapa.formatera_elever(
                    skapa.valda_elever(conn, pids, bara_ej_skydd=(user["roll"] != "EHT"))
                )
        finally:
            conn.close()
    idag = stockholm_now().date().isoformat()
    res = await formulera.anteckning_utkast(
        text, idag=idag, processer=processer, valda_elever=valda_elever, personalingang=False,
    )
    return JSONResponse(res, headers=kvitto(None))


@app.post("/api/skapa/anteckning")
async def skapa_anteckning(request: Request):
    """Skriv en tjänsteanteckning (telefonsamtal, möte, besök). Den blir en upprättad handling."""
    from . import skapa
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")  # registratorn och beslutsfattaren registrerar
    form = await request.form()
    datum = _skapa_datum(form.get("datum"))
    arende_id = str(form.get("arende_id", "")).strip()
    if arende_id and not arende_id.isdecimal():
        raise HTTPException(400, "Välj ett ärende i listan.")
    conn = get_db()
    try:
        if arende_id:
            a = conn.execute("SELECT status FROM arende WHERE id = ?", (int(arende_id),)).fetchone()
            if not a or a["status"] == "AVSLUTAD":
                raise HTTPException(400, "Välj ett öppet ärende.")
        try:
            process_kod = str(form.get("process_kod", "")).strip() or None
            elever = skapa.valda_elever(conn, form.getlist("person_id"), bara_ej_skydd=True)
            hid = skapa.anteckning(conn, get_store(), user, form.get("rubrik", ""), form.get("text", ""), datum,
                                   str(form.get("typ", "")), str(form.get("med_vem", "")), arende_id or None,
                                   process_kod=process_kod, elever=elever,
                                   klockslag=str(form.get("klockslag", "")),
                                   nasta_steg=str(form.get("nasta_steg", "")))
        except ValueError as e:
            msg = _rubrik_fel(e) if "rubrik ogiltig" in str(e) else str(e)
            low = str(e).lower()
            hdrs = (
                {"X-Fel-Falt": "process_kod"} if "process" in low
                else {"X-Fel-Falt": "klockslag"} if "klockslag" in low
                else None
            )
            raise HTTPException(400, msg, headers=hdrs)
        if arende_id:
            # Från ärendesidan: tillbaka dit, där anteckningen står i listan.
            return JSONResponse({"handling_id": hid}, headers=kvitto(
                "Klart. Anteckningen är sparad i ärendet. Granska den i listan.", **{"HX-Redirect": f"/arenden/{arende_id}#handlingar"}))
        return JSONResponse({"handling_id": hid}, headers={"HX-Redirect": f"/skapa?nya={hid}#steg2"})
    finally:
        conn.close()





@app.get("/api/sok")
async def sok_endpoint(request: Request):
    """Sök i metadata och text."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    q = request.query_params.get("q", "").strip()  # bara mellanslag gav hela diariet (slutgranskningen 2026-10-17)
    if not q:
        raise HTTPException(400, "Skriv något att söka på.")

    from .service import sok
    conn = get_db()
    try:
        results = sok(conn, q)
        return results
    finally:
        conn.close()


@app.get("/api/arenden/{id}")
async def arende(request: Request, id: int):
    """Visa ärende med tidslinje."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM arende WHERE id = ?", (id,)).fetchone()
        if not row:
            raise HTTPException(404, "Ärendet finns inte.")
        from .db import logg_las
        from .service import ELEVARENDE_TYPER, far_arbeta_i_arende
        row = dict(row)
        if row["typ"] in ELEVARENDE_TYPER and not far_arbeta_i_arende(user["roll"], row["typ"]):
            row.pop("avslut_anteckning", None)  # E4: registratorn ser inte avslutet i ett elevärende
        logg_las(conn, "arende", id, user, kanal="API")
        return row
    finally:
        conn.close()


@app.post("/api/rattelser/{id}/godkann")
async def rattelse_godkann_endpoint(request: Request, id: int):
    """Godkänn ett rättelseförslag. Orsak är frivillig."""
    user = require_role(request, "ADMIN")
    
    # Accept both JSON and form data
    if request.headers.get("content-type", "").startswith("application/json"):
        body = await request.json()
        orsak = body.get("orsak")
        form = {}
    else:
        form = await request.form()
        orsak = form.get("orsak", "")

    conn = get_db()
    try:
        # Hämta rättelseförslaget
        row = conn.execute("SELECT * FROM rattelse WHERE id = ?", (id,)).fetchone()
        if not row:
            raise HTTPException(404, "Rättelseförslaget finns inte.")
        if row["status"] != "FORSLAG":
            raise HTTPException(400, "Rättelseförslaget är redan hanterat.")

        try:
            rattelse_godkann(conn, row["handling_id"], row["falt"], row["nytt_varde"],
                             orsak, user["namn"], aktor=("ANVANDARE", str(user["id"])))
        except ValueError as e:
            raise HTTPException(400, str(e))
        with conn:
            conn.execute("UPDATE rattelse SET status = 'GODKAND' WHERE id = ?", (id,))
        _via_chatten(conn, form, user, "rattelse", id)
        return {"godkand": True}
    finally:
        conn.close()


@app.post("/api/rattelser/{id}/avsla")
async def rattelse_avsla(request: Request, id: int):
    """Avslå ett rättelseförslag. Handlingen ändras inte."""
    user = require_role(request, "ADMIN")
    form = await request.form()
    conn = get_db()
    try:
        row = conn.execute("SELECT status FROM rattelse WHERE id = ?", (id,)).fetchone()
        if not row:
            raise HTTPException(404, "Rättelseförslaget finns inte.")
        if row["status"] != "FORSLAG":
            raise HTTPException(409, "Rättelseförslaget är redan hanterat.")
        with conn:
            conn.execute("UPDATE rattelse SET status = 'AVSLAGEN' WHERE id = ?", (id,))
            logg(conn, "ANVANDARE", "UPDATE", "rattelse", id, efter=json.dumps({"status": "AVSLAGEN"}),
                 aktor_id=str(user["id"]))
        _via_chatten(conn, form, user, "rattelse", id)
        return {"avslagen": True}
    finally:
        conn.close()


@app.post("/api/handlingar/massa")
async def handlingar_massa(request: Request):
    """Massåtgärder på handlingar i /sok och Att granska (P2-EXT-03): sätt process, koppla till ärende eller begär
    sekretessförslag. Endast ADMIN/SYSADMIN, högst MAX_MASSA per anrop, varje ändring loggas."""
    user = require_role(request, "ADMIN")
    MAX_MASSA = 50
    if request.headers.get("content-type", "").startswith("application/json"):
        body = await request.json()
        ra_ids = body.get("handling_ids") or []
        if not isinstance(ra_ids, list):
            raise HTTPException(400, "handling_ids måste vara en lista.", headers={"X-Fel-Falt": "handling_ids"})
        atgard = str(body.get("atgard") or "").strip()
        process_kod = str(body.get("process_kod") or "").strip()
        arende_id_raw = str(body.get("arende_id") or "").strip()
        arende_nr_raw = str(body.get("arende_nr") or "").strip()
    else:
        form = await request.form()
        ra_ids = form.getlist("handling_ids")
        atgard = str(form.get("atgard") or "").strip()
        process_kod = str(form.get("process_kod") or "").strip()
        arende_id_raw = str(form.get("arende_id") or "").strip()
        arende_nr_raw = str(form.get("arende_nr") or "").strip()

    if atgard not in ("process", "arende", "sekretess"):
        raise HTTPException(400, "Välj en giltig massåtgärd (process, arende eller sekretess).",
                            headers={"X-Fel-Falt": "atgard"})
    if not ra_ids:
        raise HTTPException(400, "Markera minst en handling.", headers={"X-Fel-Falt": "handling_ids"})
    ids, sedda = [], set()
    for x in ra_ids:
        try:
            hid = int(x)
        except (TypeError, ValueError):
            raise HTTPException(400, "Ogiltigt handlings-id.", headers={"X-Fel-Falt": "handling_ids"})
        if hid > 0 and hid not in sedda:
            sedda.add(hid)
            ids.append(hid)
    if not ids:
        raise HTTPException(400, "Markera minst en handling.", headers={"X-Fel-Falt": "handling_ids"})
    if len(ids) > MAX_MASSA:
        raise HTTPException(400, f"Du kan ändra högst {MAX_MASSA} handlingar åt gången.",
                            headers={"X-Fel-Falt": "handling_ids"})

    from .katalog import IHP
    from .service import ELEVARENDE_TYPER, berakna_bevaras_till, handling_koppla, sekretess_begar
    aktor = ("ANVANDARE", str(user["id"]))

    if atgard == "process" and process_kod not in IHP:
        raise HTTPException(400, "Välj en giltig process ur listan.", headers={"X-Fel-Falt": "process_kod"})

    conn = get_db()
    try:
        ph = ",".join("?" * len(ids))
        rader = [dict(r) for r in conn.execute(
            f"SELECT id, process_kod, inkom_at, upprattad_at, bevaras_till FROM handling "
            f"WHERE id IN ({ph}) AND gallrad_at IS NULL AND makulerad_at IS NULL",
            ids,
        ).fetchall()]
        giltiga_ids = [r["id"] for r in rader]
        hoppade = len(ids) - len(giltiga_ids)
        if not giltiga_ids:
            raise HTTPException(404, "Inga giltiga handlingar hittades (de kan vara gallrade eller makulerade).")

        if atgard == "process":
            uppdaterade = 0
            with conn:
                for r in rader:
                    datum = r["inkom_at"] or r["upprattad_at"]
                    ny_bev = berakna_bevaras_till(conn, process_kod, datum) if datum else r["bevaras_till"]
                    conn.execute(
                        "UPDATE handling SET process_kod = ?, bevaras_till = ? WHERE id = ?",
                        (process_kod, ny_bev, r["id"]),
                    )
                    logg(
                        conn,
                        aktor[0],
                        "UPDATE",
                        "handling",
                        r["id"],
                        fore=json.dumps({"process_kod": r["process_kod"]}, ensure_ascii=False),
                        efter=json.dumps({"process_kod": process_kod}, ensure_ascii=False),
                        orsak="Massåtgärd: process",
                        kanal="massa",
                        aktor_id=aktor[1],
                    )
                    uppdaterade += 1
            text = f"Klart. Process {process_kod} satt på {uppdaterade} {'handling' if uppdaterade == 1 else 'handlingar'}."
        elif atgard == "arende":
            a = None
            if arende_id_raw:
                if not arende_id_raw.isdigit():
                    raise HTTPException(400, "Välj ett giltigt ärende.", headers={"X-Fel-Falt": "arende_id"})
                a = conn.execute("SELECT id, arende_nr, status, typ FROM arende WHERE id = ?",
                                 (int(arende_id_raw),)).fetchone()
            elif arende_nr_raw:
                a = conn.execute("SELECT id, arende_nr, status, typ FROM arende WHERE arende_nr = ?",
                                 (arende_nr_raw,)).fetchone()
            else:
                raise HTTPException(400, "Välj ett ärende att koppla till.", headers={"X-Fel-Falt": "arende_id"})
            if not a:
                raise HTTPException(404, "Ärendet finns inte.", headers={"X-Fel-Falt": "arende_id"})
            if a["status"] == "AVSLUTAD":
                raise HTTPException(409, "Ärendet är avslutat. Välj ett öppet ärende.", headers={"X-Fel-Falt": "arende_id"})
            if a["typ"] in ELEVARENDE_TYPER:
                raise HTTPException(400, "Elevärenden kopplas i elevhälsans vy, inte via massåtgärd.",
                                    headers={"X-Fel-Falt": "arende_id"})
            uppdaterade = 0
            for hid in giltiga_ids:
                handling_koppla(conn, hid, a["id"], aktor=aktor)
                uppdaterade += 1
            text = f"Klart. {uppdaterade} {'handling kopplad' if uppdaterade == 1 else 'handlingar kopplade'} till ärende {a['arende_nr']}."
        else:
            uppdaterade = sekretess_begar(conn, giltiga_ids, aktor)
            text = f"Klart. Sekretessförslag beställt för {uppdaterade} {'handling' if uppdaterade == 1 else 'handlingar'}."

        return JSONResponse(
            {"uppdaterade": uppdaterade, "hoppade": hoppade, "atgard": atgard},
            headers=kvitto(text, **{"HX-Refresh": "true"}),
        )
    finally:
        conn.close()


@app.post("/api/handlingar/{id}")
async def handling_spara(request: Request, id: int):
    """Spara uppgifterna i en handling från webbsidan (alla fält i ett formulär).

    Före granskning är det en del av registreringen. Efter granskning loggas varje ändrat
    fält med gammalt och nytt värde. Ingen orsak krävs. ?godkann=1 granskar samtidigt.
    """
    user = require_role(request, "ADMIN")
    form = await request.form()
    _bidi_re = re.compile(r"[\x00\u202a-\u202e\u2066-\u2069]")
    nya = {k: _bidi_re.sub("", str(form[k])) for k in ("beskrivning", "datum", "riktning", "avsandare", "mottagare",
                                                        "upprattad_av", "allman_status", "process_kod", "handlingstyp",
                                                        "kanal") if k in form}
    har_kryss = "har_kryss" in form
    har_sekretess = har_kryss or "sekretess_kontroll_id" in form
    for k in ("sekretess_lagrum", "sekretess_falt"):
        if har_sekretess or k in form:
            nya[k] = form.getlist(k)
    if har_kryss or "taggar" in form:
        nya["taggar"] = form.getlist("taggar")
    # Beskrivningen kan inte döljas (rutan finns inte längre): ett inskickat värde ignoreras.
    if "sekretess_falt" in nya:
        nya["sekretess_falt"] = [f for f in nya["sekretess_falt"] if f != "beskrivning"]
    conn = get_db()
    try:
        # AI-stödet kan ha fyllt i förslag efter att sidan visades. Då sparas bara det man själv ändrade (resten är
        # AI-stödets förslag), och inget godkänns: man ska se förslagen först (fråga från användaren 2026-09-28).
        laddad = str(form.get("laddad", ""))
        ai_efter = bool(laddad) and conn.execute(
            "SELECT 1 FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND aktor_typ = 'AI' AND atgard = 'UPDATE' "
            "AND ts > ?", (str(id), laddad)).fetchone() is not None
        # Samma sak när en annan människa sparade under tiden: annars skrev den som sparar sist över allt
        # (slutgranskningen 2026-10-17). Bara det man själv ändrade sparas.
        annan_efter = bool(laddad) and conn.execute(
            "SELECT 1 FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND aktor_typ = 'ANVANDARE' "
            "AND atgard = 'UPDATE' AND COALESCE(aktor_id, '') != ? AND ts > ?",
            (str(id), str(user["id"]), laddad)).fetchone() is not None
        ai_efter = ai_efter or annan_efter
        if ai_efter:
            andrade = {x for x in str(form.get("andrade", "")).split(",") if x}
            if "f-taggar" in andrade or "ny_tagg" in andrade:
                andrade.add("taggar")
            nya = {k: v for k, v in nya.items() if k in andrade}
        ny_tagg = [t.strip() for t in str(form.get("ny_tagg", "")).split(",") if t.strip()]
        for namn in ny_tagg:
            t = conn.execute("SELECT id FROM tagg WHERE godkand = 1 AND aktiv = 1 AND lower(namn) = lower(?)", (namn,)).fetchone()
            if not t:
                raise HTTPException(400, f"Taggen \"{namn}\" finns inte. Välj en tagg i listan.")
            nya["taggar"].append(t["id"])
        # Godkännande utan process varnar och släpper igenom först när registratorn väljer det (användaren 2026-11-09).
        # Utan process räknas ingen bevarandetid fram, och handlingen gallras då aldrig.
        vill_godkanna = request.query_params.get("godkann") == "1" and not ai_efter
        # En handling som både saknar process och har ett larm har en knapp som gör båda valen (bekrafta): förut
        # skickade varje knapp bara sitt eget val, och det andra stoppade (granskningen 2026-11-11, F14).
        bekrafta = {x for x in str(form.get("bekrafta", "")).split(",") if x}
        utan_process = str(form.get("utan_process", "")) == "1" or "utan_process" in bekrafta
        rad = conn.execute("SELECT process_kod, ai_larm, sekretess_ai_at, ai_begaran FROM handling WHERE id = ?",
                           (id,)).fetchone()
        if not rad:
            raise HTTPException(404, "Handlingen finns inte.")
        if vill_godkanna and rad["ai_begaran"]:
            # B2 (docs/plan/2026-12-11_ai_begaran_vantar_pa_registratorn.md): svaret om begäran kommer först.
            raise HTTPException(409, "Svara först om handlingen är en begäran. Knapparna finns överst på sidan.")
        efter_process = nya.get("process_kod", rad["process_kod"])
        varna_process = bool(vill_godkanna and not (efter_process or "").strip() and not utan_process)
        if varna_process:
            vill_godkanna = False
        # AI:n har larmat (till exempel hot eller oro för ett barn) men har inte prövat sekretessen än. Då krävs ett
        # ställningstagande från en människa innan handlingen godkänns (användaren 2026-11-09). Larmet självt sköts av
        # rektorn, precis som förut; det här gäller bara sekretessen.
        jag_har_provat = str(form.get("jag_har_provat", "")) == "1" or "jag_har_provat" in bekrafta
        varna_sekretess = bool(vill_godkanna and rad["ai_larm"] and not rad["sekretess_ai_at"] and not jag_har_provat)
        if varna_sekretess:
            vill_godkanna = False
        try:
            # Sparas beskrivningen här tas en äldre markering "dold beskrivning" bort (registratorn har sett varningen).
            sekretess_kontroll_id = str(form.get("sekretess_kontroll_id", "")).strip() or None
            if sekretess_kontroll_id is not None and not sekretess_kontroll_id.isdigit():
                raise HTTPException(400, "Ogiltig sekretesskontroll.", headers={"X-Fel-Falt": "sekretess_kontroll_id"})
            andrat = handling_andra(conn, id, nya, aktor=("ANVANDARE", str(user["id"])),
                                    rensa_dold_beskrivning="beskrivning" in nya,
                                    godkann_av=user["namn"] if vill_godkanna else None,
                                    sekretess_kontroll_id=int(sekretess_kontroll_id) if sekretess_kontroll_id else None)
        except ValueError as e:
            raise HTTPException(400, str(e))
        if utan_process and vill_godkanna and not (efter_process or "").strip():
            # Valet sparas i loggen, så att en revisor kan se vilka handlingar som godkändes utan process.
            logg(conn, "ANVANDARE", "UPDATE", "handling", id,
                 orsak="Godkänd utan process: registratorn valde det", aktor_id=str(user["id"]))
            conn.commit()
        if jag_har_provat and vill_godkanna and rad["ai_larm"] and not rad["sekretess_ai_at"]:
            logg(conn, "ANVANDARE", "UPDATE", "handling", id,
                 orsak=f"Godkänd med eget ställningstagande till sekretessen, före AI:ns prövning (larm: {rad['ai_larm']})",
                 aktor_id=str(user["id"]))
            conn.commit()
        if varna_sekretess and request.headers.get("HX-Request"):
            skapa = str(form.get("skapa", ""))
            fa = str(form.get("arende_tillbaka", ""))
            tillbaka = (f"/handlingar/{id}" + (f"?skapa={skapa}" if re.fullmatch(r"\d+(,\d+)*", skapa)
                                               else (f"?arende={fa}" if fa.isdecimal() else "")))
            return Response(content=json.dumps({"andrade_falt": sorted(andrat)}), media_type="application/json",
                            headers=kvitto("Uppgifterna är sparade, men handlingen är inte godkänd: AI-stödet har larmat "
                                           "och sekretessen är inte prövad än. Pröva sekretessen, eller klicka Jag har "
                                           "prövat sekretessen – godkänn.", **{"HX-Redirect": tillbaka}))
        if varna_process and request.headers.get("HX-Request"):
            from .guide import nasta_ogranskad
            skapa = str(form.get("skapa", ""))
            fa = str(form.get("arende_tillbaka", ""))
            tillbaka = (f"/handlingar/{id}" + (f"?skapa={skapa}" if re.fullmatch(r"\d+(,\d+)*", skapa)
                                               else (f"?arende={fa}" if fa.isdecimal() else "")))
            return Response(content=json.dumps({"andrade_falt": sorted(andrat)}), media_type="application/json",
                            headers=kvitto("Uppgifterna är sparade, men handlingen är inte godkänd: den saknar process. "
                                           "Välj process ovan, eller klicka Godkänn utan process.",
                                           **{"HX-Redirect": tillbaka}))
        if ai_efter and request.headers.get("HX-Request"):
            skapa = str(form.get("skapa", ""))
            fa = str(form.get("arende_tillbaka", ""))
            tillbaka = f"/handlingar/{id}" + (f"?skapa={skapa}" if re.fullmatch(r"\d+(,\d+)*", skapa) else (f"?arende={fa}" if fa.isdecimal() else ""))
            return Response(content=json.dumps({"andrade_falt": sorted(andrat), "godkand": False}), media_type="application/json",
                            headers=kvitto(("Någon annan ändrade handlingen medan du arbetade." if annan_efter else
                                            "AI-stödet fyllde i förslag medan du arbetade.") +
                                           " Det du själv ändrade är sparat. Kontrollera uppgifterna och godkänn igen.",
                                           **{"HX-Redirect": tillbaka}))
        rad_h = conn.execute("SELECT granskad_av, arende_id, beskrivning FROM handling WHERE id = ?", (id,)).fetchone()
        from .service import namnvakt as _namnvakt
        namn_varn = bool("beskrivning" in nya and rad_h["arende_id"] and _namnvakt(conn, rad_h["arende_id"], rad_h["beskrivning"]))
        varning_text = (" Varning: beskrivningen verkar innehålla ett deltagarnamn. Byt ut namnet så att det inte syns i diariet."
                        if namn_varn else "")
        if request.query_params.get("godkann") == "1" and request.headers.get("HX-Request"):
            from .guide import nasta_ogranskad
            skapa = str(form.get("skapa", ""))
            fran_arende = str(form.get("arende_tillbaka", ""))
            n = nasta_ogranskad(conn, efter=id)
            if fran_arende.isdecimal():
                # Från ärendesidan: tillbaka dit (beslut 2026-09-28).
                redirect = f"/arenden/{fran_arende}?klart=granskad-arende#handlingar"
            elif re.fullmatch(r"\d+(,\d+)*", skapa):
                # Från listan på Skapa: tillbaka dit, där nästa handling och ärendet väntar (beslut 2026-09-27).
                redirect = f"/skapa?nya={skapa}&klart=granskad-skapa#steg2"
            elif n is not None:
                # Tillbaka till listan Att granska på Idag, utfälld (användaren 2026-11-14). Förut: nästa handling.
                redirect = f"/?klart=granskad&nyss={id}#granska-kort"
            else:
                redirect = f"/?klart=granskad-alla&nyss={id}#granska-kort"
            return Response(content=json.dumps({"andrade_falt": sorted(andrat), "namnvakt": namn_varn}),
                            headers=kvitto("Klart. Handlingen är granskad och godkänd." + varning_text, **{"HX-Redirect": redirect}),
                            media_type="application/json")
        return Response(content=json.dumps({"andrade_falt": sorted(andrat), "namnvakt": namn_varn}), media_type="application/json",
                        headers=kvitto((("Ändringarna är sparade. " + (
                                           "Handlingen var redan godkänd och är det fortfarande." if rad_h["granskad_av"]
                                           else "Handlingen är inte godkänd än: klicka Spara och godkänn när uppgifterna stämmer."))
                                       if andrat else "Inget ändrades. Uppgifterna var redan sparade.") + varning_text))
    finally:
        conn.close()


@app.post("/api/begaran/{id}/overvaganden")
async def begaran_overvaganden(request: Request, id: int):
    """AI-stödets förslag till skolans överväganden i beslutet (användaren 2026-10-09). Inget sparas: texten läggs
    i fältet på Beslut, och personen kan växla tillbaka till sin egen. {"text": null} när allt lämnas ut."""
    from .formulera import overvaganden
    require_role(request, "ADMIN", "BESLUTSFATTARE")
    conn = get_db()
    try:
        if not conn.execute("SELECT 1 FROM begaran WHERE id = ?", (id,)).fetchone():
            raise HTTPException(404, "Begäran finns inte.")
        text = await overvaganden(conn, id)
    finally:
        conn.close()
    return JSONResponse({"text": text})


@app.post("/api/begaran/{id}/forbehall-kontroll")
async def begaran_forbehall_kontroll(request: Request, id: int):
    """Rådgivande kontroll av ett utkast till förbehåll enligt 10 kap. 14 § OSL (beslut av användaren 2026-12-03).
    Kräver delegation. Kör deterministiska regler (elevnamn, anonym sökande, saknad begränsning) + valfri LLM-granskning.
    Sparar inget i databasen."""
    from .formulera import forbehall_kontroll
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    if not user.get("kan_besluta"):
        raise HTTPException(403, "Bara den som har delegation får besluta om utlämnande med förbehåll (10 kap. 14 § OSL).")
    ar_json = request.headers.get("content-type", "").startswith("application/json")
    if ar_json:
        body = await request.json()
    else:
        form = await request.form()
        body = {k: form.get(k) for k in form.keys()}
    text = str(body.get("forbehall") or "").strip()
    if not text:
        raise HTTPException(400, "Skriv ett förbehåll först innan AI-stödet kontrollerar det.",
                            headers={"X-Fel-Falt": "forbehall"})
    lagrum = str(body.get("forbehall_lagrum") or "").strip()
    motivering = str(body.get("motivering") or "").strip()
    conn = get_db()
    try:
        if not conn.execute("SELECT 1 FROM begaran WHERE id = ?", (id,)).fetchone():
            raise HTTPException(404, "Begäran finns inte.")
        svar = await forbehall_kontroll(conn, id, text, lagrum=lagrum, motivering=motivering)
    finally:
        conn.close()
    return JSONResponse(svar, headers=kvitto(None))


@app.post("/api/formulera")
async def formulera_text(request: Request):
    """AI-stödet formulerar om en text som personen har skrivit i ett formulär (användaren 2026-10-09). Inget sparas:
    svaret {"text": ...} läggs i fältet, och personen kan växla tillbaka till sin egen text. text är null när
    texten är bra som den är eller AI-stödet inte svarar."""
    from .formulera import FALT, formulera
    user = get_user(request)
    if user["roll"] == "REVISOR":
        raise HTTPException(403, "Revisorn skriver inte i diariet.")
    form = await request.form()
    falt, text = str(form.get("falt", "")), str(form.get("text", ""))
    if falt not in FALT:
        raise HTTPException(400, "Okänt fält.")
    sammanhang = str(form.get("sammanhang", ""))[:3000]
    hid = str(form.get("handling_id", ""))
    # Bara den som får läsa diariets handlingar: elevhälsan och huvudmannen får inte, och AI-svaret kan återge texten
    # (granskningen 2026-11-18).
    if hid.isdecimal() and not sammanhang and user["roll"] in ("ADMIN", "BESLUTSFATTARE", "SYSADMIN"):
        # Beskrivningen av en handling: AI-stödet läser början av handlingens text.
        from .intake import handling_text
        conn = get_db()
        try:
            sammanhang = handling_text(conn, int(hid))[:3000]
        finally:
            conn.close()
    return JSONResponse({"text": await formulera(falt, text, sammanhang)})


from .service import ANDRA_FALT  # noqa: E402

@app.post("/api/handlingar/{id}/sekretess-kontroll")
async def handling_sekretess_kontroll(request: Request, id: int):
    """Personen anger varför hen ändrar sekretessen. AI:n kontrollerar. Returnerar fragment med svar."""
    user = require_role(request, "ADMIN")
    form = await request.form()
    skal = str(form.get("skal", "")).strip()
    if not skal:
        raise HTTPException(400, "Skriv varför du ändrar sekretessen.")
    nya_lagrum = form.getlist("sekretess_lagrum")
    nya_falt = form.getlist("sekretess_falt")
    conn = get_db()
    try:
        # Hämta handlingstext (inkl. dokumentets extraherade text) och fullständig sekretesskatalog (PT2)
        from .agent import granska_sekretessandring, sekretess_kontroll_underlag
        handling_text, katalog_text = sekretess_kontroll_underlag(conn, id)
        if handling_text is None:
            raise HTTPException(404, "Handlingen finns inte.")
        fore_row = conn.execute("SELECT sekretess_lagrum, sekretess_falt FROM handling WHERE id = ?", (id,)).fetchone()
        fore = {"sekretess_lagrum": json.loads(fore_row["sekretess_lagrum"] or "[]"),
                "sekretess_falt": json.loads(fore_row["sekretess_falt"] or "[]")}
        efter = {"sekretess_lagrum": sorted(nya_lagrum), "sekretess_falt": sorted(nya_falt)}
        svar = await granska_sekretessandring(handling_text, fore, efter, skal, katalog_text)
        from .service import sekretess_kontroll_skapa
        rad = sekretess_kontroll_skapa(conn, id, str(user["id"]), nya_lagrum, nya_falt, skal, svar)
        from html import escape
        rubrik = {True: "AI-stödet instämmer", False: "AI-stödet har en invändning", None: "AI-stödet kunde inte kontrollera"}[svar["instammer"]]
        html = (f'<p><strong>{rubrik}.</strong> {escape(svar["kommentar"] or "")}</p>'
                '<p>Du bestämmer. Spara ändringen om du vill, eller ändra markeringen och kontrollera igen.</p>'
                f'<button type="submit" name="sekretess_kontroll_id" value="{rad["id"]}">Spara ändringen</button>')
        return Response(content=html, media_type="text/html")
    finally:
        conn.close()
CHATT_ANDRING_FALT = set(ANDRA_FALT)  # samma uppgifter som AI-stödet föreslår (beslut 2026-09-30)


@app.post("/api/handlingar/{id}/chatt-andring")
async def handling_chatt_andring(request: Request, id: int):
    """Personen klickade Ja på en ändring som chatten föreslog. Först nu sparas den, i personens namn.

    andringar: de nya värdena (JSON). fore: värdena när frågan visades. Har handlingen ändrats sedan dess, sparas
    inget: frågan gäller inte längre. Bara uppgifter i handlingen (ANDRA_FALT), och bara registratorn."""
    user = require_role(request, "ADMIN")
    form = await request.form()
    try:
        nya, fore = json.loads(str(form.get("andringar", ""))), json.loads(str(form.get("fore", "")))
    except ValueError:
        raise HTTPException(400, "Ändringen gick inte att läsa. Fråga chatten igen.")
    if not isinstance(nya, dict) or not isinstance(fore, dict) or not nya or not set(nya) <= CHATT_ANDRING_FALT:
        raise HTTPException(400, "Chatten kan inte ändra de uppgifterna.")
    conn = get_db()
    try:
        try:
            nu = handling_andra(conn, id, nya, spara=False)
        except ValueError as e:
            raise HTTPException(400, str(e))
        if json.dumps({k: v[0] for k, v in nu.items()}, sort_keys=True) != json.dumps(fore, sort_keys=True):
            raise HTTPException(409, "Handlingen har ändrats sedan chatten frågade. Inget är sparat. Fråga chatten igen.")
        sekretess_kontroll_id = str(form.get("sekretess_kontroll_id", "")).strip() or None
        try:
            andrat = handling_andra(conn, id, nya, aktor=("ANVANDARE", str(user["id"])), via="chatten",
                                    sekretess_kontroll_id=int(sekretess_kontroll_id) if sekretess_kontroll_id else None)
        except ValueError as e:
            raise HTTPException(400, str(e))
        _via_chatten(conn, form, user, "handling", id)
        # Kvittot säger vad som hände, och vad som inte hände: att spara är inte att godkänna (användaren 2026-09-30)
        granskad = conn.execute("SELECT granskad_av FROM handling WHERE id = ?", (id,)).fetchone()["granskad_av"]
        text = ("Ändringen är sparad. Handlingen var redan godkänd och är det fortfarande." if granskad else
                "Ändringen är sparad, men handlingen är inte godkänd än. Granska uppgifterna och klicka Spara och godkänn.")
        return Response(content=json.dumps({"andrade_falt": sorted(andrat)}), media_type="application/json",
                        headers=kvitto(text))
    finally:
        conn.close()


def _via_chatten(conn, form, user, tabell, rad_id):
    """Personen klickade Ja i chatten. Loggas som en egen rad: gjort av personen, via chatten."""
    if str(form.get("via", "")) == "chatten":
        logg(conn, "ANVANDARE", "VIA_CHATT", tabell, rad_id, aktor_id=str(user["id"]))
        conn.commit()


def _rubrik_fel(e):
    text = str(e)
    if "personnummer" in text:
        return "Rubriken får inte innehålla personnummer."
    if "e-post" in text:
        return "Rubriken får inte innehålla e-postadresser."
    if "80" in text:
        return "Rubriken får vara högst 80 tecken."
    return "Skriv en kort rubrik utan personuppgifter."


@app.post("/api/arenden")
async def arende_ny(request: Request):
    """Skapa ett ärende. handling_id: koppla handlingen till det nya ärendet."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "EHT")  # registratorn, beslutsfattaren och EHT registrerar
    form = await request.form()
    typ = str(form.get("typ", "") or "ARENDE")
    rubrik = " ".join(str(form.get("rubrik", "")).split())
    if not rubrik and typ == "GDPR_RADERING":
        rubrik = "Begäran om radering enligt GDPR"
    if not rubrik:
        raise HTTPException(400, "Skriv en rubrik för ärendet.")
    hid = str(form.get("handling_id", "")).strip()
    conn = get_db()
    try:
        if hid and (not hid.isdecimal() or not conn.execute(
                "SELECT 1 FROM handling WHERE id = ? AND gallrad_at IS NULL", (int(hid),)).fetchone()):
            raise HTTPException(400, "Handlingen finns inte.")
        # Ärendet har ingen egen process: det är en struktur, och bevarandetiden kommer från handlingarna
        # (användaren 2026-11-10). Handlingens process följer med handlingen, inte ärendet.
        try:
            from .service import ARENDE_TYPER, ELEVARENDE_TYPER, ELEVARENDE_ROLLER
            if typ not in ARENDE_TYPER:
                raise HTTPException(400, "Välj en typ i listan.", headers={"X-Fel-Falt": "typ"})
            # Elevhälsoteamet skapar bara elevärenden, och ser inga handlingar i diariet (E1, E3).
            if user["roll"] == "EHT" and (typ not in ELEVARENDE_TYPER or hid):
                raise HTTPException(403, "Elevhälsoteamet skapar bara elevärenden.")
            from .eht import LARM_SKAL
            from .eht_mallar import ALLVAR
            larm = str(form.get("larm") or "").strip()
            if larm and larm not in LARM_SKAL:
                raise HTTPException(400, "Välj ett skäl i listan, eller Inget larm.", headers={"X-Fel-Falt": "larm"})
            allvar = str(form.get("allvar") or "").strip() if typ == "KRANKNING" else ""
            if allvar and allvar not in ALLVAR:
                raise HTTPException(400, "Välj vad kränkningen gäller i listan.", headers={"X-Fel-Falt": "allvar"})
            kannedom = None
            if typ == "PU_INCIDENT" and str(form.get("kannedom_at") or "").strip():
                # När skolan fick veta om incidenten: där börjar de 72 timmarna (artikel 33).
                from datetime import datetime, timedelta
                from zoneinfo import ZoneInfo
                from .service import stockholm_now as _nu
                try:
                    kannedom = datetime.fromisoformat(str(form.get("kannedom_at")).strip().replace(" ", "T"))
                except ValueError:
                    raise HTTPException(400, "Skriv när ni fick veta om incidenten, till exempel 2026-11-04 09:30.",
                                        headers={"X-Fel-Falt": "kannedom_at"})
                if kannedom.tzinfo is None:
                    kannedom = kannedom.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
                if kannedom > _nu() + timedelta(minutes=5):
                    raise HTTPException(400, "Tiden kan inte vara i framtiden.", headers={"X-Fel-Falt": "kannedom_at"})
            from .service import KLAGOMAL_TYPER, OMRADEN
            omrade = str(form.get("omrade") or "").strip() if typ in KLAGOMAL_TYPER else ""
            if omrade and omrade not in OMRADEN:
                raise HTTPException(400, "Välj vad klagomålet gäller i listan.", headers={"X-Fel-Falt": "omrade"})
            stod_steg = str(form.get("stod_steg") or "").strip() == "1"
            pids = list(dict.fromkeys(str(p).strip() for p in form.getlist("person_id") if str(p).strip().isdecimal()))[:30]
            ar_forsk = False
            if pids and typ in ELEVARENDE_TYPER:
                from .skolregister import ar_forskola
                prader = conn.execute(
                    f"SELECT typ, klass, enhet FROM person WHERE id IN ({','.join('?' * len(pids))}) AND typ = 'ELEV'",
                    [int(x) for x in pids],
                ).fetchall()
                ar_forsk = bool(prader) and all(ar_forskola(r["klass"], r["enhet"], conn) for r in prader)
            aid = arende_skapa(conn, rubrik, typ=typ, process_kod=None, aktor=("ANVANDARE", str(user["id"])),
                               allvar=allvar, kannedom=kannedom, omrade=omrade, stod_steg=stod_steg, forskola=ar_forsk)
        except ValueError as e:
            raise HTTPException(400, _rubrik_fel(e))
        if hid:
            handling_koppla(conn, int(hid), aid, aktor=("ANVANDARE", str(user["id"])))
            if typ == "GDPR_RADERING":
                from . import gdpr_radering as _gr
                _gr.klassa_inkommen_handling(conn, int(hid), aid, aktor=("ANVANDARE", str(user["id"])))
        elif typ == "GDPR_RADERING":
            from . import gdpr_radering as _gr
            _gr.registrera_begaran(
                conn, get_store(), aid, user,
                vad=str(form.get("radering_vad") or ""),
                kontakt=str(form.get("radering_kontakt") or ""),
                kanal=str(form.get("radering_kanal") or "MEJL"),
            )
        # Nytt elevärende från Elevkortet eller med eleverna valda i Nytt elevärende: de blir deltagare direkt
        # (användaren 2026-10-21 och 2026-10-23).
        if pids and typ in ELEVARENDE_TYPER and user["roll"] in ELEVARENDE_ROLLER:
            from .eht import deltagare_fran_person
            for pid in pids:
                deltagare_fran_person(conn, aid, int(pid), ("ANVANDARE", str(user["id"])))
        _via_chatten(conn, form, user, "arende", aid)
        if typ in ELEVARENDE_TYPER and user["roll"] in ELEVARENDE_ROLLER:
            # Larm och Vad gäller det? vid registreringen (användaren 2026-10-25). Rektorn får en notis och huvudmannen
            # en anmälan bara när lagen kräver det (skollagen 6 kap. 10 §), och alltid vid larm (eht.folj_lagen).
            from . import eht as _eht
            from .service import handelse_arenden
            ids_ = [a_["id"] for a_ in handelse_arenden(conn, aid)] or [aid]
            if allvar:
                with conn:
                    conn.executemany("UPDATE arende SET allvar = ? WHERE id = ?", [(allvar, i_) for i_ in ids_])
            if larm:
                _eht.larma(conn, user, aid, larm)
            for i_ in ids_:
                _eht.folj_lagen(conn, i_, user["id"])
        nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()[0]
        # Till ärendet, där rubriken och processen går att kontrollera och ändra direkt.
        if typ in ELEVARENDE_TYPER and user["roll"] in ELEVARENDE_ROLLER:
            return JSONResponse({"id": aid, "arende_nr": nr}, headers={"HX-Redirect": f"/eht/arenden/{aid}"},
                                background=_fyll_direkt(aid))
        if typ == "GDPR_RADERING":
            return JSONResponse({"id": aid, "arende_nr": nr},
                                headers={"HX-Redirect": f"/arenden/{aid}#gdpr-radering"})
        # Utan handling är ärendet bara en struktur: då säger kvittot det, och inte att en handling ligger i det
        # (användaren 2026-11-10).
        return JSONResponse({"id": aid, "arende_nr": nr},
                            headers={"HX-Redirect": f"/arenden/{aid}?klart={'ny-arende' if hid else 'ny-arende-tom'}#uppgifter"},
                            background=_klagomal_tvatta(aid) if typ == "KLAGOMAL" else None)
    finally:
        conn.close()


@app.post("/api/arenden/{id}/gdpr-radering/besvara")
async def arende_gdpr_radering_besvara(request: Request, id: int):
    """GR3: registrera standardsvar på begäran om radering (GDPR) som PDF, mejla om möjligt och avsluta ärendet."""
    from . import gdpr_radering
    from .service import ArendeStangt
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    svar_text = str(form.get("svar_text") or "")
    mottagare_epost = str(form.get("mottagare_epost") or "").strip()
    skicka_epost = str(form.get("skicka_epost") or "") == "1"
    conn = get_db()
    try:
        try:
            res = gdpr_radering.besvara(
                conn, get_store(), id, user, svar_text,
                mottagare_epost=mottagare_epost, skicka_epost=skicka_epost,
            )
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ArendeStangt as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            msg = str(e)
            if ": " in msg:
                falt, _, text = msg.partition(": ")
                raise HTTPException(400, text, headers={"X-Fel-Falt": falt})
            raise HTTPException(400, msg, headers={"X-Fel-Falt": "svar_text"})
        except gdpr_radering.EpostFel as e:
            raise HTTPException(
                502,
                f"E-posten gick inte att skicka ({e}). Inget är sparat. Försök igen, "
                "eller bocka ur e-post och ladda ner svars-PDF:en för att skicka själv.",
            )
        meddelande = (
            "Klart. Svaret är skickat med e-post, registrerat i ärendet och ärendet är avslutat."
            if res["epost_skickad"]
            else "Klart. Svaret är registrerat som PDF och ärendet är avslutat. Ladda ner svaret nedan för att skicka det."
        )
        return JSONResponse(res, headers=kvitto(meddelande, **{"HX-Redirect": f"/arenden/{id}"}))
    finally:
        conn.close()


@app.post("/api/handlingar/{id}/makulera")
async def handling_makulera(request: Request, id: int):
    """Makulera en felregistrering (registratorn). Numret står kvar i diariet, märkt makulerad, med skälet."""
    from .service import makulera
    user = require_role(request, "ADMIN")
    form = await request.form()
    conn = get_db()
    try:
        try:
            makulera(conn, id, str(form.get("skal", "")), str(form.get("text", "")), form.get("ersatt_av"),
                     store=get_store(), aktor=("ANVANDARE", str(user["id"])))
        except LookupError:
            raise HTTPException(404, "Handlingen finns inte.")
        except ValueError as e:
            # Pekar bara ut ett fält när felet gäller det fältet. Annars står felet vid knappen.
            m = str(e)
            falt = ("ersatt_av" if "numret" in m or "stå kvar" in m else "text" if "tecken" in m
                    else "skal" if "Välj varför" in m else None)
            raise HTTPException(400, m, headers={"X-Fel-Falt": falt} if falt else None)
        return Response(content=json.dumps({"ok": True}), media_type="application/json",
                        headers={"HX-Redirect": f"/handlingar/{id}"})
    finally:
        conn.close()


@app.get("/api/handlingar/{id}/sekretess-status")
async def handling_sekretess_status(request: Request, id: int):
    """Returnera sekretessstatus som HTML-fragment (för htmx-polling)."""
    require_role(request, "ADMIN", "SYSADMIN", "BESLUTSFATTARE")
    from .service import handling_hamta
    conn = get_db()
    try:
        try:
            h = handling_hamta(conn, id)
        except ValueError:
            raise HTTPException(404, "Handlingen finns inte.")
        if h["sekretess_ai_begard_at"]:
            # Fortsätt polla tills prövningen är klar
            return Response(
                '<span id="sekr-status" hx-get="/api/handlingar/{}/sekretess-status" hx-trigger="load delay:3s" hx-swap="innerHTML">AI-stödet prövar handlingen... <a href="/handlingar/{}">Uppdatera sidan</a></span>'.format(id, id),
                media_type="text/html")
        elif h["sekretess_ai_at"]:
            # Prövningen är klar – redirectera till handlingssidan för att uppdatera hela sidan
            return Response(status_code=303, headers={"HX-Redirect": f"/handlingar/{id}"})
        else:
            return Response("<span>Inte prövad än.</span>", media_type="text/html")
    finally:
        conn.close()


@app.post("/api/handlingar/{id}/sekretess-forslag")
async def handling_sekretess_forslag(request: Request, id: int):
    """Be AI-stödet pröva handlingen igen: klassa om och pröva sekretess."""
    user = require_role(request, "ADMIN", "SYSADMIN", "BESLUTSFATTARE")
    from .service import sekretess_begar
    conn = get_db()
    try:
        # Sätt tillbaka process_kod till NULL så att AI-stödet klassar om handlingen
        # (användaren 2026-10-12: "Pröva igen" ska inte bara pröva sekretess,
        # utan även återskapa beskrivning och säkerhetsnivå).
        h = conn.execute("SELECT process_kod FROM handling WHERE id = ?", (id,)).fetchone()
        if not h:
            raise HTTPException(404, "Handlingen finns inte.")
        conn.execute("UPDATE handling SET process_kod = NULL WHERE id = ?", (id,))
        if h["process_kod"]:  # säkerhetsgranskningen pass 03: ändringen syns i loggen
            logg(conn, "ANVANDARE", "UPDATE", "handling", id, aktor_id=str(user["id"]),
                 fore=json.dumps({"process_kod": h["process_kod"]}), orsak="Pröva igen")  # inget efter: AI-stödet klassar om
        conn.commit()
        antal = sekretess_begar(conn, [id], ("ANVANDARE", str(user["id"])))
        from .ai_narvaro import jobb_handling, jobb_header
        hdrs = {"HX-Refresh": "true", **jobb_header(jobb_handling(conn, id, user["roll"]), tyst_kvitto=True)}
        return Response(status_code=204, headers=hdrs)
    finally:
        conn.close()


@app.post("/api/ihp/utkast")
async def ihp_utkast(request: Request):
    """Spara utkastet till informationshanteringsplanen (registratorn). AI-stödet börjar granska det direkt."""
    from . import ihp
    user = require_role(request, "ADMIN")
    form = await request.form()
    conn = get_db()
    try:
        u = ihp.utkast(conn, user=user)
        try:
            plan = ihp.tolka_formular(form, ihp._komplettera(json.loads(u["plan_json"])))
        except ValueError as e:
            raise HTTPException(400, str(e))
        vid = ihp.spara_utkast(conn, plan, user)
    finally:
        conn.close()
    # SK6 (beslut av användaren 2026-12-16): när skolan har en egen redan fastställd plan tvingas ingen AI-granskning.
    if plan.get("egen_plan"):
        svar = "Klart. Utkastet för er egen plan är sparat. Välj den uppladdade planen och protokoll/underskrift nedan för att ta den i bruk."
        return Response(content=json.dumps({"ok": True}), media_type="application/json",
                        headers=kvitto(svar, **{"HX-Refresh": "true"}))
    # Nästa steg börjar av sig självt: AI-stödet granskar det sparade utkastet (fel hittat av användaren 2026-09-28:
    # efter Spara hände inget, och Granska låg högst upp på sidan utan att något pekade dit).
    from .ai_narvaro import jobb_ihp, jobb_header
    ai_hdr = {}
    try:
        jid = ihp.starta_ai(db_sokvag(), vid, "GRANSKA")
        c2 = get_db()
        try:
            ai_hdr = jobb_header(jobb_ihp(c2, jid, user["roll"]), tyst_kvitto=True)
        finally:
            c2.close()
        svar = "Klart. Utkastet är sparat. AI-stödet granskar det nu mot lagarna."
    except ValueError:
        svar = "Klart. Utkastet är sparat. AI-stödet arbetar redan med planen. Granska igen när det är klart."
    return Response(content=json.dumps({"ok": True}), media_type="application/json",
                    headers=kvitto(svar, **{"HX-Refresh": "true", **ai_hdr}))


@app.post("/api/ihp/granska")
async def ihp_granska(request: Request):
    """Låt AI-stödet granska utkastet mot lagarna (i bakgrunden)."""
    from . import ihp
    from .ai_narvaro import jobb_ihp, jobb_header
    user = require_role(request, "ADMIN")
    conn = get_db()
    try:
        u = ihp.utkast(conn, user=user)
    finally:
        conn.close()
    try:
        jid = ihp.starta_ai(db_sokvag(), u["id"], "GRANSKA")
    except ValueError as e:
        raise HTTPException(409, str(e))
    c2 = get_db()
    try:
        ai_hdr = jobb_header(jobb_ihp(c2, jid, user["roll"]), tyst_kvitto=True)
    finally:
        c2.close()
    return Response(content=json.dumps({"ok": True}), media_type="application/json", headers={"HX-Refresh": "true", **ai_hdr})


@app.post("/api/ihp/andra")
async def ihp_andra(request: Request):
    """Be AI-stödet föreslå ändringar enligt en instruktion. Registratorn godkänner eller avslår sedan."""
    from . import ihp
    from .ai_narvaro import jobb_ihp, jobb_header
    user = require_role(request, "ADMIN")
    form = await request.form()
    instruktion = " ".join(str(form.get("instruktion", "")).split())
    if len(instruktion) < 5:
        raise HTTPException(400, "Skriv vad som ska ändras.", headers={"X-Fel-Falt": "instruktion"})
    conn = get_db()
    try:
        u = ihp.utkast(conn, user=user)
    finally:
        conn.close()
    try:
        jid = ihp.starta_ai(db_sokvag(), u["id"], "ANDRA", instruktion[:2000])
    except ValueError as e:
        raise HTTPException(409, str(e))
    c2 = get_db()
    try:
        ai_hdr = jobb_header(jobb_ihp(c2, jid, user["roll"]), tyst_kvitto=True)
    finally:
        c2.close()
    return Response(content=json.dumps({"ok": True}), media_type="application/json", headers={"HX-Refresh": "true", **ai_hdr})


@app.post("/api/ihp/ai/{jid}/godkann")
async def ihp_ai_godkann(request: Request, jid: int):
    from . import ihp
    from .ai_narvaro import jobb_ihp, jobb_header
    user = require_role(request, "ADMIN")
    conn = get_db()
    try:
        try:
            ihp.godkann_ai_andring(conn, user, jid)
        except ValueError as e:
            raise HTTPException(400, str(e))
        vid = conn.execute("SELECT version_id FROM ihp_ai WHERE id = ?", (jid,)).fetchone()[0]
    finally:
        conn.close()
    ai_hdr = {}
    try:
        ny_jid = ihp.starta_ai(db_sokvag(), vid, "GRANSKA")  # det ändrade utkastet granskas direkt
        c2 = get_db()
        try:
            ai_hdr = jobb_header(jobb_ihp(c2, ny_jid, user["roll"]))
        finally:
            c2.close()
    except ValueError:
        pass
    return Response(content=json.dumps({"ok": True}), media_type="application/json", headers={"HX-Refresh": "true", **ai_hdr})


@app.post("/api/ihp/ai/{jid}/avsla")
async def ihp_ai_avsla(request: Request, jid: int):
    from . import ihp
    user = require_role(request, "ADMIN")
    conn = get_db()
    try:
        ihp.avsla_ai_andring(conn, user, jid)
        return Response(content=json.dumps({"ok": True}), media_type="application/json", headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/ihp/underskrift")
async def ihp_underskrift(request: Request):
    """Gör planen till ett dokument för styrelsens underskrift. Hittade AI-stödet brister, måste registratorn kryssa i
    att planen ska gå till styrelsen ändå. Planen gäller först när det underskrivna dokumentet är registrerat."""
    from . import ihp
    user = require_role(request, "ADMIN")
    form = await request.form()
    conn = get_db()
    try:
        try:
            sid = ihp.till_underskrift(conn, user, acceptera=form.get("acceptera") == "1")
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "acceptera"} if "kryssa" in str(e) else None)
        return Response(content=json.dumps({"ok": True, "id": sid}), media_type="application/json", headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/ihp/aktivera-egen")
async def ihp_aktivera_egen(request: Request):
    """Aktivera en egen redan fastställd informationshanteringsplan direkt utan AI-granskning eller ny underskrift (SK6)."""
    from . import ihp, styrdokument
    user = require_role(request, "ADMIN")
    form = await request.form()
    raw_hid = str(form.get("handling_id") or "").strip()
    if not raw_hid.isdecimal():
        raise HTTPException(400, "Välj den uppladdade handlingen för informationshanteringsplanen.",
                            headers={"X-Fel-Falt": "ihp-egen-handling"})
    conn = get_db()
    try:
        try:
            hid = ihp.aktivera_egen_plan(
                conn, get_store(), user, int(raw_hid),
                bekraftar=form.get("bekraftar") == "1",
                beslut_ref=form.get("beslut_ref") or None,
                beslut_paragraf=form.get("beslut_paragraf") or None,
            )
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))
        styrdokument.kopiera_tyst(conn, get_store())
    finally:
        conn.close()
    return Response(
        content=json.dumps({"ok": True, "handling_id": hid}),
        media_type="application/json",
        headers=kvitto("Klart. Er informationshanteringsplan gäller nu och styr bevarandetiderna i diariet.", **{"HX-Refresh": "true"}),
    )


@app.post("/api/ihp/skolregistret")
async def ihp_skolregistret(request: Request):
    """Lägg raderna om skolregistret i utkastet, för en plan som gjordes före dem (GR1). Styrelsen fastställer sedan planen."""
    from . import ihp
    user = require_role(request, "ADMIN")
    conn = get_db()
    try:
        plan = ihp._komplettera(json.loads(ihp.utkast(conn, user=user)["plan_json"]))
        ihp.spara_utkast(conn, ihp.lagg_till_skolregistret(plan), user)
    except ValueError as e:
        raise HTTPException(409, str(e))
    finally:
        conn.close()
    return {"ok": True}


@app.post("/api/ihp/mall")
async def ihp_mall(request: Request):
    """Ersätt utkastet med mallen."""
    from . import ihp
    user = require_role(request, "ADMIN")
    conn = get_db()
    try:
        ihp.spara_utkast(conn, ihp.mall(conn), user)
        return Response(content=json.dumps({"ok": True}), media_type="application/json", headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/lagwiki/kontrollera")
async def lagwiki_kontrollera(request: Request):
    """Hämta lagtexten nu och jämför med wikin (i bakgrunden)."""
    from . import lagkallor
    from .ai_narvaro import jobb_lagwiki, jobb_header
    user = require_role(request, "ADMIN")
    if not lagkallor.starta(db_sokvag()):
        raise HTTPException(409, "En kontroll pågår redan. Vänta tills den är klar.")
    ai_hdr = jobb_header(jobb_lagwiki(user["roll"]), tyst_kvitto=True)
    return Response(content=json.dumps({"ok": True}), media_type="application/json", headers={"HX-Refresh": "true", **ai_hdr})


@app.post("/api/lagwiki/intervall")
async def lagwiki_intervall(request: Request):
    from . import lagkallor
    user = require_role(request, "ADMIN")
    form = await request.form()
    v = str(form.get("intervall", ""))
    if v not in lagkallor.INTERVALL:
        raise HTTPException(400, "Välj hur ofta lagtexten ska kontrolleras.", headers={"X-Fel-Falt": "intervall"})
    conn = get_db()
    try:
        with conn:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('lagwiki_intervall', ?)", (v,))
            logg(conn, "ANVANDARE", "UPDATE", "installning", "lagwiki_intervall", efter=v, aktor_id=str(user["id"]))
    finally:
        conn.close()
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _Zi
    return Response(content=f"Sparat kl. {_dt.now(_Zi('Europe/Stockholm')).strftime('%H.%M')}.", media_type="text/html")


@app.post("/api/lagwiki/forslag/{fid}/godkann")
async def lagwiki_godkann(request: Request, fid: int):
    from . import lagkallor
    user = require_role(request, "ADMIN")
    form = await request.form()
    conn = get_db()
    try:
        try:
            lagkallor.godkann(conn, user, fid, str(form.get("text", "")))
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "text"})
        return Response(content=json.dumps({"ok": True}), media_type="application/json", headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/lagwiki/forslag/{fid}/avsla")
async def lagwiki_avsla(request: Request, fid: int):
    from . import lagkallor
    user = require_role(request, "ADMIN")
    conn = get_db()
    try:
        lagkallor.avsla(conn, user, fid)
        return Response(content=json.dumps({"ok": True}), media_type="application/json", headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/arenden/{id}/uppgifter")
async def arende_uppgifter(request: Request, id: int):
    """Ändra ärendets rubrik, typ och, för ett klagomål, vad det gäller (K11). Varje ändring loggas med gammalt och nytt
    värde."""
    from .service import arende_andra, namnvakt as _namnvakt
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    typ_nu = _far_arbeta_forst(user, id)
    form = await request.form()
    conn = get_db()
    try:
        from .service import ARENDE_TYPER, ELEVARENDE_TYPER, arende_ersatt
        if conn.execute("SELECT ersatt_av FROM arende WHERE id = ?", (id,)).fetchone()["ersatt_av"]:
            raise HTTPException(409, "Ärendet är felregistrerat och ändras inte. Ändra i ärendet som ersatte det.")
        ny_typ = form.get("typ")
        if ny_typ is not None and str(ny_typ) in ARENDE_TYPER and \
                (typ_nu in ELEVARENDE_TYPER) != (str(ny_typ) in ELEVARENDE_TYPER):
            # Typen bestämmer vem som ser ärendet (elevhälsans spärr), så ärendet byter inte typ (pass 03). Ett nytt
            # ärende av rätt typ tar över handlingarna, och det gamla finns kvar (F1–F4 i
            # docs/plan/2026-12-10_skannade_sidor_och_felregistrerat_arende.md). Registratorn ser elevärenden men
            # arbetar inte i dem (E4/E8 i docs/plan/2026-10-21_eht.md): hen kan flytta ett ärende in bakom spärren,
            # men bara rektorn tar ut ett.
            if typ_nu in ELEVARENDE_TYPER and user["roll"] != "BESLUTSFATTARE":
                raise HTTPException(403, "Bara rektorn flyttar ett elevärende till ett vanligt ärende.")
            if not form.get("bekrafta"):
                raise HTTPException(409, "Ett elevärende och ett vanligt ärende syns för olika personer. Därför byter "
                                         "ärendet inte typ. I stället gör diariet ett nytt ärende och flyttar "
                                         "handlingarna dit. Det gamla ärendet sparas, markerat som felregistrerat. "
                                         "Kryssa i rutan och spara igen.", headers={"X-Fel-Falt": "bekrafta"})
            try:
                ny = arende_ersatt(conn, id, str(ny_typ), rubrik=form.get("rubrik"),
                                   aktor=("ANVANDARE", str(user["id"])))
            except ValueError as e:
                raise HTTPException(409 if "rubrik" not in str(e) else 400,
                                    _rubrik_fel(e) if "rubrik ogiltig" in str(e) else str(e))
            nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (ny,)).fetchone()[0]
            from .service import far_arbeta_i_arende
            arbetar = far_arbeta_i_arende(user["roll"], str(ny_typ))
            return Response(content=json.dumps({"ersatt_av": ny}), media_type="application/json",
                            headers=kvitto(f"Klart. Handlingarna ligger nu i ärende {nr}."
                                           + ("" if arbetar else " Det är ett elevärende: elevhälsan och rektorn arbetar i det."),
                                           **{"HX-Redirect": f"/arenden/{ny}"}))
        try:
            # Ingen process: ärendets tid kommer från handlingarna (användaren 2026-11-10).
            andrat = arende_andra(conn, id, rubrik=form.get("rubrik"), typ=form.get("typ"),
                                  omrade=form.get("omrade"), aktor=("ANVANDARE", str(user["id"])))
        except LookupError:
            raise HTTPException(404, "Ärendet finns inte.")
        except ValueError as e:
            if str(e).startswith("omrade: "):
                raise HTTPException(400, str(e).removeprefix("omrade: "), headers={"X-Fel-Falt": "omrade"})
            raise HTTPException(400, _rubrik_fel(e) if "rubrik ogiltig" in str(e) else str(e),
                                headers={"X-Fel-Falt": "rubrik" if "rubrik" in str(e) else "typ"})
        namn_varn = bool(form.get("rubrik") is not None and _namnvakt(conn, id, form.get("rubrik")))
        meddelande = "Klart. Ärendets uppgifter är sparade." if andrat else "Inget ändrades."
        if namn_varn:
            meddelande += " Varning: rubriken verkar innehålla ett deltagarnamn. Byt ut namnet så att det inte syns i diariet."
        return Response(content=json.dumps({"andrade_falt": sorted(andrat), "namnvakt": namn_varn}), media_type="application/json",
                        headers=kvitto(meddelande, **{"HX-Refresh": "true"}),
                        background=_klagomal_tvatta(id) if andrat else None)  # rubriken för huvudmannen (2026-11-12)
    finally:
        conn.close()


def _far_arbeta_forst(user, id):
    """Behörighet före kontroll av indata (slutgranskningen 2026-10-17): 404/403 innan formuläret läses."""
    conn = get_db()
    try:
        return _far_arbeta(conn, user, id)
    finally:
        conn.close()


def _far_arbeta(conn, user, id):
    """E4/E5: ett elevärende sköts av elevhälsoteamet och rektorn, andra ärenden av registratorn och rektorn.
    Returnerar ärendets typ. 404 om ärendet inte finns, 403 för fel roll."""
    from .service import far_arbeta_i_arende
    a = conn.execute("SELECT typ FROM arende WHERE id = ?", (id,)).fetchone()
    if not a:
        raise HTTPException(404, "Ärendet finns inte.")
    if not far_arbeta_i_arende(user["roll"], a["typ"]):
        raise HTTPException(403, "Ett elevärende sköts av elevhälsoteamet och rektorn." if user["roll"] != "EHT"
                            else "Elevhälsoteamet arbetar bara med elevärenden.")
    return a["typ"]


def _person_i_registret(conn, arende_id, roll, namn):
    """Personen i skolregistret för en deltagare som skrivs in med namn i ett diarieärende, eller None. Bara när namnet
    finns exakt en gång bland de aktiva med samma sort (elev, personal, vårdnadshavare): två med samma namn slås aldrig
    ihop. Kopplingen ger personen sitt alias för huvudmannen (användaren 2026-11-12, regel H2 och H4). Elevärenden
    kopplar personer på elevhälsans sidor, och ändras inte här."""
    from .service import ELEVARENDE_TYPER
    a = conn.execute("SELECT typ FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if a is None or a["typ"] in ELEVARENDE_TYPER or roll not in ("ELEV", "PERSONAL", "VARDNADSHAVARE"):
        return None
    sokt = " ".join(namn.split()).casefold()
    traffar = [r[0] for r in conn.execute("SELECT id, namn FROM person WHERE typ = ? AND aktiv = 1", (roll,))
               if " ".join((r[1] or "").split()).casefold() == sokt]
    return traffar[0] if len(traffar) == 1 else None


@app.post("/api/arenden/{id}/deltagare")
async def arende_deltagare(request: Request, id: int):
    """Lägg till en deltagare i ärendet. Bara en människa gör det: AI-stödet lägger aldrig till deltagare
    (plan: docs/plan/2026-10-21_elevarende.md)."""
    from .service import deltagare_lagg_till, DELTAGAR_ROLLER, ArendeStangt
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "EHT")
    _far_arbeta_forst(user, id)
    form = await request.form()
    roll = str(form.get("roll", "")).strip()
    if roll not in DELTAGAR_ROLLER:
        raise HTTPException(400, "Välj en roll i listan.", headers={"X-Fel-Falt": "roll"})
    namn = " ".join(str(form.get("namn", "")).split())
    if not namn:
        raise HTTPException(400, "Skriv deltagarens namn.", headers={"X-Fel-Falt": "namn"})
    conn = get_db()
    try:
        try:
            did = deltagare_lagg_till(conn, id, roll, namn, enhet=form.get("enhet"), aktor=("ANVANDARE", str(user["id"])),
                                      person_id=_person_i_registret(conn, id, roll, namn))
        except LookupError:
            raise HTTPException(404, "Ärendet finns inte.")
        except ValueError as e:
            raise HTTPException(409 if isinstance(e, ArendeStangt) else 400, str(e))
        # En elev till i ett elevärende får ett eget ärende i samma händelse (användaren 2026-10-24): visa det.
        hamnade = conn.execute("SELECT arende_id FROM arende_deltagare WHERE id = ?", (did,)).fetchone()[0]
        if hamnade != id:
            return JSONResponse({"ok": True, "arende_id": hamnade},
                                headers={"HX-Redirect": f"/eht/arenden/{id}?eget={hamnade}#handelse"})
        return Response(content=json.dumps({"ok": True}), media_type="application/json",
                        headers={"HX-Refresh": "true"}, background=_klagomal_tvatta(id))  # namnet byts mot alias
    finally:
        conn.close()


@app.post("/api/arenden/{id}/deltagare/{did}/andra")
async def arende_deltagare_andra(request: Request, id: int, did: int):
    """P1.2: rätta en felregistrerad deltagare i ett öppet ärende. Loggas utan personnamn."""
    from .service import deltagare_andra, ArendeStangt
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "EHT")
    _far_arbeta_forst(user, id)
    form = await request.form()
    conn = get_db()
    try:
        try:
            deltagare_andra(conn, id, did, roll=form.get("roll"), namn=form.get("namn"),
                            enhet=form.get("enhet"), aktor=("ANVANDARE", str(user["id"])))
        except LookupError:
            raise HTTPException(404, "Deltagaren finns inte i ärendet.")
        except ArendeStangt as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            msg = str(e)
            falt = "roll" if msg.startswith("roll: ") else ("namn" if msg.startswith("namn: ") else None)
            raise HTTPException(400, msg.split(": ", 1)[1] if falt else msg,
                                headers={"X-Fel-Falt": falt} if falt else None)
        return Response(content=json.dumps({"ok": True}), media_type="application/json",
                        headers=kvitto("Klart. Deltagaren är ändrad.", **{"HX-Refresh": "true"}),
                        background=_klagomal_tvatta(id))
    finally:
        conn.close()


@app.post("/api/arenden/{id}/deltagare/{did}/ta-bort")
async def arende_deltagare_ta_bort(request: Request, id: int, did: int):
    """P1.2: ta bort en felregistrerad deltagare ur ett öppet ärende. Loggas utan personnamn."""
    from .service import deltagare_ta_bort, ArendeStangt
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "EHT")
    _far_arbeta_forst(user, id)
    form = await request.form()
    conn = get_db()
    try:
        try:
            deltagare_ta_bort(conn, id, did, orsak=form.get("orsak"), aktor=("ANVANDARE", str(user["id"])))
        except LookupError:
            raise HTTPException(404, "Deltagaren finns inte i ärendet.")
        except ArendeStangt as e:
            raise HTTPException(409, str(e))
        return Response(content=json.dumps({"ok": True}), media_type="application/json",
                        headers=kvitto("Klart. Deltagaren är borttagen ur ärendet.", **{"HX-Refresh": "true"}),
                        background=_klagomal_tvatta(id))
    finally:
        conn.close()


@app.post("/api/arenden/{id}/uppgift")
async def arende_uppgift(request: Request, id: int):
    """Lägg till en uppgift i ärendet: vad som ska göras, av vem och till vilken dag. Grind 2 (plan: docs/plan/2026-10-21_elevarende.md): en uppgift utan den som ska göra den eller utan dag är bara en notering."""
    from .service import uppgift_lagg_till, ArendeStangt
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "EHT")
    _far_arbeta_forst(user, id)
    form = await request.form()
    text = " ".join(str(form.get("text", "")).split())
    if not text:
        raise HTTPException(400, "Skriv vad som ska göras.", headers={"X-Fel-Falt": "text"})
    if not str(form.get("ansvarig", "")).strip():
        raise HTTPException(400, "Välj vem som ska göra uppgiften.", headers={"X-Fel-Falt": "ansvarig"})
    if not str(form.get("tidsmal_at", "")).strip():
        raise HTTPException(400, "Ange vilken dag uppgiften ska vara klar.", headers={"X-Fel-Falt": "tidsmal_at"})
    conn = get_db()
    try:
        try:
            uppgift_lagg_till(conn, id, text, ansvarig=form.get("ansvarig"), tidsmal_at=form.get("tidsmal_at"),
                              aktor=("ANVANDARE", str(user["id"])), instruktion=form.get("instruktion"))
        except LookupError:
            raise HTTPException(404, "Ärendet finns inte.")
        except ValueError as e:
            msg = str(e)
            ansv_fel = any(w in msg.lower() for w in ("ansvar", "göra uppgiften", "personal", "e-post", "domän", "elev"))
            raise HTTPException(409 if isinstance(e, ArendeStangt) else 400, msg,
                                headers={} if isinstance(e, ArendeStangt) else {"X-Fel-Falt": "ansvarig" if ansv_fel else "tidsmal_at"})
        return Response(content=json.dumps({"ok": True}), media_type="application/json",
                        headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/arenden/{id}/tilldela")
async def tilldela_arende(request: Request, id: int):
    """Sätt vem som ansvarar för ärendet och senast vilken dag det ska vara klart. En tom
    tilldelad_id tar bort ansvarigen (beslut: docs/plan/2026-10-21_elevarende.md, P0.5)."""
    from .service import arende_tilldela
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "EHT")
    _far_arbeta_forst(user, id)
    form = await request.form()
    tilldelad_id = str(form.get("tilldelad_id", "")).strip()
    tidsmal_at = str(form.get("tidsmal_at", "")).strip()
    conn = get_db()
    try:
        try:
            arende_tilldela(conn, id, tilldelad_id, tidsmal_at=tidsmal_at, aktor=("ANVANDARE", str(user["id"])))
        except LookupError:
            raise HTTPException(404, "Ärendet finns inte.")
        except ValueError as e:
            fel = str(e)
            raise HTTPException(400, fel, headers={"X-Fel-Falt": "tidsmal_at" if "ÅÅÅÅ-MM-DD" in fel else "tilldelad_id"})
        return Response(content=json.dumps({"ok": True}), media_type="application/json",
                        headers={"HX-Refresh": "true"}, background=_fyll_direkt(id) if tilldelad_id else None)
    finally:
        conn.close()


@app.post("/api/arenden/{id}/eht-inbjudan")
async def eht_bjud_in_endpoint(request: Request, id: int):
    """Rektorn bjuder in någon i elevhälsan till ett ärende som inte är ett elevärende (användaren 2026-11-03)."""
    from .service import eht_bjud_in, ArendeStangt
    user = require_role(request, "BESLUTSFATTARE")
    form = await request.form()
    uid = str(form.get("anvandare_id", "")).strip()
    if not uid.isdecimal():
        raise HTTPException(400, "Välj någon i elevhälsan.", headers={"X-Fel-Falt": "anvandare_id"})
    conn = get_db()
    try:
        try:
            ny = eht_bjud_in(conn, id, int(uid), user["id"])
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ArendeStangt as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "anvandare_id"})
        return Response(content=json.dumps({"ok": True, "redan": not ny}), media_type="application/json",
                        headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/arenden/{id}/eht-inbjudan/{uid}/ta-bort")
async def eht_ta_bort_inbjudan_endpoint(request: Request, id: int, uid: int):
    """Rektorn tar bort en inbjudan. Det som den inbjudna har lagt till står kvar i ärendet."""
    from .service import eht_ta_bort_inbjudan
    user = require_role(request, "BESLUTSFATTARE")
    conn = get_db()
    try:
        if not eht_ta_bort_inbjudan(conn, id, uid, user["id"]):
            raise HTTPException(404, "Inbjudan finns inte.")
        return Response(content=json.dumps({"ok": True}), media_type="application/json", headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/arenden/{id}/uppgift/{uppgift_id}/klar")
async def markera_uppgift_klar(request: Request, id: int, uppgift_id: int):
    """Markera en uppgift i ärendet som gjord, så att den inte längre står som väntande (P0.6 i docs/plan/2026-10-21_elevarende.md)."""
    from .service import uppgift_klar
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "EHT")
    _far_arbeta_forst(user, id)
    conn = get_db()
    try:
        from . import eht_mallar
        urad = conn.execute("SELECT mall FROM arende_uppgift WHERE id = ? AND arende_id = ?",
                            (uppgift_id, id)).fetchone()
        if urad and urad["mall"] == "SVAR_HUVUDMAN":
            # Styrelsens begäran besvaras i formuläret, så att svaret blir en handling och styrelsen får det (2026-11-15).
            raise HTTPException(409, "Svara huvudman i uppgiftens formulär. Då blir svaret en handling.")
        if urad and eht_mallar.bara_rektorn(urad["mall"], user):
            raise HTTPException(403, "Bara rektorn kan göra det här steget.")
        # IMY-steget i en personuppgiftsincident: anmäldes den till IMY? Styrelsen ser svaret (styrelsens rum S8).
        imy = (await request.form()).get("imy") if urad and urad["mall"] == "IMY_72H" else None
        if imy is not None and imy not in ("ANMALD", "INTE_ANMALD"):
            raise HTTPException(400, "Välj om incidenten anmäldes till IMY.", headers={"X-Fel-Falt": "imy"})
        try:
            uppgift_klar(conn, id, uppgift_id, aktor=("ANVANDARE", str(user["id"])))
        except LookupError:
            raise HTTPException(404, "Uppgiften finns inte i ärendet.")
        except ValueError as e:
            raise HTTPException(409, str(e))
        if imy:
            with conn:
                conn.execute("UPDATE arende_uppgift SET data = ? WHERE id = ?", (json.dumps({"imy": imy}), uppgift_id))
                logg(conn, "ANVANDARE", "UPDATE", "arende_uppgift", uppgift_id, aktor_id=str(user["id"]),
                     efter=json.dumps({"imy": imy}), kanal="arende_uppgift")
        return Response(content=json.dumps({"ok": True}), media_type="application/json",
                        headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/arenden/{id}/uppgift/{uppgift_id}/angra")
async def angra_uppgift_klar(request: Request, id: int, uppgift_id: int):
    """Ångra att en uppgift markerades som gjord (NS7). Samma behörighet som att markera den; elevärenden har formulär."""
    from . import eht_mallar
    from .service import uppgift_angra
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    _far_arbeta_forst(user, id)
    conn = get_db()
    try:
        rad = conn.execute("SELECT mall FROM arende_uppgift WHERE id = ? AND arende_id = ?", (uppgift_id, id)).fetchone()
        if rad and eht_mallar.bara_rektorn(rad["mall"], user):
            raise HTTPException(403, "Bara rektorn kan göra det här steget.")
        try:
            uppgift_angra(conn, id, uppgift_id, aktor=("ANVANDARE", str(user["id"])))
        except LookupError:
            raise HTTPException(404, "Uppgiften finns inte i ärendet.")
        except ValueError as e:
            raise HTTPException(409, str(e))
        return Response(content=json.dumps({"ok": True}), media_type="application/json", headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/arenden/{id}/ta-bort")
async def arende_ta_bort_endpoint(request: Request, id: int):
    """Ta bort ärendet. Handlingarna i det ligger kvar i diariet, utan ärende (användaren 2026-11-10)."""
    from .service import arende_ta_bort
    user = require_role(request, "ADMIN", "SYSADMIN")
    conn = get_db()
    try:
        try:
            antal = arende_ta_bort(conn, id, aktor=("ANVANDARE", str(user["id"])),
                                   roll=user.get("rollkod") or user["roll"])
        except LookupError:
            raise HTTPException(404, "Ärendet finns inte.")
        except ValueError as e:
            raise HTTPException(409, str(e))
        svar = ("Ärendet är borttaget. " + (f"{antal} handlingar ligger kvar i diariet, utan ärende."
                                            if antal else "Det fanns inga handlingar i det."))
        return Response(content=json.dumps({"ok": True, "handlingar": antal}), media_type="application/json",
                        headers=kvitto(svar, **{"HX-Redirect": "/"}))
    finally:
        conn.close()


# --- Klagomål till huvudmannen (flyttat till klagomal_rutter.py 2026-11-22) ------------------------------------------
from .klagomal_rutter import klagomal_tvatta as _klagomal_tvatta  # noqa: E402



def _klagomalsarende(conn, id):
    """Ärendet för vägarna som lägger dokument i ett klagomål: bara ett öppet ärende av typen Klagomål. Andra ärenden
    får sina handlingar från ärendesidan (Lägg till), och elevärenden från elevhälsans sidor (beslut B6 2026-11-11:
    förut gällde vägarna alla ärenden, också för huvudmannen)."""
    from . import klagomal
    a = conn.execute("SELECT status, typ FROM arende WHERE id = ?", (id,)).fetchone()
    if a is None:
        raise HTTPException(404, "Ärendet finns inte.")
    if a["typ"] != klagomal.TYP:
        raise HTTPException(409, "Här läggs bara dokument i ett klagomål. I andra ärenden: Lägg till på ärendesidan.")
    if a["status"] == "AVSLUTAD":
        raise HTTPException(409, "Ärendet är avslutat. Det går inte att lägga till handlingar i det.")
    return a


@app.post("/api/arenden/{id}/bilaga")
async def arende_bilaga(request: Request, id: int):
    """Ladda upp en fil till ett klagomål: den blir en handling i diariet och läggs i ärendet."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "HUVUDMAN")
    form = await request.form()
    fil = form.get("file")
    fel_fil = {"X-Fel-Falt": "file"}
    if not fil or not hasattr(fil, "read"):
        raise HTTPException(400, "Välj en fil.", headers=fel_fil)
    data = await fil.read(MAX_FIL + 1)
    if len(data) > MAX_FIL:
        raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.",
                            headers=fel_fil)
    if not data:
        raise HTTPException(400, "Filen är tom.", headers=fel_fil)
    conn = get_db()
    try:
        _klagomalsarende(conn, id)
        from .intake import ingest
        from .service import handling_koppla
        try:
            hid = ingest(conn, get_store(), data, fil.filename or "bilaga", fil.content_type or "application/octet-stream",
                         aktor=("ANVANDARE", str(user["id"])), kanal="UPLOAD")
            handling_koppla(conn, hid, id, aktor=("ANVANDARE", str(user["id"])))
        except ValueError as e:
            raise HTTPException(400, str(e), headers=fel_fil)
        return JSONResponse({"handling_id": hid},
                            headers=kvitto("Klart. Filen är registrerad och ligger i ärendet.",
                                           **{"HX-Refresh": "true"}), background=_klagomal_tvatta(id))
    finally:
        conn.close()


@app.post("/api/arenden/{id}/koppla-handling")
async def arende_koppla_handling(request: Request, id: int):
    """Lägg en handling som redan finns i diariet i ett klagomål, med dess diarienummer (2026-0031-00099, eller bara
    löpnumret 00099). Registratorn och rektorn: huvudmannen ser inte diariet och får inte hämta handlingar ur det
    (beslut B6 2026-11-11). En handling i ett elevärende flyttas inte den här vägen."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    nyckel = str(form.get("handling", "")).strip()
    conn = get_db()
    try:
        _klagomalsarende(conn, id)
        from .service import ELEVARENDE_TYPER, handling_koppla, ur_arende_hinder
        # 2026-0031-00099, 2026-00099 (som löpnumret sparas) eller bara 00099.
        m = re.fullmatch(r"\s*(?:\d{4}-(?:\d{4}-)?)?(\d{5,})\s*", nyckel)
        # Löpnumret är unikt för alla år (service.diarienummer). Ett kortare tal är inget diarienummer: förut togs
        # det som handlingens id (granskningen 2026-11-11, F10).
        rad = conn.execute(
            "SELECT h.id, h.arende_id, a.typ, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
            "WHERE h.lopnr IS NOT NULL AND CAST(substr(h.lopnr, 6) AS INTEGER) = ? AND h.gallrad_at IS NULL "
            "AND h.makulerad_at IS NULL", (int(m.group(1)),)).fetchone() if m else None
        if rad is None:
            raise HTTPException(400, "Hittar ingen handling med det diarienumret. Skriv till exempel 2026-0031-00099.",
                                headers={"X-Fel-Falt": "handling"})
        if rad["arende_id"] == id:
            raise HTTPException(409, "Handlingen ligger redan i ärendet.")
        if rad["typ"] in ELEVARENDE_TYPER:
            raise HTTPException(409, "Handlingen ligger i ett elevärende. Den flyttas inte härifrån.")
        if rad["arende_id"]:
            hinder = ur_arende_hinder(conn, rad["id"])  # till exempel en begäran eller ett beslut i sitt ärende
            if hinder:
                raise HTTPException(409, f"Handlingen ligger i ärende {rad['arende_nr']} och kan inte flyttas. {hinder}")
        handling_koppla(conn, rad["id"], id, aktor=("ANVANDARE", str(user["id"])))
        return Response(content=json.dumps({"ok": True, "handling_id": rad["id"]}), media_type="application/json",
                        headers=kvitto("Klart. Handlingen ligger nu i ärendet.", **{"HX-Refresh": "true"}),
                        background=_klagomal_tvatta(id))
    finally:
        conn.close()


@app.post("/api/arenden/{aid}/ta-bort-handling")
async def arende_ta_bort_handling(request: Request, aid: int):
    """Ta bort en handling ur ärendet. Handlingen finns kvar i diariet, utan ärende."""
    from .service import handling_ur_arende
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    _far_arbeta_forst(user, aid)
    form = await request.form()
    hid = str(form.get("handling_id", ""))
    if not hid.isdecimal():
        raise HTTPException(400, "Ogiltig handling.")
    conn = get_db()
    try:
        if not conn.execute("SELECT 1 FROM handling WHERE id = ? AND arende_id = ?", (int(hid), aid)).fetchone():
            raise HTTPException(404, "Handlingen ligger inte i det här ärendet.")
        try:
            handling_ur_arende(conn, int(hid), aktor=("ANVANDARE", str(user["id"])))
        except ValueError as e:
            raise HTTPException(409, str(e))
        return Response(content=json.dumps({"ok": True}), media_type="application/json",
                        headers=kvitto(f"Klart. Handling {hid} är borttagen ur ärendet. Den finns kvar i diariet, utan ärende.",
                                       **{"HX-Refresh": "true"}))
    finally:
        conn.close()


@app.post("/api/handlingar/{id}/arende")
async def handling_till_arende(request: Request, id: int):
    """Koppla en handling till ett befintligt ärende (ärendenummer, till exempel 2027-0003)."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")  # registratorn och beslutsfattaren registrerar
    form = await request.form()
    nr = str(form.get("arende_nr", "")).strip()
    conn = get_db()
    try:
        if not conn.execute("SELECT 1 FROM handling WHERE id = ? AND gallrad_at IS NULL", (id,)).fetchone():
            raise HTTPException(404, "Handlingen finns inte.")
        a = conn.execute("SELECT id, status FROM arende WHERE arende_nr = ?", (nr,)).fetchone()
        if not a:
            raise HTTPException(400, f"Det finns inget ärende med numret {nr or '(tomt)'}. Skriv till exempel 2027-0003.")
        if a["status"] == "AVSLUTAD":
            raise HTTPException(409, "Ärendet är avslutat. Välj ett öppet ärende.")
        # Både ärendet som handlingen ligger i och det nya: ett elevärende sköts av elevhälsan och rektorn (pass 03).
        fran = conn.execute("SELECT arende_id FROM handling WHERE id = ?", (id,)).fetchone()["arende_id"]
        if fran:
            _far_arbeta(conn, user, fran)
        _far_arbeta(conn, user, a["id"])
        handling_koppla(conn, id, a["id"], aktor=("ANVANDARE", str(user["id"])))
        _via_chatten(conn, form, user, "handling", id)
        if form.get("tillbaka") == "arende":
            # Från ärendesidan: stanna där, så att man ser handlingen i listan och kan lägga till fler.
            return JSONResponse({"arende_id": a["id"]}, headers=kvitto(
                f"Klart. Handling {id} ligger nu i ärende {nr}.", **{"HX-Refresh": "true"}))
        return JSONResponse({"arende_id": a["id"]}, headers={"HX-Redirect": f"/handlingar/{id}"})
    finally:
        conn.close()


@app.post("/api/begaran")
async def begaran_endpoint(request: Request):
    """Registrera en begäran per telefon eller besök."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")  # registratorn och beslutsfattaren registrerar
    is_json = request.headers.get("content-type", "").startswith("application/json")
    if is_json:
        body = await request.json()
        handling_ids = []
        if isinstance(body.get("handling_ids"), list):
            try:
                handling_ids = [int(x) for x in body["handling_ids"]]
            except (ValueError, TypeError):
                raise HTTPException(400, "Ogiltig handling.")
    else:
        form = await request.form()
        body = dict(form)
        try:
            handling_ids = [int(x) for x in form.getlist("handling_ids")]
        except ValueError:
            raise HTTPException(400, "Ogiltig handling.")

    text = str(body.get("text", "")).strip()
    kanal = body.get("kanal", "TELEFON")
    typ = body.get("typ", "TF")
    kalla_handling_id = body.get("kalla_handling_id")
    sokande = body.get("sokande")
    kontakt = body.get("kontakt")
    onskad_form = body.get("onskad_form")

    # Om källan anges, krävs den men texten får saknas.
    if not text and not kalla_handling_id:
        raise HTTPException(400, "Skriv kort vad personen begär.")
    if not kanal:
        # Webbsidan kräver ett val. API-anrop utan kanal får telefon som förr.
        if request.headers.get("HX-Request"):
            raise HTTPException(400, "Välj hur begäran kom in.")
        kanal = "TELEFON"
    if kanal not in ("TELEFON", "BESOK", "MEJL", "BREV"):
        raise HTTPException(400, "Välj hur begäran kom in.")
    if typ not in ("TF", "GDPR"):
        raise HTTPException(400, "Ogiltig kanal eller typ.")

    conn = get_db()
    try:
        if kalla_handling_id:
            kalla_handling_id = int(kalla_handling_id)
            h = conn.execute("SELECT id FROM handling WHERE id = ? AND gallrad_at IS NULL",
                            (kalla_handling_id,)).fetchone()
            if not h:
                raise HTTPException(400, "Källan finns inte eller är gallrad.")
        else:
            kalla_handling_id = None

        try:
            bid, aid = begaran_skapa(conn, text=text, kanal=kanal, typ=typ,
                                     kalla_handling_id=kalla_handling_id,
                                     sokande=sokande, kontakt=kontakt,
                                     onskad_form=onskad_form or None,
                                     handling_ids=handling_ids or None,
                                     aktor=("ANVANDARE", str(user["id"])))
        except ValueError as e:
            raise HTTPException(409 if hasattr(e, "begaran_id") else 400, str(e))
        from .ai_narvaro import jobb_begaran, jobb_header
        ai_hdr = jobb_header(jobb_begaran(conn, bid, user["roll"]))
        if request.headers.get("HX-Request"):
            resp = {"id": bid, "arende_id": aid}
            return Response(content=json.dumps(resp),
                           headers={"HX-Redirect": f"/begaran/{bid}", **ai_hdr},
                           media_type="application/json")
        return JSONResponse({"id": bid, "arende_id": aid}, headers=ai_hdr or None)
    finally:
        conn.close()


@app.post("/api/handlingar/{id}/begaran-forslag")
async def begaran_forslag_svar_endpoint(request: Request, id: int):
    """Svara på AI-stödets förslag om att handlingen är en begäran (docs/plan/2026-12-11_ai_begaran_vantar_pa_registratorn.md, B3)."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    svar = str((await request.form()).get("svar", ""))
    if svar not in ("ja", "nej"):
        raise HTTPException(400, "Välj ja eller nej.", headers={"X-Fel-Falt": "svar"})
    from .service import begaran_forslag_svara
    conn = get_db()
    try:
        if not conn.execute("SELECT 1 FROM handling WHERE id = ?", (id,)).fetchone():
            raise HTTPException(404, "Handlingen finns inte.")
        try:
            ny = begaran_forslag_svara(conn, id, svar == "ja", ("ANVANDARE", str(user["id"])))
        except LookupError as e:
            raise HTTPException(409, str(e))
        if ny is None:
            return JSONResponse({"ok": True}, headers=kvitto("Klart. Handlingen är inte en begäran. Godkänn den som vanligt.",
                                                             **{"HX-Refresh": "true"}))
        bid, aid = ny
        from .ai_narvaro import jobb_begaran, jobb_header
        ai_hdr = jobb_header(jobb_begaran(conn, bid, user["roll"]))
        return JSONResponse({"id": bid, "arende_id": aid}, headers={"HX-Redirect": f"/begaran/{bid}", **ai_hdr})
    finally:
        conn.close()


@app.post("/api/begaran/{id}/beslut")
async def begaran_beslut(request: Request, id: int):
    """Utlämnande, delvis avslag eller avslag med maskningar.

    JSON (API-klienter) eller formulär (beslutsvyn). Från formuläret tas filerna
    från begaran_handling på servern, aldrig från klienten.
    """
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    ar_json = request.headers.get("content-type", "").startswith("application/json")
    if ar_json:
        body = await request.json()
        maskning_ids = [int(x) for x in body.get("maskning_ids", []) if str(x).isdecimal()]
        med_forbehall = bool(body.get("med_forbehall")) or bool(str(body.get("forbehall") or "").strip())
    else:
        form = await request.form()
        body = {k: form.get(k) for k in form.keys()}
        maskning_ids = [int(x) for x in form.getlist("maskning_ids") if str(x).isdecimal()]
        body["checklista"] = {k: bool(form.get(k)) for k in ("andra_system", "lagrum_varje_ruta", "resten_lamnas_ut")}
        med_forbehall = bool(form.get("med_forbehall"))

    body["med_forbehall"] = med_forbehall
    body["forbehall"] = str(body.get("forbehall") or "").strip() if med_forbehall else ""
    fb_check = body.get("forbehall_check") if isinstance(body.get("forbehall_check"), dict) else {}
    for _fk in ("forbehall_inte_maska", "forbehall_undanrojer", "forbehall_legitimation"):
        if not ar_json:
            fb_check[_fk] = bool(form.get(_fk))
        else:
            fb_check.setdefault(_fk, bool(body.get(_fk)))
    body["forbehall_check"] = fb_check

    typ = body.get("typ")
    if typ not in ("UTLAMNANDE", "DELVIS_AVSLAG", "AVSLAG"):
        raise HTTPException(400, f"ogiltig typ: {typ}")
    # G24 (genomgång 2026-12-05): ett utlämnande med maskning är ett delvis avslag (6 kap. 7 § OSL). Förut blev det
    # "lämnas ut i sin helhet" utan lagrum och besvärshänvisning, fast rutorna var svärtade.
    if typ == "UTLAMNANDE" and maskning_ids:
        typ = "DELVIS_AVSLAG"
    # F1: endast användare med delegation (kan_besluta) får besluta om maskning, avslag eller förbehåll.
    if med_forbehall and not user.get("kan_besluta"):
        raise HTTPException(403, "Bara den som har delegation får besluta om utlämnande med förbehåll (10 kap. 14 § OSL).")
    if (typ != "UTLAMNANDE" or maskning_ids) and not user.get("kan_besluta"):
        raise HTTPException(403, "Bara den som har delegation får besluta om maskning eller avslag.")
    # F2: förbehåll bara vid utlämnande, aldrig på helt avslag.
    if med_forbehall and typ == "AVSLAG":
        raise HTTPException(400, "Förbehåll kan bara användas när handlingar lämnas ut, inte vid helt avslag.",
                            headers={"X-Fel-Falt": "forbehall"})
    # Step-up krävs när användaren har kan_besluta (delegerad beslutsrätt).
    if user.get("kan_besluta"):
        steg_bekrafta(request, user, body.get("step_up"))

    conn = get_db()
    store = get_store()
    try:
        # Skyddade personuppgifter (användaren 2026-10-23): bara den som har delegation prövar, också ett utlämnande
        # utan maskning.
        from .service import skydd_i_begaran
        if not user.get("kan_besluta") and skydd_i_begaran(conn, id):
            raise HTTPException(403, "En person i handlingarna har skyddade personuppgifter. Den som har delegation "
                                     "prövar och beslutar.")
        # Ett diarieutdrag med dolda uppgifter är ett delvis avslag (användaren 2026-11-15).
        from .service import utdrag_delvis, UTDRAG_DELVIS_TEXT
        if not user.get("kan_besluta") and utdrag_delvis(conn, id):
            raise HTTPException(403, UTDRAG_DELVIS_TEXT)
        if ar_json:
            fil_ids = [int(x) for x in body.get("fil_ids", []) if str(x).isdecimal()]
            lagrum = list(body.get("lagrum", []))
        else:
            fil_ids = [r[0] for r in conn.execute(
                "SELECT f.id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id "
                "WHERE bh.begaran_id = ? AND f.roll IN ('ORIGINAL', 'BILAGA') ORDER BY f.handling_id, f.id", (id,))]
            # Lagrummen från prövningen av varje handling (sekretess eller delvis sekretess).
            lagrum = [r[0] for r in conn.execute(
                "SELECT DISTINCT lagrum FROM begaran_handling WHERE begaran_id = ? AND status IN ('DELVIS', 'SEKRETESS') "
                "AND lagrum IS NOT NULL AND lagrum != ''", (id,))]
            # Diarieutdraget: ett lagrum för varje sorts uppgift som är dold, uppräknade i prövningen (L1).
            from .service import diarieutdrag_i_begaran, utdrag_lagrum
            for hid in diarieutdrag_i_begaran(conn, id):
                m = conn.execute("SELECT motivering FROM begaran_handling WHERE begaran_id = ? AND handling_id = ? "
                                 "AND status = 'DELVIS'", (id, hid)).fetchone()
                lagrum += [x for x in utdrag_lagrum(m[0] if m else "") if x not in lagrum]
            if (typ != "UTLAMNANDE" or med_forbehall) and not lagrum:
                # Annars sekretessmarkeringen på handlingarna.
                from .katalog import LAGRUM as _kanda
                for (m,) in conn.execute("SELECT h.sekretess_lagrum FROM begaran_handling bh JOIN handling h "
                                         "ON h.id = bh.handling_id WHERE bh.begaran_id = ?", (id,)):
                    lagrum += [x for x in json.loads(m or "[]") if x in _kanda and x not in lagrum]
        if med_forbehall:
            from .katalog import LAGRUM as _kanda_fb
            fb_lag = str(body.get("forbehall_lagrum") or "").strip()
            if fb_lag:
                if fb_lag not in _kanda_fb:
                    raise HTTPException(400, "Välj ett giltigt lagrum i listan för förbehållet.",
                                        headers={"X-Fel-Falt": "forbehall_lagrum"})
                if fb_lag not in lagrum:
                    lagrum.append(fb_lag)
        if maskning_ids and not ar_json:
            # Sidan var gammal: en handling har tagits bort ur begäran efter att sidan visades (2026-10-09).
            tillatna = set(fil_ids) | {r[0] for r in conn.execute(
                f"SELECT id FROM fil WHERE harledd_fran IN ({','.join('?' * len(fil_ids))})", fil_ids)} if fil_ids else set()
            if any(r[0] not in tillatna for r in conn.execute(
                    f"SELECT fil_id FROM maskning WHERE id IN ({','.join('?' * len(maskning_ids))})", maskning_ids)):
                raise HTTPException(409, "Listan med handlingar har ändrats. Ladda om sidan och besluta igen.")
        # G24: AI-stödet tror att en handling som någon lade till inte hör till begäran. Samma villkor som varningen
        # på beslutssidan (beslutsvy.beslut_data, "invandningar"); kryssrutan kontrolleras också här, utom när
        # registratorn redan granskat och lämnat över begäran till beslutsfattaren (beslut av användaren 2026-12-15).
        from .beslutsvy import begaran_via_registrator
        via_reg = user["roll"] == "BESLUTSFATTARE" and begaran_via_registrator(conn, id)
        if not via_reg and not body.get("ai_invandning_last") and conn.execute(
                "SELECT 1 FROM begaran_handling WHERE begaran_id = ? AND COALESCE(kalla, '') != 'AI' "
                "AND ai_passar IN ('NEJ', 'OSAKER')", (id,)).fetchone():
            raise HTTPException(400, "Kontrollera att handlingen hör till begäran. Kryssa sedan i rutan.",
                                headers={"X-Fel-Falt": "ai_invandning_last"})
        rutor = [dict(r) for r in conn.execute(
            f"SELECT id, lagrum FROM maskning WHERE publik = 0 AND id IN ({','.join('?' * len(maskning_ids))})", maskning_ids)] \
            if maskning_ids else []
        if len(rutor) != len(maskning_ids) or any(not r["lagrum"] for r in rutor):
            raise HTTPException(400, "Varje maskningsruta måste ha ett lagrum.", headers={"X-Fel-Falt": "maskning_ids"})
        lagrum = sorted(set(lagrum) | {r["lagrum"] for r in rutor})
        # Ett avslag ska ange lagrum (nattestet 2026-10-03: beslutet skrev "sekretess enligt ." utan lagrum).
        if typ != "UTLAMNANDE" and not lagrum:
            raise HTTPException(400, "Beslutet ska ange vilket lagrum som gäller för det som inte lämnas ut. "
                                     "Maska uppgifterna med lagrum, eller markera handlingen som sekretess med lagrum.",
                                headers={"X-Fel-Falt": "typ"})
        if med_forbehall and not lagrum:
            raise HTTPException(400, "Välj vilket lagrum i OSL som förbehållet grundas på.",
                                headers={"X-Fel-Falt": "forbehall_lagrum"})
        # Skolans överväganden ska stå i varje avslag, delvis avslag och utlämnande med förbehåll (riktlinjen 5.1, F4).
        if (typ != "UTLAMNANDE" or med_forbehall) and not str(body.get("motivering") or "").strip():
            raise HTTPException(400, "Skriv skolans överväganden. De visas i beslutet vid avslag, maskning och förbehåll.",
                                headers={"X-Fel-Falt": "motivering"})
        # Fyra ögon: någon annan än du ska besluta om maskningar som du själv har lagt till.
        if maskning_ids:
            fyra_row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'fyra_ogon'").fetchone()
            if fyra_row and fyra_row["varde"] == "1":
                egna = conn.execute(
                    "SELECT COUNT(*) FROM maskning WHERE id IN (" + ",".join("?" * len(maskning_ids)) + ") AND skapad_av = ?",
                    maskning_ids + [str(user["id"])]).fetchone()[0]
                if egna > 0:
                    raise HTTPException(403, "Fyra ögon: någon annan än du ska besluta om maskningar som du själv har lagt till.")
        # Begäran måste vara öppen, eller beslutet prövas på nytt efter ett överklagande (omprövning)
        b = conn.execute("SELECT status, onskad_form, tilldelad_id, ingar_av FROM begaran WHERE id = ?", (id,)).fetchone()
        if not b:
            raise HTTPException(404, "Begäran finns inte.")
        from . import overklagande as _ov
        omprovning = _ov.omprovning_pagar(conn, id)
        if b["status"] != "NY" and not omprovning:
            raise HTTPException(409, "Begäran är inte öppen.")
        if omprovning:
            if not user.get("kan_besluta"):
                raise HTTPException(403, "Bara den som har delegation får fatta ett nytt beslut efter ett överklagande.")
            # Omprövningen får aldrig lämna ut mindre än det beslut som överklagades (inkl. inga nya förbehåll, F8).
            try:
                _ov.kontrollera_omprovning(conn, omprovning, typ, fil_ids, maskning_ids,
                                           forbehall=body.get("forbehall", ""))
            except ValueError as e:
                falt_ov = "forbehall" if "lägga till ett förbehåll" in str(e).lower() else "typ"
                raise HTTPException(400, str(e), headers={"X-Fel-Falt": falt_ov})
        from .service import beslut_fatta, ONSKAD_FORMER
        vald_form = body.get("onskad_form") or None  # beslutsfattaren valde i beslutsvyn
        if vald_form and vald_form not in ONSKAD_FORMER:
            raise HTTPException(400, "Välj hur handlingarna ska lämnas ut i listan.", headers={"X-Fel-Falt": "onskad_form"})
        body["onskad_form_vald"] = bool(vald_form)
        if not body.get("onskad_form") and b["onskad_form"] in ONSKAD_FORMER:
            body["onskad_form"] = b["onskad_form"]
        from .pdfkopia import ar_mejl, pdf_kopia
        for fid in fil_ids:  # före transaktionen: pdf_kopia sparar själv
            f = conn.execute("SELECT mime, ursprungsnamn FROM fil WHERE id = ?", (fid,)).fetchone()
            if f and ar_mejl(f["mime"], f["ursprungsnamn"]):
                pdf_kopia(conn, store, fid)
        try:
            with conn:
                for r in rutor:
                    conn.execute("UPDATE maskning SET status = 'GODKAND' WHERE id = ?", (r["id"],))
                    logg(conn, "ANVANDARE", "UPDATE", "maskning", r["id"],
                         efter='{"status": "GODKAND"}', aktor_id=str(user["id"]))
                bid, avgift = beslut_fatta(conn, store, id, typ, fil_ids, maskning_ids, lagrum,
                                           body.get("motivering", ""), user,
                                           body.get("onskad_form", "PA_STALLET"), body)
                if vald_form and vald_form != b["onskad_form"]:  # beslutet gäller den form som valdes: spara den på begäran
                    conn.execute("UPDATE begaran SET onskad_form = ? WHERE id = ?", (vald_form, id))
                    logg(conn, "ANVANDARE", "UPDATE", "begaran", id, aktor_id=str(user["id"]),
                         fore=json.dumps({"onskad_form": b["onskad_form"]}), efter=json.dumps({"onskad_form": vald_form}))
                utfall = _ov.efter_omprovning(conn, store, omprovning, user, bid) if omprovning else None
        except ValueError as e:
            from .leverans import SVAR_KRAVS
            from .service import RESTEN_KRAVS, NAMN_I_BESLUTET, FORBEHALL_FEL_FALT
            falt = {SVAR_KRAVS: "sekretess_utlamnas", RESTEN_KRAVS: "resten_lamnas_ut",
                    NAMN_I_BESLUTET: "motivering", **FORBEHALL_FEL_FALT}.get(str(e))
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": falt} if falt else None)
        except PermissionError as e:
            raise HTTPException(403, str(e))
        # BK3 (beslut av användaren 2026-12-03): när registratorn tar hand om utskicket landar BESLUTSFATTARE överst
        # på "Du är klar med din del" i stället för att scrollas rakt in i Skicka-formuläret (#nu).
        from .guide import registrator_skickar_begaran
        reg_skickar = registrator_skickar_begaran(conn, user, b)
        beslut_mal = f"/begaran/{id}?klart=beslut" if reg_skickar else f"/begaran/{id}?klart=beslut#nu"
        if omprovning and request.headers.get("HX-Request"):
            text = ("Klart. Det nya beslutet är fattat. Skolan lämnade ut allt, så överklagandet förföll. "
                    + ("Registratorn skickar beslutet och handlingarna." if reg_skickar else "Skicka beslutet och handlingarna.")
                    if utfall == "FORFALLEN" else
                    "Klart. Det nya beslutet är fattat. Överklagandet gäller nu det nya beslutet. "
                    + ("Registratorn skickar beslutet och handlingarna och skickar överklagandet vidare."
                       if reg_skickar else "Skicka beslutet och handlingarna, och skicka överklagandet skyndsamt vidare."))
            return Response(content=json.dumps({"beslut_id": bid, "avgift_kr": avgift, "omprovning": utfall}),
                            headers=kvitto(text, **{"HX-Redirect": beslut_mal}),
                            media_type="application/json")
        if request.headers.get("HX-Request"):
            return Response(content=json.dumps({"beslut_id": bid, "avgift_kr": avgift}),
                            headers={"HX-Redirect": beslut_mal},
                            media_type="application/json")
        return {"beslut_id": bid, "avgift_kr": avgift}
    finally:
        conn.close()


@app.get("/api/beslut/{id}/paket")
async def beslut_paket(request: Request, id: int):
    """Hämta det godkända paketet. Den som signerade, och registratorn (ADMIN) som skickar det."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")

    conn = get_db()
    try:
        beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (id,)).fetchone()
        if not beslut:
            raise HTTPException(404, "Beslutet finns inte.")
        if beslut["beslutsfattare"] != str(user["id"]) and user["roll"] != "ADMIN":
            raise HTTPException(403, "Bara den som fattade beslutet och registratorn kan hämta paketet.")

        from .utlamning import paket_zip
        data = paket_zip(conn, get_store(), beslut)
        return Response(content=data, media_type="application/zip",
                        headers={"Content-Disposition": "attachment; filename=paket.zip"})
    finally:
        conn.close()


@app.get("/api/logg/verifiera")
async def verifiera_kedja_api(request: Request):
    """Verifiera hashkedjan i audit_logg. Kräver REVISOR."""
    # Check auth - requires REVISOR role
    user = get_user(request)
    if not user:
        raise HTTPException(401, "Du är inte inloggad.")
    if user["roll"] not in ("REVISOR",):
        raise HTTPException(403, "Bara revisorn kan kontrollera loggen.")
    
    conn = get_db()
    try:
        from .db import verifiera_kedja
        ok, brott = verifiera_kedja(conn)
        antal_rader = conn.execute("SELECT COUNT(*) FROM audit_logg").fetchone()[0]
        return {"ok": ok, "antal_rader": antal_rader, "brott": brott}
    finally:
        conn.close()


@app.get("/api/logg/export")
async def logg_export(request: Request):
    """Exportera loggen som CSV. Bara REVISOR."""
    user = require_role(request, "REVISOR")

    import csv
    from .soklista import csv_cell
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM audit_logg ORDER BY id").fetchall()
        with conn:  # även exporten av loggen loggas
            logg(conn, "ANVANDARE", "EXPORT", "audit_logg", None, kanal="logg.csv", aktor_id=str(user["id"]),
                 efter=json.dumps({"antal": len(rows)}))
        from .service import logg_utan_namn
        rensa = logg_utan_namn(conn)
    finally:
        conn.close()
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    if rows:
        writer.writerow(rows[0].keys())
    for row in rows:
        writer.writerow([csv_cell(v) for v in rensa(dict(row)).values()])
    # BOM och semikolon: svenska Excel läser då å, ä, ö och kolumnerna rätt.
    return Response(content="\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="audit_logg.csv"'})


def tema_dict():
    """Alla teman i teman.json, med tema-id som nyckel."""
    from .katalog import CONTENT_DIR
    with open(os.path.join(CONTENT_DIR, "teman.json"), encoding="utf-8") as fh:
        teman = json.load(fh)
    return {t["id"]: t for t in teman["teman"]}


@app.get("/api/installningar")
async def installningar_get(request: Request):
    """Läs inställningar."""
    user = require_sysadmin(request)
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM installning").fetchall()
        from .db import HEMLIGA_INSTALLNINGAR  # nycklar och lösenord visas aldrig, inte ens som hash (2026-11-13)
        return {r["nyckel"]: r["varde"] for r in rows if r["nyckel"] not in HEMLIGA_INSTALLNINGAR}
    finally:
        conn.close()


@app.put("/api/installningar")
async def installningar_put(request: Request):
    """Spara inställningar."""
    user = require_sysadmin(request)
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "Kunde inte läsa JSON.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Skicka inställningarna som ett JSON-objekt.")
    from . import backup
    from .db import HEMLIGA_INSTALLNINGAR
    if "mcp_token" in body or "mcp_token_extern" in body:
        # MCP-nycklarna byts bara med diarium-init på servern, aldrig via webben.
        raise HTTPException(400, "MCP-nycklarna kan inte ändras här.")
    if "smtp_pass" in body:
        # Lösenordet sparas bara på sidan E-post, som aldrig visar eller loggar det.
        raise HTTPException(400, "Lösenordet till e-posten sparas under Inställningar → E-post.")
    if "google_nyckel" in body:
        raise HTTPException(400, "Google-nyckeln sparas under Inställningar → Skolregister.")
    if "brave_api_key" in body:
        raise HTTPException(400, "API-nyckeln för webbsökning sparas under Inställningar → Webbsökning.")
    from .diariemapp import INSTALLNINGAR as _diariemapp_installningar
    if any(k in body for k in _diariemapp_installningar):
        # Valideras och loggas där (lösenordet som "satt"): 03-spec §10.
        raise HTTPException(400, "Diariemappens inställningar sparas under Inställningar → Diariemapp på filserver.")
    for k in HEMLIGA_INSTALLNINGAR:
        if k in body:
            raise HTTPException(400, f"Hemliga inställningen {k} kan inte ändras här.")
    from .diariemapp import TILLSTAND as _diariemapp_tillstand
    for k in ("ai_puls", "ai_aktivitet", "ovningslage", "schema_senast", "lagwiki_senast_koll", "fts_version",
              "varumarke_logga_sha", "varumarke_logga_mime", *_diariemapp_tillstand):
        # Diariet sköter dessa själv (AI-stödets puls, schemat, sökindexet, validerad logotyp). Ändras de för hand visar sidorna fel läge.
        if k in body:
            raise HTTPException(400, f"Inställningen {k} sköts av diariet och kan inte ändras här.")
    if "huvudman_storlek" in body and body["huvudman_storlek"] not in ("STOR", "MINDRE"):
        raise HTTPException(400, "huvudman_storlek är STOR eller MINDRE.")
    if "ai_namn" in body:
        ai_namn = " ".join(str(body["ai_namn"] or "").split()).strip()
        if len(ai_namn) > 40 or any(c in ai_namn for c in "<>&\"'"):
            raise HTTPException(400, "AI-stödets namn får vara högst 40 tecken och inte innehålla specialtecken.")
        body["ai_namn"] = ai_namn
    for k in body:
        if k in backup.NYCKLAR:
            try:
                body[k] = backup.validera(k, body[k])  # samma kontroll som på sidan Säkerhetskopia
            except ValueError as e:
                raise HTTPException(400, str(e))
    conn = get_db()
    try:
        with conn:  # varje ändring loggas
            for k, v in body.items():
                fore = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (k,)).fetchone()
                conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (k, str(v)))
                logg(conn, "ANVANDARE", "UPDATE", "installning", k, aktor_id=str(user["id"]),
                     fore=fore["varde"] if fore else None, efter=str(v))
        if "varumarke_namn" in body:
            from . import varumarke
            varumarke.glom()
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/installningar/varumarke")
async def installningar_varumarke(request: Request):
    """Installationens namn och logotyp (beslut av användaren 2026-11-22). Bara systemadministratören."""
    from . import varumarke
    from .store import get_store
    user = require_sysadmin(request)
    form = await request.form()
    ta_bort = str(form.get("ta_bort_logga") or "") == "1"
    namn = str(form.get("varumarke_namn") or "") if "varumarke_namn" in form else None
    fil = form.get("logga")
    logga_data = None
    if fil is not None and hasattr(fil, "read") and (getattr(fil, "filename", "") or ""):
        ra = await fil.read(varumarke.MAX_LOGGA_BYTES + 1)
        if len(ra) > varumarke.MAX_LOGGA_BYTES:
            raise HTTPException(413, "Logotypen får vara högst 2 MB.", headers={"X-Fel-Falt": "logga"})
        if ra:
            logga_data = ra
    conn = get_db()
    try:
        try:
            info = varumarke.spara(conn, get_store(), user, namn=namn, logga_data=logga_data, ta_bort_logga=ta_bort)
        except OverflowError as e:
            raise HTTPException(413, str(e), headers={"X-Fel-Falt": "logga"})
        except ValueError as e:
            msg = e.args[0] if e.args else "Ogiltiga uppgifter."
            falt = e.args[1] if len(e.args) > 1 else "varumarke_namn"
            raise HTTPException(400, msg, headers={"X-Fel-Falt": falt})
    finally:
        conn.close()
    text = "Klart. Logotypen är borttagen." if ta_bort else "Klart. Namn och logotyp är sparade."
    return JSONResponse(
        {"ok": True, "namn": info["namn"], "har_logga": info["har_logga"]},
        headers=kvitto(text, **{"HX-Redirect": "/installningar#utseende"}),
    )


@app.post("/api/installningar/ovningslage")
async def installningar_ovningslage(request: Request):
    """Slå på eller av övningsläget före skarpt bruk 2027 (P4-EXT-05). Bara systemadministratören."""
    from .ovningslage import ovningslage_pa
    user = require_sysadmin(request)
    form = await request.form()
    varde = str(form.get("ovningslage") or "").strip()
    if varde not in ("pa", "av"):
        raise HTTPException(400, "Välj På eller Av.", headers={"X-Fel-Falt": "ovningslage"})
    conn = get_db()
    try:
        fore = "pa" if ovningslage_pa(conn) else "av"
        if fore != varde:
            with conn:
                conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ovningslage', ?)", (varde,))
                logg(conn, "ANVANDARE", "UPDATE", "installning", "ovningslage", aktor_id=str(user["id"]),
                     fore=fore, efter=varde)
        text = "Övningsläget är påslaget." if varde == "pa" else "Övningsläget är avstängt (skarpt läge)."
        return JSONResponse({"ok": True, "ovningslage": varde}, headers=kvitto("Klart. " + text, **{"HX-Refresh": "true"}))
    finally:
        conn.close()


@app.post("/api/installningar/ovningslage/nollstall")
async def installningar_ovningslage_nollstall(request: Request):
    """Nollställ all övningsdata när övningsläget är påslaget och användaren skriver NOLLSTÄLL (P4-EXT-05)."""
    from .ovningslage import nollstall_ovningslage, ovningslage_pa
    from .store import get_store
    user = require_sysadmin(request)
    form = await request.form()
    if str(form.get("bekraftelse") or "").strip().upper() != "NOLLSTÄLL":
        raise HTTPException(400, "Skriv NOLLSTÄLL i bekräftelserutan för att ta bort övningsdata.",
                            headers={"X-Fel-Falt": "bekraftelse"})
    avsluta = str(form.get("avsluta_ovning") or "").strip() == "1"
    conn = get_db()
    try:
        if not ovningslage_pa(conn):
            raise HTTPException(400, "Övningsläget måste vara påslaget för att nollställa övningsdata.")
        res = nollstall_ovningslage(conn, store=get_store(), anvandare_id=user["id"], avsluta_ovning=avsluta)
        return JSONResponse({"ok": True, **res}, headers=kvitto("Klart. Övningsdata är nollställd.", **{"HX-Refresh": "true"}))
    finally:
        conn.close()



@app.post("/api/installningar/tema")
async def installningar_tema(request: Request):
    """Spara valt tema."""
    user = require_sysadmin(request)
    
    # Accept both JSON and form data
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        body = await request.json()
        tema_id = body.get("tema", "")
    else:
        form = await request.form()
        tema_id = form.get("tema", "")
    
    # Validera att temat finns
    teman_dict = tema_dict()
    
    if tema_id not in teman_dict:
        raise HTTPException(400, f"Okänt tema: {tema_id}")
    
    # Spara temat
    conn = get_db()
    try:
        with conn:
            row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'tema'").fetchone()
            fore = row["varde"] if row else None
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", ("tema", tema_id))
            logg(conn, "ANVANDARE", "UPDATE", "installning", "tema", aktor_id=str(user["id"]),
                 fore=fore, efter=tema_id)
    finally:
        conn.close()
    
    from datetime import datetime
    from fastapi.responses import HTMLResponse
    tid = datetime.now().strftime("%H.%M")
    # Den som har ett eget tema ser inte systemtemat. Säg det, annars ser det ut som om inget hände
    # (användaren 2026-10-15, provat som Sam Systemadmin).
    conn = get_db()
    try:
        eget = conn.execute("SELECT tema FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
    finally:
        conn.close()
    if eget and eget["tema"] in teman_dict:
        return HTMLResponse(f"Sparat kl. {tid}. Alla som följer systemtemat ser nu {teman_dict[tema_id]['namn']}. "
                            f"Själv har du valt ett eget tema ({teman_dict[eget['tema']]['namn']}).", status_code=200)
    return HTMLResponse(f"Sparat kl. {tid}.", status_code=200)


@app.post("/api/installningar/tema-bild")
async def installningar_tema_bild(request: Request):
    """Visa temats bild bara på startsidorna (D10/GD4). Standard av."""
    user = require_sysadmin(request)
    form = await request.form()
    val = str(form.get("tema_bild_startsidor") or "").strip().lower()
    varde = "pa" if val in ("pa", "på", "1", "on") else "av"
    conn = get_db()
    try:
        with conn:
            row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'tema_bild_startsidor'").fetchone()
            fore = (row["varde"] if row else "av") or "av"
            if fore != varde:
                conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)",
                             ("tema_bild_startsidor", varde))
                logg(conn, "ANVANDARE", "UPDATE", "installning", "tema_bild_startsidor",
                     aktor_id=str(user["id"]), fore=fore, efter=varde)
    finally:
        conn.close()
    from datetime import datetime
    from fastapi.responses import HTMLResponse
    tid = datetime.now().strftime("%H.%M")
    return HTMLResponse(f"Sparat kl. {tid}.", status_code=200)


@app.post("/api/konto/tema")
async def konto_tema(request: Request):
    """Spara användarens egna tema ("" = följ systemtemat)."""
    user = get_user(request)
    form = await request.form()
    tema_id = str(form.get("tema", "")).strip()
    
    teman_dict = tema_dict()
    
    if tema_id and tema_id not in teman_dict:
        raise HTTPException(400, "Okänt tema.")
    
    conn = get_db()
    try:
        with conn:
            conn.execute("UPDATE anvandare SET tema = ? WHERE id = ?", (tema_id or None, user["id"]))
            logg(conn, "ANVANDARE", "UPDATE", "anvandare", user["id"],
                 kanal="konto/tema", aktor_id=str(user["id"]),
                 efter=json.dumps({"tema": tema_id}))
    finally:
        conn.close()
    
    from datetime import datetime
    from fastapi.responses import HTMLResponse
    tid = datetime.now().strftime("%H.%M")
    return HTMLResponse(f"Sparat kl. {tid}.", status_code=200)


@app.get("/api/tur")
async def tur_steg(request: Request):
    """Stegen i rundturen för användarens roll (tur.py). Motorn i app.js hämtar dem."""
    from . import tur
    user = get_user(request)
    return {"roll": tur.roll_for(user), "steg": tur.tur(user)}


@app.post("/api/tur/klar")
async def tur_klar(request: Request):
    """Rundturen är klar eller avslutad: den startar inte av sig själv igen. Mitt konto startar den igen."""
    user = get_user(request)
    conn = get_db()
    try:
        with conn:
            conn.execute("UPDATE anvandare SET tur_klar_at = datetime('now') WHERE id = ?", (user["id"],))
            logg(conn, "ANVANDARE", "UPDATE", "anvandare", user["id"], kanal="konto/tur", aktor_id=str(user["id"]))
    finally:
        conn.close()
    # Inget kvitto/klart-kaka: rundturen avslutas tyst via bakgrunds-fetch, annars dyker kvittot upp först på nästa sida.
    return Response(status_code=204, headers=kvitto(None))


@app.post("/api/konto/notiser")
async def konto_notiser(request: Request):
    """Personens val av e-post (användaren 2026-10-24): epost_ny (när något nytt väntar på hen) och epost_paminn
    (en påminnelse varje arbetsdag om det försenade). "1" eller "0". Det som redan väntar när epost_ny slås på
    räknas som sett: bara det som kommer härefter mejlas. epost_sorter (flera värden, med epost_sorter_val=1): vilka
    sorter som mejlas (E7, docs/plan/2026-11-19_en_sida_samtal_notiser.md). Varje val sparar epost_valt = 1."""
    from . import epostnotis
    from .service import stockholm_now
    user = get_user(request)
    if user.get("visa_som_av"):
        raise HTTPException(403, "Du ser Autodiarium som någon annan och kan inte ändra hens val.")
    if user["roll"] == "REVISOR":
        raise HTTPException(400, "Revisorn har inget som väntar, så det finns inget att mejla om.")
    form = await request.form()
    nya = {}
    for k in ("epost_ny", "epost_paminn", "epost_vecka"):
        if k in form:
            # Två fält med samma namn (det dolda 0 och rutan 1): det sista gäller.
            v = str(form.getlist(k)[-1])
            if v not in ("0", "1"):
                raise HTTPException(400, "Välj på eller av.", headers={"X-Fel-Falt": k})
            nya[k] = int(v)
    if form.get("epost_sorter_val") == "1":
        tillatna = epostnotis.sorter_for_roll(user["roll"], user.get("sysadmin"))
        valda = [str(x) for x in form.getlist("epost_sorter")]
        if any(x not in tillatna for x in valda):
            raise HTTPException(400, "Okänd sort.", headers={"X-Fel-Falt": "epost_sorter"})
        nya["epost_sorter"] = json.dumps([s for s in tillatna if s in valda])
    conn = get_db()
    try:
        with conn:
            fore = dict(conn.execute("SELECT epost_ny, epost_paminn, epost_vecka, epost_valt, epost_sorter FROM anvandare WHERE id = ?",
                                     (user["id"],)).fetchone())
            ny_fore = bool(fore["epost_ny"]) or not fore["epost_valt"]
            for k, v in nya.items():
                conn.execute(f"UPDATE anvandare SET {k} = ? WHERE id = ?", (v, user["id"]))
            if nya:
                conn.execute("UPDATE anvandare SET epost_valt = 1 WHERE id = ?", (user["id"],))
                if "epost_ny" not in nya and not fore["epost_valt"]:
                    # Den som bara väljer sorter har mejlen på, som de var.
                    conn.execute("UPDATE anvandare SET epost_ny = 1 WHERE id = ?", (user["id"],))
            if nya.get("epost_ny") == 1 and not ny_fore:
                epostnotis.markera_sett(conn, user["id"], stockholm_now())
            logg(conn, "ANVANDARE", "UPDATE", "anvandare", user["id"], kanal="konto/notiser",
                 aktor_id=str(user["id"]), fore=json.dumps(fore), efter=json.dumps({**fore, **nya, "epost_valt": 1}))
    finally:
        conn.close()
    from datetime import datetime
    return Response(f"Sparat kl. {datetime.now().strftime('%H.%M')}.", media_type="text/plain")


@app.post("/api/konto/dag1")
async def konto_dag1(request: Request):
    """Dölj eller visa checklistan 'Dag 1 — Kom igång' på Idag per användare (P4-EXT-01)."""
    user = require_role(request, "ADMIN")
    form = await request.form()
    dold = 1 if str(form.get("dold", "1")).strip() in ("1", "true", "pa") else 0
    conn = get_db()
    try:
        with conn:
            conn.execute("UPDATE anvandare SET dag1_dold = ? WHERE id = ?", (dold, user["id"]))
            logg(conn, "ANVANDARE", "UPDATE", "anvandare", user["id"],
                 kanal="konto/dag1", aktor_id=str(user["id"]), efter=json.dumps({"dag1_dold": dold}))
    finally:
        conn.close()
    return JSONResponse({"dag1_dold": bool(dold)}, headers={"HX-Refresh": "true"})


@app.post("/api/konto/idag-visa-alla")
async def konto_idag_visa_alla(request: Request):
    """Spara om användaren vill fälla ut alla steg samtidigt i 'Väntar på dig' på Idag (beslut av användaren 2026-12-21)."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "SYSADMIN")
    form = await request.form()
    visa_alla = 1 if str(form.get("visa_alla", "0")).strip().lower() in ("1", "true", "on", "pa") else 0
    conn = get_db()
    try:
        with conn:
            conn.execute("UPDATE anvandare SET idag_visa_alla = ? WHERE id = ?", (visa_alla, user["id"]))
            logg(conn, "ANVANDARE", "UPDATE", "anvandare", user["id"],
                 kanal="konto/idag-visa-alla", aktor_id=str(user["id"]), efter=json.dumps({"idag_visa_alla": visa_alla}))
    finally:
        conn.close()
    # Inget kvitto/klart-kaka: kryssrutan sparas tyst via bakgrunds-fetch (som tur_klar).
    return JSONResponse({"idag_visa_alla": bool(visa_alla)}, headers=kvitto(""))


@app.post("/api/konto/franvaro")
async def konto_franvaro(request: Request):
    """Semesterläge och ställföreträdare på Mitt konto (P2-EXT-01)."""
    from . import semesterlage
    user = get_user(request)
    if user.get("visa_som_av"):
        raise HTTPException(403, "Du ser Autodiarium som någon annan och kan inte ändra hens frånvaro.")
    if user.get("rollkod", user["roll"]) not in semesterlage.FRANVARO_ROLLER:
        raise HTTPException(403, "Semesterläge gäller inte din roll.")
    data = await las_data(request)
    conn = get_db()
    try:
        try:
            efter = semesterlage.spara(
                conn, user["id"], data.get("franvarande_till"), data.get("ersattare_id"),
                user["id"], kanal="konto/franvaro",
            )
        except semesterlage.FranvaroFel as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": e.falt})
        except LookupError as e:
            raise HTTPException(404, str(e))
        text = ("Klart. Semesterläget är sparat." if efter["franvarande_till"]
                else "Klart. Semesterläget är avstängt.")
        return JSONResponse({"ok": True, **efter}, headers=kvitto(text, **{"HX-Refresh": "true"}))
    finally:
        conn.close()


@app.post("/api/konto/rorelse")
async def konto_rorelse(request: Request):
    """Ska temabilden röra sig på alla sidor? PA, AV eller "" (som temat säger: bara Enhörning).
    Rörelsen kostar CPU, därför står bilderna still som standard (användaren 2026-10-11 och 2026-10-16)."""
    user = get_user(request)
    form = await request.form()
    val = str(form.get("rorelse", "")).strip()
    if val not in ("", "PA", "AV"):
        raise HTTPException(400, "Okänt val.")
    conn = get_db()
    try:
        with conn:
            conn.execute("UPDATE anvandare SET rorelse = ? WHERE id = ?", (val or None, user["id"]))
            logg(conn, "ANVANDARE", "UPDATE", "anvandare", user["id"],
                 kanal="konto/rorelse", aktor_id=str(user["id"]), efter=json.dumps({"rorelse": val}))
    finally:
        conn.close()
    resp = Response(status_code=200)
    resp.headers["HX-Refresh"] = "true"
    return resp


@app.post("/api/konto/oppna-delar")
async def konto_oppna_delar(request: Request):
    """Kom ihåg om en hopfällbar del är öppen eller stängd, för personen och mellan inloggningarna (användaren
    2026-11-02). nyckel: delens namn (details[data-minns="…"], till exempel eht-vantar), oppen: 1 eller 0. Ett val om
    hur sidan ser ut, inte en uppgift i diariet: det loggas inte."""
    user = get_user(request)
    form = await request.form()
    nyckel, oppen = str(form.get("nyckel", "")).strip(), str(form.get("oppen", "")).strip()
    if not re.fullmatch(r"[a-z0-9-]{1,60}", nyckel) or oppen not in ("0", "1"):
        raise HTTPException(400, "Okänd del.")
    conn = get_db()
    try:
        with conn:
            # Högst 200 delar per person, så att tabellen inte kan växa utan gräns.
            if conn.execute("SELECT COUNT(*) FROM ui_minne WHERE anvandare_id = ? AND nyckel <> ?",
                            (user["id"], nyckel)).fetchone()[0] >= 200:
                raise HTTPException(400, "För många sparade delar.")
            conn.execute("INSERT INTO ui_minne (anvandare_id, nyckel, oppen) VALUES (?, ?, ?) "
                         "ON CONFLICT (anvandare_id, nyckel) DO UPDATE SET oppen = excluded.oppen",
                         (user["id"], nyckel, int(oppen)))
    finally:
        conn.close()
    return Response(status_code=204)


@app.post("/api/konto/nytt-losenord")
async def konto_nytt_losenord(request: Request):
    """Ett nytt lösenord, när personen visar sitt nuvarande (S5b). Svaret visar det en gång och sparas inte."""
    from html import escape
    from . import konto
    from .auth import SPARR
    user = get_user(request)
    form = await request.form()
    nyckel = f"losen:{user['id']}"  # samma spärr som inloggningen, per konto
    kvar = SPARR.spärrad(nyckel)
    if kvar:
        raise HTTPException(429, f"För många felaktiga försök. Vänta {max(1, kvar // 60)} minuter och försök igen.")
    conn = get_db()
    try:
        try:
            with conn:
                nytt = konto.byt_losenord(conn, user["id"], str(form.get("nuvarande", "")),
                                          behall=request.cookies.get("token"))
        except LookupError as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            SPARR.misslyckad(nyckel)
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "nuvarande"})
    finally:
        conn.close()
    SPARR.lyckad(nyckel)
    html = (f'<p class="notis klar" role="status">Ditt nya lösenord: <strong><code id="nytt-losenord">{escape(nytt)}'
            '</code></strong></p><p>Skriv upp det nu. Det visas inte igen. Andra inloggningar är avslutade. '
            'Du är fortfarande inloggad här.</p>')
    # Ingen omladdning efteråt (app.js): lösenordet visas bara här, en gång.
    return Response(html, media_type="text/html", headers={"Cache-Control": "no-store", "X-Ingen-Omladdning": "1"})


@app.post("/api/konto/loggut-overallt")
async def konto_loggut_overallt(request: Request):
    """Logga ut användaren från alla enheter, inklusive denna."""
    user = get_user(request)
    from .auth import avsluta_alla
    conn = get_db()
    try:
        with conn:
            # Logga först, sedan avsluta alla sessioner
            logg(conn, "ANVANDARE", "UTLOGG_ALLA", tabell="anvandare", rad_id=user["id"],
                 kanal="konto/loggut-overallt", aktor_id=str(user["id"]))
        # Avsluta alla sessioner inklusive denna (utan utom=)
        avsluta_alla(conn, user["id"])
        conn.commit()
    finally:
        conn.close()
    
    from . import chatt as _chatt
    _chatt.pagaende_rensa_inlogg(anvandare_id=user["id"])

    resp = Response(status_code=200)
    resp.headers["HX-Redirect"] = "/inlogg"
    resp.delete_cookie("token")
    resp.delete_cookie("csrf")
    resp.delete_cookie("betrodd_webb", path="/inlogg")
    return resp


@app.post("/api/anvandare")
async def anvandare_skapa(request: Request):
    """Skapa användare."""
    user = require_sysadmin(request)
    body = await las_data(request)
    namn = str(body.get("namn") or "").strip()
    roll = body.get("roll")
    if roll not in ROLLER:
        raise HTTPException(400, "Välj en roll: systemadmin, registrator, beslutsfattare, revisor, elevhälsoteamet (EHT) eller huvudman.")
    epost_adr = konto_norm(body.get("epost"))
    if epost_adr:
        # Människor: e-post och engångslänk, lösenordet hämtas med länken (användarens regelverk 2026-10-12).
        from . import konto
        with konto.utkorg() as ut:
            svar = _anvandare_skapa_med_epost(user, namn, roll, epost_adr)
        if not await ut.skicka():
            raise HTTPException(502, "Användaren är tillagd, men mejlet kunde inte skickas. Försök igen med "
                                     "Återställ konto om en stund.")
        return svar
    # Program och API: en egen inloggningskod, som förut.
    token = str(body.get("token") or "")
    if not namn:
        raise HTTPException(400, "Skriv ett namn och en e-postadress.", headers={"X-Fel-Falt": "epost"})
    if len(token) < 8:
        raise HTTPException(400, "Skriv en e-postadress, eller en kod med minst 8 tecken för ett program.",
                            headers={"X-Fel-Falt": "epost"})
    if not body.get("delegation_ref"):
        body["delegation_ref"] = None

    # Rätten att besluta kommer från ett registrerat delegationsbeslut, inte från rollen (delegation.py).

    conn = get_db()
    try:
        from .auth import kod_hash
        token_hash = kod_hash(token)
        if conn.execute("SELECT 1 FROM anvandare WHERE token_hash = ?", (token_hash,)).fetchone():
            raise HTTPException(409, "Koden används redan. Välj en annan kod.")
        # Två aktiva användare med samma namn går inte att skilja åt i loggen och i listorna (nattestet 2026-10-03).
        if conn.execute("SELECT 1 FROM anvandare WHERE lower(namn) = lower(?) AND aktiv = 1", (namn,)).fetchone():
            raise HTTPException(409, "Det finns redan en användare med det namnet. Skriv till exempel med efternamnets "
                                     "initial eller en titel, så att ni kan skilja dem åt.", headers={"X-Fel-Falt": "namn"})
        with conn:
            cur = conn.execute("""
                INSERT INTO anvandare (namn, roll, token_hash, delegation_ref)
                VALUES (?, ?, ?, ?)
            """, (namn, roll, token_hash, body.get("delegation_ref")))
            logg(conn, "ANVANDARE", "CREATE", "anvandare", cur.lastrowid, aktor_id=str(user["id"]),
                 efter=json.dumps({"namn": namn, "roll": roll}))
        return {"ok": True}
    finally:
        conn.close()


def konto_norm(v):
    from .konto import norm_epost
    return norm_epost(str(v or ""))


def _anvandare_skapa_med_epost(user, namn, roll, adr):
    """Ny person: raden skapas och en engångslänk går till adressen. Administratören ser aldrig länken (spec 8, 11).
    Systemadminen får lägga till alla roller, även registratorer och systemadminer (användaren 2026-10-15)."""
    from . import epost, konto
    if not namn:
        raise HTTPException(400, "Skriv ett namn.", headers={"X-Fel-Falt": "namn"})
    if "@" not in adr:
        raise HTTPException(400, "Skriv en riktig e-postadress.", headers={"X-Fel-Falt": "epost"})
    if not epost.installd():
        raise HTTPException(409, "Ingen e-postserver. Ställ in den under E-post (SMTP) först.")
    conn = get_db()
    try:
        if conn.execute("SELECT 1 FROM anvandare WHERE lower(epost) = ?", (adr,)).fetchone():
            raise HTTPException(409, "Det finns redan en användare med den e-postadressen.", headers={"X-Fel-Falt": "epost"})
        if conn.execute("SELECT 1 FROM anvandare WHERE lower(namn) = lower(?) AND aktiv = 1", (namn,)).fetchone():
            raise HTTPException(409, "Det finns redan en användare med det namnet. Skriv till exempel med efternamnets "
                                     "initial eller en titel, så att ni kan skilja dem åt.", headers={"X-Fel-Falt": "namn"})
        with conn:
            cur = conn.execute("INSERT INTO anvandare (namn, roll, epost) VALUES (?, ?, ?)", (namn, roll, adr))
            logg(conn, "ANVANDARE", "CREATE", "anvandare", cur.lastrowid, aktor_id=str(user["id"]),
                 efter=json.dumps({"namn": namn, "roll": roll, "epost": adr}))
            konto.starta(conn, cur.lastrowid, str(user["id"]))
    finally:
        conn.close()
    return Response(status_code=204, headers={"HX-Redirect": "/installningar#anvandare-sektion"})



@app.post("/api/visa-som")
async def visa_som(request: Request):
    """Systemadministratören ser Autodiarium som en annan användare, för att kunna hjälpa hen (användaren 2026-10-23),
    eller går tillbaka till sig själv (tomt anvandare_id). Bara läsa: auth.visa_som_grind stoppar allt annat.
    Loggen får en rad när det börjar och när det slutar, utan namn."""
    from .auth import _h
    user = get_user(request)
    sysadmin_id = user["visa_som_av"]["id"] if user.get("visa_som_av") else (user["id"] if user.get("sysadmin") else None)
    if not sysadmin_id:
        raise HTTPException(403, "Bara systemadministratören kan se Autodiarium som en annan användare.")
    sid = request.cookies.get("token")
    if not sid:
        raise HTTPException(400, "Det går bara i webbläsaren.")
    mal = str((await request.form()).get("anvandare_id") or "").strip()
    if mal and not mal.isdecimal():
        raise HTTPException(400, "Välj en användare i listan.")
    conn = get_db()
    try:
        mal_id = int(mal) if mal and int(mal) != sysadmin_id else None
        if mal_id and not conn.execute("SELECT 1 FROM anvandare WHERE id = ? AND aktiv = 1", (mal_id,)).fetchone():
            raise HTTPException(404, "Användaren finns inte eller är avstängd.")
        with conn:
            conn.execute("UPDATE session SET visa_som = ? WHERE id_hash = ?", (mal_id, _h(sid)))
            logg(conn, "ANVANDARE", "UPDATE", "session", None, aktor_id=str(sysadmin_id),
                 efter=json.dumps({"visa_som": mal_id}), orsak="Visa som en annan användare" if mal_id else "Tillbaka till sig själv")
    finally:
        conn.close()
    return Response(status_code=204, headers={"HX-Redirect": "/"})


@app.post("/api/byta-roll")
async def byta_roll(request: Request):
    """Byt aktiv roll i pågående webbläsarsession för en användare som har flera roller (beslut av användaren 2026-12-16).
    Behörighetsgränserna följer alltid den aktiva rollen. Bytet loggas utan personnamn."""
    from .auth import _h, anvandarens_roller
    user = get_user(request)
    if user.get("visa_som_av"):
        raise HTTPException(403, "Gå tillbaka till dig själv innan du byter roll.")
    sid = request.cookies.get("token")
    if not sid:
        raise HTTPException(400, "Det går bara i webbläsaren.")
    ny = str((await request.form()).get("roll") or "").strip().upper()
    if ny not in ROLLER:
        raise HTTPException(400, "Välj en giltig roll.", headers={"X-Fel-Falt": "roll"})
    conn = get_db()
    try:
        rad = conn.execute("SELECT id, roll FROM anvandare WHERE id = ? AND aktiv = 1", (user["id"],)).fetchone()
        if not rad:
            raise HTTPException(403, "Användaren är inte aktiv.")
        roller = anvandarens_roller(conn, rad["id"], rad["roll"])
        if ny not in roller:
            raise HTTPException(403, f"Du har inte rollen {ROLLNAMN.get(ny, ny)}.")
        sparad_roll = None if ny == rad["roll"] else ny
        with conn:
            conn.execute("UPDATE session SET aktiv_roll = ?, visa_som = NULL WHERE id_hash = ?", (sparad_roll, _h(sid)))
            logg(conn, "ANVANDARE", "UPDATE", "session", None, aktor_id=str(user["id"]),
                 efter=json.dumps({"aktiv_roll": ny}), orsak="Bytte aktiv roll")
    finally:
        conn.close()
    return Response(status_code=204, headers={"HX-Redirect": "/"})


ROLLER = ("SYSADMIN", "ADMIN", "BESLUTSFATTARE", "REVISOR", "EHT", "HUVUDMAN")
ROLLNAMN = {"SYSADMIN": "systemadmin", "ADMIN": "registrator", "BESLUTSFATTARE": "beslutsfattare",
            "REVISOR": "revisor", "EHT": "elevhälsoteamet (EHT)", "HUVUDMAN": "huvudman"}


def _sista_sysadmin(conn, rad, efter_roller=None):
    """Sant om rad är den enda aktiva systemadminen (antingen som primärroll eller extra roll) och ändringen
    tar bort rollen. Utan hen kan ingen sköta användarna. efter_roller: rollerna kontot har efter ändringen."""
    from .auth import anvandarens_roller
    if not rad["aktiv"]:
        return False
    if efter_roller is not None and "SYSADMIN" in efter_roller:
        return False
    if "SYSADMIN" not in anvandarens_roller(conn, rad["id"], rad["roll"]):
        return False
    antal = conn.execute(
        "SELECT COUNT(DISTINCT a.id) FROM anvandare a "
        "LEFT JOIN anvandare_roll ar ON ar.anvandare_id = a.id "
        "WHERE a.aktiv = 1 AND (a.roll = 'SYSADMIN' OR ar.roll = 'SYSADMIN')"
    ).fetchone()[0]
    return antal <= 1


@app.post("/api/anvandare/{id}/ta-bort")
async def anvandare_ta_bort(request: Request, id: int):
    """Ta bort ett konto helt, så att adressen kan registreras igen (användaren 2026-10-15).

    Har personen gjort något i diariet finns hen i loggen. Då blir raden kvar som "borttagen", utan e-post och
    utan inloggning – loggen måste kunna visa vem som gjorde vad. Annars tas raden bort. Båda fallen loggas."""
    import sqlite3 as _sqlite3
    user = require_sysadmin(request)
    if id == user["id"]:
        raise HTTPException(400, "Du kan inte ta bort ditt eget konto.")
    conn = get_db()
    try:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        try:
            rad = conn.execute("SELECT * FROM anvandare WHERE id = ?", (id,)).fetchone()
            if not rad:
                raise HTTPException(404, "Användaren finns inte.")
            if _sista_sysadmin(conn, rad):
                raise HTTPException(409, "Det är den enda systemadminen. Utan hen kan ingen sköta användarna.")
            fore = json.dumps({"namn": rad["namn"], "roll": rad["roll"], "epost": rad["epost"]})
            spar = conn.execute("SELECT 1 FROM audit_logg WHERE aktor_id = ? LIMIT 1", (str(id),)).fetchone()
            conn.execute("DELETE FROM session WHERE anvandare_id = ?", (id,))
            conn.execute("DELETE FROM aktivering WHERE anvandare_id = ?", (id,))
            conn.execute("DELETE FROM betrodd_webblasare WHERE anvandare_id = ?", (id,))
            helt = False
            if not spar:
                try:
                    conn.execute("SAVEPOINT ta_bort")
                    conn.execute("DELETE FROM anvandare WHERE id = ?", (id,))
                    conn.execute("RELEASE ta_bort")
                    helt = True
                except _sqlite3.IntegrityError:  # en annan tabell pekar på hen
                    conn.execute("ROLLBACK TO ta_bort")
                    conn.execute("RELEASE ta_bort")
            if not helt:
                conn.execute("UPDATE anvandare SET aktiv = 0, far_besluta = 0, epost = NULL, aterhall_epost = NULL,"
                             " token_hash = NULL, losen_hash = NULL, epost_verifierad_at = NULL,"
                             " aterhall_verifierad_at = NULL, aktiverad_at = NULL,"
                             " namn = namn || ' (borttagen)' WHERE id = ?", (id,))
            logg(conn, "ANVANDARE", "DELETE", "anvandare", id, aktor_id=str(user["id"]), fore=fore,
                 orsak="Kontot togs bort helt" if helt else "Kontot togs bort; raden finns kvar för loggens skull")
            conn.commit()
            from .service import journal_lage
            journal_lage(conn)
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
    finally:
        conn.close()
    return Response(status_code=204, headers={"HX-Redirect": "/installningar#anvandare-sektion"})


def _anvandare_andra(request, id, andring):
    """Gemensamt för inaktivera, aktivera, ny kod och ny roll. andring(conn, rad) returnerar (fore, efter).
    BEGIN IMMEDIATE tar skrivlåset före kontrollen av den sista systemadminen, så att två samtidiga ändringar inte
    båda ser två systemadminer (granskningen 2026-12-17, M4)."""
    user = require_sysadmin(request)
    conn = get_db()
    try:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        try:
            rad = conn.execute("SELECT id, namn, roll, aktiv FROM anvandare WHERE id = ?", (id,)).fetchone()
            if not rad:
                raise HTTPException(404, "Användaren finns inte.")
            fore, efter = andring(conn, dict(rad), user)
            logg(conn, "ANVANDARE", "UPDATE", "anvandare", id, aktor_id=str(user["id"]),
                 fore=json.dumps(fore, ensure_ascii=False), efter=json.dumps(efter, ensure_ascii=False))
            conn.commit()
            from .service import journal_lage
            journal_lage(conn)
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/anvandare/{id}/inaktivera")
async def anvandare_inaktivera(request: Request, id: int):
    """Stäng av en användare. Hen loggas ut direkt och förlorar rätten att besluta (den kommer inte tillbaka vid aktivera).
    Historiken i loggen finns kvar."""
    from .auth import avsluta_alla

    def andring(conn, rad, user):
        if rad["id"] == user["id"]:
            raise HTTPException(400, "Du kan inte stänga av dig själv. Be en annan systemadmin.")
        if _sista_sysadmin(conn, rad):
            raise HTTPException(400, "Det måste finnas minst en aktiv systemadmin.")
        from .delegation import aterkallelse_ta_bort_person
        far = conn.execute("SELECT far_besluta FROM anvandare WHERE id = ?", (rad["id"],)).fetchone()[0]
        # Beslutsrätten upphör med avstängningen och kommer inte tillbaka vid aktivera, bara med ett nytt delegationsbeslut.
        # Genvägen förbi koden efter aktiveringslänken försvinner också (granskningen 2026-11-18).
        conn.execute("UPDATE anvandare SET aktiv = 0, far_besluta = 0, forsta_inlogg_utan_kod_till = NULL WHERE id = ?",
                     (rad["id"],))
        avsluta_alla(conn, rad["id"])
        # Länkar och påbörjade inloggningar från före avstängningen gäller inte efter den (säkerhetsgranskningen pass 03).
        from .konto import stang_oppna
        stang_oppna(conn, rad["id"])
        aterkallelse_ta_bort_person(conn, rad["id"], user)
        return {"aktiv": rad["aktiv"], "far_besluta": far}, {"aktiv": 0, "far_besluta": 0}
    return _anvandare_andra(request, id, andring)


@app.post("/api/anvandare/{id}/aktivera")
async def anvandare_aktivera(request: Request, id: int):
    def andring(conn, rad, user):
        conn.execute("UPDATE anvandare SET aktiv = 1 WHERE id = ?", (rad["id"],))
        return {"aktiv": rad["aktiv"]}, {"aktiv": 1}
    return _anvandare_andra(request, id, andring)


@app.post("/api/anvandare/{id}/roll")
async def anvandare_roll(request: Request, id: int):
    """Byt roll (bara systemadminen, användarens beslut 2026-10-03). Bytet loggas med före och efter.
    En roll utan beslutsrätt (revisor) tar bort rätten att besluta. Ändringen gäller från nästa sidvisning."""
    require_sysadmin(request)  # behörighet före kontroll av indata (slutgranskningen 2026-10-17)
    form = await las_data(request)
    ny = str(form.get("roll") or "")
    if ny not in ROLLER:
        raise HTTPException(400, "Välj en roll.", headers={"X-Fel-Falt": "roll"})

    def andring(conn, rad, user):
        from .auth import anvandarens_roller
        from .delegation import ROLLER_MED_BESLUTSRATT
        if rad["id"] == user["id"]:
            raise HTTPException(400, "Du kan inte byta din egen roll. Be en annan systemadmin.")
        if rad["roll"] == ny:
            raise HTTPException(400, f"{rad['namn']} är redan {ROLLNAMN[ny]}.", headers={"X-Fel-Falt": "roll"})
        fore_roller = anvandarens_roller(conn, rad["id"], rad["roll"])
        if ny in fore_roller:
            # Rollen finns redan som extra roll: befordra den till primärroll och behåll alla roller.
            nytt = set(fore_roller)
        else:
            nytt = (set(fore_roller) - {rad["roll"]}) | {ny}
        if _sista_sysadmin(conn, rad, nytt):
            raise HTTPException(400, "Det måste finnas minst en aktiv systemadmin.")
        far = conn.execute("SELECT far_besluta FROM anvandare WHERE id = ?", (rad["id"],)).fetchone()[0]
        far_ny = far if any(r in ROLLER_MED_BESLUTSRATT for r in nytt) else 0
        conn.execute("UPDATE anvandare SET roll = ?, far_besluta = ? WHERE id = ?", (ny, far_ny, rad["id"]))
        conn.execute("DELETE FROM anvandare_roll WHERE anvandare_id = ?", (rad["id"],))
        for r in sorted(nytt - {ny}):
            conn.execute("INSERT INTO anvandare_roll (anvandare_id, roll) VALUES (?, ?)", (rad["id"], r))
        if rad["roll"] not in nytt:
            conn.execute("UPDATE session SET aktiv_roll = NULL WHERE anvandare_id = ? AND aktiv_roll = ?",
                         (rad["id"], rad["roll"]))
        efter_roller = anvandarens_roller(conn, rad["id"], ny)
        return ({"roll": rad["roll"], "roller": fore_roller, "far_besluta": far},
                {"roll": ny, "roller": efter_roller, "far_besluta": far_ny})
    return _anvandare_andra(request, id, andring)


@app.post("/api/anvandare/{id}/roller/lagg-till")
async def anvandare_roll_lagg_till(request: Request, id: int):
    """Lägg till en extra roll på en användare (bara systemadminen, beslut av användaren 2026-12-16)."""
    from .auth import anvandarens_roller
    require_sysadmin(request)
    form = await las_data(request)
    ny = str(form.get("roll", "")).strip().upper()
    if ny not in ROLLER:
        raise HTTPException(400, "Välj en giltig roll.", headers={"X-Fel-Falt": "roll"})

    def andring(conn, rad, user):
        fore = anvandarens_roller(conn, rad["id"], rad["roll"])
        if ny in fore:
            raise HTTPException(400, f"Användaren har redan rollen {ROLLNAMN[ny]}.", headers={"X-Fel-Falt": "roll"})
        conn.execute("INSERT INTO anvandare_roll (anvandare_id, roll) VALUES (?, ?)", (rad["id"], ny))
        efter = anvandarens_roller(conn, rad["id"], rad["roll"])
        return {"roller": fore}, {"roller": efter}
    return _anvandare_andra(request, id, andring)


@app.post("/api/anvandare/{id}/roller/ta-bort")
async def anvandare_roll_ta_bort(request: Request, id: int):
    """Ta bort en roll från en användare (bara systemadminen, beslut av användaren 2026-12-16).
    Minst en roll måste finnas kvar, och systemadminen kan inte ta bort sin egen eller sista systemadmin-rollen."""
    from .auth import anvandarens_roller
    from .delegation import ROLLER_MED_BESLUTSRATT
    require_sysadmin(request)
    form = await las_data(request)
    bort = str(form.get("roll", "")).strip().upper()
    if bort not in ROLLER:
        raise HTTPException(400, "Välj en giltig roll.", headers={"X-Fel-Falt": "roll"})

    def andring(conn, rad, user):
        fore = anvandarens_roller(conn, rad["id"], rad["roll"])
        if bort not in fore:
            raise HTTPException(404, f"Användaren har inte rollen {ROLLNAMN[bort]}.")
        if len(fore) <= 1:
            raise HTTPException(400, "Användaren måste ha minst en roll kvar.", headers={"X-Fel-Falt": "roll"})
        if rad["id"] == user["id"] and bort == "SYSADMIN":
            raise HTTPException(400, "Du kan inte ta bort systemadmin-rollen från dig själv.", headers={"X-Fel-Falt": "roll"})
        if bort == "SYSADMIN" and _sista_sysadmin(conn, rad):
            raise HTTPException(409, "Det måste finnas minst en aktiv systemadmin.")
        kvar = [r for r in fore if r != bort]
        if rad["roll"] == bort:
            ny_primar = kvar[0]
            far = conn.execute("SELECT far_besluta FROM anvandare WHERE id = ?", (rad["id"],)).fetchone()[0]
            far_ny = far if any(r in ROLLER_MED_BESLUTSRATT for r in kvar) else 0
            conn.execute("UPDATE anvandare SET roll = ?, far_besluta = ? WHERE id = ?", (ny_primar, far_ny, rad["id"]))
            conn.execute("DELETE FROM anvandare_roll WHERE anvandare_id = ? AND roll = ?", (rad["id"], ny_primar))
        else:
            conn.execute("DELETE FROM anvandare_roll WHERE anvandare_id = ? AND roll = ?", (rad["id"], bort))
        conn.execute("UPDATE session SET aktiv_roll = NULL WHERE anvandare_id = ? AND aktiv_roll = ?", (rad["id"], bort))
        return {"roller": fore}, {"roller": kvar}
    return _anvandare_andra(request, id, andring)


@app.post("/api/anvandare/{id}/uppdrag")
async def anvandare_uppdrag(request: Request, id: int):
    """Uppdraget i styrelsen, till exempel Ordförande (bara systemadminen). Visas vid styrelsens underskrifter
    (docs/plan/2026-12-14_styrelsens_rum.md S1). Tomt tar bort uppdraget."""
    from .auth import anvandarens_roller
    require_sysadmin(request)
    form = await las_data(request)
    uppdrag = " ".join(str(form.get("uppdrag") or "").split())
    if len(uppdrag) > 80:
        raise HTTPException(400, "Skriv uppdraget kortare, högst 80 tecken.", headers={"X-Fel-Falt": "uppdrag"})

    def andring(conn, rad, user):
        if "HUVUDMAN" not in anvandarens_roller(conn, rad["id"], rad["roll"]):
            raise HTTPException(409, "Bara styrelsens konton (huvudman) har ett uppdrag.")
        fore = conn.execute("SELECT uppdrag FROM anvandare WHERE id = ?", (rad["id"],)).fetchone()[0]
        conn.execute("UPDATE anvandare SET uppdrag = ? WHERE id = ?", (uppdrag or None, rad["id"]))
        return {"uppdrag": fore}, {"uppdrag": uppdrag or None}
    _anvandare_andra(request, id, andring)
    return Response("Sparat.", media_type="text/html")  # sparas medan man skriver (data-autospara)


@app.post("/api/anvandare/{id}/kod")
async def anvandare_ny_kod(request: Request, id: int):
    """Ge användaren en ny inloggningskod (glömd kod eller misstanke om att någon annan känner till den)."""
    from .auth import avsluta_alla
    require_sysadmin(request)  # behörighet före kontroll av indata: 403, inte 400 (slutgranskningen 2026-10-17)
    body = await las_data(request)
    kod = str(body.get("token") or "")
    if len(kod) < 8:
        raise HTTPException(400, "Den nya koden måste ha minst 8 tecken.")

    def andring(conn, rad, user):
        from .auth import kod_hash
        h = kod_hash(kod)
        if conn.execute("SELECT 1 FROM anvandare WHERE token_hash = ? AND id != ?", (h, rad["id"])).fetchone():
            raise HTTPException(409, "Koden används redan. Välj en annan kod.")
        conn.execute("UPDATE anvandare SET token_hash = ? WHERE id = ?", (h, rad["id"]))
        avsluta_alla(conn, rad["id"], utom=request.cookies.get("token"))
        return {"kod": "byts"}, {"kod": "ny kod satt"}
    return _anvandare_andra(request, id, andring)


@app.post("/api/anvandare/franvaro")
async def anvandare_franvaro_val(request: Request):
    """Systemadministratören sätter eller stänger av semesterläge via användarlistans formulär (P2-EXT-01). Bara systemadministratören
    (användaren 2026-12-09); var och en ställer in sitt eget på /mitt-konto."""
    from . import semesterlage
    user = require_sysadmin(request)
    data = await las_data(request)
    raw_id = str(data.get("anvandare_id") or "").strip()
    if not raw_id.isdigit():
        raise HTTPException(400, "Välj en användare i listan.", headers={"X-Fel-Falt": "anvandare_id"})
    conn = get_db()
    try:
        try:
            efter = semesterlage.spara(
                conn, int(raw_id), data.get("franvarande_till"), data.get("ersattare_id"),
                user["id"], kanal="anvandare/franvaro",
            )
        except semesterlage.FranvaroFel as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": e.falt})
        except LookupError as e:
            raise HTTPException(404, str(e))
        text = ("Klart. Semesterläget för användaren är sparat." if efter["franvarande_till"]
                else "Klart. Semesterläget för användaren är avstängt.")
        return JSONResponse({"ok": True, **efter}, headers=kvitto(text, **{"HX-Refresh": "true"}))
    finally:
        conn.close()


@app.post("/api/anvandare/{id}/franvaro")
async def anvandare_franvaro(request: Request, id: int):
    """Systemadministratören sätter eller stänger av semesterläge och ställföreträdare för en användare (P2-EXT-01). Bara systemadministratören
    (användaren 2026-12-09); var och en ställer in sitt eget på /mitt-konto."""
    from . import semesterlage
    user = require_sysadmin(request)
    data = await las_data(request)
    conn = get_db()
    try:
        try:
            efter = semesterlage.spara(
                conn, id, data.get("franvarande_till"), data.get("ersattare_id"),
                user["id"], kanal="anvandare/franvaro",
            )
        except semesterlage.FranvaroFel as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": e.falt})
        except LookupError as e:
            raise HTTPException(404, str(e))
        text = ("Klart. Semesterläget för användaren är sparat." if efter["franvarande_till"]
                else "Klart. Semesterläget för användaren är avstängt.")
        return JSONResponse({"ok": True, **efter}, headers=kvitto(text, **{"HX-Refresh": "true"}))
    finally:
        conn.close()


@app.post("/api/anvandare/{id}/aterhallning")
async def anvandare_aterhallning(request: Request, id: int):
    """Återställ ett vanligt konto åt någon annan (användarens regelverk 2026-10-12, spec 8).
    Administratörer återställs med diarium-konto på servern. Länken visas aldrig här."""
    from . import konto
    from . import epost
    user = require_sysadmin(request)
    conn = get_db()
    try:
        rad = conn.execute("SELECT id, namn, roll, epost, aktiv FROM anvandare WHERE id = ?", (id,)).fetchone()
        if not rad:
            raise HTTPException(404, "Användaren finns inte.")
        if rad["roll"] in ("ADMIN", "SYSADMIN"):
            raise HTTPException(403, "Administratörer återställs med diarium-konto på servern.")
        if not rad["aktiv"]:  # slutgranskningen 2026-10-17
            raise HTTPException(409, "Kontot är avstängt. Aktivera det först.")
        if not epost.installd():
            raise HTTPException(409, "Ingen e-postserver. Länken kan inte skickas.")
        if not rad["epost"]:
            raise HTTPException(400, "Kontot har ingen e-postadress att skicka länken till.")
        with konto.utkorg() as ut, conn:
            lank = konto.starta(conn, id, str(user["id"]))
        if lank is None:
            raise HTTPException(409, "För många länkar under det senaste dygnet.")
        if not await ut.skicka():
            raise HTTPException(502, "Kontot är återställt, men mejlet kunde inte skickas. Försök igen om en stund.")
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/begaran/{id}/handlingar")
async def begaran_handlingar(request: Request, id: int):
    """Registratorn kopplar handlingar till en begäran.

    Handlingar med sekretessmarkering läggs fram som DELVIS med markeringens lagrum, så att
    beslutsfattaren prövar dem. Det är ett förslag, inget beslut.
    """
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    try:
        ids = [int(x) for x in form.getlist("handling_ids")]
    except ValueError:
        raise HTTPException(400, "Ogiltig handling.")
    if not ids:
        raise HTTPException(400, "Markera minst en handling.")
    conn = get_db()
    try:
        b = conn.execute("SELECT status FROM begaran WHERE id = ?", (id,)).fetchone()
        if not b:
            raise HTTPException(404, "Begäran finns inte.")
        if b["status"] != "NY":
            raise HTTPException(409, "Begäran är inte öppen.")
        try:
            begaran_lagg_till(conn, id, ids, aktor=("ANVANDARE", str(user["id"])))
        except ValueError as e:
            raise HTTPException(400, str(e))
        
        return {"kopplade": len(ids)}
    finally:
        conn.close()




@app.post("/api/begaran/{id}/lagg-till")
async def begaran_lagg_till_endpoint(request: Request, id: int):
    """Lägg till handlingar till begäran (endast när den är NY)."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    try:
        ids = [int(x) for x in form.getlist("handling_ids")]
    except ValueError:
        raise HTTPException(400, "Ogiltig handling.")
    skal = form.get("skal")
    if not ids:
        raise HTTPException(400, "Markera minst en handling.")

    conn = get_db()
    try:
        b = conn.execute("SELECT status FROM begaran WHERE id = ?", (id,)).fetchone()
        if not b:
            raise HTTPException(404, "Begäran finns inte.")
        try:
            from .service import begaran_lagg_till
            begaran_lagg_till(conn, id, ids, skal=skal,
                             aktor=("ANVANDARE", str(user["id"])))
        except ValueError as e:
            raise HTTPException(400, str(e))
        except BegaranLast:
            raise HTTPException(409, "Begäran är lämnad till beslutsfattaren. Ta tillbaka den först.")
        from .ai_narvaro import jobb_begaran_gransk, jobb_header
        ai_hdr = jobb_header(jobb_begaran_gransk(conn, id, user["roll"]))
        if request.headers.get("HX-Request"):
            resp = {"lagt_till": len(ids)}
            return Response(content=json.dumps(resp), headers={"HX-Refresh": "true", **ai_hdr},
                            media_type="application/json")
        return JSONResponse({"lagt_till": len(ids)}, headers=ai_hdr or None)
    finally:
        conn.close()


@app.post("/api/begaran/{id}/ta-bort")
async def begaran_ta_bort_endpoint(request: Request, id: int):
    """Ta bort en handling från begäran (endast när den är NY)."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    try:
        handling_id = int(form.get("handling_id", 0))
    except ValueError:
        raise HTTPException(400, "Ogiltig handling.")
    if not handling_id:
        raise HTTPException(400, "Ogiltig handling.")

    conn = get_db()
    try:
        b = conn.execute("SELECT status FROM begaran WHERE id = ?", (id,)).fetchone()
        if not b:
            raise HTTPException(404, "Begäran finns inte.")
        try:
            from .service import begaran_ta_bort
            begaran_ta_bort(conn, id, handling_id,
                           aktor=("ANVANDARE", str(user["id"])))
        except LookupError:
            raise HTTPException(404, "Handlingen finns inte i begäran.")
        except ValueError as e:
            raise HTTPException(400, str(e))
        except BegaranLast:
            raise HTTPException(409, "Begäran är lämnad till beslutsfattaren. Ta tillbaka den först.")
        if request.headers.get("HX-Request"):
            resp = {"tog_bort": handling_id}
            return Response(content=json.dumps(resp), headers={"HX-Refresh": "true"},
                            media_type="application/json")
        return {"tog_bort": handling_id}
    finally:
        conn.close()








@app.post("/api/begaran/{id}/uppgifter")
async def begaran_uppgifter_endpoint(request: Request, id: int):
    """Uppdatera uppgifter om sökanden."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    sokande = form.get("sokande")
    kontakt = form.get("kontakt")
    onskad_form = form.get("onskad_form")

    conn = get_db()
    try:
        b = conn.execute("SELECT status, onskad_form FROM begaran WHERE id = ?", (id,)).fetchone()
        if not b:
            raise HTTPException(404, "Begäran finns inte.")
        # Efter beslutet skrivs svaret för sättet personen vill få handlingarna. Byts sättet, laddas sidan om så att
        # rutan får det nya svaret (X23, junioren 2026-11-13: förut skickades det gamla utkastet).
        nytt_satt = bool(onskad_form) and onskad_form != b["onskad_form"] and b["status"] == "BESLUTAD"
        try:
            from .service import begaran_uppgifter
            begaran_uppgifter(conn, id, sokande=sokande, kontakt=kontakt,
                              onskad_form=onskad_form,
                              aktor=("ANVANDARE", str(user["id"])))
        except ValueError as e:
            raise HTTPException(400, str(e))
        except BegaranLast:
            raise HTTPException(409, "Uppgifterna kan inte ändras när begäran är expedierad.")
        if nytt_satt and request.headers.get("HX-Request"):
            return Response(content="Sparat.", media_type="text/html", headers=kvitto(
                "Klart. Svaret nedan är nu skrivet för det nya sättet. Läs det innan du skickar.", **{"HX-Refresh": "true"}))
        if form.get("autospara") == "1" and request.headers.get("HX-Request"):
            from datetime import datetime as _dt
            from zoneinfo import ZoneInfo as _Zi
            return Response(content=f"Sparat kl. {_dt.now(_Zi('Europe/Stockholm')).strftime('%H.%M')}.", media_type="text/html")
        if request.headers.get("HX-Request"):
            resp = {"sparad": True}
            return Response(content=json.dumps(resp), headers={"HX-Refresh": "true"},
                            media_type="application/json")
        return {"sparad": True}
    finally:
        conn.close()

@app.post("/api/begaran/{id}/registrering")
async def begaran_registrering_endpoint(request: Request, id: int):
    """Steg 1 igen: ändra vad som begärs, hur och när begäran kom in, och typ (användaren 2026-10-08)."""
    from .service import begaran_andra_registrering
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    conn = get_db()
    try:
        try:
            soker_igen = begaran_andra_registrering(
                conn, id, text=str(form.get("text", "")), kanal=str(form.get("kanal", "")),
                typ=str(form.get("typ", "")), mottagen_at=str(form.get("mottagen_at", "")),
                aktor=("ANVANDARE", str(user["id"])))
        except LookupError as e:
            raise HTTPException(404, str(e))
        except BegaranLast as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))
        from .ai_narvaro import jobb_begaran, jobb_header
        ai_hdr = jobb_header(jobb_begaran(conn, id, user["roll"])) if soker_igen else {}
        text = ("Klart. Registreringen är ändrad. AI-stödet söker efter handlingar igen." if soker_igen
                else "Klart. Registreringen är ändrad.")
        return Response(content=json.dumps({"ok": True}), headers=kvitto(text, **{"HX-Refresh": "true", **ai_hdr}),
                        media_type="application/json")
    finally:
        conn.close()


@app.post("/api/begaran/{id}/ai-sok")
async def begaran_ai_sok(request: Request, id: int):
    """Låt AI-stödet söka igen (användaren 2026-10-20): AI-stödet kunde avbrytas och sidan hade ingen knapp för
    att börja om. Resultatet rensas, och agenten tar begäran vid nästa varv."""
    from .service import begaran_ai_soka_igen
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    conn = get_db()
    try:
        try:
            begaran_ai_soka_igen(conn, id, aktor=("ANVANDARE", str(user["id"])))
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))
        from .ai_narvaro import jobb_begaran, jobb_header
        ai_hdr = jobb_header(jobb_begaran(conn, id, user["roll"]), tyst_kvitto=True)
        return Response(content=json.dumps({"ok": True}),
                        headers=kvitto("Klart. AI-stödet har fått begäran igen och söker nu.",
                                       **{"HX-Refresh": "true", **ai_hdr}),
                        media_type="application/json")
    finally:
        conn.close()


@app.post("/api/begaran/{id}/ingen-begaran")
async def begaran_ingen_endpoint(request: Request, id: int):
    """Det här är ingen begäran (registrerad av misstag). Begäran makuleras, ärendet avslutas och handlingen
    blir en vanlig handling igen (användaren 2026-10-09)."""
    from .service import begaran_ingen
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    conn = get_db()
    try:
        try:
            hid = begaran_ingen(conn, id, str(form.get("skal", "")), aktor=("ANVANDARE", str(user["id"])))
        except LookupError:
            raise HTTPException(404, "Begäran finns inte.")
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "skal"})
        mal = f"/handlingar/{hid}" if hid else f"/begaran/{id}"
        return Response(content=json.dumps({"ok": True}),
                        headers=kvitto("Klart. Begäran är makulerad som felregistrering och ärendet är avslutat."
                                       + (" Handlingen är en vanlig handling igen: lägg den i rätt ärende." if hid else ""),
                                       **{"HX-Redirect": mal}),
                        media_type="application/json")
    finally:
        conn.close()


@app.post("/api/begaran/{id}/tillbaka")
async def begaran_tillbaka_endpoint(request: Request, id: int):
    """Från Pröva tillbaka till Samla handlingar. Sökintyget och vem som ska pröva tas bort."""
    from .service import begaran_tillbaka_samla
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    conn = get_db()
    try:
        try:
            form = await request.form()
            begaran_tillbaka_samla(conn, id, aktor=("ANVANDARE", str(user["id"])), skal=str(form.get("skal", "")),
                                   user=user)
        except LookupError as e:
            raise HTTPException(404, str(e))
        except BegaranLast as e:
            raise HTTPException(409, str(e))
        return Response(content=json.dumps({"ok": True}),
                        headers=kvitto("Klart. Begäran är tillbaka i Samla handlingar. Ändra listan och intyga sökningen igen.",
                                       **{"HX-Redirect": f"/begaran/{id}#nu"}),
                        media_type="application/json")
    finally:
        conn.close()


@app.post("/api/begaran/{id}/expediera")
async def begaran_expediera(request: Request, id: int):
    """Expediera begäran."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    conn = get_db()
    try:
        b = conn.execute("SELECT status FROM begaran WHERE id = ?", (id,)).fetchone()
        if not b:
            raise HTTPException(404, "Begäran finns inte.")
        if b["status"] != "BESLUTAD":
            raise HTTPException(409, "Begäran kan expedieras först när beslutet är fattat.")
        if not _far_skicka(conn, user, id):
            raise HTTPException(403, "Bara registratorn och den som fattade beslutet kan expediera.")
        from .service import expediera
        from .guide import nasta
        try:
            expediera(conn, id, user)
        except ValueError as e:  # ombud utan kontrollerad fullmakt, eller leveransen är inte registrerad
            raise HTTPException(409, str(e))
        _via_chatten(conn, form, user, "begaran", id)
        if request.headers.get("HX-Request"):
            return Response(content=json.dumps({"expedierad": True}),
                            headers={"HX-Redirect": nasta(conn, user, "expedierad", utom=f"/begaran/{id}")},
                            media_type="application/json")
        return {"expedierad": True}
    finally:
        conn.close()

def _begaran_fanns(conn, id):
    if not conn.execute("SELECT 1 FROM begaran WHERE id = ?", (id,)).fetchone():
        raise HTTPException(404, "Begäran finns inte.")


def _uppdatera_sidan(res=None, **rubriker):
    """Sidan laddas om så att den visar det nya läget."""
    return JSONResponse(res or {"ok": True}, headers={**rubriker, "HX-Refresh": "true"})


@app.post("/api/begaran/{id}/ombud")
async def begaran_ombud(request: Request, id: int):
    """Spara ombudet (namn och vem ombudet företräder), eller ta bort det med ta_bort=1. Ombud är frivilligt."""
    from . import leverans
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    conn = get_db()
    try:
        _begaran_fanns(conn, id)
        try:
            if form.get("ta_bort") == "1":
                leverans.ombud_ta_bort(conn, id, user)
                return _uppdatera_sidan(**kvitto("Klart. Ombudet är borttaget."))
            leverans.ombud_spara(conn, id, form.get("ombud_namn"), form.get("ombud_foretrader"), user)
        except BegaranLast as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))
        return _uppdatera_sidan()
    finally:
        conn.close()


@app.post("/api/begaran/{id}/fullmakt")
async def begaran_fullmakt(request: Request, id: int):
    """Ladda upp fullmakten. Den sparas som inkommen handling i begärans ärende."""
    from . import leverans
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    fil = form.get("fil")
    if not fil or not hasattr(fil, "read") or not (fil.filename or "").strip():
        raise HTTPException(400, "Välj filen med fullmakten.")
    data = await fil.read(MAX_FIL + 1)
    if len(data) > MAX_FIL:
        raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
    if not data:
        raise HTTPException(400, "Filen är tom.")
    conn = get_db()
    try:
        _begaran_fanns(conn, id)
        try:
            hid = leverans.fullmakt_ladda_upp(conn, get_store(), id, data, fil.filename, fil.content_type, user)
        except BegaranLast as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))
        return _uppdatera_sidan({"handling_id": hid})
    finally:
        conn.close()


@app.post("/api/begaran/{id}/fullmakt-kontroll")
async def begaran_fullmakt_kontroll(request: Request, id: int):
    """Registratorn bekräftar att fullmakten är kontrollerad. Vem och när loggas."""
    from . import leverans
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    conn = get_db()
    try:
        _begaran_fanns(conn, id)
        try:
            leverans.fullmakt_kontrollera(conn, id, user, form.get("kontrollerad"))
        except BegaranLast as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "kontrollerad"})
        return _uppdatera_sidan()
    finally:
        conn.close()


@app.post("/api/begaran/{id}/leverans")
async def begaran_leverans(request: Request, id: int):
    """Registrera leveransen när uppgifterna är sekretessbelagda eller ska skickas rekommenderat: brevet är skickat
    (adressen kontrollerad), eller legitimationen är kontrollerad. Begäran blir klar."""
    from . import leverans
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    conn = get_db()
    try:
        _begaran_fanns(conn, id)
        if not _far_skicka(conn, user, id):
            raise HTTPException(403, "Bara registratorn och den som fattade beslutet kan registrera leveransen.")
        b = conn.execute("SELECT onskad_form FROM begaran WHERE id = ?", (id,)).fetchone()
        try:
            if b["onskad_form"] == "REKOMMENDERAT":
                res = leverans.rekommenderat_skickat(conn, id, user, form.get("adress_kontrollerad"),
                                                     form.get("skickat_datum"), form.get("hall_oppet") == "1")
            else:
                res = leverans.legitimation_kontrollerad(conn, id, user, form.get("legitimation"),
                                                         form.get("hall_oppet") == "1")
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "adress_kontrollerad" if b["onskad_form"] == "REKOMMENDERAT" else "legitimation"})
        return _uppdatera_sidan(res)
    finally:
        conn.close()


@app.post("/api/begaran/{id}/postadress")
async def begaran_postadress(request: Request, id: int):
    """Spara Postadress för brevet när sökandens kontakt bara är en e-postadress. Bara vid rekommenderat brev."""
    from . import leverans
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    conn = get_db()
    try:
        _begaran_fanns(conn, id)
        if not _far_skicka(conn, user, id):
            raise HTTPException(403, "Bara registratorn och den som fattade beslutet kan skriva postadressen.")
        try:
            leverans.postadress_spara(conn, id, form.get("postadress"), user)
        except BegaranLast as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "postadress"})
        return _uppdatera_sidan()
    finally:
        conn.close()


@app.post("/api/begaran/{id}/mottagningsbevis")
async def begaran_mottagningsbevis(request: Request, id: int):
    """Mottagningsbeviset har kommit tillbaka: datum och, om man vill, en fil som sparas som handling i ärendet."""
    from . import leverans
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    fil = form.get("fil")
    uppladdad = None
    if fil and hasattr(fil, "read") and (fil.filename or "").strip():
        data = await fil.read(MAX_FIL + 1)
        if len(data) > MAX_FIL:
            raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
        if not data:
            raise HTTPException(400, "Filen är tom.")
        uppladdad = (data, fil.filename, fil.content_type)
    conn = get_db()
    try:
        _begaran_fanns(conn, id)
        if not _far_skicka(conn, user, id):
            raise HTTPException(403, "Bara registratorn och den som fattade beslutet kan registrera mottagningsbeviset.")
        try:
            hid = leverans.mottagningsbevis_registrera(conn, get_store(), id, user, form.get("datum"), uppladdad)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return _uppdatera_sidan({"handling_id": hid})
    finally:
        conn.close()


def _far_skicka(conn, user, begaran_id):
    """Registratorn och den som fattade beslutet får skicka svaret och se länken.
    Vägen "inget finns" utan beslut: den som skrev svaret skickar det själv, och registratorn kan också göra det.
    Ingen andra kontroll (beslut av användaren 2026-11-12, regel M1; ersätter firögat från 2026-10-20)."""
    from .utlamning import senaste_beslut
    b = conn.execute("SELECT ingar_av FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    ingar_av = str(b["ingar_av"]) if b and b["ingar_av"] else ""
    if ingar_av and ingar_av == str(user["id"]):
        return True
    beslut = senaste_beslut(conn, begaran_id)
    if beslut is not None:
        return user["roll"] == "ADMIN" or beslut["beslutsfattare"] == str(user["id"])
    if ingar_av:
        from .delegation import kan_besluta
        far = conn.execute("SELECT far_besluta FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
        return user["roll"] == "ADMIN" or kan_besluta(user["roll"], far[0] if far else 0)
    return False


@app.post("/api/begaran/{id}/skicka")
async def begaran_skicka(request: Request, id: int):
    """Skicka svaret i ett steg: länk, svar i diariet, e-post, expediera och avsluta ärendet."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    from . import utlamning
    from .guide import nasta
    conn = get_db()
    try:
        b = conn.execute("SELECT status, svar_utkast FROM begaran WHERE id = ?", (id,)).fetchone()
        if not b:
            raise HTTPException(404, "Begäran finns inte.")
        if not utlamning.kan_skicka_svar(b):
            raise HTTPException(409, "Begäran kan skickas först när beslutet är fattat.")
        if not _far_skicka(conn, user, id):
            raise HTTPException(403, "Bara registratorn och den som fattade beslutet kan skicka svaret.")
        try:
            max_antal = int(form.get("max_antal") or 3)
        except ValueError:
            max_antal = 0
        try:
            res = utlamning.skicka(conn, get_store(), id, user, str(form.get("text", "")),
                                   utlamning.bas_url(str(request.base_url)), max_antal=max_antal,
                                   hall_oppet=form.get("hall_oppet") == "1")
        except ValueError as e:
            raise HTTPException(400, str(e))
        except OSError as e:
            raise HTTPException(502, f"E-posten gick inte att skicka ({e}). Inget är sparat. Försök igen, "
                                     "eller välj Annat sätt och skicka själv.")
        _via_chatten(conn, form, user, "begaran", id)
        if request.headers.get("HX-Request"):
            if res.get("forberett"):  # rekommenderat brev eller legitimation: begäran är inte klar än
                return JSONResponse(res, headers=kvitto("Klart. Svaret är sparat i ärendet. Skicka det och registrera sedan leveransen.",
                                                        **{"HX-Redirect": f"/begaran/{id}?klart=forberett#nu"}))
            vart = (nasta(conn, user, "skickat", utom=f"/begaran/{id}") if res["epost_skickad"]
                    else (f"/begaran/{id}?klart=sparat-avslutat#skicka-sjalv" if utlamning.senaste_beslut(conn, id) is None
                          else f"/begaran/{id}?klart=sparat#skicka-sjalv"))
            return JSONResponse(res, headers={"HX-Redirect": vart})
        return res
    finally:
        conn.close()


@app.post("/api/installningar/statens-avgifter")
async def installningar_statens_avgifter(request: Request):
    """Följ statens avgifter för kopior (16 § avgiftsförordningen): 9 sidor gratis, 10 sidor 50 kr, sedan 2 kr per sida."""
    from .service import STATENS_AVGIFTER
    user = require_role(request, "ADMIN")
    conn = get_db()
    try:
        with conn:
            for k, v in STATENS_AVGIFTER.items():
                fore = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (k,)).fetchone()
                if fore and fore["varde"] == v:
                    continue
                conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (k, v))
                logg(conn, "ANVANDARE", "UPDATE", "installning", k, aktor_id=str(user["id"]),
                     orsak="Följ statens avgifter", fore=fore["varde"] if fore else None, efter=v)
        return Response(status_code=200, headers=kvitto("Klart. Statens avgifter gäller för beslut från nu.",
                                                        **{"HX-Refresh": "true"}))
    finally:
        conn.close()


@app.post("/api/begaran/{id}/rattelse")
async def begaran_rattelse(request: Request, id: int):
    """Rättelse eller tillägg till ett skickat svar. Blir en ny handling i ärendet (användaren 2026-10-09)."""
    from . import utlamning
    from .store import get_store
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    ny = str(form.get("ny_avgift", "")).strip().replace(",", ".")
    conn = get_db()
    try:
        _begaran_fanns(conn, id)
        if not _far_skicka(conn, user, id):
            raise HTTPException(403, "Bara registratorn och den som fattade beslutet kan skicka en rättelse.")
        try:
            ny_avgift = float(ny) if ny and form.get("sank_avgift") else None
            res = utlamning.skicka_rattelse(conn, get_store(), id, user, str(form.get("text", "")), ny_avgift)
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "text"})
        besked = ("Klart. Rättelsen är skickad med e-post och sparad i ärendet." if res["epost_skickad"] else
                  "Klart. Rättelsen är sparad i ärendet. Skicka den till personen själv: texten finns i handlingen.")
        return Response(content=json.dumps(res), media_type="application/json",
                        headers=kvitto(besked, **{"HX-Redirect": f"/handlingar/{res['handling_id']}"}))
    finally:
        conn.close()


@app.post("/api/begaran/{id}/ny-lank")
async def begaran_ny_lank(request: Request, id: int):
    """Ny länk till personen. Den gamla slutar gälla."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    from . import utlamning
    conn = get_db()
    try:
        b = conn.execute("SELECT status FROM begaran WHERE id = ?", (id,)).fetchone()
        if not b or b["status"] != "EXPEDIERAD":
            raise HTTPException(409, "En ny länk går bara att göra när svaret är skickat.")
        if not _far_skicka(conn, user, id):
            raise HTTPException(403, "Bara registratorn och den som fattade beslutet kan göra en ny länk.")
        try:
            max_antal = int(form.get("max_antal") or 3)
        except ValueError:
            max_antal = 0
        beslut = utlamning.senaste_beslut(conn, id)
        hinder = utlamning.lank_hinder(conn, id, beslut)
        if hinder:  # sekretess: ingen nedladdningslänk
            raise HTTPException(409, hinder)
        try:
            with conn:
                token = utlamning.skapa_lank(conn, id, beslut["id"], user["id"], max_antal)
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "max_antal"})
        url = utlamning.lank_url(utlamning.bas_url(str(request.base_url)), token)
        if not request.headers.get("HX-Request"):
            return JSONResponse({"lank": url})
        # Länken visas bara här, en gång: databasen har bara dess hash (pass 03, punkt 95).
        from .ui import render_template
        lankar = [{k: v for k, v in x.items() if k != "token"} for x in utlamning.lankar(conn, id)]
        sj = utlamning.svar_att_skicka_sjalv(conn, id) if form.get("visa") == "svar" else None
        if sj:
            b = dict(conn.execute("SELECT b.*, a.arende_nr FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id "
                                  "WHERE b.id = ?", (id,)).fetchone(), kod="EXPEDIERAD")
            sj.update(text=sj["text"].replace(utlamning.DOLD_LANK, url), lank=url,
                      amne=utlamning.amne_med_ref("Svar på din begäran", b.get("arende_nr")))
            html = render_template("_skicka_sjalv.html", {"b": b, "lev": None, "lankar": lankar, "skicka_sjalv": sj,
                                                          "csrf": request.cookies.get("csrf", "")})
        else:
            valda = conn.execute("SELECT 1 FROM begaran_handling WHERE begaran_id = ?", (id,)).fetchone()
            html = render_template("_lankar.html", {"b": {"id": id}, "lankar": lankar, "valda": bool(valda),
                                                    "ny_lank_hinder": None, "ny_lank": url})
        return HTMLResponse(html)
    finally:
        conn.close()


@app.post("/api/begaran/{id}/aterkalla")
async def begaran_aterkalla(request: Request, id: int):
    """Stäng länken, till exempel om den kom till fel person."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    from . import utlamning
    conn = get_db()
    try:
        if not _far_skicka(conn, user, id):
            raise HTTPException(403, "Bara registratorn och den som fattade beslutet kan stänga länken.")
        n = utlamning.aterkalla(conn, id, user["id"])
        return JSONResponse({"stangda": n}, headers={"HX-Redirect": f"/begaran/{id}?klart=stangd#lankar"})
    finally:
        conn.close()


@app.post("/api/hamtlankar/{lid}/forlang")
async def hamtlank_forlang(request: Request, lid: int):
    """Fler dagar och/eller fler hämtningar för en hämtlänk (sidan Hämtlänkar, 2026-10-11)."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    from . import utlamning
    conn = get_db()
    try:
        r = conn.execute("SELECT begaran_id FROM utlamning_lank WHERE id = ?", (lid,)).fetchone()
        if not r:
            raise HTTPException(404, "Länken finns inte.")
        if not _far_skicka(conn, user, r["begaran_id"]):
            raise HTTPException(403, "Bara registratorn och den som fattade beslutet kan förlänga länken.")
        try:
            dagar, fler = int(form.get("dagar") or 0), int(form.get("fler") or 0)
        except ValueError:
            raise HTTPException(400, "Välj fler dagar eller fler hämtningar.")
        try:
            with conn:
                utlamning.forlang(conn, lid, user["id"], dagar, fler)
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "dagar"})
        return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.api_route("/api/begaran/{id}/brev.pdf", methods=["GET", "POST"])
async def begaran_brev(request: Request, id: int):
    """Svaret som brev att skriva ut och skicka per post. Med länk bara som POST från rutan med den nya länken
    (fältet lank): databasen har inte länken (pass 03, punkt 95)."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    lank = str((await request.form()).get("lank") or "") if request.method == "POST" else ""
    from . import utlamning
    from .service import pdf_fran_markdown
    from starlette.concurrency import run_in_threadpool
    conn = get_db()
    try:
        if not conn.execute("SELECT 1 FROM begaran WHERE id = ?", (id,)).fetchone():
            raise HTTPException(404, "Begäran finns inte.")
        if not _far_skicka(conn, user, id):
            raise HTTPException(403, "Bara registratorn och den som fattade beslutet kan skriva ut svaret.")
        sj = utlamning.svar_att_skicka_sjalv(conn, id)
        if not sj:
            raise HTTPException(404, "Det finns inget svar att skriva ut.")
        text = sj["text"]
        if sj["behover_lank"]:
            kod = lank.rsplit("/", 1)[-1]
            info = utlamning.lank_info(conn, kod) if kod else None
            if not info or info["begaran_id"] != id or info["status"] != "GILTIG":
                raise HTTPException(409, "Länken visas bara när den görs. Klicka Visa svaret med länken och skriv ut "
                                         "därifrån.")
            text = text.replace(utlamning.DOLD_LANK, utlamning.lank_url(utlamning.bas_url(str(request.base_url)), kod))
        b = conn.execute("SELECT * FROM begaran WHERE id = ?", (id,)).fetchone()
        if b["onskad_form"] in ("REKOMMENDERAT", "PAPPER"):  # mottagarens adress överst, för fönsterkuvertet
            from . import leverans
            adress = leverans.postadress(b)
            if adress:
                text = adress.replace("\n", "  \n") + "\n\n" + text
        data = await run_in_threadpool(pdf_fran_markdown, text)  # ett långt svar tar sekunder: blockera inte servern
        return Response(data, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="svar-{id}.pdf"'})
    finally:
        conn.close()


@app.post("/api/arenden/{id}/avsluta")
async def arende_avsluta_endpoint(request: Request, id: int):
    """Avsluta ett ärende när allt i det är klart."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "EHT")
    _far_arbeta_forst(user, id)
    form = await request.form()
    conn = get_db()
    try:
        a = conn.execute("SELECT status, typ FROM arende WHERE id = ?", (id,)).fetchone()
        if not a:
            raise HTTPException(404, "Ärendet finns inte.")
        if a["status"] == "AVSLUTAD":
            raise HTTPException(409, "Ärendet är redan avslutat.")
        if conn.execute("SELECT 1 FROM begaran WHERE arende_id = ? AND status NOT IN ('EXPEDIERAD', 'MAKULERAD')", (id,)).fetchone():
            raise HTTPException(409, "Begäran i ärendet är inte klar. Gör klart begäran först.")
        from . import klagomal
        if a["typ"] == klagomal.TYP and user["roll"] not in klagomal.STYRELSE:
            raise HTTPException(403, "Styrelsen avslutar klagomålet.")  # KR3
        if a["typ"] == klagomal.TYP and (hinder := klagomal.avslut_hinder(conn, id)):
            raise HTTPException(409, hinder + " Klagomålet avslutas när det är gjort.")
        anteckning = str(form.get("anteckning", "")).strip()[:500]
        # Grind 1 för elevärenden (2026-10-21): ett elevärende avslutas med ett skrivet resultat (vad som
        # utreddes och vad som gjordes) och utan öppna uppgifter. Förut krävdes ett beslut, men ett elevärende
        # kan inte få ett beslut i systemet, så ärendet gick aldrig att avsluta.
        from .service import ELEVARENDE_TYPER
        # Ett klagomål till skolan avslutas när rektorns uppgifter är gjorda (K12, granskningen 2026-11-18, F4).
        if a["typ"] == "KLAGOMAL_SKOLA" and conn.execute(
                "SELECT 1 FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL", (id,)).fetchone():
            raise HTTPException(409, "Ärendet har uppgifter som inte är gjorda. Markera dem som gjorda först.")
        if a["typ"] in ELEVARENDE_TYPER:
            if conn.execute("SELECT 1 FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL", (id,)).fetchone():
                raise HTTPException(409, "Ärendet har uppgifter som inte är gjorda. Markera dem som gjorda först.")
            if len(anteckning) < 10:
                raise HTTPException(400, "Skriv vad som utreddes och vad som gjordes innan du avslutar ärendet.",
                                    headers={"X-Fel-Falt": "anteckning"})
        arende_avsluta(conn, id, anteckning or None, aktor=("ANVANDARE", str(user["id"])))
        if a["typ"] in ELEVARENDE_TYPER:
            from . import eht_komplettera
            # Länkarna till anmälaren slutar gälla (2026-10-26), utom frågorna: de gäller 14 dagar till, och ett sent
            # svar diarieförs i det avslutade ärendet (val A, användaren 2026-11-03).
            eht_komplettera.stang(conn, id, avslut=True)
        vidare = f"/eht/arenden/{id}" if a["typ"] in ELEVARENDE_TYPER else f"/arenden/{id}"
        # Från Väntar på dig på /eht (stanna=1) stannar man på listan (användaren 2026-11-02: avsluta utan att öppna
        # ärendet). Annars går man till ärendet som förut.
        vart = {"HX-Refresh": "true"} if request.query_params.get("stanna") == "1" else {"HX-Redirect": vidare}
        # Ett avslutat elevärende anonymiseras efter svaret, så att huvudmannen och revisorn kan läsa det (2026-10-25).
        return Response(content=json.dumps({"ok": True}), headers=vart,
                        media_type="application/json",
                        background=_anonymisera(id) if a["typ"] in ELEVARENDE_TYPER else None)
    finally:
        conn.close()


# --- EHT: elevhälsoteamets portal (användaren 2026-10-21, docs/plan/2026-10-21_eht.md) ------------------------------

def _eht_arende_forst(user, id, inbjuden=False):
    """Behörighet före kontroll av indata (slutgranskningen 2026-10-17)."""
    conn = get_db()
    try:
        return _eht_arende(conn, user, id, inbjuden)
    finally:
        conn.close()


def _eht_arende(conn, user, id, inbjuden=False):
    """Ett öppet elevärende som användaren (EHT eller rektorn) får arbeta i. 404 annars (E3). inbjuden: också ett
    annat ärende som rektorn har bjudit in användaren i elevhälsan till (anteckningar och filer, användaren 2026-11-03)."""
    from .service import ELEVARENDE_TYPER, ELEVARENDE_ROLLER, eht_inbjuden
    if user["roll"] not in ELEVARENDE_ROLLER:
        raise HTTPException(403, "Bara elevhälsoteamet och rektorn arbetar i EHT.")
    a = conn.execute("SELECT id, typ, status FROM arende WHERE id = ?", (id,)).fetchone()
    if not a or a["typ"] not in ELEVARENDE_TYPER and not (
            inbjuden and user["roll"] == "EHT" and eht_inbjuden(conn, id, user["id"])):
        raise HTTPException(404, "Elevärendet finns inte.")
    if a["status"] == "AVSLUTAD":
        raise HTTPException(409, "Ärendet är avslutat.")
    return a


@app.post("/api/eht/arenden/{id}/ta")
async def eht_ta_arende(request: Request, id: int):
    """"Jag tar ärendet" (E7): den som klickar blir ansvarig och får typens fasta uppgifter."""
    from .service import arende_ta, ArendeStangt
    user = require_role(request, "BESLUTSFATTARE", "EHT")
    conn = get_db()
    try:
        _eht_arende(conn, user, id)
        a = conn.execute("SELECT tilldelad_id FROM arende WHERE id = ?", (id,)).fetchone()
        vart = {"HX-Refresh": "true"} if request.query_params.get("stanna") == "1" else {"HX-Redirect": f"/eht/arenden/{id}"}
        if a["tilldelad_id"] == user["id"]:
            # Redan ditt (användaren 2026-11-02: chatten frågade två gånger, och andra Ja sa "Någon annan ansvarar
            # redan"). Inget ändras och inget loggas.
            return Response(content=json.dumps({"ok": True, "redan": True}), media_type="application/json", headers=vart)
        try:
            arende_ta(conn, id, ("ANVANDARE", str(user["id"])))
            from . import eht_vanlig
            eht_vanlig.ta_over(conn, id)  # en enstaka kränkning: nu är den elevhälsans (2026-11-01)
        except ArendeStangt as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))
        # Från listan på /eht (stanna=1) stannar man på sidan, och kortet flyttar upp till Väntar på dig (app.js,
        # användaren 2026-11-02). Från ärendets sida går man till ärendet som förut.
        return Response(content=json.dumps({"ok": True}), media_type="application/json",
                        headers=vart, background=_fyll_direkt(id))
    finally:
        conn.close()


def _anonymisera(arende_id):
    """Den anonyma kopian av ett avslutat elevärende, efter svaret (eht_anonym.anonymisera; utan AI-svar görs den senare
    av agentens slinga)."""
    from starlette.background import BackgroundTask

    async def kor():
        from . import eht_anonym
        conn = get_db()
        try:
            await eht_anonym.anonymisera(conn, arende_id)
        finally:
            conn.close()
    return BackgroundTask(kor)


def _fyll_direkt(arende_id, bara_tomma=False):
    """AI-stödet fyller i stegen i elevärendet direkt, efter svaret (användaren 2026-10-24; eht_ai.fyll_arende)."""
    from starlette.background import BackgroundTask
    from . import eht_ai
    return BackgroundTask(eht_ai.fyll_arende, arende_id, bara_tomma=bara_tomma)


@app.post("/api/eht/arenden/{id}/fil")
async def eht_fil(request: Request, id: int):
    """Lägg en fil i elevärendet (E8). Den blir en handling i ärendet; registratorn granskar den som vanligt."""
    from . import skapa
    from .service import handling_koppla
    user = require_role(request, "BESLUTSFATTARE", "EHT")
    _eht_arende_forst(user, id, inbjuden=True)
    form = await request.form()
    f = form.get("fil")
    if f is None or not getattr(f, "filename", ""):
        raise HTTPException(400, "Välj en fil.", headers={"X-Fel-Falt": "fil"})
    data = await f.read(MAX_FIL + 1)
    if len(data) > MAX_FIL:
        raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {MAX_FIL // 1_000_000} MB.")
    if not data:
        raise HTTPException(400, "Filen är tom.", headers={"X-Fel-Falt": "fil"})
    riktning = str(form.get("riktning", "") or "UPPRATTAD")
    conn = get_db()
    try:
        _eht_arende(conn, user, id, inbjuden=True)
        try:
            hid, finns = skapa.registrera_fil(conn, get_store(), data, f.filename, f.content_type, user,
                                              riktning=riktning, kanal="UPLOAD")
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "riktning"})
        if finns:
            raise HTTPException(409, "Filen finns redan i diariet. Be registratorn lägga den i ärendet.")
        handling_koppla(conn, hid, id, aktor=("ANVANDARE", str(user["id"])))
        return JSONResponse({"handling_id": hid}, headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/eht/arenden/{id}/anteckning")
async def eht_anteckning(request: Request, id: int):
    """Skriv en tjänsteanteckning i elevärendet (E8): samtal, möte eller besök. Den blir en handling i ärendet."""
    from . import skapa
    user = require_role(request, "BESLUTSFATTARE", "EHT")
    _eht_arende_forst(user, id, inbjuden=True)
    form = await request.form()
    datum = _skapa_datum(form.get("datum"))
    conn = get_db()
    try:
        _eht_arende(conn, user, id, inbjuden=True)
        try:
            elever = skapa.valda_elever(conn, form.getlist("person_id"), bara_ej_skydd=False)
            hid = skapa.anteckning(conn, get_store(), user, form.get("rubrik", ""), form.get("text", ""), datum,
                                   str(form.get("typ", "") or "MOTE"), str(form.get("med_vem", "")), id,
                                   elever=elever, klockslag=str(form.get("klockslag", "")),
                                   nasta_steg=str(form.get("nasta_steg", "")))
        except ValueError as e:
            hdrs = {"X-Fel-Falt": "klockslag"} if "klockslag" in str(e).lower() else None
            raise HTTPException(400, _rubrik_fel(e) if "rubrik ogiltig" in str(e) else str(e), headers=hdrs)
        return JSONResponse({"handling_id": hid}, headers={"HX-Refresh": "true"})
    finally:
        conn.close()


@app.post("/api/arenden/{id}/oppna")
async def arende_oppna_endpoint(request: Request, id: int):
    """Öppna ett avslutat ärende igen (bara registratorn)."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    # Ett elevärende öppnas av rektorn, inte av registratorn. Ett vanligt ärende bara av registratorn (pass 03).
    from .service import ELEVARENDE_TYPER
    if _far_arbeta_forst(user, id) not in ELEVARENDE_TYPER and user["roll"] != "ADMIN":
        raise HTTPException(403, "Bara registratorn öppnar ett avslutat ärende igen.")
    conn = get_db()
    try:
        a = conn.execute("SELECT status, ersatt_av FROM arende WHERE id = ?", (id,)).fetchone()
        if not a:
            raise HTTPException(404, "Ärendet finns inte.")
        if a["status"] != "AVSLUTAD":
            raise HTTPException(409, "Ärendet är redan öppet.")
        if a["ersatt_av"]:
            raise HTTPException(409, "Ärendet är felregistrerat. Handlingarna ligger i ärendet som ersatte det.")
        with conn:
            # Öppnas ett elevärende igen gäller den anonyma kopian inte längre (eht_anonym, 2026-10-25).
            conn.execute("UPDATE arende SET status = 'OPPEN', avslutad_at = NULL, anonym = NULL, anonymiserad_at = NULL "
                         "WHERE id = ?", (id,))
            logg(conn, "ANVANDARE", "UPDATE", "arende", id, efter=json.dumps({"status": "OPPEN"}),
                 aktor_id=str(user["id"]))
        return Response(content=json.dumps({"ok": True}), headers={"HX-Redirect": f"/arenden/{id}"},
                        media_type="application/json")
    finally:
        conn.close()


@app.post("/api/arenden/{id}/sekretess-forslag")
async def arende_sekretess_forslag(request: Request, id: int):
    """Be AI-stödet föreslå sekretess för alla handlingar i ärendet."""
    user = require_role(request, "ADMIN", "SYSADMIN", "BESLUTSFATTARE")
    from .service import sekretess_begar
    conn = get_db()
    try:
        if not conn.execute("SELECT 1 FROM arende WHERE id = ?", (id,)).fetchone():
            raise HTTPException(404, "Ärendet finns inte.")
        # Hämta alla handlingar i ärendet
        handlingar = [r["id"] for r in conn.execute("SELECT id FROM handling WHERE arende_id = ? AND gallrad_at IS NULL", (id,))]
        if not handlingar:
            raise HTTPException(400, "Ärendet har inga handlingar.")
        sekretess_begar(conn, handlingar, ("ANVANDARE", str(user["id"])))
        from .ai_narvaro import jobb_handling, jobb_header
        ai_hdr = jobb_header([jobb_handling(conn, hid, user["roll"]) for hid in handlingar[:5]], tyst_kvitto=True)
        return Response(status_code=204, headers={"HX-Refresh": "true", **ai_hdr})
    finally:
        conn.close()


@app.post("/api/begaran/{id}/avgift-betald")
async def begaran_avgift_betald(request: Request, id: int):
    """Bokföringsnotering om att avgiften för en begäran är betald (P2-EXT-06). Spärrar ALDRIG utlämnande."""
    from .service import stockholm_now
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    if request.headers.get("content-type", "").startswith("application/json"):
        body = await request.json()
        betald = bool(body.get("betald", True))
    else:
        form = await request.form()
        val = form.getlist("betald")
        betald = (str(val[-1]) in ("1", "true", "on")) if val else False
    conn = get_db()
    try:
        b = conn.execute("SELECT id, avgift_betald_at, avgift_betald_av FROM begaran WHERE id = ?", (id,)).fetchone()
        if not b:
            raise HTTPException(404, "Begäran finns inte.")
        ny_at = stockholm_now().isoformat() if betald else None
        ny_av = user["id"] if betald else None
        with conn:
            conn.execute(
                "UPDATE begaran SET avgift_betald_at = ?, avgift_betald_av = ? WHERE id = ?",
                (ny_at, ny_av, id),
            )
            logg(
                conn,
                "ANVANDARE",
                "UPDATE",
                "begaran",
                id,
                fore=json.dumps({"avgift_betald": bool(b["avgift_betald_at"])}),
                efter=json.dumps({"avgift_betald": bool(betald)}),
                orsak="Avgiftsnotering uppdaterad",
                kanal="avgift_betald",
                aktor_id=str(user["id"]),
            )
        text = "Klart. Avgiften är noterad som betald." if betald else "Klart. Betalningsnoteringen är borttagen."
        return JSONResponse(
            {"ok": True, "avgift_betald_at": ny_at},
            headers=kvitto(text, **{"HX-Refresh": "true"}),
        )
    finally:
        conn.close()


@app.post("/api/begaran/{id}/avgiftsbeslut")
async def begaran_avgiftsbeslut_endpoint(request: Request, id: int):
    """Formellt avgiftsbeslut med besvärshänvisning till Skatteverket (23 § avgiftsförordningen / 4 § 2026:1760)."""
    from .delegation import kan_besluta
    from .service import avgiftsbeslut_skapa
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    if not kan_besluta(user["roll"], user.get("far_besluta")):
        raise HTTPException(403, "Bara den som har delegation får fatta formellt avgiftsbeslut.")
    form = await request.form()
    steg_bekrafta(request, user, form.get("step_up"))
    belopp_str = str(form.get("belopp") or form.get("kronor") or "").strip().replace(",", ".")
    motivering = str(form.get("motivering") or "").strip()
    belopp = None
    if belopp_str:
        try:
            belopp = float(belopp_str)
        except ValueError:
            raise HTTPException(400, "Skriv ett belopp i kronor, till exempel 50.", headers={"X-Fel-Falt": "belopp"})
    conn = get_db()
    try:
        try:
            res = avgiftsbeslut_skapa(conn, get_store(), id, ("ANVANDARE", str(user["id"])),
                                      motivering=motivering, belopp=belopp)
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "belopp"})
        return JSONResponse(
            res,
            headers=kvitto("Klart. Formellt avgiftsbeslut är diariefört med överklagandehänvisning till Skatteverket.",
                           **{"HX-Refresh": "true"}),
        )
    finally:
        conn.close()


@app.post("/api/begaran/{id}/gdpr-forlang")
async def begaran_gdpr_forlang_endpoint(request: Request, id: int):
    """GDPR-begäran: förläng tiden med två månader (artikel 12.3), med skälet (användaren 2026-11-04)."""
    from .service import begaran_gdpr_forlang
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    conn = get_db()
    try:
        try:
            begaran_gdpr_forlang(conn, id, form.get("skal", ""), user["id"])
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "skal"})
    finally:
        conn.close()
    return Response(status_code=204, headers={"HX-Refresh": "true"})


@app.post("/api/handlingar/{id}/begransa")
async def handling_begransa_endpoint(request: Request, id: int):
    """Begränsa behandlingen av en handling (artikel 18), eller låt begränsningen upphöra (upphor=1)."""
    from .service import handling_begransa, handling_begransning_upphor
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    conn = get_db()
    try:
        try:
            if form.get("upphor") == "1":
                handling_begransning_upphor(conn, id, user["id"])
            else:
                handling_begransa(conn, id, form.get("skal", ""), user["id"])
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "skal"})
    finally:
        conn.close()
    return Response(status_code=204, headers={"HX-Refresh": "true"})


def _gallringsstopp_fel(e):
    """ValueError från gallringsstopp_satt/hav bär (fält, text) för X-Fel-Falt."""
    if e.args and isinstance(e.args[0], tuple) and len(e.args[0]) == 2:
        falt, msg = e.args[0]
        return HTTPException(400, msg, headers={"X-Fel-Falt": falt})
    return HTTPException(400, str(e), headers={"X-Fel-Falt": "skal"})


@app.post("/api/handlingar/{id}/oppet-kopia")
async def handling_oppet_kopia_godkann(request: Request, id: int):
    """Registratorn godkänner kopiorna för det öppna diariet (säkerhetsgranskningen pass 03, punkt 10)."""
    from . import bladdra
    from .eht_anonym import Andrad
    user = require_role(request, "ADMIN")
    form = await request.form()
    conn = get_db()
    try:
        if not conn.execute("SELECT 1 FROM handling WHERE id = ?", (id,)).fetchone():
            raise HTTPException(404, "Handlingen finns inte.")
        try:
            bladdra.godkann_publik(conn, id, user, str(form.get("summa", "")))
        except Andrad as e:
            raise HTTPException(409, str(e))
    finally:
        conn.close()
    return Response(status_code=204, headers={"HX-Refresh": "true"})


@app.post("/api/handlingar/{id}/oppet-kopia/neka")
async def handling_oppet_kopia_neka(request: Request, id: int):
    """Registratorn väljer att filerna inte visas i det öppna diariet (användaren 2026-12-23)."""
    from . import bladdra
    from .eht_anonym import Andrad
    user = require_role(request, "ADMIN")
    form = await request.form()
    conn = get_db()
    try:
        if not conn.execute("SELECT 1 FROM handling WHERE id = ?", (id,)).fetchone():
            raise HTTPException(404, "Handlingen finns inte.")
        try:
            bladdra.neka_publik(conn, id, user, str(form.get("summa", "")))
        except Andrad as e:
            raise HTTPException(409, str(e))
    finally:
        conn.close()
    return Response(status_code=204, headers={"HX-Refresh": "true"})


@app.post("/api/handlingar/{id}/gallringsstopp")
async def handling_gallringsstopp_endpoint(request: Request, id: int):
    """Sätt eller häv (upphor=1) manuellt gallringsstopp på en handling (GS4)."""
    from .service import gallringsstopp_satt, gallringsstopp_hav
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    conn = get_db()
    try:
        try:
            if form.get("upphor") == "1":
                gallringsstopp_hav(conn, "handling", id, user["id"])
            else:
                gallringsstopp_satt(conn, "handling", id, form.get("typ", ""), form.get("skal", ""), user["id"])
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise _gallringsstopp_fel(e)
    finally:
        conn.close()
    return Response(status_code=204, headers={"HX-Refresh": "true"})


@app.post("/api/arenden/{id}/gallringsstopp")
async def arende_gallringsstopp_endpoint(request: Request, id: int):
    """Sätt eller häv (upphor=1) manuellt gallringsstopp på ett helt ärende (GS4)."""
    from .service import gallringsstopp_satt, gallringsstopp_hav
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    conn = get_db()
    try:
        try:
            if form.get("upphor") == "1":
                gallringsstopp_hav(conn, "arende", id, user["id"])
            else:
                gallringsstopp_satt(conn, "arende", id, form.get("typ", ""), form.get("skal", ""), user["id"])
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise _gallringsstopp_fel(e)
    finally:
        conn.close()
    return Response(status_code=204, headers={"HX-Refresh": "true"})


@app.post("/api/begaran/{id}/inga-handlingar")
async def begaran_inga_handlingar_endpoint(request: Request, id: int):
    """Inga handlingar finns: spara svaret, eller fatta beslut om avslag om personen vill kunna överklaga."""
    from .service import begaran_inga_handlingar
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    med_beslut = str(form.get("beslut", "")) == "1"
    if med_beslut:
        if not user.get("kan_besluta"):
            raise HTTPException(403, "Bara den som har delegation får besluta om avslag. Be någon som får besluta.")
        steg_bekrafta(request, user, form.get("step_up"))
    skicka = str(form.get("skicka", "")) == "1"
    conn = get_db()
    try:
        typ = conn.execute("SELECT a.typ FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id WHERE b.id = ?",
                           (id,)).fetchone()
        if not typ:
            raise HTTPException(404, "Begäran finns inte.")
        # Regel M7 (beslut av användaren 2026-11-12, alternativ B): den som får besluta svarar med ett beslut om avslag
        # (TF), aldrig med ett svar utan beslut.
        if skicka and not med_beslut and typ[0] == "BEGARAN_TF" and user.get("kan_besluta"):
            raise HTTPException(409, "Du får besluta. Svaret blir ett beslut om avslag: klicka Fatta beslut och skicka.")
        try:
            begaran_inga_handlingar(conn, get_store(), id, user, sokta=str(form.get("sokta", "")), beslut=med_beslut,
                                    svar=str(form.get("svar", "")))
        except PermissionError as e:
            raise HTTPException(403, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))
        # Spara och skicka i ett steg (regel M1, beslut av användaren 2026-11-12): den som letade skickar själv.
        # Med beslut (regel M7): beslutet skickas med svarsmallen för avslag, som länkar till beslutet.
        if skicka:
            from . import utlamning
            text = str(form.get("svar", ""))
            if med_beslut:
                rad = dict(conn.execute("SELECT b.*, a.arende_nr FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id "
                                        "WHERE b.id = ?", (id,)).fetchone())
                text = utlamning.svar_utkast(conn, rad, utlamning.senaste_beslut(conn, id), [])["text"]
            try:
                res = utlamning.skicka(conn, get_store(), id, user, text, utlamning.bas_url(str(request.base_url)))
            except ValueError as e:
                raise HTTPException(400, str(e))
            except OSError as e:
                raise HTTPException(502, f"E-posten gick inte att skicka ({e}). Svaret är sparat. Försök igen, "
                                         "eller välj Annat sätt och skicka själv.")
            vad = "Beslutet" if med_beslut else "Svaret"
            klart = (f"Klart. {vad} är sparat i ärendet. Skicka det och registrera sedan leveransen."
                     if res.get("forberett") else
                     f"Klart. {vad} är skickat och begäran är avslutad." if res.get("epost_skickad") else
                     f"Klart. {vad} är sparat i ärendet och begäran är avslutad. Skicka det till personen själv.")
            # Med beslut och utan e-post: länken till beslutet visas under Skicka själv (som efter /skicka).
            mal = (f"/begaran/{id}?klart=sparat#skicka-sjalv" if med_beslut and not res.get("forberett")
                   and not res.get("epost_skickad") else f"/begaran/{id}#nu")
            return Response(content=json.dumps({"ok": True}), headers=kvitto(klart, **{"HX-Redirect": mal}),
                            media_type="application/json")
        # Efter att svaret sparats stannar man på begärans sida (användaren 2026-10-20).
        mal = f"/begaran/{id}"
        svar = ("Klart. Beslutet om avslag är fattat. Skicka det till personen." if med_beslut
                else "Klart. Svaret är sparat i ärendet. Skicka det när du är klar.")
        return Response(content=json.dumps({"ok": True}), headers=kvitto(svar, **{"HX-Redirect": mal}),
                        media_type="application/json")
    finally:
        conn.close()


@app.post("/api/begaran/{id}/till-provning")
async def begaran_till_provning(request: Request, id: int):
    """Listan är klar – skicka begäran till prövning."""
    import json as json_mod
    from .delegation import kan_besluta
    from .guide import nasta
    from .service import stockholm_now
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    conn = get_db()
    try:
        b = conn.execute("SELECT status, sokning_intygad_at FROM begaran WHERE id = ?", (id,)).fetchone()
        if not b:
            raise HTTPException(404, "Begäran finns inte.")
        if b["status"] != "NY":
            raise HTTPException(400, "Begäran är redan prövad.")
        antal = conn.execute("SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = ?", (id,)).fetchone()[0]
        if antal == 0:
            raise HTTPException(400, "Lägg till minst en handling först.")
        
        # Sökintyg (användarens beslut 2026-10-01, justerat av användaren 2026-12-15): kryssrutorna för andra
        # system är valfria — ibland räcker diariet. Intygsrutan ("Jag har sökt i diariet och på de ställen...") krävs.
        nytt_intyg = not b["sokning_intygad_at"]
        if nytt_intyg:
            platser = [p for p in form.getlist("sokt_i") if p in ("E-post", "Lärplattform", "Papper")]
            annat = str(form.get("sokt_annat", "")).strip()[:200]
            if annat:
                platser.append(annat)
            if str(form.get("sokning_intyg", "")).strip() != "1":
                raise HTTPException(400, "Kryssa i att du har sökt i diariet och på de ställen du har angett.",
                                    headers={"X-Fel-Falt": "sokning_intyg"})
            nu_at = stockholm_now().isoformat()
            with conn:
                conn.execute("UPDATE begaran SET sokning_intygad_av = ?, sokning_intygad_at = ?, sokning_platser = ?, "
                             "tillbaka_at = NULL, tillbaka_av = NULL, tillbaka_skal = NULL WHERE id = ?", (user["id"], nu_at, json_mod.dumps(platser, ensure_ascii=False), id))
                logg(conn, "ANVANDARE", "UPDATE", "begaran", id, aktor_id=str(user["id"]),
                     efter=json_mod.dumps({"sokning_intygad_at": nu_at, "sokning_platser": platser}, ensure_ascii=False))

        beslutsfattare = str(form.get("beslutsfattare", "")).strip() or None
        if not beslutsfattare:
            # Samma person gör hela flödet: gå direkt till prövningen. Den som inte får besluta om maskning och
            # avslag kan ändå lämna ut det som är offentligt. Sidan Beslut visar då bara det valet, och "Be … pröva".
            return Response(content=json.dumps({"ok": True}),
                            headers=kvitto("Sökningen är intygad. Pröva begäran här." if nytt_intyg else None,
                                           **{"HX-Redirect": f"/beslut/{id}"}),  # sidan Beslut öppnas

                            media_type="application/json")
        # Annars måste vi tilldela någon som får besluta
        try:
            bf_id = int(beslutsfattare)
        except ValueError:
            raise HTTPException(400, "Välj vem som ska pröva begäran.")
        bf = conn.execute("SELECT roll, far_besluta FROM anvandare WHERE id = ? AND aktiv = 1", (bf_id,)).fetchone()
        if not bf or not kan_besluta(bf["roll"], bf["far_besluta"]):
            raise HTTPException(400, "Den personen får inte besluta om maskning och avslag.")
        # Tilldela och kommentera
        from .service import begaran_kommentera
        try:
            begaran_kommentera(conn, id, user, text="Listan är klar. Pröva begäran och besluta.", tilldela=bf_id)
        except ValueError as e:
            raise HTTPException(400, str(e))
        namn = (conn.execute("SELECT namn FROM anvandare WHERE id = ?", (bf_id,)).fetchone() or {"namn": "Kollegan"})["namn"]
        return Response(content=json.dumps({"ok": True}),
                        headers=kvitto(f"Klart. {namn} prövar begäran och har fått den i sin lista.",
                                       **{"HX-Redirect": nasta(conn, user, "till-provning", utom=f"/begaran/{id}")}),
                        media_type="application/json")
    finally:
        conn.close()


@app.post("/api/begaran/{id}/kommentar")
async def begaran_kommentera_endpoint(request: Request, id: int):
    """Kommentera en begäran och/eller tilldela den till en kollega."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    text = form.get("text")
    tilldela = str(form.get("tilldela") or "").strip() or None
    if tilldela is not None:
        if not tilldela.isdecimal():
            raise HTTPException(400, "Välj en kollega som arbetar med begäran.")
        tilldela = int(tilldela)

    conn = get_db()
    try:
        try:
            cid = begaran_kommentera(conn, id, user, text=text, tilldela=tilldela)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except LookupError:
            raise HTTPException(404, "Begäran finns inte.")
        # Samma åtgärd kommenterar, tilldelar ("Jag tar den") eller både och. Kvittot säger vad som hände
        # (fel hittat 2026-09-27: "Jag tar den" visade "Kommentaren är sparad").
        har_text = bool(str(text or "").strip())
        vem = None
        if tilldela is not None:
            vem = "Du" if tilldela == user["id"] else (conn.execute(
                "SELECT namn FROM anvandare WHERE id = ?", (tilldela,)).fetchone() or {"namn": "Kollegan"})["namn"]
        if vem and har_text:
            svar = f"Klart. Kommentaren är sparad, och {vem.lower() if vem == 'Du' else vem} är ansvarig för begäran nu."
        elif vem:
            svar = ("Klart. Du är ansvarig för begäran nu." if vem == "Du"
                    else f"Klart. {vem} är ansvarig för begäran nu och har fått den i sin lista.")
        else:
            svar = "Klart. Kommentaren är sparad."
        return Response(content=json.dumps({"id": cid}),
                        headers=kvitto(svar, **{"HX-Refresh": "true"}), media_type="application/json")
    finally:
        conn.close()


@app.post("/api/begaran/{id}/diarieutdrag")
async def begaran_diarieutdrag_endpoint(request: Request, id: int):
    """Lägg till ett diarieutdrag till begäran. visa_parter: visa avsändare och mottagare i elevärenden. Det är en
    sekretessprövning, så bara den som får besluta väljer det (L1)."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    fran = form.get("fran")
    till = form.get("till")
    visa_parter = bool(form.get("visa_parter"))
    if visa_parter and not user.get("kan_besluta"):
        raise HTTPException(403, "Bara den som får besluta kan visa avsändare och mottagare i elevärenden.")

    conn = get_db()
    try:
        # Valet sparas (användaren 2026-11-15). Bara formuläret för den som får besluta har valet (visa_parter_valt);
        # annars gäller det sparade valet, så att en uppdatering inte döljer parterna igen av sig själv.
        if not (user.get("kan_besluta") and (form.get("visa_parter_valt") or visa_parter)):
            sparat = conn.execute("SELECT utdrag_visa_parter FROM begaran WHERE id = ?", (id,)).fetchone()
            visa_parter = bool(sparat and sparat[0])
        from .service import diarieutdrag_for_begaran
        handling_id, oklar = diarieutdrag_for_begaran(conn, id, fran, till, user, visa_parter=visa_parter)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except BegaranLast as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()

    resp = {"ok": True, "handling_id": handling_id, "oklar": oklar}
    ai_hdr = {}
    if oklar:
        c2 = get_db()
        try:
            from .ai_narvaro import jobb_begaran_utdrag, jobb_header
            ai_hdr = jobb_header(jobb_begaran_utdrag(c2, id, user["roll"]))
        finally:
            c2.close()
    if request.headers.get("HX-Request"):
        return Response(content=json.dumps(resp), headers={"HX-Refresh": "true", **ai_hdr},
                        media_type="application/json")
    return JSONResponse(resp, headers=ai_hdr or None)


@app.post("/api/notiser/lasta")
async def notiser_lasta_endpoint(request: Request):
    """Markera alla egna notiser som lästa."""
    user = get_user(request)
    conn = get_db()
    try:
        notiser_lasta(conn, user)
        return Response(content=json.dumps({"ok": True}),
                        headers={"HX-Refresh": "true"}, media_type="application/json")
    finally:
        conn.close()


# Delegation, styrdokument och kalendarium: flyttat till delegation_rutter.py (2026-11-22).


@app.post("/api/installningar/fyra-ogon")
async def fyra_ogon_endpoint(request: Request):
    """ADMIN ställer in fyra ögon (krävs för att besluta om egen maskning)."""
    user = require_role(request, "ADMIN")
    form = await request.form()
    pa = form.get("pa") == "1"
    varde = "1" if pa else "0"

    conn = get_db()
    try:
        with conn:
            fore = conn.execute("SELECT varde FROM installning WHERE nyckel = 'fyra_ogon'").fetchone()
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('fyra_ogon', ?)", (varde,))
            logg(conn, "ANVANDARE", "UPDATE", "installning", "fyra_ogon",
                 fore=fore["varde"] if fore else None, efter=varde, aktor_id=str(user["id"]))
        from datetime import datetime
        from fastapi.responses import HTMLResponse
        tid = datetime.now().strftime("%H.%M")
        return HTMLResponse(f"Sparat kl. {tid}.", status_code=200)
    finally:
        conn.close()




@app.post("/api/taggar/{id}/godkann")
async def taggar_godkann(id: int, request: Request):
    """Godkänn en tagg (ADMIN)."""
    user = require_role(request, "ADMIN")
    
    conn = get_db()
    try:
        from .service import tagg_godkann
        try:
            # Taggen sätts också på handlingarna som AI-stödet föreslog den för (användaren 2026-10-22).
            satta = tagg_godkann(conn, id, user)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))
        return {"ok": True, "handlingar": satta}
    finally:
        conn.close()


@app.post("/api/taggar/{id}/avsla")
async def taggar_avsla(id: int, request: Request):
    """Avslå ett taggförslag (ADMIN). Bara ej godkända taggar kan tas bort."""
    user = require_role(request, "ADMIN")
    conn = get_db()
    try:
        row = conn.execute("SELECT namn, godkand FROM tagg WHERE id = ?", (id,)).fetchone()
        if not row:
            raise HTTPException(404, "Taggen finns inte.")
        if row["godkand"]:
            raise HTTPException(409, "Taggen är redan godkänd.")
        with conn:
            conn.execute("DELETE FROM handling_tagg WHERE tagg_id = ?", (id,))
            conn.execute("DELETE FROM tagg_kalla WHERE tagg_id = ?", (id,))
            conn.execute("DELETE FROM tagg WHERE id = ?", (id,))
            logg(conn, "ANVANDARE", "DELETE", "tagg", id, fore=json.dumps({"namn": row["namn"]}),
                 kanal="taggar_avsla", aktor_id=str(user["id"]))
        return {"avslagen": True}
    finally:
        conn.close()


@app.post("/api/taggar")
async def taggar_skapa(request: Request):
    """Lägg till eller återaktivera en godkänd tagg i tagglistan (ADMIN, TG3)."""
    user = require_role(request, "ADMIN")
    ar_json = request.headers.get("content-type", "").startswith("application/json")
    if ar_json:
        body = await request.json()
    else:
        form = await request.form()
        body = {k: form.get(k) for k in form.keys()}
    namn = str(body.get("namn") or "").strip()
    facett = str(body.get("facett") or "amne").strip() or "amne"
    beskrivning = str(body.get("beskrivning") or "").strip()
    hid_raw = str(body.get("handling_id") or "").strip()
    handling_id = int(hid_raw) if hid_raw.isdecimal() else None

    conn = get_db()
    try:
        from .service import tagg_skapa
        try:
            res = tagg_skapa(conn, namn, facett, beskrivning, user, handling_id=handling_id)
        except ValueError as e:
            falt = "facett" if "facett" in str(e).lower() or "grupp" in str(e).lower() else "namn"
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": falt})
        return res
    finally:
        conn.close()


@app.post("/api/taggar/{id}/ta-bort")
async def taggar_ta_bort(id: int, request: Request):
    """Dölj eller ta bort en godkänd tagg ur tagglistan (ADMIN, TG3)."""
    user = require_role(request, "ADMIN")
    ar_json = request.headers.get("content-type", "").startswith("application/json")
    if ar_json:
        body = await request.json()
    else:
        form = await request.form()
        body = {k: form.get(k) for k in form.keys()}
    rensa = str(body.get("rensa_handlingar") or "").strip().lower() in ("1", "true", "ja", "on")

    conn = get_db()
    try:
        from .service import tagg_ta_bort
        try:
            res = tagg_ta_bort(conn, id, user, rensa_handlingar=rensa)
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise HTTPException(409, str(e))
        return res
    finally:
        conn.close()


@app.get("/api/taggar")
async def taggar_list(request: Request):
    """Lista taggar (ADMIN: alla, andra: godkända aktiva)."""
    user = get_user(request)
    conn = get_db()
    try:
        if user["roll"] == "ADMIN":
            rows = conn.execute("SELECT * FROM tagg ORDER BY facett, namn").fetchall()
        else:
            rows = conn.execute("SELECT * FROM tagg WHERE godkand = 1 AND aktiv = 1 ORDER BY facett, namn").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.post("/api/maskning")
async def maskning_lagg_till(request: Request):
    """Beslutsfattaren lägger till egna maskningsrutor: en text (alla träffar som hela ord, MN1) eller en ritad ruta i PDF-punkter."""
    import pymupdf as fitz
    from .katalog import LAGRUM
    from .redact import hitta
    # Alla som arbetar med begäran får förbereda maskningen. Bara den med delegation beslutar om den.
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    form = await request.form()
    fil_id = str(form.get("fil_id", ""))
    if not fil_id.isdecimal():
        raise HTTPException(400, "Ogiltig fil.")
    fil_id = int(fil_id)
    lagrum = str(form.get("lagrum", "")).strip()
    if not lagrum:
        raise HTTPException(400, "Välj ett lagrum för maskningen.")
    if lagrum not in LAGRUM:
        raise HTTPException(400, f"Okänt lagrum: {lagrum}")
    text = str(form.get("text", "")).strip()
    conn = get_db()
    try:
        fil = conn.execute("SELECT sha256 FROM fil WHERE id = ?", (fil_id,)).fetchone()
        if not fil:
            raise HTTPException(404, "Filen finns inte.")
        # publik: allmänhetens version, som registratorn ändrar innan hen godkänner kopian
        # (docs/plan/2026-12-23_oppet_diarium_maskning.md, ÖD4). Annars maskas bara en handling i en öppen begäran.
        publik = form.get("publik") == "1"
        if publik:
            from .bladdra import publika_filer
            hid = conn.execute("SELECT handling_id FROM fil WHERE id = ?", (fil_id,)).fetchone()[0]
            if fil_id not in {f["id"] for f in publika_filer(conn, hid, att_maska=True) if f["roll"] != "MASKERAD"}:
                raise HTTPException(409, "Filen är inte med i allmänhetens version av handlingen.")
        elif not conn.execute("""SELECT 1 FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id
                JOIN begaran b ON b.id = bh.begaran_id WHERE f.id = ? AND b.status = 'NY'""", (fil_id,)).fetchone():
            raise HTTPException(409, "Du kan bara maska handlingar som är med i en öppen begäran.")
        try:
            doc = fitz.open(stream=get_store().read(fil["sha256"]), filetype="pdf")
        except Exception:
            raise HTTPException(400, "Det går bara att maska PDF-filer.")
        try:
            rutor = []
            if text:
                for s in range(len(doc)):
                    rutor += [(s, r.x0, r.y0, r.x1, r.y1) for rcs, _ in hitta(doc[s], text) for r in rcs]
                if not rutor:
                    raise HTTPException(400, f"Texten ”{text}” finns inte som hela ord i handlingen. Rita en ruta för en "
                                             "del av ett ord eller en skannad sida.", headers={"X-Fel-Falt": "text"})
            else:
                try:
                    s = int(form.get("sida", ""))
                    x0, y0, x1, y1 = (float(form.get(k, "")) for k in ("x0", "y0", "x1", "y1"))
                except (ValueError, TypeError):
                    raise HTTPException(400, "Skriv en text som ska maskas, eller rita en ruta på sidan.",
                                        headers={"X-Fel-Falt": "text"})
                if not 0 <= s < len(doc):
                    raise HTTPException(400, "Sidan finns inte i handlingen.")
                sid = doc[s].rect
                if x1 - x0 < 1 or y1 - y0 < 1:
                    raise HTTPException(400, "Rutan är för liten. Rita en större ruta.")
                if x0 < 0 or y0 < 0 or x1 > sid.width + 1 or y1 > sid.height + 1:
                    raise HTTPException(400, "Rutan är utanför sidan.")
                # Rutan är ritad på sidan som den visas. Texten och maskningen räknar på sidan före vridning.
                rutor = [(s, *(fitz.Rect(x0, y0, x1, y1) * doc[s].derotation_matrix))]
        finally:
            doc.close()
        with conn:
            for s, x0, y0, x1, y1 in rutor:
                conn.execute("INSERT INTO maskning (fil_id, sida, x0, y0, x1, y1, lagrum, kalla, status, skapad_av, publik) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?, 'ANVANDARE', 'FORSLAG', ?, ?)",
                         (fil_id, s, x0, y0, x1, y1, lagrum, str(user["id"]), int(publik)))
            logg(conn, "ANVANDARE", "CREATE", "maskning", fil_id, kanal="WEBB", aktor_id=str(user["id"]),
                 efter=json.dumps({"antal": len(rutor), "lagrum": lagrum, "text": bool(text),
                                   **({"publik": True} if publik else {})}))
            if not publik:
                from .service import begaran_tidsmal_uppdatera_for_fil
                begaran_tidsmal_uppdatera_for_fil(conn, fil_id, ("ANVANDARE", str(user["id"])))
    finally:
        conn.close()
    return JSONResponse({"antal": len(rutor)}, headers={"HX-Refresh": "true"})


@app.post("/api/maskning/{id}/ta-bort")
async def maskning_ta_bort(request: Request, id: int):
    """Ta bort ett maskningsförslag innan beslutet. Raden finns kvar med status BORTTAGEN."""
    # Alla som arbetar med begäran får förbereda maskningen. Bara den med delegation beslutar om den.
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    conn = get_db()
    try:
        m = conn.execute("SELECT status, lagrum, fil_id FROM maskning WHERE id = ?", (id,)).fetchone()
        if not m:
            raise HTTPException(404, "Maskningen finns inte.")
        if m["status"] != "FORSLAG":
            raise HTTPException(409, "Rutan ingår redan i ett beslut eller är borttagen.")
        with conn:
            conn.execute("UPDATE maskning SET status = 'BORTTAGEN' WHERE id = ?", (id,))
            logg(conn, "ANVANDARE", "UPDATE", "maskning", id, kanal="WEBB", aktor_id=str(user["id"]),
                 fore=json.dumps({"status": m["status"], "lagrum": m["lagrum"]}), efter=json.dumps({"status": "BORTTAGEN"}))
            from .service import begaran_tidsmal_uppdatera_for_fil
            begaran_tidsmal_uppdatera_for_fil(conn, m["fil_id"], ("ANVANDARE", str(user["id"])))
    finally:
        conn.close()
    return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})


@app.post("/api/maskning/{id}/lagrum")
async def maskning_byt_lagrum(request: Request, id: int):
    """Byt lagrum på ett maskningsförslag innan beslutet, till exempel när AI-stödet valde fel paragraf för en ruta."""
    from .katalog import LAGRUM
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    lagrum = str((await request.form()).get("lagrum", "")).strip()
    if lagrum not in LAGRUM:
        raise HTTPException(400, "Välj ett lagrum i listan.", headers={"X-Fel-Falt": "lagrum"})
    conn = get_db()
    try:
        m = conn.execute("SELECT status, lagrum FROM maskning WHERE id = ?", (id,)).fetchone()
        if not m:
            raise HTTPException(404, "Maskningen finns inte.")
        if m["status"] != "FORSLAG":
            raise HTTPException(409, "Rutan ingår redan i ett beslut eller är borttagen.")
        with conn:
            conn.execute("UPDATE maskning SET lagrum = ? WHERE id = ?", (lagrum, id))
            logg(conn, "ANVANDARE", "UPDATE", "maskning", id, kanal="WEBB", aktor_id=str(user["id"]),
                 fore=json.dumps({"lagrum": m["lagrum"]}, ensure_ascii=False),
                 efter=json.dumps({"lagrum": lagrum}, ensure_ascii=False))
    finally:
        conn.close()
    return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})


@app.post("/api/maskningar/{id}/godkann")
async def maskning_godkann(request: Request, id: int):
    """Godkänn maskning. Kräver delegation och step-up."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    if not user.get("kan_besluta"):
        raise HTTPException(403, "Bara den som har delegation får besluta om maskning.")
    check_step_up(request, user)

    conn = get_db()
    try:
        from .katalog import LAGRUM
        m = conn.execute("SELECT lagrum, fil_id FROM maskning WHERE id = ?", (id,)).fetchone()
        if not m:
            raise HTTPException(404, "Maskningen finns inte.")
        if not m["lagrum"] or m["lagrum"] not in LAGRUM:
            raise HTTPException(400, f"ogiltigt lagrum: {m['lagrum']}")

        with conn:
            conn.execute("UPDATE maskning SET status = 'GODKAND' WHERE id = ?", (id,))
            logg(conn, "ANVANDARE", "UPDATE", "maskning", id,
                 efter=json.dumps({"status": "GODKAND"}),
                 aktor_id=str(user["id"]))
        return {"godkand": True}
    finally:
        conn.close()


from fastapi.exception_handlers import http_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException


@app.exception_handler(StarletteHTTPException)
async def fel_som_sida(request: Request, exc: StarletteHTTPException):
    """Webbsidor visar fel som en sida. API-anrop och htmx får JSON som förut.
    Utloggade GET-besök på vanliga sidor (t.ex. /huvudman/1, /klagomal/16, /tjanst/1 ur mejl)
    skickas till /inlogg med efter_inlogg-kaka i stället för en återvändsgränd med 401."""
    accept = request.headers.get("accept", "")
    ar_api = request.url.path.startswith("/api/") or bool(request.headers.get("hx-request"))
    vill_ha_json = "application/json" in accept and "text/html" not in accept
    if exc.status_code == 401 and request.method == "GET" and not ar_api and not vill_ha_json:
        from .ui import till_inloggningen_svar
        return till_inloggningen_svar(request)
    if exc.status_code < 400 or ar_api or "text/html" not in accept:
        return await http_exception_handler(request, exc)
    from .ui import render_template
    # Ett 403 säger varför, med serverns egen text när den finns (användaren 2026-10-23).
    egen = exc.detail if exc.status_code == 403 and isinstance(exc.detail, str) and exc.detail and exc.detail != "Forbidden" else None
    # Inte "fråga registratorn" till registratorn, och inte två gånger (X24, junioren 2026-11-13).
    roll = None
    if exc.status_code == 403:
        try:
            roll = get_user(request).get("roll")
        except Exception:
            roll = None
    fraga_vem = ("" if egen and "Fråga " in egen else
                 " Behöver du den? Fråga systemadministratören." if roll == "ADMIN" else
                 " Behöver du den? Fråga registratorn eller systemadministratören.")
    rubrik, text = {
        401: ("Du är inte inloggad", "Logga in för att se sidan."),
        403: ("Den här sidan är inte för din roll", (egen or "Din roll får inte se den här sidan.") + fraga_vem),
        404: ("Sidan finns inte.", "Kontrollera adressen, eller gå till startsidan."),
    }.get(exc.status_code, ("Något gick fel", "Försök igen. Kontakta registratorn om felet finns kvar."))
    return Response(render_template("fel.html", {"rubrik": rubrik, "text": text}), status_code=exc.status_code,
                    media_type="text/html")


def _fel_svar(request, status, rubrik, text):
    # Svar på oväntade fel skickas utanför SakerhetsHuvuden, så rubrikerna sätts här också.
    huvud = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin",
             "X-XSS-Protection": "0"}
    if request.url.path.startswith("/api/") or request.headers.get("hx-request") or \
            "text/html" not in request.headers.get("accept", ""):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": text}, status_code=status, headers=huvud)
    from .ui import render_template
    return Response(render_template("fel.html", {"rubrik": rubrik, "text": text}), status_code=status,
                    media_type="text/html", headers={**huvud, "Content-Security-Policy": CSP, "Cache-Control": "no-store"})


from fastapi.exceptions import RequestValidationError  # noqa: E402


@app.exception_handler(RequestValidationError)
async def ogiltig_fraga(request: Request, exc: RequestValidationError):
    """Fel typ i adressen eller formuläret (till exempel /handlingar/abc)."""
    falt = ", ".join(str(e.get("loc", ["?"])[-1]) for e in exc.errors())
    return _fel_svar(request, 422, "Felaktig adress eller uppgift",
                     f"Uppgiften har fel form ({falt}). Kontrollera adressen eller formuläret.")


from .agent import AiUpptagen  # noqa: E402


@app.exception_handler(AiUpptagen)
async def ai_upptagen(request: Request, exc: AiUpptagen):
    """Kön till AI-stödet från sidor utan inloggning är full (pass 03, punkt 30)."""
    return _fel_svar(request, 429, "AI-stödet är upptaget", str(exc))


@app.exception_handler(Exception)
async def ovantat_fel(request: Request, exc: Exception):
    """Oväntat fel: visa ett begripligt svar. Detaljerna skrivs bara i serverns logg, aldrig till användaren."""
    import logging
    logging.getLogger("diarium").exception("Oväntat fel vid %s %s", request.method, request.url.path)
    return _fel_svar(request, 500, "Något gick fel",
                     "Något gick fel på servern. Försök igen. Kontakta registratorn om felet finns kvar.")


# Mount UI routes


from .ui import _request_var

OPPNA_SIDOR = ("/lamna-in", "/anmal", "/klagomal/lamna", "/samtal/", "/komplettera/", "/oppet")


def _oppen_sida(path):
    """Sidor som går att nå utan inloggning. Deras frågor till AI-stödet delar en liten kö (agent.oppen_plats)."""
    return path.startswith(OPPNA_SIDOR)


class RequestCtxMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            from . import agent
            token = _request_var.set(scope)
            oppen = agent.OPPEN.set(_oppen_sida(scope.get("path", "")))
            try:
                await self.app(scope, receive, send)
            finally:
                agent.OPPEN.reset(oppen)
                _request_var.reset(token)
        else:
            await self.app(scope, receive, send)

app.add_middleware(RequestCtxMiddleware)

from .klagomal_rutter import registrera_rutter as _klagomal_rutter  # noqa: E402  klagomålens API och /klagomal/lamna (före /klagomal/{arende_id})
_klagomal_rutter(app)
from .foremal import registrera_rutter as _foremal_rutter  # noqa: E402  omhändertagande av föremål (5 kap. 22–24 §§ skollagen)
_foremal_rutter(app)
from .anteckning_portal import registrera_rutter as _anteckning_portal_rutter  # noqa: E402  tjänsteanteckning bakom Porten (TA1–TA6)
_anteckning_portal_rutter(app)
from . import eht as _eht  # noqa: E402  EHT version 2: formulär, Elevkort, skolregistret (användaren 2026-10-21)
_eht.register(app)  # före ui-vägarna, som har en väg som fångar allt annat
from .styrdokument_rutter import registrera_rutter as _styrdokument_rutter  # noqa: E402  den öppna sidan och kopiorna
_styrdokument_rutter(app)
from .styrdok_arbete_rutter import registrera_rutter as _styrdok_arbete_rutter, registrera_protokoll  # noqa: E402
_styrdok_arbete_rutter(app)  # styrelsens rum
registrera_protokoll(app)
from .styrdok_arbete_rutter import registrera_arsrapport  # noqa: E402
registrera_arsrapport(app)
from .inlamning_rutter import registrera_rutter as _inlamning_rutter  # noqa: E402  Lämna in (docs/plan/2026-11-19_lamna_in.md)
_inlamning_rutter(app)
from .tjanst_rutter import registrera_rutter as _tjanst_rutter  # noqa: E402  uppgifter för arbetet (TJ1–TJ12)
_tjanst_rutter(app)
from .sakerhetskopia_rutter import registrera_rutter as _sakerhetskopia_rutter  # noqa: E402  säkerhetskopians API
_sakerhetskopia_rutter(app)
from .delegation_rutter import registrera_rutter as _delegation_rutter  # noqa: E402  delegation, styrdokument och kalendarium
_delegation_rutter(app)
from .gallring import registrera_rutter as _gallring_rutter  # noqa: E402  gallringen (användaren 2026-11-04)
_gallring_rutter(app)
from .diariemapp import registrera_rutter as _diariemapp_rutter  # noqa: E402  diariemappen på filservern (03-spec)
_diariemapp_rutter(app)
from .ui import register_ui_routes
register_ui_routes(app)
from .ai_narvaro import registrera_rutter as _ai_narvaro_rutter  # samlad AI-närvaro i Fråga AI (2026-12-02)
_ai_narvaro_rutter(app)
from .overklagande_rutter import registrera_rutter as _overklagande_rutter  # överklagande och korshänvisningar
_overklagande_rutter(app)

# Startup role check
try:
    conn = get_db()
    check_roles(conn)
    conn.close()
except Exception as e:
    print(f"Startup check error: {e}")

# ---------- Hjälp med den här sidan (fasta texter, ingen AI) ----------


@app.get("/api/sidhjalp")
async def sidhjalp(request: Request):
    """Vad sidan är till för och vilket steg personen är i. Fast text, ingen AI. EHT får sidhjälpen för EHT-sidorna."""
    from . import guide
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "REVISOR", "EHT")
    sida = request.query_params.get("sida", "/")
    if user["roll"] == "EHT" and not re.match(r"/eht(/|$|\?)", sida):
        raise HTTPException(404, "Ingen hjälp för den sidan.")  # EHT får bara EHT-sidornas text
    conn = get_db()
    try:
        return {"sida": guide.sidtext(conn, user, sida)}
    finally:
        conn.close()


@app.get("/halsa")
async def halsa():
    """Hälsokontroll för kommunens övervakning (analysen 2026-11-02, 5.1). Utan inloggning, och därför bara ok eller
    fel per del: inga tal, namn eller felmeddelanden. Svaret är 503 när databasen inte svarar, för då fungerar
    ingenting. Jobben: det senaste jobbet misslyckades eller schemat för kopian går inte. AI-stödet: den lokala
    modellen svarar på /health inom två sekunder."""
    delar = {"tjansten": "ok", "databasen": "fel", "jobben": "fel", "ai": "fel", "ai_agent": "fel"}
    try:
        conn = get_db()
        try:
            conn.execute("SELECT 1 FROM handling LIMIT 1").fetchall()
            delar["databasen"] = "ok"
            from . import backup
            senaste = conn.execute("SELECT status FROM jobb ORDER BY id DESC LIMIT 1").fetchone()
            if backup.schema_kor(conn) is not False and not (senaste and senaste[0] == "FEL"):
                delar["jobben"] = "ok"
            # AI-stödet hör av sig var femte sekund. Tyst i tio minuter: inga förslag kommer in (2026-11-09).
            from .guide import ai_puls_minuter
            puls = ai_puls_minuter(conn)
            if puls is not None and puls <= 10:
                delar["ai_agent"] = "ok"
            # Diariemappen (03-spec §9): samma ord som vakten får, utelämnad när den är av. Bara fel räknas som fel.
            from .diariemapp import halsa_del
            dm = halsa_del(conn)
            if dm:
                delar["diariemapp"] = dm
        finally:
            conn.close()
    except Exception as e:  # noqa: BLE001 – bara ok eller fel ut
        import sys
        print(f"halsa: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        from .agent import get_llm_url, llm_huvud
        async with httpx.AsyncClient(timeout=2) as client:
            if (await client.get(f"{get_llm_url()}/health", headers=llm_huvud())).status_code == 200:
                delar["ai"] = "ok"
    except httpx.HTTPError:
        pass
    status = "ok" if all(v != "fel" for v in delar.values()) else "fel"
    return JSONResponse({"status": status, "delar": delar}, status_code=200 if delar["databasen"] == "ok" else 503,
                        headers={"Cache-Control": "no-store"})


@app.get("/api/chat/steg")
async def chat_steg(request: Request):
    """Vad AI-stödet gör just nu med personens fråga (sidan frågar medan den väntar). Tom text när inget pågår.
    Med ?svar=1 returneras även pågående eller färdigt svar så att chatten kan återupptas efter sidbyte."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "REVISOR", "EHT")
    from . import chatt as _chatt
    sid = str(request.query_params.get("id", ""))
    if request.query_params.get("svar") == "1":
        return JSONResponse(_chatt.pagaende_las(sid, user), headers={"Cache-Control": "no-store"})
    return JSONResponse({"text": _chatt.steg_las(sid, user["id"])},
                        headers={"Cache-Control": "no-store"})


@app.post("/api/chat")
async def chat_post(request: Request):
    """Hjälpchatt 'Fråga AI-handläggaren'. EHT får chatten för elevärenden (eht_chatt)."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE", "REVISOR", "EHT")

    # Validera fråga
    form = dict(await request.form())
    fraga = form.get("fraga", "").strip()
    if not fraga or len(fraga) > 2000:
        raise HTTPException(400, "Skriv en fråga (max 2000 tecken).")

    # Historik
    historik = []
    if form.get("historik"):
        try:
            historik = json.loads(form["historik"])
        except Exception:
            historik = []

    # Sidan frågar /api/chat/steg?id=<steg> medan den väntar (och ?svar=1 efter sidbyte).
    steg = str(form.get("steg", ""))
    steg = steg if re.fullmatch(r"[A-Za-z0-9-]{8,64}", steg) else None

    from . import chatt as _chatt
    if "text/event-stream" in request.headers.get("accept", "") and _chatt.strom_pa():
        return _chatt_strom(user, fraga, historik, form.get("sida"), steg=steg)
    conn = get_db()
    if steg:
        _chatt.pagaende_starta(steg, user)
    steg_token = _chatt.STEG_ID.set((steg, user["id"]) if steg else None)
    try:
        try:
            svar_text, verktygsanrop, effekt = await _chatt.svara(conn, user, fraga, historik, sida=form.get("sida"))
        except httpx.TimeoutException:
            if steg:
                _chatt.pagaende_fel(steg, TIMEOUT_TEXT)
            raise HTTPException(504, TIMEOUT_TEXT)
        except httpx.HTTPError:
            if steg:
                _chatt.pagaende_fel(steg, NERE_TEXT)
            raise HTTPException(503, NERE_TEXT)
        finally:
            _chatt.STEG_ID.reset(steg_token)
            if steg:
                _chatt.steg_klar(steg)

        _chatt_logg(conn, user, verktygsanrop, effekt)
        html = _chatt_html(svar_text, effekt)
        if steg:
            _chatt.pagaende_klar(steg, html)
        return Response(html, media_type="text/html")
    finally:
        conn.close()


def _chatt_logg(conn, user, verktygsanrop, effekt):
    """Loggen: bara hur frågan gick (inte frågan eller svaret)."""
    logg(conn, "ANVANDARE", "CHATT", aktor_id=str(user["id"]),
         efter=json.dumps({"verktygsanrop": verktygsanrop, "visade_lista": bool(effekt["visa"]),
                           "andrade": effekt["ladda_om"], "fragor": len(effekt["bekrafta"])}))
    conn.commit()


def _chatt_html(svar_text, effekt):
    """Svaret som HTML, som servern har gjort säkert. Också efter en ström: sidan byter då den strömmade texten mot
    den här."""
    # Rendera svar. Chatten visar sidor och listor på sidan, inte i chatten (data-visa läses av app.js).
    # Frågor med Ja och Nej: inget görs förrän personen klickar Ja. Då skickas formuläret till den vanliga
    # funktionen, med personens egna rättigheter.
    from html import escape
    from .ui import render_markdown
    html = render_markdown(svar_text, bara_interna_lankar=True)
    for b in effekt["bekrafta"]:
        falt = "".join(
            f'<input type="hidden" name="{escape(k)}" value="{escape(str(item))}">'
            for k, v in b["falt"].items()
            for item in (v if isinstance(v, list) else [v])
        )
        html += (f'<form class="chatt-bekrafta" method="post" action="{escape(b["action"])}">{falt}'
                 '<input type="hidden" name="via" value="chatten">'
                 f'<p>{escape(b["fraga"])}</p><button type="submit">Ja</button> '
                 '<button type="button" class="sekundar chatt-nej">Nej</button></form>')
    # Personalingången (G54): ett förslag till text i ett fält. Webbläsaren skriver texten i fältet först när personen
    # svarar Ja, och skickar inget.
    for f in effekt.get("fyll", []):
        etikett = (f["etikett"] or f["namn"]).rstrip(" ?.!:")
        html += (f'<form class="chatt-fyll" data-falt="{escape(f["namn"])}"><p>Ska jag skriva det här i fältet '
                 f'{escape(etikett)}?</p><blockquote class="chatt-fyll-text">{escape(f["text"])}</blockquote>'
                 '<button type="submit">Ja</button> <button type="button" class="sekundar chatt-nej">Nej</button></form>')
    visa = ""
    if effekt["visa"]:
        # Sidan öppnas direkt (app.js läser data-visa). En länk till samma sida behövs inte i chatten.
        text = "Träfflistan visas nu i fönstret." if effekt["visa"].startswith("/sok?") else "Sidan visas nu i fönstret."
        html += f'<p class="chatt-lista"><small>{text}</small></p>'
        visa = f' data-visa="{escape(effekt["visa"])}"'
    elif effekt["ladda_om"]:
        visa = ' data-ladda-om="1"'
    return f'<div class="chatt-svar-inre"{visa}><p class="ai-markering">AI-svar – kontrollera källan</p>' + html + '</div>'


TIMEOUT_TEXT = "AI-stödet tog för lång tid på sig. Försök med en kortare fråga, eller läs i hjälpen."
NERE_TEXT = "AI-stödet svarar inte just nu. Försök igen senare eller läs i hjälpen."


def _chatt_strom(user, fraga, historik, sida, steg=None, svar_html=None):
    """Svaret i bitar medan modellen skriver (text/event-stream). Bara svarstexten strömmas, aldrig tankarna
    (chatt._anropa_llm_strom). Händelser: steg (vad AI-stödet gör), text (en bit av svaret), nollstall (börja om),
    klar (svaret som säker HTML, som byter ut texten) och fel (status och text). En kommentar var 15:e sekund håller
    förbindelsen öppen. När ett steg-id finns får frågan gå klart i minnet även om användaren klickar vidare till en
    annan sida, så svaret dyker upp i chatten där (beslut 2026-11-25). svar_html(conn): en annan chatt med samma ström
    (Personalingången, G54)."""
    import asyncio
    from . import chatt as _chatt
    ko = asyncio.Queue()
    if steg:
        _chatt.pagaende_starta(steg, user)

    def skicka(typ, data):
        if steg:
            if typ == "steg":
                _chatt.pagaende_steg(steg, data)
            elif typ == "text":
                _chatt.pagaende_text(steg, data)
            elif typ == "nollstall":
                _chatt.pagaende_nollstall(steg)
            elif typ == "klar" and isinstance(data, dict):
                _chatt.pagaende_klar(steg, data.get("html"))
            elif typ == "fel" and isinstance(data, dict):
                _chatt.pagaende_fel(steg, data.get("detail"))
        ko.put_nowait((typ, data))

    async def kor():
        _chatt.STROM.set(skicka)
        conn = get_db()
        try:
            if svar_html:
                html = await svar_html(conn)
            else:
                svar_text, verktygsanrop, effekt = await _chatt.svara(conn, user, fraga, historik, sida=sida)
                _chatt_logg(conn, user, verktygsanrop, effekt)
                html = _chatt_html(svar_text, effekt)
            skicka("klar", {"html": html})
        except httpx.TimeoutException:
            skicka("fel", {"status": 504, "detail": TIMEOUT_TEXT})
        except httpx.HTTPError:
            skicka("fel", {"status": 503, "detail": NERE_TEXT})
        except Exception as e:
            from .agent import AiUpptagen
            if isinstance(e, AiUpptagen):
                skicka("fel", {"status": 503, "detail": str(e) or "AI-stödet är upptaget just nu. Försök igen om en stund."})
            else:
                logging.getLogger(__name__).exception("chatten")
                skicka("fel", {"status": 500, "detail": "Något gick fel. Försök igen."})
        finally:
            conn.close()
            skicka(None, None)

    async def handelser():
        uppgift = asyncio.create_task(kor())  # egen kopia av sammanhanget: STROM gäller bara den här frågan
        try:
            while True:
                try:
                    typ, data = await asyncio.wait_for(ko.get(), 15)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                if typ is None:
                    return
                yield f"event: {typ}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        finally:
            if not steg and not uppgift.done():
                uppgift.cancel()

    return StreamingResponse(handelser(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

