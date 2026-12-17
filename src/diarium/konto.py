"""Konto: e-post, lösenord, aktivering och återställning (användarens regelverk 2026-10-12).

Reglerna: lösenordet är sex slumpade ord från en svensk ordlista, det visas bara en gång,
skickas aldrig i e-post, och e-postadressen måste vara verifierad. Standardbiblioteket
räcker: hashlib.scrypt för hash, secrets för slump. Inget nytt paket (ponytail).
"""
import hashlib
import os
import secrets
import threading
import unicodedata
from datetime import datetime, timedelta, timezone

from .db import logg

ANTAL_ORD = 6                    # sex ord ger 2^60 (användaren 2026-10-12)
SKILJARE = "-"                   # bindestreck, som på Effs lista (användaren 2026-10-12)

LANK_TIMMAR = 24                 # engångslänk för inloggning (användaren 2026-10-12)
KOD_MINUTER = 30                 # engångskod (användaren 2026-10-12)
FORSTA_INLOGG_MINUTER = 30       # genväg förbi koden efter aktiveringslänken (användaren 2026-11-16)
BETRODD_WEBB_DAGAR = 400         # max livslängd för cookie enligt webbläsarstandard; förnyas vid varje inloggning (2026-12-17)
MAX_FORSOEK = 10                 # försök per konto, sparas i databasen (användaren 2026-10-12)
MAX_PER_DAG = 10                 # nya länkar per dygn (användaren 2026-10-12)

_UT = threading.local()


class utkorg:
    """Mejlen i en webbförfrågan väntar här tills transaktionen är klar (användaren 2026-10-15).

    Förr skickades de mitt i transaktionen: databasen var låst och servern stod still medan SMTP svarade.
    Nu: samla i with-blocket, skicka efteråt i en tråd med tidsgräns. Utan utkorg (CLI) skickas direkt."""

    def __enter__(self):
        self.brev = []
        _UT.brev = self.brev
        return self

    def __exit__(self, *_):
        _UT.brev = None

    async def skicka(self, sekunder=15):
        """True om alla mejl gick iväg. Felet loggas utan innehåll: texten kan bära en kod eller länk."""
        import asyncio
        import logging
        from . import epost
        for brev in self.brev:
            try:
                await asyncio.wait_for(asyncio.to_thread(epost.skicka, *brev[:3], avsandare=brev[3]), sekunder)
            except Exception as e:  # SMTP-fel, nätet, tidsgränsen: personen får veta, servern står kvar
                logging.getLogger(__name__).warning("Mejlet kunde inte skickas: %s", type(e).__name__)
                return False
        return True


def _posta(till, amne, text, avsandare=None):
    lista = getattr(_UT, "brev", None)
    if lista is None:
        from . import epost
        epost.skicka(till, amne, text, avsandare=avsandare)
    else:
        lista.append((till, amne, text, avsandare))


_INNEHALL = os.path.join(os.path.dirname(__file__), "content")
_ORDLISTA = None


def ordlista():
    """Svensk ordlista, ett ord per rad. Innehållet granskas av test_konto.py."""
    global _ORDLISTA
    if _ORDLISTA is None:
        with open(os.path.join(_INNEHALL, "ordlista.txt"), encoding="utf-8") as fh:
            _ORDLISTA = [rad for rad in fh.read().split() if rad]
    return _ORDLISTA


def slumpa_losenord():
    """Sex slumpade ord, ett åt gången. Returen är klartext: visa den, spara aldrig den."""
    return SKILJARE.join(secrets.choice(ordlista()) for _ in range(ANTAL_ORD))


def norm_epost(epost):
    """Gemener och NFC, som api.py. Används till alla jämförelser av e-post."""
    return unicodedata.normalize("NFC", (epost or "").strip().lower())


SCRYPT_N_PRODUKTION = 2**15
SCRYPT_N = SCRYPT_N_PRODUKTION


def losen_hash(losenord):
    """Saltat scrypt ur standardbiblioteket. Parametrar följer med strängen så att de går att verifiera."""
    salt = secrets.token_bytes(16)
    n = SCRYPT_N
    kraft = hashlib.scrypt(losenord.encode(), salt=salt, n=n, r=8, p=1, maxmem=64 * 1024 * 1024)
    return f"scrypt${n}${8}${1}${salt.hex()}${kraft.hex()}"


def stammer_losenord(losenord, sparad_hash):
    """Jämför klartext mot sparad hash, med konstant tid (annars läcker tiden)."""
    bitar = (sparad_hash or "").split("$")
    if len(bitar) != 6 or bitar[0] != "scrypt":
        return False
    _, n, r, p, salt_hex, hash_hex = bitar
    kraft = hashlib.scrypt(losenord.encode(), salt=bytes.fromhex(salt_hex), n=int(n), r=int(r), p=int(p),
                           maxmem=64 * 1024 * 1024)
    return secrets.compare_digest(kraft.hex(), hash_hex)


def varde_hash(v):
    """Länk och kod sparas bara som hash, aldrig rakt (användaren 2026-10-12)."""
    return hashlib.sha256(v.encode()).hexdigest()


def ny_lank():
    """Engångslänk. token_urlsafe ger 256 biter och går att skriva av till papper."""
    return secrets.token_urlsafe(32)


def ny_kod():
    """Sex siffror, var för sig sedda – inget mönster i ordningen (användaren 2026-10-12)."""
    return "".join(secrets.choice("0123456789") for _ in range(6))


def nu():
    return datetime.now(timezone.utc)


def st_format(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def tolka(st):
    return datetime.strptime(st, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def giltig_till(rad):
    """Når länken eller koden går ut, räknat från skapad_at (användaren 2026-10-12)."""
    skapad = tolka(rad["skapad_at"])
    if rad["typ"] == "LANK":
        return skapad + timedelta(hours=LANK_TIMMAR)
    return skapad + timedelta(minutes=KOD_MINUTER)


def ar_aktuell(rad):
    """Ej utgången, ej använd, ej stoppad på försök, och gjord för något."""
    if rad["forbrukad_at"] is not None or rad["foresl_at"] is None:
        return False
    if int(rad["forsoek"] or 0) >= MAX_FORSOEK:
        return False
    return giltig_till(rad) > nu()


def stammar_varde(rad, v):
    """Jämför värdet mot radens hash, konstant tid."""
    return secrets.compare_digest(varde_hash(v), rad["hash"])


def forbrauka(conn, rad):
    """Engångs: markera raden använd. Andra försöket får nej (användaren 2026-10-12).
    Falskt om raden redan var använd: två samtidiga försök kan inte båda lyckas (slutgranskningen 2026-10-17)."""
    return conn.execute("UPDATE aktivering SET forbrukad_at = ? WHERE id = ? AND forbrukad_at IS NULL",
                        (st_format(nu()), rad["id"])).rowcount == 1


def raka_forsoek(conn, rad):
    """Räkna försök per konto i databasen – det håller över en omstart (användaren 2026-10-12)."""
    conn.execute("UPDATE aktivering SET forsoek = forsoek + 1 WHERE id = ?", (rad["id"],))


def antal_sista_dygnet(conn, anvandare_id):
    """Hur många nya länkar har kontot fått det senaste dygnet? Max tio (användaren 2026-10-12)."""
    grans = st_format(nu() - timedelta(days=1))
    row = conn.execute(
        "SELECT COUNT(*) FROM aktivering WHERE anvandare_id = ? AND typ = 'LANK' AND skapad_at > ?",
        (anvandare_id, grans)).fetchone()
    return int(row[0] or 0)


def lank_url(varde, bas=""):
    """Fullständig adress till engångslänken. Själva värdet är hemligheten, aldrig lösenordet (användaren 2026-10-12).

    Bara https utåt (spec 11). Undantaget är demon på den egna maskinen."""
    if bas and not bas.startswith("https://") and not bas.startswith(("http://127.0.0.1", "http://localhost")):
        raise ValueError("Länken måste vara https (användarens regelverk 2026-10-12).")
    return f"{bas.rstrip('/')}/aktivering/{varde}" if bas else f"/aktivering/{varde}"


def _avsandare():
    """Skolans namn under hälsningen, så att mottagaren känner igen avsändaren (användaren 2026-10-15)."""
    from .epost import sparad
    skola = sparad("huvudman_namn")
    return f"Autodiarium{', ' + skola if skola else ''}"


def text_losen(namn, url):
    """Mejlet med länken till lösenordet. Lösenordet står aldrig i mejlet (användaren 2026-10-12)."""
    return (f"Hej {namn}!\n\n"
            f"Klicka på länken för att hämta ditt lösenord till Autodiarium:\n\n{url}\n\n"
            f"Länken fungerar en gång och gäller i {LANK_TIMMAR} timmar. Lösenordet visas på webbsidan när du har "
            "klickat. Vi skickar aldrig lösenord med e-post.\n\n"
            "Väntade du dig inte det här mejlet? Gör ingenting, så händer ingenting.\n\n"
            f"Hälsningar\n{_avsandare()}")


def text_verifiering(namn, kod, url):
    """Mejlet som bekräftar en e-postadress: koden först, länken som alternativ."""
    return (f"Hej {namn}!\n\n"
            f"Din kod är: {kod}\n\n"
            f"Skriv koden på sidan i Autodiarium. Koden gäller i {KOD_MINUTER} minuter.\n\n"
            f"Du kan också bekräfta adressen med den här länken:\n{url}\n\n"
            "Väntade du dig inte det här mejlet? Gör ingenting, så händer ingenting.\n\n"
            f"Hälsningar\n{_avsandare()}")


# --- Steg 3: hitill kallar CLI och webben. Varje skrivning går hit (användaren 2026-10-12).

AMNE = {"LOSEN": "Ditt konto i Autodiarium – hämta ditt lösenord",
        "INLOGGNING": "Bekräfta din e-postadress – kod {kod}",
        "ATERHALL": "Bekräfta din reservadress – kod {kod}"}
_KOLUMN = {"INLOGGNING": "epost_verifierad_at", "ATERHALL": "aterhall_verifierad_at"}


def senaste_kod(conn, anv_id, vilken):
    """Den senaste kodraden för en adress, även en utgången, låst eller använd. Läser bara (användaren 2026-10-12)."""
    return conn.execute("SELECT * FROM aktivering WHERE anvandare_id = ? AND typ = 'KOD' AND gjord_for = ?"
                        " ORDER BY id DESC", (anv_id, vilken)).fetchone()


def stang_oppna(conn, anv_id):
    """Kontots öppna länkar, koder och påbörjade inloggningar slutar gälla. Efter en återställning, ett nytt lösenord
    eller en avstängning ska inget som skickades före dem fungera (säkerhetsgranskningen pass 03). Ingen commit."""
    t = st_format(nu())
    conn.execute("UPDATE aktivering SET forbrukad_at = ? WHERE anvandare_id = ? AND forbrukad_at IS NULL", (t, anv_id))
    conn.execute("UPDATE inlogg_steg2 SET forbrukad_at = ? WHERE anvandare_id = ? AND forbrukad_at IS NULL", (t, anv_id))


def starta(conn, anv_id, vem):
    """Börja om från början: nollställ inloggningen, avsluta alla, skicka en ny engångslänk (spec 3 och 8).

    Identitet, roll, historik och data finns kvar – samma rad. Returen är länkens värde i klartext,
    som bara den som har öppen terminal skriver ut. Ingen commit (kallelsen ansvarar)."""
    from . import auth
    from . import epost
    if antal_sista_dygnet(conn, anv_id) >= MAX_PER_DAG:
        logg(conn, vem, "LANK_GRANS", "anvandare", anv_id)
        return None
    anv = conn.execute("SELECT id, namn, epost FROM anvandare WHERE id = ?", (anv_id,)).fetchone()
    if not anv:
        return None
    conn.execute("UPDATE anvandare SET losen_hash = NULL, token_hash = NULL, epost_verifierad_at = NULL,"
                 " aterhall_epost = NULL, aterhall_verifierad_at = NULL, aktiverad_at = NULL,"
                 " forsta_inlogg_utan_kod_till = NULL WHERE id = ?", (anv_id,))
    auth.avsluta_alla(conn, anv_id)
    varde = ny_lank()
    t = st_format(nu())
    # Alla gamla länkar och koder slutar gälla. En glömt-länk går också till reservadressen; efter en återställning
    # gav den annars ett lösenord och en inloggning utan kod (granskningen 2026-11-18).
    stang_oppna(conn, anv_id)
    conn.execute("INSERT INTO aktivering (anvandare_id, typ, epost, hash, gjord_for, skapad_at, foresl_at)"
                 " VALUES (?, 'LANK', ?, ?, 'LOSEN', ?, ?)", (anv_id, anv["epost"], varde_hash(varde), t, t))
    logg(conn, vem, "ATERSTALLNING_START", "anvandare", anv_id)
    if epost.installd():
        _posta(anv["epost"], AMNE["LOSEN"], text_losen(anv["namn"], lank_url(varde, epost.publik_url())), "Ditt konto")
    return varde


def glomt_lank(conn, anv_id):
    """Glömt lösenordet: bara en länk, ingen nollställning (användaren 2026-10-15).

    Förr nollställdes kontot direkt, och då kunde vem som helst som kände till adressen låsa ute personen.
    Nu händer ingenting förrän länken används: då byts lösenordet och alla inloggningar avslutas.
    Länken går till inloggningsadressen och till reservadressen, om den är bekräftad. Ingen commit."""
    from . import epost
    # Glömt-länkar får bara ta hälften av dygnets länkar. Den som skriver någons adress tio gånger stänger då inte
    # systemadministratörens återställning (säkerhetsgranskningen pass 03).
    if antal_sista_dygnet(conn, anv_id) >= MAX_PER_DAG // 2:
        logg(conn, "SJÄLVSERVICE", "LANK_GRANS", "anvandare", anv_id)
        return None
    anv = conn.execute("SELECT id, namn, epost, aterhall_epost, aterhall_verifierad_at, aktiverad_at FROM anvandare"
                       " WHERE id = ?",
                       (anv_id,)).fetchone()
    varde = ny_lank()
    t = st_format(nu())
    conn.execute("INSERT INTO aktivering (anvandare_id, typ, epost, hash, gjord_for, skapad_at, foresl_at)"
                 " VALUES (?, 'LANK', ?, ?, 'LOSEN', ?, ?)", (anv_id, anv["epost"], varde_hash(varde), t, t))
    logg(conn, "SJÄLVSERVICE", "GLOMT_LANK", "anvandare", anv_id)
    if epost.installd():
        text = text_losen(anv["namn"], lank_url(varde, epost.publik_url()))
        # Reservadressen får länken bara för ett färdigt konto. Före det gav länken en inloggning utan kod, och den
        # genvägen är bara till för den som visat att den har inloggningsadressen (säkerhetsgranskningen pass 03).
        reserv = anv["aterhall_epost"] if anv["aterhall_verifierad_at"] and anv["aktiverad_at"] else None
        for adress in {anv["epost"], reserv} - {None, ""}:
            _posta(adress, AMNE["LOSEN"], text, "Nytt lösenord")
    return varde


def hitta_lank(conn, varde):
    """Länken som hör till värdet, om den är aktuell. Läser bara (användaren 2026-10-12)."""
    # Ett avstängt konto får inget lösenord genom en gammal länk (säkerhetsgranskningen pass 03).
    for rad in conn.execute("SELECT k.* FROM aktivering k JOIN anvandare a ON a.id = k.anvandare_id"
                            " WHERE k.typ = 'LANK' AND k.hash = ? AND a.aktiv = 1", (varde_hash(varde),)):
        if ar_aktuell(rad):
            return rad
    return None


def visa_losenord(conn, rad):
    """Endast efter ett klick: engånga länken, skapa lösenordet, visa det en gång (användaren 2026-10-12).
    None om länken redan är använd."""
    if not forbrauka(conn, rad):
        return None
    # En länk ger ett lösenord. Kontots andra öppna länkar slutar gälla, så att varje länk inte ger en ny genväg
    # förbi koden (granskningen 2026-11-18).
    conn.execute("UPDATE aktivering SET forbrukad_at = ? WHERE anvandare_id = ? AND typ = 'LANK' AND gjord_for = 'LOSEN'"
                 " AND forbrukad_at IS NULL", (st_format(nu()), rad["anvandare_id"]))
    # En påbörjad inloggning med det gamla lösenordet gäller inte heller (säkerhetsgranskningen pass 03).
    conn.execute("UPDATE inlogg_steg2 SET forbrukad_at = ? WHERE anvandare_id = ? AND forbrukad_at IS NULL",
                 (st_format(nu()), rad["anvandare_id"]))
    l = slumpa_losenord()
    from . import auth
    auth.avsluta_alla(conn, rad["anvandare_id"])  # nytt lösenord: gamla inloggningar gäller inte längre
    # Länken kom till inloggningsadressen: att den är klickad visar att adressen är personens.
    # Den behöver inte bekräftas en gång till (användaren 2026-10-15).
    # Första inloggningen direkt efter länken behöver ingen kod till samma adress: klicket visade redan att
    # adressen är personens (användaren 2026-11-16, alternativ A). Bara för ett konto som inte är klart än, bara
    # en gång och bara i 30 minuter: en återställningslänk till ett färdigt konto ger ingen genväg.
    t = st_format(nu())
    conn.execute("UPDATE anvandare SET losen_hash = ?, epost_verifierad_at = ?,"
                 " forsta_inlogg_utan_kod_till = CASE WHEN aktiverad_at IS NULL THEN ? ELSE NULL END WHERE id = ?",
                 (losen_hash(l), t, st_format(nu() + timedelta(minutes=FORSTA_INLOGG_MINUTER)), rad["anvandare_id"]))
    logg(conn, "SYSTEM", "LOSENORD_HAMTAT", "anvandare", rad["anvandare_id"])
    return l


def forsta_inlogg_kaka(conn, anv_id):
    """Kakan som binder genvägen till webbläsaren som klickade på länken (användaren 2026-11-18, konto_spec). Bara när
    länken gav en genväg. Databasen sparar bara kakans hash. Returnerar kakans värde, eller None. Ingen commit."""
    if not conn.execute("SELECT 1 FROM anvandare WHERE id = ? AND forsta_inlogg_utan_kod_till IS NOT NULL",
                        (anv_id,)).fetchone():
        return None
    kaka = secrets.token_urlsafe(32)
    conn.execute("UPDATE anvandare SET forsta_inlogg_hash = ? WHERE id = ?", (varde_hash(kaka), anv_id))
    return kaka


def ta_forsta_inlogg(conn, anv_id, kaka=None, nu_=None):
    """Sant en gång: den som loggar in strax efter aktiveringslänken slipper koden till samma adress. Flaggan
    förbrukas här, så att genvägen inte kan användas igen (användaren 2026-11-16). Bara i webbläsaren som klickade på
    länken: kakan ska stämma (användaren 2026-11-18). En annan webbläsare får koden som vanligt."""
    if not kaka:
        return False
    # En enda UPDATE: två samtidiga inloggningar kan inte båda få genvägen (granskningen 2026-11-18).
    with conn:
        return conn.execute("UPDATE anvandare SET forsta_inlogg_utan_kod_till = NULL, forsta_inlogg_hash = NULL"
                            " WHERE id = ? AND forsta_inlogg_utan_kod_till >= ? AND forsta_inlogg_hash = ?",
                            (anv_id, st_format(nu_ or nu()), varde_hash(kaka))).rowcount == 1


def byt_losenord(conn, anv_id, nuvarande, behall=None):
    """Nytt lösenord från Mitt konto (S5b, docs/plan/2026-11-13_sex_beslut.md). Regeln från 2026-10-12 gäller: sex
    slumpade ord, som visas en gång. Personen visar sitt nuvarande lösenord. Andra inloggningar avslutas, sessionen
    `behall` fortsätter. Returnerar det nya lösenordet i klartext. LookupError: kontot har inget lösenord;
    ValueError: fel lösenord. Ingen commit."""
    rad = conn.execute("SELECT losen_hash FROM anvandare WHERE id = ? AND aktiv = 1", (anv_id,)).fetchone()
    if not rad or not rad["losen_hash"]:
        raise LookupError("Ditt konto har inget lösenord än. Be systemadministratören om en länk för att hämta ett.")
    if not stammer_losenord(nuvarande or "", rad["losen_hash"]):
        raise ValueError("Lösenordet stämmer inte. Skriv ditt nuvarande lösenord.")
    l = slumpa_losenord()
    from . import auth
    auth.avsluta_alla(conn, anv_id, utom=behall)
    conn.execute("UPDATE anvandare SET losen_hash = ? WHERE id = ?", (losen_hash(l), anv_id))
    logg(conn, "ANVANDARE", "LOSENORD_BYTT", "anvandare", anv_id, aktor_id=str(anv_id))
    return l


def skicka_verifiering(conn, anv, vilken):
    """Kod och länk till en av adresserna, i samma mejl (spec 2 steg 8 och 10). Returen är koden i klartext."""
    from . import epost
    if antal_sista_dygnet(conn, anv["id"]) >= MAX_PER_DAG:
        logg(conn, "SYSTEM", "LANK_GRANS", "anvandare", anv["id"])
        return None
    adress = anv["epost"] if vilken == "INLOGGNING" else anv["aterhall_epost"]
    kod, lank = ny_kod(), ny_lank()
    t = st_format(nu())
    for typ, v in (("KOD", kod), ("LANK", lank)):
        conn.execute("INSERT INTO aktivering (anvandare_id, typ, epost, hash, gjord_for, skapad_at, foresl_at)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?)", (anv["id"], typ, adress, varde_hash(v), vilken, t, t))
    if epost.installd():
        _posta(adress, AMNE[vilken].format(kod=kod),
               text_verifiering(anv["namn"], kod, lank_url(lank, epost.publik_url())), "Bekräfta e-post")
    return kod


def verifiera(conn, anv_id, vilken):
    """Markera en adress som verifierad. När båda är verifierade är kontot aktiverat (användaren 2026-10-12)."""
    t = st_format(nu())
    conn.execute(f"UPDATE anvandare SET {_KOLUMN[vilken]} = ? WHERE id = ?", (t, anv_id))
    conn.execute("UPDATE aktivering SET forbrukad_at = ? WHERE anvandare_id = ? AND gjord_for = ?"
                 " AND forbrukad_at IS NULL", (t, anv_id, vilken))
    anv = conn.execute("SELECT epost_verifierad_at, aterhall_verifierad_at FROM anvandare WHERE id = ?",
                       (anv_id,)).fetchone()
    if anv["epost_verifierad_at"] and anv["aterhall_verifierad_at"]:
        conn.execute("UPDATE anvandare SET aktiverad_at = ? WHERE id = ?", (t, anv_id))
        logg(conn, "SYSTEM", "KONTO_AKTIVERAT", "anvandare", anv_id)


def prova_kod(conn, anv_id, vilken, kod):
    """Rätta koden mot den senaste aktuella. Fel räknas, tio försök dödar koden (användaren 2026-10-12).

    True = rätt (koden är använd och adressen är verifierad), annars False (fel, utgången eller låst)."""
    rad = senaste_kod(conn, anv_id, vilken)
    if rad is None or not ar_aktuell(rad):
        return False
    if not stammar_varde(rad, kod):
        raka_forsoek(conn, rad)
        return False
    if not forbrauka(conn, rad):
        return False
    verifiera(conn, anv_id, vilken)
    return True


def satt_aterhall(conn, anv_id, adress):
    """Återställningsadressen måste vara en annan än inloggningsadressen (användarens regelverk 2026-10-12)."""
    a = norm_epost(adress)
    anv = conn.execute("SELECT epost FROM anvandare WHERE id = ?", (anv_id,)).fetchone()
    if not a or a == norm_epost(anv["epost"]):
        raise ValueError("Återställningsadressen måste vara en annan än inloggningsadressen.")
    conn.execute("UPDATE anvandare SET aterhall_epost = ?, aterhall_verifierad_at = NULL WHERE id = ?", (a, anv_id))
    return a


# --- Tvåfaktor vid varje inloggning (IMY:s rekommendation, användaren 2026-10-15).
# Rätt lösenord räcker inte. Ett mejl med kod och länk går till inloggningsadressen, och först
# när koden är skriven (eller länken öppnad i samma webbläsare) blir det en inloggning.

def text_inlogg(namn, kod, url):
    """Mejlet med inloggningskoden: koden först, länken som alternativ."""
    return (f"Hej {namn}!\n\n"
            f"Din inloggningskod är: {kod}\n\n"
            f"Skriv koden på inloggningssidan. Koden gäller i {KOD_MINUTER} minuter.\n\n"
            f"Du kan också logga in med länken. Öppna den i samma webbläsare där du skrev lösenordet:\n{url}\n\n"
            "Försökte du inte logga in nyss? Då kan någon känna till ditt lösenord. Byt det med "
            "Glömt lösenordet? på inloggningssidan.\n\n"
            f"Hälsningar\n{_avsandare()}")


def for_manga_fel_koder(conn, anv_id):
    """Tio fel koder den senaste timmen, i alla kontots steg tillsammans? Varje lösenordsinloggning ger ett nytt steg
    med tio nya försök, så gränsen måste gälla kontot (säkerhetsgranskningen pass 03). Läser bara."""
    timme = st_format(nu() - timedelta(hours=1))
    return conn.execute("SELECT COALESCE(SUM(forsoek), 0) FROM inlogg_steg2 WHERE anvandare_id = ? AND skapad_at > ?",
                        (anv_id, timme)).fetchone()[0] >= MAX_FORSOEK


def starta_inlogg(conn, anv, kom_ihag=False, lita_pa=False):
    """Lösenordet stämde. Skicka kod och länk, returnera (webbläsarens värde, koden). Ingen commit.

    Äldre väntande steg för kontot slutar gälla: bara det senaste mejlet fungerar."""
    from . import epost
    t = st_format(nu())
    conn.execute("UPDATE inlogg_steg2 SET forbrukad_at = ? WHERE anvandare_id = ? AND forbrukad_at IS NULL",
                 (t, anv["id"]))
    webb, kod, lank = ny_lank(), ny_kod(), ny_lank()
    conn.execute(
        "INSERT INTO inlogg_steg2 (anvandare_id, webblasare_hash, kod_hash, lank_hash, skapad_at, kom_ihag, lita_pa)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (anv["id"], varde_hash(webb), varde_hash(kod), varde_hash(lank), t, 1 if kom_ihag else 0, 1 if lita_pa else 0),
    )
    if epost.installd():
        url = f"{epost.publik_url().rstrip('/')}/inlogg/lank/{lank}"
        _posta(anv["epost"], f"Din inloggningskod: {kod}", text_inlogg(anv["namn"], kod, url), "Inloggningskod")
    return webb, kod


def skapa_betrodd_webblasare(conn, anv_id):
    """Registrera den här webbläsaren som betrodd för 2FA (beslut av användaren 2026-12-17).
    Returnerar kakans värde i klartext (bara SHA-256-hashen sparas i databasen). Ingen commit."""
    varde = secrets.token_urlsafe(32)
    t = st_format(nu())
    conn.execute(
        "INSERT INTO betrodd_webblasare (id_hash, anvandare_id, skapad_at, senast_anvand_at) VALUES (?, ?, ?, ?)",
        (varde_hash(varde), anv_id, t, t),
    )
    logg(conn, "ANVANDARE", "BETRODD_WEBBLASARE_NY", tabell="anvandare", rad_id=anv_id, kanal="webb", aktor_id=str(anv_id))
    return varde


def ar_betrodd_webblasare(conn, anv_id, kaka):
    """Sant om kakan tillhör en sparad betrodd webbläsare för just den här användaren. Uppdaterar senast_anvand_at."""
    if not kaka:
        return False
    h = varde_hash(kaka)
    rad = conn.execute(
        "SELECT 1 FROM betrodd_webblasare WHERE id_hash = ? AND anvandare_id = ?", (h, anv_id)
    ).fetchone()
    if not rad:
        return False
    with conn:
        conn.execute("UPDATE betrodd_webblasare SET senast_anvand_at = ? WHERE id_hash = ?", (st_format(nu()), h))
    return True


def antal_betrodda_webblasare(conn, anv_id):
    """Antal betrodda webbläsare sparade för kontot."""
    try:
        return int(conn.execute("SELECT COUNT(*) FROM betrodd_webblasare WHERE anvandare_id = ?", (anv_id,)).fetchone()[0])
    except Exception:
        return 0


def vantande_inlogg(conn, webb):
    """Det väntande steget för webbläsaren, om det fortfarande gäller. Läser bara."""
    if not webb:
        return None
    rad = conn.execute("SELECT s.*, a.epost, a.namn FROM inlogg_steg2 s JOIN anvandare a ON a.id = s.anvandare_id"
                       " WHERE s.webblasare_hash = ? AND a.aktiv = 1", (varde_hash(webb),)).fetchone()
    if rad is None or rad["forbrukad_at"] or int(rad["forsoek"]) >= MAX_FORSOEK:
        return None
    if tolka(rad["skapad_at"]) + timedelta(minutes=KOD_MINUTER) <= nu():
        return None
    return rad


def prova_inlogg(conn, rad, kod=None, lank=None):
    """Rätt kod eller länk förbrukar steget och ger True. Fel räknas; tio fel och steget är dött. Ingen commit."""
    ratt = (kod is not None and secrets.compare_digest(varde_hash(kod), rad["kod_hash"])) or \
           (lank is not None and secrets.compare_digest(varde_hash(lank), rad["lank_hash"]))
    if not ratt:
        conn.execute("UPDATE inlogg_steg2 SET forsoek = forsoek + 1 WHERE id = ?", (rad["id"],))
        return False
    return conn.execute("UPDATE inlogg_steg2 SET forbrukad_at = ? WHERE id = ? AND forbrukad_at IS NULL",
                        (st_format(nu()), rad["id"])).rowcount == 1
