"""Bläddra i diariet och det öppna diariet för allmänheten (användaren 2026-10-10).

Bläddra visar diariet som ett träd: process (ur informationshanteringsplanen) -> år -> ärenden och deras handlingar,
med taggarna som filter. Det öppna diariet (portalen) är samma träd utan inloggning, men bara med det som är säkert
att visa för vem som helst:

- Handlingen är granskad och godkänd av en människa, allmän (ALLMAN), inte gallrad och inte makulerad. Ett automatiskt
  godkännande (inställningen auto_godkann) räcker inte: allt som lämnas ut kontrolleras av en människa (2026-10-22).
- Utan sekretessmarkering: sekretessen är prövad (av AI-stödet eller en människa). Då visas PDF-versionen.
- Med sekretessmarkering: bara den maskerade versionen ur ett beslut om en begäran enligt offentlighetsprincipen,
  där inga sekretessbelagda uppgifter lämnades ut till just den sökande. Finns ingen sådan visas handlingen inte.
- Avsändare och mottagare visas aldrig i portalen (ofta privatpersoner). Den som vill veta mer begär ut handlingen.
- Personuppgifter i själva dokumentet svärtas i portalens kopia (publik_pdf): namnen i avsändare, mottagare och
  upprättad av, e-post, telefon och personnummer. Andra namn i texten hittar svärtningen inte. Därför visas en fil
  först när registratorn har läst den svärtade kopian och godkänt den (publik_godkand, säkerhetsgranskningen pass 03,
  punkt 10). Finns kvar ett namn, maskar registratorn handlingen eller markerar sekretess.
- Handlingar om en begäran visas aldrig: själva begäran, svaret (med länken till det som lämnades ut), fullmakter och
  mottagningsbevis. De säger vem som har begärt vad, och en länk i ett svar kan ge åtkomst till det som lämnades ut.

Ingen mappstruktur byggs på disk: diariet är det enda stället där handlingarna finns.
"""
import functools
import json
import re
from datetime import datetime, timezone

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
        if om.get("sekretess_utlamnas") or om.get("forbehall") or not om.get("fil_ids"):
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
# Elevärendens handlingar (användaren 2026-10-22): de syns i portalen först när de är rätt klassade och maskerade.
# En handling med markering syns bara som maskerad version (ett beslut). En utan markering syns bara när en människa
# har prövat sekretessen: AI-stödets prövning räcker inte, eftersom handlingarna nästan alltid handlar om en elev.
def _inte_elevarende():
    """SQL: handlingen hör inte direkt till ett elevärende. Listan kommer från service.ELEVARENDE_TYPER."""
    from .service import elevarende_ids_sql
    return f"COALESCE(h.arende_id, 0) NOT IN {elevarende_ids_sql()}"
_PROVAD_AV_MANNISKA = ("EXISTS (SELECT 1 FROM audit_logg l WHERE l.tabell = 'handling' AND l.rad_id = CAST(h.id AS TEXT) "
                       "AND l.aktor_typ = 'ANVANDARE' AND l.efter LIKE '%sekretess_lagrum%')")
_UTAN_MARKERING = ("COALESCE(h.sekretess_lagrum, '[]') IN ('[]', '') AND COALESCE(h.sekretess_falt, '[]') IN ('[]', '')")


_INTE_BEGARAN = (
    "COALESCE(h.arende_id, 0) NOT IN (SELECT id FROM arende WHERE typ LIKE 'BEGARAN%' OR typ = 'GDPR_RADERING') AND h.id NOT IN ("
    "SELECT x FROM (SELECT kalla_handling_id AS x FROM begaran UNION SELECT svar_handling_id FROM begaran "
    "UNION SELECT fullmakt_handling_id FROM begaran UNION SELECT mottagningsbevis_handling_id FROM begaran) "
    "WHERE x IS NOT NULL)")


def villkor(conn, publik, maskade=None):
    """SQL-villkor (med parametrar) för de handlingar som syns. publik: portalens regler."""
    if not publik:
        from .soklista import UTAN_ELEVARENDEN, inte_elev_sql
        if UTAN_ELEVARENDEN.get():  # revisorn: elevärendena bara anonymiserade, i en egen lista (2026-10-25)
            return "h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND " + inte_elev_sql(), []
        return "h.gallrad_at IS NULL AND h.makulerad_at IS NULL", []
    maskade_ids = list(publika_maskade(conn) if maskade is None else maskade)
    # En handling i ett ärende där någon har skyddade personuppgifter syns bara som en version som rektorn har prövat
    # (ett beslut), aldrig av sig själv: redan att handlingen finns kan visa var personen går i skolan (2026-10-23).
    from .service import skydd_sql
    sql = ("h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND h.granskad_av IS NOT NULL AND h.auto_godkand_at IS NULL "
           "AND h.allman_status = 'ALLMAN' AND " + _INTE_BEGARAN + " AND ((NOT " + skydd_sql() + " AND "
           + _UTAN_MARKERING + " AND " + _PROVAD
           + " AND (" + _inte_elevarende() + " OR " + _PROVAD_AV_MANNISKA + "))"
           + (f" OR h.id IN ({','.join('?' * len(maskade_ids))})" if maskade_ids else "") + ")")
    return sql, maskade_ids


def _datum_sql():
    return "COALESCE(h.inkom_at, h.upprattad_at)"


# Klagomål och elevärenden: rubriken är fritext, och den kan ha ett namn eller en klass. Det öppna diariet visar
# ärendets sort i stället, och söker inte på rubriken (T15, användaren 2026-11-14). Styrelsen får klagomålets tvättade
# rubrik; i elevärenden räcker sorten, som i utdraget till kommunen.
def _dolda_rubrik_typer():
    from .service import ELEVARENDE_TYPER, KLAGOMAL_TYPER
    return tuple(ELEVARENDE_TYPER) + tuple(KLAGOMAL_TYPER) + ("GDPR_RADERING",)
PUBLIKA_FACETTER = ("amne", "dokumenttyp", "verksamhet", "motpart")


def publik_rubrik(typ, rubrik):
    """Ärendets rubrik i det öppna diariet."""
    from .service import ARENDE_TYPER, BEGARAN_TYPER, ELEVARENDE_TYPER
    if typ in _dolda_rubrik_typer():
        namn = {**ARENDE_TYPER, **BEGARAN_TYPER}.get(typ, "Ärende")
        return f"{namn} (elevärende)" if typ in ELEVARENDE_TYPER else namn
    return rubrik


def _filter(conn, publik, process=None, ar=None, taggar=(), q=""):
    sql, par = villkor(conn, publik)
    if process:
        sql += " AND h.process_kod = ?"; par.append(process)
    if ar:
        sql += f" AND substr({_datum_sql()}, 1, 4) = ?"; par.append(str(ar))
    for t in taggar:
        fac_filter = f" AND tg.facett IN ({', '.join(repr(f) for f in PUBLIKA_FACETTER)})" if publik else ""
        sql += (" AND EXISTS (SELECT 1 FROM handling_tagg ht JOIN tagg tg ON tg.id = ht.tagg_id "
                f"WHERE ht.handling_id = h.id AND tg.slug = ? AND tg.godkand = 1{fac_filter})")
        par.append(t)
    q = " ".join((q or "").split())[:100]
    if q:
        # Portalen söker inte i dokumentens text: en träff på ett namn skulle visa att namnet står i handlingen.
        lik = "%" + q.replace("%", "").replace("_", "") + "%"
        from .soklista import _skyddat
        from .service import handling_for_diarienummer
        text = _skyddat("EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id AND f.roll IN ('ORIGINAL', 'BILAGA') "
                        "AND f.extraherad_text LIKE ?)")
        oppet_arende = "COALESCE(a.sekretess_lagrum, '[]') IN ('[]', '')"  # ett hemligt ärendes nummer röjs inte av en träff
        delar = ["h.beskrivning LIKE ?", "h.lopnr LIKE ?", f"({oppet_arende} AND a.arende_nr LIKE ?)" if publik else "a.arende_nr LIKE ?",
                 (f"{oppet_arende} "
                  f"AND COALESCE(a.typ, '') NOT IN ({', '.join(repr(t) for t in _dolda_rubrik_typer())}) AND a.rubrik LIKE ?"
                  if publik else "a.rubrik LIKE ?")]
        par += [lik, lik, lik, lik]
        if not publik:
            delar.append(text)
            par.append(lik)
        # Fullt diarienummer (2026-0004-00017) hittas via samma uppslag som i Sök. Villkoret ovan (villkor(conn,
        # publik)) begränsar alltid träffarna; en icke-publik handling ger därför samma svar som ett okänt nummer.
        if (hid := handling_for_diarienummer(conn, q)) is not None:
            delar.append("h.id = ?")
            par.append(hid)
        sql += " AND (" + " OR ".join(delar) + ")"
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
    # Totalt: alla handlingar som syns, också de som inte har någon process än (G22, genomgång 2026-12-05: förut bara
    # summan av processerna, så Bläddra visade färre handlingar än Sök).
    totalt = conn.execute("SELECT COUNT(*) " + bas + sql, par).fetchone()[0]
    ut = {"processer": processer, "ar": [], "arenden": [], "fria": [], "taggar": [], "antal": 0, "senaste": [], "platt": False,
          "totalt": totalt, "utan_process": totalt - sum(p["antal"] for p in processer)}
    if process:
        sql, par = _filter(conn, publik, process=process, taggar=taggar, q=q)
        ut["ar"] = [dict(r) for r in conn.execute(
            f"SELECT substr({_datum_sql()}, 1, 4) AS ar, COUNT(*) AS antal " + bas + sql
            + " GROUP BY 1 HAVING ar IS NOT NULL ORDER BY 1 DESC", par)]
        ut["platt"] = not ar and not q and not taggar and (
            len(ut["ar"]) <= 1 or sum(x["antal"] for x in ut["ar"]) <= 25
        )
    sql, par = _filter(conn, publik, process=process, ar=ar, taggar=taggar, q=q)
    fac_tagg = f" AND tg.facett IN ({', '.join(repr(f) for f in PUBLIKA_FACETTER)})" if publik else ""
    ut["taggar"] = [dict(r) for r in conn.execute(
        f"SELECT tg.slug, tg.namn, COUNT(*) AS antal FROM handling_tagg ht JOIN tagg tg ON tg.id = ht.tagg_id "
        f"WHERE tg.godkand = 1{fac_tagg} AND ht.handling_id IN (SELECT h.id " + bas + sql + ") "
        "GROUP BY tg.id ORDER BY antal DESC, tg.namn LIMIT 20", par)]
    if not ((process and (ar or ut["platt"])) or q or taggar):
        if not process:  # startsidan: de senaste handlingarna, så att sidan inte är tom (2026-10-11)
            sql, par = _filter(conn, publik)
            ut["senaste"] = [_utan_hemligt_nr(dict(r, markerad=bool(json.loads(r["sekretess_lagrum"] or "[]"))), publik)
                             for r in conn.execute(
                "SELECT h.id, h.lopnr, h.beskrivning, h.riktning, h.process_kod, " + _datum_sql() + " AS datum, "
                "h.sekretess_lagrum, a.arende_nr, a.sekretess_lagrum AS a_sekretess " + bas + sql + " ORDER BY datum DESC, h.id DESC LIMIT 6", par)]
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
            rubrik = publik_rubrik(r["a_typ"], r["a_rubrik"]) if publik else r["a_rubrik"]
            a = arenden.setdefault(r["a_id"], {"id": r["a_id"], "arende_nr": r["arende_nr"], "rubrik": rubrik,
                                               "typ": typer.get(r["a_typ"], r["a_typ"]), "status": r["a_status"],
                                               "handlingar": []})
            a["handlingar"].append(r)
        else:
            ut["fria"].append(_utan_hemligt_nr(r, publik))
    ut["arenden"] = list(arenden.values())
    return ut


def _utan_hemligt_nr(r, publik):
    """Portalen: är ärendet sekretessmarkerat visas inte dess nummer, inte heller som början på diarienumret."""
    if publik and json.loads(r["a_sekretess"] or "[]"):
        r["arende_nr"] = None
    return r


def publik_handling(conn, hid, maskade=None):
    """En handling i portalen, med de filer som får visas, eller None."""
    if maskade is None:
        maskade = publika_maskade(conn)
    sql, par = villkor(conn, True, maskade=maskade)
    h = conn.execute("SELECT h.id, h.lopnr, h.beskrivning, h.riktning, h.process_kod, h.sekretess_lagrum, "
                     + _datum_sql() + " AS datum, a.id AS a_id, a.arende_nr, a.rubrik AS a_rubrik, a.typ AS a_typ, "
                     "a.sekretess_lagrum AS a_sekretess, p.namn AS process_namn "
                     "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id LEFT JOIN process p ON p.kod = h.process_kod "
                     "WHERE h.id = ? AND " + sql, (hid, *par)).fetchone()
    if not h:
        return None
    h = dict(h)
    h["a_rubrik"] = publik_rubrik(h["a_typ"], h["a_rubrik"])
    if json.loads(h["a_sekretess"] or "[]"):
        h["a_id"] = h["arende_nr"] = h["a_rubrik"] = None
    from .service import diarienummer
    h["diarienr"] = diarienummer(h["lopnr"], h["arende_nr"])  # efter raden ovan: ett hemligt ärendes nummer visas inte
    if publik_godkand(conn, hid, maskade=maskade):
        h["filer"] = [f for f in publika_filer(conn, hid, maskade=maskade) if fil_kan_visas_publikt(conn, f["id"])]
    else:
        h["filer"] = []
    h["maskerad"] = bool(json.loads(h["sekretess_lagrum"] or "[]"))
    return h


def publik_hinder(conn, hid, portal=None, maskade=None):
    """Exakta, specifika skäl till att handlingen inte visas i Öppet diarium (tom lista = visas).
    Speglar villkor(conn, publik=True) direkt så förklaringen på /granskning alltid stämmer (användaren 2026-12-07)."""
    from .service import ELEVARENDE_TYPER, skydd_sql
    hinder = []
    ar_portal = portal_pa(conn) if portal is None else bool(portal)
    if not ar_portal:
        hinder.append("Det öppna diariet är avstängt i inställningarna.")
    h = conn.execute(
        "SELECT h.id, h.arende_id, h.allman_status, h.granskad_av, h.auto_godkand_at, "
        "h.gallrad_at, h.makulerad_at, h.sekretess_lagrum, h.sekretess_falt, h.sekretess_ai_at, "
        "a.typ AS arende_typ "
        "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = ?",
        (hid,),
    ).fetchone()
    if not h:
        return hinder or ["Handlingen finns inte."]
    if h["makulerad_at"]:
        hinder.append("Registreringen är makulerad.")
    if h["gallrad_at"]:
        hinder.append("Handlingen är gallrad.")
    if h["allman_status"] != "ALLMAN":
        status_skal = {
            "RINGA_BETYDELSE": "Handlingen är märkt som ringa betydelse (inte allmän handling).",
            "EJ_ALLMAN": "Handlingen är märkt som ej allmän handling.",
            "FORE_2027": "Handlingen är från före 2027-01-01 (inte allmän handling).",
        }.get(h["allman_status"], "Handlingen är inte allmän handling.")
        hinder.append(status_skal)
    if h["auto_godkand_at"]:
        hinder.append("Handlingen är bara automatiskt godkänd av AI-stödet och väntar på mänsklig granskning.")
    elif not h["granskad_av"]:
        hinder.append("Handlingen är inte granskad och godkänd av registrator än.")
    ar_begaran = conn.execute(
        f"SELECT 1 FROM handling h WHERE h.id = ? AND NOT ({_INTE_BEGARAN})",
        (hid,),
    ).fetchone() is not None
    if ar_begaran:
        hinder.append("Handlingar som hör till en begäran om allmän handling eller GDPR visas aldrig i Öppet diarium.")
    maskade = publika_maskade(conn) if maskade is None else maskade
    if hid not in maskade:
        har_skydd = conn.execute(
            f"SELECT 1 FROM handling h WHERE h.id = ? AND ({skydd_sql()})",
            (hid,),
        ).fetchone() is not None
        if har_skydd:
            hinder.append("Ärendet berör person med skyddade personuppgifter (visas bara med godkänd maskerad version).")
        try:
            lagrum = json.loads(h["sekretess_lagrum"] or "[]")
        except (TypeError, ValueError):
            lagrum = []
        try:
            falt = json.loads(h["sekretess_falt"] or "[]")
        except (TypeError, ValueError):
            falt = []
        if lagrum:
            hinder.append(
                f"Handlingen är sekretessmarkerad ({', '.join(lagrum)}) och saknar godkänd maskerad version för allmänheten."
            )
        elif falt:
            hinder.append("Handlingen har dolda fält i diariet och saknar godkänd maskerad version för allmänheten.")
        else:
            provad = conn.execute(
                f"SELECT 1 FROM handling h WHERE h.id = ? AND {_PROVAD}",
                (hid,),
            ).fetchone() is not None
            if h["arende_typ"] in ELEVARENDE_TYPER:
                provad_m = conn.execute(
                    f"SELECT 1 FROM handling h WHERE h.id = ? AND {_PROVAD_AV_MANNISKA}",
                    (hid,),
                ).fetchone() is not None
                if not provad_m:
                    hinder.append("Elevärendehandling — kräver mänsklig sekretessprövning före visning i Öppet diarium.")
            elif not provad:
                hinder.append("Sekretessen är inte prövad än (varken av AI-stödet eller en människa).")
    return hinder


def publika_filer(conn, hid, maskade=None):
    """Filerna som får visas i portalen: de maskerade versionerna, eller PDF-versionerna när inget är markerat."""
    maskade = (publika_maskade(conn) if maskade is None else maskade).get(hid)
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
    return {**dict(a), "rubrik": publik_rubrik(a["typ"], a["rubrik"]),
            "typ_text": {**ARENDE_TYPER, **BEGARAN_TYPER}.get(a["typ"], a["typ"]),
            "handlingar": synliga, "dolda": alla - len(synliga)}


# --- Personuppgifter i portalen (användaren 2026-10-10) ---------------------------------------------------------------
# Handlingen är allmän, men att lägga ut namn, e-postadresser, telefonnummer och personnummer på webben är en
# behandling av personuppgifter. Portalens PDF är därför alltid en kopia där sådant är svärtat, och sidorna är bilder
# (ingen text att kopiera fram). Den som vill se mer begär ut handlingen; då prövar skolan den som vanligt.
# Går det inte att se var uppgifterna står (en skannad sida utan text) visas filen inte alls.
_EPOST = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_TELEFON = re.compile(r"(?<![\w-])(?:\+46[\s-]?|0)\d{1,3}(?:[\s-]?\d{2,4}){2,4}(?![\w-])")
_PNR = re.compile(r"(?<![\w-])(?:19|20)?\d{2}(\d{2})(\d{2})[-+]?\d{4}(?![\w-])")
_HUVUD = re.compile(r"^\s*(Från|Till|Kopia|Hemlig kopia|Cc|Bcc|Svara till|From|To|Reply-To|Avsändare|Mottagare"
                    r"|Upprättad av|Skriven av)\s*:", re.I)
_ORG = re.compile(r"\b(AB|HB|KB|kommun|region|skola|skolan|förskola|förskolan|verket|inspektionen|facket|förening"
                  r"|stiftelse|myndighet|nämnd|företag)\b", re.I)


def _ar_pnr(m):
    manad, dag = int(m.group(1)), int(m.group(2))
    return 1 <= manad <= 12 and (1 <= dag <= 31 or 61 <= dag <= 91)


def _personer(conn, hid):
    """(fraser, ord): namn och adresser ur handlingens avsändare, mottagare och upprättad av. Ord är delarna i ett
    namn som ser ut att vara en persons (inte en organisations), så att "Hälsningar, Lina" också svärtas."""
    from .service import _namn_i_avsandare
    h = conn.execute("SELECT avsandare, mottagare, upprattad_av FROM handling WHERE id = ?", (hid,)).fetchone()
    fraser, ord_ = set(), set()
    for falt in (h or ()):
        for del_ in re.split(r"[,;\n]", falt or ""):
            fraser.update(_EPOST.findall(del_))
            namn = _namn_i_avsandare(del_)
            delar = namn.split()
            # Bara namn som ser ut att vara en persons. En organisations namn står kvar i texten (men inte i
            # brevhuvudet, som svärtas helt).
            if 2 <= len(delar) <= 4 and not _ORG.search(namn) and all(d[:1].isupper() for d in delar):
                fraser.add(namn)
                ord_.update(d.casefold() for d in delar if len(d) >= 2)
    return tuple(sorted(fraser)), tuple(sorted(ord_))


def _rutor(doc, fraser, ord_):
    """Rutorna att svärta, och om varje sida hade text att läsa. En sida utan text (en inskannad sida) kan inte
    kontrolleras, så då visas inte dokumentet (säkerhetsgranskningen pass 03)."""
    import pymupdf
    rutor, text = [], len(doc) > 0
    for s, page in enumerate(doc):
        rader = {}
        ord_pa_sidan = page.get_text("words")
        text = text and bool(ord_pa_sidan)
        for w in ord_pa_sidan:
            rader.setdefault((w[5], w[6]), []).append(w)
            if w[4].strip(".,;:()<>[]\"'!?").casefold() in ord_:
                rutor.append((s, pymupdf.Rect(w[:4])))
        for ord_i_rad in rader.values():
            rad = " ".join(w[4] for w in ord_i_rad)
            ram = pymupdf.Rect(ord_i_rad[0][:4])
            for w in ord_i_rad:
                ram |= pymupdf.Rect(w[:4])
            if _HUVUD.match(rad):
                # "Från: Lina Berg <lina.b@example.se>": allt efter etiketten.
                i = next(i for i, w in enumerate(ord_i_rad) if ":" in w[4])
                efter = ord_i_rad[i + 1:]
                if efter:
                    r = pymupdf.Rect(efter[0][:4])
                    for w in efter:
                        r |= pymupdf.Rect(w[:4])
                    rutor.append((s, r))
            traffar = _EPOST.findall(rad) + [m.group(0) for m in _TELEFON.finditer(rad)] + \
                [m.group(0) for m in _PNR.finditer(rad) if _ar_pnr(m)]
            for t in traffar:
                rutor += [(s, r) for r in page.search_for(t, clip=ram + (-2, -2, 2, 2))]
        for f in fraser:
            rutor += [(s, r) for r in page.search_for(f)]
    return rutor, text


def _kvar(doc, fraser):
    """Personuppgifter som fortfarande går att läsa som text (kontroll efter svärtningen)."""
    for page in doc:
        t = " ".join(page.get_text().split())
        if _EPOST.search(t) or any(_ar_pnr(m) for m in _PNR.finditer(t)) or _TELEFON.search(t) \
                or any(f.casefold() in t.casefold() for f in fraser):
            return True
    return False


@functools.lru_cache(maxsize=64)
def _svarta(bas_sha, text_sha, fraser, ord_):
    """PDF-bytes med personuppgifterna svärtade, rastrerad till bilder och utan metadata. None när det inte går."""
    import pymupdf
    from .store import get_store
    store = get_store()
    bas = pymupdf.open(stream=store.read(bas_sha))
    kalla = pymupdf.open(stream=store.read(text_sha)) if text_sha != bas_sha else bas
    ut = None
    try:
        if len(kalla) != len(bas):
            return None
        rutor, text = _rutor(kalla, fraser, ord_)
        # Maskinläst text (OCR) kan ha fel, så ett namn kan saknas i den. Ingen människa har kontrollerat svärtningen.
        from .skanning import maskinlast
        if not text or any(maskinlast(s) for s in kalla):
            return None
        har_textlager = text_sha == bas_sha
        for s, r in rutor:
            # På en text-PDF överlappar ordens rutor grannraden med några punkter: krymp högst 2,5 pt på höjden så
            # att grannraden inte försvinner. På redan rastrerade (MASKERAD) PDF:er saknas textlager; där måste hela
            # rutan täckas så att över- och underkant på bokstäverna inte blir läsbara.
            if har_textlager:
                h = min(2.5, r.height * 0.22)
                rect = pymupdf.Rect(r.x0 + 1, r.y0 + h, r.x1, r.y1 - h)
            else:
                rect = pymupdf.Rect(r.x0, r.y0, r.x1, r.y1)
            bas[s].add_redact_annot(rect, fill=(0, 0, 0))
        for page in bas:
            page.apply_redactions()
        if har_textlager and _kvar(bas, fraser):
            return None
        ut = pymupdf.open()
        for page in bas:
            pix = page.get_pixmap(matrix=pymupdf.Matrix(150 / 72, 150 / 72))
            ny = ut.new_page(width=page.rect.width, height=page.rect.height)
            ny.insert_image(page.rect, stream=pix.tobytes("png"))
        ut.set_metadata({})
        return ut.tobytes(garbage=4, deflate=True)
    finally:
        if kalla is not bas:
            kalla.close()
        bas.close()
        if ut is not None:
            ut.close()


def _indata(conn, fil_id):
    """(sha för filen, sha för texten, fraser, ord) som svärtningen bygger på, eller None."""
    f = conn.execute("SELECT handling_id, sha256, roll, harledd_fran FROM fil WHERE id = ?", (fil_id,)).fetchone()
    if not f:
        return None
    text_sha = f["sha256"]
    if f["roll"] == "MASKERAD":
        # Den maskerade versionen är redan bilder. Var namnen står läses ur PDF:en som maskerades (samma sidor).
        k = conn.execute(
            "SELECT sha256 FROM fil WHERE (id = ? AND mime = ?) OR (harledd_fran = ? AND roll = 'PDF') "
            "ORDER BY (id = ?) DESC, id DESC LIMIT 1", (f["harledd_fran"], PDF, f["harledd_fran"], f["harledd_fran"])
        ).fetchone()
        if not k:
            return None
        text_sha = k[0]
    return (f["sha256"], text_sha, *_personer(conn, f["handling_id"]))


@functools.lru_cache(maxsize=256)
def _kan_svarta(bas_sha, text_sha, fraser, ord_):
    """Snabb kontroll utan 150-dpi-rastrering om filen klarar samma svärtningsregler som _svarta (P4-9 / F3)."""
    import pymupdf
    from .store import get_store
    store = get_store()
    bas = pymupdf.open(stream=store.read(bas_sha))
    kalla = pymupdf.open(stream=store.read(text_sha)) if text_sha != bas_sha else bas
    try:
        if len(kalla) != len(bas):
            return False
        rutor, text = _rutor(kalla, fraser, ord_)
        from .skanning import maskinlast
        if not text or any(maskinlast(s) for s in kalla):
            return False
        if text_sha == bas_sha:
            for s, r in rutor:
                h = min(2.5, r.height * 0.22)
                rect = pymupdf.Rect(r.x0 + 1, r.y0 + h, r.x1, r.y1 - h)
                bas[s].add_redact_annot(rect, fill=(0, 0, 0))
            for page in bas:
                page.apply_redactions()
            if _kvar(bas, fraser):
                return False
        return True
    finally:
        if kalla is not bas:
            kalla.close()
        bas.close()


def fil_kan_visas_publikt(conn, fil_id):
    """Kan filen svärtas och visas i portalen utan att rastrera varje sida till PNG (P4-9 / F3)?"""
    indata = _indata(conn, fil_id)
    if not indata:
        return False
    try:
        return _kan_svarta(*indata)
    except Exception as e:  # en trasig PDF visas inte
        print(f"fil_kan_visas_publikt {fil_id}: {e}")
        return False


def svart_kopia(conn, fil_id):
    """PDF:en med personuppgifterna svärtade, utan att någon har godkänt den (för personalens förhandsvisning och
    revisorn). None: går inte att svärta."""
    indata = _indata(conn, fil_id)
    if not indata:
        return None
    try:
        return _svarta(*indata)
    except Exception as e:  # en trasig PDF visas inte
        print(f"svart_kopia {fil_id}: {e}")
        return None


def publik_summa(conn, hid, maskade=None):
    """Kontrollsumma för det portalen skulle visa för handlingen: filerna och det som svärtas. Ändras något (en ny
    fil, en ny avsändare, en maskerad version), gäller ett godkännande inte längre. None: inga filer att visa."""
    import hashlib
    filer = [(f["id"], _indata(conn, f["id"])) for f in publika_filer(conn, hid, maskade=maskade)]
    if not filer:
        return None
    return hashlib.sha256(json.dumps(filer, ensure_ascii=False).encode("utf-8")).hexdigest()[:32]


def publik_godkand(conn, hid, maskade=None):
    """Har en person kontrollerat svärtningen av det som visas nu (säkerhetsgranskningen pass 03, punkt 10)?
    Svärtningen tar bara namnen i avsändare, mottagare och upprättad av; andra namn i texten ser bara en människa."""
    r = conn.execute("SELECT publik_godkand FROM handling WHERE id = ?", (hid,)).fetchone()
    return bool(r and r[0] and r[0] == publik_summa(conn, hid, maskade=maskade))


def publik_pdf(conn, fil_id):
    """PDF:en som portalen visar för en fil (ur publika_filer): personuppgifterna svärtade, och en person har godkänt
    kopian (publik_godkand). None: visas inte."""
    f = conn.execute("SELECT handling_id FROM fil WHERE id = ?", (fil_id,)).fetchone()
    if not f or not publik_godkand(conn, f["handling_id"]):
        return None
    return svart_kopia(conn, fil_id)


def godkann_publik(conn, hid, user, summa):
    """Registratorn har läst de svärtade kopiorna och godkänner dem för det öppna diariet."""
    from .db import logg
    from .eht_anonym import Andrad
    if not summa or summa != publik_summa(conn, hid):
        raise Andrad("Kopiorna har ändrats sedan du öppnade sidan. Läs dem igen innan du godkänner dem.")
    if not any(fil_kan_visas_publikt(conn, f["id"]) for f in publika_filer(conn, hid)):
        raise Andrad("Filen går inte att visa i det öppna diariet, så den går inte att godkänna.")
    with conn:
        conn.execute("UPDATE handling SET publik_godkand = ?, publik_godkand_av = ?, publik_godkand_at = ?, "
                     "publik_nej = NULL, publik_nej_av = NULL, publik_nej_at = NULL WHERE id = ?",
                     (summa, user["id"], datetime.now(timezone.utc).isoformat(timespec="seconds"), hid))
        logg(conn, "ANVANDARE", "UPDATE", "handling", hid, efter=json.dumps({"publik_godkand": True}),
             kanal="ui", aktor_id=str(user["id"]))


def neka_publik(conn, hid, user, summa):
    """Registratorn väljer att filerna inte visas i det öppna diariet (användaren 2026-12-23). Handlingen står kvar där
    utan fil, så att den går att begära ut. Ett tidigare godkännande tas bort. Valet gäller det som visas nu, som
    godkännandet: ändras något får registratorn läsa den nya kopian."""
    from .db import logg
    from .eht_anonym import Andrad
    if not summa or summa != publik_summa(conn, hid):
        raise Andrad("Kopiorna har ändrats sedan du öppnade sidan. Läs dem igen innan du väljer.")
    with conn:
        conn.execute("UPDATE handling SET publik_nej = ?, publik_nej_av = ?, publik_nej_at = ?, "
                     "publik_godkand = NULL, publik_godkand_av = NULL, publik_godkand_at = NULL WHERE id = ?",
                     (summa, user["id"], datetime.now(timezone.utc).isoformat(timespec="seconds"), hid))
        logg(conn, "ANVANDARE", "UPDATE", "handling", hid, efter=json.dumps({"publik_nej": True}),
             kanal="ui", aktor_id=str(user["id"]))


def publik_lage(conn, hid):
    """Registratorns beslut om det som portalen skulle visa nu: "godkand", "nekad", "vantar", eller None (inga filer)."""
    summa = publik_summa(conn, hid)
    if not summa:
        return None
    r = conn.execute("SELECT publik_godkand, publik_nej FROM handling WHERE id = ?", (hid,)).fetchone()
    return "godkand" if r[0] == summa else "nekad" if r[1] == summa else "vantar"


def att_godkanna(conn, hid=None):
    """Handlingar som portalen skulle visa filer för, men där registratorn varken har godkänt de svärtade kopiorna
    eller valt att inte visa dem. Med hid: bara den handlingen."""
    if not portal_pa(conn):
        return []
    sql, par = villkor(conn, True)
    if hid is not None:
        sql, par = f"h.id = ? AND {sql}", [hid, *par]
    return [r[0] for r in conn.execute(f"SELECT h.id FROM handling h WHERE {sql} ORDER BY h.id", par)
            if publik_lage(conn, r[0]) == "vantar"]
