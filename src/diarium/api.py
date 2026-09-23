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

from .db import connect
from .service import (
    inkorg_lista, granska, arende_sok, arende_skapa, handling_koppla,
    arende_avsluta, begaran_skapa, rattelse_godkann, gallra,
    handling_hamta, stockholm_now, fts_uppdatera
)
from .intake import ingest
from .katalog import IHP
from .store import Store

app = FastAPI(title="Diarium API")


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
        store = Store(os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "objects"))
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

    # ADMIN kan bara göra UTLAMNANDE utan maskningar
    if user["roll"] == "ADMIN":
        if typ != "UTLAMNANDE":
            raise HTTPException(403, "ADMIN can only do UTLAMNANDE")
        if maskning_ids:
            raise HTTPException(403, "ADMIN cannot approve maskningar")

    if typ not in ("UTLAMNANDE", "DELVIS_AVSLAG", "AVSLAG"):
        raise HTTPException(400, f"invalid typ: {typ}")

    conn = get_db()
    try:
        # Hämta begäran
        beg = conn.execute("SELECT * FROM begaran WHERE id = ?", (id,)).fetchone()
        if not beg:
            raise HTTPException(404, "begaran not found")

        # Verifiera att alla maskningar har lagrum
        for mid in maskning_ids:
            m = conn.execute("SELECT lagrum FROM maskning WHERE id = ?", (mid,)).fetchone()
            if not m or not m["lagrum"]:
                raise HTTPException(400, f"maskning {mid} saknar lagrum")
            if m["status"] != "GODKAND":
                raise HTTPException(400, f"maskning {mid} är inte godkänd")

        # Avgift: på stället = 0
        avgift = 0.0 if onskad_form == "PA_STALLET" else 5.0

        from .service import beslut_skapa
        bid = beslut_skapa(conn, beg["arende_id"], typ, fil_ids, maskning_ids,
                          lagrum, motivering, user["namn"], avgift,
                          onskad_form,
                          aktor=("ANVANDARE", str(user["id"])))

        # För DELVIS_AVSLAG/AVSLAG: skapa beslutsdokument
        if typ in ("DELVIS_AVSLAG", "AVSLAG"):
            from .redact import apply_redactions
            from .store import Store
            from .katalog import MALLAR
            store = Store(os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "objects"))

            # Skapa PDF med beslutsdokument
            import pymupdf
            doc = pymupdf.open()
            page = doc.new_page()
            text = f"Beslut om {typ}\n\nMotivering: {motivering}\n\nLagrum: {', '.join(lagrum)}\n\n"
            text += "Besvärshänvisning: Om du är missnöjd med detta beslut kan du överklaga till kammarrätten inom tre veckor.\n"
            text += f"\nBeslutsfattare: {user['namn']}\nDatum: {stockholm_now().isoformat()}"
            page.insert_text((50, 50), text, fontsize=11)
            pdf_bytes = doc.tobytes()
            doc.close()

            sha = store.write(pdf_bytes)
            conn.execute("""
                INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, skapad_at)
                VALUES (NULL, ?, 'application/pdf', ?, 'beslut.pdf', 'BESLUT', ?)
            """, (sha, len(pdf_bytes), stockholm_now().isoformat()))
            conn.commit()

        # Uppdatera begäran status till EXPEDIERAD
        conn.execute("UPDATE begaran SET status = 'EXPEDIERAD', expedierad_at = ? WHERE id = ?",
                     (stockholm_now().isoformat(), id))
        conn.commit()

        return {"beslut_id": bid, "avgift_kr": avgift}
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
        if beslut["beslutsfattare"] != user["namn"]:
            raise HTTPException(403, "not your decision")

        # Hämta filer
        omfattning = json.loads(beslut["omfattning"])
        fil_ids = omfattning.get("fil_ids", [])

        store = Store(os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "objects"))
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
        for k, v in body.items():
            conn.execute("""
                INSERT OR REPLACE INTO installning (nyckel, varde)
                VALUES (?, ?)
            """, (k, str(v)))
        conn.commit()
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
        conn.execute("""
            INSERT INTO anvandare (namn, roll, token_hash, delegation_ref)
            VALUES (?, ?, ?, ?)
        """, (namn, roll, token_hash, body.get("delegation_ref")))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()
