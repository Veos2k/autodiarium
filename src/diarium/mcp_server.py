"""MCP-server för AI-agent.

15 verktyg + 5 resurser enligt design doc.
Streamable HTTP, bound to 127.0.0.1.
"""
import json
import hashlib
import time
import os

from mcp.server.fastmcp import FastMCP

from .db import connect
from .service import (
    inkorg_lista, handling_hamta, klassa, sok, arende_sok,
    arende_skapa, handling_koppla, arende_avsluta,
    begaran_skapa, begaran_foresla, maskning_foresla,
    utkast_skapa, rattelse_foresla, gallra, notifiera,
    stockholm_now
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


def _audit(conn, tool, args, token_id, modell):
    """Logga verktygsanrop i audit_logg."""
    from .db import logg
    args_json = json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
    args_hash = hashlib.sha256(args_json.encode("utf-8")).hexdigest()
    with conn:
        logg(conn, "AI", "CALL", tool, None,
             efter=f"args_hash={args_hash[:16]}",
             kanal=f"mcp:{tool}",
             aktor_id=token_id,
             modell=modell,
             manual_version=MANUAL_VERSION)


def get_conn(token):
    """Hämta db-connection efter auth."""
    # ponytail: simple bearer token check against installning
    conn = connect(os.environ.get("DIARIUM_DB", "/home/villjam/projects/autodiarium/diarium.db"))
    row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'mcp_token'").fetchone()
    if not row:
        conn.close()
        raise ValueError("mcp_token not configured")
    stored_hash = row["varde"]
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    if stored_hash != token_hash:
        conn.close()
        raise ValueError("invalid token")
    return conn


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

@mcp.tool()
def inkorg_lista_tool(token: str) -> list:
    """Listar obearbetade intag."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "inkorg_lista", {}, "AI", None)
        return inkorg_lista(conn)
    finally:
        conn.close()


@mcp.tool()
def handling_hamta_tool(token: str, id: int) -> dict:
    """Returnerar metadata för en handling."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "handling_hamta", {"id": id}, "AI", None)
        return handling_hamta(conn, id)
    finally:
        conn.close()


@mcp.tool()
def handling_klassa_tool(token: str, id: int, avsikt: str, allman_status: str,
                         process_kod: str, riktning: str, datum: str,
                         avsandare: str, mottagare: str, beskrivning: str,
                         sekretess_lagrum: list = None,
                         sekretess_falt: list = None,
                         motivering: str = None,
                         modell: str = None) -> dict:
    """Ordna en handling."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"id": id, "avsikt": avsikt, "allman_status": allman_status,
                "process_kod": process_kod, "riktning": riktning}
        _audit(conn, "handling_klassa", args, "AI", modell)
        klassa(conn, id, avsikt, allman_status, process_kod, riktning, datum,
               avsandare, mottagare, beskrivning,
               sekretess_lagrum or [], sekretess_falt or [],
               motivering, aktor=("AI", "AI"), modell=modell,
               manual_version=MANUAL_VERSION)
        return {"id": id}
    finally:
        conn.close()


@mcp.tool()
def sok_tool(token: str, fraga: str, filter: dict = None) -> list:
    """Fulltext och semantisk sökning."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "sok", {"fraga": fraga}, "AI", None)
        return sok(conn, fraga, filter)
    finally:
        conn.close()


@mcp.tool()
def arende_sok_tool(token: str, fraga: str) -> list:
    """Sök ärenden."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "arende_sok", {"fraga": fraga}, "AI", None)
        return arende_sok(conn, fraga)
    finally:
        conn.close()


@mcp.tool()
def arende_skapa_tool(token: str, rubrik: str, typ: str = "ARENDE",
                      process_kod: str = None) -> dict:
    """Skapa nytt ärende."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "arende_skapa", {"rubrik": rubrik, "typ": typ}, "AI", None)
        aid = arende_skapa(conn, rubrik, typ, process_kod, aktor=("AI", "AI"))
        return {"id": aid}
    finally:
        conn.close()


@mcp.tool()
def handling_koppla_tool(token: str, handling_id: int, arende_id: int) -> dict:
    """Koppla en handling till ett ärende."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "handling_koppla", {"handling_id": handling_id, "arende_id": arende_id}, "AI", None)
        handling_koppla(conn, handling_id, arende_id, aktor=("AI", "AI"))
        return {"handling_id": handling_id, "arende_id": arende_id}
    finally:
        conn.close()


@mcp.tool()
def arende_avsluta_tool(token: str, id: int, motivering: str) -> dict:
    """Avsluta ett ärende."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "arende_avsluta", {"id": id, "motivering": motivering}, "AI", None)
        arende_avsluta(conn, id, motivering, aktor=("AI", "AI"))
        return {"id": id}
    finally:
        conn.close()


@mcp.tool()
def begaran_skapa_tool(token: str, kalla_handling_id: int = None,
                       text: str = "", kanal: str = "MEJL",
                       typ: str = "TF") -> dict:
    """Starta en TF- eller GDPR-begäran."""
    _check_rate()
    conn = get_conn(token)
    try:
        args = {"kanal": kanal, "typ": typ}
        _audit(conn, "begaran_skapa", args, "AI", None)
        bid = begaran_skapa(conn, kalla_handling_id, text, kanal, typ,
                           aktor=("AI", "AI"))
        return {"id": bid}
    finally:
        conn.close()


@mcp.tool()
def begaran_foresla_tool(token: str, begaran_id: int, provning: list,
                         modell: str = None) -> dict:
    """Registrera träffar och bedömning per handling."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "begaran_foresla", {"begaran_id": begaran_id}, "AI", modell)
        begaran_foresla(conn, begaran_id, provning, aktor=("AI", "AI"),
                       modell=modell, manual_version=MANUAL_VERSION)
        return {"begaran_id": begaran_id}
    finally:
        conn.close()


@mcp.tool()
def maskning_foresla_tool(token: str, fil_id: int, rutor: list,
                          modell: str = None) -> dict:
    """Lägg in maskningsförslag."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "maskning_foresla", {"fil_id": fil_id}, "AI", modell)
        maskning_foresla(conn, fil_id, rutor, aktor=("AI", "AI"),
                        modell=modell, manual_version=MANUAL_VERSION)
        return {"fil_id": fil_id}
    finally:
        conn.close()


@mcp.tool()
def utkast_skapa_tool(token: str, typ: str, arende_id: int, text: str,
                      modell: str = None) -> dict:
    """Skapa utkast till beslut, svar, fråga eller beskrivning."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "utkast_skapa", {"typ": typ, "arende_id": arende_id}, "AI", modell)
        utkast_skapa(conn, typ, arende_id, text, aktor=("AI", "AI"),
                    modell=modell, manual_version=MANUAL_VERSION)
        return {"typ": typ}
    finally:
        conn.close()


@mcp.tool()
def rattelse_foresla_tool(token: str, handling_id: int, falt: str,
                          nytt_varde: str, orsak: str,
                          modell: str = None) -> dict:
    """Föreslå en rättelse."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "rattelse_foresla", {"handling_id": handling_id}, "AI", modell)
        rattelse_foresla(conn, handling_id, falt, nytt_varde, orsak,
                        aktor=("AI", "AI"), modell=modell,
                        manual_version=MANUAL_VERSION)
        return {"handling_id": handling_id}
    finally:
        conn.close()


@mcp.tool()
def gallring_foresla_tool(token: str, handling_ids: list,
                          modell: str = None) -> dict:
    """Föreslå gallring."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "gallring_foresla", {"handling_ids": handling_ids}, "AI", modell)
        # Föreslaga: bara verifiera, inte exekvera
        for hid in handling_ids:
            row = conn.execute("SELECT bevaras_till FROM handling WHERE id = ?", (hid,)).fetchone()
            if row and row["bevaras_till"]:
                dt = __import__("datetime").datetime.fromisoformat(row["bevaras_till"])
                if dt.tzinfo is None:
                    from zoneinfo import ZoneInfo
                    dt = dt.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
                if stockholm_now() < dt:
                    raise ValueError(f"handling {hid} kan inte gallras före {row['bevaras_till']}")
        return {"handling_ids": handling_ids}
    finally:
        conn.close()


@mcp.tool()
def notifiera_tool(token: str, roll: str, handling_id: int, skal: str,
                   modell: str = None) -> dict:
    """Skicka ett internt larm."""
    _check_rate()
    conn = get_conn(token)
    try:
        _audit(conn, "notifiera", {"roll": roll, "handling_id": handling_id}, "AI", modell)
        notifiera(conn, roll, handling_id, skal, aktor=("AI", "AI"),
                 modell=modell, manual_version=MANUAL_VERSION)
        return {"roll": roll}
    finally:
        conn.close()
