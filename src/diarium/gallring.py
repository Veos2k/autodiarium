"""Gallring i praktiken (öppna frågor från genomgången 2026-11-04, användaren 2026-11-04): sidan /gallring visar de
handlingar vars bevarandetid har gått ut, och den som har delegation att besluta verkställer gallringen.

Reglerna (styrdokumentet beslut_gallring och 29 kap. 16 f § skollagen):
- Styrelsens beslut om gallring ska gälla (underskrivet). Utan det gallras inget.
- Bevarandetiden enligt informationshanteringsplanen (handling.bevaras_till) ska ha gått ut, och det ska ha gått sju
  år sedan handlingen kom in eller upprättades (service._yngre_an_sju_ar). Från 2029 krävs också arkivmyndighetens
  gallringsbeslut för processen (process.gallringsbeslut_ref, i service.gallra).
- En handling som ingår i en öppen begäran, eller vars behandling är begränsad (artikel 18), gallras inte.
- Beslutet sparas i tabellen beslut (typ GALLRING, utan ärende), med vilka handlingar som gallrades (bara nummer,
  process och typ). Gallringen loggas och skrivs i gallringsjournalen (service.gallra).
"""
import json

from .service import gallra, gallringshinder, stockholm_now, _yngre_an_sju_ar

BESLUT_TYP = "GALLRING"


def styrelsens_beslut(conn):
    """Det gällande styrdokumentet Styrelsens beslut om gallring, eller None."""
    from . import styrdokument as sd
    return sd.gallande(conn, "beslut_gallring")


def _mogna_rader(conn, now=None):
    """Handlingar vars bevarandetid har gått ut och som inte är gallrade eller makulerade."""
    now = now or stockholm_now()
    idag = now.date().isoformat()
    rader = conn.execute(
        "SELECT h.id, h.lopnr, h.process_kod, p.namn AS process_namn, h.handlingstyp, h.bevaras_till, "
        "COALESCE(h.inkom_at, h.upprattad_at) AS datum, p.gallringsbeslut_ref "
        "FROM handling h LEFT JOIN process p ON p.kod = h.process_kod "
        "WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
        "AND h.bevaras_till IS NOT NULL AND substr(h.bevaras_till, 1, 10) <= ? "
        "ORDER BY h.process_kod, h.handlingstyp, h.lopnr", (idag,)).fetchall()
    from .service import effektivt_lage
    full = effektivt_lage(conn, now) == "FULL"
    return [dict(r) for r in rader
            if not _yngre_an_sju_ar(conn, r["id"]) and not (full and not r["gallringsbeslut_ref"])]


def kandidater_och_stoppade(conn, now=None):
    """Gallringsmogna handlingar uppdelade i (kandidater, stoppade) i en enda genomgång (P4-8 / F11)."""
    kand, stopp = [], []
    for h in _mogna_rader(conn, now):
        hinder = gallringshinder(conn, h["id"])
        if hinder:
            stopp.append({**h, "hinder": hinder})
        else:
            kand.append(h)
    return kand, stopp


def kandidater(conn, now=None):
    """Handlingar som får gallras nu, ordnade efter process och typ."""
    return kandidater_och_stoppade(conn, now)[0]


def stoppade(conn, now=None):
    """Gallringsmogna handlingar som hålls kvar av gallringsstopp, begäran, överklagande, tillsyn eller art. 18 (GS6)."""
    return kandidater_och_stoppade(conn, now)[1]


def grupper(lista):
    """[(process, typ, [handlingar])] för sidan."""
    ut = {}
    for h in lista:
        nyckel = (f"{h['process_kod'] or ''} {h['process_namn'] or ''}".strip() or "Utan process", h["handlingstyp"] or "")
        ut.setdefault(nyckel, []).append(h)
    return [(p, t, hs) for (p, t), hs in ut.items()]


def gjorda(conn):
    """Gallringar som har verkställts, den senaste först."""
    ut = []
    for b in conn.execute("SELECT b.id, b.beslutat_at, b.omfattning, b.motivering, u.namn FROM beslut b "
                          "LEFT JOIN anvandare u ON CAST(u.id AS TEXT) = b.beslutsfattare "
                          "WHERE b.typ = ? ORDER BY b.id DESC", (BESLUT_TYP,)):
        try:
            handlingar = json.loads(b["omfattning"] or "[]")
        except ValueError:
            handlingar = []
        ut.append({"id": b["id"], "beslutat_at": b["beslutat_at"], "namn": b["namn"], "motivering": b["motivering"],
                   "handlingar": handlingar})
    return ut


def verkstall(conn, handling_ids, user, store=None, now=None):
    """Den som får besluta gallrar de valda handlingarna. Returnerar beslutets id.

    PermissionError utan delegation, LookupError utan styrelsens beslut, ValueError om en handling inte får gallras
    (då gallras ingen av dem)."""
    from .delegation import kan_besluta
    if not kan_besluta(user.get("roll"), user.get("far_besluta") or user.get("kan_besluta")):
        raise PermissionError("Bara den som har delegation att besluta får gallra.")
    styrelsen = styrelsens_beslut(conn)
    if not styrelsen:
        raise LookupError("Styrelsens beslut om gallring är inte underskrivet än. Det behövs innan något gallras.")
    try:
        ids = sorted({int(x) for x in handling_ids})
    except (TypeError, ValueError):
        raise ValueError("Välj handlingarna som ska gallras.")
    if not ids:
        raise ValueError("Välj handlingarna som ska gallras.")
    tillatna = {h["id"]: h for h in kandidater(conn, now)}
    fel = [i for i in ids if i not in tillatna]
    if fel:
        raise ValueError("Någon av handlingarna får inte gallras nu. Ladda om sidan och välj igen.")
    lista = [{"id": i, "lopnr": tillatna[i]["lopnr"], "process": tillatna[i]["process_kod"],
              "typ": tillatna[i]["handlingstyp"]} for i in ids]
    dnr = ""
    if styrelsen.get("handling_id"):
        r = conn.execute("SELECT lopnr FROM handling WHERE id = ?", (styrelsen["handling_id"],)).fetchone()
        dnr = f" ({r[0]})" if r and r[0] else ""
    motivering = (f"Bevarandetiden enligt informationshanteringsplanen har gått ut, och det har gått minst sju år. "
                  f"Styrelsens beslut om gallring{dnr}.")
    with conn:
        cur = conn.execute("INSERT INTO beslut (arende_id, typ, omfattning, lagrum, motivering, beslutsfattare, beslutat_at) "
                           "VALUES (NULL, ?, ?, ?, ?, ?, ?)",
                           (BESLUT_TYP, json.dumps(lista, ensure_ascii=False), "29 kap. 16 f § skollagen; arkivlagen 10 §",
                            motivering, str(user["id"]), (now or stockholm_now()).isoformat()))
        beslut_id = cur.lastrowid
    gallra(conn, ids, beslut_id, store=store, aktor=("ANVANDARE", str(user["id"])))
    return beslut_id


def registrera_rutter(app):
    from fastapi import HTTPException, Request
    from fastapi.responses import JSONResponse, Response
    from .api import get_db, require_role, steg_bekrafta
    from .store import get_store
    from .ui import render_template

    @app.get("/gallring")
    async def gallring_sida(request: Request):
        """Handlingar som får gallras nu, och gallringar som är gjorda."""
        user = require_role(request, "ADMIN", "BESLUTSFATTARE")
        conn = get_db()
        try:
            lista, stopp = kandidater_och_stoppade(conn)
            html = render_template("gallring.html", {
                "active": None, "user": user, "grupper": grupper(lista), "antal": len(lista),
                "stoppade": stopp,
                "styrelsen": styrelsens_beslut(conn), "gjorda": gjorda(conn),
                "kan_besluta": bool(user.get("kan_besluta"))})
        finally:
            conn.close()
        return Response(html, media_type="text/html")

    @app.post("/api/gallring")
    async def gallring_verkstall(request: Request):
        """Gallra de valda handlingarna (den som får besluta, med bekräftelse)."""
        user = require_role(request, "BESLUTSFATTARE", "ADMIN")
        form = await request.form()
        if not user.get("kan_besluta"):
            raise HTTPException(403, "Bara den som har delegation att besluta får gallra.")
        if form.get("bekraftar") != "1":
            raise HTTPException(400, "Kryssa i att du har kontrollerat handlingarna. Gallringen går inte att ångra.",
                                headers={"X-Fel-Falt": "bekraftar"})
        steg_bekrafta(request, user, form.get("step_up"))
        conn = get_db()
        try:
            try:
                bid = verkstall(conn, form.getlist("handling_id"), user, store=get_store())
            except PermissionError as e:
                raise HTTPException(403, str(e))
            except LookupError as e:
                raise HTTPException(409, str(e))
            except ValueError as e:
                raise HTTPException(400, str(e), headers={"X-Fel-Falt": "handling_id"})
        finally:
            conn.close()
        return JSONResponse({"beslut_id": bid}, headers={"HX-Refresh": "true"})
