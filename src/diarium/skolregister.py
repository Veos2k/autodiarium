"""Skolregistret: elever (klass, mentor), lärare och mentorer från Google Workspace (användaren 2026-10-21).

Varför: ett elevärende ska kunna kopplas till rätt elev med ett klick, och varje elev och varje i personalen har ett kort
med bakgrund och tidigare ärenden (eht.py). Registret är en kopia av skolans Google Workspace, hämtad med ett
tjänstekonto som har domänomfattande delegering (bara läsrätt). Ingenting skrivs tillbaka till Google.

Så tolkas Google (inställningar under Inställningar → Skolregister, se `INSTALLNINGAR`):
- Elever är användarna i organisationsenheten `google_elev_ou` (med underenheter). Klassen är namnet på den enhet
  eleven ligger i (/Elever/7A → 7A). Ligger eleven direkt i /Elever används fältet Avdelning (organizations.department).
- Personal är användarna i `google_personal_ou`. Titeln är fältet Befattning (organizations.title).
- Mentorer: i varje Google-grupp vars adress eller namn börjar med `google_mentor_prefix` (standard "mentor") är
  personalen mentorer för eleverna i samma grupp.

En person som inte längre finns i Google blir inaktiv (aktiv = 0). Raden finns kvar: den hör till ärendenas historik och
gallras med ärendena. Loggen får antal, aldrig namn.
"""
import base64
import json
import re
import time
from datetime import datetime, timezone

import httpx

from .db import logg

SCOPES = ("https://www.googleapis.com/auth/admin.directory.user.readonly "
          "https://www.googleapis.com/auth/admin.directory.group.readonly "
          "https://www.googleapis.com/auth/admin.directory.group.member.readonly")
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://admin.googleapis.com/admin/directory/v1"

INSTALLNINGAR = {
    "google_nyckel": "",            # tjänstekontots JSON-nyckel (hemlig, db.HEMLIGA_INSTALLNINGAR)
    "google_admin": "",             # en administratör i Google som tjänstekontot agerar som
    "google_elev_ou": "/Elever",
    "google_personal_ou": "/Personal",
    "google_mentor_prefix": "mentor",
}


class RegisterFel(Exception):
    """Hämtningen från Google gick inte. Meddelandet går att visa för systemadministratören (ingen nyckel i det)."""


def installning(conn, nyckel):
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()
    return (rad[0] if rad and rad[0] else None) or INSTALLNINGAR.get(nyckel, "")


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _jwt(nyckel, admin, nu=None):
    """Ett signerat JWT (RS256) som Google byter mot en åtkomsttoken. Tjänstekontot agerar som `admin` (sub)."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    nu = int(nu or time.time())
    huvud = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    krav = _b64(json.dumps({"iss": nyckel["client_email"], "scope": SCOPES, "aud": TOKEN_URL, "sub": admin,
                            "iat": nu, "exp": nu + 3600}).encode())
    privat = serialization.load_pem_private_key(nyckel["private_key"].encode(), password=None)
    signatur = privat.sign(f"{huvud}.{krav}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{huvud}.{krav}.{_b64(signatur)}"


def las_nyckel(text):
    """Tjänstekontots JSON-nyckel, kontrollerad. ValueError med ett begripligt fel annars."""
    try:
        nyckel = json.loads(text)
    except (TypeError, ValueError):
        raise ValueError("Nyckeln ska vara JSON-filen som Google gav när nyckeln skapades.")
    if not isinstance(nyckel, dict) or nyckel.get("type") != "service_account" or not nyckel.get("client_email") \
            or "PRIVATE KEY" not in str(nyckel.get("private_key") or ""):
        raise ValueError("Det här är inte en nyckel för ett tjänstekonto (type service_account med private_key).")
    return nyckel


class Google:
    """Läser Directory API. `klient` går att byta ut i testerna (httpx.MockTransport)."""

    def __init__(self, nyckel, admin, klient=None):
        self.nyckel, self.admin = nyckel, admin
        self.klient = klient or httpx.Client(timeout=30)
        self._token = None

    def close(self):
        self.klient.close()

    def __enter__(self):
        return self

    def __exit__(self, *fel):
        self.close()

    def token(self):
        if not self._token:
            r = self.klient.post(TOKEN_URL, data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                                  "assertion": _jwt(self.nyckel, self.admin)})
            if r.status_code != 200:
                fel = (r.json().get("error_description") if "json" in r.headers.get("content-type", "") else "") or r.text[:200]
                raise RegisterFel(f"Google gav ingen åtkomst ({r.status_code}): {fel}. Kontrollera att tjänstekontot "
                                  "har domänomfattande delegering med läsrätt till användare och grupper, och att "
                                  "administratörens adress stämmer.")
            self._token = r.json()["access_token"]
        return self._token

    def _sidor(self, vag, nyckel_lista, **param):
        param = {k: v for k, v in param.items() if v is not None}
        while True:
            r = self.klient.get(f"{API}/{vag}", params=param, headers={"Authorization": f"Bearer {self.token()}"})
            if r.status_code != 200:
                raise RegisterFel(f"Google svarade {r.status_code} på {vag.split('/')[0]}: {r.text[:200]}")
            data = r.json()
            yield from data.get(nyckel_lista, [])
            if not data.get("nextPageToken"):
                return
            param["pageToken"] = data["nextPageToken"]

    def anvandare(self, ou):
        return list(self._sidor("users", "users", customer="my_customer", maxResults=500, projection="full",
                                query=f"orgUnitPath='{ou}'"))

    def grupper(self):
        return list(self._sidor("groups", "groups", customer="my_customer", maxResults=200))

    def medlemmar(self, grupp_id):
        return list(self._sidor(f"groups/{grupp_id}/members", "members", maxResults=200))


def _namn(u):
    n = u.get("name") or {}
    return (n.get("fullName") or f"{n.get('givenName', '')} {n.get('familyName', '')}").strip() or u.get("primaryEmail", "")


def _org(u, falt):
    for o in u.get("organizations") or []:
        if o.get(falt):
            return str(o[falt]).strip()
    return None


# Elevens kön, för statistiken för elevhälsan (användaren 2026-10-24: urval på kön). Från Google (gender), filen från
# InfoMentor eller för hand på Elevkortet. Inget värde: uppgift saknas.
KON = {"FLICKA": "Flicka", "POJKE": "Pojke", "ANNAT": "Annat"}
_KON_ORD = {"FLICKA": ("flicka", "f", "k", "kvinna", "female", "girl", "tjej"),
            "POJKE": ("pojke", "p", "m", "man", "male", "boy", "kille"),
            "ANNAT": ("annat", "other", "x", "ickebinar", "ickebinär", "annan")}


def tolka_kon(text):
    """Ett kön ur en text ("Flicka", "female", "K" …). None om texten är tom eller okänd."""
    t = str(text or "").strip().lower()
    return next((k for k, ord_ in _KON_ORD.items() if t in ord_), None)


def _kon_google(u):
    g = u.get("gender")
    return tolka_kon(g.get("type") if isinstance(g, dict) else g)


def _klass(u, rot):
    ou = (u.get("orgUnitPath") or "").rstrip("/")
    rot = rot.rstrip("/")
    if ou.lower().startswith(rot.lower() + "/"):
        return ou[len(rot) + 1:].split("/")[-1] or None
    return _org(u, "department")


def synka(conn, google=None, nu=None):
    """Hämta elever, personal och mentorer från Google och uppdatera registret. Returnerar antalen.
    Kastar RegisterFel (eller ValueError om inställningarna saknas) utan att ändra något."""
    egen_klient = google is None
    if egen_klient:
        text, admin = installning(conn, "google_nyckel"), installning(conn, "google_admin")
        if not text or not admin:
            raise ValueError("Lägg in tjänstekontots nyckel och en administratörs adress under Inställningar → Skolregister.")
        google = Google(las_nyckel(text), admin)
    try:
        nu = (nu or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        elev_ou, pers_ou = installning(conn, "google_elev_ou"), installning(conn, "google_personal_ou")
        prefix = installning(conn, "google_mentor_prefix").lower()
        # Hämta allt först: går något fel ändras ingenting i registret.
        elever = google.anvandare(elev_ou)
        personal = google.anvandare(pers_ou)
        mentorgrupper = [g for g in google.grupper()
                         if str(g.get("email", "")).lower().startswith(prefix) or str(g.get("name", "")).lower().startswith(prefix)]
        medlemmar = {g["id"]: google.medlemmar(g["id"]) for g in mentorgrupper}

        with conn:
            sedda = set()
            for typ, lista in (("ELEV", elever), ("PERSONAL", personal)):
                for u in lista:
                    if u.get("suspended") or u.get("archived"):
                        continue
                    n = u.get("name") or {}
                    rad = {"typ": typ, "extern_id": str(u["id"]), "epost": (u.get("primaryEmail") or "").lower(),
                           "namn": _namn(u), "fornamn": (n.get("givenName") or "").strip() or None,
                           "efternamn": (n.get("familyName") or "").strip() or None,
                           "klass": _klass(u, elev_ou) if typ == "ELEV" else None,
                           "titel": _org(u, "title") if typ == "PERSONAL" else None,
                           "kon": _kon_google(u) if typ == "ELEV" else None}
                    # Kön: det som står i Google gäller; saknas det står det som sattes för hand eller från InfoMentor kvar.
                    conn.execute(
                        "INSERT INTO person (typ, kalla, extern_id, epost, namn, fornamn, efternamn, klass, titel, kon, aktiv, synkad_at) "
                        "VALUES (:typ, 'GOOGLE', :extern_id, :epost, :namn, :fornamn, :efternamn, :klass, :titel, :kon, 1, :nu) "
                        "ON CONFLICT(kalla, extern_id) DO UPDATE SET typ = excluded.typ, epost = excluded.epost, "
                        "namn = excluded.namn, fornamn = excluded.fornamn, efternamn = excluded.efternamn, klass = excluded.klass, "
                        "titel = excluded.titel, kon = COALESCE(excluded.kon, person.kon), aktiv = 1, synkad_at = excluded.synkad_at",
                        {**rad, "nu": nu})
                    sedda.add(rad["extern_id"])
            inaktiva = 0
            for r in conn.execute("SELECT id, extern_id FROM person WHERE kalla = 'GOOGLE' AND aktiv = 1").fetchall():
                if r["extern_id"] not in sedda:
                    conn.execute("UPDATE person SET aktiv = 0 WHERE id = ?", (r["id"],))
                    inaktiva += 1
            idn = {r["extern_id"]: (r["id"], r["typ"]) for r in conn.execute(
                "SELECT id, extern_id, typ FROM person WHERE kalla = 'GOOGLE' AND aktiv = 1")}
            conn.execute("DELETE FROM person_mentor WHERE kalla = 'GOOGLE'")
            par = 0
            for g in mentorgrupper:
                folk = [idn.get(str(m.get("id"))) for m in medlemmar[g["id"]] if m.get("type", "USER") == "USER"]
                mentorer = [p[0] for p in folk if p and p[1] == "PERSONAL"]
                elevlista = [p[0] for p in folk if p and p[1] == "ELEV"]
                for e in elevlista:
                    for m in mentorer:
                        par += conn.execute("INSERT OR IGNORE INTO person_mentor (elev_id, mentor_id, kalla) VALUES (?, ?, 'GOOGLE')",
                                            (e, m)).rowcount
            antal = {"elever": sum(1 for v in idn.values() if v[1] == "ELEV"),
                     "personal": sum(1 for v in idn.values() if v[1] == "PERSONAL"),
                     "mentorspar": par, "inaktiva": inaktiva, "at": nu}
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('skolregister_senast', ?)",
                         (json.dumps(antal),))
            logg(conn, "SYSTEM", "SYNK", "person", None, efter=json.dumps(antal), kanal="google_workspace")
        koppla_deltagare(conn)
        return antal
    finally:
        if egen_klient:
            google.close()



def koppla_deltagare(conn):
    """Koppla äldre deltagare (utan person_id) till registret när namnet stämmer med exakt en person. Ett namn som
    flera har kopplas inte: hellre ingen koppling än fel elev. Returnerar antalet kopplade."""
    with conn:
        return conn.execute(
            "UPDATE arende_deltagare SET person_id = (SELECT p.id FROM person p WHERE lower(p.namn) = lower(arende_deltagare.namn)) "
            "WHERE person_id IS NULL AND roll IN ('ELEV', 'PERSONAL') AND (SELECT COUNT(*) FROM person p "
            "WHERE lower(p.namn) = lower(arende_deltagare.namn)) = 1").rowcount

def senast(conn):
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'skolregister_senast'").fetchone()
    try:
        return json.loads(rad[0]) if rad else None
    except ValueError:
        return None


# --- Demo: en påhittad skola, så att korten och kopplingen går att prova utan Google ----------------------------
DEMO_PERSONAL = (("Maja Mentorsson", "Lärare, mentor 7A", ("7A",)), ("Nils Nordin", "Lärare, mentor 7B", ("7B",)),
                 ("Lena Lund", "Lärare, mentor 8A", ("8A",)), ("Karl Kurator", "Kurator", ()),
                 ("Sara Specialpedagog", "Specialpedagog", ()), ("Ola Idrott", "Lärare i idrott och hälsa", ()),
                 # Förskolan, förskoleklassen och årskurs 1–6 och 9 (användaren 2026-11-01: "förskola till åk 9").
                 ("Tove Törnqvist", "Förskollärare, Ekorren", ("Förskola Ekorren",)),
                 ("Greta Gunnarsson", "Förskollärare, Igelkotten", ("Förskola Igelkotten",)),
                 ("Fredrik Fors", "Lärare i förskoleklass", ("FA",)), ("Ingrid Isberg", "Lärare, mentor 1A", ("1A",)),
                 ("Jonas Jarl", "Lärare, mentor 2A", ("2A",)), ("Klara Kvist", "Lärare, mentor 3A", ("3A",)),
                 ("Leo Lindahl", "Lärare, mentor 4A", ("4A",)), ("Mona Mörk", "Lärare, mentor 5A", ("5A",)),
                 ("Petter Pihl", "Lärare, mentor 6A", ("6A",)), ("Rebecka Rudén", "Lärare, mentor 9A", ("9A",)),
                 ("Siv Sandberg", "Fritidspedagog", ()), ("Tor Tallberg", "Elevassistent", ()))
DEMO_ELEVER = {
    "Förskola Ekorren": ("Alma Asp", "Elton Ek", "Juni Jonsson", "Loke Lövgren"),
    "Förskola Igelkotten": ("Ines Ivarsson", "Otto Olsson", "Saga Strand", "Vide Vinter"),
    "FA": ("Agnes Alm", "Bruno Bäck", "Cleo Carlsson", "Dante Dahlberg"),
    "1A": ("Ebba Ekdahl", "Felix Fält", "Gry Gustavsson", "Hugo Hägg"),
    "2A": ("Idun Ilander", "Jack Juhlin", "Kajsa Kron", "Lukas Lind"),
    "3A": ("Maj Malm", "Noah Nord", "Olivia Ohlin", "Pelle Persson"),
    "4A": ("Ronja Ruth", "Sixten Sund", "Tilda Thor", "Ture Ullberg"),
    "5A": ("Vilda Wahl", "Wilmer West", "Ylva Ytter", "Zakaria Zaid"),
    "6A": ("Alice Arvidsson", "Benjamin Borg", "Clara Cederlund", "David Dalin"),
    "7A": ("Vera Vaskadotter", "Adam Ahlberg", "Bella Berg", "Caspar Crona", "Disa Dahl", "Öjvind Åkesson", "Freja Falk", "Gustav Gran"),
    "7B": ("Hanna Holm", "Isak Isaksson", "Julia Jansson", "Kevin Kask", "Liv Lindqvist", "Milo Moberg", "Nora Nyman", "Oskar Ovesen"),
    # Två elever heter Adam Ahlberg (7A och 8A): ett namn som passar flera ska inte kopplas av sig självt.
    # Ella har två förnamn och tre efternamn, som i Google (givenName "Ella Maria", familyName "Ulvsdotter Lind Berg").
    "8A": ("Petra Palm", "Rasmus Rask", "Selma Sjö", "Adam Ahlberg", ("Ella Maria", "Ulvsdotter Lind Berg"), "Viggo Vik",
           "Wilma Wall", "Yusuf Yilmaz"),
    "9A": ("Elsa Engström", "Frank Fredriksson", "Hedda Hammar", "Melvin Mattsson"),
}
DEMO_VARDNADSHAVARE = {
    "Alma Asp": (("Sara Asp", "070-321 45 67"),),
    "Ines Ivarsson": (("Henrik Ivarsson", "073-456 78 90"),),
    "Vera Vaskadotter": (("Karin Vaskadotter", "070-123 45 67"), ("Per Vaskadotter", "070-765 43 21")),
    "Öjvind Åkesson": ((("Lena Maria", "Åkesson"), "073-111 22 33"),),
    "Hanna Holm": (("Sofia Holm", "076-222 33 44"),),
    "Ella Maria Ulvsdotter Lind Berg": ((("Johan", "Lind"), "070-999 88 77"),),
}


def _delat(namn):
    """("Förnamn ...", "Efternamn ...") ur en demopost: en tuple, eller ett namn där första ordet är förnamnet."""
    if isinstance(namn, tuple):
        return namn
    f, _, e = namn.partition(" ")
    return f, e


# Demoelevernas kön (statistiken, 2026-10-24). Milo saknas med flit: så ser man "Uppgift saknas" i urvalet.
DEMO_FLICKOR = ("Vera", "Bella", "Disa", "Freja", "Hanna", "Julia", "Liv", "Nora", "Petra", "Selma", "Ella Maria", "Wilma",
                "Alma", "Juni", "Ines", "Saga", "Agnes", "Cleo", "Ebba", "Gry", "Idun", "Kajsa", "Maj", "Olivia", "Ronja",
                "Tilda", "Vilda", "Ylva", "Alice", "Clara", "Elsa", "Hedda")


def _demo_kon(conn):
    with conn:
        for r in conn.execute("SELECT id, fornamn FROM person WHERE kalla = 'DEMO' AND typ = 'ELEV' AND kon IS NULL").fetchall():
            if r["fornamn"] != "Milo":
                conn.execute("UPDATE person SET kon = ? WHERE id = ?", ("FLICKA" if r["fornamn"] in DEMO_FLICKOR else "POJKE", r["id"]))


_FORSKOLA_KLASS_RE = re.compile(r"^\s*(?:f[öo]rskol(?!eklass)|avd(?:elning)?\b|fsk\b)", re.I)
_FORSKOLEKLASS_RE = re.compile(r"^\s*(?:f[öo]rskoleklass|f(?:[a-d1-9]|\b|-klass))", re.I)


def verksamhet_for(klass=None, enhet=None, conn=None) -> str:
    """Klassificera en elev/grupp som FORSKOLA, FRITIDSHEM eller GRUNDSKOLA."""
    e = str(enhet or "").strip().lower()
    k = str(klass or "").strip()
    kl = k.lower()
    if e == "forskola" or (e.startswith(("förskol", "forskol")) and not e.startswith(("förskoleklass", "forskoleklass"))):
        return "FORSKOLA"
    if _FORSKOLA_KLASS_RE.match(k):
        return "FORSKOLA"
    if conn is not None and kl:
        rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'forskola_avdelningar'").fetchone()
        if rad and rad[0]:
            avd = {d.strip().lower() for d in str(rad[0]).split(",") if d.strip()}
            if kl in avd:
                return "FORSKOLA"
    if e.startswith("fritids") or kl.startswith("fritids"):
        return "FRITIDSHEM"
    return "GRUNDSKOLA"


def ar_forskola(klass=None, enhet=None, conn=None) -> bool:
    """True när klassen/avdelningen eller enheten hör till förskolan."""
    return verksamhet_for(klass, enhet, conn) == "FORSKOLA"


def verksamhet_for_arende(conn, arende_id: int) -> str | None:
    """FORSKOLA / FRITIDSHEM / GRUNDSKOLA utifrån ärendets ELEV-deltagare, eller None om inga finns."""
    if not arende_id:
        return None
    rader = conn.execute(
        "SELECT d.enhet, d.klass_enhet FROM arende_deltagare d "
        "WHERE d.arende_id = ? AND d.roll = 'ELEV'",
        (arende_id,),
    ).fetchall()
    if not rader:
        return None
    typer = {verksamhet_for(r["enhet"], r["klass_enhet"], conn) for r in rader}
    if typer == {"FORSKOLA"}:
        return "FORSKOLA"
    if typer == {"FRITIDSHEM"}:
        return "FRITIDSHEM"
    return "GRUNDSKOLA"


def ar_forskola_arende(conn, arende_id: int) -> bool:
    """True när ärendet har minst en ELEV-deltagare och samtliga hör till förskolan."""
    return verksamhet_for_arende(conn, arende_id) == "FORSKOLA"


def klass_da(klass, dag, idag=None):
    """Klassen med läsåret när ärendet är från ett tidigare läsår: 9A i år är andra elever än "9A 2026/27"."""
    from datetime import date
    from .eht_statistik import lasar_text
    from .klasslistor import lasar
    from .service import stockholm_now
    if not klass or not dag:
        return klass
    ar = lasar(date.fromisoformat(str(dag)[:10]))
    return klass if ar == lasar(idag or stockholm_now().date()) else f"{klass} {lasar_text(ar)}"


def klass_ordning(klass, enhet=None):
    """Sorteringsnyckel för klasser: förskolan först, sedan förskoleklassen (F...), årskurs 1–9 och fritidshem."""
    k = str(klass or "").strip()
    v = verksamhet_for(k, enhet)
    if v == "FORSKOLA":
        return (0, 0, k.lower())
    if v == "FRITIDSHEM":
        return (3, 0, k.lower())
    if _FORSKOLEKLASS_RE.match(k):
        return (1, 0, k.lower())
    m = re.match(r"^\s*(\d{1,2})", k)
    if m:
        return (2, int(m.group(1)), k.lower())
    return (4, 0, k.lower())


def demo_seed(conn, domain="demo.skola.se"):
    """Fyll registret med den påhittade demoskolan (kalla DEMO). Finns demoskolan redan läggs bara klasserna och
    personalen som saknas till (användaren 2026-11-01: registret ska gå från förskolan till årskurs 9)."""
    finns = conn.execute("SELECT 1 FROM person WHERE kalla = 'DEMO'").fetchone()
    if finns and all(conn.execute("SELECT 1 FROM person WHERE kalla = 'DEMO' AND typ = 'ELEV' AND klass = ?", (k,)).fetchone()
                     for k in DEMO_ELEVER):
        _demo_kon(conn)
        koppla_deltagare(conn)
        return
    nu = datetime.now(timezone.utc).isoformat(timespec="seconds")

    def adr(namn):
        import unicodedata
        s = unicodedata.normalize("NFKD", namn.lower()).encode("ascii", "ignore").decode()
        return s.replace(" ", ".") + "@" + domain

    def ny(typ, post, klass=None, titel=None, epost=True, telefon=None, enhet=None):
        f, e = _delat(post)
        namn = f"{f} {e}".strip()
        a, n = adr(namn), 2
        while conn.execute("SELECT 1 FROM person WHERE kalla = 'DEMO' AND extern_id = ?", (a,)).fetchone():
            a, n = adr(namn).replace("@", f"{n}@"), n + 1  # som Google: adam.ahlberg2@ för den andra
        return conn.execute(
            "INSERT INTO person (typ, kalla, extern_id, epost, namn, fornamn, efternamn, klass, titel, enhet, telefon, synkad_at) "
            "VALUES (?, 'DEMO', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (typ, a, a if epost else None, namn, f, e, klass, titel, enhet, telefon, nu)).lastrowid

    def har(typ, namn, klass=None):
        r = conn.execute("SELECT id FROM person WHERE kalla = 'DEMO' AND typ = ? AND namn = ? AND COALESCE(klass, '') = ?",
                         (typ, namn, klass or "")).fetchone()
        return r[0] if r else None

    with conn:
        mentor = {}
        for namn, titel, klasser in DEMO_PERSONAL:
            enhet = "Förskola" if any(ar_forskola(k) for k in klasser) else ("Fritidshem" if "fritids" in titel.lower() else None)
            pid = har("PERSONAL", namn) or ny("PERSONAL", namn, titel=titel, enhet=enhet)
            for k in klasser:
                mentor[k] = pid
        elev_id = {}
        for klass, namnen in DEMO_ELEVER.items():
            forsk = ar_forskola(klass)
            for namn in namnen:
                hela = " ".join(_delat(namn)).strip()
                pid = har("ELEV", hela, klass)
                if not pid:
                    # Förskolebarn har ingen skol-e-postadress (P3-EXT-05 / förskoleläge).
                    pid = ny("ELEV", namn, klass=klass, epost=not forsk, enhet="Förskola" if forsk else None)
                    conn.execute("INSERT INTO person_mentor (elev_id, mentor_id, kalla) VALUES (?, ?, 'DEMO')", (pid, mentor[klass]))
                elev_id[hela] = pid
        # Vårdnadshavarna finns inte i Google; i en riktig skola kommer de från InfoMentor eller läggs till för hand.
        if not finns:
            for elev, vhs in DEMO_VARDNADSHAVARE.items():
                for vh, tel in vhs:
                    vid = ny("VARDNADSHAVARE", vh, telefon=tel)
                    conn.execute("INSERT INTO person_vardnadshavare (elev_id, vh_id, kalla) VALUES (?, ?, 'DEMO')", (elev_id[elev], vid))
    _demo_kon(conn)
    koppla_deltagare(conn)
