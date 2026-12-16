"""Sök och lista handlingar: fritext över alla uppgifter och dokumentets text, filter och sortering.

Används av sidan /sok, CSV-exporten och verktyget sok (MCP och hjälpchatten).
"""
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

STHLM = ZoneInfo("Europe/Stockholm")
PER_SIDA = 20
# Långa listor (användaren 2026-10-09): nästa sida laddas av sig själv bara för de första AUTO_VISA raderna, och
# högst MAX_VISA rader visas på sidan. Fler går inte att bläddra i: sökningen ska bli smalare, eller listan laddas ner.
AUTO_VISA = 200
MAX_VISA = 500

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
FILTER = ("fran", "till", "riktning", "granskning", "allman", "process", "sekretess", "kanal", "arende", "tagg", "verksamhet")

VERKSAMHET_TAGGAR = {
    "forskola": ("forskola",),
    "fritidshem": ("fritidshem",),
    "grundskola": ("forskoleklass", "grundskola-f-3", "grundskola-4-6", "grundskola-7-9", "anpassad-grundskola"),
}

# Revisorn och huvudmannen ser elevärendena bara anonymiserade, i en egen lista (användaren 2026-10-25: "det ska inte gå
# att lista ut vem som finns i ärende genom att till exempel söka efter en elev och se att handlingen/ärendet dyker upp,
# eller bläddra fram det under en klass"). auth.eht_grind sätter UTAN_ELEVARENDEN för deras anrop; då tar varje sökning
# och lista här och i bladdra.py bort elevärendena och deras handlingar (också de länkade, handling_lank).
import contextvars  # noqa: E402

UTAN_ELEVARENDEN = contextvars.ContextVar("utan_elevarenden", default=False)
# Ett felregistrerat ärende (arende.ersatt_av) syns bara för revisorn, som kan kontrollera rättelsen. auth.eht_grind.
MED_ERSATTA = contextvars.ContextVar("med_ersatta", default=False)
# Revisorn ser diariet och loggen, inte innehållet (RV4; granskningen 2026-11-18). auth.eht_grind sätter SKYDDA_INNEHALL för
# revisorn. Då träffar en sökning inte dolda fält, dokumentets text eller filnamnen i en sekretessmarkerad handling, och
# visar inget utdrag ur dokumentet. Annars visade utdraget namnen, och en träff visade att ett namn står i handlingen.
SKYDDA_INNEHALL = contextvars.ContextVar("skydda_innehall", default=False)
MARKERAD_SQL = ("(COALESCE(h.sekretess_lagrum, '[]') NOT IN ('', '[]') OR COALESCE(h.sekretess_falt, '[]') NOT IN ('', '[]'))")


def _skyddat(villkor):
    """Villkoret gäller bara handlingar utan markering när innehållet ska skyddas (SKYDDA_INNEHALL)."""
    return f"({villkor} AND NOT {MARKERAD_SQL})" if SKYDDA_INNEHALL.get() else villkor


def _beskrivning_sql(h="h"):
    """Villkor på beskrivningen. En beskrivning som är dold i diariet träffas inte när innehållet ska skyddas: annars
    visar träffen vad som står i den (säkerhetsgranskningen pass 03)."""
    villkor = f"ulower(COALESCE({h}.beskrivning, '')) LIKE ? ESCAPE '\\'"
    if SKYDDA_INNEHALL.get():
        return f"({villkor} AND COALESCE({h}.sekretess_falt, '') NOT LIKE '%\"beskrivning\"%')"
    return villkor


def _markerad(r):
    return any((r.get(k) or "[]").strip() not in ("", "[]") for k in ("sekretess_lagrum", "sekretess_falt"))
def elev_sql():
    """SQL: (SELECT id FROM arende WHERE typ IN ...) för elevärendena. Typen hämtas från service.ELEVARENDE_TYPER."""
    from .service import elevarende_ids_sql
    return elevarende_ids_sql()


def inte_elev_sql(h="h"):
    """SQL: handlingen h hör inte till ett elevärende, varken direkt eller länkad."""
    elev = elev_sql()
    return (f"(COALESCE({h}.arende_id, 0) NOT IN {elev} AND {h}.id NOT IN "
            f"(SELECT handling_id FROM handling_lank WHERE arende_id IN {elev}))")


def elev_handling(conn, hid):
    """Hör handlingen till ett elevärende (direkt eller länkad)?"""
    return bool(conn.execute(f"SELECT 1 FROM handling h WHERE h.id = ? AND NOT {inte_elev_sql()}", (hid,)).fetchone())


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
    # Också efter blanksteg eller radbrytning först: kalkylprogrammet hoppar över dem (säkerhetsgranskningen pass 03).
    return "'" + s if s.lstrip(" \t\r\n")[:1] in ("=", "+", "-", "@") or s[:1] in ("\t", "\r") else s


def forbered(conn):
    """SQLite:s lower() och LIKE klarar bara ASCII. Registrera funktioner som klarar å, ä och ö."""
    conn.create_function("ulower", 1, lambda s: s.lower() if isinstance(s, str) else s, deterministic=True)
    conn.create_function("lokal", 1, _lokal, deterministic=True)


# --- Sökfrågan ---------------------------------------------------------------------------------------------------
# Sökstandard (användaren 2026-10-08), som i Google och Lucene:
#   ord1 ord2        någon av orden (ELLER). Flest träffade ord kommer först.
#   +ord             måste finnas. Finns ett +ord är de andra orden i samma grupp bara för ordningen.
#   -ord             får inte finnas.
#   "exakt fras"     frasen som en term. Går att kombinera: +"fras", -"fras".
#   a OCH b          båda (AND fungerar också). OCH binder hårdare än ELLER (OR).
#   ( ... )          grupp. +( ... ) och -( ... ) går också.
# Fel syntax ger aldrig ett fel: en ensam parentes eller ett ensamt citattecken hoppas över.
_TOKEN = re.compile(r'[()]|[+-]?"[^"]*"|[+-](?=[("])|[+-]?[^\s()"]+')
_OCH, _ELLER = ("OCH", "AND"), ("ELLER", "OR")


def parse(q):
    """Sökfrågan som ett träd: {"term": text} eller {"grupp": [(mod, nod)]} (ELLER-grupp, mod "+", "-" eller "")
    eller {"och": [(mod, nod)]}. Tom fråga ger None."""
    q = q or ""
    # "OSL 23:2" är ett lagrum, inte två ord: håll ihop det.
    q = re.sub(r'(?<!")\b(osl)\s+(\d+\s*:\s*\d+(?:\s*st\.?\s*\d+)?)', r'"\1 \2"', q, flags=re.I)
    if q.count('"') % 2:  # ett ensamt citattecken räknas inte
        i = q.rindex('"')
        q = q[:i] + " " + q[i + 1:]
    tok = _TOKEN.findall(q)
    djup = hogst = 0
    for t in tok:
        djup += (t == "(") - (t == ")")
        hogst = max(hogst, djup)
    if hogst > 20:  # djupt nästlade parenteser gav RecursionError och 500 (slutgranskningen 2026-10-17)
        tok = [t for t in tok if t not in ("(", ")")]
    pos = [0]

    def titta():
        return tok[pos[0]] if pos[0] < len(tok) else None

    def unar():
        t = titta()
        if t is None or t == ")":
            return None
        pos[0] += 1
        mod = ""
        if t in ("+", "-"):  # +( eller -( : modifieraren gäller gruppen
            mod, t = t, titta()
            if t != "(":
                return None
            pos[0] += 1
        elif t[0] in "+-" and len(t) > 1:
            mod, t = t[0], t[1:]
        if t == "(":
            nod = grupp()
            if titta() == ")":
                pos[0] += 1
            return (mod, nod) if nod else None
        text = t.strip('"').strip().lower()
        return (mod, {"term": text}) if text else None

    def och():
        delar = []
        while True:
            u = unar()
            if u:
                delar.append(u)
            if titta() is not None and titta().upper() in _OCH:
                pos[0] += 1
                continue
            break
        if not delar:
            return None
        return delar[0] if len(delar) == 1 else ("", {"och": delar})

    def grupp():
        delar = []
        while titta() is not None and titta() != ")":
            if titta().upper() in _ELLER + _OCH:  # ELLER mellan delar, eller ett OCH utan något före
                pos[0] += 1
                continue
            start = pos[0]
            d = och()
            if d:
                delar.append(d)
            if pos[0] == start:  # inget gick att läsa: hoppa över tecknet
                pos[0] += 1
        if not delar:
            return None
        if len(delar) == 1 and not delar[0][0]:
            return delar[0][1]
        return {"grupp": delar}

    trad = grupp()
    while pos[0] < len(tok):  # en ensam ")" i mitten: läs resten också
        pos[0] += 1
        rest = grupp()
        if rest:
            trad = {"grupp": [("", trad), ("", rest)]} if trad else rest
    return trad


def _trad_sql(nod):
    """SQL-villkor och parametrar för ett träd. None betyder 'alla handlingar' (bara -ord i gruppen)."""
    if "term" in nod:
        return _term_sql(nod["term"])
    if "och" in nod:
        delar, par = [], []
        for mod, n in nod["och"]:
            s, p = _trad_sql(n)
            if s is None:
                continue
            delar.append(("NOT " if mod == "-" else "") + s)
            par += p
        return ("(" + " AND ".join(delar) + ")", par) if delar else (None, [])
    maste, inte, kanske = [], [], []
    for mod, n in nod["grupp"]:
        s, p = _trad_sql(n)
        if s is not None:
            {"+": maste, "-": inte}.get(mod, kanske).append((s, p))
    delar, par = [], []
    for s, p in maste:
        delar.append(s); par += p
    if kanske and not maste:
        delar.append("(" + " OR ".join(s for s, _ in kanske) + ")")
        par += [x for _, p in kanske for x in p]
    for s, p in inte:
        delar.append("NOT " + s); par += p
    return ("(" + " AND ".join(delar) + ")", par) if delar else (None, [])


def positiva_termer(nod, neg=False):
    """Termerna som inte är uteslutna, i ordning: för markering, utdrag och ordning efter relevans."""
    if not nod:
        return []
    if "term" in nod:
        return [] if neg else [nod["term"]]
    ut = []
    for mod, n in nod.get("och") or nod.get("grupp"):
        ut += positiva_termer(n, neg or mod == "-")
    return list(dict.fromkeys(ut))


def tolka(q):
    """Äldre gränssnitt: [(text, utesluten)] för termerna i frågan."""
    trad = parse(q)
    pos = positiva_termer(trad)
    alla = []

    def samla(n, neg=False):
        if "term" in n:
            alla.append((n["term"], neg))
            return
        for mod, d in n.get("och") or n.get("grupp"):
            samla(d, neg or mod == "-")
    if trad:
        samla(trad)
    return [(t, ut) for t, ut in alla if ut or t in pos]


def _like(t):
    return "%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _fts(t):
    """FTS5-uttryck: frasen citeras, sista ordet får prefixmatchning (gård -> gården)."""
    ord_ = re.findall(r"\w+", t)
    if not ord_:
        return None
    return '"' + " ".join(ord_) + '"*'


# Sök i sammansatta ord (S5d, docs/plan/2026-11-13_sex_beslut.md). sok_lista räknar ut ett utökat FTS-uttryck per
# term ur orden i sökindexet (fts_handling_ord) och lägger dem här, så att _term_sql kan använda dem.
_UTOKAD = contextvars.ContextVar("fts_utokad", default={})
# P1.1 (GDPR art. 15): sökning i arende_deltagare slås bara på vid registerutdrag och aldrig när innehåll/elevärenden skyddas.
_MED_DELTAGARE = contextvars.ContextVar("sok_med_deltagare", default=False)
MIN_INFIX = 4  # kortare ord utökas inte: "tor" skulle hitta "kontor", "motor" …
MAX_ORD = 60
BOJNING = ("", "n", "en", "et", "t", "r", "ar", "er", "or", "na", "s", "ns", "ens", "arna", "erna", "orna")


def _vikt(t):
    """Som sökindexets tokenizer (unicode61): gemener och utan accenter, så att "gård" blir "gard"."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", t.lower()) if not unicodedata.combining(c))


def utoka(conn, t):
    """Ett FTS-uttryck för termen t som också hittar sammansatta ord, eller None. Ett ord (4 bokstäver eller fler):
    ord i indexet som innehåller det ("protokoll" -> "styrelseprotokoll"), och delarna av ett sammansatt ord när
    båda finns i indexet ("styrelseprotokoll" -> "styrelse" och "protokoll", med eller utan fogen -s-)."""
    ord_ = re.findall(r"\w+", t)
    if len(ord_) != 1 or len(ord_[0]) < MIN_INFIX:
        return None
    w = _vikt(ord_[0])
    q = lambda s: '"' + s.replace('"', '""') + '"'  # noqa: E731
    delar = [q(w) + "*"]
    try:
        inne = [r[0] for r in conn.execute(
            "SELECT term FROM fts_handling_ord WHERE term LIKE ? ESCAPE '\\' AND term NOT LIKE ? ESCAPE '\\' LIMIT ?",
            (_like(w), _like(w)[1:], MAX_ORD))]
    except Exception:  # sqlite3.OperationalError: ingen fts5vocab (gammal databas utan tabellen)
        return None
    delar += [q(x) for x in inne]
    # Delarna av ett sammansatt ord: alla sätt att dela ordet, med eller utan fogen -s-. Varje del prövas i en enda
    # fråga mot sökindexet (en fråga per del gjorde sökningen långsam, test_sok_fragor).
    delningar = []
    for i in range(3, len(w) - 2):
        vanster, hoger = w[:i], w[i:]
        for v in {vanster, vanster[:-1] if vanster.endswith("s") and len(vanster) > 3 else vanster}:
            delningar.append((v, hoger))
    # En del räknas bara om den är ett ord i indexet, som det är eller böjt ("styrelse" -> "styrelsen"). Annars blir
    # "protokoll" till "proto" och "koll". Alla former prövas i en enda fråga (test_sok_fragor).
    former = {x: {x + e for e in BOJNING} for d in delningar for x in d}
    alla = sorted({f for fs in former.values() for f in fs})
    finns = set()
    if alla:
        finns = {r[0] for r in conn.execute(
            "SELECT term FROM fts_handling_ord WHERE term IN (" + ",".join(["?"] * len(alla)) + ")", alla)}
    for v, hoger in delningar:
        if former[v] & finns and former[hoger] & finns:
            delar.append(f"({q(v)}* AND {q(hoger)}*)")
    return " OR ".join(dict.fromkeys(delar)) if len(delar) > 1 else None


# Handlingens diarienummer (2026-0004-00017) eller bara löpnumret (00017, fem siffror eller fler).
DIARIENR = r"(?:\d{4}-\d{4}-)?(\d{5,})"


def _term_sql(t):
    """SQL-villkor för en term och dess parametrar. Termen kan träffa alla uppgifter om handlingen."""
    p = _like(t)
    delar = [
        _beskrivning_sql(),
        _skyddat("ulower(COALESCE(h.avsandare, '')) LIKE ? ESCAPE '\\'"),
        _skyddat("ulower(COALESCE(h.mottagare, '')) LIKE ? ESCAPE '\\'"),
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
        _skyddat("EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id AND ulower(COALESCE(f.ursprungsnamn, '')) LIKE ? ESCAPE '\\')"),
    ]
    if _MED_DELTAGARE.get() and not UTAN_ELEVARENDEN.get() and not SKYDDA_INNEHALL.get():
        delar.append(
            "EXISTS (SELECT 1 FROM arende_deltagare ad WHERE (ad.arende_id = h.arende_id "
            "OR ad.arende_id IN (SELECT hl.arende_id FROM handling_lank hl WHERE hl.handling_id = h.id)) "
            "AND ad.namn IS NOT NULL AND ulower(ad.namn) LIKE ? ESCAPE '\\')"
        )
    param = [p] * len(delar)
    # Billiga villkor först: SQLite slutar pröva när ett villkor i OR-listan är sant.
    fts = _UTOKAD.get().get(t) or _fts(t)
    if fts:
        delar.insert(0, _skyddat("h.id IN (SELECT rowid FROM fts_handling WHERE fts_handling MATCH ?)"))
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


def sok_lista(conn, params, sida=1, per_sida=PER_SIDA, inom=None):
    """Sök handlingar. params: q, filter (se FILTER), sort, ordning. inom: (SQL-villkor på h, parametrar) som begränsar
    till vissa handlingar, till exempel elevhälsans (/eht/sok). Returnerar dict med rader och antal."""
    from .ui import KODER
    forbered(conn)
    conn.create_function("kodtext", 1, lambda k: KODER.get(k, k or "") if k else "", deterministic=True)
    q = str(params.get("q") or "").strip()
    trad = parse(q)
    alla_pos_term = positiva_termer(trad)

    # Gallrade handlingar visas inte. En makulerad felregistrering visas: numret, datumet, beskrivningen och skälet
    # står kvar i diariet, men filen och dess text är borttagna (användaren 2026-10-02).
    villkor, param = ["(h.gallrad_at IS NULL OR h.makulerad_at IS NOT NULL)"], []
    if UTAN_ELEVARENDEN.get():
        villkor.append(inte_elev_sql())
    if inom:
        villkor.append(inom[0])
        param += list(inom[1])
    if trad:
        # Sammansatta ord (S5d): utöka varje term ur sökindexets ord. Gäller bara den här sökningen.
        utokat = {t: u for t, _ in tolka(q) if (u := utoka(conn, t))}
        token = _UTOKAD.set(utokat)
        del_token = _MED_DELTAGARE.set(bool(params.get("med_deltagare")))
        try:
            sql, p = _trad_sql(trad)
        finally:
            _UTOKAD.reset(token)
            _MED_DELTAGARE.reset(del_token)
        if sql:
            villkor.append(sql)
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
    elif g("granskning") == "auto":  # godkänd automatiskt, ingen människa har granskat (användaren 2026-10-22)
        villkor.append("h.auto_godkand_at IS NOT NULL")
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
    verk = g("verksamhet")
    if verk in VERKSAMHET_TAGGAR:
        slugs = VERKSAMHET_TAGGAR[verk]
        villkor.append(
            f"EXISTS (SELECT 1 FROM handling_tagg ht JOIN tagg tg ON tg.id = ht.tagg_id "
            f"WHERE ht.handling_id = h.id AND tg.slug IN ({','.join('?' * len(slugs))}))"
        )
        param.extend(slugs)

    har_term = bool(trad)
    sort = g("sort") if g("sort") in SORTERING or (g("sort") == "relevans" and har_term) else (
        "relevans" if har_term else "datum")
    ordning = g("ordning") if g("ordning") in ("stigande", "fallande") else (
        "stigande" if sort in ("beskrivning", "avsandare", "process", "arende") else "fallande")
    riktning = "ASC" if ordning == "stigande" else "DESC"
    if sort == "relevans":
        forsta = alla_pos_term[:1]
        if forsta:
            # Exakt handlingsnummer eller ärendenummer först, sedan träff i beskrivningen, sedan nyast.
            nr = re.fullmatch(r"(?:handling\s*|h-?)?(\d+)", forsta[0])
            dnr = re.fullmatch(DIARIENR, forsta[0])
            # Exakt diarienummer, handlingsnummer eller ärendenummer först. Sedan de som träffar flest av orden
            # (ord1 ord2 betyder ELLER), sedan träff i beskrivningen, sedan nyast.
            antal_sql, antal_par = "0", []
            if 1 < len(alla_pos_term) <= 8:
                delar = [_term_sql(t) for t in alla_pos_term]
                antal_sql = " + ".join(f"(CASE WHEN {s} THEN 1 ELSE 0 END)" for s, _ in delar)
                antal_par = [x for _, p in delar for x in p]
            order = ("CASE WHEN CAST(substr(h.lopnr, 6) AS INTEGER) = ? THEN 0 WHEN h.id = ? THEN 0 "
                     "WHEN ulower(COALESCE(a.arende_nr, '')) = ? THEN 1 ELSE 2 END, "
                     + (f"({antal_sql}) DESC, " if antal_par else "") +
                     "CASE WHEN ulower(COALESCE(h.beskrivning, '')) LIKE ? ESCAPE '\\' THEN 0 ELSE 1 END, "
                     "julianday(COALESCE(h.inkom_at, h.upprattad_at)) DESC")
            order_param = [int(dnr.group(1)) if dnr else -1, int(nr.group(1)) if nr else -1, forsta[0],
                           *antal_par, _like(forsta[0])]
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
        "COALESCE(h.inkom_at, h.upprattad_at) AS datum, h.arende_id, a.arende_nr, a.rubrik AS arende_rubrik, a.typ AS arende_typ, "
        "CASE WHEN h.allman_status = 'FORE_2027' THEN 1 ELSE 0 END AS fore_2027, h.makulerad_at, COUNT(*) OVER () AS _antal "
        + fran + f" ORDER BY {order} LIMIT ? OFFSET ?",
        param + order_param + [per_sida, (sida - 1) * per_sida])]
    antal = rader[0]["_antal"] if rader else conn.execute("SELECT COUNT(*) " + fran, param).fetchone()[0]
    # Brickor och dokumentets text för hela sidan i en fråga var, inte en per rad (analysen 2026-11-02, 3.2).
    ids = [r["id"] for r in rader]
    ph = ",".join("?" * len(ids))
    taggar, texter = {}, {}
    if ids:
        for t in conn.execute("SELECT ht.handling_id, tg.id, tg.namn FROM handling_tagg ht JOIN tagg tg ON tg.id = ht.tagg_id "
                              f"WHERE ht.handling_id IN ({ph}) AND tg.godkand = 1 ORDER BY tg.namn", ids):
            taggar.setdefault(t[0], []).append({"id": t[1], "namn": t[2]})
        if alla_pos_term:
            # Sökindexet har texten ur filerna (intake.handling_text); den behöver inte läsas ur lagret igen.
            texter = {t[0]: t[1] or "" for t in conn.execute(
                f"SELECT rowid, extraherad_text FROM fts_handling WHERE rowid IN ({ph})", ids)}
    for r in rader:
        r["taggar"] = taggar.get(r["id"], [])
        r["lagrum"] = json.loads(r["sekretess_lagrum"] or "[]")
        r["dolda"] = json.loads(r["sekretess_falt"] or "[]")
        r["utdrag"] = (_utdrag(conn, r["id"], alla_pos_term, texter.get(r["id"]))
                       if alla_pos_term and not (SKYDDA_INNEHALL.get() and _markerad(r)) else None)
    if alla_pos_term and rader:
        _traff_i_for_rader(conn, rader, alla_pos_term)
    return {"rader": rader, "antal": antal, "sida": sida, "sidor": max(1, -(-antal // per_sida)),
            "sort": sort, "ordning": ordning, "termer": [(t, False) for t in alla_pos_term]}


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

    # Filnamnen: en fråga per term för hela sidan.
    filnamn = {t: {row[0] for row in conn.execute(
        f"SELECT DISTINCT handling_id FROM fil WHERE handling_id IN ({','.join('?' for _ in ids)}) "
        "AND ulower(COALESCE(ursprungsnamn, '')) LIKE ? ESCAPE '\\'", ids + [_like(t)])} for t in termer}

    # För varje rad: alla fält där varje term finns (inte bara det första). Inget av dem: "ovrigt"
    # (lagrum, process, koder, datum eller handlingsnummer).
    if SKYDDA_INNEHALL.get():  # ingen ledtråd om texten eller filnamnet i en markerad handling (granskningen 2026-11-18)
        dolda = {r["id"] for r in rader if _markerad(r)}
        fts_traff = {k: v for k, v in fts_traff.items() if k not in dolda}
        filnamn = {t: s - dolda for t, s in filnamn.items()}
    for r in rader:
        traff_i = set()
        for t in termer:
            falt = set()
            if t in (r.get("beskrivning") or "").lower() and not (
                    SKYDDA_INNEHALL.get() and "beskrivning" in (r.get("sekretess_falt") or "")):
                falt.add("beskrivning")
            if (t in (r.get("avsandare") or "").lower() or t in (r.get("mottagare") or "").lower()) and not (
                    SKYDDA_INNEHALL.get() and _markerad(r)):
                falt.add("avsandare_mottagare")
            if t in fts_traff.get(r["id"], ()):
                falt.add("dokumentets_text")
            if t in ((r.get("arende_nr") or "") + " " + (r.get("arende_rubrik") or "")).lower():
                falt.add("arende")
            if any(t in (tagg.get("namn") or "").lower() for tagg in r.get("taggar", [])):
                falt.add("tagg")
            if r["id"] in filnamn[t]:
                falt.add("filnamn")
            traff_i |= falt or {"ovrigt"}
        r["traff_i"] = sorted(traff_i)


def _utdrag(conn, handling_id, termer, text=None):
    """Ett kort utdrag ur dokumentets text där första termen finns, med termerna markerade. text: texten ur
    sökindexet om den redan är hämtad."""
    from markupsafe import Markup, escape
    from .intake import handling_text
    text = re.sub(r"\s+", " ", handling_text(conn, handling_id) if text is None else text)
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


ARENDE_SORT = {"beslut": "COALESCE(beslut_typ, '')", "nr": "a.arende_nr", "rubrik": "ulower(a.rubrik)", "oppnad": "a.oppnad_at", "status": "a.status",
               "antal": "antal", "process": "COALESCE(processer, '')"}
# Ärendet har ingen egen process (användaren 2026-11-10): kolumnen och filtret Process gäller handlingarna i ärendet.
# Ett ärende med en sparad process sedan förut har den kvar (granskningen 2026-11-11, F29).
_ARENDE_PROCESSER = ("(SELECT GROUP_CONCAT(kod, ', ') FROM (SELECT DISTINCT h.process_kod AS kod FROM handling h "
                     "WHERE h.arende_id = a.id AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
                     "AND h.process_kod IS NOT NULL UNION SELECT a.process_kod WHERE a.process_kod IS NOT NULL ORDER BY 1))")


_SENASTE_BESLUT = "(SELECT s.typ FROM beslut s WHERE s.arende_id = a.id ORDER BY s.beslutat_at DESC, s.id DESC LIMIT 1)"

def handlingar_i_arendet(a):
    """SQL: antalet handlingar i ärendet med id a, räknat på ett sätt överallt (användaren 2026-10-11).
    Ärendets egna handlingar, de begärda handlingarna och begäran själv (en handling av typen Begäran; har den ingen
    egen rad i diariet räknas den ändå)."""
    return (f"((SELECT COUNT(*) FROM (SELECT h.id FROM handling h WHERE h.arende_id = {a} AND h.gallrad_at IS NULL "
            f"UNION SELECT bh.handling_id FROM begaran_handling bh JOIN begaran bx ON bx.id = bh.begaran_id WHERE bx.arende_id = {a} "
            f"UNION SELECT bx.kalla_handling_id FROM begaran bx WHERE bx.arende_id = {a} AND bx.kalla_handling_id IS NOT NULL)) "
            f"+ (SELECT COUNT(*) FROM begaran bx WHERE bx.arende_id = {a} AND bx.kalla_handling_id IS NULL))")

BESLUT_VAL = ("UTLAMNANDE", "DELVIS_AVSLAG", "AVSLAG")


def _arende_villkor(q="", status="", process="", typ="", beslut=""):
    villkor, par = [], []
    if UTAN_ELEVARENDEN.get():
        villkor.append(f"a.id NOT IN {elev_sql()}")
    if not MED_ERSATTA.get():
        villkor.append("a.ersatt_av IS NULL")
    # Beslut (användaren 2026-10-11, i stället för listan Senaste beslut): det senaste beslutet i ärendet, eller inget.
    if beslut in BESLUT_VAL:
        villkor.append(_SENASTE_BESLUT + " = ?"); par.append(beslut)
    elif beslut == "INGET":
        villkor.append(_SENASTE_BESLUT + " IS NULL")
    for t in [x for x in (q or "").split() if x.strip()]:
        # Ärendets nummer och rubrik, eller en handling i ärendet: beskrivningen eller dokumentets text (2026-10-08).
        fts = _fts(t.lower())
        villkor.append("(ulower(a.arende_nr || ' ' || a.rubrik) LIKE ? ESCAPE '\\' OR EXISTS (SELECT 1 FROM handling h "
                       "WHERE h.arende_id = a.id AND (" + _beskrivning_sql()
                       + (" OR " + _skyddat("h.id IN (SELECT rowid FROM fts_handling WHERE fts_handling MATCH ?)")
                          if fts else "") + ")))")
        par += [_like(t.lower()), _like(t.lower())] + ([fts] if fts else [])
    if status in ("OPPEN", "AVSLUTAD"):
        villkor.append("a.status = ?"); par.append(status)
    if process:
        villkor.append("(a.process_kod = ? OR EXISTS (SELECT 1 FROM handling h WHERE h.arende_id = a.id AND h.process_kod = ? "
                       "AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL))"); par += [process, process]
    # Typen (användaren 2026-10-09): begaran = båda sorternas begäran, annars en kod ur ARENDE_TYPER.
    # arende är det gamla namnet på Allmän (ARENDE) och fungerar fortfarande i sparade länkar.
    from .service import ARENDE_TYPER, BEGARAN_TYPER
    if typ == "begaran":
        villkor.append("a.typ LIKE 'BEGARAN%'")
    elif typ == "arende":
        villkor.append("a.typ = 'ARENDE'")
    elif typ in ARENDE_TYPER or typ in BEGARAN_TYPER:
        villkor.append("a.typ = ?"); par.append(typ)
    return (" WHERE " + " AND ".join(villkor) if villkor else ""), par


def arende_antal(conn, q="", status="", process="", typ="", beslut=""):
    forbered(conn)
    sql, par = _arende_villkor(q, status, process, typ, beslut)
    return conn.execute("SELECT COUNT(*) FROM arende a" + sql, par).fetchone()[0]


def arende_antal_per_typ(conn, q="", status="", process="", beslut=""):
    """Antal ärenden per typ i en enda GROUP BY-fråga (P4-5 / F2). Inkluderar '' (alla) och 'begaran'."""
    from .service import ARENDE_TYPER
    forbered(conn)
    sql, par = _arende_villkor(q, status, process, "", beslut)
    per = {r[0]: r[1] for r in conn.execute("SELECT a.typ, COUNT(*) FROM arende a" + sql + " GROUP BY a.typ", par)}
    ut = {"": sum(per.values()), "begaran": sum(n for t, n in per.items() if (t or "").startswith("BEGARAN"))}
    for t in ARENDE_TYPER:
        ut[t] = per.get(t, 0)
    for t, n in per.items():
        ut.setdefault(t, n)
    return ut


def arende_lista(conn, q="", status="", process="", typ="", sort="nr", ordning="fallande", per_sida=None, sida=1, beslut=""):
    """Ärendena i diariet, som egna poster (beslut av användaren 2026-09-28). q: ord i ärendenumret eller rubriken,
    eller i en handling i ärendet. Alla ord måste finnas. per_sida: en sida i taget (listan laddar mer när man
    rullar ned). Utan per_sida: alla."""
    forbered(conn)
    sql, par = _arende_villkor(q, status, process, typ, beslut)
    kol = ARENDE_SORT.get(sort, ARENDE_SORT["nr"])
    rikt = "ASC" if ordning == "stigande" else "DESC"
    grans = f" LIMIT {int(per_sida)} OFFSET {(max(1, int(sida)) - 1) * int(per_sida)}" if per_sida else ""
    rader = conn.execute(
        "SELECT a.id, a.arende_nr, a.rubrik, a.typ, a.status, a.process_kod, a.oppnad_at, a.avslutad_at, a.ersatt_av, "
        "(SELECT e.arende_nr FROM arende e WHERE e.id = a.ersatt_av) AS ersatt_av_nr, "
        + _ARENDE_PROCESSER + " AS processer, "
        + handlingar_i_arendet("a.id") + " AS antal, "
        + _SENASTE_BESLUT + " AS beslut_typ, (SELECT MAX(s.beslutat_at) FROM beslut s WHERE s.arende_id = a.id) AS beslutat_at "
        "FROM arende a" + sql + f" ORDER BY {kol} {rikt}, a.arende_nr DESC" + grans, par).fetchall()
    return [dict(r) for r in rader]
