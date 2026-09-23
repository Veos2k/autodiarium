"""MCP-server för AI-agent.

15 verktyg + 5 resurser enligt design doc.
Streamable HTTP, bound to 127.0.0.1.
"""
import json
import hashlib
import hmac
import time
import os

from mcp.server.fastmcp import FastMCP

from .db import connect
from .service import (
    inkorg_lista, handling_hamta, klassa, sok, arende_sok,
    arende_skapa, handling_koppla, arende_avsluta,
    begaran_skapa, begaran_foresla, maskning_foresla,
    utkast_skapa, rattelse_foresla, gallra, notifiera,
    gallring_foresla, stockholm_now
)
from .katalog import (
    MANUAL_TEXT, MANUAL_VERSION, LAGRUM, IHP, MALLAR, CONFIG
)

mcp = FastMCP("diarium", host="127.0.0.1", port=8765)

# Rate limiter (ponytail: per-process counter)
_rate_window_start = time.time()
_rate_count = 0
RATE_LIMIT = 60  # per minute


def _check_rate():
    global _rate_window_start, _rate_count
    now = time.time()
    if now - _rate_window_start > 60:
        _rate_window_start = now
        _rate_count = 0
    _rate_count += 1
    if _rate_count > RATE_LIMIT:
        raise ValueError("rate limit exceeded")


def _get_db_path():
    """Hämta DB-sökväg."""
    path = os.environ.get("DIARIUM_DB", "data/diarium.db")
    if not os.path.isabs(path):
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def _get_llm_modell(conn):
    """Hämta LLM-modell från installning."""
    row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'llm_modell'").fetchone()
    return row["varde"] if row else "okand"


def _audit(conn, tool, args, token_id):
    """Logga verktygsanrop i audit_logg."""
    from .db import logg
    args_json = json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
    args_hash = hashlib.sha256(args_json.encode("utf-8")).hexdigest()
    modell = _get_llm_modell(conn)
    with conn:
        logg(conn, "AI", "CALL", tool, None,
             efter=f"args_hash={args_hash[:16]}",
             kanal=f"mcp:{tool}",
             aktor_id=token_id,
             modell=modell,
             manual_version=MANUAL_VERSION)


def get_conn(token):
    """Hämta db-connection efter auth."""
    conn = connect(_get_db_path())
    row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'mcp_token'").fetchone()
    if not row:
        conn.close()
        raise ValueError("mcp_token not configured")
    stored_hash = row["varde"]
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(stored_hash, token_hash):
        conn.close()
        raise ValueError("invalid token")
    return conn


def _token_from_request(request):
    """Extrahera token från Authorization header."""
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:]
    return None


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
        headers = dict(scope.get("headers", []))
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

        # Verify token
        conn = None
        try:
            conn = connect(_get_db_path())
            row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'mcp_token'").fetchone()
            if not row:
                await self._send_401(send, "mcp_token not configured")
                return
            stored_hash = row["varde"]
            token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            if not hmac.compare_digest(stored_hash, token_hash):
                await self._send_401(send, "invalid token")
                return
        finally:
            if conn:
                conn.close()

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
    return json.dumps(LAGRUM, ensure_ascii=False, indent=2)


@mcp.resource("manual://ihp")
def manual_ihp():
    return json.dumps(IHP, ensure_ascii=False, indent=2)


@mcp.resource("manual://mallar")
def manual_mallar():
    return MALLAR


@mcp.resource("config://lage")
def config_lage():
    return json.dumps(CONFIG, ensure_ascii=False, indent=2)


# ============================================================
# 15 VERKTYG
# ============================================================

@mcp.tool(name="inkorg_lista")
def tool_inkorg_lista(token: str) -> list:
    """Listar obearbetade intag."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "inkorg_lista", {}, "AI")
        return inkorg_lista(conn)
    finally:
        conn.close()


@mcp.tool(name="handling_hamta")
def tool_handling_hamta(token: str, id: int) -> dict:
    """Returnerar metadata för en handling."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "handling_hamta", {"id": id}, "AI")
        return handling_hamta(conn, id)
    finally:
        conn.close()


@mcp.tool(name="handling_klassa")
def tool_handling_klassa(token: str, id: int, avsikt: str, allman_status: str,
                         process_kod: str, riktning: str, datum: str,
                         avsandare: str, mottagare: str, beskrivning: str,
                         sekretess_lagrum: list = None,
                         sekretess_falt: list = None,
                         motivering: str = None) -> dict:
    """Ordna en handling."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"id": id, "avsikt": avsikt, "allman_status": allman_status,
                "process_kod": process_kod, "riktning": riktning, "datum": datum,
                "avsandare": avsandare, "mottagare": mottagare, "beskrivning": beskrivning}
        _audit(conn, "handling_klassa", args, "AI")
        klassa(conn, id, avsikt, allman_status, process_kod, riktning, datum,
               avsandare, mottagare, beskrivning,
               sekretess_lagrum or [], sekretess_falt or [],
               motivering, aktor=("AI", "AI"))
        return {"id": id}
    finally:
        conn.close()


@mcp.tool(name="sok")
def tool_sok(token: str, fraga: str, filter: dict = None) -> list:
    """Fulltext och semantisk sökning."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"fraga": fraga}
        if filter:
            args["filter"] = filter
        _audit(conn, "sok", args, "AI")
        return sok(conn, fraga, filter)
    finally:
        conn.close()


@mcp.tool(name="arende_sok")
def tool_arende_sok(token: str, fraga: str) -> list:
    """Sök ärenden."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "arende_sok", {"fraga": fraga}, "AI")
        return arende_sok(conn, fraga)
    finally:
        conn.close()


@mcp.tool(name="arende_skapa")
def tool_arendeskapa(token: str, rubrik: str, typ: str = "ARENDE",
                      process_kod: str = None) -> dict:
    """Skapa nytt ärende."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"rubrik": rubrik, "typ": typ}
        if process_kod:
            args["process_kod"] = process_kod
        _audit(conn, "arende_skapa", args, "AI")
        aid = arende_skapa(conn, rubrik, typ, process_kod, aktor=("AI", "AI"))
        return {"id": aid}
    finally:
        conn.close()


@mcp.tool(name="handling_koppla")
def tool_handling_koppla(token: str, handling_id: int, arende_id: int) -> dict:
    """Koppla en handling till ett ärende."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"handling_id": handling_id, "arende_id": arende_id}
        _audit(conn, "handling_koppla", args, "AI")
        handling_koppla(conn, handling_id, arende_id, aktor=("AI", "AI"))
        return {"handling_id": handling_id, "arende_id": arende_id}
    finally:
        conn.close()


@mcp.tool(name="arende_avsluta")
def tool_arendavsluta(token: str, id: int, motivering: str) -> dict:
    """Avsluta ett ärende."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"id": id, "motivering": motivering}
        _audit(conn, "arende_avsluta", args, "AI")
        arende_avsluta(conn, id, motivering, aktor=("AI", "AI"))
        return {"id": id}
    finally:
        conn.close()


@mcp.tool(name="begaran_skapa")
def tool_begaran_skapa(token: str, kalla_handling_id: int = None,
                       text: str = "", kanal: str = "MEJL",
                       typ: str = "TF") -> dict:
    """Starta en TF- eller GDPR-begäran."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"kanal": kanal, "typ": typ}
        if kalla_handling_id:
            args["kalla_handling_id"] = kalla_handling_id
        if text:
            args["text"] = text
        _audit(conn, "begaran_skapa", args, "AI")
        bid, aid = begaran_skapa(conn, kalla_handling_id, text, kanal, typ,
                                aktor=("AI", "AI"))
        return {"id": bid, "arende_id": aid}
    finally:
        conn.close()


@mcp.tool(name="begaran_foresla")
def tool_begaran_foresla(token: str, begaran_id: int, provning: list) -> dict:
    """Registrera träffar och bedömning per handling."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"begaran_id": begaran_id, "provning": provning}
        _audit(conn, "begaran_foresla", args, "AI")
        begaran_foresla(conn, begaran_id, provning, aktor=("AI", "AI"))
        return {"begaran_id": begaran_id}
    finally:
        conn.close()


@mcp.tool(name="maskning_foresla")
def tool_maskning_foresla(token: str, fil_id: int, rutor: list) -> dict:
    """Lägg in maskningsförslag."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"fil_id": fil_id, "rutor": rutor}
        _audit(conn, "maskning_foresla", args, "AI")
        maskning_foresla(conn, fil_id, rutor, aktor=("AI", "AI"))
        return {"fil_id": fil_id}
    finally:
        conn.close()


@mcp.tool(name="utkast_skapa")
def tool_utkast_skapa(token: str, typ: str, arende_id: int, text: str) -> dict:
    """Skapa utkast till beslut, svar, fråga eller beskrivning."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"typ": typ, "arende_id": arende_id, "text": text}
        _audit(conn, "utkast_skapa", args, "AI")
        utkast_skapa(conn, typ, arende_id, text, aktor=("AI", "AI"))
        return {"typ": typ}
    finally:
        conn.close()


@mcp.tool(name="rattelse_foresla")
def tool_rattelse_foresla(token: str, handling_id: int, falt: str,
                          nytt_varde: str, orsak: str) -> dict:
    """Föreslå en rättelse."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"handling_id": handling_id, "falt": falt,
                "nytt_varde": nytt_varde, "orsak": orsak}
        _audit(conn, "rattelse_foresla", args, "AI")
        rattelse_foresla(conn, handling_id, falt, nytt_varde, orsak,
                        aktor=("AI", "AI"))
        return {"handling_id": handling_id}
    finally:
        conn.close()


@mcp.tool(name="gallring_foresla")
def tool_gallring_foresla(token: str, handling_ids: list) -> dict:
    """Föreslå gallring."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"handling_ids": handling_ids}
        _audit(conn, "gallring_foresla", args, "AI")
        gallring_foresla(conn, handling_ids, aktor=("AI", "AI"))
        return {"handling_ids": handling_ids}
    finally:
        conn.close()


@mcp.tool(name="notifiera")
def tool_notifiera(token: str, roll: str, handling_id: int, skal: str) -> dict:
    """Skicka ett internt larm."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"roll": roll, "handling_id": handling_id, "skal": skal}
        _audit(conn, "notifiera", args, "AI")
        notifiera(conn, roll, handling_id, skal, aktor=("AI", "AI"))
        return {"roll": roll}
    finally:
        conn.close()


# ============================================================
# Entrypoint
# ============================================================

def main():
    """Kör MCP-servern."""
    import uvicorn
    app = AuthMiddleware(mcp.streamable_http_app())
    uvicorn.run(app, host="127.0.0.1", port=8765)
