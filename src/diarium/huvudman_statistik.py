"""Statistik för styrelsen (docs/plan/2026-11-15_styrelsens_statistik.md och 2026-11-16_styrelsens_sidor.md). Sidan
/huvudman/statistik och filen under Ladda ner.

Styrelsen möts oftast en gång i månaden (användaren 2026-11-16). Därför är perioden en månad, en vecka eller ett år, och
varje siffra jämförs med föregående period och med samma period året innan (ST9). Bara det som styrelsen ansvarar för,
det viktigaste först (ST10). Bara antal, andelar och dagar (ST6): inga namn, rubriker, fritexter eller alias, och ingen
fördelning per klass, kön eller årskurs.
"""
import re
from datetime import date, datetime, timedelta
from html import escape
from statistics import median
from zoneinfo import ZoneInfo

from . import eht_statistik as ES
from .service import OMRADEN  # K11: vad klagomålet gäller

STHLM = ZoneInfo("Europe/Stockholm")
SKALOR = {"manad": "månad", "vecka": "vecka", "ar": "år", "intervall": "egna datum"}
FORRA = {"manad": "förra månaden", "vecka": "förra veckan", "ar": "förra året", "intervall": "perioden innan"}
DEN_HAR = {"manad": "den här månaden", "vecka": "den här veckan", "ar": "det här året", "intervall": "fram till i dag"}
# ST14: egna datum (användaren 2026-11-16: styrelsen möts mitt i månaden, inte alltid samma datum). Längst fem år.
LANGST_DAGAR = 5 * 365 + 1
# Granskningen 2026-11-18: år 0001–0099 gav 500 (datumet hamnade före år 1 när perioderna räknades bakåt). Ett datum
# före 2000 är ett fel datum: sidan visar den här perioden. Samma gräns som min i fälten.
FORSTA_DAG = date(2000, 1, 1)
# SU2, regel F7 (docs/plan/2026-11-14_utseende.md): en färg per ämne på styrelsens sidor. Samma som --amne-* i app.css.
AMNE_FARG = {"krankning": "#db2777", "klagomal": "#0d9488", "franvaro": "#ea580c", "uppfoljning": "#4f46e5",
             "incident": "#a21caf", "handlingar": "#0369a1"}


def _ljusare(hex_, andel=.45):
    """Ämnets färg blandad med vitt: den andra serien i ett diagram (året innan, till skolan)."""
    r, g, b = (int(hex_[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(v * andel + 255 * (1 - andel)):02x}" for v in (r, g, b))


def palett(amne):
    return [AMNE_FARG[amne], _ljusare(AMNE_FARG[amne])]
MANADER = ("januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september", "oktober", "november",
           "december")
BEDOMNING_KORT = {"RACKER": "Räcker", "RACKER_INTE": "Räcker inte", "BRIST": "Brist i verksamheten"}
KANAL_ORDNING = ("E-post", "Brev", "Webbformulär", "Telefon", "Möte", "")
STATUS_TEXT = (("i_tid", "Klart i tid"), ("sent", "Klart för sent"), ("forsenad", "Försenat"), ("pagar", "Pågår"))
ANTAL_STAPLAR = {"manad": 12, "vecka": 12, "ar": 6, "intervall": 12}
# Jämförelsetabellen (ST9), det viktigaste först: (rubrik, nyckel i _matt).
JAMFOR = (("Anmälda kränkningar", "kr_anm"), ("Ärenden om kränkande behandling", "kr_nya"),
          ("Klagomål till huvudman", "kl_h"), ("Klagomål till skolan", "kl_s"),
          ("Anmäld frånvaro", "fr"), ("Larm", "larm"), ("Personuppgiftsincidenter", "inc"),
          ("Begäran om allmänna handlingar", "tf"), ("Begäran om registerutdrag", "gdpr"),
          ("Överklagade beslut", "ov"))


# --- Tid ---------------------------------------------------------------------------------------------------------
def _dag(v):
    """Dagen (svensk tid) för en tid ur databasen, eller None."""
    if not v:
        return None
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        try:
            return date.fromisoformat(str(v)[:10])
        except ValueError:
            return None
    return t.astimezone(STHLM).date() if t.tzinfo else t.date()


def _dagar(fran, till):
    a, b = _dag(fran), _dag(till)
    return (b - a).days if a and b and b >= a else None


def _median(tal):
    tal = [t for t in tal if t is not None]
    return round(median(tal)) if tal else None


def _andel(del_, hela):
    return round(100 * del_ / hela) if hela else None


def _i(v, fran, till):
    d = _dag(v)
    return d is not None and fran <= d <= till


def period_for(skala, d):
    """(första, sista dagen) i perioden som d hör till."""
    if skala == "vecka":
        f = d - timedelta(days=d.weekday())
        return f, f + timedelta(days=6)
    if skala == "ar":
        return date(d.year, 1, 1), date(d.year, 12, 31)
    f = d.replace(day=1)
    return f, (f + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def flytta(skala, fran, n):
    """Första dagen n perioder bort."""
    if skala == "vecka":
        return fran + timedelta(weeks=n)
    if skala == "ar":
        return date(fran.year + n, 1, 1)
    m = fran.year * 12 + fran.month - 1 + n
    return date(m // 12, m % 12 + 1, 1)


def ar_innan(skala, fran):
    """Första dagen i samma period året innan. För ett år: två år innan (året innan är föregående period)."""
    if skala == "vecka":
        y, w, _ = fran.isocalendar()
        try:
            return date.fromisocalendar(y - 1, w, 1)
        except ValueError:
            return date.fromisocalendar(y - 1, 52, 1)
    return flytta(skala, fran, -2 if skala == "ar" else -12)


def kod(skala, fran):
    if skala == "intervall":
        return fran.isoformat()
    if skala == "vecka":
        y, w, _ = fran.isocalendar()
        return f"{y}-W{w:02d}"
    return str(fran.year) if skala == "ar" else fran.strftime("%Y-%m")


def namn(skala, fran):
    if skala == "vecka":
        y, w, _ = fran.isocalendar()
        return f"vecka {w} {y}"
    return str(fran.year) if skala == "ar" else f"{MANADER[fran.month - 1]} {fran.year}"


def _tolka_kod(v):
    """Periodens kod i adressen -> (första, sista dagen, skala) eller None. 2026-03, 2026-W10, 2026 eller ett datum."""
    s = str(v or "").strip()
    try:
        if m := re.fullmatch(r"(\d{4})-W(\d{1,2})", s):
            f = date.fromisocalendar(int(m[1]), int(m[2]), 1)
            return f, f + timedelta(days=6), "vecka"
        if m := re.fullmatch(r"(\d{4})-(\d{2})", s):
            return (*period_for("manad", date(int(m[1]), int(m[2]), 1)), "manad")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            d = date.fromisoformat(s)
            return d, d, "dag"
        if re.fullmatch(r"\d{4}", s):
            return date(int(s), 1, 1), date(int(s), 12, 31), "ar"
    except ValueError:
        return None
    return None


def _tolka(v):
    """Som _tolka_kod, men en period före 2000 är fel (None)."""
    t = _tolka_kod(v)
    return t if t and t[0] >= FORSTA_DAG else None


FINHET = {"dag": 0, "vecka": 1, "manad": 2, "ar": 3}


def valj_period(skala, period, idag):
    """ST9: perioden ur adressen. Byter man Visa per från månad till vecka blir det den senaste veckan i månaden (som
    inte har kommit än), inte den första. En period efter i dag, eller ett felaktigt värde, ger den här perioden."""
    t = _tolka(period)
    if not t:
        d = idag
    else:
        f, s, fin = t
        if FINHET[fin] > FINHET[skala]:
            d = min(s, idag)
        else:
            d = f + timedelta(days=3) if fin == "vecka" and skala != "vecka" else f
    if d > idag:
        d = idag
    return period_for(skala, d)[0]


def kort_datum(d, ar=True):
    return f"{d.day} {MANADER[d.month - 1][:3]}" + (f" {d.year}" if ar else "")


def intervall_namn(fran, till):
    """15 okt–16 nov 2026, eller 15 dec 2025–16 jan 2026."""
    if fran == till:
        return kort_datum(fran)
    return f"{kort_datum(fran, fran.year != till.year)}–{kort_datum(till)}"


def ett_ar_innan(d):
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 29 februari
        return d.replace(year=d.year - 1, day=28)


def valj_intervall(qp, idag):
    """ST14: (från, till) ur adressen. Till efter i dag blir i dag, Från efter Till byter plats, längst fem år.
    Saknas båda: perioden i adressen (den man kom från) eller de senaste 30 dagarna. Fel datum: None."""
    fran, till = qp.get("fran"), qp.get("till")
    if not fran and not till:
        t = _tolka(qp.get("period"))
        f, s = (t[0], min(t[1], idag)) if t and t[0] <= idag else (idag - timedelta(days=29), idag)
        return f, s
    try:
        f, s = date.fromisoformat(str(fran or till)), date.fromisoformat(str(till or fran))
    except ValueError:
        return None
    if f < FORSTA_DAG or s < FORSTA_DAG:
        return None
    f, s = min(f, idag), min(s, idag)
    if f > s:
        f, s = s, f
    return max(f, s - timedelta(days=LANGST_DAGAR - 1)), s


def intervall_perioder(fran, till):
    """ST14: intervallet, lika många dagar närmast före och samma datum året innan."""
    n = (till - fran).days + 1
    return [(fran, till), (fran - timedelta(days=n), fran - timedelta(days=1)), (ett_ar_innan(fran), ett_ar_innan(till))]


def fonster(skala, fran, idag):
    """(första, sista dagen) för perioden, till och med i dag om den pågår."""
    f, t = period_for(skala, fran)
    return f, min(t, idag)


def jamfor_fonster(skala, fran, till, start, idag):
    """En jämförelseperiod som börjar start. Pågår perioden jämförs samma antal dagar (ST9)."""
    f, t = period_for(skala, start)
    hel = period_for(skala, fran)[1]
    if till < hel:
        t = min(t, f + (till - fran))
    return f, t


# --- Det som räknas ----------------------------------------------------------------------------------------------
def _data(conn):
    """Det som behövs, en gång. Bara datum, sorter och utfall, aldrig text."""
    q = lambda sql: [dict(r) for r in conn.execute(sql)]
    kl = q("SELECT k.arende_id, k.kanal, k.inkom_at, k.bekraftad_at, k.yttrande_begart_at, k.yttrande_senast, "
           "k.yttrande_at, k.beslut_typ, k.beslut_at, k.aterkoppling_at, k.atgardad_at, k.atgard_senast, "
           "k.atgard_bedomd_at, a.status, a.oppnad_at, a.omrade FROM klagomal k JOIN arende a ON a.id = k.arende_id "
           "WHERE a.typ = 'KLAGOMAL'")
    for k in kl:
        k["datum"] = k["inkom_at"] or k["oppnad_at"]
    kls = q("SELECT id, oppnad_at AS datum, status, avslutad_at, omrade FROM arende WHERE typ = 'KLAGOMAL_SKOLA' AND ersatt_av IS NULL")
    beg = q("SELECT b.id, b.arende_id, b.mottagen_at, b.tidsmal_at, b.expedierad_at, b.lamnad_at, a.typ, a.avslutad_at "
            "FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.status <> 'MAKULERAD'")
    beslut = {}
    for r in conn.execute("SELECT arende_id, typ, beslutat_at FROM beslut WHERE typ IN ('UTLAMNANDE', 'DELVIS_AVSLAG', "
                          "'AVSLAG') ORDER BY beslutat_at"):
        beslut.setdefault(r["arende_id"], dict(r))
    for b in beg:
        bs = beslut.get(b["arende_id"]) or {}
        b["klar"] = b["expedierad_at"] or b["lamnad_at"] or bs.get("beslutat_at") or b["avslutad_at"]
        b["beslut"] = bs.get("typ")
    return {
        "anm": q("SELECT id, sort, skickad_at, sedd_at FROM huvudman_anmalan"),
        "steg": q("SELECT anmalan_id, sort, bedomning, senast, svar_at, skapad_at FROM huvudman_steg ORDER BY id"),
        "kr": q("SELECT id, oppnad_at, status, avslutad_at FROM arende WHERE typ = 'KRANKNING' AND ersatt_av IS NULL"),
        "kl": kl, "kls": kls, "beg": beg,
        "inc": q("SELECT a.oppnad_at, a.tidsmal_at, (SELECT klar_at FROM arende_uppgift u WHERE u.arende_id = a.id "
                 "AND u.mall = 'IMY_72H' ORDER BY u.id LIMIT 1) AS klar_at FROM arende a WHERE a.typ = 'PU_INCIDENT' AND a.ersatt_av IS NULL"),
        "ov": q("SELECT inkom_at, dom_utfall FROM overklagande"),
        "kls_uppg": q("SELECT u.arende_id, u.mall, u.tidsmal_at, u.klar_at FROM arende_uppgift u JOIN arende a "
                      "ON a.id = u.arende_id WHERE a.typ = 'KLAGOMAL_SKOLA' "
                      # K14 (granskningen 2026-11-18, F4): en öppen uppgift i ett avslutat ärende räknas inte. Före
                      # K12 gick ett sådant ärende att avsluta. Uppgiften själv ändras inte.
                      "AND (a.status = 'OPPEN' OR u.klar_at IS NOT NULL)"),
    }


def _n(rader, nyckel, fran, till, **lika):
    return sum(1 for r in rader if _i(r[nyckel], fran, till) and all(r[k] == v for k, v in lika.items()))


def _matt(D, fran, till):
    """Antalen för en period (ST9, jämförelsetabellen)."""
    return {"kr_anm": _n(D["anm"], "skickad_at", fran, till, sort="KRANKNING"),
            "kr_nya": _n(D["kr"], "oppnad_at", fran, till),
            "kl_h": _n(D["kl"], "datum", fran, till), "kl_s": _n(D["kls"], "datum", fran, till),
            "fr": _n(D["anm"], "skickad_at", fran, till, sort="FRANVARO"),
            "larm": _n(D["anm"], "skickad_at", fran, till, sort="LARM"),
            "inc": _n(D["inc"], "oppnad_at", fran, till),
            "tf": _n(D["beg"], "mottagen_at", fran, till, typ="BEGARAN_TF"),
            "gdpr": _n(D["beg"], "mottagen_at", fran, till, typ="BEGARAN_GDPR"),
            "ov": _n(D["ov"], "inkom_at", fran, till),
            "lasta": sum(1 for r in D["anm"] if _i(r["skickad_at"], fran, till) and r["sedd_at"])}


def _status(klar, senast, idag):
    """i_tid, sent, forsenad eller pagar, för ett steg med en sista dag."""
    k, s = _dag(klar), _dag(senast)
    if k:
        return "i_tid" if not s or k <= s else "sent"
    return "forsenad" if s and s < idag else "pagar"


def _tidrad(text, par, idag):
    r = {"i_tid": 0, "sent": 0, "forsenad": 0, "pagar": 0}
    for klar, senast in par:
        r[_status(klar, senast, idag)] += 1
    return _avsluta(text, r)


def _avsluta(text, r):
    klara = r["i_tid"] + r["sent"]
    return {"text": text, **r, "alla": klara + r["forsenad"] + r["pagar"], "andel": _andel(r["i_tid"], klara + r["forsenad"])}


def _incident_tid(D, fran, till):
    r = {"i_tid": 0, "sent": 0, "forsenad": 0, "pagar": 0}
    nu = datetime.now(STHLM)
    for i in D["inc"]:
        if not _i(i["oppnad_at"], fran, till):
            continue
        try:
            mal = datetime.fromisoformat(i["tidsmal_at"]) if i["tidsmal_at"] else None
            kt = datetime.fromisoformat(i["klar_at"]) if i["klar_at"] else None
            if mal and mal.tzinfo is None:
                mal = mal.replace(tzinfo=STHLM)
            if kt and kt.tzinfo is None:
                kt = kt.replace(tzinfo=STHLM)
        except ValueError:
            mal = kt = None
        if kt:
            r["i_tid" if not mal or kt <= mal else "sent"] += 1
        else:
            r["forsenad" if mal and mal < nu else "pagar"] += 1
    return _avsluta("Anmäla till IMY eller skriva varför inte, inom 72 timmar", r)


def _tidsfrister(conn, D, fran, till, idag):
    """ST11: allt med en tidsfrist som hör till perioden, per sort. Kränkningarna från elevhälsans statistik."""
    kr = ES.berakna(conn, fran, till, "manad", idag, ("KRANKNING",), {"KRANKNING": "Kränkande behandling"})
    ids = {r["id"] for r in D["anm"] if _i(r["skickad_at"], fran, till)}
    kl = [k for k in D["kl"] if _i(k["datum"], fran, till)]
    kls_ids = {k["id"] for k in D["kls"] if _i(k["datum"], fran, till)}
    kls_u = [u for u in D["kls_uppg"] if u["arende_id"] in kls_ids]
    grupper = {
        "krankning": [{**r, "alla": r["i_tid"] + r["sent"] + r["forsenad"] + r["pagar"]} for r in kr["lagkrav"]],
        "uppfoljning": [_tidrad("Rektorns redovisningar", [(s["svar_at"], s["senast"]) for s in D["steg"]
                                                           if s["sort"] == "BEGARAN" and s["anmalan_id"] in ids], idag)],
        "klagomal": [_tidrad("Rektorns yttrande", [(k["yttrande_at"], k["yttrande_senast"]) for k in kl
                                                   if k["yttrande_begart_at"]], idag),
                     _tidrad("Återrapport om bristen", [(k["atgardad_at"], k["atgard_senast"]) for k in kl
                                                        if k["beslut_typ"] == "BRIST"], idag),
                     _tidrad("Klagomål till skolan: bekräftat", [(u["klar_at"], u["tidsmal_at"]) for u in kls_u
                                                                 if u["mall"] == "SKOLA_BEKRAFTA"], idag),
                     _tidrad("Klagomål till skolan: utrett och besvarat",
                             [(u["klar_at"], u["tidsmal_at"]) for u in kls_u if u["mall"] == "SKOLA_SVARA"], idag)],
        "incident": [_incident_tid(D, fran, till)],
        "handlingar": [_tidrad(t, [(b["klar"], b["tidsmal_at"]) for b in D["beg"] if b["typ"] == typ
                                   and _i(b["mottagen_at"], fran, till)], idag)
                       for typ, t in (("BEGARAN_TF", "Allmänna handlingar"), ("BEGARAN_GDPR", "Registerutdrag"))],
    }
    for k in grupper:
        grupper[k] = [r for r in grupper[k] if r["alla"]]
    alla = [r for v in grupper.values() for r in v]
    bedomda = sum(r["i_tid"] + r["sent"] + r["forsenad"] for r in alla)
    return {"grupper": grupper, "andel": _andel(sum(r["i_tid"] for r in alla), bedomda),
            "forsenade": sum(r["forsenad"] for r in alla), "kr": kr}


def _serie(D, skala, fran, idag, nycklar, till=None):
    """ST12: de senaste perioderna fram till och med den valda, och samma perioder året innan. Egna datum (ST14): de
    senaste perioderna med samma längd."""
    n = ANTAL_STAPLAR[skala]
    if skala == "intervall":
        # Granskningen 2026-11-18: tolv fönster om ett år gick tolv år bakåt, och etiketterna utan år upprepades.
        # Nu går diagrammet högst LANGST_DAGAR bakåt, och etiketten har året när fönstren täcker mer än ett år.
        d = (till - fran).days + 1
        n = max(1, min(n, LANGST_DAGAR // d))
        fonstren = [(fran - timedelta(days=d * k), till - timedelta(days=d * k)) for k in range(n - 1, -1, -1)]
        med_ar = fonstren[0][0].year != fonstren[-1][1].year
        labels = [kort_datum(f, med_ar) for f, _ in fonstren]
        fjol = [(ett_ar_innan(f), ett_ar_innan(t)) for f, t in fonstren]
    else:
        starter = [flytta(skala, fran, -k) for k in range(n - 1, -1, -1)]
        labels = [kod(skala, s) for s in starter]
        fonstren = [fonster(skala, s, idag) for s in starter]
        fjol = [period_for(skala, ar_innan(skala, s)) if skala != "ar" else None for s in starter]
    nu = {k: [] for k in nycklar}
    fore = {k: [] for k in nycklar}
    for fn, fj in zip(fonstren, fjol):
        a = _matt(D, *fn)
        b = _matt(D, *fj) if fj else {}
        for k in nycklar:
            nu[k].append(a[k])
            fore[k].append(b.get(k, 0))
    return labels, nu, fore


def berakna(conn, skala, fran, idag, till=None):
    """Alla mått för perioden som börjar fran, föregående period och samma period året innan. Egna datum (ST14):
    fran och till."""
    D = _data(conn)
    if skala == "intervall":
        perioder = intervall_perioder(fran, till)
        f, t = perioder[0]
    else:
        f, t = fonster(skala, fran, idag)
        perioder = [(f, t), jamfor_fonster(skala, f, t, flytta(skala, f, -1), idag),
                    jamfor_fonster(skala, f, t, ar_innan(skala, f), idag)]
    matt = [_matt(D, a, b) for a, b in perioder]
    tider = [_tidsfrister(conn, D, a, b, idag) for a, b in perioder]
    labels, nu, fore = _serie(D, skala, f, idag, ("kr_anm", "kl_h", "kl_s", "fr", "larm", "inc", "tf", "gdpr", "lasta"),
                              till=t)

    anm = [r for r in D["anm"] if _i(r["skickad_at"], f, t)]
    ids = {r["id"] for r in anm}
    bedom = [s for s in D["steg"] if s["sort"] == "BEDOMNING" and s["anmalan_id"] in ids]
    forsta = {}
    for s in bedom:
        forsta.setdefault(s["anmalan_id"], s["skapad_at"])
    skickad = {r["id"]: r["skickad_at"] for r in anm}
    kr = tider[0]["kr"]
    flera = conn.execute(
        "SELECT COUNT(*) FROM (SELECT d.person_id FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id "
        "WHERE a.typ = 'KRANKNING' AND d.roll = 'ELEV' AND d.person_id IS NOT NULL "
        "AND COALESCE(d.del_roll, 'UTSATT') = 'UTSATT' AND substr(a.oppnad_at, 1, 10) BETWEEN ? AND ? "
        "GROUP BY d.person_id HAVING COUNT(DISTINCT a.id) > 1)", (f.isoformat(), t.isoformat())).fetchone()[0]
    kl = [k for k in D["kl"] if _i(k["datum"], f, t)]
    kls = [k for k in D["kls"] if _i(k["datum"], f, t)]
    oppna_kl = [k for k in D["kl"] if k["status"] != "AVSLUTAD"]
    beg = [b for b in D["beg"] if _i(b["mottagen_at"], f, t)]
    klara = [b for b in beg if b["klar"]]
    avslag = sum(1 for b in klara if b["beslut"] == "AVSLAG")
    delvis = sum(1 for b in klara if b["beslut"] == "DELVIS_AVSLAG")
    ov = [o for o in D["ov"] if _i(o["inkom_at"], f, t)]
    from .klagomal import BESLUT
    from .overklagande import UTFALL
    s = {
        "perioder": perioder, "matt": matt, "tider": tider, "labels": labels, "nu": nu, "fore": fore,
        "andel": [x["andel"] for x in tider], "forsenade_nu": tider[0]["forsenade"],
        "kr": {"nya": matt[0]["kr_nya"], "anm": matt[0]["kr_anm"], "oppna": kr["oppna"], "flera": flera,
               "tid_median": (kr["tid"][0]["median"] if kr["tid"] else None),
               "avslutade": (kr["tid"][0]["antal"] if kr["tid"] else 0),
               "platser": kr["platser"], "former": kr["former"]},
        "kl": {"antal": len(kl), "skola": len(kls),
               "omraden": [(n, sum(1 for k in kl if k["omrade"] == o), sum(1 for k in kls if k["omrade"] == o))
                           for o, n in [*OMRADEN.items(), (None, "Inte angivet")]],
               "kanaler": [(x or "Inte angivet", sum(1 for k in kl if (k["kanal"] or "") == x)) for x in KANAL_ORDNING],
               "utfall": [(BESLUT[x], sum(1 for k in kl if k["beslut_typ"] == x)) for x in BESLUT]
                         + [("Inget beslut än", sum(1 for k in kl if not k["beslut_typ"]))],
               "kvitterade": sum(1 for k in kl if k["bekraftad_at"]),
               "kvitto_dagar": _median(_dagar(k["datum"], k["bekraftad_at"]) for k in kl if k["bekraftad_at"]),
               "beslutade": sum(1 for k in kl if k["beslut_at"]),
               "beslut_dagar": _median(_dagar(k["datum"], k["beslut_at"]) for k in kl if k["beslut_at"]),
               "besked": sum(1 for k in kl if k["aterkoppling_at"]),
               "brist": sum(1 for k in kl if k["beslut_typ"] == "BRIST"),
               "oppna": len(oppna_kl),
               "aldst_dagar": max((_dagar(k["datum"], idag.isoformat()) or 0 for k in oppna_kl), default=None),
               "skola_avslutade": sum(1 for k in kls if k["avslutad_at"])},
        "anm": {"antal": len(anm), "lasta": sum(1 for r in anm if r["sedd_at"]),
                "lasa_dagar": _median(_dagar(r["skickad_at"], r["sedd_at"]) for r in anm),
                "begaran": sum(1 for x in D["steg"] if x["sort"] == "BEGARAN" and x["anmalan_id"] in ids),
                "bedomningar": [(BEDOMNING_KORT[k], sum(1 for x in bedom if x["bedomning"] == k)) for k in BEDOMNING_KORT],
                "bedomda": len(forsta), "bedoma_dagar": _median(_dagar(skickad[a], x) for a, x in forsta.items())},
        "ha": {"utfall": ([("Lämnades ut helt", max(len(klara) - avslag - delvis, 0)), ("Delvis avslag", delvis),
                           ("Avslag", avslag)] if klara else []),
               "dagar": [(n, _median(_dagar(b["mottagen_at"], b["klar"]) for b in beg if b["typ"] == typ and b["klar"]))
                         for typ, n in (("BEGARAN_TF", "Allmänna handlingar"), ("BEGARAN_GDPR", "Registerutdrag"))],
               "domar": [("Kammarrätten: " + UTFALL.get(k, k).lower(), sum(1 for o in ov if o["dom_utfall"] == k))
                         for k in dict.fromkeys(o["dom_utfall"] for o in ov if o["dom_utfall"])]},
    }
    return s


# --- Texten ------------------------------------------------------------------------------------------------------
def _antal(n, en, flera):
    return f"{n} {en if n == 1 else flera}"


def _skillnad(n, fore, om):
    if n == fore:
        return f"lika många som {om}"
    return f"{abs(n - fore)} {'fler' if n > fore else 'färre'} än {om} ({fore})"


def sammanfattning(c):
    """ST3: perioden i några meningar, med fasta texter (ingen AI). Jämfört med föregående period och året innan."""
    s, m = c["s"], []
    a, b, x = s["matt"]
    forra, fjol = c["forra"], (c["kol"][2] if len(c["kol"]) > 2 else None)  # utan året innan: se vy

    def jmf(k):
        return _skillnad(a[k], b[k], forra) + (f", och {_skillnad(a[k], x[k], fjol)}" if fjol else "")
    m.append(f"Styrelsen fick {_antal(a['kr_anm'], 'anmälan', 'anmälningar')} om kränkande behandling, {jmf('kr_anm')}.")
    m.append(f"{_antal(a['kl_h'], 'klagomål', 'klagomål').capitalize()} kom till huvudmannen, {jmf('kl_h')}.")
    if a["kl_s"] or x["kl_s"] or b["kl_s"]:
        m.append(f"Skolan tog emot {_antal(a['kl_s'], 'klagomål', 'klagomål')} som rektorn hanterar, {jmf('kl_s')}.")
    ovr = [_antal(a["fr"], "anmälan om frånvaro", "anmälningar om frånvaro")] if a["fr"] else []
    ovr += [_antal(a["larm"], "larm", "larm")] if a["larm"] else []
    if ovr:
        m.append("Dessutom kom " + " och ".join(ovr) + ".")
    if a["inc"]:
        m.append(f"{_antal(a['inc'], 'personuppgiftsincident', 'personuppgiftsincidenter').capitalize()} registrerades.")
    if s["andel"][0] is not None:
        m.append(f"{s['andel'][0]} % av stegen med en tidsfrist var klara i tid"
                 + (f" ({forra}: {s['andel'][1]} %)" if s["andel"][1] is not None else "") + ".")
    if s["forsenade_nu"]:
        m.append(f"Just nu är {s['forsenade_nu']} {'steg försenat' if s['forsenade_nu'] == 1 else 'steg försenade'}: "
                 "sista dagen har passerat.")
    return m


# --- Grafik ------------------------------------------------------------------------------------------------------
def gnista(varden, titel):
    """Ett litet stapeldiagram till ett nyckeltal (ST12). Den sista stapeln är perioden."""
    n = len(varden) or 1
    top = max(varden or [0]) or 1
    w, h, gap = 120, 32, 2
    bw = (w - gap * (n - 1)) / n
    staplar = []
    for i, v in enumerate(varden):
        hh = max(2, (h - 2) * v / top) if v else 1
        staplar.append(f'<rect x="{i * (bw + gap):.1f}" y="{h - hh:.1f}" width="{bw:.1f}" height="{hh:.1f}" rx="1" '
                       f'class="{"gnista-nu" if i == n - 1 else "gnista-fore"}"><title>{v}</title></rect>')
    return (f'<svg class="gnista" viewBox="0 0 {w} {h}" width="{w}" height="{h}" preserveAspectRatio="none" role="img" aria-label="{escape(titel)}">'
            + "".join(staplar) + "</svg>")


SNABBVAL_SKALA = (("manad", "Månad"), ("vecka", "Vecka"), ("ar", "År"), ("intervall", "Egna datum"))


def vy(conn, qp, idag):
    """ST9: urvalet ur adressen (qp), alla mått och diagrammen. Samma för sidan och för Ladda ner."""
    from urllib.parse import urlencode
    from .diagram import ring, stapel
    skala = qp.get("skala", "manad")
    if skala not in SKALOR:
        skala = "manad"
    intervall = valj_intervall(qp, idag) if skala == "intervall" else None
    if skala == "intervall" and not intervall:
        skala = "manad"  # fel datum: den här månaden
    if skala == "intervall":
        fran, till = intervall
        s = berakna(conn, skala, fran, idag, till)
    else:
        fran = valj_period(skala, qp.get("period"), idag)
        s = berakna(conn, skala, fran, idag)
    (f, t), (bf, bt), (xf, xt) = s["perioder"]

    def not_(start, slut):
        """Pågår perioden: vilka dagar som jämförs, till exempel 1–16 nov."""
        if skala == "intervall" or slut >= period_for(skala, start)[1]:
            return ""
        return f"{start.day} {MANADER[start.month - 1][:3]}–{slut.day} {MANADER[slut.month - 1][:3]}" \
            if start.month != slut.month else f"{start.day}–{slut.day} {MANADER[slut.month - 1][:3]}"
    if skala == "intervall":
        dagar = (t - f).days + 1
        kol = [intervall_namn(f, t), intervall_namn(bf, bt), intervall_namn(xf, xt)]

        def lank(start, slut=None):
            slut = slut or start + timedelta(days=dagar - 1)
            return "/huvudman/statistik?" + urlencode([("skala", skala), ("fran", start.isoformat()),
                                                       ("till", min(slut, idag).isoformat())])
        fore_lank, fore_namn = lank(bf, bt), intervall_namn(bf, bt)
        nasta_f = t + timedelta(days=1)
        nasta_t = min(t + timedelta(days=dagar), idag)
        nasta_lank = lank(nasta_f, nasta_t) if t < idag else None
        nasta_namn = intervall_namn(nasta_f, nasta_t)
        qs = urlencode([("skala", skala), ("fran", f.isoformat()), ("till", t.isoformat())])
        period, nu_lank, pagar = f"{f.isoformat()}_{t.isoformat()}", None, False
        antal = len(s["labels"])
        lbl_nu = (f"De senaste {antal} perioderna med {dagar} {'dag' if dagar == 1 else 'dagar'}" if antal > 1
                  else f"{dagar} {'dag' if dagar == 1 else 'dagar'}")
    else:
        kol = [namn(skala, f), namn(skala, bf), namn(skala, xf)]

        def lank(start):
            return "/huvudman/statistik?" + urlencode([("skala", skala), ("period", kod(skala, start))])
        fore_start, nasta_start = flytta(skala, f, -1), flytta(skala, f, 1)
        fore_lank, fore_namn = lank(fore_start), namn(skala, fore_start)
        nasta_lank, nasta_namn = (lank(nasta_start) if nasta_start <= idag else None), namn(skala, nasta_start)
        qs = urlencode([("skala", skala), ("period", kod(skala, f))])
        period, pagar = kod(skala, f), t < period_for(skala, f)[1]
        nu_lank = lank(idag) if f != period_for(skala, idag)[0] else None
        lbl_nu = "Senaste " + {"manad": "12 månaderna", "vecka": "12 veckorna", "ar": "6 åren"}[skala]
    kol_not = [not_(f, t), not_(bf, bt), not_(xf, xt)]
    # Granskningen 2026-11-18: för ett år eller längre är samma datum året innan samma dagar som perioden innan, eller
    # en del av perioden. Då visas bara perioden innan (kolumnen, texterna och serien i diagrammen).
    visa_fjol = (xf, xt) != (bf, bt) and xt < f
    if not visa_fjol:
        kol, kol_not = kol[:2], kol_not[:2]
    lbl_fore = "Samma period året innan"

    def dia(nycklar, titel, amne, namn_=None, jamfor=True):
        serier = [(namn_[i] if namn_ else lbl_nu, s["nu"][k]) for i, k in enumerate(nycklar)]
        if jamfor and skala != "ar" and len(nycklar) == 1 and visa_fjol:
            serier.append((lbl_fore, s["fore"][nycklar[0]]))
        return stapel(serier, s["labels"], titel, staplad=not jamfor and len(nycklar) > 1, rubrik=False, bredd=900,
                      palette=palett(amne))
    sum_ = lambda k: [a + b for a, b in zip(s["nu"][k[0]], s["nu"][k[1]])]
    period_namn = kol[0] if skala == "intervall" else namn(skala, f)
    c = {
        "s": s, "skala": skala, "skala_namn": SKALOR[skala], "period": period, "period_namn": period_namn,
        "fran": f.isoformat(), "till": t.isoformat(), "kol": kol, "kol_not": kol_not, "forra": FORRA[skala],
        "den_har": DEN_HAR[skala], "pagar": pagar, "qs": qs, "dagar": (t - f).days + 1,
        "fore_lank": fore_lank, "fore_namn": fore_namn, "nasta_lank": nasta_lank, "nasta_namn": nasta_namn,
        "nu_lank": nu_lank,
        "skalor": [(k, n, "/huvudman/statistik?" + urlencode([("skala", k), ("period", t.isoformat())]))
                   for k, n in SNABBVAL_SKALA],
        "d_kr": dia(("kr_anm",), "Anmälda kränkningar", "krankning"),
        "d_kl": dia(("kl_h", "kl_s"), "Klagomål", "klagomal", ("Till huvudman", "Till skolan"), jamfor=False),
        "d_fr": dia(("fr", "larm"), "Frånvaro och larm", "franvaro", ("Frånvaro", "Larm"), jamfor=False),
        "d_inc": dia(("inc",), "Personuppgiftsincidenter", "incident"),
        "d_ha": dia(("tf", "gdpr"), "Begäran", "handlingar", ("Allmänna handlingar", "Registerutdrag"), jamfor=False),
        "d_utfall": ring([x for x in s["kl"]["utfall"] if x[1]], "Klagomålens beslut"),
        "d_omrade": ring([(n, a + b) for n, a, b in s["kl"]["omraden"] if a + b], "Vad klagomålen gäller"),
        "d_bedom": ring(s["anm"]["bedomningar"], "Styrelsens bedömningar"),
        "d_plats": ring(s["kr"]["platser"], "Var kränkningarna sker"),
    }
    # Styrelsens läsning: alla anmälningar och larm, och hur många av dem styrelsen har läst.
    upp_anm = [a + b for a, b in zip(sum_(("kr_anm", "fr")), s["nu"]["larm"])]
    c["d_upp"] = stapel([("Anmälningar och larm", upp_anm),
                         ("Lästa av styrelsen", s["nu"]["lasta"])], s["labels"], "Styrelsens läsning", rubrik=False,
                        bredd=900, palette=palett("uppfoljning"))
    # Siffertabeller under varje diagram (WCAG 1.1.1 / skärmläsare, som på /statistik)
    har_fjol = skala != "ar" and visa_fjol
    c["tabeller"] = {
        "kr_kol": ["Period", "Anmälda kränkningar", *(["Året innan"] if har_fjol else [])],
        "kr": [(lbl, a, b) if har_fjol else (lbl, a) for lbl, a, b in zip(s["labels"], s["nu"]["kr_anm"], s["fore"]["kr_anm"])],
        "plats": [(n, v) for n, v in s["kr"]["platser"] if v],
        "kl": [(lbl, a, b) for lbl, a, b in zip(s["labels"], s["nu"]["kl_h"], s["nu"]["kl_s"])],
        "utfall": [(n, v) for n, v in s["kl"]["utfall"] if v],
        "fr": [(lbl, a, b) for lbl, a, b in zip(s["labels"], s["nu"]["fr"], s["nu"]["larm"])],
        "upp": [(lbl, a, b) for lbl, a, b in zip(s["labels"], upp_anm, s["nu"]["lasta"])],
        "bedom": [(n, v) for n, v in s["anm"]["bedomningar"] if v],
        "inc_kol": ["Period", "Incidenter", *(["Året innan"] if har_fjol else [])],
        "inc": [(lbl, a, b) if har_fjol else (lbl, a) for lbl, a, b in zip(s["labels"], s["nu"]["inc"], s["fore"]["inc"])],
        "ha": [(lbl, a, b) for lbl, a, b in zip(s["labels"], s["nu"]["tf"], s["nu"]["gdpr"])],
    }
    c["sammanfattning"] = sammanfattning(c)
    c["nyckeltal"] = nyckeltal(c)
    a, b, x = s["matt"]
    c["jamfor"] = [(r, a[k], b[k], x[k])[:len(kol) + 1] for r, k in JAMFOR] + [
        ("Klart inom tidsfristen", *[("–" if v is None else f"{v} %") for v in s["andel"][:len(kol)]])]
    return c


def nyckeltal(c):
    """ST4: [(etikett, tal, text, gnista)], det viktigaste först. Samma på sidan och i filen (utan gnistan)."""
    s = c["s"]
    a, b, x = s["matt"]
    ut = []
    for e, k in (("Anmälda kränkningar", "kr_anm"), ("Klagomål till huvudman", "kl_h"),
                 ("Klagomål till skolan", "kl_s")):
        fjol = f" · {c['kol'][2]}: {x[k]}" if len(c["kol"]) > 2 else ""
        ut.append((e, a[k], f"{c['forra']}: {b[k]}{fjol}", gnista(s["nu"][k], f"{e}, de senaste perioderna")))
    andel = s["andel"]
    fs = s["forsenade_nu"]
    ut.append(("Klart inom tidsfristen", "–" if andel[0] is None else f"{andel[0]} %",
               (f"{fs} {'försenat' if fs == 1 else 'försenade'} just nu" if fs else "inget försenat just nu")
               + (f" · {c['forra']}: {andel[1]} %" if andel[1] is not None else ""), None))
    return ut


def _tidtabell(R, rubrik, rader):
    return R.tabell(rubrik, ["Steg"] + [t for _, t in STATUS_TEXT] + ["Andel klart i tid"],
                    [[r["text"]] + [r[k] for k, _ in STATUS_TEXT] + ["–" if r["andel"] is None else f"{r['andel']} %"]
                     for r in rader])


def _streck(v, enhet=""):
    return "–" if v is None else f"{v}{enhet}"


def rapport(c):
    """ST7: sidan som en rapport (statistik_rapport), del för del i samma ordning."""
    from . import statistik_rapport as R
    T, s = R.tabell, c["s"]
    kr, kl, anm, ha, g = s["kr"], s["kl"], s["anm"], s["ha"], s["tider"][0]["grupper"]
    return R.rapport(
        "Statistik för styrelsen", c["kol"][0][:1].upper() + c["kol"][0][1:] + (f" ({c['kol_not'][0]})" if c["kol_not"][0] else ""),
        "hela verksamheten",
        [(e, t, x) for e, t, x, _ in c["nyckeltal"]],
        [R.del_("Översikt", " ".join(c["sammanfattning"]), None,
                [T("Jämförelse", ["", *[k + (f" ({x})" if x else "") for k, x in zip(c["kol"], c["kol_not"])]],
                   [list(r) for r in c["jamfor"]])]),
         R.del_("Kränkande behandling", None, c["d_kr"],
                [_tidtabell(R, "Klart inom tidsfristen", g["krankning"]),
                 T("Var", ["Plats", "Antal"], kr["platser"]), T("Hur", ["Form", "Antal"], kr["former"])],
                [("Anmälda till huvudman", kr["anm"]), ("Nya ärenden", kr["nya"]), ("Öppna just nu", kr["oppna"]),
                 ("Dagar från öppnat till avslutat (median)", _streck(kr["tid_median"])),
                 ("Elever som är utsatta i fler än ett ärende", kr["flera"])]),
         R.del_("Klagomål", None, c["d_kl"],
                [T("Vad klagomålen gäller", ["Område", "Till huvudman", "Till skolan"],
                   [list(r) for r in kl["omraden"] if r[1] or r[2]]),
                 T("Hur klagomålen till huvudman kom in", ["Kanal", "Antal"], [r for r in kl["kanaler"] if r[1]]),
                 T("Beslut", ["Beslut", "Antal"], kl["utfall"]),
                 _tidtabell(R, "Klart inom tidsfristen", g["klagomal"])],
                [("Till huvudman", kl["antal"]), ("Till skolan", kl["skola"]), ("Har fått ett kvitto", kl["kvitterade"]),
                 ("Dagar till kvitto (median)", _streck(kl["kvitto_dagar"])), ("Har ett beslut", kl["beslutade"]),
                 ("Dagar till beslut (median)", _streck(kl["beslut_dagar"])), ("Klaganden har fått besked", kl["besked"]),
                 ("Öppna hos huvudman just nu", kl["oppna"]), ("Äldsta öppna, dagar", _streck(kl["aldst_dagar"]))]),
         R.del_("Frånvaro och larm", None, c["d_fr"], (),
                [("Anmäld frånvaro", s["matt"][0]["fr"]), ("Larm", s["matt"][0]["larm"])]),
         R.del_("Styrelsens uppföljning", None, c["d_upp"],
                [_tidtabell(R, "Rektorns redovisningar", g["uppfoljning"]),
                 T("Styrelsens bedömningar", ["Bedömning", "Antal"], anm["bedomningar"])],
                [("Lästa av styrelsen", f"{anm['lasta']} av {anm['antal']}"),
                 ("Dagar till läst (median)", _streck(anm["lasa_dagar"])),
                 ("Begäran om redovisning", anm["begaran"]),
                 ("Dagar till styrelsens bedömning (median)", _streck(anm["bedoma_dagar"]))]),
         R.del_("Personuppgiftsincidenter", None, c["d_inc"], [_tidtabell(R, "Klart inom tidsfristen", g["incident"])],
                [("Registrerade", s["matt"][0]["inc"])]),
         R.del_("Allmänna handlingar och registerutdrag", None, c["d_ha"],
                [_tidtabell(R, "Klart inom tidsfristen", g["handlingar"]), T("Utfall", ["Utfall", "Antal"], ha["utfall"])],
                [("Begäran om allmänna handlingar", s["matt"][0]["tf"]), ("Begäran om registerutdrag", s["matt"][0]["gdpr"]),
                 *[(f"Dagar till svar, {n.lower()} (median)", _streck(d)) for n, d in ha["dagar"]],
                 ("Överklagade beslut", s["matt"][0]["ov"]), *ha["domar"]])])
