"""Datumformat: vilket format ska användas, och hur formateras."""
import contextvars

# Kontextvariabel: vilket datumformat ska användas för denna request?
datumformat_var = contextvars.ContextVar("datumformat", default="ISO")
# Formatet som webbläsaren föreslår. Används bara när personen själv har valt "Automatiskt".
webblasar_var = contextvars.ContextVar("datumformat_webblasare", default="ISO")
# Standard är svenskt datum (ISO, 2026-09-25), för alla och även utan inloggning (användaren 2026-10-02).
STANDARD = "ISO"

FORMAT = ("AUTO", "ISO", "EU_PUNKT", "EU_SNED", "US")


def fran_webblasaren(cookie):
    """Formatet som webbläsaren räknade fram (app.js sätter kakan datumformat_auto), eller None."""
    return cookie if cookie in FORMAT and cookie != "AUTO" else None


def upplost(sparat, accept_language):
    """Bestäm vilket datumformat som ska användas.

    - Om sparat är satt (ISO/EU_PUNKT/EU_SNED/US) används det.
    - Om sparat är AUTO (eller tomt) används webbläsarens språk.
    """
    if sparat and sparat != "AUTO":
        return sparat
    # Uppskatta språket från Accept-Language (första språkkoden)
    if not accept_language:
        return "ISO"
    sprak = accept_language.split(",")[0].strip().split(";")[0].strip().lower()
    # Ta bara språkdel (först del av "sv-SE")
    sprakdel = sprak.split("-")[0]
    # ISO: svenska, lettiska, ungerska, japanska, kinesiska, koreanska, kanadensiska
    if sprakdel == "sv" or sprakdel in ("lt", "hu", "ja", "zh", "ko"):
        return "ISO"
    if sprak in ("fr-ca", "en-ca"):
        return "ISO"
    # US: amerikansk engelska
    if sprak == "en-us" or sprakdel == "en" and sprak == "en":
        return "US"
    # EU_SNED: övrig engelska, franska, spanska, italienska, portugisiska, nederländska
    if (sprakdel == "en" and sprak != "en-us" and sprak != "en") or \
       sprakdel in ("fr", "es", "it", "pt", "nl"):
        return "EU_SNED"
    # EU_PUNKT: tysk, finsk, norsk, danska, polska, tjeckiska, ryska, turkiska
    if sprakdel in ("de", "fi", "nb", "no", "da", "pl", "cs", "ru", "tr"):
        return "EU_PUNKT"
    # Default: ISO
    return "ISO"


def formatera(iso_str, format):
    """Formatera en ISO-datumsträng enligt valt format."""
    if not iso_str:
        return ""
    from datetime import datetime
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    except Exception:
        return iso_str
    tid = ""
    if dt.hour or dt.minute:
        tid = f" {dt.hour:02d}:{dt.minute:02d}"
    if format == "ISO":
        return dt.strftime("%Y-%m-%d") + tid
    elif format == "EU_PUNKT":
        return dt.strftime("%d.%m.%Y") + tid
    elif format == "EU_SNED":
        return dt.strftime("%d/%m/%Y") + tid
    elif format == "US":
        return dt.strftime("%m/%d/%Y") + tid
    return dt.strftime("%Y-%m-%d") + tid
