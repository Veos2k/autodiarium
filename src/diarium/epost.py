"""Skicka e-post till den som begärt handlingar. Inställs med miljövariabler:

DIARIUM_SMTP_HOST, DIARIUM_SMTP_PORT (587), DIARIUM_SMTP_USER, DIARIUM_SMTP_PASS, DIARIUM_SMTP_FROM.
Utan DIARIUM_SMTP_HOST skickas ingenting. Då skickar registratorn svaret själv.
"""
import os
import smtplib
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
    with smtplib.SMTP(host, port, timeout=30) as s:
        if port != 25:
            s.starttls()
        if os.environ.get("DIARIUM_SMTP_USER"):
            s.login(os.environ["DIARIUM_SMTP_USER"], os.environ.get("DIARIUM_SMTP_PASS", ""))
        s.send_message(msg)
