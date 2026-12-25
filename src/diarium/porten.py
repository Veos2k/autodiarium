"""Porten till Lämna in och hjälpen på sidan (P1–P9, docs/plan/2026-11-19_porten.md).

Personen skriver sin e-postadress på jobbet och får en länk (30 minuter, en gång). Knappen på länkens sida sätter kakan
lamna_in, som gäller i 12 timmar i den webbläsaren. Elevernas adresser (fornamn.efternamn.elev@...) får aldrig en länk.
Bara hash av koderna sparas. Hjälpen (Fråga {namn} (AI)) svarar på frågor om lathunden och sidan; den ser inga filer,
utkast eller ärenden. Meddelandena tas bort med sessionen."""
import functools
import hashlib
import os
import re
import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

KAKA = "lamna_in"
LANK_MINUTER = 30
TIMMAR = 12                      # standard: en arbetsdag (beslut av användaren 2026-12-07)
KOM_IHAG_TIMMAR = 7 * 24         # valfri "Kom ihåg i 7 dagar" på egen jobbdator (PU7, beslut 2026-12-07)
PER_ADRESS, PER_DATOR = 3, 10    # länkar i timmen (P3)
HJALP_PER_TIMME, HJALP_MAX, MAX_TEXT = 20, 40, 2000   # P7
AMNE = "Din länk till Personalingång"
ELEV = "elev@"                   # elevernas adresser slutar alltid på .elev@ (användaren 2026-11-19)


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


_ELEV_ORD = frozenset({"elev", "elever", "student"})
_ELEV_TOKEN_RE = re.compile(r"^(?:elev|elever|student)\d*$|^\d+(?:elev|elever|student)$")


def _norm_epost_nyckel(epost: str) -> tuple[str, str]:
    """Normaliserar en e-postadress för elevmatchning: tar bort +tagg och punkter i lokaldelen (Google Workspace)."""
    lokal, _, dom = (epost or "").strip().lower().rpartition("@")
    bas = lokal.split("+", 1)[0].replace(".", "")
    return bas, dom


def _ar_elevadress(conn, a: str) -> bool:
    """Sant om adressen matchar ett elevmönster (inkl. +tagg, _, -, siffror, student, subdomän) eller en elev i skolregistret.
    Matchar hela avgränsade delar så t.ex. rafael.everton@ eller elevhalsa@ aldrig falskblockeras."""
    lokal, _, e_dom = a.rpartition("@")
    bas = lokal.split("+", 1)[0]
    lokal_delar = [t for t in re.split(r"[._-]+", bas) if t]
    dom_delar = [d for d in e_dom.split(".")[:-1] if d]
    if any(_ELEV_TOKEN_RE.match(t) for t in lokal_delar) or any(d in _ELEV_ORD for d in dom_delar):
        return True
    if conn is None:
        return False
    nyckel = _norm_epost_nyckel(a)
    if not nyckel[0] or not nyckel[1]:
        return False
    # Skolregistret: om adressen (även med +tagg eller punkt-trick) tillhör en elev — och inte en anställd — spärras den.
    personal_nycklar = {
        _norm_epost_nyckel(r[0])
        for r in conn.execute("SELECT epost FROM person WHERE typ = 'PERSONAL' AND epost IS NOT NULL AND epost != ''")
    }
    if nyckel in personal_nycklar:
        return False
    for (ep,) in conn.execute("SELECT epost FROM person WHERE typ = 'ELEV' AND epost IS NOT NULL AND epost != ''"):
        if _norm_epost_nyckel(ep) == nyckel:
            return True
    return False


def prova(conn, epost):
    """(adressen i små bokstäver, fel). Giltig adress, aldrig en elevs (P2), och på skolans domän om den är satt."""
    from .eht import anmal_doman_krav
    from .service import _epost_adress
    a = " ".join(str(epost or "").split()).lower()
    if not a or len(a) > 200 or _epost_adress(a) != a:
        return a, "Skriv din e-postadress på jobbet."
    _, _, e_dom = a.rpartition("@")
    if _ar_elevadress(conn, a):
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


class ForManga(Exception):
    """För många länkar i timmen (samma gräns som for_manga)."""


def skicka_lank_om_tillaten(conn, epost, dator, val="", mejla=True, kom_ihag=False):
    """Skapa en länk om timgränsen inte är nådd. Kontroll och insättning görs i en låst transaktion, så att
    samtidiga anrop inte kan ge fler länkar än taket (granskningen 2026-12-16, fynd 2)."""
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    try:
        if for_manga(conn, epost, dator):
            conn.rollback()
            raise ForManga("För många länkar i timmen.")
        return skicka_lank(conn, epost, dator, val=val, mejla=mejla, kom_ihag=kom_ihag)
    except ForManga:
        raise
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise


def skicka_lank(conn, epost, dator, val="", mejla=True, kom_ihag=False):
    """Sparar en länk och mejlar den. Returnerar (fel, koden)."""
    kod = secrets.token_urlsafe(24)
    nu = _nu()
    lang = 1 if kom_ihag else 0
    with conn:
        conn.execute(
            "INSERT INTO porten (epost, dator, lank_hash, lank_till, skapad_at, val, kom_ihag) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (epost, _hash(dator)[:16], _hash(kod), _tid(nu + timedelta(minutes=LANK_MINUTER)), _tid(nu), val, lang),
        )
    if not mejla:
        return None, kod
    from .eht import _lank
    tid_text = "7 dagar" if lang else f"{TIMMAR} timmar"
    text = (f"Hej!\n\nHär är din länk till Personalingång, skolans sida för personalen. Den gäller i {LANK_MINUTER} minuter och en gång:\n\n"
            f"{_lank('/lamna-in/oppna/' + kod)}\n\nKlicka på knappen Öppna Personalingång. Sedan är sidan öppen i den webbläsaren i "
            f"{tid_text}.\n\nHar du inte bett om länken? Då kan du radera mejlet.\n")
    fel = _mejla(epost, AMNE, text)
    if fel:
        with conn:
            conn.execute("DELETE FROM porten WHERE lank_hash = ?", (_hash(kod),))
    return fel, kod


def lank(conn, kod):
    """Raden för en länk som gäller, annars None."""
    return conn.execute("SELECT * FROM porten WHERE lank_hash = ? AND julianday(lank_till) > julianday(?)", (_hash(kod), _tid())).fetchone()


def oppna(conn, kod):
    """Knappen på länkens sida: länken förbrukas och en session börjar. Returnerar (sessionens kod, val) eller None."""
    rad = lank(conn, kod)
    if not rad:
        return None
    sess = secrets.token_urlsafe(32)
    timmar = KOM_IHAG_TIMMAR if rad["kom_ihag"] else TIMMAR
    with conn:
        n = conn.execute("UPDATE porten SET lank_hash = NULL, sess_hash = ?, sess_till = ? WHERE id = ? AND lank_hash = ?",
                         (_hash(sess), _tid(_nu() + timedelta(hours=timmar)), rad["id"], rad["lank_hash"])).rowcount
    return (sess, rad["val"] or "") if n else None


def hitta(conn, request):
    """Sessionen för webbläsaren (id, epost), eller None."""
    kod = request.cookies.get(KAKA)
    if not kod:
        return None
    return conn.execute("SELECT id, epost FROM porten WHERE sess_hash = ? AND julianday(sess_till) > julianday(?)", (_hash(kod), _tid())).fetchone()


def stoppa(conn, request):
    """None för en inloggad användare eller en person bakom porten; annars porten (403). Bara de får lämna in något
    (I1, docs/plan/2026-12-10_inlamning_bakom_porten.md, beslut av användaren 2026-12-10)."""
    from .auth import anvandare
    if anvandare(conn, request) or hitta(conn, request):
        return None
    return sida(conn, status=403)


def avsluta(conn, request):
    s = hitta(conn, request)
    if s:
        with conn:
            conn.execute("DELETE FROM porten_rad WHERE porten_id = ?", (s["id"],))
            conn.execute("DELETE FROM porten WHERE id = ?", (s["id"],))


def satt_kaka(resp, sess, timmar=TIMMAR):
    resp.set_cookie(KAKA, sess, max_age=timmar * 3600, httponly=True, samesite="lax",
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
    return {"namn": namn, "knapp": assistent.knapp(conn), "fel": fel, "max_text": MAX_TEXT}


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
        "skicka känsliga uppgifter via vanlig e-post. Du kan också skanna papper direkt med 'Skanna med kamera' i "
        "webbläsaren (bilden fångas bara i arbetsminnet och sparas aldrig i telefonens bildbibliotek). På sidan finns "
        "även lathunden (Grönt/Gult/Rött) och snabbkollen.",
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
        "namn), beskriver vilket föremål som omhändertogs och vad som hände, kan klicka "
        "'Kontrollera och föreslå formulering (AI)' för förslag på grund, återlämnande och saklig formulering, väljer "
        "laglig grund (Störande för utbildningen, Kränkande eller Fara för säkerheten) samt hantering/återlämnande "
        "(Skoldagens slut, Efter vårdnadshavarkontakt max 4 dagar, eller Misstänkt olagligt/farligt — rektor prövar "
        "polisanmälan), kan markera om vårdnadshavare informerats eller välja 'Lämna över hantering och återlämnande "
        "till rektor' och kan ange datum eller bifoga bild.",
        "skollagen-5",
        "",
    ),
    "anteckning": (
        "Tjänsteanteckning (/lamna-in?val=anteckning) – dokumentera ett viktigt telefonsamtal, möte eller besök direkt "
        "i skolans diarium utan att lämna filer lokalt eller i Google Drive. En bra tjänsteanteckning har alltid datum, "
        "klockslag, vem som skrivit anteckningen (sparas automatiskt), vilka som deltog, sakuppgifterna samt vad ni kom "
        "överens om (nästa steg). Du kan söka eller bläddra fram elevens namn och klass direkt vid anteckningsfältet, "
        "skriver först bara själva anteckningen och klickar 'Fortsätt — kontrollera och fyll i med AI'. AI föreslår en "
        "saklig formulering med bevarade personnamn, fyller i basuppgifter som framgår av texten samt neutral rubrik utan "
        "namn och markerar tydligt alla obligatoriska fält som saknas så att du kan komplettera dem innan du sparar. "
        "Har du egna pågående ärenden på Min sida kan du också koppla anteckningen direkt dit.",
        "osl-5",
        "",
    ),
    "tjanst": (
        "Uppgifter ur diariet för ditt arbete (/lamna-in?val=tjanst) – begär handlingar som du behöver för ditt arbete "
        "inom skolan. Du anger vad du behöver, ditt uppdrag och syfte. Registratorn, rektorn eller elevhälsan prövar "
        "och svaret visas i 7 dagar under Min sida – uppgifter och ärenden (/lamna-in/mina) utan nedladdning (gäller "
        "inte skolsköterskans eller skolläkarens journaler).",
        "osl-23",
        "",
    ),
    "lathund": (
        "Lathund (/lamna-in?val=lathund) – färgskalan Grönt (stannar i mejlen), Gult (osäker – fråga eller skicka in) "
        "och Rött (alltid in via Personalingången, aldrig vidarebefordra via mejl) samt utskriftsvänlig PDF "
        "(/lamna-in/lathund.pdf).",
        "tf-2-kap",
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
            "Min sida – uppgifter och ärenden (/lamna-in/mina) – din permanenta yta i Personalingången med "
            "Att göra (tilldelade uppgifter i ärenden och omhändertagna föremål med föremålsetikett och 1-klicks "
            "återlämnande), öppna frågor/uppföljningar, pågående ärenden där du kan visa dina egna inskickade "
            "handlingar som sidbilder medan ärendet pågår, snabbknapp för att begära ut handlingar i ett refererat "
            "ärende, inlämnade filer, tjänstebegäranden (visas i 7 dagar) och Historik.",
            "",
            "",
        )
    if path == "/lamna-in":
        return (
            "Startsidan för Personalingång (/lamna-in) – här väljer du under Registrera uppgifter (Kränkning, Oro för "
            "barn eller elev, Olycksfall, Handling, Tjänsteanteckning, Klagomål, Omhändertaget föremål) eller Hämta "
            "uppgifter (Uppgifter ur diariet för ditt arbete, Min sida – uppgifter och ärenden), samt hittar lathunden "
            "och snabbkollen.",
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
            "flera delar). Hitta inte på egna lagrum eller regler utanför lathunden, hjälpsidorna och lagwikin. Du får "
            "skriva enkel markdown (korta punktlistor, **fetstil**) och länka med [text](/adress) till sidor som står "
            "i utdragen eller som verktygen ger, t.ex. [skollagen 5 kap.](/wiki/skollagen-5) eller "
            "[Lämna klagomål](/hjalp/externa/klagomal_och_synpunkter). "
            "Verktyg: wiki_sok och hjalp_sok letar mer i lagwikin och hjälpen när utdragen inte räcker. visa_sida "
            "öppnar en sida åt personen när hen ber om det eller vill dit. fyll_i_falt föreslår en text i ett fält i "
            "formuläret på sidan: personen svarar Ja eller Nej, granskar texten och skickar själv formuläret. Använd "
            "det när personen ber om hjälp att fylla i, och skriv bara det personen har berättat. Påminn kort vid svåra gränsfall att du ger vägledning (inte juridiskt "
            "beslut) och att rektorn eller registratorn avgör. "
            "Avgränsning: du ser aldrig enskilda elevärenden, handläggning inne i diariet, inskickade filer eller vad "
            "personen redan har skrivit i formulärfälten, och du kan inte skicka eller lämna in något åt personen. Frågar personen om ett "
            "enskilt ärende i diariet eller något utanför Personalingången, förklara vänligt att du bara hjälper med "
            "Personalingången, personalflödena, hjälpen och lagwikin. Skriv inga namn på elever eller andra personer. "
            "Säg inte att du är en människa.\n\nSå fungerar Personalingången: under Registrera uppgifter väljer "
            "personen Kränkning (allvarlig eller upprepad kränkande behandling eller personal mot elev — enklare, "
            "enstaka händelser som löses på plats behöver inte anmälas, men kan sparas utan att någon får ett meddelande: "
            "välj Enstaka, så syns det om det händer igen), Oro för barn eller elev (frånvaro, "
            "psykisk ohälsa, hemsituation, behov av stöd eller annan oro till elevhälsan; även bitskador eller liknande "
            "mellan barn kan behöva bedömas som oro/tillbud/olycksfall), Olycksfall (olycka eller tillbud, till exempel "
            "en skada på gården eller i verksamheten), Handling (mejl, brev, beslut, avtal eller protokoll till "
            "diariet — även med 'Skanna med kamera' direkt i webbläsaren utan att bilden sparas i telefonens fotobibliotek), "
            "Tjänsteanteckning (/lamna-in?val=anteckning — dokumentera viktiga samtal eller möten med 2-stegs AI-hjälp, "
            "elevsök och 6 basuppgifter: datum, klockslag, författare, deltagare, sakuppgifter och nästa steg; kan kopplas "
            "till eget pågående ärende), "
            "Klagomål (klagomål från verifierad personal till rektorn eller huvudmannen) eller Omhändertaget "
            "föremål (skriftlig dokumentation enligt 5 kap. 22–24 §§ skollagen när ett föremål inte lämnats tillbaka "
            "efter lektionens slut). Under Hämta uppgifter ber personen om uppgifter ur diariet för sitt arbete; "
            "registratorn, rektorn eller elevhälsan prövar, och svaret finns under Min sida – uppgifter och ärenden "
            "(/lamna-in/mina, visas i 7 dagar), där även tilldelade uppgifter, omhändertagna föremål (1-klicks återlämnande), "
            "egna inlämnade handlingar och historik finns. Stödda filformat är PDF, Word/Excel/PowerPoint, JPG/PNG, skärmbilder "
            "(även av SMS) och sparade mejl (.eml), samt direkt kameraskanning på sidan. Outlook-mejl (.msg) och "
            "iPhone-bilder (.heic) bör sparas som .eml/PDF respektive JPG/PNG före inlämning."
            + sida_rad
            + hjalp_del
            + wiki_del
            + "\n\nLathunden:\n\n" + lathund_md())

