"""Kalendarium: när styrdokument, planen, lagwikin, gallringen och egna avtal ska ses över eller uppdateras.

Påminnelser i god tid: på Idag och med e-post till registratorerna (användaren 2026-10-18). Händelserna från
systemet räknas fram varje gång. Egna händelser (till exempel ett avtal som ska förnyas) sparas i tabellen kalender.
Hela kalendariet kan laddas ner som en .ics-fil till styrelsens kalender.
"""
import hashlib
import json
import os
import time
from datetime import date, datetime, timedelta, timezone

from .db import logg

PAMINN_DAGAR = 30  # standard: påminnelse en månad före
UPPREPA = {0: "Ingen upprepning", 12: "Varje år", 24: "Vartannat år", 36: "Var tredje år", 60: "Vart femte år"}


def forbered(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS kalender (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titel TEXT NOT NULL,
            beskrivning TEXT,
            datum TEXT NOT NULL,
            upprepa_manader INTEGER NOT NULL DEFAULT 0,
            paminn_dagar INTEGER NOT NULL DEFAULT 30,
            skapad_at TEXT NOT NULL,
            skapad_av TEXT
        );
        CREATE TABLE IF NOT EXISTS kalender_paminnelse (nyckel TEXT PRIMARY KEY, skickad_at TEXT NOT NULL);
    """)


def _idag():
    from .service import stockholm_now
    return stockholm_now().date()


def plus_manader(d, n):
    import calendar
    ar, man = divmod(d.month - 1 + n, 12)
    ar += d.year
    return date(ar, man + 1, min(d.day, calendar.monthrange(ar, man + 1)[1]))


def _datum(s):
    try:
        return datetime.fromisoformat(str(s)).date()
    except (TypeError, ValueError):
        return None


def _fil(d):
    """Länken till själva dokumentet: handlingen i diariet. Ett utkast har ingen handling ännu."""
    hid = d.get("handling_id")
    return f"/handlingar/{hid}" if hid else None


def _installning(conn, nyckel):
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()
    return (r[0] or "").strip() if r else ""


def pub_behovs(conn):
    """Sant när personuppgiftsbiträdesavtal saknas men externt biträde (molnkopia eller extern e-post) är inställt (PM2)."""
    from . import styrdokument
    pub = next((d for d in styrdokument.oversikt(conn) if d["nyckel"] == "personuppgiftsbitradesavtal"), None)
    if not pub or pub["kod"] != "SAKNAS":
        return []
    tjanster = []
    if _installning(conn, "backup_moln"):
        tjanster.append("molnkopia")
    if _installning(conn, "smtp_host") or (os.environ.get("DIARIUM_SMTP_HOST") or "").strip():
        tjanster.append("utgående e-post (SMTP)")
    if (os.environ.get("IMAP_HOST") or "").strip():
        tjanster.append("inkommande e-post (IMAP)")
    return tjanster


def arkivmyndighet_status(conn):
    """Status för samråd med kommunens arkivmyndighet inför 2029 (PM3). Dict eller None om inte markerat som klart."""
    ra = _installning(conn, "arkivmyndighet_kontaktad")
    if not ra:
        return None
    try:
        d = json.loads(ra)
        return d if isinstance(d, dict) and d.get("at") else None
    except ValueError:
        return {"at": ra, "notering": ""}


def arkivmyndighet_spara(conn, klar, notering, user):
    """Markera samråd med kommunens arkivmyndighet som klart (klar=True) eller ångra (klar=False) (PM3)."""
    notering = " ".join(str(notering or "").split())[:300]
    from .service import stockholm_now
    with conn:
        if klar:
            varde = json.dumps({
                "at": stockholm_now().date().isoformat(),
                "av": str(user["id"]),
                "notering": notering,
            }, ensure_ascii=False)
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('arkivmyndighet_kontaktad', ?)", (varde,))
            logg(conn, "ANVANDARE", "UPDATE", "installning", "arkivmyndighet_kontaktad", aktor_id=str(user["id"]),
                 efter=json.dumps({"klar": True}))
        else:
            conn.execute("DELETE FROM installning WHERE nyckel = 'arkivmyndighet_kontaktad'")
            logg(conn, "ANVANDARE", "DELETE", "installning", "arkivmyndighet_kontaktad", aktor_id=str(user["id"]),
                 efter=json.dumps({"klar": False}))


# Artikel 35.11 kräver översyn när risken ändras; året är skolans rutin (användaren 2026-12-09).
OVERSYN_DPIA = ("Se över konsekvensbedömningen. Lagen (GDPR artikel 35.11) kräver översyn när risken ändras, till exempel "
                "vid en ny AI-modell, en ny funktion, en ny molntjänst eller en incident. Att se över den varje år är "
                "skolans rutin.")


def _system(conn, idag):
    """Händelserna som följer av lagarna och läget i diariet."""
    from . import styrdokument, lagkallor
    from .styrdokument import OVERSYN_DAGAR
    ut, saknas = [], {}
    for d in styrdokument.oversikt(conn):
        if d["kod"] in ("GALLER", "SASES_OVER") and _datum(d.get("datum")):
            nar = _datum(d["datum"]) + timedelta(days=OVERSYN_DAGAR)
            ut.append({"datum": nar, "titel": f"Se över: {d['titel']}", "kalla": "Styrdokument", "paminn": 60,
                       "text": OVERSYN_DPIA if d["nyckel"] == "konsekvensbedomning" or d["nyckel"].startswith("dpia_") else
                       f"Styrelsen ser över dokumentet varje år. Lagstöd: {d['lagstod']}.", "lank": d["lank"],
                       # Raden länkar till dokumentet självt, inte bara till sidan där det ändras (K1, 2026-11-12).
                       "fil": _fil(d)})
        elif d["kod"] == "UNDERSKRIFT":
            ut.append({"datum": max(date(d["kravs"], 1, 1), idag), "titel": f"Skriv under: {d['titel']}",
                       "kalla": "Styrdokument", "paminn": 120, "lank": d["lank"], "fil": _fil(d),
                       "text": f"Utkastet väntar på styrelsens underskrift. Krävs från {d['kravs']}."})
        elif d["kod"] == "SAKNAS" and not d.get("vid_behov"):
            # Varje saknat obligatoriskt dokument länkar till sin sida, där mallen finns och dokumentet görs (regel L1).
            saknas.setdefault(d["kravs"], []).append({"titel": d["titel"], "lank": d["lank"]})
    for ar, lista in sorted(saknas.items()):
        titlar = [x["titel"] for x in lista]
        ut.append({"datum": max(date(ar, 1, 1), idag), "kalla": "Styrdokument", "paminn": 120,
                   "lank": "/installningar/styrdokument" if len(lista) > 1 else lista[0]["lank"],
                   "titel": f"{len(titlar)} styrdokument ska finnas" if len(titlar) > 1 else f"Ska finnas: {titlar[0]}",
                   "text": f"Krävs från 1 januari {ar}: " + ", ".join(titlar) + ".", "lista": lista})
    # Lagwikin kontrolleras mot lagtexten i januari (och juli), enligt inställningen.
    lagkallor.forbered(conn)
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'lagwiki_intervall'").fetchone()
    intervall = rad[0] if rad else "AR"
    if intervall != "AV":
        nasta = min(x for x in (date(idag.year, 1, 15), date(idag.year, 7, 15), date(idag.year + 1, 1, 15))
                    if x >= idag and (intervall != "AR" or x.month == 1))
        ut.append({"datum": nasta, "titel": "Lagwikin kontrolleras mot lagtexten", "kalla": "Lagwiki", "paminn": 14,
                   "text": "AI-stödet jämför lagwikin med lagtexten. Registratorn granskar och godkänner ändringarna.",
                   "lank": "/installningar/lagwiki"})
    # Gallring: den första handlingen vars bevarandetid går ut.
    g = conn.execute("SELECT MIN(bevaras_till), COUNT(*) FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL "
                     "AND begransad_at IS NULL AND gallringsstopp_at IS NULL AND bevaras_till IS NOT NULL").fetchone()
    from .skolregister_gallring import forsta_dag
    dagar = [d for d in (g[0] and _datum(g[0]), forsta_dag(conn)) if d]
    if dagar:
        ut.append({"datum": min(dagar), "titel": "Handlingar och uppgifter kan gallras", "kalla": "Gallring", "paminn": 60,
                   "text": "Bevarandetiden går ut för den första handlingen eller den första personen i skolregistret som har slutat. Den som har delegation att besluta gallrar "
                           "på sidan Gallring, enligt informationshanteringsplanen och styrelsens beslut om gallring.",
                   "lank": "/gallring"})
    # PM2: Påminnelse om PUB-avtal bara när externt biträde faktiskt är inställt och PUB saknas.
    pub_tj = pub_behovs(conn)
    if pub_tj:
        ut.append({
            "datum": max(date(2027, 1, 1), idag),
            "titel": "Teckna personuppgiftsbiträdesavtal (PUB)",
            "kalla": "Dataskydd",
            "paminn": 120,
            "lank": "/installningar/styrdokument/personuppgiftsbitradesavtal",
            "text": f"Ni har ställt in {', '.join(pub_tj)}. Kontrollera att personuppgiftsbiträdesavtal (GDPR art. 28) "
                    "finns med leverantören och registrera det under Styrdokument.",
        })
    # PM3: Samråd med kommunens arkivmyndighet inför 2029 (om inte redan klarmarkerat).
    if idag <= date(2029, 1, 1) and not arkivmyndighet_status(conn):
        kommun = _installning(conn, "huvudman_kommuner")
        k_txt = f" ({kommun})" if kommun else ""
        ut.append({
            "datum": date(2028, 3, 1),
            "titel": "Samråd med kommunens arkivmyndighet inför 2029",
            "kalla": "Arkiv",
            "paminn": 365,
            "lank": "/kalendarium#arkivmyndighet",
            "text": f"Kontakta kommunens arkivmyndighet{k_txt} om leveransformat (FGS/PDF/A), "
                    "leveransöverenskommelse och gallringsbeslut (arkivlagen 8 och 10 §§). "
                    "Har ni redan haft kontakt kan du markera samrådet som klart här.",
        })
    # Arkivpaketet för förra året, och övergången till de fulla reglerna 2029.
    feb = date(idag.year if idag <= date(idag.year, 2, 1) else idag.year + 1, 2, 1)
    if feb.year - 1 < 2027:
        feb = date(2028, 2, 1)  # de första allmänna handlingarna är från 2027
    ut.append({"datum": feb, "titel": f"Spara arkivpaketet för {feb.year - 1}", "kalla": "Arkiv", "paminn": 30,
               "text": "Systemadminen exporterar förra årets handlingar som arkivpaket (E-ARK, FGS), under Säkerhetskopia. Förvara det säkert. Från 2029 "
                       "lämnas paketen till kommunens arkivmyndighet enligt deras anvisningar.",
               "lank": "/sakerhetskopia#exporter"})
    if idag <= date(2029, 1, 1):
        ut.append({"datum": date(2029, 1, 1), "titel": "Nya regler: arkivlagen och registrering gäller fullt ut",
                   "kalla": "Lag", "paminn": 180, "lank": "/wiki",
                   "text": "Från 2029 gäller arkivlagen och registreringen (5 kap. OSL) fullt ut, och kommunen blir "
                           "arkivmyndighet. Arkivbeskrivning och arkivförteckning ska finnas."})
    return ut


# Länkar som bara vissa roller kan öppna. Andra ser rubriken utan länk.
LANK_ROLLER = {"/installningar": ("ADMIN", "SYSADMIN"), "/sakerhetskopia": ("SYSADMIN",)}


def _far_oppna(lank, roll):
    return not any(lank.startswith(p) and roll not in r for p, r in LANK_ROLLER.items())


def for_roll(handelser_, roll):
    for h in handelser_:
        if h.get("lank") and not _far_oppna(h["lank"], roll):
            h["lank"] = None
        for x in h.get("lista") or []:
            if x.get("lank") and not _far_oppna(x["lank"], roll):
                x["lank"] = None
    return handelser_


def egna(conn):
    forbered(conn)
    return [dict(r) for r in conn.execute("SELECT * FROM kalender ORDER BY datum, id")]


def handelser(conn, idag=None, manader=36):
    """Alla händelser fram till ett antal månader framåt, sorterade. snart: dags för påminnelse. sen: datumet har passerat."""
    idag = idag or _idag()
    ut = _system(conn, idag)
    for e in egna(conn):
        ut.append({"datum": _datum(e["datum"]), "titel": e["titel"], "text": e["beskrivning"] or "", "kalla": "Eget",
                   "paminn": e["paminn_dagar"], "lank": None, "id": e["id"],
                   "upprepa": UPPREPA.get(e["upprepa_manader"], f"var {e['upprepa_manader']} månad")})
    slut = plus_manader(idag, manader)
    ut = [h for h in ut if h["datum"] and h["datum"] <= slut]
    for h in ut:
        h["sen"] = h["datum"] < idag
        h["snart"] = h["datum"] <= idag + timedelta(days=h["paminn"])
        h["nyckel"] = f"{h['kalla']}:{h['titel']}:{h['datum'].isoformat()}"
    return sorted(ut, key=lambda h: (h["datum"], h["titel"]))


def snart(conn, idag=None):
    return [h for h in handelser(conn, idag) if h["snart"]]


def lagg_till(conn, titel, datum, upprepa, paminn, beskrivning, user):
    titel, beskrivning = " ".join(str(titel or "").split()), str(beskrivning or "").strip()
    if not titel or len(titel) > 120:
        raise ValueError("Skriv en rubrik, högst 120 tecken.")
    d = _datum(datum)
    if not d:
        raise ValueError("Skriv ett datum, till exempel 2027-06-30.")
    try:
        upprepa, paminn = int(upprepa or 0), int(paminn or PAMINN_DAGAR)
    except ValueError:
        raise ValueError("Välj upprepning och påminnelse i listorna.")
    if upprepa not in UPPREPA or not 0 <= paminn <= 365:
        raise ValueError("Välj upprepning och påminnelse i listorna.")
    forbered(conn)
    from .service import stockholm_now
    with conn:
        kid = conn.execute("INSERT INTO kalender (titel, beskrivning, datum, upprepa_manader, paminn_dagar, skapad_at, skapad_av) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?)", (titel, beskrivning[:2000] or None, d.isoformat(), upprepa,
                                                            paminn, stockholm_now().isoformat(), str(user["id"]))).lastrowid
        logg(conn, "ANVANDARE", "CREATE", "kalender", kid, aktor_id=str(user["id"]),
             efter=json.dumps({"titel": titel, "datum": d.isoformat()}, ensure_ascii=False))
    return kid


def klar(conn, kid, user):
    """Klar: en upprepad händelse flyttas till nästa gång, en enstaka tas bort."""
    forbered(conn)
    r = conn.execute("SELECT * FROM kalender WHERE id = ?", (kid,)).fetchone()
    if not r:
        raise LookupError("Händelsen finns inte.")
    with conn:
        if r["upprepa_manader"]:
            d, idag = _datum(r["datum"]), _idag()
            while True:
                d = plus_manader(d, r["upprepa_manader"])
                if d > idag:
                    break
            conn.execute("UPDATE kalender SET datum = ? WHERE id = ?", (d.isoformat(), kid))
        else:
            conn.execute("DELETE FROM kalender WHERE id = ?", (kid,))
        logg(conn, "ANVANDARE", "UPDATE", "kalender", kid, aktor_id=str(user["id"]),
             efter=json.dumps({"klar": r["datum"]}, ensure_ascii=False))


def ta_bort(conn, kid, user):
    forbered(conn)
    with conn:
        if not conn.execute("DELETE FROM kalender WHERE id = ?", (kid,)).rowcount:
            raise LookupError("Händelsen finns inte.")
        logg(conn, "ANVANDARE", "DELETE", "kalender", kid, aktor_id=str(user["id"]))


def _ics_text(s):
    return str(s).replace("\r\n", "\n").replace("\r", "\n").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics(conn, bas=""):
    """Kalendariet som iCalendar (RFC 5545), med en påminnelse före varje händelse."""
    nu = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    rader = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Autodiarium//Kalendarium//SV", "CALSCALE:GREGORIAN",
             "X-WR-CALNAME:Kalendarium – Diariet"]
    for h in handelser(conn, manader=36):
        d = h["datum"]
        uid = hashlib.sha1(h["nyckel"].encode()).hexdigest()[:20]
        rader += ["BEGIN:VEVENT", f"UID:{uid}@autodiarium", f"DTSTAMP:{nu}", f"DTSTART;VALUE=DATE:{d:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}", f"SUMMARY:{_ics_text(h['titel'])}",
                  f"DESCRIPTION:{_ics_text(h['text'] + (' ' + bas + h['lank'] if h.get('lank') and bas else ''))}",
                  "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_text(h['titel'])}",
                  f"TRIGGER:-P{h['paminn']}D", "END:VALARM", "END:VEVENT"]
    rader.append("END:VCALENDAR")
    return "\r\n".join(rader) + "\r\n"


_senast = [None]


def schema_tick(db_path):
    """En gång i timmen: mejla registratorerna om händelser som är nära. Varje händelse påminns en gång."""
    from .db import connect
    from . import epost
    if (_senast[0] is not None and time.monotonic() - _senast[0] < 3600) or not epost.installd():
        return 0
    _senast[0] = time.monotonic()
    conn = connect(db_path)
    try:
        forbered(conn)
        nya = [h for h in snart(conn) if not conn.execute(
            "SELECT 1 FROM kalender_paminnelse WHERE nyckel = ?", (h["nyckel"],)).fetchone()]
        if not nya:
            return 0
        till = [r[0] for r in conn.execute("SELECT epost FROM anvandare WHERE roll IN ('ADMIN', 'SYSADMIN') AND aktiv = 1 "
                                           "AND epost IS NOT NULL AND epost != ''")]
        if not till:
            return 0
        url = epost.publik_url() or ""
        text = "Det här i kalendariet är snart dags:\n\n" + "\n".join(
            f"- {h['datum'].isoformat()}: {h['titel']}" for h in nya) + \
            f"\n\nSe hela kalendariet: {url.rstrip('/')}/kalendarium\n"
        for adress in till:
            epost.skicka(adress, "Påminnelse från kalendariet", text, avsandare="Kalendariet")
        from .service import stockholm_now
        with conn:
            conn.executemany("INSERT OR IGNORE INTO kalender_paminnelse (nyckel, skickad_at) VALUES (?, ?)",
                             [(h["nyckel"], stockholm_now().isoformat()) for h in nya])
        return len(nya)
    finally:
        conn.close()
