"""Sedan sist: vad andra användare har gjort sedan personens förra inloggning (ur loggen)."""
import json

from .service import _utc


def _klipp(text, langd=80):
    text = (text or "").strip()
    return text[:langd] + "…" if len(text) > langd else text


def _handling(conn, hid):
    h = conn.execute("SELECT id, beskrivning, sekretess_falt FROM handling WHERE id = ?", (hid,)).fetchone()
    if not h:
        return None
    # Beskrivningen är alltid neutral. Bara äldre handlingar kan ha den dold: då visas bara numret.
    dold = "beskrivning" in json.loads(h["sekretess_falt"] or "[]") or not (h["beskrivning"] or "").strip()
    return f"handling {h['id']}" + ("" if dold else f": {_klipp(h['beskrivning'])}"), f"/handlingar/{h['id']}"


def _arende(conn, aid):
    a = conn.execute("SELECT id, arende_nr, rubrik, typ FROM arende WHERE id = ?", (aid,)).fetchone()
    if not a:
        return None
    if (a["typ"] or "").startswith("BEGARAN"):
        b = conn.execute("SELECT id FROM begaran WHERE arende_id = ?", (a["id"],)).fetchone()
        return (f"begäran {a['arende_nr']}", f"/begaran/{b['id']}") if b else None
    return f"ärende {a['arende_nr']}" + (f": {_klipp(a['rubrik'])}" if a["rubrik"] else ""), f"/arenden/{a['id']}"


def _begaran(conn, bid):
    b = conn.execute("SELECT b.id, a.arende_nr FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id WHERE b.id = ?",
                     (bid,)).fetchone()
    return (f"begäran {b['arende_nr'] or b['id']}", f"/begaran/{b['id']}") if b else None


def _via(conn, sql, rad_id, slag):
    """Slå upp en rad som pekar på en begäran (begaran_id) eller handling (handling_id)."""
    r = conn.execute(sql, (rad_id,)).fetchone()
    return slag(conn, r[0]) if r and r[0] is not None else None


def _beslut(conn, rad_id):
    r = conn.execute("SELECT b.id FROM beslut s JOIN begaran b ON b.arende_id = s.arende_id WHERE s.id = ?", (rad_id,)).fetchone()
    return _begaran(conn, r[0]) if r else None


def _anvandare(conn, rad_id):
    r = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (rad_id,)).fetchone()
    return (f"användaren {r[0]}", INSTALLNINGAR) if r else None


def _tagg(conn, rad_id):
    r = conn.execute("SELECT namn FROM tagg WHERE id = ?", (rad_id,)).fetchone()
    return (f"taggen {r[0]}", INSTALLNINGAR) if r else None


INSTALLNINGAR = "/installningar"  # bara registratorn kan öppna sidan: andra får händelsen utan länk


# (tabell, åtgärd) -> (verb, uppslag av vad det gäller). Allt annat (inloggning, läsning, chatt, filer ...) visas inte.
HANDELSER = {
    ("handling", "CREATE"): ("registrerade", _handling),
    ("handling", "UPDATE"): ("ändrade", _handling),
    ("arende", "CREATE"): ("skapade", _arende),
    ("arende", "UPDATE"): ("ändrade", _arende),
    ("begaran", "CREATE"): ("registrerade", _begaran),
    ("begaran", "UPDATE"): ("ändrade", _begaran),
    ("beslut", "CREATE"): ("fattade beslut i", _beslut),
    ("begaran_kommentar", "CREATE"): ("kommenterade", lambda c, i: _via(c, "SELECT begaran_id FROM begaran_kommentar WHERE id = ?", i, _begaran)),
    ("utlamning_lank", "CREATE"): ("skapade en hämtlänk i", lambda c, i: _via(c, "SELECT begaran_id FROM utlamning_lank WHERE id = ?", i, _begaran)),
    ("maskning", "CREATE"): ("maskade en fil i", lambda c, i: _via(c, "SELECT f.handling_id FROM maskning m JOIN fil f ON f.id = m.fil_id WHERE m.id = ?", i, _handling)),
    ("delegation", "CREATE"): ("ändrade", lambda c, i: ("delegationsordningen", INSTALLNINGAR)),
    ("delegation", "UPDATE"): ("ändrade", lambda c, i: ("delegationsordningen", INSTALLNINGAR)),
    ("anvandare", "CREATE"): ("lade till", _anvandare),
    ("anvandare", "UPDATE"): ("ändrade", _anvandare),
    ("tagg", "CREATE"): ("skapade", _tagg),
}


def andras_handelser(conn, user, fran):
    """Andra användares händelser efter fran (UTC-text), nyast först, i samma form som notiserna: {ts, skal, lank}.
    Samma person, åtgärd och rad visas en gång (den senaste)."""
    namn = {str(r[0]): r[1] for r in conn.execute("SELECT id, namn FROM anvandare")}
    ut, sedda = [], set()
    for r in conn.execute("SELECT ts, aktor_id, tabell, rad_id, atgard FROM audit_logg "
                          "WHERE aktor_typ = 'ANVANDARE' AND aktor_id != ? ORDER BY id DESC LIMIT 1000",
                          (str(user["id"]),)):
        if _utc(r["ts"]) <= fran:
            break
        typ = HANDELSER.get((r["tabell"], r["atgard"]))
        nyckel = (r["aktor_id"], r["tabell"], r["rad_id"], r["atgard"])
        if not typ or nyckel in sedda:
            continue
        sedda.add(nyckel)
        vad = typ[1](conn, r["rad_id"])
        if vad:
            lank = None if vad[1] == INSTALLNINGAR and user["roll"] != "ADMIN" else vad[1]
            ut.append({"ts": r["ts"], "skal": f"{namn.get(r['aktor_id'], 'En användare')} {typ[0]} {vad[0]}", "lank": lank})
    return ut
