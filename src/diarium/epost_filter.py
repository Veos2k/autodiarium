"""E-postfilter och karantän ('Bortsorterad e-post') före diariet (beslut av användaren 2026-12-16).

Se plan: docs/plan/2026-12-16_epost_filter.md (EF1–EF4).
Lagstöd: 29 kap. 16 e § skollagen och 5 kap. 1 § fjärde stycket OSL — allmänna handlingar som uppenbart är av ringa
betydelse för verksamheten behöver varken registreras eller hållas ordnade.
"""
import json
import os
import re
from datetime import datetime, timezone
from html import unescape

from .db import logg

REGEL_TYPER = {
    "avsandare": "Avsändare",
    "doman": "Domän",
    "mottagare": "Mottagare / e-postlista",
    "amne": "Ämne innehåller",
}

_EPOST_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_AUTO_LOKAL = re.compile(
    r"^(?:no[-_.]?reply|do[-_.]?not[-_.]?reply|mailer[-_.]?daemon|postmaster|"
    r"notifications?|notify|alerts?|bounces?|automated|daemon|nextcloud|system)(?:[+._-].*)?$",
    re.I,
)
_PRECEDENCE_AUTO = frozenset({"bulk", "list", "junk", "auto_reply", "auto-reply"})
_TAGGAR_RE = re.compile(r"<[^>]+>")


def _adresser(text):
    return [a.lower() for a in _EPOST_RE.findall(str(text or ""))]


def _lista_id(text):
    """Identifieraren i List-Id, utan namn och vinkelparenteser (t.ex. <alla.skolan.se> -> alla.skolan.se)."""
    s = str(text or "").strip().lower()
    if not s:
        return ""
    m = re.search(r"<([^>\s]+)>", s)
    if m:
        return m.group(1).strip()
    delar = s.split()
    return delar[0].strip("<>") if delar else ""


def _lista_matchar(regel, lista_id):
    """Mottagarregeln matchar en e-postlista om List-Id är samma identifierare, en underdomän till regelns domän,
    eller om regelns e-postadress skrivs om till dess listform (alla@skolan.se -> alla.skolan.se)."""
    if not lista_id:
        return False
    if regel == lista_id:
        return True
    if "@" in regel:
        lokal, _, doman = regel.partition("@")
        return bool(lokal and doman and f"{lokal}.{doman}" == lista_id)
    return lista_id.endswith("." + regel)


def _raw_header(msg, namn):
    try:
        delar = [str(v) for k, v in msg.raw_items() if k.lower() == namn.lower()]
        if delar:
            return " ".join(delar)
    except AttributeError:
        pass
    return str(msg.get(namn) or "")


def _utdrag(msg, max_len=280):
    """Kort textutdrag ur mejlet så registratorn direkt ser vad det gäller utan att behöva öppna filen."""
    plain, html = "", ""
    try:
        if msg.is_multipart():
            for del_ in msg.walk():
                if del_.get_content_maintype() == "multipart":
                    continue
                if str(del_.get_content_disposition() or "").lower() == "attachment":
                    continue
                ct = (del_.get_content_type() or "").lower()
                if ct == "text/plain" and not plain:
                    plain = del_.get_content() if hasattr(del_, "get_content") else (del_.get_payload(decode=True) or b"").decode("utf-8", "replace")
                elif ct == "text/html" and not html:
                    html = del_.get_content() if hasattr(del_, "get_content") else (del_.get_payload(decode=True) or b"").decode("utf-8", "replace")
        else:
            ct = (msg.get_content_type() or "").lower()
            txt = msg.get_content() if hasattr(msg, "get_content") else (msg.get_payload(decode=True) or b"").decode("utf-8", "replace")
            if ct == "text/html":
                html = str(txt or "")
            else:
                plain = str(txt or "")
    except Exception:
        return ""
    text = str(plain or "").strip()
    if not text and html:
        text = unescape(_TAGGAR_RE.sub(" ", str(html)))
    text = " ".join(text.split())
    return (text[: max_len - 1] + "…") if len(text) > max_len else text


def karantan_pa(conn):
    """Är automatisk karantän för systemmejl/massutskick påslagen? Standard: på ('1')."""
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'epost_karantan_pa'").fetchone()
    return (rad["varde"] if rad else "1") != "0"


def regler(conn):
    """Aktiva ignoreringsregler ur installning.epost_ignorera."""
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'epost_ignorera'").fetchone()
    if not rad or not rad["varde"]:
        return []
    try:
        lista = json.loads(rad["varde"])
    except (TypeError, ValueError):
        return []
    ut = []
    for r in lista if isinstance(lista, list) else []:
        if isinstance(r, dict) and r.get("typ") in REGEL_TYPER and str(r.get("varde") or "").strip():
            ut.append({
                "typ": r["typ"],
                "typ_namn": REGEL_TYPER[r["typ"]],
                "varde": str(r["varde"]).strip().lower(),
                "notering": str(r.get("notering") or "").strip(),
            })
    return ut


def _spara_regler(conn, lista):
    rena = [{"typ": r["typ"], "varde": r["varde"], "notering": r.get("notering", "")} for r in lista]
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('epost_ignorera', ?)",
            (json.dumps(rena, ensure_ascii=False),),
        )


def normalisera_regel(typ, varde):
    """Validera och normalisera en ignoreringsregel. Returnerar (typ, normaliserat_varde) eller kastar ValueError."""
    typ = str(typ or "").strip().lower()
    if typ not in REGEL_TYPER:
        raise ValueError("Välj en giltig regeltyp (avsändare, domän, mottagare eller ämne).")
    val = " ".join(str(varde or "").strip().split()).lower()
    if typ == "doman":
        val = val.lstrip("@")
        if not val or "." not in val or " " in val or "@" in val:
            raise ValueError("Skriv en giltig domän, till exempel notify.example.se.")
    elif typ == "avsandare":
        adr = _adresser(val)
        if not adr or len(adr) != 1 or adr[0] != val:
            raise ValueError("Skriv en giltig e-postadress, till exempel nextcloud@skolan.se.")
    elif typ == "mottagare":
        adr = _adresser(val)
        if adr and len(adr) == 1 and adr[0] == val:
            pass
        else:
            # Mottagarregeln får också vara en e-postlista/domän som i List-Id, t.ex. alla.skolan.se eller <alla.skolan.se>.
            lista = _lista_id(val)
            if not lista or "." not in lista or " " in lista or "@" in lista:
                raise ValueError("Skriv en giltig e-postadress eller e-postlista, till exempel nextcloud@skolan.se "
                                 "eller alla.skolan.se.")
            val = lista
    elif typ == "amne":
        if len(val) < 2:
            raise ValueError("Skriv minst två tecken för ämnesregeln.")
    if len(val) > 200:
        raise ValueError("Regeln är för lång (högst 200 tecken).")
    return typ, val


def lagg_till_regel(conn, typ, varde, notering="", aktor_id=None):
    """Lägg till en ignoreringsregel (idempotent). Loggar utan e-postadresser/personuppgifter."""
    typ, val = normalisera_regel(typ, varde)
    notering = " ".join(str(notering or "").split())[:120]
    lista = regler(conn)
    for r in lista:
        if r["typ"] == typ and r["varde"] == val:
            return r
    ny = {"typ": typ, "typ_namn": REGEL_TYPER[typ], "varde": val, "notering": notering}
    lista.append(ny)
    _spara_regler(conn, lista)
    with conn:
        logg(conn, "ANVANDARE" if aktor_id else "SYSTEM", "UPDATE", "installning", "epost_ignorera",
             efter=json.dumps({"typ": typ, "antal_regler": len(lista)}, ensure_ascii=False),
             orsak="Ignoreringsregel för e-post tillagd", aktor_id=str(aktor_id) if aktor_id else None)
    return ny


def ta_bort_regel(conn, typ, varde, aktor_id=None):
    """Ta bort en ignoreringsregel. Returnerar True om något togs bort."""
    typ = str(typ or "").strip().lower()
    val = str(varde or "").strip().lower().lstrip("@" if typ == "doman" else "")
    lista = regler(conn)
    ny_lista = [r for r in lista if not (r["typ"] == typ and r["varde"] == val)]
    if len(ny_lista) == len(lista):
        return False
    _spara_regler(conn, ny_lista)
    with conn:
        logg(conn, "ANVANDARE" if aktor_id else "SYSTEM", "UPDATE", "installning", "epost_ignorera",
             efter=json.dumps({"typ": typ, "antal_regler": len(ny_lista)}, ensure_ascii=False),
             orsak="Ignoreringsregel för e-post borttagen", aktor_id=str(aktor_id) if aktor_id else None)
    return True


def ignorerade_statistik(conn):
    """Antal mejl som hoppats över automatiskt via ignoreringsregler."""
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'epost_ignorerade_antal'").fetchone()
    if not rad or not rad["varde"]:
        return {"antal": 0, "senast_at": None}
    try:
        d = json.loads(rad["varde"])
        return {"antal": int(d.get("antal", 0)), "senast_at": d.get("senast_at")}
    except (TypeError, ValueError):
        return {"antal": 0, "senast_at": None}


def rakna_ignorerat(conn):
    """Räkna upp antalet automatiskt hoppade mejl utan att spara innehåll eller personuppgifter."""
    stat = ignorerade_statistik(conn)
    ny = {"antal": stat["antal"] + 1, "senast_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('epost_ignorerade_antal', ?)",
            (json.dumps(ny, ensure_ascii=False),),
        )


def bedom_mejl(conn, msg):
    """Bedöm ett inkommande IMAP-mejl före diarieföring.

    Returnerar (utslag, orsak) där utslag är 'IGNORERA', 'KARANTAN' eller 'DIARIEFOR'.
    """
    fran_adr = _adresser(_raw_header(msg, "From"))
    mott_adr = set()
    for h in ("To", "Cc", "Delivered-To", "X-Original-To"):
        mott_adr.update(_adresser(_raw_header(msg, h)))
    lista_id = _lista_id(msg.get("List-Id") or "")
    har_lista = bool(str(msg.get("List-Id") or "").strip())
    amne = str(msg.get("Subject") or "").strip()
    amne_lag = amne.lower()

    # EF1: Explicit ignoreringsregel vinner alltid och hoppar över direkt utan spår i diariet.
    # Orsaken till loggen innehåller bara regeltypen, aldrig den matchade adressen/domänen (EF4).
    for r in regler(conn):
        t, v = r["typ"], r["varde"]
        if t == "avsandare" and v in fran_adr:
            return "IGNORERA", "Ignorerad avsändare"
        if t == "doman" and any(a.endswith("@" + v) for a in fran_adr):
            return "IGNORERA", "Ignorerad domän"
        if t == "mottagare" and (v in mott_adr or _lista_matchar(v, lista_id)):
            return "IGNORERA", "Ignorerad mottagare/lista"
        if t == "amne" and v in amne_lag:
            return "IGNORERA", "Ignorerat ämne"

    # EF2: Automatisk karantän för uppenbara systemmejl och massutskick (ingen tyst radering).
    if karantan_pa(conn):
        auto_sub = str(msg.get("Auto-Submitted") or "").strip().lower()
        if auto_sub and auto_sub != "no":
            return "KARANTAN", "Automatiskt systemmejl (Auto-Submitted)"
        prec = str(msg.get("Precedence") or "").strip().lower()
        if prec in _PRECEDENCE_AUTO:
            return "KARANTAN", "Massutskick eller automatiskt mejl"
        if har_lista or str(msg.get("List-Unsubscribe") or "").strip():
            return "KARANTAN", "E-postlista eller nyhetsbrev"
        if str(msg.get("X-Auto-Response-Suppress") or "").strip():
            return "KARANTAN", "Automatiskt systemmejl"
        for a in fran_adr:
            lokal = a.split("@", 1)[0]
            if _AUTO_LOKAL.match(lokal):
                return "KARANTAN", "Automatisk avsändaradress"

    return "DIARIEFOR", ""


def lagg_i_karantan(conn, store, raw, msg, orsak, inkom_at=None):
    """Lägg ett rått IMAP-mejl i karantän utan att ge det diarienummer. Returnerar karantän-id."""
    sha = store.write(raw)
    fran_adr = _adresser(_raw_header(msg, "From"))
    avsandare = fran_adr[-1] if fran_adr else str(msg.get("From") or "okänd")[:200]
    mott_adr = _adresser(_raw_header(msg, "To") + " " + _raw_header(msg, "Cc"))
    mottagare = ", ".join(dict.fromkeys(mott_adr))[:300]
    amne = str(msg.get("Subject") or "(inget ämne)").strip()[:300]
    utdrag = _utdrag(msg)
    msg_id = str(msg.get("Message-ID") or "").strip()[:300] or None
    nu = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with conn:
        cur = conn.execute(
            "INSERT INTO epost_karantan "
            "(message_id, avsandare, mottagare, amne, utdrag, orsak, inkom_at, skapad_at, fil_sha256, fil_storlek) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (msg_id, avsandare, mottagare, amne, utdrag, str(orsak)[:200], inkom_at or nu, nu, sha, len(raw)),
        )
        return cur.lastrowid


def hamta_karantan(conn, limit=50):
    """Hämta väntande bortsorterade mejl, nyast först."""
    rader = conn.execute(
        "SELECT id, message_id, avsandare, mottagare, amne, utdrag, orsak, inkom_at, skapad_at, fil_storlek "
        "FROM epost_karantan ORDER BY COALESCE(inkom_at, skapad_at) DESC, id DESC LIMIT ?",
        (int(limit),),
    ).fetchall()
    return [dict(r) for r in rader]


def antal_karantan(conn):
    """Antal väntande mejl i karantänen."""
    return conn.execute("SELECT COUNT(*) FROM epost_karantan").fetchone()[0]


def _rensa_blob(conn, store, sha):
    """Ta bort råfilen ur Store om varken fil-tabellen eller karantänen längre hänvisar till den."""
    if not sha:
        return
    if conn.execute("SELECT 1 FROM fil WHERE sha256 = ? LIMIT 1", (sha,)).fetchone():
        return
    if conn.execute("SELECT 1 FROM epost_karantan WHERE fil_sha256 = ? LIMIT 1", (sha,)).fetchone():
        return
    p = store.path(sha)
    if os.path.exists(p):
        try:
            os.chmod(p, 0o600)
            os.unlink(p)
        except OSError:
            pass


def slang_karantan(conn, store, karantan_id, aktor_id=None, ignorera_avsandare=False):
    """Släng ett karantänmejl utan diarienummer. Om ignorera_avsandare=True läggs avsändaren som regel.

    Loggar utan e-postadresser, personnamn eller ämnesrader (EF4).
    """
    rad = conn.execute("SELECT id, avsandare, fil_sha256 FROM epost_karantan WHERE id = ?", (karantan_id,)).fetchone()
    if not rad:
        raise LookupError("epost_karantan")
    tillagd_regel = None
    if ignorera_avsandare:
        adr = _adresser(rad["avsandare"])
        if adr:
            tillagd_regel = lagg_till_regel(conn, "avsandare", adr[-1], aktor_id=aktor_id)
    with conn:
        conn.execute("DELETE FROM epost_karantan WHERE id = ?", (karantan_id,))
        logg(conn, "ANVANDARE" if aktor_id else "SYSTEM", "DELETE", "epost_karantan", karantan_id,
             orsak="Bortsorterat mejl slängt och avsändare ignorerad" if tillagd_regel else "Bortsorterat mejl slängt",
             aktor_id=str(aktor_id) if aktor_id else None)
    _rensa_blob(conn, store, rad["fil_sha256"])
    return {"id": karantan_id, "ignorerad": bool(tillagd_regel)}


def slang_alla_karantan(conn, store, aktor_id=None):
    """Släng alla väntande mejl i karantänen utan diarienummer. Returnerar antal slängda."""
    rader = conn.execute("SELECT id, fil_sha256 FROM epost_karantan").fetchall()
    if not rader:
        return 0
    shas = {r["fil_sha256"] for r in rader}
    with conn:
        conn.execute("DELETE FROM epost_karantan")
        logg(conn, "ANVANDARE" if aktor_id else "SYSTEM", "DELETE", "epost_karantan", "alla",
             efter=json.dumps({"antal": len(rader)}),
             orsak="Alla bortsorterade mejl slängda",
             aktor_id=str(aktor_id) if aktor_id else None)
    for sha in shas:
        _rensa_blob(conn, store, sha)
    return len(rader)


def ta_in_karantan(conn, store, karantan_id, aktor_id=None):
    """Ta in ett karantänmejl i diariet som en vanlig handling med ursprunglig inkom_at bevarad."""
    from .intake import ingest
    rad = conn.execute(
        "SELECT id, message_id, inkom_at, fil_sha256 FROM epost_karantan WHERE id = ?",
        (karantan_id,),
    ).fetchone()
    if not rad:
        raise LookupError("epost_karantan")
    raw = store.read(rad["fil_sha256"])
    aktor = ("ANVANDARE", str(aktor_id)) if aktor_id else ("SYSTEM", "imap")
    hid = ingest(conn, store, raw, f"imap-{rad['message_id'] or 'unknown'}.eml",
                 "application/eml", aktor=aktor, inkom=rad["inkom_at"])
    with conn:
        conn.execute("DELETE FROM epost_karantan WHERE id = ?", (karantan_id,))
        logg(conn, aktor[0], "UPDATE", "epost_karantan", karantan_id,
             efter=json.dumps({"handling_id": hid}),
             orsak="Bortsorterat mejl intaget i diariet",
             aktor_id=aktor[1])
    return hid
