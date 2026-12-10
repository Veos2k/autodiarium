"""Hämta huvudmannens uppgifter från öppna källor (användaren 2026-10-23: "Lägg till så att AI kan gå ut och hämta
informationen", till exempel från organisationsnumret).

Källorna, i ordning:
1. Skolverkets Skolenhetsregistret (öppet API, inget konto): huvudmannens namn, adress, e-post och telefon (från SCB:s
   företagsregister), kommunerna och skolenheterna; för en vald skolenhet besöksadress, telefon, e-post och webbplats.
2. Skolans eller huvudmannens webbplats (adressen från registret): AI-stödet (den lokala modellen) läser sidan och
   letar efter öppettider och telefontider.
3. Brave Search, bara om systemadministratören har lagt in en API-nyckel (Brave kräver ett konto; den fria nivån
   kostar inget). Träffarnas korta texter blir underlag för AI-stödet.

Allabolag, hitta.se och liknande läses inte: deras villkor tillåter inte automatisk hämtning. Inget sparas här:
förslagen visas, och människan väljer vilka som fylls i (formuläret sparar sig självt).
"""
import ipaddress
import json
import re
import socket
import sys
from html.parser import HTMLParser
from urllib.parse import urlparse

SKOLVERKET = "https://api.skolverket.se/skolenhetsregistret/v1"
BRAVE = "https://api.search.brave.com/res/v1/web/search"
VANTA = 15  # sekunder per anrop
MAX_SIDA = 600_000  # byte


def orgnr_rensa(text):
    """Tio siffror (organisationsnummer) eller åtta (skolenhetskod). Bindestreck och mellanslag tas bort."""
    s = re.sub(r"[\s-]", "", str(text or ""))
    if re.fullmatch(r"(16)?\d{10}", s):
        return "orgnr", s[-10:]
    if re.fullmatch(r"\d{8}", s):
        return "skolenhet", s
    return None, None


async def _json(url, params=None, headers=None):
    import httpx
    async with httpx.AsyncClient(timeout=VANTA, follow_redirects=True) as c:
        r = await c.get(url, params=params, headers={"Accept": "application/json", **(headers or {})})
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def _publik(url):
    """Bara http(s) till en publik adress (inte localhost eller det interna nätet)."""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    try:
        for info in socket.getaddrinfo(u.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
    except (OSError, ValueError):
        return False
    return True


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.delar, self._hoppa = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self._hoppa += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self._hoppa:
            self._hoppa -= 1

    def handle_data(self, data):
        if not self._hoppa and data.strip():
            self.delar.append(" ".join(data.split()))


async def _sidtext(url):
    """Texten på en webbsida, högst 12 000 tecken. None om den inte gick att hämta."""
    import httpx
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    if not _publik(url):
        return None
    try:
        # Varje omdirigering prövas innan den följs: annars kunde webbplatsen skicka servern vidare till en adress i
        # det interna nätet (säkerhetsgranskningen pass 03).
        async with httpx.AsyncClient(timeout=VANTA, follow_redirects=False) as c:
            for _ in range(4):
                r = await c.get(url, headers={"User-Agent": "Autodiarium (skolans kontaktuppgifter)"})
                if not r.is_redirect:
                    break
                url = str(r.url.join(r.headers.get("location", "")))
                if not _publik(url):
                    return None
            else:
                return None
        if r.status_code != 200 or "html" not in r.headers.get("content-type", "") or len(r.content) > MAX_SIDA:
            return None
        p = _Text()
        p.feed(r.text)
        return " ".join(p.delar)[:12000]
    except Exception as e:  # noqa: BLE001 – en sida som inte svarar: inget förslag därifrån
        print(f"huvudman_hamta: {url}: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def _namn(text):
    """STOCKHOLMS KOMMUN -> Stockholms kommun (registret skriver med versaler)."""
    if not text or text != text.upper():
        return text or ""
    ord_ = text.lower().split()
    return " ".join([ord_[0].capitalize()] + [o.upper() if o in ("ab", "hb", "kb") else o for o in ord_[1:]])


def _telefon(t):
    t = str(t or "").strip()
    if t.startswith("+46"):
        t = "0" + t[3:]
    if t.isdigit() and t.startswith("08") and "-" not in t:
        t = "08-" + t[2:]  # Stockholm: riktnumret för sig, som skolorna skriver det
    return t


def _adress(a):
    if not a:
        return ""
    gata = a.get("Adress") or ""
    postnr = a.get("Postnr") or ""
    if len(postnr) == 5:
        postnr = postnr[:3] + " " + postnr[3:]
    ort = (a.get("Ort") or "").strip()
    return ", ".join(x for x in (gata, f"{postnr} {ort}".strip()) if x)


async def _llm_fragor(texter, namn, llm=None):
    """Låt AI-stödet hitta öppettider och telefontider i webbtexterna. {} om inget finns eller AI-stödet inte svarar."""
    import asyncio
    underlag = "\n\n".join(f"## {kalla}\n{t[:6000]}" for kalla, t in texter if t)
    if not underlag:
        return {}
    if llm is None:
        from .agent import ask_llm
        llm = lambda p, s, sc: ask_llm(p, s, sc, tank=False)  # noqa: E731
    prompt = (f"Här är text från webbsidor om {namn}. Hitta skolans eller förvaltningens öppettider eller telefontider "
              "(för expeditionen, registratorn eller kontaktcenter) och ett telefonnummer dit allmänheten kan ringa. "
              "Skriv bara det som står i texten. Står det inte, lämna fältet tomt.\n\n" + underlag)
    schema = {"type": "object", "properties": {"oppettider": {"type": "string", "maxLength": 120},
                                               "telefon": {"type": "string", "maxLength": 40},
                                               "kalla": {"type": "string", "maxLength": 200}},
              "required": ["oppettider", "telefon", "kalla"]}
    try:
        svar = await asyncio.wait_for(llm(prompt, "Du läser webbsidor och svarar bara med JSON enligt schemat.", schema), 90)
        if isinstance(svar, str):
            svar = json.loads(svar)
    except Exception as e:  # noqa: BLE001
        print(f"huvudman_hamta: AI-stödet: {type(e).__name__}: {e}", file=sys.stderr)
        return {}
    ut = {}
    for k in ("oppettider", "telefon"):
        v = " ".join(str((svar or {}).get(k) or "").split())
        # Bara det som faktiskt står i underlaget (siffrorna i svaret måste finnas där).
        siffror = re.findall(r"\d+", v)
        if v and all(s in underlag for s in siffror):
            ut[k] = v
    return ut


def brave_nyckel(conn):
    """Nyckeln till Brave Search: den som systemadministratören har sparat under Inställningar, annars miljövariabeln
    BRAVE_API_KEY. None: ingen webbsökning."""
    import os
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'brave_api_key'").fetchone()
    return (r[0] if r and r[0] else None) or os.environ.get("BRAVE_API_KEY") or None


async def prova_brave(nyckel):
    """Fungerar nyckeln? None när Brave svarar, annars en text om felet."""
    import httpx
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get(BRAVE, params={"q": "Skolverket", "count": 1},
                            headers={"Accept": "application/json", "X-Subscription-Token": nyckel})
    except httpx.HTTPError:
        return "Brave svarade inte. Nyckeln är sparad. Prova igen om en stund."
    if r.status_code in (401, 403, 422):
        return "Brave godtog inte nyckeln. Kontrollera att hela nyckeln är kopierad."
    if r.status_code == 429:
        return None  # för många sökningar just nu: nyckeln gäller ändå
    return None if r.status_code < 400 else f"Brave svarade med ett fel ({r.status_code}). Nyckeln är sparad."


async def _brave(nyckel, fraga):
    try:
        j = await _json(BRAVE, {"q": fraga, "count": 5, "country": "se", "search_lang": "sv"},
                        {"X-Subscription-Token": nyckel})
    except Exception as e:  # noqa: BLE001
        print(f"huvudman_hamta: Brave: {type(e).__name__}: {e}", file=sys.stderr)
        return ""
    rader = [f"{r.get('title', '')} ({r.get('url', '')}): {r.get('description', '')}"
             for r in ((j or {}).get("web") or {}).get("results", [])[:5]]
    return re.sub(r"<[^>]+>", "", "\n".join(rader))


async def hamta(text, skolenhet=None, brave_nyckel=None, llm=None, med_webb=True):
    """Förslag till huvudmannens uppgifter. Returnerar {"forslag": {nyckel: (värde, källa)}, "skolor": [(kod, namn)],
    "fel": text eller None, "namn": huvudmannens namn}."""
    slag, nr = orgnr_rensa(text)
    if not slag:
        return {"forslag": {}, "skolor": [], "fel": "Skriv organisationsnumret (tio siffror) eller skolenhetskoden (åtta siffror).", "namn": ""}
    enhet = None
    try:
        if slag == "skolenhet":
            skolenhet, enhet = nr, (await _json(f"{SKOLVERKET}/skolenhet/{nr}") or {}).get("SkolenhetInfo")
            if not enhet:
                return {"forslag": {}, "skolor": [], "fel": "Skolverket känner inte till skolenhetskoden.", "namn": ""}
            nr = (enhet.get("Huvudman") or {}).get("PeOrgNr") or ""
        hm = (await _json(f"{SKOLVERKET}/huvudman/{nr}") or {}).get("Huvudman") if nr else None
        if skolenhet and not enhet:
            enhet = (await _json(f"{SKOLVERKET}/skolenhet/{skolenhet}") or {}).get("SkolenhetInfo")
    except Exception as e:  # noqa: BLE001
        print(f"huvudman_hamta: Skolverket: {type(e).__name__}: {e}", file=sys.stderr)
        return {"forslag": {}, "skolor": [], "fel": "Skolverkets register svarade inte. Försök igen om en stund.", "namn": ""}
    if not hm:
        return {"forslag": {}, "skolor": [], "fel": "Skolverket har ingen skolhuvudman med det organisationsnumret.", "namn": ""}
    K = "Skolverkets register"
    f = {}
    namn = _namn(hm.get("Namn"))
    f["huvudman_namn"] = (namn, K)
    f["huvudman_orgnr"] = (f"{hm['PeOrgNr'][:6]}-{hm['PeOrgNr'][6:]}", K)
    if _adress(hm.get("Utdelningsadress")):
        f["huvudman_postadress"] = (_adress(hm["Utdelningsadress"]), K)
    if hm.get("Huvudman_Epost") or hm.get("Epost"):
        f["huvudman_epost"] = (hm.get("Huvudman_Epost") or hm.get("Epost"), K)
    if hm.get("Huvudman_Telefon") or hm.get("Telefon"):
        f["huvudman_telefon"] = (_telefon(hm.get("Huvudman_Telefon") or hm.get("Telefon")), K)
    if hm.get("Kommuner"):
        f["huvudman_kommuner"] = (", ".join(k["Namn"] for k in hm["Kommuner"]), K)
    skolor = sorted(((s["Skolenheter"][0]["Skolenhetskod"], s["SkolaNamn"]) for s in hm.get("Skolor") or []
                     if s.get("Skolenheter")), key=lambda x: x[1])
    webb = hm.get("Webbadress") or ""
    if enhet:
        K2 = f"Skolverkets register ({enhet.get('Namn')})"
        if _adress(enhet.get("Besoksadress")):
            f["huvudman_besoksadress"] = (_adress(enhet["Besoksadress"]), K2)
        if enhet.get("Telefon"):
            f["huvudman_telefon"] = (_telefon(enhet["Telefon"]), K2)
        if enhet.get("Epost"):
            f["huvudman_epost"] = (enhet["Epost"], K2)
        f["huvudman_enheter"] = (enhet.get("Namn") or "", K2)
        webb = enhet.get("Webbadress") or webb
    elif len(skolor) <= 15:
        f["huvudman_enheter"] = (", ".join(n for _, n in skolor), K)
    if med_webb:
        texter = []
        if webb:
            texter.append((webb, await _sidtext(webb)))
        if brave_nyckel:
            om = enhet.get("Namn") if enhet else namn
            texter.append(("Brave Search", await _brave(brave_nyckel, f"{om} öppettider telefontid expedition")))
        hittat = await _llm_fragor(texter, enhet.get("Namn") if enhet else namn, llm)
        kalla = "AI-stödet, från " + (urlparse(webb if webb.startswith("http") else "https://" + webb).hostname or webb
                                      if webb else "Brave Search")
        if hittat.get("oppettider"):
            f["huvudman_oppettider"] = (hittat["oppettider"], kalla)
        if hittat.get("telefon") and "huvudman_telefon" not in f:
            f["huvudman_telefon"] = (hittat["telefon"], kalla)
    return {"forslag": f, "skolor": skolor, "fel": None, "namn": namn, "skolenhet": skolenhet or ""}
