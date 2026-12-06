"""Porten till Lämna in och hjälpen på sidan (P1–P9, docs/plan/2026-11-19_porten.md).

Personen skriver sin e-postadress på jobbet och får en länk (30 minuter, en gång). Knappen på länkens sida sätter kakan
lamna_in, som gäller i 12 timmar i den webbläsaren. Elevernas adresser (fornamn.efternamn.elev@...) får aldrig en länk.
Bara hash av koderna sparas. Hjälpen (Fråga {namn} (AI)) svarar på frågor om lathunden och sidan; den ser inga filer,
utkast eller ärenden. Meddelandena tas bort med sessionen."""
import asyncio
import functools
import hashlib
import os
import re
import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

KAKA = "lamna_in"
LANK_MINUTER = 30
TIMMAR = 12                      # förslag, inte beslutat (P4)
PER_ADRESS, PER_DATOR = 3, 10    # länkar i timmen (P3)
HJALP_PER_TIMME, HJALP_MAX, MAX_TEXT = 20, 40, 2000   # P7
AMNE = "Din länk till Personalingång"
ELEV = "elev@"                   # elevernas adresser slutar alltid på .elev@ (användaren 2026-11-19)
SCHEMA = {"type": "object", "properties": {"svar": {"type": "string", "maxLength": 1800}}, "required": ["svar"]}


def _nu():
    return datetime.now(ZoneInfo("Europe/Stockholm"))


def _tid(dt=None):
    return (dt or _nu()).isoformat(timespec="seconds")


def _hash(kod):
    return hashlib.sha256((kod or "").encode("utf-8")).hexdigest()


def _mejla(till, amne, text):
    """Skickar mejlet med fast text (inte AI-assistenten). Returnerar ett fel eller None. Testerna byter ut den här."""
    from .eht import _mejla as mejla
    return mejla(till, amne, text, avsandare="Personalingång")


PRIVATA_DOMANER = {
    "gmail.com", "googlemail.com", "hotmail.com", "hotmail.se", "outlook.com",
    "live.com", "live.se", "icloud.com", "me.com", "yahoo.com", "yahoo.se",
    "telia.com", "proton.me", "protonmail.com",
}


def prova(conn, epost):
    """(adressen i små bokstäver, fel). Giltig adress, aldrig en elevs (P2), och på skolans domän om den är satt."""
    from .eht import anmal_doman_krav
    from .service import _epost_adress
    a = " ".join(str(epost or "").split()).lower()
    if not a or len(a) > 200 or _epost_adress(a) != a:
        return a, "Skriv din e-postadress på jobbet."
    lokal, _, e_dom = a.rpartition("@")
    if lokal == "elev" or lokal.endswith(".elev") or lokal.startswith("elev.") or e_dom.startswith("elev."):
        return a, ("Sidan är för skolans personal. Är du elev? Prata med en vuxen på skolan som du litar på. "
                   "Är någon i fara, ring 112.")
    doman = anmal_doman_krav(conn)
    if doman and e_dom != doman:
        return a, f"Använd din e-postadress på jobbet, den som slutar på @{doman}."
    if not doman and e_dom in PRIVATA_DOMANER:
        return a, "Använd din e-postadress på jobbet, inte en privat adress."
    return a, None


def for_manga(conn, epost, dator):
    """Sant när adressen eller datorn redan har fått så många länkar som får skickas i timmen (P3)."""
    sedan = _tid(_nu() - timedelta(hours=1))
    n_a = conn.execute("SELECT COUNT(*) FROM porten WHERE epost = ? AND skapad_at > ?", (epost, sedan)).fetchone()[0]
    n_d = conn.execute("SELECT COUNT(*) FROM porten WHERE dator = ? AND skapad_at > ?", (_hash(dator)[:16], sedan)).fetchone()[0]
    return n_a >= PER_ADRESS or n_d >= PER_DATOR


def skicka_lank(conn, epost, dator, val="", mejla=True):
    """Sparar en länk och mejlar den. Returnerar (fel, koden)."""
    kod = secrets.token_urlsafe(24)
    nu = _nu()
    with conn:
        conn.execute("INSERT INTO porten (epost, dator, lank_hash, lank_till, skapad_at, val) VALUES (?, ?, ?, ?, ?, ?)",
                     (epost, _hash(dator)[:16], _hash(kod), _tid(nu + timedelta(minutes=LANK_MINUTER)), _tid(nu), val))
    if not mejla:
        return None, kod
    from .eht import _lank
    text = (f"Hej!\n\nHär är din länk till Personalingång, skolans sida för personalen. Den gäller i {LANK_MINUTER} minuter och en gång:\n\n"
            f"{_lank('/lamna-in/oppna/' + kod)}\n\nKlicka på knappen Öppna Personalingång. Sedan är sidan öppen i den webbläsaren i "
            f"{TIMMAR} timmar.\n\nHar du inte bett om länken? Då kan du radera mejlet.\n")
    fel = _mejla(epost, AMNE, text)
    if fel:
        with conn:
            conn.execute("DELETE FROM porten WHERE lank_hash = ?", (_hash(kod),))
    return fel, kod


def lank(conn, kod):
    """Raden för en länk som gäller, annars None."""
    return conn.execute("SELECT * FROM porten WHERE lank_hash = ? AND lank_till > ?", (_hash(kod), _tid())).fetchone()


def oppna(conn, kod):
    """Knappen på länkens sida: länken förbrukas och en session börjar. Returnerar (sessionens kod, val) eller None."""
    rad = lank(conn, kod)
    if not rad:
        return None
    sess = secrets.token_urlsafe(32)
    with conn:
        n = conn.execute("UPDATE porten SET lank_hash = NULL, sess_hash = ?, sess_till = ? WHERE id = ? AND lank_hash = ?",
                         (_hash(sess), _tid(_nu() + timedelta(hours=TIMMAR)), rad["id"], rad["lank_hash"])).rowcount
    return (sess, rad["val"] or "") if n else None


def hitta(conn, request):
    """Sessionen för webbläsaren (id, epost), eller None."""
    kod = request.cookies.get(KAKA)
    if not kod:
        return None
    return conn.execute("SELECT id, epost FROM porten WHERE sess_hash = ? AND sess_till > ?", (_hash(kod), _tid())).fetchone()


def avsluta(conn, request):
    s = hitta(conn, request)
    if s:
        with conn:
            conn.execute("DELETE FROM porten_rad WHERE porten_id = ?", (s["id"],))
            conn.execute("DELETE FROM porten WHERE id = ?", (s["id"],))


def satt_kaka(resp, sess):
    resp.set_cookie(KAKA, sess, max_age=TIMMAR * 3600, httponly=True, samesite="lax",
                    secure=os.environ.get("DIARIUM_HTTPS", "") == "1", path="/")


_UTAN_SPAR = {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


def sida(conn, lage="port", status=200, falt=None, **ctx):
    """Porten och dess steg (lamna_in.html: port, skickat, oppna). Används också av elevvägen (POST /anmal)."""
    from fastapi.responses import Response
    from .api import kvitto
    from .eht import _anmal_doman, anmal_doman_krav
    from .ui import render_template
    html = render_template("lamna_in.html", {"active": None, "user": None, "lage": lage, "v": {}, "porten": None,
                                             "doman": _anmal_doman(conn), "doman_krav": anmal_doman_krav(conn), **ctx})
    return Response(html, media_type="text/html", status_code=status,
                    headers={**_UTAN_SPAR, **kvitto(None), **({"X-Fel-Falt": falt} if falt else {})})


def rensa(conn):
    """Länkar och sessioner som har gått ut tas bort, med hjälpens meddelanden (P4, P7)."""
    nu = _tid()
    with conn:
        conn.execute("DELETE FROM porten_rad WHERE porten_id IN (SELECT id FROM porten WHERE COALESCE(sess_till, lank_till) < ?)",
                     (nu,))
        conn.execute("DELETE FROM porten WHERE COALESCE(sess_till, lank_till) < ?", (nu,))


# Hjälpen (P6, P7)

def rader(conn, pid):
    return [dict(r) for r in conn.execute("SELECT fran, text FROM porten_rad WHERE porten_id = ? ORDER BY id", (pid,))]


def hjalp_ctx(conn, s, fel=None):
    """Det som rutan Fråga {namn} (AI) behöver."""
    from . import assistent
    namn = assistent.visning(conn)
    return {"namn": namn, "knapp": assistent.knapp(conn), "fel": fel, "max_text": MAX_TEXT,
            "rader": [{"vem": namn if r["fran"] == "AI" else "Du", "ai": r["fran"] == "AI", "text": r["text"]}
                      for r in rader(conn, s["id"])]}


def for_manga_fragor(conn, pid):
    sedan = _tid(_nu() - timedelta(hours=1))
    n_t = conn.execute("SELECT COUNT(*) FROM porten_rad WHERE porten_id = ? AND fran = 'PERSON' AND skapad_at > ?",
                       (pid, sedan)).fetchone()[0]
    n = conn.execute("SELECT COUNT(*) FROM porten_rad WHERE porten_id = ? AND fran = 'PERSON'", (pid,)).fetchone()[0]
    return n_t >= HJALP_PER_TIMME or n >= HJALP_MAX


_SIDA_VAL = {
    "elev": (
        "Kränkning (/lamna-in?val=elev) – stegvis anmälan enligt 6 kap. 10 § skollagen. Steg 1 visar när anmälan krävs, "
        "låter dig välja inblandade personer ur skolans lista (eller skriva namn), beskriva händelsen och klicka på "
        "AI-granskning för kontroll av datum, plats och saklighet. Steg 2 låter dig bifoga mejl/skärmbilder och skicka "
        "in till rektorn och elevhälsan.",
        "skollagen-6",
        "",
    ),
    "oro": (
        "Oro för barn eller elev (/lamna-in?val=oro) – anmälan om oro till elevhälsan och rektorn. Påminner även om "
        "den personliga skyldigheten att genast göra orosanmälan till socialtjänsten vid misstanke om att ett barn far "
        "illa (19 kap. 1 § socialtjänstlagen, 29 kap. 13 § skollagen).",
        "skollagen-29",
        "",
    ),
    "olycka": (
        "Olycksfall (/lamna-in?val=olycka) – rapport om olycka eller tillbud i verksamheten, med snabbval för plats, "
        "händelsebeskrivning och möjlighet att bifoga bilder eller mejl.",
        "osl-23",
        "",
    ),
    "fil": (
        "Handling (/lamna-in?val=fil) – lämna in mejl (.eml), PDF, Office-filer eller skärmbilder till diariet utan att "
        "skicka känsliga uppgifter via vanlig e-post. På sidan finns även lathunden (Grönt/Gult/Rött) och snabbkollen.",
        "tf-2-kap",
        "",
    ),
    "klagomal": (
        "Klagomål (/lamna-in?val=klagomal) – klagomål från verifierad personal till rektorn eller huvudmannen "
        "(styrelsen). Din verifierade jobbmejl från Porten följer med så mottagaren vet vem som lämnar klagomålet. "
        "Du väljer mottagare, beskriver vad klagomålet gäller, kan ange skolenhet och bifoga filer.",
        "osl-23",
        "/hjalp/externa/klagomal_och_synpunkter",
    ),
    "foremal": (
        "Omhändertaget föremål (/lamna-in?val=foremal) – skriftlig dokumentation enligt 5 kap. 22–24 §§ skollagen när "
        "ett föremål inte återlämnats efter lektionens slut. På sidan väljer du elev (sök i skolans lista eller skriv "
        "namn), klickar snabbchips (Vape, Snus, Mobiltelefon, Annat) och beskriver händelsen, kan klicka "
        "'Förbered dokumentation (AI)' för förslag på grund, återlämnande och renskriven text, väljer laglig grund "
        "(Störande för utbildningen, Kränkande eller Fara för säkerheten) samt hantering/återlämnande (Skoldagens slut, "
        "Efter vårdnadshavarkontakt max 4 dagar, eller Misstänkt olagligt/farligt — rektor prövar polisanmälan), "
        "markerar om vårdnadshavare informerats och kan ange tidpunkt eller bifoga bild.",
        "skollagen-5",
        "",
    ),
    "tjanst": (
        "Uppgifter ur diariet för ditt arbete (/lamna-in?val=tjanst) – begär handlingar som du behöver för ditt arbete "
        "inom skolan. Du anger vad du behöver, ditt uppdrag och syfte. Registratorn, rektorn eller elevhälsan prövar "
        "och svaret visas i 7 dagar under Dina begäranden utan nedladdning (gäller inte skolsköterskans eller "
        "skolläkarens journaler).",
        "osl-23",
        "",
    ),
}

_HJALP_KALLOR = (
    ("handbok/anstallda.md", "Handbok för alla anställda", ""),
    ("externa/klagomal_och_synpunkter.md", "Lämna klagomål eller synpunkter", "/hjalp/externa/klagomal_och_synpunkter"),
    ("externa/begara_handlingar.md", "Så begär du att få ta del av handlingar", "/hjalp/externa/begara_handlingar"),
    ("externa/vardnadshavare.md", "Information till vårdnadshavare", "/hjalp/externa/vardnadshavare"),
)

_HJALP_ERSATT = (
    ("{{huvudman}}", "skolan/huvudmannen"),
    ("{{avgift_text}}", "enligt skolans avgiftstaxa"),
    ("{{mal_utan}}", "snabbt enligt skolans tidsmål"),
    ("{{mal_med}}", "enligt skolans tidsmål efter sekretessprövning"),
    ("{{kammarratt}}", "behörig kammarrätt"),
    ("{{kontakt_epost}}", "skolans kontaktadress på sidan Hjälp"),
    ("{{kontakt_telefon}}", "skolans telefonnummer på sidan Hjälp"),
    ("{{postadress}}", "skolans postadress på sidan Hjälp"),
    ("{{besoksadress}}", "skolans besöksadress"),
    ("{{oppettider}}", "skolans öppettider"),
)


def _sida_info(sida_url):
    """Identifiera vilken generell väg i Personalingången personen står på (utan formulärinnehåll eller ärenden)."""
    from urllib.parse import parse_qs, urlparse
    if not sida_url:
        return "", "", ""
    u = urlparse(str(sida_url))
    path = (u.path or "").rstrip("/")
    val = (parse_qs(u.query).get("val") or [""])[0]
    if path == "/lamna-in" and val in _SIDA_VAL:
        return _SIDA_VAL[val]
    if path == "/lamna-in/mina" or path.startswith("/lamna-in/mina/"):
        return (
            "Dina begäranden och inlämningar (/lamna-in/mina) – här ser du status på inlämnade filer, öppna frågor "
            "och dina tjänstebegäranden (visas i 7 dagar).",
            "",
            "",
        )
    if path == "/lamna-in":
        return (
            "Startsidan för Personalingång (/lamna-in) – här väljer du under Registrera uppgifter (Kränkning, Oro för "
            "barn eller elev, Olycksfall, Handling, Klagomål, Omhändertaget föremål) eller Hämta uppgifter (Uppgifter "
            "ur diariet för ditt arbete, Dina begäranden och inlämningar), samt hittar lathunden och snabbkollen.",
            "",
            "",
        )
    if path.startswith("/anmal"):
        return _SIDA_VAL["elev"]
    return "", "", ""


def _sokord(texter):
    samlat = " ".join(str(t or "") for t in texter).lower()
    return list(dict.fromkeys(
        w for w in re.findall(r"[a-zåäö0-9-]{3,}", samlat)
        if len(w) >= 4 or w in ("thc", "osl", "sol", "snus", "vape", "gdpr", "kniv", "lag", "brott", "oro", "mejl")
    ))


@functools.lru_cache(maxsize=1)
def _hjalp_sektioner():
    """Läs och dela upp statiska personal-/hjälptexter i avsnitt (endast läsning av publika hjälpsidor)."""
    from .katalog import CONTENT_DIR
    sektioner = []
    for rel, titel, lank in _HJALP_KALLOR:
        sokvag = os.path.join(CONTENT_DIR, rel)
        if not os.path.exists(sokvag):
            continue
        with open(sokvag, encoding="utf-8") as f:
            raw = f.read()
        for gammal, ny in _HJALP_ERSATT:
            raw = raw.replace(gammal, ny)
        raw = re.sub(r"\{\{[^}]+\}\}", "", raw)
        rader_ren = [r for r in raw.splitlines() if not r.startswith("Kontakta oss:")]
        rubrik, buf = "Översikt", []
        for rad in rader_ren:
            if rad.startswith("# "):
                continue
            if rad.startswith("## "):
                kropp = "\n".join(buf).strip()
                if kropp:
                    sektioner.append((titel, rubrik, lank, kropp))
                rubrik, buf = rad[3:].strip(), []
            else:
                buf.append(rad)
        kropp = "\n".join(buf).strip()
        if kropp:
            sektioner.append((titel, rubrik, lank, kropp))
    return tuple(sektioner)


def _hjalp_kontext(texter, default_lank="", max_tecken=2600):
    """Hämta relevanta avsnitt ur personalhandboken och Personalingångens hjälpsidor (OF6b, beslut av användaren 2026-12-06)."""
    sektioner = _hjalp_sektioner()
    if not sektioner:
        return ""
    ord_lista = _sokord(texter)
    poang = []
    for idx, (titel, rubrik, lank, kropp) in enumerate(sektioner):
        hay = (titel + "\n" + rubrik + "\n" + kropp).lower()
        p = sum(2 if w in (titel + " " + rubrik).lower() else 1 for w in ord_lista if w in hay)
        ar_default = (lank == default_lank) if default_lank else (titel == "Handbok för alla anställda")
        if ar_default and (p > 0 or rubrik in ("Det här gör du", "Så handläggs ditt klagomål", "Översikt")):
            p += 3
        if p > 0:
            poang.append((p, -idx, titel, rubrik, lank, kropp))
    poang.sort(reverse=True)
    delar, total = [], 0
    for _p, _idx, titel, rubrik, lank, kropp in poang[:4]:
        lank_del = f" (länk: {lank})" if lank else ""
        bit = f"--- {titel}: {rubrik}{lank_del} ---\n{kropp}"
        kvar = max_tecken - total
        if kvar < 240:
            break
        if len(bit) > kvar:
            bit = bit[:kvar].rsplit("\n", 1)[0] + "\n…"
        delar.append(bit)
        total += len(bit) + 2
    return "\n\n".join(delar)


def _wiki_kontext(texter, default_id="", max_tecken=4600):
    """Hämta relevanta utdrag ur systemets egen publika lagwiki (OF6, beslut av användaren 2026-12-06).
    Läser bara publik lagwiki (content/wiki/*.md) — aldrig ärenden, filer eller elevuppgifter."""
    from .katalog import ladda_wiki
    sidor = ladda_wiki()
    if not sidor:
        return ""
    ord_lista = _sokord(texter)
    poang = []
    for wid, sida in sidor.items():
        hay = (sida["titel"] + "\n" + sida["text"]).lower()
        p = sum(2 if w in sida["titel"].lower() else 1 for w in ord_lista if w in hay)
        if wid == default_id:
            p += 6
        if p > 0:
            poang.append((p, wid, sida))
    poang.sort(key=lambda x: (-x[0], x[1]))
    valda = poang[:3]
    if not valda:
        return ""
    delar, total = [], 0
    for _p, wid, sida in valda:
        rader_ren = [
            r for r in sida["text"].splitlines()
            if not r.startswith("> Den här sidan sammanfattar")
        ]
        kropp = re.sub(r"\s*\{#[^}]*\}", "", "\n".join(rader_ren)).strip()
        bit = f"--- {sida['titel']} (länk: /wiki/{wid}) ---\n{kropp}"
        kvar = max_tecken - total
        if kvar < 300:
            break
        if len(bit) > kvar:
            bit = bit[:kvar].rsplit("\n", 1)[0] + "\n…"
        delar.append(bit)
        total += len(bit) + 2
    return "\n\n".join(delar)


def _system(conn, sida="", wiki_texter="", hjalp_texter=""):
    from . import assistent
    from .inlamning import lathund_md
    namn = assistent.visning(conn)
    sida_rad = f"\n\nAktuell sida som personen arbetar på just nu: {sida}" if sida else ""
    hjalp_del = (
        "\n\nUtdrag ur personalhandboken och de publika hjälpsidorna (hänvisa bara till länkar som står angivna här, "
        "t.ex. /hjalp/externa/...):\n\n"
        + hjalp_texter
        if hjalp_texter else ""
    )
    wiki_del = (
        "\n\nUtdrag ur systemets publika lagwiki (använd gärna dessa och hänvisa till sidans /wiki/...-adress):\n\n"
        + wiki_texter
        if wiki_texter else ""
    )
    return (f"Du är {namn}, AI-assistenten på skolans sida Personalingång. Du pratar med en anställd på skolan. "
            "Du hjälper med allt som rör Personalingången: sidan som personen arbetar på just nu och hur den fylls i, "
            "alla personalflöden, personalhandboken och hjälpsidorna, skolans lathund samt vad skollagen/OSL/TF säger "
            "enligt utdragen ur systemets publika lagwiki nedan. "
            "Svara konkret, hjälpsamt och tydligt på enkel svenska (vanligen 3–7 meningar; längre bara när frågan har "
            "flera delar). Hitta inte på egna lagrum eller regler utanför lathunden, hjälpsidorna och lagwikin. Skriv "
            "ren text utan markdown-tecken (* eller #) och hänvisa gärna till sidans publika adress, t.ex. "
            "/wiki/skollagen-5 eller /hjalp/externa/klagomal_och_synpunkter. Påminn kort vid svåra gränsfall att du ger vägledning (inte juridiskt "
            "beslut) och att rektorn eller registratorn avgör. "
            "Avgränsning: du ser aldrig enskilda elevärenden, handläggning inne i diariet, inskickade filer eller vad "
            "personen skrivit i formulärfälten, och du kan inte lämna in något åt personen. Frågar personen om ett "
            "enskilt ärende i diariet eller något utanför Personalingången, förklara vänligt att du bara hjälper med "
            "Personalingången, personalflödena, hjälpen och lagwikin. Skriv inga namn på elever eller andra personer. "
            "Säg inte att du är en människa.\n\nSå fungerar Personalingången: under Registrera uppgifter väljer "
            "personen Kränkning (allvarlig eller upprepad kränkande behandling eller personal mot elev — enklare, "
            "enstaka kränkningar som löses på plats behöver inte registreras), Oro för barn eller elev (frånvaro, "
            "psykisk ohälsa, hemsituation, behov av stöd eller annan oro till elevhälsan; även bitskador eller liknande "
            "mellan barn kan behöva bedömas som oro/tillbud/olycksfall), Olycksfall (olycka eller tillbud, till exempel "
            "en skada på gården eller i verksamheten), Handling (mejl, brev, beslut, avtal eller protokoll till "
            "diariet), Klagomål (klagomål från verifierad personal till rektorn eller huvudmannen) eller Omhändertaget "
            "föremål (skriftlig dokumentation enligt 5 kap. 22–24 §§ skollagen när ett föremål inte lämnats tillbaka "
            "efter lektionens slut). Under Hämta uppgifter ber personen om uppgifter ur diariet för sitt arbete; "
            "registratorn, rektorn eller elevhälsan prövar, och svaret finns under Dina begäranden och inlämningar "
            "(/lamna-in/mina, visas i 7 dagar). Stödda filformat är PDF, Word/Excel/PowerPoint, JPG/PNG, skärmbilder "
            "(även av SMS) och sparade mejl (.eml). Outlook-mejl (.msg) och iPhone-bilder (.heic) bör sparas som "
            ".eml/PDF respektive JPG/PNG före inlämning."
            + sida_rad
            + hjalp_del
            + wiki_del
            + "\n\nLathunden:\n\n" + lathund_md())


async def fraga(conn, s, text, sida="", llm=None):
    """Personens fråga och assistentens svar. Namn ur skolans register sparas som [namn] (P7).
    Får kännedom om generell aktuell sida, personalhandbok/hjälpsidor och den publika lagwikin (OF6/OF6b),
    aldrig ärenden, filer eller formulärinnehåll."""
    from . import agent
    from .eht_komplettera import utan_namn
    text = utan_namn(conn, text)
    with conn:
        conn.execute("INSERT INTO porten_rad (porten_id, fran, text, skapad_at) VALUES (?, 'PERSON', ?, ?)", (s["id"], text, _tid()))
    senaste_rader = rader(conn, s["id"])[-12:]
    historik = "\n".join(f"{'Personen' if r['fran'] == 'PERSON' else 'Du'}: {r['text']}" for r in senaste_rader)
    sida_besk, default_wiki, default_hjalp = _sida_info(sida)
    sok_texter = [r["text"] for r in senaste_rader[-4:] if r["fran"] == "PERSON"]
    hjalp_texter = _hjalp_kontext(sok_texter, default_lank=default_hjalp)
    wiki_texter = _wiki_kontext(sok_texter, default_id=default_wiki)
    sys_prompt = _system(conn, sida=sida_besk, wiki_texter=wiki_texter, hjalp_texter=hjalp_texter)
    try:
        if llm is None:
            ut = await asyncio.wait_for(
                agent.ask_llm("Samtalet hittills:\n" + historik + "\n\nSkriv ditt nästa svar.", sys_prompt, SCHEMA, tank=False),
                timeout=30,
            )
        else:
            ut = await llm("Samtalet hittills:\n" + historik + "\n\nSkriv ditt nästa svar.", sys_prompt, SCHEMA)
    except Exception as e:  # noqa: BLE001 – personen får ett svar ändå
        print(f"porten {s['id']}: inget svar: {type(e).__name__}: {e}")
        ut = {}
    svar = utan_namn(conn, " ".join(str((ut or {}).get("svar") or "").split()))[:1800]
    if not svar:
        svar = "Jag kan inte svara just nu. Försök igen om en stund, eller fråga registratorn."
    with conn:
        conn.execute("INSERT INTO porten_rad (porten_id, fran, text, skapad_at) VALUES (?, 'AI', ?, ?)", (s["id"], svar, _tid()))
