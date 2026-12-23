"""Informationshanteringsplan (IHP) och gallringsplan (beslut av användaren 2026-09-28, omgjord 2026-10-18).

En mall för en ny skola, byggd av processerna i systemet och en rad per typ av handling. Registratorn kan ändra den
själv, eller be AI-stödet föreslå ändringar som registratorn sedan godkänner. Innan planen går till styrelsen granskar
AI-stödet den mot lagarna. AI-stödet kan ha fel: registratorn får skicka planen vidare ändå.
En skola som redan har en egen plan kan behålla den och bara ange bevarandetiderna här.

Styrelsen fastställer planen, som delegationsbeslutet (styrdokument.py): en PDF med kontrollkod skrivs under på
papper eller digitalt och registreras i diariet. Först då gäller planen och styr bevarandetiderna (tabellen process).
"""
import hashlib
import json
import os
import re
import threading

from .db import logg

# Vanliga sekretessregler per process: förslag i mallen. Registratorn ändrar dem.
SEKRETESS = {
    "1.1": "Oftast ingen sekretess. Uppgifter om enskilda elever i tillsynsärenden kan omfattas av OSL 23 kap. 2 §.",
    "1.2": "Oftast ingen sekretess. Sökandens uppgifter eller begärans innehåll kan omfattas av OSL 23 kap. 2 § eller 21 kap. 3 och 7 §§.",
    "2.1": "Oftast ingen sekretess. Säkerhets- och driftuppgifter kan omfattas av OSL 18 kap. 8 §; enskilda elever i skolskjuts eller specialkost av OSL 23 kap. 2 §.",
    "3.1": "Oftast ingen sekretess. Uppgifter om en enskild elevs förhållanden kan omfattas av OSL 23 kap. 2 § andra stycket.",
    "3.2": "OSL 23 kap. 2 § andra stycket (särskilt elevstöd, disciplinära åtgärder, klagomål), OSL 23 kap. 1 § (förskola), OSL 23 kap. 3 § (fritidshem).",
    "3.3": "OSL 23 kap. 2 § första stycket (elevhälsans psykologiska, psykosociala och specialpedagogiska insatser), OSL 25 kap. 1 § (elevhälsans medicinska insats).",
    "3.4": "OSL 39 kap. 1–3 §§ (personalsocial verksamhet, hälsotillstånd, personliga förhållanden).",
    "3.5": "OSL 19 kap. 1 § (huvudmannens affärs- och driftförhållanden).",
    "9.9": "Oftast ingen sekretess. OSL 21 kap. 3 § för skyddade adressuppgifter.",
}

UPPGIFTER = [
    ("huvudman", "Huvudmans namn", "Vilket namn har huvudmannen (bolaget, föreningen eller stiftelsen)?"),
    ("organisationsnummer", "Organisationsnummer", "Vilket organisationsnummer har huvudmannen?"),
    ("skolenheter", "Skolenheter och verksamheter", "Vilka skolenheter, förskolor och fritidshem omfattar planen?"),
    ("kommun", "Kommun (arkivmyndighet från 2029)", "I vilken kommun bedriver ni verksamheten? Från 2029 har kommunens arkivmyndighet tillsyn över arkivet (arkivlagen 8 §)."),
    ("arkivansvarig", "Arkivansvarig", "Vem ansvarar för arkivet och för att planen följs (roll, inte bara namn)?"),
    ("upplysningar", "Vem lämnar upplysningar om allmänna handlingar", "Vem kan allmänheten vända sig till med frågor om era allmänna handlingar (29 kap. 16 e § skollagen)?"),
    ("system", "Register och system", "Vilka system och register används för handlingar (till exempel diariet, e-post, lärplattform, elevregister, lönesystem)?"),
    ("utbyte", "Uppgifter som lämnas eller hämtas regelbundet", "Vilka uppgifter lämnar ni till eller hämtar från andra regelbundet, och hur och när (till exempel till kommunen, CSN eller Skatteverket)?"),
    ("beslutad_av", "Beslutad av", "Vem fastställer planen (till exempel styrelsen)?"),
    ("beslutsdatum", "Beslutsdatum", "Vilket datum fastställdes planen?"),
]

RUTINER = [
    ("syfte", "Syfte och omfattning",
     "Planen visar vilka allmänna handlingar huvudmannen har, hur de hanteras och hur länge de bevaras. Den gäller alla "
     "enheter och alla handlingar, på papper och digitalt, som har kommit in eller upprättats från den 1 januari 2027. "
     "Handlingar från före 2027 är inte allmänna handlingar. Planen är inte ett gallringsbeslut. Gallring sker enligt "
     "styrelsens beslut om gallring."),
    ("ansvar", "Roller och ansvar",
     "Styrelsen fastställer planen och ansvarar för arkivet. Registratorn håller planen aktuell, registrerar och ordnar "
     "handlingarna och föreslår ändringar. Rektor och chefer ser till att personalen följer planen. Var och en lämnar "
     "handlingar som ska registreras till registratorn samma dag."),
    ("ringa", "Handlingar av ringa betydelse",
     "Handlingar som uppenbart är av ringa betydelse behöver inte registreras eller hållas ordnade, till exempel "
     "oombedd reklam och massutskick (internt arbetsmaterial och interna möteskallelser är normalt inte allmänna "
     "handlingar). Allmänna handlingar av ringa betydelse gallras enligt gällande gallringsbeslut."),
    ("personuppgifter", "Personuppgifter",
     "Skriv inte fler personuppgifter än som behövs, varken i handlingar eller i diariets beskrivningar. Känsliga "
     "uppgifter skrivs aldrig i beskrivningen. Arkivlagen och offentlighetsprincipen går före rätten att få uppgifter "
     "raderade. Mer finns i policyn för dataskydd och informationssäkerhet."),
    ("forvaring", "Förvaring och skydd",
     "Digitala handlingar finns i diariet. Säkerhetskopior tas varje natt och provläses varje vecka. Pappershandlingar "
     "förvaras i ett låst skåp på expeditionen. Arkivet skyddas mot förstörelse, skada, stöld och obehörig åtkomst."),
    ("gallring", "Gallring",
     "En handling gallras tidigast när bevarandetiden har gått ut. Enligt 29 kap. 16 f § skollagen gäller minst sju "
     "år om inte kommunens gallringsbeslut tillåter kortare tid för motsvarande kommunal verksamhet (från 2029 gäller "
     "arkivföreskrifter enligt arkivlagen för större huvudmän). Gallring beslutas av den som har delegation och "
     "verkställs i diariet, som loggar vad som gallrades och varför."),
    ("sekretess", "Sekretess och utlämnande",
     "Under 2027–2028 prövas en begäran om allmän handling inom rimlig tid (29 kap. 16 a § skollagen), och från 2029 "
     "skyndsamt (2 kap. 16 § TF). Den som har delegation beslutar om maskning och avslag. Vi frågar inte vem som "
     "begär eller varför, mer än vad som behövs för att pröva sekretess eller kunna skicka handlingen."),
    ("forteckning", "Arkivbeskrivning och arkivförteckning",
     "Arkivbeskrivningen beskriver organisationen och handlingarna. Arkivförteckningen tas fram ur diariet, sorterad på "
     "process."),
    ("format", "System och format",
     "Handlingar som ska bevaras sparas i ett format som går att läsa länge, helst PDF/A. Handlingar i andra system "
     "(till exempel lärplattform och lönesystem) tas ut ur systemet innan det byts ut eller avslutas."),
    ("leverans", "Leverans till arkivmyndigheten",
     "Från 2029 är kommunens arkivmyndighet tillsynsmyndighet. Om verksamheten upphör lämnas arkivet till "
     "arkivmyndigheten. Diariet kan ta fram en leverans i formatet för e-arkiv."),
    ("oversyn", "Översyn",
     "Registratorn ser över planen minst en gång om året, och när verksamheten, systemen eller lagarna ändras. "
     "Ändringar fastställs av styrelsen på samma sätt som planen."),
]

# Hjälptext till varje fält, under rubriken i formuläret (användaren 2026-10-18: tydliga instruktioner).
HJALP = {
    "namn": "Vad heter handlingen? Använd samma namn som i verksamheten.",
    "hantering": "Från 2029: handlingar med sekretess ska registreras. Andra får hållas ordnade. Ringa betydelse: "
                 "behöver varken registreras eller hållas ordnade (5 kap. 1 § OSL). Under 2027–2028 räcker det att alla "
                 "hålls ordnade (29 kap. 16 e § skollagen).",
    "forvaring": "Var finns handlingen? Till exempel Diariet, Elevakten eller Lönesystemet.",
    "sekretess": "Vilken sekretessregel gäller oftast? Lämna tomt om ingen.",
    "personuppgifter": "Innehåller handlingen personuppgifter? Känsliga är till exempel uppgifter om hälsa.",
    "bevarande": "Antal år, eller Bevaras. Minst sju år, om inte kommunens gallringsbeslut tillåter kortare tid "
                 "(29 kap. 16 f § skollagen). Skriv då beslutet under Stöd.",
    "stod": "Varför just den tiden? Till exempel en lag, kommunens gallringsbeslut eller SKR:s gallringsråd.",
}
HANTERING = {"REGISTRERAS": "Registreras", "ORDNAD": "Hålls ordnad", "RINGA": "Ringa betydelse"}
PU = {"NEJ": "Nej", "JA": "Ja", "KANSLIGA": "Känsliga"}
TYPFALT = ("namn", "hantering", "forvaring", "sekretess", "personuppgifter", "bevarande", "stod", "anmarkning")
MIN_AR = 7  # 29 kap. 16 f § skollagen


# Raderna om skolregistret (GR1, docs/plan/2026-12-23_elevregister_lasar_och_gallring.md): namn och klass, och resten.
SKOLREGISTER = ("Skolregistret i diariet – namn och klass",
                "Skolregistret i diariet – kontaktuppgifter, vårdnadshavare, mentor och kön")


def typer(conn, kod):
    """Typerna av handlingar att välja för en handling. Skolregistret är ingen handling man registrerar."""
    return [t for t in planens_typer(conn, kod) if t.get("namn") not in SKOLREGISTER]


def saknar_skolregistret(plan):
    return not {t.get("namn") for p in plan.get("processer", []) for t in p.get("typer") or []}.issuperset(SKOLREGISTER)


def lagg_till_skolregistret(plan):
    """Mallens rader om skolregistret i en plan som gjordes före dem."""
    p = next((p for p in plan["processer"] if p["kod"] == "3.1"), None)
    if not p:
        raise ValueError("Planen har ingen process 3.1.")
    har = {t.get("namn") for t in p.get("typer") or []}
    p["typer"] = (p.get("typer") or []) + [t for t in _typer_mall()["3.1"] if t["namn"] in SKOLREGISTER and t["namn"] not in har]
    return plan


def planens_typer(conn, kod):
    """Raderna i en process: ur den gällande planen, annars ur mallen.
    Har en ny standardprocess (t.ex. 1.1, 1.2, 2.1) tillkommit efter att planen fastställdes används mallens typer
    för just den processen tills planen uppdaterats (K1, 2026-12-06)."""
    g = gallande(conn)
    if g:
        for p in json.loads(g["plan_json"]).get("processer", []):
            if p.get("kod") == kod:
                if "typer" in p:
                    return p.get("typer") or []
                return [] if p.get("handlingstyper") and kod not in _typer_mall() else _typer_mall().get(kod, [])
        return _typer_mall().get(kod, [])
    return _typer_mall().get(kod, [])


def tid(conn, kod, typ=None, process_ar=None):
    """Bevarandetiden i år, eller None (bevaras för alltid). Med typ: typens tid. Utan typ: den längsta tiden i
    processen, så att inget gallras för tidigt (användaren 2026-10-18: vissa handlingar bevaras för alltid)."""
    ts = typer(conn, kod)
    if typ:
        t = next((x for x in ts if x.get("namn") == typ), None)
        if t is not None:
            return t["bevarande"] if isinstance(t.get("bevarande"), int) else None
    if process_ar is None or any(not isinstance(x.get("bevarande"), int) for x in ts):
        return None
    return max([process_ar] + [x["bevarande"] for x in ts])


def _typer_mall():
    with open(os.path.join(os.path.dirname(__file__), "content", "ihp_handlingstyper.json"), encoding="utf-8") as fh:
        return json.load(fh)


_KOMMUN_STOD_RE = re.compile(r"\b(?:kommun\w*|stad(?:s|en|ens)?)\b", re.IGNORECASE)
_KOMMUN_NEK_RE = re.compile(r"\b(?:ej|inte|utan|saknar|saknas|inget|ingen)\b", re.IGNORECASE)


def _har_kommun_beslut(stod):
    """True när fältet stod positivt anger kommunalt gallringsbeslut (inkl. t.ex. 'Stockholms stads gallringsbeslut'),
    och inte en nekande fras som 'Ej godkänt av kommunen' (granskningen 2026-12-19)."""
    txt = (stod or "").strip()
    if not txt or not _KOMMUN_STOD_RE.search(txt):
        return False
    return not _KOMMUN_NEK_RE.search(txt)


def kort_tid(ar, stod):
    """Fel om tiden är kortare än sju år utan stöd i kommunens gallringsbeslut, annars None."""
    if ar is not None and ar < MIN_AR and not _har_kommun_beslut(stod):
        return (f"{ar} år är kortare än sju år. Det är tillåtet bara om kommunens gallringsbeslut tillåter det för "
                "motsvarande verksamhet (29 kap. 16 f § skollagen). Skriv vilket beslut det är.")
    return None


def har_kommun_stod(conn, kod, typ=None):
    """True bara när en fastställd (gällande) IHP anger en bevarandetid < 7 år för (kod, typ) MED dokumenterat
    kommunalt gallringsbeslut i fältet stod (29 kap. 16 f § skollagen, K7 2026-12-14)."""
    if not kod or not typ:
        return False
    g = gallande(conn)
    if not g:
        return False
    for p in json.loads(g["plan_json"]).get("processer", []):
        if p.get("kod") == kod:
            for t in p.get("typer") or []:
                if t.get("namn") == typ:
                    bev = t.get("bevarande")
                    return isinstance(bev, int) and bev < MIN_AR and _har_kommun_beslut(t.get("stod"))
    return False

GRANSKA_SYSTEM = """Du granskar en skolas informationshanteringsplan mot lagarna. Skolan är en enskild huvudman som
omfattas av offentlighetsprincipen från 2027. Svara med JSON enligt schemat. Granska mot:
- 29 kap. 16 f § skollagen: allmänna handlingar bevaras i minst sju år. De får gallras tidigare bara i samma
  utsträckning som för motsvarande kommunal verksamhet i kommunen. Gäller 2027–2028 för alla, därefter för mindre huvudmän.
- 29 kap. 16 e § skollagen och 4 kap. 2 § OSL: en beskrivning av organisationen och verksamheten, vem som lämnar
  upplysningar om allmänna handlingar, vilka sekretessregler som vanligen används, och vilka uppgifter som regelbundet
  hämtas från eller lämnas till andra, och hur och när.
- 5 kap. 1–2 §§ OSL: registrering (från 2029 för större huvudmän). Annars ska handlingarna hållas ordnade så att det
  går att se om de har kommit in eller upprättats.
- Arkivlagen (från 2029, 2 a §): 3 § arkivets ändamål, 4 § ansvar, 6 § arkivbeskrivning, systematisk arkivförteckning,
  skydd, bestämma arkivhandlingar och gallra enligt föreskrifterna, 8 § kommunens arkivmyndighet, 10 § gallring.
- Särskilda lagkrav på bevarande: 3 kap. 17 § patientdatalagen (minst 10 år för elevhälsans medicinska insats),
  7 kap. 2 § bokföringslagen (7 år från utgången av kalenderåret då räkenskapsåret avslutades) samt betygskataloger (bevaras).
Regler:
- Påstå bara det som följer av lagrummen ovan. Är du osäker, skriv det i problemet.
- Skriv på enkel svenska. Varje brist: vilket avsnitt, vad problemet är, och vilket lagrum.
- Saknas en uppgift som planen behöver, lägg den som en fråga till registratorn (fragor).
- foljer_lagen är true bara om du inte hittar någon brist."""

ANDRA_SYSTEM = """Du ändrar en skolas informationshanteringsplan enligt registratorns instruktion. Svara med hela den
ändrade planen som JSON, med samma fält som i planen du får. Varje process har en lista typer: en rad per typ av
handling. Ändra bara det som instruktionen gäller. Hitta inte på
uppgifter om skolan: saknas något, låt fältet vara tomt och skriv en fråga i fragor. Följ lagarna: allmänna handlingar
bevaras i minst sju år (29 kap. 16 f § skollagen), om inte en kortare tid gäller för motsvarande kommunal verksamhet.
Beskriv kort vad du ändrade i andringar."""


def _nu():
    from .service import stockholm_now
    return stockholm_now().isoformat()


def forbered(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS ihp_version (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            skapad_at TEXT NOT NULL,
            skapad_av TEXT,
            kalla TEXT NOT NULL,
            status TEXT NOT NULL,
            plan_json TEXT NOT NULL,
            handling_id INTEGER,
            fastslagen_at TEXT,
            fastslagen_av TEXT,
            granskning_accepterad INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS ihp_ai (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            version_id INTEGER NOT NULL,
            typ TEXT NOT NULL,
            status TEXT NOT NULL,
            fraga TEXT,
            plan_hash TEXT,
            resultat_json TEXT,
            skapad_at TEXT NOT NULL,
            klar_at TEXT
        );
    """)


def _huvudman_fran_installningar(conn):
    """Uppgifter om huvudman hämtade från Inställningar (single source of truth, P2-IMP-04 / P4-SLIM-02)."""
    inst = {r[0]: (r[1] or "").strip() for r in conn.execute("SELECT nyckel, varde FROM installning")}
    uppl_delar = [x for x in (inst.get("huvudman_namn"), inst.get("huvudman_epost"), inst.get("huvudman_telefon")) if x]
    return {
        "huvudman": inst.get("huvudman_namn", ""),
        "organisationsnummer": inst.get("huvudman_orgnr", ""),
        "skolenheter": inst.get("huvudman_enheter", ""),
        "kommun": inst.get("huvudman_kommuner", ""),
        "utbyte": inst.get("huvudman_utbyten", ""),
        "upplysningar": ", ".join(uppl_delar),
    }


def synka_huvudman(conn, plan):
    """Fyll i tomma huvudmansuppgifter i en plan från Inställningar utan att skriva över egna ändringar."""
    hm = _huvudman_fran_installningar(conn)
    uppg = plan.setdefault("uppgifter", {})
    for k, v in hm.items():
        if v and not str(uppg.get(k) or "").strip():
            uppg[k] = v
    return plan


def mall(conn):
    """En ny plan, byggd av processerna i systemet och huvudmannens uppgifter."""
    from .katalog import IHP
    processer = []
    typer = _typer_mall()
    for r in conn.execute("SELECT kod, namn, hantering, bevarandetid_ar, gallringsbeslut_ref FROM process ORDER BY kod"):
        k = IHP.get(r["kod"], {})
        processer.append({
            "kod": r["kod"], "namn": r["namn"], "beskrivning": k.get("beskrivning", ""),
            "handlingstyper": ", ".join(k.get("exempel", [])), "hantering": r["hantering"] or k.get("hantering", "REGISTRERAS"),
            "bevarandetid_ar": r["bevarandetid_ar"], "gallringsbeslut_ref": r["gallringsbeslut_ref"] or "",
            "sekretess": SEKRETESS.get(r["kod"], ""), "anmarkning": "", "typer": typer.get(r["kod"], [])})
    uppgifter = {k: "" for k, _, _ in UPPGIFTER}
    uppgifter.update(_huvudman_fran_installningar(conn))
    uppgifter["system"] = "Diariet (det här systemet), e-post"
    return {"egen_plan": False, "egen_plan_ref": "", "uppgifter": uppgifter, "processer": processer,
            "rutiner": {k: text for k, _, text in RUTINER}}


def plan_hash(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def gallande(conn):
    forbered(conn)
    r = conn.execute("SELECT * FROM ihp_version WHERE status = 'GALLER' ORDER BY id DESC LIMIT 1").fetchone()
    return dict(r) if r else None


def utkast(conn, skapa=True, user=None):
    """Utkastet som registratorn arbetar med. Finns inget, skapas ett av den gällande planen eller av mallen."""
    forbered(conn)
    r = conn.execute("SELECT * FROM ihp_version WHERE status = 'UTKAST' ORDER BY id DESC LIMIT 1").fetchone()
    if r or not skapa:
        return dict(r) if r else None
    g = gallande(conn)
    plan = _komplettera(json.loads(g["plan_json"])) if g else mall(conn)
    with conn:
        cur = conn.execute("INSERT INTO ihp_version (skapad_at, skapad_av, kalla, status, plan_json) VALUES (?, ?, ?, 'UTKAST', ?)",
                           (_nu(), (user or {}).get("namn"), "GALLANDE" if g else "MALL", json.dumps(plan, ensure_ascii=False)))
    return dict(conn.execute("SELECT * FROM ihp_version WHERE id = ?", (cur.lastrowid,)).fetchone())


def _komplettera(plan):
    """Komplettera äldre planer med rader per typ av handling, nya standardprocesser (1.1, 1.2, 2.1) och rutiner.
    Befintliga processers egna typer i en sparad eller fastställd plan rörs aldrig."""
    from .katalog import IHP
    typer = _typer_mall()
    befintliga = set()
    for p in plan.get("processer", []):
        befintliga.add(p.get("kod"))
        if "typer" not in p:
            p["typer"] = [] if p.get("handlingstyper") and p["kod"] not in typer else typer.get(p["kod"], [])
    for kod, k in IHP.items():
        if kod not in befintliga:
            plan.setdefault("processer", []).append({
                "kod": kod, "namn": k["namn"], "beskrivning": k.get("beskrivning", ""),
                "handlingstyper": ", ".join(k.get("exempel", [])), "hantering": k.get("hantering", "REGISTRERAS"),
                "bevarandetid_ar": k.get("bevarandetid_ar"), "gallringsbeslut_ref": "",
                "sekretess": SEKRETESS.get(kod, ""), "anmarkning": "", "typer": typer.get(kod, []),
            })
    if plan.get("processer"):
        plan["processer"].sort(key=lambda x: str(x.get("kod") or ""))
    for k, _, text in RUTINER:
        plan.setdefault("rutiner", {}).setdefault(k, text)
    return plan


def saknas(plan):
    """Uppgifter som planen behöver men som inte är ifyllda: frågor till registratorn."""
    ut = []
    if plan.get("egen_plan"):
        if not (plan.get("egen_plan_ref") or "").strip():
            ut.append(("egen_plan_ref", "Var finns er egen plan? Koppla den uppladdade planen och styrelseprotokollet under Aktivera er plan nedan."))
        return ut
    for k, _, fraga in UPPGIFTER:
        if not str(plan.get("uppgifter", {}).get(k, "")).strip():
            ut.append((k, fraga))
    return ut


def tolka_formular(form, gammal):
    """Planen från formuläret på sidan. Tal valideras; resten är text."""
    plan = json.loads(json.dumps(gammal))
    plan["egen_plan"] = form.get("egen_plan") == "1"
    if "egen_plan_ref" in form:
        plan["egen_plan_ref"] = " ".join(str(form.get("egen_plan_ref", "")).split())
    for k, _, _ in UPPGIFTER:
        if k in form:
            plan["uppgifter"][k] = str(form.get(k, "")).strip()
    for p in plan["processer"]:
        kod = p["kod"]
        tid = str(form.get(f"p_{kod}_bevarandetid", "")).strip()
        if f"p_{kod}_bevarandetid" in form:
            if tid and not (tid.isdecimal() and 0 <= int(tid) <= 200):
                raise ValueError(f"Bevarandetiden för {kod} ska vara ett antal år, eller tom för att bevara för alltid.")
            p["bevarandetid_ar"] = int(tid) if tid else None
        for falt in ("hantering", "gallringsbeslut_ref", "sekretess", "handlingstyper", "anmarkning"):
            if f"p_{kod}_{falt}" in form:
                v = str(form.get(f"p_{kod}_{falt}", "")).strip()
                if falt == "hantering" and v not in ("REGISTRERAS", "ORDNAS"):
                    raise ValueError(f"Välj hur handlingarna i {kod} hanteras.")
                p[falt] = v
        if f"t_{kod}_n" in form:
            p["typer"] = _typer_fran_formular(form, kod)
        fel = kort_tid(p.get("bevarandetid_ar"), p.get("gallringsbeslut_ref"))
        if fel and f"p_{kod}_bevarandetid" in form:
            raise ValueError(f"{kod} {p['namn']}: {fel}")
    for k, _, _ in RUTINER:
        if f"r_{k}" in form:
            plan["rutiner"][k] = str(form.get(f"r_{k}", "")).strip()
    return plan


def _typer_fran_formular(form, kod):
    """Raderna för en process. En rad utan namn tas bort. Tiden är ett antal år eller tom (bevaras)."""
    ut = []
    n = str(form.get(f"t_{kod}_n", "0"))
    for i in range(min(int(n), 60) if n.isdecimal() else 0):
        rad = {f: " ".join(str(form.get(f"t_{kod}_{i}_{f}", "")).split()) for f in TYPFALT}
        if not rad["namn"]:
            continue
        if rad["hantering"] not in HANTERING:
            rad["hantering"] = "REGISTRERAS"
        if rad["personuppgifter"] not in PU:
            rad["personuppgifter"] = "JA"
        tid = rad["bevarande"]
        if not tid or tid.lower().startswith("bevara"):
            rad["bevarande"] = "Bevaras"
        elif tid.isdecimal() and int(tid) <= 200:
            rad["bevarande"] = int(tid)
        else:
            raise ValueError(f"{rad['namn']}: skriv ett antal år, eller lämna tomt för att bevara.")
        fel = kort_tid(rad["bevarande"] if isinstance(rad["bevarande"], int) else None, rad["stod"])
        if fel:
            raise ValueError(f"{rad['namn']}: {fel}")
        ut.append(rad)
    return ut


def spara_utkast(conn, plan, user):
    u = utkast(conn, user=user)
    with conn:
        conn.execute("UPDATE ihp_version SET plan_json = ?, kalla = 'MANNISKA', granskning_accepterad = 0 WHERE id = ?",
                     (json.dumps(plan, ensure_ascii=False), u["id"]))
        _inaktuell_pdf(conn, u["id"])
        logg(conn, "ANVANDARE", "UPDATE", "ihp_version", u["id"], efter=json.dumps({"plan_hash": plan_hash(plan)}),
             kanal="ihp", aktor_id=str(user["id"]))
    return u["id"]


def _inaktuell_pdf(conn, version_id):
    """Planen har ändrats: PDF:en som väntar på underskrift gäller en annan text och tas bort."""
    from . import styrdokument
    styrdokument.forbered(conn)
    conn.execute("UPDATE styrdokument SET status = 'BORTTAGET' WHERE nyckel = 'ihp' AND status = 'UTKAST' AND ref_id = ?",
                 (version_id,))


def senaste_granskning(conn, version_id, plan):
    """AI-stödets senaste granskning av just den här planen (samma innehåll), eller None."""
    r = conn.execute("SELECT * FROM ihp_ai WHERE version_id = ? AND typ = 'GRANSKA' AND plan_hash = ? "
                     "ORDER BY id DESC LIMIT 1", (version_id, plan_hash(plan))).fetchone()
    return dict(r) if r else None


def till_underskrift(conn, user, acceptera=False):
    """Gör utkastet till ett dokument för styrelsens underskrift (en PDF med kontrollkod). Kräver att AI-stödet har
    granskat just det här innehållet. Hittade AI-stödet brister, måste registratorn uttryckligen acceptera det
    (acceptera=True). Planen gäller först när det underskrivna dokumentet är registrerat (aktivera)."""
    from . import styrdokument
    u = utkast(conn, skapa=False)
    if not u:
        raise ValueError("Det finns inget utkast.")
    plan = json.loads(u["plan_json"])
    g = senaste_granskning(conn, u["id"], plan)
    if not g or g["status"] != "KLAR":
        raise ValueError("Låt AI-stödet granska planen först.")
    res = json.loads(g["resultat_json"] or "{}")
    if not res.get("foljer_lagen") and not acceptera:
        raise ValueError("AI-stödet hittade brister. Läs dem, och kryssa i att du vill skicka planen till styrelsen ändå.")
    for p in plan["processer"]:
        fel = kort_tid(p.get("bevarandetid_ar"), p.get("gallringsbeslut_ref"))
        if fel:
            raise ValueError(f"{p['kod']} {p['namn']}: {fel}")
    with conn:
        conn.execute("UPDATE ihp_version SET granskning_accepterad = ? WHERE id = ?",
                     (0 if res.get("foljer_lagen") else 1, u["id"]))
    return styrdokument.skapa_utkast(conn, "ihp", som_markdown(plan, u), user, ref_id=u["id"])


def aktivera(conn, version_id, user, handling_id):
    """Styrelsens underskrivna plan är registrerad: versionen gäller och styr bevarandetiderna i diariet."""
    v = conn.execute("SELECT * FROM ihp_version WHERE id = ?", (version_id,)).fetchone()
    plan = json.loads(v["plan_json"])
    nu = _nu()
    with conn:
        conn.execute("UPDATE ihp_version SET status = 'ERSATT' WHERE status = 'GALLER'")
        conn.execute("UPDATE ihp_version SET status = 'GALLER', fastslagen_at = ?, fastslagen_av = ?, handling_id = ? "
                     "WHERE id = ?", (nu, "Styrelsen", handling_id, version_id))
        for p in plan["processer"]:
            conn.execute("UPDATE process SET bevarandetid_ar = ?, hantering = ?, gallringsbeslut_ref = ? WHERE kod = ?",
                         (p.get("bevarandetid_ar"), p.get("hantering") or "REGISTRERAS", p.get("gallringsbeslut_ref") or None, p["kod"]))
        logg(conn, "ANVANDARE", "UPDATE", "ihp_version", version_id,
             efter=json.dumps({"status": "GALLER", "plan_hash": plan_hash(plan), "handling_id": handling_id,
                               "accepterad_trots_brister": bool(v["granskning_accepterad"])}, ensure_ascii=False),
             kanal="ihp", aktor_id=str(user["id"]))
    _berakna_om(conn)


def aktivera_egen_plan(conn, store, user, handling_id, bekraftar=False, beslut_ref=None, beslut_paragraf=None):
    """Ta en redan fastställd extern informationshanteringsplan i bruk direkt utan AI-granskning eller ny
    styrelseunderskrift (SK6, beslut av användaren 2026-12-16). Kopplar handlingen + ev. signerat styrelseprotokoll/ärende
    till styrdokument ('ihp') och aktiverar bevarandetiderna i utkastet."""
    from . import styrdokument
    from .service import diarienummer, berakna_bevaras_till

    u = utkast(conn, user=user)
    plan = _komplettera(json.loads(u["plan_json"]))
    for p in plan["processer"]:
        fel = kort_tid(p.get("bevarandetid_ar"), p.get("gallringsbeslut_ref"))
        if fel:
            raise ValueError(f"{p['kod']} {p['namn']}: {fel}")

    beslut_hid, beslut_aid, paragraf = styrdokument._tolka_beslut_ref(conn, beslut_ref, beslut_paragraf)
    h = conn.execute(
        "SELECT h.id, h.lopnr, h.beskrivning, h.process_kod, h.handlingstyp, h.upprattad_at, h.inkom_at, h.granskad_av, "
        "h.gallrad_at, h.makulerad_at, h.sekretess_lagrum, h.sekretess_falt, h.allman_status, "
        "a.arende_nr AS arende_nr, a.process_kod AS arende_process_kod, a.typ AS arende_typ "
        "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = ?",
        (int(handling_id),),
    ).fetchone()
    if not h:
        raise LookupError("Handlingen finns inte.")
    orsak = styrdokument._handling_ogiltig_orsak(h, "ihp")
    if orsak:
        raise ValueError({
            "borttagen": "En gallrad eller makulerad handling kan inte kopplas som informationshanteringsplan.",
            "sekretess": "En sekretessmarkerad handling kan inte kopplas som informationshanteringsplan.",
            "elevhandling": "En elevhandling kan inte kopplas som informationshanteringsplan.",
            "ej_allman": "En handling som inte är allmän kan inte kopplas som informationshanteringsplan.",
            "ogranskad": "Handlingen är inte granskad och godkänd. Granska den i diariet först.",
        }[orsak])
    fil = conn.execute(
        "SELECT sha256, mime FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL' ORDER BY id LIMIT 1",
        (h["id"],),
    ).fetchone()
    if not fil:
        raise ValueError("Handlingen saknar originalfil.")
    digital = False
    if fil["mime"] == "application/pdf":
        try:
            digital = styrdokument.digitalt_signerad(store.read(fil["sha256"]))
        except FileNotFoundError:
            raise ValueError("Handlingens fil saknas i filförrådet.")
    har_beslut = bool(beslut_hid or beslut_aid)
    if not digital and not bekraftar and not har_beslut:
        raise ValueError("Bekräfta att planen är underskriven, eller välj det signerade protokollet eller ärendet som fastställer planen.")

    dnr = diarienummer(h["lopnr"], h["arende_nr"]) or f"#{h['id']}"
    plan["egen_plan"] = True
    if not str(plan.get("egen_plan_ref") or "").strip():
        plan["egen_plan_ref"] = f"{dnr} – {h['beskrivning']}" if h["beskrivning"] else dnr
    nu = _nu()
    styrdokument.forbered(conn)
    tidigare = styrdokument.gallande(conn, "ihp")
    signering = "DIGITAL" if digital else ("PROTOKOLL" if har_beslut else "PAPPER")
    proc_std, typ_std = styrdokument._standard_process_och_typ("ihp")
    proc = h["process_kod"] or proc_std
    typ = h["handlingstyp"] or typ_std
    ref_datum = h["upprattad_at"] or h["inkom_at"] or nu
    with conn:
        conn.execute("UPDATE ihp_version SET plan_json = ?, skapad_at = ? WHERE id = ?",
                     (json.dumps(plan, ensure_ascii=False), nu, u["id"]))
        if not h["process_kod"] or not h["handlingstyp"]:
            conn.execute(
                "UPDATE handling SET process_kod = ?, handlingstyp = ?, bevaras_till = COALESCE(bevaras_till, ?) "
                "WHERE id = ?",
                (proc, typ, berakna_bevaras_till(conn, proc, ref_datum, typ), h["id"]),
            )
        if tidigare:
            conn.execute("UPDATE styrdokument SET status = 'ERSATT' WHERE id = ?", (tidigare["id"],))
        conn.execute("UPDATE styrdokument SET status = 'BORTTAGET' WHERE nyckel = 'ihp' AND status = 'UTKAST'")
        sid = conn.execute(
            "INSERT INTO styrdokument (nyckel, status, text_md, ref_id, skapad_at, skapad_av, handling_id, signering, "
            "registrerad_at, registrerad_av, beslut_handling_id, beslut_arende_id, beslut_paragraf) "
            "VALUES ('ihp', 'GALLER', '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (u["id"], nu, str(user["id"]), h["id"], signering, nu, str(user["id"]),
             beslut_hid, beslut_aid, paragraf),
        ).lastrowid
        logg(conn, "ANVANDARE", "UPDATE", "styrdokument", sid, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": "Informationshanteringsplan", "status": "GALLER", "handling_id": h["id"],
                               "egen_plan": True, "underskrift": signering.lower(),
                               **({"beslut_handling_id": beslut_hid} if beslut_hid else {}),
                               **({"beslut_arende_id": beslut_aid} if beslut_aid else {}),
                               **({"beslut_paragraf": paragraf} if paragraf else {}),
                               "ersatter": tidigare["id"] if tidigare else None}, ensure_ascii=False))
    if har_beslut:
        styrdokument._lanka_protokoll_beslut(conn, sid, beslut_hid, beslut_aid, paragraf)
    aktivera(conn, u["id"], user, h["id"])
    return h["id"]


def _berakna_om(conn):
    """Nya bevarandetider för handlingar som inte är gallrade (gallringsspärren före sju år finns kvar i gallra)."""
    from .service import berakna_bevaras_till
    with conn:
        for h in conn.execute("SELECT id, process_kod, handlingstyp, COALESCE(inkom_at, upprattad_at) AS d FROM handling "
                              "WHERE gallrad_at IS NULL AND process_kod IS NOT NULL").fetchall():
            if h["d"]:
                conn.execute("UPDATE handling SET bevaras_till = ? WHERE id = ?",
                             (berakna_bevaras_till(conn, h["process_kod"], h["d"], h["handlingstyp"]), h["id"]))


def _tid(x):
    return f"{x} år" if isinstance(x, int) else "Bevaras"


def som_markdown(plan, version):
    """Planen som text, för PDF:en som styrelsen skriver under och för läsvyn."""
    u = plan.get("uppgifter", {})
    r = plan.get("rutiner", {})
    rader = [f"# Informationshanteringsplan för {u.get('huvudman') or 'huvudman'}", ""]
    if u.get("organisationsnummer"):
        rader += [f"Organisationsnummer: {u['organisationsnummer']}", ""]
    rader += [f"Version {version.get('id') or '–'}."
              + (f" Fastställd {str(version['fastslagen_at'])[:10]} av styrelsen." if version.get("fastslagen_at") else ""), ""]
    if plan.get("egen_plan"):
        rader += ["Huvudmannen har en egen informationshanteringsplan: " + (plan.get("egen_plan_ref") or "–") + ".",
                  "Den här sammanställningen visar bevarandetiderna som diariet använder. Typen av handling styr tiden. "
                  "En handling utan typ bevaras lika länge som den längsta tiden i processen.", ""]
    for k, namn, _ in RUTINER[:2]:
        rader += [f"## {namn}", "", r.get(k) or "–", ""]
    rader += ["## Uppgifter om huvudman", ""]
    for k, namn, _ in UPPGIFTER:
        if k not in ("huvudman", "organisationsnummer", "beslutad_av", "beslutsdatum"):
            rader += [f"{namn}: {u.get(k) or '–'}", ""]
    rader += ["## Lagstöd", "",
              "2027–2028: 2 kap. 3 a § offentlighets- och sekretesslagen (OSL). Handlingarna hålls ordnade (29 kap. 16 e § "
              "skollagen) och bevaras i minst sju år, om inte kommunens gallringsbeslut tillåter kortare tid "
              "(29 kap. 16 f § skollagen).", "",
              "Från 2029: registrering enligt 5 kap. 1–2 §§ OSL, beskrivning enligt 4 kap. 2 § OSL, och arkivlagen "
              "(3, 4, 6, 8 och 10 §§). Kommunens arkivmyndighet har tillsyn.", "",
              "Personuppgifter: dataskyddsförordningen artikel 5 och 30.", "",
              "## Så läser du planen", "",
              "Hantering: Registreras, Hålls ordnad, eller Ringa betydelse. Under 2027–2028 räcker det att alla handlingar "
              "hålls ordnade. Bevarande: antal år, eller Bevaras (gallras aldrig). Stöd: varför tiden gäller.", ""]
    for p in plan.get("processer", []):
        rader += [f"## {p['kod']} {p['namn']}", ""]
        if p.get("beskrivning"):
            rader += [p["beskrivning"], ""]
        tid = _tid(p.get("bevarandetid_ar"))
        rader += [f"Bevarande i diariet: {tid}."
                  + (f" Gallringsbeslut: {p['gallringsbeslut_ref']}." if p.get("gallringsbeslut_ref") else ""), "",
                  f"Vanlig sekretess: {p.get('sekretess') or '–'}", ""]
        for t in p.get("typer") or []:
            hant = HANTERING.get(t.get("hantering"), t.get("hantering") or "")
            delar = [hant + (f" ({t['forvaring']})" if t.get("forvaring") else ""),
                     f"Sekretess: {t['sekretess']}" if t.get("sekretess") else "Ingen vanlig sekretess",
                     "Personuppgifter: " + PU.get(t.get("personuppgifter"), "–").lower(),
                     "Bevaras" if not isinstance(t.get("bevarande"), int) else f"Gallras tidigast efter {t['bevarande']} år",
                     f"Stöd: {t['stod']}" if t.get("stod") else "", t.get("anmarkning") or ""]
            rader += [f"- {t['namn']}. " + ". ".join(d.rstrip(".") for d in delar if d) + ".", ""]
        if not p.get("typer") and p.get("handlingstyper"):
            rader += [f"Handlingar: {p['handlingstyper']}", ""]
        if p.get("anmarkning"):
            rader += [f"Anmärkning: {p['anmarkning']}", ""]
    for k, namn, _ in RUTINER[2:]:
        rader += [f"## {namn}", "", r.get(k) or "–", ""]
    return "\n".join(rader)


# --- AI-stödet: granska eller ändra, i bakgrunden (sidan frågar tills det är klart) ---

GRANSKA_SCHEMA = {"type": "object", "properties": {
    "foljer_lagen": {"type": "boolean"},
    "brister": {"type": "array", "items": {"type": "object", "properties": {
        "avsnitt": {"type": "string"}, "problem": {"type": "string"}, "lagrum": {"type": "string"}},
        "required": ["avsnitt", "problem", "lagrum"]}},
    "fragor": {"type": "array", "items": {"type": "object", "properties": {
        "falt": {"type": "string"}, "fraga": {"type": "string"}}, "required": ["falt", "fraga"]}}},
    "required": ["foljer_lagen", "brister", "fragor"]}


def _kompakt_for_granskning(plan):
    """Kompakt textsammanfattning av planen för GRANSKA-anropet (beslut av användaren 2026-12-16).
    Krymper prompten kraftigt jämfört med rå JSON (88 handlingstyper + dubblettfält) utan att tappa lagstöd eller tider."""
    rader = []
    if plan.get("egen_plan"):
        rader.append(f"Egen plan: Ja ({plan.get('egen_plan_ref') or 'saknar referens'})")
    u = plan.get("uppgifter") or {}
    u_rader = [f"- {k} ({namn}): {u[k]}" for k, namn, _ in UPPGIFTER if str(u.get(k) or "").strip()]
    if u_rader:
        rader += ["## Uppgifter", *u_rader]
    rader.append("## Processer och handlingstyper")
    for p in plan.get("processer") or []:
        delar = [f"{p['kod']} {p.get('namn', '')}", f"Hantering: {p.get('hantering') or 'REGISTRERAS'}",
                 f"Bevarande: {_tid(p.get('bevarandetid_ar'))}"]
        if p.get("gallringsbeslut_ref"):
            delar.append(f"Beslut: {p['gallringsbeslut_ref']}")
        if p.get("sekretess"):
            delar.append(f"Sekretess: {p['sekretess']}")
        if p.get("anmarkning"):
            delar.append(f"Anm: {p['anmarkning']}")
        rader.append("### " + " | ".join(delar))
        ts = p.get("typer") or []
        if ts:
            for t in ts:
                td = [t.get("namn", ""), HANTERING.get(t.get("hantering"), t.get("hantering") or ""),
                      _tid(t.get("bevarande")), f"PU:{t.get('personuppgifter') or 'JA'}"]
                if t.get("stod"):
                    td.append(f"Stöd: {t['stod']}")
                if t.get("sekretess"):
                    td.append(f"Sekr: {t['sekretess']}")
                if t.get("anmarkning"):
                    td.append(f"Anm: {t['anmarkning']}")
                rader.append("- " + " | ".join(x for x in td if x))
        elif p.get("handlingstyper"):
            rader.append(f"- Handlingar: {p['handlingstyper']}")
    rut = plan.get("rutiner") or {}
    r_rader = [f"- {namn}: {rut[k]}" for k, namn, _ in RUTINER if str(rut.get(k) or "").strip()]
    if r_rader:
        rader += ["## Rutiner", *r_rader]
    return "\n".join(rader)


def _llm(system, prompt, schema, tanke_tak=2048):
    """Ett anrop till den lokala språkmodellen via OpenAI-kompatibelt API (llamAmpere, llama.cpp, vLLM m.fl.).
    Sätter max_tokens och tanketak samt gör automatiska omförsök i tre steg (normal -> thinking low -> utan tanke)
    vid 502, tomt svar, trasig JSON eller timeout (beslut av användaren 2026-12-16). Går att byta ut i testerna via ihp.LLM."""
    import httpx
    from .agent import MAX_TOKENS, TANKE_TAK, get_llm_url, llm_huvud, llm_modell, llm_sparrade
    url = get_llm_url()
    headers = llm_huvud()
    bas = {
        "model": llm_modell(),
        "temperature": 0,
        "max_tokens": MAX_TOKENS,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "response_format": {"type": "json_schema", "json_schema": {"name": "svar", "schema": schema}},
        **llm_sparrade(),
    }
    tank = os.environ.get("DIARIUM_AI_TANK", "1") != "0"
    niva = os.environ.get("DIARIUM_AI_NIVA", "").strip().lower()
    if niva == "none":
        tank = False

    tak = min(int(tanke_tak or TANKE_TAK), TANKE_TAK)
    forsok = []
    if tank:
        b1 = {**bas, "chat_template_kwargs": {"enable_thinking": True}, "reasoning_budget_tokens": tak}
        if niva:
            b1["reasoning_effort"] = niva
        forsok.append((b1, 240))
        if niva != "low":
            forsok.append(({**bas, "chat_template_kwargs": {"enable_thinking": True},
                            "reasoning_effort": "low", "reasoning_budget_tokens": min(1024, tak)}, 180))
    forsok.append(({**bas, "chat_template_kwargs": {"enable_thinking": False}}, 180))

    for i, (body, timeout) in enumerate(forsok):
        sista = (i == len(forsok) - 1)
        try:
            r = httpx.post(f"{url}/v1/chat/completions", json=body, headers=headers, timeout=timeout)
            if not sista and r.status_code == 502:
                continue
            r.raise_for_status()
            content = (r.json().get("choices") or [{}])[0].get("message", {}).get("content") or ""
            if not content.strip():
                if not sista:
                    continue
                raise ValueError("AI-stödet gav ett tomt svar.")
            return json.loads(content)
        except (httpx.TimeoutException, json.JSONDecodeError):
            if sista:
                raise
        except httpx.HTTPStatusError as e:
            if sista or e.response is None or e.response.status_code != 502:
                raise


LLM = _llm
# Större än den längsta kedjan av omförsök i _llm (240 + 180 + 180 = 600 s) med marginal, så att ett pågående
# jobb som gör sitt sista försök inte avbryts och markeras som fel medan det fortfarande kör (granskningen 2026-12-17).
_STUCK_MINUTER = 15


def _feltext(e):
    """Tydligt svenskt felmeddelande till användaren (aldrig tom sträng från httpx.ReadTimeout)."""
    import httpx
    if isinstance(e, httpx.TimeoutException):
        return "AI-stödet nådde tidsgränsen (servern kan vara upptagen med andra jobb i bakgrunden). Försök igen om en stund."
    if isinstance(e, httpx.ConnectError):
        return "Kunde inte nå AI-servern just nu. Försök igen om en stund."
    if isinstance(e, httpx.HTTPStatusError):
        return f"AI-servern svarade med fel ({e.response.status_code}). Försök igen om en stund."
    if isinstance(e, json.JSONDecodeError):
        return "AI-stödet gav ett ofullständigt svar. Försök igen."
    return str(e)[:300] or type(e).__name__


def starta_ai(db_path, version_id, typ, fraga="", vanta=False):
    """Starta AI-stödets granskning (GRANSKA) eller ändring (ANDRA) av en version. Returnerar jobbets id."""
    from .db import connect
    conn = connect(db_path)
    try:
        forbered(conn)
        v = conn.execute("SELECT plan_json FROM ihp_version WHERE id = ?", (version_id,)).fetchone()
        if not v:
            raise ValueError("Planen finns inte.")
        from datetime import timedelta
        from .service import stockholm_now
        plan = json.loads(v["plan_json"])
        ph = plan_hash(plan)
        grans = (stockholm_now() - timedelta(minutes=_STUCK_MINUTER)).isoformat()
        try:
            conn.execute("BEGIN IMMEDIATE")  # kontrollen och insättningen sker i en och samma skrivlåsta transaktion
            # Rensa fastnade KOR-jobb äldre än _STUCK_MINUTER så användaren aldrig låses ute i onödan.
            conn.execute(
                "UPDATE ihp_ai SET status = 'FEL', resultat_json = ?, klar_at = ? WHERE status = 'KOR' AND skapad_at <= ?",
                (json.dumps({"fel": "Arbetet nådde tidsgränsen och avbröts. Försök igen."}, ensure_ascii=False), _nu(), grans),
            )
            if typ == "GRANSKA":
                # Om användaren sparat ett nytt utkast medan en gammal GRANSKA körs på ett äldre plan_hash: avbryt det gamla.
                conn.execute(
                    "UPDATE ihp_ai SET status = 'AVBRUTEN', klar_at = ? "
                    "WHERE status = 'KOR' AND typ = 'GRANSKA' AND plan_hash IS NOT ?",
                    (_nu(), ph),
                )
            if conn.execute("SELECT 1 FROM ihp_ai WHERE status = 'KOR' AND skapad_at > ?", (grans,)).fetchone():
                conn.commit()
                raise ValueError("AI-stödet arbetar redan med planen. Vänta tills det är klart.")
            cur = conn.execute("INSERT INTO ihp_ai (version_id, typ, status, fraga, plan_hash, skapad_at) VALUES (?, ?, 'KOR', ?, ?, ?)",
                               (version_id, typ, fraga, ph, _nu()))
            jid = cur.lastrowid
            conn.commit()
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
    finally:
        conn.close()
    t = threading.Thread(target=_kor_ai, args=(db_path, jid), daemon=True)
    t.start()
    if vanta or os.environ.get("DIARIUM_JOBB_SYNKRONT") == "1":
        t.join()
    return jid


def _kor_ai(db_path, jid):
    from .db import connect
    conn = connect(db_path)
    try:
        j = conn.execute("SELECT * FROM ihp_ai WHERE id = ?", (jid,)).fetchone()
        v = conn.execute("SELECT * FROM ihp_version WHERE id = ?", (j["version_id"],)).fetchone()
        plan = json.loads(v["plan_json"])
        try:
            if j["typ"] == "GRANSKA":
                # Det som redan saknas frågar sidan om. AI-stödet ska inte fråga samma sak en gång till.
                redan = [k for k, _ in saknas(plan)]
                prompt = ("Uppgifter som registratorn redan har fått frågor om (fråga inte om dem, och räkna "
                          "dem inte som brister): " + (", ".join(redan) or "inga") + ".\nFältnamnen för frågor är nycklarna i "
                          "planens uppgifter, eller processens kod.\n\nPlanen:\n" + _kompakt_for_granskning(plan))
                res = _llm(GRANSKA_SYSTEM, prompt, GRANSKA_SCHEMA, tanke_tak=2048) if LLM is _llm else LLM(GRANSKA_SYSTEM, prompt, GRANSKA_SCHEMA)
                res = {"foljer_lagen": bool(res.get("foljer_lagen")), "brister": list(res.get("brister") or [])[:20],
                       "fragor": [f for f in list(res.get("fragor") or [])[:20] if f.get("falt") not in redan]}
                if res["brister"]:
                    res["foljer_lagen"] = False
            else:
                schema = {"type": "object", "properties": {"plan": {"type": "object"}, "andringar": {"type": "string"},
                                                           "fragor": {"type": "array", "items": {"type": "string"}}},
                          "required": ["plan", "andringar", "fragor"]}
                prompt = "Instruktion: " + (j["fraga"] or "") + "\n\nPlanen:\n" + json.dumps(plan, ensure_ascii=False)
                svar = _llm(ANDRA_SYSTEM, prompt, schema, tanke_tak=4096) if LLM is _llm else LLM(ANDRA_SYSTEM, prompt, schema)
                ny = _sammanfoga(plan, svar.get("plan") or {})
                res = {"plan": ny, "andringar": str(svar.get("andringar", ""))[:1500], "fragor": list(svar.get("fragor") or [])[:20]}
            with conn:
                if conn.execute("UPDATE ihp_ai SET status = 'KLAR', resultat_json = ?, klar_at = ? WHERE id = ? AND status = 'KOR'",
                                (json.dumps(res, ensure_ascii=False), _nu(), jid)).rowcount:
                    logg(conn, "AI", "UPDATE", "ihp_ai", jid, efter=json.dumps({"typ": j["typ"]}), kanal="ihp")
        except Exception as e:
            with conn:
                conn.execute("UPDATE ihp_ai SET status = 'FEL', resultat_json = ?, klar_at = ? WHERE id = ? AND status = 'KOR'",
                             (json.dumps({"fel": _feltext(e)}, ensure_ascii=False), _nu(), jid))
    finally:
        conn.close()


def _sammanfoga(gammal, ny):
    """AI-stödets plan, men bara de fält som finns i planen: inga nya processer eller okända fält."""
    ut = json.loads(json.dumps(gammal))
    for k in ("egen_plan_ref",):
        if isinstance(ny.get(k), str):
            ut[k] = ny[k]
    for k in ut.get("uppgifter", {}):
        v = (ny.get("uppgifter") or {}).get(k)
        if isinstance(v, str):
            ut["uppgifter"][k] = v
    nya_p = {p.get("kod"): p for p in (ny.get("processer") or []) if isinstance(p, dict)}
    for p in ut.get("processer", []):
        q = nya_p.get(p["kod"])
        if not q:
            continue
        for falt in ("hantering", "gallringsbeslut_ref", "sekretess", "handlingstyper", "anmarkning", "beskrivning"):
            if isinstance(q.get(falt), str):
                p[falt] = q[falt] if falt != "hantering" or q[falt] in ("REGISTRERAS", "ORDNAS") else p[falt]
        if isinstance(q.get("typer"), list):
            p["typer"] = [{f: (t.get(f) if f == "bevarande" else str(t.get(f) or "")) for f in TYPFALT}
                          for t in q["typer"] if isinstance(t, dict) and str(t.get("namn") or "").strip()][:40]
            for t in p["typer"]:
                if not (t["bevarande"] == "Bevaras" or (isinstance(t["bevarande"], int) and 0 <= t["bevarande"] <= 200)):
                    t["bevarande"] = "Bevaras"
                if kort_tid(t["bevarande"] if isinstance(t["bevarande"], int) else None, t["stod"]):
                    t["bevarande"] = MIN_AR
        if "bevarandetid_ar" in q and (q["bevarandetid_ar"] is None or (isinstance(q["bevarandetid_ar"], int) and 0 <= q["bevarandetid_ar"] <= 200)):
            p["bevarandetid_ar"] = q["bevarandetid_ar"]
    for k in ut.get("rutiner", {}):
        v = (ny.get("rutiner") or {}).get(k)
        if isinstance(v, str):
            ut["rutiner"][k] = v
    return ut


def godkann_ai_andring(conn, user, jid):
    """Registratorn godkänner AI-stödets ändring: den blir det nya utkastet (som sedan granskas och fastställs)."""
    j = conn.execute("SELECT * FROM ihp_ai WHERE id = ? AND typ = 'ANDRA' AND status = 'KLAR'", (jid,)).fetchone()
    if not j:
        raise ValueError("Förslaget finns inte, eller är redan hanterat.")
    v = conn.execute("SELECT status FROM ihp_version WHERE id = ?", (j["version_id"],)).fetchone()
    if not v or v["status"] != "UTKAST":
        raise ValueError("Förslaget gäller inte längre ett utkast.")
    res = json.loads(j["resultat_json"])
    with conn:
        n = conn.execute("UPDATE ihp_version SET plan_json = ?, kalla = 'AI', granskning_accepterad = 0 "
                         "WHERE id = ? AND status = 'UTKAST'",
                         (json.dumps(res["plan"], ensure_ascii=False), j["version_id"])).rowcount
        if not n:
            raise ValueError("Förslaget gäller inte längre ett utkast.")
        _inaktuell_pdf(conn, j["version_id"])
        conn.execute("UPDATE ihp_ai SET status = 'GODKAND' WHERE id = ?", (jid,))
        logg(conn, "ANVANDARE", "UPDATE", "ihp_version", j["version_id"],
             efter=json.dumps({"ai_andring_godkand": jid}), kanal="ihp", aktor_id=str(user["id"]))


def avsla_ai_andring(conn, user, jid):
    with conn:
        conn.execute("UPDATE ihp_ai SET status = 'AVSLAGEN' WHERE id = ? AND typ = 'ANDRA' AND status = 'KLAR'", (jid,))
        logg(conn, "ANVANDARE", "UPDATE", "ihp_ai", jid, efter=json.dumps({"avslagen": True}), kanal="ihp", aktor_id=str(user["id"]))


def skillnader(gammal, ny):
    """Vad AI-stödets förslag ändrar, för sidan: [(fält, före, efter)]."""
    ut = []
    for k, namn, _ in UPPGIFTER:
        a, b = gammal["uppgifter"].get(k, ""), ny["uppgifter"].get(k, "")
        if a != b:
            ut.append((namn, a or "–", b or "–"))
    gp = {p["kod"]: p for p in gammal["processer"]}
    for p in ny["processer"]:
        g = gp.get(p["kod"], {})
        for falt, namn in (("bevarandetid_ar", "bevarandetid (år)"), ("hantering", "hantering"), ("gallringsbeslut_ref", "gallringsbeslut"),
                           ("sekretess", "sekretess"), ("handlingstyper", "handlingar"), ("anmarkning", "anmärkning"), ("beskrivning", "beskrivning")):
            if g.get(falt) != p.get(falt):
                ut.append((f"{p['kod']} {p['namn']}: {namn}", "–" if g.get(falt) in (None, "") else str(g.get(falt)),
                           "–" if p.get(falt) in (None, "") else str(p.get(falt))))
        if (g.get("typer") or []) != (p.get("typer") or []):
            fore = {t["namn"]: t for t in g.get("typer") or []}
            efter = {t["namn"]: t for t in p.get("typer") or []}
            for n in sorted(set(fore) | set(efter)):
                if fore.get(n) != efter.get(n):
                    ut.append((f"{p['kod']} {p['namn']}: {n}", _typtext(fore.get(n)), _typtext(efter.get(n))))
    for k, namn, _ in RUTINER:
        if gammal["rutiner"].get(k) != ny["rutiner"].get(k):
            ut.append((namn, gammal["rutiner"].get(k) or "–", ny["rutiner"].get(k) or "–"))
    return ut


def _typtext(t):
    if not t:
        return "–"
    return f"{HANTERING.get(t.get('hantering'), '')}, {_tid(t.get('bevarande'))}" + (f", {t['stod']}" if t.get("stod") else "")
