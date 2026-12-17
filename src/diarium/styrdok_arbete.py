"""Styrelsens rum (docs/plan/2026-12-14_styrelsens_rum.md): styrelsen, registratorn och systemadministratören arbetar
med styrdokumenten i diariet.

Versioner, utcheckning och incheckning (S2). Ett dokument redigeras bara av den som har checkat ut det: låset har en
tidsgräns, och två personer kan aldrig skriva i samma dokument samtidigt (B2, beslut av användaren 2026-12-14). Varje
incheckning med ändringar ger en ny version med nummer, vem, när och en rad om vad som ändrades.

Låsets tider är F3 (förslag, inte beslutat): 30 minuter, förlängs av pulsen från redigeringssidan, som längst 8 timmar.
Ett lås som har löpt ut är fritt. Den som förlorar låset kan inte spara; servern sparar ingen osparad text (F4).
"""
import difflib
import hashlib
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
    return {**dict(r), "namn": _namn(conn, r["anvandare_id"]), "till_text": klockslag(r["till"]), "begard": begard(conn, nyckel, r)}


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
            _fall(conn, nyckel, user)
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


# --- Be om att få dokumentet, och tvingad frisläppning (S3) ---------------------------------------------------------
BE_OM_MINUTER = 15  # en gång per kvart och person (F3, förslag, inte beslutat)


def begard(conn, nyckel, las_rad):
    """Den senaste som har bett om dokumentet medan låset gäller: {"namn", "at_text"}, eller None."""
    r = conn.execute("SELECT av, at FROM styrdok_be_om WHERE nyckel = ? AND at >= ? ORDER BY at DESC LIMIT 1",
                     (nyckel, las_rad["sedan"])).fetchone()
    return {"namn": _namn(conn, r["av"]), "at_text": klockslag(r["at"])} if r else None


def _lank(nyckel, del_=""):
    from . import epost
    bas = (epost.publik_url() or "").rstrip("/")
    return f"{bas}/installningar/styrdokument/{nyckel}{del_}" if bas else ""


def _mejla(conn, anvandare_id, amne, text):
    """Mejla personen om hen har en adress och e-posten är inställd. Returnerar om mejlet skickades."""
    from . import epost
    r = conn.execute("SELECT epost FROM anvandare WHERE id = ? AND aktiv = 1", (anvandare_id,)).fetchone()
    if not r or not r[0] or not epost.installd():
        return False
    try:
        epost.skicka(r[0], amne, text, avsandare="Styrdokument")
    except OSError:
        return False
    return True


def be_om(conn, nyckel, user):
    """Be den som har låset att släppa det (B3): ett mejl till hen, och en rad på redigeringssidan. Returnerar
    (namnet på den som har låset, om mejlet skickades)."""
    kontrollera(conn, nyckel)
    l = las(conn, nyckel)
    if not l:
        raise Upptaget("Dokumentet är ledigt. Checka ut det i stället.")
    if l["anvandare_id"] == user["id"]:
        raise Upptaget("Du har redan dokumentet.")
    nu = _nu()
    sist = conn.execute("SELECT MAX(at) FROM styrdok_be_om WHERE nyckel = ? AND av = ?", (nyckel, user["id"])).fetchone()[0]
    if sist and datetime.fromisoformat(sist) + timedelta(minutes=BE_OM_MINUTER) > nu:
        nasta = datetime.fromisoformat(sist) + timedelta(minutes=BE_OM_MINUTER)
        raise Upptaget(f"Du bad om dokumentet {klockslag(sist, nu)}. Du kan be igen {klockslag(nasta.isoformat(), nu)}.")
    titel = styrdokument.titel(conn, nyckel)
    lank = _lank(nyckel, "/redigera")
    skickat = _mejla(conn, l["anvandare_id"], f"Någon ber om att få dokumentet {titel}",
                     f"Hej!\n\n{user['namn']} ber om att få redigera dokumentet {titel}. Du har det utcheckat till "
                     f"{l['till_text']}.\n\nCheckar du in eller släpper du dokumentet, kan {user['namn']} checka ut det."
                     + (f"\n\n{lank}" if lank else "") + "\n")
    with conn:
        conn.execute("INSERT INTO styrdok_be_om (nyckel, av, at) VALUES (?, ?, ?)", (nyckel, user["id"], nu.isoformat()))
        logg(conn, "ANVANDARE", "UPDATE", "styrdok_las", nyckel, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": nyckel, "las": "BE_OM", "mejl": skickat}))
    return l["namn"], skickat


def tvinga_slapp(conn, nyckel, user, skal):
    """Systemadministratören släpper någon annans lås (B4), med ett skäl. Det loggas, och den som hade låset får ett
    mejl. Hen kan inte spara sin text (F4). Returnerar namnet på den som hade låset."""
    kontrollera(conn, nyckel)
    skal = " ".join(str(skal or "").split())
    if not skal:
        raise Fel("skal", "Skriv varför du släpper låset.")
    if len(skal) > 300:
        raise Fel("skal", "Skriv skälet kortare, högst 300 tecken.")
    l = las(conn, nyckel)
    if not l:
        raise Upptaget("Dokumentet är inte utcheckat.")
    titel = styrdokument.titel(conn, nyckel)
    with conn:
        conn.execute("DELETE FROM styrdok_las WHERE nyckel = ?", (nyckel,))
        logg(conn, "ANVANDARE", "DELETE", "styrdok_las", nyckel, aktor_id=str(user["id"]), orsak=skal,
             efter=json.dumps({"dokument": nyckel, "las": "TVINGAT_FRISLAPPT", "skal": skal}, ensure_ascii=False))
    lank = _lank(nyckel)
    _mejla(conn, l["anvandare_id"], f"Ditt lås på {titel} är släppt",
           f"Hej!\n\nSystemadministratören har släppt ditt lås på dokumentet {titel}.\n\nSkäl: {skal}\n\n"
           "Det du inte hade checkat in är inte sparat. Har du redigeringssidan öppen: kopiera texten innan du lämnar "
           "sidan, checka ut dokumentet igen och klistra in den." + (f"\n\n{lank}" if lank else "") + "\n")
    return l["namn"]


# --- Ladda upp en ny version (S4) ------------------------------------------------------------------------------------
FILTYPER_VERSION = {".docx", ".odt", ".pdf", ".md", ".txt"}
ACCEPT_VERSION = ",".join(sorted(FILTYPER_VERSION))


def ladda_upp(conn, store, nyckel, user, data, namn, mime, andring):
    """En ny version ur en fil (S4). Texten hämtas ur filen och originalfilen sparas med versionen. Kräver låset;
    personen har kvar dokumentet efteråt. Returnerar versionens nummer."""
    import os
    from .intake import filtext
    kontrollera(conn, nyckel)
    _mitt(conn, nyckel, user)
    namn = os.path.basename(str(namn or "").replace("\\", "/"))[:200]
    ext = os.path.splitext(namn)[1].lower()
    if not data:
        raise Fel("file", "Välj en fil.")
    if ext not in FILTYPER_VERSION:
        raise Fel("file", "Filen ska vara ett Word-dokument (DOCX eller ODT), en PDF, eller en text (MD eller TXT).")
    text = filtext(data, mime or "", namn)
    if ext not in (".md", ".txt"):
        # Word, LibreOffice och PDF ger en rad per stycke: i Markdown blir varje stycke ett eget.
        text = "\n\n".join(x.strip() for x in text.splitlines() if x.strip())
    if not text.strip():
        raise Fel("file", "Diariet hittar ingen text i filen. Är den skannad? Skriv av texten, eller ladda upp en fil med text.")
    andring = " ".join(str(andring or "").split())
    if not andring:
        raise Fel("andring", "Skriv en rad om vad den nya versionen ändrar.")
    if len(andring) > 200:
        raise Fel("andring", "Skriv kortare om vad du ändrade, högst 200 tecken.")
    fore = arbetstext(conn, nyckel)
    sha = store.write(data)
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        r = _mitt(conn, nyckel, user)
        _fall(conn, nyckel, user)
        v = senaste(conn, nyckel)
        nr = (v["nr"] if v else 0) + 1
        vid = conn.execute("INSERT INTO styrdok_version (nyckel, nr, text_md, fore_md, andring, skapad_at, skapad_av, "
                           "fil_sha256, fil_namn, fil_mime) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (nyckel, nr, _ren(text)[:100_000], None if v else fore, andring, _nu().isoformat(), user["id"],
                            sha, namn, mime or "application/octet-stream")).lastrowid
        conn.execute("UPDATE styrdok_las SET till = ? WHERE nyckel = ?",
                     (_till(datetime.fromisoformat(r["sedan"]), _nu()).isoformat(), nyckel))
        logg(conn, "ANVANDARE", "CREATE", "styrdok_version", vid, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": nyckel, "version": nr, "fil": sha}))
    return nr


def versionens_fil(conn, nyckel, nr):
    """(sha256, filnamn) för en uppladdad version, annars LookupError."""
    r = conn.execute("SELECT fil_sha256, fil_namn FROM styrdok_version WHERE nyckel = ? AND nr = ? AND fil_sha256 IS NOT NULL",
                     (nyckel, nr)).fetchone()
    if not r:
        raise LookupError("Versionen har ingen fil.")
    return r[0], r[1]


# --- Kommentarer (S5) ------------------------------------------------------------------------------------------------
KOMMENTERAR = ("ADMIN", "HUVUDMAN")  # styrelsen, registratorn och systemadministratören (rättighetstabellen i planen)


def kommentera(conn, nyckel, user, text):
    """En kommentar i dokumentets tråd, kopplad till den senaste versionen. Inget lås behövs. Returnerar id."""
    kontrollera(conn, nyckel)
    text = str(text or "").strip()
    if not text:
        raise Fel("text", "Skriv en kommentar.")
    if len(text) > 2000:
        raise Fel("text", "Skriv kortare, högst 2 000 tecken.")
    v = senaste(conn, nyckel)
    with conn:
        kid = conn.execute("INSERT INTO styrdok_kommentar (nyckel, version_nr, text, skapad_at, skapad_av) VALUES (?, ?, ?, ?, ?)",
                           (nyckel, v["nr"] if v else None, text, _nu().isoformat(), user["id"])).lastrowid
        logg(conn, "ANVANDARE", "CREATE", "styrdok_kommentar", kid, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": nyckel, "version": v["nr"] if v else None}))
    return kid


def kommentar_klar(conn, kid, user):
    """Markera en kommentar som klar. Returnerar dokumentets nyckel."""
    r = conn.execute("SELECT nyckel, klar_at FROM styrdok_kommentar WHERE id = ?", (kid,)).fetchone()
    if not r:
        raise LookupError("Kommentaren finns inte.")
    if r["klar_at"]:
        raise Upptaget("Kommentaren är redan klar.")
    with conn:
        conn.execute("UPDATE styrdok_kommentar SET klar_at = ?, klar_av = ? WHERE id = ?", (_nu().isoformat(), user["id"], kid))
        logg(conn, "ANVANDARE", "UPDATE", "styrdok_kommentar", kid, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": r["nyckel"], "klar": True}))
    return r["nyckel"]


def kommentarer(conn, nyckel):
    """Tråden, äldst först, med namnen."""
    ut = [dict(r) for r in conn.execute("SELECT * FROM styrdok_kommentar WHERE nyckel = ? ORDER BY id", (nyckel,))]
    for k in ut:
        k["namn"] = _namn(conn, k["skapad_av"])
        k["klar_namn"] = _namn(conn, k["klar_av"]) if k["klar_av"] else None
    return ut


# --- Klar för beslut och underskrift i appen (S6) --------------------------------------------------------------------
# B5 (beslut av användaren 2026-12-14): styrelsen skriver under i diariet, kopplat till sammanträdet. Antalet underskrifter
# är F2 (förslag, inte beslutat): inställningen styrdok_underskrifter, 1 eller 2, standard 2. Underskriften är en enkel
# elektronisk underskrift (F1): varje ledamot har eget konto med inloggning i två steg.
SKRIVER_UNDER = ("HUVUDMAN",)


def antal_underskrifter(conn):
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'styrdok_underskrifter'").fetchone()
    return 1 if r and r[0] == "1" else 2


def satt_antal_underskrifter(conn, antal, user):
    if str(antal) not in ("1", "2"):
        raise Fel("antal", "Välj 1 eller 2 underskrifter.")
    fore = str(antal_underskrifter(conn))
    if fore == str(antal):
        return
    with conn:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('styrdok_underskrifter', ?)", (str(antal),))
        logg(conn, "ANVANDARE", "UPDATE", "installning", "styrdok_underskrifter", aktor_id=str(user["id"]),
             fore=fore, efter=str(antal))


def i_appen(nyckel):
    """Skrivs dokumentet under av styrelsen i diariet? Inte det som rektorn beslutar, och inte ett avtal som också
    leverantören skriver under: de skrivs under på papper eller med BankID, som förut."""
    return nyckel not in EGNA_SIDOR and styrdokument.BESLUTAS_AV.get(nyckel, "Styrelsen") == "Styrelsen"


def versionsnummer(conn, nyckel, text):
    """Numret på den senaste versionen om texten är den versionens, annars None. "Klar för beslut" fryser den."""
    v = senaste(conn, nyckel)
    return v["nr"] if v and _rader(v["text_md"]) == _rader(text) else None


def _fall(conn, nyckel, user):
    """Texten ändras: utkastet som väntar på beslut tas bort, och underskrifterna faller. Inne i en transaktion."""
    for (sid,) in conn.execute("SELECT id FROM styrdokument WHERE nyckel = ? AND status = 'UTKAST'", (nyckel,)).fetchall():
        conn.execute("UPDATE styrdokument SET status = 'BORTTAGET' WHERE id = ?", (sid,))
        logg(conn, "ANVANDARE", "UPDATE", "styrdokument", sid, aktor_id=str(user["id"]),
             fore=json.dumps({"status": "UTKAST"}), efter=json.dumps({"status": "BORTTAGET", "orsak": "NY_VERSION"}))


def underskrifter(conn, sid):
    return [dict(r) for r in conn.execute("SELECT * FROM styrdok_underskrift WHERE styrdokument_id = ? ORDER BY id", (sid,))]


def skriv_under(conn, store, sid, user, sammantrade, paragraf, bekraftar, db_path):
    """En ledamot skriver under utkastet som är klart för beslut, med sammanträdets datum och paragraf. När
    antal_underskrifter är nått registreras dokumentet (_registrera). Returnerar handlingens id, eller None.

    Läsningen av underskrifterna, insättningen och räkningen görs i samma låsta transaktion. Annars kan två
    samtidiga underskrifter båda se för få tidigare underskrifter och ingen av dem registrera dokumentet
    (granskningen 2026-12-16, fynd 1)."""
    from datetime import date
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    try:
        d = conn.execute("SELECT * FROM styrdokument WHERE id = ? AND status = 'UTKAST'", (sid,)).fetchone()
        if not d:
            raise LookupError("Dokumentet väntar inte på beslut.")
        d = dict(d)
        if not i_appen(d["nyckel"]):
            raise Upptaget(f"Dokumentet beslutas av {styrdokument.BESLUTAS_AV.get(d['nyckel'], '').lower()}. Det skrivs under "
                           "på papper eller med BankID.")
        if str(bekraftar or "") != "1":
            raise Fel("bekraftar", "Kryssa i att du har läst beslutsversionen och skriver under den.")
        try:
            dag = date.fromisoformat(str(sammantrade or ""))
        except ValueError:
            raise Fel("sammantrade", "Skriv sammanträdets datum.")
        if dag > _nu().date():
            raise Fel("sammantrade", "Sammanträdet kan inte vara senare än i dag.")
        paragraf = " ".join(str(paragraf or "").split())
        if not paragraf:
            raise Fel("paragraf", "Skriv paragrafen i protokollet, till exempel § 7.")
        if len(paragraf) > 20:
            raise Fel("paragraf", "Skriv paragrafen kort, till exempel § 7.")
        tidigare = underskrifter(conn, sid)
        behov = antal_underskrifter(conn)
        if tidigare and tidigare[0]["sammantrade"] != dag.isoformat():
            raise Fel("sammantrade", f"Den första underskriften gäller sammanträdet {tidigare[0]['sammantrade']}. Skriv samma datum.")
        if tidigare and tidigare[0]["paragraf"] != paragraf:
            raise Fel("paragraf", f"Den första underskriften gäller {tidigare[0]['paragraf']}. Skriv samma paragraf.")
        if len(tidigare) >= behov:
            # Alla underskrifter finns redan, men dokumentet är fortfarande ett utkast: registreringen avbröts
            # tidigare. Försök igen utan att lägga till en ny underskrift (granskningen 2026-12-17, H1).
            if conn.in_transaction:
                conn.rollback()
            return _registrera(conn, store, d, user, db_path)
        if any(u["anvandare_id"] == user["id"] for u in tidigare):
            raise Upptaget("Du har redan skrivit under.")
        uppdrag = conn.execute("SELECT uppdrag FROM anvandare WHERE id = ?", (user["id"],)).fetchone()[0]
        uid = conn.execute("INSERT INTO styrdok_underskrift (styrdokument_id, anvandare_id, namn, uppdrag, sammantrade, "
                           "paragraf, skapad_at, text_sha256) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                           (sid, user["id"], user["namn"], uppdrag, dag.isoformat(), paragraf, _nu().isoformat(),
                            hashlib.sha256(d["text_md"].encode()).hexdigest())).lastrowid
        logg(conn, "ANVANDARE", "CREATE", "styrdok_underskrift", uid, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": d["nyckel"], "styrdokument": sid, "sammantrade": dag.isoformat(),
                               "paragraf": paragraf}, ensure_ascii=False))
        conn.commit()
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    if len(tidigare) + 1 < behov:
        return None
    return _registrera(conn, store, d, user, db_path)

def underskriftssida(conn, d):
    """Markdown för underskriftssidan: namn, uppdrag, tid, sammanträde, paragraf och SHA-256 av beslutsversionen."""
    from .datumformat import formatera
    u = underskrifter(conn, d["id"])
    sha = hashlib.sha256(d["text_md"].encode()).hexdigest()
    rader = [f"# Underskrifter: {styrdokument.titel(conn, d['nyckel'])}", "",
             f"Styrelsen beslutade dokumentet på sammanträdet {u[0]['sammantrade']}, {u[0]['paragraf']}. Ledamöterna "
             "skrev under i Autodiarium, var och en med sitt eget konto och inloggning i två steg.", ""]
    for x in u:
        rader += [f"{x['namn']}, {x['uppdrag'] or 'ledamot'}. Underskrivet {formatera(x['skapad_at'], 'ISO')}.", ""]
    rader += [f"Beslutsversionen: {'version ' + str(d['version_nr']) if d.get('version_nr') else 'texten ovan'}. "
              f"Kontrollkod {styrdokument.kontrollkod(d)}.", "",
              f"SHA-256 av beslutsversionens text: {sha}", "",
              "Diariet har signerat den här PDF:en med serverns nyckel (Ed25519). Signaturen står i diariet vid dokumentet."]
    return "\n".join(rader)


def _registrera(conn, store, d, user, db_path):
    """Alla underskrifter finns: PDF:en med underskriftssidan registreras och gäller, och signeras med serverns nyckel."""
    import pymupdf
    from . import signatur
    from .service import pdf_fran_markdown
    titel = styrdokument.titel(conn, d["nyckel"])
    kod = styrdokument.kontrollkod(d)
    dokumentet = pdf_fran_markdown(d["text_md"].rstrip() + f"\n\nKontrollkod: {kod}\n",
                                   sidfot=f"{titel} · Kontrollkod {kod}")
    sidan = pdf_fran_markdown(underskriftssida(conn, d), sidfot=f"{titel} · Underskrifter · Kontrollkod {kod}")
    with pymupdf.open(stream=dokumentet, filetype="pdf") as a, pymupdf.open(stream=sidan, filetype="pdf") as b:
        a.insert_pdf(b)
        data = a.tobytes(garbage=3, deflate=True)
    hid = styrdokument.registrera(conn, store, d["id"], data, f"{d['nyckel']}-underskrivet.pdf", "application/pdf", user,
                                  True, signering="APPEN")
    with conn:
        conn.execute("UPDATE styrdokument SET server_signatur = ? WHERE id = ?", (signatur.signera_data(data, db_path), d["id"]))
    styrdokument.kopiera_tyst(conn, store)
    return hid


# --- Att besluta och mejl (S7) ---------------------------------------------------------------------------------------
def sett(conn, nyckel, user):
    """Personen har öppnat dokumentets sida: kommentarerna som finns nu är inte nya för hen."""
    with conn:
        conn.execute("INSERT OR REPLACE INTO styrdok_sett (anvandare_id, nyckel, sett_at) VALUES (?, ?, ?)",
                     (user["id"], nyckel, _nu().isoformat()))


def nya_kommentarer(conn, user):
    """[(nyckel, [kommentarens id])]: kommentarer från andra, inte klara, efter att personen senast öppnade dokumentet."""
    ut = {}
    for r in conn.execute("SELECT k.id, k.nyckel FROM styrdok_kommentar k LEFT JOIN styrdok_sett s "
                          "ON s.nyckel = k.nyckel AND s.anvandare_id = ? WHERE k.skapad_av != ? AND k.klar_at IS NULL "
                          "AND (s.sett_at IS NULL OR k.skapad_at > s.sett_at) ORDER BY k.id", (user["id"], user["id"])):
        ut.setdefault(r["nyckel"], []).append(r["id"])
    return list(ut.items())


def att_besluta(conn, user):
    """Det som väntar på styrelsen i styrdokumenten (S7), för styrelsens Idag och mejlen. Varje punkt: id (för mejlen,
    epostnotis.sort_for), sort, text och länk."""
    sida = "/installningar/styrdokument/"
    ut = []
    for d in conn.execute("SELECT * FROM styrdokument WHERE status = 'UTKAST' ORDER BY id").fetchall():
        d = dict(d)
        if not i_appen(d["nyckel"]):
            continue
        titel = styrdokument.titel(conn, d["nyckel"])
        u = underskrifter(conn, d["id"])
        antal = antal_underskrifter(conn)
        if user["roll"] == "HUVUDMAN" and not any(x["anvandare_id"] == user["id"] for x in u):
            ut.append({"id": f"sd-skriv-{d['id']}", "sort": "Skriv under", "text": f"{titel}: klar för beslut",
                       "lank": sida + d["nyckel"] + "#beslut"})
        elif user["roll"] == "HUVUDMAN":
            ut.append({"id": f"sd-vantar-{d['id']}", "sort": "Väntar", "text": f"Väntar på fler underskrifter: {titel} "
                       f"({len(u)} av {antal})", "lank": sida + d["nyckel"] + "#beslut"})
        else:
            ut.append({"id": f"sd-vantar-{d['id']}", "sort": "Väntar", "text": f"{titel}: väntar på styrelsens "
                       f"underskrift ({len(u)} av {antal})", "lank": sida + d["nyckel"] + "#beslut"})
    for d in styrdokument.aktuella(conn, 2027)[0]:
        if not i_appen(d["nyckel"]):  # rektorns plan, avtal med leverantören, registratorns egna sidor
            continue
        if d["kod"] == "SASES_OVER":
            ut.append({"id": f"sd-oversyn-{d['nyckel']}", "sort": "Se över", "text": d["titel"],
                       "lank": sida + d["nyckel"]})
        elif d["kod"] == "SAKNAS" and not d["vid_behov"]:
            ut.append({"id": f"sd-saknas-{d['nyckel']}", "sort": "Saknas för 2027", "text": d["titel"],
                       "lank": sida + d["nyckel"]})
    # Delegationsbeslutet har inget slutdatum: det ses över varje år, som styrdokumenten (F13, förslag).
    from . import delegation
    g = delegation.galler(conn)
    if g and g.get("registrerad_at"):
        try:
            gammal = _nu() - datetime.fromisoformat(g["registrerad_at"]) > timedelta(days=styrdokument.OVERSYN_DAGAR)
        except ValueError:
            gammal = False
        if gammal:
            ut.append({"id": "sd-oversyn-delegation", "sort": "Se över",
                       "text": "Delegationsbeslutet är mer än ett år gammalt: se över det, och be registratorn göra ett nytt "
                               "om något har ändrats", "lank": "/styrdokument/delegation"})
    for nyckel, ids in nya_kommentarer(conn, user):
        n = len(ids)
        ut.append({"id": f"sd-komm-{ids[-1]}", "sort": "Kommentar",
                   "text": f"{n} {'ny kommentar' if n == 1 else 'nya kommentarer'}: {styrdokument.titel(conn, nyckel)}",
                   "lank": sida + nyckel + "#kommentarer"})
    return ut
