"""Bläddra i diariet och det öppna diariet för allmänheten (användaren 2026-10-10).

Bläddra visar diariet som ett träd: process (ur informationshanteringsplanen) -> år -> ärenden och deras handlingar,
med taggarna som filter. Det öppna diariet (portalen) är samma träd utan inloggning, men bara med det som är säkert
att visa för vem som helst:

- Handlingen är granskad och godkänd av en människa, allmän (ALLMAN), inte gallrad och inte makulerad.
- Utan sekretessmarkering: sekretessen är prövad (av AI-stödet eller en människa). Då visas PDF-versionen.
- Med sekretessmarkering: bara den maskerade versionen ur ett beslut om en begäran enligt offentlighetsprincipen,
  där inga sekretessbelagda uppgifter lämnades ut till just den sökande. Finns ingen sådan visas handlingen inte.
- Avsändare och mottagare visas aldrig i portalen (ofta privatpersoner). Den som vill veta mer begär ut handlingen.
- Handlingar om en begäran visas aldrig: själva begäran, svaret (med länken till det som lämnades ut), fullmakter och
  mottagningsbevis. De säger vem som har begärt vad, och en länk i ett svar kan ge åtkomst till det som lämnades ut.

Ingen mappstruktur byggs på disk: diariet är det enda stället där handlingarna finns.
"""
import json

PDF = "application/pdf"


def portal_pa(conn):
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'portal'").fetchone()
    return bool(r and r[0] == "pa")


def publika_maskade(conn):
    """{handling_id: [fil_id]}: maskerade versioner som får visas för vem som helst. Den senaste beslutets filer
    gäller. Bara beslut om en begäran om allmän handling (inte GDPR) där sekretessen inte lämnades ut till sökanden."""
    ut = {}
    for b in conn.execute("SELECT b.id, b.omfattning FROM beslut b JOIN arende a ON a.id = b.arende_id "
                          "WHERE a.typ = 'BEGARAN_TF' AND b.typ IN ('UTLAMNANDE', 'DELVIS_AVSLAG') ORDER BY b.id"):
        try:
            om = json.loads(b["omfattning"] or "{}")
        except ValueError:
            continue
        if om.get("sekretess_utlamnas") or not om.get("fil_ids"):
            continue
        ids = [int(i) for i in om["fil_ids"] if str(i).isdecimal()]
        rader = conn.execute(f"SELECT id, handling_id FROM fil WHERE roll = 'MASKERAD' AND mime = ? "
                             f"AND id IN ({','.join('?' * len(ids))})", (PDF, *ids)).fetchall() if ids else []
        per = {}
        for f in rader:
            per.setdefault(f["handling_id"], []).append(f["id"])
        ut.update(per)  # ett senare beslut ersätter ett tidigare för samma handling
    return ut


# En handling utan markering är säker när sekretessen är prövad: av AI-stödet, eller av en människa som har ändrat
# markeringen (står i loggen).
_PROVAD = ("(h.sekretess_ai_at IS NOT NULL OR EXISTS (SELECT 1 FROM audit_logg l WHERE l.tabell = 'handling' "
           "AND l.rad_id = CAST(h.id AS TEXT) AND l.aktor_typ = 'ANVANDARE' AND l.efter LIKE '%sekretess_lagrum%'))")
_UTAN_MARKERING = ("COALESCE(h.sekretess_lagrum, '[]') IN ('[]', '') AND COALESCE(h.sekretess_falt, '[]') IN ('[]', '')")


_INTE_BEGARAN = (
    "COALESCE(h.arende_id, 0) NOT IN (SELECT id FROM arende WHERE typ LIKE 'BEGARAN%') AND h.id NOT IN ("
    "SELECT x FROM (SELECT kalla_handling_id AS x FROM begaran UNION SELECT svar_handling_id FROM begaran "
    "UNION SELECT fullmakt_handling_id FROM begaran UNION SELECT mottagningsbevis_handling_id FROM begaran) "
    "WHERE x IS NOT NULL)")


def villkor(conn, publik):
    """SQL-villkor (med parametrar) för de handlingar som syns. publik: portalens regler."""
    if not publik:
        return "h.gallrad_at IS NULL AND h.makulerad_at IS NULL", []
    maskade = list(publika_maskade(conn))
    sql = ("h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND h.granskad_av IS NOT NULL "
           "AND h.allman_status = 'ALLMAN' AND " + _INTE_BEGARAN + " AND ((" + _UTAN_MARKERING + " AND " + _PROVAD + ")"
           + (f" OR h.id IN ({','.join('?' * len(maskade))})" if maskade else "") + ")")
    return sql, maskade


def _datum_sql():
    return "COALESCE(h.inkom_at, h.upprattad_at)"


def _filter(conn, publik, process=None, ar=None, taggar=(), q=""):
    sql, par = villkor(conn, publik)
    if process:
        sql += " AND h.process_kod = ?"; par.append(process)
    if ar:
        sql += f" AND substr({_datum_sql()}, 1, 4) = ?"; par.append(str(ar))
    for t in taggar:
        sql += (" AND EXISTS (SELECT 1 FROM handling_tagg ht JOIN tagg tg ON tg.id = ht.tagg_id "
                "WHERE ht.handling_id = h.id AND tg.slug = ?)")
        par.append(t)
    q = " ".join((q or "").split())[:100]
    if q:
        # Portalen söker i texten bara för handlingar utan markering: den maskerade texten finns inte som text.
        lik = "%" + q.replace("%", "").replace("_", "") + "%"
        text = ("EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id AND f.roll IN ('ORIGINAL', 'BILAGA') "
                "AND f.extraherad_text LIKE ?)")
        sql += (" AND (h.beskrivning LIKE ? OR h.lopnr LIKE ? OR a.arende_nr LIKE ? OR "
                + ("(a.sekretess_lagrum IS NULL OR a.sekretess_lagrum IN ('[]', '')) AND a.rubrik LIKE ?" if publik
                   else "a.rubrik LIKE ?")
                + " OR (" + (_UTAN_MARKERING + " AND " if publik else "") + text + "))")
        par += [lik, lik, lik, lik, lik]
    return sql, par


def trad(conn, publik=False, process=None, ar=None, taggar=(), q=""):
    """Bläddringsträdet för sidan. Processer och år med antal, taggar i urvalet, och på sista nivån (process och år
    valda, eller en sökning) ärendena med sina handlingar och handlingarna utan ärende."""
    from .service import ARENDE_TYPER, BEGARAN_TYPER
    bas = "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE "
    sql, par = _filter(conn, publik, taggar=taggar, q=q)
    processer = [dict(r) for r in conn.execute(
        "SELECT p.kod, p.namn, COUNT(h.id) AS antal FROM process p JOIN (SELECT h.id, h.process_kod " + bas + sql
        + ") h ON h.process_kod = p.kod GROUP BY p.kod ORDER BY p.kod", par)]
    ut = {"processer": processer, "ar": [], "arenden": [], "fria": [], "taggar": [], "antal": 0}
    if process:
        sql, par = _filter(conn, publik, process=process, taggar=taggar, q=q)
        ut["ar"] = [dict(r) for r in conn.execute(
            f"SELECT substr({_datum_sql()}, 1, 4) AS ar, COUNT(*) AS antal " + bas + sql
            + " GROUP BY 1 HAVING ar IS NOT NULL ORDER BY 1 DESC", par)]
    sql, par = _filter(conn, publik, process=process, ar=ar, taggar=taggar, q=q)
    ut["taggar"] = [dict(r) for r in conn.execute(
        "SELECT tg.slug, tg.namn, COUNT(*) AS antal FROM handling_tagg ht JOIN tagg tg ON tg.id = ht.tagg_id "
        "WHERE tg.godkand = 1 AND ht.handling_id IN (SELECT h.id " + bas + sql + ") "
        "GROUP BY tg.id ORDER BY antal DESC, tg.namn LIMIT 20", par)]
    if not ((process and ar) or q or taggar):
        return ut
    rader = [dict(r) for r in conn.execute(
        "SELECT h.id, h.lopnr, h.beskrivning, h.riktning, " + _datum_sql() + " AS datum, h.sekretess_lagrum, "
        "a.id AS a_id, a.arende_nr, a.rubrik AS a_rubrik, a.typ AS a_typ, a.status AS a_status, "
        "a.sekretess_lagrum AS a_sekretess " + bas + sql + " ORDER BY a.arende_nr IS NULL, a.arende_nr DESC, datum DESC "
        "LIMIT 500", par)]
    ut["antal"] = len(rader)
    typer = {**ARENDE_TYPER, **BEGARAN_TYPER}
    arenden = {}
    for r in rader:
        r["markerad"] = bool(json.loads(r["sekretess_lagrum"] or "[]"))
        # Portalen visar inte ett ärende med egen sekretessmarkering: handlingen står då utan ärende.
        if r["a_id"] and not (publik and json.loads(r["a_sekretess"] or "[]")):
            a = arenden.setdefault(r["a_id"], {"id": r["a_id"], "arende_nr": r["arende_nr"], "rubrik": r["a_rubrik"],
                                               "typ": typer.get(r["a_typ"], r["a_typ"]), "status": r["a_status"],
                                               "handlingar": []})
            a["handlingar"].append(r)
        else:
            ut["fria"].append(r)
    ut["arenden"] = list(arenden.values())
    return ut


def publik_handling(conn, hid):
    """En handling i portalen, med de filer som får visas, eller None."""
    sql, par = villkor(conn, True)
    h = conn.execute("SELECT h.id, h.lopnr, h.beskrivning, h.riktning, h.process_kod, h.sekretess_lagrum, "
                     + _datum_sql() + " AS datum, a.id AS a_id, a.arende_nr, a.rubrik AS a_rubrik, "
                     "a.sekretess_lagrum AS a_sekretess, p.namn AS process_namn "
                     "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id LEFT JOIN process p ON p.kod = h.process_kod "
                     "WHERE h.id = ? AND " + sql, (hid, *par)).fetchone()
    if not h:
        return None
    h = dict(h)
    if json.loads(h["a_sekretess"] or "[]"):
        h["a_id"] = h["arende_nr"] = h["a_rubrik"] = None
    h["filer"] = publika_filer(conn, hid)
    h["maskerad"] = bool(json.loads(h["sekretess_lagrum"] or "[]"))
    return h


def publika_filer(conn, hid):
    """Filerna som får visas i portalen: de maskerade versionerna, eller PDF-versionerna när inget är markerat."""
    maskade = publika_maskade(conn).get(hid)
    h = conn.execute("SELECT sekretess_lagrum, sekretess_falt FROM handling WHERE id = ?", (hid,)).fetchone()
    if not h:
        return []
    markerad = json.loads(h["sekretess_lagrum"] or "[]") or json.loads(h["sekretess_falt"] or "[]")
    if maskade:
        ids = maskade
    elif markerad:
        return []
    else:
        # PDF-kopian av varje fil, eller filen själv när den är en PDF.
        ids = [r[0] for r in conn.execute(
            "SELECT COALESCE((SELECT k.id FROM fil k WHERE k.harledd_fran = f.id AND k.roll = 'PDF' ORDER BY k.id DESC "
            "LIMIT 1), CASE WHEN f.mime = ? THEN f.id END) FROM fil f WHERE f.handling_id = ? "
            "AND f.roll IN ('ORIGINAL', 'BILAGA') ORDER BY f.id", (PDF, hid)) if r[0]]
    return [dict(r) for r in conn.execute(
        f"SELECT id, ursprungsnamn, storlek, roll FROM fil WHERE id IN ({','.join('?' * len(ids))}) ORDER BY id",
        ids)] if ids else []


def publik_arende(conn, aid):
    """Ett ärende i portalen med de handlingar som syns, eller None. Antalet som inte syns följer med."""
    a = conn.execute("SELECT id, arende_nr, rubrik, typ, status, oppnad_at, sekretess_lagrum FROM arende WHERE id = ?",
                     (aid,)).fetchone()
    if not a or json.loads(a["sekretess_lagrum"] or "[]"):
        return None
    sql, par = villkor(conn, True)
    synliga = [dict(r) for r in conn.execute(
        "SELECT h.id, h.lopnr, h.beskrivning, h.riktning, h.sekretess_lagrum, " + _datum_sql() + " AS datum "
        "FROM handling h WHERE h.arende_id = ? AND " + sql + " ORDER BY datum", (aid, *par))]
    if not synliga:
        return None
    for r in synliga:
        r["markerad"] = bool(json.loads(r["sekretess_lagrum"] or "[]"))
    alla = conn.execute("SELECT COUNT(*) FROM handling WHERE arende_id = ? AND gallrad_at IS NULL "
                        "AND makulerad_at IS NULL", (aid,)).fetchone()[0]
    from .service import ARENDE_TYPER, BEGARAN_TYPER
    return {**dict(a), "typ_text": {**ARENDE_TYPER, **BEGARAN_TYPER}.get(a["typ"], a["typ"]),
            "handlingar": synliga, "dolda": alla - len(synliga)}
