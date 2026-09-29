"""Skicka e-post till den som begärt handlingar. Inställs med miljövariabler:

DIARIUM_SMTP_HOST, DIARIUM_SMTP_PORT (587), DIARIUM_SMTP_USER, DIARIUM_SMTP_PASS, DIARIUM_SMTP_FROM.
Utan DIARIUM_SMTP_HOST skickas ingenting. Då skickar registratorn svaret själv.
"""
import os
import smtplib
import ssl
from email.message import EmailMessage


def installd():
    return bool(os.environ.get("DIARIUM_SMTP_HOST"))


def skicka(till, amne, text):
    """Skicka ett vanligt textmejl. Fel från servern går vidare till den som anropar."""
    host = os.environ["DIARIUM_SMTP_HOST"]
    port = int(os.environ.get("DIARIUM_SMTP_PORT", "587"))
    msg = EmailMessage()
    msg["From"] = os.environ.get("DIARIUM_SMTP_FROM") or os.environ.get("DIARIUM_SMTP_USER") or "diarium@localhost"
    msg["To"] = till
    msg["Subject"] = amne
    msg.set_content(text)
    # Serverns certifikat kontrolleras alltid (utan context kontrollerar smtplib inte certifikatet).
    tls = ssl.create_default_context()
    if port == 465:
        smtp, krypterad = smtplib.SMTP_SSL(host, port, timeout=30, context=tls), True
    else:
        smtp, krypterad = smtplib.SMTP(host, port, timeout=30), False
    with smtp as s:
        if not krypterad:
            s.ehlo()
            # Port 25 används ibland mot en intern server utan TLS; annars krävs STARTTLS.
            if port != 25 or s.has_extn("starttls"):
                s.starttls(context=tls)
                s.ehlo()
                krypterad = True
        if os.environ.get("DIARIUM_SMTP_USER"):
            if not krypterad:
                raise OSError("E-postservern erbjuder inte kryptering. Lösenordet skickas inte okrypterat.")
            s.login(os.environ["DIARIUM_SMTP_USER"], os.environ.get("DIARIUM_SMTP_PASS", ""))
        s.send_message(msg)
