"""Skicka e-post till den som begärt handlingar. Inställs med miljövariabler:

DIARIUM_SMTP_HOST, DIARIUM_SMTP_PORT (587), DIARIUM_SMTP_USER, DIARIUM_SMTP_PASS, DIARIUM_SMTP_FROM.
Utan DIARIUM_SMTP_HOST skickas ingenting. Då skickar registratorn svaret själv.

Varje värde kan också sättas på webben, under Inställningar -> E-post (användaren 2026-10-14).
Miljövariabeln på servern vinner. Lösenordet visas aldrig igen när det väl är sparat.
"""
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

# Nyckel i inställningstabellen -> miljövariabel som gäller före den.
MILJO = {"host": "DIARIUM_SMTP_HOST", "port": "DIARIUM_SMTP_PORT", "user": "DIARIUM_SMTP_USER",
         "pass": "DIARIUM_SMTP_PASS", "from": "DIARIUM_SMTP_FROM", "publik_url": "DIARIUM_PUBLIK_URL"}

# Namnet ovan -> nyckeln i inställningstabellen.
NYCKEL = {"host": "smtp_host", "port": "smtp_port", "user": "smtp_user", "pass": "smtp_pass",
          "from": "smtp_from", "publik_url": "publik_url"}


def sparad(namn):
    """Så här står det i inställningstabellen. Tomt om inget är sparat där.
    En läsande anslutning: den får aldrig låsa databasen medan en annan skriver."""
    import sqlite3
    from . import db
    sokvag = db.db_sokvag()
    if not os.path.exists(sokvag):
        return ""
    conn = sqlite3.connect(f"file://{sokvag}?mode=ro", uri=True)
    try:
        rad = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (NYCKEL.get(namn, namn),)).fetchone()
        return rad[0] if rad else ""
    finally:
        conn.close()


def varde(namn):
    """Ett e-postvärde: miljövariabeln på servern först, annars inställningen från webben."""
    return os.environ.get(MILJO[namn]) or sparad(namn)


def publik_url():
    """Adressen som länkarna i mejlen ska använda. Tom när ingen är satt."""
    return varde("publik_url")


def installd():
    return bool(varde("host"))


def _imap_server():
    """IMAP-servern av SMTP-servern: smtp. i början byts mot imap. (Gmail: smtp.gmail.com -> imap.gmail.com.)"""
    host = varde("host")
    return "imap." + host[5:] if host.startswith("smtp.") else host


def imap_konto():
    """Kontot som diariet läser in mejl med: (server, användarnamn, lösenord) eller None.

    Miljövariablerna IMAP_HOST, IMAP_USER och IMAP_PASS gäller före inställningarna på webben. Utan dem krävs att
    "Ta emot mejl" är ikryssat och att SMTP-kontot är inställt: samma Google lösenord för appar fungerar till IMAP."""
    if all(os.environ.get(k) for k in ("IMAP_HOST", "IMAP_USER", "IMAP_PASS")):
        return tuple(os.environ[k] for k in ("IMAP_HOST", "IMAP_USER", "IMAP_PASS"))
    if sparad("imap_pa") != "1":
        return None
    user, losenord = varde("user"), varde("pass")
    host = sparad("imap_host") or _imap_server()
    return (host, user, losenord) if all([host, user, losenord]) else None


class HeltNamn(str):
    """Ett avsändarnamn som används som det är, utan "Diarium [ ]": AI-assistentens mejl (assistent.avsandare, E8 i
    docs/plan/2026-11-19_en_sida_samtal_notiser.md)."""


def avsandarnamn(avsandare=None):
    """Namnet som syns i inkorgen. Användaren 2026-10-24: hakparentesen säger vad mejlet gäller (förut stod det alltid
    "logga in" i hakparentesen), till exempel "Diarium [Kvitto på anmälan]"."""
    if isinstance(avsandare, HeltNamn):
        return str(avsandare)
    return f"Diarium [{avsandare}]" if avsandare else "Diarium"


UTSKICK_RUBRIK = "X-Autodiarium-Utskick"


def utskick_markering(message_id):
    """Rubrikens värde: en HMAC av mejlets Message-ID. En avsändare utifrån kan inte sätta den och därmed hålla sitt mejl
    utanför diariet (säkerhetsgranskningen pass 03). Nyckeln är SMTP-lösenordet och DIARIUM_KOD_NYCKEL, som bara
    servern har."""
    import hashlib
    import hmac
    nyckel = f"{varde('pass') or ''}\n{os.environ.get('DIARIUM_KOD_NYCKEL', '')}".encode()
    return hmac.new(nyckel, str(message_id or "").strip().encode(), hashlib.sha256).hexdigest()[:32]


def eget_utskick(msg):
    """Är mejlet diariets eget utskick (en bekräftelse, ett kvitto, en fråga)? Det är ett funktionsdokument och
    registreras aldrig (användaren 2026-11-02: "de ska inte sparas alls"). Känns igen på rubriken som skicka sätter,
    eller på att avsändaren är diariets egen adress."""
    import hmac
    import re
    if hmac.compare_digest(str(msg.get(UTSKICK_RUBRIK) or ""), utskick_markering(msg.get("Message-ID"))):
        return True
    # Den råa rubriken: tolkningen ger upp vid ett visningsnamn med hakparentes utan citattecken.
    try:
        fran_rad = " ".join(str(v) for k, v in msg.raw_items() if k.lower() == "from")
    except AttributeError:
        fran_rad = str(msg.get("From") or "")
    adresser = re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", fran_rad)
    fran = adresser[-1].lower() if adresser else ""
    egna = {str(v).strip().lower() for v in (varde("from"), varde("user")) if v and "@" in str(v)}
    imap = os.environ.get("IMAP_USER") or ""
    if "@" in imap:
        egna.add(imap.strip().lower())
    return bool(fran) and fran in egna


def skicka(till, amne, text, avsandare=None):
    """Skicka ett vanligt textmejl. avsandare: vad mejlet gäller, i hakparentesen efter Diarium i inkorgen.
    Fel från servern går vidare till den som anropar."""
    host = varde("host")
    port = int(varde("port") or "587")
    msg = EmailMessage()
    msg["From"] = formataddr((avsandarnamn(avsandare), varde("from") or varde("user") or "diarium@localhost"))
    msg["To"] = till
    msg["Subject"] = amne
    from email.utils import make_msgid
    msg["Message-ID"] = make_msgid(domain=(varde("from") or varde("user") or "diarium@localhost").split("@")[-1])
    msg[UTSKICK_RUBRIK] = utskick_markering(msg["Message-ID"])  # diariet registrerar aldrig sitt eget mejl
    msg.set_content(text)
    # Serverns certifikat kontrolleras alltid (utan context kontrollerar smtplib inte certifikatet).
    tls = ssl.create_default_context()
    if port == 465:
        smtp, krypterad = smtplib.SMTP_SSL(host, port, timeout=15, context=tls), True
    else:
        smtp, krypterad = smtplib.SMTP(host, port, timeout=15), False
    with smtp as s:
        if not krypterad:
            s.ehlo()
            # Port 25 används ibland mot en intern server utan TLS; annars krävs STARTTLS.
            if port != 25 or s.has_extn("starttls"):
                s.starttls(context=tls)
                s.ehlo()
                krypterad = True
        if varde("user"):
            if not krypterad:
                raise OSError("E-postservern erbjuder inte kryptering. Lösenordet skickas inte okrypterat.")
            s.login(varde("user"), varde("pass"))
        s.send_message(msg)
