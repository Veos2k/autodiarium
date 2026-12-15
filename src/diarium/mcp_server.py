"""MCP-server för AI-agent.

Verktyg och resurser enligt docs/reference/mcp-tools.md (listan kontrolleras av tests/test_mcp.py).
Streamable HTTP, bound to 127.0.0.1 (DIARIUM_MCP_HOST). Two keys: the AI assistant's and, if created,
an external agent's (docs/plan/2026-11-13_drift_flera_servrar.md).
"""
import json
import hashlib
import sys
import hmac
import time
import os
import re

from mcp.server.fastmcp import FastMCP

from .db import connect, db_sokvag
from .service import (
    BegaranLast,
    inkorg_lista, handling_hamta, klassa, sok, arende_sok,
    begaran_fran_ai, begaran_foresla, begaran_vantande, begaran_ai_klar,
    maskning_foresla,
    utkast_skapa, rattelse_foresla, notifiera,
    gallring_foresla,
    sekretess_att_prova, sekretess_forslag_spara,
)
from . import backup
from .katalog import (
    MANUAL_TEXT, MANUAL_VERSION, LAGRUM, IHP, MALLAR, CONFIG
)

mcp = FastMCP("diarium", host="127.0.0.1", port=8765)

# Tak för anrop per minut, ett per nyckel: en extern agent ska inte kunna ta AI-stödets tak (D2b, 2026-11-13).
_rate = {}  # aktör -> [fönstrets start, antal]
RATE_LIMIT = 60  # per minute

# Nycklarna i installning, och aktören som loggen visar för var och en
# (docs/plan/2026-11-13_drift_flera_servrar.md, D2). AI-stödets nyckel först.
NYCKLAR = (("mcp_token", "AI"), ("mcp_token_extern", "AI-extern"))


def _vem():
    """Aktören för anropet: "AI" (Autodiarium's AI-stöd) eller "AI-extern" (skolans egen agent, med den egna
    nyckeln). AuthMiddleware lägger aktören i anropets scope."""
    try:
        return mcp.get_context().request_context.request.scope.get("diarium_aktor", "AI")
    except Exception:  # noqa: BLE001  utanför ett anrop (testerna anropar verktygen direkt)
        return "AI"


def _check_rate():
    now = time.time()
    f = _rate.setdefault(_vem(), [now, 0])
    if now - f[0] > 60:
        f[0], f[1] = now, 0
    f[1] += 1
    if f[1] > RATE_LIMIT:
        raise ValueError("rate limit exceeded")


def _get_db_path():
    """Hämta DB-sökväg."""
    path = db_sokvag()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def _get_llm_modell(conn):
    """Hämta LLM-modell från installning."""
    row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'llm_modell'").fetchone()
    return row["varde"] if row else "okand"


from datetime import datetime, timezone  # noqa: E402


def _puls(conn):
    """AI-stödet frågar ofta efter nytt arbete. Spara när det senast frågade (webbsidan visar då att AI-stödet
    är igång och läser nya handlingar). Frågor utan svar loggas inte, så att loggen inte fylls av dem.
    En extern agents anrop räknas inte: de visar inte att AI-stödet är igång (D2b)."""
    if _vem() != "AI":
        return
    with conn:
        conn.execute("INSERT INTO installning (nyckel, varde) VALUES ('ai_puls', ?) "
                     "ON CONFLICT(nyckel) DO UPDATE SET varde = excluded.varde", (datetime.now(timezone.utc).isoformat(),))


def _audit(conn, tool, args, token_id):
    """Logga verktygsanrop i audit_logg."""
    from .db import logg
    args_json = json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
    args_hash = hashlib.sha256(args_json.encode("utf-8")).hexdigest()
    modell = _get_llm_modell(conn)
    _puls(conn)  # AI-stödet arbetar: varje verktygsanrop visar att det är igång, inte bara frågan efter nytt arbete
    with conn:
        logg(conn, "AI", "CALL", tool, None,
             efter=f"args_hash={args_hash[:16]}",
             kanal=f"mcp:{tool}",
             aktor_id=token_id,
             modell=modell,
             manual_version=MANUAL_VERSION)




# ============================================================
# ASGI middleware för auth
# ============================================================

class AuthMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Läs headers från scope
        auth = None
        for k, v in scope.get("headers", []):
            if k == b"authorization":
                auth = v.decode("utf-8")
                break

        if auth and auth.startswith("Bearer "):
            token = auth[7:]
        else:
            # Send 401
            await send({
                "type": "http.response.start",
                "status": 401,
                "headers": [[b"content-type", b"application/json"]],
            })
            await send({
                "type": "http.response.body",
                "body": json.dumps({"error": "missing or invalid token"}).encode("utf-8"),
            })
            return

        # Verify token: AI-stödets nyckel eller den externa agentens (D2a). Bara hashar sparas.
        conn = None
        try:
            conn = connect(_get_db_path())
            lagrade = dict(conn.execute("SELECT nyckel, varde FROM installning WHERE nyckel IN (?, ?)",
                                        tuple(n for n, _ in NYCKLAR)).fetchall())
            if "mcp_token" not in lagrade:
                await self._send_401(send, "mcp_token not configured")
                return
            token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            aktor = None
            for nyckel, vem in NYCKLAR:
                if lagrade.get(nyckel) and hmac.compare_digest(lagrade[nyckel], token_hash):
                    aktor = vem
            if aktor is None:
                await self._send_401(send, "invalid token")
                return
        finally:
            if conn:
                conn.close()

        scope["diarium_aktor"] = aktor
        await self.app(scope, receive, send)

    async def _send_401(self, send, message):
        await send({
            "type": "http.response.start",
            "status": 401,
            "headers": [[b"content-type", b"application/json"]],
        })
        await send({
            "type": "http.response.body",
            "body": json.dumps({"error": message}).encode("utf-8"),
        })


# ============================================================
# 5 RESURSER
# ============================================================

@mcp.resource("manual://handbok")
def manual_handbok():
    return MANUAL_TEXT


@mcp.resource("manual://sekretesskatalog")
def manual_sekretesskatalog():
    from .katalog import katalog_text
    return katalog_text()


@mcp.resource("manual://ihp")
def manual_ihp():
    """Processerna, med typerna av handlingar i den gällande planen (typen styr bevarandetiden, användaren 2026-10-19)."""
    from . import ihp
    ut = {k: dict(v) for k, v in IHP.items()}
    conn = connect(_get_db_path())
    try:
        for kod, p in ut.items():
            p["typer"] = [{"namn": t["namn"], "bevarande": t["bevarande"] if isinstance(t.get("bevarande"), int) else "Bevaras"}
                          for t in ihp.typer(conn, kod)]
    except Exception:  # noqa: BLE001  utan typer fungerar klassningen ändå
        pass
    finally:
        conn.close()
    return json.dumps(ut, ensure_ascii=False, indent=2)


@mcp.resource("manual://mallar")
def manual_mallar():
    return json.dumps(MALLAR, ensure_ascii=False, indent=2)


@mcp.resource("manual://uppdrag/{namn}")
def manual_uppdrag(namn: str):
    """Hämta ett uppdrag (AI playbook page)."""
    from .katalog import ladda_uppdrag
    uppdrag = ladda_uppdrag()
    if namn not in uppdrag:
        raise ValueError(f"uppdrag {namn} finns inte")
    return uppdrag[namn]


@mcp.resource("manual://hjalp/{mapp}/{namn}")
def manual_hjalp(mapp: str, namn: str):
    """Hämta en hjälp-sida (raw Markdown)."""
    from .katalog import CONTENT_DIR
    
    if not re.match(r'^[a-z0-9_]+$', mapp):
        raise ValueError(f"ogiltig mapp: {mapp}")
    if not re.match(r'^[a-z0-9_]+$', namn):
        raise ValueError(f"ogiltigt namn: {namn}")
    
    if mapp not in {"handbok", "externa", "dokument", "onboarding"}:
        raise ValueError(f"ogiltig mapp: {mapp}")
    if mapp == "onboarding":
        full_path = os.path.join(CONTENT_DIR, f"{namn}.md")
    else:
        full_path = os.path.join(CONTENT_DIR, mapp, f"{namn}.md")
    
    if not os.path.exists(full_path):
        raise ValueError(f"hjälp-sida finns inte: {mapp}/{namn}")
    
    with open(full_path, 'r') as f:
        return f.read()

@mcp.tool(name="uppdrag_hamta")
def tool_uppdrag_hamta(namn: str) -> dict:
    """Hämta ett uppdrag (AI playbook page)."""
    _check_rate()
    from .katalog import ladda_uppdrag
    uppdrag = ladda_uppdrag()
    if namn not in uppdrag:
        return {"fel": f"uppdrag {namn} finns inte"}
    return {"namn": namn, "text": uppdrag[namn]}


@mcp.resource("config://lage")
def config_lage():
    """Returnera effektivt lage + konfiguration."""
    from .service import effektivt_lage
    conn = connect(_get_db_path())
    try:
        lage = effektivt_lage(conn)
        result = dict(CONFIG)
        result["effektivt_lage"] = lage
        return json.dumps(result, ensure_ascii=False, indent=2)
    finally:
        conn.close()


# ============================================================
# 15 VERKTYG
# ============================================================

@mcp.tool(name="inkorg_lista")
def tool_inkorg_lista() -> list:
    """Listar obearbetade intag."""
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        _puls(conn)
        rader = inkorg_lista(conn)
        if rader:  # en tom lista är bara en fråga om nytt arbete: ingen rad i loggen, och den räknas inte i taket
            _check_rate()
            _audit(conn, "inkorg_lista", {}, _vem())
        return rader
    finally:
        conn.close()


@mcp.tool(name="handling_hamta")
def tool_handling_hamta(id: int) -> dict:
    """Returnerar metadata för en handling."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        _audit(conn, "handling_hamta", {"id": id}, _vem())
        from .service import begransade
        if id in begransade(conn):
            raise ValueError(f"handling {id} har begränsad behandling (artikel 18): AI-stödet använder den inte")
        return handling_hamta(conn, id)
    finally:
        conn.close()


@mcp.tool(name="handling_klassa")
def tool_handling_klassa(id: int, avsikt: str, allman_status: str,
                         process_kod: str, riktning: str, datum: str,
                         avsandare: str, mottagare: str, beskrivning: str,
                         sekretess_lagrum: list | None = None,
                         sekretess_falt: list | None = None,
                         motivering: str | None = None, larm: str | None = None,
                         sakerhet: dict | None = None, upprattad_av: str | None = None,
                         handlingstyp: str | None = None) -> dict:
    """Ordna en handling. sakerhet: {"niva": GRON/GUL/ROD, "skal": [...]}, vad AI-stödets genomgångar kom fram till.
    upprattad_av: vem på skolan som skrev en upprättad handling (namn eller roll)."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"id": id, "avsikt": avsikt, "allman_status": allman_status,
                "process_kod": process_kod, "riktning": riktning, "datum": datum,
                "avsandare": avsandare, "mottagare": mottagare, "beskrivning": beskrivning,
                "larm": larm}
        _audit(conn, "handling_klassa", args, _vem())
        from .service import begransade
        if id in begransade(conn):
            raise ValueError(f"handling {id} har begränsad behandling (artikel 18): AI-stödet ändrar den inte")
        klassa(conn, id, avsikt, allman_status, process_kod, riktning, datum,
               avsandare, mottagare, beskrivning,
               sekretess_lagrum or [], sekretess_falt or [],
               motivering, aktor=("AI", _vem()), larm=larm, sakerhet=sakerhet, upprattad_av=upprattad_av,
               handlingstyp=handlingstyp)
        if larm == "krankning":
            # Ett mejl om kränkning blir ett elevärende som elevhälsan kan ta direkt (användaren 2026-10-21).
            from .eht import elevarende_fran_larm
            try:
                aid = elevarende_fran_larm(conn, id)
            except Exception as e:  # noqa: BLE001 – handlingen är ordnad ändå; larmet går till rektorn som förut
                print(f"elevarende_fran_larm: {type(e).__name__}", file=sys.stderr)
                aid = None
            return {"id": id, "elevarende_id": aid}
        return {"id": id}
    finally:
        conn.close()


@mcp.tool(name="sok")
def tool_sok(fraga: str, filter: dict | None = None) -> list:
    """Sök bland diarieförda handlingar. Flera ord = någon av orden. +ord = måste finnas.
    -ord = utesluts. "exakt fras" = hela frasen. OCH/ELLER och () kan kombineras."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"fraga": fraga}
        if filter:
            args["filter"] = filter
        _audit(conn, "sok", args, _vem())
        # En handling med begränsad behandling (artikel 18) används inte av AI-stödet (användaren 2026-11-04).
        from .service import begransade
        begr = begransade(conn)
        return [x for x in sok(conn, fraga, filter) if not (isinstance(x, dict) and x.get("id") in begr)]
    finally:
        conn.close()


@mcp.tool(name="begaran_sok")
def tool_begaran_sok(begaran_id: int, fraga: str, sida: int = 1) -> dict:
    """Sök efter handlingarna i en begäran: en sida med 20 träffar, antalet, ärendets rubrik och ett utdrag ur texten.
    En registerbegäran (GDPR) söker också i ärendenas deltagare. Handlingar med begränsad behandling är inte med."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        _audit(conn, "begaran_sok", {"begaran_id": begaran_id, "fraga": fraga, "sida": sida}, _vem())
        from .service import begaran_sok
        typ = conn.execute("SELECT a.typ FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = ?",
                           (begaran_id,)).fetchone()
        if not typ:
            raise ValueError(f"begäran {begaran_id} finns inte")
        return begaran_sok(conn, fraga, {"med_deltagare": True} if typ[0] == "BEGARAN_GDPR" else None, max(1, sida))
    finally:
        conn.close()


@mcp.tool(name="arende_sok")
def tool_arende_sok(fraga: str) -> list:
    """Sök ärenden."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        _audit(conn, "arende_sok", {"fraga": fraga}, _vem())
        return arende_sok(conn, fraga)
    finally:
        conn.close()


# Ärenden skapas, handlingar kopplas och ärenden avslutas bara av människor, inte av AI-stödet.
# AI-stödet föreslår aldrig ärenden; registratorn skapar dem på ärendesidan.


@mcp.tool(name="begaran_skapa")
def tool_begaran_skapa(kalla_handling_id: int | None = None,
                       text: str = "", kanal: str = "MEJL",
                       typ: str = "TF") -> dict:
    """Föreslå att en handling är en TF- eller GDPR-begäran. Med Godkänna automatiskt av (standard) väntar förslaget
    på registratorn ({"forslag": typ}); på: begäran skapas ({"id", "arende_id"})."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"kanal": kanal, "typ": typ}
        if kalla_handling_id:
            args["kalla_handling_id"] = kalla_handling_id
        if text:
            args["text"] = text
        _audit(conn, "begaran_skapa", args, _vem())
        if not kalla_handling_id:
            return {"fel": "Ange handlingen som är begäran (kalla_handling_id)."}
        try:
            return begaran_fran_ai(conn, kalla_handling_id, text, typ, aktor=("AI", _vem()), kanal=kanal)
        except ValueError as e:
            return {"fel": str(e)}
    finally:
        conn.close()


@mcp.tool(name="begaran_foresla")
def tool_begaran_foresla(begaran_id: int, provning: list) -> dict:
    """Registrera träffar och bedömning per handling.

    Varje post i provning kan ha "skal" (varför handlingen matchar).
    AI:n föreslår aldrig; en människa beslutar alltid.
    """
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"begaran_id": begaran_id, "provning": provning}
        _audit(conn, "begaran_foresla", args, _vem())
        begaran_foresla(conn, begaran_id, provning, aktor=("AI", _vem()))
        return {"begaran_id": begaran_id}
    except (BegaranLast, ValueError, LookupError) as e:
        return {"fel": str(e)}
    finally:
        conn.close()


@mcp.tool(name="begaran_att_granska")
def tool_begaran_att_granska() -> list:
    """Handlingar som en person lade till i en öppen begäran och som AI:n inte har granskat. Kontrollera att varje
    handling hör till det som begärs, och leta efter uppgifter som ska maskas. Spara med begaran_handling_granskad."""
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        from .service import begaran_att_granska
        rader = begaran_att_granska(conn)
        if rader:
            _check_rate()
            _audit(conn, "begaran_att_granska", {}, _vem())
        return rader
    finally:
        conn.close()


@mcp.tool(name="begaran_handling_granskad")
def tool_begaran_handling_granskad(begaran_id: int, handling_id: int, passar: str, kommentar: str = "",
                                   lagrum: str | None = None, motivering: str | None = None) -> dict:
    """Spara granskningen av en tillagd handling. passar: JA, NEJ eller OSAKER (hör handlingen till det som begärs?).
    kommentar: kort skäl till personen. lagrum: om handlingen har känsliga uppgifter (bedömningen blir då DELVIS)."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        from .service import begaran_handling_granskad
        args = {"begaran_id": begaran_id, "handling_id": handling_id, "passar": passar, "lagrum": lagrum}
        _audit(conn, "begaran_handling_granskad", args, _vem())
        begaran_handling_granskad(conn, begaran_id, handling_id, passar, kommentar, lagrum or None, motivering,
                                  aktor=("AI", _vem()))
        return {"begaran_id": begaran_id, "handling_id": handling_id}
    finally:
        conn.close()


@mcp.tool(name="begaran_vantande")
def tool_begaran_vantande() -> list:
    """Listar begäranden som väntar på AI-förslag."""
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        rader = begaran_vantande(conn)
        if rader:
            _check_rate()
            _audit(conn, "begaran_vantande", {}, _vem())
        return rader
    finally:
        conn.close()


@mcp.tool(name="begaran_ai_klar")
def tool_begaran_ai_klar(begaran_id: int, sokord: list | None = None, fel: str | None = None,
                         ai_sokplatser: str | None = None,
                         onskad_form: str | None = None, sokande: str | None = None) -> dict:
    """Markera att AI:n gått igenom begäran. onskad_form: EPOST, PAPPER eller PA_STALLET om brevet säger hur personen vill få handlingarna.
    sokande: namnet personen skriver under med (sparas bara om fältet är tomt)."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"begaran_id": begaran_id}
        if sokord:
            args["sokord"] = sokord
        if fel:
            args["fel"] = fel
        if ai_sokplatser:
            args["ai_sokplatser"] = ai_sokplatser
        if onskad_form:
            args["onskad_form"] = onskad_form
        _audit(conn, "begaran_ai_klar", args, _vem())
        begaran_ai_klar(conn, begaran_id, sokord=sokord, fel=fel, ai_sokplatser=ai_sokplatser, aktor=("AI", _vem()),
                        onskad_form=onskad_form, sokande=sokande)
        return {"begaran_id": begaran_id}
    finally:
        conn.close()


@mcp.tool(name="tjanst_vantande")
def tool_tjanst_vantande() -> list:
    """Personal som ber om uppgifter för sitt arbete och väntar på AI-stödets förslag (TJ13): vad, varför, uppdraget
    och ärendenumret. Ingen e-postadress. Kandidaterna: tjanst_kandidater."""
    from .tjanst import vantar_pa_ai
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        rader = vantar_pa_ai(conn)
        if rader:
            _check_rate()
            _audit(conn, "tjanst_vantande", {}, _vem())
        return rader
    finally:
        conn.close()


@mcp.tool(name="tjanst_kandidater")
def tool_tjanst_kandidater(tjanstebegaran_id: int, personer: list | None = None, sokord: list | None = None) -> dict:
    """Kandidaterna för en tjänstebegäran (TJ20–TJ24). personer: [{namn, klass}] som de står i begäran. Servern
    kopplar namnen till elever och tar fram handlingarna som gäller dem, med styrka (STARK, AMNE, ANNAN, OSAKER),
    koppling och utdrag. sokord används bara när begäran inte gäller någon elev eller något ärende."""
    from .tjanst import kandidater
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        _audit(conn, "tjanst_kandidater", {"tjanstebegaran_id": tjanstebegaran_id, "antal_namn": len(personer or []),
                                            "sokord": [str(s)[:50] for s in (sokord or [])][:5]}, _vem())
        return kandidater(conn, tjanstebegaran_id, personer, sokord)
    finally:
        conn.close()


@mcp.tool(name="tjanst_ai_klar")
def tool_tjanst_ai_klar(tjanstebegaran_id: int, sokord: list | None = None, val: list | None = None,
                        fel: str | None = None, personer: list | None = None, kommentar: str | None = None,
                        avsla: bool = False) -> dict:
    """Förslaget för en tjänstebegäran (TJ14, TJ25, TJ28, TJ29). Samma personer och sokord som till tjanst_kandidater.
    val: [{handling_id, lamna (true/false), skal (kort, inga namn)}]. kommentar: kort, till den som prövar, när något är
    oklart. avsla: true när AI-stödet föreslår nej; då kryssas inget i. Servern prövar svaret mot kandidaterna. Lämnar
    aldrig ut något: en människa godkänner."""
    from .tjanst import ai_klar
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        _audit(conn, "tjanst_ai_klar", {"tjanstebegaran_id": tjanstebegaran_id, "antal": len(val or []),
                                        "fel": bool(fel), "avsla": bool(avsla)}, _vem())
        return {"tjanstebegaran_id": tjanstebegaran_id,
                "antal": ai_klar(conn, tjanstebegaran_id, sokord=sokord, val=val, fel=fel, personer=personer,
                                 kommentar=kommentar, avsla=avsla)}
    finally:
        conn.close()


@mcp.tool(name="maskning_foresla")
def tool_maskning_foresla(fil_id: int, rutor: list) -> dict:
    """Föreslå maskning. Varje ruta: {text, lagrum} (servern hittar texten som hela ord på alla sidor), {text, lagrum, sida} (sida räknas från 0) eller {text, lagrum, hela_ord: false} (också en del av ett ord). Koordinater {sida,x0,y0,x1,y1,lagrum} går också."""
    _check_rate()
    from .store import get_store
    store = get_store()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"fil_id": fil_id, "rutor": rutor}
        _audit(conn, "maskning_foresla", args, _vem())
        from .service import begransade
        fil = conn.execute("SELECT handling_id FROM fil WHERE id = ?", (fil_id,)).fetchone()
        if fil and fil["handling_id"] in begransade(conn):
            raise ValueError(f"handling {fil['handling_id']} har begränsad behandling (artikel 18): AI-stödet använder den inte")
        maskning_foresla(conn, fil_id, rutor, aktor=("AI", _vem()), store=store)
        return {"fil_id": fil_id}
    finally:
        conn.close()


@mcp.tool(name="maskning_visa")
def tool_maskning_visa(fil_id: int, rutor: list) -> dict:
    """Visa hur en maskning blir, utan att spara något. Varje ruta: {text, hela_ord} (hela_ord false = också en del av
    ett ord, ned till enskilda tecken), {text, hela_ord, sida} eller {sida, x0, y0, x1, y1}. Svarar med numrerade
    träffar, texter som inte hittades, texten som går att läsa efter maskningen och en bild per sida (PNG, base64)."""
    _check_rate()
    from .redact import visa
    from .service import begransade
    from .store import get_store
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        _audit(conn, "maskning_visa", {"fil_id": fil_id, "rutor": rutor}, _vem())
        fil = conn.execute("SELECT sha256, handling_id, mime FROM fil WHERE id = ?", (fil_id,)).fetchone()
        if not fil or fil["mime"] != "application/pdf":
            raise ValueError(f"fil {fil_id} finns inte eller är ingen PDF")
        if fil["handling_id"] in begransade(conn):
            raise ValueError(f"handling {fil['handling_id']} har begränsad behandling (artikel 18): AI-stödet använder den inte")
        return visa(get_store().read(fil["sha256"]), rutor)
    finally:
        conn.close()


@mcp.tool(name="utkast_skapa")
def tool_utkast_skapa(typ: str, arende_id: int, text: str) -> dict:
    """Skapa utkast till beslut, svar, fråga eller beskrivning."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"typ": typ, "arende_id": arende_id, "text": text}
        _audit(conn, "utkast_skapa", args, _vem())
        utkast_skapa(conn, typ, arende_id, text, aktor=("AI", _vem()))
        return {"typ": typ}
    finally:
        conn.close()


@mcp.tool(name="rattelse_foresla")
def tool_rattelse_foresla(handling_id: int, falt: str,
                          nytt_varde: str, orsak: str) -> dict:
    """Föreslå en rättelse."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"handling_id": handling_id, "falt": falt,
                "nytt_varde": nytt_varde, "orsak": orsak}
        _audit(conn, "rattelse_foresla", args, _vem())
        rattelse_foresla(conn, handling_id, falt, nytt_varde, orsak,
                        aktor=("AI", _vem()))
        return {"handling_id": handling_id}
    finally:
        conn.close()


@mcp.tool(name="sekretess_att_prova")
def tool_sekretess_att_prova(max_antal: int = 10) -> list:
    """Listar handlingar som AI:n bör pröva för sekretess."""
    conn = connect(_get_db_path())
    try:
        ids = sekretess_att_prova(conn, max_antal=max_antal)
        if ids:
            _check_rate()
            _audit(conn, "sekretess_att_prova", {"max_antal": max_antal}, _vem())
        return ids
    finally:
        conn.close()


@mcp.tool(name="sekretess_forslag_spara")
def tool_sekretess_forslag_spara(id: int, lagrum: list, falt: list,
                                motivering: str) -> dict:
    """Spara AI:s sekretessförslag för en handling."""
    _check_rate()
    conn = connect(_get_db_path())
    try:
        args = {"id": id, "lagrum": lagrum, "falt": falt,
                "motivering": motivering}
        _audit(conn, "sekretess_forslag_spara", args, _vem())
        resultat = sekretess_forslag_spara(conn, id, lagrum, falt,
                                           motivering, aktor=("AI", _vem()))
        return {"id": id, "resultat": resultat}
    finally:
        conn.close()

@mcp.tool(name="gallring_foresla")
def tool_gallring_foresla(handling_ids: list) -> dict:
    """Föreslå gallring."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"handling_ids": handling_ids}
        _audit(conn, "gallring_foresla", args, _vem())
        gallring_foresla(conn, handling_ids, aktor=("AI", _vem()))
        return {"handling_ids": handling_ids}
    finally:
        conn.close()


@mcp.tool(name="notifiera")
def tool_notifiera(roll: str, handling_id: int, skal: str) -> dict:
    """Skicka ett internt larm."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"roll": roll, "handling_id": handling_id, "skal": skal}
        _audit(conn, "notifiera", args, _vem())
        notifiera(conn, roll, handling_id, skal, aktor=("AI", _vem()))
        return {"roll": roll}
    finally:
        conn.close()


@mcp.tool(name="mall_sok")
def tool_mall_sok(fraga: str | None = None, kategori: str | None = None, tagg: str | None = None) -> list:
    """Sök mallar efter fråga, kategori eller tagg."""
    _check_rate()
    from .katalog import ladda_mallar
    mallar = ladda_mallar()
    
    results = []
    for mall in mallar.values():
        match = False
        if fraga:
            # Sök i titel, text och beskrivning
            search_text = f"{mall['titel']} {mall['text']} {mall.get('nar_anvands', '')}".lower()
            if fraga.lower() in search_text:
                match = True
        if kategori and mall.get("kategori") == kategori:
            match = True
        if tagg and tagg in mall.get("taggar", []):
            match = True
        
        if match:
            results.append({
                "id": mall["id"],
                "titel": mall["titel"],
                "kategori": mall.get("kategori", ""),
                "taggar": mall.get("taggar", []),
                "variabler": mall.get("variabler", []),
                "nar_anvands": mall.get("nar_anvands", ""),
            })
    
    return results[:20]


@mcp.tool(name="mall_hamta")
def tool_mall_hamta(id: str, variabler: dict | None = None) -> dict:
    """Hämta en mall och fyll i variabler."""
    _check_rate()
    from .katalog import ladda_mallar
    mallar = ladda_mallar()
    
    if id not in mallar:
        return {"fel": f"mall {id} finns inte"}
    
    mall = mallar[id]
    text = mall["text"]
    
    # Fyll i variabler
    missing = []
    for var, val in (variabler or {}).items():
        text = text.replace(f"{{{{{var}}}}}", str(val))
    
    # Kontrollera om det finns ofyllda variabler
    remaining = re.findall(r"\{\{(\w+)\}\}", text)
    if remaining:
        missing = list(set(remaining))
    
    return {
        "id": id,
        "titel": mall["titel"],
        "text": text,
        "saknade_variabler": missing,
    }


@mcp.tool(name="prejudikat_sok")
def tool_prejudikat_sok(handling_id: int | None = None, text: str | None = None) -> list:
    """Sök efter tidigare granskade handlingar som few-shot-exempel."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        from .service import prejudikat_sok as prejudikat_sok_svc
        results = prejudikat_sok_svc(conn, handling_id, text)
        return results
    finally:
        conn.close()


@mcp.tool(name="klassa_kontrollera")
def tool_klassa_kontrollera(id: int, avsikt: str, allman_status: str,
                            process_kod: str, riktning: str, datum: str,
                            avsandare: str, mottagare: str, beskrivning: str,
                            sekretess_lagrum: list | None = None,
                            sekretess_falt: list | None = None,
                            motivering: str | None = None, larm: str | None = None,
                            sakerhet: dict | None = None, upprattad_av: str | None = None,
                         handlingstyp: str | None = None) -> dict:
    """Torkörning av klassa - returnerar fel utan att skriva. (sakerhet tas emot men påverkar inte kontrollen.)"""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"id": id, "avsikt": avsikt, "allman_status": allman_status,
                "process_kod": process_kod, "riktning": riktning, "datum": datum,
                "avsandare": avsandare, "mottagare": mottagare, "beskrivning": beskrivning,
                "larm": larm}
        _audit(conn, "klassa_kontrollera", args, _vem())
        from .service import klassa_kontrollera as klassa_kontrollera_svc
        fel = klassa_kontrollera_svc(conn, id, avsikt, allman_status, process_kod,
                                      riktning, datum, avsandare, mottagare, beskrivning,
                                      sekretess_lagrum or [], sekretess_falt or [],
                                      motivering, larm=larm)
        return {"fel": fel, "ok": len(fel) == 0}
    finally:
        conn.close()


@mcp.tool(name="tagg_lista")
def tool_tagg_lista(facett: str | None = None) -> list:
    """Listar godkända taggar, filtrerade på facett om önskat."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        from .service import tagg_lista as tagg_lista_svc
        return tagg_lista_svc(conn, facett)
    finally:
        conn.close()


@mcp.tool(name="tagg_satt")
def tool_tagg_satt(handling_id: int, taggar: list) -> dict:
    """Sätt taggar på en handling. Endast godkända taggar tillåts."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"handling_id": handling_id, "taggar": taggar}
        _audit(conn, "tagg_satt", args, _vem())
        from .service import tagg_satt as tagg_satt_svc
        tagg_satt_svc(conn, handling_id, taggar, aktor=("AI", _vem()))
        return {"handling_id": handling_id, "taggar": taggar}
    finally:
        conn.close()


@mcp.tool(name="tagg_foresla")
def tool_tagg_foresla(namn: str, facett: str, motivering: str, handling_id: int | None = None) -> dict:
    """Föreslå ny tagg. Skapas som ogodkänd. Ange handling_id för handlingen som behöver taggen: den får taggen när
    registratorn godkänner den."""
    _check_rate()
    conn = connect(_get_db_path())  # auth done in AuthMiddleware
    try:
        args = {"namn": namn, "facett": facett, "motivering": motivering, "handling_id": handling_id}
        _audit(conn, "tagg_foresla", args, _vem())
        from .service import tagg_foresla as tagg_foresla_svc
        return tagg_foresla_svc(conn, namn, facett, motivering, aktor=("AI", _vem()), handling_id=handling_id)
    finally:
        conn.close()


@mcp.tool(name="ocr_vantande")
def tool_ocr_vantande() -> list:
    """Returnerar filer som behöver OCR (bild eller skannad PDF utan text)."""
    from .store import get_store
    from . import ocr
    store = get_store()
    conn = connect(_get_db_path())
    try:
        _puls(conn)
        rader = ocr.vantande(conn, store, max_filer=1)
        if rader:
            _check_rate()
            _audit(conn, "ocr_vantande", {}, _vem())
        return rader
    finally:
        conn.close()


@mcp.tool(name="ocr_spara")
def tool_ocr_spara(fil_id: int, text: str) -> dict:
    """Spara OCR-resultat som ny derivat-fil (roll OCR)."""
    _check_rate()
    from .store import get_store
    from . import ocr
    store = get_store()
    conn = connect(_get_db_path())
    try:
        args = {"fil_id": fil_id, "tecken": len(text or "")}  # aldrig texten i loggen: den kan innehålla personuppgifter
        _audit(conn, "ocr_spara", args, _vem())
        ocr.spara(conn, store, fil_id, text)
        return {"ok": True}
    except ValueError as e:
        return {"fel": str(e)}
    finally:
        conn.close()


# ============================================================
# Entrypoint
# ============================================================

def lyssna_pa():
    """Adressen som servern lyssnar på (DIARIUM_MCP_HOST, standard 127.0.0.1). En annan adress behövs bara när en
    extern agent ska komma in genom en proxy; brandväggen släpper då bara in proxyn (D2c)."""
    return os.environ.get("DIARIUM_MCP_HOST") or "127.0.0.1"


def bygg_app():
    """MCP-appen med nyckelkontrollen. Värdnamnen i DIARIUM_MCP_NAMN (kommaseparerade) får stå i Host, utöver
    127.0.0.1 och localhost: bakom en proxy står skolans namn där (D2c). Andra namn ger 421."""
    from mcp.server.transport_security import TransportSecuritySettings
    namn = [n.strip() for n in os.environ.get("DIARIUM_MCP_NAMN", "").split(",") if n.strip()]
    mcp.settings.transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["127.0.0.1:*", "localhost:*", "[::1]:*"] + [v for n in namn for v in (n, f"{n}:*")],
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"])
    return AuthMiddleware(mcp.streamable_http_app())


def main(argv=None):
    """Kör MCP-servern."""
    import argparse
    argparse.ArgumentParser(
        prog="diarium-mcp",
        description="MCP-servern för AI-stödet, på DIARIUM_MCP_HOST:DIARIUM_MCP_PORT (standard 127.0.0.1:8765). "
                    "Kräver MCP-nyckeln från diarium-init (Authorization: Bearer). Databasen är DIARIUM_DB.").parse_args(argv)
    import uvicorn
    from .loggtid import tidsstampla
    tidsstampla()  # före uvicorn.run, så att också uvicorns loggrader får tiden
    uvicorn.run(bygg_app(), host=lyssna_pa(), port=int(os.environ.get("DIARIUM_MCP_PORT", "8765")))


from .katalog import ladda_wiki, wiki_sok


@mcp.tool(name="sakerhetskopia_status")
def tool_sakerhetskopia_status() -> dict:
    """Läget för säkerhetskopian: senaste kopia, uppladdning, provläsning, varningar, nästa kopia och pågående jobb."""
    _check_rate()
    conn = connect(_get_db_path())
    try:
        args = {}
        _audit(conn, "sakerhetskopia_status", args, _vem())
        return backup.oversikt_json(conn)
    finally:
        conn.close()


@mcp.tool(name="sakerhetskopia_starta")
def tool_sakerhetskopia_starta(typ: str, ar: int | None = None, krypterad: bool = True) -> dict:
    """Starta ett jobb: kopia, provläsning, export, arkivpaket eller molntest. Rensning och återställning kräver godkännande från en människa (se sakerhetskopia_aterstall)."""
    _check_rate()
    tillatna = {"KOPIA", "PROVLAS", "EXPORT", "EARKIV", "TESTA_MOLN"}
    if typ not in tillatna and typ != "RENSA":
        raise ValueError("Det jobbet får AI:n inte starta. Återställning har ett eget verktyg: sakerhetskopia_aterstall.")
    conn = connect(_get_db_path())
    try:
        args = {"typ": typ, "krypterad": krypterad, "ar": ar}
        _audit(conn, "sakerhetskopia_starta", args, _vem())
        if typ == "RENSA":
            # Rensning kräver godkännande.
            from .godkannande import begar
            return begar(conn, "RENSA", {}, "Rensning enligt schemat för hur länge kopiorna sparas.", skapad_av=_vem())
        jobargs = {}
        if typ == "EXPORT":
            jobargs = {"krypterad": krypterad}
        elif typ == "EARKIV":
            jobargs = {"ar": ar, "pdfa": True}
        jid = backup.starta_jobb(
            _get_db_path(),
            os.environ.get("DIARIUM_STORE", "data/objects"),
            typ,
            jobargs,
            startad_av="AI",
            vanta=os.environ.get("DIARIUM_JOBB_SYNKRONT") == "1")
        job = backup.jobb(conn, jid)
        return {"jobb_id": jid, "status": job["status"], "sida": "/sakerhetskopia"}
    finally:
        conn.close()


@mcp.tool(name="sakerhetskopia_jobb")
def tool_sakerhetskopia_jobb(id: int) -> dict:
    """Hämta detaljer för ett jobb: status, när det startade, resultat eller fel."""
    _check_rate()
    conn = connect(_get_db_path())
    try:
        args = {"id": id}
        _audit(conn, "sakerhetskopia_jobb", args, _vem())
        job = backup.jobb(conn, id)
        if job is None:
            raise ValueError("Jobbet finns inte.")
        return job
    finally:
        conn.close()
@mcp.tool(name="sakerhetskopia_lista")
def tool_sakerhetskopia_lista() -> dict:
    """Lista kopior, exporter, nycklar och inställningar. Använd för att välja vilken kopia som ska återställas eller vilket paket som ska bort."""
    _check_rate()
    conn = connect(_get_db_path())
    try:
        _audit(conn, "sakerhetskopia_lista", {}, _vem())
        installningar = backup.installningar(conn)
        installningar_ut = {}
        for k, v in installningar.items():
            installningar_ut[k] = {"varde": v["varde"], "kalla": v["kalla"], "etikett": backup.NYCKLAR[k][2]}
        kopior = backup.kopior(conn)
        kopior_ut = []
        for k in kopior:
            kopior_ut.append({"namn": k["namn"], "typ": k["typ"], "tid": k["tid"], "storlek": k["storlek"], "ok": k["ok"]})
        exporter_ut = []
        for e in backup.exporter(conn):
            exporter_ut.append({"namn": e["namn"], "typ": e["typ"], "tid": e["tid"], "storlek": e["storlek"]})
        return {
            "kopior": kopior_ut,
            "exporter": exporter_ut,
            "nycklar": backup.gpg_nycklar(),
            "molnmal": backup.rclone_mal(),
            "installningar": installningar_ut
        }
    finally:
        conn.close()


@mcp.tool(name="sakerhetskopia_andra_installning")
def tool_sakerhetskopia_andra_installning(nyckel: str, varde: str, skal: str) -> dict:
    """Föreslå en ändring av en inställning. Ändringen görs först när systemadminen godkänner den på sidan Säkerhetskopia. skal: varför ändringen behövs, så att systemadminen kan pröva förslaget."""
    _check_rate()
    conn = connect(_get_db_path())
    try:
        args = {"nyckel": nyckel, "varde": varde, "skal": skal}
        _audit(conn, "sakerhetskopia_andra_installning", args, _vem())
        from .godkannande import begar
        return begar(conn, "INSTALLNING", {"nyckel": nyckel, "varde": varde}, skal, skapad_av=_vem())
    finally:
        conn.close()


@mcp.tool(name="sakerhetskopia_lagg_till_nyckel")
def tool_sakerhetskopia_lagg_till_nyckel(text: str, skal: str) -> dict:
    """Föreslå att en ny publik GPG-nyckel läggs till på servern. Nyckeln läggs till först när systemadminen godkänner den på sidan Säkerhetskopia. skal: varför nyckeln behövs."""
    _check_rate()
    conn = connect(_get_db_path())
    try:
        args = {"text": text, "skal": skal}
        _audit(conn, "sakerhetskopia_lagg_till_nyckel", {"skal": skal}, _vem())
        from .godkannande import begar
        return begar(conn, "NYCKEL", {"text": text}, skal, skapad_av=_vem())
    finally:
        conn.close()


@mcp.tool(name="sakerhetskopia_aterstall")
def tool_sakerhetskopia_aterstall(kopia: str, skal: str) -> dict:
    """Föreslå att diariet återställs från en säkerhetskopia. Återställningen görs först när systemadminen godkänner den på sidan Säkerhetskopia och skriver ÅTERSTÄLL. skal: varför återställning behövs."""
    _check_rate()
    conn = connect(_get_db_path())
    try:
        args = {"kopia": kopia, "skal": skal}
        _audit(conn, "sakerhetskopia_aterstall", args, _vem())
        from .godkannande import begar
        return begar(conn, "ATERSTALL", {"kopia": kopia}, skal, skapad_av=_vem())
    finally:
        conn.close()


@mcp.tool(name="sakerhetskopia_ta_bort_paket")
def tool_sakerhetskopia_ta_bort_paket(namn: str, skal: str) -> dict:
    """Föreslå att en export eller ett arkivpaket tas bort. Paketet tas bort först när systemadminen godkänner det på sidan Säkerhetskopia. skal: varför paketet ska bort."""
    _check_rate()
    conn = connect(_get_db_path())
    try:
        args = {"namn": namn, "skal": skal}
        _audit(conn, "sakerhetskopia_ta_bort_paket", args, _vem())
        from .godkannande import begar
        return begar(conn, "TA_BORT", {"namn": namn}, skal, skapad_av=_vem())
    finally:
        conn.close()


@mcp.tool(name="sakerhetskopia_godkannande")
def tool_sakerhetskopia_godkannande(id: int) -> dict:
    """Hämta status för ett godkännande (VANTAR, UTFORD, AVSLAGEN, FEL)."""
    _check_rate()
    conn = connect(_get_db_path())
    try:
        _audit(conn, "sakerhetskopia_godkannande", {"id": id}, _vem())
        from .godkannande import hamta
        g = hamta(conn, id)
        if g is None:
            raise ValueError("Förslaget finns inte.")
        # Ta bort nyckelmaterial ur svaret.
        if g["args"] and "text" in g["args"]:
            g["args"] = {k: v for k, v in g["args"].items() if k != "text"}
        # Lägg till jobbstatus om det finns.
        if g["resultat"] and "jobb_id" in g["resultat"]:
            j = backup.jobb(conn, g["resultat"]["jobb_id"])
            g["jobb"] = {"status": j["status"], "steg": j.get("steg")} if j else None
        return g
    finally:
        conn.close()



@mcp.tool(name="klagomal_muntligt_yttrande")
def tool_klagomal_muntligt_yttrande(arende_id: int, text: str) -> dict:
    """Anteckna rektorns muntliga yttrande i ett klagomål till huvudman (skollagen 4 kap. 8 §).
    Kräver att styrelsen har begärt yttrande och att yttrandet inte redan är lämnat.
    Skriv inga personnamn i texten."""
    _check_rate()
    conn = connect(_get_db_path())
    try:
        from . import klagomal
        _audit(conn, "klagomal_muntligt_yttrande", {"arende_id": arende_id, "langd": len(text or "")}, _vem())
        if not klagomal.finns(conn, arende_id):
            raise ValueError("Klagomålet finns inte.")
        rad = conn.execute("SELECT status FROM arende WHERE id = ?", (arende_id,)).fetchone()
        if rad and rad["status"] == "AVSLUTAD":
            raise ValueError("Ärendet är avslutat.")
        k = klagomal.yttrande_inkommet(conn, arende_id, aktor=("AI", _vem()), text=text, muntligt=True)
        return {
            "ok": True,
            "arende_id": arende_id,
            "yttrande_at": k["yttrande_at"],
            "muntligt": True,
        }
    finally:
        conn.close()


@mcp.tool(name="wiki_sok")
def tool_wiki_sok(fraga: str) -> list:
    """Sök i lagwikin. Ger id, titel, utdrag och länk. Hela sidan finns som resursen wiki://{id}."""
    traffar = wiki_sok(fraga)
    return [{"id": t["id"], "titel": t["titel"], "utdrag": t["utdrag"], "lank": t["lank"]} for t in traffar]


@mcp.resource("wiki://{id}")
def wiki_resurs(id: str) -> str:
    """Hämta en lagwikisida."""
    sidor = ladda_wiki()
    if id not in sidor:
        return "wiki-sidan finns inte"
    return sidor[id]["text"]
