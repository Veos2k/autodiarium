"""Styrelsens rum (docs/plan/2026-12-14_styrelsens_rum.md): styrelsen, registratorn och systemadministratören arbetar
med styrdokumenten i diariet.

Versioner, utcheckning och incheckning (S2). Ett dokument redigeras bara av den som har checkat ut det: låset har en
tidsgräns, och två personer kan aldrig skriva i samma dokument samtidigt (B2, beslut av användaren 2026-12-14). Varje
incheckning med ändringar ger en ny version med nummer, vem, när och en rad om vad som ändrades.

Låsets tider är F3 (förslag, inte beslutat): 30 minuter, förlängs av pulsen från redigeringssidan, som längst 8 timmar.
Ett lås som har löpt ut är fritt. Den som förlorar låset kan inte spara; servern sparar ingen osparad text (F4).
"""
import difflib
import json
from datetime import datetime, timedelta

from . import styrdokument
from .db import logg
from .service import stockholm_now

LAS_MINUTER = 30
LAS_MAX_TIMMAR = 8
EGNA_SIDOR = ("ihp", "delegation")  # informationshanteringsplanen och delegationen har registratorns egna sidor


def _nu():
    return stockholm_now()


class Upptaget(RuntimeError):
    """Någon annan har dokumentet, eller låset är förlorat: 409."""


class Fel(ValueError):
    """Fel indata: ValueError(fält, text), 400 med X-Fel-Falt."""


def kontrollera(conn, nyckel):
    """Dokumentet finns och redigeras här, annars LookupError."""
    if nyckel in EGNA_SIDOR or not styrdokument.titel(conn, nyckel):
        raise LookupError("Dokumentet finns inte.")


def klockslag(iso, nu=None):
    """"kl. 14.30", med datum om det inte är i dag."""
    t = datetime.fromisoformat(iso)
    nu = nu or _nu()
    tid = f"kl. {t:%H.%M}"
    return tid if t.date() == nu.date() else f"{t.day}/{t.month} {tid}"


def _namn(conn, anvandare_id):
    r = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (anvandare_id,)).fetchone()
    return r[0] if r else "(borttagen)"


# --- Låset ---------------------------------------------------------------------------------------------------------

def las(conn, nyckel):
    """Låset som gäller nu: anvandare_id, namn, sedan, till och till_text ("kl. 14.30"). None när dokumentet är ledigt."""
    r = conn.execute("SELECT * FROM styrdok_las WHERE nyckel = ?", (nyckel,)).fetchone()
    if not r or datetime.fromisoformat(r["till"]) <= _nu():
        return None
    return {**dict(r), "namn": _namn(conn, r["anvandare_id"]), "till_text": klockslag(r["till"])}


def alla_las(conn):
    """{nyckel: las} för de dokument som är utcheckade nu."""
    return {n: x for n in [r[0] for r in conn.execute("SELECT nyckel FROM styrdok_las")] if (x := las(conn, n))}


def _till(sedan, nu):
    return min(nu + timedelta(minutes=LAS_MINUTER), sedan + timedelta(hours=LAS_MAX_TIMMAR))


def checka_ut(conn, nyckel, user):
    """Ta låset. Upptaget om någon annan har det. Har personen det redan förlängs det."""
    kontrollera(conn, nyckel)
    nu = _nu()
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        r = conn.execute("SELECT * FROM styrdok_las WHERE nyckel = ?", (nyckel,)).fetchone()
        if r and datetime.fromisoformat(r["till"]) > nu:
            if r["anvandare_id"] != user["id"]:
                raise Upptaget(f"Dokumentet är utcheckat av {_namn(conn, r['anvandare_id'])} till "
                               f"{klockslag(r['till'], nu)}.")
            conn.execute("UPDATE styrdok_las SET till = ? WHERE nyckel = ?",
                         (_till(datetime.fromisoformat(r["sedan"]), nu).isoformat(), nyckel))
            return las(conn, nyckel)
        conn.execute("INSERT OR REPLACE INTO styrdok_las (nyckel, anvandare_id, sedan, till) VALUES (?, ?, ?, ?)",
                     (nyckel, user["id"], nu.isoformat(), _till(nu, nu).isoformat()))
        logg(conn, "ANVANDARE", "CREATE", "styrdok_las", nyckel, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": nyckel, "las": "UTCHECKAT"}))
    return las(conn, nyckel)


def _mitt(conn, nyckel, user):
    """Låsraden om den är personens och gäller. Annars Upptaget: hen kan inte spara (F4)."""
    r = conn.execute("SELECT * FROM styrdok_las WHERE nyckel = ?", (nyckel,)).fetchone()
    if not r or r["anvandare_id"] != user["id"] or datetime.fromisoformat(r["till"]) <= _nu():
        raise Upptaget("Du har inte längre dokumentet, så ändringarna sparas inte. Kopiera din text innan du lämnar "
                       "sidan, och checka ut dokumentet igen.")
    return r


def puls(conn, nyckel, user):
    """Redigeringssidan är öppen: förläng låset. Returnerar låset, eller None om personen inte längre har det."""
    try:
        r = _mitt(conn, nyckel, user)
    except Upptaget:
        return None
    with conn:
        conn.execute("UPDATE styrdok_las SET till = ? WHERE nyckel = ?",
                     (_till(datetime.fromisoformat(r["sedan"]), _nu()).isoformat(), nyckel))
    return las(conn, nyckel)


def slapp(conn, nyckel, user):
    """Släpp låset utan att spara."""
    kontrollera(conn, nyckel)
    _mitt(conn, nyckel, user)
    with conn:
        conn.execute("DELETE FROM styrdok_las WHERE nyckel = ?", (nyckel,))
        logg(conn, "ANVANDARE", "DELETE", "styrdok_las", nyckel, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": nyckel, "las": "SLAPPT_UTAN_ATT_SPARA"}))


# --- Versioner -----------------------------------------------------------------------------------------------------

def senaste(conn, nyckel):
    r = conn.execute("SELECT * FROM styrdok_version WHERE nyckel = ? ORDER BY nr DESC LIMIT 1", (nyckel,)).fetchone()
    return dict(r) if r else None


def arbetstext(conn, nyckel, val=None):
    """Texten som man arbetar med: den senaste versionen, annars utkastet eller det gällande dokumentet, annars mallen
    (med styrelsens val, när mallen har flera)."""
    v = senaste(conn, nyckel)
    if v:
        return v["text_md"]
    d = styrdokument.utkast(conn, nyckel) or styrdokument.gallande(conn, nyckel) or {}
    return d.get("text_md") or styrdokument.mall_text(conn, nyckel, val or d.get("val") or next(iter(styrdokument.valen(nyckel)), None))


def kalla(conn, nyckel):
    """Var texten kommer ifrån när det inte finns någon version: utkastet, det gällande dokumentet eller mallen."""
    if styrdokument.utkast(conn, nyckel):
        return "utkastet som väntar på underskrift"
    g = styrdokument.gallande(conn, nyckel)
    return "det gällande dokumentet" if g and g.get("text_md") else "mallen"


def _ren(text):
    return "\n".join(x.rstrip() for x in str(text or "").replace("\r\n", "\n").strip().split("\n")) + "\n"


def _rader(text):
    """Raderna som jämförs: utan tomma rader och med blanktecknen hopslagna. Redigeraren skriver om Markdown (tomma rader,
    indrag) utan att texten ändras; det räknas inte som en ändring."""
    return [" ".join(x.split()) for x in str(text or "").split("\n") if x.strip()]


def checka_in(conn, nyckel, user, text, andring):
    """Spara texten som en ny version om den har ändrats, och släpp låset. Returnerar versionens nummer, eller None när
    inget har ändrats."""
    kontrollera(conn, nyckel)
    _mitt(conn, nyckel, user)
    text, andring = _ren(text)[:100_000], " ".join(str(andring or "").split())
    if not text.strip():
        raise Fel("text", "Dokumentet är tomt.")
    fore = arbetstext(conn, nyckel)
    andrad = _rader(fore) != _rader(text)
    if andrad and not andring:
        raise Fel("andring", "Skriv en rad om vad du ändrade.")
    if len(andring) > 200:
        raise Fel("andring", "Skriv kortare om vad du ändrade, högst 200 tecken.")
    nr = None
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        _mitt(conn, nyckel, user)
        if andrad:
            v = senaste(conn, nyckel)
            nr = (v["nr"] if v else 0) + 1
            vid = conn.execute("INSERT INTO styrdok_version (nyckel, nr, text_md, fore_md, andring, skapad_at, skapad_av) "
                               "VALUES (?, ?, ?, ?, ?, ?, ?)",
                               (nyckel, nr, text, None if v else fore, andring, _nu().isoformat(), user["id"])).lastrowid
            logg(conn, "ANVANDARE", "CREATE", "styrdok_version", vid, aktor_id=str(user["id"]),
                 efter=json.dumps({"dokument": nyckel, "version": nr}))
        conn.execute("DELETE FROM styrdok_las WHERE nyckel = ?", (nyckel,))
        logg(conn, "ANVANDARE", "DELETE", "styrdok_las", nyckel, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": nyckel, "las": "INCHECKAT", "version": nr}))
    return nr


def skillnad(fore, efter, sammanhang=2):
    """Raderna som har ändrats: [{"typ": "samma" | "lagd" | "borttagen" | "hopp", "text": rad}]. Oförändrade rader långt
    från en ändring blir ett hopp."""
    a, b = _rader(fore), _rader(efter)
    ut = []
    for grupp in difflib.SequenceMatcher(None, a, b, autojunk=False).get_grouped_opcodes(sammanhang):
        if ut:
            ut.append({"typ": "hopp", "text": ""})
        for op, i1, i2, j1, j2 in grupp:
            if op == "equal":
                ut += [{"typ": "samma", "text": x} for x in a[i1:i2]]
            else:
                ut += [{"typ": "borttagen", "text": x} for x in a[i1:i2]]
                ut += [{"typ": "lagd", "text": x} for x in b[j1:j2]]
    return ut


def versioner(conn, nyckel):
    """Alla versioner, nyast först, med namn och skillnaden mot den förra (version 1: mot texten den utgick från)."""
    rader = [dict(r) for r in conn.execute("SELECT * FROM styrdok_version WHERE nyckel = ? ORDER BY nr", (nyckel,))]
    fore = None
    for v in rader:
        v["namn"] = _namn(conn, v["skapad_av"])
        v["skillnad"] = skillnad(v["fore_md"] if fore is None else fore, v["text_md"])
        fore = v["text_md"]
    return rader[::-1]
