"""Porten till Lämna in och hjälpen på sidan (P1–P9, docs/plan/2026-11-19_porten.md).

Personen skriver sin e-postadress på jobbet och får en länk (30 minuter, en gång). Knappen på länkens sida sätter kakan
lamna_in, som gäller i 12 timmar i den webbläsaren. Elevernas adresser (fornamn.efternamn.elev@...) får aldrig en länk.
Bara hash av koderna sparas. Hjälpen (Fråga {namn} (AI)) svarar på frågor om lathunden och sidan; den ser inga filer,
utkast eller ärenden. Meddelandena tas bort med sessionen."""
import asyncio
import hashlib
import os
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
SCHEMA = {"type": "object", "properties": {"svar": {"type": "string", "maxLength": 1200}}, "required": ["svar"]}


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


def _system(conn):
    from . import assistent
    from .inlamning import lathund_md
    namn = assistent.visning(conn)
    return (f"Du är {namn}, AI-assistenten på skolans sida Personalingång. Du pratar med en anställd på skolan. Hjälp personen "
            "att förstå vad som ska lämnas in till skolans diarium och hur sidan fungerar. Var vänlig och skriv kort på enkel "
            "svenska: högst fyra meningar. Följ lathunden nedan och hitta inte på egna regler. Är du osäker, säg att "
            "personen kan lämna in för bedömning: registratorn bedömer. Du ser inga filer, anmälningar eller ärenden och "
            "kan inte lämna in något åt personen. Skriv inga namn på elever eller andra personer. Säg inte att du är en "
            "människa.\n\nSå fungerar sidan: under Registrera uppgifter väljer personen Kränkning (allvarlig eller upprepad "
            "kränkande behandling eller personal mot elev — enklare, enstaka kränkningar som löses på plats behöver inte "
            "registreras), Oro för barn eller elev (frånvaro, psykisk ohälsa, hemsituation, behov av stöd eller annan oro "
            "till elevhälsan; även bitskador eller liknande mellan barn kan behöva bedömas som oro/tillbud/olycksfall), "
            "Olycksfall (olycka eller tillbud, till exempel en skada på gården eller i verksamheten) eller Handling (mejl, "
            "brev, beslut, avtal eller protokoll till diariet). Under Hämta uppgifter ber personen om uppgifter ur diariet "
            "för sitt arbete; registratorn, rektorn eller elevhälsan prövar, och svaret finns under Dina begäranden. "
            "Stödda format är PDF, Word/Excel/PowerPoint, JPG/PNG, skärmbilder (även av SMS) och sparade mejl (.eml). "
            "Outlook-mejl (.msg) och iPhone-bilder (.heic) bör sparas som .eml/PDF respektive JPG/PNG före inlämning. "
            "För filer drar personen filerna till rutan, skriver kort vad det är, väljer om det kom in till skolan eller "
            "skrevs här, hur det kom in och datumet. Sedan kontrollerar personen och lämnar in, och får ett kvitto med "
            "e-post.\n\nLathunden:\n\n" + lathund_md())


async def fraga(conn, s, text, llm=None):
    """Personens fråga och assistentens svar. Namn ur skolans register sparas som [namn] (P7)."""
    from . import agent
    from .eht_komplettera import utan_namn
    text = utan_namn(conn, text)
    with conn:
        conn.execute("INSERT INTO porten_rad (porten_id, fran, text, skapad_at) VALUES (?, 'PERSON', ?, ?)", (s["id"], text, _tid()))
    historik = "\n".join(f"{'Personen' if r['fran'] == 'PERSON' else 'Du'}: {r['text']}" for r in rader(conn, s["id"])[-12:])
    try:
        if llm is None:
            ut = await asyncio.wait_for(
                agent.ask_llm("Samtalet hittills:\n" + historik + "\n\nSkriv ditt nästa svar.", _system(conn), SCHEMA, tank=False),
                timeout=25,
            )
        else:
            ut = await llm("Samtalet hittills:\n" + historik + "\n\nSkriv ditt nästa svar.", _system(conn), SCHEMA)
    except Exception as e:  # noqa: BLE001 – personen får ett svar ändå
        print(f"porten {s['id']}: inget svar: {type(e).__name__}: {e}")
        ut = {}
    svar = utan_namn(conn, " ".join(str((ut or {}).get("svar") or "").split()))[:1200]
    if not svar:
        svar = "Jag kan inte svara just nu. Försök igen om en stund, eller fråga registratorn."
    with conn:
        conn.execute("INSERT INTO porten_rad (porten_id, fran, text, skapad_at) VALUES (?, 'AI', ?, ?)", (s["id"], svar, _tid()))
