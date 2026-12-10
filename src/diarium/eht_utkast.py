"""Anmälan som väntar på att anmälaren verifierar sin e-postadress (användaren 2026-11-01: "ditt förslag är bra, gör så").

Anmälaren klickar Skicka i /anmal. Då sparas formuläret här, högst 24 timmar, och anmälaren får ett mejl med en länk.
Länken öppnar formuläret ifyllt med "Din e-postadress är verifierad". Anmälaren skickar som det är eller ändrar, och
kan då välja elever och personal ur skolans register. Först då blir anmälan en handling (eht.anmal_skapa).

Utkastet är arbetsmaterial, inte en allmän handling (användaren bekräftade 2026-11-01): det har inte kommit in till
skolan förrän anmälaren skickar det från länken. Raden tas bort när anmälan skickas och när den har gått ut
(rensa, agentens slinga). Länken bär en slumpad kod (32 byte); bara kodens SHA-256 sparas, som i eht_komplettera.
"""
import hashlib
import json
import secrets
from datetime import timedelta

GILTIG_TIMMAR = 24
BEKRAFTA_AMNE = "Bekräfta din anmälan"


def _nu():
    from .service import stockholm_now
    return stockholm_now()


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def skapa(conn, v, mejla=True, filer=()):
    """Spara formuläret och mejla länken. Returnerar (felet från e-postservern eller None, länkens kod). Går mejlet
    inte att skicka tas utkastet bort. mejla=False: bara i demon utan e-postserver, där sidan visar länken (S6,
    docs/plan/2026-11-13_sex_beslut.md)."""
    from .db import logg
    from .eht import _lank, _mejla
    token = secrets.token_urlsafe(32)
    nu = _nu()
    with conn:
        cur = conn.execute("INSERT INTO anmal_utkast (token_hash, epost, data, skapad_at, giltig_till) VALUES (?, ?, ?, ?, ?)",
                           (_hash(token), v["epost"], json.dumps(v, ensure_ascii=False), nu.isoformat(timespec="seconds"),
                            (nu + timedelta(hours=GILTIG_TIMMAR)).isoformat(timespec="seconds")))
        logg(conn, "SYSTEM", "CREATE", "anmal_utkast", cur.lastrowid, kanal="WEBB")
    if filer:
        spara_filer(conn, cur.lastrowid, filer)
    if not mejla:
        return None, token
    fel = _mejla(v["epost"], BEKRAFTA_AMNE,
                 "Hej!\n\nDu har skrivit en anmälan till elevhälsan. Öppna länken för att visa att e-postadressen är din. "
                 "Sedan skickar du anmälan, som den är eller med ändringar:\n\n"
                 f"{_lank('/anmal/bekrafta/' + token)}\n\nLänken gäller i {GILTIG_TIMMAR} timmar. Skickar du inte anmälan "
                 "från länken sparas ingenting. Har du inte skrivit någon anmälan kan du strunta i mejlet. Svara inte på "
                 "det här mejlet.", "Bekräfta anmälan")
    if fel:
        with conn:
            conn.execute("DELETE FROM anmal_utkast WHERE id = ?", (cur.lastrowid,))
            conn.execute("DELETE FROM anmal_fil WHERE utkast_id = ?", (cur.lastrowid,))
        return fel, token
    return None, token


def spara_filer(conn, uid, filer):
    """Filerna i elevvägen (E2, docs/plan/2026-11-19_en_sida_samtal_notiser.md) sparas med utkastet tills anmälan
    skickas från länken. filer: [(filnamn, data, mime)]."""
    with conn:
        conn.executemany("INSERT INTO anmal_fil (utkast_id, filnamn, mime, storlek, data) VALUES (?, ?, ?, ?, ?)",
                         [(uid, n[:200], m or "application/octet-stream", len(d), d) for n, d, m in filer])


def filer(conn, uid, data=False):
    """Utkastets filer: [{"id", "filnamn", "storlek"(, "mime", "data")}]."""
    kol = "id, filnamn, storlek" + (", mime, data" if data else "")
    return [dict(r) for r in conn.execute(f"SELECT {kol} FROM anmal_fil WHERE utkast_id = ? ORDER BY id", (uid,))]


def hitta(conn, token):
    """Utkastet för en giltig länk: {"id", "epost", "v"}, annars None."""
    if not token or len(token) > 100:
        return None
    r = conn.execute("SELECT * FROM anmal_utkast WHERE token_hash = ?", (_hash(token),)).fetchone()
    from .service import utgangen
    if not r or utgangen(r["giltig_till"]):
        return None
    return {"id": r["id"], "epost": r["epost"], "v": json.loads(r["data"]), "giltig_till": r["giltig_till"]}


def anvand(conn, uid):
    """Länken går bara att använda en gång: raden tas bort. True om den fanns (två samtidiga klick blir en anmälan)."""
    from .db import logg
    with conn:
        n = conn.execute("DELETE FROM anmal_utkast WHERE id = ?", (uid,)).rowcount
        conn.execute("DELETE FROM anmal_fil WHERE utkast_id = ?", (uid,))
        if n:
            logg(conn, "SYSTEM", "DELETE", "anmal_utkast", uid, orsak="Anmälan skickades från länken", kanal="WEBB")
    return bool(n)


def kasta(conn, uid):
    """Anmälaren avbröt anmälan innan den skickades: arbetsmaterialet och eventuella filer tas bort direkt."""
    from .db import logg
    with conn:
        n = conn.execute("DELETE FROM anmal_utkast WHERE id = ?", (uid,)).rowcount
        conn.execute("DELETE FROM anmal_fil WHERE utkast_id = ?", (uid,))
        if n:
            logg(conn, "SYSTEM", "DELETE", "anmal_utkast", uid, orsak="Anmälan avbröts av anmälaren", kanal="WEBB")
    return bool(n)


def rensa(conn):
    """Utkasten som har gått ut tas bort (agentens slinga). Returnerar antalet."""
    with conn:
        n = conn.execute("DELETE FROM anmal_utkast WHERE giltig_till < ?", (_nu().isoformat(timespec="seconds"),)).rowcount
        conn.execute("DELETE FROM anmal_fil WHERE utkast_id NOT IN (SELECT id FROM anmal_utkast)")
        return n
