"""Sök och lista handlingar: fritext över alla uppgifter och dokumentets text, filter och sortering.

Används av sidan /sok, CSV-exporten och verktyget sok (MCP och hjälpchatten).
"""
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

STHLM = ZoneInfo("Europe/Stockholm")
PER_SIDA = 50

# Sorteringsnyckel -> SQL-uttryck (vitlista, användarens text hamnar aldrig i SQL).
SORTERING = {
    "nr": "h.id",
    "datum": "julianday(COALESCE(h.inkom_at, h.upprattad_at))",  # inbyggd och räknar med tidszonen
    "beskrivning": "ulower(COALESCE(h.beskrivning, ''))",
    "avsandare": "ulower(COALESCE(NULLIF(h.avsandare, ''), h.mottagare, ''))",
    "process": "COALESCE(h.process_kod, 'zz')",
    "sekretess": "COALESCE(h.sekretess_lagrum, '')",
    "status": "(h.granskad_av IS NOT NULL)",
    "arende": "COALESCE(a.arende_nr, '')",
}
FILTER = ("fran", "till", "riktning", "granskning", "allman", "process", "sekretess", "kanal", "arende", "tagg")


def _lokal(iso):
    """ISO-tid -> 'YYYY-MM-DD HH:MM' i svensk tid (för datumfilter, datumsökning och sortering)."""
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=STHLM)
        return dt.astimezone(STHLM).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso


def csv_cell(v):
    """Skydda kalkylprogrammet: en cell som börjar med = + - @ kan tolkas som en formel.
    Sådana celler får en apostrof först (texten kan komma från en avsändare)."""
    if v is None:
        return ""
    s = str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def forbered(conn):
    """SQLite:s lower() och LIKE klarar bara ASCII. Registrera funktioner som klarar å, ä och ö."""
    conn.create_function("ulower", 1, lambda s: s.lower() if isinstance(s, str) else s, deterministic=True)
    conn.create_function("lokal", 1, _lokal, deterministic=True)


def tolka(q):
    """Dela upp sökfrågan i termer. "exakt fras" hålls ihop, -ord utesluter.

    Returnerar [(text, utesluten)]. Texten är i gemener.
    """
    termer = []
    for m in re.finditer(r'(-?)"([^"]+)"|(\S+)', q or ""):
        if m.group(2) is not None:
            t, ut = m.group(2), m.group(1) == "-"
        else:
            t = m.group(3)
            ut = t.startswith("-") and len(t) > 1
            t = t[1:] if ut else t
        t = t.strip().lower()
        if t:
            termer.append((t, ut))
    return termer


def _like(t):
    return "%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _fts(t):
    """FTS5-uttryck: frasen citeras, sista ordet får prefixmatchning (gård -> gården)."""
    ord_ = re.findall(r"\w+", t)
    if not ord_:
        return None
    return '"' + " ".join(ord_) + '"*'


# Handlingens diarienummer (2026-0004-00017) eller bara löpnumret (00017, fem siffror eller fler).
DIARIENR = r"(?:\d{4}-\d{4}-)?(\d{5,})"


def _term_sql(t):
    """SQL-villkor för en term och dess parametrar. Termen kan träffa alla uppgifter om handlingen."""
    p = _like(t)
    delar = [
        "ulower(COALESCE(h.beskrivning, '')) LIKE ? ESCAPE '\\'",
        "ulower(COALESCE(h.avsandare, '')) LIKE ? ESCAPE '\\'",
        "ulower(COALESCE(h.mottagare, '')) LIKE ? ESCAPE '\\'",
        "ulower(COALESCE(h.sekretess_lagrum, '')) LIKE ? ESCAPE '\\'",
        "ulower(COALESCE(a.arende_nr, '') || ' ' || COALESCE(a.rubrik, '')) LIKE ? ESCAPE '\\'",
        "ulower(COALESCE(h.process_kod, '') || ' ' || COALESCE(p.namn, '')) LIKE ? ESCAPE '\\'",
    ]
    # Villkor som anropar Python för varje rad (kodtext, lokal tid) tar bara med när termen kan träffa dem:
    # med 30 000 handlingar tog en sökning på två ord en halv sekund i onödan.
    from .ui import KODER
    if any(t in str(v).lower() for v in KODER.values()):
        delar.append("ulower(kodtext(h.riktning) || ' ' || kodtext(h.allman_status) || ' ' || kodtext(h.kanal)) LIKE ? ESCAPE '\\'")
    if re.search(r"\d", t):
        delar.append("lokal(COALESCE(h.inkom_at, h.upprattad_at)) LIKE ? ESCAPE '\\'")
    delar += [
        "EXISTS (SELECT 1 FROM handling_tagg ht JOIN tagg tg ON tg.id = ht.tagg_id "
        "WHERE ht.handling_id = h.id AND ulower(tg.namn) LIKE ? ESCAPE '\\')",
        "EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id AND ulower(COALESCE(f.ursprungsnamn, '')) LIKE ? ESCAPE '\\')",
    ]
    param = [p] * len(delar)
    # Billiga villkor först: SQLite slutar pröva när ett villkor i OR-listan är sant.
    fts = _fts(t)
    if fts:
        delar.insert(0, "h.id IN (SELECT rowid FROM fts_handling WHERE fts_handling MATCH ?)")
        param.insert(0, fts)
    nr = re.fullmatch(r"(?:handling\s*|h-?)?(\d+)", t)
    if nr:
        delar.insert(0, "h.id = ?")
        param.insert(0, int(nr.group(1)))
    dnr = re.fullmatch(DIARIENR, t)
    if dnr:  # diarienumret 2026-0004-00017 eller löpnumret 00017 (index på löpnumret)
        delar.insert(0, "CAST(substr(h.lopnr, 6) AS INTEGER) = ?")
        param.insert(0, int(dnr.group(1)))
    return "(" + " OR ".join(delar) + ")", param


def sok_lista(conn, params, sida=1, per_sida=PER_SIDA):
    """Sök handlingar. params: q, filter (se FILTER), sort, ordning. Returnerar dict med rader och antal."""
    from .ui import KODER
    forbered(conn)
    conn.create_function("kodtext", 1, lambda k: KODER.get(k, k or "") if k else "", deterministic=True)
    q = str(params.get("q") or "").strip()
    termer = tolka(q)
    # Gallrade handlingar visas inte. En makulerad felregistrering visas: numret, datumet, beskrivningen och skälet
    # står kvar i diariet, men filen och dess text är borttagna (användaren 2026-10-02).
    villkor, param = ["(h.gallrad_at IS NULL OR h.makulerad_at IS NOT NULL)"], []
    for t, ut in termer:
        sql, p = _term_sql(t)
        villkor.append(("NOT " if ut else "") + sql)
        param += p
    g = lambda k: str(params.get(k) or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", g("fran")):
        villkor.append("lokal(COALESCE(h.inkom_at, h.upprattad_at)) >= ?"); param.append(g("fran"))
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", g("till")):
        villkor.append("lokal(COALESCE(h.inkom_at, h.upprattad_at)) <= ?"); param.append(g("till") + " 23:59")
    if g("riktning") in ("INKOMMEN", "UPPRATTAD"):
        villkor.append("h.riktning = ?"); param.append(g("riktning"))
    if g("granskning") == "ogranskad":
        villkor.append("h.granskad_av IS NULL")
    elif g("granskning") == "granskad":
        villkor.append("h.granskad_av IS NOT NULL")
    if g("allman") in ("ALLMAN", "RINGA_BETYDELSE", "EJ_ALLMAN", "FORE_2027"):
        villkor.append("h.allman_status = ?"); param.append(g("allman"))
    if g("process"):
        villkor.append("h.process_kod = ?"); param.append(g("process"))
    if g("sekretess") == "med":
        villkor.append("COALESCE(h.sekretess_lagrum, '[]') != '[]'")
    elif g("sekretess") == "utan":
        villkor.append("COALESCE(h.sekretess_lagrum, '[]') = '[]'")
    elif g("sekretess"):
        villkor.append("EXISTS (SELECT 1 FROM json_each(COALESCE(h.sekretess_lagrum, '[]')) WHERE value = ?)")
        param.append(g("sekretess"))
    if g("kanal"):
        villkor.append("h.kanal = ?"); param.append(g("kanal"))
    if g("arende") == "med":
        villkor.append("h.arende_id IS NOT NULL")
    elif g("arende") == "utan":
        villkor.append("h.arende_id IS NULL")
    taggar = params.get("tagg") or []
    if isinstance(taggar, (str, int)):
        taggar = [taggar]
    for tid in taggar:
        if str(tid).isdecimal():
            villkor.append("EXISTS (SELECT 1 FROM handling_tagg WHERE handling_id = h.id AND tagg_id = ?)")
            param.append(int(tid))

    sort = g("sort") if g("sort") in SORTERING or (g("sort") == "relevans" and termer) else (
        "relevans" if termer else "datum")
    ordning = g("ordning") if g("ordning") in ("stigande", "fallande") else (
        "stigande" if sort in ("beskrivning", "avsandare", "process", "arende") else "fallande")
    riktning = "ASC" if ordning == "stigande" else "DESC"
    if sort == "relevans":
        forsta = [t for t, ut in termer if not ut][:1]
        if forsta:
            # Exakt handlingsnummer eller ärendenummer först, sedan träff i beskrivningen, sedan nyast.
            nr = re.fullmatch(r"(?:handling\s*|h-?)?(\d+)", forsta[0])
            dnr = re.fullmatch(DIARIENR, forsta[0])
            order = ("CASE WHEN CAST(substr(h.lopnr, 6) AS INTEGER) = ? THEN 0 WHEN h.id = ? THEN 0 WHEN ulower(COALESCE(a.arende_nr, '')) = ? THEN 1 "
                     "WHEN ulower(COALESCE(h.beskrivning, '')) LIKE ? ESCAPE '\\' THEN 2 ELSE 3 END, "
                     "julianday(COALESCE(h.inkom_at, h.upprattad_at)) DESC")
            order_param = [int(dnr.group(1)) if dnr else -1, int(nr.group(1)) if nr else -1, forsta[0], _like(forsta[0])]
        else:
            order, order_param = "julianday(COALESCE(h.inkom_at, h.upprattad_at)) DESC", []
    else:
        order = f"{SORTERING[sort]} {riktning}, h.id {riktning}"
        order_param = []

    fran = ("FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
            "LEFT JOIN process p ON p.kod = h.process_kod WHERE " + " AND ".join(villkor))
    sida = max(1, int(sida or 1))
    # Ett enda varv genom tabellen: antalet träffar räknas i samma fråga som sidan hämtas.
    rader = [dict(r) for r in conn.execute(
        "SELECT h.id, h.lopnr, h.beskrivning, h.avsandare, h.mottagare, h.riktning, h.allman_status, h.kanal, "
        "h.process_kod, p.namn AS process_namn, h.sekretess_lagrum, h.sekretess_falt, h.granskad_av, "
        "COALESCE(h.inkom_at, h.upprattad_at) AS datum, h.arende_id, a.arende_nr, a.rubrik AS arende_rubrik, "
        "CASE WHEN h.allman_status = 'FORE_2027' THEN 1 ELSE 0 END AS fore_2027, h.makulerad_at, COUNT(*) OVER () AS _antal "
        + fran + f" ORDER BY {order} LIMIT ? OFFSET ?",
        param + order_param + [per_sida, (sida - 1) * per_sida])]
    antal = rader[0]["_antal"] if rader else conn.execute("SELECT COUNT(*) " + fran, param).fetchone()[0]
    for r in rader:
        r["taggar"] = [dict(t) for t in conn.execute(
            "SELECT tg.id, tg.namn FROM handling_tagg ht JOIN tagg tg ON tg.id = ht.tagg_id "
            "WHERE ht.handling_id = ? AND tg.godkand = 1 ORDER BY tg.namn", (r["id"],))]
        r["lagrum"] = json.loads(r["sekretess_lagrum"] or "[]")
        r["dolda"] = json.loads(r["sekretess_falt"] or "[]")
        r["utdrag"] = _utdrag(conn, r["id"], [t for t, ut in termer if not ut]) if termer else None
    if termer and rader:
        _traff_i_for_rader(conn, rader, [t for t, ut in termer if not ut])
    return {"rader": rader, "antal": antal, "sida": sida, "sidor": max(1, -(-antal // per_sida)),
            "sort": sort, "ordning": ordning, "termer": termer}


def _traff_i_for_rader(conn, rader, termer):
    """För varje rad: i vilka fält träffade söktermerna? Beräknas i Python, billigt."""
    # Samla alla ids för FTS-fråga
    ids = [r["id"] for r in rader]
    # Kolla FTS per term: vilka handlingar träffade i dokumentets text?
    # Använda kolumnfilter: extraherad_text : <term>
    fts_traff = {}  # handling_id -> set av termer som träffade i texten
    for t in termer:
        expr = _fts(t)
        if not expr:
            continue
        try:
            rows = conn.execute(
                f"SELECT rowid FROM fts_handling WHERE extraherad_text MATCH ? AND rowid IN ({','.join('?' for _ in ids)})",
                [expr] + ids).fetchall()
            for row in rows:
                if row[0] not in fts_traff:
                    fts_traff[row[0]] = set()
                fts_traff[row[0]].add(t)
        except Exception:
            pass  # FTS-fråga misslyckades: hoppa över dokumentets_text

    # För varje rad: alla fält där varje term finns (inte bara det första). Inget av dem: "ovrigt"
    # (lagrum, process, koder, datum eller handlingsnummer).
    for r in rader:
        traff_i = set()
        for t in termer:
            falt = set()
            if t in (r.get("beskrivning") or "").lower():
                falt.add("beskrivning")
            if t in (r.get("avsandare") or "").lower() or t in (r.get("mottagare") or "").lower():
                falt.add("avsandare_mottagare")
            if t in fts_traff.get(r["id"], ()):
                falt.add("dokumentets_text")
            if t in ((r.get("arende_nr") or "") + " " + (r.get("arende_rubrik") or "")).lower():
                falt.add("arende")
            if any(t in (tagg.get("namn") or "").lower() for tagg in r.get("taggar", [])):
                falt.add("tagg")
            if conn.execute(
                "SELECT 1 FROM fil WHERE handling_id = ? AND ulower(COALESCE(ursprungsnamn, '')) LIKE ? ESCAPE '\\'",
                (r["id"], _like(t))).fetchone():
                falt.add("filnamn")
            traff_i |= falt or {"ovrigt"}
        r["traff_i"] = sorted(traff_i)


def _utdrag(conn, handling_id, termer):
    """Ett kort utdrag ur dokumentets text där första termen finns, med termerna markerade."""
    from markupsafe import Markup, escape
    from .intake import handling_text
    text = re.sub(r"\s+", " ", handling_text(conn, handling_id))
    text = re.sub(r"\s+", " ", text)
    lag = text.lower()
    for t in termer:
        i = lag.find(t)
        if i < 0:
            continue
        a, b = max(0, i - 70), min(len(text), i + len(t) + 110)
        bit = text[a:b]
        monster = re.compile("|".join(re.escape(x) for x in sorted(termer, key=len, reverse=True)), re.I)
        ut, pos = [], 0
        for m in monster.finditer(bit):
            ut.append(escape(bit[pos:m.start()]))
            ut.append(Markup("<mark>") + escape(m.group(0)) + Markup("</mark>"))
            pos = m.end()
        ut.append(escape(bit[pos:]))
        return Markup(("…" if a > 0 else "")) + Markup("").join(ut) + Markup("…" if b < len(text) else "")
    return None


ARENDE_SORT = {"nr": "a.arende_nr", "rubrik": "ulower(a.rubrik)", "oppnad": "a.oppnad_at", "status": "a.status",
               "antal": "antal", "process": "COALESCE(a.process_kod, '')"}


def _arende_villkor(q="", status="", process="", typ=""):
    villkor, par = [], []
    for t in [x for x in (q or "").split() if x.strip()]:
        # Ärendets nummer och rubrik, eller en handling i ärendet: beskrivningen eller dokumentets text (2026-10-08).
        fts = _fts(t.lower())
        villkor.append("(ulower(a.arende_nr || ' ' || a.rubrik) LIKE ? ESCAPE '\\' OR EXISTS (SELECT 1 FROM handling h "
                       "WHERE h.arende_id = a.id AND (ulower(COALESCE(h.beskrivning, '')) LIKE ? ESCAPE '\\'"
                       + (" OR h.id IN (SELECT rowid FROM fts_handling WHERE fts_handling MATCH ?)" if fts else "") + ")))")
        par += [_like(t.lower()), _like(t.lower())] + ([fts] if fts else [])
    if status in ("OPPEN", "AVSLUTAD"):
        villkor.append("a.status = ?"); par.append(status)
    if process:
        villkor.append("a.process_kod = ?"); par.append(process)
    if typ == "begaran":
        villkor.append("a.typ LIKE 'BEGARAN%'")
    elif typ == "arende":
        villkor.append("a.typ = 'ARENDE'")
    return (" WHERE " + " AND ".join(villkor) if villkor else ""), par


def arende_antal(conn, q="", status="", process="", typ=""):
    forbered(conn)
    sql, par = _arende_villkor(q, status, process, typ)
    return conn.execute("SELECT COUNT(*) FROM arende a" + sql, par).fetchone()[0]


def arende_lista(conn, q="", status="", process="", typ="", sort="nr", ordning="fallande", per_sida=None, sida=1):
    """Ärendena i diariet, som egna poster (beslut av användaren 2026-09-28). q: ord i ärendenumret eller rubriken,
    eller i en handling i ärendet. Alla ord måste finnas. per_sida: en sida i taget (listan laddar mer när man
    rullar ned). Utan per_sida: alla."""
    forbered(conn)
    sql, par = _arende_villkor(q, status, process, typ)
    kol = ARENDE_SORT.get(sort, ARENDE_SORT["nr"])
    rikt = "ASC" if ordning == "stigande" else "DESC"
    grans = f" LIMIT {int(per_sida)} OFFSET {(max(1, int(sida)) - 1) * int(per_sida)}" if per_sida else ""
    rader = conn.execute(
        "SELECT a.id, a.arende_nr, a.rubrik, a.typ, a.status, a.process_kod, a.oppnad_at, a.avslutad_at, "
        "(SELECT COUNT(*) FROM handling h WHERE h.arende_id = a.id AND h.gallrad_at IS NULL) AS antal "
        "FROM arende a" + sql + f" ORDER BY {kol} {rikt}, a.arende_nr DESC" + grans, par).fetchall()
    return [dict(r) for r in rader]
