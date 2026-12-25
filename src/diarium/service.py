"""Servicelager: klassa, arende, begäran, gallra, rättelse.

Innehåller alla server-side valideringar och affärsregler.
"""
import sqlite3
import json
import re
import os
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .db import logg
from .katalog import LAGRUM, ren_motivering


class BegaranLast(Exception):
    """Begäran är i ett status där åtgärden inte är tillåten."""
    pass



_SOKORD_I_PARENTES = re.compile(r",?\s*\bsökord\s*:[^()\n]*(?=\))", re.I)
_SOKORD_FRITT = re.compile(r",?\s*\bsökord\s*:[^\n.;()]*", re.I)
_TOM_PARENTES = re.compile(r"\s*\(\s*\)")


_KLASS = re.compile(r"(?<![\wåäöÅÄÖ-])[1-9][A-ZÅÄÖa-zåäö](?![\wåäöÅÄÖ-])")


def bygger_pa_vem_som_begar(conn, begaran_id, motivering=""):
    """Bygger prövningen i begäran på vem som begär: personen själv (12 kap. 1 § OSL) eller vårdnadshavaren
    (12 kap. 3 § OSL)? Samma regel som leverans.till_mottagaren, på prövningens motivering för varje handling och
    på beslutsfattarens egna överväganden (B9 i genomgången 2026-11-15: förut räknades bara AI-stödets text)."""
    from .leverans import till_mottagaren
    return till_mottagaren(motivering) or any(till_mottagaren(m) for (m,) in conn.execute(
        "SELECT motivering FROM begaran_handling WHERE begaran_id = ?", (begaran_id,)))


UTLAMNANDE_SKAL = ("Handlingarna är allmänna handlingar. Vi har prövat om någon uppgift omfattas av sekretess och har "
                   "inte funnit något hinder mot att lämna ut dem.")  # mallen beslut_utlamnande_helt


def utlamnande_till_den_det_galler(conn, begaran_id, lagrum, motivering):
    """Skälen när uppgifter med sekretess lämnas ut därför att sekretessen inte gäller mot den som begär (12 kap. 1 och
    3 §§ OSL)."""
    texter = " ".join([motivering or ""] + [m or "" for (m,) in conn.execute(
        "SELECT motivering FROM begaran_handling WHERE begaran_id = ?", (begaran_id,))])
    vh = bool(re.search(r"vårdnadshavar|12\s*kap\.?\s*3\s*§|12:3\b", texter, re.I))
    sjalv = bool(re.search(r"själv|12\s*kap\.?\s*1\s*§|12:1\b", texter, re.I)) or not vh
    grund = " ".join(x for x in (
        "Sekretessen gäller inte mot den enskilde själv (12 kap. 1 § OSL)." if sjalv else "",
        "Sekretessen till skydd för ett barn gäller i regel inte mot barnets vårdnadshavare (12 kap. 3 § OSL)." if vh else "") if x)
    lag = f" ({', '.join(lagrum_text(x) for x in lagrum)})" if lagrum else ""
    del_ = (f"Handlingarna är allmänna handlingar. Vissa uppgifter i dem omfattas av sekretess{lag}. {grund} "
            "Uppgifterna lämnas därför ut till dig, men de har fortfarande sekretess mot andra.")
    return del_ + (f"\n\nSkolans överväganden: {motivering.strip()}" if (motivering or "").strip() else "")


def begarda_text(conn, begaran_id, begaran_text, motivering=""):
    """Raden Begärda handlingar i beslutet: begärans text, med namn ur registret och klasser bortplockade. Beslutet är
    en allmän handling, och begärans text har ofta elevens namn och klass ("allt om min son <namn> i 7B"; T16,
    2026-11-14). Begärans egna ord står kvar (grindtestet test_beslut_dokument kräver dem). Bygger prövningen på
    vem som begär (12 kap. 1 eller 3 § OSL), står namnen kvar. Utan text: handlingarnas beskrivningar, som alltid är
    neutrala."""
    from .eht_komplettera import utan_namn
    text = " ".join(str(begaran_text or "").split())
    if text and bygger_pa_vem_som_begar(conn, begaran_id, motivering):
        return text  # personen frågar om sig själv eller sitt barn: namnen står kvar (L5, användaren 2026-11-15)
    if text:
        return _KLASS.sub("[klass]", utan_namn(conn, text)).strip()
    rader = [r[0] for r in conn.execute(
        "SELECT h.beskrivning FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
        "WHERE bh.begaran_id = ? AND COALESCE(h.beskrivning, '') != '' ORDER BY h.lopnr, h.id", (begaran_id,))]
    unika = list(dict.fromkeys(rader))
    return "; ".join(unika[:20]) + (f" och {len(unika) - 20} till" if len(unika) > 20 else "")


# Fält i loggens före/efter som kan ha ett namn eller fritext om en person (T19, användaren 2026-11-14, val (a)).
LOGG_NAMNFALT = frozenset({"avsandare", "mottagare", "beskrivning", "upprattad_av", "motivering", "sokande",
                           "sokande_kontakt", "rubrik", "namn", "fornamn", "efternamn", "epost", "kontakt", "telefon",
                           "granskad_av", "kontroll_notering", "begaran_text", "svar", "svar_utkast", "skal",
                           "forlangd_skal", "text", "kommentar", "vad", "titel", "personnummer", "adress",
                           "ombud_namn", "ombud_foretrader", "postadress", "notering", "q", "personer",
                           # AI-stödets arbete säger vad en handling handlar om; revisorn ser inget av det (G13).
                           "sokord", "taggar", "fel"})


def logg_utan_namn(conn):
    """Funktion som gör en rad i loggen redo för exporten: värdena i fälten med namn, fritext eller AI-stödets arbete
    (alla fält som börjar med ai_) blir "ändrad", och namn ur
    skolans register i annan text blir [namn]. Loggen själv behåller allt (den visar vad som ändrades, och kedjan
    verifieras på den); bara filen som lämnar diariet är utan namn."""
    namn = set()
    for p in conn.execute("SELECT namn, fornamn, efternamn FROM person"):
        for x in [p["namn"], p["fornamn"], p["efternamn"]] + (p["namn"] or "").split():
            if x and len(x.strip()) >= 2 and x.strip()[:1].isupper():
                namn.add(x.strip())
    for a in conn.execute("SELECT namn FROM anvandare"):
        for x in [a["namn"]] + (a["namn"] or "").split():
            if x and len(x.strip()) >= 2 and x.strip()[:1].isupper():
                namn.add(x.strip())
    for b in conn.execute("SELECT sokande, ombud_namn, ombud_foretrader FROM begaran"):
        for f in (b["sokande"], b["ombud_namn"], b["ombud_foretrader"]):
            s = (f or "").strip()
            if s and len(s) >= 2 and s[:1].isupper():
                namn.add(s)
                for del_ in re.split(r"[\s,;/()]+", s):
                    if len(del_) >= 2 and del_[:1].isupper():
                        namn.add(del_)
    monster = (re.compile("(?<![\\wåäöÅÄÖ])(?:" + "|".join(re.escape(x) for x in sorted(namn, key=len, reverse=True))
                          + ")(?![\\wåäöÅÄÖ])") if namn else None)
    epost = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

    def text(v):
        if not isinstance(v, str) or not v:
            return v
        v = epost.sub("[e-post]", v)
        return monster.sub("[namn]", v) if monster else v

    def varde(v):
        if isinstance(v, dict):
            return {k: ("ändrad" if (k in LOGG_NAMNFALT or k.startswith("ai_")) and x not in (None, "", [], {}) else varde(x))
                    for k, x in v.items()}
        if isinstance(v, list):
            return [varde(x) for x in v]
        return text(v)

    def rad(r):
        for k in ("fore", "efter"):
            if r.get(k):
                try:
                    r[k] = json.dumps(varde(json.loads(r[k])), ensure_ascii=False)
                except (ValueError, TypeError):
                    r[k] = text(r[k])
        if r.get("orsak"):
            # AI-stödets skäl kan bära namn som inte finns i registret, till exempel en förälder. Det är AI-stödets
            # kommentar, för dem som arbetar i diariet (användaren 2026-11-16; granskningen 2026-11-18).
            r["orsak"] = "[AI-stödets skäl]" if r.get("aktor_typ") == "AI" else text(r["orsak"])
        return r
    return rad


NAMN_I_BESLUTET = ("Skolans överväganden har en elevs namn. Beslutet är en allmän handling: skriv \"eleven\" i "
                   "stället för namnet.")


def elevnamn_i_text(conn, *texter, bara_hela=False, uteslut=None):
    """Namnen på elever i registret som står i texterna: hela namnet, eller efternamnet (utan bara_hela). Förnamnet
    ensamt räknas inte: det blir för många falska träffar ("Maj", "Vilja"). För varningar och spärrar i texter som
    lämnar diariet (T20, användaren 2026-11-14).
    uteslut: valfritt fullständigt namn (minst två ord, t.ex. sökandens eget namn i en hälsningsfras) som inte ska
    utlösa falsklarm när efternamnet sammanfaller med en elev i registret."""
    text = " ".join(str(t) for t in texter if t)
    if not text.strip():
        return []
    if uteslut:
        ex = [uteslut] if isinstance(uteslut, str) else list(uteslut)
        for namn in ex:
            n = " ".join(str(namn or "").split())
            if len(n.split()) >= 2:
                text = re.sub(rf"(?<![\wåäöÅÄÖ]){re.escape(n)}(?![\wåäöÅÄÖ])", " ", text, flags=re.IGNORECASE)
    hittade = set()
    for p in conn.execute("SELECT namn, efternamn FROM person WHERE typ = 'ELEV'"):
        for x in [p["namn"]] + ([] if bara_hela else [p["efternamn"]]):
            x = (x or "").strip()
            if len(x) >= 3 and re.search(rf"(?<![\wåäöÅÄÖ]){re.escape(x)}(?![\wåäöÅÄÖ])", text):
                hittade.add(p["namn"])
                break
    return sorted(hittade)


def utan_sokord(text):
    """Ta bort "sökord: …" ur en text som går till personen eller i ett beslut. Sökorden är ofta en elevs namn och
    klass (användaren 2026-11-14: "keep the names out of the answer"). Den interna noteringen behåller dem. Äldre
    noteringar, och det man själv skriver i Var har du letat?, kan ha sökorden med: därför tas de bort här, där texten
    till personen byggs, och inte bara där förslaget skrivs."""
    if not text:
        return text
    ut = _SOKORD_I_PARENTES.sub("", str(text))
    ut = _SOKORD_FRITT.sub("", ut)
    return _TOM_PARENTES.sub("", ut)

def stockholm_now():
    """Nuvarande tid i Europe/Stockholm."""
    return datetime.now(ZoneInfo("Europe/Stockholm"))


def utgangen(till, nu=None):
    """Har tiden (ISO-text) gått ut? Jämför tidpunkter, inte text: texten har tidszonen sist, så vid omställningen
    till vintertid gällde en utgången länk en timme till (säkerhetsgranskningen pass 03). Tom text: utgången."""
    if not till:
        return True
    t = datetime.fromisoformat(till)
    if t.tzinfo is None:
        t = t.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
    return t < (nu or stockholm_now())


FULL_LAGE_FRAN = datetime(2029, 1, 1, 0, 0, 0, tzinfo=ZoneInfo("Europe/Stockholm"))


def effektivt_lage(conn, tidpunkt=None):
    """Beräkna effektivt lage baserat på huvudman_storlek och tidpunkt.

    MINDRE: tidpunkt < 2029-01-01 eller huvudman_storlek = MINDRE
    FULL: tidpunkt >= 2029-01-01 och huvudman_storlek = STOR
    """
    if tidpunkt is None:
        tidpunkt = stockholm_now()
    if tidpunkt.tzinfo is None:
        tidpunkt = tidpunkt.replace(tzinfo=ZoneInfo("Europe/Stockholm"))

    row = conn.execute(
        "SELECT varde FROM installning WHERE nyckel = 'huvudman_storlek'"
    ).fetchone()
    storlek = row["varde"] if row else "STOR"

    if tidpunkt < FULL_LAGE_FRAN:
        return "MINDRE"
    if storlek == "MINDRE":
        return "MINDRE"
    return "FULL"


def fore_2027(t):
    """R1: Är tiden före 2027-01-01 00:00 Stockholm?"""
    stock = datetime(2027, 1, 1, 0, 0, 0, tzinfo=ZoneInfo("Europe/Stockholm"))
    if t.tzinfo is None:
        t = t.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
    return t.astimezone(ZoneInfo("Europe/Stockholm")) < stock


# --- Arbetsdagar --------------------------------------------------------------------------------------------------
# Hjälpare för andra moduler (till exempel överklagandet, där tiden räknas i veckor eller arbetsdagar):
#   ar_arbetsdag(datum)          sant om dagen inte är lördag, söndag, allmän helgdag, midsommarafton, julafton eller
#                                nyårsafton (lag (1930:173) om beräkning av lagstadgad tid, 2 §: de tre aftnarna är inga
#                                allmänna helgdagar, men räknas som sådana när en frist tar slut)
#   arbetsdagar_fram(datum, n)   datumet n arbetsdagar efter datum (n = 0: samma dag, eller nästa arbetsdag
#                                om datum själv inte är en arbetsdag)
#   svenska_helgdagar(ar)        {datum: namn} för årets helgdagar
# Allt tar date eller datetime och räknar utan externa bibliotek.

def pask_dag(ar):
    """Påskdagen (gregorianska kalendern, den anonyma algoritmen)."""
    a, b, c = ar % 19, ar // 100, ar % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    el = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * el) // 451
    manad = (h + el - 7 * m + 114) // 31
    dag = (h + el - 7 * m + 114) % 31 + 1
    return date(ar, manad, dag)


def _forsta_vardag_fran(start, vardag):
    """Första datumet från och med start som är en viss veckodag (0 = måndag ... 5 = lördag)."""
    return start + timedelta(days=(vardag - start.weekday()) % 7)


def svenska_helgdagar(ar):
    """Lediga dagar i Sverige ett år (utöver vanliga söndagar): {datum: namn}. Det är de allmänna helgdagarna (lagen
    (1989:253) om allmänna helgdagar) och dessutom midsommarafton, julafton och nyårsafton, som lagen (1930:173) om
    beräkning av lagstadgad tid, 2 §, behandlar på samma sätt."""
    pask = pask_dag(ar)
    h = {
        date(ar, 1, 1): "Nyårsdagen",
        date(ar, 1, 6): "Trettondedag jul",
        pask - timedelta(days=2): "Långfredagen",
        pask: "Påskdagen",
        pask + timedelta(days=1): "Annandag påsk",
        date(ar, 5, 1): "Första maj",
        pask + timedelta(days=39): "Kristi himmelsfärdsdag",
        pask + timedelta(days=49): "Pingstdagen",
        date(ar, 6, 6): "Sveriges nationaldag",
        _forsta_vardag_fran(date(ar, 6, 19), 4): "Midsommarafton",
        _forsta_vardag_fran(date(ar, 6, 20), 5): "Midsommardagen",
        _forsta_vardag_fran(date(ar, 10, 31), 5): "Alla helgons dag",
        date(ar, 12, 24): "Julafton",
        date(ar, 12, 25): "Juldagen",
        date(ar, 12, 26): "Annandag jul",
        date(ar, 12, 31): "Nyårsafton",
    }
    return h


def ar_arbetsdag(d):
    """Är dagen en arbetsdag? Lördag, söndag, allmänna helgdagar och midsommar-, jul- och nyårsafton är det inte
    (lag (1930:173) om beräkning av lagstadgad tid, 2 §)."""
    d = d.date() if isinstance(d, datetime) else d
    return d.weekday() < 5 and d not in svenska_helgdagar(d.year)


def arbetsdagar_fram(datum, n=0):
    """Datumet n arbetsdagar efter datum. Börjar datum på en ledig dag räknas den som mottagen nästa arbetsdag, så
    n = 0 ger nästa arbetsdag och n = 1 ger arbetsdagen efter den."""
    d = datum.date() if isinstance(datum, datetime) else datum
    while not ar_arbetsdag(d):
        d += timedelta(days=1)
    kvar = n
    while kvar > 0:
        d += timedelta(days=1)
        if ar_arbetsdag(d):
            kvar -= 1
    return d


# --- Kammarrätten för överklaganden --------------------------------------------------------------------------------
# Beslut enligt 6 kap. 7 § OSL överklagas till kammarrätten (6 kap. 8 § OSL, förordningen (1977:937) om allmänna
# förvaltningsdomstolars behörighet m.m.). Systemet stöder Sveriges fyra kammarrätter; standard är Kammarrätten i
# Stockholm och ändras under Inställningar (nyckeln kammarratt). Besvärshänvisningar, beslut och följebrev hämtar den.
KAMMARRATTER = (
    "Kammarrätten i Stockholm",
    "Kammarrätten i Göteborg",
    "Kammarrätten i Sundsvall",
    "Kammarrätten i Jönköping",
)
STANDARD_KAMMARRATT = KAMMARRATTER[0]


def kammarratt(conn):
    """Namnet på kammarrätten för överklaganden, ur inställningarna (standard Kammarrätten i Stockholm)."""
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'kammarratt'").fetchone()
    return " ".join((r["varde"] if r else "").split()) or STANDARD_KAMMARRATT


# --- Tidsmål för begäran ------------------------------------------------------------------------------------------
# Lagen säger "inom rimlig tid" (29 kap. 16 a § skollagen, 2027-2028) och från 2029 "genast"/"skyndsamt"
# (2 kap. 15-16 §§ TF). Skolans egna mål är en ambition och räknas i arbetsdagar. De ställs in under Inställningar.
MAL_NYCKEL = {"utan": "mal_utan_sekretess_dagar", "med": "mal_med_sekretess_dagar"}
MAL_STANDARD = {"utan": 2, "med": 2}  # 0 = samma arbetsdag. Gränsen är 2 arbetsdagar, målet samma dag (användaren 2026-10-08)


def mal_dagar(conn):
    """Skolans mål i arbetsdagar: {"utan": .., "med": ..}. 0 betyder samma arbetsdag."""
    ut = {}
    for k, nyckel in MAL_NYCKEL.items():
        r = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()
        try:
            v = int(r["varde"]) if r and str(r["varde"]).strip() != "" else MAL_STANDARD[k]
        except (ValueError, TypeError):
            v = MAL_STANDARD[k]
        ut[k] = v if 0 <= v <= 30 else MAL_STANDARD[k]
    return ut


def tidsmal_for(conn, mottagen, med_sekretessprovning):
    """Tidsmålet: slutet av den arbetsdag som målet pekar ut, räknat från när begäran kom in."""
    sthlm = ZoneInfo("Europe/Stockholm")
    mottagen = mottagen.astimezone(sthlm) if mottagen.tzinfo else mottagen.replace(tzinfo=sthlm)
    dagar = mal_dagar(conn)["med" if med_sekretessprovning else "utan"]
    dag = arbetsdagar_fram(mottagen.date(), dagar)
    return datetime.combine(dag, datetime.max.time().replace(microsecond=0), tzinfo=sthlm)


def begaran_behover_sekretessprovning(conn, begaran_id):
    """Behöver begäran en sekretessprövning? Då gäller skolans längre mål (med sekretessprövning).

    Regeln är sann så fort någon av begärans handlingar uppfyller något av detta:
    - handlingen har en sekretessmarkering (handling.sekretess_lagrum är inte tomt),
    - bedömningen av handlingen i begäran är DELVIS eller SEKRETESS (begaran_handling.status),
    - det finns en maskning av handlingens filer som är förslag eller godkänd (borttagna rutor räknas inte).
    Tas markeringen eller rutorna bort igen blir målet det kortare."""
    r = conn.execute("""
        SELECT 1 FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id
        WHERE bh.begaran_id = ? AND (bh.status IN ('DELVIS', 'SEKRETESS')
              OR COALESCE(h.sekretess_lagrum, '') NOT IN ('', '[]', 'null'))
        UNION ALL
        SELECT 1 FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id
        JOIN maskning m ON m.fil_id = f.id
        WHERE bh.begaran_id = ? AND m.status IN ('FORSLAG', 'GODKAND') LIMIT 1
    """, (begaran_id, begaran_id)).fetchone()
    return bool(r)


def begaran_anonym_sekretess(conn, begaran_id):
    """Är sökanden anonym (varken namn eller kontaktuppgift) medan begäran behöver sekretessprövning?
    Då visas påminnelsen om att pröva som om uppgifterna lämnas till vem som helst (se Beslut)."""
    r = conn.execute("SELECT sokande, sokande_kontakt FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    return bool(r and not (r["sokande"] or "").strip() and not (r["sokande_kontakt"] or "").strip()
                and begaran_behover_sekretessprovning(conn, begaran_id))


def begaran_tidsmal_uppdatera(conn, begaran_id, aktor=("SYSTEM", None)):
    """Räkna om tidsmålet för en öppen begäran (status NY) efter skolans mål och om den behöver sekretessprövning.
    Klara och beslutade begäranden och GDPR-begäranden (en månad) ändras inte. Ändringen loggas. Returnerar True om den ändrades."""
    b = conn.execute("SELECT b.mottagen_at, b.tidsmal_at, b.status, a.typ FROM begaran b "
                     "LEFT JOIN arende a ON a.id = b.arende_id WHERE b.id = ?", (begaran_id,)).fetchone()
    if not b or b["status"] != "NY" or b["typ"] == "BEGARAN_GDPR":
        return False
    ny = tidsmal_for(conn, datetime.fromisoformat(b["mottagen_at"]), begaran_behover_sekretessprovning(conn, begaran_id))
    if ny.isoformat() == b["tidsmal_at"]:
        return False
    with conn:
        conn.execute("UPDATE begaran SET tidsmal_at = ? WHERE id = ?", (ny.isoformat(), begaran_id))
        logg(conn, aktor[0], "UPDATE", "begaran", begaran_id, aktor_id=aktor[1],
             fore=json.dumps({"tidsmal_at": b["tidsmal_at"]}), efter=json.dumps({"tidsmal_at": ny.isoformat()}))
    return True


def begaran_tidsmal_uppdatera_for_handling(conn, handling_id, aktor=("SYSTEM", None)):
    """Räkna om tidsmålet för öppna begäranden som innehåller handlingen (när dess sekretessmarkering ändras)."""
    for r in conn.execute("SELECT begaran_id FROM begaran_handling WHERE handling_id = ?", (handling_id,)).fetchall():
        begaran_tidsmal_uppdatera(conn, r[0], aktor)


def begaran_tidsmal_uppdatera_for_fil(conn, fil_id, aktor=("SYSTEM", None)):
    """Räkna om tidsmålet för öppna begäranden som innehåller filens handling (när en maskning läggs till eller tas bort)."""
    r = conn.execute("SELECT handling_id FROM fil WHERE id = ?", (fil_id,)).fetchone()
    if r and r[0]:
        begaran_tidsmal_uppdatera_for_handling(conn, r[0], aktor)


def tidsmal_uppdatera_alla_oppna(conn, aktor=("SYSTEM", None)):
    """Räkna om tidsmålet för alla öppna begäranden, när skolans mål har ändrats."""
    for r in conn.execute("SELECT id FROM begaran WHERE status = 'NY'").fetchall():
        begaran_tidsmal_uppdatera(conn, r[0], aktor)


def _arbetssekunder(a, b):
    """Sekunder mellan a och b som infaller på arbetsdagar."""
    sthlm = ZoneInfo("Europe/Stockholm")
    a, b = a.astimezone(sthlm), b.astimezone(sthlm)
    tot, dag = 0.0, a.date()
    while dag <= b.date():
        if ar_arbetsdag(dag):
            start = max(a, datetime.combine(dag, datetime.min.time(), tzinfo=sthlm))
            slut = min(b, datetime.combine(dag + timedelta(days=1), datetime.min.time(), tzinfo=sthlm))
            tot += max((slut - start).total_seconds(), 0)
        dag += timedelta(days=1)
    return tot


def diarienummer(lopnr, arende_nr=None):
    """Handlingens diarienummer: ärendets nummer (eller ÅÅÅÅ-0000 utan ärende) och löpnumret, till exempel
    2026-0004-00017. Löpnumret (de fem sista siffrorna) ändras aldrig och är unikt för alla år, så en handling
    hittas på det även om den flyttas till ett annat ärende (användaren 2026-10-08)."""
    if not lopnr:
        return ""
    ar, _, nr = str(lopnr).partition("-")
    return f"{arende_nr or ar + '-0000'}-{nr}"


DIARIENUMMER_RE = re.compile(r"^\s*(?:\d{4}-\d{4}-)?(\d{5,})\s*$")


def handling_for_diarienummer(conn, text):
    """Handlingens id för ett diarienummer (2026-0004-00017) eller bara löpnumret (00017). None om inget passar."""
    m = DIARIENUMMER_RE.match(text or "")
    if not m:
        return None
    r = conn.execute("SELECT id FROM handling WHERE lopnr IS NOT NULL AND CAST(substr(lopnr, 6) AS INTEGER) = ?",
                     (int(m.group(1)),)).fetchone()
    return r[0] if r else None


def arbetsdagar_mellan(a, b):
    """Antalet arbetsdagar efter dagen a till och med dagen b (0 om b inte är senare än a)."""
    return sum(1 for i in range(1, (b - a).days + 1) if ar_arbetsdag(a + timedelta(days=i)))


def tid_kvar(tidsmal, nu):
    """Hur lång tid som är kvar till tidsmålet, för en bricka: (text, nivå, prio).
    Nivå är "ok", "varning" eller "fel". Prio sorterar: 0 försenad, 1 senast i dag, 2 senare.
    Räknas i arbetsdagar, som tidsmålet. "I tid" sa inget om hur bråttom det är (användaren 2026-10-08)."""
    sthlm = ZoneInfo("Europe/Stockholm")
    if isinstance(tidsmal, str):
        tidsmal = datetime.fromisoformat(tidsmal)
    tidsmal, nu = (t.astimezone(sthlm) if t.tzinfo else t.replace(tzinfo=sthlm) for t in (tidsmal, nu))
    if nu > tidsmal:
        n = arbetsdagar_mellan(tidsmal.date(), nu.date())
        return ("Försenad" + (f" {n} {'arbetsdag' if n == 1 else 'arbetsdagar'}" if n else ""), "fel", 0)
    n = arbetsdagar_mellan(nu.date(), tidsmal.date())
    if n == 0:
        return ("Senast i dag", "varning", 1)
    return (f"{n} {'arbetsdag' if n == 1 else 'arbetsdagar'} kvar", "ok", 2)


def tidsandel(mottagen, tidsmal, nu):
    """Hur stor del av tiden till tidsmålet som har gått (0 = nyss mottagen, 0,5 = halva tiden, 1 = tiden är ute).
    Natt, helger och helgdagar räknas inte med, eftersom tidsmålet räknas i arbetsdagar."""
    sthlm = ZoneInfo("Europe/Stockholm")
    mottagen, tidsmal, nu = (t if t.tzinfo else t.replace(tzinfo=sthlm) for t in (mottagen, tidsmal, nu))
    if nu >= tidsmal:
        return 1.0
    total = _arbetssekunder(mottagen, tidsmal)
    if total <= 0:  # tidsmål på en ledig dag (till exempel GDPR): räkna hela tiden
        total, gatt = (tidsmal - mottagen).total_seconds(), (nu - mottagen).total_seconds()
    else:
        gatt = _arbetssekunder(mottagen, nu)
    return gatt / total if total > 0 else 1.0


# Strecket är frivilligt: 9001011234 och 199001011234 är också personnummer (granskningen pa2, 2026-12-10).
PERSONNUMMER_RE = re.compile(r"\b(\d{2})?\d{6}[-+]?\d{4}\b")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


# Beskrivningen kan inte döljas: den skrivs alltid neutral, utan namn och känsliga uppgifter (beslut 2026-10-05,
# 5 kap. 2 § OSL). Äldre handlingar kan ha "beskrivning" i sekretess_falt: det värdet bevaras tills registratorn sparar
# formuläret (se handling_andra och klassa), annars skulle något som var dolt bli offentligt.
ALLOWED_SEKRETESS_FALT = {"avsandare", "mottagare"}


def sekretessmarkerad(rad):
    """Sant om handlingen (eller raden) har en sekretessmarkering: ett lagrum eller dolda fält. Används där revisorn
    bara får se en maskerad version (RV2, docs/plan/2026-11-02_ux_genomgang_alla_roller.md)."""
    def vard(namn):
        try:
            return rad[namn]
        except (KeyError, IndexError):  # sqlite3.Row och dict svarar olika på en kolumn som inte är hämtad
            return None

    def ladd(v):
        try:
            return json.loads(v or "[]")
        except (TypeError, ValueError):
            return []
    return bool(ladd(vard("sekretess_lagrum")) or ladd(vard("sekretess_falt")))


def revisor_skyddad(conn, handling_id):
    """Sant om revisorn bara får en maskerad version av handlingens filer: den är sekretessmarkerad, eller AI-stödet
    har föreslagit en markering som ingen har prövat än (granskningen 2026-11-18). Samma regel för filen och namnet."""
    h = conn.execute("SELECT sekretess_lagrum, sekretess_falt FROM handling WHERE id = ?", (handling_id,)).fetchone()
    if h is None or sekretessmarkerad(h):
        return True
    return conn.execute("SELECT 1 FROM rattelse WHERE handling_id = ? AND status = 'FORSLAG' "
                        "AND falt IN ('sekretess_lagrum', 'sekretess_falt')", (handling_id,)).fetchone() is not None


DOLD_BESKRIVNING_TEXT = "Beskrivningen kan inte döljas i diariet. Skriv den neutralt, utan namn och känsliga uppgifter."
ALLOWED_ALLMAN_STATUS = {"ALLMAN", "RINGA_BETYDELSE", "EJ_ALLMAN", "FORE_2027"}
ALLOWED_RIKTNING = {"INKOMMEN", "UPPRATTAD"}
RATTELSE_FALT = {"avsandare", "mottagare", "beskrivning", "process_kod",
                "riktning", "sekretess_lagrum", "sekretess_falt",
                "allman_status"}


def validate_beskrivning(beskrivning, handling=None):
    """Validera att beskrivningen följer reglerna."""
    fel = []
    if len(beskrivning) > 80:
        fel.append("beskrivning > 80 tecken")
    if PERSONNUMMER_RE.search(beskrivning):
        fel.append("beskrivning innehåller personnummer")
    if EMAIL_RE.search(beskrivning):
        fel.append("beskrivning innehåller e-postadress")

    # Kontrollera att sekretessfältsvärden inte förekommer i beskrivningen
    if handling is not None:
        sekretess_falt = []
        try:
            sekretess_falt = json.loads(handling.sekretess_falt or "[]")
        except (json.JSONDecodeError, AttributeError):
            pass
        for f in sekretess_falt:
            if f == "beskrivning":  # döljs själv i v_diarium; jämför inte med sig själv
                continue
            val = getattr(handling, f, None)
            if val:
                # Kontrollera om värdet eller namn-ord (>=3 chars) förekommer
                words = val.split()
                for word in words:
                    if len(word) >= 3 and word.lower() in beskrivning.lower():
                        fel.append(f"beskrivning innehåller sekretessfält {f}")
                        break
    return fel


# Sekretess i elevärenden (användaren 2026-11-02, UX-genomgången): varje handling i ett elevärende har minst OSL 23:2
# andra stycket (särskilt elevstöd, kränkande behandling). AI-stödet får lägga till en markering, men bara en människa
# får ta bort en. Ett skollagrum som redan står där (förskola 23:1, elevhälsan 23:2, fritidshem 23:3, skolsköterskan
# 25:1) räcker: det är mer precist.
SKOLANS_LAGRUM = ("OSL 23:1", "OSL 23:2", "OSL 23:2 st.2", "OSL 23:3", "OSL 25:1")
ELEVARENDE_LAGRUM = "OSL 23:2 st.2"


def elevarende_lagrum(conn, arende_id, lagrum):
    """lagrum, med OSL 23:1 för förskoleärenden eller ELEVARENDE_LAGRUM (OSL 23:2 st.2) för övriga elevärenden
    när inget skollagrum står där."""
    lagrum = list(lagrum or [])
    if not arende_id or set(lagrum) & set(SKOLANS_LAGRUM):
        return lagrum
    a = conn.execute("SELECT typ FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if not a or a["typ"] not in ELEVARENDE_TYPER:
        return lagrum
    from .skolregister import ar_forskola_arende
    golv = "OSL 23:1" if ar_forskola_arende(conn, arende_id) else ELEVARENDE_LAGRUM
    return lagrum + [golv]


def sekretess_golv(conn, handling_id, aktor=("SYSTEM", None)):
    """Ge handlingen elevärendets sekretess (elevarende_lagrum), om en människa inte redan har bestämt markeringen.
    Körs inne i en transaktion eller för sig. Returnerar True om markeringen ändrades."""
    h = conn.execute("SELECT arende_id, sekretess_lagrum FROM handling WHERE id = ?", (handling_id,)).fetchone()
    if not h or not h["arende_id"] or "sekretess_lagrum" in person_satta_falt(conn, handling_id):
        return False
    fore = json.loads(h["sekretess_lagrum"] or "[]")
    efter = elevarende_lagrum(conn, h["arende_id"], fore)
    if efter == fore:
        return False
    conn.execute("UPDATE handling SET sekretess_lagrum = ? WHERE id = ?", (json.dumps(efter), handling_id))
    logg(conn, aktor[0], "UPDATE", "handling", handling_id, fore=json.dumps({"sekretess_lagrum": fore}),
         efter=json.dumps({"sekretess_lagrum": efter}), orsak="Handling i ett elevärende: minst OSL 23:2 andra stycket",
         aktor_id=aktor[1])
    return True


def arv_fran_arendet(conn, handling_id, arende_id, aktor=("SYSTEM", None)):
    """En handling som kommer in till ett befintligt ärende utan att någon klassar den (anmälarens komplettering och
    uppföljning) får ärendets process, allmänna status och sekretess, som anmälan (användaren 2026-11-02). Källan är
    ärendets första klassade handling, annars ärendets process. Sekretessen läggs till, aldrig bort."""
    k = conn.execute("SELECT process_kod, allman_status, sekretess_lagrum FROM handling WHERE arende_id = ? AND id <> ? "
                     "AND process_kod IS NOT NULL AND makulerad_at IS NULL ORDER BY id LIMIT 1",
                     (arende_id, handling_id)).fetchone()
    a = conn.execute("SELECT process_kod, typ FROM arende WHERE id = ?", (arende_id,)).fetchone()
    # Ett elevärende hör till process 3.3 Elevhälsa i informationshanteringsplanen (G38, genomgången 2026-12-05).
    process = (k and k["process_kod"]) or (a and a["process_kod"]) or ("3.3" if a and a["typ"] in ELEVARENDE_TYPER else None)
    h = conn.execute("SELECT * FROM handling WHERE id = ?", (handling_id,)).fetchone()
    if not h:
        return
    lagrum = list(dict.fromkeys(json.loads(h["sekretess_lagrum"] or "[]") + json.loads((k and k["sekretess_lagrum"]) or "[]")))
    lagrum = elevarende_lagrum(conn, arende_id, lagrum)
    status = (k and k["allman_status"]) or h["allman_status"]
    if h["inkom_at"]:
        try:
            from .ovningslage import ovningslage_pa
            if not ovningslage_pa(conn) and fore_2027(datetime.fromisoformat(h["inkom_at"])):
                status = "FORE_2027"
        except ValueError:
            pass
    andrat = {"process_kod": process or h["process_kod"], "allman_status": status, "sekretess_lagrum": lagrum}
    bevaras = berakna_bevaras_till(conn, andrat["process_kod"], h["inkom_at"] or h["upprattad_at"]) \
        if andrat["process_kod"] else h["bevaras_till"]
    with conn:
        # K5 (beslut av användaren 2026-12-06): ärvd process sätts direkt (G38), men ogranskad handling får ai_vantar = 1
        # så bakgrunds-AI:n fortfarande klassar handlingstyp, taggar, larm och ai_sakerhet.
        conn.execute("UPDATE handling SET process_kod = ?, allman_status = ?, sekretess_lagrum = ?, bevaras_till = ?, "
                     "ai_vantar = CASE WHEN granskad_av IS NULL THEN 1 ELSE ai_vantar END "
                     "WHERE id = ?", (andrat["process_kod"], status, json.dumps(lagrum) if lagrum else None, bevaras,
                                      handling_id))
        logg(conn, aktor[0], "UPDATE", "handling", handling_id, efter=json.dumps(andrat, ensure_ascii=False),
             orsak="Samma process, status och sekretess som ärendet", aktor_id=aktor[1])
        if h["arende_id"]:
            arende_bevaras_till_uppdatera(conn, h["arende_id"])


# En roll inom parentes efter ett namn ("Ola Idrott (personal)") är ingen del av avsändaren (användaren 2026-11-03).
# AI-stödet kopierade den ibland från sin instruktion, där personerna står som "namn (personal, klass)".
_ROLL_EFTER_NAMN = re.compile(r"\s*\((?:personal|elev|elever|vårdnadshavare|vardnadshavare|eht|elevhälsan|"
                              r"elevhälsoteamet|anmälaren|anmälare|lärare|rektor|registrator)\)\s*$", re.I)


def utan_roll(namn):
    """Namnet utan en roll inom parentes på slutet: "Ola Idrott (personal)" -> "Ola Idrott"."""
    return _ROLL_EFTER_NAMN.sub("", namn) if isinstance(namn, str) else namn


_TOMMA_PART_VARDEN = frozenset({
    "null", "none", "nil", "undefined", "n/a", "na", "ingen", "saknas", "ej tillämplig", "ej aktuell",
    "-", "–", "—",
})


_JSON_SKRAP_TECKEN = " :,'\"[]{};."


def rensa_part(v):
    """Rensa avsändare/mottagare/upprättad av från AI-skräp (t.ex. ':null', ':null,', 'null', 'None', 'N/A', '–') och rollparentes."""
    if not isinstance(v, str):
        return None
    s = " ".join(utan_roll(v).split()).strip()
    if not s:
        return None
    ren = s.strip(_JSON_SKRAP_TECKEN).casefold()
    if not ren or ren in _TOMMA_PART_VARDEN:
        return None
    return s


def person_satta_falt(conn, handling_id):
    """Fälten i en handling som en människa har fyllt i eller ändrat (enligt loggen). Nyckeln datum betyder
    inkom_at eller upprattad_at."""
    falt = set()
    for (efter,) in conn.execute("SELECT efter FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? "
                                 "AND aktor_typ = 'ANVANDARE' AND atgard IN ('UPDATE', 'INSERT')", (str(handling_id),)):
        try:
            d = json.loads(efter or "{}")
        except ValueError:
            continue
        if isinstance(d, dict):
            falt |= set(d)
    return falt


def klassa(conn, handling_id, avsikt, allman_status, process_kod,
           riktning, datum, avsandare, mottagare, beskrivning,
           sekretess_lagrum=None, sekretess_falt=None,
           motivering=None, aktor=("SYSTEM", None), modell=None,
           manual_version=None, larm=None, sakerhet=None, upprattad_av=None, handlingstyp=None):
    """Klassa en handling. Server-side validering av allt. sakerhet: agentens bedömning {"niva", "skal"}.
    upprattad_av: vem på skolan som skrev en upprättad handling (bara när riktning är UPPRATTAD).
    handlingstyp: AI:ns förslag på typ ur planen (styr bevarandetiden). En typ som inte hör till processen ignoreras,
    och en typ som redan är vald och passar processen behålls."""
    # Larm utan lagrum är tillåtet: sekretess prövas vid en begäran, inte vid registreringen (användaren 2026-10-08).
    row = conn.execute(
        "SELECT * FROM handling WHERE id = ?",
        (handling_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"handling {handling_id} finns inte")
    motivering = ren_motivering(motivering)

    # Redan granskad?
    if row["granskad_av"] is not None:
        raise ValueError("handlingen är redan granskad")

    # Enum validation
    if allman_status not in ALLOWED_ALLMAN_STATUS:
        raise ValueError(f"ogiltig allman_status: {allman_status}")
    if riktning not in ALLOWED_RIKTNING:
        raise ValueError(f"ogiltig riktning: {riktning}")
    for f in (sekretess_falt or []):
        if f not in ALLOWED_SEKRETESS_FALT:
            raise ValueError(f"ogiltigt sekretess_falt: {f}" + (". " + DOLD_BESKRIVNING_TEXT if f == "beskrivning" else ""))
    if sekretess_falt and not sekretess_lagrum:
        # Ett fält döljs i diariet bara när uppgiften omfattas av sekretess (5 kap. 2 § OSL): ange lagrummet.
        # Samma regel som när en människa sparar (handling_andra). Fel hittat 2026-09-30: avsändaren doldes utan lagrum.
        raise ValueError("sekretess_falt kräver sekretess_lagrum: ange lagrummet som gör att fältet döljs")

    # Det som en människa redan har fyllt i (på Skapa, i en tjänsteanteckning eller i formuläret) skriver AI:n aldrig
    # över: det är fakta, eller ett val som någon har gjort. AI:n föreslår bara resten (beslut av användaren 2026-09-27).
    person = person_satta_falt(conn, handling_id)
    # Det som kom in via Personalportalen (kanal PERSONALPORTAL: anmälan, bilaga, komplettering, uppföljning) är
    # upprättat av skolans personal i tjänst (2 kap. 10–11 §§ TF, beslut av användaren 2026-11-23).
    # Historiska rader med kanal WEBB + INKOMMEN behåller sin riktning (UX-genomgången 2026-11-02).
    if ("riktning" in person
            or (row["kanal"] == "PERSONALPORTAL" and row["riktning"] == "UPPRATTAD")
            or (row["kanal"] == "WEBB" and row["riktning"] == "INKOMMEN")):
        riktning = row["riktning"]
    avsandare, mottagare = rensa_part(avsandare), rensa_part(mottagare)
    if "avsandare" in person:
        avsandare = row["avsandare"]
    elif riktning == "UPPRATTAD":
        avsandare = None
    elif row["kanal"] == "WEBB" and row["riktning"] == "INKOMMEN" and row["avsandare"]:
        # Avsändaren av det som kom via webbformulären är anmälaren, som koden redan vet (användaren 2026-11-03).
        avsandare = row["avsandare"]
    if "mottagare" in person:
        mottagare = row["mottagare"]
    if "beskrivning" in person and row["beskrivning"]:
        beskrivning = row["beskrivning"]
    elif row["kanal"] in ("PERSONALPORTAL", "WEBB") and (row["beskrivning"] or "").strip():
        # K5 (2026-12-06): verifierat PII-fri rubrik från Personalingång/webbformulär får aldrig skrivas över av AI.
        beskrivning = row["beskrivning"]
    if "process_kod" in person and row["process_kod"]:
        process_kod = row["process_kod"]
    bef_lagrum = json.loads(row["sekretess_lagrum"] or "[]")
    bef_falt = json.loads(row["sekretess_falt"] or "[]")
    if "sekretess_lagrum" in person:
        sekretess_lagrum = bef_lagrum
    elif row["kanal"] in ("PERSONALPORTAL", "WEBB") and bef_lagrum:
        # K5: AI-klassningen vid intag får aldrig sänka eller ta bort portal-/webbformulärets sekretessgolv (t.ex. OSL 23:2 st.2).
        sekretess_lagrum = sorted(set(sekretess_lagrum or []) | set(bef_lagrum))
    if "sekretess_falt" in person:
        sekretess_falt = bef_falt
    elif row["kanal"] in ("PERSONALPORTAL", "WEBB") and bef_falt:
        # K5: redan dolda fält från webbformulär (t.ex. avsändare i webbklagomål) får aldrig avdöljas vid AI-klassning.
        sekretess_falt = sorted(set(sekretess_falt or []) | set(bef_falt))
    if "allman_status" in person:
        allman_status = row["allman_status"]
    elif row["kanal"] in ("PERSONALPORTAL", "WEBB") and row["allman_status"] == "ALLMAN":
        # K5: inskickad anmälan/klagomål/omhändertagande får inte sänkas till EJ_ALLMAN av AI (före-2027-regeln gäller nedan).
        allman_status = "ALLMAN"
    if "datum" in person:
        datum = row["inkom_at"] or row["upprattad_at"] or datum
    upprattad_av = rensa_part(" ".join(str(upprattad_av or "").split())[:120])
    if "upprattad_av" in person or row["upprattad_av"]:
        upprattad_av = row["upprattad_av"]
    elif riktning != "UPPRATTAD":
        upprattad_av = None
    # Elevärende: minst OSL 23:2 andra stycket, om ingen människa har bestämt markeringen (användaren 2026-11-02).
    if "sekretess_lagrum" not in person:
        sekretess_lagrum = elevarende_lagrum(conn, row["arende_id"], sekretess_lagrum)
    # En beskrivning som döljs sedan tidigare ska fortsätta döljas tills registratorn skriver om den (ej AI:n).
    if "beskrivning" in json.loads(row["sekretess_falt"] or "[]"):
        sekretess_falt = sorted(set(sekretess_falt or []) | {"beskrivning"})
    # "Pröva om" klassar handlingen igen. AI-stödet tar inte bort en markering som redan finns: en markering för lite kan
    # röja en uppgift, och en för mycket rättar registratorn. Förut skrev klassningen över markeringen, och sidan visade
    # "Ingen sekretess" tills sekretessprövningen var klar (V4, demovideon 2026-12-07). Finner prövningen sedan inget,
    # flaggas markeringen som tveksam (sekretess_forslag_spara).
    if "sekretess_lagrum" not in person and bef_lagrum:
        sekretess_lagrum = sorted(set(sekretess_lagrum or []) | set(bef_lagrum))
        if "sekretess_falt" not in person:
            sekretess_falt = sorted(set(sekretess_falt or []) | set(bef_falt))
    # Skyddad identitet / OSL 23:2 st.3 / OSL 21:3: dölj alltid avsändare (resp. mottagare) automatiskt
    # så att namn/adress aldrig exponeras i sök eller för revisor när AI missar sekretess_falt (QA 2026-12-25).
    skyddad_lagrum = {"OSL 23:2 st.3", "OSL 21:3", "OSL 21:3 a"}
    if larm == "skyddad_identitet" and "sekretess_lagrum" not in person and not sekretess_lagrum:
        sekretess_lagrum = ["OSL 23:2 st.3"]
    if "sekretess_falt" not in person and sekretess_lagrum and (
        larm == "skyddad_identitet" or (set(sekretess_lagrum) & skyddad_lagrum)
    ):
        extra_falt = set(sekretess_falt or [])
        if (avsandare or "").strip():
            extra_falt.add("avsandare")
        if riktning == "UTGAENDE" and (mottagare or "").strip():
            extra_falt.add("mottagare")
        sekretess_falt = sorted(extra_falt)

    # R1: FORE_2027 check på datum eller lagrat inkom_at / upprattad_at (avstängd i övningsläge)
    from .ovningslage import ovningslage_pa
    inkom_at = row["inkom_at"] or (row["upprattad_at"] if riktning == "UPPRATTAD" else None) or datum
    if inkom_at and not ovningslage_pa(conn):
        try:
            dt = datetime.fromisoformat(inkom_at)
            if fore_2027(dt):
                allman_status = "FORE_2027"
        except ValueError:
            pass

    # Validera beskrivning (inkl sekretessfältsvärden)
    class FakeHandling:
        pass
    fh = FakeHandling()
    fh.avsandare = avsandare
    fh.mottagare = mottagare
    fh.beskrivning = beskrivning
    fh.sekretess_falt = json.dumps(sekretess_falt or [])
    fel = validate_beskrivning(beskrivning, fh)
    if fel:
        raise ValueError("beskrivning ogiltig: " + "; ".join(fel))

    # Validera lagrum
    for lr in (sekretess_lagrum or []):
        if lr not in LAGRUM:
            raise ValueError(f"okänt lagrum: {lr}")

    # Validera process_kod mot process-tabellen
    if conn.execute("SELECT 1 FROM process WHERE kod = ?", (process_kod,)).fetchone() is None:
        raise ValueError(f"okänd process_kod: {process_kod}")
    namn = {t.get("namn") for t in _ihp_typer(conn, process_kod)}
    typ = row["handlingstyp"] if "handlingstyp" in row.keys() and row["handlingstyp"] in namn else None
    typ = typ or (handlingstyp if handlingstyp in namn else None)
    bevaras_till = berakna_bevaras_till(conn, process_kod, inkom_at, typ)

    with conn:
        # Uppdatera handlingen
        conn.execute("""
            UPDATE handling SET
                allman_status = ?,
                process_kod = ?,
                riktning = ?,
                avsandare = ?,
                mottagare = ?,
                beskrivning = ?,
                sekretess_lagrum = ?,
                sekretess_falt = ?,
                inkom_at = ?,
                upprattad_at = ?,
                bevaras_till = ?,
                upprattad_av = ?,
                handlingstyp = ?,
                ai_vantar = 0
            WHERE id = ?
        """, (
            allman_status, process_kod, riktning, avsandare, mottagare,
            beskrivning,
            json.dumps(sekretess_lagrum) if sekretess_lagrum else None,
            json.dumps(sekretess_falt) if sekretess_falt else None,
            # En upprättad handling (till exempel en tjänsteanteckning) behåller sitt datum som upprättad, inte inkommen.
            (None if riktning == "UPPRATTAD" and row["upprattad_at"] and not row["inkom_at"] else (row["inkom_at"] or inkom_at)),
            (row["upprattad_at"] if riktning == "UPPRATTAD" and row["upprattad_at"] and not row["inkom_at"]
             else (None if row["inkom_at"] or inkom_at else datum)),
            bevaras_till,
            upprattad_av,
            typ,
            handling_id
        ))

        niva, skal = ai_sakerhet(conn, handling_id, allman_status, sekretess_lagrum or [], larm, sakerhet)
        conn.execute("UPDATE handling SET ai_sakerhet = ?, ai_sakerhet_skal = ?, ai_larm = ? WHERE id = ?",
                     (niva, json.dumps(skal, ensure_ascii=False), larm or None, handling_id))
        if row["arende_id"]:
            arende_bevaras_till_uppdatera(conn, row["arende_id"])  # ärendet följer sin längsta handling
        # Logga
        logg(conn, aktor[0], "UPDATE", "handling", handling_id,
             efter=json.dumps({"status": allman_status, "process": process_kod,
                               "sekretess_lagrum": sekretess_lagrum or [], "sekretess_falt": sekretess_falt or [],
                               "motivering": (motivering or "")[:600], "sakerhet": niva,
                               **({"upprattad_av": upprattad_av} if upprattad_av else {}),
                               **({"handlingstyp": typ} if typ else {})}, ensure_ascii=False),
             aktor_id=aktor[1], modell=modell, manual_version=manual_version)

        # Uppdatera FTS
        fts_uppdatera(conn, handling_id, beskrivning)
        begaran_tidsmal_uppdatera_for_handling(conn, handling_id, aktor)
        if aktor[0] == "AI" and auto_godkann_pa(conn):
            auto_godkann(conn, handling_id, aktor)
        elif aktor[0] == "AI" and eht_formular_handling(conn, handling_id):
            auto_godkann(conn, handling_id, aktor, "Formulär i elevärende godkänns automatiskt (användaren 2026-10-28).",
                         med_larm=True)
    return handling_id


# --- Automatiskt godkännande (användaren 2026-10-22) ---------------------------------------------------------------
# Ett val i Inställningar, av som standard: AI-stödets förslag godkänns direkt för allt som kommer in eller skapas.
# Det går, eftersom allt kontrolleras av en människa innan det lämnas ut: i prövningen av en begäran, och innan en
# handling syns i det öppna diariet (bladdra.villkor kräver en människas godkännande).
AUTO_GODKAND_AV = "AI-stödet (automatiskt)"


def auto_godkann_pa(conn) -> bool:
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'auto_godkann'").fetchone()
    return bool(r and r[0] == "pa")


def eht_formular_handling(conn, handling_id) -> bool:
    """Handlingen är ett formulär som någon i elevhälsan eller rektorn fyllde i och sparade i ett elevärende
    (eht._spara_handling). Användaren 2026-10-28: de godkänns automatiskt, oavsett inställningen; registratorn behöver
    inte granska dem. Det öppna diariet kräver ändå en människas godkännande (bladdra.villkor)."""
    from .eht_mallar import MALLAR
    r = conn.execute("SELECT h.kanal, h.riktning, h.beskrivning, a.typ FROM handling h JOIN arende a ON a.id = h.arende_id "
                     "WHERE h.id = ?", (handling_id,)).fetchone()
    return bool(r and r["kanal"] == "EGEN" and r["riktning"] == "UPPRATTAD" and r["typ"] in ELEVARENDE_TYPER
                and r["beskrivning"] in {m["dokument"] for m in MALLAR.values() if m.get("dokument")})


def godkann_hinder(h):
    """Varför handlingen inte får godkännas utan att någon öppnar den, eller None (användaren 2026-11-09).
    "larm": AI-stödet har larmat och sekretessen är inte prövad än; en människa tar ställning först.
    "begaran": AI-stödet tror att handlingen är en begäran; en människa svarar ja eller nej först (2026-12-11, B2).
    "process": handlingen saknar process, så den får ingen bevarandetid; godkännandet kräver ett eget val.
    Samma regel på handlingssidan (api.handling_spara), för Godkänn markerade på Idag (granska) och för automatiskt
    godkännande (auto_godkann). Förut gällde den bara handlingssidan (granskningen 2026-11-11, F17)."""
    if h["ai_larm"] and not h["sekretess_ai_at"]:
        return "larm"
    if h["ai_begaran"]:
        return "begaran"
    if not (h["process_kod"] or "").strip():
        return "process"
    return None


def auto_godkann(conn, handling_id, aktor=("AI", "AI"), orsak="Automatiskt godkännande är på i Inställningar.",
                 med_larm=False):
    """Godkänn AI-stödets förslag automatiskt. Anroparen har en öppen transaktion (with conn).
    En handling som AI-stödet har larmat om, och inte prövat sekretessen för, väntar på en människa (med_larm=False).
    Formulären i elevärenden godkänns ändå (med_larm=True): de har redan elevärendets sekretess som golv, och
    registratorn arbetar inte i elevärenden."""
    h = conn.execute("SELECT ai_larm, sekretess_ai_at, ai_begaran, process_kod FROM handling WHERE id = ?",
                     (handling_id,)).fetchone()
    if h is None or (not med_larm and godkann_hinder(h) in ("larm", "begaran")):
        return
    nu = stockholm_now().isoformat()
    if conn.execute("UPDATE handling SET granskad_av = ?, granskad_at = ?, auto_godkand_at = ? WHERE id = ? "
                    "AND granskad_av IS NULL AND gallrad_at IS NULL AND makulerad_at IS NULL",
                    (AUTO_GODKAND_AV, nu, nu, handling_id)).rowcount:
        logg(conn, aktor[0], "UPDATE", "handling", handling_id,
             efter=json.dumps({"granskad_av": AUTO_GODKAND_AV, "automatiskt": True}, ensure_ascii=False),
             orsak=orsak, aktor_id=aktor[1])


# --- AI:s nattliga sekretessprövning ---------------------------------------------------------------------------
# AI:n prövar sekretess under arbetstid (standard: natten) eller när någon ber om det.
# Registreringen sätter inget lagrum; AI:n föreslår och registratorn godkänner.


def ai_arbetstid(conn) -> tuple:
    """AI:s arbetstid från inställningar. Saknas nycklarna: 22:00–06:00."""
    fran_row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'ai_arbetstid_fran'").fetchone()
    till_row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'ai_arbetstid_till'").fetchone()
    fran = fran_row["varde"] if fran_row else "22:00"
    till = till_row["varde"] if till_row else "06:00"
    return fran, till


def i_ai_arbetstid(conn, nu=None) -> bool:
    """Är vi nu i AI:s arbetstid? fran > till går över midnatt. fran == till betyder dygnet runt."""
    if nu is None:
        nu = stockholm_now()
    fran, till = ai_arbetstid(conn)
    fran_h, fran_m = map(int, fran.split(":"))
    till_h, till_m = map(int, till.split(":"))
    fran_min = fran_h * 60 + fran_m
    till_min = till_h * 60 + till_m
    nu_min = nu.hour * 60 + nu.minute
    if fran_min == till_min:
        return True  # dygnet runt
    if fran_min < till_min:
        return fran_min <= nu_min < till_min
    # Går över midnatt: efter fran OCH innan till
    return nu_min >= fran_min or nu_min < till_min


def sekretess_begar(conn, handling_ids, aktor) -> int:
    """Någon ber AI:n pröva sekretess nu. Sätter sekretess_ai_begard_at på handlingar som kan prövas."""
    nu = stockholm_now().isoformat()
    ant = 0
    with conn:
        for hid in handling_ids:
            row = conn.execute(
                "SELECT gallrad_at, makulerad_at FROM handling WHERE id = ?", (hid,)
            ).fetchone()
            if row is None or row["gallrad_at"] or row["makulerad_at"]:
                continue
            # Utan text finns inget att pröva (då skulle den vänta för evigt). Titta i både original/bilagor
            # och OCR-filer (OCR kan ha text när originalet är ett skannat bild-PDF).
            har_text = conn.execute("SELECT 1 FROM fil WHERE handling_id = ? AND COALESCE(extraherad_text, '') != ''", (hid,)).fetchone()
            if not har_text:
                continue
            conn.execute(
                "UPDATE handling SET sekretess_ai_begard_at = ? WHERE id = ?", (nu, hid)
            )
            ant += 1
        if ant:
            logg(conn, aktor[0], "UPDATE", "handling", None,
                 efter=json.dumps({"begar_sekretess": list(handling_ids)}, ensure_ascii=False),
                 orsak="någon bad AI:n pröva sekretess nu", kanal="sekretess_begar",
                 aktor_id=aktor[1])
    return ant


def sekretess_direkt(conn) -> bool:
    """Prövar AI-stödet sekretessen direkt när en handling kommer in (standard)? Annars bara under arbetstiden."""
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'sekretess_tid'").fetchone()
    return not r or r[0] != "arbetstid"


def sekretess_att_prova(conn, nu=None, max_antal=10) -> list:
    """Vilka handlingar ska AI:n pröva? Först begärda, sedan – i arbetstid – omarkerade.
    Exkluderar gallrade, makulerade och utan text."""
    if nu is None:
        nu = stockholm_now()
    # Begärda går först (äldst först)
    # Titta i alla filer (inklusive OCR) för text, inte bara original/bilagor.
    ids = [r[0] for r in conn.execute(
        "SELECT h.id FROM handling h WHERE h.sekretess_ai_begard_at IS NOT NULL "
        "AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
        "AND EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id "
        "AND COALESCE(f.extraherad_text, '') != '') "
        "ORDER BY h.sekretess_ai_begard_at ASC LIMIT ?", (max_antal,)).fetchall()]
    # Omarkerade: direkt vid intaget (standard, nyast först, så att en ny handling prövas medan AI-stödet fyller i
    # uppgifterna), eller bara i arbetstid, äldst först (inställningen sekretess_tid, användaren 2026-10-09).
    direkt = sekretess_direkt(conn)
    if (direkt or i_ai_arbetstid(conn, nu)) and len(ids) < max_antal:
        mer = conn.execute(
            "SELECT h.id FROM handling h WHERE h.sekretess_ai_at IS NULL "
            "AND h.sekretess_ai_begard_at IS NULL "
            "AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
            # K8 (2026-12-06): låt steg 1 (AI-klassning) bli klar före automatisk steg 2 (sekretessprövning) på
            # ogranskade handlingar så inte ai_sakerhet sätts innan AI-klassaren ens tittat på handlingen.
            "AND (h.granskad_av IS NOT NULL OR (h.process_kod IS NOT NULL AND COALESCE(h.ai_vantar, 0) = 0)) "
            "AND EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id "
            # Beslut (BESLUT) och maskinläst text (OCR) också: annars prövades egna beslut och skannade rutiner
            # aldrig av sig själva (användaren 2026-10-22).
            "AND f.roll IN ('ORIGINAL', 'BILAGA', 'OCR', 'BESLUT') AND COALESCE(f.extraherad_text, '') != '') "
            "ORDER BY h.id " + ("DESC" if direkt else "ASC") + " LIMIT ?", (max_antal - len(ids),)).fetchall()
        ids.extend(r[0] for r in mer)
    return ids


def klipp_vid_mening(text, max_tecken):
    """Korta en text till högst max_tecken vid slutet av en mening, så att skälet inte slutar mitt i ett ord
    (användaren 2026-10-23: sista meningen i AI-stödets säkerhet klipptes av). Finns ingen mening att sluta vid,
    kortas texten vid ett ord och får "…"."""
    text = " ".join((text or "").split())
    if len(text) <= max_tecken:
        return text
    bit = text[:max_tecken]
    slut = max(bit.rfind(". "), bit.rfind("? "), bit.rfind("! "))
    if slut >= max_tecken // 3:
        return bit[:slut + 1]
    return bit[:max_tecken - 1].rsplit(" ", 1)[0] + "…"


TVEKSAM_MARKERING = ("Sekretessprövningen hittade ingen känslig uppgift om en person som går att identifiera. "
                     "Kontrollera om markeringen behövs, och ta bort den om du håller med.")


def sekretess_forslag_spara(conn, handling_id, lagrum, falt, motivering, aktor, modell=None):
    """Spara AI:s sekretessförslag. Ogranskad: spara direkt. Granskad: föreslå rättelse.
    Returnerar 'satt', 'rattelse', 'oforandrad', 'inget' eller 'tveksam' (inget lagrum, men en ogranskad markering
    finns kvar och flaggas för granskning)."""
    row = conn.execute("SELECT * FROM handling WHERE id = ?", (handling_id,)).fetchone()
    if row is None:
        raise ValueError(f"handling {handling_id} finns inte")
    motivering = ren_motivering(motivering)
    nu = stockholm_now().isoformat()
    granskad = row["granskad_av"] is not None
    # En egen (upprättad) eller automatiskt godkänd handling: AI-stödets markering sparas direkt, och en människa prövar
    # den vid en begäran (användaren 2026-10-22). En markering döljer mer i diariet, aldrig mindre. Har en människa själv
    # satt sekretessen blir det ett rättelseförslag som förut.
    if granskad and (row["riktning"] == "UPPRATTAD" or row["auto_godkand_at"]) and not (
            {"sekretess_lagrum", "sekretess_falt"} & person_satta_falt(conn, handling_id)):
        granskad = False

    with conn:
        if not lagrum:
            # Inget lagrum hittat: bara uppdatera tidsstämplarna
            conn.execute(
                "UPDATE handling SET sekretess_ai_at = ?, sekretess_ai_begard_at = NULL WHERE id = ?",
                (nu, handling_id))
            logg(conn, aktor[0], "UPDATE", "handling", handling_id,
                 efter=json.dumps({"sekretess_ai_at": nu}, ensure_ascii=False),
                 orsak="AI:n hittade inget lagrum", kanal="sekretess_natt",
                 aktor_id=aktor[1], modell=modell)
            # Användaren 2026-10-22: ett tillbud utan någon person att knyta till händelsen hade kvar en markering från
            # klassningen, fast prövningen inte hittade något. Markeringen tas inte bort av AI-stödet (en markering för
            # lite kan röja en uppgift), men en ogranskad markering som ingen människa har satt flaggas för granskning.
            if (json.loads(row["sekretess_lagrum"] or "[]") and row["granskad_av"] is None
                    and not ({"sekretess_lagrum", "sekretess_falt"} & person_satta_falt(conn, handling_id))):
                skal = json.loads(row["ai_sakerhet_skal"] or "[]")
                if TVEKSAM_MARKERING not in skal:
                    skal.append(TVEKSAM_MARKERING)
                niva = row["ai_sakerhet"] if row["ai_sakerhet"] in ("GUL", "ROD") else "GUL"
                conn.execute("UPDATE handling SET ai_sakerhet = ?, ai_sakerhet_skal = ? WHERE id = ?",
                             (niva, json.dumps(skal, ensure_ascii=False), handling_id))
                return "tveksam"
            return "inget"

        # Validera lagrum mot katalogen (samma som klassa)
        for lr in lagrum:
            if lr not in LAGRUM:
                raise ValueError(f"okänt lagrum: {lr}")
        # Validera falt
        for f in (falt or []):
            if f not in ALLOWED_SEKRETESS_FALT:
                raise ValueError(f"ogiltigt sekretess_falt: {f}")
        if falt and not lagrum:
            raise ValueError("sekretess_falt kräver sekretess_lagrum")

        nytt_lagrum = json.dumps(lagrum, ensure_ascii=False)
        nytt_falt = json.dumps(sorted(falt), ensure_ascii=False) if falt else None

        # Jämför med nuvarande värde
        gammalt_lagrum = row["sekretess_lagrum"]
        gammalt_falt = row["sekretess_falt"]
        lagrum_samma = json.loads(gammalt_lagrum or "[]") == lagrum
        falt_samma = json.loads(gammalt_falt or "[]") == sorted(falt or [])

        if not granskad:
            # Ogranskad: spara direkt som AI-förslag
            # Bevara beskrivnings-doldning som fanns innan (samma regel som klassa). En granskad handling (upprättad
            # eller automatiskt godkänd) behåller alla sina dolda fält: markeringen döljer mer, aldrig mindre. Svaret
            # på en begäran ärver till exempel en dold mottagare från begäran (G14, genomgången 2026-12-05).
            behall = set(json.loads(row["sekretess_falt"] or "[]"))
            # Det en människa har satt tas aldrig bort av AI-stödet, som i klassa (säkerhetsgranskningen pass 03).
            av_person = {"sekretess_lagrum", "sekretess_falt"} & person_satta_falt(conn, handling_id)
            if row["granskad_av"] is None and not av_person:
                behall &= {"beskrivning"}
            if av_person:
                lagrum = sorted(set(lagrum) | set(json.loads(row["sekretess_lagrum"] or "[]")))
                nytt_lagrum = json.dumps(lagrum, ensure_ascii=False)
            if "sekretess_falt" not in av_person and lagrum and (
                row["ai_larm"] == "skyddad_identitet" or (set(lagrum) & {"OSL 23:2 st.3", "OSL 21:3", "OSL 21:3 a"})
            ):
                extra = set(falt or [])
                if (row["avsandare"] or "").strip():
                    extra.add("avsandare")
                if row["riktning"] == "UTGAENDE" and (row["mottagare"] or "").strip():
                    extra.add("mottagare")
                falt = sorted(extra)
                nytt_falt = json.dumps(falt, ensure_ascii=False) if falt else None
            if behall:
                falt = sorted(set(falt or []) | behall)
                nytt_falt = json.dumps(falt, ensure_ascii=False)
            conn.execute(
                "UPDATE handling SET sekretess_lagrum = ?, sekretess_falt = ?, "
                "sekretess_ai_at = ?, sekretess_ai_begard_at = NULL WHERE id = ?",
                (nytt_lagrum, nytt_falt, nu, handling_id))
            # Färgen följer markeringen (användaren 2026-10-09: en grön handling med "ingen känslig uppgift" fick
            # ändå OSL 25:1). En markering är aldrig grön på vanliga handlingar, och en osäker prövning är röd.
            # K9 (beslut av användaren 2026-12-06, Alternativ 1): på en standardblankett från Personalingången där
            # steg 2 bara bekräftar blankettens fastställda standardgolv utan osäkerhet eller namn i beskrivningen
            # bevaras GRON.
            gammal_niva = row["ai_sakerhet"] or "GRON"
            gamla_skal = [s for s in json.loads(row["ai_sakerhet_skal"] or "[]") if not s.startswith("AI-stödet var säkert")]
            osaker_sekr = (motivering or "").startswith(("AI:n är osäker", "Osäkert"))
            bekraftad_blankett = (
                not osaker_sekr
                and lagrum_samma
                and falt_samma
                and _standardblankett_med_fast_sekretess(conn, row, lagrum)
            )
            if bekraftad_blankett:
                ny_niva = gammal_niva
                skal_text = klipp_vid_mening(f"Sekretessprövningen bekräftar markeringen ({', '.join(lagrum)}): " + (motivering or ""), 600)
            else:
                ny_niva = "ROD" if osaker_sekr else "GUL"
                if SAKERHET_ORDNING.get(gammal_niva, 0) > SAKERHET_ORDNING[ny_niva]:
                    ny_niva = gammal_niva
                skal_text = klipp_vid_mening(f"Sekretessprövningen föreslår en markering ({', '.join(lagrum)}): " + (motivering or ""), 600)
            # Ta bort tidigare sekretessprövning-förslag och gammal tveksam-varning (PT2) så att bara nuvarande gäller.
            skal_utan_sekr = [
                s for s in gamla_skal
                if not s.startswith(("Sekretessprövningen föreslår", "Sekretessprövningen bekräftar"))
                and s != TVEKSAM_MARKERING
            ]
            conn.execute("UPDATE handling SET ai_sakerhet = ?, ai_sakerhet_skal = ? WHERE id = ?",
                         (ny_niva, json.dumps(skal_utan_sekr + [skal_text], ensure_ascii=False), handling_id))
            logg(conn, aktor[0], "UPDATE", "handling", handling_id,
                 efter=json.dumps({"sekretess_lagrum": lagrum, "sekretess_falt": falt or [],
                                    "motivering": (motivering or "")[:600]}, ensure_ascii=False),
                 orsak="AI:s nattliga prövning", kanal="sekretess_natt",
                 aktor_id=aktor[1], modell=modell)
            return "satt"
        else:
            # Granskad: föreslå rättelse om skillnad
            if lagrum_samma and falt_samma:
                conn.execute(
                    "UPDATE handling SET sekretess_ai_at = ?, sekretess_ai_begard_at = NULL WHERE id = ?",
                    (nu, handling_id))
                return "oforandrad"
            if not lagrum_samma:
                rattelse_foresla(conn, handling_id, "sekretess_lagrum", nytt_lagrum,
                                motivering or "AI:s nattliga prövning",
                                aktor=aktor, modell=modell)
            if not falt_samma:
                rattelse_foresla(conn, handling_id, "sekretess_falt", nytt_falt or "[]",
                                motivering or "AI:s nattliga prövning",
                                aktor=aktor, modell=modell)
            conn.execute(
                "UPDATE handling SET sekretess_ai_at = ?, sekretess_ai_begard_at = NULL WHERE id = ?",
                (nu, handling_id))
            return "rattelse"

# --- AI-stödets säkerhet (grön, gul, röd) -------------------------------------------------------------------------
# Färgen bygger på sådant som går att kontrollera, inte på vad modellen säger om sig själv: om AI-stödets olika
# genomgångar var överens, om handlingen har känsliga uppgifter, om texten är maskinläst och om förslaget behövde
# rättas. Modellens egna osäkerheter räknas också, men kan bara göra färgen sämre, aldrig bättre.
SAKERHET_ORDNING = {"GRON": 0, "GUL": 1, "ROD": 2}
SAKERHET_TEXT = {"GRON": "Grön", "GUL": "Gul", "ROD": "Röd"}
SAKERHET_FORKLARING = {"GRON": "AI-stödet var säkert. En snabb kontroll räcker.",
                       "GUL": "Kontrollera det som står nedan.",
                       "ROD": "Granska noga. AI-stödet var osäkert, eller handlingen är känslig."}


PORTAL_STANDARD_LAGRUM = frozenset({"OSL 23:2 st.2", "OSL 23:1"})


def _standardblankett_med_fast_sekretess(conn, row, sekretess_lagrum, allman_status=None):
    """K9 (beslut av användaren 2026-12-06, Alternativ 1): upprättad standardblankett från Personalingången med
    klar handlingstyp, neutral beskrivning utan deltagarnamn och enbart blankettens kända sekretessgolv."""
    if not row or row["kanal"] != "PERSONALPORTAL" or row["riktning"] != "UPPRATTAD":
        return False
    status = allman_status if allman_status is not None else row["allman_status"]
    if status in ("EJ_ALLMAN", "RINGA_BETYDELSE"):
        return False
    if not sekretess_lagrum or not (set(sekretess_lagrum) <= PORTAL_STANDARD_LAGRUM):
        return False
    if not (row["handlingstyp"] or "").strip() or not (row["beskrivning"] or "").strip():
        return False
    dolda = json.loads(row["sekretess_falt"] or "[]")
    if "beskrivning" in dolda:
        return False
    if namnvakt(conn, row["arende_id"], row["beskrivning"]):
        return False
    return True


def ai_sakerhet(conn, handling_id, allman_status, sekretess_lagrum, larm, fran_agenten=None):
    """Färgen och skälen för AI-stödets förslag. fran_agenten: {"niva", "skal": [...]} från agentens genomgångar."""
    niva, skal = "GRON", []

    def hoj(ny, text):
        nonlocal niva
        if SAKERHET_ORDNING[ny] > SAKERHET_ORDNING[niva]:
            niva = ny
        if text not in skal:
            skal.append(text)

    agent = fran_agenten if isinstance(fran_agenten, dict) else {}
    agent_skal = agent.get("skal") or []
    if isinstance(agent_skal, str):  # en text, inte en lista: annars blir varje bokstav ett skäl (handling 2026-00020)
        agent_skal = [agent_skal]
    for text in agent_skal[:8]:
        hoj(agent.get("niva") if agent.get("niva") in SAKERHET_ORDNING else "GUL", ren_motivering(str(text))[:300])
    h = conn.execute(
        "SELECT datum_osaker, kanal, riktning, arende_id, beskrivning, handlingstyp, sekretess_falt, allman_status "
        "FROM handling WHERE id = ?", (handling_id,),
    ).fetchone()
    if h and namnvakt(conn, h["arende_id"], h["beskrivning"]):
        hoj("ROD", "Beskrivningen verkar innehålla ett deltagarnamn. Byt ut namnet innan du godkänner.")
    # Ett larm gör inte förslaget osäkrare: larmet går till rektorn som en notis (agent.py) och kränkning blir ett
    # elevärende. Registratorn sköter diariet och har inget att göra med larmet (användaren 2026-10-23).
    portal_fast_sekr = _standardblankett_med_fast_sekretess(conn, h, sekretess_lagrum, allman_status=allman_status)
    if sekretess_lagrum and not portal_fast_sekr:
        hoj("GUL", f"Handlingen har en sekretessmarkering ({', '.join(sekretess_lagrum)}). Kontrollera markeringen och "
                   "vad som döljs i diariet.")
    if allman_status in ("EJ_ALLMAN", "RINGA_BETYDELSE"):
        hoj("GUL", "AI-stödet föreslår att handlingen " + ("inte är allmän." if allman_status == "EJ_ALLMAN"
                                                            else "är av ringa betydelse."))
    if h and h["datum_osaker"]:
        hoj("GUL", "Datumet då handlingen kom in är osäkert.")
    text = "".join(r[0] or "" for r in conn.execute(
        "SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll IN ('ORIGINAL', 'BILAGA')", (handling_id,)))
    ocr = conn.execute("SELECT 1 FROM fil WHERE handling_id = ? AND roll = 'OCR' AND COALESCE(extraherad_text, '') != ''",
                       (handling_id,)).fetchone()
    if not text.strip() and ocr:
        hoj("GUL", "Texten är maskinläst ur en bild eller en skannad sida och kan innehålla fel.")
    elif not text.strip():
        hoj("ROD", "AI-stödet kunde inte läsa någon text i filen. Förslaget bygger bara på filnamn och avsändare.")
    if not skal:
        if portal_fast_sekr:
            skal.append(
                f"AI-stödet var säkert: standardblankett från Personalingången med fastställd sekretessmarkering "
                f"({', '.join(sekretess_lagrum)}). En snabb kontroll räcker."
            )
        else:
            skal.append("AI-stödet var säkert: ingen känslig uppgift, och alla kontroller kom fram till samma sak.")
    return niva, skal


def ai_traffsakerhet(conn):
    """Hur ofta AI-stödets förslag godkändes utan ändring, per färg. Underlag för att lita mer på de gröna.

    En handling räknas som ändrad om en människa ändrade någon uppgift efter AI-stödets förslag och innan den godkändes.
    Returnerar {färg: {"granskade", "utan_andring", "andel", "falt": {fält: antal}}}."""
    ut = {n: {"granskade": 0, "utan_andring": 0, "andel": None, "falt": {}} for n in SAKERHET_ORDNING}
    for h in conn.execute("SELECT id, ai_sakerhet FROM handling WHERE ai_sakerhet IS NOT NULL AND granskad_av IS NOT NULL "
                          "AND auto_godkand_at IS NULL AND gallrad_at IS NULL"):  # bara det en människa har granskat
        ai = conn.execute("SELECT MAX(id) FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND aktor_typ = 'AI' "
                          "AND atgard = 'UPDATE' AND efter LIKE '%\"sakerhet\"%'", (str(h[0]),)).fetchone()[0]
        if ai is None:
            continue
        andrade = set()
        for r in conn.execute("SELECT efter FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? "
                              "AND aktor_typ = 'ANVANDARE' AND atgard = 'UPDATE' AND id > ? AND kanal LIKE 'granskning%'",
                              (str(h[0]), ai)):
            try:
                andrade |= set(json.loads(r[0] or "{}"))
            except ValueError:
                pass
        s = ut[h[1]]
        s["granskade"] += 1
        if not andrade:
            s["utan_andring"] += 1
        for f in andrade:
            s["falt"][f] = s["falt"].get(f, 0) + 1
    for s in ut.values():
        if s["granskade"]:
            s["andel"] = round(100 * s["utan_andring"] / s["granskade"])
    return ut


# Ärendets typ (användaren 2026-10-09). ARENDE är koden för Allmän: ett ärende utan särskild typ. Begäran skapas bara
# via Begäran och går inte att välja här. Typerna är vanliga i skolans diarium; processen (IHP) avgör gallringen.
ARENDE_TYPER = {
    "ARENDE": "Allmän",
    "KRANKNING": "Kränkande behandling",
    "KLAGOMAL": "Klagomål till huvudman",
    "KLAGOMAL_SKOLA": "Klagomål till skolan",
    "ELEVHALSA": "Elevhälsa och särskilt stöd",
    "FRANVARO": "Frånvaro",
    "OLYCKA": "Olycka och tillbud",
    "OMHANDERTAGANDE": "Omhändertaget föremål",
    "SKADEGORELSE": "Skadegörelse",
    "TILLSYN": "Tillsyn och inspektion",
    "ANTAGNING": "Antagning och skolplacering",
    "PERSONAL": "Personal och arbetsmiljö",
    "AVTAL": "Avtal och inköp",
    "PU_INCIDENT": "Personuppgiftsincident",
    "GDPR_RADERING": "Begäran om radering (GDPR)",
}
# Personuppgiftsincident (användaren 2026-11-04, incidentrutin): ärendet får en uppgift att anmäla till IMY inom
# 72 timmar från att skolan fick kännedom (artikel 33), eller skriva varför det inte behövs. Klockan räknar timmar,
# inte arbetsdagar.
INCIDENT_TIMMAR = 72
INCIDENT_UPPGIFT = ("Anmäl incidenten till IMY inom 72 timmar, eller skriv varför det inte behövs "
                    "(artikel 33 dataskyddsförordningen)")
# Två sorters klagomål (K7–K11, docs/plan/2026-11-16_styrelsens_sidor.md, användaren 2026-11-16). Klagomål till
# huvudmannen får styrelsens process (klagomal.py). Klagomål till skolan hanterar rektorn enligt huvudmannens rutin: det
# skickas inte till styrelsen, och styrelsen ser bara antalet per område i statistiken.
KLAGOMAL_TYPER = ("KLAGOMAL", "KLAGOMAL_SKOLA")
OMRADEN = {"UNDERVISNING": "Undervisning och bedömning", "BEMOTANDE": "Bemötande", "TRYGGHET": "Trygghet och studiero",
           "STOD": "Stöd och elevhälsa", "MALTIDER": "Måltider", "LOKALER": "Lokaler och miljö",
           "ORGANISATION": "Schema och organisation", "ANNAT": "Annat"}
KLAGOMAL_SKOLA_UPPGIFTER = (("Bekräfta till den som klagade att klagomålet har kommit in", 2, "SKOLA_BEKRAFTA"),
                            ("Utred klagomålet och svara den som klagade", 10, "SKOLA_SVARA"))
BEGARAN_TYPER = {"BEGARAN_TF": "Begäran om allmän handling", "BEGARAN_GDPR": "Begäran om registerutdrag (GDPR)"}
# Elevärenden (elevärendemodulen 2026-10-21): ärenden om en elev, som någon ska ta hand om och avsluta med ett
# skrivet resultat. Allmän, avtal, personal, tillsyn och antagning är inte elevärenden; begäran har sitt eget flöde.
# Användaren 2026-11-03: elevhälsan arbetar bara med elevernas hälsa, kränkande behandling och frånvaro. Klagomål och
# olycka/tillbud är vanliga ärenden i diariet sedan dess (som skadegörelse sedan 2026-10-24). Rektorn kan bjuda in
# någon i elevhälsan till vilket ärende som helst (arende_inbjudan).
ELEVARENDE_TYPER = ("KRANKNING", "ELEVHALSA", "FRANVARO")  # SKADEGORELSE, KLAGOMAL och OLYCKA är diariets


def elevarende_ids_sql():
    """SQL: (SELECT id FROM arende WHERE typ IN (...)) för elevärendena, byggd ur ELEVARENDE_TYPER. Används av
    sökningen, den publika portalen och revisorspärren, så listan bara finns på ett ställe (fynd 4, 2026-12-16)."""
    return "(SELECT id FROM arende WHERE typ IN (" + ", ".join(f"'{t}'" for t in ELEVARENDE_TYPER) + "))"
# Vem som arbetar i ett elevärende: elevhälsoteamet och rektorn (beslutsfattaren), aldrig registratorn eller revisorn
# (användaren 2026-10-21, docs/plan/2026-10-21_eht.md E4–E6). Andra ärenden sköts av registratorn och rektorn.
ELEVARENDE_ROLLER = ("BESLUTSFATTARE", "EHT")


def eht_inbjuden(conn, arende_id, anvandare_id):
    """Är användaren i elevhälsan inbjuden till ärendet (arende_inbjudan, användaren 2026-11-03)?"""
    return bool(anvandare_id and conn.execute("SELECT 1 FROM arende_inbjudan WHERE arende_id = ? AND anvandare_id = ?",
                                              (arende_id, anvandare_id)).fetchone())


def eht_bjud_in(conn, arende_id, anvandare_id, aktor_id):
    """Rektorn bjuder in en aktiv användare i elevhälsan till ett ärende som inte är ett elevärende (de ser elevhälsan
    redan). Den inbjudna får en notis och ett mejl med bara länken. ValueError om det inte går; False om hen redan
    var inbjuden."""
    from .eht import _notis, _mejla, _lank
    a = conn.execute("SELECT typ, status, arende_nr FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if not a:
        raise LookupError("Ärendet finns inte.")
    if a["typ"] in ELEVARENDE_TYPER:
        raise ValueError("Elevhälsan ser redan alla elevärenden.")
    if a["typ"] in BEGARAN_TYPER:
        raise ValueError("En begäran sköts av registratorn och beslutsfattaren.")
    if a["status"] == "AVSLUTAD":
        raise ArendeStangt("Ärendet är avslutat.")
    from .auth import har_nagon_roll
    u = conn.execute("SELECT id, epost, roll FROM anvandare WHERE id = ? AND aktiv = 1", (anvandare_id,)).fetchone()
    if not u or not har_nagon_roll(conn, u["id"], ("EHT",), u["roll"]):
        raise ValueError("Välj någon i elevhälsan.")
    if eht_inbjuden(conn, arende_id, u["id"]):
        return False
    with conn:
        conn.execute("INSERT INTO arende_inbjudan (arende_id, anvandare_id, inbjuden_av, inbjuden_at) VALUES (?, ?, ?, ?)",
                     (arende_id, u["id"], aktor_id, stockholm_now().isoformat(timespec="seconds")))
        logg(conn, "ANVANDARE", "CREATE", "arende_inbjudan", f"{arende_id}:{u['id']}",
             efter=json.dumps({"arende_id": arende_id, "anvandare_id": u["id"]}), aktor_id=str(aktor_id))
        _notis(conn, u["id"], "EHT", "eht_inbjuden", f"/eht/arenden/{arende_id}")
    _mejla(u["epost"], f"Du är inbjuden till ärende {a['arende_nr']}",
           f"Rektorn har bjudit in dig till ett ärende.\n\nÖppna det: {_lank(f'/eht/arenden/{arende_id}')}\n\n"
           "Inga namn står i det här mejlet.", "Inbjudan till ett ärende")
    return True


def eht_ta_bort_inbjudan(conn, arende_id, anvandare_id, aktor_id):
    """Rektorn tar bort inbjudan. Det som den inbjudna redan har lagt till står kvar i ärendet."""
    with conn:
        n = conn.execute("DELETE FROM arende_inbjudan WHERE arende_id = ? AND anvandare_id = ?",
                         (arende_id, anvandare_id)).rowcount
        if n:
            logg(conn, "ANVANDARE", "DELETE", "arende_inbjudan", f"{arende_id}:{anvandare_id}",
                 fore=json.dumps({"arende_id": arende_id, "anvandare_id": anvandare_id}), aktor_id=str(aktor_id))
    return bool(n)


def far_arbeta_i_arende(roll, typ):
    """Får rollen arbeta i ärendet (deltagare, uppgifter, ansvarig, avslut)? Rollen är den inloggades roll
    (systemadminen har rollen ADMIN här)."""
    if typ in ELEVARENDE_TYPER:
        return roll in ELEVARENDE_ROLLER
    return roll in ("ADMIN", "BESLUTSFATTARE")


# Fasta uppgifter när ett elevärende skapas (beslut 2026-10-21: användaren bad seniorn välja det bästa och mest
# praktiska arbetssättet). Lagens steg blir uppgifter med en ansvarig och en dag, och ärendet kan inte avslutas förrän
# alla är gjorda (R5). Så syns kedjan rektor → huvudman → utredning → åtgärder → uppföljning utan nya fält.
# Dagarna är arbetsdagar från att ärendet öppnades. Lagen säger "skyndsamt" och "snarast", inte ett antal dagar;
# dagarna här är skolans arbetsrutin och kan ändras här.
# (text, arbetsdagar, mall, vem): mall är formuläret i eht_mallar.py. vem "rektor": uppgiften är rektorns (skollagen
# 6 kap. 10 § fjärde stycket), och den läggs på en aktiv rektor (BESLUTSFATTARE) om det finns en (användaren 2026-10-21).
UPPGIFTSMALLAR = {
    "KRANKNING": (
        ("Dokumentera vad som hände", 0, "INFORMERA_REKTOR", None),
        ("Anmäl till huvudman (skollagen 6 kap. 10 §, rektorn gör det)", 1, "ANMAL_HUVUDMAN", "rektor"),
        ("Utred vad som har hänt: prata med eleven, de inblandade och vårdnadshavarna (6 kap. 10 a §)", 5, "UTRED", None),
        ("Bestäm och gör åtgärder som hindrar att det händer igen (6 kap. 10 a §)", 10, "ATGARDER", None),
        ("Följ upp att åtgärderna fungerar, och prata med eleven igen", 25, "FOLJ_UPP", None),
    ),
    "FRANVARO": (
        ("Börja utreda frånvaron med eleven, vårdnadshavarna och elevhälsan (skollagen 7 kap. 19 a §)", 2, "UTRED_FRANVARO", None),
        ("Anmäl till huvudman att en utredning har börjat (7 kap. 19 a §)", 3, "ANMAL_HUVUDMAN_FRANVARO", "rektor"),
        ("Underrätta elevens hemkommun om att en frånvaroutredning har inletts (skollagen 7 kap. 22 §)", 3, "UNDERRATTA_HEMKOMMUN", "rektor"),
        ("Följ upp att eleven är i skolan igen", 25, "FOLJ_UPP_FRANVARO", None),
    ),
    # Skollagen 3 kap. 7–9 §§ (P3-EXT-02): läggs till när ärendet markeras med stödbehov (stod_steg=1 eller STOD-anmälan),
    # så att lätta elevärenden utan fasta uppgifter fortsätter att fungera som förut.
    "ELEVHALSA": (
        ("Utred behovet av särskilt stöd (skollagen 3 kap. 7 §)", 5, "KARTLAGG_STOD", None),
        ("Besluta om åtgärdsprogram (skollagen 3 kap. 9 §, rektorn gör det)", 10, "ATGARDSPROGRAM", "rektor"),
        ("Följ upp och utvärdera åtgärdsprogrammet", 25, "FOLJ_UPP_STOD", None),
    ),
    # Skadegörelse (5 kap. 9–10 §§) var ett elevärende 2026-10-23–24. Användaren 2026-10-24 kväll: "skadegörelse är inget
    # för elevhälsan"; det är ett vanligt ärende i diariet så länge, utan elevhälsans uppgifter.
    # Klagomål (4 kap. 8 §) var ett elevärende till 2026-11-03 (användaren: "den typen av ärenden borde inte finnas
    # där"). Formulären BEKRAFTA, UTRED_KLAGOMAL och SVARA finns kvar i eht_mallar för uppgifter som redan är skapade.
}


# Förskola (8 kap. 9 § skollagen): särskilt stöd i förskolan har inget åtgärdsprogram enligt 3 kap. 9 §.
UPPGIFTSMALLAR_FORSKOLA_ELEVHALSA = (
    ("Kartlägg och utforma särskilt stöd i förskolan (skollagen 8 kap. 9 §)", 5, "KARTLAGG_STOD", None),
    ("Följ upp stödet med vårdnadshavarna (skollagen 8 kap. 9 §)", 25, "FOLJ_UPP_STOD", None),
)


def rektor_id(conn):
    """En aktiv rektor (BESLUTSFATTARE), den med lägst id. Har rektorn aktivt semesterläge med ställföreträdare
    styrs nya uppgifter till ersättaren (P2-EXT-01). None om det inte finns någon."""
    from . import auth, semesterlage
    villkor, params = auth.roller_villkor("u", ("BESLUTSFATTARE",))
    r = conn.execute(f"SELECT u.id FROM anvandare u WHERE u.aktiv = 1 AND {villkor} ORDER BY u.id LIMIT 1",
                     params).fetchone()
    if not r:
        return None
    ers = semesterlage.aktiv_ersattare(conn, r[0])
    return ers["id"] if ers else r[0]


def _elevarende_ansvarig(conn, typ, aktor):
    """Id för den som blir ansvarig för ett elevärende hen skapar eller tar: en människa i elevhälsoteamet eller
    rektorn. Annars None."""
    if typ not in ELEVARENDE_TYPER or aktor[0] != "ANVANDARE" or not str(aktor[1] or "").isdigit():
        return None
    from .auth import har_nagon_roll
    u = conn.execute("SELECT roll FROM anvandare WHERE id = ?", (int(aktor[1]),)).fetchone()
    return int(aktor[1]) if u and har_nagon_roll(conn, int(aktor[1]), ELEVARENDE_ROLLER, u["roll"]) else None


def _lagg_uppgiftsmall(conn, arende_id, typ, nu, aktor, ansvarig=None, stod_steg=False, forskola=False,
                       kanal="ansvarig_auto"):
    """Den som skapar eller tar ett elevärende blir ansvarig för det och får ärendetypens fasta uppgifter
    (UPPGIFTSMALLAR). Körs inne i en transaktion. Bara en människa i elevhälsoteamet eller rektorn (E6, E7): skapar
    registratorn ett elevärende i diariet står det utan ansvarig, tills någon i EHT tar det (arende_ta)."""
    ansvarig = ansvarig or _elevarende_ansvarig(conn, typ, aktor)
    if not ansvarig:
        return
    fore = conn.execute("SELECT tilldelad_id FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if fore and fore["tilldelad_id"] != ansvarig:  # vem som blir ansvarig syns i loggen (säkerhetsgranskningen pass 03)
        conn.execute("UPDATE arende SET tilldelad_id = ? WHERE id = ?", (ansvarig, arende_id))
        logg(conn, aktor[0], "UPDATE", "arende", arende_id, aktor_id=aktor[1], kanal=kanal,
             fore=json.dumps({"tilldelad_id": fore["tilldelad_id"]}), efter=json.dumps({"tilldelad_id": ansvarig}))
    if conn.execute("SELECT 1 FROM arende_uppgift WHERE arende_id = ?", (arende_id,)).fetchone():
        return
    from .eht import lagen_kraver, UPPHORT
    from .skolregister import ar_forskola_arende
    anm = json.loads(conn.execute("SELECT anmalan_data FROM arende WHERE id = ?", (arende_id,)).fetchone()[0] or "{}")
    if typ == "ELEVHALSA" and not stod_steg and anm.get("oro_typ") != "STOD" and anm.get("sort_nyckel") != "STOD":
        mallar = ()
    elif typ == "ELEVHALSA" and (forskola or ar_forskola_arende(conn, arende_id)):
        mallar = UPPGIFTSMALLAR_FORSKOLA_ELEVHALSA
    else:
        mallar = UPPGIFTSMALLAR.get(typ, ())
    tidigare = []
    for text, dagar, mall, vem in mallar:
        # Anmälan på webben (användaren 2026-10-26): har kränkningen upphört enligt anmälaren behövs ingen uppföljning;
        # annars är Följ upp klar senast den dag anmälaren valde.
        if mall.startswith("FOLJ_UPP") and anm.get("lost") == UPPHORT:
            continue
        # Anmäl till huvudmannen bara när lagen kräver det (skollagen 6 kap. 10 §, användaren 2026-10-25), eller när
        # anmälan redan är gjord. Står det klart senare läggs steget till då (eht.folj_lagen).
        if mall == "ANMAL_HUVUDMAN" and not lagen_kraver(conn, arende_id) and not conn.execute(
                "SELECT 1 FROM huvudman_anmalan WHERE arende_id = ? AND sort = 'KRANKNING'", (arende_id,)).fetchone():
            continue
        # HA8 (skollagen 7 kap. 22 §): underrättelse till hemkommunen gäller bara skolpliktiga elever, inte förskolan.
        if mall == "UNDERRATTA_HEMKOMMUN" and (forskola or ar_forskola_arende(conn, arende_id)):
            continue
        dag = arbetsdagar_fram(nu, dagar).strftime("%Y-%m-%d")
        if mall.startswith("FOLJ_UPP") and anm.get("uppfoljning"):
            # Aldrig före stegen innan, till exempel Åtgärder (genomgång 2026-12-05, G2).
            dag = max([anm["uppfoljning"], *tidigare])
        tidigare.append(dag)
        gor = (rektor_id(conn) or ansvarig) if vem == "rektor" else ansvarig
        cur = conn.execute(
            "INSERT INTO arende_uppgift (arende_id, text, ansvarig, tidsmal_at, skapad_av, skapad_at, mall) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)", (arende_id, text, gor, dag, ansvarig, nu.isoformat(), mall))
        logg(conn, aktor[0], "CREATE", "arende_uppgift", cur.lastrowid,
             efter=json.dumps({"text": text, "ansvarig": gor, "tidsmal_at": dag, "mall": typ}, ensure_ascii=False),
             kanal="arende_uppgift", aktor_id=aktor[1])
    # Rektorn kan anmäla kränkningen till huvudmannen innan någon har tagit ärendet (2026-10-24 kväll). Då är steget
    # gjort redan när det kommer.
    h = conn.execute("SELECT skickad_at, skickad_av, handling_id, data FROM huvudman_anmalan WHERE arende_id = ? "
                     "AND sort = 'KRANKNING' ORDER BY id LIMIT 1", (arende_id,)).fetchone()
    if h:
        conn.execute("UPDATE arende_uppgift SET klar_at = ?, klar_av = ?, data = ? WHERE arende_id = ? "
                     "AND mall = 'ANMAL_HUVUDMAN' AND klar_at IS NULL",
                     (h["skickad_at"], h["skickad_av"], json.dumps({
                         "varden": json.loads(h["data"] or "{}"), "handling_id": h["handling_id"], "av": h["skickad_av"],
                         "at": h["skickad_at"], "resultat": f"Rektorn anmälde kränkningen till huvudmannen {h['skickad_at'][:10]}."},
                         ensure_ascii=False), arende_id))



def arende_ta(conn, arende_id, aktor):
    """"Jag tar ärendet" (E7): den som klickar blir ansvarig för elevärendet, och har ärendet inga uppgifter än får
    hen typens fasta uppgifter, räknade från i dag. Bara ett öppet elevärende utan ansvarig."""
    typ = _oppet_arende(conn, arende_id)
    if typ not in ELEVARENDE_TYPER:
        raise ValueError("Bara ett elevärende kan tas här.")
    a = conn.execute("SELECT tilldelad_id FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if a["tilldelad_id"]:
        raise ArendeStangt("Någon annan ansvarar redan för ärendet.")
    with conn:
        _lagg_uppgiftsmall(conn, arende_id, typ, stockholm_now(), aktor, kanal="arende_ta")

# Ärendetyper med ett eget golv för bevarandetiden: ärendet får aldrig kortare tid än processen ger (beslut B1
# 2026-11-11, docs/plan/2026-11-11_granskning_sondag_till_onsdag.md). Elevhälsa: process 3.3, 10 år i planen
# (granskningen 2026-10-21, K4). Ärendet har egen dokumentation (deltagare, uppgifter, resultat) utöver handlingarna.
ARENDE_GOLV_PROCESS = {"ELEVHALSA": "3.3"}


def arende_gallringstid(conn, arende_id):
    """När ärendeposten tidigast får tas bort, och varifrån tiden kommer. Den enda källan: ärendesidan, det sparade
    datumet (arende.bevaras_till) och arkivpaketet (earkiv) använder den.

    Ärendet är en struktur, inte en handling: det har ingen egen process att välja (användaren 2026-11-10). Tiden är
    den längsta av handlingarnas bevarandetider, så att ärendet finns kvar så länge någon handling i det finns. En
    handling utan datum (den bevaras, eller den saknar process och gallras därför aldrig) gör att ärendet bevaras.
    Golv (beslut B1 2026-11-11): aldrig kortare än 7 år från att ärendet öppnades, och aldrig kortare än processen ger
    för ett ärende som har en sparad process sedan förut eller en typ i ARENDE_GOLV_PROCESS.
    Bara handlingarna i ärendet räknas. Handlingarna som begärs ut i en begäran hör till andra ärenden (beslut B7).

    Returnerar (datum eller None för alltid, "handlingar" | "golv" | "minsta")."""
    a = conn.execute("SELECT oppnad_at, typ, process_kod FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if a is None:
        return None, "minsta"
    tider = [r[0] for r in conn.execute(
        "SELECT bevaras_till FROM handling WHERE arende_id = ? AND gallrad_at IS NULL AND makulerad_at IS NULL",
        (arende_id,))]
    if any(t is None for t in tider):
        return None, "handlingar"
    sju = arende_bevaras_till(conn, None, a["oppnad_at"])
    golv_kod = a["process_kod"] or ARENDE_GOLV_PROCESS.get(a["typ"])
    if golv_kod and conn.execute("SELECT 1 FROM process WHERE kod = ?", (golv_kod,)).fetchone():
        golv = arende_bevaras_till(conn, golv_kod, a["oppnad_at"])
        if golv is None:
            return None, "golv"
    else:
        golv = None
    # Datumen jämförs som dagar (ÅÅÅÅ-MM-DD): handlingarnas bevaras_till kan ha klockslag.
    kandidater = [(str(t)[:10], "handlingar") for t in tider]
    kandidater += [(golv[:10], "golv")] if golv else []
    kandidater += [(sju[:10], "minsta")] if sju else []
    if not kandidater:
        return None, "minsta"
    # Lika datum: handlingarna först, sedan golvet, så att förklaringen på sidan säger det mest konkreta.
    ordning = {"handlingar": 2, "golv": 1, "minsta": 0}
    return max(kandidater, key=lambda k: (k[0], ordning[k[1]]))


def arende_bevaras_till_uppdatera(conn, arende_id):
    """Skriv ärendets bevarandetid igen, efter att handlingar kommit in, ändrats, tagits bort eller gallrats.
    Anroparen äger transaktionen (with conn): förut hade funktionen en egen, som sparade anroparens ändring innan
    loggraden var skriven (granskningen 2026-11-11, F5)."""
    if not arende_id:
        return None
    datum, _ = arende_gallringstid(conn, arende_id)
    conn.execute("UPDATE arende SET bevaras_till = ? WHERE id = ?", (datum, arende_id))
    return datum


def arende_bevaras_till(conn, process_kod, oppnad_at):
    """Senast vilken dag ärendet ska bevaras. Med en process gäller samma regel som för handlingarna i processen
    (berakna_bevaras_till: Elevhälsa 3.3 är 10 år, och None betyder att det bevaras för alltid). Utan process,
    eller med en okänd process: 7 år från att ärendet öppnades. Förut var det alltid 7 år, också för
    elevhälsoärenden (juridisk granskning 2026-10-21)."""
    if process_kod and conn.execute("SELECT 1 FROM process WHERE kod = ?", (process_kod,)).fetchone():
        return berakna_bevaras_till(conn, process_kod, oppnad_at)
    try:
        return plus_ar(datetime.fromisoformat(oppnad_at), 7).strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        return None


def arende_skapa(conn, rubrik, typ="ARENDE", process_kod=None,
                aktor=("SYSTEM", None), allvar=None, kannedom=None, omrade=None, stod_steg=False, forskola=False):
    """Skapa nytt ärende med sekventiellt nummer per år. allvar: vad en kränkning gäller (eht_mallar.ALLVAR), satt
    innan de fasta uppgifterna läggs, eftersom den avgör om steget Anmäl till huvudmannen behövs (2026-10-25)."""
    fel = validate_beskrivning(rubrik)
    if fel:
        raise ValueError("rubrik ogiltig: " + "; ".join(fel))
    if typ not in ARENDE_TYPER and typ not in BEGARAN_TYPER:
        raise ValueError("Välj en typ i listan.")

    nu = stockholm_now()
    with conn:
        # Sekventiellt nummer: YYYY-NNNN
        year = nu.year
        # Också numren på borttagna ärenden: ett nummer används aldrig igen (beslut B3 2026-11-11).
        row = conn.execute(
            "SELECT COALESCE(MAX(CAST(SUBSTR(arende_nr, 6) AS INTEGER)), 0) FROM "
            "(SELECT arende_nr FROM arende UNION ALL SELECT arende_nr FROM arende_borttaget) WHERE arende_nr LIKE ?",
            (f"{year}-%",)
        ).fetchone()
        seq = row[0] + 1
        arende_nr = f"{year}-{seq:04d}"

        bevaras_till = arende_bevaras_till(conn, process_kod, nu.isoformat())

        conn.execute("""
            INSERT INTO arende (arende_nr, rubrik, typ, process_kod, oppnad_at,
                bevaras_till, allvar, omrade)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            arende_nr, rubrik, typ, process_kod,
            nu.isoformat(),
            bevaras_till, allvar or None, (omrade or None) if typ in KLAGOMAL_TYPER else None
        ))

        arende_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        arende_bevaras_till_uppdatera(conn, arende_id)  # samma regel som överallt annars (golvet för typen, B1)
        ansvarig = _elevarende_ansvarig(conn, typ, aktor)
        logg(conn, aktor[0], "CREATE", "arende", arende_id,
             efter=json.dumps({"nr": arende_nr, "typ": typ, **({"tilldelad_id": ansvarig} if ansvarig else {}),
                               **({"omrade": omrade} if omrade and typ in KLAGOMAL_TYPER else {})}),
             aktor_id=aktor[1])
        _lagg_uppgiftsmall(conn, arende_id, typ, nu, aktor, stod_steg=stod_steg, forskola=forskola)
        if typ == "PU_INCIDENT":
            _incident_klocka(conn, arende_id, kannedom or nu, aktor)
        if typ == "KLAGOMAL_SKOLA":
            _klagomal_till_skolan(conn, arende_id, nu, aktor)
        if typ == "GDPR_RADERING":
            from . import gdpr_radering
            gdpr_radering.initiera_arende(conn, arende_id, nu, aktor)
    if typ == "KLAGOMAL":
        # Klagomålet får sin process direkt, vilken väg ärendet än skapas (skollagen 4 kap. 8 §, användaren 2026-11-10).
        from . import klagomal
        klagomal.oppna(conn, arende_id, aktor=aktor)
    if typ == "PU_INCIDENT":
        # Huvudmannen är personuppgiftsansvarig och ska veta om incidenten (GDPR art. 5.2, 24, 33; HA7 2026-11-15).
        from . import huvudman_ansvar
        huvudman_ansvar.incident_till_styrelsen(conn, arende_id)
    return arende_id


def _klagomal_till_skolan(conn, arende_id, nu, aktor):
    """K9: rektorn blir ansvarig för ett klagomål till skolan och får två uppgifter, en gång. Körs i en transaktion."""
    rektor = rektor_id(conn)
    if not rektor:
        return
    if conn.execute("SELECT tilldelad_id FROM arende WHERE id = ?", (arende_id,)).fetchone()[0] is None:
        conn.execute("UPDATE arende SET tilldelad_id = ? WHERE id = ?", (rektor, arende_id))
        # Att rektorn blir ansvarig är en ändring och ska stå i loggen (granskningen 2026-11-18, F2).
        logg(conn, aktor[0], "UPDATE", "arende", arende_id, fore=json.dumps({"tilldelad_id": None}),
             efter=json.dumps({"tilldelad_id": rektor}), kanal="klagomal_skola", aktor_id=aktor[1])
    finns = {r[0] for r in conn.execute("SELECT mall FROM arende_uppgift WHERE arende_id = ?", (arende_id,))}
    for text, dagar, mall in KLAGOMAL_SKOLA_UPPGIFTER:
        if mall in finns:
            continue
        dag = arbetsdagar_fram(nu, dagar).strftime("%Y-%m-%d")
        cur = conn.execute("INSERT INTO arende_uppgift (arende_id, text, ansvarig, tidsmal_at, skapad_av, skapad_at, mall) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?)", (arende_id, text, rektor, dag, rektor, nu.isoformat(), mall))
        logg(conn, aktor[0], "CREATE", "arende_uppgift", cur.lastrowid, aktor_id=aktor[1],
             efter=json.dumps({"text": text, "ansvarig": rektor, "tidsmal_at": dag, "mall": mall}, ensure_ascii=False))


def _klagomal_inte_till_skolan(conn, arende_id, ny_typ, tilldelad_id, aktor):
    """K10 (granskningen 2026-11-18, F1): ett klagomål till skolan byter typ. Rektorns öppna uppgifter från K9 tas bort,
    med en rad i loggen var; gjorda uppgifter står kvar. Lyfts det till huvudmannen tar styrelsens process över, och
    rektorn är inte längre ansvarig (ett klagomål till huvudmannen har ingen ansvarig, som när det skapas så).
    Körs i en transaktion."""
    for r in conn.execute("SELECT id, mall FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL AND mall IN (%s)"
                          % ",".join("?" * len(KLAGOMAL_SKOLA_UPPGIFTER)),
                          (arende_id, *(m for _t, _d, m in KLAGOMAL_SKOLA_UPPGIFTER))).fetchall():
        conn.execute("DELETE FROM arende_uppgift WHERE id = ?", (r["id"],))
        logg(conn, aktor[0], "DELETE", "arende_uppgift", r["id"], fore=json.dumps({"mall": r["mall"]}),
             orsak="Ärendet är inte längre ett klagomål till skolan (K10)", kanal="arende_uppgift", aktor_id=aktor[1])
    if ny_typ == "KLAGOMAL" and tilldelad_id is not None:
        conn.execute("UPDATE arende SET tilldelad_id = NULL WHERE id = ?", (arende_id,))
        logg(conn, aktor[0], "UPDATE", "arende", arende_id, fore=json.dumps({"tilldelad_id": tilldelad_id}),
             efter=json.dumps({"tilldelad_id": None}), kanal="klagomal_skola", aktor_id=aktor[1])


def _incident_klocka(conn, arende_id, kannedom, aktor):
    """72 timmar från kännedom: ärendets tidsmål och en uppgift till den som registrerade incidenten."""
    sthlm = ZoneInfo("Europe/Stockholm")
    kannedom = kannedom.astimezone(sthlm) if kannedom.tzinfo else kannedom.replace(tzinfo=sthlm)
    slut = (kannedom + timedelta(hours=INCIDENT_TIMMAR)).isoformat(timespec="minutes")
    vem = int(aktor[1]) if aktor[0] == "ANVANDARE" and str(aktor[1] or "").isdigit() else None
    conn.execute("UPDATE arende SET tidsmal_at = ?, tilldelad_id = COALESCE(tilldelad_id, ?) WHERE id = ?",
                 (slut, vem, arende_id))
    cur = conn.execute("INSERT INTO arende_uppgift (arende_id, text, ansvarig, tidsmal_at, skapad_av, skapad_at, mall) "
                       "VALUES (?, ?, ?, ?, ?, ?, 'IMY_72H')",
                       (arende_id, INCIDENT_UPPGIFT, vem, slut, vem, stockholm_now().isoformat()))
    logg(conn, aktor[0], "CREATE", "arende_uppgift", cur.lastrowid, aktor_id=aktor[1],
         efter=json.dumps({"text": INCIDENT_UPPGIFT, "ansvarig": vem, "tidsmal_at": slut,
                           "kannedom_at": kannedom.isoformat(timespec="minutes")}, ensure_ascii=False))


def incident_tid_kvar(tidsmal, nu=None):
    """Timmar kvar till 72-timmarsgränsen, som text: (text, nivå)."""
    nu = nu or stockholm_now()
    t = datetime.fromisoformat(tidsmal)
    t = t if t.tzinfo else t.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
    h = int((t - nu).total_seconds() // 3600)
    if h < 0:
        return (f"{-h} {'timme' if -h == 1 else 'timmar'} för sent", "fel")
    return (f"{h} {'timme' if h == 1 else 'timmar'} kvar", "fel" if h < 24 else "varning")


def handling_koppla(conn, handling_id, arende_id, aktor=("SYSTEM", None)):
    """Koppla en handling till ett ärende. Låg den i ett annat ärende flyttas den, och båda ärendenas tid räknas om."""
    fore = conn.execute("SELECT arende_id FROM handling WHERE id = ?", (handling_id,)).fetchone()
    fore = fore[0] if fore else None
    with conn:
        conn.execute(
            "UPDATE handling SET arende_id = ? WHERE id = ?",
            (arende_id, handling_id)
        )
        logg(conn, aktor[0], "UPDATE", "handling", handling_id,
             fore=json.dumps({"arende_id": fore}) if fore and fore != arende_id else None,
             efter=json.dumps({"arende_id": arende_id}),
             aktor_id=aktor[1])
        sekretess_golv(conn, handling_id)  # i ett elevärende: minst OSL 23:2 andra stycket (2026-11-02)
        arende_bevaras_till_uppdatera(conn, arende_id)  # ärendet sparas lika länge som sina handlingar (2026-11-10)
        if fore and fore != arende_id:
            arende_bevaras_till_uppdatera(conn, fore)  # det gamla ärendet speglar också sina handlingar
    _klagomal_datum(conn, arende_id)


def _klagomal_datum(conn, arende_id):
    """D3 (docs/plan/2026-11-15_huvudmannens_ansvar.md): ett klagomål får datumet från sina inkomna handlingar."""
    if arende_id and conn.execute("SELECT 1 FROM arende WHERE id = ? AND typ = 'KLAGOMAL'", (arende_id,)).fetchone():
        from . import klagomal
        klagomal.inkom_fran_handlingar(conn, arende_id)


def begaran_ingen(conn, begaran_id, skal, aktor=("ANVANDARE", None)):
    """Det här är ingen begäran: den registrerades av misstag, oftast av AI-stödet (användaren 2026-10-09). Begäran
    får status MAKULERAD och ärendet avslutas, med skälet. Numret står kvar i diariet. Handlingen som togs för en
    begäran blir en vanlig handling igen, utan ärende, så att den kan läggas i rätt ärende (eller makuleras).
    Handlingar som AI-stödet föreslog släpps. Bara medan begäran är öppen (NY): efter ett beslut gäller omprövning."""
    skal = " ".join((skal or "").split())
    if len(skal) < 5:
        raise ValueError("Skriv kort varför det inte är en begäran.")
    b = conn.execute("SELECT id, status, arende_id, kalla_handling_id FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        raise LookupError("begaran")
    if b["status"] != "NY":
        raise ValueError("Begäran är redan beslutad eller klar. Då gäller omprövning, inte felregistrering.")
    nu = stockholm_now().isoformat()
    with conn:
        conn.execute("DELETE FROM begaran_handling WHERE begaran_id = ?", (begaran_id,))
        conn.execute("UPDATE begaran SET status = 'MAKULERAD', kalla_handling_id = NULL, tilldelad_id = NULL, "
                     "kontroll_notering = ? WHERE id = ?", (skal, begaran_id))
        logg(conn, aktor[0], "UPDATE", "begaran", begaran_id, aktor_id=aktor[1], orsak="Ingen begäran: " + skal,
             fore=json.dumps({"status": "NY", "kalla_handling_id": b["kalla_handling_id"]}),
             efter=json.dumps({"status": "MAKULERAD", "kalla_handling_id": None}))
        if b["kalla_handling_id"]:
            conn.execute("UPDATE handling SET arende_id = NULL WHERE id = ? AND arende_id = ?",
                         (b["kalla_handling_id"], b["arende_id"]))
            logg(conn, aktor[0], "UPDATE", "handling", b["kalla_handling_id"], aktor_id=aktor[1],
                 fore=json.dumps({"arende_id": b["arende_id"]}), efter=json.dumps({"arende_id": None}),
                 orsak="Handlingen var ingen begäran")
            arende_bevaras_till_uppdatera(conn, b["arende_id"])
        if b["arende_id"]:
            conn.execute("UPDATE arende SET status = 'AVSLUTAD', avslutad_at = ? WHERE id = ?", (nu, b["arende_id"]))
            logg(conn, aktor[0], "UPDATE", "arende", b["arende_id"], aktor_id=aktor[1],
                 efter=json.dumps({"status": "AVSLUTAD", "motivering": "Felregistrerad: ingen begäran. " + skal}))
    return b["kalla_handling_id"]


def arende_avsluta(conn, arende_id, motivering, aktor=("SYSTEM", None)):
    """Avsluta ett ärende. Anteckningen sparas i ärendet (arende.avslut_anteckning). Öppnas ärendet igen och avslutas
    på nytt läggs den nya anteckningen efter den gamla, så att inget försvinner.
    För ett elevärende står anteckningen inte i loggraden: den är fritext om elever, och revisorn kan exportera hela
    loggen (juridisk granskning 2026-10-21). Andra ärenden har korta systemtexter, som står kvar i loggen."""
    a = conn.execute("SELECT typ, avslut_anteckning FROM arende WHERE id = ?", (arende_id,)).fetchone()
    nu = stockholm_now()
    text = (motivering or "").strip() or None
    if a and a["avslut_anteckning"] and text:
        text = f"{a['avslut_anteckning']}\n\n{nu.strftime('%Y-%m-%d')}: {text}"
    elif a and a["avslut_anteckning"]:
        text = a["avslut_anteckning"]
    elevarende = bool(a) and a["typ"] in ELEVARENDE_TYPER
    with conn:
        conn.execute("UPDATE arende SET status = 'AVSLUTAD', avslutad_at = ?, avslut_anteckning = ? WHERE id = ?",
                     (nu.isoformat(), text, arende_id))
        logg(conn, aktor[0], "UPDATE", "arende", arende_id,
             efter=json.dumps({"status": "AVSLUTAD", "anteckning": "i ärendet" if motivering else None}
                              if elevarende else {"status": "AVSLUTAD", "motivering": motivering}),
             aktor_id=aktor[1])


# Hur personen vill få handlingarna. Koderna används också i beslutet (avgift och utlämningssätt).
ONSKAD_FORMER = {"EPOST": "Kopia per e-post", "PAPPER": "Papperskopia per post", "PA_STALLET": "Läsa på plats",
                 "REKOMMENDERAT": "Rekommenderat brev med mottagningsbevis", "HAMTAS": "Hämtas personligen mot legitimation"}


def _epost_adress(text):
    """E-postadressen i en avsändare som "Karin Svensson <karin.s@example.se>"."""
    m = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text or "")
    return m.group(0) if m else None


def _namn_i_avsandare(text):
    """Namnet i en avsändare som "Karin Svensson <karin.s@example.se>". Tom text om det inte finns."""
    namn = re.sub(r"<?[\w.+-]+@[\w-]+(?:\.[\w-]+)+>?", "", text or "").strip().strip('"').strip()
    return namn[:200]


class BegaranFinns(ValueError):
    """Handlingen är redan en begäran. begaran_id: den som finns."""
    def __init__(self, text, begaran_id):
        super().__init__(text)
        self.begaran_id = begaran_id


def gdpr_tidsmal(mottagen):
    """GDPR: en kalendermånad från mottagandet (artikel 12.3). Samma dag i nästa månad, eller månadens sista dag."""
    import calendar
    year, month = mottagen.year, mottagen.month + 1
    if month > 12:
        month, year = 1, year + 1
    return mottagen.replace(year=year, month=month, day=min(mottagen.day, calendar.monthrange(year, month)[1]))


def begaran_andra_registrering(conn, begaran_id, text, kanal, typ, mottagen_at, aktor=("SYSTEM", None)):
    """Gå tillbaka till steg 1 och ändra registreringen (användaren 2026-10-08): vad som begärs, hur den kom in,
    typ och när den kom in. Bara innan beslutet (status NY). Tidsmålet räknas om från den nya tiden. Ändras texten
    söker AI-stödet efter handlingar igen; handlingarna som redan finns i begäran står kvar."""
    b = conn.execute("SELECT b.*, a.typ AS arende_typ FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id "
                     "WHERE b.id = ?", (begaran_id,)).fetchone()
    if not b:
        raise LookupError("Begäran finns inte.")
    if b["status"] != "NY":
        raise BegaranLast("Registreringen kan bara ändras innan beslutet är fattat.")
    text = (text or "").strip()
    if not text and not b["kalla_handling_id"]:
        raise ValueError("Skriv kort vad personen begär.")
    if kanal not in ("TELEFON", "BESOK", "MEJL", "BREV"):
        raise ValueError("Välj hur begäran kom in.")
    if typ not in ("TF", "GDPR"):
        raise ValueError("Välj typ.")
    sthlm = ZoneInfo("Europe/Stockholm")
    try:
        mottagen = datetime.fromisoformat(str(mottagen_at).strip())
    except ValueError:
        raise ValueError("Skriv datum och tid då begäran kom in, till exempel 2026-10-08 09:30.")
    mottagen = mottagen.astimezone(sthlm) if mottagen.tzinfo else mottagen.replace(tzinfo=sthlm)
    if mottagen > stockholm_now() + timedelta(minutes=5):
        raise ValueError("Begäran kan inte ha kommit in i framtiden.")
    arende_typ = "BEGARAN_GDPR" if typ == "GDPR" else "BEGARAN_TF"
    forlangd = conn.execute("SELECT forlangd_at FROM begaran WHERE id = ?", (begaran_id,)).fetchone()[0]
    tidsmal = ((_plus_manader(mottagen, 3) if forlangd else gdpr_tidsmal(mottagen)) if typ == "GDPR" else tidsmal_for(
        conn, mottagen, begaran_behover_sekretessprovning(conn, begaran_id)))
    ny_text = text != (b["begaran_text"] or "")
    fore = {"begaran_text": b["begaran_text"], "kanal": b["kanal"], "typ": b["arende_typ"],
            "mottagen_at": b["mottagen_at"], "tidsmal_at": b["tidsmal_at"]}
    efter = {"begaran_text": text, "kanal": kanal, "typ": arende_typ, "mottagen_at": mottagen.isoformat(),
             "tidsmal_at": tidsmal.isoformat(), **({"ai_soker_igen": True} if ny_text else {})}
    with conn:
        conn.execute("UPDATE begaran SET begaran_text = ?, kanal = ?, mottagen_at = ?, tidsmal_at = ? WHERE id = ?",
                     (text, kanal, mottagen.isoformat(), tidsmal.isoformat(), begaran_id))
        if ny_text:
            conn.execute("UPDATE begaran SET ai_forslag_at = NULL, ai_sokord = NULL, ai_fel = NULL, "
                         "ai_sokplatser = NULL WHERE id = ?", (begaran_id,))
            # Handlingar som någon lade till granskas igen mot den nya texten.
            conn.execute("UPDATE begaran_handling SET ai_granskad_at = NULL, ai_passar = NULL, ai_kommentar = NULL "
                         "WHERE begaran_id = ?", (begaran_id,))
        if arende_typ != b["arende_typ"]:
            conn.execute("UPDATE arende SET typ = ?, rubrik = ? WHERE id = ?",
                         (arende_typ, "Begäran enligt GDPR" if typ == "GDPR" else "Begäran om allmän handling",
                          b["arende_id"]))
        logg(conn, aktor[0], "UPDATE", "begaran", begaran_id, aktor_id=aktor[1], orsak="Registreringen ändrad",
             fore=json.dumps(fore, ensure_ascii=False), efter=json.dumps(efter, ensure_ascii=False))
    return ny_text


def begaran_ai_soka_igen(conn, begaran_id, aktor=("ANVANDARE", None)):
    """Låt AI-stödet ta begäran igen: resultatet rensas så att agenten plockar den vid nästa varv
    (användaren 2026-10-20: AI-stödet avbröt under sökningen, sidan sade bara att den inte gett några förslag
    och erbjöd ingen möjlighet att köra om). Handlingar som redan lagts till granskas mot samma text igen."""
    b = conn.execute("SELECT status, ai_forslag_at, ai_fel FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        raise LookupError(f"Begäran {begaran_id} finns inte.")
    if b["status"] != "NY":
        raise ValueError("Begäran är avslutad. AI-stödet söker inte igen i ett avslutat ärende.")
    fore = {"ai_forslag_at": b["ai_forslag_at"], "ai_fel": b["ai_fel"]}
    with conn:
        conn.execute("UPDATE begaran SET ai_forslag_at = NULL, ai_sokord = NULL, ai_fel = NULL, "
                     "ai_sokplatser = NULL WHERE id = ?", (begaran_id,))
        conn.execute("UPDATE begaran_handling SET ai_granskad_at = NULL, ai_passar = NULL, ai_kommentar = NULL "
                     "WHERE begaran_id = ?", (begaran_id,))
        logg(conn, aktor[0], "UPDATE", "begaran", begaran_id, aktor_id=aktor[1],
             orsak="AI-stödet fick begäran igen", fore=json.dumps(fore, ensure_ascii=False),
             efter=json.dumps({"ai_soker_igen": True}, ensure_ascii=False))


def begaran_tillbaka_samla(conn, begaran_id, aktor=("SYSTEM", None), skal=None, user=None):
    """Från Pröva tillbaka till Samla handlingar: sökintyget och vem som ska pröva tas bort, så att listan kan
    ändras och intygas igen. Bara innan beslutet.
    skal: vad som inte stämmer (användaren 2026-10-09). Det sparas på begäran och visas tydligt tills listan intygas
    igen. Den som intygade listan får begäran tillbaka i sin lista, med en notis och skälet som kommentar."""
    b = conn.execute("SELECT status, sokning_intygad_at, sokning_intygad_av, sokning_platser, tilldelad_id "
                     "FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        raise LookupError("Begäran finns inte.")
    if b["status"] != "NY":
        raise BegaranLast("Beslutet är fattat. Det går inte att gå tillbaka.")
    skal = (skal or "").strip()[:2000] or None
    with conn:
        conn.execute("UPDATE begaran SET sokning_intygad_at = NULL, sokning_intygad_av = NULL, sokning_platser = NULL, "
                     "tilldelad_id = NULL, tillbaka_at = ?, tillbaka_av = ?, tillbaka_skal = ? WHERE id = ?",
                     (stockholm_now().isoformat(), int(aktor[1]) if str(aktor[1] or "").isdecimal() else None, skal,
                      begaran_id))
        logg(conn, aktor[0], "UPDATE", "begaran", begaran_id, aktor_id=aktor[1], orsak="Tillbaka till Samla handlingar",
             fore=json.dumps(dict(b), ensure_ascii=False),
             efter=json.dumps({"sokning_intygad_at": None, "tilldelad_id": None, "skal": skal}, ensure_ascii=False))
    # Den som samlade listan får tillbaka den (om det är någon annan), och skälet står bland kommentarerna.
    if user is not None:
        ater = b["sokning_intygad_av"] if b["sokning_intygad_av"] and b["sokning_intygad_av"] != user["id"] else None
        if skal or ater:
            text = "Skickade tillbaka till Samla handlingar" + (f": {skal}" if skal else ".")
            begaran_kommentera(conn, begaran_id, user, text=text, tilldela=ater)
            conn.commit()


def begaran_skapa(conn, kalla_handling_id=None, text="", kanal="MEJL",
                   typ="TF", aktor=("SYSTEM", None), now=None,
                   sokande=None, kontakt=None, onskad_form=None,
                   handling_ids=None, myndighet=0, extern_ref=None, lagstod=None):
    """Skapa begäran med tidsmål och ärende."""
    if kalla_handling_id:
        finns = conn.execute("SELECT id, arende_id FROM begaran WHERE kalla_handling_id = ? ORDER BY id LIMIT 1",
                             (kalla_handling_id,)).fetchone()
        if finns:
            # Samma handling blir aldrig två begäranden (fel hittat 2026-09-30: AI-stödet skapade en begäran till av
            # ett brev som registratorn redan hade registrerat). AI-stödet får den som finns; en människa får ett fel.
            if aktor[0] == "AI":
                return finns[0], finns[1]
            raise BegaranFinns(f"Handlingen är redan registrerad som begäran {finns[0]}.", finns[0])
    if onskad_form and onskad_form not in ONSKAD_FORMER:
        # Samma kontroll som när uppgifterna ändras (förut sparades vilken text som helst här)
        raise ValueError("Välj hur personen vill få handlingarna i listan.")
    if now is None:
        now = stockholm_now()

    with conn:
        # Skapa ärende
        if typ == "GDPR":
            rubrik = "Begäran enligt GDPR"
            arende_typ = "BEGARAN_GDPR"
        else:
            rubrik = "Begäran om allmän handling"
            arende_typ = "BEGARAN_TF"

        # AI-stödet skapar begäran från en handling: ta kanal och mottagningstid från handlingen.
        # Tiden för att svara räknas från när begäran kom in, inte från när den registrerades.
        if kalla_handling_id:
            kalla = conn.execute("SELECT kanal, inkom_at FROM handling WHERE id = ?", (kalla_handling_id,)).fetchone()
            if kalla and kanal == "AUTO" and kalla["kanal"]:
                kanal = kalla["kanal"]
            if kalla and kalla["inkom_at"]:
                try:
                    inkom = datetime.fromisoformat(kalla["inkom_at"])
                    if inkom.tzinfo is None:
                        # Ett datum från Skapa (brevet kom in den dagen) sparas utan tidszon: svensk tid
                        # (förut räknades tiden då från registreringen i stället).
                        inkom = inkom.replace(tzinfo=now.tzinfo)
                    if now - timedelta(days=60) < inkom < now:
                        now = inkom.astimezone(now.tzinfo)
                except (ValueError, TypeError):
                    pass

        aid = arende_skapa(conn, rubrik, arende_typ, aktor=aktor)
        # arende_skapa does its own commit via `with conn:`, so we're fine

        # Bestäm tidsmål
        if typ == "GDPR":
            tidsmal = gdpr_tidsmal(now)
        else:
            # Skolans mål i arbetsdagar (Inställningar). Längre mål räknas om när begäran behöver sekretessprövning.
            tidsmal = tidsmal_for(conn, now, False)

        # Kom begäran med e-post: svara till samma adress, som kopia per e-post. Går att ändra.
        if kanal == "MEJL" and kalla_handling_id and not kontakt:
            fran = conn.execute("SELECT avsandare FROM handling WHERE id = ?", (kalla_handling_id,)).fetchone()
            kontakt = _epost_adress(fran[0] if fran else None)
            if kontakt and not sokande:
                sokande = _namn_i_avsandare(fran[0]) or None
            if kontakt and not onskad_form:
                onskad_form = "EPOST"
        mynd_v = 1 if myndighet else 0
        ref_v = (str(extern_ref).strip()[:100] or None) if extern_ref else None
        lag_v = (str(lagstod).strip()[:200] or None) if lagstod else None
        conn.execute("""
            INSERT INTO begaran (arende_id, mottagen_at, kanal, begaran_text,
                kalla_handling_id, sokande, sokande_kontakt, onskad_form, tidsmal_at,
                myndighet, extern_ref, lagstod)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (aid, now.isoformat(), kanal, text, kalla_handling_id,
              sokande or None, kontakt or None, onskad_form or None,
              tidsmal.isoformat(), mynd_v, ref_v, lag_v))

        begaran_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

        # AI-stödet skapade begäran: finns det bara en registrator blir hen ansvarig direkt.
        if aktor[0] == "AI":
            from .auth import roller_villkor
            villkor, params = roller_villkor("u", ("ADMIN",))
            reg = conn.execute(f"SELECT u.id FROM anvandare u WHERE u.aktiv = 1 AND {villkor}", params).fetchall()
            if len(reg) == 1:
                conn.execute("UPDATE begaran SET tilldelad_id = ? WHERE id = ?", (reg[0][0], begaran_id))

        # Koppla kalla handling
        if kalla_handling_id:
            handling_koppla(conn, kalla_handling_id, aid, aktor=aktor)

        # Lägg till markerade handlingar
        if handling_ids:
            begaran_lagg_till(conn, begaran_id, handling_ids, aktor=aktor)
        begaran_tidsmal_uppdatera(conn, begaran_id, aktor)

        logg(conn, aktor[0], "CREATE", "begaran", begaran_id,
             efter=json.dumps({"typ": typ, "kanal": kanal, "arende_id": aid}),
             aktor_id=aktor[1])
        if kalla_handling_id:
            # Ett förslag från AI-stödet om att handlingen är en begäran är nu besvarat (B5).
            conn.execute("UPDATE handling SET ai_begaran = NULL WHERE id = ?", (kalla_handling_id,))
    return begaran_id, aid


def begaran_fran_ai(conn, handling_id, text, typ, aktor=("AI", "AI"), kanal="AUTO"):
    """AI-stödet tror att en handling är en begäran (efter den andra kontrollen, agent.bekrafta_begaran).
    Godkänna automatiskt på: begäran skapas direkt. Av (standard): förslaget sparas på handlingen och väntar på
    registratorn, som allt annat som AI-stödet föreslår (docs/plan/2026-12-11_ai_begaran_vantar_pa_registratorn.md, B1, B4)."""
    if typ not in ("TF", "GDPR"):
        raise ValueError("Ogiltig typ.")
    finns = conn.execute("SELECT id, arende_id FROM begaran WHERE kalla_handling_id = ? ORDER BY id LIMIT 1",
                         (handling_id,)).fetchone()
    if finns or auto_godkann_pa(conn):
        bid, aid = finns or begaran_skapa(conn, handling_id, text, kanal, typ, aktor=aktor)
        return {"id": bid, "arende_id": aid}
    with conn:
        if conn.execute("UPDATE handling SET ai_begaran = ? WHERE id = ? AND ai_begaran IS NULL AND granskad_av IS NULL "
                        "AND gallrad_at IS NULL AND makulerad_at IS NULL", (typ, handling_id)).rowcount:
            logg(conn, aktor[0], "UPDATE", "handling", handling_id, efter=json.dumps({"ai_begaran": typ}),
                 orsak="AI-stödet tror att handlingen är en begäran. Registratorn bestämmer.", aktor_id=aktor[1])
            notifiera(conn, "ADMIN", handling_id, "begaran_forslag", aktor=aktor)
    return {"forslag": typ}


def begaran_forslag_svara(conn, handling_id, ja, aktor):
    """Registratorn svarar på AI-stödets förslag om begäran (B3). Ja: begäran skapas som när AI-stödet skapade den, med
    handlingens kanal och mottagningstid. Returnerar (begaran_id, arende_id), eller None för nej.
    LookupError: det finns inget förslag (redan besvarat)."""
    h = conn.execute("SELECT ai_begaran, beskrivning FROM handling WHERE id = ? AND gallrad_at IS NULL",
                     (handling_id,)).fetchone()
    if not h or not h["ai_begaran"]:
        raise LookupError("Det finns inget förslag om begäran för handlingen.")
    with conn:
        conn.execute("UPDATE handling SET ai_begaran = NULL WHERE id = ?", (handling_id,))
        logg(conn, aktor[0], "UPDATE", "handling", handling_id, fore=json.dumps({"ai_begaran": h["ai_begaran"]}),
             efter=json.dumps({"ai_begaran": None, "svar": "ja" if ja else "nej"}),
             orsak="Svar på AI-stödets förslag om begäran", aktor_id=aktor[1])
    if not ja:
        return None
    return begaran_skapa(conn, handling_id, h["beskrivning"] or "", "AUTO", h["ai_begaran"], aktor=aktor)


def gallringsjournal_sokvag(conn=None):
    """Sökväg till gallringsjournalen. Från inställningarna om satt, annars bredvid databasen."""
    from . import backup
    p = None
    if conn is not None:
        p = backup.journal_sokvag(conn)
    else:
        db = os.environ.get("DIARIUM_DB", "data/diarium.db")
        if os.path.exists(db):
            try:
                import sqlite3
                c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                c.row_factory = sqlite3.Row
                p = backup.journal_sokvag(c)
                c.close()
            except Exception:
                p = None
    if p:
        return p
    db = os.environ.get("DIARIUM_DB", "data/diarium.db")
    return os.path.join(os.path.dirname(os.path.abspath(db)), "gallringsjournal.jsonl")


def _verkstall_gallring(conn, handling_ids, orsak, aktor, store=None):
    """Verkställ gallring: radera personuppgifter i databasen och filer i storen."""
    # Hämta filer och sha256 för store cleanup
    filer_at_delete = []
    for hid in handling_ids:
        filer = conn.execute(
            "SELECT id, sha256 FROM fil WHERE handling_id = ?", (hid,)
        ).fetchall()
        for f in filer:
            filer_at_delete.append(f["sha256"])

    with conn:
        # Markera som gallrad och radera personuppgifter
        for hid in handling_ids:
            conn.execute("""
                UPDATE handling SET
                    gallrad_at = ?,
                    avsandare = NULL,
                    mottagare = NULL,
                    fts = NULL
                WHERE id = ?
            """, (stockholm_now().isoformat(), hid))

            # NULL:a personuppgifter i filer
            conn.execute("""
                UPDATE fil SET
                    extraherad_text = NULL,
                    ursprungsnamn = NULL
                WHERE handling_id = ?
            """, (hid,))

            # Radera FTS-rad
            fts_radera(conn, hid)

        logg(conn, aktor[0], "DELETE", "handling", str(handling_ids),
             orsak=orsak, aktor_id=aktor[1])

    # Radera objekt från store EFTER commit
    # Men bara om sha256 inte refereras av annan icke-gallrad handling
    if store is not None:
        for sha in filer_at_delete:
            # Kontrollera om sha fortfarande refereras
            still_referenced = conn.execute("""
                SELECT COUNT(*) FROM fil f
                JOIN handling h ON f.handling_id = h.id
                WHERE f.sha256 = ? AND h.gallrad_at IS NULL
            """, (sha,)).fetchone()[0]
            if still_referenced == 0:
                p = store.path(sha)
                try:
                    os.chmod(p, 0o644)
                    os.unlink(p)
                except (OSError, FileNotFoundError):
                    pass


def _yngre_an_sju_ar(conn, hid):
    """Har det gått mindre än sju år sedan handlingen kom in eller upprättades? Då gallras den aldrig, oavsett planen
    (29 kap. 16 f § skollagen; beslut_gallring) — UTOM när en fastställd IHP anger kortare tid med dokumenterat stöd
    i kommunens gallringsbeslut för motsvarande verksamhet (K7, 2026-12-14)."""
    from . import ihp
    r = conn.execute(
        "SELECT COALESCE(inkom_at, upprattad_at) AS dt, process_kod, handlingstyp FROM handling WHERE id = ?",
        (hid,),
    ).fetchone()
    if not r or not r["dt"]:
        return False
    if ihp.har_kommun_stod(conn, r["process_kod"], r["handlingstyp"]):
        return False
    dt = datetime.fromisoformat(r["dt"])
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
    return stockholm_now() - dt < timedelta(days=365 * 7)


def gallra(conn, handling_ids, beslut_id, store=None, aktor=("SYSTEM", None)):
    """Gallra handlingar. Kräver beslut_id. Refuserar om bevaras_till ej passerat."""
    if not beslut_id:
        raise ValueError("beslut_id krävs för gallring")

    row = conn.execute(
        "SELECT id FROM beslut WHERE id = ?", (beslut_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"beslut {beslut_id} finns inte")

    lage = effektivt_lage(conn)
    for hid in handling_ids:
        row = conn.execute(
            "SELECT h.id, h.bevaras_till, h.gallrad_at, h.process_kod, p.gallringsbeslut_ref "
            "FROM handling h LEFT JOIN process p ON h.process_kod = p.kod "
            "WHERE h.id = ?", (hid,)
        ).fetchone()
        if row is None:
            raise ValueError(f"handling {hid} finns inte")
        hid, bevaras_till, gallrad_at = row["id"], row["bevaras_till"], row["gallrad_at"]

        if gallrad_at:
            raise ValueError(f"handling {hid} är redan gallrad")

        # FULL-läge: kräver gallringsbeslut_ref från arkivmyndigheten
        if lage == "FULL" and not row["gallringsbeslut_ref"]:
            raise ValueError(
                f"handling {hid}: saknar gallringsbeslut_ref från arkivmyndigheten (FULL-läge)")

        # Refusera om bevaras_till är NULL (bevaras för evigt) eller ej passerat
        if bevaras_till is None:
            raise ValueError(f"handling {hid} bevaras för evigt (bevaras_till NULL)")
        dt = datetime.fromisoformat(bevaras_till)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
        if stockholm_now() < dt:
            raise ValueError(
                f"handling {hid} kan inte gallras före bevaras_till {bevaras_till}"
            )
        if _yngre_an_sju_ar(conn, hid):
            raise ValueError(f"handling {hid} kan inte gallras före 7 år")
        if conn.execute("SELECT begransad_at FROM handling WHERE id = ?", (hid,)).fetchone()[0]:
            raise ValueError(f"handling {hid} har begränsad behandling (artikel 18) och gallras inte")
        hinder = gallringshinder(conn, hid)
        if hinder:
            raise ValueError(f"handling {hid} kan inte gallras: {hinder}")

    # Ärendena som handlingarna låg i: deras tid räknas om när handlingarna är borta.
    berorda = {r[0] for r in conn.execute(
        "SELECT DISTINCT arende_id FROM handling WHERE arende_id IS NOT NULL AND id IN (%s)"
        % ",".join("?" * len(handling_ids)), list(handling_ids)).fetchall()}

    # Verkställ gallringen
    _verkstall_gallring(conn, handling_ids, f"beslut {beslut_id}", aktor, store)
    with conn:
        for aid in berorda:
            arende_bevaras_till_uppdatera(conn, aid)
        # Formulären, namnen och de andra texterna bredvid handlingarna (P1.2 och GA1).
        from .gallring import gallra_arbetstext
        gallra_arbetstext(conn, list(handling_ids), f"beslut {beslut_id}", aktor)

    # Skriv post till gallringsjournalen utanför databasen
    journal = gallringsjournal_sokvag()
    b = conn.execute(
        "SELECT id, typ, beslutsfattare, beslutat_at, arende_id FROM beslut WHERE id = ?",
        (beslut_id,)
    ).fetchone()
    post = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "handling_ids": list(handling_ids),
        "beslut_id": beslut_id,
        "beslut": dict(b) if b else {},
        "aktor": list(aktor)
    }
    _skriv_journal(conn, journal, post)


def diarium_id(conn):
    """Fingeravtrycket av loggens första rad: samma i diariets kopior och exporter, ett annat i ett annat diarium."""
    r = conn.execute("SELECT hash FROM audit_logg ORDER BY id LIMIT 1").fetchone()
    return r[0] if r else None


def journal_lage(conn):
    """Skriv i gallringsjournalen vilka konton som gäller och vilka som har skyddade personuppgifter, bara med id. En
    äldre säkerhetskopia öppnade annars avstängda konton igen och tog bort markeringar (beslut av användaren 2026-12-23,
    SK1). Anropas efter commit, varje gång ett konto, en roll, en beslutsrätt eller en markering ändras."""
    from .auth import anvandarens_roller
    _skriv_journal(conn, gallringsjournal_sokvag(), {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "lage": {"konton": [{"id": r["id"], "aktiv": r["aktiv"], "roll": r["roll"], "far_besluta": r["far_besluta"],
                             "roller": anvandarens_roller(conn, r["id"], r["roll"])}
                            for r in conn.execute("SELECT id, aktiv, roll, far_besluta FROM anvandare ORDER BY id").fetchall()],
                 "skydd": [r[0] for r in conn.execute("SELECT id FROM person WHERE skydd = 1 ORDER BY id")]}})


def journal_personer(conn, borta, beslut_id):
    """Skriv i gallringsjournalen vilka personer i skolregistret som är gallrade, bara med id (GR5). borta: {"allt": [id],
    "kontakt": [id]}. Anropas efter commit."""
    _skriv_journal(conn, gallringsjournal_sokvag(), {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "personer": borta, "beslut_id": beslut_id})


def _skriv_journal(conn, journal, post):
    """En rad i gallringsjournalen utanför databasen (görs om efter en återläsning av en säkerhetskopia). Raden säger
    vilket diarium den gäller: id:n i en export från en annan server är andra handlingar och konton."""
    post = {**post, "diarium": diarium_id(conn)}
    try:
        os.makedirs(os.path.dirname(journal), exist_ok=True)
        fd = os.open(journal, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, (json.dumps(post, ensure_ascii=False) + "\n").encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        os.chmod(journal, 0o600)
    except OSError as e:
        print(f"varning: kunde inte skriva gallringsjournal: {e}", file=sys.stderr)
        try:
            with conn:
                logg(conn, "SYSTEM", "FEL", "gallringsjournal", None, orsak=str(e))
        except Exception:
            pass


def berakna_bevaras_till(conn, process_kod, datum, typ=None):
    """Bevara-till-datum enligt processen, typen av handling och läget.

    Tiden: typens tid i informationshanteringsplanen, eller utan typ den längsta tiden i processen (ihp.tid).
    MINDRE-läge: datum + max(7, tiden) år. FULL-läge: NULL (bevaras) om processen saknar gallringsbeslut,
    annars datum + tiden. NULL betyder att handlingen bevaras för alltid.
    """
    from . import ihp
    p = conn.execute("SELECT bevarandetid_ar, gallringsbeslut_ref FROM process WHERE kod = ?",
                     (process_kod,)).fetchone()
    if p is None:
        return None
    ar = ihp.tid(conn, process_kod, typ, p["bevarandetid_ar"])
    if ar is None:
        # Tom bevarandetid eller "Bevaras": handlingarna bevaras för alltid (IHP-sidan, data-model.md).
        return None
    if effektivt_lage(conn) == "MINDRE":
        if not ihp.har_kommun_stod(conn, process_kod, typ):
            ar = max(7, ar)
    elif not p["gallringsbeslut_ref"]:
        return None
    try:
        return plus_ar(datetime.fromisoformat(datum), ar).strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        return None


def _ihp_typer(conn, kod):
    from . import ihp
    return ihp.typer(conn, kod) if kod else []


def plus_ar(dt, ar):
    """dt plus ett antal år. 29 februari blir 28 februari när målåret inte är skottår."""
    import calendar
    year = dt.year + ar
    return dt.replace(year=year, day=min(dt.day, calendar.monthrange(year, dt.month)[1]))


ANDRA_FALT = ("beskrivning", "datum", "riktning", "avsandare", "mottagare", "upprattad_av", "allman_status",
              "process_kod", "handlingstyp", "sekretess_lagrum", "sekretess_falt", "kanal", "taggar")
KANALER = ("INTAKE", "MEJL", "BREV", "SKANNER", "UPPLADDNING", "UPLOAD", "TELEFON", "BESOK", "EGEN", "DIGITAL", "USB",
           "WEBB", "PERSONALPORTAL", "INLAMNING", "GOOGLE_DRIVE", "GOOGLE_CHAT", "INFOMENTOR", "NEXTCLOUD")


def handling_andra(conn, handling_id, nya, aktor=("ANVANDARE", None), godkann_av=None, via=None, spara=True,
                   rensa_dold_beskrivning=False, sekretess_kontroll_id=None):
    """En människa ändrar uppgifter i en handling direkt.

    nya: dict med de fält i ANDRA_FALT som formuläret skickar. datum är lokal tid
    (YYYY-MM-DDTHH:MM) eller ISO. sekretess_lagrum, sekretess_falt och taggar är listor
    (taggar = tagg-id). Alla fält valideras tillsammans. Bara ändrade fält loggas, med gammalt
    och nytt värde. Ingen orsak krävs. godkann_av: granska samtidigt (Spara och godkänn).
    Returnerar en dict med ändrade fält {falt: (fore, efter)}. spara=False: bara kontrollen, inget sparas
    (chatten visar ändringen och frågar Ja eller Nej först). En beskrivning som döljs sedan tidigare ("beskrivning" i
    sekretess_falt) förblir dold, och beskrivningen kan inte döljas på nytt. Bara formuläret anger
    rensa_dold_beskrivning=True: då tas den gamla markeringen bort, men bara när beskrivningen verkligen har skrivits om
    (annan text än den sparade): formuläret skickar alltid med beskrivningen, och en oförändrad text förblir dold.
    """
    row = conn.execute("SELECT * FROM handling WHERE id = ? AND gallrad_at IS NULL", (handling_id,)).fetchone()
    if row is None:
        raise ValueError("Handlingen finns inte.")
    h = dict(row)
    las = lambda s: json.loads(s) if s else []
    fore = {
        "beskrivning": h["beskrivning"] or "", "riktning": h["riktning"], "avsandare": h["avsandare"] or "",
        "mottagare": h["mottagare"] or "", "upprattad_av": h["upprattad_av"] or "",
        "allman_status": h["allman_status"], "process_kod": h["process_kod"],
        "sekretess_lagrum": las(h["sekretess_lagrum"]), "sekretess_falt": las(h["sekretess_falt"]),
        "kanal": h["kanal"], "datum": h["inkom_at"] or h["upprattad_at"], "handlingstyp": h.get("handlingstyp") or "",
        "taggar": sorted(r[0] for r in conn.execute(
            "SELECT tagg_id FROM handling_tagg WHERE handling_id = ?", (handling_id,))),
    }
    efter = dict(fore)
    for k, v in nya.items():
        if k not in ANDRA_FALT:
            raise ValueError(f"Fältet {k} går inte att ändra.")
        efter[k] = v.strip() if isinstance(v, str) else v

    fel = []
    if efter["riktning"] not in ALLOWED_RIKTNING:
        fel.append("Välj riktning.")
    efter["upprattad_av"] = " ".join(str(efter["upprattad_av"] or "").split())
    if len(efter["upprattad_av"]) > 120:
        fel.append("Upprättad av får vara högst 120 tecken.")
    if efter["allman_status"] not in ALLOWED_ALLMAN_STATUS:
        fel.append("Välj om handlingen är allmän.")
    if efter["kanal"] not in KANALER:
        fel.append("Välj hur handlingen kom in.")
    if efter["process_kod"] and conn.execute(
            "SELECT 1 FROM process WHERE kod = ?", (efter["process_kod"],)).fetchone() is None:
        fel.append("Välj en process i listan.")
    efter["process_kod"] = efter["process_kod"] or None
    efter["handlingstyp"] = efter["handlingstyp"] or ""
    if efter["handlingstyp"] and not any(t.get("namn") == efter["handlingstyp"] for t in _ihp_typer(conn, efter["process_kod"])):
        fel.append("Välj en typ av handling som hör till processen, eller ingen typ.")
    efter["sekretess_lagrum"] = sorted(set(efter["sekretess_lagrum"]))
    efter["sekretess_falt"] = sorted(set(efter["sekretess_falt"]))
    dold_fore = "beskrivning" in fore["sekretess_falt"]
    if "beskrivning" in efter["sekretess_falt"] and not dold_fore:
        fel.append(DOLD_BESKRIVNING_TEXT)
    efter["sekretess_falt"] = [f for f in efter["sekretess_falt"] if f != "beskrivning"]
    omskriven = efter["beskrivning"] != (fore["beskrivning"] or "").strip()
    dold_kvar = ["beskrivning"] if dold_fore and not (rensa_dold_beskrivning and omskriven) else []
    if any(l not in LAGRUM for l in efter["sekretess_lagrum"]):
        fel.append("Okänt lagrum.")
    if any(f not in ALLOWED_SEKRETESS_FALT for f in efter["sekretess_falt"]):
        fel.append("Okänt fält att dölja.")
    ny_dolda = list(efter["sekretess_falt"])
    efter["sekretess_falt"] = sorted(ny_dolda + dold_kvar)
    try:
        efter["taggar"] = sorted({int(t) for t in efter["taggar"]})
    except (TypeError, ValueError):
        fel.append("Ogiltig tagg.")
        efter["taggar"] = fore["taggar"]
    nya_taggar = set(efter["taggar"]) - set(fore["taggar"])
    if nya_taggar and conn.execute(
            f"SELECT COUNT(*) FROM tagg WHERE godkand = 1 AND aktiv = 1 AND id IN ({','.join('?' * len(nya_taggar))})",
            tuple(nya_taggar)).fetchone()[0] != len(nya_taggar):
        fel.append("Välj bara godkända taggar.")
    if efter["datum"] != fore["datum"]:
        try:
            dt = datetime.fromisoformat(efter["datum"])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
            try:
                gammal = datetime.fromisoformat(fore["datum"]).astimezone(dt.tzinfo)
            except (TypeError, ValueError):
                gammal = None
            if gammal and gammal.replace(second=0, microsecond=0) == dt.replace(second=0, microsecond=0):
                # Formuläret visar hela minuter. Samma minut är ingen ändring (slutgranskningen 2026-10-17).
                efter["datum"] = fore["datum"]
            else:
                # Som när handlingen registreras (slutgranskningen M7, uppföljningen 2026-12-07). Kontrollen gäller
                # bara ett nytt datum, så handlingar som redan har ett datum 2027 kan fortfarande ändras.
                if dt > stockholm_now():
                    fel.append("Datumet kan inte vara i framtiden.")
                efter["datum"] = dt.isoformat()
        except (TypeError, ValueError):
            fel.append("Skriv datum och tid, till exempel 2027-02-11 08:20.")
    try:
        # R1 gäller datumet som sparas, också när datumet inte ändras (slutgranskningen 2026-10-17).
        # Undantag i övningsläge samt för fastställda styrdokument/delegation/IHP som redan registrerats 2026.
        from .ovningslage import _gallande_styrdokument_handling, ovningslage_pa
        if not ovningslage_pa(conn) and not _gallande_styrdokument_handling(conn, handling_id):
            if fore_2027(datetime.fromisoformat(efter["datum"])):
                efter["allman_status"] = "FORE_2027"
            elif efter["allman_status"] == "FORE_2027" and (efter["allman_status"], efter["datum"]) != (fore["allman_status"], fore["datum"]):
                fel.append("Handlingen är daterad 2027 eller senare och kan inte vara från före 2027.")
    except (TypeError, ValueError):
        pass
    if not efter["beskrivning"]:
        fel.append("Skriv en beskrivning.")
    else:
        class _H:
            pass
        fh = _H()
        fh.avsandare, fh.mottagare, fh.beskrivning = efter["avsandare"], efter["mottagare"], efter["beskrivning"]
        fh.sekretess_falt = json.dumps(efter["sekretess_falt"])
        text = {"beskrivning > 80 tecken": "Beskrivningen får vara högst 80 tecken.",
                "beskrivning innehåller personnummer": "Beskrivningen får inte innehålla personnummer.",
                "beskrivning innehåller e-postadress": "Beskrivningen får inte innehålla e-postadresser."}
        for f in validate_beskrivning(efter["beskrivning"], fh):
            dolt = {"avsandare": "avsändaren", "mottagare": "mottagaren"}.get(f.rsplit(" ", 1)[-1])
            fel.append(text.get(f) or f"Beskrivningen innehåller ett ord från {dolt or 'ett dolt fält'}, som ska döljas i diariet. "
                       "Skriv beskrivningen utan den uppgiften.")
    if ny_dolda and not efter["sekretess_lagrum"]:
        fel.append("Ange lagrum när du döljer uppgifter i diariet.")
    if fel:
        raise ValueError(" ".join(fel))
    # En människa som ändrar sekretessen skriver varför, och AI-stödet kontrollerar först (användaren 2026-10-08).
    # Kontrollen gäller exakt de nya värdena, samma person och handling, en gång och högst en timme.
    kontroll = None
    # "beskrivning" tas bort av systemet när registratorn sparar en ny beskrivning (rensa_dold_beskrivning): ingen kontroll.
    utan_beskr = lambda falt: sorted(set(falt) - {"beskrivning"})  # noqa: E731
    if spara and aktor[0] == "ANVANDARE" and (sorted(fore["sekretess_lagrum"]) != sorted(efter["sekretess_lagrum"])
                                              or utan_beskr(fore["sekretess_falt"]) != utan_beskr(efter["sekretess_falt"])):
        kontroll = conn.execute("SELECT * FROM sekretess_kontroll WHERE id = ?",
                                (sekretess_kontroll_id,)).fetchone() if sekretess_kontroll_id else None
        if kontroll is None:
            # Knapparna i den ordning de syns (G34, rita-U2): Spara ändringen finns först i AI-stödets svar.
            raise ValueError("Skriv varför du ändrar sekretessen och klicka Låt AI-stödet kontrollera. "
                             "Spara sedan med knappen Spara ändringen i AI-stödets svar.")
        k_efter = json.loads(kontroll["efter"])
        if (kontroll["handling_id"] != handling_id or str(kontroll["anvandare_id"]) != str(aktor[1])
                or sorted(k_efter["sekretess_lagrum"]) != sorted(efter["sekretess_lagrum"])
                or utan_beskr(k_efter["sekretess_falt"]) != utan_beskr(efter["sekretess_falt"])):
            raise ValueError("AI-stödet kontrollerade en annan ändring. Låt det kontrollera igen.")
        if kontroll["anvand_at"]:
            raise ValueError("Kontrollen är redan använd. Låt AI-stödet kontrollera igen.")
        if (stockholm_now() - datetime.fromisoformat(kontroll["skapad_at"])).total_seconds() > 3600:
            raise ValueError("Kontrollen är äldre än en timme. Låt AI-stödet kontrollera igen.")

    andrat = {k: (fore[k], efter[k]) for k in ANDRA_FALT if efter[k] != fore[k]}
    if not spara:
        return andrat
    with conn:
        if andrat:
            # Diariets datum är inkom_at om det finns (intaget sätter det), annars upprattad_at.
            if h["inkom_at"] or (not h["upprattad_at"] and efter["riktning"] != "UPPRATTAD"):
                inkom, uppr = efter["datum"], h["upprattad_at"]
            else:
                inkom, uppr = None, efter["datum"]
            conn.execute("""
                UPDATE handling SET beskrivning = ?, riktning = ?, avsandare = ?, mottagare = ?, upprattad_av = ?,
                    allman_status = ?, process_kod = ?, handlingstyp = ?, sekretess_lagrum = ?, sekretess_falt = ?,
                    kanal = ?, inkom_at = ?, upprattad_at = ?, bevaras_till = ?,
                    datum_osaker = CASE WHEN ? THEN 0 ELSE datum_osaker END
                WHERE id = ?
            """, (efter["beskrivning"], efter["riktning"], efter["avsandare"] or None, efter["mottagare"] or None,
                  efter["upprattad_av"] or None,
                  efter["allman_status"], efter["process_kod"], efter["handlingstyp"] or None,
                  json.dumps(efter["sekretess_lagrum"]) if efter["sekretess_lagrum"] else None,
                  json.dumps(efter["sekretess_falt"]) if efter["sekretess_falt"] else None,
                  efter["kanal"], inkom, uppr,
                  berakna_bevaras_till(conn, efter["process_kod"], efter["datum"], efter["handlingstyp"]) if efter["process_kod"] else h["bevaras_till"],
                  "datum" in andrat, handling_id))
            if "taggar" in andrat:
                conn.execute("DELETE FROM handling_tagg WHERE handling_id = ?", (handling_id,))
                conn.executemany("INSERT INTO handling_tagg (handling_id, tagg_id) VALUES (?, ?)",
                                 [(handling_id, t) for t in efter["taggar"]])
            if "beskrivning" in andrat:
                fts_uppdatera(conn, handling_id, efter["beskrivning"])
            if h["arende_id"]:
                arende_bevaras_till_uppdatera(conn, h["arende_id"])  # ärendet följer sin längsta handling
            kanal = ("andring efter granskning" if h["granskad_av"] and not h["auto_godkand_at"] else "granskning") + (
                f" via {via}" if via else "")
            orsak = None
            if kontroll:
                orsak = f"Anledning: {kontroll['skal']} AI-stödet {_AI_KONTROLL[kontroll['ai_instammer']]}: {kontroll['ai_kommentar'] or ''}".strip()
                conn.execute("UPDATE sekretess_kontroll SET anvand_at = ? WHERE id = ?", (stockholm_now().isoformat(), kontroll["id"]))
            logg(conn, aktor[0], "UPDATE", "handling", handling_id,
                 fore=json.dumps({k: v[0] for k, v in andrat.items()}, ensure_ascii=False),
                 efter=json.dumps({k: v[1] for k, v in andrat.items()}, ensure_ascii=False),
                 kanal=kanal, orsak=orsak,
                 aktor_id=aktor[1])
            if "sekretess_lagrum" in andrat:
                begaran_tidsmal_uppdatera_for_handling(conn, handling_id, aktor)
        # En automatiskt godkänd handling godkänns av en människa på samma sätt (då syns den i det öppna diariet).
        if godkann_av and (not h["granskad_av"] or h["auto_godkand_at"]):
            conn.execute("UPDATE handling SET granskad_av = ?, granskad_at = ?, datum_osaker = 0, auto_godkand_at = NULL WHERE id = ?",
                         (godkann_av, stockholm_now().isoformat(), handling_id))
            logg(conn, aktor[0], "UPDATE", "handling", handling_id,
                 efter=json.dumps({"granskad_av": godkann_av}, ensure_ascii=False), aktor_id=aktor[1])
    if spara and "datum" in andrat:
        _klagomal_datum(conn, h["arende_id"])  # D3: registratorn rättade datumet på en handling i ett klagomål
    return andrat


_AI_KONTROLL = {1: "instämde", 0: "hade en invändning", None: "kunde inte kontrollera"}


def sekretess_kontroll_skapa(conn, handling_id, user_id, nya_lagrum, nya_falt, skal, svar):
    """Spara AI-stödets kontroll av en människas sekretessändring. svar = {"instammer": bool|None, "kommentar": str}.
    handling_andra kräver raden för att spara ändringen. Returnerar raden som dict."""
    row = conn.execute("SELECT sekretess_lagrum, sekretess_falt FROM handling WHERE id = ?", (handling_id,)).fetchone()
    if row is None:
        raise LookupError("Handlingen finns inte.")
    fore = {"sekretess_lagrum": json.loads(row["sekretess_lagrum"] or "[]"), "sekretess_falt": json.loads(row["sekretess_falt"] or "[]")}
    efter = {"sekretess_lagrum": sorted(nya_lagrum), "sekretess_falt": sorted(nya_falt)}
    instammer = None if svar.get("instammer") is None else int(bool(svar["instammer"]))
    nu = stockholm_now().isoformat()
    with conn:
        kid = conn.execute(
            "INSERT INTO sekretess_kontroll (handling_id, anvandare_id, fore, efter, skal, ai_instammer, ai_kommentar, skapad_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (handling_id, user_id, json.dumps(fore, ensure_ascii=False), json.dumps(efter, ensure_ascii=False),
             skal, instammer, svar.get("kommentar"), nu)).lastrowid
        logg(conn, "ANVANDARE", "CREATE", "sekretess_kontroll", kid, aktor_id=user_id,
             efter=json.dumps({"handling_id": handling_id, **efter, "skal": skal, "ai_instammer": instammer,
                               "ai_kommentar": svar.get("kommentar")}, ensure_ascii=False))
    return {"id": kid, "handling_id": handling_id, "fore": fore, "efter": efter, "skal": skal,
            "ai_instammer": instammer, "ai_kommentar": svar.get("kommentar"), "skapad_at": nu}


def rattelse_foresla(conn, handling_id, falt, nytt_varde, orsak,
                    aktor=("SYSTEM", None), modell=None, manual_version=None):
    """Föreslå rättelse på en granskad rad."""
    row = conn.execute(
        "SELECT id, granskad_av FROM handling WHERE id = ?", (handling_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"handling {handling_id} finns inte")
    if row["granskad_av"] is None:
        raise ValueError("rättelse kräver granskad handling")

    with conn:
        conn.execute("""
            INSERT INTO rattelse (handling_id, falt, nytt_varde, orsak, status)
            VALUES (?, ?, ?, ?, 'FORSLAG')
        """, (handling_id, falt, nytt_varde, orsak))
        logg(conn, aktor[0], "UPDATE", "handling", handling_id,
             fore=json.dumps({}),
             efter=json.dumps({falt: nytt_varde}),
             orsak=orsak, aktor_id=aktor[1], modell=modell, manual_version=manual_version)


def rattelse_godkann(conn, handling_id, falt, nytt_varde, orsak,
                    godkannande_av, aktor=("SYSTEM", None)):
    """Godkänn en rättelse (till exempel ett AI-förslag). Orsak är frivillig."""
    if falt not in RATTELSE_FALT:
        raise ValueError(f"ogiltigt fält: {falt}")

    # Hämta gammalt värde
    old_row = conn.execute(
        "SELECT * FROM handling WHERE id = ?", (handling_id,)
    ).fetchone()
    if old_row is None:
        raise ValueError(f"handling {handling_id} finns inte")
    old_val = old_row[falt]

    if falt == "sekretess_falt":  # beskrivningen kan inte döljas på nytt, och en äldre markering försvinner inte här
        try:
            nytt = {str(x) for x in json.loads(nytt_varde or "[]")}
        except (TypeError, ValueError):
            raise ValueError("sekretess_falt måste vara en JSON-lista")
        dold = "beskrivning" in json.loads(old_val or "[]")
        if "beskrivning" in nytt and not dold:
            raise ValueError(DOLD_BESKRIVNING_TEXT)
        nytt = (nytt - {"beskrivning"}) | ({"beskrivning"} if dold else set())
        if nytt - ALLOWED_SEKRETESS_FALT - {"beskrivning"}:
            raise ValueError("ogiltigt sekretess_falt")
        nytt_varde = json.dumps(sorted(nytt)) if nytt else None
    # Förslaget kan komma från AI-stödet: bara kända värden, och all sekretess får aldrig tas bort helt via en rättelse
    # (säkerhetsgranskningen pass 03). Omklassning mellan giltiga sekretesslagrum (t.ex. OSL 23:2 st.2 -> OSL 25:1)
    # får godkännas direkt (användaren 2026-12-15).
    if falt == "sekretess_lagrum":
        try:
            nytt = [str(x) for x in json.loads(nytt_varde or "[]")]
        except (TypeError, ValueError):
            raise ValueError("sekretess_lagrum måste vara en JSON-lista")
        if any(lr not in LAGRUM for lr in nytt):
            raise ValueError("Okänt lagrum.")
        if set(json.loads(old_val or "[]")) and not nytt:
            raise ValueError("En rättelse kan inte ta bort all sekretess. Ändra under Ändra uppgifter på handlingens sida.")
        nytt_varde = json.dumps(sorted(set(nytt)), ensure_ascii=False) if nytt else None
    if falt == "allman_status" and nytt_varde not in ALLOWED_ALLMAN_STATUS:
        raise ValueError("Okänd status för allmän handling.")

    # Om beskrivning, validera
    if falt == "beskrivning":
        class FakeHandling:
            pass
        fh = FakeHandling()
        fh.avsandare = old_row["avsandare"]
        fh.mottagare = old_row["mottagare"]
        fh.beskrivning = nytt_varde
        fh.sekretess_falt = old_row["sekretess_falt"]
        fel = validate_beskrivning(nytt_varde, fh)
        if fel:
            raise ValueError("beskrivning ogiltig: " + "; ".join(fel))

    with conn:
        conn.execute(
            f"UPDATE handling SET `{falt}` = ? WHERE id = ?",
            (nytt_varde, handling_id)
        )
        logg(conn, aktor[0], "UPDATE", "handling", handling_id,
             fore=json.dumps({falt: old_val}, ensure_ascii=False),
             efter=json.dumps({falt: nytt_varde}, ensure_ascii=False),
             orsak=orsak or None, kanal="rattelse godkand", aktor_id=aktor[1])

        # Uppdatera FTS om beskrivning ändrades
        if falt == "beskrivning":
            fts_uppdatera(conn, handling_id, nytt_varde)
        if falt == "sekretess_lagrum":
            begaran_tidsmal_uppdatera_for_handling(conn, handling_id, aktor)


def inkorg_lista(conn):
    """Listar obearbetade intag: ogranskade handlingar utan process_kod eller med ai_vantar = 1 (K5, 2026-12-06)."""
    rows = conn.execute("""
        SELECT h.id, h.inkom_at, h.beskrivning, h.avsandare
        FROM handling h
        WHERE (h.process_kod IS NULL OR h.ai_vantar = 1)
          AND h.granskad_av IS NULL
          AND h.gallrad_at IS NULL
          AND h.makulerad_at IS NULL
        ORDER BY h.id DESC
    """).fetchall()
    return [dict(r) for r in rows]


# E-post hos alla: en adress där säger inget om vem som skrev.
_ALLMANNA_DOMANER = {"gmail.com", "hotmail.com", "hotmail.se", "outlook.com", "outlook.se", "live.se", "live.com",
                     "yahoo.com", "yahoo.se", "icloud.com", "me.com", "telia.com", "bredband.net", "spray.se",
                     "protonmail.com", "proton.me", "msn.com"}


def egna_domaner(conn):
    """Skolans egna e-postdomäner: användarnas adresser, huvudmannens adresser och diariets egen brevlåda."""
    adresser = [r[0] for r in conn.execute("SELECT epost FROM anvandare WHERE COALESCE(epost, '') != ''")]
    adresser += [r[0] for r in conn.execute("SELECT varde FROM installning WHERE nyckel LIKE '%epost%'")]
    adresser += [os.environ.get(k, "") for k in ("IMAP_USER", "DIARIUM_SMTP_FROM", "DIARIUM_SMTP_USER")]
    ut = set()
    for a in adresser:
        m = re.search(r"@([\w.-]+\.[a-z]{2,})", str(a or "").lower())
        if m and m.group(1) not in _ALLMANNA_DOMANER:
            ut.add(m.group(1))
    return ut


def kalla_ledtradar(conn, h):
    """Ledtrådar till AI-stödet om att skolans egen personal skrev handlingen, så att den blir upprättad och inte
    inkommen (användaren 2026-10-10): mejl från skolans egen domän, en fil ur mappen för egna dokument, eller en
    handling som en användare registrerade som skolans egen."""
    ut = []
    m = re.search(r"@([\w.-]+\.[a-z]{2,})", str(h.get("avsandare") or "").lower())
    if m and m.group(1) in egna_domaner(conn):
        ut.append(f"Avsändaren har skolans egen e-postdomän ({m.group(1)}): någon som arbetar på skolan skrev den. "
                  "Ett mejl inom skolan kommer inte in till skolan.")
    if h.get("kanal") == "EGEN":
        ut.append("Handlingen kom från skolans mapp för egna dokument eller registrerades som skolans egen.")
    if h.get("kanal") in ("TELEFON", "BESOK") and h.get("riktning") == "UPPRATTAD":
        ut.append("Handlingen är en tjänsteanteckning som skrevs i diariet.")
    return ut


def handling_hamta(conn, handling_id, aktor=("AI", None)):
    """Hämta handlingens metadata + filer. Logga READ om sekretessmarkerad."""
    row = conn.execute(
        "SELECT * FROM handling WHERE id = ?", (handling_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"handling {handling_id} finns inte")
    row = dict(row)
    if not row.get("gallrad_at"):
        # Äldre handlingar saknar PDF-kopia: gör den nu, så att AI-stödet kan föreslå maskning i den.
        try:
            from .pdfkopia import pdf_kopior_for_handling
            from .store import get_store as _gs
            pdf_kopior_for_handling(conn, _gs(), handling_id)
        except Exception as e:
            # Utan PDF-kopia kan handlingen inte maskas: felet får inte försvinna tyst (sekretessrisk).
            # Hämtaningen stoppas inte: handlingen finns ändå.
            # Bara typen i loggen (revisorn läser den); hela meddelandet till stderr (som intake._logga_fel).
            orsak = f"PDF-kopian för maskning gick inte att göra: {type(e).__name__}"[:200]
            print(f"handling_hamta: PDF-kopian för handling {handling_id} gick inte att göra: {type(e).__name__}: {e}",
                  file=sys.stderr)
            try:
                with conn:
                    logg(conn, "SYSTEM", "FEL", "handling", handling_id, orsak=orsak)
            except Exception as fel:
                print(f"handling_hamta: kunde inte logga felet för handling {handling_id}: {fel}",
                      file=sys.stderr)

    # Rensa interna fält
    row.pop("embedding", None)
    row.pop("fts", None)

    # Hämta filer
    filer = conn.execute(
        "SELECT id, roll, mime, extraherad_text, harledd_fran FROM fil WHERE handling_id = ? ORDER BY id",
        (handling_id,)
    ).fetchall()
    row["filer"] = [dict(f) for f in filer]
    row["ledtradar"] = kalla_ledtradar(conn, row)
    # AI-stödet får bara veta att skydd finns, aldrig vem eller varför (användaren 2026-10-23).
    if row.get("arende_id") and skydd_for_handling(conn, handling_id):
        row["skyddade_personuppgifter"] = True

    # Logga READ om sekretessmarkerad
    if row.get("sekretess_lagrum"):
        with conn:
            logg(conn, aktor[0], "READ", "handling", handling_id,
                 aktor_id=aktor[1])

    return row


def sok(conn, fraga, filter=None):
    """Sök handlingar: fritext över alla uppgifter och dokumentets text (se soklista)."""
    from .soklista import sok_lista
    params = dict(filter) if isinstance(filter, dict) else {}
    params["q"] = fraga
    res = sok_lista(conn, params, per_sida=20)
    return [{"id": r["id"], "beskrivning": r["beskrivning"], "allman_status": r["allman_status"],
             "inkom_at": r["datum"], "sekretess_lagrum": r["lagrum"], "fore_2027": r["fore_2027"],
             "traff_i": r.get("traff_i")}
            for r in res["rader"]]


BEGARAN_SOK_PER_SIDA = 20


def begaran_sok(conn, fraga, filter=None, sida=1):
    """En sida träffar för AI-stödets sökning efter handlingarna i en begäran (BV3,
    docs/plan/2026-12-02_begaran_ai_soker_i_varv.md): antalet, ärendets rubrik och ett utdrag ur texten. Handlingar med
    begränsad behandling (artikel 18) är inte med och räknas inte (BV7)."""
    from .soklista import sok_lista
    params = dict(filter) if isinstance(filter, dict) else {}
    params["q"] = fraga
    res = sok_lista(conn, params, sida=sida, per_sida=BEGARAN_SOK_PER_SIDA, inom=("h.begransad_at IS NULL", ()))
    return {"fraga": fraga, "antal": res["antal"], "sida": res["sida"], "sidor": res["sidor"],
            "fran": (res["sida"] - 1) * BEGARAN_SOK_PER_SIDA + 1,
            "traffar": [{"id": r["id"], "beskrivning": r["beskrivning"], "datum": r["datum"],
                         "arende_nr": r["arende_nr"], "arende_rubrik": r["arende_rubrik"],
                         "sekretess_lagrum": r["lagrum"], "traff_i": r.get("traff_i"),
                         "utdrag": r["utdrag"].striptags() if r.get("utdrag") else ""}
                        for r in res["rader"]]}


def begaran_begransade_traffar(conn, sokord, filter=None):
    """Handlingar med begränsad behandling som träffar något av AI-stödets sökord (BV8). Räknas när sidan visas, så
    att en människa prövar dem; modellen får dem aldrig."""
    if not sokord or not conn.execute("SELECT 1 FROM handling WHERE begransad_at IS NOT NULL LIMIT 1").fetchone():
        return []
    from .soklista import sok_lista
    funna = {}
    for s in sokord:
        params = {**(filter or {}), "q": s}
        for r in sok_lista(conn, params, per_sida=100, inom=("h.begransad_at IS NOT NULL", ()))["rader"]:
            funna.setdefault(r["id"], {"id": r["id"], "beskrivning": r["beskrivning"]})
    return list(funna.values())


def arende_sok(conn, fraga):
    """Sök ärenden."""
    from .soklista import arende_lista
    return arende_lista(conn, q=fraga, per_sida=20)


def samma_fil_i_listan(conn, begaran_id, handling_id):
    """Id för en handling i listan som har exakt samma originalfil (samma innehåll), annars None.
    Samma fil registrerad två gånger ska inte lämnas ut två gånger."""
    r = conn.execute("""SELECT bh.handling_id FROM begaran_handling bh
                        JOIN fil f1 ON f1.handling_id = bh.handling_id AND f1.roll = 'ORIGINAL'
                        JOIN fil f2 ON f2.sha256 = f1.sha256 AND f2.roll = 'ORIGINAL' AND f2.handling_id = ?
                        WHERE bh.begaran_id = ? AND bh.handling_id != ? LIMIT 1""",
                     (handling_id, begaran_id, handling_id)).fetchone()
    return r[0] if r else None


def begaran_lagg_till(conn, begaran_id, handling_ids, skal=None, aktor=("SYSTEM", None)):
    """Lägg till handlingar till begäran. Endast när status är NY."""
    b = conn.execute("SELECT status FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        raise LookupError(f"Begäran {begaran_id} finns inte.")
    if b["status"] != "NY":
        raise BegaranLast(f"Begäran är i status {b['status']}, inte NY.")
    
    now = stockholm_now().isoformat()
    lagt_till = []
    
    with conn:
        for hid in handling_ids:
            # Kontrollera att handlingen finns och inte är gallrad
            h = conn.execute("SELECT sekretess_lagrum FROM handling WHERE id = ? AND gallrad_at IS NULL",
                            (hid,)).fetchone()
            if not h:
                raise ValueError(f"Handling {hid} finns inte eller är gallrad.")
            
            # Kontrollera att den inte redan är länkad
            existing = conn.execute(
                "SELECT 1 FROM begaran_handling WHERE begaran_id = ? AND handling_id = ?",
                (begaran_id, hid)).fetchone()
            if existing:
                continue  # Ignorera dubbletter
            dubblett = samma_fil_i_listan(conn, begaran_id, hid)
            if dubblett:
                if aktor[0] == "AI":
                    continue
                raise ValueError(f"Samma fil finns redan i listan (handling {dubblett}). Den behövs inte två gånger.")
            
            # Bestäm status, lagrum, motivering
            lagrum = [x for x in json.loads(h["sekretess_lagrum"] or "[]") if x in LAGRUM]
            if lagrum:
                status = "DELVIS"
                lagrum_val = lagrum[0]
                motivering = "Handlingen har en sekretessmarkering. Beslutsfattaren prövar."
            else:
                status = "OFFENTLIG"
                lagrum_val = None
                motivering = None
            
            kalla = "AI" if aktor[0] == "AI" else "ANVANDARE"
            
            conn.execute("""
                INSERT INTO begaran_handling (begaran_id, handling_id, status, lagrum,
                    motivering, kalla, skal, tillagd_av, tillagd_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (begaran_id, hid, status, lagrum_val, motivering, kalla,
                  skal or None, aktor[1], now))
            lagt_till.append(hid)
        
        logg(conn, aktor[0], "UPDATE", "begaran", begaran_id,
             efter=json.dumps({"lagt_till": lagt_till}),
             aktor_id=aktor[1])
        begaran_tidsmal_uppdatera(conn, begaran_id, aktor)

    return lagt_till


def begaran_ta_bort(conn, begaran_id, handling_id, aktor=("SYSTEM", None)):
    """Ta bort en handling från begäran. Endast när status är NY."""
    b = conn.execute("SELECT status FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        raise LookupError(f"Begäran {begaran_id} finns inte.")
    if b["status"] != "NY":
        raise BegaranLast(f"Begäran är i status {b['status']}, inte NY.")
    
    row = conn.execute(
        "SELECT * FROM begaran_handling WHERE begaran_id = ? AND handling_id = ?",
        (begaran_id, handling_id)).fetchone()
    if not row:
        raise LookupError(f"Handling {handling_id} finns inte i begäran.")
    
    with conn:
        conn.execute(
            "DELETE FROM begaran_handling WHERE begaran_id = ? AND handling_id = ?",
            (begaran_id, handling_id))
        
        logg(conn, aktor[0], "UPDATE", "begaran", begaran_id,
             fore=json.dumps(dict(row), default=str),
             efter=json.dumps({"tog_bort": handling_id}),
             aktor_id=aktor[1])
        begaran_tidsmal_uppdatera(conn, begaran_id, aktor)



def utdrag_dolda(r, visa_parter=False):
    """Fälten som blir [sekretess] i diarieutdraget för allmänheten: de dolda, och i ett ärende om begäran enligt GDPR
    också avsändaren och mottagaren. Att någon har begärt ut sina personuppgifter är en uppgift om personen, och
    utdraget är en färdig lista (21 kap. 7 § OSL; S2 i docs/plan/2026-11-13_sex_beslut.md). En enskild begäran om
    uppgiften prövas som vanligt. visa_parter: beslutsfattaren har prövat att avsändare och mottagare i elevärenden
    kan visas (L1 i docs/plan/2026-11-13_utgaende_texter.md)."""
    return set(utdrag_dolt_lagrum(r, visa_parter))


# Varför ett fält är dolt i utdraget, med lagrummet (L1). Texten står i prövningen och i beslutet.
UTDRAG_SKAL = {
    "BEGARAN_GDPR": ("avsändare och mottagare i begäran om registerutdrag", "OSL 21:7"),
    "ELEVHALSA": ("avsändare och mottagare i elevhälsans ärenden", "OSL 23:2"),
    "KRANKNING": ("avsändare och mottagare i ärenden om kränkande behandling och frånvaro", "OSL 23:2 st.2"),
    "FRANVARO": ("avsändare och mottagare i ärenden om kränkande behandling och frånvaro", "OSL 23:2 st.2"),
    # Klagomål till huvudmannen (K5 i docs/plan/2026-11-15_huvudmannens_ansvar.md): klaganden är nästan alltid en
    # vårdnadshavare, och namnet bredvid ärendets sort pekar ut ett barn i en tvist med skolan (OSL 23:2 st.3, 5:2).
    "KLAGOMAL": ("avsändare och mottagare i klagomål till huvudman", "OSL 23:2 st.3"),
    "KLAGOMAL_SKOLA": ("avsändare och mottagare i klagomål till skolan", "OSL 23:2 st.3"),
}
UTDRAG_EGNA = "uppgifter som är dolda i diariet"
UTDRAG_DOLT = "Står som [sekretess] i diarieutdraget: "  # början på prövningens motivering


def utdrag_dolt_lagrum(r, visa_parter=False):
    """Fälten som döljs i utdraget, med skälet: {fält: [(text, lagrum eller None), ...]}. Fält som är dolda i
    diariet har handlingens egna lagrum."""
    ut = {}
    egna = [x for x in (r.get("lagrum") or ()) if x in LAGRUM] or [None]
    for f in r.get("dolda") or ():
        ut.setdefault(f, []).extend((UTDRAG_EGNA, x) for x in egna)
    typ = r.get("arende_typ")
    # Elevärenden: avsändaren och mottagaren är nästan alltid eleven eller vårdnadshavaren, och bredvid "Anmälan om
    # kränkande behandling" pekar namnet ut eleven (OSL 23 kap. 2 §). Utdraget till kommunen gör redan så (T14).
    if typ == "BEGARAN_GDPR" or (typ in ELEVARENDE_TYPER + KLAGOMAL_TYPER and not visa_parter):
        for f in ("avsandare", "mottagare"):
            ut.setdefault(f, []).append(UTDRAG_SKAL[typ])
    return ut


def diarieutdrag_bygg(conn, fran=None, till=None, visa_parter=False, dolt=None):
    """Utdrag ur diariet för allmänheten med samma regler som /diarieutdrag.csv: dolda uppgifter blir [sekretess],
    handlingar som inte är allmänna följer inte med. fran och till är ÅÅÅÅ-MM-DD eller None.
    dolt: en dict som fylls med {skälets text: {lagrum}} för det som döljs (för prövningen, L1).
    Returnerar (CSV-text med BOM, handlingarnas id)."""
    import csv
    import io
    from .soklista import sok_lista, csv_cell, FILTER
    from .ui import KODER, bara_namn
    p = {k: "" for k in FILTER}
    p.update({k: v for k, v in (("fran", fran), ("till", till)) if v})
    rader = [r for r in sok_lista(conn, p, per_sida=100000)["rader"] if r["allman_status"] != "EJ_ALLMAN"]
    ut = io.StringIO()
    w = csv.writer(ut, delimiter=";")
    w.writerow(["Diarienummer", "Ärende", "Datum", "Riktning", "Avsändare", "Mottagare", "Beskrivning"])
    for r in rader:
        skal = utdrag_dolt_lagrum(r, visa_parter)
        dolda = set(skal)
        if dolt is not None:
            for f in ("avsandare", "mottagare", "beskrivning"):
                for text, lagrum in skal.get(f, ()):
                    dolt.setdefault(text, set()).update([lagrum] if lagrum else [])
        dolt_ = lambda f, v: "[sekretess]" if f in dolda else v  # noqa: E731
        w.writerow([csv_cell(x) for x in [
            diarienummer(r["lopnr"], r["arende_nr"]), r["arende_nr"] or "", (r["datum"] or "")[:10], KODER.get(r["riktning"], r["riktning"] or ""),
            dolt_("avsandare", bara_namn(r["avsandare"])), dolt_("mottagare", bara_namn(r["mottagare"])),
            dolt_("beskrivning", r["beskrivning"] or "")]])
    return "\ufeff" + ut.getvalue(), [r["id"] for r in rader]


DIARIEUTDRAG = "Diarieutdrag"  # början på beskrivningen: så känns utdraget igen i begäran
_LAGRUMSKOD = re.compile(r"OSL \d+:\d+(?: [a-f])?(?: st\.\d+)?")


def diarieutdrag_i_begaran(conn, begaran_id):
    """Id för diarieutdragen i begäran: skolans egna utdrag (upprättade, beskrivningen börjar med DIARIEUTDRAG)."""
    return {r[0] for r in conn.execute(
        "SELECT bh.handling_id FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
        "WHERE bh.begaran_id = ? AND h.riktning = 'UPPRATTAD' AND h.beskrivning LIKE ?", (begaran_id, DIARIEUTDRAG + "%"))}


def utdrag_delvis(conn, begaran_id):
    """Har diarieutdraget i begäran dolda uppgifter? Då är det ett delvis avslag, och det beslutar den som har
    beslutsrätt (OSL 6 kap. 3 §: en vägran prövas av myndigheten; användaren 2026-11-15)."""
    ids = diarieutdrag_i_begaran(conn, begaran_id)
    return bool(ids) and bool(conn.execute(
        f"SELECT 1 FROM begaran_handling WHERE begaran_id = ? AND status != 'OFFENTLIG' AND handling_id IN "
        f"({','.join('?' * len(ids))})", (begaran_id, *ids)).fetchone())


UTDRAG_DELVIS_TEXT = ("Diarieutdraget har uppgifter som står som [sekretess]. Det är ett delvis avslag, och det "
                      "beslutar den som har beslutsrätt (delegation). Be den personen pröva begäran.")


def utdrag_lagrum(motivering):
    """Lagrummen i prövningen av ett diarieutdrag (motiveringen räknar upp dem, ett per skäl)."""
    return [x for x in dict.fromkeys(_LAGRUMSKOD.findall(motivering or "")) if x in LAGRUM]


def diarieutdrag_for_begaran(conn, begaran_id, fran=None, till=None, user=None, visa_parter=False):
    """Personen vill ha hela diariet (eller en period). Utdraget sparas som en upprättad handling i begärans ärende
    och läggs i begäran. Ett tidigare utdrag i begäran tas bort ur den. Handlingar i utdraget som AI-stödet inte
    har prövat för sekretess prövas nu (sekretess_begar). Utdraget lämnas ut som till vem som helst
    (användarens beslut 2026-10-08). Döljs något i det, prövas utdraget som delvis sekretess: lagrummen för det som
    är dolt och en motivering, så att beslutet har lagrum och besvärshänvisning (L1, användaren 2026-11-15).
    visa_parter: visa avsändare och mottagare i elevärenden (bara den som får besluta, se api).
    Returnerar (handlingens id, antal handlingar som AI-stödet nu prövar)."""
    from .overklagande import _upprattad
    from .store import get_store
    b = conn.execute("SELECT status, arende_id, sokande FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        raise LookupError("Begäran finns inte.")
    if b["status"] != "NY":
        raise BegaranLast("Diarieutdraget läggs till innan handlingarna prövas.")
    aktor = ("ANVANDARE", str(user["id"]))
    dolt = {}
    text, ids = diarieutdrag_bygg(conn, fran, till, visa_parter=visa_parter, dolt=dolt)
    period = f" {fran or 'från början'} – {till or 'i dag'}" if fran or till else ""
    hid = _upprattad(conn, get_store(), user, b["arende_id"], text.encode("utf-8"),
                     f"diarieutdrag_{stockholm_now():%Y%m%d}.csv", f"{DIARIEUTDRAG}{period}, för allmänheten",
                     mottagare=b["sokande"], mime="text/csv")
    for gammal in diarieutdrag_i_begaran(conn, begaran_id) - {hid}:
        begaran_ta_bort(conn, begaran_id, gammal, aktor=aktor)
    begaran_lagg_till(conn, begaran_id, [hid], skal="Diarieutdrag. Uppgifter som är dolda i diariet står som [sekretess].",
                      aktor=aktor)
    with conn:
        conn.execute("UPDATE begaran SET utdrag_visa_parter = ? WHERE id = ?", (1 if visa_parter else 0, begaran_id))
    lagrum = sorted({x for v in dolt.values() for x in v})
    if dolt:
        # Elevhälsans uppgifter först: det starkaste skyddet (omvänt skaderekvisit).
        skal = sorted(dolt.items(), key=lambda kv: (kv[0] != UTDRAG_SKAL["ELEVHALSA"][0], kv[0]))
        motivering = UTDRAG_DOLT + "; ".join(t + (f" ({', '.join(sorted(v))})" if v else "") for t, v in skal) + "."
        # Huvudlagrummet är det första skälets, inte det första i bokstavsordning (B3, genomgången 2026-11-15).
        huvud = next((sorted(v)[0] for _, v in skal if v), None)
        with conn:
            conn.execute("UPDATE begaran_handling SET status = 'DELVIS', lagrum = ?, motivering = ? "
                         "WHERE begaran_id = ? AND handling_id = ?", (huvud, motivering, begaran_id, hid))
            logg(conn, aktor[0], "UPDATE", "begaran", begaran_id, aktor_id=aktor[1],
                 efter=json.dumps({"handling_id": hid, "status": "DELVIS", "lagrum": lagrum, "visa_parter": bool(visa_parter)},
                                  ensure_ascii=False), orsak="Diarieutdraget har dolda uppgifter")
    elif visa_parter:
        with conn:
            logg(conn, aktor[0], "UPDATE", "begaran", begaran_id, aktor_id=aktor[1],
                 efter=json.dumps({"handling_id": hid, "status": "OFFENTLIG", "visa_parter": True}))
    # Skolans egna diarieutdrag prövas inte: de har bara uppgifter ur diariet som redan är prövade (B4, 2026-11-15).
    oprovade = [r[0] for r in conn.execute(
        f"SELECT id FROM handling WHERE sekretess_ai_at IS NULL AND id IN ({','.join('?' * len(ids))}) "
        "AND NOT (riktning = 'UPPRATTAD' AND beskrivning LIKE ?)", (*ids, DIARIEUTDRAG + "%"))] if ids else []
    return hid, sekretess_begar(conn, oprovade, aktor) if oprovade else 0


def begaran_uppgifter(conn, begaran_id, sokande=None, kontakt=None,
                     onskad_form=None, aktor=("SYSTEM", None)):
    """Uppdatera uppgifter om sökanden. Endast EXPEDIERAD förbjuden."""
    b = conn.execute("SELECT status FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        raise LookupError(f"Begäran {begaran_id} finns inte.")
    if b["status"] == "EXPEDIERAD":
        raise BegaranLast("Kan inte ändra uppgifter när begäran är expedierad.")
    
    def clean(val):
        if val is None:
            return None
        val = val.strip()
        if len(val) > 200:
            raise ValueError("Uppgiften får vara högst 200 tecken.")
        return val or None
    
    sokande = clean(sokande)
    kontakt = clean(kontakt)
    onskad_form = clean(onskad_form)
    if onskad_form and onskad_form not in ONSKAD_FORMER:
        raise ValueError("Välj hur personen vill få handlingarna i listan.")
    from . import leverans
    leverans.kontrollera_form_i_begaran(conn, begaran_id, onskad_form)  # efter beslutet: inte e-post eller länk vid sekretess
    
    # Hämta nuvarande värden för loggning
    cur = conn.execute("SELECT b.sokande, b.sokande_kontakt, b.onskad_form, b.status, b.ai_forslag_at, a.typ "
                       "FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = ?", (begaran_id,)).fetchone()
    fore = {"sokande": cur[0], "sokande_kontakt": cur[1], "onskad_form": cur[2]}
    # G19 (beslut: docs/plan/2026-12-05_genomgang_fel.md): vid ett registerutdrag söker AI-stödet på personens namn och
    # e-postadress. Fylls de i eller ändras efter att AI-stödet har sökt, söker det igen med de nya uppgifterna.
    soker_igen = (cur[5] == "BEGARAN_GDPR" and cur[3] == "NY" and bool(cur[4])
                  and any(ny and ny != gammal for ny, gammal in ((sokande, cur[0]), (kontakt, cur[1]))))
    
    with conn:
        conn.execute("""
            UPDATE begaran SET sokande = ?, sokande_kontakt = ?, onskad_form = ?
            WHERE id = ?
        """, (sokande, kontakt, onskad_form, begaran_id))
        if soker_igen:
            conn.execute("UPDATE begaran SET ai_forslag_at = NULL, ai_sokord = NULL, ai_fel = NULL, "
                         "ai_sokplatser = NULL WHERE id = ?", (begaran_id,))
        
        logg(conn, aktor[0], "UPDATE", "begaran", begaran_id,
             fore=json.dumps(fore, default=str),
             efter=json.dumps({"sokande": sokande, "sokande_kontakt": kontakt,
                              "onskad_form": onskad_form, **({"ai_soker_igen": True} if soker_igen else {})}),
             aktor_id=aktor[1])


def begaran_sokord(conn, begaran_id, q):
    """Lägg till sökord i begäran. Ingen audit logg."""
    q = q.strip()
    if not q:
        return
    
    cur = conn.execute("SELECT sokord FROM begaran WHERE id = ?",
                      (begaran_id,)).fetchone()
    if cur and cur[0]:
        try:
            words = json.loads(cur[0])
        except json.JSONDecodeError:
            words = []
    else:
        words = []
    
    # Skip if already present (case-insensitive)
    if any(w.lower() == q.lower() for w in words):
        return
    
    words.append(q)
    # Keep at most the last 50
    words = words[-50:]
    
    with conn:
        conn.execute("UPDATE begaran SET sokord = ? WHERE id = ?",
                    (json.dumps(words, ensure_ascii=False), begaran_id))

NOTIS_TEXT = {
    "eht_krankning": "En kränkning har anmälts. Läs i ärendet och anmäl till huvudmannen.",
    "eht_informera_rektor": "Elevhälsoteamet informerar dig om kränkande behandling. Anmäl till huvudmannen.",
    "eht_informera_rektor_skada": "Elevhälsoteamet informerar dig om skadegörelse. Se till att saken utreds (skollagen 5 kap. 9 §).",
    "eht_ny_anmalan": "En ny anmälan om en elev har kommit in. Ta ärendet i EHT.",
    "tjanst_ny": "En i personalen ber om uppgifter ur diariet för sitt arbete. Pröva begäran.",
    "tjanst_elevhalsan": "Rektorn har valt elevhälsans uppgifter till en i personalen. Pröva om de kan lämnas ut.",
    "eht_inbjuden": "Rektorn har bjudit in dig till ett ärende. Du kan läsa handlingarna och lägga till anteckningar och filer.",
    "eht_komplettering": "Anmälaren har svarat på elevhälsans frågor. Läs svaret i ärendet.",
    "eht_komplettering_efter_steg": "Anmälaren har svarat på frågorna efter att ett eller flera steg gjordes. Se över stegen som är markerade i ärendet.",
    "eht_komplettering_avslutat": "Anmälaren har svarat på frågorna efter att ärendet avslutades. Svaret finns i ärendet. Behöver ärendet öppnas igen ber du registratorn.",
    "eht_komplettering_nej": "Anmälaren har inget mer att lägga till i anmälan.",
    "eht_uppfoljning_svar": "Anmälaren har följt upp: svaret står i steget Följ upp.",
    "eht_larm": "Elevhälsan larmar om ett allvarligt elevärende. Läs i ärendet.",
    "huvudman_krankning": "Rektorn har anmält en kränkning till huvudmannen.",
    "eht_huvudman_anmald": "Rektorn har anmält kränkningen i ditt ärende till huvudmannen.",
    "eht_klar_att_avsluta": "Rektorn har anmält kränkningen till huvudmannen. Alla uppgifter är gjorda: avsluta ärendet.",
    "huvudman_franvaro": "Rektorn har anmält att en utredning av en elevs frånvaro har börjat.",
    "huvudman_larm": "Elevhälsan larmar om ett allvarligt elevärende.",
    # Styrelsens uppföljning (huvudman_ansvar.py, 2026-11-15).
    "huvudman_begaran": "Huvudmannen begär en redovisning. Svara i uppgiften.",
    "huvudman_svar": "Rektorn har svarat på din begäran. Läs svaret och skriv din bedömning.",
    "huvudman_bedomning": "Huvudmannen har skrivit sin bedömning av ärendet. Den finns bland handlingarna.",
    "klagomal_nytt": "Ett klagomål till huvudman har kommit in.",
    "klagomal_lasbart": "Ett klagomål till huvudman går nu att läsa.",
    "klagomal_personal": "Ett nytt klagomål har lämnats in via Personalingången. Granska handlingen och sekretessen.",
    "foremal_nytt": "Ett omhändertagande av föremål har dokumenterats (5 kap. 22–24 §§ skollagen). Kontrollera tidsfrist och sekretess.",
    "foremal_polis": "Brådskande: ett omhändertaget föremål kan behöva polisanmälas skyndsamt (5 kap. 23 § 2 st. skollagen).",
    "foremal_ej_aterlamnat": "Ett omhändertaget föremål är inte markerat som återlämnat i tid (5 kap. 23 § skollagen). Följ upp med berörd personal.",
    "anteckning_personal": "En ny tjänsteanteckning har sparats via Personalingången. Granska klassificering och eventuell sekretess.",
    "personal_uppgift_klar": "Personal har klarmarkerat en tilldelad uppgift i ärendet. Läs eventuell återkoppling i ärendet.",
    "klagomal_fran_huvudman": "Huvudmannen har registrerat ett nytt klagomål. Kontrollera uppgifterna och handlingarna.",
    "huvudman_incident": "En personuppgiftsincident har registrerats. Se 72-timmarsgränsen på din startsida.",
    "klagomal_yttrande": "Rektorns yttrande i ett klagomål finns att läsa. Ta fram underlaget till styrelsen.",
    "klagomal_yttrande_begart": "Styrelsen har begärt ditt yttrande i ett klagomål.",
    "klagomal_brist_beslut": "Styrelsen har konstaterat en brist i ett klagomål. Åtgärda och återrapportera.",
    "klagomal_ny_fraga": "Styrelsen har lagt till en ny fråga i ett klagomål.",
    "klagomal_tvatt_vantar": "Ny text i ett klagomål väntar på granskning och godkännande innan styrelsen ser den.",
    "klagomal_besked_skicka": "Styrelsen har skrivit beskedet till klaganden. Skicka det till klaganden via ärendet.",
    "klagomal_atgardad": "Rektorn har återrapporterat åtgärden i ett klagomål. Bedöm om bristen är åtgärdad.",
    "klagomal_atgard_racker_inte": "Styrelsen bedömer att åtgärden i ett klagomål inte räcker. Gör mer och återrapportera igen.",
    "begaran_forslag": "AI-stödet tror att en handling är en begäran. Öppna handlingen och svara ja eller nej.",
    "begaran_forslag_misslyckades": "AI-stödet kunde inte ta fram förslag till en begäran. Sök handlingar själv.",
    "klassning_misslyckades": "AI-stödet kunde inte föreslå uppgifterna för en handling. Det försöker igen om en "
                              "stund. Du kan också fylla i uppgifterna själv.",
}


def notis_text(skal):
    """Texten som visas för en notis. Larmen (krankning, hot, oro ...) har rubriken från sin notismall
    (content/mallar/notis_*.md), så att texten bara finns på ett ställe. Okända koder visas som de är."""
    if skal in NOTIS_TEXT:
        return NOTIS_TEXT[skal]
    if skal and re.fullmatch(r"[a-z_]+", skal):
        from .katalog import ladda_mallar
        mall = ladda_mallar().get(f"notis_{skal}")
        if mall and mall.get("titel"):
            return mall["titel"]
    return skal


def notis_lank(n):
    """Länken för en notis. Äldre notiser från AI-stödet hade /diarium/handling/<id>, en sida som inte finns."""
    lank = n.get("lank") or ""
    if (not lank or lank.startswith("/diarium/handling/")) and n.get("handling_id"):
        return f"/handlingar/{n['handling_id']}"
    return lank or "/"


def begaran_kommentera(conn, begaran_id, user, text=None, tilldela=None):
    """Kommentera en begäran och/eller tilldela den till en kollega.
    text: str eller None; tilldela: int (användare-id) eller None.
    Minst ett av de två måste anges.
    """
    from .db import logg

    if text is not None:
        text = text.strip()
        if len(text) > 2000:
            raise ValueError("Kommentaren får vara högst 2000 tecken.")
    else:
        text = None

    if tilldela is not None:
        try:
            tilldela = int(tilldela)
        except (ValueError, TypeError):
            raise ValueError("Välj en kollega som arbetar med begäran.")
        from .auth import har_nagon_roll
        kollega = conn.execute(
            "SELECT id, roll, aktiv FROM anvandare WHERE id = ?", (tilldela,)
        ).fetchone()
        if not kollega or not kollega["aktiv"] or not har_nagon_roll(
                conn, kollega["id"], ("ADMIN", "BESLUTSFATTARE"), kollega["roll"]):
            raise ValueError("Välj en kollega som arbetar med begäran.")
    else:
        tilldela = None

    if not text and tilldela is None:
        raise ValueError("Skriv en kommentar eller välj vem som ska ta begäran.")

    b = conn.execute("SELECT * FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        raise LookupError(f"Begäran {begaran_id} finns inte.")

    arende = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (b["arende_id"],)).fetchone()
    ref = arende["arende_nr"] if arende else f"nr {begaran_id}"

    # Skapa notiser
    def _notis(till_anvandare, skal):
        conn.execute(
            "INSERT INTO notis (ts, roll, anvandare_id, handling_id, skal, lank) "
            "VALUES (?, '', ?, ?, ?, ?)",
            (stockholm_now().isoformat(), till_anvandare, b["kalla_handling_id"],
             skal, f"/begaran/{begaran_id}"))

    namn = user["namn"].split()[0]  # Förnamn
    if text:
        kort = text[:200] + ("…" if len(text) > 200 else "")
    else:
        kort = ""

    if tilldela is None and text and b["tilldelad_id"] and b["tilldelad_id"] != user["id"]:
        _notis(b["tilldelad_id"], f"{namn} kommenterade begäran {ref}: {kort}")

    if tilldela is not None:
        # Notis till den som tilldelas
        if tilldela != user["id"]:
            if text:
                skal = f"{namn} tilldelade dig begäran {ref}: {kort}"
            else:
                skal = f"{namn} tilldelade dig begäran {ref}."
            _notis(tilldela, skal)
        # Notis till tidigare tilldelade (om annan)
        tidigare = b["tilldelad_id"]
        if tidigare and tidigare != tilldela and tidigare != user["id"]:
            _notis(tidigare, f"{namn} tog över begäran {ref}.")

    with conn:
        # Spara kommentar
        conn.execute(
            "INSERT INTO begaran_kommentar (begaran_id, anvandare_id, skapad_at, text, tilldelad_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (begaran_id, user["id"], stockholm_now().isoformat(), text, tilldela))
        kommentar_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

        # Uppdatera tilldelning
        if tilldela is not None and tilldela != b["tilldelad_id"]:
            conn.execute("UPDATE begaran SET tilldelad_id = ? WHERE id = ?", (tilldela, begaran_id))
            logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id,
                 fore=json.dumps({"tilldelad_id": b["tilldelad_id"]}),
                 efter=json.dumps({"tilldelad_id": tilldela}),
                 aktor_id=str(user["id"]))

        # Logga kommentaren
        logg(conn, "ANVANDARE", "CREATE", "begaran_kommentar", kommentar_id,
             efter=json.dumps({"text": text, "tilldelad_id": tilldela}),
             kanal="WEBB", aktor_id=str(user["id"]))

    return kommentar_id


def sedan_sist_fran(conn, user):
    """Senaste tidpunkt att visa sedan: max(andra senaste INLOGG, notiser_lasta_at) som UTC-text."""
    inlogg = conn.execute(
        "SELECT ts FROM audit_logg WHERE tabell = 'anvandare' AND rad_id = ? AND atgard = 'INLOGG' "
        "ORDER BY ts DESC LIMIT 1 OFFSET 1",
        (str(user["id"]),)).fetchone()
    fran = inlogg["ts"] if inlogg else (stockholm_now() - timedelta(days=7)).isoformat()
    fran = _utc(fran)
    lasta = conn.execute("SELECT notiser_lasta_at FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
    if lasta and lasta[0]:
        fran = max(fran, _utc(lasta[0]))
    return fran


def notiser_sedan_sist(conn, user):
    """Ej lästa notiser för användaren: personliga + rollnotiser + andras handlingar sedan senaste inloggning."""
    fran = sedan_sist_fran(conn, user)
    # Personliga notiser (ej lästa)
    egna = [dict(r) for r in conn.execute(
        "SELECT id, ts, skal, lank, handling_id FROM notis "
        "WHERE anvandare_id = ? AND lest = 0 ORDER BY ts DESC",
        (user["id"],))]
    # Rollnotiser sedan senaste inloggning
    rollnotiser = [dict(r) for r in conn.execute(
        "SELECT id, ts, skal, lank, handling_id FROM notis "
        "WHERE anvandare_id IS NULL AND roll IN (?, ?) ORDER BY id DESC LIMIT 500",
        (user["roll"], user.get("rollkod", user["roll"])))
        if _utc(r["ts"]) > fran]  # tiderna jämförs som UTC (loggen skriver ...Z, notiserna +02:00)
    # Andras handlingar sedan sist
    from .handelser import andras_handelser
    andras = andras_handelser(conn, user, fran)

    # Koderna blir text, och länkarna leder till en sida som finns (också för personliga notiser)
    ut = []
    for n in egna + rollnotiser:
        if n["skal"] == "klassning_misslyckades" and n["handling_id"]:
            # AI-stödet försöker igen. Har det lyckats sedan dess, finns inget kvar att göra.
            h = conn.execute("SELECT beskrivning, granskad_av FROM handling WHERE id = ?", (n["handling_id"],)).fetchone()
            if h and ((h[0] or "").strip() or h[1]):
                continue
        n["skal"] = notis_text(n["skal"])
        n["lank"] = notis_lank(n)
        ut.append(n)
    ut.extend(andras)

    ut.sort(key=lambda n: _utc(n["ts"]), reverse=True)
    return ut[:200]


def notiser_lasta(conn, user):
    """Markera alla notiser som lästa: de personliga, och rollens notiser fram till nu (för den här personen;
    kollegorna med samma roll ser dem fortfarande). Förut försvann rollens notiser först vid nästa inloggning."""
    with conn:
        conn.execute("UPDATE notis SET lest = 1 WHERE anvandare_id = ?", (user["id"],))
        conn.execute("UPDATE anvandare SET notiser_lasta_at = ? WHERE id = ?", (stockholm_now().isoformat(), user["id"]))


def _utc(ts):
    """En tid som text, som UTC-text som går att jämföra (loggen skriver ...Z, notiserna svensk tid med +02:00)."""
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return str(ts)
    if t.tzinfo is None:
        t = t.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
    return t.astimezone(timezone.utc).isoformat()


def begaran_foresla(conn, begaran_id, provning, aktor=("AI", None),
                   modell=None, manual_version=None):
    """Registrera träffar och bedömning per handling. Ändrar inte begäranens status."""
    b = conn.execute("SELECT status FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        raise LookupError(f"Begäran {begaran_id} finns inte.")
    if b["status"] != "NY":
        raise BegaranLast(f"Begäran är i status {b['status']}, inte NY.")
    
    valid_status = {"OFFENTLIG", "DELVIS", "SEKRETESS"}
    for post in provning:
        status = post.get("status")
        if status not in valid_status:
            raise ValueError(f"ogiltig status: {status}")
        if status in ("DELVIS", "SEKRETESS"):
            if not post.get("lagrum"):
                raise ValueError("lagrum krävs för ej offentlig bedömning")
            if post["lagrum"] not in LAGRUM:
                raise ValueError(f"okänt lagrum: {post['lagrum']}")
            if not post.get("motivering"):
                raise ValueError("motivering krävs för ej offentlig bedömning")

    with conn:
        kalla = "AI" if aktor[0] == "AI" else "ANVANDARE"
        now = stockholm_now().isoformat()
        
        # Spara handling-ID:n
        for post in provning:
            handling_id = post.get("handling_id")
            if not handling_id:
                continue
            
            # Check if row already exists
            existing = conn.execute(
                "SELECT 1 FROM begaran_handling WHERE begaran_id = ? AND handling_id = ?",
                (begaran_id, handling_id)).fetchone()
            
            if not existing and samma_fil_i_listan(conn, begaran_id, handling_id):
                continue  # samma fil finns redan i listan
            if existing:
                # Update status/lagrum/motivering (and skal if given) but keep kalla/tillagd_av/tillagd_at
                skal = post.get("skal")
                if skal is not None:
                    conn.execute("""
                        UPDATE begaran_handling SET status = ?, lagrum = ?, motivering = ?, skal = ?
                        WHERE begaran_id = ? AND handling_id = ?
                    """, (post["status"], post.get("lagrum"), post.get("motivering"),
                          skal, begaran_id, handling_id))
                else:
                    conn.execute("""
                        UPDATE begaran_handling SET status = ?, lagrum = ?, motivering = ?
                        WHERE begaran_id = ? AND handling_id = ?
                    """, (post["status"], post.get("lagrum"), post.get("motivering"),
                          begaran_id, handling_id))
            else:
                conn.execute("""
                    INSERT INTO begaran_handling (begaran_id, handling_id, status, lagrum,
                        motivering, kalla, skal, tillagd_av, tillagd_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (begaran_id, handling_id, post["status"], post.get("lagrum"),
                      post.get("motivering"), kalla, post.get("skal"),
                      aktor[1], now))
        
        logg(conn, aktor[0], "UPDATE", "begaran", begaran_id,
             efter=json.dumps({"provning": provning}),
             aktor_id=aktor[1], modell=modell, manual_version=manual_version)
        begaran_tidsmal_uppdatera(conn, begaran_id, aktor)


def begaran_att_granska(conn, max_antal=10):
    """Handlingar som en person har lagt till i en öppen begäran och som AI-stödet inte har granskat
    (användaren 2026-10-09). AI-stödet kontrollerar att de hör till begäran och letar efter uppgifter som ska maskas."""
    from .intake import handling_text
    ut = []
    for r in conn.execute("""
            SELECT bh.begaran_id, bh.handling_id, bh.status, bh.lagrum, h.beskrivning, h.sekretess_lagrum,
                   h.sekretess_ai_at, b.begaran_text, b.kalla_handling_id, a.typ, b.sokande
            FROM begaran_handling bh JOIN begaran b ON b.id = bh.begaran_id
            JOIN handling h ON h.id = bh.handling_id LEFT JOIN arende a ON a.id = b.arende_id
            WHERE b.status = 'NY' AND bh.kalla != 'AI' AND bh.ai_granskad_at IS NULL
            ORDER BY bh.tillagd_at LIMIT ?""", (max_antal,)):
        r = dict(r)
        text = handling_text(conn, r["kalla_handling_id"])[:6000] if r["kalla_handling_id"] else ""
        r["text"] = text or r.pop("begaran_text") or ""
        r.pop("begaran_text", None)
        r["sekretess_lagrum"] = json.loads(r["sekretess_lagrum"] or "[]")
        r["har_maskning"] = bool(conn.execute(
            "SELECT 1 FROM maskning m JOIN fil f ON f.id = m.fil_id WHERE f.handling_id = ? AND m.status = 'FORSLAG' AND m.publik = 0 LIMIT 1",
            (r["handling_id"],)).fetchone())
        ut.append(r)
    return ut


def begaran_handling_granskad(conn, begaran_id, handling_id, passar, kommentar="", lagrum=None, motivering=None,
                              aktor=("AI", "AI")):
    """Spara AI-stödets granskning av en handling som en person lade till i begäran.
    passar: JA, NEJ eller OSAKER (hör den till det som begärs?). lagrum: AI-stödet hittade känsliga uppgifter;
    är handlingen bedömd som offentlig blir bedömningen då DELVIS med det lagrummet. Beslutsfattaren avgör."""
    if passar not in ("JA", "NEJ", "OSAKER"):
        raise ValueError("passar ska vara JA, NEJ eller OSAKER.")
    if lagrum and lagrum not in LAGRUM:
        raise ValueError(f"okänt lagrum: {lagrum}")
    rad = conn.execute("SELECT bh.status, bh.lagrum, b.status AS bstatus FROM begaran_handling bh "
                       "JOIN begaran b ON b.id = bh.begaran_id WHERE bh.begaran_id = ? AND bh.handling_id = ?",
                       (begaran_id, handling_id)).fetchone()
    if not rad:
        raise LookupError(f"Handling {handling_id} finns inte i begäran {begaran_id}.")
    if rad["bstatus"] != "NY":
        raise BegaranLast(f"Begäran är i status {rad['bstatus']}, inte NY.")
    with conn:
        conn.execute("UPDATE begaran_handling SET ai_granskad_at = ?, ai_passar = ?, ai_kommentar = ? "
                     "WHERE begaran_id = ? AND handling_id = ?",
                     (stockholm_now().isoformat(), passar, (kommentar or "").strip()[:1000], begaran_id, handling_id))
        if lagrum and rad["status"] == "OFFENTLIG":
            conn.execute("UPDATE begaran_handling SET status = 'DELVIS', lagrum = ?, motivering = ? "
                         "WHERE begaran_id = ? AND handling_id = ?",
                         (lagrum, motivering or f"AI-stödet hittade uppgifter som kan omfattas av {lagrum}.",
                          begaran_id, handling_id))
        logg(conn, aktor[0], "UPDATE", "begaran", begaran_id,
             efter=json.dumps({"handling_id": handling_id, "ai_passar": passar, "ai_kommentar": kommentar,
                               "lagrum": lagrum}, ensure_ascii=False),
             aktor_id=aktor[1], orsak="AI-stödet granskade en tillagd handling")


def begaran_vantande(conn):
    """List begäranden som väntar på AI-förslag: status NY och AI har inte gått igenom ännu."""
    rows = conn.execute("""
        SELECT b.id, b.kanal, b.begaran_text, b.kalla_handling_id, b.sokande_kontakt,
               a.typ, b.sokande
        FROM begaran b
        JOIN arende a ON a.id = b.arende_id
        WHERE b.status = 'NY' AND b.ai_forslag_at IS NULL
        ORDER BY b.id
    """).fetchall()
    
    import re as regex
    results = []
    for b in rows:
        bid = b[0]
        
        # Bestäm text: hela kalla handlingen eller begäranstexten
        kalla_id = b[3]
        if kalla_id:
            from .intake import handling_text
            text = handling_text(conn, kalla_id)[:6000]
            if not text:
                text = b[2] or ""
        else:
            text = b[2] or ""
        
        # Bestäm "fran": avsändare till kalla handlingen
        fran = ""
        if kalla_id:
            h = conn.execute("SELECT avsandare FROM handling WHERE id = ?", (kalla_id,)).fetchone()
            if h:
                fran = h[0] or ""
        if not fran and b[4]:
            fran = b[4]
        
        # Extrahera e-postadress ur fran
        addr = ""
        m = regex.search(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', fran)
        if m:
            addr = m.group(0)
        
        # Bakgrund: andra handlingar med samma avsändare/mottagare
        bakgrund = []
        if addr:
            bakgrund = conn.execute("""
                SELECT h.id, h.beskrivning, 
                       COALESCE(NULLIF(h.upprattad_at,''), h.inkom_at) AS datum,
                       h.arende_id
                FROM handling h
                WHERE h.id != ?
                  AND h.gallrad_at IS NULL AND h.begransad_at IS NULL
                  AND (h.avsandare LIKE ? OR h.mottagare LIKE ?)
                ORDER BY h.id
                LIMIT 20
            """, (kalla_id or 0, f"%{addr}%", f"%{addr}%")).fetchall()
        
        # Kandidater: bakgrund + andra handlingar i samma ärenden som bakgrunden
        kandidat_ids = set()
        kandidat_ids.add(kalla_id or 0)  # exkludera kalla handlingen
        kandidat_rows = []
        
        for bg in bakgrund:
            kandidat_ids.add(bg[0])
            kandidat_rows.append({
                "id": bg[0],
                "beskrivning": bg[1],
                "datum": bg[2],
            })
        
        # Hämta ärenden som bakgrunden hör till, sedan alla handlingar i dem
        if bakgrund:
            bg_ids = [bg[0] for bg in bakgrund]
            arende_ids = set()
            for hid in bg_ids:
                row = conn.execute("SELECT arende_id FROM handling WHERE id = ?", (hid,)).fetchone()
                if row and row[0]:
                    arende_ids.add(row[0])
            
            if arende_ids:
                placeholders = ",".join("?" * len(arende_ids))
                same_arende = conn.execute(f"""
                    SELECT h.id, h.beskrivning, 
                           COALESCE(NULLIF(h.upprattad_at,''), h.inkom_at) AS datum
                    FROM handling h
                    WHERE h.arende_id IN ({placeholders})
                      AND h.gallrad_at IS NULL
                      AND h.allman_status != 'EJ_ALLMAN'
                      AND h.id != ?
                """, tuple(arende_ids) + (kalla_id or 0,)).fetchall()
                for h in same_arende:
                    if h[0] not in kandidat_ids:
                        kandidat_ids.add(h[0])
                        kandidat_rows.append({
                            "id": h[0],
                            "beskrivning": h[1],
                            "datum": h[2],
                        })
        
        # Lägg till sekretess_lagrum och arende_id för varje kandidat
        kandidater = []
        for c in kandidat_rows:
            h = conn.execute("""
                SELECT h.sekretess_lagrum, h.arende_id, h.gallrad_at, h.allman_status, h.begransad_at
                FROM handling h WHERE h.id = ?
            """, (c["id"],)).fetchone()
            # Begränsad behandling (artikel 18): AI-stödet får den inte (BV7, 2026-12-02_begaran_ai_soker_i_varv.md).
            if not h or h[2] is not None or h[3] == "EJ_ALLMAN" or h[4] is not None:
                continue
            lagrum = h[0]
            try:
                lagrum = json.loads(lagrum) if lagrum else []
            except (json.JSONDecodeError, TypeError):
                lagrum = []
            c["sekretess_lagrum"] = lagrum
            c["arende_id"] = h[1]
            kandidater.append(c)
        
        results.append({
            "id": bid,
            "typ": b[5],
            "kanal": b[1],
            "begaran_text": b[2] or "",
            "kalla_handling_id": kalla_id,
            "text": text,
            "fran": fran,
            "sokande": b[6] or "",
            "bakgrund": [dict(r) for r in bakgrund],
            "kandidater": kandidater,
        })
    
    return results


def _manniska_valde_form(conn, begaran_id, status):
    """Sant om begäran inte är ny längre, eller om en människa har ändrat sökandens uppgifter. Då rör AI:n inte formen."""
    if status != "NY":
        return True
    return conn.execute(
        "SELECT 1 FROM audit_logg WHERE tabell = 'begaran' AND rad_id = ? AND aktor_typ = 'ANVANDARE' "
        "AND efter LIKE '%\"onskad_form\"%' AND efter NOT LIKE '%\"ai_klar\"%' LIMIT 1", (str(begaran_id),)).fetchone() is not None


def begaran_ai_klar(conn, begaran_id, sokord=None, fel=None, ai_sokplatser=None, aktor=("AI", None), onskad_form=None,
                    sokande=None):
    """Markera att AI:n gått igenom begäran. Spara sökord, var den sökte och ev. felmeddelande.

    onskad_form: hur personen skriver att hen vill få handlingarna (EPOST, PAPPER, PA_STALLET). Annat värde ignoreras.
    sokande: namnet som personen skriver under med. Sparas bara om fältet är tomt: AI:n skriver aldrig över en människa
    (fel i demon 2026-10-16: begäran 4 fick bara e-postadressen, fast mejlet var undertecknat Karin Lund)."""
    row = conn.execute("SELECT status FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not row:
        raise LookupError(f"Begäran {begaran_id} finns inte.")
    
    if sokord is not None:
        # Högst 30 sökord (taket i BV2), högst 100 tecken per ord
        sokord = sokord[:30]
        sokord = [str(s)[:100] for s in sokord]
    
    if fel is not None:
        fel = str(fel)[:500]
    
    if ai_sokplatser is not None:
        ai_sokplatser = str(ai_sokplatser)[:500]
    
    with conn:
        conn.execute("""
            UPDATE begaran SET ai_forslag_at = ?, ai_sokord = ?, ai_fel = ?, ai_sokplatser = ?
            WHERE id = ?
        """, (stockholm_now().isoformat(),
              json.dumps(sokord, ensure_ascii=False) if sokord is not None else None,
              fel,
              ai_sokplatser,
              begaran_id))
        
        if onskad_form in ONSKAD_FORMER and not _manniska_valde_form(conn, begaran_id, row["status"]):
            conn.execute("UPDATE begaran SET onskad_form = ? WHERE id = ?", (onskad_form, begaran_id))
        else:
            onskad_form = None
        sokande = str(sokande or "").strip()[:120] or None
        if sokande and conn.execute("UPDATE begaran SET sokande = ? WHERE id = ? AND COALESCE(TRIM(sokande), '') = ''",
                                    (sokande, begaran_id)).rowcount == 0:
            sokande = None
        logg(conn, aktor[0], "UPDATE", "begaran", begaran_id,
             efter=json.dumps({"ai_klar": True, "sokord": sokord, "fel": fel, "ai_sokplatser": ai_sokplatser,
                               **({"onskad_form": onskad_form} if onskad_form in ONSKAD_FORMER else {}),
                               **({"sokande": sokande} if sokande else {})}),
             aktor_id=aktor[1])


def maskning_foresla(conn, fil_id, rutor, aktor=("AI", None),
                    modell=None, manual_version=None, store=None, publik=False):
    """Lägg in maskningsförslag. Status alltid FORSLAG. publik: allmänhetens version, som görs när handlingen
    klassas och inte hör till någon begäran (docs/plan/2026-12-23_oppet_diarium_maskning.md, ÖD3).
    
    Varje ruta kan vara:
    - {sida, x0, y0, x1, y1, lagrum} – koordinater (gammal form)
    - {text, lagrum} – text att söka på alla sidor, bara som hela ord (MN1 i docs/plan/2026-12-02_maskning_noggrann.md)
    - {text, lagrum, sida} – text att söka på angiven sida (0-indexerad)
    - {text, lagrum, hela_ord: false} – också en del av ett ord, ned till enskilda tecken (MN2)
    """
    # Validera alla rutor innan något sparas
    for ruta in rutor:
        lagrum = ruta.get("lagrum")
        if not lagrum or lagrum not in LAGRUM:
            raise ValueError(f"okänt lagrum: {lagrum}")
        if "text" in ruta:
            if not store:
                raise ValueError("store krävs för textbaserad maskning")
            if not str(ruta["text"]).strip():
                raise ValueError("tom text att maska")
            if ruta.get("sida") is not None and (not isinstance(ruta["sida"], int) or ruta["sida"] < 0):
                raise ValueError("sida måste vara ett heltal från 0")
    
    # Översätt text-rutor till koordinater
    all_rutor = []
    for ruta in rutor:
        if "text" in ruta:
            # Hämta filen
            fil = conn.execute("SELECT sha256 FROM fil WHERE id = ?", (fil_id,)).fetchone()
            if not fil:
                raise ValueError("Filen finns inte.")
            data = store.read(fil["sha256"])
            doc = None
            try:
                import pymupdf
                doc = pymupdf.open(stream=data)
                
                # Sök efter texten
                sidor = [ruta.get("sida")] if ruta.get("sida") is not None else range(len(doc))
                hittat = False
                for sida in sidor:
                    if sida >= len(doc):
                        continue
                    from .redact import hitta
                    rects = [rc for rcs, _ in hitta(doc[sida], ruta["text"], ruta.get("hela_ord", True)) for rc in rcs]
                    for rect in rects:
                        all_rutor.append({
                            "sida": sida,
                            "x0": rect.x0,
                            "y0": rect.y0,
                            "x1": rect.x1,
                            "y1": rect.y1,
                            "lagrum": ruta["lagrum"]
                        })
                        hittat = True
                if not hittat:
                    raise ValueError(f"texten hittades inte: {ruta['text']}")
            finally:
                if doc:
                    doc.close()
        else:
            # Koordinat-baserad ruta
            all_rutor.append(ruta)
    
    if publik:
        # Prövas handlingen igen läggs samma ruta inte till en gång till, och en ruta som en människa har tagit bort
        # kommer inte tillbaka.
        finns = {(r[0], *(round(v, 1) for v in r[1:])) for r in conn.execute(
            "SELECT sida, x0, y0, x1, y1 FROM maskning WHERE fil_id = ? AND publik = 1", (fil_id,))}
        all_rutor = [r for r in all_rutor
                     if (r["sida"], *(round(r[k], 1) for k in ("x0", "y0", "x1", "y1"))) not in finns]
        if not all_rutor:
            return

    with conn:
        for ruta in all_rutor:
            conn.execute("""
                INSERT INTO maskning (fil_id, sida, x0, y0, x1, y1,
                    lagrum, kalla, status, publik)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'AI', 'FORSLAG', ?)
            """, (
                fil_id,
                ruta.get("sida"),
                ruta.get("x0"), ruta.get("y0"),
                ruta.get("x1"), ruta.get("y1"),
                ruta.get("lagrum"),
                1 if publik else 0
            ))
        logg(conn, aktor[0], "CREATE", "maskning", fil_id,
             efter=json.dumps({"antal": len(all_rutor), **({"publik": True} if publik else {})}),
             aktor_id=aktor[1], modell=modell, manual_version=manual_version)
        if not publik:
            begaran_tidsmal_uppdatera_for_fil(conn, fil_id, aktor)


def utkast_skapa(conn, typ, arende_id, text, aktor=("AI", None),
               modell=None, manual_version=None):
    """Skapa utkast. Sparas i audit_logg, skickas aldrig."""
    with conn:
        logg(conn, aktor[0], "CREATE", "utkast", arende_id,
             efter=json.dumps({"typ": typ, "text": text[:100]}),
             orsak="AI-utkast",
             aktor_id=aktor[1], modell=modell, manual_version=manual_version)


def notifiera(conn, roll, handling_id, skal, aktor=("AI", None),
             modell=None, manual_version=None):
    """Skicka internt larm. Bara till interna roller."""
    # ponytail: logga + spara i notis-tabell, skicka inget verkligt mejl
    interna_roller = {"ADMIN", "BESLUTSFATTARE", "REVISOR"}
    if roll not in interna_roller:
        raise ValueError(f"ogiltig roll: {roll}")

    lank = f"/handlingar/{handling_id}"  # förut /diarium/handling/<id>, som gav 404

    with conn:
        conn.execute("""
            INSERT INTO notis (ts, roll, handling_id, skal, lank)
            VALUES (?, ?, ?, ?, ?)
        """, (stockholm_now().isoformat(), roll, handling_id, skal, lank))
        logg(conn, aktor[0], "CREATE", "notis", None,
             efter=json.dumps({"roll": roll, "skal": skal}),
             orsak=f"handling {handling_id}",
             aktor_id=aktor[1], modell=modell, manual_version=manual_version)


def fts_uppdatera(conn, handling_id, beskrivning=None):
    """Bygg om FTS-raden för en handling: beskrivningen och texten i alla dess filer."""
    if beskrivning is None:
        r = conn.execute("SELECT beskrivning FROM handling WHERE id = ?", (handling_id,)).fetchone()
        beskrivning = (r[0] if r else "") or ""
    from .intake import handling_text
    text = handling_text(conn, handling_id)
    conn.execute("DELETE FROM fts_handling WHERE rowid = ?", (handling_id,))
    conn.execute("INSERT INTO fts_handling(rowid, beskrivning, extraherad_text) VALUES (?, ?, ?)",
                 (handling_id, beskrivning, text))


def fts_radera(conn, handling_id):
    """Radera FTS-rad för en handling."""
    conn.execute("DELETE FROM fts_handling WHERE rowid = ?", (handling_id,))


def gallring_foresla(conn, handling_ids, aktor=("AI", None),
                    modell=None, manual_version=None):
    """Föreslå gallring. Verifiera att bevaras_till passerat. FULL kräver gallringsbeslut_ref."""
    lage = effektivt_lage(conn)
    for hid in handling_ids:
        row = conn.execute(
            "SELECT h.id, h.bevaras_till, h.gallrad_at, h.process_kod, p.gallringsbeslut_ref "
            "FROM handling h LEFT JOIN process p ON h.process_kod = p.kod "
            "WHERE h.id = ?", (hid,)
        ).fetchone()
        if row is None:
            raise ValueError(f"handling {hid} finns inte")
        if row["gallrad_at"]:
            raise ValueError(f"handling {hid} är redan gallrad")
        # FULL-läge: kräver gallringsbeslut_ref från arkivmyndigheten
        if lage == "FULL" and not row["gallringsbeslut_ref"]:
            raise ValueError(
                f"handling {hid}: saknar gallringsbeslut_ref från arkivmyndigheten (FULL-läge)")
        if row["bevaras_till"] is None:
            raise ValueError(f"handling {hid} bevaras för evigt (bevaras_till NULL)")
        dt = datetime.fromisoformat(row["bevaras_till"])
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
        if stockholm_now() < dt:
            raise ValueError(f"handling {hid} kan inte gallras före {row['bevaras_till']}")
        if _yngre_an_sju_ar(conn, hid):
            raise ValueError(f"handling {hid} kan inte gallras före 7 år")
        if hid in begransade(conn):
            raise ValueError(f"handling {hid} har begränsad behandling (artikel 18) och gallras inte")

    with conn:
        logg(conn, aktor[0], "CREATE", "gallringsforslag", str(handling_ids),
             efter=json.dumps({"handling_ids": handling_ids}),
             orsak="AI-förslag",
             aktor_id=aktor[1], modell=modell, manual_version=manual_version)

def klassa_kontrollera(conn, handling_id, avsikt, allman_status, process_kod,
                       riktning, datum, avsandare, mottagare, beskrivning,
                       sekretess_lagrum=None, sekretess_falt=None,
                       motivering=None, larm=None):
    """Torkörning av klassa - returnerar fel utan att skriva."""
    fel = []
    # Kontrollera att handlingen finns
    row = conn.execute("SELECT * FROM handling WHERE id = ?", (handling_id,)).fetchone()
    if row is None:
        return [f"handling {handling_id} finns inte"]
    if row["granskad_av"] is not None:
        return ["handlingen är redan granskad"]
    
    # Enum validation
    if allman_status not in ALLOWED_ALLMAN_STATUS:
        fel.append(f"ogiltig allman_status: {allman_status}")
    if riktning not in ALLOWED_RIKTNING:
        fel.append(f"ogiltig riktning: {riktning}")
    for f in (sekretess_falt or []):
        if f not in ALLOWED_SEKRETESS_FALT:
            fel.append(f"ogiltigt sekretess_falt: {f}" + (". " + DOLD_BESKRIVNING_TEXT if f == "beskrivning" else ""))
    
    # Validera beskrivning
    class FakeHandling:
        pass
    fh = FakeHandling()
    fh.avsandare = avsandare
    fh.mottagare = mottagare
    fh.beskrivning = beskrivning
    fh.sekretess_falt = json.dumps(sekretess_falt or [])
    fel.extend(validate_beskrivning(beskrivning, fh))
    
    # Validera lagrum
    for lr in (sekretess_lagrum or []):
        if lr not in LAGRUM:
            fel.append(f"okänt lagrum: {lr}")
    
    # Validera process_kod
    p = conn.execute("SELECT bevarandetid_ar FROM process WHERE kod = ?", (process_kod,)).fetchone()
    if p is None:
        fel.append(f"okänd process_kod: {process_kod}")
    
    return fel


def tagg_liknar(a, b) -> bool:
    """True if normalized names are equal, OR (same list of digit groups AND difflib ratio >= 0.85)."""
    import difflib
    import unicodedata

    def normalize(s):
        return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))

    na, nb = normalize(a), normalize(b)
    if na == nb:
        return True

    # Compare digit groups: if they differ, tags are different
    digits_a = re.findall(r"\d+", a)
    digits_b = re.findall(r"\d+", b)
    if digits_a != digits_b:
        return False

    # If same digits (or no digits), use difflib
    ratio = difflib.SequenceMatcher(None, na, nb).ratio()
    return ratio >= 0.85

ALLOWED_TAGG_FACETTER = (
    "amne", "dokumenttyp", "verksamhet", "motpart", "process", "kanal", "atgard", "sekretess", "larm",
)


def _tagg_slug(namn):
    """Konvertera taggnamn till URL- och katalogvänlig slug."""
    slug = (namn or "").strip().lower()
    slug = slug.replace("å", "a").replace("ä", "a").replace("ö", "o")
    slug = "".join(c if c.isalnum() or c == "-" else "-" for c in slug)
    return "-".join(p for p in slug.split("-") if p)


def _tagg_norm(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").strip().lower()) if not unicodedata.combining(c))


def _tagg_validera(conn, namn, facett, kraver_kand_facett=True):
    """Validera taggnamn och facett (TG1–TG2). Returnerar feltext eller None."""
    namn = " ".join(str(namn or "").split())
    if len(namn) < 2 or len(namn) > 60:
        return "Taggnamnet ska vara mellan 2 och 60 tecken."
    if kraver_kand_facett:
        if facett not in ALLOWED_TAGG_FACETTER:
            return "Välj en giltig grupp (facett) för taggen."
    elif not facett or len(facett) > 40 or not re.fullmatch(r"[a-z0-9_-]+", facett):
        return "Ogiltig grupp (facett) för taggen."
    if PERSONNUMMER_RE.search(namn) or EMAIL_RE.search(namn):
        return "En tagg får inte innehålla personnummer eller e-postadress."
    if elevnamn_i_text(conn, namn, bara_hela=True):
        return "En tagg får inte innehålla ett elevnamn."
    if not _tagg_slug(namn):
        return "Taggnamnet måste innehålla bokstäver eller siffror."
    return None


def tagg_lista(conn, facett=None):
    """Listar godkända och aktiva taggar, filtrerade på facett om önskat."""
    if facett:
        rows = conn.execute(
            "SELECT id, slug, namn, facett, beskrivning FROM tagg WHERE godkand = 1 AND aktiv = 1 AND facett = ? ORDER BY namn",
            (facett,)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, slug, namn, facett, beskrivning FROM tagg WHERE godkand = 1 AND aktiv = 1 ORDER BY facett, namn"
        ).fetchall()
    return [dict(r) for r in rows]


def tagg_satt(conn, handling_id, taggar, aktor=("AI", None)):
    """Sätt taggar på en handling. Endast godkända taggar tillåts. Accepterar slug eller namn."""
    # Hämta alla godkända taggar
    alla_taggar = tagg_lista(conn)
    godkanda_slugs = {t["slug"] for t in alla_taggar if t.get("slug")}
    godkanda_namn = {t["namn"] for t in alla_taggar}

    # Validera att alla taggar är godkända
    ogodkand = [t for t in taggar if t not in godkanda_slugs and t not in godkanda_namn]
    if ogodkand:
        raise ValueError(f"ogodkända taggar: {', '.join(ogodkand)}")

    with conn:
        # Radera gamla taggar. AI:n lägger bara till: taggar som en människa har satt tas aldrig bort av AI:n.
        if aktor[0] != "AI":
            conn.execute("DELETE FROM handling_tagg WHERE handling_id = ?", (handling_id,))

        # Sätt nya taggar
        for tagg_ref in taggar:
            # Try slug first, then namn
            tagg_row = conn.execute("SELECT id FROM tagg WHERE slug = ?", (tagg_ref,)).fetchone()
            if not tagg_row:
                tagg_row = conn.execute("SELECT id FROM tagg WHERE namn = ?", (tagg_ref,)).fetchone()
            if tagg_row:
                conn.execute(
                    "INSERT OR IGNORE INTO handling_tagg (handling_id, tagg_id) VALUES (?, ?)",
                    (handling_id, tagg_row["id"])
                )

        logg(conn, aktor[0], "UPDATE", "handling", handling_id,
             efter=json.dumps({"taggar": taggar}),
             kanal="tagg_satt", aktor_id=aktor[1])
def _tagg_kalla(conn, tagg_id, handling_id):
    """Kom ihåg handlingen som taggen föreslogs för (bara medan taggen väntar på godkännande)."""
    if handling_id and conn.execute("SELECT 1 FROM handling WHERE id = ?", (handling_id,)).fetchone():
        with conn:
            conn.execute("INSERT OR IGNORE INTO tagg_kalla (tagg_id, handling_id) VALUES (?, ?)", (tagg_id, handling_id))


def tagg_foresla(conn, namn, facett, motivering, aktor=("AI", None), handling_id=None):
    """Föreslå ny tagg. Skapas som ogodkänd. handling_id: handlingen som behöver taggen. Den får taggen när
    registratorn godkänner den (användaren 2026-10-22). Spärrar elevnamn, personnummer och ogiltig facett (TG1)."""
    namn = " ".join(str(namn or "").split())
    facett = str(facett or "").strip()
    motivering = " ".join(str(motivering or "").split())[:500]
    fel = _tagg_validera(conn, namn, facett, kraver_kand_facett=False)
    if fel:
        return {"status": "rejected", "skal": fel}

    slug = _tagg_slug(namn)
    alla_taggar = conn.execute("SELECT id, slug, namn, godkand, aktiv FROM tagg").fetchall()
    for row in alla_taggar:
        existing = row["namn"]
        if _tagg_norm(existing) == _tagg_norm(namn) or row["slug"] == slug:
            if not row["godkand"]:  # samma förslag igen: handlingen får också taggen när den godkänns
                _tagg_kalla(conn, row["id"], handling_id)
            return {"status": "exists", "tagg": existing, "godkand": bool(row["godkand"]), "aktiv": bool(row["aktiv"])}
        if row["aktiv"] and tagg_liknar(namn, existing):
            if not row["godkand"]:
                _tagg_kalla(conn, row["id"], handling_id)
            return {"status": "near_duplicate", "tagg": existing, "godkand": bool(row["godkand"])}

    with conn:
        conn.execute(
            "INSERT INTO tagg (slug, namn, facett, beskrivning, skapad_av, godkand, aktiv) VALUES (?, ?, ?, ?, ?, 0, 1)",
            (slug, namn, facett, motivering, aktor[1] if aktor else None)
        )
        tagg_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        logg(conn, aktor[0], "CREATE", "tagg", tagg_id,
             efter=json.dumps({"namn": namn, "facett": facett}, ensure_ascii=False),
             kanal="tagg_foresla", aktor_id=aktor[1])
    _tagg_kalla(conn, tagg_id, handling_id)
    return {"status": "created", "id": tagg_id}


def tagg_skapa(conn, namn, facett, beskrivning, user, handling_id=None):
    """Registratorn skapar (eller återaktiverar) en godkänd tagg direkt i tagglistan (TG2–TG3).
    Om handling_id anges sätts taggen också på den handlingen."""
    namn = " ".join(str(namn or "").split())
    facett = str(facett or "amne").strip() or "amne"
    beskrivning = " ".join(str(beskrivning or "").split())[:500]
    fel = _tagg_validera(conn, namn, facett)
    if fel:
        raise ValueError(fel)
    slug = _tagg_slug(namn)
    uid = str(user["id"])

    if handling_id is not None:
        if not conn.execute("SELECT 1 FROM handling WHERE id = ? AND gallrad_at IS NULL", (handling_id,)).fetchone():
            raise ValueError("Handlingen finns inte.")

    alla = conn.execute("SELECT id, slug, namn, facett, godkand, aktiv FROM tagg").fetchall()
    exakt = None
    for row in alla:
        if _tagg_norm(row["namn"]) == _tagg_norm(namn) or row["slug"] == slug:
            exakt = row
            break
    if exakt is not None:
        if exakt["godkand"] and exakt["aktiv"]:
            raise ValueError(f"Taggen ”{exakt['namn']}” finns redan.")
        with conn:
            conn.execute(
                "UPDATE tagg SET godkand = 1, aktiv = 1, beskrivning = COALESCE(NULLIF(?, ''), beskrivning) WHERE id = ?",
                (beskrivning, exakt["id"]),
            )
            logg(conn, "ANVANDARE", "UPDATE", "tagg", exakt["id"], aktor_id=uid,
                 efter=json.dumps({"namn": exakt["namn"], "godkand": 1, "aktiv": 1}, ensure_ascii=False),
                 kanal="tagg_skapa")
            if handling_id is not None:
                if conn.execute("INSERT OR IGNORE INTO handling_tagg (handling_id, tagg_id) VALUES (?, ?)",
                                (handling_id, exakt["id"])).rowcount:
                    logg(conn, "ANVANDARE", "UPDATE", "handling", handling_id, aktor_id=uid,
                         efter=json.dumps({"tagg_tillagd": exakt["namn"]}, ensure_ascii=False), kanal="tagg_skapa")
        return {"id": exakt["id"], "slug": exakt["slug"], "namn": exakt["namn"], "facett": exakt["facett"],
                "ateraktiverad": True}

    for row in alla:
        if row["aktiv"] and tagg_liknar(namn, row["namn"]):
            raise ValueError(f"Taggen liknar den befintliga taggen ”{row['namn']}”.")

    with conn:
        conn.execute(
            "INSERT INTO tagg (slug, namn, facett, beskrivning, skapad_av, godkand, aktiv) VALUES (?, ?, ?, ?, ?, 1, 1)",
            (slug, namn, facett, beskrivning, uid),
        )
        tid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        logg(conn, "ANVANDARE", "CREATE", "tagg", tid, aktor_id=uid,
             efter=json.dumps({"slug": slug, "namn": namn, "facett": facett, "godkand": 1, "aktiv": 1}, ensure_ascii=False),
             kanal="tagg_skapa")
        if handling_id is not None:
            conn.execute("INSERT OR IGNORE INTO handling_tagg (handling_id, tagg_id) VALUES (?, ?)", (handling_id, tid))
            logg(conn, "ANVANDARE", "UPDATE", "handling", handling_id, aktor_id=uid,
                 efter=json.dumps({"tagg_tillagd": namn}, ensure_ascii=False), kanal="tagg_skapa")
    return {"id": tid, "slug": slug, "namn": namn, "facett": facett, "ateraktiverad": False}


def tagg_ta_bort(conn, tagg_id, user, rensa_handlingar=False):
    """Registratorn döljer eller tar bort en godkänd tagg (TG2–TG3).

    Inbyggda taggar (ur taggar.json) och taggar som sitter kvar på handlingar döljs (aktiv = 0), så att
    historiska handlingar behåller sina taggar och dolda inbyggda taggar inte återuppstår vid omstart.
    Egna taggar utan handlingar (eller med rensa_handlingar=True) tas bort helt ur databasen.
    """
    from .katalog import ladda_taggar
    row = conn.execute("SELECT id, slug, namn, godkand, aktiv FROM tagg WHERE id = ?", (tagg_id,)).fetchone()
    if not row:
        raise LookupError("Taggen finns inte.")
    if not row["godkand"]:
        raise ValueError("Taggen är ett ogodkänt förslag. Använd Avslå i stället.")
    inbyggda = {t["slug"] for t in ladda_taggar()}
    ar_inbyggd = bool(row["slug"] and row["slug"] in inbyggda)
    antal = conn.execute("SELECT COUNT(*) FROM handling_tagg WHERE tagg_id = ?", (tagg_id,)).fetchone()[0]
    rensade = 0
    uid = str(user["id"])

    with conn:
        if rensa_handlingar and antal > 0:
            rensade = conn.execute("DELETE FROM handling_tagg WHERE tagg_id = ?", (tagg_id,)).rowcount
        kvar = 0 if rensa_handlingar else antal
        if ar_inbyggd or kvar > 0:
            conn.execute("UPDATE tagg SET aktiv = 0 WHERE id = ?", (tagg_id,))
            atgard = "dold"
            logg(conn, "ANVANDARE", "UPDATE", "tagg", tagg_id, aktor_id=uid,
                 fore=json.dumps({"namn": row["namn"], "aktiv": row["aktiv"]}, ensure_ascii=False),
                 efter=json.dumps({"namn": row["namn"], "aktiv": 0, "rensade_handlingar": rensade}, ensure_ascii=False),
                 kanal="tagg_ta_bort")
        else:
            conn.execute("DELETE FROM tagg_kalla WHERE tagg_id = ?", (tagg_id,))
            conn.execute("DELETE FROM handling_tagg WHERE tagg_id = ?", (tagg_id,))
            conn.execute("DELETE FROM tagg WHERE id = ?", (tagg_id,))
            atgard = "borttagen"
            logg(conn, "ANVANDARE", "DELETE", "tagg", tagg_id, aktor_id=uid,
                 fore=json.dumps({"namn": row["namn"], "slug": row["slug"], "rensade_handlingar": rensade}, ensure_ascii=False),
                 kanal="tagg_ta_bort")
    return {"id": tagg_id, "namn": row["namn"], "atgard": atgard, "rensade_handlingar": rensade}


def tagg_forslag(conn):
    """Föreslagna taggar som registratorn ska godkänna eller avslå, med handlingarna som får taggen (kallor).
    Ett förslag som ingen handling får visas inte: det finns inget att granska det mot (G35, rita-U4)."""
    ut = []
    for t in conn.execute("SELECT id, namn, facett, beskrivning FROM tagg WHERE godkand = 0 ORDER BY id").fetchall():
        kallor = [dict(k) for k in conn.execute(
            "SELECT h.id, h.beskrivning, h.lopnr, h.arende_id, a.arende_nr FROM tagg_kalla k "
            "JOIN handling h ON h.id = k.handling_id LEFT JOIN arende a ON a.id = h.arende_id WHERE k.tagg_id = ? "
            "AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL ORDER BY h.id", (t["id"],))]
        if kallor:
            ut.append(dict(t, kallor=kallor))
    return ut


def tagg_godkann(conn, tagg_id, user):
    """Registratorn godkänner en föreslagen tagg. Den sätts på handlingarna som den föreslogs för (inte gallrade eller
    makulerade). Returnerar antalet handlingar som fick taggen. Anroparen har kontrollerat rollen."""
    row = conn.execute("SELECT namn, godkand FROM tagg WHERE id = ?", (tagg_id,)).fetchone()
    if not row:
        raise LookupError("Taggen finns inte.")
    hids = [r[0] for r in conn.execute(
        "SELECT k.handling_id FROM tagg_kalla k JOIN handling h ON h.id = k.handling_id WHERE k.tagg_id = ? "
        "AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL ORDER BY k.handling_id", (tagg_id,))]
    satta = 0
    with conn:
        conn.execute("UPDATE tagg SET godkand = 1 WHERE id = ?", (tagg_id,))
        logg(conn, "ANVANDARE", "UPDATE", "tagg", tagg_id, efter=json.dumps({"godkand": 1}), aktor_id=str(user["id"]))
        for hid in hids:
            if conn.execute("INSERT OR IGNORE INTO handling_tagg (handling_id, tagg_id) VALUES (?, ?)",
                            (hid, tagg_id)).rowcount:
                satta += 1
                logg(conn, "ANVANDARE", "UPDATE", "handling", hid, aktor_id=str(user["id"]),
                     efter=json.dumps({"tagg_tillagd": row["namn"]}, ensure_ascii=False),
                     orsak="Taggen godkändes. AI-stödet föreslog den för den här handlingen.")
        conn.execute("DELETE FROM tagg_kalla WHERE tagg_id = ?", (tagg_id,))
    return satta


def prejudikat_sok(conn, handling_id=None, text=None, limit=5):
    """Sök efter tidigare granskade handlingar som few-shot-exempel."""
    if handling_id:
        # Hämta handlingens text för sökning
        row = conn.execute("SELECT * FROM handling WHERE id = ?", (handling_id,)).fetchone()
        if row is None:
            return []
        search_text = row["beskrivning"] or row["avsandare"] or ""
    elif text:
        search_text = text
    else:
        return []
    
    words = search_text.split()
    if not words:
        return []

    rows = conn.execute("""
        SELECT id, beskrivning, allman_status, process_kod, riktning,
               sekretess_lagrum, sekretess_falt, granskad_av, granskad_at
        FROM handling
        WHERE granskad_av IS NOT NULL
          AND beskrivning IS NOT NULL
          AND gallrad_at IS NULL
          AND begransad_at IS NULL
        ORDER BY id DESC
        LIMIT 50
    """).fetchall()
    
    # Filtrera på likhet (enkel textmatchning)
    results = []
    for row in rows:
        row_dict = dict(row)
        row_text = (row_dict.get("beskrivning") or "").lower()
        if any(w in row_text for w in words):
            results.append(row_dict)
            if len(results) >= limit:
                break
    
    return results


def granska(conn, handling_ids, granskad_av):
    """Granska en eller flera handlingar utan att öppna dem (Godkänn markerade på Idag). Bara handlingar som finns och
    inte är gallrade eller makulerade (slutgranskningen 2026-10-17), och inte de som måste öppnas först
    (godkann_hinder: larm utan prövad sekretess, ett förslag om begäran, eller ingen process). Returnerar (granskade id:n, {id: hinder})."""
    now = stockholm_now().isoformat()
    klara, kvar = [], {}
    with conn:
        for hid in handling_ids:
            h = conn.execute("SELECT ai_larm, sekretess_ai_at, ai_begaran, process_kod FROM handling WHERE id = ? "
                             "AND gallrad_at IS NULL AND makulerad_at IS NULL", (hid,)).fetchone()
            if h is None:
                continue
            hinder = godkann_hinder(h)
            if hinder:
                kvar[hid] = hinder
                continue
            # En granskning som en människa redan har gjort skrivs inte över (slutgranskningen M5). AI-stödets
            # automatiska godkännande får en människa ta över, som när handlingen öppnas.
            if conn.execute("UPDATE handling SET granskad_av = ?, granskad_at = ?, auto_godkand_at = NULL WHERE id = ? "
                            "AND (granskad_av IS NULL OR auto_godkand_at IS NOT NULL) "
                            "AND gallrad_at IS NULL AND makulerad_at IS NULL", (granskad_av, now, hid)).rowcount:
                klara.append(hid)
        if klara:
            logg(conn, "ANVANDARE", "UPDATE", "handling", str(klara),
                 efter=json.dumps({"granskad_av": granskad_av}))
    return klara, kvar


def rakna_sidor(conn, store, fil_ids):
    """Antal sidor i filerna. PDF: verkligt sidantal; annat räknas som en sida (ponytail)."""
    import pymupdf
    sidor = 0
    for fid in fil_ids:
        f = conn.execute("SELECT sha256, mime FROM fil WHERE id = ?", (fid,)).fetchone()
        if f and (f["mime"] or "").endswith("pdf"):
            with pymupdf.open(stream=store.read(f["sha256"]), filetype="pdf") as d:
                sidor += d.page_count
        elif f:
            sidor += 1
    return sidor


def rakna_avgifts_sidor(conn, store, fil_ids, onskad_form):
    """Antal avgiftspliktiga sidor enligt 2 § förordning (2026:1760) (K1, 2026-12-14):
    - PA_STALLET: alltid 0 sidor (gratis att läsa på plats).
    - EPOST: bara sidor från pappershandlingar som skannats till elektronisk form (kanal SKANNER/BREV);
      redan elektroniska handlingar som lämnas ut elektroniskt (även digitalt maskerade) är gratis.
    - PAPPER / REKOMMENDERAT / HAMTAS: alla utlämnade sidor."""
    if onskad_form == "PA_STALLET" or not fil_ids:
        return 0
    if onskad_form == "EPOST":
        ph = ",".join("?" * len(fil_ids))
        skannade = {r[0] for r in conn.execute(
            f"SELECT f.id FROM fil f JOIN handling h ON h.id = f.handling_id "
            f"WHERE f.id IN ({ph}) AND h.kanal IN ('SKANNER', 'BREV')",
            list(fil_ids),
        )}
        fil_ids = [fid for fid in fil_ids if fid in skannade]
        if not fil_ids:
            return 0
    return rakna_sidor(conn, store, fil_ids)


def avgift_rad(conn, avgift, arende_nr=None):
    """Raden om avgift i beslut och svar. Med belopp: valfritt betalsätt (betalsatt_avgift) eller Swish.
    Utan fastställd avgift tas ingen avgift ut."""
    if avgift is None:  # ingen fastställd avgift: personen behöver inte veta varför
        return "Avgift: ingen."
    if avgift <= 0:
        return "Avgift: ingen."
    belopp = f"{avgift:.2f} kr".replace(".", ",")
    meddelande = f" Skriv {arende_nr} i meddelandet." if arende_nr else " Skriv ärendenumret i meddelandet."
    rb = conn.execute("SELECT varde FROM installning WHERE nyckel = 'betalsatt_avgift'").fetchone()
    if rb and (rb["varde"] or "").strip():
        bs = rb["varde"].strip()
        if not bs.endswith((".", "!", "?")):
            bs += "."
        return f"Avgift: {belopp}. {bs}{meddelande}"
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'swish_nummer'").fetchone()
    swish = r["varde"] if r and r["varde"] else "[Swishnummer saknas – fyll i under Inställningar]"
    return f"Avgift: {belopp}. Betala med Swish till {swish}.{meddelande}"


# Statens avgifter för kopior (16 § avgiftsförordningen 1992:191): upp till 9 sidor gratis, 10 sidor 50 kr,
# varje sida därutöver 2 kr. Skolan kan välja dem under Inställningar (användaren 2026-10-09).
STATENS_AVGIFTER = {"avgift_fri_sidor": "9", "avgift_grund_kr": "50", "avgift_kopia_kr_per_sida": "2"}


def avgift_regler(conn):
    """(fria sidor, grundavgift, kr per sida därutöver) från inställningarna, eller None om ingen avgift är satt.
    Grundavgiften gäller när beställningen passerar gränsen och täcker den första sidan över den. Saknas den är den
    samma som avgiften per sida (som förut: kr per sida över gränsen)."""
    s = {r[0]: r[1] for r in conn.execute(
        "SELECT nyckel, varde FROM installning WHERE nyckel IN ('avgift_kopia_kr_per_sida', 'avgift_fri_sidor', "
        "'avgift_grund_kr')")}
    if not s.get("avgift_kopia_kr_per_sida") and not s.get("avgift_grund_kr"):
        return None
    per_sida = float(s.get("avgift_kopia_kr_per_sida") or 0)
    fri = int(s.get("avgift_fri_sidor") or 0)
    grund = float(s["avgift_grund_kr"]) if s.get("avgift_grund_kr") else per_sida
    return fri, grund, per_sida


def get_avgift(conn, sidor):
    """Avgiften för så många sidor, enligt inställningarna. None om ingen avgift är satt."""
    r = avgift_regler(conn)
    if r is None:
        return None
    fri, grund, per_sida = r
    if sidor <= fri:
        return 0.0
    return round(grund + per_sida * (sidor - fri - 1), 2)


LUCKA = re.compile(r"\s")
_PDF_FONTER = {}
_PDF_TECKENBREDD = {}


def _pdf_font(namn):
    """Cachad PyMuPDF-font och per-tecken-bredd vid storlek 1.0 (linjär skalning för helv/hebo)."""
    font = _PDF_FONTER.get(namn)
    if font is None:
        import pymupdf
        font = pymupdf.Font(namn)
        _PDF_FONTER[namn] = font
        _PDF_TECKENBREDD[namn] = {}
    return font, _PDF_TECKENBREDD[namn]


def _radbryt(text, font_namn, storlek, max_bredd):
    """O(N)-radbrytning med cachade glyfbredder (exakt samma bredder som PyMuPDF fill_textbox, utan O(N²)-skanning)."""
    font, bredder = _pdf_font(font_namn)

    def tb(ch):
        w = bredder.get(ch)
        if w is None:
            lst = font.char_lengths(ch, fontsize=1.0)
            w = lst[0] if lst else 0.0
            bredder[ch] = w
        return w

    def str_bredd(s):
        return sum(bredder[c] if c in bredder else tb(c) for c in s) * storlek

    mellanslag = tb(" ") * storlek
    rader = []
    for rad in text.splitlines():
        if rad in ("", " "):
            rader.append(rad)
            continue
        if str_bredd(rad) <= max_bredd:
            rader.append(rad)
            continue
        # Dela bara ord som själva är bredare än hela raden (t.ex. långa URL:er eller strängar utan mellanslag).
        ord_lista = []
        ord_bredd = []
        for w in rad.split(" "):
            wb = str_bredd(w)
            if wb <= max_bredd:
                ord_lista.append(w)
                ord_bredd.append(wb)
            else:
                bit, cur_w = [], 0.0
                for ch in w:
                    cw = (bredder[ch] if ch in bredder else tb(ch)) * storlek
                    if bit and cur_w + cw > max_bredd:
                        ord_lista.append("".join(bit))
                        ord_bredd.append(cur_w)
                        bit, cur_w = [ch], cw
                    else:
                        bit.append(ch)
                        cur_w += cw
                if bit:
                    ord_lista.append("".join(bit))
                    ord_bredd.append(cur_w)
        cur, cur_w = [], 0.0
        for w, wb in zip(ord_lista, ord_bredd):
            if not cur:
                cur, cur_w = [w], wb
            elif cur_w + mellanslag + wb <= max_bredd:
                cur.append(w)
                cur_w += mellanslag + wb
            else:
                rader.append(" ".join(cur))
                cur, cur_w = [w], wb
        if cur:
            rader.append(" ".join(cur))
    return rader


# Raden under rubrikraden i en markdown-tabell: |---|---|
TABELL_DELARE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")
_CELL_STL, _CELL_STEG, _CELL_LUFT = 9, 9 * 1.3, 4  # textstorlek, radavstånd och luft runt texten i en tabellcell


def _pdf_tabell(b):
    """Tabellens rader som listor av celler, rubrikraden först. None när blocket inte är en tabell."""
    rader = b.split("\n")
    if len(rader) < 2 or "|" not in rader[0] or not TABELL_DELARE.match(rader[1]):
        return None
    ut = []
    for rad in [rader[0], *rader[2:]]:
        rad = re.sub(r"^\||(?<!\\)\|$", "", rad.strip())
        ut.append([c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", rad)])
    antal = max(map(len, ut))
    return [rad + [""] * (antal - len(rad)) for rad in ut]


def _dela_fore_tabell(b):
    """En tabell direkt efter en textrad blir ett eget block, som på webbsidan."""
    rader = b.split("\n")
    for i in range(1, len(rader) - 1):
        if "|" in rader[i] and "|" not in rader[i - 1] and TABELL_DELARE.match(rader[i + 1]):
            return ["\n".join(rader[:i]), "\n".join(rader[i:])]
    return [b]


def _kolumnbredder(rader, bredd):
    """Kolumnerna delar på bredden efter hur mycket text de har. Så länge det går blir ingen smalare än sitt längsta ord."""
    font, teckenbredd = _pdf_font("hebo")  # rubrikraden är fet, och fet text är bredast
    luft = 2 * _CELL_LUFT + 1

    def matt(s):
        return sum(teckenbredd.get(t) or teckenbredd.setdefault(t, font.char_lengths(t, fontsize=1.0)[0]) for t in s) * _CELL_STL

    kolumner = list(zip(*rader))
    hela = [max(map(matt, k)) + luft for k in kolumner]
    if sum(hela) <= bredd:
        return [h + (bredd - sum(hela)) / len(hela) for h in hela]
    text = [sum(map(matt, k)) for k in kolumner]
    ut = [max((matt(o) for c in k for o in c.split()), default=0) + luft for k in kolumner]
    if sum(ut) > bredd:  # inte ens de längsta orden ryms bredvid varandra: då får ord delas
        return [u * bredd / sum(ut) for u in ut]
    while (kvar := bredd - sum(ut)) > 0.5:
        trang = [i for i in range(len(ut)) if ut[i] < hela[i]]  # de som fortfarande bryter rader
        summa = sum(text[i] for i in trang)
        for i in trang:
            ut[i] = min(hela[i], ut[i] + kvar * text[i] / summa)
    return ut


def _cellrader(celler):
    return max(1, *map(len, celler))


def _rad_hojd(celler):
    return _cellrader(celler) * _CELL_STEG + 2 * _CELL_LUFT


def pdf_fran_markdown(text, sidfot=None):
    """Enkel A4-PDF av mallens markdown: # och ## blir rubriker, tomrad skiljer stycken, och tabeller ritas med ramar.
    TextWriter används i stället för HTML-motorn, som gör ligaturer (ﬀ) som förstör sökning och kopiering.
    sidfot (t.ex. "Delegationsbeslut · Kontrollkod D5-A1B2C3") skrivs med "· Sida X av Y" längst ned på varje sida, i liten grå
    text. Platsen för den dras av från sidans kapacitet, så brödtexten når aldrig fram till den."""
    import pymupdf
    vanlig, _ = _pdf_font("helv")
    fet, _ = _pdf_font("hebo")
    doc = pymupdf.open()
    marg, bredd, hojd = 60, *pymupdf.paper_size("a4")
    botten = hojd - marg - (10 if sidfot else 0)  # nederkant för brödtexten
    rect_bredd = bredd - 2 * marg
    block = []
    for b in re.split(r"\n\s*\n", text.replace("**", "")):
        rad1, _, rest = b.strip().partition("\n")
        if rad1.startswith("#") and rest.strip():  # rubrik direkt följd av text: dela
            block += [rad1, rest.strip()]
        elif b.strip():
            block.append(b.strip())
    block = [d for b in block for d in _dela_fore_tabell(b)]

    def stil(b):  # (font, font_namn, storlek, avstånd före, rader)
        if b.startswith("## "):
            f, fn, sz, fore, t = fet, "hebo", 13, 12, b[3:]
        elif b.startswith("# "):
            f, fn, sz, fore, t = fet, "hebo", 16, 0, b[2:]
        else:
            f, fn, sz, fore, t = vanlig, "helv", 11, 6, b
        rader = _radbryt(t, fn, sz, rect_bredd - sz * 0.2)
        return f, fn, sz, fore, rader

    def tabell(b):
        """Ett block per tabellrad: ((kolumnbredder, rubrikrad), "tabell", storlek, avstånd före, rader). Rubrikraden ligger i
        samma block som första raden, så att den aldrig hamnar ensam sist på en sida."""
        text_rader = _pdf_tabell(b)
        har_rubriker = any(text_rader[0])
        if not har_rubriker:  # | | | överst: tabellen har inga rubriker
            text_rader = text_rader[1:]
        if not text_rader:
            return []
        bredder = _kolumnbredder(text_rader, rect_bredd)
        lagda = [[_radbryt(c, "hebo" if har_rubriker and i == 0 else "helv", _CELL_STL, w - 2 * _CELL_LUFT)
                  for c, w in zip(rad, bredder)] for i, rad in enumerate(text_rader)]
        rubrik = lagda[0] if har_rubriker and _rad_hojd(lagda[0]) < (botten - marg) / 3 else None
        grupper = [lagda[:2], *([rad] for rad in lagda[2:])] if rubrik else [[rad] for rad in lagda]
        return [((bredder, rubrik), "tabell", _CELL_STL, 0 if i else 6, g) for i, g in enumerate(grupper)]

    def prova(blk, y, fore):
        """Mät hur långt ned blocket når från y: (y efter blocket, ryms hela blocket på sidan)."""
        font, fn, storlek, _, rader = blk
        if fn == "tabell":
            rubrik = font[1] if y <= marg and rader[0] is not font[1] else None  # upprepas överst på sidan
            slut = y + fore + sum(map(_rad_hojd, [rubrik, *rader] if rubrik else rader))
            return slut, slut <= botten
        if y + fore + storlek * 1.5 > botten:
            return y, False
        if not rader:
            return y + fore + storlek * 0.6, True
        y0 = y + fore + storlek * font.ascender
        radsteg = storlek * 1.35
        max_rader = int((botten - y0) / radsteg) + 1
        if max_rader < len(rader):
            return y, False
        slut = y0 + (len(rader) - 1) * radsteg
        return slut + storlek * 0.6, True

    def ryms(sek, y, forsta_fore=None):
        for i, blk in enumerate(sek):
            y, ok = prova(blk, y, forsta_fore if i == 0 and forsta_fore is not None else blk[3])
            if not ok:
                return False
        return True

    def borjan_ok(sek, y):
        """Rubriken får inte ensam hamna sist på sidan: första blocket efter den ska också få plats
        (eller, om det är längre än en sida, minst en rad)."""
        rub = sek[0]
        if len(sek) == 1:
            return ryms(sek, y)
        y1, ok = prova(rub, y, rub[3])
        if not ok:
            return False
        forsta = sek[1]
        if prova(forsta, y1, forsta[3])[1]:
            return True
        if prova(forsta, marg, 0)[1]:  # ryms på en ny sida: då flyttas det, och rubriken med
            return False
        return y1 + forsta[3] + forsta[2] * 1.5 <= botten

    # Avsnitt: en rubrik med de block som följer fram till nästa rubrik (rubrik utan text hänger ihop med nästa).
    avsnitt = []
    for b in block:
        if b.startswith(("# ", "## ")) and (not avsnitt or any(not x.startswith(("# ", "## ")) for x in avsnitt[-1])):
            avsnitt.append([])
        elif not avsnitt:
            avsnitt.append([])
        avsnitt[-1].append(b)
    sida, ramar, tw, y = None, None, None, hojd

    def skriv_sida():
        if sida is not None:
            ramar.commit()
            tw.write_text(sida)

    def ny_sida():
        nonlocal sida, ramar, tw, y
        skriv_sida()
        sida = doc.new_page(width=bredd, height=hojd)
        ramar, tw, y = sida.new_shape(), pymupdf.TextWriter(sida.rect), marg

    def rita_rad(bredder, celler, rubrik):
        nonlocal y
        x, h = marg, _rad_hojd(celler)
        for b, rader in zip(bredder, celler):
            ramar.draw_rect((x, y, x + b, y + h))
            ramar.finish(color=(0.6, 0.6, 0.6), fill=(0.93, 0.93, 0.93) if rubrik else None, width=0.5)
            for i, rad in enumerate(rader):
                if rad.strip():
                    tw.append((x + _CELL_LUFT, y + _CELL_LUFT + _CELL_STL * vanlig.ascender + i * _CELL_STEG), rad,
                              font=fet if rubrik else vanlig, fontsize=_CELL_STL)
            x += b
        y += h

    def rita_tabell(bredder, rubrik, fore, rader):
        nonlocal y
        if sida is None:
            ny_sida()
        if y > marg:
            y += fore
        elif rubrik and rader[0] is not rubrik:
            rita_rad(bredder, rubrik, True)
        for celler in rader:
            while (plats := int((botten - y - 2 * _CELL_LUFT) / _CELL_STEG)) < _cellrader(celler):
                if plats > 0 and celler is not rubrik:  # raden är längre än en sida: skriv det som ryms
                    rita_rad(bredder, [c[:plats] for c in celler], False)
                    celler = [c[plats:] for c in celler]
                ny_sida()
                if rubrik and celler is not rubrik:
                    rita_rad(bredder, rubrik, True)
            rita_rad(bredder, celler, celler is rubrik)

    for sek in avsnitt:
        sek = [blk for b in sek for blk in (tabell(b) if _pdf_tabell(b) else [stil(b)])]
        if sida is not None and y > marg and not ryms(sek, y):
            # Avsnittet ryms inte på resten av sidan: hela avsnittet på en ny sida om det ryms där,
            # annars åtminstone rubriken tillsammans med sitt första block.
            if ryms(sek, marg, 0) or not borjan_ok(sek, y):
                ny_sida()
        for blk in sek:
            font, fn, storlek, fore, rader = blk
            if sida is not None and y > marg and not prova(blk, y, fore)[1] and prova(blk, marg, 0)[1]:
                ny_sida()  # ett block som ryms på en ny sida delas inte
            if fn == "tabell":
                rita_tabell(*font, fore, rader)
                continue
            fore = 0 if y <= marg else fore
            radsteg = storlek * 1.35
            x0 = marg + storlek * 0.2
            kvar = rader
            while kvar:
                if sida is None or y + fore + storlek * 1.5 > botten:
                    ny_sida()
                    fore = 0
                y0 = y + fore + storlek * font.ascender
                max_rader = max(1, int((botten - y0) / radsteg) + 1)
                bit = kvar[:max_rader]
                for i, rad in enumerate(bit):
                    if rad.strip():
                        tw.append((x0, y0 + i * radsteg), rad, font=font, fontsize=storlek)
                slut = y0 + (len(bit) - 1) * radsteg
                y = slut + storlek * 0.6
                kvar = kvar[max_rader:]
                if kvar:
                    y = hojd
    skriv_sida()
    if sidfot:
        grå = (0.4, 0.4, 0.4)
        for i, sd in enumerate(doc, 1):
            t = pymupdf.TextWriter(sd.rect, color=grå)
            t.append((marg, hojd - 36), f"{sidfot} · Sida {i} av {len(doc)}", font=vanlig, fontsize=8)
            t.write_text(sd)
    return doc.tobytes(no_new_id=True)  # samma text ger samma bytes (kontrollsumman för utkast i delegation.py)


def lagrum_text(lagrum):
    """Översätt lagrumskod till fullständig citat."""
    import re
    m = re.match(r"OSL (\d+):(\d+)( st\.(\d+))?", lagrum)
    if not m:
        return lagrum
    kap, par, _, st = m.groups()
    stycke = ""
    if st:
        stycke_map = {"1": "första stycket", "2": "andra stycket", "3": "tredje stycket"}
        stycke = " " + stycke_map.get(st, f"{st} stycket")
    return f"{kap} kap. {par} §{stycke} offentlighets- och sekretesslagen (2009:400)"


RESTEN_KRAVS = "Kryssa i den sista rutan i checklistan: att du har prövat resten av handlingarna."


def begaran_kalla_sekretess(conn, kalla_handling_id, fallback_lagrum=None):
    """Ärv sekretessmarkering och dolda fält från begärans källhandling till beslut, svar och rättelse.
    När källhandlingen skyddar sökandens identitet (t.ex. OSL 23:2 st.2 med avsandare dold) måste svaret
    och rättelsen dölja mottagaren och beslutet/svaret/rättelsen ärva lagrummet så att inget röjs i /sok,
    CSV-export eller diarieutdrag."""
    if not kalla_handling_id:
        return None, None
    k = conn.execute(
        "SELECT sekretess_lagrum, sekretess_falt FROM handling WHERE id = ?",
        (kalla_handling_id,),
    ).fetchone()
    if not k:
        return None, None
    lagrum = json.loads(k["sekretess_lagrum"] or "[]")
    dolda = set(json.loads(k["sekretess_falt"] or "[]"))
    if not lagrum and dolda and fallback_lagrum:
        lagrum = list(fallback_lagrum)
    svar_dolda = ["mottagare"] if "avsandare" in dolda else []
    return (
        json.dumps(lagrum, ensure_ascii=False) if lagrum else None,
        json.dumps(svar_dolda, ensure_ascii=False) if svar_dolda else None,
    )


FORBEHALL_AVSLAG = "Förbehåll kan bara användas när handlingar lämnas ut, inte vid helt avslag."
FORBEHALL_ANONYM = (
    "Utlämnande med förbehåll kräver en känd, namngiven mottagare. En anonym sökande kan inte bindas "
    "av ett förbehåll (10 kap. 14 § OSL). Fyll i sökandens namn på begäran först."
)
FORBEHALL_TEXT_KORT = (
    "Skriv ett tydligt förbehåll som anger hur mottagaren får använda uppgifterna och att de inte får lämnas vidare."
)
FORBEHALL_TEXT_LANG = "Förbehållet är för långt (högst 2 000 tecken)."
FORBEHALL_LAGRUM = "Välj vilket lagrum i OSL som förbehållet grundas på."
FORBEHALL_MOTIVERING = (
    "Skriv skolans överväganden: varför maskning inte räcker och varför förbehållet undanröjer risken för skada eller men."
)
FORBEHALL_INTE_MASKA = "Kryssa i att maskning inte räcker och att utlämnande utan förbehåll innebär risk för skada eller men."
FORBEHALL_UNDANROJER = "Kryssa i att du bedömer att mottagaren följer förbehållet och att det undanröjer risken."
FORBEHALL_LEGITIMATION = "Kryssa i att mottagarens identitet ska kontrolleras vid utlämnandet."
FORBEHALL_ELEVNAMN = (
    "Förbehållet verkar innehålla en elevs namn. Beslutet är en allmän handling – skriv om utan namn "
    "(till exempel \"eleven\" eller \"berörd elev\")."
)
FORBEHALL_FEL_FALT = {
    FORBEHALL_AVSLAG: "forbehall",
    FORBEHALL_ANONYM: "forbehall",
    FORBEHALL_TEXT_KORT: "forbehall",
    FORBEHALL_TEXT_LANG: "forbehall",
    FORBEHALL_ELEVNAMN: "forbehall",
    FORBEHALL_LAGRUM: "forbehall_lagrum",
    FORBEHALL_MOTIVERING: "motivering",
    FORBEHALL_INTE_MASKA: "forbehall_inte_maska",
    FORBEHALL_UNDANROJER: "forbehall_undanrojer",
    FORBEHALL_LEGITIMATION: "forbehall_legitimation",
}


def ar_anonym_sokande(sokande):
    """True när sökanden saknar ett riktigt namn och därför inte kan bindas av ett förbehåll (10 kap. 14 § OSL)."""
    s = (sokande or "").strip().lower()
    return not s or s in ("anonym", "okänd", "okand", "ej angivet", "ingen", "-")



def _gdpr_ersattningar(conn, beg, typ, fil_ids, maskerat, lagrum, motivering, huvudman_namn):
    """Mallvariablerna i beslut_gdpr_registerutdrag (G25): beslutet, skälen och artikel 15-informationen per handling."""
    import json as json_mod
    beslut = {"UTLAMNANDE": "Du får en kopia av de personuppgifter om dig som vi behandlar.",
              "DELVIS_AVSLAG": "Du får en kopia av de personuppgifter om dig som vi behandlar, utom de uppgifter som "
                               "har maskerats.",
              "AVSLAG": "Du får inte ta del av uppgifterna."}[typ]
    skal = ("Du har rätt att få tillgång till dina personuppgifter (artikel 15). Vi har inte funnit något som hindrar "
            "att de lämnas ut.")
    if typ != "UTLAMNANDE":
        skal = (f"Det som inte lämnas ut omfattas av sekretess enligt {', '.join(lagrum_text(l) for l in lagrum)}. "
                "Rätten att få tillgång till personuppgifter gäller inte uppgifter som skolan inte får lämna ut enligt lag "
                "(5 kap. 1 § lagen med kompletterande bestämmelser till EU:s dataskyddsförordning).\n\n"
                f"## Skolans överväganden\n{(motivering or '').strip()}")
    rader = []
    for h in conn.execute(
            f"SELECT DISTINCT h.beskrivning, h.process_kod, h.bevaras_till, p.namn AS process FROM fil f "
            f"JOIN handling h ON h.id = f.handling_id LEFT JOIN process p ON p.kod = h.process_kod "
            f"WHERE f.id IN ({','.join('?' * len(fil_ids))}) ORDER BY h.id", list(fil_ids)):
        sparas = (f"sparas till {h['bevaras_till']}" if h["bevaras_till"] else "bevaras för alltid (arkivlagen)") \
            if h["process_kod"] else "hur länge den sparas är inte bestämt än"
        rader.append(f"- {h['beskrivning'] or 'Handling'}: {h['process'] or 'ärenden i skolan'}, {sparas}.")
    platser = [p for p in json_mod.loads(beg["sokning_platser"] or "[]") if p != "Intygat vid beslutet"]
    from .ui import dso_kontakt
    from .styrdokument import installningar_dso
    dso = dso_kontakt(installningar_dso(conn))
    return {
        "{{gdpr_beslut}}": beslut,
        "{{gdpr_maskerat}}": f"Lämnas inte ut (maskerat): {maskerat}" if maskerat else "",
        "{{gdpr_skal}}": skal,
        "{{gdpr_handlingar}}": "\n".join(rader) or "Inga handlingar lämnas ut.",
        "{{huvudman}}": huvudman_namn or "[uppgift saknas: huvudman – fyll i under Inställningar]",
        "{{sokta_system}}": ", ".join(platser) or "diariet",
        "{{kontaktperson_dso}}": dso or "vårt dataskyddsombud: [uppgift saknas: dataskyddsombud – fyll i under Inställningar]",
    }

def beslut_fatta(conn, store, begaran_id, typ, fil_ids, maskning_ids, lagrum,
                 motivering, user, onskad_form="PA_STALLET", body=None, mall_id=None, extra=None):
    """Fatta beslut om begäran.

    Args:
        conn: sqlite3 connection (kallelsen ansvarar för transaktion)
        store: Store instans
        begaran_id: id till begäran
        typ: UTLAMNANDE, DELVIS_AVSLAG, eller AVSLAG
        fil_ids: list av fil id:er att lämna ut
        maskning_ids: list av godkända maskning id:er
        lagrum: list av lagrum
        motivering: text
        user: dict med 'id', 'namn', 'roll'
        onskad_form: PA_STALLET, PAPPER, EPOST, REKOMMENDERAT, HAMTAS (se ONSKAD_FORMER)

    Returns:
        (beslut_id, avgift_kr)
    """
    import json as json_mod

    from .katalog import LAGRUM

    now = stockholm_now()
    user_id_str = str(user["id"])

    # Validera checklista
    checklista = body.get("checklista", {}) if body else {}
    # Hämta begäran för att se om sökningen redan är intygad
    beg = conn.execute("SELECT * FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not beg:
        raise ValueError("Begäran finns inte.")
    # Beslutet är en allmän handling: en elevs hela namn i skolans överväganden sparas inte (T20, 2026-11-14).
    # Bygger prövningen på vem som begär (12 kap. 1 eller 3 § OSL), sparas beslutet, och sidan varnar (L4).
    if elevnamn_i_text(conn, motivering, bara_hela=True) and not bygger_pa_vem_som_begar(conn, begaran_id, motivering):
        raise ValueError(NAMN_I_BESLUTET)
    from . import leverans
    leverans.kontrollera_fullmakt(conn, begaran_id)  # ombud: fullmakten ska vara kontrollerad före beslutet
    if not checklista.get("andra_system"):
        if not beg["sokning_intygad_at"]:
            raise ValueError("Kryssa i att du har sökt i andra system (e-post, lärplattform, papper).")
    if not checklista.get("lagrum_varje_ruta"):
        raise ValueError("Kryssa i att varje maskning har rätt lagrum.")
    if not checklista.get("resten_lamnas_ut"):
        raise ValueError(RESTEN_KRAVS)


    # Utlämnande med förbehåll (10 kap. 14 § OSL — regler F1–F6, docs/plan/2026-12-03_utlamnande_med_forbehall.md).
    med_forbehall = bool((body or {}).get("med_forbehall"))
    forbehall_text = str((body or {}).get("forbehall") or "").strip() if med_forbehall else ""
    if med_forbehall:
        if not user.get("kan_besluta"):
            raise PermissionError("Bara den som har delegation får besluta om utlämnande med förbehåll (10 kap. 14 § OSL).")
        if typ == "AVSLAG":
            raise ValueError(FORBEHALL_AVSLAG)
        if ar_anonym_sokande(beg["sokande"]):
            raise ValueError(FORBEHALL_ANONYM)
        if len(forbehall_text) < 10:
            raise ValueError(FORBEHALL_TEXT_KORT)
        if len(forbehall_text) > 2000:
            raise ValueError(FORBEHALL_TEXT_LANG)
        if not lagrum or any(l not in LAGRUM for l in lagrum):
            raise ValueError(FORBEHALL_LAGRUM)
        if not (motivering or "").strip():
            raise ValueError(FORBEHALL_MOTIVERING)
        fb_check = (body or {}).get("forbehall_check") or {}
        if not fb_check.get("forbehall_inte_maska"):
            raise ValueError(FORBEHALL_INTE_MASKA)
        if not fb_check.get("forbehall_undanrojer"):
            raise ValueError(FORBEHALL_UNDANROJER)
        if not fb_check.get("forbehall_legitimation"):
            raise ValueError(FORBEHALL_LEGITIMATION)
        if elevnamn_i_text(conn, forbehall_text, bara_hela=True):
            raise ValueError(FORBEHALL_ELEVNAMN)

    # Endast användare med kan_besluta får besluta om maskning/avslag
    if typ != "UTLAMNANDE" or maskning_ids:
        if not user.get("kan_besluta"):
            raise PermissionError("Bara den som har delegation får besluta om maskning eller avslag.")
    # Den som saknar beslutsrätt får inte lämna ut en handling med sekretessmarkering; den ska prövas.
    if not user.get("kan_besluta"):
        for fid in fil_ids:
            f = conn.execute("SELECT h.sekretess_lagrum FROM fil f JOIN handling h ON f.handling_id = h.id WHERE f.id = ?", (fid,)).fetchone()
            if f and f[0] and f[0] != "[]":
                raise PermissionError("En handling har en sekretessmarkering. Den som har beslutsrätt ska pröva den.")

    # Bara handlingar i begäran kan lämnas ut genom beslutet (också när fil_ids kommer från en API-klient).
    fil_ids = [int(x) for x in fil_ids]
    if fil_ids:
        i_begaran = {r[0] for r in conn.execute(
            "SELECT f.id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id WHERE bh.begaran_id = ?",
            (begaran_id,))}
        if any(fid not in i_begaran for fid in fil_ids):
            raise ValueError("En fil hör inte till någon handling i begäran.")
    # Avslag: inget lämnas ut. Handlingarna får aldrig följa med beslutet i länken, och ingen avgift tas ut.
    if typ == "AVSLAG":
        fil_ids, maskning_ids = [], []

    # En maskning i en PDF-kopia hör till originalet: originalet lämnas då ut som maskad PDF-kopia.
    from .pdfkopia import ar_mejl
    kopia_av = {}
    for fid in fil_ids:
        # En bild kan ha två kopior: den första utan text och en sökbar (pdfkopia.pdf_kopia).
        for k in conn.execute("SELECT id FROM fil WHERE harledd_fran = ? AND roll = 'PDF'", (fid,)):
            kopia_av[k[0]] = fid

    # Verifiera maskningar
    maskning_fil_map = {}
    for mid in maskning_ids:
        m = conn.execute("SELECT * FROM maskning WHERE id = ?", (mid,)).fetchone()
        if not m:
            raise ValueError(f"Maskningen {mid} finns inte.")
        if m["status"] != "GODKAND":
            raise ValueError(f"maskning {mid} är inte godkänd")
        if not m["lagrum"] or m["lagrum"] not in LAGRUM:
            raise ValueError(f"maskning {mid} har ogiltigt lagrum")
        # Kontrollera att filen är i fil_ids (eller är PDF-kopian av en av dem)
        if m["fil_id"] not in fil_ids and m["fil_id"] not in kopia_av:
            raise ValueError(f"maskning {mid} tillhör inte någon av filerna")
        maskning_fil_map.setdefault(kopia_av.get(m["fil_id"], m["fil_id"]), []).append(m)

    # Sekretessbelagda uppgifter får inte skickas med e-post, länk eller vanligt brev (se leverans.kanslig_utlamning).
    # Frågan har inget förval: lämnas något ut ur en markerad handling ska beslutsfattaren svara ja eller nej
    # (användaren 2026-10-22: förvalet "nej" lät en utredning om ett barn gå till mamman med e-post).
    # Svaret behövs bara när diariet inte redan ser att utlämnandet är känsligt.
    svar = str((body or {}).get("sekretess_utlamnas", "")).strip().lower()
    sekretess_utlamnas = True if forbehall_text else leverans._ar_ja(svar)
    kanslig = leverans.kanslig_utlamning(
        conn, begaran_id, typ, fil_ids, maskning_ids, sekretess_utlamnas, motivering or "", forbehall=forbehall_text
    )
    if not kanslig and svar not in ("1", "0", "ja", "nej", "true", "false", "on") \
            and leverans.fragan_kravs(conn, begaran_id, typ, fil_ids):
        raise ValueError(leverans.SVAR_KRAVS)
    if kanslig and onskad_form not in leverans.SAKRA_FORMER and not (body or {}).get("onskad_form_vald"):
        # Formen kommer från begäran (till exempel e-post, som personen bad om), inte från ett val i beslutet: byt till den
        # säkra formen utan adress. Registratorn kan välja rekommenderat brev i stället.
        conn.execute("UPDATE begaran SET onskad_form = 'HAMTAS' WHERE id = ?", (begaran_id,))
        logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=user_id_str,
             fore=json.dumps({"onskad_form": onskad_form}), efter=json.dumps({"onskad_form": "HAMTAS"}),
             orsak="Sekretessbelagda uppgifter får inte skickas med e-post eller länk.")
        onskad_form = "HAMTAS"
    leverans.kontrollera_form(onskad_form, kanslig)

    # Skapa maskerade versioner
    omfattning_fil_ids = []
    for fid in fil_ids:
        f = conn.execute("SELECT * FROM fil WHERE id = ?", (fid,)).fetchone()
        if not f:
            raise ValueError(f"Filen {fid} finns inte.")

        if fid in maskning_fil_map:
            # Redact (i PDF-kopian när originalet inte är en PDF)
            from .redact import apply_redactions
            kopia_id = next((m["fil_id"] for m in maskning_fil_map[fid] if m["fil_id"] in kopia_av), None)
            if kopia_id:
                f = conn.execute("SELECT * FROM fil WHERE id = ?", (kopia_id,)).fetchone()
            original_bytes = store.read(f["sha256"])
            rutor = [{"sida": m["sida"] or 0, "x0": m["x0"] or 0, "y0": m["y0"] or 0,
                      "x1": m["x1"] or 600, "y1": m["y1"] or 800,
                      "lagrum": m["lagrum"]} for m in maskning_fil_map[fid]]
            redacted_bytes = apply_redactions(original_bytes, rutor)
            sha = store.write(redacted_bytes)
            conn.execute("""
                INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, harledd_fran, skapad_at)
                VALUES (?, ?, ?, ?, ?, 'MASKERAD', ?, ?)
            """, (f["handling_id"], sha, f["mime"], len(redacted_bytes), f["ursprungsnamn"], fid, now.isoformat()))
            masked_fid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            omfattning_fil_ids.append(masked_fid)
        elif ar_mejl(f["mime"], f["ursprungsnamn"]):
            kopia = conn.execute("SELECT MAX(id) FROM fil WHERE harledd_fran = ? AND roll = 'PDF'", (fid,)).fetchone()[0]
            if not kopia:
                raise ValueError("Mejlet har ingen PDF-kopia, så det kan inte lämnas ut. Ladda om sidan och försök igen.")
            omfattning_fil_ids.append(kopia)
        else:
            omfattning_fil_ids.append(fid)

    # Avgift: räknas enligt 2 § förordning (2026:1760) — 0 kr för PA_STALLET och redan digitala filer via EPOST (K1).
    avgift = 0.0 if onskad_form == "PA_STALLET" else get_avgift(conn, rakna_avgifts_sidor(conn, store, omfattning_fil_ids, onskad_form))

    # Skapa beslutsdokument från mall
    from .katalog import ladda_mallar
    mallar = ladda_mallar()
    
    # Välj mall: särskild mall för förbehåll (F5), annars lagrumsmall eller allmän mall.
    # G25 (genomgång 2026-12-05): en begäran om registerutdrag fick TF-beslutet. Nu en egen mall med informationen
    # i artikel 15.1 a–h och 15.2. Vad som lämnas ut prövas ändå enligt OSL (5 kap. 1 § dataskyddslagen).
    gdpr = conn.execute("SELECT typ FROM arende WHERE id = ?", (beg["arende_id"],)).fetchone()[0] == "BEGARAN_GDPR"
    if mall_id:
        pass
    elif gdpr and not forbehall_text:
        mall_id = "beslut_gdpr_registerutdrag"
    elif forbehall_text:
        mall_id = "beslut_utlamnande_forbehall"
    elif typ == "UTLAMNANDE":
        mall_id = "beslut_utlamnande_helt"
    elif typ == "AVSLAG":
        mall_id = "beslut_avslag_helt"
    else:
        mall_id = "beslut_delvis_avslag"
        if len(lagrum) == 1:
            nyckel = lagrum[0].lower().replace(" st.", "_st").replace(" ", "_").replace(":", "_")
            if nyckel in ("osl_39_1", "osl_39_3"):
                nyckel = "osl_39"
            if f"beslut_delvis_avslag_{nyckel}" in mallar:
                mall_id = f"beslut_delvis_avslag_{nyckel}"

    mall = mallar.get(mall_id, {})
    mall_text = mall.get("text", "")
    
    # Hämta ärende
    arende = conn.execute("SELECT * FROM arende WHERE id = ?", (beg["arende_id"],)).fetchone()
    
    # Fyll i variabler
    # Namnet om personen har uppgett det, annars kontakten (granskningen av utgående texter 2026-11-12).
    # Aldrig adressen: beslutet är en allmän handling, och en anonym persons e-post pekar ofta ut hen (T17, 2026-11-14).
    sokande = (beg["sokande"] or "").strip() or "anonym"
    
    # Hämta beskrivningar för filerna
    utlamnas_parts, bilaga_nr = {}, {}
    for fid in fil_ids:
        f_row = conn.execute("SELECT h.id, h.beskrivning, f.roll FROM fil f JOIN handling h ON f.handling_id = h.id WHERE f.id = ?", (fid,)).fetchone()
        if f_row:
            namn, antal = utlamnas_parts.get(f_row[0], (f_row[1], 0))
            if f_row[2] == "BILAGA":
                antal += 1
                bilaga_nr[fid] = antal
            utlamnas_parts[f_row[0]] = (namn, antal)
    utlamnas = ", ".join(namn + (f" (med {antal} {'bilaga' if antal == 1 else 'bilagor'})" if antal else "")
                         for namn, antal in utlamnas_parts.values() if namn)
    
    # Maskerade uppgifter
    maskerat_parts = []
    for mid in maskning_ids:
        m = conn.execute("SELECT h.beskrivning, m.sida, m.lagrum, m.fil_id FROM maskning m JOIN fil f ON m.fil_id = f.id "
                         "JOIN handling h ON h.id = f.handling_id WHERE m.id = ?", (mid,)).fetchone()
        if m:
            beskr, sida, lagrum_m, m_fil = m
            nr = bilaga_nr.get(kopia_av.get(m_fil, m_fil))
            maskerat_parts.append(f"{beskr or 'Handling'}{f', bilaga {nr}' if nr else ''}, sida {(sida or 0) + 1}: {lagrum_m}")
    # Diarieutdraget: det som står som [sekretess] lämnas inte ut (L1). Prövningens motivering säger vad och varför.
    utdrag = diarieutdrag_i_begaran(conn, begaran_id)
    for fid in fil_ids if utdrag else ():
        u = conn.execute("SELECT h.id, h.beskrivning, bh.motivering FROM fil f JOIN handling h ON h.id = f.handling_id "
                         "JOIN begaran_handling bh ON bh.handling_id = h.id AND bh.begaran_id = ? "
                         "WHERE f.id = ? AND bh.status = 'DELVIS'", (begaran_id, fid)).fetchone()
        if u and u["id"] in utdrag and (u["motivering"] or "").startswith(UTDRAG_DOLT):
            maskerat_parts.append(f"{u['beskrivning']}: {u['motivering'][len(UTDRAG_DOLT):].rstrip('.')}")
    maskerat = "; ".join(maskerat_parts) if maskerat_parts else ""
    
    # Hämta installningar för huvudman
    huvudman_namn = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'").fetchone()
    huvudman_namn = huvudman_namn["varde"] if huvudman_namn else None
    huvudman_post = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_postadress'").fetchone()
    huvudman_post = huvudman_post["varde"] if huvudman_post else None
    huvudman_epost = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_epost'").fetchone()
    huvudman_epost = huvudman_epost["varde"] if huvudman_epost else None
    
    # Delegationsbeslut
    delegation = conn.execute("SELECT delegation_ref FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
    delegation_ref = delegation["delegation_ref"] if delegation and delegation["delegation_ref"] else None
    
    # Bygg besvärshänvisning
    # G50: ett beslut om registerutdrag kan inte överklagas när skolan är en enskild huvudman (7 kap. 2 § dataskyddslagen
    # gäller bara myndigheter). Beslutet säger IMY och allmän domstol (artikel 12.4). Beslut av användaren 2026-12-06.
    besvarshanvisning = mallar.get("besvarshanvisning_gdpr" if gdpr else "besvarshanvisning", {}).get("text", "")
    besvarshanvisning = re.sub(r"^# ", "## ", besvarshanvisning.strip(), flags=re.M)  # underrubrik i beslutet
    besvarshanvisning = besvarshanvisning.replace("{{huvudman}}", huvudman_namn or "[uppgift saknas: huvudman – fyll i under Inställningar]")
    besvarshanvisning = besvarshanvisning.replace("{{postadress}}", huvudman_post or "[uppgift saknas: postadress – fyll i under Inställningar]")
    besvarshanvisning = besvarshanvisning.replace("{{epost}}", huvudman_epost or "[uppgift saknas: epost – fyll i under Inställningar]")
    besvarshanvisning = besvarshanvisning.replace("{{kammarratt}}", kammarratt(conn))
    if arende_nr_ := conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (beg["arende_id"],)).fetchone():
        besvarshanvisning = besvarshanvisning.replace("(ärendenummer)", f"(ärende {arende_nr_[0]})")
    
    # Fyll i mallvariabler
    ersattningar = {
        "{{diarienummer}}": arende["arende_nr"] if arende else "[saknas]",
        "{{sokande_eller_anonym}}": sokande,
        "{{begaran_datum}}": beg["mottagen_at"][:10],
        "{{begarda_handlingar}}": begarda_text(conn, begaran_id, beg["begaran_text"], motivering),
        "{{utlamnas}}": utlamnas,
        "{{maskerat}}": maskerat,
        "{{forbehall}}": forbehall_text,
        # Skolans överväganden skrivs av beslutsfattaren i beslutsformuläret och sparas i beslut.motivering.
        "{{skolans_overvaganden}}": (motivering or "").strip(),
        "{{skadeprovning}}": motivering or "",
        "{{beslutsfattare}}": user["namn"],
        "{{beslutsdatum}}": now.strftime("%Y-%m-%d"),
        "{{lagrum}}": ", ".join(lagrum_text(l) for l in lagrum) if lagrum else "",
        "{{besvarshanvisning}}": "" if gdpr and typ == "UTLAMNANDE" else (
            (avgift_rad(conn, avgift, arende["arende_nr"] if arende else None) + "\n\n" + besvarshanvisning).strip()
            if onskad_form != "PA_STALLET" and avgift
            else besvarshanvisning
        ),
        **(_gdpr_ersattningar(conn, beg, typ, fil_ids, maskerat, lagrum, motivering, huvudman_namn)
           if mall_id == "beslut_gdpr_registerutdrag" else {}),
        "{{utlamningssatt}}": {"PA_STALLET": "på plats", "PAPPER": "per post", "EPOST": "per e-post",
                              "REKOMMENDERAT": "med rekommenderat brev", "HAMTAS": "genom att du hämtar dem personligen"
                              }.get(onskad_form, "på plats"),
        **(extra or {}),
    }
    
    doc_text = mall_text
    har_besvar = "{{besvarshanvisning}}" in mall_text
    for var, val in ersattningar.items():
        doc_text = doc_text.replace(var, val)
    # F5: kombineras förbehåll med maskning (DELVIS_AVSLAG) redovisas det som maskats under ## Beslut.
    if forbehall_text and maskerat and "Lämnas inte ut (maskerat):" not in doc_text:
        rad_ut = f"Lämnas ut: {utlamnas}"
        if rad_ut in doc_text:
            doc_text = doc_text.replace(rad_ut, f"{rad_ut}\n\nLämnas inte ut (maskerat): {maskerat}", 1)
    # Uppgifter med sekretess lämnas ut till den det gäller eller till vårdnadshavaren (L4, L5): skälet säger det, och
    # beslutsfattarens överväganden står med. Förut stod "inte funnit något hinder" (B10 i genomgången 2026-11-15).
    if typ == "UTLAMNANDE" and sekretess_utlamnas and bygger_pa_vem_som_begar(conn, begaran_id, motivering):
        doc_text = doc_text.replace(UTLAMNANDE_SKAL, utlamnande_till_den_det_galler(conn, begaran_id, lagrum, motivering))
    
    # Hantera saknade uppgifter
    if not delegation_ref:
        doc_text = doc_text.replace("{{delegationsbeslut_ref}}", "[uppgift saknas: delegationsbeslut – fyll i under Inställningar]")
    else:
        from .delegation import ref_text
        delegation_ref = ref_text(conn, delegation_ref)  # diarienumret i stället för "(handling N)" (2026-11-12)
        doc_text = doc_text.replace("{{delegationsbeslut_ref}}", delegation_ref)
    
    # Avgift: för mallar utan {{besvarshanvisning}} (t.ex. helt utlämnande) läggs avgiften till i slutet.
    if onskad_form != "PA_STALLET" and avgift and not har_besvar:
        avgift_text = avgift_rad(conn, avgift, arende["arende_nr"] if arende else None)
        if avgift_text:
            doc_text = doc_text.rstrip() + "\n\n" + avgift_text
    
    
    pdf_bytes = pdf_fran_markdown(doc_text)
    sha = store.write(pdf_bytes)
    beslut_rubrik = "Beslut – registerutdrag" if gdpr else "Beslut – begäran om allmän handling"

    # Skapa handling för beslutsdokumentet. Ärver sekretess från begärans källhandling om den
    # skyddar sökandens identitet eller begärans innehåll (så att beslutet inte röjer namn i /sok eller diarieutdrag).
    # Process 1.2 + handlingstyp efter utfall (K2, beslut av användaren 2026-12-06): bifall/GDPR 7 år, avslag/maskning Bevaras.
    kalla_lagrum, kalla_falt = begaran_kalla_sekretess(conn, beg["kalla_handling_id"], fallback_lagrum=lagrum)
    beslut_proc = "1.2"
    if gdpr:
        beslut_ihp_typ = "Registerutdrag och begäranden enligt GDPR"
    elif typ in ("DELVIS_AVSLAG", "AVSLAG", "FORBEHALL"):
        beslut_ihp_typ = "Avslag, maskningsbeslut och överklaganden (begäran om allmän handling)"
    else:
        beslut_ihp_typ = "Begäran om allmän handling – bifall och rutinutlämnande"
    beslut_bevaras = berakna_bevaras_till(conn, beslut_proc, now.isoformat(), beslut_ihp_typ)
    conn.execute("""
        INSERT INTO handling (riktning, allman_status, upprattad_at, beskrivning,
            arende_id, process_kod, handlingstyp, bevaras_till, avsandare, sekretess_lagrum, sekretess_falt,
            granskad_av, granskad_at)
        VALUES ('UPPRATTAD', 'ALLMAN', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (now.isoformat(), beslut_rubrik, beg["arende_id"], beslut_proc, beslut_ihp_typ,
          beslut_bevaras,
          # Skolan skrev beslutet själv, och beslutsfattaren har granskat det: det ska inte vänta i Att granska.
          # granskad_av är namnet, inte numret (X21, 2026-11-13; db.py rättar gamla rader).
          f"{huvudman_namn or 'Skolan'} ({user['namn']})", kalla_lagrum, kalla_falt,
          user.get("namn") or user_id_str, now.isoformat()))
    beslut_handling_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    conn.execute("""
        INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at)
        VALUES (?, ?, 'application/pdf', ?, 'beslut.pdf', 'BESLUT', ?, ?)
    """, (beslut_handling_id, sha, len(pdf_bytes), doc_text, now.isoformat()))
    beslut_fil_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    fts_uppdatera(conn, beslut_handling_id, beslut_rubrik)

    # Räkna handlingar som lagts till efter sökningen
    sokning_at = beg["sokning_intygad_at"] or now.isoformat()
    tillagda_efter = 0
    if beg["sokning_intygad_at"]:
        tillagda_efter = conn.execute(
            "SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = ? AND tillagd_at > ?",
            (begaran_id, beg["sokning_intygad_at"])).fetchone()[0]
    
    # Bygg sökintyg-info för beslutet
    sokning_info = {"av": user["namn"], "at": beg["sokning_intygad_at"] or now.isoformat(), "platser": [], "tillagda_efter": tillagda_efter}
    if beg["sokning_intygad_av"]:
        anv = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (beg["sokning_intygad_av"],)).fetchone()
        if anv:
            sokning_info["av"] = anv["namn"]
    if beg["sokning_platser"]:
        sokning_info["platser"] = json_mod.loads(beg["sokning_platser"])
    
    # Skapa beslut
    omfattning_obj = {
        "fil_ids": omfattning_fil_ids,
        "maskning_ids": maskning_ids,
        "sokning": sokning_info,
        "sekretess_utlamnas": sekretess_utlamnas,
    }
    if forbehall_text:
        omfattning_obj["forbehall"] = forbehall_text
        omfattning_obj["forbehall_bekraftad"] = True
    conn.execute("""
        INSERT INTO beslut (arende_id, typ, omfattning, lagrum, motivering,
            beslutsfattare, beslutat_at, dokument_fil_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        beg["arende_id"], typ,
        json_mod.dumps(omfattning_obj, ensure_ascii=False),
        json_mod.dumps(lagrum),
        motivering,
        user_id_str,
        now.isoformat(),
        beslut_fil_id
    ))
    bid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    # Spara sökintyg om det inte redan finns (beslutsfattaren intygade vid beslutet)
    if not beg["sokning_intygad_at"]:
        # Kontrollera att användaren finns i databasen (FK-kontroll)
        anv = conn.execute("SELECT id FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
        if anv:
            conn.execute("UPDATE begaran SET sokning_intygad_av = ?, sokning_intygad_at = ?, sokning_platser = ? WHERE id = ?",
                         (user["id"], now.isoformat(), json_mod.dumps(["Intygat vid beslutet"]), begaran_id))
        else:
            # Användaren finns inte i databasen (t.ex. test) – spara bara tid och platser
            conn.execute("UPDATE begaran SET sokning_intygad_at = ?, sokning_platser = ? WHERE id = ?",
                         (now.isoformat(), json_mod.dumps(["Intygat vid beslutet"]), begaran_id))
    
    # Uppdatera begäran
    conn.execute("UPDATE begaran SET status = 'BESLUTAD', avgift_kr = ? WHERE id = ?",
                 (avgift, begaran_id))

    # Logga (inga personnamn i auditloggen)
    efter_logg = {"typ": typ}
    if forbehall_text:
        efter_logg["forbehall"] = True
        efter_logg["lagrum"] = lagrum
    logg(conn, "ANVANDARE", "DECIDE", "beslut", bid,
         efter=json_mod.dumps(efter_logg, ensure_ascii=False),
         orsak=motivering,
         aktor_id=user_id_str)

    return bid, avgift


def avgiftsbeslut_skapa(conn, store, begaran_id, aktor, motivering="", belopp=None):
    """Skapa ett särskilt skriftligt beslut om avgift (4 § förordning 2026:1760, K3).
    Överklagas till Skatteverket inom 3 veckor. Sparas som upprättad handling i ärendet och som beslut (typ='AVGIFT')."""
    from .intake import ingest
    from .katalog import ladda_mallar
    from . import delegation as deleg_mod

    beg = conn.execute("SELECT * FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not beg:
        raise LookupError("Begäran finns inte.")
    beg = dict(beg)
    avg = float(belopp) if belopp is not None else beg.get("avgift_kr")
    if avg is None or avg <= 0:
        raise ValueError("Begäran har ingen fastställd avgift att fatta beslut om.")
    arende = conn.execute("SELECT id, arende_nr, rubrik FROM arende WHERE id = ?", (beg["arende_id"],)).fetchone()
    arende_nr = arende["arende_nr"] if arende else f"Begäran {begaran_id}"

    anv_id = aktor[1] if aktor and len(aktor) > 1 else None
    anv = conn.execute("SELECT id, namn, delegation_ref FROM anvandare WHERE id = ?", (anv_id,)).fetchone() if str(anv_id or "").isdecimal() else None
    beslutsfattare_namn = anv["namn"] if anv else str(anv_id or "Beslutsfattare")
    deleg_raw = (anv["delegation_ref"] if anv else None) or None
    deleg_ref = deleg_mod.ref_text(conn, deleg_raw) if deleg_raw else "styrelsens delegationsordning"

    inst = {r[0]: r[1] for r in conn.execute("SELECT nyckel, varde FROM installning WHERE nyckel IN ('huvudman_namn', 'huvudman_adress', 'huvudman_epost')")}
    hand_rader = conn.execute(
        "SELECT h.lopnr, h.beskrivning FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
        "WHERE bh.begaran_id = ? AND bh.status != 'SEKRETESS' ORDER BY h.id", (begaran_id,)
    ).fetchall()
    begarda_str = ", ".join(r["beskrivning"] or r["lopnr"] or "" for r in hand_rader if r["beskrivning"] or r["lopnr"]) or "Begärda handlingar"

    now = stockholm_now()
    belopp_str = f"{avg:.2f} kr".replace(".", ",")
    berakning = (motivering or "").strip() or "Beräknad enligt förordning (2026:1760) och 15–17 §§ avgiftsförordningen (1992:191)."
    mall_text = ladda_mallar()["beslut_avgift"]["text"]
    ersatt = {
        "{{diarienummer}}": arende_nr,
        "{{sokande_eller_anonym}}": (beg.get("sokande") or "").strip() or "Anonym sökande",
        "{{begaran_datum}}": (beg.get("mottagen_at") or now.isoformat())[:10],
        "{{begarda_handlingar}}": begarda_str,
        "{{avgift_belopp}}": belopp_str,
        "{{berakning}}": berakning,
        "{{beslutsfattare}}": beslutsfattare_namn,
        "{{delegationsbeslut_ref}}": deleg_ref,
        "{{beslutsdatum}}": now.date().isoformat(),
        "{{huvudman}}": inst.get("huvudman_namn") or "Skolan",
        "{{postadress}}": inst.get("huvudman_adress") or "",
        "{{epost}}": inst.get("huvudman_epost") or "",
    }
    doc_text = mall_text
    for k, v in ersatt.items():
        doc_text = doc_text.replace(k, v)

    pdf_bytes = pdf_fran_markdown(doc_text)
    beskr = f"Särskilt beslut om avgift – ärende {arende_nr}"
    proc, htyp = "1.2", "Avslag, maskningsbeslut och överklaganden (begäran om allmän handling)"
    hid = ingest(conn, store, pdf_bytes, f"avgiftsbeslut_{arende_nr}.pdf", "application/pdf", aktor=aktor)
    handling_koppla(conn, hid, beg["arende_id"], aktor=aktor)
    fil_id = conn.execute("SELECT id FROM fil WHERE handling_id = ? ORDER BY id LIMIT 1", (hid,)).fetchone()[0]
    with conn:
        conn.execute(
            "UPDATE handling SET riktning = 'UPPRATTAD', allman_status = 'ALLMAN', kanal = 'EGEN', inkom_at = NULL, "
            "upprattad_at = ?, avsandare = ?, beskrivning = ?, process_kod = ?, handlingstyp = ?, bevaras_till = ?, "
            "granskad_av = ?, granskad_at = ?, datum_osaker = 0 WHERE id = ?",
            (now.isoformat(), inst.get("huvudman_namn") or "Skolan", beskr, proc, htyp,
             berakna_bevaras_till(conn, proc, now.isoformat(), htyp), beslutsfattare_namn, now.isoformat(), hid),
        )
        fts_uppdatera(conn, hid, beskr)
        bid = conn.execute(
            "INSERT INTO beslut (arende_id, typ, omfattning, lagrum, motivering, beslutsfattare, beslutat_at, dokument_fil_id) "
            "VALUES (?, 'AVGIFT', ?, ?, ?, ?, ?, ?)",
            (beg["arende_id"], json.dumps({"avgift_kr": avg, "handling_id": hid}, ensure_ascii=False),
             json.dumps(["4 § förordning (2026:1760)"], ensure_ascii=False), berakning,
             str(anv_id or beslutsfattare_namn), now.isoformat(), fil_id),
        ).lastrowid
        logg(conn, aktor[0], "CREATE", "beslut", bid,
             efter=json.dumps({"typ": "AVGIFT", "arende_id": beg["arende_id"], "avgift_kr": avg, "handling_id": hid}, ensure_ascii=False),
             kanal="begaran", aktor_id=anv_id)
    return {"beslut_id": bid, "handling_id": hid, "avgift_kr": avg}


def begaran_inga_handlingar(conn, store, begaran_id, user, sokta="", beslut=False, svar=""):
    """Inga handlingar finns. Utan beslut: svaret sparas som utkast i ärendet. Den som skrev det skickar det själv
    (ingen andra kontroll, beslut av användaren 2026-11-12, regel M1), eller någon fattar beslut om avslag.
    Med beslut: ett beslut om avslag skrivs från mallen "handlingen finns inte", och begäran går till steget Skicka."""
    beg = conn.execute("SELECT b.status, b.kontroll_notering, a.typ FROM begaran b "
                       "LEFT JOIN arende a ON a.id = b.arende_id WHERE b.id = ?", (begaran_id,)).fetchone()
    if not beg:
        raise ValueError("Begäran finns inte.")
    if beg["status"] != "NY":
        raise ValueError("Begäran är redan prövad.")
    if conn.execute("SELECT 1 FROM begaran_handling WHERE begaran_id = ?", (begaran_id,)).fetchone():
        raise ValueError("Listan har handlingar. Ta bort dem först, eller pröva dem.")
    sokta = (sokta or "").strip()[:1000]
    now = stockholm_now()
    uid = str(user["id"])
    with conn:
        if sokta:
            # Var hen har letat: fältet är förifyllt med det som redan står i noteringen (AI-stödets sökning).
            conn.execute("UPDATE begaran SET kontroll_notering = ? WHERE id = ?", (sokta, begaran_id))
        if beslut:
            typ = conn.execute("SELECT a.typ FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = ?",
                               (begaran_id,)).fetchone()
            if typ and typ[0] == "BEGARAN_GDPR":
                raise ValueError("En begäran enligt GDPR får inget beslut om avslag enligt tryckfrihetsförordningen.")
            if not user.get("kan_besluta"):
                raise PermissionError("Bara den som har delegation får besluta om avslag.")
            # Platserna står som personen skrev dem i fältet Var har du letat? (förifyllt). Förut lades fältet till
            # efter diariets standardtext, så att platserna stod två gånger (granskning av användaren 2026-11-12).
            text = utan_sokord(", ".join(x.strip() for x in sokta.splitlines() if x.strip()))
            if not text:
                from .ui import sokta_system_text
                hel = conn.execute("SELECT * FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
                text = sokta_system_text(hel, med_sokord=False)
            # Skolans överväganden upprepar inte skälen (granskningen 2026-11-12).
            beslut_fatta(conn, store, begaran_id, "AVSLAG", [], [], [],
                         "Begäran gäller en handling som vi inte har. Därför finns det ingen sekretess att pröva.", user,
                         body={"checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}},
                         mall_id="beslut_avslag_finns_ej", extra={"{{sokta_system}}": text})
            kommentar = "Inga handlingar finns. Beslut om avslag är fattat."
        else:
            # Spara svaret utan beslut (användaren 2026-10-20): svaret sparas som utkast och begäran står kvar i NY
            # tills svaret är skickat. Den som skrev det skickar det själv (regel M1, 2026-11-12).
            svar = utan_sokord((svar or "").strip())
            if not svar:
                raise ValueError("Skriv svaret till personen.")
            if len(svar) > 20000:
                raise ValueError("Svaret är för långt.")
            conn.execute("UPDATE begaran SET svar_utkast = ?, ingar_av = ? WHERE id = ?",
                         (svar, user["id"], begaran_id))
            logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id,
                 efter=json.dumps({"status": beg["status"], "svar_sparat": True, "inga_handlingar": True}), aktor_id=uid)
            kommentar = ("Inga personuppgifter finns. Svaret är sparat." if beg["typ"] == "BEGARAN_GDPR"
                         else "Inga handlingar finns. Svaret är sparat.")
        conn.execute("INSERT INTO begaran_kommentar (begaran_id, anvandare_id, text, skapad_at) VALUES (?, ?, ?, ?)",
                     (begaran_id, user["id"], kommentar + (f" Har letat här: {sokta}" if sokta else ""), now.isoformat()))


def expediera(conn, begaran_id, user):
    """Expediera begäran. Med ombud ska fullmakten vara kontrollerad, och leveransen för personens form ska vara registrerad
    (rekommenderat brev eller legitimationskontroll): ValueError annars."""
    from . import leverans
    leverans.kontrollera_fullmakt(conn, begaran_id)
    leverans.kontrollera_leverans(conn, begaran_id)
    now = stockholm_now()
    user_id_str = str(user["id"])

    with conn:
        conn.execute("UPDATE begaran SET status = 'EXPEDIERAD', expedierad_at = ? WHERE id = ?",
                     (now.isoformat(), begaran_id))
        logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id,
             efter=json.dumps({"status": "EXPEDIERAD"}),
             aktor_id=user_id_str)


def arende_andra(conn, arende_id, rubrik=None, aktor=("SYSTEM", None), typ=None, omrade=None):
    """Ändra ärendets rubrik och typ (till exempel en rubrik som blev fel). Returnerar de ändrade fälten.
    En begäran byter inte typ här: den är en begäran tills den makuleras.

    Ärendet har ingen egen process att välja (användaren 2026-11-10): det är en struktur, och tiden kommer från
    handlingarna (arende_gallringstid). Byter ärendet typ räknas tiden om, eftersom typen kan ha ett golv (B1)."""
    a = conn.execute("SELECT * FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if not a:
        raise LookupError("arende")
    nya = {}
    if rubrik is not None:
        rubrik = " ".join(str(rubrik).split())
        if not rubrik:
            raise ValueError("Skriv en rubrik för ärendet.")
        fel = validate_beskrivning(rubrik)
        if fel:
            raise ValueError("rubrik ogiltig: " + "; ".join(fel))
        if rubrik != a["rubrik"]:
            nya["rubrik"] = rubrik
    if typ is not None and str(typ) != a["typ"]:
        if a["typ"] not in ARENDE_TYPER or str(typ) not in ARENDE_TYPER:
            raise ValueError("Välj en typ i listan. En begäran byter inte typ.")
        from . import klagomal
        if a["typ"] == klagomal.TYP and klagomal.paborjat(conn, arende_id):
            raise ValueError("Klagomålet har börjat hanteras. Då byter ärendet inte typ.")
        nya["typ"] = str(typ)
    # K11: vad ett klagomål gäller. Tomt tar bort valet.
    if omrade is not None and nya.get("typ", a["typ"]) in KLAGOMAL_TYPER:
        omrade = str(omrade).strip() or None
        if omrade and omrade not in OMRADEN:
            raise ValueError("omrade: Välj vad klagomålet gäller i listan.")
        if omrade != a["omrade"]:
            nya["omrade"] = omrade
    if "typ" in nya and nya["typ"] not in KLAGOMAL_TYPER and a["omrade"]:
        nya["omrade"] = None  # ett område har bara ett klagomål (K11, granskningen 2026-11-18, F10)
    if not nya:
        return {}
    with conn:
        conn.execute("UPDATE arende SET " + ", ".join(f"{k} = ?" for k in nya) + " WHERE id = ?", (*nya.values(), arende_id))
        logg(conn, aktor[0], "UPDATE", "arende", arende_id,
             fore=json.dumps({k: a[k] for k in nya}, ensure_ascii=False), efter=json.dumps(nya, ensure_ascii=False),
             kanal="arende_andra", aktor_id=aktor[1])
        if "typ" in nya:
            arende_bevaras_till_uppdatera(conn, arende_id)
        if a["typ"] == "KLAGOMAL_SKOLA" and "typ" in nya:
            _klagomal_inte_till_skolan(conn, arende_id, nya["typ"], a["tilldelad_id"], aktor)
        if a["typ"] == "KLAGOMAL" and "typ" in nya:
            # Styrelsens notis om det nya klagomålet gäller inte längre: länken ger 404 för styrelsen (K10, F1).
            conn.execute("UPDATE notis SET lest = 1 WHERE skal = 'klagomal_nytt' AND lank = ? AND lest = 0",
                         (f"/klagomal/{arende_id}",))
    if nya.get("typ") == "KLAGOMAL":
        from . import klagomal
        fanns = conn.execute("SELECT 1 FROM klagomal WHERE arende_id = ?", (arende_id,)).fetchone()
        klagomal.oppna(conn, arende_id, aktor=aktor)  # processen finns direkt, inte först när någon öppnar sidan
        if fanns:
            # Processen fanns från förut (typen byttes fram och tillbaka): styrelsen får veta det igen (K10, F1).
            klagomal.till_styrelsen(conn, arende_id, "klagomal_nytt", "Ett klagomål till huvudman har kommit in")
    if nya.get("typ") == "KLAGOMAL_SKOLA":
        with conn:
            _klagomal_till_skolan(conn, arende_id, stockholm_now(), aktor)
    if nya.get("typ") == "GDPR_RADERING":
        from . import gdpr_radering
        with conn:
            gdpr_radering.initiera_arende(conn, arende_id, stockholm_now(), aktor)
    return nya


# ============================================================
# Deltagare och uppgifter i ärendet (elevärendemodulen, plan: docs/plan/2026-10-21_elevarende.md)
# ============================================================

DELTAGAR_ROLLER = {"ELEV": "Elev", "VARDNADSHAVARE": "Vårdnadshavare", "PERSONAL": "Personal",
                   "MOTPART": "Motpart", "ENHET": "Enhet", "KLASS": "Klass"}
# Elevens (eller personalens) del i händelsen (användaren 2026-11-02, ärende 2026-0021: två elever som knuffade blev
# var sitt "utsatt"-ärende). Tomt betyder den det gäller. Bara den det gäller får ett eget elevärende; de andra står med
# i ärendet med sin del.
DEL_ROLLER = {"UTSATT": "Utsatt", "UTOVARE": "Utsatte någon", "ANNAN": "Såg det eller var med"}
# MED: personen är med i händelsen, men ingen har sagt vilken del hen hade. Anmälaren väljer inte delen (användaren
# 2026-11-02: "ytterligare information som kommer att göra det svårare att anmäla"). När anmälan nämner flera elever
# står de först med i samma ärende (MED); AI-stödet sätter delen när det sorterar anmälan (eht.anmal_delar), annars
# står de bara med. En elev som är MED räknas som ärendets elev tills delen är känd.
MED = "MED"
# SQL: ärendets egen elev (den det gäller), inte de andra eleverna i händelsen.
ARENDETS_ELEV = "roll = 'ELEV' AND COALESCE(del_roll, 'UTSATT') IN ('UTSATT', 'MED')"


def del_text(del_roll, typ=None):
    """Delen i händelsen i text. Utsatt heter "Den det gäller" när ärendet inte är en kränkning (oro, frånvaro)."""
    if del_roll == MED:
        return ""
    if not del_roll or del_roll == "UTSATT":
        return "Utsatt" if typ in (None, "KRANKNING") else "Den det gäller"
    return DEL_ROLLER.get(del_roll, del_roll)


class ArendeStangt(ValueError):
    """Ärendet är avslutat: deltagare och uppgifter ändras inte längre (vägarna svarar 409)."""


def _oppet_arende(conn, arende_id):
    """Ärendets typ, om ärendet finns och är öppet."""
    a = conn.execute("SELECT status, typ FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if not a:
        raise LookupError("arende")
    if a["status"] == "AVSLUTAD":
        raise ArendeStangt("Ärendet är avslutat. Öppna det igen innan du ändrar det.")
    return a["typ"]


def _ansvar_hinder(roller, typ):
    """Varför personen inte kan ansvara för ett ärende av typen, eller None (R4, E6). Alla roller kontot har
    räknas (granskningen 2026-12-17, M3)."""
    roller = {roller} if isinstance(roller, str) else set(roller)
    if typ in ELEVARENDE_TYPER:
        if any(r in ELEVARENDE_ROLLER for r in roller):
            return None
        if roller == {"REVISOR"}:
            return "Revisorn kan inte ansvara för ett ärende eller en uppgift."
        return "Ett elevärende sköts av elevhälsoteamet och rektorn. Välj någon av dem."
    if any(r not in ("REVISOR", "EHT") for r in roller):
        return None
    if "REVISOR" in roller and "EHT" not in roller:
        return "Revisorn kan inte ansvara för ett ärende eller en uppgift."
    return "Elevhälsoteamet arbetar bara med elevärenden."


def _kan_ansvara(conn, anvandar_id, vad="uppgiften", typ=None):
    """R4 och E6: den som ansvarar finns, är aktiv, är inte revisorn, och i ett elevärende hör hen till
    elevhälsoteamet eller är rektorn."""
    from .auth import anvandarens_roller
    try:
        anvandar_id = int(str(anvandar_id).strip())
    except (TypeError, ValueError):
        raise ValueError(f"Välj vem som ska göra {vad}.")
    u = conn.execute("SELECT roll, aktiv FROM anvandare WHERE id = ?", (anvandar_id,)).fetchone()
    if not u:
        raise ValueError(f"Den som ska göra {vad} finns inte.")
    if not u["aktiv"]:
        raise ValueError(f"Den som ska göra {vad} är avstängd.")
    hinder = _ansvar_hinder(anvandarens_roller(conn, anvandar_id, u["roll"]), typ)
    if hinder:
        raise ValueError(hinder)
    return anvandar_id



# ---------- Skyddade personuppgifter (användaren 2026-10-23) ----------
# En tyst flagga på personen: ja eller nej. Den säger "var försiktig", inte varför. Den syns för registratorn,
# rektorn, elevhälsan och systemadministratören, och bara där den behövs: på Elevkortet och när något ska lämnas ut.
# Revisorn och chatten ser den aldrig. Flaggan gör att systemet agerar själv: rektorn (den som har delegation) prövar
# utlämnandet, handlingen syns inte i det öppna diariet utan ett beslut, och vårdnadshavare föreslås inte automatiskt.
SKYDD_ROLLER = ("ADMIN", "BESLUTSFATTARE", "EHT")  # systemadministratören har roll ADMIN här (auth._med_roll)
SKYDD_TEXT = ("Särskild prövning: en person i handlingarna har skyddade personuppgifter. Lämna inte ut uppgifter som "
              "visar var personen bor eller finns, till exempel adress, skola, klass, ort eller tider (OSL 21 kap. 3 § "
              "och 3 a §). Den som har delegation prövar och beslutar.")


# Vad flaggan gör och vad man behöver tänka på, per sida (användaren 2026-10-23: "visa meddelanden om varför vissa saker
# görs på ett visst sätt ... så att man förstår varför och vad man behöver tänka på"). Säger aldrig vem.
SKYDD_TANK_PA = ("Skriv aldrig adress, ort, skola, klass eller tider som visar var personen bor eller finns, varken i en "
                 "beskrivning, en rubrik eller ett svar.",
                 "Bekräfta aldrig för någon utanför skolan att personen går här. Hotet kan komma från en närstående.")
SKYDD_TEXTER = {
    "diariet": ("Handlingarna visas inte i det öppna diariet förrän den som har delegation har prövat dem.",
                "Ett utlämnande prövas och beslutas av den som har delegation, också när inget ska maskas."),
    "begaran": ("Den som har delegation prövar och beslutar, också när inget ska maskas.",
                "Pröva särskilt uppgifter som visar var personen bor eller finns (OSL 21 kap. 3 § och 3 a §)."),
    "kort": ("Inga vårdnadshavare föreslås automatiskt i personens ärenden.",
             "Handlingar i personens ärenden visas inte i det öppna diariet utan ett beslut, och den som har delegation "
             "prövar varje utlämnande."),
    "eht": ("Inga vårdnadshavare föreslås automatiskt. Välj själv vem som ska vara med.",
            "Kontrollera vem som får information innan du skickar något, också till en vårdnadshavare."),
}


def skydd_i_arende(conn, arende_id):
    return bool(arende_id) and bool(conn.execute(
        "SELECT 1 FROM arende_deltagare d JOIN person p ON p.id = d.person_id WHERE d.arende_id = ? AND p.skydd = 1",
        (arende_id,)).fetchone())


def skydd_sql(alias="h"):
    """SQL: handlingen hör till ett ärende där en deltagare har skyddade personuppgifter."""
    return (f"EXISTS (SELECT 1 FROM arende_deltagare sd JOIN person sp ON sp.id = sd.person_id "
            f"WHERE sd.arende_id = {alias}.arende_id AND sp.skydd = 1)")


def skydd_for_handling(conn, handling_id):
    return bool(conn.execute(f"SELECT 1 FROM handling h WHERE h.id = ? AND {skydd_sql()}", (handling_id,)).fetchone())


def skydd_i_begaran(conn, begaran_id):
    """Finns en person med skyddade personuppgifter i någon av handlingarna i begäran? Säger inte vem."""
    return bool(conn.execute(f"SELECT 1 FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
                             f"WHERE bh.begaran_id = ? AND {skydd_sql()} LIMIT 1", (begaran_id,)).fetchone())


def person_skydd_satt(conn, user, person_id, skydd):
    """Sätt eller ta bort flaggan. Loggraden säger bara att en uppgift ändrades, inte vilken eller hur: revisorn läser
    loggen och ska inte se vem som har skydd."""
    if user.get("roll") not in SKYDD_ROLLER:
        raise PermissionError("Du får inte ändra den här uppgiften.")
    if not conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone():
        raise ValueError("Personen finns inte i registret.")
    with conn:
        if conn.execute("UPDATE person SET skydd = ? WHERE id = ? AND skydd != ?",
                        (1 if skydd else 0, person_id, 1 if skydd else 0)).rowcount:
            logg(conn, "ANVANDARE", "UPDATE", "person", person_id, kanal="EHT", aktor_id=str(user["id"]),
                 orsak="En uppgift på kortet ändrades.")
    journal_lage(conn)

# --- Ett elevärende per elev (användaren 2026-10-24: "det måste finnas ett ärende per inblandad elev och inte ett
# gemensamt ärende. detta av sekretesskäl") -------------------------------------------------------------------------
# Varje elevärende har högst en elev. Händer något som gäller flera elever får varje elev ett eget ärende, och
# ärendena hör ihop genom arende.handelse_id (id:t för det första ärendet i händelsen). En elev som läggs till i ett
# elevärende som redan har en elev får därför ett eget ärende i samma händelse, oavsett vägen in: Nytt elevärende,
# anmälan på webben, larm från AI-stödet, chatten eller Deltagare på ärendets sida. Så kan en handling om en elev
# lämnas ut (till exempel till vårdnadshavarna) utan att uppgifter om en annan elev följer med.

def handelse_arenden(conn, arende_id):
    """Ärendena i samma händelse som arende_id, också det självt, äldst först. Ett ärende utan händelse: bara det.
    Varje rad: id, arende_nr, status, elever (namnen, eller None)."""
    h = conn.execute("SELECT COALESCE(handelse_id, id) FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if not h:
        return []
    return [dict(r) for r in conn.execute(
        "SELECT a.id, a.arende_nr, a.status, (SELECT GROUP_CONCAT(d.namn, ', ') FROM arende_deltagare d "
        "WHERE d.arende_id = a.id AND d.roll = 'ELEV' AND COALESCE(d.del_roll, 'UTSATT') IN ('UTSATT', 'MED')) AS elever FROM arende a WHERE a.id = ? OR a.handelse_id = ? "
        "ORDER BY a.id", (h[0], h[0]))]


def eget_elevarende(conn, arende_id, aktor=("SYSTEM", None)):
    """Ett nytt elevärende i samma händelse som arende_id, för en elev till. Samma typ, rubrik och process; samma
    ansvariga (med typens fasta uppgifter); det som anmälan sa (förifyller det första formuläret); och personalen som
    deltar. Det som kom in (anmälan, mejlet) gäller hela händelsen och länkas in (handling_lank, användaren 2026-10-24).
    Varken eleven, vårdnadshavarna, skolans egna handlingar eller det ifyllda följer med: de gäller den andra eleven.
    Returnerar det nya ärendets id."""
    a = conn.execute("SELECT * FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if not a:
        raise LookupError("arende")
    hid = a["handelse_id"] or a["id"]
    from .eht import arende_allvar  # vad kränkningen gäller avgör lagens steg (användaren 2026-10-25)
    ny = arende_skapa(conn, a["rubrik"], typ=a["typ"], process_kod=a["process_kod"], aktor=aktor,
                      allvar=arende_allvar(conn, a) or None)
    with conn:
        conn.execute("UPDATE arende SET handelse_id = ? WHERE id IN (?, ?)", (hid, a["id"], ny))
        conn.execute("UPDATE arende SET anmalan_data = ? WHERE id = ?", (a["anmalan_data"], ny))
        if a["tilldelad_id"] and not conn.execute("SELECT tilldelad_id FROM arende WHERE id = ?", (ny,)).fetchone()[0]:
            _lagg_uppgiftsmall(conn, ny, a["typ"], stockholm_now(), aktor, ansvarig=a["tilldelad_id"])
        nu = stockholm_now().isoformat()
        for d in conn.execute("SELECT roll, namn, enhet, person_id FROM arende_deltagare WHERE arende_id = ? AND roll = 'PERSONAL'",
                              (a["id"],)).fetchall():
            cur = conn.execute("INSERT INTO arende_deltagare (arende_id, roll, namn, enhet, tillagd_av, tillagd_at, person_id) "
                               "VALUES (?, ?, ?, ?, ?, ?, ?)", (ny, d["roll"], d["namn"], d["enhet"], aktor[1], nu, d["person_id"]))
            logg(conn, aktor[0], "CREATE", "arende_deltagare", cur.lastrowid,
                 efter=json.dumps({"roll": d["roll"], "enhet": d["enhet"], "person_id": d["person_id"]}, ensure_ascii=False),
                 kanal="arende_deltagare", aktor_id=aktor[1])
        logg(conn, aktor[0], "UPDATE", "arende", ny, efter=json.dumps({"handelse_id": hid}),
             orsak="Ett eget elevärende för varje elev i händelsen (sekretess)", aktor_id=aktor[1])
        for (h_id,) in conn.execute(
                "SELECT id FROM handling WHERE arende_id = ? AND (riktning = 'INKOMMEN' OR kanal = 'PERSONALPORTAL') "
                "AND makulerad_at IS NULL AND gallrad_at IS NULL "
                "UNION SELECT handling_id FROM handling_lank WHERE arende_id = ?", (a["id"], a["id"])).fetchall():
            conn.execute("INSERT OR IGNORE INTO handling_lank (handling_id, arende_id, lankad_at) VALUES (?, ?, ?)", (h_id, ny, nu))
            logg(conn, aktor[0], "CREATE", "handling_lank", h_id, efter=json.dumps({"arende_id": ny}),
                 orsak="Det som kom in gäller hela händelsen", aktor_id=aktor[1])
    return ny


def _elevens_arende(conn, arende_id, person_id, namn, aktor):
    """Ärendet där en elev ska stå: det här om det inte har någon elev än, ett ärende i händelsen där eleven redan
    står, annars ett nytt ärende i samma händelse (eget_elevarende)."""
    elev = conn.execute(f"SELECT person_id, namn FROM arende_deltagare WHERE arende_id = ? AND {ARENDETS_ELEV} LIMIT 1",
                        (arende_id,)).fetchone()
    if not elev:
        return arende_id
    for a in handelse_arenden(conn, arende_id):
        d = conn.execute(f"SELECT person_id, namn FROM arende_deltagare WHERE arende_id = ? AND {ARENDETS_ELEV} LIMIT 1",
                         (a["id"],)).fetchone()
        if d and ((person_id and d["person_id"] == person_id) or (not person_id and not d["person_id"] and d["namn"] == namn)):
            return a["id"]
        if not d and a["status"] == "OPPEN" and a["id"] != arende_id:
            return a["id"]  # ett ärende i händelsen som ännu inte har någon elev
    return eget_elevarende(conn, arende_id, aktor)


def dela_per_elev(conn, arende_id, aktor=("SYSTEM", None)):
    """Ett äldre elevärende med flera elever delas: den första eleven står kvar, varje annan elev flyttas till ett eget
    ärende i samma händelse, med sina vårdnadshavare. Handlingarna och de ifyllda formulären står kvar här (de gäller
    händelsen och kan nämna flera elever). Returnerar de nya ärendenas id."""
    typ = _oppet_arende(conn, arende_id)
    if typ not in ELEVARENDE_TYPER:
        raise ValueError("Bara ett elevärende delas per elev.")
    elever = conn.execute(f"SELECT id, person_id FROM arende_deltagare WHERE arende_id = ? AND {ARENDETS_ELEV} ORDER BY id",
                          (arende_id,)).fetchall()
    return [elev_till_eget_arende(conn, arende_id, e, aktor) for e in elever[1:]]


def elev_till_eget_arende(conn, arende_id, e, aktor=("SYSTEM", None)):
    """Flytta eleven (deltagarraden e: id, person_id) och hennes vårdnadshavare till ett nytt ärende i samma händelse.
    Returnerar det nya ärendets id."""
    ny = eget_elevarende(conn, arende_id, aktor)
    with conn:
        flytta = [e["id"]] + ([r[0] for r in conn.execute(
            "SELECT d.id FROM arende_deltagare d JOIN person_vardnadshavare pv ON pv.vh_id = d.person_id "
            "WHERE d.arende_id = ? AND d.roll = 'VARDNADSHAVARE' AND pv.elev_id = ?", (arende_id, e["person_id"]))]
            if e["person_id"] else [])
        for did in flytta:
            conn.execute("UPDATE arende_deltagare SET arende_id = ? WHERE id = ?", (ny, did))
            logg(conn, aktor[0], "UPDATE", "arende_deltagare", did, fore=json.dumps({"arende_id": arende_id}),
                 efter=json.dumps({"arende_id": ny}), orsak="Ett eget elevärende för varje elev (sekretess)",
                 kanal="arende_deltagare", aktor_id=aktor[1])
    return ny


def deltagare_lagg_till(conn, arende_id, roll, namn, enhet=None, aktor=("SYSTEM", None), person_id=None, del_roll=None):
    """Lägg till en deltagare i ärendet. person_id kopplar deltagaren till skolregistret (Elevkortet). AI-stödet får
    lägga till deltagare (användaren 2026-10-21); raden loggas med AI som aktör. Namnet får bara stå i den här tabellen – därför skrivs det inte i loggraden heller,
    som en utomstående (revisorn) kan se. Skyddad identitet markeras inte (beslut av användaren 2026-10-21): eleven
    har redan nytt namn och personnummer, och en markering skulle peka ut hen. Kolumnen skyddad_identitet är kvar
    i tabellen men är alltid 0.

    En elev i ett elevärende som redan har en elev hamnar i ett eget ärende i samma händelse (_elevens_arende).
    Raden i arende_deltagare säger vilket ärende det blev. del_roll (DEL_ROLLER): en elev som utsatte någon eller som
    såg det får inget eget ärende; den står med i ärendet (användaren 2026-11-02)."""
    typ = _oppet_arende(conn, arende_id)
    if str(roll) not in DELTAGAR_ROLLER:
        raise ValueError("Välj en roll i listan.")
    del_roll = del_roll or None
    if del_roll is not None and (del_roll not in (*DEL_ROLLER, MED) or str(roll) not in ("ELEV", "PERSONAL")):
        raise ValueError("Välj vad personen har för del i det som hände.")
    namn = " ".join(str(namn or "").split())
    if not namn:
        raise ValueError("Skriv deltagarens namn.")
    enhet = " ".join(str(enhet or "").split()) or None
    if str(roll) == "ELEV" and typ in ELEVARENDE_TYPER and del_roll in ("UTOVARE", "ANNAN", MED):
        handelse = [a["id"] for a in handelse_arenden(conn, arende_id)]
        finns = conn.execute(f"SELECT id FROM arende_deltagare WHERE roll = 'ELEV' AND arende_id IN ({','.join('?' * len(handelse))}) "
                             "AND (person_id = ? OR (person_id IS NULL AND ? IS NULL AND namn = ?))",
                             (*handelse, person_id, person_id, namn)).fetchone()
        if finns:
            return finns[0]  # eleven är redan med i händelsen
    elif str(roll) == "ELEV" and typ in ELEVARENDE_TYPER:
        arende_id = _elevens_arende(conn, arende_id, person_id, namn, aktor)
        finns = conn.execute(f"SELECT id FROM arende_deltagare WHERE arende_id = ? AND {ARENDETS_ELEV} AND "
                             "(person_id = ? OR (person_id IS NULL AND ? IS NULL AND namn = ?))",
                             (arende_id, person_id, person_id, namn)).fetchone()
        if finns:
            return finns[0]  # eleven står redan i sitt ärende i händelsen
    with conn:
        cur = conn.execute(
            "INSERT INTO arende_deltagare (arende_id, roll, namn, enhet, tillagd_av, tillagd_at, person_id, del_roll) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (arende_id, str(roll), namn, enhet, aktor[1], stockholm_now().isoformat(), person_id, del_roll))
        logg(conn, aktor[0], "CREATE", "arende_deltagare", cur.lastrowid,
             efter=json.dumps({"roll": str(roll), "enhet": enhet, "person_id": person_id,
                               **({"del_roll": del_roll} if del_roll else {})}, ensure_ascii=False),
             kanal="arende_deltagare", aktor_id=aktor[1])
        # Om ärendet nu är ett rent förskoleärende: lyft automatiskt OSL 23:2 st.2-golv till OSL 23:1
        # på handlingar som ingen människa har ändrat sekretessen på.
        if str(roll) == "ELEV" and typ in ELEVARENDE_TYPER:
            from .skolregister import ar_forskola_arende
            if ar_forskola_arende(conn, arende_id):
                for hr in conn.execute(
                    "SELECT id, sekretess_lagrum FROM handling WHERE arende_id = ? AND gallrad_at IS NULL",
                    (arende_id,),
                ).fetchall():
                    if "sekretess_lagrum" in person_satta_falt(conn, hr["id"]):
                        continue
                    fore_lr = json.loads(hr["sekretess_lagrum"] or "[]")
                    if fore_lr == [ELEVARENDE_LAGRUM]:
                        conn.execute("UPDATE handling SET sekretess_lagrum = ? WHERE id = ?",
                                     (json.dumps(["OSL 23:1"]), hr["id"]))
                        logg(conn, aktor[0], "UPDATE", "handling", hr["id"],
                             fore=json.dumps({"sekretess_lagrum": fore_lr}),
                             efter=json.dumps({"sekretess_lagrum": ["OSL 23:1"]}),
                             orsak="Förskoleärende: automatiskt sekretessgolv OSL 23:1",
                             aktor_id=aktor[1])
    return cur.lastrowid


def deltagare_del_satt(conn, arende_id, deltagare_id, del_roll, aktor=("SYSTEM", None)):
    """Ändra en elevs eller en personals del i händelsen (DEL_ROLLER), till exempel när anmälaren valde fel (användaren
    2026-11-02: "hur ändrar man den om den inte stämmer"). Eleverna flyttas inte mellan ärendena: blir två elever
    utsatta i samma ärende visar ärendet knappen Dela upp."""
    typ = _oppet_arende(conn, arende_id)
    d = conn.execute("SELECT id, roll, del_roll FROM arende_deltagare WHERE id = ? AND arende_id = ?",
                     (deltagare_id, arende_id)).fetchone()
    if not d:
        raise LookupError("Deltagaren finns inte i ärendet.")
    if d["roll"] not in ("ELEV", "PERSONAL"):
        raise ValueError("Bara elever och personal har en del i det som hände.")
    # Delarna gäller en händelse; i ett frånvaroärende är eleven den det gäller (G41). Ett elevhälsoärende från en
    # anmälan kan gälla en händelse, och AI-stödet sätter delarna där (tests/test_eht_delar.py).
    if typ == "FRANVARO":
        raise ValueError("Ett frånvaroärende har ingen del i en händelse.")
    # Personal kan alltid få tillbaka Ingen del (tomt), men är aldrig den utsatta i ett elevärende (G41).
    if d["roll"] == "PERSONAL" and not del_roll:
        del_roll = None
    elif del_roll not in DEL_ROLLER or (d["roll"] == "PERSONAL" and del_roll == "UTSATT"):
        raise ValueError("Välj vad personen har för del i det som hände.")
    with conn:
        conn.execute("UPDATE arende_deltagare SET del_roll = ? WHERE id = ?", (del_roll, deltagare_id))
        logg(conn, aktor[0], "UPDATE", "arende_deltagare", deltagare_id, fore=json.dumps({"del_roll": d["del_roll"]}),
             efter=json.dumps({"del_roll": del_roll}), kanal="arende_deltagare", aktor_id=aktor[1])


def deltagare_andra(conn, arende_id, deltagare_id, roll=None, namn=None, enhet=None, aktor=("SYSTEM", None)):
    """Rätta en felregistrerad deltagare i ett öppet ärende (P1.2). Loggas utan personnamn (R2/R10)."""
    _oppet_arende(conn, arende_id)
    d = conn.execute(
        "SELECT id, roll, namn, enhet, person_id FROM arende_deltagare WHERE id = ? AND arende_id = ?",
        (deltagare_id, arende_id),
    ).fetchone()
    if not d:
        raise LookupError("Deltagaren finns inte i ärendet.")
    ny_roll = str(roll).strip() if roll is not None else d["roll"]
    if ny_roll not in DELTAGAR_ROLLER:
        raise ValueError("roll: Välj en roll i listan.")
    nytt_namn = " ".join(str(namn).split()) if namn is not None else d["namn"]
    if not nytt_namn:
        raise ValueError("namn: Skriv deltagarens namn.")
    ny_enhet = (" ".join(str(enhet or "").split()) or None) if enhet is not None else d["enhet"]
    namn_andrat = nytt_namn != d["namn"]
    ny_person_id = None if namn_andrat else d["person_id"]
    with conn:
        conn.execute(
            "UPDATE arende_deltagare SET roll = ?, namn = ?, enhet = ?, person_id = ? WHERE id = ?",
            (ny_roll, nytt_namn, ny_enhet, ny_person_id, deltagare_id),
        )
        logg(conn, aktor[0], "UPDATE", "arende_deltagare", deltagare_id,
             fore=json.dumps({"roll": d["roll"], "enhet": d["enhet"]}, ensure_ascii=False),
             efter=json.dumps({"roll": ny_roll, "enhet": ny_enhet, **({"namn_andrat": True} if namn_andrat else {})},
                              ensure_ascii=False),
             kanal="arende_deltagare", aktor_id=aktor[1])


def deltagare_ta_bort(conn, arende_id, deltagare_id, orsak=None, aktor=("SYSTEM", None)):
    """Ta bort en felregistrerad deltagare ur ett öppet ärende (P1.2). Loggas utan personnamn (R2/R10)."""
    _oppet_arende(conn, arende_id)
    d = conn.execute(
        "SELECT id, roll, enhet FROM arende_deltagare WHERE id = ? AND arende_id = ?",
        (deltagare_id, arende_id),
    ).fetchone()
    if not d:
        raise LookupError("Deltagaren finns inte i ärendet.")
    orsak = " ".join(str(orsak or "").split())[:200] or None
    with conn:
        conn.execute("DELETE FROM arende_deltagare WHERE id = ? AND arende_id = ?", (deltagare_id, arende_id))
        logg(conn, aktor[0], "DELETE", "arende_deltagare", deltagare_id,
             fore=json.dumps({"roll": d["roll"], "enhet": d["enhet"]}, ensure_ascii=False),
             orsak=orsak, kanal="arende_deltagare", aktor_id=aktor[1])


def namnvakt(conn, arende_id, text):
    """P1.6: deltagarnamn ur arende_deltagare som förekommer i texten (rubrik eller beskrivning).
    Prövar hela namnet och delar med minst 3 bokstäver, skiftlägesokänsligt med svenska ordgränser."""
    text = str(text or "")
    if not arende_id or not text.strip():
        return []
    hittade = []
    for (namn,) in conn.execute(
        "SELECT DISTINCT namn FROM arende_deltagare WHERE arende_id = ? AND namn IS NOT NULL AND TRIM(namn) != ''",
        (arende_id,),
    ).fetchall():
        delar = [namn.strip()] + [x for x in re.split(r"[\s,-]+", namn.strip()) if len(x) >= 3]
        if any(re.search(rf"(?<![\wåäöÅÄÖ]){re.escape(x)}(?![\wåäöÅÄÖ])", text, re.I) for x in delar):
            hittade.append(namn)
    return hittade


def gdpr_deltagare_traffar(conn, *sokord):
    """P1.1: ärenden där någon deltagare i arende_deltagare matchar sökorden (för GDPR registerutdrag art. 15).
    Returnerar en lista av ärenden med matchade deltagare och icke-gallrade handlingar i ärendet."""
    termer = [t.strip() for s in sokord for t in ([s] if isinstance(s, str) else []) if t and t.strip()]
    if not termer:
        return []
    rader_ = conn.execute(
        "SELECT d.arende_id, d.roll, d.namn, d.enhet, a.arende_nr, a.rubrik, a.typ, a.status "
        "FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id "
        "WHERE d.namn IS NOT NULL AND TRIM(d.namn) != '' ORDER BY a.id DESC, d.id"
    ).fetchall()
    traff_per_arende = {}
    for r in rader_:
        namn_low = r["namn"].casefold()
        match = False
        for term in termer:
            ord_ = [w for w in re.findall(r"[\wåäöÅÄÖ-]+", term.casefold()) if len(w) >= 2]
            if ord_ and all(w in namn_low for w in ord_):
                match = True
                break
        if not match:
            continue
        aid = r["arende_id"]
        if aid not in traff_per_arende:
            handlingar = [dict(h) for h in conn.execute(
                "SELECT DISTINCT h.id, h.lopnr, h.beskrivning, COALESCE(h.inkom_at, h.upprattad_at) AS datum "
                "FROM handling h WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
                "AND (h.arende_id = ? OR h.id IN (SELECT handling_id FROM handling_lank WHERE arende_id = ?)) "
                "ORDER BY h.id",
                (aid, aid),
            ).fetchall()]
            traff_per_arende[aid] = {
                "arende_id": aid,
                "arende_nr": r["arende_nr"],
                "rubrik": r["rubrik"],
                "typ": ARENDE_TYPER.get(r["typ"], r["typ"]),
                "typ_kod": r["typ"],
                "status": r["status"],
                "deltagare": [],
                "handlingar": handlingar,
            }
        traff_per_arende[aid]["deltagare"].append({
            "roll": DELTAGAR_ROLLER.get(r["roll"], r["roll"]),
            "namn": r["namn"],
            "enhet": r["enhet"],
        })
    return list(traff_per_arende.values())


def uppgift_lagg_till(conn, arende_id, text, ansvarig=None, tidsmal_at=None, aktor=("SYSTEM", None), instruktion=None):
    """Lägg till en uppgift i ärendet. Grind 2 (R4 i plan: docs/plan/2026-10-21_elevarende.md): en uppgift utan den som
    ska göra den eller utan dag den ska vara klar är bara en notering, därför vägrar vi.

    Stöder även personal utan diarieinloggning ('person:<id>' eller 'epost:<adress>', PU3, beslut 2026-12-07).

    Ett elevärende som ingen har tagit och som saknar uppgifter får inga uppgifter för hand (användaren 2026-10-24):
    "det är lätt hänt att någon fyller i olika uppgifter för att förbereda, sedan tar någon annan ärendet och då läggs
    föreslagna uppgifter till och det blir dubletter". Uppgiftslistan kommer när någon tar ärendet eller sätts som
    ansvarig; sedan går det att lägga till fler."""
    if isinstance(ansvarig, str) and ansvarig.strip().startswith(("person:", "epost:")):
        from . import personal_uppgift
        ep, pid, pnamn = personal_uppgift.tolka_personal_ansvarig(conn, ansvarig)
        return personal_uppgift.uppgift_lagg_till_personal(
            conn, arende_id, text, ep, tidsmal_at,
            person_id=pid, namn=pnamn, instruktion=instruktion, aktor=aktor,
        )
    typ = _oppet_arende(conn, arende_id)
    if typ in ELEVARENDE_TYPER and not conn.execute(
            "SELECT tilldelad_id FROM arende WHERE id = ?", (arende_id,)).fetchone()[0] and not conn.execute(
            "SELECT 1 FROM arende_uppgift WHERE arende_id = ?", (arende_id,)).fetchone():
        raise ArendeStangt("Ingen har tagit ärendet än. Uppgifterna kommer när någon tar ärendet; "
                           "lägg till fler uppgifter efter det.")
    text = " ".join(str(text or "").split())
    if not text:
        raise ValueError("Skriv vad som ska göras.")
    if not ansvarig:
        raise ValueError("Välj vem som ska göra uppgiften.")
    if not tidsmal_at:
        raise ValueError("Ange vilken dag uppgiften ska vara klar.")
    ansvarig = _kan_ansvara(conn, ansvarig, typ=typ)
    tidsmal_at = str(tidsmal_at).strip()
    try:
        datetime.strptime(tidsmal_at, "%Y-%m-%d")
    except ValueError:
        raise ValueError("Ange dagen som ÅÅÅÅ-MM-DD.")
    instr = " ".join(str(instruktion or "").split())[:500] or None
    with conn:
        cur = conn.execute(
            "INSERT INTO arende_uppgift (arende_id, text, ansvarig, tidsmal_at, skapad_av, skapad_at, instruktion) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (arende_id, text, int(ansvarig), tidsmal_at, aktor[1], stockholm_now().isoformat(), instr))
        # I ett elevärende kan uppgiften säga något om eleven. Loggen, som revisorn och systemadminen läser, får bara
        # veta att den finns (som avslutsanteckningen, docs/plan/2026-10-21_eht.md E4).
        logg(conn, aktor[0], "CREATE", "arende_uppgift", cur.lastrowid,
             efter=json.dumps({"text": "i ärendet" if typ in ELEVARENDE_TYPER else text, "ansvarig": int(ansvarig),
                               "tidsmal_at": tidsmal_at}, ensure_ascii=False),
             kanal="arende_uppgift", aktor_id=aktor[1])
    return cur.lastrowid


def deltagar_lista(conn, arende_id):
    """Deltagarna i ärendet, i den ordning de lades till. Namnet får bara stå här (db.py)."""
    rader = [dict(r) for r in conn.execute(
        "SELECT d.id, d.roll, d.namn, d.enhet, d.tillagd_at, d.person_id, COALESCE(p.skydd, 0) AS skydd, d.del_roll, "
        "p.klass AS klass_nu, p.slutade_at FROM arende_deltagare d LEFT JOIN person p ON p.id = d.person_id "
        "WHERE d.arende_id = ? ORDER BY d.id", (arende_id,))]
    for d in rader:
        nu, slutade = d.pop("klass_nu"), d.pop("slutade_at")
        d["nu"] = (f"slutade {slutade[:4]}" if slutade else
                   f"går nu i {nu}" if d["roll"] == "ELEV" and nu and d["enhet"] and nu != d["enhet"] else "")
    return rader


_HUVUDMANNEN = re.compile(r"\b(till|[Ss]vara) huvudmannen\b")


def huvudman_ord(text):
    """Stegens namn: "Anmäl till huvudman", "Svara huvudman", också i ett steg som sparades före 2026-11-18. I löpande text
    står huvudmannen (beslut av användaren 2026-12-22, docs/reference/ui-conventions.md)."""
    return _HUVUDMANNEN.sub(r"\1 huvudman", text) if text else text


def uppgift_text(text):
    """Stegets namn som det visas (huvudman_ord)."""
    return huvudman_ord(text)


def uppgift_lista(conn, arende_id):
    """Uppgifterna i ärendet: de öppna först, i den ordningen de ska göras, sedan de klarade."""
    return [{**dict(r), "text": uppgift_text(r["text"])} for r in conn.execute(
        "SELECT id, text, ansvarig, tidsmal_at, klar_at, skapad_at, mall, data, "
        "ansvarig_epost, ansvarig_person_id, ansvarig_namn, instruktion, klar_av, klar_av_epost, "
        "svar_text, svar_handling_id, paminnelse_at, eskalerad_at "
        "FROM arende_uppgift WHERE arende_id = ? "
        "ORDER BY klar_at IS NOT NULL, tidsmal_at, id", (arende_id,))]


def arende_tilldela(conn, arende_id, tilldelad_id, tidsmal_at=None, aktor=("SYSTEM", None)):
    """Sätt vem som ansvarar för ärendet (tilldelad_id) och senast vilken dag det ska vara klart
    (tidsmal_at, ett datum ÅÅÅÅ-MM-DD). En tom tilldelad_id tar bort ansvarigen, så att ärendet syns
    för alla som får besluta igen. Ett avslutat ärende går inte att tilldela, och en begäran har sin
    egen tilldelning (beslut: docs/plan/2026-10-21_elevarende.md, P0.5)."""
    a = conn.execute("SELECT id, typ, status, tilldelad_id, tidsmal_at FROM arende WHERE id = ?",
                     (arende_id,)).fetchone()
    if not a:
        raise LookupError("arende")
    if a["status"] == "AVSLUTAD":
        raise ValueError("Ärendet är avslutat. Öppna det igen innan du sätter en ansvarig.")
    if a["typ"] in BEGARAN_TYPER:
        raise ValueError("En begäran har sin egen tilldelning. Sätt ansvarig i begäran i stället.")
    ny_tilldelad = None
    if tilldelad_id not in (None, ""):
        try:
            ny_tilldelad = int(str(tilldelad_id).strip())
        except (TypeError, ValueError):
            raise ValueError("Välj vem som ska ansvara för ärendet.")
        from .auth import anvandarens_roller
        u = conn.execute("SELECT id, roll, aktiv FROM anvandare WHERE id = ?", (ny_tilldelad,)).fetchone()
        if not u:
            raise ValueError("Den som ska ansvara för ärendet finns inte.")
        if not u["aktiv"]:
            raise ValueError("Den som ska ansvara för ärendet är avstängd.")
        hinder = _ansvar_hinder(anvandarens_roller(conn, u["id"], u["roll"]), a["typ"])
        if hinder:
            raise ValueError(hinder)
    ny_tidsmal = None
    if tidsmal_at not in (None, ""):
        ny_tidsmal = str(tidsmal_at).strip()
        try:
            datetime.strptime(ny_tidsmal, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Ange dagen som ÅÅÅÅ-MM-DD.")
    with conn:
        conn.execute("UPDATE arende SET tilldelad_id = ?, tidsmal_at = ? WHERE id = ?",
                     (ny_tilldelad, ny_tidsmal, arende_id))
        if ny_tilldelad and a["typ"] in ELEVARENDE_TYPER:
            # Den som sätts som ansvarig tar ärendet: typens uppgifter kommer, som med Jag tar ärendet, om ärendet inte
            # har några än (användaren 2026-10-24).
            _lagg_uppgiftsmall(conn, arende_id, a["typ"], stockholm_now(), aktor, ansvarig=ny_tilldelad)
        logg(conn, aktor[0], "UPDATE", "arende", arende_id,
             fore=json.dumps({"tilldelad_id": a["tilldelad_id"], "tidsmal_at": a["tidsmal_at"]},
                             ensure_ascii=False),
             efter=json.dumps({"tilldelad_id": ny_tilldelad, "tidsmal_at": ny_tidsmal}, ensure_ascii=False),
             kanal="arende_tilldela", aktor_id=aktor[1])
    return {"tilldelad_id": ny_tilldelad, "tidsmal_at": ny_tidsmal}


def uppgifter_i_ordning(conn, arende_id):
    """Uppgifterna i den ordning de ska göras (användaren 2026-11-02): typens fasta steg i mallens ordning
    (UPPGIFTSMALLAR), sedan de andra efter datum. Förut efter datum, och Följ upp kunde hamna före Utred.
    En ny runda (Följ upp: nya åtgärder) kommer efter den förra."""
    typ = (conn.execute("SELECT typ FROM arende WHERE id = ?", (arende_id,)).fetchone() or [None])[0]
    mallar = [m[2] for m in UPPGIFTSMALLAR.get(typ, ())]
    alla, runda = sorted(uppgift_lista(conn, arende_id), key=lambda u: u["id"]), {}
    for u in alla:
        if u["mall"] in mallar:
            u["_runda"] = runda[u["mall"]] = runda.get(u["mall"], -1) + 1
    return sorted(alla, key=lambda u: (0, u["_runda"], mallar.index(u["mall"]), "", u["id"])
                  if u["mall"] in mallar else (1, 0, 0, u["tidsmal_at"] or "9999", u["id"]))


def uppgift_vantar_pa(conn, arende_id, uppgift_id):
    """Stegen före som inte är gjorda, när uppgiften är ett av typens fasta steg (användaren 2026-11-02: "Steg 4 och 5
    är ju beroende av steg 1-3"). Ett steg blir klart först när stegen före är klara. Rektorns anmälan till
    huvudmannen väntar aldrig (skyndsamt, också innan någon har tagit ärendet), och inget steg väntar på den: skolan
    ska utreda och göra åtgärder utan att vänta på rektorn (6 kap. 10 a §). Ärendet avslutas ändå inte utan den (R5).
    Uppgifter som lades till för hand väntar inte. Returnerar [{"steg", "id", "text"}]."""
    typ = (conn.execute("SELECT typ FROM arende WHERE id = ?", (arende_id,)).fetchone() or [None])[0]
    mallar = [m[2] for m in UPPGIFTSMALLAR.get(typ, ())]
    alla = uppgifter_i_ordning(conn, arende_id)
    u = next((x for x in alla if x["id"] == uppgift_id), None)
    ob = ("ANMAL_HUVUDMAN", "UNDERRATTA_HEMKOMMUN")
    if not u or u["mall"] not in mallar or u["mall"].startswith(ob):
        return []
    plats = alla.index(u)
    return [{"steg": n, "id": x["id"], "text": x["text"]} for n, x in enumerate(alla, 1)
            if n - 1 < plats and x["mall"] in mallar and not x["klar_at"] and not x["mall"].startswith(ob)]


def steg_text(vantar):
    """"Steg 1 och 3 måste vara gjorda först." för uppgift_vantar_pa."""
    n = [str(v["steg"]) for v in vantar]
    lista = n[0] if len(n) == 1 else ", ".join(n[:-1]) + " och " + n[-1]
    return f"Gör steg {lista} först. Det här steget bygger på {'det' if len(n) == 1 else 'dem'}."


class StegIOrdning(ValueError):
    """Ett steg före är inte gjort (uppgift_vantar_pa); vägarna svarar 409."""


def uppgift_klar(conn, arende_id, uppgift_id, aktor=("SYSTEM", None), klar_at=None):
    """Markera en uppgift i ärendet som gjord: när (klar_at) och vem (klar_av). Uppgiften ska höra till
    ärendet, och en uppgift som redan är gjord går inte att markera igen (beslut: docs/plan/2026-10-21_elevarende.md, P0.6).
    Typens fasta steg görs i ordning (uppgift_vantar_pa, användaren 2026-11-02).
    klar_at: dagen (ÅÅÅÅ-MM-DD) då något som redan var gjort gjordes; annars nu."""
    u = conn.execute("SELECT id, arende_id, klar_at, mall FROM arende_uppgift WHERE id = ?", (uppgift_id,)).fetchone()
    if not u or str(u["arende_id"]) != str(arende_id):
        raise LookupError("uppgift")
    if u["klar_at"]:
        raise ValueError("Uppgiften är redan gjord.")
    vantar = uppgift_vantar_pa(conn, arende_id, uppgift_id)
    if vantar:
        raise StegIOrdning(steg_text(vantar))
    if u["mall"] != "SVAR_HUVUDMAN":  # huvudmans begäran besvaras också i ett avslutat ärende (G46)
        _oppet_arende(conn, arende_id)
    nu = klar_at or stockholm_now().isoformat()
    klar_av = int(aktor[1]) if str(aktor[1] or "").isdigit() else None
    with conn:
        conn.execute("UPDATE arende_uppgift SET klar_at = ?, klar_av = ? WHERE id = ?", (nu, klar_av, uppgift_id))
        logg(conn, aktor[0], "UPDATE", "arende_uppgift", uppgift_id,
             fore=json.dumps({"klar_at": None}, ensure_ascii=False),
             efter=json.dumps({"klar_at": nu, "klar_av": klar_av}, ensure_ascii=False),
             kanal="arende_uppgift", aktor_id=aktor[1])
        if u["mall"] == "FOREMAL_ATERLAMNA":
            # Föremålet är tillbaka: rektorns uppgift att följa upp det är gjord. Samma regel som när läraren markerar
            # återlämnandet på sin sida (personal_uppgift).
            for r in conn.execute("SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'FOREMAL_ESKALERAD' "
                                  "AND klar_at IS NULL", (arende_id,)).fetchall():
                conn.execute("UPDATE arende_uppgift SET klar_at = ?, klar_av = ? WHERE id = ?", (nu, klar_av, r["id"]))
                logg(conn, aktor[0], "UPDATE", "arende_uppgift", r["id"],
                     fore=json.dumps({"klar_at": None}, ensure_ascii=False),
                     efter=json.dumps({"klar_at": nu, "klar_av": klar_av, "via": "FOREMAL_ATERLAMNA"}, ensure_ascii=False),
                     kanal="arende_uppgift", aktor_id=aktor[1])
    return {"id": uppgift_id, "klar_at": nu, "klar_av": klar_av}


def uppgift_kan_angras(u):
    """Går det att ångra att uppgiften markerades som gjord? Bara det som en användare klickade i diariet: ett svar från
    personalen är en handling, och de andra mallarna har formulär eller beslut bakom sig (NS7)."""
    mall = u["mall"] or ""
    return bool(u["klar_at"] and u["klar_av"] and not u["svar_handling_id"]
                and (not mall or mall == "IMY_72H" or mall.startswith(("FOREMAL_", "SKOLA_"))))


def uppgift_angra(conn, arende_id, uppgift_id, aktor):
    """Uppgiften står som inte gjord igen (NS7 i docs/plan/2026-12-22_granskning_design.md). Bara i ett öppet ärende."""
    u = conn.execute("SELECT id, mall, klar_at, klar_av, svar_handling_id FROM arende_uppgift WHERE id = ? AND arende_id = ?",
                     (uppgift_id, arende_id)).fetchone()
    if not u:
        raise LookupError("uppgift")
    if not u["klar_at"]:
        raise ValueError("Uppgiften är inte markerad som gjord.")
    if not uppgift_kan_angras(u):
        raise ValueError("Det här går inte att ångra här.")
    _oppet_arende(conn, arende_id)
    rader = [u["id"]]
    if u["mall"] == "FOREMAL_ATERLAMNA":  # rektorns uppföljning blev klar i samma klick (uppgift_klar)
        rader += [r["id"] for r in conn.execute("SELECT id FROM arende_uppgift WHERE arende_id = ? "
                                                "AND mall = 'FOREMAL_ESKALERAD' AND klar_at = ?", (arende_id, u["klar_at"]))]
    with conn:
        for rid in rader:
            conn.execute("UPDATE arende_uppgift SET klar_at = NULL, klar_av = NULL"
                         + (", data = NULL" if u["mall"] == "IMY_72H" else "") + " WHERE id = ?", (rid,))
            logg(conn, aktor[0], "UPDATE", "arende_uppgift", rid,
                 fore=json.dumps({"klar_at": u["klar_at"], "klar_av": u["klar_av"]}, ensure_ascii=False),
                 efter=json.dumps({"klar_at": None, "angrad": True}, ensure_ascii=False),
                 kanal="arende_uppgift", aktor_id=aktor[1])


def _begaran_falt(b, namn, standard=None):
    """Ett fält ur en begäran-rad (sqlite3.Row eller dict), utan att krascha när fältet saknas."""
    try:
        v = b[namn]
    except (KeyError, IndexError):
        return standard
    return standard if v is None else v


def begaran_fas(conn, user, b):
    """Var en begäran är nu: 'samla', 'prova', 'skicka', 'klar' eller 'makulerad'. En källa för begärans sida,
    ärendets sida, Idag (Allt som pågår) och guidens sidtext (granskningen N2, 2026-10-23).
    b: en rad/dict med status, antal (antal valda handlingar), sokning_intygad_at och ingar_av.
    Saknas antal räknas det som 0. user är den som tittar (None = någon som inte får besluta)."""
    from .delegation import kan_besluta
    status = _begaran_falt(b, "status")
    if status == "EXPEDIERAD":
        return "klar"
    if status == "MAKULERAD":
        return "makulerad"
    if status == "BESLUTAD":
        return "skicka"
    if status != "NY":
        return "samla"
    # Svaret "inga handlingar" är sparat och väntar på att skickas (användaren 2026-10-20; den som skrev det skickar
    # det själv, regel M1 2026-11-12). Det finns inget kvar att samla eller pröva: fasen är Skicka.
    if _begaran_falt(b, "ingar_av") is not None:
        return "skicka"
    if not _begaran_falt(b, "antal", 0):
        return "samla"
    # Listan är klar (sökintyget sparat): begäran väntar på prövning, oavsett vem som tittar.
    if _begaran_falt(b, "sokning_intygad_at"):
        return "prova"
    # Registratorn samlar tills listan är klar; den som får besluta kan pröva direkt (användaren 2026-10-08).
    if not user or not _begaran_falt(user, "id"):
        return "samla"
    far = conn.execute("SELECT far_besluta FROM anvandare WHERE id = ?", (_begaran_falt(user, "id"),)).fetchone()
    return "prova" if kan_besluta(_begaran_falt(user, "roll"), far[0] if far else 0) else "samla"


def arende_fas(conn, arende_id, status=None):
    """Var ärendet är i processen, räknat på det som faktiskt finns i det (R7 i plan: docs/plan/2026-10-21_elevarende.md):
    1 = ingenting ännu, 2 = något i ärendet, 3 = beslutet finns eller alla uppgifter är gjorda (dags att avsluta).
    Ett avslutat ärende är förbi sista steget."""
    if status == "AVSLUTAD":
        return 4
    if conn.execute("SELECT 1 FROM beslut WHERE arende_id = ? LIMIT 1", (arende_id,)).fetchone():
        return 3
    # Ett elevärende har inget beslut: när det finns uppgifter och alla är gjorda är det dags att avsluta.
    oppna, alla = conn.execute("SELECT COUNT(*) - COUNT(klar_at), COUNT(*) FROM arende_uppgift WHERE arende_id = ?",
                               (arende_id,)).fetchone()
    if alla and not oppna:
        return 3
    for frag in ("SELECT 1 FROM handling WHERE arende_id = ? AND gallrad_at IS NULL LIMIT 1",
                 "SELECT 1 FROM arende_deltagare WHERE arende_id = ? LIMIT 1",
                 "SELECT 1 FROM arende_uppgift WHERE arende_id = ? LIMIT 1"):
        if conn.execute(frag, (arende_id,)).fetchone():
            return 2
    return 1


def arende_faser(conn, arende_ids):
    """Batchad motsvarighet till arende_fas(conn, aid) för öppna ärenden: {arende_id: 1|2|3} (P4-7 / F10)."""
    ids = list(dict.fromkeys(arende_ids))
    if not ids:
        return {}
    ph = ",".join("?" * len(ids))
    har_beslut = {r[0] for r in conn.execute(f"SELECT DISTINCT arende_id FROM beslut WHERE arende_id IN ({ph})", ids)}
    uppg = {r[0]: (r[1], r[2]) for r in conn.execute(
        f"SELECT arende_id, COUNT(*) - COUNT(klar_at), COUNT(*) FROM arende_uppgift WHERE arende_id IN ({ph}) GROUP BY arende_id",
        ids)}
    har_hand = {r[0] for r in conn.execute(
        f"SELECT DISTINCT arende_id FROM handling WHERE arende_id IN ({ph}) AND gallrad_at IS NULL", ids)}
    har_delt = {r[0] for r in conn.execute(
        f"SELECT DISTINCT arende_id FROM arende_deltagare WHERE arende_id IN ({ph})", ids)}
    ut = {}
    for aid in ids:
        if aid in har_beslut:
            ut[aid] = 3
        elif aid in uppg and uppg[aid][1] and not uppg[aid][0]:
            ut[aid] = 3
        elif aid in har_hand or aid in har_delt or aid in uppg:
            ut[aid] = 2
        else:
            ut[aid] = 1
    return ut


# ============================================================
# Makulera en felregistrering (beslut av användaren 2026-09-28)
# ============================================================

MAKULERA_SKAL = {
    "DUBBEL": "Samma handling är registrerad två gånger",
    "FEL_FIL": "Fel fil registrerades",
    "INTE_HANDLING": "Det är inte en handling hos skolan (till exempel ett privat meddelande)",
    "UTKAST": "Ett utkast eller arbetsmaterial registrerades av misstag",
    "TEST": "Provregistrering eller övning",
    "ANNAT": "Annat skäl (beskriv nedan)",
}


def makulera_hinder(conn, handling_id):
    """Varför handlingen inte går att makulera, eller None. Visas på sidan i stället för formuläret."""
    h = conn.execute("SELECT gallrad_at, makulerad_at FROM handling WHERE id = ?", (handling_id,)).fetchone()
    if not h:
        return "Handlingen finns inte."
    if h["makulerad_at"]:
        return "Registreringen är redan makulerad."
    if h["gallrad_at"]:
        return "Handlingen är gallrad."
    if conn.execute("SELECT 1 FROM begaran WHERE kalla_handling_id = ?", (handling_id,)).fetchone():
        return ("Handlingen är själva begäran i ett ärende. Är det ingen begäran, öppna ärendet och välj "
                "Det här är ingen begäran. Sedan är handlingen en vanlig handling igen.")
    if conn.execute("SELECT 1 FROM begaran_handling bh JOIN begaran b ON b.id = bh.begaran_id "
                    "WHERE bh.handling_id = ? AND b.status != 'NY'", (handling_id,)).fetchone():
        return "Handlingen har prövats i en begäran."
    return None


def makulera(conn, handling_id, skal, text, ersatt_av=None, store=None, aktor=("ANVANDARE", None)):
    """Makulera en registrering som blev fel. Numret står kvar i diariet, märkt makulerad, med skälet.
    Filen och personuppgifterna tas bort som vid gallring (_verkstall_gallring), och händelsen skrivs i
    gallringsjournalen så att den görs om efter en återläsning. En allmän handling som hör till skolan
    makuleras aldrig: den bevaras, och gallras bara enligt informationshanteringsplanen."""
    h = conn.execute("SELECT id, gallrad_at FROM handling WHERE id = ?", (handling_id,)).fetchone()
    if not h:
        raise LookupError("handling")
    hinder = makulera_hinder(conn, handling_id)
    if hinder:
        raise ValueError("Registreringen går inte att makulera. " + hinder)
    if skal not in MAKULERA_SKAL:
        raise ValueError("Välj varför registreringen ska makuleras.")
    text = " ".join((text or "").split())
    if len(text) < 10:
        raise ValueError("Skriv kort vad som blev fel (minst 10 tecken).")
    if skal == "DUBBEL":
        try:
            ersatt_av = int(ersatt_av)
        except (TypeError, ValueError):
            raise ValueError("Skriv numret på handlingen som ska stå kvar.")
        e = conn.execute("SELECT gallrad_at FROM handling WHERE id = ?", (ersatt_av,)).fetchone()
        if ersatt_av == handling_id or not e or e["gallrad_at"]:
            raise ValueError("Handlingen som ska stå kvar finns inte, eller är samma handling.")
    else:
        ersatt_av = None
    vem = None
    if aktor[0] == "ANVANDARE" and aktor[1]:
        r = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (int(aktor[1]),)).fetchone()
        vem = r["namn"] if r else None
    orsak = {"skal": skal, "skal_text": MAKULERA_SKAL[skal], "text": text, "ersatt_av": ersatt_av, "av": vem}
    with conn:
        # Ta bort den ur en öppen begäran och ur AI-stödets köer först.
        conn.execute("DELETE FROM begaran_handling WHERE handling_id = ?", (handling_id,))
        conn.execute("DELETE FROM arende_forslag WHERE handling_id = ?", (handling_id,))
    _verkstall_gallring(conn, [handling_id], "makulering: " + MAKULERA_SKAL[skal] + ": " + text, aktor, store)
    nu = stockholm_now().isoformat()
    with conn:
        conn.execute("UPDATE handling SET makulerad_at = ?, makulerad_orsak = ? WHERE id = ?",
                     (nu, json.dumps(orsak, ensure_ascii=False), handling_id))
        logg(conn, aktor[0], "UPDATE", "handling", handling_id, efter=json.dumps({"makulerad": orsak}, ensure_ascii=False),
             orsak="Makulerad felregistrering", kanal="makulering", aktor_id=aktor[1])
        # En makulerad handling räknas inte längre i ärendets bevarandetid.
        arende_bevaras_till_uppdatera(conn, conn.execute("SELECT arende_id FROM handling WHERE id = ?",
                                                         (handling_id,)).fetchone()[0])
    _skriv_journal(conn, gallringsjournal_sokvag(), {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "handling_ids": [handling_id],
        "beslut_id": None, "makulering": orsak, "aktor": list(aktor)})
    return orsak


# ============================================================
# Ta bort en handling ur ett ärende (beslut av användaren 2026-09-28)
# ============================================================

def ur_arende_hinder(conn, handling_id):
    """Varför handlingen inte kan tas bort ur sitt ärende, eller None."""
    h = conn.execute("SELECT h.arende_id, a.status FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                     "WHERE h.id = ?", (handling_id,)).fetchone()
    if not h or not h["arende_id"]:
        return "Handlingen ligger inte i något ärende."
    if h["status"] == "AVSLUTAD":
        return "Ärendet är avslutat. Öppna det igen först."
    if conn.execute("SELECT 1 FROM begaran WHERE kalla_handling_id = ?", (handling_id,)).fetchone():
        return "Handlingen är själva begäran i ärendet."
    if conn.execute("SELECT 1 FROM begaran WHERE svar_handling_id = ?", (handling_id,)).fetchone():
        return "Handlingen är svaret på begäran i ärendet."
    if conn.execute("SELECT 1 FROM beslut b JOIN fil f ON f.id = b.dokument_fil_id WHERE f.handling_id = ?",
                    (handling_id,)).fetchone():
        return "Handlingen är ett beslut i ärendet."
    return None


def handling_ur_arende(conn, handling_id, aktor=("SYSTEM", None)):
    """Ta bort handlingen ur sitt ärende. Handlingen finns kvar i diariet, utan ärende, och kan läggas i ett annat."""
    hinder = ur_arende_hinder(conn, handling_id)
    if hinder:
        raise ValueError(hinder)
    fore = conn.execute("SELECT arende_id FROM handling WHERE id = ?", (handling_id,)).fetchone()[0]
    with conn:
        conn.execute("UPDATE handling SET arende_id = NULL WHERE id = ?", (handling_id,))
        logg(conn, aktor[0], "UPDATE", "handling", handling_id, fore=json.dumps({"arende_id": fore}),
             efter=json.dumps({"arende_id": None}), kanal="ur_arende", aktor_id=aktor[1])
        arende_bevaras_till_uppdatera(conn, fore)  # ärendet speglar sina handlingar (2026-11-10)
    return fore


# --- Dataskydd: förlängd tid för en GDPR-begäran, begränsad behandling (användaren 2026-11-04) ---------------------

def _plus_manader(t, n):
    """Samma dag n månader senare, eller månadens sista dag."""
    import calendar
    m = t.month - 1 + n
    year, month = t.year + m // 12, m % 12 + 1
    return t.replace(year=year, month=month, day=min(t.day, calendar.monthrange(year, month)[1]))


def begaran_gdpr_forlang(conn, begaran_id, skal, aktor_id, now=None):
    """Förläng tiden för en GDPR-begäran med två månader (artikel 12.3): tre månader från att den kom in. Bara en
    gång, medan begäran är öppen och inom den första månaden. Skälet sparas och loggas. Personen ska få veta det inom
    den första månaden (mallen gdpr_forlangning). Returnerar det nya tidsmålet."""
    now = now or stockholm_now()
    b = conn.execute("SELECT b.mottagen_at, b.tidsmal_at, b.status, b.forlangd_at, a.typ FROM begaran b "
                     "JOIN arende a ON a.id = b.arende_id WHERE b.id = ?", (begaran_id,)).fetchone()
    if not b:
        raise LookupError("Begäran finns inte.")
    if b["typ"] != "BEGARAN_GDPR":
        raise ValueError("Bara en begäran enligt GDPR kan förlängas så här.")
    if b["status"] != "NY":
        raise ValueError("Begäran är redan besvarad.")
    if b["forlangd_at"]:
        raise ValueError("Tiden är redan förlängd. Den kan bara förlängas en gång.")
    mottagen = datetime.fromisoformat(b["mottagen_at"])
    if now > gdpr_tidsmal(mottagen if mottagen.tzinfo else mottagen.replace(tzinfo=ZoneInfo("Europe/Stockholm"))):
        raise ValueError("Den första månaden har gått. Tiden kan bara förlängas inom den första månaden.")
    skal = " ".join(str(skal or "").split())
    if len(skal) < 10:
        raise ValueError("Skriv varför ni behöver mer tid, till exempel att begäran är omfattande.")
    if len(skal) > 1000:
        raise ValueError("Skälet får vara högst 1000 tecken.")
    ny = _plus_manader(mottagen, 3)
    with conn:
        conn.execute("UPDATE begaran SET tidsmal_at = ?, forlangd_at = ?, forlangd_av = ?, forlangd_skal = ? WHERE id = ?",
                     (ny.isoformat(), now.isoformat(timespec="seconds"), int(aktor_id), skal, begaran_id))
        logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=str(aktor_id), orsak="GDPR artikel 12.3",
             fore=json.dumps({"tidsmal_at": b["tidsmal_at"]}),
             efter=json.dumps({"tidsmal_at": ny.isoformat(), "forlangd": True, "skal": skal}, ensure_ascii=False))
    return ny


def handling_begransa(conn, handling_id, skal, aktor_id, now=None):
    """Begränsa behandlingen av en handling (artikel 18): den bevaras och kan begäras ut (varje utlämnande prövas),
    men den gallras inte och AI-stödet använder den inte, tills begränsningen upphör."""
    skal = " ".join(str(skal or "").split())
    if len(skal) < 5:
        raise ValueError("Skriv varför behandlingen begränsas, till exempel ärendenumret för GDPR-begäran.")
    if len(skal) > 500:
        raise ValueError("Skälet får vara högst 500 tecken.")
    h = conn.execute("SELECT gallrad_at, makulerad_at, begransad_at FROM handling WHERE id = ?", (handling_id,)).fetchone()
    if not h:
        raise LookupError("Handlingen finns inte.")
    if h["gallrad_at"] or h["makulerad_at"]:
        raise ValueError("Handlingen är gallrad eller makulerad.")
    if h["begransad_at"]:
        raise ValueError("Behandlingen är redan begränsad.")
    with conn:
        conn.execute("UPDATE handling SET begransad_at = ?, begransad_av = ?, begransad_skal = ? WHERE id = ?",
                     ((now or stockholm_now()).isoformat(timespec="seconds"), int(aktor_id), skal, handling_id))
        logg(conn, "ANVANDARE", "UPDATE", "handling", handling_id, aktor_id=str(aktor_id), orsak="GDPR artikel 18",
             efter=json.dumps({"begransad": True, "skal": skal}, ensure_ascii=False))


def handling_begransning_upphor(conn, handling_id, aktor_id):
    """Begränsningen upphör. Personen ska ha fått veta det innan (artikel 18.3)."""
    h = conn.execute("SELECT begransad_at, begransad_skal FROM handling WHERE id = ?", (handling_id,)).fetchone()
    if not h:
        raise LookupError("Handlingen finns inte.")
    if not h["begransad_at"]:
        raise ValueError("Behandlingen är inte begränsad.")
    with conn:
        conn.execute("UPDATE handling SET begransad_at = NULL, begransad_av = NULL, begransad_skal = NULL WHERE id = ?",
                     (handling_id,))
        logg(conn, "ANVANDARE", "UPDATE", "handling", handling_id, aktor_id=str(aktor_id), orsak="GDPR artikel 18.3",
             fore=json.dumps({"begransad_at": h["begransad_at"], "skal": h["begransad_skal"]}, ensure_ascii=False),
             efter=json.dumps({"begransad": False}))


def begransade(conn):
    """Id för handlingar med begränsad behandling (artikel 18). AI-stödet använder dem inte (mcp_server, prejudikat_sok)."""
    return {r[0] for r in conn.execute("SELECT id FROM handling WHERE begransad_at IS NOT NULL")}


GALLRINGSSTOPP_TYPER = {
    "TVIST": "Tvist eller rättslig process",
    "TILLSYN": "Tillsyn eller granskning",
    "BEGARAN": "Pågående begäran eller överklagande",
    "ANNAT": "Annat skäl",
}


def gallringshinder(conn, handling_id):
    """Returnerar varför handlingen inte får gallras just nu (utöver ålder/bevarandetid), eller None.

    Kontrollerar manuellt gallringsstopp på handlingen eller dess ärenden, GDPR art. 18, öppen begäran,
    pågående överklagande och öppet tillsynsärende (GS2, docs/plan/2026-12-08_atkomstlogg_gallringsstopp_paminnelser.md)."""
    h = conn.execute(
        "SELECT id, arende_id, begransad_at, gallringsstopp_at, gallringsstopp_typ, gallringsstopp_skal "
        "FROM handling WHERE id = ?",
        (handling_id,),
    ).fetchone()
    if not h:
        return None
    if h["gallringsstopp_at"]:
        etikett = GALLRINGSSTOPP_TYPER.get(h["gallringsstopp_typ"] or "", "Gallringsstopp")
        return f"Gallringsstopp ({etikett}): {h['gallringsstopp_skal'] or ''}".rstrip(": ")
    if h["begransad_at"]:
        return "Begränsad behandling (GDPR artikel 18)"

    arende_ids = []
    if h["arende_id"]:
        arende_ids.append(h["arende_id"])
    arende_ids += [r[0] for r in conn.execute(
        "SELECT arende_id FROM handling_lank WHERE handling_id = ?", (handling_id,)
    ).fetchall()]
    if arende_ids:
        ph = ",".join("?" * len(arende_ids))
        stopp_a = conn.execute(
            f"SELECT arende_nr, gallringsstopp_typ, gallringsstopp_skal FROM arende "
            f"WHERE id IN ({ph}) AND gallringsstopp_at IS NOT NULL LIMIT 1",
            arende_ids,
        ).fetchone()
        if stopp_a:
            etikett = GALLRINGSSTOPP_TYPER.get(stopp_a["gallringsstopp_typ"] or "", "Gallringsstopp")
            return f"Gallringsstopp på ärende {stopp_a['arende_nr']} ({etikett}): {stopp_a['gallringsstopp_skal'] or ''}".rstrip(": ")
        tillsyn_a = conn.execute(
            f"SELECT arende_nr FROM arende WHERE id IN ({ph}) AND typ = 'TILLSYN' AND status = 'OPPEN' LIMIT 1",
            arende_ids,
        ).fetchone()
        if tillsyn_a:
            return f"Pågående tillsynsärende ({tillsyn_a['arende_nr']})"

    # Öppen begäran (handlingen begärd eller är själva begäran).
    if conn.execute(
        "SELECT 1 FROM begaran b WHERE b.status IN ('NY', 'BESLUTAD') AND (b.kalla_handling_id = ? "
        "OR EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id AND bh.handling_id = ?)) LIMIT 1",
        (handling_id, handling_id),
    ).fetchone():
        return "Ingår i en öppen begäran"

    # Pågående överklagande (eller ändrande dom som ännu inte åtgärdats), via begäran eller direkt i överklagandeärendet.
    ov_aktiv = (
        "(o.status IN ('OVERKLAGAD', 'OVERLAMNAD') OR o.omprovning_pagar = 1 "
        "OR (o.status = 'AVGJORD' AND o.dom_utfall IN ('BIFOLLS', 'BIFOLLS_DELVIS', 'ATERFORVISADES') "
        "AND o.dom_atgardad_at IS NULL))"
    )
    ov_villkor = [
        "o.handling_id = ?",
        "o.yttrande_handling_id = ?",
        "o.paket_handling_id = ?",
        "o.begaran_id IN (SELECT begaran_id FROM begaran_handling WHERE handling_id = ?)",
        "o.begaran_id IN (SELECT id FROM begaran WHERE kalla_handling_id = ?)",
    ]
    ov_par = [handling_id, handling_id, handling_id, handling_id, handling_id]
    if arende_ids:
        ph = ",".join("?" * len(arende_ids))
        ov_villkor.append(f"o.arende_id IN ({ph})")
        ov_par.extend(arende_ids)
    if conn.execute(
        f"SELECT 1 FROM overklagande o WHERE {ov_aktiv} AND ({' OR '.join(ov_villkor)}) LIMIT 1",
        ov_par,
    ).fetchone():
        return "Ingår i ett pågående överklagande"
    return None


def gallringsstopp_satt(conn, tabell, objekt_id, typ, skal, aktor_id, now=None):
    """Sätt manuellt gallringsstopp på en handling eller ett ärende (GS3)."""
    if tabell not in ("handling", "arende"):
        raise ValueError("Ogiltig tabell.")
    typ = str(typ or "").strip().upper()
    if typ not in GALLRINGSSTOPP_TYPER:
        raise ValueError(("typ", "Välj typ av gallringsstopp i listan."))
    skal = " ".join(str(skal or "").split())
    if len(skal) < 5:
        raise ValueError(("skal", "Skriv varför gallringen ska stoppas (minst 5 tecken, inga namn)."))
    if len(skal) > 500:
        raise ValueError(("skal", "Skälet får vara högst 500 tecken."))
    if PERSONNUMMER_RE.search(skal):
        raise ValueError(("skal", "Skriv inga personnummer i skälet."))
    if tabell == "handling":
        rad = conn.execute(
            "SELECT gallrad_at, makulerad_at, gallringsstopp_at FROM handling WHERE id = ?", (objekt_id,)
        ).fetchone()
        if not rad:
            raise LookupError("Handlingen finns inte.")
        if rad["gallrad_at"] or rad["makulerad_at"]:
            raise ValueError(("skal", "Handlingen är redan gallrad eller makulerad."))
    else:
        rad = conn.execute("SELECT gallringsstopp_at FROM arende WHERE id = ?", (objekt_id,)).fetchone()
        if not rad:
            raise LookupError("Ärendet finns inte.")
    if rad["gallringsstopp_at"]:
        raise ValueError(("skal", "Gallringsstopp gäller redan."))
    nu = (now or stockholm_now()).isoformat(timespec="seconds")
    with conn:
        conn.execute(
            f"UPDATE {tabell} SET gallringsstopp_at = ?, gallringsstopp_av = ?, "
            f"gallringsstopp_typ = ?, gallringsstopp_skal = ? WHERE id = ?",
            (nu, int(aktor_id), typ, skal, objekt_id),
        )
        # Inga namn/fritexter i audit_logg: bara typ och om stoppet är på (AGENTS.md §5).
        logg(conn, "ANVANDARE", "UPDATE", tabell, objekt_id, aktor_id=str(aktor_id), orsak="Gallringsstopp",
             efter=json.dumps({"gallringsstopp": True, "typ": typ}, ensure_ascii=False))


def gallringsstopp_hav(conn, tabell, objekt_id, aktor_id):
    """Häv manuellt gallringsstopp på en handling eller ett ärende (GS3)."""
    if tabell not in ("handling", "arende"):
        raise ValueError("Ogiltig tabell.")
    rad = conn.execute(
        f"SELECT gallringsstopp_at, gallringsstopp_typ FROM {tabell} WHERE id = ?", (objekt_id,)
    ).fetchone()
    if not rad:
        raise LookupError("Handlingen finns inte." if tabell == "handling" else "Ärendet finns inte.")
    if not rad["gallringsstopp_at"]:
        raise ValueError(("skal", "Inget manuellt gallringsstopp gäller."))
    with conn:
        conn.execute(
            f"UPDATE {tabell} SET gallringsstopp_at = NULL, gallringsstopp_av = NULL, "
            f"gallringsstopp_typ = NULL, gallringsstopp_skal = NULL WHERE id = ?",
            (objekt_id,),
        )
        logg(conn, "ANVANDARE", "UPDATE", tabell, objekt_id, aktor_id=str(aktor_id), orsak="Gallringsstopp hävt",
             fore=json.dumps({"gallringsstopp_at": rad["gallringsstopp_at"], "typ": rad["gallringsstopp_typ"]}, ensure_ascii=False),
             efter=json.dumps({"gallringsstopp": False}))


# Det som bara hör till ärendets struktur och får följa med när ärendet tas bort. Allt annat som pekar på ärendet är
# egen dokumentation eller en egen process, och stoppar borttagningen (arende_ta_bort_hinder).
_ARENDE_STRUKTUR = ("arende_uppgift", "arende_inbjudan", "arende_forslag", "klagomal", "klagomal_fraga", "klagomal_handelse")


def arende_ersatt(conn, arende_id, typ, rubrik=None, aktor=("SYSTEM", None)):
    """Rätta ett ärende som har fel sida om elevhälsans spärr: ett elevärende som skulle vara ett vanligt ärende, eller
    tvärtom (docs/plan/2026-12-10_skannade_sidor_och_felregistrerat_arende.md, F1–F4).

    Typen bestämmer vem som ser ärendet, så ärendet byter inte typ. Ett nytt ärende av rätt typ skapas, och handlingarna
    flyttas dit med sina diarienummer. Det gamla ärendet finns kvar, avslutat och markerat med ersatt_av: det tas inte
    bort, eftersom det inte finns någon gallringsregel för det (29 kap. 16 f § skollagen, från 2029 arkivlagen 10 §). Deltagare, uppgifter och anteckningar
    stannar i det gamla ärendet. Returnerar det nya ärendets id."""
    a = conn.execute("SELECT * FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if a is None:
        raise LookupError("arende")
    if a["ersatt_av"]:
        raise ValueError("Ärendet är redan ersatt av ett annat ärende.")
    if a["typ"] not in ARENDE_TYPER or typ not in ARENDE_TYPER:
        raise ValueError("Välj en typ i listan. En begäran byter inte typ.")
    if a["status"] != "OPPEN":
        raise ValueError("Ärendet är avslutat. Öppna det igen först.")
    from . import klagomal
    if a["typ"] == klagomal.TYP and klagomal.paborjat(conn, arende_id):
        raise ValueError("Klagomålet har börjat hanteras. Då byter ärendet inte typ.")
    for tabell, vad in (("beslut", "ett beslut"), ("begaran", "en begäran"),
                        ("huvudman_anmalan", "en anmälan till huvudmannen"), ("overklagande", "ett överklagande")):
        if conn.execute(f"SELECT 1 FROM {tabell} WHERE arende_id = ? LIMIT 1", (arende_id,)).fetchone():
            raise ValueError(f"Ärendet har {vad}. Det hör till ärendet och flyttas inte. Avsluta ärendet i stället, "
                             "och lägg ett nytt ärende av rätt typ för det som kommer sedan.")
    handlingar = [r[0] for r in conn.execute("SELECT id FROM handling WHERE arende_id = ? ORDER BY id", (arende_id,))]
    for hid in handlingar:
        hinder = ur_arende_hinder(conn, hid)
        if hinder:
            raise ValueError(f"Handling {hid} kan inte flyttas. {hinder}")
    ny = arende_skapa(conn, rubrik or a["rubrik"], typ=typ, aktor=aktor)
    nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (ny,)).fetchone()[0]
    with conn:
        conn.execute("UPDATE handling SET arende_id = ? WHERE arende_id = ?", (ny, arende_id))
        for hid in handlingar:
            logg(conn, aktor[0], "UPDATE", "handling", hid, fore=json.dumps({"arende_id": arende_id}),
                 efter=json.dumps({"arende_id": ny}), kanal="arende_ersatt", aktor_id=aktor[1])
        conn.execute("UPDATE arende SET ersatt_av = ?, status = 'AVSLUTAD', avslutad_at = ? WHERE id = ?",
                     (ny, stockholm_now().isoformat(), arende_id))
        logg(conn, aktor[0], "UPDATE", "arende", arende_id, fore=json.dumps({"typ": a["typ"], "status": a["status"]}),
             efter=json.dumps({"ersatt_av": ny, "nr": nr, "typ": typ, "status": "AVSLUTAD", "handlingar": handlingar}),
             kanal="arende_ersatt", aktor_id=aktor[1])
        arende_bevaras_till_uppdatera(conn, arende_id)
        arende_bevaras_till_uppdatera(conn, ny)
    return ny


def arende_ta_bort_hinder(conn, arende_id):
    """Varför ärendet inte får tas bort, som en mening till användaren. None: det får tas bort.

    Bara ett ärende utan egen dokumentation tas bort (beslut B2 2026-11-11, granskningen samma dag: förut gick ett
    avslutat kränkningsärende med deltagare och ifyllda uppgifter att ta bort). Att ta bort är till för ärenden som
    skapades fel. Handlingarna är aldrig ett hinder: de ligger kvar i diariet."""
    a = conn.execute("SELECT * FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if a is None:
        raise LookupError("ärendet finns inte")
    if a["typ"] in BEGARAN_TYPER:
        return "En begäran tas inte bort här. Makulera den i stället, så att numret och skälet står kvar."
    if a["typ"] in ELEVARENDE_TYPER:
        return "Ett elevärende tas inte bort. Dokumentationen ska finnas kvar. Avsluta ärendet i stället."
    if a["typ"] == "PU_INCIDENT":
        return "En personuppgiftsincident tas inte bort. Den ska vara dokumenterad. Avsluta ärendet i stället."
    if a["status"] == "AVSLUTAD":
        return "Ärendet är avslutat. Ett avslutat ärende tas inte bort."
    if (a["avslut_anteckning"] or "").strip():
        return "Ärendet har ett skrivet resultat. Det tas inte bort."
    if conn.execute("SELECT 1 FROM arende_deltagare WHERE arende_id = ?", (arende_id,)).fetchone():
        return "Ärendet har deltagare. Ta bort dem först, eller avsluta ärendet i stället."
    if conn.execute("SELECT 1 FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NOT NULL", (arende_id,)).fetchone():
        return "Ärendet har en uppgift som är gjord. Avsluta ärendet i stället."
    lank = conn.execute("SELECT typ FROM arende_lank WHERE from_id = ? OR till_id = ? ORDER BY typ = 'RELATERAT'",
                        (arende_id, arende_id)).fetchone()
    if lank and lank["typ"] != "RELATERAT":
        # Kopplingen till ett överklagande går inte att ta bort (overklagande.lankar): säg det (X24, junioren 2026-11-13).
        return "Ärendet hör ihop med ett överklagande. Det tas inte bort."
    if lank:
        return "Ärendet hör ihop med ett annat ärende. Ta bort kopplingen först."
    from . import klagomal
    if klagomal.paborjat(conn, arende_id):
        return "Klagomålet har börjat hanteras. Det tas inte bort. Avsluta ärendet i stället."
    # Allt annat som pekar på ärendet (begäran, beslut, överklagande, anmälan till huvudmannen, komplettering och det
    # som kommer senare): varje främmande nyckel till arende, vad kolumnen än heter.
    for (tabell,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        if tabell in ("handling", "arende", "arende_deltagare", "arende_lank", *_ARENDE_STRUKTUR):
            continue
        for fk in conn.execute(f'PRAGMA foreign_key_list("{tabell}")').fetchall():
            if fk[2] == "arende" and conn.execute(
                    f'SELECT 1 FROM "{tabell}" WHERE "{fk[3]}" = ? LIMIT 1', (arende_id,)).fetchone():
                return (f"Ärendet har en {tabell.replace('_', ' ')} som hör till ett eget flöde. "
                        "Ta hand om den först, eller avsluta ärendet i stället.")
    return None


def arende_ta_bort(conn, arende_id, aktor=("ANVANDARE", None), roll=None):
    """Ta bort ett ärende: strukturen, inte handlingarna (användaren 2026-11-10).

    Ärendet är en struktur (rubrik, typ, nummer), inte en handling. Handlingarna i det ligger kvar i diariet med sina
    diarienummer och bevarandetider; de kopplas loss (arende_id blir NULL). Det som bara hörde till strukturen
    (uppgifter som inte är gjorda, inbjudningar, ärendeförslag, ett klagomål utan gjorda steg) tas bort.
    Ett ärende med egen dokumentation tas inte bort (arende_ta_bort_hinder: ValueError med skälet).
    Numret används aldrig igen: det sparas i arende_borttaget (beslut B3 2026-11-11). Loggraden har numret, typen och
    handlingarna som släpptes, inte rubriken. Returnerar antalet lossade handlingar."""
    hinder = arende_ta_bort_hinder(conn, arende_id)
    if hinder:
        raise ValueError(hinder)
    a = conn.execute("SELECT arende_nr, typ FROM arende WHERE id = ?", (arende_id,)).fetchone()
    handlingar = [r[0] for r in conn.execute("SELECT id FROM handling WHERE arende_id = ?", (arende_id,))]
    with conn:
        conn.execute("UPDATE handling SET arende_id = NULL WHERE arende_id = ?", (arende_id,))
        for tabell in _ARENDE_STRUKTUR:
            conn.execute(f"DELETE FROM {tabell} WHERE arende_id = ?", (arende_id,))
        conn.execute("DELETE FROM arende WHERE id = ?", (arende_id,))
        conn.execute("INSERT INTO arende_borttaget (arende_nr, arende_id, typ, borttagen_at, roll) VALUES (?, ?, ?, ?, ?)",
                     (a["arende_nr"], arende_id, a["typ"], stockholm_now().isoformat(), roll))
        logg(conn, aktor[0], "DELETE", "arende", arende_id,
             fore=json.dumps({"arende_nr": a["arende_nr"], "typ": a["typ"], "handlingar_slappta": handlingar},
                             ensure_ascii=False),
             orsak="Ärendet borttaget: strukturen togs bort, handlingarna ligger kvar i diariet", aktor_id=aktor[1])
    return len(handlingar)
