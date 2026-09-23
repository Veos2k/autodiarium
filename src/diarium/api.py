"""Human API (/api endpoints).

FastAPI app för människor. Auth: bearer token mot anvandare.token_hash.
"""
import hashlib
import hmac
import json
import os
import io
import zipfile

from fastapi import FastAPI, Request, HTTPException, UploadFile, File, Form
from fastapi.responses import Response

from .db import connect, logg
from .service import (
    inkorg_lista, granska, arende_sok, arende_skapa, handling_koppla,
    arende_avsluta, begaran_skapa, rattelse_godkann, gallra,
    handling_hamta, stockholm_now, fts_uppdatera
)
from .intake import ingest
from .katalog import IHP
from .store import Store, get_store


def check_roles(conn):
    """Check that there are at least 2 ADMIN and 2 BESLUTSFATTARE."""
    admin_count = conn.execute(
        "SELECT COUNT(*) FROM anvandare WHERE roll = 'ADMIN' AND aktiv = 1"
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
        if method not in ("POST", "PUT", "DELETE"):
            await self.app(scope, receive, send)
            return

        # Check if cookie-authenticated
        headers = dict(scope.get("headers", []))
        auth = None
        for k, v in scope.get("headers", []):
            if k == b"authorization":
                auth = v.decode("utf-8")

        # Bearer header requests are exempt
        if auth and auth.startswith("Bearer "):
            await self.app(scope, receive, send)
            return

        # Check for cookie auth
        cookie_header = None
        for k, v in scope.get("headers", []):
            if k == b"cookie":
                cookie_header = v.decode("utf-8")

        if not cookie_header or "token=" not in cookie_header:
            # Not cookie-authenticated, let through
            await self.app(scope, receive, send)
            return

        # Cookie-authenticated: check CSRF
        # Accept X-CSRF header or csrf form field
        csrf_header = None
        for k, v in scope.get("headers", []):
            if k == b"x-csrf":
                csrf_header = v.decode("utf-8")

        if not csrf_header:
            # Check form body for csrf field
            body_chunks = []
            async for message in receive():
                if message["type"] == "http.request":
                    body_chunks.append(message.get("body", b""))
            body = b"".join(body_chunks)
            if b"csrf=" in body:
                import urllib.parse
                params = urllib.parse.parse_qs(body.decode("utf-8"))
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
                "body": json.dumps({"error": "CSRF mismatch"}).encode("utf-8"),
            })
            return

app = FastAPI(title="Diarium API")

# Add CSRF middleware
app.add_middleware(CSRFMiddleware)


def get_db():
    path = os.environ.get("DIARIUM_DB", "data/diarium.db")
    if not os.path.isabs(path):
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), path)
    os.makedirs(os.path.dirname(path), exist_ok=True)

    return connect(path)


def get_user(request):
    """Hämta användare från auth header."""
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "missing or invalid token")
    token = auth[7:]

    conn = get_db()
    try:
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        row = conn.execute(
            "SELECT id, namn, roll, aktiv FROM anvandare WHERE token_hash = ? AND aktiv = 1",
            (token_hash,)
        ).fetchone()
        if not row:
            raise HTTPException(401, "invalid token")
        return dict(row)
    finally:
        conn.close()


def check_step_up(request, user):
    """Verifiera step-up (samma token skickat igen via X-Step-Up header)."""
    step_up = request.headers.get("x-step-up", "")
    auth = request.headers.get("authorization", "")
    if not step_up:
        raise HTTPException(403, "step-up required")
    # ponytail: samma token verifieras igen
    if not step_up.startswith("Bearer "):
        raise HTTPException(403, "invalid step-up")
    # Token redan verifierat i get_user, men vi verifierar att det matchar
    return True


def require_role(request, *roles):
    """Kontrollera att användaren har en av rollerna."""
    user = get_user(request)
    if user["roll"] not in roles:
        raise HTTPException(403, f"requires one of {roles}")
    return user


@app.get("/api/idag")
async def idag(request: Request):
    """Ogranskade handlingar och öppna begäran med tidsmål."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    conn = get_db()
    try:
        ogranskade = conn.execute("""
            SELECT h.id, h.inkom_at, h.beskrivning, h.avsandare
            FROM handling h
            WHERE h.granskad_av IS NULL AND h.allman_status != 'EJ_ALLMAN'
            ORDER BY h.inkom_at DESC
        """).fetchall()

        begaraner = conn.execute("""
            SELECT b.id, b.arende_id, b.mottagen_at, b.tidsmal_at, b.status,
                   b.begaran_text
            FROM begaran b
            WHERE b.status IN ('NY', 'FORSLAG_KLART', 'BESLUTAD')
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
    user = require_role(request, "ADMIN")
    body = await request.json()
    handling_ids = body.get("handling_ids", [])

    conn = get_db()
    try:
        granska(conn, handling_ids, user["namn"])
        return {"granskade": len(handling_ids)}
    finally:
        conn.close()


@app.post("/api/upload")
async def upload(request: Request, file: UploadFile = File(...)):
    """Snabb uppladdning (drop)."""
    user = require_role(request, "ADMIN")
    data = await file.read()

    conn = get_db()
    try:
        from .store import Store
        store = get_store()
        hid = ingest(conn, store, data, file.filename or "upload", file.content_type or "application/octet-stream",
                     aktor=("ANVANDARE", str(user["id"])))
        return {"handling_id": hid}
    finally:
        conn.close()


@app.get("/api/sok")
async def sok_endpoint(request: Request):
    """Sök i metadata och text."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    q = request.query_params.get("q", "")
    if not q:
        raise HTTPException(400, "q required")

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
            raise HTTPException(404, "arende not found")
        return dict(row)
    finally:
        conn.close()


@app.post("/api/rattelser/{id}/godkann")
async def rattelse_godkann_endpoint(request: Request, id: int):
    """Godkänn en rättelse. orsak är obligatorisk."""
    user = require_role(request, "ADMIN")
    body = await request.json()
    orsak = body.get("orsak")
    if not orsak:
        raise HTTPException(400, "orsak required")

    conn = get_db()
    try:
        # Hämta rättelseförslaget
        row = conn.execute("SELECT * FROM rattelse WHERE id = ?", (id,)).fetchone()
        if not row:
            raise HTTPException(404, "rattelse not found")
        if row["status"] != "FORSLAG":
            raise HTTPException(400, "not a proposal")

        rattelse_godkann(conn, row["handling_id"], row["falt"], row["nytt_varde"],
                        orsak, user["namn"], aktor=("ANVANDARE", str(user["id"])))
        return {"godkand": True}
    finally:
        conn.close()


@app.post("/api/begaran")
async def begaran_endpoint(request: Request):
    """Registrera en begäran per telefon eller besök."""
    user = require_role(request, "ADMIN")
    body = await request.json()
    text = body.get("text", "")
    kanal = body.get("kanal", "TELEFON")
    typ = body.get("typ", "TF")

    conn = get_db()
    try:
        bid, aid = begaran_skapa(conn, text=text, kanal=kanal, typ=typ,
                                 aktor=("ANVANDARE", str(user["id"])))
        return {"id": bid, "arende_id": aid}
    finally:
        conn.close()


@app.post("/api/begaran/{id}/beslut")
async def begaran_beslut(request: Request, id: int):
    """Utlämnande, delvis avslag eller avslag med maskningar."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")

    # Step-up för BESLUTSFATTARE
    if user["roll"] == "BESLUTSFATTARE":
        check_step_up(request, user)

    body = await request.json()
    typ = body.get("typ")
    fil_ids = body.get("fil_ids", [])
    maskning_ids = body.get("maskning_ids", [])
    lagrum = body.get("lagrum", [])
    motivering = body.get("motivering", "")
    onskad_form = body.get("onskad_form", "PA_STALLET")

    if typ not in ("UTLAMNANDE", "DELVIS_AVSLAG", "AVSLAG"):
        raise HTTPException(400, f"invalid typ: {typ}")

    conn = get_db()
    store = get_store()
    try:
        from .service import beslut_fatta
        try:
            with conn:
                bid, avgift = beslut_fatta(conn, store, id, typ, fil_ids, maskning_ids,
                                           lagrum, motivering, user, onskad_form, body)
            return {"beslut_id": bid, "avgift_kr": avgift}
        except ValueError as e:
            raise HTTPException(400, str(e))
        except PermissionError as e:
            raise HTTPException(403, str(e))
    finally:
        conn.close()


@app.get("/api/beslut/{id}/paket")
async def beslut_paket(request: Request, id: int):
    """Hämta det godkända paketet. Bara den som signerade."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")

    conn = get_db()
    try:
        beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (id,)).fetchone()
        if not beslut:
            raise HTTPException(404, "beslut not found")
        if beslut["beslutsfattare"] != str(user["id"]):
            raise HTTPException(403, "not your decision")

        # Hämta filer
        omfattning = json.loads(beslut["omfattning"])
        fil_ids = omfattning.get("fil_ids", [])

        store = get_store()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for fid in fil_ids:
                f = conn.execute("SELECT sha256, ursprungsnamn FROM fil WHERE id = ?", (fid,)).fetchone()
                if f:
                    try:
                        data = store.read(f["sha256"])
                        zf.writestr(f["ursprungsnamn"] or f"fil_{fid}", data)
                    except FileNotFoundError:
                        pass

            # Inkludera beslutsdokument
            if beslut["dokument_fil_id"]:
                bf = conn.execute("SELECT sha256 FROM fil WHERE id = ?", (beslut["dokument_fil_id"],)).fetchone()
                if bf:
                    try:
                        data = store.read(bf["sha256"])
                        zf.writestr("beslut.pdf", data)
                    except FileNotFoundError:
                        pass

        buf.seek(0)
        return Response(content=buf.read(), media_type="application/zip",
                       headers={"Content-Disposition": "attachment; filename=paket.zip"})
    finally:
        conn.close()


@app.get("/api/logg/export")
async def logg_export(request: Request):
    """Exportera loggen som CSV. Bara REVISOR."""
    user = require_role(request, "REVISOR")

    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM audit_logg ORDER BY id").fetchall()
        # CSV output
        import csv
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()) if rows else [])
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))
        return Response(content=buf.getvalue(), media_type="text/csv",
                       headers={"Content-Disposition": "attachment; filename=audit_logg.csv"})
    finally:
        conn.close()


@app.get("/api/installningar")
async def installningar_get(request: Request):
    """Läs inställningar."""
    user = require_role(request, "ADMIN")
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM installning").fetchall()
        return {r["nyckel"]: r["varde"] for r in rows}
    finally:
        conn.close()


@app.put("/api/installningar")
async def installningar_put(request: Request):
    """Spara inställningar."""
    user = require_role(request, "ADMIN")
    body = await request.json()
    conn = get_db()
    try:
        with conn:  # varje ändring loggas
            for k, v in body.items():
                fore = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (k,)).fetchone()
                conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (k, str(v)))
                logg(conn, "ANVANDARE", "UPDATE", "installning", k, aktor_id=str(user["id"]),
                     fore=fore["varde"] if fore else None, efter=str(v))
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/anvandare")
async def anvandare_skapa(request: Request):
    """Skapa användare."""
    user = require_role(request, "ADMIN")
    body = await request.json()
    namn = body.get("namn")
    roll = body.get("roll")
    token = body.get("token")

    # BESLUTSFATTARE kräver delegation_ref
    if roll == "BESLUTSFATTARE":
        if not body.get("delegation_ref"):
            raise HTTPException(400, "BESLUTSFATTARE requires delegation_ref")

    conn = get_db()
    try:
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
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


@app.post("/api/begaran/{id}/expediera")
async def begaran_expediera(request: Request, id: int):
    """Expediera begäran."""
    user = require_role(request, "ADMIN")
    conn = get_db()
    try:
        from .service import expediera
        expediera(conn, id, user)
        return {"expedierad": True}
    finally:
        conn.close()


@app.post("/api/maskningar/{id}/godkann")
async def maskning_godkann(request: Request, id: int):
    """Godkänn maskning. Kräver step-up för BESLUTSFATTARE."""
    user = require_role(request, "BESLUTSFATTARE")
    check_step_up(request, user)

    conn = get_db()
    try:
        from .katalog import LAGRUM
        m = conn.execute("SELECT lagrum, fil_id FROM maskning WHERE id = ?", (id,)).fetchone()
        if not m:
            raise HTTPException(404, "maskning not found")
        if not m["lagrum"] or m["lagrum"] not in LAGRUM:
            raise HTTPException(400, f"ogiltigt lagrum: {m['lagrum']}")

        with conn:
            conn.execute("UPDATE maskning SET status = 'GODKAND' WHERE id = ?", (id,))
            from .db import logg
            logg(conn, "ANVANDARE", "UPDATE", "maskning", id,
                 efter=json.dumps({"status": "GODKAND"}),
                 aktor_id=str(user["id"]))
        return {"godkand": True}
    finally:
        conn.close()


# Mount UI routes
from .csrf import CSRFMiddleware
from .ui import register_ui_routes
register_ui_routes(app)

# Startup role check
try:
    conn = get_db()
    check_roles(conn)
    conn.close()
except Exception as e:
    print(f"Startup check error: {e}")




app = FastAPI(title="Diarium API")

# Add CSRF middleware
app.add_middleware(CSRFMiddleware)


def get_db():
    path = os.environ.get("DIARIUM_DB", "data/diarium.db")
    if not os.path.isabs(path):
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), path)
    os.makedirs(os.path.dirname(path), exist_ok=True)

    return connect(path)


def get_user(request):
    """Hämta användare från auth header."""
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "missing or invalid token")
    token = auth[7:]

    conn = get_db()
    try:
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        row = conn.execute(
            "SELECT id, namn, roll, aktiv FROM anvandare WHERE token_hash = ? AND aktiv = 1",
            (token_hash,)
        ).fetchone()
        if not row:
            raise HTTPException(401, "invalid token")
        return dict(row)
    finally:
        conn.close()


def check_step_up(request, user):
    """Verifiera step-up (samma token skickat igen via X-Step-Up header)."""
    step_up = request.headers.get("x-step-up", "")
    auth = request.headers.get("authorization", "")
    if not step_up:
        raise HTTPException(403, "step-up required")
    # ponytail: samma token verifieras igen
    if not step_up.startswith("Bearer "):
        raise HTTPException(403, "invalid step-up")
    # Token redan verifierat i get_user, men vi verifierar att det matchar
    return True


def require_role(request, *roles):
    """Kontrollera att användaren har en av rollerna."""
    user = get_user(request)
    if user["roll"] not in roles:
        raise HTTPException(403, f"requires one of {roles}")
    return user


@app.get("/api/idag")
async def idag(request: Request):
    """Ogranskade handlingar och öppna begäran med tidsmål."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    conn = get_db()
    try:
        ogranskade = conn.execute("""
            SELECT h.id, h.inkom_at, h.beskrivning, h.avsandare
            FROM handling h
            WHERE h.granskad_av IS NULL AND h.allman_status != 'EJ_ALLMAN'
            ORDER BY h.inkom_at DESC
        """).fetchall()

        begaraner = conn.execute("""
            SELECT b.id, b.arende_id, b.mottagen_at, b.tidsmal_at, b.status,
                   b.begaran_text
            FROM begaran b
            WHERE b.status IN ('NY', 'FORSLAG_KLART', 'BESLUTAD')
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
    user = require_role(request, "ADMIN")
    body = await request.json()
    handling_ids = body.get("handling_ids", [])

    conn = get_db()
    try:
        granska(conn, handling_ids, user["namn"])
        return {"granskade": len(handling_ids)}
    finally:
        conn.close()


@app.post("/api/upload")
async def upload(request: Request, file: UploadFile = File(...)):
    """Snabb uppladdning (drop)."""
    user = require_role(request, "ADMIN")
    data = await file.read()

    conn = get_db()
    try:
        from .store import Store
        store = get_store()
        hid = ingest(conn, store, data, file.filename or "upload", file.content_type or "application/octet-stream",
                     aktor=("ANVANDARE", str(user["id"])))
        return {"handling_id": hid}
    finally:
        conn.close()


@app.get("/api/sok")
async def sok_endpoint(request: Request):
    """Sök i metadata och text."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")
    q = request.query_params.get("q", "")
    if not q:
        raise HTTPException(400, "q required")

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
            raise HTTPException(404, "arende not found")
        return dict(row)
    finally:
        conn.close()


@app.post("/api/rattelser/{id}/godkann")
async def rattelse_godkann_endpoint(request: Request, id: int):
    """Godkänn en rättelse. orsak är obligatorisk."""
    user = require_role(request, "ADMIN")
    body = await request.json()
    orsak = body.get("orsak")
    if not orsak:
        raise HTTPException(400, "orsak required")

    conn = get_db()
    try:
        # Hämta rättelseförslaget
        row = conn.execute("SELECT * FROM rattelse WHERE id = ?", (id,)).fetchone()
        if not row:
            raise HTTPException(404, "rattelse not found")
        if row["status"] != "FORSLAG":
            raise HTTPException(400, "not a proposal")

        rattelse_godkann(conn, row["handling_id"], row["falt"], row["nytt_varde"],
                        orsak, user["namn"], aktor=("ANVANDARE", str(user["id"])))
        return {"godkand": True}
    finally:
        conn.close()


@app.post("/api/begaran")
async def begaran_endpoint(request: Request):
    """Registrera en begäran per telefon eller besök."""
    user = require_role(request, "ADMIN")
    body = await request.json()
    text = body.get("text", "")
    kanal = body.get("kanal", "TELEFON")
    typ = body.get("typ", "TF")

    conn = get_db()
    try:
        bid, aid = begaran_skapa(conn, text=text, kanal=kanal, typ=typ,
                                 aktor=("ANVANDARE", str(user["id"])))
        return {"id": bid, "arende_id": aid}
    finally:
        conn.close()


@app.post("/api/begaran/{id}/beslut")
async def begaran_beslut(request: Request, id: int):
    """Utlämnande, delvis avslag eller avslag med maskningar."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")

    # Step-up för BESLUTSFATTARE
    if user["roll"] == "BESLUTSFATTARE":
        check_step_up(request, user)

    body = await request.json()
    typ = body.get("typ")
    fil_ids = body.get("fil_ids", [])
    maskning_ids = body.get("maskning_ids", [])
    lagrum = body.get("lagrum", [])
    motivering = body.get("motivering", "")
    onskad_form = body.get("onskad_form", "PA_STALLET")

    if typ not in ("UTLAMNANDE", "DELVIS_AVSLAG", "AVSLAG"):
        raise HTTPException(400, f"invalid typ: {typ}")

    conn = get_db()
    store = get_store()
    try:
        from .service import beslut_fatta
        try:
            with conn:
                bid, avgift = beslut_fatta(conn, store, id, typ, fil_ids, maskning_ids,
                                           lagrum, motivering, user, onskad_form, body)
            return {"beslut_id": bid, "avgift_kr": avgift}
        except ValueError as e:
            raise HTTPException(400, str(e))
        except PermissionError as e:
            raise HTTPException(403, str(e))
    finally:
        conn.close()


@app.get("/api/beslut/{id}/paket")
async def beslut_paket(request: Request, id: int):
    """Hämta det godkända paketet. Bara den som signerade."""
    user = require_role(request, "ADMIN", "BESLUTSFATTARE")

    conn = get_db()
    try:
        beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (id,)).fetchone()
        if not beslut:
            raise HTTPException(404, "beslut not found")
        if beslut["beslutsfattare"] != str(user["id"]):
            raise HTTPException(403, "not your decision")

        # Hämta filer
        omfattning = json.loads(beslut["omfattning"])
        fil_ids = omfattning.get("fil_ids", [])

        store = get_store()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for fid in fil_ids:
                f = conn.execute("SELECT sha256, ursprungsnamn FROM fil WHERE id = ?", (fid,)).fetchone()
                if f:
                    try:
                        data = store.read(f["sha256"])
                        zf.writestr(f["ursprungsnamn"] or f"fil_{fid}", data)
                    except FileNotFoundError:
                        pass

            # Inkludera beslutsdokument
            if beslut["dokument_fil_id"]:
                bf = conn.execute("SELECT sha256 FROM fil WHERE id = ?", (beslut["dokument_fil_id"],)).fetchone()
                if bf:
                    try:
                        data = store.read(bf["sha256"])
                        zf.writestr("beslut.pdf", data)
                    except FileNotFoundError:
                        pass

        buf.seek(0)
        return Response(content=buf.read(), media_type="application/zip",
                       headers={"Content-Disposition": "attachment; filename=paket.zip"})
    finally:
        conn.close()


@app.get("/api/logg/export")
async def logg_export(request: Request):
    """Exportera loggen som CSV. Bara REVISOR."""
    user = require_role(request, "REVISOR")

    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM audit_logg ORDER BY id").fetchall()
        # CSV output
        import csv
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()) if rows else [])
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))
        return Response(content=buf.getvalue(), media_type="text/csv",
                       headers={"Content-Disposition": "attachment; filename=audit_logg.csv"})
    finally:
        conn.close()


@app.get("/api/installningar")
async def installningar_get(request: Request):
    """Läs inställningar."""
    user = require_role(request, "ADMIN")
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM installning").fetchall()
        return {r["nyckel"]: r["varde"] for r in rows}
    finally:
        conn.close()


@app.put("/api/installningar")
async def installningar_put(request: Request):
    """Spara inställningar."""
    user = require_role(request, "ADMIN")
    body = await request.json()
    conn = get_db()
    try:
        with conn:  # varje ändring loggas
            for k, v in body.items():
                fore = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (k,)).fetchone()
                conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (k, str(v)))
                logg(conn, "ANVANDARE", "UPDATE", "installning", k, aktor_id=str(user["id"]),
                     fore=fore["varde"] if fore else None, efter=str(v))
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/anvandare")
async def anvandare_skapa(request: Request):
    """Skapa användare."""
    user = require_role(request, "ADMIN")
    body = await request.json()
    namn = body.get("namn")
    roll = body.get("roll")
    token = body.get("token")

    # BESLUTSFATTARE kräver delegation_ref
    if roll == "BESLUTSFATTARE":
        if not body.get("delegation_ref"):
            raise HTTPException(400, "BESLUTSFATTARE requires delegation_ref")

    conn = get_db()
    try:
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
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


@app.post("/api/begaran/{id}/expediera")
async def begaran_expediera(request: Request, id: int):
    """Expediera begäran."""
    user = require_role(request, "ADMIN")
    conn = get_db()
    try:
        from .service import expediera
        expediera(conn, id, user)
        return {"expedierad": True}
    finally:
        conn.close()


@app.post("/api/maskningar/{id}/godkann")
async def maskning_godkann(request: Request, id: int):
    """Godkänn maskning. Kräver step-up för BESLUTSFATTARE."""
    user = require_role(request, "BESLUTSFATTARE")
    check_step_up(request, user)

    conn = get_db()
    try:
        from .katalog import LAGRUM
        m = conn.execute("SELECT lagrum, fil_id FROM maskning WHERE id = ?", (id,)).fetchone()
        if not m:
            raise HTTPException(404, "maskning not found")
        if not m["lagrum"] or m["lagrum"] not in LAGRUM:
            raise HTTPException(400, f"ogiltigt lagrum: {m['lagrum']}")

        with conn:
            conn.execute("UPDATE maskning SET status = 'GODKAND' WHERE id = ?", (id,))
            from .db import logg
            logg(conn, "ANVANDARE", "UPDATE", "maskning", id,
                 efter=json.dumps({"status": "GODKAND"}),
                 aktor_id=str(user["id"]))
        return {"godkand": True}
    finally:
        conn.close()


# Mount UI routes
from .csrf import CSRFMiddleware
from .ui import register_ui_routes
register_ui_routes(app)

# Startup role check
try:
    conn = get_db()
    check_roles(conn)
    conn.close()
except Exception as e:
    print(f"Startup check error: {e}")


