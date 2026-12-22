"""UI: Jinja2 templates + HTMX, Swedish text."""
import os
import re
import json
import hashlib
import functools
import contextvars
from collections import Counter

_request_var = contextvars.ContextVar('request', default=None)
_render_db_var = contextvars.ContextVar('render_db', default=None)


@functools.lru_cache(maxsize=512)
def _pdf_sidor(sha256):
    """Antal sidor i en PDF i filförrådet (innehållsadresserad av sha256, ändras aldrig; P4-11)."""
    import pymupdf
    from .store import get_store
    with pymupdf.open(stream=get_store().read(sha256)) as doc:
        return doc.page_count
from datetime import datetime, timedelta, timezone

from fastapi import Request, HTTPException, Response
from fastapi.staticfiles import StaticFiles
import jinja2
from .katalog import lagrum_lank, ladda_wiki, wiki_sok
from . import datumformat as df

TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

from zoneinfo import ZoneInfo

# Efter inloggningen: tillbaka till sidan personen ville se (användaren 2026-10-24: rektorn får en länk till ärendet i
# mejlet och måste logga in för att se det). Bara en sökväg på samma webbplats, utan frågetecken eller //.
_EFTER_RE = re.compile(r"^/(?!/)(?!inlogg|loggut)[A-Za-z0-9_\-/]{1,150}$")


def demolage():
    """Demon (DIARIUM_DEMO=1). Bara där visas en engångskod i sidan när ingen e-postserver finns. Annars kunde den som
    bara har lösenordet läsa koden som ska bevisa att den har adressen (säkerhetsgranskningen pass 03)."""
    return os.environ.get("DIARIUM_DEMO") == "1"


def _till_inloggningen_headers(request):
    vag = request.url.path
    headers = {"Location": "/inlogg"}
    if request.method == "GET" and vag != "/" and _EFTER_RE.match(vag):
        saker = os.environ.get("DIARIUM_HTTPS", "") == "1"
        headers["Set-Cookie"] = (f"efter_inlogg={vag}; Path=/; Max-Age=1800; HttpOnly; SameSite=Lax"
                                 + ("; Secure" if saker else ""))
    return headers


def till_inloggningen_svar(request):
    """303-omdirigering till /inlogg med efter_inlogg-kaka för webbläsarbesök på skyddade sidor."""
    return Response(status_code=303, headers=_till_inloggningen_headers(request))


# Map codes to Swedish labels
KODER = {
    "ALLMAN": "Allmän",
    "EJ_ALLMAN": "Ej allmän",
    "NY": "Ny",
    "OPPEN": "Öppen",
    "BESLUTAD": "Beslutad",
    "BEGARAN_GDPR": "Begäran enligt GDPR",
    "BEGARAN_TF": "Allmän handling",
    "TF": "Allmän handling",
    "GDPR": "GDPR",
    "INKOMMEN": "Inkommen",
    "UPPRATTAD": "Upprättad",
    "UTLAMNANDE": "Utlämnande",
    "DELVIS_AVSLAG": "Delvis avslag",
    "AVSLAG": "Avslag",
}

KANAL_VAL = ("MEJL", "BREV", "SKANNER", "UPLOAD", "TELEFON", "BESOK", "EGEN", "PERSONALPORTAL", "DIGITAL", "USB")

MANADER = ("januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september", "oktober",
           "november", "december")


def _typer_per_process(conn, processer):
    """Typerna av handlingar per process, med bevarandetiden, för valet i handlingen."""
    from . import ihp
    return [(p, [(t["namn"], f'{t["bevarande"]} år' if isinstance(t.get("bevarande"), int) else "bevaras")
                 for t in ihp.typer(conn, p["kod"])]) for p in processer]


FALT_NAMN = {"beskrivning": "Beskrivning", "avsandare": "Avsändare", "mottagare": "Mottagare", "upprattad_av": "Upprättad av",
             "process_kod": "Process", "handlingstyp": "Typ av handling", "allman_status": "Allmän handling", "riktning": "Riktning",
             "sekretess_lagrum": "Sekretess", "sekretess_falt": "Dolt i diariet", "datum": "Datum",
             "kanal": "Kom in via", "taggar": "Taggar"}
# AI-stödets skäl och säkerhet står inte med: revisorn ser inte AI-stödets arbete (docs/reference/roles.md).
LOGG_FALT = {**FALT_NAMN, "status": "Allmän handling", "process": "Process", "granskad_av": "Granskad",
             "sekretess_ai_at": "Sekretessprövning"}
LOGG_ATGARD = {"CREATE": "Registrerades", "READ": "Lästes", "BEDOMNING": "Revisorns bedömning", "DECIDE": "Beslut",
               "DELETE": "Togs bort", "EXPORT": "Exporterades"}
KODER.update({"RINGA_BETYDELSE": "Allmän, av ringa betydelse", "FORE_2027": "Från före 2027 (inte allmän)", "EXPEDIERAD": "Expedierad", "AVVISNING": "Avvisning av överklagande", "MEJL": "E-post",
              "TELEFON": "Telefon", "BESOK": "Besök", "BREV": "Brev", "SKANNER": "Skanner",
              "UPPLADDNING": "Uppladdning", "INTAKE": "Okänt sätt", "AUTO": "Via AI-stödet", "UPLOAD": "Uppladdning", "AVSLUTAD": "Avslutad", "ARENDE": "Ärende",
              "EGEN": "Skolan skrev den själv", "DIGITAL": "Lärplattform eller chatt", "USB": "USB-minne",
              "WEBB": "Öppet diarium (webben)", "PERSONALPORTAL": "Personalportal (webben)", "INLAMNING": "Lämna in (personalen)",
              "GOOGLE_DRIVE": "Google Drive", "GOOGLE_CHAT": "Google Chat", "INFOMENTOR": "InfoMentor",
              "NEXTCLOUD": "Nextcloud"})

jinja_env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(TEMPLATES_DIR),
    autoescape=True
)


FACETT_NAMN = {"dokumenttyp": "Dokumenttyp", "amne": "Ämne", "verksamhet": "Verksamhet", "process": "Process",
               "motpart": "Motpart", "kanal": "Kanal", "atgard": "Åtgärd", "sekretess": "Sekretess", "larm": "Larm"}


# Huvudmannens uppgifter under Inställningar: (nyckel i installning, platshållare i texterna, etikett).
UPPGIFTER = [
    ("huvudman_namn", "huvudman", "Namn på huvudman"),
    ("huvudman_orgnr", "orgnr", "Organisationsnummer"),
    ("huvudman_postadress", "postadress", "Postadress"),
    ("huvudman_besoksadress", "besoksadress", "Besöksadress"),
    ("huvudman_oppettider", "oppettider", "Öppettider (till exempel 9–16)"),
    ("huvudman_epost", "kontakt_epost", "E-post till registrator"),
    ("huvudman_telefon", "kontakt_telefon", "Telefon"),
    ("huvudman_dso", "dso_namn", "Dataskyddsombud, namn"),
    ("huvudman_dso_epost", "dso_epost", "Dataskyddsombud, e-post"),
    ("huvudman_kommuner", "kommuner", "Kommuner där verksamheten finns"),
    ("huvudman_enheter", "enheter", "Förskole- och skolenheter"),
    ("huvudman_utbyten", "ovriga_utbyten", "Andra regelbundna utbyten av uppgifter"),
]


VISAS_I_WEBBLASAREN = {"application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp"}


def mal_text(dagar):
    """Skolans tidsmål i klarspråk: 0 är samma arbetsdag."""
    return "samma arbetsdag" if dagar == 0 else f"{dagar} arbetsdag" + ("" if dagar == 1 else "ar")


def _avgift_exempel(s):
    """Vad några beställningar kostar med inställningarna, så att gränsen syns: [(sidor, text)]."""
    kr, fri, grund = s.get("avgift_kopia_kr_per_sida"), s.get("avgift_fri_sidor"), s.get("avgift_grund_kr")
    if not kr and not grund:
        return []
    fri, per = int(fri or 0), float(kr or 0)
    grund = float(grund) if grund else per
    ut = []
    for sidor in sorted({1, fri, fri + 1, 20, 50} - {0}):
        belopp = 0.0 if sidor <= fri else grund + per * (sidor - fri - 1)
        ut.append((sidor, "gratis" if not belopp else _kr(belopp) + " kr"))
    return ut


def _kr(x):
    return f"{float(x):.2f}".rstrip("0").rstrip(".").replace(".", ",")


def avgift_text(s):
    """Avgiften för kopior i klarspråk, från inställningarna (en dict med nyckel -> värde)."""
    kr, fri, grund = s.get("avgift_kopia_kr_per_sida"), s.get("avgift_fri_sidor"), s.get("avgift_grund_kr")
    if not kr and not grund:
        return None
    fri = int(fri or 0)
    kr = kr or "0"
    if not float(kr) and not float(grund or 0):
        return "Kopiorna är gratis"
    if not grund or float(grund) == float(kr):
        text = f"{_kr(kr)} kr per sida"
        return text + (f". Upp till {fri} {'sida' if fri == 1 else 'sidor'} är gratis" if fri else "")
    if fri:
        return (f"Upp till {fri} {'sida' if fri == 1 else 'sidor'} är gratis. {fri + 1} sidor kostar {_kr(grund)} kr"
                f", och varje sida därutöver {_kr(kr)} kr")
    return f"Första sidan kostar {_kr(grund)} kr, och varje sida därutöver {_kr(kr)} kr"


def _styrdok_att_gora(conn, sd_akt=None):
    """Styrdokument som krävs i år (tidigast 2027) och som saknas, väntar på underskrift eller ska ses över: antal per läge."""
    if sd_akt is None:
        from .styrdokument import aktuella
        sd_akt, _framtida = aktuella(conn)
    n = Counter(d["kod"] for d in sd_akt if d["kod"] != "GALLER" and not (d["kod"] == "SAKNAS" and d.get("vid_behov")))
    return dict(n) if n else None


def _kalender_snart(conn, roll):
    """Det i kalendariet som är dags för påminnelse, för kortet på Idag. Länkar bara till sidor rollen får öppna (L1)."""
    from . import kalendarium
    try:
        ut = kalendarium.for_roll(kalendarium.snart(conn), roll)
        idag = kalendarium._idag()
        for h in ut:  # hur många dagar kvar (negativt: försenat), för texten på Idag
            h["dagar"] = (h["datum"] - idag).days
        return ut
    except Exception:  # noqa: BLE001  kalendariet får inte stoppa Idag
        return None


def _dso_text(s):
    """Sammanställ dataskyddsombudets namn och e-post från inställningarna (styrdokument.installningar_dso). Tomt om
    skolan inte har något."""
    if s.get("inget_dso"):
        return ""
    dso_namn = (s.get("huvudman_dso") or s.get("huvudman_dso_namn") or "").strip()
    dso_epost = (s.get("huvudman_dso_epost") or "").strip()
    if dso_namn and "@" in dso_namn and not dso_epost:
        return dso_namn
    if dso_namn and dso_epost:
        return f"{dso_namn}, {dso_epost}"
    return dso_namn or dso_epost


def dso_kontakt(s):
    """Vem de registrerade kontaktar om dataskydd, så som svaren skriver det: dataskyddsombudet, eller skolan själv
    när styrelsens beslut att skolan inte behöver ett dataskyddsombud gäller (beslut av användaren 2026-12-09).
    s: styrdokument.installningar_dso."""
    if s.get("inget_dso"):
        epost = (s.get("huvudman_epost") or "").strip()
        return f"oss: {epost}" if epost else ""
    dso = _dso_text(s)
    return f"vårt dataskyddsombud: {dso}" if dso else ""


def fyll_uppgifter(html):
    """Byt {{platshållare}} i hjälpsidor mot huvudmannens uppgifter. Saknas en uppgift syns det tydligt."""
    import html as _h
    from .api import get_db as _get_db
    conn = _get_db()
    try:
        from .styrdokument import installningar_dso
        s = installningar_dso(conn)
        from .service import mal_dagar, kammarratt
        mal = mal_dagar(conn)
        domstol = kammarratt(conn)
    finally:
        conn.close()
    varden = {plats: s.get(nyckel) for nyckel, plats, _ in UPPGIFTER}
    varden["kammarratt"] = domstol
    try:  # samma uppgifter som styrdokumenten fylls med (organisationsnummer, dataskyddsombud …)
        from .styrdokument import varden as _sd_varden
        _c2 = _get_db()
        try:
            for k, v in _sd_varden(_c2).items():
                if k != "forteckning":
                    varden.setdefault(k, v) if varden.get(k) else varden.__setitem__(k, v)
        finally:
            _c2.close()
    except Exception:
        pass
    dso = dso_kontakt(s)
    if dso:
        varden["kontaktperson_dso"] = dso
    varden["avgift_text"] = avgift_text(s)
    varden["mal_utan"], varden["mal_med"] = mal_text(mal["utan"]), mal_text(mal["med"])
    etikett = {plats: e for _, plats, e in UPPGIFTER}
    etikett["avgift_text"] = "avgift för kopior"
    etikett["kontaktperson_dso"] = "dataskyddsombud, namn och e-post"

    def byt(m):
        namn = m.group(1)
        if varden.get(namn):
            return _h.escape(varden[namn])
        if namn in etikett:
            return f'<span class="lucka" title="Fylls i under Inställningar">uppgift saknas: {_h.escape(etikett[namn].lower())}</span>'
        return f'<span class="lucka" title="Fylls i när dokumentet används">[{_h.escape(namn.replace("_", " "))}]</span>'
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", byt, html)


def tagg_grupper(conn, extra=()):
    """Godkända aktiva taggar grupperade per facett, i en fast ordning. extra: ej godkända eller äldre dolda taggar som redan sitter på handlingen."""
    grupper = {}
    for t in conn.execute("SELECT id, namn, facett FROM tagg WHERE godkand = 1 AND aktiv = 1 ORDER BY namn"):
        grupper.setdefault(t["facett"], []).append({"id": t["id"], "namn": t["namn"]})
    ordning = list(FACETT_NAMN) + sorted(set(grupper) - set(FACETT_NAMN))
    ut = [(FACETT_NAMN.get(f, f.capitalize()), grupper[f]) for f in ordning if f in grupper]
    if extra:
        ut.insert(0, ("Förslag eller äldre dolda taggar", list(extra)))
    return ut


def fil_svar(fil, data, original=False):
    """Svaret som skickar en fil till webbläsaren. Bara säkra filtyper visas i webbläsaren. Allt annat (html, svg,
    okänt) laddas ner, så att en fil från en avsändare aldrig kan köra skript i diariet. Används av /filer/{id} och av
    huvudmannens väg till filerna i ett klagomål (eht.klagomal_fil)."""
    from urllib.parse import quote
    mime = fil["mime"] or "application/octet-stream"
    namn = quote(fil["ursprungsnamn"] or "fil")
    if mime.startswith("text/"):
        mime = "text/plain; charset=utf-8"
    visas = mime in VISAS_I_WEBBLASAREN or mime.startswith("text/plain")
    dispo = "inline" if visas and not original else "attachment"
    svar_mime = mime if visas else "application/octet-stream"
    huvud = {"Content-Disposition": f"{dispo}; filename*=UTF-8''{namn}"}
    if mime != "application/pdf":
        huvud["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'"
    return Response(data, media_type=svar_mime, headers=huvud)


def las_epost(data):
    """Avkoda ett e-postmeddelande för visning: rubriker, text (även quoted-printable) och bilagornas namn."""
    import email
    import email.policy
    import html as _html
    msg = email.message_from_bytes(data, policy=email.policy.default)
    text, html_text = None, None
    for part in msg.walk():
        if part.get_content_disposition() == "attachment" or part.is_multipart():
            continue
        try:
            if part.get_content_type() == "text/plain" and text is None:
                text = part.get_content()
            elif part.get_content_type() == "text/html" and html_text is None:
                html_text = part.get_content()
        except Exception:
            continue
    if text is None and html_text:
        t = re.sub(r"(?is)<(script|style).*?</\1>", "", html_text)
        t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>", "\n", t)
        text = _html.unescape(re.sub(r"<[^>]+>", "", t))
    datum = str(msg.get("Date", ""))
    try:
        import email.utils
        datum = datum_filter(email.utils.parsedate_to_datetime(datum).isoformat()) or datum
    except Exception:
        pass
    return {
        "fran": str(msg.get("From", "")), "till": str(msg.get("To", "")), "kopia": str(msg.get("Cc", "") or ""),
        "datum": datum, "amne": str(msg.get("Subject", "")),
        "text": (text or "").strip(),
        "bilagor": [p.get_filename() or "bilaga" for p in msg.walk() if p.get_content_disposition() == "attachment"],
    }


def datum_filter(iso_str):
    """Format ISO datetime to Swedish readable format."""
    if not iso_str:
        return ""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        dt_stockholm = dt.astimezone(ZoneInfo("Europe/Stockholm"))
        # Bestäm format från kontextvariabeln
        format = df.datumformat_var.get()
        return df.formatera(dt_stockholm.isoformat(), format)
    except Exception:
        return iso_str



def kort_adress(v):
    """"Namn <adress>" visas som bara namnet, med adressen när man håller musen över."""
    from markupsafe import Markup, escape
    if not v:
        return "–"
    # Egen tolkning: parseaddr klarar inte namn med kommatecken utan citattecken ("Kommunen, socialtjänsten <x@y>").
    m = re.fullmatch(r'\s*"?(.*?)"?\s*<([^<>\s]+@[^<>\s]+)>\s*', v)
    namn, adr = (m.group(1).strip(), m.group(2)) if m else ("", "")
    if namn and adr:
        return Markup('<span title="{}">{}</span>').format(adr, namn)
    return escape(v)


jinja_env.filters["kort_adress"] = kort_adress


# Ärendets typ (användaren 2026-10-09): ARENDE heter Allmän, och en begäran heter Begäran.
from .service import ARENDE_TYPER, BEGARAN_TYPER  # noqa: E402
KODER.update(ARENDE_TYPER)
KODER.update(BEGARAN_TYPER)
jinja_env.globals["arende_typer"] = ARENDE_TYPER
# Två sorters klagomål och vad de gäller (K7–K11, docs/plan/2026-11-16_styrelsens_sidor.md).
from .service import KLAGOMAL_TYPER, OMRADEN, huvudman_ord  # noqa: E402
from . import inlamning as _inlamning
from . import assistent as _assistent  # noqa: E402
jinja_env.globals["klagomal_typer"] = KLAGOMAL_TYPER
jinja_env.globals["klagomal_omraden"] = OMRADEN


def _amne(kod):
    from .huvudman_ansvar import amne
    return amne(kod)


jinja_env.globals["amne"] = _amne  # SU2: färgen för ett ämne på styrelsens sidor (regel F7)


BEGARAN_STATUS = {"NY": "Öppen – samlar handlingar och prövar", "BESLUTAD": "Beslutad – ska skickas",
                  "EXPEDIERAD": "Klar", "MAKULERAD": "Ingen begäran – felregistrerad"}
BEGARAN_STEG = {"NY": 2, "BESLUTAD": 4, "EXPEDIERAD": 5, "MAKULERAD": 5}



DEMO_KODER = ("admin-token", "beslutsfattare-token", "revisor-token", "sysadmin-token", "eht-token", "huvudman-token",
              "ledamot-token")


def demo_kod(conn, user):
    """I demoläget: personens inloggningskod, om det är en av demokoderna. Annars None."""
    if os.environ.get("DIARIUM_DEMO") != "1" or not user:
        return None
    rad = conn.execute("SELECT token_hash FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
    return next((k for k in DEMO_KODER if rad and rad[0] == hashlib.sha256(k.encode()).hexdigest()), None)


def sokta_system_text(b, extra=None, med_sokord=True):
    """Bygg en kort text på svenska som säger var diariet har sökt: alltid i diariets uppgifter och dokumentens text,
    med sökord om de finns, i de system som är intygade, och i kontrollnoteringar.
    med_sokord=False i allt som går till personen (svaret, beslutet): AI-stödets sökord kan innehålla en elevs namn och
    klass, och ett beslut säger aldrig vem det gäller (granskning av användaren 2026-11-12)."""
    delar = ["diariet (uppgifterna om handlingarna och texten i dem)"]

    # Sökord: från AI och användare, deduplicerat, AI först
    sokord = []
    for kol in ("ai_sokord", "sokord"):
        raw = b[kol] if kol in b.keys() else None
        if raw:
            try:
                # Sidan har ofta redan gjort om JSON-texten till en lista.
                lista = raw if isinstance(raw, list) else json.loads(raw)
                if isinstance(lista, list):
                    sokord.extend(str(w) for w in lista if w)
            except (json.JSONDecodeError, TypeError):
                pass
    # Deduplicera, behåll första stavningsvarianten
    sedda = set()
    unika_sokord = []
    for w in sokord:
        nyckel = w.lower()
        if nyckel in sedda:
            continue
        sedda.add(nyckel)
        unika_sokord.append(w)
    if unika_sokord and med_sokord:
        delar[0] = "diariet (uppgifterna om handlingarna och texten i dem, sökord: " + ", ".join(unika_sokord[:30]) + ")"

    # Sökplatser från sökintyg
    raw_platser = b["sokning_platser"] if "sokning_platser" in b.keys() else None
    if raw_platser:
        try:
            platser = raw_platser if isinstance(raw_platser, list) else json.loads(raw_platser)
            if isinstance(platser, list):
                for p in platser:
                    if not p or p == "Intygat vid beslutet":
                        continue
                    p_lower = p.lower()
                    if p_lower in ("e-post", "lärplattform", "papper"):
                        p = p_lower
                    elif p_lower in ("epost", "larplattform"):
                        p = {"epost": "e-post", "larplattform": "lärplattform"}.get(p_lower, p)
                    delar.append(p)
        except (json.JSONDecodeError, TypeError):
            pass

    # Kontrollnotering
    # Utan sökord också i noteringen och i extra: en äldre notering kan ha dem (användaren 2026-11-14).
    from .service import utan_sokord
    rensa = (lambda t: t) if med_sokord else utan_sokord
    kontroll = b["kontroll_notering"] if "kontroll_notering" in b.keys() else None
    if kontroll:
        for linje in str(kontroll).splitlines():
            linje = rensa(linje.strip())
            if linje:
                delar.append(linje)

    # Extra text
    if extra:
        for linje in str(extra).splitlines():
            linje = rensa(linje.strip())
            if linje:
                delar.append(linje)

    # Deduplicera hela listan
    sedda = set()
    unika = []
    for d in delar:
        nyckel = d.lower()
        if nyckel in sedda:
            continue
        sedda.add(nyckel)
        unika.append(d)

    if not unika:
        return ""
    if len(unika) == 1:
        return unika[0]
    return ", ".join(unika[:-1]) + " och " + unika[-1]


def svarsmall(conn, mall_id, arende_nr, b, extra=None):
    """En svarsmall ifylld med det diariet vet. Det som saknas står inom hakparentes, så att personen fyller i det."""
    from .katalog import ladda_mallar
    from .chatt import kontaktperson
    text = ladda_mallar().get(mall_id, {}).get("text", "")
    varden = {
        "{{diarienummer}}": arende_nr or "[diarienummer]",
        "{{arendenummer}}": arende_nr or "[diarienummer]",  # GDPR-mallarna kallar det så
        "{{sokande_eller_anonym}}": (b.get("sokande") or "").strip(),
        "{{sokta_system}}": sokta_system_text(b, med_sokord=False),
        "{{kontaktperson}}": kontaktperson(conn),
    }
    from .styrdokument import installningar_dso
    s = installningar_dso(conn)
    for nyckel, plats, etikett in UPPGIFTER:
        varden["{{" + plats + "}}"] = s.get(nyckel) or f"[{etikett.lower()}]"

    # kontaktperson_dso: sammanställ namn och e-post
    varden["{{kontaktperson_dso}}"] = dso_kontakt(s) or "vårt dataskyddsombud: [dataskyddsombud, namn och e-post]"
    varden["{{plats}}"] = varden["{{besoksadress}}"]
    varden["{{tider}}"] = varden["{{oppettider}}"]
    varden.update(extra or {})
    # Värden som själva har {{…}} (svar_registerutdrag: {{leverans}}) fylls i först, så att deras variabler också fylls.
    for k, v in sorted(varden.items(), key=lambda kv: "{{" not in kv[1]):
        text = text.replace(k, v)
    text = re.sub(r"^Hej ,", "Hej,", text.strip(), flags=re.M)
    text = re.sub(r"^# ", "", text, count=1)
    # P1-EXT-07: ange myndighetens/kommunens egen referens i svarshuvudet när den finns.
    extern_ref = (b.get("extern_ref") or "").strip() if isinstance(b, dict) else ""
    if extern_ref and f"Er referens: {extern_ref}" not in text:
        rubrik, sep, rest = text.partition("\n")
        if sep:
            text = f"{rubrik}\n\nEr referens: {extern_ref}\n{rest.lstrip()}"
        else:
            text = f"{rubrik}\n\nEr referens: {extern_ref}"
    return text


def begaran_nu(conn, user, b):
    """Var en begäran är nu: samma svar på begärans sida och i ärendet. Tunn klient till service.begaran_fas:
    regeln finns på ett enda ställe (granskningen N2, 2026-10-23). b behöver status, antal,
    sokning_intygad_at och ingar_av."""
    from .service import begaran_fas
    return begaran_fas(conn, user, b)

def begaran_rad(b, now):
    """Begäran för listor: svenska texter och hur nära tidsmålet den är."""
    b["kod"] = b["status"]
    b["status"] = BEGARAN_STATUS.get(b["kod"], KODER.get(b["kod"], b["kod"]))
    b["kanal_text"] = KODER.get(b.get("kanal"), b.get("kanal") or "")
    if b.get("typ"):
        b["typ"] = KODER.get(b["typ"], b["typ"])
    b["tidsmal_klass"], b["tidsmal_text"] = "", ""
    if b["kod"] in ("EXPEDIERAD", "MAKULERAD"):
        return b
    try:
        from .service import tid_kvar  # räknar i arbetsdagar: helger och helgdagar räknas inte
        text, niva, _ = tid_kvar(b["tidsmal_at"], now)
        b["tidsmal_klass"] = {"fel": "tidsmal-rod", "varning": "tidsmal-gul", "ok": "tidsmal-gron"}[niva]
        b["tidsmal_text"] = text
    except (TypeError, ValueError):
        pass
    return b


def epost_adress(v):
    """Första e-postadressen i en text, i gemener. Används för att hitta andra handlingar från samma person."""
    m = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", v or "")
    return m.group(0).lower() if m else ""

def las_kalla(conn, handling_id, user):
    """Källhandlingen till en begäran: uppgifter, e-posten avkodad (eller texten) och bilagor. Läsningen loggas."""
    from .intake import handling_text
    from .store import get_store
    from .db import logg
    h = conn.execute("SELECT id, avsandare, mottagare, beskrivning, inkom_at, upprattad_at, "
                     "sekretess_lagrum FROM handling WHERE id = ?", (handling_id,)).fetchone() if handling_id else None
    if not h:
        return None
    kalla = dict(h)
    filer = [dict(f) for f in conn.execute(
        "SELECT id, sha256, mime, ursprungsnamn, roll FROM fil WHERE handling_id = ? AND roll != 'OCR' ORDER BY id",
        (h["id"],))]
    huvud = next((f for f in filer if f["roll"] == "ORIGINAL"), filer[0] if filer else None)
    kalla["fil"] = huvud
    kalla["bilagor"] = [f for f in filer if f is not huvud]
    kalla["epost"] = None
    kalla["text"] = ""
    if huvud and (huvud["mime"] in ("application/eml", "message/rfc822")
                  or (huvud["ursprungsnamn"] or "").lower().endswith(".eml")):
        kalla["epost"] = las_epost(get_store().read(huvud["sha256"]))
    else:
        kalla["text"] = handling_text(conn, h["id"])[:6000]
    if huvud:
        with conn:
            logg(conn, "ANVANDARE", "READ", "fil", huvud["id"], kanal="WEBB", aktor_id=str(user["id"]))
    return kalla


def bara_namn(v):
    """"Namn <adress>" blir bara namnet, som ren text (för filer). Utan namn: värdet som det är."""
    m = re.fullmatch(r'\s*"?(.*?)"?\s*<([^<>\s]+@[^<>\s]+)>\s*', v or "")
    return m.group(1).strip() if m and m.group(1).strip() else (v or "")
jinja_env.globals["FACETT_NAMN"] = FACETT_NAMN
from .service import ONSKAD_FORMER as _ONSKAD_FORMER  # noqa: E402
jinja_env.globals["ONSKAD_FORMER"] = _ONSKAD_FORMER


def _now():
    return datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d")

jinja_env.globals["now"] = _now


_VER = {}


def statisk_ver(rel):
    """Kort hash av filen i static/. Står i adressen (?v=), så att en ny version får en ny adress och varken
    webbläsaren eller Cloudflare visar den gamla (användaren 2026-10-15). Räknas om när filen ändras."""
    import hashlib
    p = os.path.join(STATIC_DIR, rel)
    try:
        mt = os.stat(p).st_mtime_ns
    except OSError:
        return "0"
    if _VER.get(rel, (None,))[0] != mt:
        with open(p, "rb") as fh:
            _VER[rel] = (mt, hashlib.sha256(fh.read()).hexdigest()[:10])
    return _VER[rel][1]


jinja_env.globals["statisk"] = lambda rel: f"/static/{rel}?v={statisk_ver(rel)}"


def _varumarke_global():
    """Installationens namn och logotyp (varumarke.py), alltid säkert att anropa i alla mallar."""
    from . import varumarke
    info = varumarke.hamta()
    info["app_logga_url"] = f"/static/favicon.svg?v={statisk_ver('favicon.svg')}"
    info["logga_url"] = (f"/varumarke/logga?v={info['logga_sha'][:12]}"
                         if info["har_logga"] else info["app_logga_url"])
    return info


jinja_env.globals["varumarke"] = _varumarke_global


def _ovningslage_global():
    """Sant när installationen är i övningsläge, alltid säkert att anropa i basmallen."""
    try:
        from .api import get_db
        from .ovningslage import ovningslage_pa
        conn = get_db()
        try:
            return ovningslage_pa(conn)
        finally:
            conn.close()
    except Exception:
        return False


jinja_env.globals["ovningslage"] = _ovningslage_global
from .service import sekretess_direkt as _sekretess_direkt  # noqa: E402


def _larm_namn():
    """Larmets namn i klartext, från notismallens rubrik. Används i varningen före godkännandet (2026-11-09)."""
    from .agent import LARM
    from .service import notis_text
    return {k: notis_text(k) for k in LARM}
from .service import SAKERHET_TEXT as _SAKERHET_TEXT, SAKERHET_FORKLARING as _SAKERHET_FORKLARING  # noqa: E402
jinja_env.globals["sakerhet_text"] = _SAKERHET_TEXT


# Rollens namn i listor med användare (användaren 2026-10-23). api.ROLLNAMN har samma ord, men api importerar ui,
# så en import hit skulle bli cirkulär: därför en egen dict här. Håll dem lika.
ROLL_TEXT = {"SYSADMIN": "systemadmin", "ADMIN": "registrator", "BESLUTSFATTARE": "beslutsfattare",
             "REVISOR": "revisor", "EHT": "elevhälsoteamet", "HUVUDMAN": "huvudman"}


def roll_text(roll):
    """Svenskt rollnamn med liten bokstav, till listor där en användare väljs (t.ex. "beslutsfattare")."""
    return ROLL_TEXT.get(str(roll or ""), str(roll or ""))


jinja_env.globals["roll_text"] = roll_text
jinja_env.filters["roll_text"] = roll_text


def _utan_sokord_filter(text):
    from .service import utan_sokord
    return utan_sokord(text)


# Text som går vidare till personen (fältet Var har du letat? fyller i svaret): inga sökord (användaren 2026-11-14).
jinja_env.filters["utan_sokord"] = _utan_sokord_filter


def _visa_som_lista(user):
    """Användarna som systemadministratören kan se Autodiarium som (huvudmenyn, användaren 2026-10-23)."""
    if not user or not (user.get("sysadmin") or user.get("visa_som_av")):
        return []
    from .api import get_db as _gdb
    jag = (user.get("visa_som_av") or {}).get("id", user["id"])
    c = _gdb()
    try:
        return [{"id": r["id"], "namn": r["namn"], "roll": roll_text(r["roll"])} for r in c.execute(
            "SELECT id, namn, roll FROM anvandare WHERE aktiv = 1 AND id != ? ORDER BY namn", (jag,))]
    finally:
        c.close()


jinja_env.globals["visa_som_lista"] = _visa_som_lista


def _tur_auto(user):
    """Ska rundturen starta av sig själv på sidan (första inloggningen, tur.py)? Endast startsidor, inte djuplänkar."""
    if not user:
        return False
    scope = _request_var.get()
    vag = (scope.get("path", "/") if scope else "/")
    if vag not in ("/", "/eht", "/huvudman"):
        return False
    try:
        from . import tur
        from .api import get_db
        conn = get_db()
        try:
            return tur.ska_starta(conn, user)
        finally:
            conn.close()
    except Exception:
        return False


jinja_env.globals["tur_auto"] = _tur_auto


def _skydd_har(user, arende_id=None, handling_id=None, begaran_id=None):
    """Finns en person med skyddade personuppgifter här, och får användaren veta det? (användaren 2026-10-23).
    Revisorn och chatten får aldrig veta. Säger aldrig vem."""
    from .service import SKYDD_ROLLER, skydd_i_arende, skydd_for_handling, skydd_i_begaran
    if not user or user.get("roll") not in SKYDD_ROLLER:
        return False
    from .api import get_db as _gdb
    c = _gdb()
    try:
        return ((arende_id and skydd_i_arende(c, arende_id)) or (handling_id and skydd_for_handling(c, handling_id))
                or (begaran_id and skydd_i_begaran(c, begaran_id))) or False
    finally:
        c.close()


jinja_env.globals["skydd_har"] = _skydd_har
from .service import SKYDD_TEXTER as _SKYDD_TEXTER, SKYDD_TANK_PA as _SKYDD_TANK_PA  # noqa: E402
jinja_env.globals["skydd_texter"] = _SKYDD_TEXTER
jinja_env.globals["skydd_tank_pa"] = _SKYDD_TANK_PA
jinja_env.globals["sakerhet_forklaring"] = _SAKERHET_FORKLARING


def _utan_temabild():
    """Ska sidan visas utan temats bild (installning tema_bild_startsidor = pa, D10/GD4)? Bara arbetssidorna;
    startsidorna /, /eht, /huvudman, /lamna-in och de öppna sidorna /inlogg*/oppet* behåller bilden.
    Fel här får aldrig stoppa sidan."""
    scope = _request_var.get()
    if scope is None:
        return False
    vag = scope.get("path", "/")
    if (vag in ("/", "/eht", "/huvudman", "/lamna-in")
            or vag.startswith("/inlogg") or vag.startswith("/oppet")):
        return False
    try:
        from .api import get_db
        conn = get_db()
        try:
            row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'tema_bild_startsidor'").fetchone()
            return bool(row and row["varde"] == "pa")
        finally:
            conn.close()
    except Exception:
        return False


def render_template(name, context):
    """Render a Jinja2 template."""
    from .guide import KLART
    from urllib.parse import parse_qs

    ctx = dict(context)
    if "klart_text" not in ctx:
        scope = _request_var.get()
        if scope is not None:
            query = scope.get("query_string", b"").decode()
            params = parse_qs(query)
            kod = params.get("klart", [""])[0]
            ctx["klart_text"] = KLART.get(kod)
    if "utan_temabild" not in ctx:
        ctx["utan_temabild"] = _utan_temabild()
    ctx.setdefault("tillbaka", _tillbaka)
    if "tema_mork" not in ctx:
        ctx["tema_mork"] = _tema_mork(ctx.get("user"), ctx.get("tema_forhand") or "")
    if "minns" not in ctx:
        ctx["minns"] = _minns(ctx.get("user"))
    if "instruktion" not in ctx:
        ctx["instruktion"] = _instruktion(ctx.get("user"))
    if not ctx.get("user") and "portal_pa" not in ctx:
        # Utan inloggning: menyn har Öppet diarium när portalen är påslagen (användaren 2026-10-10).
        try:
            from . import bladdra
            from .api import get_db
            conn = get_db()
            try:
                ctx["portal_pa"] = bladdra.portal_pa(conn)
            finally:
                conn.close()
        except Exception:
            ctx["portal_pa"] = False
    template = jinja_env.get_template(name)
    # Dela en lat DB-anslutning + cache för {{ h | diarienr }} under mallrenderingen (P4-4 / F7).
    holder = [None, {}]
    tok = _render_db_var.set(holder)
    try:
        return template.render(**ctx)
    finally:
        _render_db_var.reset(tok)
        if holder[0] is not None:
            holder[0].close()


def _valt_tema(user, forhand=""):
    """Temat som sidan visas med: forhand (?tema= för förhandsvisning), annars personens tema, annars skolans, annars
    standard. Används av /tema.css och av färgschemat i sidhuvudet."""
    from .katalog import CONTENT_DIR
    from .api import get_db
    with open(os.path.join(CONTENT_DIR, "teman.json"), encoding="utf-8") as fh:
        teman = json.load(fh)
    teman_dict = {t["id"]: t for t in teman["teman"]}
    if forhand in teman_dict:
        return teman_dict[forhand]
    conn = get_db()
    try:
        if user and user.get("id"):
            row = conn.execute("SELECT tema FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
            if row and row["tema"] in teman_dict:
                return teman_dict[row["tema"]]
        row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'tema'").fetchone()
        return teman_dict[row["varde"]] if row and row["varde"] in teman_dict else teman_dict[teman["standard"]]
    finally:
        conn.close()


def _tema_mork(user, forhand=""):
    """<meta name="color-scheme">: webbläsaren vet om temat är mörkt innan /tema.css har kommit, så att en mörk sida
    inte blinkar vit (dark-mode, 2026-11-14). Fel här får aldrig stoppa sidan."""
    try:
        return bool(_valt_tema(user, forhand).get("mork"))
    except Exception:
        return False


def _minns(user):
    """{{ "open" if minns("eht-vantar") }}: är delen öppen för personen (ui_minne, användaren 2026-11-02: "systemet ska
    komma ihåg om man har det utfällt eller ihopfällt nästa gång man loggar in")? minns(nyckel, standard) ger standard
    när personen inte har valt. Fel här får aldrig stoppa sidan."""
    sparat = {}
    if user and user.get("id"):
        try:
            from .api import get_db
            conn = get_db()
            try:
                sparat = {r[0]: bool(r[1]) for r in conn.execute(
                    "SELECT nyckel, oppen FROM ui_minne WHERE anvandare_id = ?", (user["id"],))}
            finally:
                conn.close()
        except Exception:
            sparat = {}
    return lambda nyckel, standard=False: sparat.get(nyckel, standard)


def _instruktion(user):
    """Instruktionen överst på sidan (guide.instruktion) för inloggade. Fel här får aldrig stoppa sidan."""
    scope = _request_var.get()
    if not user or scope is None or scope.get("method", "GET") != "GET":
        return None
    from .guide import instruktion
    sida = scope.get("path", "/") + ("?" + scope["query_string"].decode() if scope.get("query_string") else "")
    try:
        from .api import get_db
        conn = get_db()
        try:
            return instruktion(conn, user, sida)
        finally:
            conn.close()
    except Exception:
        return None


_TILLBAKA = [(r"/", "Till Idag"), (r"/begaran/\d+", "Till begäran"),
             (r"/beslut/\d+", "Till beslutet"), (r"/sok", "Till sökningen"), (r"/arenden/\d+", "Till ärendet"),
             (r"/handlingar/\d+", "Till handlingen"), (r"/skapa", "Till Skapa"), (r"/wiki(/.*)?", "Till Lagwiki"),
             (r"/hjalp(/.*)?", "Till hjälpen"), (r"/sa-arbetar-vi", "Till Så arbetar vi")]


def _tillbaka(standard_url, standard_text):
    """Länken "←" går tillbaka till sidan personen kom ifrån (Referer från samma webbplats, annan sida).
    Annars till standard_url. Returnerar (url, text)."""
    from urllib.parse import urlsplit
    scope = _request_var.get()
    if scope is None:
        return standard_url, standard_text
    h = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
    ref = urlsplit(h.get("referer", ""))
    if not ref.path or ref.netloc != h.get("host", "") or ref.path == scope.get("path"):
        return standard_url, standard_text
    for monster, text in _TILLBAKA:
        if re.fullmatch(monster, ref.path):
            fraga = "&".join(p for p in ref.query.split("&") if p and not p.startswith("klart="))
            return ref.path + ("?" + fraga if fraga else ""), text
    return standard_url, standard_text



import re
import markdown
import markdown.extensions
import markdown.treeprocessors


class _BaraInternaLankar(markdown.treeprocessors.Treeprocessor):
    """Behåll bara interna länkar (/...). Andra länkar och bilder blir vanlig text."""

    def run(self, root):
        for el in root.iter():
            if el.tag == "img" or (el.tag == "a" and not _intern_lank(el.get("href", ""))):
                el.tag = "span"
                el.attrib.clear()


def heltal(text, standard, minst, hogst):
    """Ett heltal från en adress. Fel eller tomt ger standard, och talet hålls inom minst–hogst (aldrig 500)."""
    try:
        return max(minst, min(hogst, int(str(text))))
    except (TypeError, ValueError):
        return standard


def datum_param(text, standard):
    """Ett datum (ÅÅÅÅ-MM-DD) från en adress. Ett felaktigt datum ger standard i stället för 500."""
    from datetime import date
    try:
        return date.fromisoformat(str(text)).isoformat()
    except (TypeError, ValueError):
        return standard


def _intern_lank(href):
    # Webbläsaren tar bort tabbar och radbrytningar i adresser: "/\t/x.se" blir "//x.se". Sådana tecken stoppas.
    if any(ord(c) <= 0x20 or c == "\x7f" for c in href):
        return False
    return href.startswith("/") and not href.startswith(("//", "/\\"))


class _BaraInternaExt(markdown.extensions.Extension):
    def extendMarkdown(self, md):
        md.treeprocessors.register(_BaraInternaLankar(md), "bara_interna_lankar", 0)


_FARLIGA_SCHEMAN = ("javascript:", "vbscript:", "data:")


class _SakraAttribut(markdown.treeprocessors.Treeprocessor):
    """Inga händelseattribut (onclick …), inga style-attribut och inga länkar med javascript:, vbscript: eller data:.
    attr_list kan annars sätta vilka attribut som helst."""

    def run(self, root):
        for el in root.iter():
            for namn in list(el.attrib):
                varde = el.attrib[namn]
                ren = "".join(c for c in varde if ord(c) > 0x20).lower()
                if (namn.lower().startswith("on") or namn.lower() in ("style", "srcdoc", "formaction")
                        or (namn.lower() in ("href", "src", "action", "xlink:href") and ren.startswith(_FARLIGA_SCHEMAN))):
                    del el.attrib[namn]


class _SakraAttributExt(markdown.extensions.Extension):
    def extendMarkdown(self, md):
        md.treeprocessors.register(_SakraAttribut(md), "sakra_attribut", -1)


_LISTRAD = re.compile(r"(?:[-*+]|\d+\.) ")


_TABELL_DELARE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")


def _lucka_fore_listor(text):
    """En lista eller tabell direkt efter en textrad blir annars löptext i Python-Markdown.
    Lägg in en tom rad före listor och tabeller (beslut av användaren 2026-12-03)."""
    rader = text.split("\n")
    ut, i_kod = [], False
    for idx, rad in enumerate(rader):
        if rad.lstrip().startswith("```"):
            i_kod = not i_kod
        if not i_kod and ut and ut[-1].strip():
            ar_lista = _LISTRAD.match(rad) and not _LISTRAD.match(ut[-1]) and not ut[-1].startswith(("#", " ", "\t", "|", ">"))
            ar_tabell = ("|" in rad and idx + 1 < len(rader) and _TABELL_DELARE.match(rader[idx + 1])
                         and "|" not in ut[-1])
            if ar_lista or ar_tabell:
                ut.append("")
        ut.append(rad)
    return "\n".join(ut)


@functools.lru_cache(maxsize=512)
def render_markdown(text, attr_list=False, bara_interna_lankar=False):
    """Markdown till HTML. Rå HTML stoppas. bara_interna_lankar: för text från AI:n."""
    # Stoppa rå HTML men behåll ">" så att citatblock fungerar.
    escaped = _lucka_fore_listor(text.replace("&", "&amp;").replace("<", "&lt;"))
    ext = ["tables", "fenced_code", _SakraAttributExt()]
    if attr_list:
        ext.append("attr_list")
    if bara_interna_lankar:
        # AI:n skriver ofta en sak per rad utan tom rad emellan. Behåll radbrytningarna.
        ext += [_BaraInternaExt(), "nl2br"]
    return markdown.markdown(escaped, extensions=ext)
jinja_env.filters["datum"] = datum_filter
# Bara datumet, utan klockslag: tidsmålet är slutet av en arbetsdag.
def _tid_kvar_filter(v):
    """{{ b.tidsmal_at | tid_kvar }}: {"text": "3 arbetsdagar kvar", "niva": "ok"} eller None."""
    from .service import tid_kvar, stockholm_now
    try:
        text, niva, _ = tid_kvar(v, stockholm_now())
    except (TypeError, ValueError):
        return None
    # "Senast i dag" har en egen färg (orange), skild från andra varningar (användaren 2026-11-02: samma bruna färg
    # betydde både "Senast i dag" och "utan ansvarig").
    return {"text": text, "niva": "idag" if niva == "varning" else niva}


jinja_env.filters["tid_kvar"] = _tid_kvar_filter


def _dnr(lopnr, arende_nr):
    from .service import diarienummer
    return diarienummer(lopnr, arende_nr)


def _diarienr_filter(h):
    """{{ h | diarienr }}: handlingens diarienummer, till exempel 2026-0004-00017.
    h är en handling (dict) eller ett id. Saknar raden lopnr eller ärendenumret hämtas de."""
    from .service import diarienummer
    if h is None:
        return ""
    if not isinstance(h, (int, str)):
        try:
            keys = h.keys()
        except AttributeError:
            return ""
        utan_arende = "arende_id" in keys and not h["arende_id"]
        if "lopnr" in keys and h["lopnr"] and ("arende_nr" in keys or utan_arende):
            return diarienummer(h["lopnr"], None if utan_arende else h["arende_nr"])
        h = h["id"] if "id" in keys else None
        if h is None:
            return ""
    from .api import get_db
    try:
        hid = int(h)
    except (ValueError, TypeError):
        return ""
    holder = _render_db_var.get()
    if holder is not None:
        if hid in holder[1]:
            return holder[1][hid]
        if holder[0] is None:
            holder[0] = get_db()
        r = holder[0].execute("SELECT h.lopnr, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                              "WHERE h.id = ?", (hid,)).fetchone()
        svar = diarienummer(r[0], r[1]) if r else ""
        holder[1][hid] = svar
        return svar
    conn = get_db()
    try:
        r = conn.execute("SELECT h.lopnr, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                         "WHERE h.id = ?", (hid,)).fetchone()
    finally:
        conn.close()
    return diarienummer(r[0], r[1]) if r else ""


jinja_env.filters["diarienr"] = _diarienr_filter


def svc_mal_dagar(conn):
    from .service import mal_dagar
    return mal_dagar(conn)
jinja_env.filters["dag"] = lambda v: (datum_filter(v) or "").split(" ")[0]
jinja_env.filters["markdown"] = render_markdown
jinja_env.globals["ai_knapp"] = lambda: _assistent.knapp()  # "AI" eller "Alba (AI)" (E6)
jinja_env.globals["ai_assistent_namn"] = lambda: _assistent.visning()  # "AI-assistenten" eller "Alba (AI)"
from .ai_narvaro import jobb_json as _ai_jobb_json
jinja_env.globals["ai_jobb_json"] = _ai_jobb_json
def lagrum_lank_filter(s):
    """Jinja filter: lagrum -> wiki länk eller tom sträng."""
    lank = lagrum_lank(s)
    return lank if lank else ""

jinja_env.filters["lagrum_lank"] = lagrum_lank_filter

from .katalog import LAGRUM as _LAGRUM

def lagrum_info_filter(code):
    """Jinja filter: return info dict for a lagrum code, or None."""
    if not code or code not in _LAGRUM:
        return None
    info = _LAGRUM[code]
    return {
        "kod": code,
        "skyddar": info["skyddar"],
        "galler_inte": info["galler_inte"],
        "lank": lagrum_lank(code),
        "skaderekvisit": "rakt" if info["skaderekvit"] == "rakt" else "omvänt",
        "provning_kort": ("Rakt skaderekvisit: offentlig, om det inte kan antas att någon lider skada"
                          if info["skaderekvit"] == "rakt"
                          else "Omvänt skaderekvisit: hemlig, om det inte står klart att ingen lider men"),
        "provning": ("Rakt skaderekvisit: uppgiften är offentlig, om det inte kan antas att någon lider skada om den lämnas ut."
                     if info["skaderekvit"] == "rakt"
                     else "Omvänt skaderekvisit: uppgiften är hemlig, om det inte står klart att den kan lämnas ut utan att någon lider men.")
    }

jinja_env.filters["lagrum_info"] = lagrum_info_filter


def fran_json_filter(s):
    """Jinja filter: JSON-lista i databasen -> lista. Tom lista om värdet saknas."""
    if not s:
        return []
    try:
        v = json.loads(s)
    except (TypeError, ValueError):
        return [s]
    return v if isinstance(v, list) else [v]

jinja_env.filters["fran_json"] = fran_json_filter


def _aktiv_fran_referer(request):
    """Menyvalet som är markerat på ett ärende eller en handling: Sök, Bläddra eller Skapa om personen kom därifrån, annars
    Idag, samma som länken Tillbaka (förut Sök utan Referer: G30 i genomgången 2026-12-05). Samma webbplats krävs."""
    from urllib.parse import urlparse
    ref = urlparse(request.headers.get("referer", ""))
    if ref.netloc == request.url.netloc:
        for borjan, aktiv in (("/sok", "sok"), ("/bladdra", "bladdra"), ("/skapa", "skapa")):
            if ref.path.startswith(borjan):
                return aktiv
    return "idag"

_BEGAR_SENASTE = {}  # ip -> tidpunkter i minnet (högst 5 begäranden per timme via /oppet/begar)


def register_ui_routes(app):

    """Register UI routes on the FastAPI app."""
    # Static files
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon():
        """Webbläsare hämtar ikonen här även utan länk i sidan (till exempel för PDF och nedladdningar)."""
        from fastapi.responses import FileResponse
        return FileResponse(os.path.join(STATIC_DIR, "favicon.ico"), media_type="image/x-icon",
                            headers={"Cache-Control": "public, max-age=604800"})

    def get_db():
        from .api import get_db as api_get_db
        return api_get_db()

    def get_user(request):
        """Användaren från sessionscookie eller Bearer-header, annars None. Sätter datumformat-kontext."""
        from .auth import anvandare
        conn = get_db()
        try:
            user = anvandare(conn, request)
            if user:
                row = conn.execute("SELECT datumformat FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
                user["datumformat"] = (row["datumformat"] if row and row["datumformat"] else df.STANDARD)
                # Personens eget val. Automatiskt = det format webbläsaren föreslår.
                df.datumformat_var.set(df.webblasar_var.get() if user["datumformat"] == "AUTO" else user["datumformat"])
            return user
        finally:
            conn.close()

    # Vägar som får användas medan resan med e-post och bekräftelse pågår (användarens regelverk 2026-10-12).
    RESANS_VAGAR = {"/epost-verifiera", "/epost-verifiera/skicka", "/epost-verifiera/kod"}

    def _efter_inlogg(request, standard="/"):
        vag = request.cookies.get("efter_inlogg", "")
        return vag if _EFTER_RE.match(vag) else standard

    def _till_inloggningen(request):
        return HTTPException(303, None, headers=_till_inloggningen_headers(request))

    def require_user(request):
        user = get_user(request)
        if not user:
            raise _till_inloggningen(request)
        # Ett konto med lösenord är inte använbart förrän båda e-postadresserna är bekräftade (spec 2 och 8).
        if request.scope["path"] not in RESANS_VAGAR:
            conn = get_db()
            try:
                rad = conn.execute("SELECT losen_hash, aktiverad_at FROM anvandare WHERE id = ?",
                                   (user["id"],)).fetchone()
            finally:
                conn.close()
            if rad and rad["losen_hash"] and not rad["aktiverad_at"]:
                raise HTTPException(303, None, headers={"Location": "/epost-verifiera"})
        return user

    def _revisor_tillsyn(conn):
        """Skrivskyddad översikt för revisorns startsida (P3-EXT-04): enbart antal och status, aldrig personuppgifter."""
        from . import styrdokument as _sd
        from .service import stockholm_now as _sthlm_nu
        nu = _sthlm_nu()
        nu_iso = nu.isoformat()
        idag_iso = nu.date().isoformat()
        grans_90 = (nu - timedelta(days=90)).isoformat()
        grans_ogranskad = (nu - timedelta(days=3)).isoformat()
        ar_prefix = f"{nu.year}-"

        logg_antal = conn.execute("SELECT COUNT(*) FROM audit_logg").fetchone()[0]
        sen_ver = conn.execute(
            "SELECT ts, efter FROM audit_logg WHERE tabell = 'audit_logg' AND atgard = 'READ' "
            "AND efter LIKE '%verifierad%' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        ver_ok = None
        if sen_ver and sen_ver["efter"]:
            try:
                ver_ok = bool(json.loads(sen_ver["efter"]).get("verifierad"))
            except (TypeError, ValueError):
                ver_ok = None
        ai_anrop = conn.execute("SELECT COUNT(*) FROM audit_logg WHERE aktor_typ = 'AI'").fetchone()[0]
        ai_beslut = conn.execute(
            "SELECT COUNT(*) FROM audit_logg WHERE aktor_typ = 'AI' AND atgard = 'DECIDE'"
        ).fetchone()[0]

        forsenade_tf = conn.execute(
            "SELECT COUNT(*) FROM begaran b JOIN arende a ON a.id = b.arende_id "
            "WHERE b.status IN ('NY', 'BESLUTAD') AND a.typ = 'BEGARAN_TF' AND b.tidsmal_at < ?",
            (nu_iso,),
        ).fetchone()[0]
        forsenade_gdpr = conn.execute(
            "SELECT COUNT(*) FROM begaran b JOIN arende a ON a.id = b.arende_id "
            "WHERE b.status IN ('NY', 'BESLUTAD') AND a.typ = 'BEGARAN_GDPR' AND b.tidsmal_at < ?",
            (nu_iso,),
        ).fetchone()[0]
        # Samma rader som incidenttabellen på styrelsens sidor (huvudman_ansvar.incidenter), så att talen stämmer med den.
        from .huvudman_ansvar import incident_rakning, incidenter as _incidenter
        inc = incident_rakning(_incidenter(conn, antal=None))

        ogranskade_sena = conn.execute(
            "SELECT COUNT(*) FROM handling WHERE granskad_av IS NULL AND allman_status != 'EJ_ALLMAN' "
            "AND gallrad_at IS NULL AND makulerad_at IS NULL AND COALESCE(inkom_at, upprattad_at) < ?",
            (grans_ogranskad,),
        ).fetchone()[0]

        gallring_redo = conn.execute(
            "SELECT COUNT(*) FROM handling WHERE bevaras_till IS NOT NULL AND bevaras_till <= ? "
            "AND gallrad_at IS NULL AND makulerad_at IS NULL AND begransad_at IS NULL",
            (idag_iso,),
        ).fetchone()[0]
        gallring_klara = conn.execute(
            "SELECT COUNT(*) FROM handling WHERE gallrad_at IS NOT NULL AND makulerad_at IS NULL"
        ).fetchone()[0]

        sd_rakn = _sd.rakna(conn)  # en definition för alla sidor och årsrapporten

        inaktiva_konton = conn.execute(
            "SELECT COUNT(*) FROM anvandare a WHERE a.aktiv = 1 AND ("
            "SELECT MAX(l.ts) FROM audit_logg l WHERE l.tabell = 'anvandare' "
            "AND l.rad_id = CAST(a.id AS TEXT) AND l.atgard = 'INLOGG'"
            ") < ?",
            (grans_90,),
        ).fetchone()[0]
        granskade_ar = conn.execute(
            f"SELECT COUNT(*) FROM audit_logg WHERE id IN ({SENASTE_BEDOMNING}) AND ts LIKE ?",
            (ar_prefix + "%",),
        ).fetchone()[0]

        return {
            "logg_antal": logg_antal,
            "senast_verifierad_ts": sen_ver["ts"] if sen_ver else None,
            "senast_verifierad_ok": ver_ok,
            "ai_anrop": ai_anrop,
            "ai_beslut": ai_beslut,
            "forsenade_tf": forsenade_tf,
            "forsenade_gdpr": forsenade_gdpr,
            "forsenade_totalt": forsenade_tf + forsenade_gdpr,
            "incidenter_oppna": inc["oppna"],
            "incidenter_utan_imy": inc["utan_imy"],
            "incidenter_sena": inc["sena"],
            "ogranskade_sena": ogranskade_sena,
            "gallring_redo": gallring_redo,
            "gallring_klara": gallring_klara,
            "styrdok_galler": sd_rakn["GALLER"],
            "styrdok_saknas": sd_rakn["SAKNAS"],
            "styrdok_underskrift": sd_rakn["UNDERSKRIFT"],
            "styrdok_oversyn": sd_rakn["SASES_OVER"],
            "styrdok_totalt": sd_rakn["totalt"],
            "styrdok_vid_behov": sd_rakn["vid_behov"],
            "styrdok_fran_2029": sd_rakn["fran_2029"],
            "inaktiva_konton": inaktiva_konton,
            "granskade_ar": granskade_ar,
        }

    @app.get("/")
    async def idag(request: Request):
        user = require_user(request)
        conn = get_db()
        try:
            from .service import godkann_hinder as _godkann_hinder_rad, stockholm_now as _sthlm_nu
            _n = request.query_params.get("nyss", "")
            nyss = int(_n) if _n.isdecimal() and len(_n) < 12 and user["roll"] == "ADMIN" else None
            if user["roll"] == "REVISOR":
                # REVISOR sees a different page
                html = render_template("revisor.html", {
                    "active": "idag",
                    "user": user,
                    "tillsyn": _revisor_tillsyn(conn),
                })
                return Response(html, media_type="text/html")
            ogranskade = conn.execute("""
                SELECT h.id, h.inkom_at, h.upprattad_at, h.beskrivning, h.avsandare, h.sekretess_lagrum, h.process_kod,
                       h.ai_sakerhet, h.ai_sakerhet_skal, h.riktning, h.ai_larm, h.sekretess_ai_at, h.ai_begaran,
                       -- En upprättad handling har ingen avsändare: den som skrev den, annars den som lade in den
                       -- (användaren 2026-11-03, som Upprättad av 2026-10-10).
                       CASE WHEN h.riktning = 'UPPRATTAD' THEN COALESCE(NULLIF(h.upprattad_av, ''),
                           (SELECT an.namn FROM audit_logg l JOIN anvandare an ON CAST(an.id AS TEXT) = l.aktor_id
                            WHERE l.tabell = 'handling' AND l.rad_id = CAST(h.id AS TEXT) AND l.aktor_typ = 'ANVANDARE'
                            ORDER BY l.id LIMIT 1)) END AS upprattad_av,
                       (SELECT f.ursprungsnamn FROM fil f WHERE f.handling_id = h.id ORDER BY f.id LIMIT 1) AS filnamn
                       , h.granskad_av IS NOT NULL AS nyss_godkand
                FROM handling h
                WHERE (h.granskad_av IS NULL OR (h.id = :nyss AND h.granskad_at >= :sedan))
                  AND h.allman_status IS NOT 'EJ_ALLMAN' AND h.gallrad_at IS NULL
                ORDER BY COALESCE(h.inkom_at, h.upprattad_at) DESC
            """, {"nyss": nyss, "sedan": (_sthlm_nu() - timedelta(minutes=10)).isoformat()}).fetchall()
            # Den nyss godkända handlingen står kvar en kort stund på sin plats i listan och försvinner sedan
            # (användaren 2026-11-14, U10). Den räknas inte: listan och antalen gäller det som är kvar.
            granska_rader = [dict(r, hinder=_godkann_hinder_rad(r)) for r in ogranskade]
            # Nästa att granska: raden efter den godkända (eller före, om den var sist). Den markeras efteråt.
            _i = next((i for i, r in enumerate(granska_rader) if r["nyss_godkand"]), None)
            if _i is not None and len(granska_rader) > 1:
                granska_rader[_i + 1 if _i + 1 < len(granska_rader) else _i - 1]["nasta"] = True
            ogranskade = [r for r in ogranskade if not r["nyss_godkand"]]
            rattelser = conn.execute("""
                SELECT r.id, r.handling_id, r.falt, r.nytt_varde, r.orsak, h.beskrivning
                FROM rattelse r JOIN handling h ON h.id = r.handling_id
                WHERE r.status = 'FORSLAG' ORDER BY r.id
            """).fetchall()

            from .guide import ai_aktivitet, ai_ko, ai_puls_minuter, att_gora
            from .eht import att_anmala_huvudman
            from .tjanst import att_gora as tjanst_att_gora
            from .service import notiser_sedan_sist, auto_godkann_pa as _auto_godkann_pa, godkann_hinder as _godkann_hinder, tagg_forslag
            from .idag import pagaende_processer
            from . import semesterlage as _semesterlage, styrdokument as _sd, epost_filter as _epost_filter
            sd_akt = _sd.aktuella(conn)[0] if user["roll"] == "ADMIN" else None
            dag1 = _dag1_checklista(conn, user, sd_akt=sd_akt) if user["roll"] == "ADMIN" else None
            ag_lista = att_gora(conn, user)
            tj_lista = tjanst_att_gora(conn, user["roll"])
            _visa_row = conn.execute("SELECT idag_visa_alla FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
            idag_visa_alla = bool(_visa_row and _visa_row["idag_visa_alla"])
            _q_fas = request.query_params.get("fas", "").strip()
            if _q_fas in ("in", "samla", "prova", "skicka", "ovrigt"):
                idag_aktiv_fas = _q_fas
            else:
                _ovrigt_har = any(p.get("fas") == "eht" for p in ag_lista) or bool(tj_lista)
                idag_aktiv_fas = next(
                    (f for f in ("in", "samla", "prova", "skicka") if any(p.get("fas") == f for p in ag_lista)),
                    "ovrigt" if _ovrigt_har else None,
                )
            html = render_template("idag.html", {
                "active": "idag",
                "user": user,
                "dag1": dag1,
                "semester": _semesterlage.status_for(conn, user["id"]),
                "tjanst": tj_lista,
                "pagaende": pagaende_processer(conn, user=user),
                "epost_karantan": _epost_filter.hamta_karantan(conn) if user["roll"] == "ADMIN" else [],
                "epost_regler": _epost_filter.regler(conn) if user["roll"] == "ADMIN" else [],
                "epost_filter_stat": _epost_filter.ignorerade_statistik(conn) if user["roll"] == "ADMIN" else {"antal": 0},
                "epost_regel_typer": _epost_filter.REGEL_TYPER,
                "epost_karantan_pa": _epost_filter.karantan_pa(conn) if user["roll"] == "ADMIN" else False,
                # hinder: handlingen måste öppnas för att godkännas (larm utan prövad sekretess, förslag om begäran,
                # eller ingen process).
                "ogranskade": [dict(r, hinder=_godkann_hinder(r)) for r in ogranskade],
                "granska_rader": granska_rader,
                # Automatiskt godkännande är på: hur många ingen människa har granskat (None: av).
                "auto_godkann_antal": (conn.execute("SELECT COUNT(*) FROM handling WHERE auto_godkand_at IS NOT NULL "
                                                    "AND gallrad_at IS NULL AND makulerad_at IS NULL").fetchone()[0]
                                       if user["roll"] == "ADMIN" and _auto_godkann_pa(conn) else None),
                "rattelser": [dict(r) for r in rattelser],
                # Kön som väntar på AI-stödets förslag, och hur länge sedan AI-stödet hörde av sig. Då syns ett stopp
                # i AI-stödet direkt på Idag, i stället för att en registrator upptäcker det (användaren 2026-11-09).
                "ai_ko": ai_ko(conn),
                "ai_puls_min": ai_puls_minuter(conn),
                "ai_aktivitet": ai_aktivitet(conn),
                "taggforslag": tagg_forslag(conn) if user["roll"] == "ADMIN" else [],
                "sedan_sist": notiser_sedan_sist(conn, user),
                "att_gora": ag_lista,
                "idag_visa_alla": idag_visa_alla,
                "idag_aktiv_fas": idag_aktiv_fas,
                "huvudman_lista": att_anmala_huvudman(conn) if user["roll"] == "BESLUTSFATTARE" else None,
                "styrdok": _styrdok_att_gora(conn, sd_akt=sd_akt) if user["roll"] == "ADMIN" else None,
                "kalender": _kalender_snart(conn, user.get("rollkod") or user["roll"]) if user["roll"] in ("ADMIN", "BESLUTSFATTARE") else None,
                "falt_namn": FALT_NAMN,
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/hamtlankar")
    async def hamtlankar_page(request: Request):
        """Hämtlänkar (användaren 2026-10-11): en lista med alla länkar, aktiva först. Hur många gånger de är hämtade,
        hur länge de gäller, förläng tid eller antal, och aktivera en inaktiv länk igen."""
        user = require_user(request)
        if user["roll"] not in ("ADMIN", "BESLUTSFATTARE"):
            raise HTTPException(403, "Revisorn ser diariet och loggen men inte innehållet i handlingarna och begärandena. Behöver du det? Fråga registratorn.")
        from . import utlamning
        conn = get_db()
        try:
            lankar = utlamning.alla_lankar(conn)
            for x in lankar:
                x["far_andra"] = user["roll"] == "ADMIN" or x["beslutsfattare"] == str(user["id"])
                x.pop("token", None)
            html = render_template("hamtlankar.html", {
                "active": "idag", "user": user, "lankar": lankar, "stat": utlamning.lank_statistik(lankar),
                "dagar_val": utlamning.FORLANG_DAGAR, "fler_val": utlamning.FLER_HAMTNINGAR,
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/sedan-sist")
    async def sedan_sist_page(request: Request):
        user = require_user(request)
        conn = get_db()
        try:
            from .service import notiser_sedan_sist
            html = render_template("sedan_sist.html", {
                "active": "idag",
                "user": user,
                "sedan_sist": notiser_sedan_sist(conn, user),
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    def _sok_params(request):
        from .soklista import VERKSAMHET_TAGGAR
        qp = request.query_params
        p = {k: qp.get(k, "") for k in ("q", "fran", "till", "riktning", "granskning", "allman", "process",
                                         "sekretess", "kanal", "arende", "sort", "ordning", "verksamhet")}
        if p["verksamhet"] not in VERKSAMHET_TAGGAR:
            p["verksamhet"] = ""
        p["tagg"] = [t for t in qp.getlist("tagg") if t.isdecimal()]
        # Datumfiltren tar bara datum. Annat (som ?fran=beslut förut) ska inte bli ett filter som visar hela diariet.
        for k in ("fran", "till"):
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", p[k]):
                p[k] = ""
        return p

    @app.get("/sok")
    async def sok_page(request: Request):
        user = require_user(request)
        from urllib.parse import urlencode
        from .soklista import sok_lista, FILTER
        from .katalog import IHP, LAGRUM
        p = _sok_params(request)
        sida = heltal(request.query_params.get("sida"), 1, 1, 100_000)
        # En lång lista laddas en sida i taget: sidan visar de första, och nästa sida hämtas när man rullar ned
        # (bara_rader=1 ger bara raderna). visade=N: så många rader visades, så att Tillbaka visar lika många igen.
        from .soklista import PER_SIDA, AUTO_VISA, MAX_VISA, arende_lista, arende_antal, arende_antal_per_typ
        qp = request.query_params
        bara_rader = qp.get("bara_rader") == "1"
        try:
            visade = int(qp.get("visade", "0"))
        except ValueError:
            visade = 0
        visade = min(MAX_VISA, visade - visade % PER_SIDA) if visade > PER_SIDA and not bara_rader else 0
        conn = get_db()
        try:
            visa = "arenden" if qp.get("visa") == "arenden" else "handlingar"
            if visa == "handlingar" or not bara_rader:
                res = sok_lista(conn, p, sida=1, per_sida=visade) if visade and visa == "handlingar" else sok_lista(conn, p, sida=sida)
                if user["roll"] == "REVISOR":
                    # Fält som är dolda i diariet visas inte för revisorn (säkerhetsgranskningen 2026-10-21).
                    for r in res["rader"]:
                        for falt in set(r.get("dolda") or ()) & {"avsandare", "mottagare", "beskrivning"}:
                            if r.get(falt):
                                r[falt] = "[sekretess]"
            arenden = []
            a_status, a_typ = qp.get("status", ""), qp.get("typ", "")
            a_beslut = qp.get("beslut", "") if visa == "arenden" else ""
            a_sort = qp.get("sort", "nr") if visa == "arenden" else "nr"
            a_ordning = qp.get("ordning", "fallande") if visa == "arenden" else "fallande"
            a_process = p["process"] if visa == "arenden" else ""
            # Begäran är också ärenden. Knapparna Alla, Ärenden och Begäran visar hur många av varje det finns med de andra valen.
            if a_typ == "arende":
                a_typ = "ARENDE"  # gamla länkar: Ärenden heter nu Allmän
            if visa == "arenden" and not bara_rader:
                typ_antal = arende_antal_per_typ(conn, p["q"], a_status, a_process, a_beslut)
                arenden_antal = typ_antal.get(a_typ, typ_antal[""])
            else:
                typ_antal = {}
                arenden_antal = arende_antal(conn, p["q"], a_status if visa == "arenden" else "", a_process, a_typ if visa == "arenden" else "", a_beslut)
            # Visa typ: Alla, Allmän och Begäran alltid, andra typer när det finns sådana ärenden (eller typen är vald).
            typ_val = [(t, namn) for t, namn in [("", "Alla"), *ARENDE_TYPER.items(), ("begaran", "Begäran")]
                       if t in ("", "ARENDE", "begaran") or typ_antal.get(t) or a_typ == t]
            arenden_lista = (arende_lista(conn, p["q"], a_status, a_process, a_typ, a_sort, a_ordning,
                                          per_sida=visade or PER_SIDA, sida=1 if visade else sida, beslut=a_beslut) if visa == "arenden" else [])
            grupper = tagg_grupper(conn) if not bara_rader else []
            kan_massa = user["roll"] == "ADMIN" and visa != "arenden"
            if kan_massa and not bara_rader:
                from .service import ELEVARENDE_TYPER as _ELEV_T
                massa_arenden = [
                    dict(r) for r in conn.execute(
                        "SELECT id, arende_nr, rubrik, typ FROM arende WHERE status <> 'AVSLUTAD' "
                        "AND arende_nr IS NOT NULL ORDER BY id DESC LIMIT 200"
                    ) if r["typ"] not in _ELEV_T
                ]
            else:
                massa_arenden = []
        finally:
            conn.close()
        sida_nu = (visade // PER_SIDA) if visade else sida
        antal_aktiv = arenden_antal if visa == "arenden" else res["antal"]
        sidor = max(1, -(-antal_aktiv // PER_SIDA))
        visar = min(sida_nu * PER_SIDA, antal_aktiv)
        if visa == "arenden" and bara_rader:
            res = {"rader": [], "antal": 0, "sort": "", "ordning": ""}
        for r in res["rader"]:
            r["riktning_text"] = KODER.get(r["riktning"], r["riktning"])
            r["allman_text"] = KODER.get(r["allman_status"], r["allman_status"])
        bas = [(k, v) for k, v in p.items() if k not in ("sort", "ordning", "tagg") and v] + [("tagg", t) for t in p["tagg"]]

        def lank(**andra):
            par = dict(bas)
            par.update({"sort": res["sort"], "ordning": res["ordning"]})
            par.update(andra)
            lista = [(k, v) for k, v in par.items() if k != "tagg" and v] + [("tagg", t) for t in p["tagg"]]
            return "/sok?" + urlencode(lista)

        def sortlank(kol):
            ny = "stigande" if res["sort"] == kol and res["ordning"] == "fallande" else (
                "fallande" if res["sort"] == kol else ("fallande" if kol in ("datum", "nr", "status", "sekretess") else "stigande"))
            return lank(sort=kol, ordning=ny, sida="")

        idag = datetime.now(ZoneInfo("Europe/Stockholm")).date()
        snabb = [("Att granska", "/sok?granskning=ogranskad"), ("Sekretessmarkerade", "/sok?sekretess=med"),
                 ("Senaste 7 dagarna", "/sok?fran=" + (idag - timedelta(days=7)).isoformat()),
                 ("I år", f"/sok?fran={idag.year}-01-01"), ("Utan ärende", "/sok?arende=utan")]
        filter_aktiva = sum(1 for k in FILTER if p.get(k))
        # Ett snabbval är valt när filtret är precis det (då visas knappen som vald, och en klick tar bort det).
        from urllib.parse import parse_qsl, urlsplit
        valda_nu = {(k, str(p.get(k))) for k in FILTER if p.get(k) and k != "tagg"} | {("tagg", str(t)) for t in p["tagg"]}
        snabb = [(namn, url, set(parse_qsl(urlsplit(url).query)) == valda_nu) for namn, url in snabb]
        snabb_aktiv = any(a for _, _, a in snabb)
        verksamhet_val = [
            (kod, namn, lank(verksamhet="" if p["verksamhet"] == kod else kod, sida=""), p["verksamhet"] == kod)
            for kod, namn in (("forskola", "Förskola"), ("fritidshem", "Fritidshem"), ("grundskola", "Grundskola"))
        ]

        def arende_url(**andra):
            par = {"visa": "arenden", "q": p["q"], "status": a_status, "typ": a_typ, "process": a_process, "beslut": a_beslut,
                   "sort": a_sort, "ordning": a_ordning, **andra}
            return "/sok?" + urlencode([(k, v) for k, v in par.items() if v])
        if visa == "arenden":
            fler_url = arende_url(sida=sida_nu + 1, bara_rader=1)
        else:
            fler_url = lank(sida=sida_nu + 1, bara_rader=1)
        if bara_rader:
            # Bara nästa sidas rader (och raden Visa fler). Adressen i webbläsaren säger hur många som visas.
            mall = "_arende_rader.html" if visa == "arenden" else "_sok_rader.html"
            html = render_template(mall, {"res": res, "arenden_lista": arenden_lista, "lank": lank, "user": user,
                                          "kan_massa": kan_massa,
                                          "koder": KODER, "processnamn": {k: v["namn"] for k, v in IHP.items()},
                                          "sida_nu": sida_nu, "sidor": sidor, "visar": visar, "fler_url": fler_url,
                                          "kolumner": 7, "antal_alla": antal_aktiv,
                                          "max_visa": MAX_VISA, "auto_visa": AUTO_VISA, "per_sida": PER_SIDA,
                                          "csv_url": None if visa == "arenden" else "/sok.csv?" + urlencode([(k, v) for k, v in bas])})
            return Response(html, media_type="text/html", headers={"HX-Replace-Url": arende_url(visade=min(MAX_VISA, sida_nu * PER_SIDA)) if visa == "arenden" else lank(visade=min(MAX_VISA, sida_nu * PER_SIDA), sida="")})
        html = render_template("sok.html", {
            "active": "sok", "user": user, "q": p["q"], "p": p, "res": res, "resultat": res["rader"],
            "kan_massa": kan_massa, "massa_arenden": massa_arenden,
            "arenden": arenden, "tagg_grupper": grupper, "valda_taggar": {int(t) for t in p["tagg"]},
            "processer": [{"kod": k, "namn": v["namn"]} for k, v in IHP.items()], "lagrum": LAGRUM,
            "koder": KODER, "sortlank": sortlank, "lank": lank, "snabb": snabb, "snabb_aktiv": snabb_aktiv,
            "verksamhet_val": verksamhet_val, "filter_aktiva": filter_aktiva,
            "csv": "/sok.csv?" + urlencode([(k, v) for k, v in bas]),
            "utdrag": "/diarieutdrag.csv?" + urlencode([(k, v) for k, v in bas]),
            "kanaler": ["INTAKE", "MEJL", "BREV", "SKANNER", "UPLOAD", "TELEFON", "BESOK", "EGEN", "PERSONALPORTAL", "DIGITAL", "USB"],
            "sida_nu": sida_nu, "sidor": sidor, "visar": visar, "fler_url": fler_url,
            "max_visa": MAX_VISA, "auto_visa": AUTO_VISA, "per_sida": PER_SIDA,
            "csv_url": None if visa == "arenden" else "/sok.csv?" + urlencode([(k, v) for k, v in bas]),
            "visa": visa, "arenden_lista": arenden_lista, "arenden_antal": arenden_antal, "a_status": a_status, "a_typ": a_typ, "a_beslut": a_beslut,
            "typ_antal": typ_antal, "typ_val": typ_val if visa == "arenden" and not bara_rader else [], "typlank": lambda t: arende_url(typ=t),
            "a_sort": a_sort, "a_ordning": a_ordning, "processnamn": {k: v["namn"] for k, v in IHP.items()},
            "flik_handlingar": "/sok" + ("?" + urlencode({"q": p["q"]}) if p["q"] else ""),
            "flik_arenden": "/sok?" + urlencode({"visa": "arenden", **({"q": p["q"]} if p["q"] else {})}),
            "asortlank": lambda kol: "/sok?" + urlencode({"visa": "arenden", **({"q": p["q"]} if p["q"] else {}),
                                                          **({"status": a_status} if a_status else {}), **({"typ": a_typ} if a_typ else {}), **({"beslut": a_beslut} if a_beslut else {}),
                                                          **({"process": p["process"]} if p["process"] else {}), "sort": kol,
                                                          "ordning": "stigande" if a_sort == kol and a_ordning == "fallande" else
                                                          ("fallande" if a_sort == kol or kol in ("nr", "oppnad", "antal") else "stigande")}),
        })
        return Response(html, media_type="text/html")

    # Statistiksidorna (/statistik, /eht/statistik och deras exporter): flyttat till statistik_sidor.py (2026-11-22).
    from .statistik_sidor import registrera_rutter as _statistik_sidor
    _statistik_sidor(app, require_user)

    GRANSKNING_CHECKS = (
        "Registrerad utan dröjsmål",
        "Rätt process enligt informationshanteringsplanen",
        "Rimlig sekretessmarkering",
        "Beskrivningen röjer inget sekretessbelagt",
        "Visningen i Öppet diarium stämmer",
        "Maskningen täcker det som ska döljas",
        "Gallrad enligt informationshanteringsplanen (om gallrad)",
    )

    # Den senaste bedömningen av varje handling i varje stickprov (orsak börjar med "seed=<seed> "). En ny bedömning
    # ersätter den förra (G17).
    SENASTE_BEDOMNING = ("SELECT MAX(id) FROM audit_logg WHERE atgard = 'BEDOMNING' AND tabell = 'handling' "
                         "GROUP BY rad_id, substr(orsak, 1, instr(orsak, ' '))")

    def _las_bedomning(efter, orsak):
        """Läs sparad granskningsbedömning ur audit_logg (efter JSON, med reservtolkning av äldre orsak-text)."""
        if efter:
            try:
                d = json.loads(efter)
                if isinstance(d, dict):
                    return {"checks": d.get("checks") or {}, "kommentar": d.get("kommentar") or ""}
            except (TypeError, ValueError):
                pass
        import ast, re
        m = re.search(r"checks=(\{.*?\})\s+kommentar=(.*)$", orsak or "", re.DOTALL)
        if not m:
            return {"checks": {}, "kommentar": ""}
        try:
            checks = ast.literal_eval(m.group(1))
            if not isinstance(checks, dict):
                checks = {}
        except (SyntaxError, ValueError):
            checks = {}
        return {"checks": checks, "kommentar": m.group(2).strip()}

    def _stickprov_alla(conn, fran, till, process):
        """Handlingarna i perioden som stickprovet dras ur (revisorn ser aldrig elevärenden direkt och inte makulerade;
        KR4, användaren 2026-11-21)."""
        from .soklista import inte_elev_sql
        from .statistik import dagens_slut
        query = (f"SELECT h.id FROM handling h WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
                 f"AND {inte_elev_sql('h')} AND COALESCE(h.inkom_at, h.upprattad_at) >= ? "
                 f"AND COALESCE(h.inkom_at, h.upprattad_at) <= ?")
        params = [fran, dagens_slut(till)]
        if process:
            query += " AND h.process_kod = ?"
            params.append(process)
        return [r[0] for r in conn.execute(query, params).fetchall()]

    def _ofardigt_stickprov(conn, anvandare_id):
        """Valen för revisorns senast dragna stickprov, om någon handling i det inte är bedömd än; annars None."""
        import random
        r = conn.execute("SELECT orsak, ts FROM audit_logg WHERE atgard = 'STICKPROV_DRA' AND aktor_id = ? "
                         "ORDER BY id DESC LIMIT 1", (str(anvandare_id),)).fetchone()
        if r is None:
            return None
        val = dict(re.findall(r"(från|till|antal|seed|process)=(\S*)", r["orsak"]))
        val["fran"] = val.pop("från", "")
        alla = _stickprov_alla(conn, datum_param(val["fran"], "2026-01-01"), datum_param(val.get("till"), "2026-12-31"),
                               val.get("process", ""))
        urval = random.Random(int(val["seed"])).sample(alla, min(heltal(val.get("antal"), 25, 1, 1000), len(alla)))
        bedomda = {x[0] for x in conn.execute("SELECT rad_id FROM audit_logg WHERE atgard = 'BEDOMNING' "
                                              "AND tabell = 'handling' AND orsak LIKE ?", (f"seed={val['seed']} %",))}
        if all(str(h) in bedomda for h in urval):
            return None
        return {**val, "dragen": r["ts"]}

    @app.get("/granskning")
    async def granskning_page(request: Request):
        """Stickprov-granskning för revisor. Dra ett slumpmässigt stickprov av handlingar."""
        user = require_user(request)
        if user["roll"] != "REVISOR":
            raise HTTPException(403, "Bara revisorn kan använda granskningsfunktionen.")
        import random
        from .db import logg
        qp = request.query_params
        conn = get_db()
        try:
            # Menyn och Idag (utan val) öppnar revisorns senaste stickprov som inte är färdigt (G47, rut-sam-U4).
            fortsatter = None if qp else _ofardigt_stickprov(conn, user["id"])
            qp = fortsatter or qp
            fran = datum_param(qp.get("fran"), "2026-01-01")
            till = datum_param(qp.get("till"), "2026-12-31")
            antal = heltal(qp.get("antal"), 25, 1, 1000)
            process = qp.get("process", "")
            from datetime import date
            from .service import arbetsdagar_mellan
            from .soklista import _lokal
            alla_ids = _stickprov_alla(conn, fran, till, process)
            
            if not alla_ids:
                from .katalog import IHP
                processer = [{"kod": k, "namn": v["namn"]} for k, v in IHP.items()]
                html = render_template("granskning.html", {
                    "active": "granskning", "user": user,
                    "fran": fran, "till": till, "antal": antal, "process": process,
                    "nytt_seed": random.randint(1, 100000), "processer": processer,
                    "stickprov": [], "antal_totalt": 0, "meddelande": "Inga handlingar i den perioden.",
                    "checks_labels": GRANSKNING_CHECKS,
                })
                return Response(html, media_type="text/html")
            
            # Dra stickprov med seed (användaren 2026-12-07: formuläret har alltid ett nytt slumpat seed och ny=1).
            seed_str = qp.get("seed") or ""
            ny_dragning = (not fortsatter) and (qp.get("ny") == "1")
            if seed_str.isdecimal():
                seed = int(seed_str)
                if ny_dragning and not conn.execute(
                    "SELECT 1 FROM audit_logg WHERE atgard = 'STICKPROV_DRA' AND aktor_id = ? AND orsak LIKE ?",
                    (str(user["id"]), f"%seed={seed} %"),
                ).fetchone():
                    logg(conn, "GRANSKNING", "STICKPROV_DRA", "granskning", None, kanal="WEBB",
                         aktor_id=str(user["id"]), orsak=f"från={fran} till={till} antal={antal} seed={seed} process={process}")
                    conn.commit()
            else:
                seed = random.randint(1, 100000)
                # Logga att ett stickprov drogs
                logg(conn, "GRANSKNING", "STICKPROV_DRA", "granskning", None, kanal="WEBB",
                     aktor_id=str(user["id"]), orsak=f"från={fran} till={till} antal={antal} seed={seed} process={process}")
                conn.commit()
            nytt_seed = random.randint(1, 100000)
            if nytt_seed == seed:
                nytt_seed = (seed % 100000) + 1
            
            stickprov_ids = random.Random(seed).sample(alla_ids, min(antal, len(alla_ids)))
            
            # Hämta detaljer för varje handling i stickprovet
            from . import bladdra
            portal = bladdra.portal_pa(conn)
            maskade = bladdra.publika_maskade(conn) if portal else {}
            stickprov = []
            for hid in stickprov_ids:
                h = conn.execute("SELECT h.*, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                                 "WHERE h.id = ?", (hid,)).fetchone()
                if h:
                    h = dict(h)
                    h["diarienr"] = _dnr(h["lopnr"], h["arende_nr"])  # samma nummer som i Sök (G47, rut-sam-U5)
                    # Dölj fält som är sekretessmarkerade i diariet (samma skydd som på handlingssidan och i Sök).
                    try:
                        dolda = set(json.loads(h.get("sekretess_falt") or "[]"))
                    except (TypeError, ValueError):
                        dolda = set()
                    for falt in dolda:
                        if falt in h and h[falt]:
                            h[falt] = "[sekretess]"
                    # Jämförelsen: vad allmänheten ser i Öppet diarium + exakt orsak när den inte visas.
                    h["publik"] = bladdra.publik_handling(conn, hid, maskade=maskade) if portal else None
                    h["publik_hinder"] = [] if h["publik"] else bladdra.publik_hinder(conn, hid, portal=portal, maskade=maskade)
                    # När registrerades den? Den första CREATE-raden i loggen. Jämförs med när den kom in eller upprättades.
                    reg = conn.execute("SELECT MIN(ts) FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND atgard = 'CREATE'",
                                       (str(hid),)).fetchone()[0]
                    h["registrerad_at"] = reg
                    # Arbetsdagar i svensk tid: loggens tid är UTC, handlingens datum svensk tid (G15).
                    try:
                        bas = h.get("inkom_at") or h.get("upprattad_at")
                        h["reg_dagar"] = (arbetsdagar_mellan(date.fromisoformat(_lokal(bas)[:10]),
                                                             date.fromisoformat(_lokal(reg)[:10])) if reg and bas else None)
                    except ValueError:
                        h["reg_dagar"] = None
                    stickprov.append(h)
            
            from .katalog import IHP
            processer = [{"kod": k, "namn": v["namn"]} for k, v in IHP.items()]
            # En handling i taget, med Föregående och Nästa (S5f, docs/plan/2026-11-13_sex_beslut.md). Utan nr: den
            # första som inte är bedömd i det här stickprovet.
            bedomningar = {}
            for r in conn.execute(
                "SELECT rad_id, efter, orsak FROM audit_logg WHERE atgard = 'BEDOMNING' AND tabell = 'handling' "
                "AND orsak LIKE ? ORDER BY id", (f"seed={seed} %",)):
                bedomningar[r["rad_id"]] = _las_bedomning(r["efter"], r["orsak"])
            for h in stickprov:
                sid = str(h["id"])
                h["bedomd"] = sid in bedomningar
                if sid in bedomningar:
                    h["bedomning"] = bedomningar[sid]
            nr = heltal(qp.get("nr"), 0, 0, len(stickprov))
            if not nr:
                nr = next((k for k, h in enumerate(stickprov, 1) if not h["bedomd"]), 1)
            from urllib.parse import urlencode
            lank = lambda n: "/granskning?" + urlencode({"fran": fran, "till": till, "antal": antal,  # noqa: E731
                                                          "process": process, "seed": seed, "nr": n})
            # P3-EXT-07 + 2026-12-07: inbäddad förhandsgranskning av maskerad PDF eller icke-sekretesskyddad fil
            # direkt i stickprovet (även när Öppet diarium är avstängt), samt tydlig OSL-förklaring när filen inte får visas.
            forhandsvisning, forhand_skal = _granskning_forhandsvisning(conn, stickprov[nr - 1], user=user, seed=seed) if stickprov else (None, "")

            html = render_template("granskning.html", {
                "active": "granskning", "user": user,
                "fran": fran, "till": till, "antal": antal, "process": process,
                "stickprov": stickprov, "antal_totalt": len(alla_ids),
                "seed": seed, "nytt_seed": nytt_seed, "processer": processer, "portal": portal, "fortsatter": fortsatter,
                "nr": nr, "lank": lank, "checks_labels": GRANSKNING_CHECKS,
                "forhandsvisning": forhandsvisning, "forhand_skal": forhand_skal,
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    def _granskning_maskad_pdf(conn, fil_id):
        """Returnerar (pdf_bytes, ar_maskerad) om filen får förhandsgranskas av REVISOR i /granskning, annars (None, False).
        - Sekretesskyddad handling (revisor_skyddad): ENDAST allmänt maskerad PDF (publika_maskade); råa original ger alltid None/403.
        - Icke-sekretesskyddad handling (ej elevärende): PDF-filen får förhandsgranskas även om Öppet diarium är avstängt."""
        from . import bladdra
        from .service import revisor_skyddad
        from .soklista import inte_elev_sql
        from .store import get_store
        f = conn.execute(
            f"SELECT f.id, f.handling_id, f.roll, f.mime, f.sha256 FROM fil f JOIN handling h ON h.id = f.handling_id "
            f"WHERE f.id = ? AND f.roll != 'OCR' AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND {inte_elev_sql('h')}",
            (fil_id,),
        ).fetchone()
        if not f:
            return None, False
        hid = f["handling_id"]
        maskade = bladdra.publika_maskade(conn).get(hid, [])
        if revisor_skyddad(conn, hid):
            if fil_id not in maskade:
                return None, False
            pdf_bytes = bladdra.svart_kopia(conn, fil_id)
            return (pdf_bytes, True) if pdf_bytes else (None, False)
        if fil_id in maskade:
            pdf_bytes = bladdra.svart_kopia(conn, fil_id)
            return (pdf_bytes, True) if pdf_bytes else (None, False)
        if f["mime"] == "application/pdf":
            try:
                return get_store().read(f["sha256"]), False
            except FileNotFoundError:
                return None, False
        return None, False

    def _granskning_forhandsvisning(conn, h, user=None, seed=None):
        """Bygg förhandsgranskning på /granskning (P3-EXT-07 + användaren 2026-12-07).
        Returnerar (forhand_dict_eller_None, saknas_skal_str)."""
        from . import bladdra
        from .db import logg
        from .service import revisor_skyddad
        hid = h["id"]
        skyddad = revisor_skyddad(conn, hid)
        maskade = bladdra.publika_maskade(conn).get(hid, [])
        kandidater = list(maskade)
        if not skyddad:
            # Icke-sekretesskyddad handling: ta med alla PDF-versioner (härledd PDF eller original-PDF) oavsett Öppet diarium.
            for r in conn.execute(
                "SELECT id FROM fil WHERE handling_id = ? AND mime = 'application/pdf' AND roll != 'OCR' "
                "ORDER BY CASE WHEN roll = 'PDF' THEN 0 ELSE 1 END, id",
                (hid,),
            ).fetchall():
                if r["id"] not in kandidater:
                    kandidater.append(r["id"])
        for fid in kandidater:
            pdf_bytes, ar_maskerad = _granskning_maskad_pdf(conn, fid)
            if not pdf_bytes:
                continue
            try:
                import pymupdf as fitz
                doc = fitz.open(stream=pdf_bytes, filetype="pdf")
                sidor_totalt = doc.page_count
                doc.close()
            except Exception:
                continue
            if sidor_totalt > 0:
                f_rad = conn.execute("SELECT ursprungsnamn FROM fil WHERE id = ?", (fid,)).fetchone()
                return {
                    "typ": "pdf",
                    "fil_id": fid,
                    "fil_namn": "Maskerad version" if ar_maskerad else ((f_rad["ursprungsnamn"] if f_rad else "") or "fil.pdf"),
                    "sidor": min(sidor_totalt, 5),
                    "sidor_totalt": sidor_totalt,
                    "maskerad": ar_maskerad,
                }, ""
        if skyddad:
            try:
                lagrum = json.loads(h.get("sekretess_lagrum") or "[]")
            except (TypeError, ValueError):
                lagrum = []
            if lagrum:
                skal = (
                    f"Handlingen är sekretessmarkerad ({', '.join(lagrum)}) och saknar allmänt maskerad version. "
                    "Av hänsyn till OSL och dataskyddsförordningen (art. 5.1 c) visar systemet inte det omaskerade "
                    "originalet för revisorn. Bedöm registreringstid, process/IHP, beskrivning och Öppet diarium "
                    "utifrån uppgifterna ovan, och markera punkter som kräver filinnehåll eller maskning som Ej relevant "
                    "(eller be registratorn om genomgång)."
                )
            else:
                skal = (
                    "Handlingen har dolda fält eller ett oprövat sekretessförslag och saknar allmänt maskerad version. "
                    "Av hänsyn till OSL och dataskyddsförordningen (art. 5.1 c) visas inte originalfilen för revisorn. "
                    "Markera punkter som kräver filinnehåll eller maskning som Ej relevant, eller be registratorn om genomgång."
                )
            return None, skal
        # Icke-sekretesskyddad handling utan PDF (t.ex. textfil, e-post eller bild): visa utdragen text / öppna-länk.
        filer = conn.execute(
            "SELECT id, ursprungsnamn, mime, extraherad_text FROM fil "
            "WHERE handling_id = ? AND roll != 'OCR' ORDER BY id",
            (hid,),
        ).fetchall()
        if filer:
            f0 = filer[0]
            txt = (f0["extraherad_text"] or "").strip()
            if txt and user:
                seed_txt = f"seed={seed} " if seed else ""
                logg(
                    conn, "GRANSKNING", "READ", "fil", f0["id"], kanal="WEBB",
                    aktor_id=str(user["id"]), orsak=f"{seed_txt}textförhandsvisning",
                )
                conn.commit()
            return {
                "typ": "text" if txt else "fil",
                "fil_id": f0["id"],
                "fil_namn": f0["ursprungsnamn"] or "fil",
                "text": txt[:6000] if txt else "",
                "avklippt": len(txt) > 6000,
                "maskerad": False,
            }, ""
        return None, "Handlingen har ingen bifogad fil att förhandsgranska."

    @app.get("/granskning/sida/{fil_id}/{sida}.png")
    async def granskning_sida_png(request: Request, fil_id: int, sida: int):
        """Renderad PNG-sida av den maskerade/publika PDF-versionen för REVISOR i /granskning (P3-EXT-07).
        Revisorn får fortfarande 403 på råa /filer/{id}/sida/{n}.png."""
        user = require_user(request)
        if user["roll"] != "REVISOR":
            raise HTTPException(403, "Bara revisorn kan öppna förhandsgranskningen i stickprovet.")
        from .db import logg
        conn = get_db()
        try:
            if not conn.execute("SELECT 1 FROM fil WHERE id = ?", (fil_id,)).fetchone():
                raise HTTPException(404, "Filen finns inte.")
            pdf_bytes, ar_maskerad = _granskning_maskad_pdf(conn, fil_id)
            if not pdf_bytes:
                raise HTTPException(403, "Ingen maskerad eller offentlig version finns att visa för den här filen.")
            import pymupdf as fitz
            try:
                doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            except Exception:
                raise HTTPException(404, "Filen går inte att visa som PDF.")
            try:
                if not 1 <= sida <= doc.page_count:
                    raise HTTPException(404, "Sidan finns inte.")
                page = doc[sida - 1]
                faktor = min(150 / 72, 5000 / max(page.rect.width, page.rect.height, 1))
                png_data = page.get_pixmap(matrix=fitz.Matrix(faktor, faktor)).tobytes("png")
            finally:
                doc.close()
            seed_str = request.query_params.get("seed") or ""
            seed_txt = f"seed={seed_str} " if seed_str.isdecimal() else ""
            logg(
                conn,
                "GRANSKNING",
                "READ",
                "fil",
                fil_id,
                kanal="WEBB",
                aktor_id=str(user["id"]),
                orsak=f"{seed_txt}{'maskerad' if ar_maskerad else 'publik'} sida {sida}",
            )
            conn.commit()
            return Response(png_data, media_type="image/png", headers={"Cache-Control": "no-store"})
        finally:
            conn.close()


    @app.post("/granskning/spara")
    async def granskning_spara(request: Request):
        """Spara granskningsbedömning som audit_logg-rader."""
        user = require_user(request)
        if user["roll"] != "REVISOR":
            raise HTTPException(403, "Bara revisorn kan spara granskningsbedömningar.")
        from .db import logg
        form = await request.form()
        handling_id = form.get("handling_id")
        seed = form.get("seed", "")
        kommentar = form.get("kommentar", "").strip()
        # Tillbaka till samma stickprov, nästa handling (S5f). Förut gick perioden och antalet förlorade.
        f = lambda k: str(form.get(k) or "")  # noqa: E731
        nr = heltal(f("nr"), 0, 0, 1000)
        nasta = {"fran": f("fran"), "till": f("till"), "antal": f("antal"), "process": f("process"), "seed": seed}
        if nr:
            nasta["nr"] = min(nr + 1, heltal(f("antal"), nr, 1, 1000))
        
        # En tom bedömning sparas inte (G16): minst en kontroll ska ha ett av de tre valen.
        checks = {f"check_{i}": f(f"check_{i}") for i in range(1, len(GRANSKNING_CHECKS) + 1)
                  if f(f"check_{i}") in ("OK", "Avvikelse", "Ej relevant")}
        if not checks:
            raise HTTPException(400, "Välj OK, Avvikelse eller Ej relevant för minst en kontroll.",
                                headers={"X-Fel-Falt": "check_1"})
        # Bara en handling som revisorn kan dra i ett stickprov (säkerhetsgranskningen pass 03).
        if not str(handling_id or "").isdecimal() or not str(seed).isdecimal() or len(kommentar) > 2000:
            raise HTTPException(400, "Bedömningen gäller ingen handling i stickprovet.")
        conn = get_db()
        try:
            from .soklista import inte_elev_sql
            if not conn.execute(f"SELECT 1 FROM handling h WHERE h.id = ? AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
                                f"AND {inte_elev_sql('h')}", (int(handling_id),)).fetchone():
                raise HTTPException(404, "Handlingen finns inte i stickprovet.")
            # Spara som audit_logg (efter JSON för strukturerad rapport + återbesök; orsak behålls för befintliga slagningar)
            logg(conn, "GRANSKNING", "BEDOMNING", "handling", handling_id, kanal="WEBB",
                 aktor_id=str(user["id"]),
                 efter=json.dumps({"seed": str(seed), "checks": checks, "kommentar": kommentar}, ensure_ascii=False),
                 orsak=f"seed={seed} checks={checks} kommentar={kommentar}")
            conn.commit()
            
            # Redirect tillbaka till granskningssidan
            from urllib.parse import urlencode
            from fastapi.responses import RedirectResponse  # genomgången 2026-11-04: importen saknades (NameError, 500)
            url = "/granskning?" + urlencode({k: v for k, v in nasta.items() if v != ""})
            if request.headers.get("HX-Request"):  # htmx: hela sidan byts, inte bara formuläret
                return Response(status_code=204, headers={"HX-Redirect": url})
            return RedirectResponse(url, status_code=303)
        finally:
            conn.close()

    @app.get("/granskning/export")
    async def granskning_export(request: Request):
        """Exportera granskningsrapport som CSV."""
        user = require_user(request)
        if user["roll"] != "REVISOR":
            raise HTTPException(403, "Bara revisorn kan exportera granskningsrapporter.")
        import csv, io
        qp = request.query_params
        fran = qp.get("fran", "")
        till = qp.get("till", "")
        seed = qp.get("seed", "")
        
        conn = get_db()
        try:
            # Hämta bedömningar från audit_logg
            rows = conn.execute(
                "SELECT h.lopnr, a.arende_nr, l.efter, l.orsak, l.ts FROM audit_logg l "
                "LEFT JOIN handling h ON CAST(h.id AS TEXT) = l.rad_id LEFT JOIN arende a ON a.id = h.arende_id "
                "WHERE l.atgard = 'BEDOMNING' AND l.tabell = 'handling' AND (? = '' OR l.orsak LIKE ?) "
                f"AND l.id IN ({SENASTE_BEDOMNING}) ORDER BY l.id", (seed, f"seed={seed} %")).fetchall()
            from .soklista import csv_cell
            buf = io.StringIO()
            writer = csv.writer(buf, delimiter=";")
            writer.writerow(["Handling", *GRANSKNING_CHECKS, "Kommentar", "Tid"])
            for row in rows:
                b = _las_bedomning(row["efter"], row["orsak"])
                check_cols = [csv_cell(str(b["checks"].get(f"check_{i}", "")))
                              for i in range(1, len(GRANSKNING_CHECKS) + 1)]
                writer.writerow([csv_cell(_dnr(row["lopnr"], row["arende_nr"]) if row["lopnr"] else ""), *check_cols, csv_cell(b["kommentar"]), csv_cell(row["ts"])])
            content = ("\ufeff" + buf.getvalue()).encode("utf-8")
            return Response(content, media_type="text/csv", headers={
                "Content-Disposition": 'attachment; filename="granskning.csv"'
            })
        finally:
            conn.close()


    @app.get("/sok.csv")
    async def sok_csv(request: Request):
        """Sökresultatet som CSV (samma sökning och filter som sidan). Exporten loggas. Revisorn får också (läsåtkomst,
        commit 8523fea), men utan de uppgifter som är dolda i diariet."""
        user = require_user(request)
        import csv
        import io
        from .soklista import sok_lista, csv_cell
        from .db import logg
        p = _sok_params(request)
        conn = get_db()
        try:
            res = sok_lista(conn, p, per_sida=10000)
            with conn:
                logg(conn, "ANVANDARE", "EXPORT", "handling", None, kanal="sok.csv", aktor_id=str(user["id"]),
                     efter=json.dumps({"antal": res["antal"], "filter": {k: v for k, v in p.items() if v}}, ensure_ascii=False))
        finally:
            conn.close()
        ut = io.StringIO()
        w = csv.writer(ut, delimiter=";")
        w.writerow(["Diarienummer", "Ärende", "Datum", "Riktning", "Beskrivning", "Avsändare", "Mottagare", "Process",
                    "Sekretess", "Dolt i diariet", "Allmän handling", "Taggar", "Granskad av"])
        # Revisorn granskar diariet, inte personerna: uppgifter som är dolda i diariet (sekretessmarkerade fält)
        # står som [sekretess] för revisorn, som i diarieutdraget (säkerhetsgranskningen 2026-10-21).
        revisor = user["roll"] == "REVISOR"
        for r in res["rader"]:
            dolt = lambda falt, v: "[sekretess]" if revisor and falt in r["dolda"] else v  # noqa: E731
            w.writerow([csv_cell(x) for x in [_dnr(r["lopnr"], r["arende_nr"]), r["arende_nr"] or "", datum_filter(r["datum"]), KODER.get(r["riktning"], r["riktning"] or ""),
                        dolt("beskrivning", r["beskrivning"] or ""), dolt("avsandare", r["avsandare"] or ""), dolt("mottagare", r["mottagare"] or ""),
                        f'{r["process_kod"] or ""} {r["process_namn"] or ""}'.strip(), ", ".join(r["lagrum"]),
                        ", ".join(r["dolda"]), KODER.get(r["allman_status"], r["allman_status"] or ""),
                        ", ".join(t["namn"] for t in r["taggar"]), r["granskad_av"] or ""]])
        # BOM så att Excel läser å, ä och ö rätt.
        return Response("\ufeff" + ut.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="sokresultat.csv"'})

    @app.get("/diarieutdrag.csv")
    async def diarieutdrag_csv(request: Request):
        """Utdrag ur diariet för allmänheten (5 kap. 2 § OSL): samma sökning som sidan, men uppgifter
        som är dolda i diariet ersätts med [sekretess], handlingar som inte är allmänna tas bort och
        interna kolumner (taggar, granskning, process) följer inte med. Exporten loggas."""
        user = require_user(request)
        if user["roll"] != "ADMIN":
            raise HTTPException(403, "Bara registratorn tar fram diarieutdrag.")
        import csv
        import io
        from .soklista import sok_lista, csv_cell
        from .db import logg
        p = _sok_params(request)
        conn = get_db()
        try:
            res = sok_lista(conn, p, per_sida=10000)
            rader = [r for r in res["rader"] if r["allman_status"] != "EJ_ALLMAN"]
            with conn:
                logg(conn, "ANVANDARE", "EXPORT", "handling", None, kanal="diarieutdrag.csv", aktor_id=str(user["id"]),
                     efter=json.dumps({"antal": len(rader), "filter": {k: v for k, v in p.items() if v}}, ensure_ascii=False))
        finally:
            conn.close()
        ut = io.StringIO()
        w = csv.writer(ut, delimiter=";")
        w.writerow(["Diarienummer", "Ärende", "Datum", "Riktning", "Avsändare", "Mottagare", "Beskrivning"])
        from .service import utdrag_dolda
        for r in rader:
            dolda = utdrag_dolda(r)
            dolt = lambda falt, v: "[sekretess]" if falt in dolda else v  # noqa: E731
            w.writerow([csv_cell(x) for x in [
                _dnr(r["lopnr"], r["arende_nr"]), r["arende_nr"] or "", datum_filter(r["datum"]).split(" ")[0],
                KODER.get(r["riktning"], r["riktning"] or ""),
                dolt("avsandare", bara_namn(r["avsandare"])), dolt("mottagare", bara_namn(r["mottagare"])),
                dolt("beskrivning", r["beskrivning"] or "")]])
        return Response("\ufeff" + ut.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="diarieutdrag.csv"'})

    @app.get("/arenden/{id}")
    async def arende_page(request: Request, id: int):
        user = require_user(request)
        conn = get_db()
        try:
            arende = conn.execute("SELECT * FROM arende WHERE id = ?", (id,)).fetchone()
            if not arende:
                # Ett borttaget ärende: numret står kvar, och sidan säger vad som hände (beslut B3 2026-11-11).
                bort = conn.execute("SELECT arende_nr, borttagen_at FROM arende_borttaget WHERE arende_id = ?",
                                    (id,)).fetchone()
                if bort:
                    raise HTTPException(404, f"Ärende {bort['arende_nr']} är borttaget ({bort['borttagen_at'][:10]}). "
                                             "Handlingarna som låg i det finns kvar i diariet. Numret används inte igen.")
                raise HTTPException(404, "Ärendet finns inte.")
            handlings = conn.execute("""
                SELECT h.id, h.inkom_at, h.upprattad_at, h.riktning, h.beskrivning, h.granskad_av, h.gallrad_at,
                       h.makulerad_at, h.process_kod, h.sekretess_lagrum, h.sekretess_falt
                FROM handling h
                WHERE h.arende_id = ?
                ORDER BY COALESCE(h.inkom_at, h.upprattad_at) DESC
            """, (id,)).fetchall()
            # Lägg till i ärendet direkt från ärendet (önskemål från användaren 2026-09-28): nya filer, en
            # tjänsteanteckning, eller handlingar som redan finns i diariet. Sökningen visar inte det som redan är med.
            kan_lagga_till = user["roll"] in ("ADMIN", "BESLUTSFATTARE") and arende["status"] == "OPPEN"
            from .service import ur_arende_hinder
            handlings = [dict(h) for h in handlings]
            for h in handlings:
                h["ur_hinder"] = ur_arende_hinder(conn, h["id"]) if kan_lagga_till else "stängt"
                # Revisorn ser fält som är dolda i diariet som [sekretess], som på handlingens sida (pass 03).
                if user["roll"] == "REVISOR" and "beskrivning" in json.loads(h["sekretess_falt"] or "[]"):
                    h["beskrivning"] = "[sekretess]"
            lt_q = request.query_params.get("q", "").strip()
            lt_utan = request.query_params.get("utan", "1" if not lt_q else "") == "1"
            lt_traffar, lt_antal = [], 0
            if kan_lagga_till and (lt_q or request.query_params.get("sok") == "1"):
                from .soklista import sok_lista
                res_lt = sok_lista(conn, {"q": lt_q, "arende": "utan" if lt_utan else "", "tagg": []}, per_sida=20)
                lt_antal = res_lt["antal"]
                lt_traffar = [r for r in res_lt["rader"] if r.get("arende_id") != id]
                for r in lt_traffar:
                    r["riktning_text"] = KODER.get(r["riktning"], r["riktning"])
            rattelser = conn.execute("""
                SELECT r.id, r.handling_id, r.falt, r.nytt_varde, r.orsak, r.status, h.beskrivning
                FROM rattelse r
                JOIN handling h ON r.handling_id = h.id
                WHERE h.arende_id = ? AND r.status = 'FORSLAG'
            """, (id,)).fetchall()
            if user["roll"] == "REVISOR":  # AI-stödets förslag är för dem som arbetar i diariet (granskningen 2026-11-18)
                rattelser = []
            begaran = conn.execute("SELECT * FROM begaran WHERE arende_id = ? ORDER BY id DESC LIMIT 1",
                                   (id,)).fetchone()
            if begaran:
                begaran = dict(begaran)
                begaran["kod"] = begaran["status"]
                begaran["antal"] = conn.execute("SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = ?",
                                                (begaran["id"],)).fetchone()[0]
                begaran["nu"] = begaran_nu(conn, user, begaran)
                begaran["status"] = BEGARAN_STATUS.get(begaran["status"], begaran["status"])
                begaran["kanal"] = KODER.get(begaran["kanal"], begaran["kanal"])
                begaran["handlingar"] = [dict(x) for x in conn.execute("""
                    SELECT h.id, h.beskrivning, bh.status, bh.lagrum FROM begaran_handling bh
                    JOIN handling h ON h.id = bh.handling_id WHERE bh.begaran_id = ?""", (begaran["id"],))]
                if user["roll"] == "REVISOR":
                    # Revisorn ser inte innehållet i begärandena (roles.md), bara att det finns en och dess tider (pass 03).
                    begaran["begaran_text"], begaran["handlingar"] = "", []
            beslut = [dict(x) for x in conn.execute(
                "SELECT id, typ, omfattning, beslutat_at, beslutsfattare FROM beslut WHERE arende_id = ? ORDER BY id", (id,))]
            for x in beslut:
                x["typ_text"] = KODER.get(x["typ"], x["typ"])
                x["har_forbehall"] = bool((json.loads(x.get("omfattning") or "{}")).get("forbehall"))
            # Map codes to Swedish labels
            arende_dict = dict(arende)
            arende_dict["status_kod"] = arende_dict["status"]
            arende_dict["typ_kod"] = arende_dict["typ"]
            if arende_dict.get("ersatt_av"):
                # Felregistrerat (F3): numret på ärendet som tog över, och en länk om användaren får se det. Registratorn
                # och rektorn ser alla ärenden (E4/E8), elevhälsan elevärenden, revisorn bara vanliga ärenden.
                from .service import ELEVARENDE_TYPER, far_arbeta_i_arende
                e = conn.execute("SELECT arende_nr, typ FROM arende WHERE id = ?", (arende_dict["ersatt_av"],)).fetchone()
                arende_dict["ersatt_av_nr"] = e["arende_nr"]
                arende_dict["ersatt_av_lank"] = (user["roll"] in ("ADMIN", "BESLUTSFATTARE")
                                                 or far_arbeta_i_arende(user["roll"], e["typ"])
                                                 or (user["roll"] == "REVISOR" and e["typ"] not in ELEVARENDE_TYPER))
            arende_dict["avslut_anteckning"] = arende_dict.get("avslut_anteckning") or ""
            arende_dict["status"] = KODER.get(arende_dict["status"], arende_dict["status"])
            arende_dict["typ"] = KODER.get(arende_dict["typ"], arende_dict["typ"])
            
            # Map riktning for handlings
            for i, h in enumerate(handlings):
                h = dict(h)
                h["riktning"] = KODER.get(h["riktning"], h["riktning"])
                handlings[i] = h
            
            aktiv = _aktiv_fran_referer(request)
            from .katalog import IHP
            from . import skapa as _skapa
            from . import overklagande as _overk  # överklagande och korshänvisningar (overklagande.py)
            # Knappen "Låt AI-stödet föreslå sekretess" bara om någon handling inte är prövad än: varken markerad vid
            # intaget, prövad eller begärd (användaren 2026-10-11). Samma urval som /api/arenden/{id}/sekretess-forslag.
            oprovade = conn.execute(
                "SELECT COUNT(*) FROM handling WHERE arende_id = ? AND gallrad_at IS NULL AND makulerad_at IS NULL "
                "AND sekretess_ai_at IS NULL AND sekretess_ai_begard_at IS NULL "
                "AND COALESCE(sekretess_lagrum, '') IN ('', '[]', 'null')", (id,)).fetchone()[0]
            from .service import (deltagar_lista, uppgift_lista, arende_fas, arende_gallringstid, DELTAGAR_ROLLER,
                                  ELEVARENDE_TYPER, arende_ta_bort_hinder as _ta_bort_hinder)
            from .eht_mallar import bara_rektorn
            # Klagomålsprocessen (skollagen 4 kap. 8 §, användaren 2026-11-10). Sidan skriver ingenting: processen skapas
            # när ärendet skapas eller får typen Klagomål (service), och för äldre ärenden av migreringen i db.py.
            from . import klagomal as _kl
            klagomal_vy = _kl.vy(conn, id, user["roll"]) if _kl.finns(conn, id) else None
            from . import gdpr_radering as _gr
            gdpr_radering_vy = _gr.utkast(conn, id, user) if arende_dict["typ_kod"] == _gr.TYP else None
            ansvariga = [dict(r) for r in conn.execute(  # R4: aldrig revisorn; E6: elevhälsoteamet bara i elevärenden
                "SELECT id, namn, roll FROM anvandare WHERE aktiv = 1 AND roll IN ('SYSADMIN', 'ADMIN', 'BESLUTSFATTARE') "
                "ORDER BY namn")]
            from .service import namnvakt as _namnvakt
            namnvakt_varning = bool(
                user["roll"] in ("ADMIN", "BESLUTSFATTARE")
                and _namnvakt(conn, id, arende_dict.get("rubrik"))
            )
            from .personal_uppgift import personal_kandidater as _personal_kandidater
            from .nasta_steg import nasta_steg as _nasta_steg
            from .service import uppgift_kan_angras as _uppgift_kan_angras
            html = render_template("arende.html", {
                "active": aktiv, "mal": svc_mal_dagar(conn), "oprovade": oprovade,
                "namnvakt_varning": namnvakt_varning, "gor_nu": _nasta_steg(conn, user, id),
                "deltagare": deltagar_lista(conn, id), "uppgifter": uppgift_lista(conn, id),
                "bara_rektorn": bara_rektorn,  # rektorns uppgifter har ingen knapp för andra (KR1)
                "uppgift_kan_angras": _uppgift_kan_angras,
                "deltagar_roller": DELTAGAR_ROLLER, "elevarende_typer": ELEVARENDE_TYPER, "a_nu": arende_fas(conn, id, arende_dict["status_kod"]),
                "ansvariga": ansvariga, "ansvarig_namn": {r[0]: r[1] for r in conn.execute("SELECT id, namn FROM anvandare")},  # även avstängda
                "personal_kandidater": _personal_kandidater(conn),
                # Elevhälsan i ärendet (användaren 2026-11-03): rektorn bjuder in någon i elevhälsan.
                "inbjudna": [dict(r) for r in conn.execute(
                    "SELECT u.id, u.namn, i.inbjuden_at FROM arende_inbjudan i JOIN anvandare u ON u.id = i.anvandare_id "
                    "WHERE i.arende_id = ? ORDER BY u.namn", (id,))],
                "eht_anvandare": [dict(r) for r in conn.execute(
                    "SELECT id, namn FROM anvandare WHERE aktiv = 1 AND roll = 'EHT' AND id NOT IN "
                    "(SELECT anvandare_id FROM arende_inbjudan WHERE arende_id = ?) ORDER BY namn", (id,))],
                "user": user,
                # Ärendets bevarandetid kommer från handlingarna, inte från en process (användaren 2026-11-10).
                "arende_gallring": arende_gallringstid(conn, id)[1],
                # Ta bort ärendet (beslut B2 2026-11-11): får ärendet inte tas bort är knappen avstängd, och skälet står
                # bredvid, så att ingen undrar varför (användaren 2026-11-11).
                "ta_bort_hinder": _ta_bort_hinder(conn, id) if user["roll"] == "ADMIN" else None,
                "klagomal": klagomal_vy,
                "gdpr_radering": gdpr_radering_vy,
                # Samma datum som räknas fram, inte det som råkade sparas när ärendet skapades.
                "arende": {**arende_dict, "bevaras_till": arende_gallringstid(conn, id)[0]},
                "gallringsstopp_typer": __import__("diarium.service", fromlist=["GALLRINGSSTOPP_TYPER"]).GALLRINGSSTOPP_TYPER,
                "gallringsstopp_tillsyn": arende_dict.get("typ_kod") == "TILLSYN" and arende_dict.get("status_kod") == "OPPEN",
                "handlings": handlings,
                "rattelser": [dict(r) for r in rattelser],
                "begaran": begaran,
                "beslut": beslut,
                "falt_namn": FALT_NAMN,
                "overk": _overk.arende_vy(conn, user, id), "hor_ihop": _overk.lankar_for(conn, id),
                "demo_kod": demo_kod(conn, user),
                "processer": [{"kod": k, "namn": v["namn"]} for k, v in IHP.items()],
                "visa_uppgifter": request.query_params.get("klart") in ("ny-arende", "i-arendet"),
                "kan_lagga_till": kan_lagga_till, "lt_q": lt_q, "lt_utan": lt_utan, "lt_traffar": lt_traffar,
                "lt_antal": lt_antal, "lt_sokt": bool(lt_q or request.query_params.get("sok") == "1"),
                "riktningar": _skapa.RIKTNINGAR, "kanaler_in": _skapa.KANALER_IN, "anteckningar": _skapa.ANTECKNINGAR,
                "ant_klasser": _skapa.elev_klasser(conn), "ant_personval_url": "/api/skapa/anteckning/elever",
                "max_filer": _skapa.MAX_FILER, "idag": datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d"),
                "nu_tid": datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%H:%M"),
            })
            from .db import logg_las
            logg_las(conn, "arende", id, user, kanal="WEBB")
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    # --- EHT: elevhälsoteamets portal (användaren 2026-10-21, docs/plan/2026-10-21_eht.md) --------------------------
    def _eht_user(request):
        user = require_user(request)
        if user["roll"] not in ("EHT", "BESLUTSFATTARE"):
            raise HTTPException(403, "Bara elevhälsoteamet och rektorn arbetar i EHT.")
        return user

    def _eht_handlingar(conn, id):
        """Ärendets handlingar för sidan i EHT. Också det som kom in i ett annat ärende i samma händelse och gäller den
        här eleven (handling_lank, användaren 2026-10-24): anmälan syns i varje elevs ärende."""
        return [dict(r) for r in conn.execute(
            "SELECT h.id, h.beskrivning, h.riktning, COALESCE(h.inkom_at, h.upprattad_at) AS datum, "
            "(SELECT f.id FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL' ORDER BY f.id LIMIT 1) AS fil_id, "
            "CASE WHEN h.arende_id = ? THEN NULL ELSE (SELECT arende_nr FROM arende WHERE id = h.arende_id) END AS lankad_fran "
            "FROM handling h WHERE (h.arende_id = ? OR h.id IN (SELECT handling_id FROM handling_lank WHERE arende_id = ?)) "
            "AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
            "ORDER BY COALESCE(h.inkom_at, h.upprattad_at) DESC", (id, id, id))]

    def _klasser(conn):
        """Klasserna i elevregistret, för att bläddra fram en elev (användaren 2026-10-23). Förskolan först, sedan
        förskoleklassen och årskurs 1–9 (skolregister.klass_ordning)."""
        from .skolregister import klass_ordning
        return sorted([dict(r) for r in conn.execute(
            "SELECT klass, COUNT(*) AS elever FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND COALESCE(klass, '') <> '' "
            "GROUP BY klass")], key=lambda r: klass_ordning(r["klass"]))

    def _plan_lage(conn):
        """Planen mot kränkande behandling (styrdokument, användaren 2026-11-01): läget, och när den ska ses över."""
        from . import styrdokument
        return styrdokument.plan_lage(conn)

    def _eht_ansvariga(conn):
        """E6: elevhälsoteamet och rektorn, aldrig registratorn eller revisorn."""
        return [dict(r) for r in conn.execute(
            "SELECT id, namn, roll FROM anvandare WHERE aktiv = 1 AND roll IN ('EHT', 'BESLUTSFATTARE') ORDER BY namn")]

    def _dag_kvar(dag):
        """Bricka för en dag (ÅÅÅÅ-MM-DD): räknas till dagens slut, så att i dag är "Senast i dag"."""
        if not dag:
            return None
        return _tid_kvar_filter(str(dag)[:10] + "T23:59:59")

    def _eht_urval(p, standard="oppen"):
        """Urvalet i sökningen bland elevärendena (uppdrag A1, 2026-10-21). Alla villkor gäller samtidigt. Ett värde som
        inte stämmer ignoreras (till exempel en okänd typ eller ett år som inte är fyra siffror)."""
        from .service import ELEVARENDE_TYPER
        typ = p.get("typ") or ""
        status = p.get("status") or ""
        if status not in ("oppen", "avslutad", "alla"):
            status = "alla" if p.get("visa") == "alla" else standard  # den gamla länken ?visa=alla betyder alla
        ar = (p.get("ar") or "").strip()
        ansvarig = (p.get("ansvarig") or "").strip()
        return {"q": " ".join((p.get("q") or "").split())[:80], "typ": typ if typ in ELEVARENDE_TYPER else "",
                "status": status, "ar": ar if len(ar) == 4 and ar.isdigit() else "",
                "ansvarig": ansvarig if ansvarig.isdigit() else "",
                "klass": (p.get("klass") or "").strip()[:20]}  # per klass: ärenden där en elev i klassen är med

    def _eht_arenden(conn, user, u, inbjudna=False, grans=None):
        """Elevärendena i urvalet u (_eht_urval), öppna först och sedan de nyaste, med eleverna. inbjudna: också
        ärendena i diariet som rektorn har bjudit in användaren till (användaren 2026-11-03, Sök). grans: högst så
        många. Användarens text hamnar aldrig i SQL-strängen, bara som parametrar."""
        from .service import ELEVARENDE_TYPER
        from .soklista import _like
        typer = ",".join("?" * len(ELEVARENDE_TYPER))
        villkor = [f"(a.typ IN ({typer}) OR a.id IN (SELECT arende_id FROM arende_inbjudan WHERE anvandare_id = ?))"
                   if inbjudna else f"a.typ IN ({typer})", "a.ersatt_av IS NULL"]
        param = list(ELEVARENDE_TYPER) + ([user["id"]] if inbjudna else [])
        if u["status"] == "oppen":
            villkor.append("a.status = 'OPPEN'")
        elif u["status"] == "avslutad":
            villkor.append("a.status = 'AVSLUTAD'")
        if u["typ"]:
            villkor.append("a.typ = ?")
            param.append(u["typ"])
        if u["ar"]:
            villkor.append("a.oppnad_at LIKE ?")
            param.append(u["ar"] + "%")
        if u["ansvarig"]:
            villkor.append("a.tilldelad_id = ?")
            param.append(int(u["ansvarig"]))
        if u["klass"]:
            villkor.append("EXISTS (SELECT 1 FROM arende_deltagare d LEFT JOIN person pe ON pe.id = d.person_id "
                           "WHERE d.arende_id = a.id AND d.roll = 'ELEV' AND COALESCE(pe.klass, d.enhet) = ?)")
            param.append(u["klass"])
        if u["q"]:
            villkor.append("(ulower(COALESCE(a.arende_nr, '')) LIKE ? ESCAPE '\\' "
                           "OR ulower(COALESCE(a.rubrik, '')) LIKE ? ESCAPE '\\' "
                           "OR EXISTS (SELECT 1 FROM arende_deltagare d WHERE d.arende_id = a.id "
                           "AND ulower(COALESCE(d.namn, '')) LIKE ? ESCAPE '\\'))")
            m = _like(u["q"].lower())
            param += [m, m, m]
        arenden = [dict(r) for r in conn.execute(
            f"SELECT a.id, a.arende_nr, a.rubrik, a.typ, a.status, a.tilldelad_id, a.oppnad_at, a.avslutad_at, "
            f"(SELECT COUNT(*) FROM arende_uppgift u WHERE u.arende_id = a.id AND u.klar_at IS NULL) AS oppna, "
            f"(SELECT MIN(u.tidsmal_at) FROM arende_uppgift u WHERE u.arende_id = a.id AND u.klar_at IS NULL) AS nasta, "
            f"(SELECT COUNT(*) FROM arende_uppgift u WHERE u.arende_id = a.id) AS alla, "
            f"json_extract(a.anmalan_data, '$.spar') AS spar "
            f"FROM arende a WHERE {' AND '.join(villkor)}"
            " ORDER BY a.status = 'AVSLUTAD', a.id DESC" + (" LIMIT ?" if grans else ""),
            param + ([grans] if grans else []))]
        # Eleverna i varje ärende, så att man ser vem det gäller (användaren 2026-10-23). Bara här i portalen.
        elever = {}
        if arenden:
            for r in conn.execute(
                    "SELECT d.arende_id, d.namn, COALESCE(pe.klass, d.enhet) AS klass FROM arende_deltagare d "
                    "LEFT JOIN person pe ON pe.id = d.person_id WHERE d.roll = 'ELEV' AND COALESCE(d.del_roll, 'UTSATT') IN ('UTSATT', 'MED') AND d.arende_id IN "
                    f"({','.join('?' * len(arenden))}) ORDER BY d.id", [a["id"] for a in arenden]):
                elever.setdefault(r["arende_id"], []).append(dict(r))
        for a in arenden:
            a["kvar"] = _dag_kvar(a["nasta"])
            a["elever"] = elever.get(a["id"], [])
        return arenden

    @app.get("/eht")
    async def eht_sida(request: Request):
        from .service import ELEVARENDE_TYPER, ARENDE_TYPER
        from .soklista import forbered as _forbered_sok
        from . import eht as _eht_reg
        user = _eht_user(request)
        p = request.query_params

        u_ = _eht_urval(p)
        q, typ, status, ar, ansvarig, klass = (u_[k] for k in ("q", "typ", "status", "ar", "ansvarig", "klass"))
        # En sökning är gjord om något filter skilde listan från de öppna ärendena.
        sokt = bool(q or typ or ar or ansvarig or klass) or status != "oppen"
        conn = get_db()
        try:
            _forbered_sok(conn)  # ulower: LIKE som också hittar å, ä och ö
            typer = ",".join("?" * len(ELEVARENDE_TYPER))
            vantar = [dict(r) for r in conn.execute(
                f"SELECT u.id, u.text, u.tidsmal_at, u.mall, a.id AS arende_id, a.arende_nr, a.rubrik, a.typ, "
                f"(SELECT COUNT(*) FROM arende_uppgift x WHERE x.arende_id = a.id) AS alla, "
                f"(SELECT COUNT(*) FROM arende_uppgift x WHERE x.arende_id = a.id AND x.klar_at IS NOT NULL) AS klara "
                f"FROM arende_uppgift u "
                f"JOIN arende a ON a.id = u.arende_id WHERE u.ansvarig = ? AND u.klar_at IS NULL "
                f"AND a.status = 'OPPEN' AND a.typ IN ({typer}) ORDER BY u.tidsmal_at, u.id",
                (user["id"], *ELEVARENDE_TYPER))]
            # Grupperade per elevärende (användaren 2026-10-24): ärendet med det som är mest bråttom först. Varje rad
            # säger vilken sorts uppgift det är, och leder direkt till uppgiftens formulär.
            from .eht_mallar import uppgift_rad as _uppgift_rad
            vantar_grupper = {}
            for v in vantar:
                v["kvar"] = _dag_kvar(v["tidsmal_at"])
                v["sort"], v["sort_text"], v["titel"], v["forklaring"] = _uppgift_rad(huvudman_ord(v["text"]), v["mall"])
                g = vantar_grupper.setdefault(v["arende_id"], {
                    "id": v["arende_id"], "arende_nr": v["arende_nr"], "rubrik": v["rubrik"], "typ": v["typ"],
                    "alla": v["alla"], "klara": v["klara"], "uppgifter": [], "elever": []})
                g["uppgifter"].append(v)
            # Bara det som går att göra nu (D2, docs/plan/2026-12-22_granskning_design.md): ett steg som väntar på ett
            # tidigare steg räknas som "kvar efter detta". Det som är försenat eller ska göras i dag visas alltid.
            from .service import uppgift_vantar_pa as _vantar_pa
            for g in vantar_grupper.values():
                nu_ = [v for v in g["uppgifter"] if (v["kvar"] and v["kvar"]["niva"] in ("fel", "idag"))
                       or not _vantar_pa(conn, g["id"], v["id"])] or g["uppgifter"][:1]
                g["kvar_efter"] = len(g["uppgifter"]) - len(nu_)
                g["uppgifter"] = nu_
            vantar = [v for g in vantar_grupper.values() for v in g["uppgifter"]]
            # Ett ärende personen ansvarar för står här också när hen inte har någon uppgift i det (användaren
            # 2026-11-02: när man tar ett ärende flyttar det upp till ens egen lista, också om typen saknar fasta steg).
            for r in conn.execute(
                    f"SELECT a.id, a.arende_nr, a.rubrik, a.typ, "
                    f"(SELECT COUNT(*) FROM arende_uppgift x WHERE x.arende_id = a.id) AS alla, "
                    f"(SELECT COUNT(*) FROM arende_uppgift x WHERE x.arende_id = a.id AND x.klar_at IS NOT NULL) AS klara "
                    f"FROM arende a WHERE a.tilldelad_id = ? AND a.status = 'OPPEN' AND a.typ IN ({typer}) ORDER BY a.id",
                    (user["id"], *ELEVARENDE_TYPER)):
                if r["id"] not in vantar_grupper:
                    vantar_grupper[r["id"]] = {**dict(r), "uppgifter": [], "elever": []}
            # Alla uppgifter är gjorda: kvar är att avsluta ärendet (användaren 2026-11-02: "7 av 7 uppgifter klara" stod
            # längst ner med "Inga uppgifter för dig"). Det står först, med knappen och ett förslag till texten.
            from .eht_mallar import sammanfattning as _sammanf
            for g in vantar_grupper.values():
                if not g["uppgifter"] and g["alla"] and g["klara"] == g["alla"]:
                    g["avsluta"] = True
                    g["forslag"] = _sammanf([dict(r) for r in conn.execute(
                        "SELECT mall, data FROM arende_uppgift WHERE arende_id = ? ORDER BY id", (g["id"],))])[:500]
            vantar_grupper = sorted(vantar_grupper.values(), key=lambda g: not g.get("avsluta"))
            if vantar_grupper:
                for r in conn.execute(
                        "SELECT d.arende_id, d.namn, COALESCE(pe.klass, d.enhet) AS klass FROM arende_deltagare d "
                        "LEFT JOIN person pe ON pe.id = d.person_id WHERE d.roll = 'ELEV' AND COALESCE(d.del_roll, 'UTSATT') IN ('UTSATT', 'MED') AND d.arende_id IN "
                        f"({','.join('?' * len(vantar_grupper))}) ORDER BY d.id", [g["id"] for g in vantar_grupper]):
                    next(g for g in vantar_grupper if g["id"] == r["arende_id"])["elever"].append(dict(r))
            # En enstaka kränkning hanterar anmälaren själv (eht_vanlig, användaren 2026-11-01): den står inte bland
            # ärendena som ingen har tagit, utan för sig, så att elevhälsan ser den utan att behöva göra något.
            utan = [dict(r) for r in conn.execute(
                f"SELECT id, arende_nr, rubrik, typ, oppnad_at FROM arende WHERE status = 'OPPEN' AND tilldelad_id IS NULL "
                f"AND typ IN ({typer}) AND COALESCE(json_extract(anmalan_data, '$.spar'), '') <> 'ANMALAREN' ORDER BY id",
                ELEVARENDE_TYPER)]
            from . import eht_vanlig as _vanlig
            vanliga = [dict(r) for r in conn.execute(
                "SELECT id, arende_nr, rubrik, oppnad_at, anmalan_data FROM arende WHERE status = 'OPPEN' AND tilldelad_id IS NULL "
                "AND json_extract(anmalan_data, '$.spar') = 'ANMALAREN' ORDER BY id")]
            for x in vanliga:
                x["lage"] = _vanlig.lage_text(conn, x["id"])
                x.pop("anmalan_data")
            # Ärendena som ingen har tagit ser ut som de egna, utan uppgifter (användaren 2026-11-02): eleven syns, och
            # när någon tar ärendet flyttar kortet upp till Väntar på dig.
            if utan:
                for r in conn.execute(
                        "SELECT d.arende_id, d.namn, COALESCE(pe.klass, d.enhet) AS klass FROM arende_deltagare d "
                        "LEFT JOIN person pe ON pe.id = d.person_id WHERE d.roll = 'ELEV' AND COALESCE(d.del_roll, 'UTSATT') IN ('UTSATT', 'MED') "
                        f"AND d.arende_id IN ({','.join('?' * len(utan))}) ORDER BY d.id", [a["id"] for a in utan]):
                    next(a for a in utan if a["id"] == r["arende_id"]).setdefault("elever", []).append(dict(r))
                from .service import stockholm_now as _nu
                idag = _nu().date()
                for a in utan:
                    try:
                        a["dagar"] = (idag - datetime.fromisoformat(str(a["oppnad_at"])[:10]).date()).days
                    except (TypeError, ValueError):
                        a["dagar"] = None
            arenden = _eht_arenden(conn, user, u_)
            # Det viktigaste syns i rubriken också när listan är hopfälld (användaren 2026-11-02): hur många, och det
            # som är försenat eller ska vara klart i dag.
            def _niva(rader, niva):
                return sum(1 for x in rader if x.get("kvar") and x["kvar"]["niva"] == niva)
            tal = {
                "vantar_sena": _niva(vantar, "fel"), "vantar_idag": _niva(vantar, "idag"),
                "vantar_avsluta": sum(1 for g in vantar_grupper if g.get("avsluta")),
                "utan_aldsta": max((a.get("dagar") or 0 for a in utan), default=0),
                "oppna_sena": _niva([a for a in arenden if a["status"] == "OPPEN"], "fel"),
                "oppna_idag": _niva([a for a in arenden if a["status"] == "OPPEN"], "idag"),
                "oppna": sum(1 for a in arenden if a["status"] == "OPPEN"),
                # Samma ärenden som under Ingen har tagit de här ärendena (användaren 2026-11-02: "Betyder det inte
                # samma sak?"). Ett ärende som anmälaren hanterar själv har en ansvarig: anmälaren.
                "oppna_utan": sum(1 for a in arenden if a["status"] == "OPPEN" and not a["tilldelad_id"]
                                  and a["spar"] != "ANMALAREN"),
            }
            ar_koder = [r[0] for r in conn.execute(
                f"SELECT DISTINCT substr(a.oppnad_at, 1, 4) FROM arende a WHERE a.typ IN ({typer}) "
                "AND a.oppnad_at IS NOT NULL AND substr(a.oppnad_at, 1, 4) <> '' ORDER BY 1 DESC", ELEVARENDE_TYPER)]
            namn = {r[0]: r[1] for r in conn.execute("SELECT id, namn FROM anvandare")}
            # Personal som ber om uppgifter för sitt arbete (docs/plan/2026-11-19_tjanstebehov.md, TJ4).
            from .tjanst import att_gora as tjanst_att_gora
            from . import semesterlage as _semesterlage
            from .eht_anonym import att_granska as _anonym_att_granska
            html = render_template("eht.html", {
                "tjanst": tjanst_att_gora(conn, "EHT"),
                "anonym_granska": _anonym_att_granska(conn, user),  # pass 03, punkt 34
                "semester": _semesterlage.status_for(conn, user["id"]),
                "active": "eht", "user": user, "vantar": vantar, "vantar_grupper": vantar_grupper, "utan": utan,
                "arenden": arenden, "vanliga": vanliga, "plan": _plan_lage(conn), "tal": tal,
                "namn": namn, "typer": {k: ARENDE_TYPER[k] for k in ELEVARENDE_TYPER},
                "sokt": sokt, "q": q, "typ": typ, "status": status, "ar": ar, "ansvarig": ansvarig,
                "ar_koder": ar_koder, "ansvariga": _eht_ansvariga(conn), "antal": len(arenden),
                "klass": klass, "klasser": _klasser(conn),
                "allvar_val": _eht_reg.M.ALLVAR, "larm_skal": _eht_reg.LARM_SKAL,
                # Öppna ärenden i diariet som rektorn har bjudit in mig till (användaren 2026-11-03).
                "inbjudna": [dict(r) for r in conn.execute(
                    "SELECT a.id, a.arende_nr, a.rubrik, a.typ, i.inbjuden_at FROM arende_inbjudan i JOIN arende a "
                    "ON a.id = i.arende_id WHERE i.anvandare_id = ? AND a.status = 'OPPEN' ORDER BY i.inbjuden_at DESC",
                    (user["id"],))],
                "typer_alla": ARENDE_TYPER,
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/eht/sok")
    @app.get("/eht/personer")
    async def eht_sok_sida(request: Request):
        """Sök för elevhälsan (användaren 2026-11-03): alla elevärenden, öppna och avslutade, handlingarna i dem (också
        texten i filerna) och elever och personal i skolregistret, på en sida. /eht/personer är samma sida (förut bara
        skolregistret). Utan sökning: ärendena, de nyaste först, och klasserna."""
        from .service import ELEVARENDE_TYPER, ARENDE_TYPER
        from .soklista import forbered, sok_lista
        from . import eht as _eht_reg
        from .skolregister import senast
        user = _eht_user(request)
        u_ = _eht_urval(request.query_params, standard="alla")
        sokt = any(u_[k] for k in ("q", "typ", "ar", "ansvarig", "klass")) or u_["status"] != "alla"
        conn = get_db()
        try:
            forbered(conn)
            grans = 200
            arenden = _eht_arenden(conn, user, u_, inbjudna=user["roll"] == "EHT", grans=grans + 1)
            handlingar = None
            if u_["q"]:
                # Handlingarna i elevärendena och i ärendena man är inbjuden till, också de som är länkade dit
                # (_eht_handlingar). Samma sökmotor som diariets Sök: orden, frasen och texten i filerna.
                typer = ",".join("?" * len(ELEVARENDE_TYPER))
                ar_ok = (f"(SELECT id FROM arende WHERE typ IN ({typer}) OR id IN "
                         "(SELECT arende_id FROM arende_inbjudan WHERE anvandare_id = ?))")
                inom = (f"(h.makulerad_at IS NULL AND (h.arende_id IN {ar_ok} OR h.id IN "
                        f"(SELECT handling_id FROM handling_lank WHERE arende_id IN {ar_ok})))",
                        [*ELEVARENDE_TYPER, user["id"]] * 2)
                handlingar = sok_lista(conn, {"q": u_["q"]}, per_sida=50, inom=inom)
                if handlingar["rader"]:
                    ids = [h["id"] for h in handlingar["rader"]]
                    filer = {r[0]: r[1] for r in conn.execute(
                        "SELECT handling_id, MIN(id) FROM fil WHERE roll = 'ORIGINAL' AND handling_id IN "
                        f"({','.join('?' * len(ids))}) GROUP BY handling_id", ids)}
                    for h in handlingar["rader"]:
                        h["fil_id"] = filer.get(h["id"])
            personer = None
            klasser, traffar = _eht_reg.personer_sok(conn, u_["q"], u_["klass"])
            if u_["q"] or u_["klass"]:
                personer = traffar
            ar_koder = [r[0] for r in conn.execute(
                f"SELECT DISTINCT substr(oppnad_at, 1, 4) FROM arende WHERE typ IN ({','.join('?' * len(ELEVARENDE_TYPER))}) "
                "AND oppnad_at IS NOT NULL AND substr(oppnad_at, 1, 4) <> '' ORDER BY 1 DESC", ELEVARENDE_TYPER)]
            personal_lista = [dict(r) for r in conn.execute(
                "SELECT id, namn, titel FROM person WHERE typ = 'PERSONAL' AND aktiv = 1 ORDER BY namn"
            )]
            html = render_template("eht_sok.html", {
                "active": "eht-sok", "user": user, **u_, "sokt": sokt,
                "arenden": arenden[:grans], "fler": len(arenden) > grans, "grans": grans,
                "handlingar": handlingar, "personer": personer, "klasser": klasser,
                "typer": {k: ARENDE_TYPER[k] for k in ELEVARENDE_TYPER}, "typer_alla": ARENDE_TYPER,
                "namn": {r[0]: r[1] for r in conn.execute("SELECT id, namn FROM anvandare")},
                "ar_koder": ar_koder, "ansvariga": _eht_ansvariga(conn), "senast": senast(conn),
                "har_register": conn.execute("SELECT 1 FROM person LIMIT 1").fetchone() is not None,
                "personal_lista": personal_lista,
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    # Elevhälsans statistiksidor (/eht/statistik, /eht/statistik/export): flyttat till statistik_sidor.py (2026-11-22).

    @app.get("/eht/arenden/{id}")
    async def eht_arende_sida(request: Request, id: int):
        from .service import ELEVARENDE_TYPER, ARENDE_TYPER, DELTAGAR_ROLLER, deltagar_lista, uppgift_lista
        from .eht_mallar import sammanfattning as _sammanfattning
        from . import skapa as _skapa
        from . import huvudman_ansvar as _hans
        user = _eht_user(request)
        conn = get_db()
        try:
            a = conn.execute("SELECT * FROM arende WHERE id = ?", (id,)).fetchone()
            if a and a["typ"] not in ELEVARENDE_TYPER:
                # Ett ärende i diariet: rektorn arbetar där (användaren 2026-11-03; gamla länkar till klagomål och
                # olyckor). Den i elevhälsan som rektorn har bjudit in ser ärendet, handlingarna och kan lägga till
                # anteckningar och filer.
                from .service import eht_inbjuden
                from fastapi.responses import RedirectResponse
                if user["roll"] == "BESLUTSFATTARE":
                    return RedirectResponse(f"/arenden/{id}", status_code=303)
                if eht_inbjuden(conn, id, user["id"]):
                    from .db import logg_las
                    logg_las(conn, "arende", id, user, kanal="EHT")
                    return Response(render_template("eht_inbjuden.html", {
                        "active": "eht", "user": user, "arende": dict(a), "typ_text": ARENDE_TYPER.get(a["typ"], a["typ"]),
                        "oppet": a["status"] == "OPPEN", "handlingar": _eht_handlingar(conn, id),
                        "ansvarig": conn.execute("SELECT namn FROM anvandare WHERE id = ?", (a["tilldelad_id"],)).fetchone(),
                        "riktningar": _skapa.RIKTNINGAR, "anteckningar": _skapa.ANTECKNINGAR,
                        "ant_klasser": _skapa.elev_klasser(conn), "ant_personval_url": "/eht/personer/val?ny=1",
                        "idag": datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d"),
                        "nu_tid": datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%H:%M")}), media_type="text/html")
            if not a or a["typ"] not in ELEVARENDE_TYPER:  # E3: bara elevärenden
                raise HTTPException(404, "Elevärendet finns inte.")
            a = dict(a)
            from .eht import deltagar_forslag
            _forslag = deltagar_forslag(conn, a)
            # I den ordning de ska göras, också de som är gjorda, med ett nummer (användaren 2026-10-23: markera
            # tydligt i vilken ordning uppgifterna fylls i). Den första som inte är gjord är nästa.
            # Användaren 2026-11-02: typens steg i mallens ordning, och ett steg väntar på stegen före (uppgift_vantar_pa).
            from .service import uppgifter_i_ordning, uppgift_vantar_pa
            uppgifter = uppgifter_i_ordning(conn, id)
            # Rektorns steg (anmälan till huvudmannen) är aldrig nästa för någon annan (användaren 2026-10-24).
            # BK1 (beslut av användaren 2026-12-03): när BESLUTSFATTARE öppnar ett ärende som någon annan (EHT) äger
            # markeras bara hens egna redo uppgifter som Nästa — aldrig EHT:s steg.
            from .eht_mallar import bara_rektorn, MALLAR
            ar_agare = (a.get("tilldelad_id") == user["id"])
            for u in uppgifter:
                u["vantar"] = [] if u["klar_at"] else uppgift_vantar_pa(conn, id, u["id"])
            if user["roll"] == "BESLUTSFATTARE" and not ar_agare:
                nasta = next((u["id"] for u in uppgifter if not u["klar_at"] and u["ansvarig"] == user["id"]
                              and not u["vantar"]), None)
            else:
                nasta = next((u["id"] for u in uppgifter if not u["klar_at"] and not bara_rektorn(u["mall"], user)
                              and not u["vantar"]), None)
            for n, u in enumerate(uppgifter, 1):
                u["steg"], u["nasta"] = n, u["id"] == nasta
                u["rektorns"] = bara_rektorn(u["mall"], user)
                u["kvar"] = None if u["klar_at"] else _dag_kvar(u["tidsmal_at"])
                d = json.loads(u["data"]) if u.get("data") else {}
                u["resultat"], u["ai_utkast"] = huvudman_ord(d.get("resultat")), d.get("utkast_av") == "AI"
                # Knappen säger Skicka bara om steget skickar något (G36, eva-U4): annars sparas det.
                u["skickar"] = MALLAR.get(u["mall"] or "", {}).get("knapp", "").startswith("Skicka")
                u["_av"] = d.get("av")
            # Anmälarens svar kom efter att steget gjordes (användaren 2026-11-03): steget står kvar som gjort, och
            # människan ser över det.
            from .eht_komplettera import nytt_underlag as _nytt_underlag
            for uid_, at_ in _nytt_underlag(conn, id, uppgifter).items():
                next(u for u in uppgifter if u["id"] == uid_)["nytt_underlag"] = at_
            # Också det som kom in i ett annat ärende i samma händelse och gäller den här eleven (handling_lank,
            # användaren 2026-10-24): anmälan syns i varje elevs ärende.
            handlingar = _eht_handlingar(conn, id)
            namn = {r[0]: r[1] for r in conn.execute("SELECT id, namn FROM anvandare")}
            # Händelsen: ett ärende per elev (användaren 2026-10-24). Antal handlingar per ärende, så att man ser var
            # anmälan står.
            from .service import handelse_arenden
            handelse = handelse_arenden(conn, id)
            for h in handelse:
                h["handlingar"] = conn.execute("SELECT COUNT(*) FROM handling WHERE (arende_id = ? OR id IN (SELECT handling_id "
                                               "FROM handling_lank WHERE arende_id = ?)) AND makulerad_at IS NULL "
                                               "AND gallrad_at IS NULL", (h["id"], h["id"])).fetchone()[0]
            # Anmälan via webben (användaren 2026-10-24): anmälarens egna ord och AI-stödets sortering, med fälten i den
            # ordning som det första formuläret för ärendets typ har dem.
            from . import eht as _eht, eht_mallar as _M, eht_komplettera as _kompl, eht_vanlig as _vanlig2
            anm = json.loads(a.get("anmalan_data") or "{}")
            anm_rader = []
            if anm.get("original") and anm.get("sorterad"):
                from .eht_ai import _forsta_mall
                fm = _forsta_mall(a["typ"])
                anm_rader = ([("Inskickad av", anm.get("avsandare") or anm.get("anmalare"))] if anm.get("avsandare") else []) + [
                    ("Sort", anm.get("sort")), ("Sammanfattning", anm.get("sammanfattning"))
                ] + [
                    (f["etikett"], ", ".join(anm[f["namn"]]) if isinstance(anm[f["namn"]], list) else anm[f["namn"]])
                    for f in (_M.MALLAR[fm]["falt"] if fm else []) if f["typ"] not in ("deltagare", "rader")
                    and f["namn"] in anm and anm[f["namn"]] not in ("", [], None)
                    and not (f["namn"] == "vad" and anm["vad"] == anm["original"])]
                anm_rader = [r for r in anm_rader if r[1]]
            deltagare_nu = deltagar_lista(conn, id)
            deltagare_namn = {str(d.get("namn") or "").strip().lower() for d in deltagare_nu}
            okopplade_forslag = [
                x for x in (anm.get("ai_okopplade") or [])
                if isinstance(x, dict) and str(x.get("namn") or "").strip().lower() not in deltagare_namn
            ]
            from .skolregister import ar_forskola_arende
            e = request.query_params.get("eget", "")
            eget = next((h for h in handelse if e.isdigit() and h["id"] == int(e)), None)
            from .service import namnvakt as _namnvakt
            from .guide import att_gora as _att_gora
            huvudman_anm = _eht.huvudman_anmalan(conn, id)
            oppna = sum(1 for u in uppgifter if not u["klar_at"])
            # BK1 (beslut av användaren 2026-12-03): tydlig status för BESLUTSFATTARE när hen inte äger ärendet.
            rektor_del = None
            klart_kod = request.query_params.get("klart", "")
            if user["roll"] == "BESLUTSFATTARE" and a["status"] == "OPPEN" and not ar_agare:
                mina_oppna = [u for u in uppgifter if not u["klar_at"] and u["ansvarig"] == user["id"]]
                mina_klara = [u for u in uppgifter if u["klar_at"] and (u["ansvarig"] == user["id"] or u.get("_av") == user["id"])]
                bo_huvudman = bool(huvudman_anm and huvudman_anm.get("skickad_av") == user["id"])
                resten_vem = f"{namn[a['tilldelad_id']]} (elevhälsan)" if a.get("tilldelad_id") in namn else "elevhälsan"
                idag_kvar = len(_att_gora(conn, user))
                if mina_oppna:
                    nasta_egen = next((u for u in mina_oppna if not u["vantar"]), mina_oppna[0])
                    rektor_del = {
                        "lage": "kvar", "just_klar": klart_kod == "steg-kvar",
                        "antal_kvar": len(mina_oppna), "nasta": nasta_egen,
                        "resten_vem": resten_vem, "idag_kvar": idag_kvar,
                    }
                elif mina_klara or bo_huvudman or klart_kod in ("din-del", "huvudman") or request.query_params.get("huvudman") == "1":
                    senast = max(mina_klara, key=lambda u: str(u.get("klar_at") or ""), default=None)
                    steg_text = ("Svaret till huvudman är skickat." if senast and senast.get("mall") == "SVAR_HUVUDMAN"
                                 else f"Steget ”{senast['text']}” är sparat i ärendet." if senast else "")
                    # Kvittot säger vad som just blev gjort: efter svaret till huvudman stod förut "Anmälan till huvudman
                    # är skickad" (genomgången 2026-12-05, G12).
                    vad = (steg_text if klart_kod == "din-del" and senast
                           else "Anmälan till huvudman är skickad."
                           if (bo_huvudman or klart_kod == "huvudman" or request.query_params.get("huvudman") == "1")
                           else steg_text)
                    rektor_del = {
                        "lage": "klar",
                        "just_klar": klart_kod in ("din-del", "huvudman") or request.query_params.get("huvudman") == "1",
                        "vad": vad, "resten_vem": resten_vem, "idag_kvar": idag_kvar, "oppna": oppna,
                    }
                elif oppna > 0 and a.get("tilldelad_id"):
                    rektor_del = {
                        "lage": "insyn", "just_klar": False,
                        "resten_vem": resten_vem, "idag_kvar": idag_kvar, "oppna": oppna,
                    }
            from .personal_uppgift import personal_kandidater as _personal_kandidater
            ctx_eht = {
                "active": "eht", "user": user, "arende": a, "typ_text": ARENDE_TYPER.get(a["typ"], a["typ"]),
                "ar_forskola": ar_forskola_arende(conn, id),
                "namnvakt_varning": bool(_namnvakt(conn, id, a.get("rubrik"))),
                "oppet": a["status"] == "OPPEN", "deltagare": deltagar_lista(conn, id), "uppgifter": uppgifter,
                "oppna": oppna, "handlingar": handlingar,
                "rektor_del": rektor_del,
                "deltagar_roller": DELTAGAR_ROLLER, "ansvariga": _eht_ansvariga(conn), "namn": namn,
                "personal_kandidater": _personal_kandidater(conn),
                "klasser": _klasser(conn),
                # Delen i det som hände (användaren 2026-11-02).
                "del_val_elev": _eht.anmal_del_roller("ANNAT" if a["typ"] != "KRANKNING" else "", "ELEV"),
                "del_val_personal": _eht.anmal_del_roller("", "PERSONAL"),
                "riktningar": _skapa.RIKTNINGAR, "anteckningar": _skapa.ANTECKNINGAR,
                "ant_klasser": _skapa.elev_klasser(conn), "ant_personval_url": "/eht/personer/val?ny=1",
                "idag": datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d"),
                "nu_tid": datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%H:%M"),
                "forslag_avslut": _sammanfattning(uppgifter)[:500],
                "oklara": _forslag[0], "vh_forslag": _forslag[1], "okopplade_forslag": okopplade_forslag,
                "handelse": handelse, "eget": eget, "anm": anm, "anm_rader": anm_rader,
                "anm_oro": anm.get("sort_nyckel") in _eht.ANMAL_OROSANMALAN, "delat": request.query_params.get("delat", "").isdigit(),
                # Bara de utsatta eleverna: de som utsatte någon eller såg det står med i ärendet (2026-11-02).
                "antal_elever": sum(1 for d in deltagar_lista(conn, id) if d["roll"] == "ELEV"
                                    and (d["del_roll"] or "UTSATT") in ("UTSATT", "MED")),
                # Huvudmannen (2026-10-24 kväll): rektorns anmälan och larmen.
                # Larmet syns som en symbol i rutan Anmälan till huvudmannen (användaren 2026-10-25), och lagkrav säger
                # om lagen kräver en anmälan (True), inte (False) eller om det inte står vad kränkningen gäller (None).
                "huvudman_anm": huvudman_anm, "larm": _eht.larm_rader(conn, id),
                "lagkrav": _eht.lagen_kraver(conn, id), "huvudman_adress": bool(_eht.huvudman_mottagare(conn)),
                "hm_forhand": (_eht.huvudman_forhand(conn, a) if a["typ"] == "KRANKNING" and not huvudman_anm else None),
                "har_personal_utovare": bool(conn.execute(
                    "SELECT 1 FROM arende_deltagare WHERE arende_id = ? AND roll = 'PERSONAL' AND del_roll = 'UTOVARE'",
                    (id,)).fetchone()),
                "omprovad": _eht.allvar_omprovad(a), "lag_allvar": _eht.LAG_ALLVAR,  # G3, genomgång 2026-12-05
                "ej_lag_allvar": [v for v in _M.ALLVAR if v not in _eht.LAG_ALLVAR],
                # Komplettering från anmälaren med en säker länk (eht_komplettera, användaren 2026-10-26).
                "kompl": _kompl.lista(conn, id) if anm.get("original") else [],
                "kompl_hinder": _kompl.kan_fraga(conn, id)[1] if anm.get("original") else None,
                # En enstaka kränkning som anmälaren hanterar själv, och varningen om upprepning (eht_vanlig, 2026-11-01).
                "vanlig": _vanlig2.ar_vanlig(conn, id), "vanlig_lage": _vanlig2.lage_text(conn, id),
                "andra_anm": _vanlig2.andra_anmalningar(conn, id) if a["typ"] == "KRANKNING" else [],
                "plan": _plan_lage(conn),
                "personal_utovare_saknas": _hans.personal_utovare_saknas(conn, id),
            }
            if rektor_del and rektor_del.get("just_klar"):
                ctx_eht["klart_text"] = None
            from .db import logg_las
            logg_las(conn, "arende", id, user, kanal="EHT")
            html = render_template("eht_arende.html", ctx_eht)
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/eht/filer/{fil_id}")
    async def eht_fil(request: Request, fil_id: int):
        """En fil i ett elevärende (E8). Bara filer i elevärenden; allt annat finns inte för EHT."""
        from .service import ELEVARENDE_TYPER
        from .store import get_store
        from .db import logg
        user = _eht_user(request)
        conn = get_db()
        try:
            # Också en fil i ett ärende som rektorn har bjudit in användaren i elevhälsan till (2026-11-03).
            fil = conn.execute(
                "SELECT f.* FROM fil f JOIN handling h ON h.id = f.handling_id JOIN arende a ON a.id = h.arende_id "
                "WHERE f.id = ? AND (a.typ IN (%s) OR (? = 'EHT' AND a.id IN (SELECT arende_id FROM arende_inbjudan "
                "WHERE anvandare_id = ?)))" % ",".join("?" * len(ELEVARENDE_TYPER)),
                (fil_id, *ELEVARENDE_TYPER, user["roll"], user["id"])).fetchone()
            if not fil:
                raise HTTPException(404, "Filen finns inte.")
            try:
                data = get_store().read(fil["sha256"])
            except FileNotFoundError:
                raise HTTPException(404, "Filen är borttagen (makulerad eller gallrad).")
            logg(conn, "ANVANDARE", "READ", "fil", fil_id, kanal="EHT", aktor_id=str(user["id"]))
            conn.commit()
            from urllib.parse import quote
            mime = fil["mime"] or "application/octet-stream"
            visas = mime in VISAS_I_WEBBLASAREN
            huvud = {"Content-Disposition": f"{'inline' if visas else 'attachment'}; "
                                            f"filename*=UTF-8''{quote(fil['ursprungsnamn'] or 'fil')}"}
            if mime != "application/pdf":
                huvud["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'"
            return Response(data, media_type=mime if visas else "application/octet-stream", headers=huvud)
        finally:
            conn.close()

    @app.get("/skapa")
    async def skapa_sida(request: Request):
        from . import klagomal, skapa
        from .intake import FILTYPER
        from .service import stockholm_now
        user = require_user(request)
        if user["roll"] == "HUVUDMAN":
            # Avgränsad Skapa för huvudman (beslut av användaren 2026-11-22): bara nytt klagomål till huvudman,
            # aldrig diariets handlingar eller andra ärendetyper (nya/fanns läses aldrig här).
            html = render_template("skapa_huvudman.html", {
                "active": "skapa", "user": user, "kanaler": klagomal.KANALER,
                "idag": stockholm_now().strftime("%Y-%m-%d"), "max_filer": skapa.MAX_FILER,
            })
            return Response(html, media_type="text/html")
        if user["roll"] not in ("ADMIN", "BESLUTSFATTARE"):
            raise HTTPException(403, "Bara registratorn och beslutsfattaren registrerar nya handlingar och ärenden.")

        def idlista(namn):
            return [int(x) for x in request.query_params.get(namn, "").split(",") if x.strip().isdecimal()][:skapa.MAX_FILER]
        conn = get_db()
        try:
            nya = skapa.batch(conn, idlista("nya"))
            fanns = [dict(r) for r in conn.execute(
                "SELECT id, beskrivning FROM handling WHERE id IN (%s)" % ",".join("?" * len(idlista("fanns"))),
                idlista("fanns"))] if idlista("fanns") else []
            ant_klasser = skapa.elev_klasser(conn)
        finally:
            conn.close()
        typer = {}
        for ext, namn in FILTYPER.items():
            typer.setdefault(namn, []).append(ext)
        from .katalog import IHP
        html = render_template("skapa.html", {
            "active": "skapa", "user": user, "nya": nya, "fanns": fanns,
            "riktningar": skapa.RIKTNINGAR, "kanaler_in": skapa.KANALER_IN, "anteckningar": skapa.ANTECKNINGAR,
            "ant_klasser": ant_klasser, "ant_personval_url": "/api/skapa/anteckning/elever",
            "processer": [{"kod": k, "namn": v["namn"]} for k, v in IHP.items()],
            "filtyper": typer, "idag": stockholm_now().strftime("%Y-%m-%d"),
            "nu_tid": stockholm_now().strftime("%H:%M"),
            "max_filer": skapa.MAX_FILER, "vad": request.query_params.get("vad", ""),
        })
        return Response(html, media_type="text/html")

    @app.get("/begaran")
    async def begaran_lista(request: Request):
        """Listan över begäranden finns inte längre (användaren 2026-10-11): de pågående står på Idag, alla finns i Sök,
        och en ny begäran registreras i Skapa. Gamla länkar leder till Sök."""
        require_user(request)
        from fastapi.responses import RedirectResponse
        return RedirectResponse("/sok?visa=arenden&typ=begaran", status_code=303)

    @app.get("/begaran/{id}")
    async def begaran_sida(request: Request, id: int):
        user = require_user(request)
        if user["roll"] == "REVISOR":
            raise HTTPException(403, "Revisorn ser diariet och loggen men inte innehållet i handlingarna och begärandena. Behöver du det? Fråga registratorn.")
        from .service import stockholm_now, begaran_sokord
        conn = get_db()
        try:
            rad = conn.execute("""SELECT b.*, a.arende_nr, a.typ AS arende_typ FROM begaran b
                                  LEFT JOIN arende a ON a.id = b.arende_id WHERE b.id = ?""", (id,)).fetchone()
            if not rad:
                raise HTTPException(404, "Begäran finns inte.")
            b = begaran_rad(dict(rad), stockholm_now())
            b["typ"] = KODER.get(b["arende_typ"], b["arende_typ"] or "")
            b["steg"] = BEGARAN_STEG.get(b["kod"], 1)
            b["sokord"] = json.loads(b.get("sokord") or "[]")
            b["ai_sokord"] = json.loads(b.get("ai_sokord") or "[]")
            # Begränsade handlingar som träffar AI-stödets sökord: en människa prövar dem (BV8).
            from .service import begaran_begransade_traffar
            b["ai_begransade"] = begaran_begransade_traffar(
                conn, b["ai_sokord"], {"med_deltagare": True} if b["arende_typ"] == "BEGARAN_GDPR" else None)
            # Tilldelad
            if b.get("tilldelad_id"):
                u = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (b["tilldelad_id"],)).fetchone()
                b["tilldelad_namn"] = u["namn"] if u else ""
            else:
                b["tilldelad_namn"] = ""
            # Sökintyg
            if b.get("sokning_intygad_av"):
                u = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (b["sokning_intygad_av"],)).fetchone()
                b["sokning_intygad_av_namn"] = u["namn"] if u else ""
            else:
                b["sokning_intygad_av_namn"] = ""
            from .beslutsvy import begaran_via_registrator
            b["via_registrator"] = begaran_via_registrator(conn, b["id"], b.get("sokning_intygad_av"))
            if b.get("sokning_platser"):
                platser = json.loads(b["sokning_platser"])
                b["sokning_platser_text"] = ", ".join(platser) or "bara i diariet"
            else:
                b["sokning_platser_text"] = ""
            # Kommentarer (alla, äldsta först)
            kommentarer = []
            for k in conn.execute(
                    "SELECT k.id, k.text, k.skapad_at, k.tilldelad_id, k.anvandare_id, a.namn FROM begaran_kommentar k "
                    "LEFT JOIN anvandare a ON a.id = k.anvandare_id WHERE k.begaran_id = ? ORDER BY k.id",
                    (id,)):
                t = k["tilldelad_id"]
                t_namn = ""
                if t:
                    tu = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (t,)).fetchone()
                    t_namn = tu["namn"] if tu else ""
                kommentarer.append({"id": k["id"], "namn": k["namn"], "skapad_at": k["skapad_at"],
                                     "text": k["text"], "tilldelad_namn": t_namn, "fran_id": k["anvandare_id"]})
            # Kan användaren kommentera? (inte REVISOR)
            kan_kommentera = user["roll"] != "REVISOR"
            # Kollegor som kan ta en begäran (aktiva ADMIN/BESLUTSFATTARE)
            kollegor = []
            for kol in conn.execute("SELECT id, namn, roll, far_besluta FROM anvandare WHERE aktiv = 1 "
                                     "AND roll IN ('SYSADMIN', 'ADMIN', 'BESLUTSFATTARE') ORDER BY namn"):
                from .delegation import kan_besluta as _kan
                kan_besluta = _kan(kol["roll"], kol["far_besluta"])
                kollegor.append({"id": kol["id"], "namn": kol["namn"], "roll": kol["roll"],
                                 "kan_besluta": kan_besluta})

            # Själva begäran: källhandlingen i sin helhet (e-post avkodad), annars registratorns anteckning.
            kalla = las_kalla(conn, b.get("kalla_handling_id"), user)
            adress = epost_adress(kalla["avsandare"] if kalla else "") or epost_adress(b.get("sokande_kontakt"))

            valda = [dict(r) for r in conn.execute("""
                SELECT h.id, h.beskrivning, h.avsandare, h.mottagare, h.riktning, h.sekretess_lagrum, h.arende_id,
                       h.allman_status, COALESCE(NULLIF(h.upprattad_at, ''), h.inkom_at) AS datum, a.arende_nr, a.rubrik AS arende_rubrik,
                       bh.status AS provning, bh.lagrum, bh.kalla, bh.skal, bh.tillagd_at, u.namn AS tillagd_namn,
                       bh.ai_granskad_at, bh.ai_passar, bh.ai_kommentar
                FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id
                LEFT JOIN arende a ON a.id = h.arende_id
                LEFT JOIN anvandare u ON CAST(u.id AS TEXT) = bh.tillagd_av
                WHERE bh.begaran_id = ? ORDER BY datum""", (id,))]
            valda_id = {v["id"] for v in valda}
            # AI-stödets invändningar mot handlingar som någon lade till (visas innan listan intygas).
            b["invandningar"] = [v for v in valda if v["kalla"] != "AI" and v["ai_passar"] in ("NEJ", "OSAKER")]
            b["ogranskade"] = [v for v in valda if v["kalla"] != "AI" and not v["ai_granskad_at"]]
            if b["kod"] == "NY" and valda:
                b["steg"] = 3

            # Bakgrund: annat från samma avsändare (eller till samma adress).
            bakgrund = []
            if adress:
                bakgrund = [dict(r) for r in conn.execute("""
                    SELECT h.id, h.beskrivning, h.riktning, COALESCE(NULLIF(h.upprattad_at, ''), h.inkom_at) AS datum,
                           h.sekretess_lagrum, h.arende_id, a.arende_nr, a.rubrik AS arende_rubrik
                    FROM handling h LEFT JOIN arende a ON a.id = h.arende_id
                    WHERE h.gallrad_at IS NULL AND h.id != ? AND (lower(h.avsandare) LIKE ? OR lower(h.mottagare) LIKE ?)
                    ORDER BY datum DESC LIMIT 25""", (b.get("kalla_handling_id") or 0, f"%{adress}%", f"%{adress}%"))]

            # Fullständighet: andra handlingar i samma ärenden som de valda (och som bakgrunden pekar på).
            arenden = {}
            for v in valda + bakgrund:
                if v["arende_id"] and v["arende_id"] != b["arende_id"]:
                    arenden.setdefault(v["arende_id"], {"id": v["arende_id"], "arende_nr": v["arende_nr"],
                                                        "rubrik": v["arende_rubrik"], "saknas": []})
            for a in arenden.values():
                a["saknas"] = [dict(r) for r in conn.execute("""
                    SELECT id, beskrivning, riktning, COALESCE(NULLIF(upprattad_at, ''), inkom_at) AS datum, sekretess_lagrum
                    FROM handling WHERE arende_id = ? AND gallrad_at IS NULL ORDER BY datum""", (a["id"],))
                    if r["id"] not in valda_id]
            arenden = [a for a in arenden.values() if a["saknas"]]

            kan_samla = user["roll"] in ("ADMIN", "BESLUTSFATTARE") and b["kod"] == "NY"

            # Beräkna nuvarande steg (nu)
            from .delegation import kan_besluta as _kan_besluta
            far = conn.execute("SELECT far_besluta FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
            kan_besluta_jag = _kan_besluta(user["roll"], far[0] if far else 0)
            # Vägen "inget finns" utan beslut: den som letade skickar svaret själv, och registratorn kan också göra det.
            # Ingen andra kontroll (beslut av användaren 2026-11-12, regel M1).
            kan_skicka_inga = (user["roll"] == "ADMIN" or kan_besluta_jag
                               or str(b.get("ingar_av") or "") == str(user["id"]))
            from .service import skydd_i_begaran, SKYDD_TEXT
            skydd = SKYDD_TEXT if skydd_i_begaran(conn, b["id"]) else ""
            # b["status"] är redan översatt till svensk text i begaran_rad: ge fasen koden.
            b["nu"] = begaran_nu(conn, user, dict(b, status=b["kod"], antal=len(valda)))
            if b.get("tillbaka_at"):  # skickad tillbaka från prövningen (användaren 2026-10-09)
                tb = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (b.get("tillbaka_av") or 0,)).fetchone()
                b["tillbaka_namn"] = tb["namn"] if tb else ""
            try:  # för formuläret Ändra registreringen (datetime-local, svensk tid)
                from datetime import datetime as _dt
                from zoneinfo import ZoneInfo as _Zi
                b["mottagen_lokal"] = _dt.fromisoformat(b["mottagen_at"]).astimezone(
                    _Zi("Europe/Stockholm")).strftime("%Y-%m-%dT%H:%M")
            except (TypeError, ValueError):
                b["mottagen_lokal"] = ""

            # Beslutsfattare: aktiva användare som får besluta
            beslutsfattare = conn.execute(
                "SELECT id, namn, roll FROM anvandare WHERE aktiv = 1 AND roll IN ('SYSADMIN', 'ADMIN', 'BESLUTSFATTARE') "
                "AND far_besluta = 1 ORDER BY namn").fetchall()
            beslutsfattare = [dict(r) for r in beslutsfattare]

            # AI aktiv?
            from .guide import AI_PULS_GRANS
            from datetime import datetime, timedelta
            from zoneinfo import ZoneInfo
            nu_tid = datetime.now(ZoneInfo("Europe/Stockholm"))
            grans = nu_tid - timedelta(minutes=15)
            ai_row = conn.execute(
                "SELECT ts FROM audit_logg WHERE aktor_typ = 'AI' AND ts >= ? ORDER BY ts DESC LIMIT 1",
                (grans.isoformat(),)).fetchone()
            puls = conn.execute("SELECT varde FROM installning WHERE nyckel = 'ai_puls'").fetchone()
            try:  # AI-stödet frågar efter arbete (puls) eller har gjort något nyligen
                puls_ok = bool(puls) and datetime.now(timezone.utc) - datetime.fromisoformat(puls[0]) < AI_PULS_GRANS
            except (ValueError, TypeError):
                puls_ok = False
            ai_aktiv = ai_row is not None or puls_ok
            # Samma sökning och samma filter som på sidan Sök (beslut av användaren 2026-09-27).
            from .soklista import FILTER as _SOKFILTER
            sok = _sok_params(request)
            sok_filter_aktiva = sum(1 for k in _SOKFILTER if sok.get(k))
            traffar, antal = [], 0
            ar_gdpr = b.get("arende_typ") == "BEGARAN_GDPR"
            if kan_samla and (sok["q"] or sok_filter_aktiva):
                from .soklista import sok_lista
                sok_arg = {**sok, "med_deltagare": True} if ar_gdpr else sok
                res = sok_lista(conn, sok_arg, per_sida=30)
                antal = res["antal"]
                traffar = [r for r in res["rader"] if r["id"] not in valda_id]
                for r in traffar:
                    r["riktning_text"] = KODER.get(r["riktning"], r["riktning"])
                if sok["q"]:
                    begaran_sokord(conn, id, sok["q"])
                    b["sokord"] = json.loads(conn.execute("SELECT sokord FROM begaran WHERE id = ?",
                                                          (id,)).fetchone()[0] or "[]")
            from .service import gdpr_deltagare_traffar
            gdpr_deltagare = (
                gdpr_deltagare_traffar(conn, sok["q"], b.get("sokande"))
                if (kan_samla and ar_gdpr) else []
            )
            sok_tagg_grupper = tagg_grupper(conn) if kan_samla else []
            beslut = [dict(x) for x in conn.execute(
                "SELECT id, typ, omfattning, beslutat_at, beslutsfattare FROM beslut WHERE arende_id = ? ORDER BY id", (b["arende_id"],))]
            for x in beslut:
                x["typ_text"] = KODER.get(x["typ"], x["typ"])
                x["har_forbehall"] = bool((json.loads(x.get("omfattning") or "{}")).get("forbehall"))
            svar_finns_ej = svarsmall(conn, "gdpr_inga_uppgifter" if b.get("arende_typ") == "BEGARAN_GDPR"
                                     else "svar_handling_finns_ej", b.get("arende_nr"), b) if not valda else ""
            # Rubriken står inte först i svaret: ämnesraden säger redan vad det gäller (som i de andra svaren).
            if svar_finns_ej:
                svar_finns_ej = svar_finns_ej.partition("\n")[2].strip()
            # Var AI-stödet har letat: fylls i i fältet "Var har du letat?" (användaren 2026-10-20).
            sokta_prefill = sokta_system_text(b, med_sokord=False)
            demo_kod_ = demo_kod(conn, user)
            from . import utlamning, epost
            svar_skicka, skicka_sjalv, lankar_, far_skicka, ny_lank_hinder = None, None, [], False, None
            rattelse = None
            # GDPR: beskedet om mer tid, ifyllt, så att det kan skickas direkt (granskningen 2026-11-12).
            forlang_brev = None
            if b.get("forlangd_at") and user["roll"] in ("ADMIN", "BESLUTSFATTARE"):
                forlang_text = svarsmall(conn, "gdpr_forlangning", b.get("arende_nr"), b, {
                    "{{begaran_datum}}": str(b.get("mottagen_at") or "")[:10], "{{skal}}": b.get("forlangd_skal") or "",
                    "{{nytt_datum}}": str(b.get("tidsmal_at") or "")[:10]})
                forlang_rubrik, _, forlang_text = forlang_text.partition("\n")
                forlang_brev = {"text": forlang_text.strip(), "amne": f"{forlang_rubrik.strip()} ({b.get('arende_nr')})",
                                "till": utlamning._epost_adress(b.get("sokande_kontakt") or "")}
            from . import leverans as leverans_mod
            ombud = leverans_mod.ombud_info(conn, id)
            lev = leverans_mod.vy(conn, id) if beslut else None
            if lev and lev["steg"] == "LEGITIMATION" and b["kod"] == "BESLUTAD":
                lev["kvitto"] = svarsmall(conn, "kvittens_hamtat", b.get("arende_nr"), b, {
                    "{{handlingar}}": ", ".join(v.get("beskrivning") or f"handling {v['id']}" for v in valda) or "–",
                    "{{datum}}": lev["idag"], "{{kontrollerad_av}}": user["namn"]})
            if not beslut and b["kod"] == "EXPEDIERAD" and user["roll"] in ("ADMIN", "BESLUTSFATTARE"):
                # Avslutad utan beslut ("inga personuppgifter/handlingar finns") och inte skickad med e-post från
                # diariet: texten står på sidan så att den går att skicka i efterhand (användaren 2026-11-14).
                skicka_sjalv = utlamning.svar_att_skicka_sjalv(conn, id)
                if skicka_sjalv:
                    skicka_sjalv.pop("token", None)
                    skicka_sjalv["amne"] = utlamning.amne_med_ref("Svar på din begäran", b.get("arende_nr"))
            if beslut:
                senaste = utlamning.senaste_beslut(conn, id)
                far_skicka = (user["roll"] == "ADMIN" or senaste["beslutsfattare"] == str(user["id"])
                              or (bool(b.get("ingar_av")) and str(b["ingar_av"]) == str(user["id"])))
                if b["kod"] == "BESLUTAD":
                    svar_skicka = utlamning.svar_utkast(conn, b, senaste, valda)
                    svar_skicka["med_lank"] = utlamning.med_lank(b, senaste)
                    # Avgiften i svaret, och i beslutet om den har sänkts sedan dess (användaren 2026-10-09).
                    svar_skicka["avgift"] = utlamning.avgift_nu(conn, b, senaste)
                    svar_skicka["avgift_beslut"] = b.get("avgift_kr")
                    svar_skicka["till"] = utlamning._epost_adress(b.get("sokande_kontakt") or "")
                    svar_skicka["epost"] = utlamning.mejlas(b)
                if far_skicka and b.get("svar_handling_id"):
                    # Rättelse till ett skickat svar, med förslag om avgiften har sänkts (användaren 2026-10-09).
                    rattelse = utlamning.rattelse_forslag(conn, b, senaste) or {"text": utlamning.rattelse_ram(conn, b),
                                                                                "ny_avgift": None}
                if far_skicka and (b["kod"] == "EXPEDIERAD" or (b["kod"] == "BESLUTAD" and lev["steg"] and lev["svar_sparat"])):
                    lankar_ = utlamning.lankar(conn, id)
                    ny_lank_hinder = utlamning.lank_hinder(conn, id, senaste)
                    for x in lankar_:
                        x.pop("token", None)
                    skicka_sjalv = utlamning.svar_att_skicka_sjalv(conn, id)
                    if skicka_sjalv:
                        skicka_sjalv["amne"] = utlamning.amne_med_ref("Svar på din begäran", b.get("arende_nr"))
            from . import overklagande as _overk  # överklagande och korshänvisningar (overklagande.py)
            overk_b = _overk.begaran_vy(conn, user, id)

            # Diarieutdrag i begäran: väntar det på AI-stödets sekretessprövning, på rättelser att godkänna,
            # eller har något dolts sedan det gjordes (då ska det uppdateras)?
            diarieutdrag = None
            du = conn.execute("SELECT h.upprattad_at FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
                              "WHERE bh.begaran_id = ? AND h.beskrivning LIKE 'Diarieutdrag%'", (id,)).fetchone()
            if du:
                diarieutdrag = {
                    "vantar": conn.execute("SELECT COUNT(*) FROM handling WHERE sekretess_ai_begard_at IS NOT NULL "
                                           "AND gallrad_at IS NULL").fetchone()[0],
                    "rattelser": conn.execute("SELECT COUNT(DISTINCT handling_id) FROM rattelse WHERE status = 'FORSLAG' "
                                              "AND falt IN ('sekretess_lagrum', 'sekretess_falt')").fetchone()[0],
                    "andrat": bool(conn.execute(
                        "SELECT 1 FROM audit_logg WHERE tabell = 'handling' AND atgard = 'UPDATE' AND ts >= ? "
                        "AND efter LIKE '%sekretess_falt%' LIMIT 1", (datetime.fromisoformat(du[0]).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),)).fetchone())}
            mal = svc_mal_dagar(conn)
            # Texter som går till personen och har en elevs namn: en varning vid texten, inte en spärr. Ibland måste namnet
            # stå där (T20, användaren 2026-11-14). Bara för den som skriver texterna.
            namn_varning = {}
            if user["roll"] in ("ADMIN", "BESLUTSFATTARE"):
                from .service import elevnamn_i_text
                sokande_namn = b.get("sokande")
                namn_varning = {k: v for k, v in {
                    "forlang": elevnamn_i_text(conn, b.get("forlangd_skal"), uteslut=sokande_namn),
                    "sokta": elevnamn_i_text(conn, b.get("kontroll_notering"), uteslut=sokande_namn),
                    "svar": elevnamn_i_text(conn, b.get("svar_utkast"), uteslut=sokande_namn),
                    "sjalv": elevnamn_i_text(conn, (skicka_sjalv or {}).get("text"), uteslut=sokande_namn),
                    # Beslutet sparas med en elevs namn när prövningen bygger på 12 kap. 1 eller 3 § OSL (L4).
                    "beslut": elevnamn_i_text(conn, *(x[0] for x in conn.execute(
                        "SELECT motivering FROM beslut WHERE arende_id = ? ORDER BY id DESC LIMIT 1", (b["arende_id"],))),
                        bara_hela=True),
                }.items() if v}
            # BK3 (beslut av användaren 2026-12-03): när BESLUTSFATTARE har beslutat och aktiv registrator finns
            # sköter registratorn utskicket; beslutsfattaren får tydligt besked om att sin del är klar.
            from .guide import att_gora as _att_gora, registrator_skickar_begaran as _reg_skickar
            registrator_skickar = None
            if b["nu"] == "skicka" and _reg_skickar(conn, user, b):
                registrator_skickar = {
                    "just_klar": request.query_params.get("klart") == "beslut",
                    "idag_kvar": len(_att_gora(conn, user)),
                }
            from .db import logg_las
            logg_las(conn, "begaran", id, user, kanal="WEBB")
        finally:
            conn.close()
        for lista in (valda, bakgrund, traffar):
            for r in lista:
                r["riktning_text"] = KODER.get(r.get("riktning"), r.get("riktning") or "")
        for r in valda:  # personen har redan det hen själv skickade
            r["fran_personen"] = bool(adress) and r.get("riktning") != "UPPRATTAD" and adress.lower() in (r.get("avsandare") or "").lower()
        from .katalog import IHP as IHP_KAT, LAGRUM as LAGRUM_KAT
        ctx_beg = {
            "active": "begaran", "mal": mal, "user": user, "b": b, "kalla": kalla, "adress": adress, "fran": request.query_params.get("fran_sida"),
            "valda": valda, "bakgrund": bakgrund, "arenden": arenden, "kan_samla": kan_samla,
            "gdpr_deltagare": gdpr_deltagare,
            "sok": sok, "traffar": traffar, "antal": antal, "beslut": beslut,
            "kommentarer": kommentarer, "kan_kommentera": kan_kommentera, "kollegor": kollegor,
            "valda_id": valda_id, "provning": {"OFFENTLIG": "Offentlig", "DELVIS": "Pröva sekretess", "SEKRETESS": "Sekretess"},
            "beslutsfattare": beslutsfattare, "kan_besluta_jag": kan_besluta_jag, "ai_aktiv": ai_aktiv,
            "kan_skicka_inga": kan_skicka_inga, "skydd": skydd,
            "namn_varning": namn_varning,
            "svar_finns_ej": svar_finns_ej, "demo_kod": demo_kod_, "svar_skicka": svar_skicka,
            "svar_mejlas": utlamning.mejlas(b),
            "avgift_visa": bool((b.get("avgift_kr") or 0) > 0 or (svar_skicka and (svar_skicka.get("avgift") or 0) > 0)),
            "sokta_prefill": sokta_prefill,
            "skicka_sjalv": skicka_sjalv, "lankar": lankar_, "ny_lank_hinder": ny_lank_hinder, "far_skicka": far_skicka,
            "registrator_skickar": registrator_skickar, "ombud": ombud, "lev": lev,
            "overk": overk_b, "rattelse": rattelse, "forlang_brev": forlang_brev,
            "sok_filter_aktiva": sok_filter_aktiva, "sok_tagg_grupper": sok_tagg_grupper,
            "sok_valda_taggar": {int(t) for t in sok["tagg"]}, "koder": KODER, "lagrum": LAGRUM_KAT,
            "processer": [{"kod": k, "namn": v["namn"]} for k, v in IHP_KAT.items()],
            "diarieutdrag": diarieutdrag,
            "kanaler": ["INTAKE", "MEJL", "BREV", "SKANNER", "UPLOAD", "TELEFON", "BESOK", "EGEN", "PERSONALPORTAL", "DIGITAL", "USB"],
        }
        if registrator_skickar and registrator_skickar["just_klar"]:
            ctx_beg["klart_text"] = None
        if request.query_params.get("klart") == "beslut":
            # A3: efter Fatta beslut finns redan en grön ruta på sidan. Sidans skript ska inte göra en pop-up av samma besked.
            ctx_beg["klart_utan_popup"] = True
        html = render_template("begaran.html", ctx_beg)
        return Response(html, media_type="text/html")

    @app.get("/begaran/{id}/ai-lage")
    async def begaran_ai_lage(request: Request, id: int):
        """AI-stödets läge för en begäran. Sidan frågar var 5:e sekund medan AI:n söker.
        När AI:n är klar (ai_forslag_at eller ai_fel satt) svarar med HX-Refresh: true."""
        user = require_user(request)
        conn = get_db()
        try:
            b = conn.execute("SELECT id, status, ai_forslag_at, ai_fel FROM begaran WHERE id = ?", (id,)).fetchone()
            if not b:
                raise HTTPException(404, "Begäran finns inte.")
            b = dict(b)
            if request.query_params.get("granskning"):
                # Väntar på AI-stödets granskning av handlingar som någon lade till (användaren 2026-10-09).
                kvar = conn.execute("SELECT 1 FROM begaran_handling WHERE begaran_id = ? AND kalla != 'AI' "
                                    "AND ai_granskad_at IS NULL LIMIT 1", (id,)).fetchone()
                return Response(None, status_code=204) if kvar and b["status"] == "NY" else \
                    Response("", headers={"HX-Refresh": "true"})
            # AI:n är klar när ai_forslag_at eller ai_fel är satt
            if b["ai_forslag_at"] or b["ai_fel"]:
                headers = {"HX-Refresh": "true"}
                return Response("", headers=headers)
            # AI:n arbetar fortfarande – 204 (ingen ändring)
            return Response(None, status_code=204)
        finally:
            conn.close()

    @app.get("/beslut")
    async def beslut_utan_arende(request: Request):
        """Ingen lista här (användaren 2026-10-11): listan över det som ska prövas står på Idag."""
        require_user(request)
        from fastapi.responses import RedirectResponse
        return RedirectResponse("/", status_code=303)

    @app.get("/beslut/{id}")
    async def beslut_page(request: Request, id: int):
        """Sidan Beslut för en begäran: bara det ärendet. Man fattar beslut eller går tillbaka till Idag."""
        user = require_user(request)
        if user["roll"] not in ("ADMIN", "BESLUTSFATTARE"):
            raise HTTPException(403, "Revisorn ser diariet och loggen men inte innehållet i handlingarna och begärandena. Behöver du det? Fråga registratorn.")
        from .beslutsvy import beslut_data
        from .store import get_store
        from .katalog import LAGRUM
        conn = get_db()
        try:
            data = [b for b in beslut_data(conn, get_store(), user, begaran_id=id) if b["id"] == id]
            if not data:  # beslutad, utan handlingar eller finns inte: begärans egen sida visar läget
                from fastapi.responses import RedirectResponse
                return RedirectResponse(f"/begaran/{id}", status_code=303)
            for b in data:
                extra = conn.execute("SELECT kalla_handling_id, kontroll_notering, sokord, sokande, sokande_kontakt, "
                                     "onskad_form FROM begaran WHERE id = ?", (b["id"],)).fetchone()
                b.update(dict(extra))
                b["sokord"] = json.loads(b["sokord"] or "[]")
                b["kalla"] = las_kalla(conn, b["kalla_handling_id"], user)
                from .service import begaran_anonym_sekretess, ar_anonym_sokande
                b["anonym_prov"] = begaran_anonym_sekretess(conn, b["id"])
                b["forbehall_anonym"] = ar_anonym_sokande(b.get("sokande"))
                from .service import skydd_i_begaran, SKYDD_TEXT
                b["skydd"] = SKYDD_TEXT if skydd_i_begaran(conn, b["id"]) else ""
                if b["anonym_prov"]:
                    b["fraga_mall"] = svarsmall(conn, "fraga_frivillig_for_provning", b.get("arende_nr"), b,
                                                {"{{skal_till_fragan}}": "[skriv varför du frågar]"})
            from .delegation import personer_med_ratt
            med_ratt = personer_med_ratt(conn)
            fyra_ogon = (conn.execute("SELECT varde FROM installning WHERE nyckel = 'fyra_ogon'").fetchone() or ["0"])[0] == "1"
            demo_kod_ = demo_kod(conn, user)
        finally:
            conn.close()
        html = render_template("beslut.html", {"active": "beslut", "user": user, "begaraner": data, "koder": KODER,
                                               "lagrum_lista": sorted(LAGRUM),
                                               "med_ratt": med_ratt, "fyra_ogon": fyra_ogon, "demo_kod": demo_kod_})
        return Response(html, media_type="text/html")

    @app.get("/huvudman/tillsyn")
    async def huvudman_tillsyn(request: Request):
        """Regelefterlevnad och tillsyn för styrelsen (styrelsens rum S8): revisorns översikt i siffror, skrivskyddad, och
        personuppgiftsincidenterna utan rubriker och namn."""
        from . import huvudman_ansvar
        user = require_user(request)
        if user["roll"] not in huvudman_ansvar.STYRELSEN:
            raise HTTPException(403, "Tillsynen är för styrelsen och registratorn. Revisorn ser den på sin startsida.")
        conn = get_db()
        try:
            tillsyn = _revisor_tillsyn(conn)
            incidenter = huvudman_ansvar.incidenter(conn, antal=None)  # alla: samma rader som talen i rutan
        finally:
            conn.close()
        from .service import stockholm_now as _nu
        ar = _nu().year
        html = render_template("huvudman_tillsyn.html", {"active": "huvudman", "user": user, "tillsyn": tillsyn,
                                                         "incidenter": incidenter, "ar_lista": [ar, ar - 1, ar - 2]})
        return Response(html, media_type="text/html")

    @app.get("/logg/verifiera")
    def logg_verifiera_sida(request: Request):  # inte async: verifieringen läser hela loggen (pa4)
        user = require_user(request)
        if user["roll"] != "REVISOR":
            raise HTTPException(403, "Bara revisorn kan verifiera loggen.")
        conn = get_db()
        try:
            from .db import verifiera_kedja, logg
            ok, brott = verifiera_kedja(conn)
            antal = conn.execute("SELECT COUNT(*) FROM audit_logg").fetchone()[0]
            forsta, sista = conn.execute("SELECT MIN(ts), MAX(ts) FROM audit_logg").fetchone()
            logg(conn, "ANVANDARE", "READ", "audit_logg", None, kanal="WEBB", aktor_id=str(user["id"]),
                 efter=json.dumps({"verifierad": ok}))
            conn.commit()
            tillsyn = _revisor_tillsyn(conn)
        finally:
            conn.close()
        html = render_template("revisor.html", {"active": "idag", "user": user, "tillsyn": tillsyn, "verifiering": {
            "ok": ok, "brott": brott, "antal": antal, "forsta": forsta, "sista": sista}})
        return Response(html, media_type="text/html")

    def _hamta_sida(conn, token, info, status=200):
        from .chatt import kontaktperson
        hm = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'").fetchone()
        html = render_template("hamta.html", {"info": info, "token": token, "huvudman": hm[0] if hm else "",
                                              "kontakt": kontaktperson(conn)})
        return Response(html, status_code=status, media_type="text/html",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                 "X-Robots-Tag": "noindex, nofollow"})

    @app.get("/hamta/{token}")
    async def hamta_sida(request: Request, token: str):
        """Den öppna sidan där personen hämtar sina handlingar. Att öppna sidan räknas inte som hämtning,
        så att e-postprogram som provöppnar länkar inte förbrukar den."""
        from .utlamning import lank_info
        conn = get_db()
        try:
            info = lank_info(conn, token)
            return _hamta_sida(conn, token, info, 200 if info and info["status"] == "GILTIG" else 410)
        finally:
            conn.close()

    @app.post("/hamta/{token}")
    async def hamta_fil(request: Request, token: str):
        from .utlamning import hamta, lank_info
        from .store import get_store
        conn = get_db()
        try:
            try:
                data, namn, mime = hamta(conn, get_store(), token)
            except LookupError:
                return _hamta_sida(conn, token, lank_info(conn, token), 410)
            from urllib.parse import quote
            return Response(data, media_type=mime,
                            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(namn)}",
                                     "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
        finally:
            conn.close()

    @app.get("/inlogg")
    async def inlogg(request: Request):
        from . import bladdra
        from .auth import anvandarens_roller, demo_sparrad
        demo_anvandare = []
        conn = get_db()
        try:
            portal_pa = bladdra.portal_pa(conn)
            if os.environ.get("DIARIUM_DEMO") == "1":
                demo_anvandare = [dict(r) for r in conn.execute(
                    "SELECT id, namn, roll FROM anvandare WHERE aktiv = 1 AND epost IS NULL ORDER BY id")
                    if not demo_sparrad(None, anvandarens_roller(conn, r["id"], r["roll"]))]
        finally:
            conn.close()
        # Efter lösenordssidan: adressen är redan ifylld, markören står i lösenordsrutan (2026-10-15).
        epost = str(request.query_params.get("epost") or "")[:200]
        html = render_template("inlogg.html", {
            "demo_anvandare": demo_anvandare, "epost": epost, "skola": _skola(), "portal_pa": portal_pa,
        })
        return Response(html, media_type="text/html")

    def _inlogga_anvandare(conn, row, request, kom_ihag=False):
        """Gör inloggningen: avsluta gammal session, skapa ny, logga. Returnerar session-id."""
        from .auth import skapa, avsluta
        from .db import logg
        avsluta(conn, request.cookies.get("token"))
        sid = skapa(conn, row["id"], kom_ihag=kom_ihag)
        with conn:
            logg(conn, "ANVANDARE", "INLOGG", tabell="anvandare", rad_id=row["id"], kanal="webb",
                 aktor_id=str(row["id"]))
        return sid

    def _satt_sessionskakor(resp, sid, saker, kom_ihag=False):
        import secrets
        from .auth import LANG_DAGAR
        k = {"max_age": LANG_DAGAR * 86400} if kom_ihag else {}
        resp.set_cookie("token", sid, httponly=True, samesite="strict", secure=saker, **k)
        resp.set_cookie("csrf", secrets.token_urlsafe(), httponly=False, samesite="strict", secure=saker, **k)

    def _satt_betrodd_kaka(resp, varde, saker):
        from . import konto
        resp.set_cookie("betrodd_webb", varde, httponly=True, samesite="lax", secure=saker, path="/inlogg",
                        max_age=konto.BETRODD_WEBB_DAGAR * 86400)

    def _steg2_svar(request, webb, kod):
        """Till kodsidan, med webbläsarens värde i en kaka. Utan e-postserver (demo) visas koden direkt."""
        from . import epost as epost_mod
        saker = os.environ.get("DIARIUM_HTTPS", "") == "1"
        if epost_mod.installd() or not demolage():
            resp = Response(status_code=303, headers={"Location": "/inlogg/kod"})
        else:
            resp = _steg2_sida(request, webb, kod=kod)
        # Lax, inte strict: länken i mejlet öppnas från ett annat webbställe (Gmail). Med strict skickade
        # webbläsaren inte kakan, och personen hamnade på inloggningen igen i en loop (användaren 2026-10-15).
        # Kakan loggar inte in någon själv; det gör bara ett POST med rätt kod eller länk.
        resp.set_cookie("inlogg2", webb, httponly=True, samesite="lax", secure=saker, path="/inlogg",
                        max_age=60 * 60)
        return resp

    def _steg2_sida(request, webb, kod=None, fel=None, status=200, lank=None):
        """Sidan för steg två: kodrutan, eller knappen för länken ur mejlet."""
        from . import konto
        conn = get_db()
        try:
            rad = konto.vantande_inlogg(conn, webb)
        finally:
            conn.close()
        ctx = {"rad": rad, "kod": kod, "fel": fel, "lank": lank, "skola": _skola()}
        html = render_template("inlogg_steg2.html", ctx)
        return Response(html, status_code=status, media_type="text/html",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

    def _inloggad_svar(conn, rad, request, kom_ihag=None, lita_pa=False, befintlig_betrodd=None):
        """Steg två är klart: skapa sessionen och gå vidare. Kontot som inte är aktiverat fortsätter till
        reservadressen."""
        from . import konto
        anv = conn.execute("SELECT id, aktiverad_at FROM anvandare WHERE id = ?", (rad["anvandare_id"],)).fetchone()
        lang = bool(rad["kom_ihag"]) if kom_ihag is None and "kom_ihag" in rad.keys() else bool(kom_ihag)
        ny_betrodd = None
        # En avslutad inloggning stänger genvägen, även när koden användes.
        with conn:
            conn.execute("UPDATE anvandare SET forsta_inlogg_utan_kod_till = NULL, forsta_inlogg_hash = NULL WHERE id = ?",
                         (anv["id"],))
            if lita_pa and not befintlig_betrodd:
                ny_betrodd = konto.skapa_betrodd_webblasare(conn, anv["id"])
        sid = _inlogga_anvandare(conn, anv, request, kom_ihag=lang)
        saker = os.environ.get("DIARIUM_HTTPS", "") == "1"
        resp = Response(status_code=303, headers={"Location": _efter_inlogg(request) if anv["aktiverad_at"] else "/epost-verifiera"})
        if anv["aktiverad_at"]:
            resp.delete_cookie("efter_inlogg", path="/")
        _satt_sessionskakor(resp, sid, saker, kom_ihag=lang)
        if befintlig_betrodd:
            _satt_betrodd_kaka(resp, befintlig_betrodd, saker)
        elif ny_betrodd:
            _satt_betrodd_kaka(resp, ny_betrodd, saker)
        resp.delete_cookie("inlogg2", path="/inlogg")
        resp.delete_cookie("forsta_inlogg", path="/inlogg")
        return resp

    @app.get("/inlogg/kod")
    async def inlogg_kod(request: Request):
        return _steg2_sida(request, request.cookies.get("inlogg2"))

    @app.post("/inlogg/kod")
    async def inlogg_kod_post(request: Request):
        """Koden ur mejlet. Fel räknas per steg (tio) och per adress (spärren)."""
        from . import konto
        from .auth import SPARR
        webb = request.cookies.get("inlogg2")
        adress = request.client.host if request.client else "okänd"
        kvar = SPARR.spärrad(adress)
        if kvar:
            return _steg2_sida(request, webb, fel=f"För många felaktiga försök. Vänta {max(1, kvar // 60)} minuter.",
                               status=429)
        form = await request.form()
        kod = "".join(c for c in str(form.get("kod", "")) if c.isdigit())
        conn = get_db()
        try:
            rad = konto.vantande_inlogg(conn, webb)
            if rad is None:
                return _steg2_sida(request, webb, status=410)
            with conn:
                ratt = konto.prova_inlogg(conn, rad, kod=kod)
            if not ratt:
                SPARR.misslyckad(adress)
                return _steg2_sida(request, webb, fel="Koden stämmer inte. Kontrollera siffrorna och försök igen.",
                                   status=401)
            lita_pa = bool(form.get("lita_pa")) if "lita_pa_synlig" in form else bool(rad["lita_pa"])
            return _inloggad_svar(conn, rad, request, kom_ihag=bool(rad["kom_ihag"]), lita_pa=lita_pa)
        finally:
            conn.close()

    @app.post("/inlogg/kod/ny")
    async def inlogg_kod_ny(request: Request):
        """Ett nytt mejl. Högst fem i timmen per konto, så att ingen kan översvämma inkorgen."""
        from . import konto
        webb = request.cookies.get("inlogg2")
        conn = get_db()
        try:
            rad = konto.vantande_inlogg(conn, webb)
            if rad is None:
                return _steg2_sida(request, webb, status=410)
            timme = konto.st_format(konto.nu() - timedelta(hours=1))
            if conn.execute("SELECT COUNT(*) FROM inlogg_steg2 WHERE anvandare_id = ? AND skapad_at > ?",
                            (rad["anvandare_id"], timme)).fetchone()[0] >= 5:
                return _steg2_sida(request, webb, fel="Du har fått många mejl den senaste timmen. Använd det senaste, "
                                                      "eller vänta en stund.", status=429)
            if konto.for_manga_fel_koder(conn, rad["anvandare_id"]):
                return _steg2_sida(request, webb, fel="För många fel koder den senaste timmen. Vänta en stund.",
                                   status=429)
            anv = conn.execute("SELECT id, namn, epost FROM anvandare WHERE id = ?", (rad["anvandare_id"],)).fetchone()
            with konto.utkorg() as ut, conn:
                ny_webb, kod = konto.starta_inlogg(conn, anv, kom_ihag=bool(rad["kom_ihag"]), lita_pa=bool(rad["lita_pa"]))
        finally:
            conn.close()
        if not await ut.skicka():
            return _steg2_sida(request, webb, fel="Mejlet kunde inte skickas just nu. Försök igen om en stund.", status=502)
        return _steg2_svar(request, ny_webb, kod)

    @app.get("/inlogg/lank/{varde}")
    async def inlogg_lank(request: Request, varde: str):
        """Länken ur mejlet visar bara en knapp. E-postprogram som provöppnar länkar loggar inte in någon."""
        return _steg2_sida(request, request.cookies.get("inlogg2"), lank=varde)

    @app.post("/inlogg/lank/{varde}")
    async def inlogg_lank_post(request: Request, varde: str):
        """Länken gäller bara i webbläsaren där lösenordet skrevs (kakan), annars kunde den som läser
        mejlet logga in utan lösenordet."""
        from . import konto
        webb = request.cookies.get("inlogg2")
        form = await request.form()
        conn = get_db()
        try:
            rad = konto.vantande_inlogg(conn, webb)
            if rad is not None:
                with conn:
                    ratt = konto.prova_inlogg(conn, rad, lank=varde)
                if ratt:
                    lita_pa = bool(form.get("lita_pa")) if "lita_pa_synlig" in form else bool(rad["lita_pa"])
                    return _inloggad_svar(conn, rad, request, kom_ihag=bool(rad["kom_ihag"]), lita_pa=lita_pa)
        finally:
            conn.close()
        return _steg2_sida(request, None, status=410, lank=varde)

    @app.post("/inlogg")
    async def inlogg_post(request: Request):
        form = await request.form()
        token = form.get("token", "")
        kom_ihag = bool(form.get("kom_ihag"))
        lita_pa = bool(form.get("lita_pa"))

        def fel(text, status):
            html = render_template("inlogg.html", {
                "fel": text, "skola": _skola(),
                "epost": str(form.get("epost", "")).strip()[:200],
                "kom_ihag": kom_ihag, "lita_pa": lita_pa,
            })
            return Response(html, status_code=status, media_type="text/html")

        from . import konto as konto_mod
        from .auth import SPARR
        epost = str(form.get("epost", "")).strip()
        losenord = str(form.get("losenord", "")).strip()
        if epost and losenord and not token:
            # Mänskliga vägen: e-post + lösenord (användarens regelverk 2026-10-12). Koden är maskinens väg.
            adress = request.client.host if request.client else "okänd"
            kvar = SPARR.spärrad(adress)
            if kvar:
                return fel(f"För många felaktiga försök. Vänta {max(1, kvar // 60)} minuter och försök igen.", 429)
            conn = get_db()
            try:
                rad = conn.execute("SELECT id, namn, epost, roll, aktiv, losen_hash, aktiverad_at FROM anvandare "
                                   "WHERE lower(epost) = ? AND aktiv = 1", (konto_mod.norm_epost(epost),)).fetchone()
                if not rad or not rad["losen_hash"] or not konto_mod.stammer_losenord(losenord, rad["losen_hash"]):
                    if SPARR.misslyckad(adress):
                        from .db import logg
                        with conn:
                            logg(conn, "SYSTEM", "INLOGG_SPARRAD", kanal="webb", efter=json.dumps({"adress": adress}))
                    return fel("E-postadressen eller lösenordet stämmer inte.", 401)
                # Betrodd webbläsare för just det här kontot (beslut av användaren 2026-12-17): hoppa över steg 2 och
                # förnya 400-dagarskakan. Rätt lösenord krävs fortfarande.
                betrodd = request.cookies.get("betrodd_webb")
                if konto_mod.ar_betrodd_webblasare(conn, rad["id"], betrodd):
                    from .db import logg
                    with conn:
                        logg(conn, "ANVANDARE", "INLOGG_BETRODD_WEBBLASARE", tabell="anvandare", rad_id=rad["id"],
                             kanal="webb", aktor_id=str(rad["id"]))
                    return _inloggad_svar(conn, {"anvandare_id": rad["id"]}, request, kom_ihag=kom_ihag,
                                          befintlig_betrodd=betrodd)
                # Första inloggningen strax efter aktiveringslänken: adressen är redan visad, så koden till samma
                # adress behövs inte (användaren 2026-11-16, alternativ A). Bara en gång, se konto.ta_forsta_inlogg.
                if konto_mod.ta_forsta_inlogg(conn, rad["id"], request.cookies.get("forsta_inlogg")):
                    from .db import logg
                    with conn:
                        logg(conn, "ANVANDARE", "INLOGG_UTAN_KOD", tabell="anvandare", rad_id=rad["id"],
                             kanal="webb", aktor_id=str(rad["id"]))
                    return _inloggad_svar(conn, {"anvandare_id": rad["id"]}, request, kom_ihag=kom_ihag, lita_pa=lita_pa)
                # Rätt lösenord räcker inte: steg två är en kod eller länk i mejlet (IMY, användaren 2026-10-15).
                from . import epost as epost_mod
                if not epost_mod.installd() and not demolage():
                    return fel("Koden kan inte mejlas: ingen e-postserver är inställd. Kontakta systemadministratören.",
                               503)
                if konto_mod.for_manga_fel_koder(conn, rad["id"]):
                    return fel("För många fel koder den senaste timmen. Vänta en stund och försök igen.", 429)
                with konto_mod.utkorg() as ut, conn:
                    webb, kod = konto_mod.starta_inlogg(conn, rad, kom_ihag=kom_ihag, lita_pa=lita_pa)
                    from .db import logg
                    logg(conn, "ANVANDARE", "INLOGG_STEG2", tabell="anvandare", rad_id=rad["id"], kanal="webb",
                         aktor_id=str(rad["id"]))
            finally:
                conn.close()
            if not await ut.skicka():
                return fel("Mejlet kunde inte skickas just nu. Försök igen om en stund.", 502)
            return _steg2_svar(request, webb, kod)

        if not token:
            return fel("Skriv din e-postadress och ditt lösenord.", 400)

        from .auth import fran_kod, kod_fel, kod_sparrad
        adress = request.client.host if request.client else "okänd"
        kvar = kod_sparrad(adress)
        if kvar:
            return fel(f"För många felaktiga försök. Vänta {max(1, kvar // 60)} minuter och försök igen. "
                       "Har du glömt koden? Kontakta systemadministratören.", 429)
        conn = get_db()
        try:
            row = fran_kod(conn, token)
            if not row:
                if kod_fel(adress):
                    from .db import logg
                    with conn:
                        logg(conn, "SYSTEM", "INLOGG_SPARRAD", kanal="webb", efter=json.dumps({"adress": adress}))
                return fel("Koden stämmer inte. Kontrollera koden och försök igen. "
                           "Har du glömt koden? Kontakta systemadministratören.", 401)
            sid = _inlogga_anvandare(conn, row, request)
        finally:
            conn.close()

        import secrets
        saker = os.environ.get("DIARIUM_HTTPS", "") == "1"
        resp = Response(status_code=303, headers={"Location": _efter_inlogg(request)})
        resp.delete_cookie("efter_inlogg", path="/")
        resp.set_cookie("token", sid, httponly=True, samesite="strict", secure=saker)
        resp.set_cookie("csrf", secrets.token_urlsafe(), httponly=False, samesite="strict", secure=saker)
        return resp

    @app.post("/inlogg/demo")
    async def inlogg_demo(request: Request):
        """Snabbinloggning i demoläge: logga in som vald användare med ett klick."""
        if os.environ.get("DIARIUM_DEMO") != "1":
            raise HTTPException(404, "Demoinloggning är inte aktiverad.")
        form = await request.form()
        anv_id = str(form.get("anvandare_id", "")).strip()
        if not anv_id.isdecimal():
            raise HTTPException(400, "Ogiltigt användar-id.")
        conn = get_db()
        try:
            # Riktiga konton (med e-post) loggar bara in med lösenord och kod, även i demon (2026-10-15).
            rad = conn.execute("SELECT id, namn, roll, aktiv FROM anvandare WHERE id = ? AND epost IS NULL",
                               (int(anv_id),)).fetchone()
            row = dict(rad) if rad else None
            if not row or not row.get("aktiv"):
                raise HTTPException(400, "Demokontot finns inte eller är inaktivt.")
            from .auth import anvandarens_roller, demo_sparrad
            if demo_sparrad(None, anvandarens_roller(conn, row["id"], row["roll"])):
                raise HTTPException(403, "Systemadministratören går inte att prova i den öppna demon.")
            sid = _inlogga_anvandare(conn, row, request)
        finally:
            conn.close()

        import secrets
        saker = os.environ.get("DIARIUM_HTTPS", "") == "1"
        resp = Response(status_code=303, headers={"Location": _efter_inlogg(request)})
        resp.delete_cookie("efter_inlogg", path="/")
        resp.set_cookie("token", sid, httponly=True, samesite="strict", secure=saker)
        resp.set_cookie("csrf", secrets.token_urlsafe(), httponly=False, samesite="strict", secure=saker)
        return resp

    @app.get("/loggut")
    async def loggut(request: Request):
        from .auth import avsluta
        user = get_user(request)
        conn = get_db()
        try:
            avsluta(conn, request.cookies.get("token"))
            if user:
                from . import chatt as _chatt
                from .db import logg
                _chatt.pagaende_rensa_inlogg(user.get("inlogg"), anvandare_id=user["id"])
                with conn:
                    logg(conn, "ANVANDARE", "UTLOGG", tabell="anvandare", rad_id=user["id"], kanal="webb",
                         aktor_id=str(user["id"]))
        finally:
            conn.close()
        resp = Response(status_code=303, headers={"Location": "/inlogg"})
        resp.delete_cookie("token")
        resp.delete_cookie("csrf")
        return resp




    # --- Steg 3: engångslänk, glömt lösenord och bekräftelse av e-postadresserna (användarens regelverk 2026-10-12).

    def _skola():
        """Skolans namn på kontosidorna, så att personen känner igen avsändaren (användaren 2026-10-15).
        Läser utan att låsa: sidan visas ibland mitt i en transaktion."""
        from .epost import sparad
        return sparad("huvudman_namn")

    def _konto_sida(request, namn, ctx, status=200, egna_rubriker=False):
        """Sidan för länken. Egna rubriker: ingen cache och ingen referrer, inga tredje part (spec 11)."""
        ctx.setdefault("portal_pa", False)
        ctx.setdefault("skola", _skola())
        html = render_template(namn, ctx)
        headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"} if egna_rubriker else {}
        return Response(html, status_code=status, media_type="text/html", headers=headers)

    @app.get("/aktivering/{varde}")
    async def aktivering(request: Request, varde: str):
        """Sidan med knappen. Att öppna länken gör ingenting och rör inte den, så att e-postprogram
        som provöppnar länkar inte förbrukar den (spec 11). Ingen databas här."""
        return _konto_sida(request, "aktivering.html", {"varde": varde}, egna_rubriker=True)

    @app.post("/aktivering/{varde}")
    async def aktivering_bekrafta(request: Request, varde: str):
        """Först här händer något: knappen är klickad (användarens regelverk 2026-10-12)."""
        from . import konto
        conn = get_db()
        try:
            rad = konto.hitta_lank(conn, varde)
            if rad is None:
                return _konto_sida(request, "aktivering.html",
                                   {"varde": varde, "fel": "Länken gäller inte längre. Be om en ny."}, 410, True)
            ctx = {"varde": varde}
            anvand = _konto_sida(request, "aktivering.html",
                                 {"varde": varde, "fel": "Länken gäller inte längre. Be om en ny."}, 410, True)
            with conn:
                if rad["gjord_for"] == "LOSEN":
                    ctx["losenord"] = konto.visa_losenord(conn, rad)
                    if ctx["losenord"] is None:
                        return anvand
                    ctx["epost"] = rad["epost"]  # för inloggningen som kommer härnäst
                    kaka = konto.forsta_inlogg_kaka(conn, rad["anvandare_id"])
                    svar = _konto_sida(request, "aktivering.html", ctx, 200, True)
                    if kaka:
                        # Genvägen förbi koden gäller bara i den här webbläsaren (användaren 2026-11-18, konto_spec).
                        svar.set_cookie("forsta_inlogg", kaka, httponly=True, samesite="lax", path="/inlogg",
                                        secure=os.environ.get("DIARIUM_HTTPS", "") == "1",
                                        max_age=konto.FORSTA_INLOGG_MINUTER * 60)
                    return svar
                if not konto.forbrauka(conn, rad):
                    return anvand
                konto.verifiera(conn, rad["anvandare_id"], rad["gjord_for"])
            ctx["klar"] = True
            ctx["aktiverad"] = bool(conn.execute("SELECT aktiverad_at FROM anvandare WHERE id = ?",
                                                 (rad["anvandare_id"],)).fetchone()[0])
            ctx["text"] = ("Inloggningsadressen är bekräftad." if rad["gjord_for"] == "INLOGGNING"
                           else "Reservadressen är bekräftad.")
            return _konto_sida(request, "aktivering.html", ctx, 200, True)
        finally:
            conn.close()

    @app.get("/glomt")
    async def glomt(request: Request):
        """Formuläret för den som glömt lösenordet (användarens regelverk 2026-10-12, spec 8)."""
        return _konto_sida(request, "glomt.html", {})

    @app.post("/glomt")
    async def glomt_post(request: Request):
        """Börja om för en vanlig användare. Svaret är alltid detsamma, så att ingen kan lista
        vilka adresser som finns i diariet (spec 8)."""
        from . import konto
        from .auth import SPARR
        # Egen räknare: glömt-formuläret prövar ingen hemlighet och ska inte spärra inloggningen för alla bakom samma
        # adress (säkerhetsgranskningen pass 03).
        adress = "glomt:" + (request.client.host if request.client else "okänd")
        kvar = SPARR.spärrad(adress)
        if kvar:
            return _konto_sida(request, "glomt.html",
                               {"fel": f"För många försök. Vänta {max(1, kvar // 60)} minuter och försök igen."},
                               429)
        form = await request.form()
        epost = konto.norm_epost(str(form.get("epost", "")))
        if epost:
            conn = get_db()
            try:
                rad = conn.execute("SELECT id FROM anvandare WHERE lower(epost) = ? AND aktiv = 1"
                                   " AND roll NOT IN ('ADMIN','SYSADMIN')", (epost,)).fetchone()
                # Varje försök räknas, finns adressen eller inte. Annars avslöjade spärren vilka adresser som finns
                # (slutgranskningen 2026-10-17). Det begränsar också hur många mejl någon kan skicka till en adress.
                SPARR.misslyckad(adress)
                if rad:
                    with konto.utkorg() as ut, conn:
                        konto.glomt_lank(conn, rad["id"])
                    await ut.skicka()  # samma svar oavsett, så att ingen kan lista adresser
            finally:
                conn.close()
        return _konto_sida(request, "glomt.html", {"info": "Om adressen finns får den ett mejl med en engångslänk."})

    def _verifiera_sida(request, user, kod=None, fel=None, status=200, omdirigera=False):
        """Bekräftelsesidan: bara nästa steg syns (användarens regelverk 2026-10-12)."""
        conn = get_db()
        try:
            anv = conn.execute("SELECT id, namn, epost, aterhall_epost, epost_verifierad_at,"
                               " aterhall_verifierad_at FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
            steg = 1 if not anv["epost_verifierad_at"] else (2 if not anv["aterhall_verifierad_at"] else 3)
            # Finns en aktuell kod för steget? Då visas kodrutan, och "skicka" blir "skicka en ny".
            from . import konto
            vilken = "INLOGGNING" if steg == 1 else "ATERHALL"
            senaste = konto.senaste_kod(conn, anv["id"], vilken)
            skickad = senaste["epost"] if senaste is not None and konto.ar_aktuell(senaste) else None
        finally:
            conn.close()
        if steg == 3 and omdirigera:
            raise HTTPException(303, None, headers={"Location": "/"})
        html = render_template("verifiera_epost.html", {"active": "konto", "user": user, "anv": anv, "steg": steg,
                                                        "kod": kod, "fel": fel, "skickad": skickad, "skola": _skola(),
                                                        "csrf": request.cookies.get("csrf")})
        return Response(html, status_code=status, media_type="text/html")

    @app.get("/epost-verifiera")
    async def epost_verifiera(request: Request):
        """Resan med e-post och lösenord: bara nästa steg syns (användarens regelverk 2026-10-12)."""
        user = require_user(request)
        return _verifiera_sida(request, user, omdirigera=True)

    @app.post("/epost-verifiera/skicka")
    async def epost_verifiera_skicka(request: Request):
        """Kod och länk till en av adresserna, i samma mejl. Utan e-postserver visas koden här (demo)."""
        from . import konto
        user = require_user(request)
        form = await request.form()
        vilken = str(form.get("vilken") or "")
        if vilken not in ("INLOGGNING", "ATERHALL"):
            raise HTTPException(400, "Ogiltig adresstyp.")
        conn = get_db()
        try:
            with konto.utkorg() as ut, conn:
                if vilken == "ATERHALL":
                    try:
                        konto.satt_aterhall(conn, user["id"], str(form.get("aterhall_epost") or ""))
                    except ValueError as e:
                        raise HTTPException(400, str(e), headers={"X-Fel-Falt": "aterhall_epost"})
                anv = conn.execute("SELECT id, namn, epost, aterhall_epost FROM anvandare WHERE id = ?",
                                   (user["id"],)).fetchone()
                if not anv["epost" if vilken == "INLOGGNING" else "aterhall_epost"]:
                    raise HTTPException(400, "Kontot har ingen sådan adress att bekräfta.")
                kod = konto.skicka_verifiering(conn, anv, vilken)
            if not await ut.skicka():
                return _verifiera_sida(request, user, status=502, fel="Mejlet kunde inte skickas just nu. Försök igen om en stund.")
            if kod is None:
                return _verifiera_sida(request, user, status=429,
                                       fel="För många länkar under det senaste dygnet. Försök igen i morgon.")
            # Koden visas bara utan e-postserver (demo). Annars bevisar bara mejlet att adressen är din.
            from . import epost
            return _verifiera_sida(request, user, kod=kod if demolage() and not epost.installd() else None)
        finally:
            conn.close()

    @app.post("/epost-verifiera/kod")
    async def epost_verifiera_kod(request: Request):
        """Koden från mailet. Fel kod ger 400, tio fel dödar koden (användarens regelverk 2026-10-12)."""
        from . import konto
        user = require_user(request)
        form = await request.form()
        vilken = str(form.get("vilken") or "")
        if vilken not in ("INLOGGNING", "ATERHALL"):
            raise HTTPException(400, "Ogiltig adresstyp.")
        kod = str(form.get("kod") or "").strip()
        conn = get_db()
        try:
            with conn:
                rad = konto.senaste_kod(conn, user["id"], vilken)
                if rad is not None and int(rad["forsoek"] or 0) >= konto.MAX_FORSOEK:
                    status, budskap = 400, "Koden är låst efter tio försök. Skicka en ny kod."
                elif konto.prova_kod(conn, user["id"], vilken, kod):
                    status, budskap = 200, None
                else:
                    status, budskap = 400, "Koden stämmer inte."
            return _verifiera_sida(request, user, fel=budskap, status=status, omdirigera=True)
        finally:
            conn.close()

    # 16 utvalda teman visas direkt i väljaren, och övriga 30 i utfällbara "Fler teman" (beslut av användaren 2026-12-03).
    from .chatt_installningar import VALDA_TEMAN

    _SV_SORT = str.maketrans({"å": "z1", "ä": "z2", "ö": "z3"})

    def _dela_teman(alla, aktiva=()):
        per_id = {t["id"]: t for t in alla}
        utvalda = [per_id[tid] for tid in VALDA_TEMAN if tid in per_id]
        utvalda_set = {t["id"] for t in utvalda}
        ovriga = sorted(
            (t for t in alla if t["id"] not in utvalda_set),
            key=lambda t: t["namn"].casefold().translate(_SV_SORT),
        )
        ovriga_ids = {t["id"] for t in ovriga}
        ovriga_oppen = any(x in ovriga_ids for x in aktiva if x)
        return utvalda, ovriga, ovriga_oppen

    def _dag1_checklista(conn, user, sd_akt=None):
        """5-stegs 'Dag 1 — Kom igång'-checklista för ADMIN/SYSADMIN härledd ur verkligt tillstånd (P4-EXT-01)."""
        row = conn.execute("SELECT dag1_dold FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
        dold = bool(row and row["dag1_dold"])
        inst = {r["nyckel"]: (r["varde"] or "").strip() for r in conn.execute("SELECT nyckel, varde FROM installning")}
        from . import delegation as _del, epost as _ep, ihp as _ihp, kallor as _kl, styrdokument as _sd
        steg1_saknas = [(k, namn) for k, namn in (("huvudman_namn", "huvudmans namn"), ("huvudman_orgnr", "organisationsnummer"),
                                                  ("huvudman_epost", "e-postadress")) if not inst.get(k)]
        steg1_klar = not steg1_saknas
        steg1_lank = f"/installningar#{steg1_saknas[0][0]}" if steg1_saknas else "/installningar#grupp-skolan"
        steg2_saknas = []
        if not inst.get("eht_anmal_doman"):
            steg2_saknas.append("skolans e-postdomän för Personalingången")
        har_intag = bool(_ep.installd() or _ep.imap_konto() or _kl.mappar(conn))
        if not har_intag:
            steg2_saknas.append("e-postserver (SMTP/IMAP) eller inlämningsmapp")
        steg2_klar = not steg2_saknas
        steg2_lank = ("/installningar#eht_anmal_doman" if not inst.get("eht_anmal_doman")
                      else ("/installningar#epost" if not har_intag else "/installningar#kallor"))
        aktiva_anv = conn.execute("SELECT COUNT(*) FROM anvandare WHERE aktiv = 1").fetchone()[0]
        har_delegation = _del.galler(conn) is not None or _del.vantande(conn) is not None
        steg3_saknas = []
        if aktiva_anv < 2:
            steg3_saknas.append("minst 2 aktiva användare")
        if not har_delegation:
            steg3_saknas.append("styrelsens delegationsbeslut")
        steg3_klar = not steg3_saknas
        steg3_lank = ("/installningar#anvandare-sektion" if aktiva_anv < 2
                      else ("/installningar#vem-far-besluta" if not har_delegation else "/installningar#anvandare-sektion"))
        _ihp.forbered(conn)
        steg4_klar = _ihp.gallande(conn) is not None
        if sd_akt is None:
            sd_akt, _ = _sd.aktuella(conn)
        oblig_saknas = sum(1 for d in sd_akt if d["kod"] == "SAKNAS" and not d.get("vid_behov"))
        steg5_klar = oblig_saknas == 0
        steg = [
            {"nr": 1, "nyckel": "huvudman", "titel": "Skolan och kontaktuppgifter",
             "text": "Fyll i huvudmans namn, organisationsnummer och e-postadress." if steg1_klar
                     else f"Saknas: {', '.join(n for _, n in steg1_saknas)}.",
             "lank": steg1_lank, "klar": steg1_klar},
            {"nr": 2, "nyckel": "intag", "titel": "E-post och Personalingång",
             "text": "E-postdomän för Personalingång och e-post eller inlämningsmapp är inställda." if steg2_klar
                     else f"Saknas: {', '.join(steg2_saknas)}. (Inlämningsmappar behövs inte om ni använder e-post eller registrerar manuellt.)",
             "lank": steg2_lank, "klar": steg2_klar},
            {"nr": 3, "nyckel": "anvandare", "titel": "Användare och beslutsrätt",
             "text": "Kollegor och styrelsens delegationsbeslut (Vem får besluta?) är på plats." if steg3_klar
                     else f"Saknas: {', '.join(steg3_saknas)}.",
             "lank": steg3_lank, "klar": steg3_klar},
            {"nr": 4, "nyckel": "ihp", "titel": "Informationshanteringsplan (IHP)",
             "text": "Gå igenom bevarandetiderna och låt styrelsen fastställa planen (eller aktivera er egen fastställda plan).",
             "lank": "/installningar/ihp", "klar": steg4_klar},
            {"nr": 5, "nyckel": "styrdokument", "titel": "Grundläggande styrdokument",
             "text": "Alla obligatoriska 2027-dokument är registrerade." if steg5_klar
                     else f"Saknas: {oblig_saknas} obligatoriska 2027-dokument.",
             "lank": "/installningar/styrdokument", "klar": steg5_klar},
        ]
        klara = sum(1 for s in steg if s["klar"])
        return {"dold": dold, "steg": steg, "klara": klara, "totalt": len(steg), "alla_klara": klara == len(steg)}

    @app.get("/mitt-konto")
    async def mitt_konto(request: Request):
        """Användarens egna inställningar: tema, datumformat och logga ut överallt."""
        from . import tur
        user = require_user(request)
        conn = get_db()
        try:
            import os
            from .katalog import CONTENT_DIR
            with open(os.path.join(CONTENT_DIR, "teman.json"), encoding="utf-8") as fh:
                teman = json.load(fh)
            # Hämta användarens spara val
            row = conn.execute("SELECT tema, rorelse, datumformat, dag1_dold, epost, epost_ny, epost_paminn, epost_vecka, epost_valt, epost_sorter, "
                               "losen_hash IS NOT NULL AS har_losen FROM anvandare WHERE id = ?",
                               (user["id"],)).fetchone()
            from . import epost as _epost
            from . import epostnotis as _en
            valda = _en.valda_sorter({**user, "epost_sorter": row["epost_sorter"]})
            # E7: mejlen om nya saker är på för den som inte själv har valt.
            notiser = {"ny": bool(row["epost_ny"]) or not row["epost_valt"], "paminn": bool(row["epost_paminn"]),
                       "vecka": bool(row["epost_vecka"]),
                       "adress": row["epost"] or "", "server": _epost.installd(), "visas": user["roll"] != "REVISOR",
                       "sorter": [(k, _en.SORTER[k], k in valda) for k in _en.sorter_for_roll(user["roll"], user.get("sysadmin"))]}
            valt_tema = row["tema"] or ""
            vald_rorelse = row["rorelse"] or ""
            valt_datumformat = row["datumformat"] or df.STANDARD
            dag1_dold = bool(row["dag1_dold"])
            from . import semesterlage as _semesterlage
            from . import konto as _konto
            semester = _semesterlage.status_for(conn, user["id"])
            semester_visas = user.get("rollkod", user["roll"]) in _semesterlage.FRANVARO_ROLLER
            semester_kandidater = _semesterlage.kandidater(conn, user["id"]) if semester_visas else []
            betrodda_webblasare = _konto.antal_betrodda_webblasare(conn, user["id"])
            idag_iso = datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d")
        finally:
            conn.close()
        utvalda_teman, fler_teman, fler_teman_oppen = _dela_teman(teman["teman"], aktiva=(valt_tema,))
        html = render_template("mitt_konto.html", {
            "active": "konto",
            "user": user,
            "teman": utvalda_teman,
            "fler_teman": fler_teman,
            "fler_teman_oppen": fler_teman_oppen,
            "valt_tema": valt_tema,
            "vald_rorelse": vald_rorelse,
            "dag1_dold": dag1_dold,
            "tur_roll": tur.ROLL_NAMN[tur.roll_for(user)],
            "tur_roll_fras": tur.roll_fras(tur.roll_for(user)),
            "notiser": notiser, "ai_visning": _assistent.visning(),
            "valt_datumformat": valt_datumformat,
            "datumformater": df.FORMAT,
            "har_losen": bool(row["har_losen"]),
            "betrodda_webblasare": betrodda_webblasare,
            "semester": semester,
            "semester_visas": semester_visas,
            "semester_kandidater": semester_kandidater,
            "idag": idag_iso,
        })
        return Response(html, media_type="text/html")

    @app.get("/sa-arbetar-vi")
    async def sa_arbetar_vi(request: Request):
        from .guide import FASER, FLODEN
        user = require_user(request)
        html = render_template("sa_arbetar_vi.html", {"active": "hjalp", "user": user, "faser": FASER, "floden": FLODEN})
        return Response(html, media_type="text/html")

    def _bladdra_params(request):
        qp = request.query_params
        process = qp.get("process", "")[:10]
        ar = qp.get("ar", "")
        ar = ar if ar.isdecimal() and len(ar) == 4 else ""
        taggar = [t[:60] for t in qp.getlist("tagg")][:5]
        return process, ar, taggar, qp.get("q", "")[:100]

    def _bladdra_lank(bas, process="", ar="", taggar=(), q=""):
        from urllib.parse import urlencode
        par = [("process", process), ("ar", ar), *(("tagg", t) for t in taggar), ("q", q)]
        s = urlencode([(k, v) for k, v in par if v])
        return bas + ("?" + s if s else "")

    def _bladdra_sida(request, user, publik):
        from . import bladdra
        process, ar, taggar, q = _bladdra_params(request)
        conn = get_db()
        try:
            if publik and not bladdra.portal_pa(conn):
                raise HTTPException(404, "Det öppna diariet är inte påslaget.")
            trad = bladdra.trad(conn, publik=publik, process=process, ar=ar, taggar=taggar, q=q)
            portal = bladdra.portal_pa(conn)
            pnamn = next((p["namn"] for p in trad["processer"] if p["kod"] == process), process)
            if publik:
                r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'").fetchone()
                huvudman = r[0] if r else ""
            else:
                huvudman = ""
        finally:
            conn.close()
        bas = "/oppet" if publik else "/bladdra"
        lank = lambda **k: _bladdra_lank(bas, **{"process": process, "ar": ar, "taggar": taggar, "q": q, **k})  # noqa: E731
        html = render_template("bladdra.html", {
            "active": "bladdra", "user": user, "publik": publik, "oppet": publik, "bas": bas, "trad": trad, "process": process,
            "process_namn": pnamn, "ar": ar, "taggar": taggar, "q": q, "lank": lank, "huvudman": huvudman, "portal": portal,
            "vaxla_tagg": lambda t: lank(taggar=[x for x in taggar if x != t] if t in taggar else [*taggar, t]),
        })
        return Response(html, media_type="text/html")

    @app.get("/bladdra")
    async def bladdra_sida(request: Request):
        """Bläddra i diariet: process, år, ärenden och handlingar, med taggar som filter (användaren 2026-10-10)."""
        user = require_user(request)  # även revisorn: att bläddra är grunden i granskningen (användaren 2026-10-11)
        return _bladdra_sida(request, user, False)

    @app.get("/oppet")
    async def oppet_sida(request: Request):
        """Det öppna diariet: utan inloggning, bara det som är säkert att visa (se bladdra.py)."""
        return _bladdra_sida(request, get_user(request), True)

    @app.get("/oppet/handlingar/{id}")
    async def oppet_handling(request: Request, id: int):
        from . import bladdra
        conn = get_db()
        try:
            if not bladdra.portal_pa(conn):
                raise HTTPException(404, "Det öppna diariet är inte påslaget.")
            h = bladdra.publik_handling(conn, id)
        finally:
            conn.close()
        if not h:
            raise HTTPException(404, "Handlingen finns inte i det öppna diariet. Du kan begära att få ta del av den.")
        html = render_template("oppet_handling.html", {"active": "bladdra", "user": get_user(request), "h": h, "oppet": True})
        return Response(html, media_type="text/html")

    # Begär ut handlingar från det öppna diariet (användaren 2026-10-10). Utan inloggning, och utan att personen
    # behöver säga vem den är (TF 2 kap. 18 §). Begäran registreras som vilken begäran som helst och prövas av skolan.

    def _begar_mall(request, conn, handling=None, arende=None, fel=None, falt=None, varden=None):
        from .service import ONSKAD_FORMER
        from . import bladdra
        portal = bladdra.portal_pa(conn)
        h = bladdra.publik_handling(conn, int(handling)) if portal and str(handling or "").isdecimal() else None
        a = bladdra.publik_arende(conn, int(arende)) if portal and str(arende or "").isdecimal() else None
        if h:
            text = f"Jag vill ta del av handling {h['diarienr']} ({h['beskrivning']}) i sin helhet."
        elif a:
            text = f"Jag vill ta del av handlingarna i ärende {a['arende_nr']} ({a['rubrik']})."
        else:
            text = ""
        v = {"text": text, "onskad_form": "EPOST", "namn": "", "kontakt": "",
             "myndighet": False, "extern_ref": "", "lagstod": "", **(varden or {})}
        return render_template("oppet_begar.html", {
            "active": "bladdra" if portal else "hjalp", "user": get_user(request), "oppet": portal,
            "portal": portal, "h": h, "a": a, "v": v, "former": ONSKAD_FORMER, "fel": fel, "fel_falt": falt})

    @app.get("/oppet/begar")
    async def oppet_begar(request: Request, handling: str = "", arende: str = ""):
        from . import porten
        conn = get_db()
        try:
            if (stopp := porten.stoppa(conn, request)):
                return stopp
            html = _begar_mall(request, conn, handling, arende)
        finally:
            conn.close()
        return Response(html, media_type="text/html", headers={"X-Robots-Tag": "noindex"})

    @app.post("/oppet/begar")
    async def oppet_begar_skicka(request: Request):
        import time
        from . import bladdra
        from .service import ONSKAD_FORMER, begaran_skapa, _epost_adress
        form = await request.form()
        v = {k: " ".join(str(form.get(k) or "").split()) if k != "text" else str(form.get(k) or "").strip()
             for k in ("text", "onskad_form", "namn", "kontakt", "extern_ref", "lagstod")}
        v["myndighet"] = str(form.get("myndighet") or "") == "1"
        handling, arende = str(form.get("handling") or ""), str(form.get("arende") or "")
        conn = get_db()
        try:
            from . import porten
            if (stopp := porten.stoppa(conn, request)):
                return stopp
            portal = bladdra.portal_pa(conn)
            fel = falt = None
            if form.get("webbplats"):  # fältet syns inte för människor; bara robotar fyller i det
                fel, falt = "Begäran kunde inte skickas.", "text"
            elif len(v["text"]) < 10 or len(v["text"]) > 3000:
                fel, falt = "Skriv vilka handlingar du vill ha (minst 10 tecken).", "text"
            elif v["onskad_form"] not in ONSKAD_FORMER:
                fel, falt = "Välj hur du vill få handlingarna.", "onskad_form"
            elif v["myndighet"] and (not v["namn"] or not v["kontakt"]):
                fel = "Ange vilken myndighet du företräder och hur vi når er."
                falt = "namn" if not v["namn"] else "kontakt"
            elif v["onskad_form"] == "EPOST" and not _epost_adress(v["kontakt"]):
                fel, falt = "Skriv din e-postadress, så att skolan kan skicka handlingarna. Vill du vara anonym kan du välja att läsa på plats.", "kontakt"
            elif v["onskad_form"] in ("PAPPER", "REKOMMENDERAT") and len(v["kontakt"]) < 10:
                fel, falt = "Skriv adressen som skolan ska skicka handlingarna till.", "kontakt"
            elif len(v["namn"]) > 200 or len(v["kontakt"]) > 300:
                fel, falt = "Texten är för lång.", "namn" if len(v["namn"]) > 200 else "kontakt"
            elif len(v["extern_ref"]) > 100:
                fel, falt = "Diarienummer eller referens får vara högst 100 tecken.", "extern_ref"
            elif len(v["lagstod"]) > 200:
                fel, falt = "Lagstöd får vara högst 200 tecken.", "lagstod"
            ip = request.client.host if request.client else "?"
            nu = time.time()
            senaste = [t for t in _BEGAR_SENASTE.get(ip, []) if nu - t < 3600]
            if not fel and len(senaste) >= 5:
                fel, falt = "Du har skickat många begäranden på kort tid. Försök igen om en stund, eller ring eller mejla skolan.", "text"
            if fel:
                html = _begar_mall(request, conn, handling, arende, fel, falt, v)
                return Response(html, media_type="text/html", status_code=400,
                                headers={"X-Fel-Falt": falt} if falt else None)
            _BEGAR_SENASTE[ip] = senaste + [nu]
            h = bladdra.publik_handling(conn, int(handling)) if portal and handling.isdecimal() else None
            bid, aid = begaran_skapa(conn, text=v["text"], kanal="WEBB", typ="TF", aktor=("SYSTEM", None),
                                     sokande=v["namn"] or None, kontakt=v["kontakt"] or None,
                                     onskad_form=v["onskad_form"], handling_ids=[h["id"]] if h else None,
                                     myndighet=1 if v["myndighet"] else 0,
                                     extern_ref=v["extern_ref"] or None, lagstod=v["lagstod"] or None)
            b = conn.execute("SELECT b.tidsmal_at, a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id "
                             "WHERE b.id = ?", (bid,)).fetchone()
            s = {r["nyckel"]: (r["varde"] or "").strip() for r in conn.execute(
                "SELECT nyckel, varde FROM installning WHERE nyckel IN ('huvudman_epost', 'huvudman_telefon')")}
            kontakt_skola = ", ".join(x for x in (s.get("huvudman_epost"), s.get("huvudman_telefon")) if x)
            from .service import ONSKAD_FORMER as F
            html = render_template("oppet_begar_klar.html", {
                "active": "bladdra" if portal else "hjalp", "user": get_user(request), "oppet": portal,
                "portal": portal, "arende_nr": b["arende_nr"], "tidsmal": b["tidsmal_at"],
                "form": F[v["onskad_form"]], "onskad_form": v["onskad_form"], "kontakt": v["kontakt"],
                "kontakt_skola": kontakt_skola, "extern_ref": v["extern_ref"]})
        finally:
            conn.close()
        return Response(html, media_type="text/html", headers={"X-Robots-Tag": "noindex"})

    @app.get("/oppet/arenden/{id}")
    async def oppet_arende(request: Request, id: int):
        from . import bladdra
        conn = get_db()
        try:
            if not bladdra.portal_pa(conn):
                raise HTTPException(404, "Det öppna diariet är inte påslaget.")
            a = bladdra.publik_arende(conn, id)
        finally:
            conn.close()
        if not a:
            raise HTTPException(404, "Ärendet finns inte i det öppna diariet. Du kan begära att få ta del av handlingarna.")
        html = render_template("oppet_arende.html", {"active": "bladdra", "user": get_user(request), "a": a, "oppet": True})
        return Response(html, media_type="text/html")

    @app.get("/handlingar/{id}/oppet-kopia")
    async def oppet_kopia_sida(request: Request, id: int):
        """Registratorn läser de svärtade kopiorna som det öppna diariet skulle visa, och godkänner dem
        (säkerhetsgranskningen pass 03, punkt 10)."""
        from . import bladdra
        from .api import require_role
        user = require_role(request, "ADMIN")
        conn = get_db()
        try:
            h = conn.execute("SELECT h.id, h.lopnr, h.beskrivning, h.publik_godkand_at, a.arende_nr "
                             "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = ?", (id,)).fetchone()
            if not h:
                raise HTTPException(404, "Handlingen finns inte.")
            h = dict(h)
            h["diarienr"] = _dnr(h["lopnr"], h["arende_nr"])
            html = render_template("oppet_kopia.html", {
                "active": "handlingar", "user": user, "h": h, "filer": bladdra.publika_filer(conn, id),
                "summa": bladdra.publik_summa(conn, id), "godkand": bladdra.publik_godkand(conn, id),
                "hinder": bladdra.publik_hinder(conn, id)})
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/handlingar/{id}/oppet-kopia/{fil_id}")
    async def oppet_kopia_pdf(request: Request, id: int, fil_id: int):
        """Den svärtade kopian av en fil, för registratorn att läsa innan den godkänns."""
        from . import bladdra
        from .api import require_role
        require_role(request, "ADMIN")
        conn = get_db()
        try:
            data = None
            if fil_id in {f["id"] for f in bladdra.publika_filer(conn, id)}:
                data = bladdra.svart_kopia(conn, fil_id)
            if not data:
                raise HTTPException(404, "Det finns ingen svärtad kopia av filen.")
        finally:
            conn.close()
        return Response(data, media_type="application/pdf", headers={"Cache-Control": "no-store"})

    @app.get("/oppet/filer/{fil_id}")
    async def oppet_fil(request: Request, fil_id: int):
        """En fil i det öppna diariet: bara en PDF som publika_filer släpper fram (maskerad eller utan markering)."""
        from urllib.parse import quote
        from . import bladdra
        conn = get_db()
        try:
            if not bladdra.portal_pa(conn):
                raise HTTPException(404, "Det öppna diariet är inte påslaget.")
            f = conn.execute("SELECT f.handling_id, h.lopnr FROM fil f JOIN handling h ON h.id = f.handling_id "
                             "WHERE f.id = ?", (fil_id,)).fetchone()
            data = None
            if f and bladdra.publik_handling(conn, f["handling_id"]) and \
                    fil_id in {x["id"] for x in bladdra.publika_filer(conn, f["handling_id"])}:
                data = bladdra.publik_pdf(conn, fil_id)  # personuppgifterna svärtade
            if not data:
                raise HTTPException(404, "Filen finns inte i det öppna diariet.")
        finally:
            conn.close()
        namn = f"handling-{f['lopnr'] or fil_id}-{fil_id}.pdf"  # filnamnet kan innehålla ett namn
        return Response(data, media_type="application/pdf", headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(namn)}", "Cache-Control": "no-store",
            "X-Robots-Tag": "noindex"})

    ROLL_HANDBOK = {"EHT": "eht", "HUVUDMAN": "huvudman"}
    # Kuraterade beskrivningar, ikoner och ordning på /hjalp så besökaren ser direkt vad varje sida innehåller.
    _HJALP_META = {
        ("externa", "begara_handlingar"): (1, "begaran", "Hur du begär ut allmänna handlingar, svarstider, avgifter, sekretess och överklagande."),
        ("externa", "vardnadshavare"): (2, "personer", "Vad offentlighetsprincipen betyder för dig och ditt barn, skyddade uppgifter och mejl till skolan."),
        ("externa", "klagomal_och_synpunkter"): (3, "chatt", "Så lämnar du synpunkter eller klagomål till skolan eller huvudmannen, steg för steg."),
        ("externa", "personuppgifter"): (4, "skold", "Hur vi behandlar personuppgifter i diariet, vårt lokala AI-stöd och dina rättigheter enligt GDPR."),
        ("externa", "myndigheter"): (5, "skola", "Kontaktvägar för myndigheter och organisationer, tillsyn, delgivning och elevuppgifter."),
        ("externa", "beskrivning_16e_utkast"): (6, "arkiv", "Vilka allmänna handlingar vi har, hur de hålls ordnade och vilka sekretessregler som gäller."),
        ("handbok", "snabbguide"): (0, "lista_bock", "1-sidig snabbguide för registratorn (Dag 1): morgonrutin, granskning, begäran och akuta fall."),
        ("handbok", "anstallda"): (1, "personer", "För all skolpersonal: allmänna handlingar, Personalingången, sekretess och meddelarfrihet."),
        ("handbok", "admin"): (2, "inkorg", "Översikt för registrator och systemadmin med länkar till de fyra fördjupningskapitlen."),
        ("handbok", "admin_rutin"): (3, "oga", "Kapitel 1: Daglig rutin, intag, kameraskanning, tjänsteanteckning, granskning, gallringsstopp och sök."),
        ("handbok", "admin_begaran"): (4, "begaran", "Kapitel 2: Begäran om allmän handling, maskning, förbehåll, ombud, överklagande, avgifter och GDPR."),
        ("handbok", "admin_styrdokument"): (5, "dokument", "Kapitel 3: Styrdokument, 9 KlaSSa-processer (IHP), kalendarium (samråd/PUB/DPIA), gallring och gallringsstopp."),
        ("handbok", "admin_drift"): (6, "installningar", "Kapitel 4: Användare, semesterläge, skolregister (CSV/Excel), inställningar, säkerhetskopia, diariemapp och åtkomstlogg."),
        ("handbok", "beslutsfattare"): (7, "klubba", "För rektor och beslutsfattare: sekretessprövning, maskning, förbehåll, beslut, gallring och överklaganden."),
        ("handbok", "eht"): (8, "skold", "För elevhälsoteamet: elevärenden, anteckningar, hemkommun (7 kap. 22 §), uppgifter och åtkomstlogg."),
        ("handbok", "huvudman"): (9, "stapel", "För huvudmannen (styrelsen): anmälningar, klagomål, eget jäv, styrelsepaket och statistik."),
        ("handbok", "revisor"): (10, "oga", "För revisorn: regelefterlevnad och tillsyn, handlingslogg, åtkomstloggkedja och stickprov."),
        ("handbok", "sakerhetskopia"): (11, "las", "Säkerhetskopiering, kryptering, provläsning och återställning av diariet."),
        ("handbok", "diarieforing_for_hand"): (12, "mapp", "Rutinen när Autodiarium inte går att använda: diarieföring för hand i diariemappen och inläsningen tillbaka."),
        ("onboarding", "onboarding"): (1, "lista_bock", "Checklista för dag 1, övningsuppgifter, AI-modulen och kunskapsfrågor."),
    }

    def _hjalp_utdrag(md_text):
        """Första korta brödtextraden ur en markdown-fil som reservbeskrivning."""
        for rad in md_text.splitlines():
            r = rad.strip()
            if not r or r.startswith(("#", "-", "*", "|", ">")) or re.match(r"^[a-z_]+:\s", r):
                continue
            r = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", r)
            r = re.sub(r"\{\{[^}]+\}\}", "…", r)
            r = re.sub(r"[*_`]", "", r)
            return (r[:135].rstrip() + "…") if len(r) > 138 else r
        return ""

    def _hjalp_items(mapp, mapp_path):
        files = sorted(f for f in os.listdir(mapp_path) if f.endswith(".md"))
        items = []
        for f in files:
            namn = f[:-3]
            with open(os.path.join(mapp_path, f), "r", encoding="utf-8") as fh:
                content = fh.read()
            if re.match(r"[a-z_]+: ", content) and "\n---\n" in content:
                content = content.split("\n---\n", 1)[1].lstrip()
            heading = namn
            for line in content.split("\n"):
                if line.startswith("# "):
                    heading = line[2:].strip()
                    break
            ordn, ik, beskr = _HJALP_META.get((mapp, namn), (99, "dokument", _hjalp_utdrag(content)))
            items.append({"namn": namn, "heading": heading, "ikon": ik, "beskrivning": beskr, "_ordn": ordn})
        items.sort(key=lambda x: (x["_ordn"], x["heading"].lower()))
        return items

    @app.get("/hjalp")
    async def hjalp_index(request: Request):
        # Publik sida: utan inloggning visas bara externa + skolans kontaktuppgifter och öppna genvägar.
        import os
        from .katalog import CONTENT_DIR
        user = get_user(request)
        inloggad = user is not None
        # Elevhälsan och huvudmannen har en egen handbok, och bara den (S5c, docs/plan/2026-11-13_sex_beslut.md).
        if user and user["roll"] in ROLL_HANDBOK:
            return Response(status_code=303, headers={"Location": f"/hjalp/handbok/{ROLL_HANDBOK[user['roll']]}"})

        section_meta = {
            "externa": ("För allmänheten", "Information för vårdnadshavare, medborgare, journalister och myndigheter."),
            "handbok": ("Handböcker", "Arbetsstöd och rutiner per roll i diariet."),
            "dokument": ("Dokumentmallar", "Styrelsens gällande styrdokument och mallar att fylla i."),
            "onboarding": ("Introduktion", "Kom igång första dagen och gör den obligatoriska AI-genomgången."),
        }

        sections = []
        for mapp in (["handbok", "externa", "onboarding", "dokument"] if inloggad else ["externa"]):
            if mapp == "onboarding":
                onboarding_path = os.path.join(CONTENT_DIR, "onboarding.md")
                if os.path.exists(onboarding_path):
                    with open(onboarding_path, "r", encoding="utf-8") as fh:
                        content = fh.read()
                    heading = "Introduktion"
                    for line in content.split("\n"):
                        if line.startswith("# "):
                            heading = line[2:].strip()
                            break
                    _, ik, beskr = _HJALP_META[("onboarding", "onboarding")]
                    titel, undertitel = section_meta["onboarding"]
                    sections.append({"mapp": "onboarding", "titel": titel, "undertitel": undertitel,
                                     "file_items": [{"namn": "onboarding", "heading": heading, "ikon": ik, "beskrivning": beskr}]})
                continue
            mapp_path = os.path.join(CONTENT_DIR, mapp)
            if os.path.exists(mapp_path):
                file_items = _hjalp_items(mapp, mapp_path)
                if mapp == "externa" and not inloggad:
                    file_items = [x for x in file_items if x["namn"] != "beskrivning_16e_utkast"]
                titel, undertitel = section_meta[mapp]
                if mapp == "dokument":
                    # Styrdokumenten (som styrelsen fastställer) och mallarna att fylla i, var för sig (användaren 2026-10-18).
                    from .styrdokument import MALL
                    styr = {m.split("/", 1)[1] for m in MALL.values() if m and m.startswith("dokument/")}
                    sections.append({"mapp": mapp, "titel": titel, "undertitel": undertitel, "grupper": [
                        ("Styrdokument (fastställs av styrelsen)", [f for f in file_items if f["namn"] in styr]),
                        ("Mallar att fylla i", [f for f in file_items if f["namn"] not in styr])], "file_items": file_items})
                else:
                    sections.append({"mapp": mapp, "titel": titel, "undertitel": undertitel, "file_items": file_items})

        from .bladdra import portal_pa
        from .service import mal_dagar, kammarratt
        _c = get_db()
        try:
            portal = portal_pa(_c)
            from .styrdokument import installningar_dso
            s = installningar_dso(_c)
            mal = mal_dagar(_c)
            domstol = kammarratt(_c)
        finally:
            _c.close()
        dso = _dso_text(s)
        kontakt = {
            "skola": (s.get("huvudman_namn") or "").strip(),
            "epost": (s.get("huvudman_epost") or "").strip(),
            "telefon": (s.get("huvudman_telefon") or "").strip(),
            "postadress": (s.get("huvudman_postadress") or "").strip(),
            "besoksadress": (s.get("huvudman_besoksadress") or "").strip(),
            "oppettider": (s.get("huvudman_oppettider") or "").strip(),
            "dso": dso,
            "avgift": avgift_text(s),
            "mal_utan": mal_text(mal["utan"]),
            "mal_med": mal_text(mal["med"]),
            "kammarratt": domstol,
        }
        html = render_template("hjalp.html", {
            "active": "hjalp", "portal": portal,
            "user": user,
            "visar_rubrik": False,
            "sections": sections,
            "kontakt": kontakt,
        })
        return Response(html, media_type="text/html")



    @app.get("/handlingar/{id}/ai-lage")
    async def handling_ai_lage(request: Request, id: int):
        """AI-stödets läge för en handling (sidan frågar medan AI-stödet arbetar). När förslagen är klara säger
        svaret det (HX-Trigger: ai-klar), och sidan laddas om med förslagen, om man inte redan har börjat skriva."""
        from urllib.parse import quote
        from .guide import ai_lage, ai_lage_klar
        user = require_user(request)
        if user["roll"] == "REVISOR":
            raise HTTPException(403, "Revisorn ser diariet och loggen men inte innehållet i handlingarna och begärandena. Behöver du det? Fråga registratorn.")
        conn = get_db()
        try:
            h = conn.execute("SELECT id, process_kod, granskad_av, gallrad_at, makulerad_at, sekretess_ai_at, "
                             "sekretess_ai_begard_at FROM handling WHERE id = ?", (id,)).fetchone()
            if not h:
                raise HTTPException(404, "Handlingen finns inte.")
            lage = ai_lage(conn, h, kan_fylla_i=user["roll"] == "ADMIN")
        finally:
            conn.close()
        liten = request.query_params.get("liten") == "1"
        steg2 = bool(lage and lage.get("steg") == 2)
        if steg2 and liten:
            # Listan på Skapa: uppgifterna är ifyllda, och det är vad listan visar.
            lage, steg2 = ai_lage_klar(), False
        html = render_template("_ai_lage.html", {"lage": lage, "hid": id, "liten": liten})
        headers = {}
        if steg2 and request.query_params.get("steg") != "2":
            # Uppgifterna är ifyllda och sekretessen prövas: sidan visar fälten direkt och fortsätter att fråga.
            headers["HX-Trigger"] = "ai-klar"
            headers["Set-Cookie"] = "klart=" + quote("AI-stödet har fyllt i uppgifterna. Nu prövar det sekretessen.") + "; Path=/; Max-Age=60; SameSite=Strict"
        if lage and lage["kod"] == "klar":
            headers["HX-Trigger"] = "ai-klar"
            if not liten:
                headers["Set-Cookie"] = "klart=" + quote(lage["text"]) + "; Path=/; Max-Age=60; SameSite=Strict"
        return Response(content=html, media_type="text/html", headers=headers)

    @app.get("/handlingar/{id}")
    async def handling_page(request: Request, id: int):
        user = require_user(request)
        conn = get_db()
        try:
            handling = conn.execute("SELECT * FROM handling WHERE id = ?", (id,)).fetchone()
            if not handling:
                raise HTTPException(404, "Handlingen finns inte.")
            handling = dict(handling)
            
            # Get ärende
            if handling["arende_id"]:
                arende = conn.execute("SELECT * FROM arende WHERE id = ?", (handling["arende_id"],)).fetchone()
                if arende:
                    arende = dict(arende)
                    arende["status"] = KODER.get(arende["status"], arende["status"])
                    arende["typ"] = KODER.get(arende["typ"], arende["typ"])
                else:
                    arende = None
            else:
                arende = None
            
            rattelser = conn.execute(
                "SELECT id, falt, nytt_varde, orsak, status FROM rattelse WHERE handling_id = ? ORDER BY id DESC",
                (id,)).fetchall()
            from .katalog import IHP
            processer = [{"kod": k, "namn": v["namn"]} for k, v in IHP.items()]
            handling["process_namn"] = IHP.get(handling["process_kod"] or "", {}).get("namn", "")
            handling["kanal_kod"] = handling["kanal"]
            handling["kanal"] = KODER.get(handling["kanal"], handling["kanal"])
            # Sparat men inte godkänt: vilka människor har ändrat uppgifterna? (Visas i märket överst.)
            handling["andrad_av"] = [r[0] for r in conn.execute(
                "SELECT DISTINCT a.namn FROM audit_logg l JOIN anvandare a ON CAST(a.id AS TEXT) = l.aktor_id "
                "WHERE l.tabell = 'handling' AND l.rad_id = ? AND l.aktor_typ = 'ANVANDARE' AND l.atgard = 'UPDATE' "
                "AND l.efter NOT LIKE '%granskad_av%' ORDER BY a.namn", (str(id),))]
            # K7 (beslut av användaren 2026-12-06): har AI-klassaren faktiskt klassat handlingen?
            handling["ai_klassad"] = bool(conn.execute(
                "SELECT 1 FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND aktor_typ = 'AI' "
                "AND atgard = 'UPDATE' AND efter LIKE '%\"process\"%' LIMIT 1", (str(id),)).fetchone())

            # Get tags
            tags = conn.execute("""
                SELECT t.id, t.namn, t.slug, t.godkand, t.aktiv
                FROM tagg t
                JOIN handling_tagg ht ON t.id = ht.tagg_id
                WHERE ht.handling_id = ?
            """, (id,)).fetchall()
            
            # Get files
            files = conn.execute("""
                SELECT f.id, f.ursprungsnamn as filename, f.roll
                FROM fil f
                WHERE f.handling_id = ?
                ORDER BY f.id
            """, (id,)).fetchall()
            revisor_skyddad_ingen_maskad = False
            revisor_skal = ""
            if user["roll"] == "REVISOR":
                from .service import revisor_skyddad
                if request.query_params.get("seed", "").isdecimal():
                    revisor_skal = f"Stickprov seed={request.query_params['seed']}"
                if revisor_skyddad(conn, id):
                    # Filnamnet kan ha ett namn, som i portalen (granskningen 2026-11-18). Revisorn får bara den
                    # maskerade versionen som får visas för allmänheten, aldrig en broken 403-länk (P3-IMP-07).
                    from .bladdra import publika_maskade
                    tillatna = set(publika_maskade(conn).get(id, []))
                    maskad_rader = [{"id": mid, "filename": "Maskerad version", "roll": "MASKERAD"}
                                    for mid in sorted(tillatna)] if tillatna else []
                    if maskad_rader:
                        files = maskad_rader
                    else:
                        revisor_skyddad_ingen_maskad = any(f["roll"] in ("ORIGINAL", "BILAGA", "PDF") for f in files)
                        files = []
            
            # Förhandsvisning av filen på en godkänd handling: PDF som bilder av sidorna, en bild som den är,
            # annars texten. Ingen inbäddning (X-Frame-Options DENY), så filen kan aldrig köra något i sidan.
            forhand = None
            if not handling["gallrad_at"] and user["roll"] != "REVISOR":
                fl = [dict(r) for r in conn.execute("SELECT id, mime, sha256, extraherad_text FROM fil WHERE handling_id = ? "
                                                    "AND roll != 'OCR' ORDER BY id", (id,))]
                pdf = next((f for f in fl if f["mime"] == "application/pdf"), None)
                bild = next((f for f in fl if f["mime"] in VISAS_I_WEBBLASAREN and f["mime"].startswith("image/")), None)
                text = next((f["extraherad_text"] for f in fl if (f["extraherad_text"] or "").strip()), None)
                if pdf:
                    try:
                        sidor = _pdf_sidor(pdf["sha256"])
                        forhand = {"typ": "pdf", "id": pdf["id"], "sidor": min(sidor, 10), "totalt": sidor}
                    except Exception:  # noqa: BLE001  en trasig PDF visas som text eller inte alls
                        forhand = None
                if not forhand and bild:
                    forhand = {"typ": "bild", "id": bild["id"]}
                if not forhand and text:
                    forhand = {"typ": "text", "text": text[:30000]}
            handling["riktning_kod"], handling["allman_kod"] = handling["riktning"], handling["allman_status"]
            handling["riktning"] = KODER.get(handling["riktning"], handling["riktning"])
            handling["allman_status"] = KODER.get(handling["allman_status"], handling["allman_status"])
            from .katalog import LAGRUM
            from zoneinfo import ZoneInfo
            from datetime import datetime as _dt
            d = handling["inkom_at"] or handling["upprattad_at"]
            try:
                handling["datum_lokal"] = _dt.fromisoformat(d).astimezone(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%dT%H:%M")
            except (TypeError, ValueError):
                handling["datum_lokal"] = ""
            handling["lagrum_lista"] = json.loads(handling["sekretess_lagrum"] or "[]")
            try:
                handling["makulering"] = json.loads(handling.get("makulerad_orsak") or "null")
            except ValueError:
                handling["makulering"] = None
            handling["dolda"] = json.loads(handling["sekretess_falt"] or "[]")
            # Revisorn granskar diariet, inte personerna: fält som är dolda i diariet visas som [sekretess] för
            # revisorn, också i ändringshistoriken nedan (säkerhetsgranskningen 2026-10-21).
            revisor = user["roll"] == "REVISOR"
            rev_dolda = set(handling["dolda"]) if revisor else set()
            for falt in rev_dolda & {"avsandare", "mottagare", "beskrivning"}:
                if handling.get(falt):
                    handling[falt] = "[sekretess]"
            # Automatiskt godkänd (användaren 2026-10-22): ingen människa har granskat den. Sidan visar den som en handling
            # att granska, så att registratorn kan godkänna den (då syns den i det öppna diariet).
            handling["auto_godkand"] = bool(handling.get("auto_godkand_at"))
            if handling["auto_godkand"]:
                handling["granskad_av"] = handling["granskad_at"] = None
            if not handling["granskad_av"]:
                from .chatt import ai_klassning
                handling["ai_skal"] = (ai_klassning(conn, id) or {}).get("motivering")
            if revisor:
                # AI-stödets texter är skrivna för registratorn och kan bära namn ur det som är dolt i diariet: den
                # som sekretessen gäller, eller en elev (fynd 2026-11-16, användaren: "kommentaren innehåller
                # maskerade namn i vyer som inte ska ha dem"). Revisorn ser att det finns en markering och ett
                # förslag, inte motiveringen. Registratorn och rektorn ser den som förut.
                if handling.get("ai_sakerhet_skal"):
                    handling["ai_sakerhet_skal"] = json.dumps(["[sekretess]"], ensure_ascii=False)
                if handling.get("ai_skal"):
                    handling["ai_skal"] = "[sekretess]"
                # Rättelseförslagen är AI-stödets arbete för dem som arbetar i diariet (användaren 2026-11-16: "ta bort
                # hela AI-stödets kommentar ur revisorns vy"). Skälet och det nya värdet kan bära det som är dolt.
                rattelser = []

            andringar = []
            if handling["granskad_at"]:
                namn = {str(r["id"]): r["namn"] for r in conn.execute("SELECT id, namn FROM anvandare")}
                tnamn = {r["id"]: r["namn"] for r in conn.execute("SELECT id, namn FROM tagg")}
                for r in conn.execute("SELECT ts, aktor_typ, aktor_id, fore, efter FROM audit_logg WHERE tabell = 'handling' "
                                      "AND rad_id = ? AND kanal IN ('andring efter granskning', 'rattelse godkand') ORDER BY id",
                                      (str(id),)):
                    try:
                        f, e = json.loads(r["fore"] or "{}"), json.loads(r["efter"] or "{}")
                    except ValueError:
                        continue
                    if not f:
                        continue
                    for falt, nytt in e.items():
                        if falt in rev_dolda:
                            f[falt], nytt = "[sekretess]", "[sekretess]"
                        visa = lambda v: ", ".join(tnamn.get(x, str(x)) for x in v) if falt == "taggar" else (
                            ", ".join(v) if isinstance(v, list) else (datum_filter(v) if falt == "datum" else KODER.get(v, v)))
                        andringar.append({"ts": r["ts"], "vem": namn.get(r["aktor_id"] or "", "AI-stödet" if r["aktor_typ"] == "AI" else "System"),
                                          "falt": FALT_NAMN.get(falt, falt), "fore": visa(f.get(falt)) or "–", "efter": visa(nytt) or "–"})

            # Revisorn ser loggen för handlingen: vem, när och vilka fält, aldrig värdena. De kan bära det som är dolt
            # för revisorn. Värdena finns i loggexporten utan namn (V5, demovideon 2026-12-07).
            handlingslogg = []
            if revisor:
                anv = {str(r["id"]): r["namn"] for r in conn.execute("SELECT id, namn FROM anvandare")}
                for r in conn.execute("SELECT ts, atgard, aktor_typ, aktor_id, efter FROM audit_logg WHERE tabell = 'handling' "
                                      "AND rad_id = ? ORDER BY id", (str(id),)):
                    try:
                        falt = list(json.loads(r["efter"] or "{}"))
                    except ValueError:
                        falt = []
                    falt = [LOGG_FALT[f] for f in falt if f in LOGG_FALT]
                    vad = LOGG_ATGARD.get(r["atgard"], "Ändrades")
                    if r["atgard"] == "UPDATE" and falt:
                        vad = "Ändrade: " + ", ".join(dict.fromkeys(falt))
                    vem = ("AI-stödet" if r["aktor_typ"] == "AI" else
                           anv.get(r["aktor_id"] or "", "En användare") if r["aktor_typ"] == "ANVANDARE" else "Systemet")
                    handlingslogg.append({"ts": r["ts"], "vem": vem, "vad": vad})

            aktiv = _aktiv_fran_referer(request)
            from .guide import ai_lage
            from .service import MAKULERA_SKAL, makulera_hinder, GALLRINGSSTOPP_TYPER, gallringshinder
            from .service import BEGARAN_TYPER as BEGARAN_TYPER_, ELEVARENDE_TYPER as ELEVARENDE_TYPER_
            import time as _time
            if handling.get("makulerad_at"):
                # En makulerad registrering har en egen sida: vad som hände och vad som finns kvar.
                from .db import logg_las
                logg_las(conn, "handling", id, user, kanal="WEBB")
                return Response(render_template("makulerad.html", {"active": aktiv, "user": user, "handling": handling,
                                                                   "arende": arende, "m": handling.get("makulering")}),
                                media_type="text/html")
            # AI-stödets arbetstid för statusraden
            ai_fran = conn.execute("SELECT varde FROM installning WHERE nyckel = 'ai_arbetstid_fran'").fetchone()
            ai_till = conn.execute("SELECT varde FROM installning WHERE nyckel = 'ai_arbetstid_till'").fetchone()
            # Ärendeförslag (t.ex. från ämnesrad [Begäran YYYY-NNNN] / [Ärende YYYY-NNNN], P2-EXT-04).
            arende_forslag = None
            if not arende and user["roll"] in ("ADMIN", "BESLUTSFATTARE"):
                af = conn.execute(
                    "SELECT af.arende_id, af.motivering, a.arende_nr, a.rubrik, a.status "
                    "FROM arende_forslag af JOIN arende a ON a.id = af.arende_id "
                    "WHERE af.handling_id = ?",
                    (id,),
                ).fetchone()
                if af and af["status"] != "AVSLUTAD":
                    arende_forslag = dict(af)
            # Sammanhangstips om OSL 23:1 (förskola) / OSL 23:3 (fritidshem) på handlingssidan (P4-EXT-04).
            from .skolregister import verksamhet_for_arende
            tag_slugs = {t["slug"] for t in tags if t["slug"]}
            ar_verk = verksamhet_for_arende(conn, arende["id"]) if arende else None
            soktext = f"{handling.get('beskrivning') or ''} {(arende or {}).get('rubrik') or ''}".lower()
            har_forskola_ord = bool(re.search(r"f[öo]rskol(?!eklass)", soktext))
            har_fritids_ord = "fritids" in soktext
            if "forskola" in tag_slugs or ar_verk == "FORSKOLA" or har_forskola_ord:
                sekretess_verksamhet_tips = ("Förskola: OSL 23:1 har omvänt skaderekvisit (sekretess som huvudregel "
                                             "för barns och familjers personliga förhållanden).")
            elif "fritidshem" in tag_slugs or ar_verk == "FRITIDSHEM" or har_fritids_ord:
                sekretess_verksamhet_tips = "Fritidshem: använd OSL 23:3 (inte 23:1 eller 23:2)."
            else:
                sekretess_verksamhet_tips = None
            from .service import namnvakt as _namnvakt
            namnvakt_varning = bool(
                user["roll"] in ("ADMIN", "BESLUTSFATTARE")
                and handling.get("arende_id")
                and _namnvakt(conn, handling["arende_id"], handling.get("beskrivning"))
            )
            from .ai_narvaro import jobb_handling as _jobb_handling
            sekr_jobb = (_jobb_handling(conn, id, user["roll"])
                         if handling.get("granskad_av") and handling.get("sekretess_ai_begard_at") else None)
            from . import bladdra as _bladdra_g
            from .nasta_steg import nasta_steg as _nasta_steg
            gor_nu = (_nasta_steg(conn, user, handling["arende_id"])
                      if handling.get("arende_id") and handling.get("granskad_av") else None)
            html = render_template("handling.html", {
                "gor_nu": gor_nu if gor_nu and gor_nu["lage"] not in ("klar", "vanta") else None,
                "active": aktiv,
                "user": user,
                "handling": handling,
                "namnvakt_varning": namnvakt_varning,
                "arende_forslag": arende_forslag,
                "sekretess_verksamhet_tips": sekretess_verksamhet_tips,
                # Vem som lämnade in filen på /lamna-in och vad hen skrev (L5), bara för registratorn och rektorn.
                "inlamning": _inlamning.for_handling(conn, handling["id"]) if user["roll"] in ("ADMIN", "BESLUTSFATTARE") else None,
                # "Lägg i ett ärende" (UX-svepet 2026-11-13): de öppna ärendena att välja bland, nyast först.
                # Bara vanliga ärenden: en begäran och ett elevärende har egna vägar in.
                "oppna_arenden": [dict(r) for r in conn.execute(
                    "SELECT arende_nr, rubrik, typ FROM arende WHERE status <> 'AVSLUTAD' AND arende_nr IS NOT NULL "
                    "ORDER BY id DESC LIMIT 300") if r["typ"] not in (*BEGARAN_TYPER_, *ELEVARENDE_TYPER_)][:200]
                    if not arende and user["roll"] in ("ADMIN", "BESLUTSFATTARE") else [],
                "ai_arbetstid_fran": ai_fran["varde"] if ai_fran else "22:00",
                "ai_arbetstid_till": ai_till["varde"] if ai_till else "06:00",
                "sekretess_direkt": _sekretess_direkt(conn),
                # Kom man från listan på Skapa, leder godkänn och tillbaka-länken dit igen.
                "skapa_lista": (lambda s: s if re.fullmatch(r"\d+(,\d+)*", s) else "")(request.query_params.get("skapa", "")),
                "arende_tillbaka": (lambda s: int(s) if s.isdecimal() else None)(request.query_params.get("arende", "")),
                # "Klart" visas bara i stunden (när sidan väntade på förslagen). Sedan säger märket samma sak.
                "ai_lage": (lambda l: l if l and l["kod"] != "klar" else None)(ai_lage(conn, handling, kan_fylla_i=user["roll"] == "ADMIN")),
                # För redan godkända handlingar (där _ai_lage.html inte visas): samma jobbstatus som /api/ai/aktivitet.
                "sekr_jobb": sekr_jobb,
                "makulera_skal": MAKULERA_SKAL,
                # Larmets namn i klartext till varningen före godkännandet (användaren 2026-11-09).
                "larm_namn": _larm_namn(),
                "makulera_hinder": makulera_hinder(conn, id),
                # Det öppna diariet visar filen först när registratorn har godkänt den svärtade kopian (pass 03, 10).
                "oppet_vantar": user["roll"] == "ADMIN" and bool(_bladdra_g.att_godkanna(conn, id)),
                # När sidan visades (samma form som loggen): ändrade AI-stödet något efter det, sparas bara det man
                # själv ändrade, och inget godkänns blint (se api.handling_spara).
                "laddad": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
                "arende": arende,
                "tags": [dict(r) for r in tags],
                "files": [dict(r) for r in files],
                "revisor_skyddad_ingen_maskad": revisor_skyddad_ingen_maskad,
                "revisor_skal": revisor_skal,
                "rattelser": [dict(r) for r in rattelser],
                "tagg_grupper": tagg_grupper(conn, [{"id": t["id"], "namn": t["namn"]} for t in tags if not t["godkand"] or not t["aktiv"]]),
                "valda_taggar": {t["id"] for t in tags},
                "andringar": andringar, "handlingslogg": handlingslogg,
                "forhand": forhand,
                "begaranden": [dict(r) for r in conn.execute(
                    "SELECT b.id, b.status, a.arende_nr, CASE WHEN b.kalla_handling_id = ? THEN 1 ELSE 0 END AS ar_kalla "
                    "FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id WHERE b.kalla_handling_id = ? "
                    "OR b.id IN (SELECT begaran_id FROM begaran_handling WHERE handling_id = ?) ORDER BY b.id",
                    (id, id, id))],
                "begaran_status": BEGARAN_STATUS,
                "ar_epost": any((f["filename"] or "").lower().endswith(".eml") for f in files),
                "dubbletter": [r[0] for r in conn.execute(
                    "SELECT DISTINCT f2.handling_id FROM fil f JOIN fil f2 ON f2.sha256 = f.sha256 "
                    "AND f2.handling_id != f.handling_id JOIN handling h2 ON h2.id = f2.handling_id "
                    "WHERE f.handling_id = ? AND h2.gallrad_at IS NULL ORDER BY 1 LIMIT 10", (id,))],
                "lagrum": LAGRUM,
                # INTAKE ("kom in, okänt hur") är inget val: då får personen välja (fältet är obligatoriskt).
                "kanaler": list(KANAL_VAL) + ([handling["kanal_kod"]] if handling["kanal_kod"]
                                              and handling["kanal_kod"] not in KANAL_VAL + ("INTAKE",) else []),
                "processer": processer,
                "typer": _typer_per_process(conn, processer),
                "falt_namn": FALT_NAMN,
                "koder": KODER,
                "gallringsstopp_typer": GALLRINGSSTOPP_TYPER,
                "gallringsstopp_hinder": gallringshinder(conn, id),
            })
            from .db import logg_las
            logg_las(conn, "handling", id, user, kanal="WEBB")
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/filer/{fil_id}")
    async def fil_page(request: Request, fil_id: int):
        from .service import revisor_skyddad
        user = require_user(request)
        conn = get_db()
        try:
            fil = conn.execute("SELECT * FROM fil WHERE id = ?", (fil_id,)).fetchone()
            if not fil:
                raise HTTPException(404, "Filen finns inte.")
            fil = dict(fil)
            # REVISOR: "Öppna för granskning" flow
            if user["roll"] == "REVISOR":
                # Sekretessmarkerad handling: revisorn får den maskerade versionen, aldrig originalet (användaren
                # 2026-11-16). Finns ingen maskerad version lämnas inget ut, samma svar som /begaran. Ingen lag ger
                # revisorn rätt till det omaskerade originalet: OSL reglerar vad som lämnas ut, GDPR 5.1 c och 25
                # kräver att bara den som behöver uppgiften ser den, och skollagens revisor (2 kap. 26-27 §§) gäller
                # ekonomin, inte elevdata.
                if revisor_skyddad(conn, fil["handling_id"]):
                    # Bara en maskerad version som får visas för vem som helst: samma regel som i portalen. En
                    # maskerad version till en vårdnadshavare kan ha kvar elevens uppgifter (granskningen 2026-11-18).
                    from .bladdra import publika_maskade
                    tillatna = set(publika_maskade(conn).get(fil["handling_id"], []))
                    kalla = {fil["id"]} | ({fil["harledd_fran"]} if fil["roll"] == "PDF" and fil["harledd_fran"] else set())
                    maskad = fil if fil["roll"] == "MASKERAD" and fil["id"] in tillatna else None
                    if not maskad and fil["roll"] != "MASKERAD" and tillatna:
                        maskad = conn.execute(
                            f"SELECT * FROM fil WHERE id IN ({','.join('?' * len(tillatna))}) AND harledd_fran IN "
                            f"({','.join('?' * len(kalla))}) ORDER BY id DESC LIMIT 1", (*tillatna, *kalla)).fetchone()
                    if not maskad:
                        raise HTTPException(403, "Handlingen är sekretessmarkerad och det finns ingen maskerad version. "
                                                 "Revisorn ser diariet och loggen men inte innehållet. Behöver du det? "
                                                 "Fråga registratorn.")
                    fil = dict(maskad)
                    fil_id = fil["id"]
                skal = request.query_params.get("skal", "").strip()
                if not skal:
                    # Show reason form
                    html = render_template("granskning_fil.html", {
                        "active": "sok", "user": user, "fil_id": fil_id,
                        "fil_namn": "fil" if revisor_skyddad(conn, fil["handling_id"]) else (fil["ursprungsnamn"] or "fil"),
                    })
                    return Response(html, media_type="text/html")
                # Log the access with reason
                from .db import logg
                logg(conn, "GRANSKNING", "FIL_LÄST", "fil", fil_id, kanal="WEBB", aktor_id=str(user["id"]),
                     orsak=f"skäl: {skal}")
                conn.commit()
            fil = conn.execute("SELECT * FROM fil WHERE id = ?", (fil_id,)).fetchone()
            if not fil:
                raise HTTPException(404, "Filen finns inte.")
            fil = dict(fil)
            if user["roll"] == "REVISOR" and revisor_skyddad(conn, fil["handling_id"]):
                fil["ursprungsnamn"] = "maskerad-version.pdf"  # filnamnet kan ha ett namn (granskningen 2026-11-18)
            
            # Get the file content from the store
            from .store import get_store
            store = get_store()
            try:
                data = store.read(fil["sha256"])
            except FileNotFoundError:  # makulerad eller gallrad: filen är borttagen (slutgranskningen 2026-10-17)
                raise HTTPException(404, "Filen är borttagen (makulerad eller gallrad).")
            
            # Log the read
            from .db import logg
            logg(conn, "ANVANDARE", "READ", "fil", fil_id, kanal="WEBB", aktor_id=str(user["id"]))
            conn.commit()
            
            # Determine mime type
            mime = fil["mime"] or "application/octet-stream"
            from urllib.parse import quote
            namn = quote(fil["ursprungsnamn"] or "fil")
            original = request.query_params.get("original") == "1"
            if mime in ("application/eml", "message/rfc822") and not original:
                # Visa e-posten läsbart: avkodade rubriker, text och bilagor. Originalet finns kvar orört.
                bilagor = [dict(r) for r in conn.execute(
                    "SELECT id, ursprungsnamn, mime, storlek FROM fil WHERE handling_id = ? AND id != ? AND roll != 'OCR' ORDER BY id",
                    (fil["handling_id"], fil_id))]
                html = render_template("epost.html", {"active": "sok", "user": user, "fil": fil,
                                                      "epost": las_epost(data), "bilagor": bilagor})
                return Response(html, media_type="text/html")
            return fil_svar(fil, data, original)
        finally:
            conn.close()

    @app.get("/filer/{fil_id}/sida/{n}.png")
    async def fil_sida(request: Request, fil_id: int, n: int):
        user = require_user(request)
        if user["roll"] == "REVISOR":
            raise HTTPException(403, "Revisorn ser diariet och loggen men inte innehållet i handlingarna och begärandena. Behöver du det? Fråga registratorn.")
        conn = get_db()
        try:
            fil = conn.execute("SELECT * FROM fil WHERE id = ?", (fil_id,)).fetchone()
            if not fil:
                raise HTTPException(404, "Filen finns inte.")
            fil = dict(fil)
            
            # Get the file content from the store
            from .store import get_store
            store = get_store()
            try:
                data = store.read(fil["sha256"])
            except FileNotFoundError:
                raise HTTPException(404, "Filen är borttagen (makulerad eller gallrad).")
            
            # Render page as PNG using pymupdf
            import pymupdf as fitz
            try:
                doc = fitz.open(stream=data)
            except Exception:
                raise HTTPException(404, "Filen är inte en PDF.")
            if not 1 <= n <= doc.page_count:
                raise HTTPException(404, "Sidan finns inte.")
            from .db import logg_las
            logg_las(conn, "fil", fil_id, user, kanal="forhandsvisning", dedup_sek=60)
            page = doc[n - 1]
            # Valfri skala (?skala=2): sidan ritas i dubbel upplösning när användaren zoomar in (B4, 2026-10-22).
            # Kontrollen av behörigheten sker först, så att frågan aldrig avslöjar något om filen.
            dpi = 150
            skald = request.query_params.get("skala")
            if skald is not None:
                try:
                    faktor = int(skald)
                except ValueError:
                    raise HTTPException(400, "Skalan måste vara ett heltal mellan 1 och 4.",
                                        headers={"X-Fel-Falt": "skala"})
                if not 1 <= faktor <= 4:
                    raise HTTPException(400, "Skalan måste vara ett heltal mellan 1 och 4.",
                                        headers={"X-Fel-Falt": "skala"})
                dpi = 150 * faktor
            # 150 dpi: maskad text går att läsa. En fil från en avsändare kan ha en jättestor sida: högst 5000 px.
            faktor = min(dpi / 72, 5000 / max(page.rect.width, page.rect.height, 1))
            mat = fitz.Matrix(faktor, faktor)
            pix = page.get_pixmap(matrix=mat)
            png_data = pix.tobytes("png")
            
            return Response(png_data, media_type="image/png")
        finally:
            conn.close()

    

    # Lagwiki
    @app.get("/wiki")
    async def wiki_page(request: Request):
        """Lagwiki – lista sidor eller sökresultat. Öppen utan inloggning: där finns inget hemligt (2026-10-10)."""
        user = get_user(request)
        q = request.query_params.get("q", "").strip()
        sidor = ladda_wiki()
        
        if q:
            # Sök
            traffar = wiki_sok(q, sidor)
            html = render_template("wiki_sok.html", {
                "active": "wiki",
                "user": user,
                "q": q,
                "traffar": traffar,
            })
        else:
            # Lista alla sidor grupperade
            ordning = ["Allmänna handlingar", "Sekretess", "Skollagen", "Arkiv", "Dataskydd och AI", "Begrepp"]
            grupper = {}
            for s in sorted(sidor.values(), key=lambda s: s["titel"]):
                grupper.setdefault(s.get("grupp") or "Övrigt", []).append(s)
            grupper = sorted(grupper.items(), key=lambda g: (ordning.index(g[0]) if g[0] in ordning else 99, g[0]))
            html = render_template("wiki.html", {
                "active": "wiki",
                "user": user,
                "grupper": grupper,
            })
        return Response(html, media_type="text/html")

    @app.get("/wiki/{id}")
    async def wiki_sida(request: Request, id: str):
        """Enstaka wikisida. Öppen utan inloggning."""
        user = get_user(request)
        sidor = ladda_wiki()
        if id not in sidor:
            raise HTTPException(404, "Sidan finns inte.")
        sida = sidor[id]
        # Rendera markdown med attr_list för ankarlänkar
        # Rubriken står i sidhuvudet som på alla andra sidor, inte inne i texten (användaren 2026-10-15).
        m_rubrik = re.match(r"\s*# (.+)\n", sida["text"])
        rubrik = m_rubrik.group(1).strip() if m_rubrik else sida["titel"]
        html_content = render_markdown(sida["text"][m_rubrik.end():] if m_rubrik else sida["text"], attr_list=True)
        kontroll = None
        try:
            from . import lagkallor
            conn = get_db()
            try:
                lagkallor.forbered(conn)
                for kod, info in lagkallor.KALLOR.items():
                    if info["url"].split("/")[-1].split(".")[0] in (sida.get("kalla_url") or "").replace("CELEX:", ""):
                        r = conn.execute("SELECT hamtad_at, andrad_tom FROM lagkalla WHERE kalla = ?", (kod,)).fetchone()
                        if r:
                            kontroll = {"kalla_namn": "riksdagen.se" if "riksdagen" in info["url"] else "EU:s publikationsbyrå",
                                        "hamtad_at": r["hamtad_at"], "andrad_tom": r["andrad_tom"]}
            finally:
                conn.close()
        except Exception:
            kontroll = None
        html = render_template("wiki_sida.html", {
            "active": "wiki",
            "user": user,
            "sida": sida,
            "html_content": html_content, "rubrik": rubrik,
            "sidor": sidor,
            "kontroll": kontroll,
        })
        return Response(html, media_type="text/html")

    @app.get("/varumarke/logga")
    async def varumarke_logga():
        """Installationens uppladdade logotyp (PNG, JPEG eller WebP). Publik för inloggningssidan och öppna sidor."""
        from . import varumarke
        from .store import get_store
        conn = get_db()
        try:
            res = varumarke.logga_bytes(conn, get_store())
        finally:
            conn.close()
        if not res:
            raise HTTPException(404, "Ingen egen logotyp är uppladdad.")
        data, mime, sha = res
        return Response(
            data,
            media_type=mime,
            headers={
                "Cache-Control": "public, max-age=3600",
                "ETag": f'"{sha[:16]}"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/tema-bild/{namn}")
    async def tema_bild_stilla(namn: str):
        """Temabilden utan rörelse. Rörelsen syns bara på inloggningssidan; på arbetssidorna
        ritade den animerade bakgrunden om sig hela tiden och tog mycket CPU (användaren 2026-10-11)."""
        mapp = os.path.join(STATIC_DIR, "teman")
        if not namn.endswith(".svg") or namn not in os.listdir(mapp):
            raise HTTPException(404, "Temabilden finns inte.")
        with open(os.path.join(mapp, namn), encoding="utf-8") as fh:
            svg = fh.read()
        svg = svg.replace("</svg>", "<style>*{animation-play-state:paused!important}</style></svg>")
        return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "max-age=86400"})

    @app.get("/tema.css")
    async def tema_css(request: Request):
        """Generera CSS för valt tema. ?tema=id för förhandsvisning, annars användarens tema, annars standard."""
        tema = _valt_tema(get_user(request), request.query_params.get("tema", ""))

        # Användarens val under Mitt konto: PA = bilden rör sig på alla sidor, AV = aldrig, inget = som temat säger.
        rorelse = None
        anv = get_user(request)
        if anv:
            conn = get_db()
            try:
                row = conn.execute("SELECT rorelse FROM anvandare WHERE id = ?", (anv["id"],)).fetchone()
                rorelse = row["rorelse"] if row else None
            finally:
                conn.close()
        levande = rorelse == "PA" or (rorelse is None and tema.get("levande"))
        
        # Generera CSS
        farg_varde = ""
        for k, v in tema["farger"].items():
            farg_varde += f"--{k.replace('_', '-')}:{v};\n"
        
        css = ":root{color-scheme:" + ('dark' if tema['mork'] else 'light') + ";\n"
        css += farg_varde
        if tema["mork"]:
            # Fasfärgerna i ljusare toner, så att texten syns på mörk bakgrund (WCAG 1.4.3).
            css += "--fas-in:#93c5fd;--fas-samla:#c4b5fd;--fas-prova:#fcd34d;--fas-skicka:#86efac;--fas-klar:#cbd5e1;--on-fas:#111827;\n"
            css += "--idag:#fdba74;\n"
            # Ämnesfärgerna på styrelsens sidor (SU2, regel F7), ljusare på mörk bakgrund.
            css += ("--amne-krankning:#f472b6;--amne-klagomal:#2dd4bf;--amne-franvaro:#fb923c;--amne-uppfoljning:#a5b4fc;"
                    "--amne-incident:#e879f9;--amne-handlingar:#7dd3fc;\n")  # Senast i dag (.bricka.idag), orange som syns på mörk bakgrund
        if tema.get("bild"):
            # --bild står still (arbetssidorna), --bild-levande rör sig (bara inloggningssidan).
            v = statisk_ver("teman/" + tema["bild"])
            # "levande": true rör sig på alla sidor (Enhörning, användaren 2026-10-16), trots att det kostar CPU.
            # Användaren kan välja rörelse för alla teman, eller ingen, under Mitt konto.
            stilla = f"/static/teman/{tema['bild']}" if levande else f"/tema-bild/{tema['bild']}"
            css += f"--bild:url({stilla}?v={v});\n"
            css += f"--bild-levande:url(/static/teman/{tema['bild']}?v={v});\n"
        else:
            css += "--bild:none;--bild-levande:none;\n"
        css += "--font:" + tema['font'] + ";\n"
        css += "--font-rubrik:" + tema['font_rubrik'] + ";\n"
        css += "--radie:" + tema['radie'] + ";\n"
        css += "--skugga:" + tema['skugga'] + ";}\n"
        
        # Temat är personligt: Cloudflare får inte spara det (förut fick alla samma tema i upp till fyra timmar).
        # "private" räcker för det. Webbläsaren får spara filen men frågar varje gång om den har ändrats (ETag), så att
        # sidan inte väntar på hela filen vid varje laddning (Modern Web Guidance: performance, 2026-11-14).
        etag = '"' + hashlib.sha1(css.encode()).hexdigest()[:16] + '"'
        huvud = {"ETag": etag, "Cache-Control": "private, no-cache"}
        # Cloudflare gör ETag svag (W/"…") när den komprimerar. If-None-Match jämförs svagt (RFC 9110 13.1.2).
        fragade = {e.strip().removeprefix("W/") for e in request.headers.get("if-none-match", "").split(",")}
        if etag in fragade:
            return Response(status_code=304, headers=huvud)
        return Response(css, media_type="text/css", headers=huvud)

    @app.get("/ihp")
    async def ihp_las(request: Request):
        """Den gällande informationshanteringsplanen, bara att läsa. För alla inloggade, bland annat revisorn som
        granskar att handlingarna har rätt process (användaren 2026-10-11)."""
        from . import ihp
        user = require_user(request)
        conn = get_db()
        try:
            g = ihp.gallande(conn)
            plan = ihp._komplettera(json.loads(g["plan_json"])) if g else ihp.mall(conn)
        finally:
            conn.close()
        md = ihp.som_markdown(plan, g or {})
        if not g:
            md = md.replace("\n", "\n\n> Ingen plan är fastställd än. Det här är mallen som registratorn utgår från.\n", 1)
        html = render_template("hjalp_sida.html", {"active": "", "user": user, "heading": "Informationshanteringsplan", "utan_tillbaka": True,
                                                    "content": render_markdown(re.sub(r"(?m)\A\s*# .*\n", "", md, count=1))})
        return Response(html, media_type="text/html")

    @app.get("/installningar/ihp")
    async def ihp_sida(request: Request):
        """Informationshanteringsplanen: mall, utkast, AI-stödets granskning och förslag, fastställd plan."""
        from . import ihp
        user = require_user(request)
        if user["roll"] != "ADMIN":
            raise HTTPException(403, "Bara registratorn arbetar med informationshanteringsplanen.")
        conn = get_db()
        try:
            ihp.forbered(conn)
            g = ihp.gallande(conn)
            # Finns en gällande plan och inget utkast, visas den gällande. Ett utkast skapas först när man sparar
            # en ändring (annars stod det "Du arbetar i ett utkast" direkt efter Fastställ).
            u = ihp.utkast(conn, skapa=not g, user=user) or g
            plan = ihp.synka_huvudman(conn, ihp._komplettera(json.loads(u["plan_json"])))
            huvudman_synk = ihp._huvudman_fran_installningar(conn)
            jobb = conn.execute("SELECT * FROM ihp_ai ORDER BY id DESC LIMIT 1").fetchone()
            jobb = dict(jobb) if jobb else None
            if jobb and jobb["status"] == "FEL":
                jobb["fel"] = json.loads(jobb["resultat_json"] or "{}").get("fel", "")
            if jobb and jobb["status"] in ("GODKAND", "AVSLAGEN", "KLAR"):
                jobb = jobb if jobb["status"] == "KLAR" and jobb["typ"] == "ANDRA" else None
            forslag = None
            f = conn.execute("SELECT * FROM ihp_ai WHERE typ = 'ANDRA' AND status = 'KLAR' AND version_id = ? ORDER BY id DESC LIMIT 1",
                             (u["id"],)).fetchone()
            if f:
                res = json.loads(f["resultat_json"])
                forslag = {"id": f["id"], "fraga": f["fraga"], "res": res, "skillnader": ihp.skillnader(plan, res["plan"])}
            from . import styrdokument
            sd = styrdokument.vantar(conn, "ihp")
            sd_g = styrdokument.gallande(conn, "ihp")
            g_beslut_info = styrdokument.beslut_info(conn, sd_g) if sd_g else None
            ihp_kandidater = styrdokument.kandidat_handlingar(conn, "ihp")
            beslut_kand = styrdokument.beslut_kandidater(conn)
            ref_txt = str(plan.get("egen_plan_ref") or "").strip()
            forvald_ihp_hid = next(
                (k["id"] for k in ihp_kandidater
                 if ref_txt and (k["diarienr"] in ref_txt or f"#{k['id']}" in ref_txt or str(k["id"]) == ref_txt)),
                (g["handling_id"] if g and g.get("handling_id") else None),
            )
            gr = ihp.senaste_granskning(conn, u["id"], plan)
            granskning = {"res": json.loads(gr["resultat_json"])} if gr and gr["status"] == "KLAR" else None
            if granskning:
                # Frågor som sidan redan ställer under "Det här behöver planen veta" visas inte två gånger.
                redan = {k for k, _ in ihp.saknas(plan)} | {n.lower() for k, n, _ in ihp.UPPGIFTER if k in {x for x, _ in ihp.saknas(plan)}}
                granskning["res"]["fragor"] = [f for f in granskning["res"].get("fragor", [])
                                               if str(f.get("falt", "")).lower() not in redan]
        finally:
            conn.close()
        html = render_template("ihp.html", {
            "active": "installningar", "user": user, "g": g, "u": u, "plan": plan, "jobb": jobb, "forslag": forslag,
            "granskning": granskning, "fragor": ihp.saknas(plan), "uppgifter": ihp.UPPGIFTER, "rutiner": ihp.RUTINER,
            "sd": sd, "hjalp": ihp.HJALP, "hantering": ihp.HANTERING, "pu": ihp.PU,
            "huvudman_synk": huvudman_synk,
            "ihp_kandidater": ihp_kandidater, "beslut_kand": beslut_kand,
            "g_beslut_info": g_beslut_info, "forvald_ihp_hid": forvald_ihp_hid,
        })
        return Response(html, media_type="text/html")

    @app.get("/installningar/ihp/ai/{jid}")
    async def ihp_ai_lage(request: Request, jid: int):
        """Frågas medan AI-stödet granskar eller ändrar planen. Säger till (ai-klar) när det är klart."""
        user = require_user(request)
        if user["roll"] != "ADMIN":
            raise HTTPException(403, "Bara registratorn arbetar med informationshanteringsplanen.")
        conn = get_db()
        try:
            from . import ihp
            ihp.forbered(conn)
            j = conn.execute("SELECT typ, status FROM ihp_ai WHERE id = ?", (jid,)).fetchone()
        finally:
            conn.close()
        if not j:
            raise HTTPException(404, "Finns inte.")
        if j["status"] == "KOR":
            lage = {"kod": "arbetar", "text": "AI-stödet " + ("granskar planen mot lagarna." if j["typ"] == "GRANSKA"
                                                              else "ändrar planen enligt din instruktion.") + " Det kan ta några minuter."}
            headers = {}
        else:
            lage = {"kod": "klar", "text": "AI-stödet är klart."}
            headers = {"HX-Trigger": "ai-klar"}
        html = render_template("_ai_lage.html", {"lage": lage, "hid": "ihp", "liten": False,
                                                 "url": f"/installningar/ihp/ai/{jid}", "form": "ihp-form"})
        return Response(content=html, media_type="text/html", headers=headers)

    @app.get("/installningar/styrdokument")
    async def styrdokument_oversikt(request: Request):
        """Alla styrdokument: vad som gäller, vad som väntar på underskrift och vad som saknas (användaren 2026-10-18)."""
        from . import styrdokument
        user = require_user(request)
        if user["roll"] not in styrdokument.ARBETAR:
            raise HTTPException(403, "Bara styrelsen, registratorn och systemadministratören arbetar med styrdokumenten.")
        conn = get_db()
        try:
            alla = styrdokument.oversikt(conn)
            from . import styrdok_arbete
            antal_underskrifter = styrdok_arbete.antal_underskrifter(conn)
            las = styrdok_arbete.alla_las(conn)
            for d in alla:
                d["las"] = las.get(d["nyckel"])
            if user["roll"] == "HUVUDMAN":
                # Informationshanteringsplanen och delegationen har registratorns egna sidor (S1).
                for d in alla:
                    if d["nyckel"] in ("ihp", "delegation"):
                        d["lank"] = None
            mapp = styrdokument._installning(conn, "styrdokument_mapp")
            mapp_fel = styrdokument._installning(conn, "styrdokument_mapp_fel")
            stangda = [styrdokument.NAMN[n] for n in styrdokument.VALBAR_PUBLICERING if not styrdokument.publiceras(conn, n)]
        finally:
            conn.close()
        # Decision #3 / P4-SLIM-03: 2029 arkiv* skjuts upp före 2028-07-01 ("från 2029", räknas inte som saknade);
        # villkorliga (beslut_gallring, personuppgiftsbitradesavtal) visas som "vid behov"; DPIA och registerförteckning
        # förblir obligatoriska 2027-dokument.
        from .service import stockholm_now
        nu = stockholm_now()
        framtida_2029 = [d for d in alla if styrdokument.ar_framtida_2029(d, nu) and d["kod"] == "SAKNAS"]
        framtida_nycklar = {d["nyckel"] for d in framtida_2029}
        vid_behov_lista = [d for d in alla if d["kod"] == "SAKNAS" and d.get("vid_behov") and d["nyckel"] not in framtida_nycklar]
        vid_behov_nycklar = {d["nyckel"] for d in vid_behov_lista}
        grupper = [("Saknas", [d for d in alla if d["kod"] == "SAKNAS" and d["nyckel"] not in framtida_nycklar and d["nyckel"] not in vid_behov_nycklar]),
                   ("Väntar på underskrift", [d for d in alla if d["kod"] == "UNDERSKRIFT"]),
                   ("Dags att se över", [d for d in alla if d["kod"] == "SASES_OVER"]),
                   ("Gäller", [d for d in alla if d["kod"] == "GALLER"])]
        sd_framtida_saknas = len(framtida_2029)
        html = render_template("styrdokument.html", {
            "active": "huvudman" if user["roll"] == "HUVUDMAN" else "installningar", "user": user, "grupper": grupper, "sd_framtida_saknas": sd_framtida_saknas,
            "vid_behov_lista": vid_behov_lista, "framtida_2029": framtida_2029,
            "alla": alla, "mapp": mapp, "mapp_fel": mapp_fel, "stangda": stangda,
            "antal_underskrifter": antal_underskrifter
        })
        return Response(html, media_type="text/html")

    @app.get("/kalendarium")
    async def kalendarium_sida(request: Request):
        """Kalendariet: översyn av styrdokument, planen, lagwikin, gallring och egna avtal (användaren 2026-10-18)."""
        from . import kalendarium
        user = require_user(request)
        if user["roll"] not in ("ADMIN", "BESLUTSFATTARE"):
            raise HTTPException(403, "Kalendariet är för registratorn och beslutsfattarna.")
        conn = get_db()
        try:
            alla = kalendarium.for_roll(kalendarium.handelser(conn), user.get("rollkod") or user["roll"])
            arkiv_status = kalendarium.arkivmyndighet_status(conn)
            huvudman_kommun = kalendarium._installning(conn, "huvudman_kommuner")
            pub_tjanster = kalendarium.pub_behovs(conn)
            from . import styrdokument as _sd
            sd_alla = _sd.oversikt(conn)
            dpia = next(d["kod"] for d in sd_alla if d["nyckel"] == "konsekvensbedomning")
            # Bedömningen av skolans övriga behandlingar och deras konsekvensbedömningar (dpia.py).
            dpia_ovriga = sum(1 for d in sd_alla if d["kod"] != "GALLER" and (
                d["nyckel"] == "behov_konsekvensbedomning" or d["nyckel"].startswith("dpia_")))
        finally:
            conn.close()
        manader = []
        for h in alla:
            nyckel = "Försenat" if h["sen"] else f"{MANADER[h['datum'].month - 1].capitalize()} {h['datum'].year}"
            if not manader or manader[-1][0] != nyckel:
                manader.append((nyckel, []))
            manader[-1][1].append(h)
        # Brickan i den stängda rutan: nästa åtgärd och tiden dit (K2, 2026-11-12).
        idag = kalendarium._idag()
        nasta = None
        if alla:
            h = alla[0]
            dagar = (h["datum"] - idag).days
            if dagar < 0:
                tid = "försenat sedan 1 dag" if dagar == -1 else f"försenat sedan {-dagar} dagar"
            elif dagar == 0:
                tid = "i dag"
            elif dagar == 1:
                tid = "i morgon"
            else:
                tid = f"om {dagar} dagar"
            nasta = {"datum": h["datum"].isoformat(), "titel": h["titel"], "tid": tid,
                     "klass": "badge-fel" if h["sen"] else ("badge-varning" if h["snart"] else "")}
        html = render_template("kalendarium.html", {"active": "idag", "user": user, "manader": manader,
                                                    "snart": [h for h in alla if h["snart"]],
                                                    "nasta": nasta, "antal": len(alla),
                                                    "upprepa": kalendarium.UPPREPA,
                                                    "arkiv_status": arkiv_status,
                                                    "huvudman_kommun": huvudman_kommun,
                                                    "pub_tjanster": pub_tjanster,
                                                    "dpia": None if dpia == "GALLER" else dpia, "dpia_ovriga": dpia_ovriga,
                                                    "fore_2029": idag.year <= 2029})
        return Response(html, media_type="text/html")

    @app.get("/installningar/styrdokument/{nyckel}")
    async def styrdokument_sida(request: Request, nyckel: str):
        """Ett styrdokument: läget, texten att skriva under och det som väntar på underskrift. Rektorn arbetar här med
        planen mot kränkande behandling (S1, docs/plan/2026-11-13_sex_beslut.md)."""
        from . import styrdokument, styrdok_arbete
        from . import dpia as dpia_mod
        user = require_user(request)
        if not styrdokument.far_arbeta(user, nyckel):
            raise HTTPException(403, "Bara styrelsen, registratorn och systemadministratören arbetar med styrdokumenten.")
        if nyckel in ("ihp", "delegation") and user["roll"] == "HUVUDMAN":
            raise HTTPException(404, "Registratorn sköter dokumentet på en egen sida.")
        if nyckel == "ihp":
            return Response(status_code=303, headers={"Location": "/installningar/ihp"})
        if nyckel == "delegation":
            return Response(status_code=303, headers={"Location": "/installningar#beslutsratt"})
        conn = get_db()
        try:
            d = next((x for x in styrdokument.oversikt(conn) if x["nyckel"] == nyckel), None)
            if not d:
                raise HTTPException(404, "Dokumentet finns inte.")
            behandling = styrdokument._behandling(conn, nyckel)
            g = styrdokument.gallande(conn, nyckel)
            sd = styrdokument.vantar(conn, nyckel)
            # Ett dokument med flera möjliga beslut (valen): visa det valda, annars det som gäller eller väntar.
            valen = styrdokument.valen(nyckel)
            val = request.query_params.get("val") if request.query_params.get("val") in valen else None
            nu_val = (sd or g or {}).get("val") or (next(iter(valen)) if valen else None)
            if val and val != nu_val:
                text = styrdokument.mall_text(conn, nyckel, val)
            else:
                val = nu_val
                text = styrdok_arbete.arbetstext(conn, nyckel, val)
            # Styrelsens rum S2: låset och den senaste versionen.
            las = styrdok_arbete.las(conn, nyckel)
            versioner = conn.execute("SELECT COUNT(*) FROM styrdok_version WHERE nyckel = ?", (nyckel,)).fetchone()[0]
            version = styrdok_arbete.senaste(conn, nyckel)
            kommentarer = (styrdok_arbete.kommentarer(conn, nyckel) if user["roll"] in styrdok_arbete.KOMMENTERAR
                           else None)
            if kommentarer is not None and not user.get("visa_som_av"):  # den som "visar som" läser bara
                styrdok_arbete.sett(conn, nyckel, user)
            # Protokollet där beslutet står (S9).
            from . import styrelse_protokoll
            protokoll = styrelse_protokoll.for_styrdokument(conn, g["id"]) if g else None
            # Klar för beslut och underskrift i appen (S6): bara för styrelsen, registratorn och systemadministratören.
            beslut = None
            if sd and styrdok_arbete.i_appen(nyckel) and user["roll"] in styrdok_arbete.KOMMENTERAR:
                u_lista = styrdok_arbete.underskrifter(conn, sd["id"])
                beslut = {"underskrifter": u_lista, "antal": styrdok_arbete.antal_underskrifter(conn),
                          "jag": any(x["anvandare_id"] == user["id"] for x in u_lista),
                          "idag": styrdok_arbete._nu().date().isoformat()}
            if version:
                version["namn"] = styrdok_arbete._namn(conn, version["skapad_av"])
            publik = styrdokument.publiceras(conn, nyckel)
            inget_dso = styrdokument.inget_dataskyddsombud(conn)
            eht_plan_stat = None
            if nyckel == "plan_krankande":
                from . import eht_statistik as _eht_stat
                eht_plan_stat = _eht_stat.plan_sammanfattning(conn)
            kan_koppla = styrdokument.far_koppla(user, nyckel)
            kandidater = styrdokument.kandidat_handlingar(conn, nyckel) if kan_koppla else []
            beslut_kand = styrdokument.beslut_kandidater(conn) if kan_koppla else {"handlingar": [], "arenden": [], "senaste": ""}
            beslut_ref_info = styrdokument.beslut_info(conn, g) if g else None
        finally:
            conn.close()
        html = render_template("styrdokument_sida.html", {
            "active": {"ADMIN": "installningar", "HUVUDMAN": "huvudman"}.get(user["roll"], "eht"), "user": user, "d": d, "g": g, "sd": sd, "text": text, "luckor": styrdokument.luckor(text),
            "publik": publik, "valbar": nyckel in styrdokument.VALBAR_PUBLICERING and user["roll"] == "ADMIN",
            "valen": valen, "val": val, "galler_val": valen.get((g or {}).get("val") or ""),
            "accept": styrdokument.ACCEPT, "las": las, "versioner": versioner, "version": version, "kommentarer": kommentarer, "beslut": beslut, "protokoll": protokoll,
            "i_appen": styrdok_arbete.i_appen(nyckel),
            "kan_koppla": kan_koppla, "kandidater": kandidater, "beslut_kand": beslut_kand, "beslut_ref_info": beslut_ref_info,
            "eht_plan_stat": eht_plan_stat, "behandling": behandling,
            "ai_pagar": bool(behandling) and dpia_mod.pagar(behandling),
            # Texten ger dataskyddsombudet en uppgift, men skolan har inget.
            "dso_saknas": bool(inget_dso) and bool(re.search(r"ataskyddsombudet\b", text)),
            # Rektorn har ingen översikt över styrdokumenten: tillbaka till planen.
            "tillbaka_till": ("/installningar/styrdokument", "Till Styrdokument") if user["roll"] in styrdokument.ARBETAR
            else ("/plan-mot-krankande-behandling", "Till planen")})
        return Response(html, media_type="text/html")

    @app.get("/installningar/lagwiki")
    async def lagwiki_sida(request: Request):
        """Lagwikin hålls aktuell: läget, inställningen och förslagen att godkänna."""
        from . import lagkallor
        from .katalog import ladda_wiki
        user = require_user(request)
        if user["roll"] != "ADMIN":
            raise HTTPException(403, "Bara registratorn hanterar lagwikins uppdateringar.")
        conn = get_db()
        try:
            lagkallor.forbered(conn)
            s = conn.execute("SELECT * FROM lagkalla_koll WHERE status = 'KLAR' ORDER BY id DESC LIMIT 1").fetchone()
            senast = dict(s) if s else None
            if senast:
                senast["resultat"] = json.loads(senast["resultat_json"] or "{}")
            rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'lagwiki_intervall'").fetchone()
            intervall = rad[0] if rad else "AR"
            sidor = ladda_wiki()
            forslag = []
            for f in conn.execute("SELECT * FROM wiki_forslag WHERE status = 'VANTAR' ORDER BY id"):
                f = dict(f)
                f["titel"] = sidor.get(f["sida"], {}).get("titel", f["sida"])
                f["andringar"] = json.loads(f["andringar_json"])
                f["ny_text"] = f["ny_text"] or f["gammal_text"]
                f["skillnad"] = lagkallor.skillnad(f["gammal_text"], f["ny_text"])
                f["andrar"] = f["ny_text"].strip() != f["gammal_text"].strip()
                forslag.append(f)
        finally:
            conn.close()
        html = render_template("lagwiki.html", {"active": "installningar", "user": user, "senast": senast, "intervall": intervall,
                                                "intervaller": lagkallor.INTERVALL, "kallor": lagkallor.KALLOR,
                                                "forslag": forslag, "pagar": lagkallor.pagar()})
        return Response(html, media_type="text/html")

    @app.get("/installningar/lagwiki/lage")
    async def lagwiki_lage(request: Request):
        from . import lagkallor
        user = require_user(request)
        if user["roll"] != "ADMIN":
            raise HTTPException(403, "Bara registratorn hanterar lagwikins uppdateringar.")
        if lagkallor.pagar():
            lage, headers = {"kod": "arbetar", "text": "Diariet hämtar lagtexten och jämför den med wikin. Det tar någon minut."}, {}
        else:
            lage, headers = {"kod": "klar", "text": "Kontrollen är klar."}, {"HX-Trigger": "ai-klar"}
        html = render_template("_ai_lage.html", {"lage": lage, "hid": "lagwiki", "liten": False,
                                                 "url": "/installningar/lagwiki/lage", "form": "lagwiki-form"})
        return Response(content=html, media_type="text/html", headers=headers)

    @app.get("/installningar")
    async def installningar_page(request: Request):
        """Inställningssida för ADMIN."""
        user = require_user(request)
        if user["roll"] != "ADMIN":
            raise HTTPException(403, "Bara registratorn kan öppna inställningarna.")
        
        import os
        from .katalog import CONTENT_DIR
        
        # Läs teman.json
        with open(os.path.join(CONTENT_DIR, "teman.json"), encoding="utf-8") as fh:
            teman = json.load(fh)
        
        # Hämta inställningar
        conn = get_db()
        try:
            settings = {}
            for row in conn.execute("SELECT nyckel, varde FROM installning"):
                settings[row["nyckel"]] = row["varde"]
            from .styrdokument import inget_dataskyddsombud
            inget_dso = inget_dataskyddsombud(conn)
            sparad_tema = settings.get("tema")
            huvudman_namn = settings.get("huvudman_namn", "")
            huvudman_postadress = settings.get("huvudman_postadress", "")
            huvudman_epost = settings.get("huvudman_epost", "")
            anvandare = [dict(r) for r in conn.execute(
                "SELECT a.id, a.namn, a.roll, a.delegation_ref, a.aktiv, a.far_besluta, a.aktiverad_at, "
                "a.franvarande_till, a.ersattare_id, a.uppdrag, "
                "(SELECT MAX(ts) FROM audit_logg l WHERE l.tabell = 'anvandare' AND l.rad_id = CAST(a.id AS TEXT) AND l.atgard = 'INLOGG') AS senast, "
                "(SELECT COUNT(*) FROM aktivering k WHERE k.anvandare_id = a.id AND k.forbrukad_at IS NULL"
                " AND k.gjord_for = 'LOSEN') AS pagaende, (a.losen_hash IS NOT NULL) AS har_losen, a.epost "
                "FROM anvandare a ORDER BY a.aktiv DESC, a.roll, a.namn")]
            from . import auth as _auth, delegation, semesterlage as _semesterlage
            anv_namn = {a["id"]: a["namn"] for a in anvandare}
            for a in anvandare:
                a["roller"] = _auth.anvandarens_roller(conn, a["id"], a["roll"])
                a["extra_roller"] = [r for r in a["roller"] if r != a["roll"]]
                a["lediga_roller"] = [r for r in _auth._ROLL_ORDNING if r not in a["roller"]]
                a["kan_besluta"] = bool(a["aktiv"]) and delegation.kan_besluta(a["roll"], a["far_besluta"])
                a["franvarande_aktiv"] = _semesterlage.ar_franvarande(a)
                a["ersattare_namn"] = anv_namn.get(a["ersattare_id"]) if a["ersattare_id"] else None
                a["kan_franvaro"] = bool(a["aktiv"]) and a["roll"] in _semesterlage.FRANVARO_ROLLER
            deleg, utkast, deleg_vantar = delegation.galler(conn), delegation.utkast(conn), delegation.vantande(conn)
            if utkast:
                utkast["kod"] = delegation.kontrollkod(utkast)
            med_ratt = delegation.personer_med_ratt(conn)
            aterk = delegation.aterkallelse_utkast(conn)
            avbrutna = delegation.avbrutna_utkast(conn)
            if aterk:
                aterk["kod"] = delegation.kontrollkod(aterk)
                aterk["ids"] = [p["id"] for p in aterk["personer"]]
            from .service import mal_dagar, STANDARD_KAMMARRATT, STATENS_AVGIFTER
            mal = mal_dagar(conn)
            from . import backup as backup_modul
            backup = backup_modul.oversikt(conn)  # samma läge och varningar som på sidan Säkerhetskopia
            from . import ihp as ihp_modul
            ihp_gallande = ihp_modul.gallande(conn)
            from . import styrdokument as _sd
            sd_akt, sd_framtid = _sd.aktuella(conn)
            sd_lage = Counter(d["kod"] for d in sd_akt if not (d["kod"] == "SAKNAS" and d.get("vid_behov")))
            sd_framtid_saknas = sum(1 for d in sd_framtid if d["kod"] != "GALLER")
            from .ovningslage import ovningslage_pa
            ovningslage = ovningslage_pa(conn)
            sd_mapp, sd_mapp_fel = _sd._installning(conn, "styrdokument_mapp"), _sd._installning(conn, "styrdokument_mapp_fel")
            avgift_beslut = _sd.avgifter_i_beslutet(conn)
            from . import lagkallor as _lk
            _lk.forbered(conn)
            lagwiki_forslag = conn.execute("SELECT COUNT(*) FROM wiki_forslag WHERE status = 'VANTAR'").fetchone()[0]
            _s = conn.execute("SELECT klar_at FROM lagkalla_koll WHERE status = 'KLAR' ORDER BY id DESC LIMIT 1").fetchone()
            lagwiki_senast = _s[0] if _s else None
            from .service import ai_traffsakerhet
            traffsakerhet = ai_traffsakerhet(conn)
            from . import kallor as _kallor
            inlamningsmappar, mapp_lage = _kallor.mappar(conn), _kallor.lage(conn)
            # Vägar in i diariet, flyttad hit från Skapa (docs/plan/2026-11-14_skapa.md, D). "Kommer senare" visas inte.
            kallor_lista = [k for k in _kallor.lista(conn) if k["status"] != "KOMMER"]
            from datetime import datetime as _dtm
            from zoneinfo import ZoneInfo as _ZI
            _datum = _dtm.now(_ZI("Europe/Stockholm")).date().isoformat()
            mapp_idag = {m["sokvag"]: _kallor.idag(mapp_lage.get(m["sokvag"]), _datum) for m in inlamningsmappar}
            # Skolregistret (Google Workspace). Nyckeln skickas aldrig till mallen.
            from . import skolregister as _skolregister
            skolregister_varde = {n: settings.get(n, "") for n in
                                  ("google_admin", "google_elev_ou", "google_personal_ou",
                                   "google_mentor_prefix", "eht_huvudman_epost", "eht_anmal_doman", "lamna_in",
                                   "eht_anmalan")}
            skolregister_nyckel_sparat = bool(settings.get("google_nyckel"))
            skolregister_senast = _skolregister.senast(conn)
            # Vårdnadshavarna från InfoMentor (import av en fil).
            from . import infomentor as _infomentor
            infomentor_senast = _infomentor.senast(conn)
            # Filimport och manuella rader i skolregistret (P3-EXT-05 + P4-EXT-02).
            from . import skolregister_import as _si
            skolregister_import_senast = _si.senast(conn)
            skolregister_personal = [dict(r) for r in conn.execute(
                "SELECT id, namn, titel FROM person WHERE typ = 'PERSONAL' AND aktiv = 1 ORDER BY namn"
            )]
            skolregister_icke_google = [dict(r) for r in conn.execute(
                "SELECT id, typ, kalla, namn, klass, titel, enhet, epost, aktiv FROM person "
                "WHERE kalla IN ('IMPORT', 'MANUELL') AND typ IN ('ELEV', 'PERSONAL') "
                "ORDER BY aktiv DESC, typ, klass, namn LIMIT 200"
            )]
            skolregister_antal = {
                "elever": conn.execute("SELECT COUNT(*) FROM person WHERE typ = 'ELEV' AND aktiv = 1").fetchone()[0],
                "personal": conn.execute("SELECT COUNT(*) FROM person WHERE typ = 'PERSONAL' AND aktiv = 1").fetchone()[0],
            }
            epost_karantan_antal = conn.execute("SELECT COUNT(*) FROM epost_karantan").fetchone()[0]
            from . import diariemapp as _diariemapp
            dm = _diariemapp.sida_data(conn)  # diariemappen på filservern (03-spec §10); aldrig lösenordet
        finally:
            conn.close()
        
        # Förhandsvisning?
        tema_forhand = request.query_params.get("tema", "")
        if tema_forhand not in {t["id"] for t in teman["teman"]}:
            tema_forhand = ""
        
        # Kontrollera om användaren har ett eget tema
        conn2 = get_db()
        try:
            row = conn2.execute("SELECT tema FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
            eget_tema = bool(row and row["tema"])
            eget_tema_namn = next((t["namn"] for t in teman["teman"] if row and t["id"] == row["tema"]), "")
        finally:
            conn2.close()
        
        # E-post (användaren 2026-10-14): miljövariabeln på servern vinner över inställningen.
        # Lösenordet skickas aldrig till mallen, bara om det finns sparat.
        from . import epost
        epost_visning = {n: (os.environ.get(epost.MILJO[k]) or settings.get(n, ""))
                         for k, n in epost.NYCKEL.items() if k != "pass"}
        epost_env = sorted(n for k, n in epost.NYCKEL.items() if os.environ.get(epost.MILJO[k]))
        epost_pass_sparat = bool(settings.get("smtp_pass"))
        from .service import KAMMARRATTER

        utvalda_teman, fler_teman, fler_teman_oppen = _dela_teman(
            teman["teman"], aktiva=(sparad_tema, tema_forhand)
        )
        html = render_template("installningar.html", {
            "ai_namn": settings.get("ai_namn") or "",
            "ai_visning": f"{settings['ai_namn']} (AI)" if settings.get("ai_namn") else "AI-assistenten",
            "active": "installningar",
            "epost": epost_visning,
            "epost_env": epost_env,
            "epost_pass_sparat": epost_pass_sparat,
            "imap_pa": settings.get("imap_pa", ""), "imap_host": settings.get("imap_host", ""),
            "imap_lage": json.loads(settings.get("imap_lage") or "{}"),
            "epost_karantan_pa": settings.get("epost_karantan_pa", "1") != "0",
            "epost_karantan_antal": epost_karantan_antal,
            "epost_regler_antal": len(json.loads(settings.get("epost_ignorera") or "[]")),
            "user": user,
            "backup": backup,
            "dm": dm,
            "inlamningsmappar": inlamningsmappar, "mapp_lage": mapp_lage,
            "kallor": kallor_lista,
            "mapp_fel": [k for k, v in mapp_lage.items() if (v or {}).get("fel")], "mapp_spara_dagar": _kallor.SPARA_DAGAR,
            "mapp_idag": mapp_idag, "mapp_idag_inlasta": sum(d["inlasta"] for d in mapp_idag.values()),
            "mapp_idag_fel": sum(len(d["fel"]) for d in mapp_idag.values()), "mapp_skylt_pa": _kallor.SKYLT_PA,
            "mapp_skylt_av": _kallor.SKYLT_AV, "mapp_index": _kallor.INDEX,
            "ihp_gallande": ihp_gallande, "sd_lage": sd_lage, "sd_framtid_saknas": sd_framtid_saknas,
            "ovningslage_aktiv": ovningslage, "sd_mapp": sd_mapp, "sd_mapp_fel": sd_mapp_fel,
            "lagwiki_forslag": lagwiki_forslag, "lagwiki_senast": lagwiki_senast,
            "teman": utvalda_teman,
            "fler_teman": fler_teman,
            "fler_teman_oppen": fler_teman_oppen,
            "standard_id": teman["standard"],
            "tema_bild_startsidor": settings.get("tema_bild_startsidor", "av") == "pa",
            "sparad_tema": sparad_tema,
            "tema_forhand": tema_forhand,
            "eget_tema": eget_tema, "eget_tema_namn": eget_tema_namn,
            "uppgifter": [{"nyckel": n, "etikett": e, "varde": settings.get(n, "")} for n, _, e in UPPGIFTER],
            "avgift_kopia_kr_per_sida": settings.get("avgift_kopia_kr_per_sida", ""),
            "avgift_fri_sidor": settings.get("avgift_fri_sidor", ""),
            "avgift_grund_kr": settings.get("avgift_grund_kr", ""),
            "avgift_sammanfattning": avgift_text(settings),
            "avgift_statens": all(settings.get(k) == v for k, v in STATENS_AVGIFTER.items()),
            "statens_avgifter": STATENS_AVGIFTER,
            "avgift_exempel": _avgift_exempel(settings),
            "avgift_beslut": avgift_beslut,
            "swish_nummer": settings.get("swish_nummer", ""),
            "betalsatt_avgift": settings.get("betalsatt_avgift", ""),
            "mal_utan": mal["utan"], "mal_med": mal["med"],
            "ai_arbetstid_fran": settings.get("ai_arbetstid_fran", "22:00"),
            "ai_arbetstid_till": settings.get("ai_arbetstid_till", "06:00"),
            "sekretess_tid": settings.get("sekretess_tid", "direkt"),
            "auto_godkann": settings.get("auto_godkann", "av"),
            "inget_dso": inget_dso,
            "portal": settings.get("portal", "av"),
            "kammarratt": settings.get("kammarratt", ""), "standard_kammarratt": STANDARD_KAMMARRATT,
            "kammarratter": KAMMARRATTER,
            "huvudman_storlek": settings.get("huvudman_storlek", ""),
            "huvudman_orgnr": settings.get("huvudman_orgnr", ""),
            "fyra_ogon": settings.get("fyra_ogon") == "1",
            "anvandare": anvandare, "deleg": deleg, "deleg_vantar": deleg_vantar, "utkast": utkast, "med_ratt": med_ratt, "aterk": aterk, "avbrutna": avbrutna,
            "traffsakerhet": traffsakerhet, "falt_namn": FALT_NAMN,
            "skolregister": skolregister_varde, "skolregister_nyckel_sparat": skolregister_nyckel_sparat,
            "skolregister_senast": skolregister_senast,
            "infomentor_senast": infomentor_senast,
            "skolregister_import_senast": skolregister_import_senast,
            "skolregister_personal": skolregister_personal,
            "skolregister_icke_google": skolregister_icke_google,
            "skolregister_antal": skolregister_antal,
        })
        return Response(html, media_type="text/html")

    # Help pages
    import re
    from .katalog import CONTENT_DIR


    @app.get("/sakerhetskopia")
    async def sakerhetskopia_page(request: Request):
        user = require_user(request)
        if not user.get("sysadmin"):
            raise HTTPException(403, "Bara systemadministratören sköter säkerhetskopiorna.")
        conn = get_db()
        try:
            from . import backup, signatur
            from .godkannande import vantande, lista
            o = backup.oversikt(conn)
            kopior = backup.kopior(conn)
            exporter = backup.exporter(conn)
            nycklar = backup.gpg_nycklar()
            molnmal = backup.rclone_mal()
            jobb_id = None
            try:
                jobb_id = int(request.query_params.get("jobb", ""))
            except (ValueError, TypeError):
                pass
            godk_vantande = vantande(conn)
            godk_senaste = [g for g in lista(conn, 5) if g["status"] != "VANTAR"]
            from .sakerhetskopia import krypterar_med
            from .service import stockholm_now
            from .utdrag import FORMAT as UTDRAG_FORMAT
            html = render_template("sakerhetskopia.html", {
                "active": "installningar",
                # En nyckel kan stå i inställningarna (Säkerhetskopia) eller i miljön.
                "kan_kryptera": krypterar_med(backup.varde(conn, "backup_mottagare")) is not None,
                "user": user,
                "o": o,
                "kopior": kopior,
                "exporter": exporter,
                # Plan 2026-12-11_nyckelstatus_och_namngivna_elever, 1.2–1.3: bara visning. Betrodda nycklar läggs till
                # på servern, aldrig härifrån (se signatur.py).
                "signering": {"publik": signatur.publik_nyckel(backup._db_path(conn)),
                              "betrodda": signatur.betrodda(backup._db_path(conn)),
                              "mapp": signatur.betrodda_mapp(backup._db_path(conn))},
                "utdrag_format": UTDRAG_FORMAT,
                "period_fran": f"{stockholm_now().year}-01-01", "period_till": stockholm_now().date().isoformat(),
                "nycklar": nycklar,
                "molnmal": molnmal,
                "jobb_id": jobb_id,
                # Jobbet man just startade (också om det redan är klart), annars det som pågår.
                "visa_jobb": (backup.jobb(conn, jobb_id) if jobb_id else None) or o["aktivt_jobb"],
                "godk_vantande": godk_vantande,
                "godk_senaste": godk_senaste,
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/sakerhetskopia/jobb/{id}")
    async def sakerhetskopia_jobb(request: Request, id: int):
        user = require_user(request)
        if not user.get("sysadmin"):
            raise HTTPException(403, "Bara systemadministratören sköter säkerhetskopiorna.")
        conn = get_db()
        try:
            from . import backup
            j = backup.jobb(conn, id)
            if j is None:
                raise HTTPException(404, "Jobbet finns inte.")
            html = render_template("_jobb.html", {"j": j})
            if j["status"] in ("KLAR", "FEL") and request.headers.get("HX-Request"):
                # Jobbet är klart: ladda om sidan, så att listor, knappar och läget stämmer.
                return Response(html, media_type="text/html", headers={"HX-Refresh": "true"})
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/sakerhetskopia/ladda-ner")
    async def sakerhetskopia_ladda_ner(request: Request):
        user = require_user(request)
        if not user.get("sysadmin"):
            raise HTTPException(403, "Bara systemadministratören sköter säkerhetskopiorna.")
        from fastapi.responses import FileResponse
        from starlette.background import BackgroundTask
        conn = get_db()
        try:
            from . import backup
            namn = request.query_params.get("namn", "")
            exporter = backup.exporter(conn)
            # Validate: name must be exactly in the exporter list
            if not any(e["namn"] == namn for e in exporter):
                raise HTTPException(404, "Exporten finns inte.")
            # Find the entry
            exp = next(e for e in exporter if e["namn"] == namn)
            sokvag = exp["sokvag"]
            typ = exp["typ"]
            with conn:
                from .db import logg
                logg(conn, "ANVANDARE", "EXPORT", "backup", None, kanal="nedladdning",
                     aktor_id=str(user["id"]), efter=json.dumps({"namn": namn}))
            if typ == "EXPORT_KRYPTERAD":
                return FileResponse(sokvag, media_type="application/pgp-encrypted",
                                    headers={"Content-Disposition": f'attachment; filename="{namn}"'})
            if typ == "UTDRAG":
                mime = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if namn.endswith(".xlsx")
                        else "application/zip")
                return FileResponse(sokvag, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{namn}"'})
            else:
                # Make a tar.gz of the folder
                import tarfile
                import tempfile
                import os
                tmp = tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False)
                tmp.close()
                with tarfile.open(tmp.name, "w:gz") as tar:
                    tar.add(sokvag, arcname=namn)
                return FileResponse(tmp.name, media_type="application/gzip",
                                    headers={"Content-Disposition": f'attachment; filename="{namn}.tar.gz"'},
                                    background=BackgroundTask(os.unlink, tmp.name))
        finally:
            conn.close()

    ALLOWED_MAPPS = {"handbok", "externa", "dokument", "onboarding"}

    @app.get("/hjalp/{mapp}/{namn}")
    async def hjalp_page(request: Request, mapp: str, namn: str):
        # Validate mapp
        if mapp not in ALLOWED_MAPPS:
            raise HTTPException(404, "Sidan finns inte.")
        
        # Validate namn
        if not re.match(r'^[a-z0-9_]+$', namn):
            raise HTTPException(404, "Sidan finns inte.")
        # Planen är en egen sida sedan 2026-09-28; den gamla mallen är borttagen (användaren 2026-10-18).
        if mapp == "dokument" and namn == "informationshanteringsplan":
            return Response(status_code=303, headers={"Location": "/ihp"})
        
        # Determine file path
        if mapp == "onboarding":
            full_path = os.path.join(CONTENT_DIR, "onboarding.md")
        else:
            full_path = os.path.join(CONTENT_DIR, mapp, f"{namn}.md")
        
        if not os.path.exists(full_path):
            raise HTTPException(404, "Sidan finns inte.")
        
        # Require login except for externa (beskrivning_16e_utkast visas bara för inloggade före beslut)
        user = get_user(request)
        if mapp != "externa" and not user:
            user = require_user(request)
        if mapp == "externa" and namn == "beskrivning_16e_utkast" and not user:
            from . import styrdokument as _sd_pub
            _c_pub = get_db()
            try:
                if _sd_pub.gallande(_c_pub, "beskrivning_16e"):
                    return Response(status_code=303, headers={"Location": "/styrdokument/beskrivning_16e"})
            finally:
                _c_pub.close()
            raise HTTPException(404, "Beskrivningen är inte fastställd ännu.")
        
        with open(full_path, 'r') as fh:
            md_content = fh.read()
        # Mallarnas huvud (id, kategori, variabler …) före första "---" är data, inte text.
        if re.match(r"[a-z_]+: ", md_content) and "\n---\n" in md_content:
            md_content = md_content.split("\n---\n", 1)[1].lstrip()
        
        # Get heading
        heading = namn
        for line in md_content.split('\n'):
            if line.startswith('# '):
                heading = line[2:].strip()
                break
        
        # Ett styrdokument: visa den underskrivna versionen som gäller, annars mallen med ett tydligt besked.
        notis = ""
        from . import styrdokument
        if mapp == "dokument" and namn in styrdokument.MALL and styrdokument.MALL[namn] == f"dokument/{namn}":
            conn = get_db()
            try:
                g = styrdokument.gallande(conn, namn)
            finally:
                conn.close()
            import html as _h
            if g:
                md_content = g["text_md"]
                notis = (f'<p class="notis klar" role="status">Gäller sedan {_h.escape(datum_filter(g["registrerad_at"]))}. '
                         f'<a href="/handlingar/{g["handling_id"]}">Det underskrivna dokumentet</a>.</p>')
            else:
                notis = ('<p class="notis varning" role="status">Det här är mallen. Styrelsen har inte fastställt dokumentet än.'
                         + (f' <a href="/installningar/styrdokument/{namn}">Gör dokumentet för underskrift</a>.'
                            if user and user["roll"] == "ADMIN" else "") + "</p>")

        # Rubriken visas som sidans enda h1; ta bort den ur brödtexten.
        html_content = notis + fyll_uppgifter(render_markdown(re.sub(r"(?m)\A\s*# .*\n", "", md_content, count=1)))

        mapp_etiketter = {
            "externa": "För allmänheten",
            "handbok": "Handbok",
            "dokument": "Dokument",
            "onboarding": "Introduktion",
        }
        relaterade = []
        if mapp == "externa":
            relaterade = [
                x for x in _hjalp_items("externa", os.path.join(CONTENT_DIR, "externa"))
                if x["namn"] != namn and (user is not None or x["namn"] != "beskrivning_16e_utkast")
            ]

        html = render_template("hjalp_sida.html", {
            "active": "hjalp",
            "user": user,
            "heading": heading,
            "content": html_content,
            "mapp_etikett": mapp_etiketter.get(mapp, ""),
            "relaterade": relaterade,
        })
        return Response(html, media_type="text/html")
