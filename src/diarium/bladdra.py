"""Bläddra i diariet och det öppna diariet för allmänheten (användaren 2026-10-10).

Bläddra visar diariet som ett träd: process (ur informationshanteringsplanen) -> år -> ärenden och deras handlingar,
med taggarna som filter. Det öppna diariet (portalen) är samma träd utan inloggning, men bara med det som är säkert
att visa för vem som helst:

- Handlingen är granskad och godkänd av en människa, allmän (ALLMAN), inte gallrad och inte makulerad. Ett automatiskt
  godkännande (inställningen auto_godkann) räcker inte: allt som lämnas ut kontrolleras av en människa (2026-10-22).
- Utan sekretessmarkering: sekretessen är prövad (av AI-stödet eller en människa). Då visas PDF-versionen.
- Med sekretessmarkering: PDF-versionen med allmänhetens maskning, som AI-stödet föreslog när handlingen klassades
  (docs/plan/2026-12-23_oppet_diarium_maskning.md). Eller den maskerade versionen ur ett beslut om en begäran där inga
  sekretessbelagda uppgifter lämnades ut till just den sökande. Annars visas handlingen inte.
- Allt är offentligt om inte en sekretessregel gäller. Inget maskas för att det är ett namn, en e-postadress eller ett
  telefonnummer (användaren 2026-12-23). En fil visas först när registratorn har läst kopian och godkänt den
  (publik_godkand, säkerhetsgranskningen pass 03, punkt 10).
- Avsändare och mottagare visas inte i listan i portalen. Den som vill veta mer begär ut handlingen.
- Handlingar om en begäran visas aldrig: själva begäran, svaret (med länken till det som lämnades ut), fullmakter och
  mottagningsbevis. De säger vem som har begärt vad, och en länk i ett svar kan ge åtkomst till det som lämnades ut.

Ingen mappstruktur byggs på disk: diariet är det enda stället där handlingarna finns.
"""
import functools
import json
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


def villkor(conn, publik, maskade=None, ko=False):
    """SQL-villkor (med parametrar) för de handlingar som syns. publik: portalens regler. En sekretessmarkerad handling
    med allmänhetens maskning syns när registratorn har godkänt kopian; ko: också innan, för registratorns kö."""
    if not publik:
        from .soklista import UTAN_ELEVARENDEN, inte_elev_sql
        if UTAN_ELEVARENDEN.get():  # revisorn: elevärendena bara anonymiserade, i en egen lista (2026-10-25)
            return "h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND " + inte_elev_sql(), []
        return "h.gallrad_at IS NULL AND h.makulerad_at IS NULL", []
    maskade_ids = list(publika_maskade(conn) if maskade is None else maskade)
    # En handling i ett ärende där någon har skyddade personuppgifter syns bara som en version som rektorn har prövat
    # (ett beslut), aldrig av sig själv: redan att handlingen finns kan visa var personen går i skolan (2026-10-23).
    from .service import skydd_sql
    elev = "(" + _inte_elevarende() + " OR " + _PROVAD_AV_MANNISKA + ")"
    sql = ("h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND h.granskad_av IS NOT NULL AND h.auto_godkand_at IS NULL "
           "AND h.allman_status = 'ALLMAN' AND " + _INTE_BEGARAN + " AND (NOT " + skydd_sql() + " AND ("
           + "(" + _UTAN_MARKERING + " AND " + _PROVAD + " AND " + elev + ")"
           + " OR (NOT " + _UTAN_MARKERING + " AND " + _HAR_PUBLIKA_RUTOR + " AND " + elev
           + ("" if ko else " AND h.publik_godkand IS NOT NULL") + "))"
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
        h["filer"] = publika_filer(conn, hid, maskade=maskade)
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
        "h.publik_godkand, a.typ AS arende_typ "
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
        har_rutor = conn.execute(f"SELECT 1 FROM handling h WHERE h.id = ? AND {_HAR_PUBLIKA_RUTOR}", (hid,)).fetchone()
        if (lagrum or falt) and not har_rutor:
            hinder.append(
                (f"Handlingen är sekretessmarkerad ({', '.join(lagrum)})" if lagrum else "Handlingen har dolda fält i diariet")
                + " och saknar maskerad version för allmänheten. Maska det som lagrummet skyddar på sidan "
                "Kopian i det öppna diariet."
            )
        elif lagrum or falt:
            if h["arende_typ"] in ELEVARENDE_TYPER and not conn.execute(
                    f"SELECT 1 FROM handling h WHERE h.id = ? AND {_PROVAD_AV_MANNISKA}", (hid,)).fetchone():
                hinder.append("Elevärendehandling — kräver mänsklig sekretessprövning före visning i Öppet diarium.")
            if not h["publik_godkand"]:
                hinder.append("Registratorn har inte läst och godkänt den maskerade kopian än.")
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


def publika_filer(conn, hid, maskade=None, att_maska=False):
    """Filerna som får visas i portalen: de maskerade versionerna ur ett beslut, annars PDF-versionerna. En
    sekretessmarkerad handling visar PDF-versionerna bara när den har allmänhetens maskning (publik_kopia maskar dem).
    att_maska: också innan den har någon ruta, så att registratorn kan rita den första. Aldrig för portalen."""
    maskade = (publika_maskade(conn) if maskade is None else maskade).get(hid)
    h = conn.execute("SELECT sekretess_lagrum, sekretess_falt FROM handling WHERE id = ?", (hid,)).fetchone()
    if not h:
        return []
    markerad = json.loads(h["sekretess_lagrum"] or "[]") or json.loads(h["sekretess_falt"] or "[]")
    if maskade:
        ids = maskade
    elif markerad and not att_maska and not conn.execute(f"SELECT 1 FROM handling h WHERE h.id = ? AND {_HAR_PUBLIKA_RUTOR}",
                                       (hid,)).fetchone():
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


# --- Allmänhetens version (docs/plan/2026-12-23_oppet_diarium_maskning.md) ------------------------------------------
# Allt är offentligt om inte en sekretessregel gäller (ÖD1). Det som ska maskas för allmänheten föreslår AI-stödet när
# handlingen klassas (maskning.publik = 1, ÖD3), och en människa läser kopian innan den visas (ÖD4, säkerhetsgranskningen
# pass 03, punkt 10).
_HAR_PUBLIKA_RUTOR = ("EXISTS (SELECT 1 FROM maskning m JOIN fil f ON f.id = m.fil_id WHERE f.handling_id = h.id "
                      "AND m.publik = 1 AND m.status != 'BORTTAGEN')")


def publika_rutor(conn, fil_id):
    """Allmänhetens maskningsrutor i filen, som (id, sida, x0, y0, x1, y1, lagrum)."""
    return tuple(tuple(r) for r in conn.execute(
        "SELECT id, sida, x0, y0, x1, y1, lagrum FROM maskning WHERE fil_id = ? AND publik = 1 AND status != 'BORTTAGEN' "
        "ORDER BY id", (fil_id,)))


def _indata(conn, fil_id):
    """(sha för filen, rutorna) som kopian bygger på, eller None."""
    f = conn.execute("SELECT sha256 FROM fil WHERE id = ?", (fil_id,)).fetchone()
    return (f["sha256"], publika_rutor(conn, fil_id)) if f else None


@functools.lru_cache(maxsize=64)
def _kopia(sha, rutor):
    from .store import get_store
    data = get_store().read(sha)
    if not rutor:
        return data
    from .redact import apply_redactions
    return apply_redactions(data, [dict(zip(("sida", "x0", "y0", "x1", "y1", "lagrum"), r[1:])) for r in rutor])


def publik_kopia(conn, fil_id):
    """PDF:en med allmänhetens maskning (sidorna blir bilder), eller filen som den är när inget ska maskas. Utan att
    någon har godkänt den: för registratorns förhandsvisning och revisorn. None: filen går inte att läsa."""
    indata = _indata(conn, fil_id)
    if not indata:
        return None
    try:
        return _kopia(*indata)
    except Exception as e:  # en trasig PDF visas inte
        print(f"publik_kopia {fil_id}: {e}")
        return None


def publik_summa(conn, hid, maskade=None):
    """Kontrollsumma för det portalen skulle visa för handlingen: filerna, rutorna och sekretesslagrummen. Ändras något
    (en ny fil, en ny ruta, en maskerad version eller ett ändrat sekretesslagrum), gäller ett godkännande inte längre.
    None: inga filer att visa."""
    import hashlib
    filer = [(f["id"], _indata(conn, f["id"])) for f in publika_filer(conn, hid, maskade=maskade)]
    if not filer:
        return None
    r = conn.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (hid,)).fetchone()
    lagrum = sorted(json.loads(r[0] or "[]")) if r and r[0] else []
    payload = {"filer": filer, "lagrum": lagrum} if lagrum else filer
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode("utf-8")).hexdigest()[:32]


def publik_godkand(conn, hid, maskade=None):
    """Har en person läst kopian som visas nu (säkerhetsgranskningen pass 03, punkt 10)?"""
    r = conn.execute("SELECT publik_godkand FROM handling WHERE id = ?", (hid,)).fetchone()
    return bool(r and r[0] and r[0] == publik_summa(conn, hid, maskade=maskade))


def publik_pdf(conn, fil_id):
    """PDF:en som portalen visar för en fil (ur publika_filer), när en person har godkänt kopian. None: visas inte."""
    f = conn.execute("SELECT handling_id FROM fil WHERE id = ?", (fil_id,)).fetchone()
    if not f or not publik_godkand(conn, f["handling_id"]):
        return None
    return publik_kopia(conn, fil_id)


def godkann_publik(conn, hid, user, summa):
    """Registratorn har läst kopiorna och godkänner dem för det öppna diariet."""
    from .db import logg
    from .eht_anonym import Andrad
    if not summa or summa != publik_summa(conn, hid):
        raise Andrad("Kopiorna har ändrats sedan du öppnade sidan. Läs dem igen innan du godkänner dem.")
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
    """Handlingar som portalen skulle visa filer för, men där registratorn varken har godkänt kopiorna eller valt att
    inte visa dem. Med hid: bara den handlingen. Bara när det öppna diariet är påslaget (ÖD7)."""
    if not portal_pa(conn):
        return []
    sql, par = villkor(conn, True, ko=True)
    if hid is not None:
        sql, par = f"h.id = ? AND {sql}", [hid, *par]
    return [r[0] for r in conn.execute(f"SELECT h.id FROM handling h WHERE {sql} ORDER BY h.id", par)
            if publik_lage(conn, r[0]) == "vantar"]
