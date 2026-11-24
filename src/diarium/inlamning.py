"""Lämna in en handling (/lamna-in): personal utan konto lämnar in en fil till diariet (docs/plan/2026-11-19_lamna_in.md).

Flödet (L1–L11):
1. Personen fyller i /lamna-in: e-post, fil eller filer, vad det är och om den kom in utifrån. Det blir ett utkast
   (status UTKAST) och personen får ett mejl med en länk (L2). Utkastet gäller i 24 timmar.
2. Personen bekräftar från länken. Varje fil blir en rad som väntar på AI-stödet (VANTAR_AI).
3. AI-stödet bedömer om filen ska sparas i diariet (bedom, L4). SPARA: filen registreras som i Skapa → Filer och går in i
   det vanliga flödet (REGISTRERAD, L5). SPARA_INTE eller OSAKER: registratorn bestämmer (BEDOMD, L6). Kan filen gälla
   en elev (ai_elev, E4) registreras den aldrig av sig själv. OSAKER eller elev: assistenten frågar personen i ett
   samtal (samtal.py, E5); svaret följer med filen, som bedöms igen.
4. Registratorn diarieför ändå (diarifor) eller sparar inte (avvisa): då får personen ett mejl med skälet (L7).

Filen ligger i raden (kolumnen data) tills den är bedömd, inte i filförrådet: en fil som inte sparas ska inte ligga
kvar (L3). Loggraderna har inga namn och inga adresser.
"""
import asyncio
import hashlib
import json
import os
import secrets
from datetime import timedelta

from .db import logg

GILTIG_TIMMAR = 24
MAX_FILER = 50  # som Skapa → Filer (användaren 2026-11-19: många filer samtidigt)
MAX_TOTAL = 200_000_000  # byte för alla filer i en inlämning: allt läses in i minnet
MAX_TEXT = 1000
VANTA_PA_AI_MINUTER = 5  # sedan står filen hos registratorn också, och registratorn kan bestämma själv (L6)
SPARAS_DAGAR = 90  # raden utan fil och text, efter beslutet (L3)
FORSLAG = {"SPARA": "Ska sparas i diariet", "SPARA_INTE": "Behöver inte sparas i diariet",
           "OSAKER": "AI-stödet är osäkert"}
RIKTNINGAR = {"INKOMMEN": "Den kom till skolan utifrån, till exempel ett mejl eller brev",
              "UPPRATTAD": "Skolan har skrivit den"}
BEKRAFTA_AMNE = "Bekräfta att du lämnar in"
AVVISAD_AMNE = "Filen sparas inte i diariet"
LATHUND = "/lamna-in/lathund.pdf"
LATHUND_FIL = os.path.join(os.path.dirname(__file__), "content", "lathund_lamna_in.md")


def _nu():
    from .service import stockholm_now
    return stockholm_now()


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def pa(conn):
    """Är sidan påslagen (L11)? Från början: ja."""
    from .skolregister import installning
    return installning(conn, "lamna_in") != "av"


def las(form, filer, doman="", epost=None):
    """Pröva formuläret. Returnerar (v, fel, falt). filer: [(namn, data, mime)]. epost: adressen som porten har
    bekräftat (P5, docs/plan/2026-11-19_porten.md); den gäller, inte fältet i formuläret."""
    import re
    from .skapa import KANALER_IN
    v = {"epost": " ".join(str(epost or form.get("epost", "")).split()).lower(),
         "vad": str(form.get("vad", "")).strip()[:MAX_TEXT + 1],
         "riktning": str(form.get("riktning", "")).strip(),
         "kanal": str(form.get("kanal", "")).strip(), "datum": str(form.get("datum", "")).strip()[:20]}
    if str(form.get("webbplats", "")).strip():  # fältet som bara robotar fyller i
        return v, "Inlämningen gick inte att ta emot.", None
    if not filer:
        return v, "Välj en fil.", "filer"
    if len(filer) > MAX_FILER:
        return v, f"Högst {MAX_FILER} filer åt gången.", "filer"
    if sum(len(d) for _n, d, _m in filer) > MAX_TOTAL:
        return v, f"Filerna är för stora tillsammans. Lämna in högst {MAX_TOTAL // 1_000_000} MB åt gången.", "filer"
    for namn, data, _mime in filer:
        if not data:
            return v, f"Filen {namn} är tom.", "filer"
    if not v["vad"]:
        return v, "Skriv kort vad det är och var det kommer ifrån.", "vad"
    if len(v["vad"]) > MAX_TEXT:
        return v, f"Skriv högst {MAX_TEXT} tecken.", "vad"
    if v["riktning"] not in RIKTNINGAR:
        return v, "Välj om den kom till skolan utifrån eller om skolan har skrivit den.", "riktning"
    if v["riktning"] == "UPPRATTAD":
        v["kanal"] = ""
    elif v["kanal"] not in KANALER_IN:
        return v, "Välj hur de kom till skolan.", "kanal"
    if v["datum"]:
        from datetime import date
        try:
            d = date.fromisoformat(v["datum"])
        except ValueError:
            return v, "Skriv datumet som år-månad-dag, till exempel 2027-03-14.", "datum"
        if d > _nu().date():
            return v, "Datumet kan inte vara i framtiden.", "datum"
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", v["epost"]):
        return v, "Skriv din e-postadress på skolan.", "epost"
    if doman and not v["epost"].endswith("@" + doman):
        return v, f"Använd din e-postadress på skolan (@{doman}).", "epost"
    return v, None, None


def skapa_utkast(conn, v, filer, mejla=True):
    """Spara filerna som ett utkast och mejla länken (L2). Returnerar (felet från e-postservern eller None, länkens kod).
    mejla=False: bara i demon utan e-postserver, där sidan visar länken (S6)."""
    from .eht import _lank, _mejla, anmal_namn
    token = secrets.token_urlsafe(32)
    nu = _nu()
    namn = anmal_namn(conn, v["epost"])
    ids = []
    with conn:
        for fnamn, data, mime in filer:
            cur = conn.execute(
                "INSERT INTO inlamning (token_hash, status, epost, namn, vad, riktning, kanal, datum, filnamn, mime, storlek, "
                "sha256, data, skapad_at, giltig_till) VALUES (?, 'UTKAST', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (_hash(token), v["epost"], namn, v["vad"], v["riktning"], v.get("kanal") or None, v.get("datum") or None,
                 fnamn, mime or "application/octet-stream",
                 len(data), hashlib.sha256(data).hexdigest(), data, nu.isoformat(timespec="seconds"),
                 (nu + timedelta(hours=GILTIG_TIMMAR)).isoformat(timespec="seconds")))
            ids.append(cur.lastrowid)
            logg(conn, "SYSTEM", "CREATE", "inlamning", cur.lastrowid, kanal="WEBB")
    if not mejla:
        return None, token
    n = len(filer)
    fel = _mejla(v["epost"], BEKRAFTA_AMNE,
                 f"Hej!\n\nDu vill lämna in {'en fil' if n == 1 else f'{n} filer'} till skolans diarium. Öppna länken och "
                 f"klicka Lämna in, så att vi vet att e-postadressen är din:\n\n{_lank('/lamna-in/bekrafta/' + token)}\n\n"
                 f"Länken gäller i {GILTIG_TIMMAR} timmar. Klickar du inte sparas ingenting. Har du inte lämnat in något "
                 "kan du strunta i mejlet. Svara inte på det här mejlet.", "Personalingång")
    if fel:
        with conn:
            conn.execute(f"DELETE FROM inlamning WHERE id IN ({','.join('?' * len(ids))})", ids)
    return fel, token


def hitta(conn, token):
    """Utkastets filer för en giltig länk: [{id, filnamn, storlek, epost, vad, riktning}], annars []."""
    if not token or len(token) > 100:
        return []
    rader = conn.execute("SELECT id, filnamn, storlek, epost, namn, vad, riktning, kanal, datum, giltig_till FROM inlamning "
                         "WHERE token_hash = ? AND status = 'UTKAST' ORDER BY id", (_hash(token),)).fetchall()
    nu = _nu().isoformat(timespec="seconds")
    return [dict(r) for r in rader if r["giltig_till"] >= nu]


def bekrafta(conn, token):
    """Personen klickade Lämna in från länken: filerna väntar på AI-stödet. Returnerar raderna (id), eller [] när länken
    inte gäller. Bara en gång: två klick blir en inlämning."""
    rader = hitta(conn, token)
    if not rader:
        return []
    ids = [r["id"] for r in rader]
    with conn:
        n = conn.execute(f"UPDATE inlamning SET status = 'VANTAR_AI', token_hash = NULL, giltig_till = NULL, "
                         f"inlamnad_at = ? WHERE status = 'UTKAST' AND id IN ({','.join('?' * len(ids))})",
                         (_nu().isoformat(timespec="seconds"), *ids)).rowcount
        if n != len(ids):
            return []
        for i in ids:
            logg(conn, "SYSTEM", "UPDATE", "inlamning", i, efter=json.dumps({"status": "VANTAR_AI"}), kanal="WEBB",
                 orsak="Bekräftad från länken")
    return ids


def kasta(conn, token):
    """Personen klickade Avbryt före bekräftelse: utkastets rader och temporära fildata raderas direkt."""
    rader = hitta(conn, token)
    if not rader:
        return []
    ids = [r["id"] for r in rader]
    with conn:
        n = conn.execute(f"DELETE FROM inlamning WHERE status = 'UTKAST' AND id IN ({','.join('?' * len(ids))})", ids).rowcount
        if not n:
            return []
        for i in ids:
            logg(conn, "SYSTEM", "DELETE", "inlamning", i, kanal="WEBB", orsak="Inlämningen avbröts av användaren")
    return ids


def _filtext(rad):
    from .intake import filtext
    try:
        return (filtext(rad["data"], rad["mime"], rad["filnamn"]) or "").strip()
    except Exception:  # noqa: BLE001 – en fil som inte går att läsa bedöms på namnet och personens text
        return ""


def lathund_md():
    """Lathunden för lärare (L9): samma text på sidan, i PDF:en och i AI-stödets instruktion."""
    with open(LATHUND_FIL, encoding="utf-8") as fh:
        return fh.read()


_LJUS = {"Grönt": "GRON", "Gult": "GUL", "Rött": "ROD"}


def lathund_delar():
    """Lathunden delad vid ##-rubrikerna för sidan (LH1, docs/plan/2026-11-19_lathund.md). Ger inledningen och en del
    per rubrik: rubriken, trafikljuset (GRON, GUL, ROD eller None), ordet i brickan och resten av rubriken, texten
    (markdown) och om texten är numrerade steg. Huvudrubriken står i summary på sidan."""
    import re
    bitar = re.split(r"^## +(.+?) *$", re.sub(r"\A# .*\n+", "", lathund_md()), flags=re.M)
    delar = []
    for rubrik, text in zip(bitar[1::2], bitar[2::2]):
        ordet, _, resten = rubrik.partition(": ")
        ljus = _LJUS.get(ordet) if resten else None
        delar.append({"rubrik": rubrik, "ljus": ljus, "ord": ordet if ljus else "", "resten": resten if ljus else rubrik,
                      "text": text.strip(), "steg": bool(re.search(r"^1\. ", text, re.M))})
    return {"intro": bitar[0].strip(), "delar": delar}


def system_text():
    return ("Du hjälper skolans registrator. Personal har lämnat in en fil till skolans diarium. Bedöm om filen behöver "
            "sparas (diarieföras) i diariet. Skolan följer den här lathunden för personalen:\n\n" + lathund_md() +
            "\nSvara SPARA för rött, SPARA_INTE för grönt och OSAKER för gult eller när filen inte går att läsa. Skälet: en "
            "eller två korta meningar på svenska till den som lämnade in, sakligt och vänligt, som förklarar varför. Skriv "
            "inga namn, inga personnummer och inga uppgifter om hälsa ur filen i skälet. Sätt elev till true när filen "
            "gäller en viss elevs hälsa, en kränkning av en elev eller oro för en elev; annars false. Fraga: när du svarar "
            "OSAKER eller elev är true, en kort och vänlig fråga till den som lämnade in, om det du behöver veta. Annars "
            "tom. Inga namn i frågan.")


SCHEMA = {"type": "object", "properties": {
    "forslag": {"type": "string", "enum": list(FORSLAG)},
    "skal": {"type": "string", "maxLength": 400},
    # E4 och E5 (docs/plan/2026-11-19_en_sida_samtal_notiser.md): skyddsnätet och frågan i samtalet.
    "elev": {"type": "boolean"},
    "fraga": {"type": "string", "maxLength": 400}}, "required": ["forslag", "skal", "elev", "fraga"]}


async def bedom(conn, iid, llm=None):
    """AI-stödets bedömning av en fil (L4), och sedan nästa steg (L5, L6). Sant när filen är bedömd. Falskt när AI-stödet
    inte svarade: då görs det i agentens slinga (vantande)."""
    from . import agent
    rad = conn.execute("SELECT * FROM inlamning WHERE id = ? AND status = 'VANTAR_AI'", (iid,)).fetchone()
    if not rad:
        return False
    text = _filtext(rad)
    prompt = (f"Filens namn: {rad['filnamn']}\n"
              f"{'Den kom till skolan utifrån.' if rad['riktning'] == 'INKOMMEN' else 'Skolan har skrivit den.'}\n"
              f"Det här skrev personen som lämnade in den: {rad['vad']}\n\n"
              f"Filens text (början):\n{text[:6000] or '(ingen text att läsa: en bild eller en skannad fil)'}")
    try:
        if llm is None:
            svar = await asyncio.wait_for(agent.ask_llm(prompt, system_text(), SCHEMA, tank=False), timeout=45)
        else:
            svar = await llm(prompt, system_text(), SCHEMA)
    except Exception as e:  # noqa: BLE001 – AI-stödet svarade inte: agentens slinga försöker igen
        print(f"inlamning: ingen bedömning för {iid}: {type(e).__name__}: {e}")
        return False
    forslag = (svar or {}).get("forslag")
    if forslag not in FORSLAG:
        return False
    from .eht_komplettera import utan_namn
    skal = utan_namn(conn, " ".join(str(svar.get("skal") or "").split()))[:400]
    elev = svar.get("elev") is True
    with conn:
        # E4: en fil som kan gälla en elev är det också efter en ny bedömning (MAX).
        n = conn.execute("UPDATE inlamning SET status = 'BEDOMD', ai_forslag = ?, ai_skal = ?, ai_at = ?, "
                         "ai_elev = MAX(ai_elev, ?) WHERE id = ? AND status = 'VANTAR_AI'",
                         (forslag, skal, _nu().isoformat(timespec="seconds"), int(elev), iid)).rowcount
        if n:
            logg(conn, "AI", "UPDATE", "inlamning", iid, efter=json.dumps({"ai_forslag": forslag, "elev": elev}), orsak=skal,
                 kanal="inlamning", aktor_id="AI")
    if not n:
        return False
    elev = bool(conn.execute("SELECT ai_elev FROM inlamning WHERE id = ?", (iid,)).fetchone()[0])
    if forslag == "SPARA" and not elev:
        from .store import get_store
        diarifor(conn, get_store(), iid, ("AI", "AI"))
    elif (elev or forslag == "OSAKER") and not rad["samtal_id"]:
        # E5: assistenten frågar personen i ett samtal (ett mejl per inlämning). Registratorn kan bestämma ändå.
        from . import samtal
        samtal.fragor_om_fil(conn, iid, svar.get("fraga"), elev)
    return True


async def vantande(conn, llm=None, max_antal=5):
    """Filerna som väntar på AI-stödet (agentens slinga). Returnerar antalet som blev bedömda."""
    n = 0
    for (iid,) in conn.execute("SELECT id FROM inlamning WHERE status = 'VANTAR_AI' ORDER BY id LIMIT ?",
                               (max_antal,)).fetchall():
        n += bool(await bedom(conn, iid, llm))
    return n


def att_besluta(conn):
    """Det registratorn ska bestämma (L6): AI-stödet föreslår att filen inte sparas eller är osäkert, eller har inte
    svarat inom VANTA_PA_AI_MINUTER minuter."""
    grans = (_nu() - timedelta(minutes=VANTA_PA_AI_MINUTER)).isoformat(timespec="seconds")
    return [dict(r) for r in conn.execute(
        "SELECT id, status, epost, namn, vad, riktning, kanal, datum, filnamn, mime, storlek, inlamnad_at, ai_forslag, ai_skal, "
        "ai_elev, samtal_id FROM inlamning WHERE status = 'BEDOMD' OR (status = 'VANTAR_AI' AND inlamnad_at <= ?) ORDER BY inlamnad_at, id",
        (grans,))]


def vantar_pa_ai(conn):
    """Nyligen inkomna filer som fortfarande väntar på automatisk bedömning (visas direkt i översikten på /inlamningar)."""
    grans = (_nu() - timedelta(minutes=VANTA_PA_AI_MINUTER)).isoformat(timespec="seconds")
    return [dict(r) for r in conn.execute(
        "SELECT id, epost, namn, vad, riktning, kanal, datum, filnamn, storlek, inlamnad_at "
        "FROM inlamning WHERE status = 'VANTAR_AI' AND inlamnad_at > ? ORDER BY inlamnad_at DESC, id DESC",
        (grans,))]


def beslutade(conn, antal=20):
    """De senaste besluten, för registratorns sida."""
    return [dict(r) for r in conn.execute(
        "SELECT id, status, filnamn, namn, ai_forslag, beslut_skal, beslut_at, handling_id, mejl_fel FROM inlamning "
        "WHERE status IN ('REGISTRERAD', 'AVVISAD', 'FANNS') ORDER BY beslut_at DESC, id DESC LIMIT ?", (antal,))]


def text_for(conn, iid):
    """Början av filens text, för registratorns sida."""
    rad = conn.execute("SELECT data, mime, filnamn FROM inlamning WHERE id = ?", (iid,)).fetchone()
    return _filtext(rad)[:3000] if rad and rad["data"] is not None else ""


class Beslutad(Exception):
    """Inlämningen är redan beslutad (409)."""


def _oppen(conn, iid):
    rad = conn.execute("SELECT * FROM inlamning WHERE id = ?", (iid,)).fetchone()
    if not rad:
        raise LookupError("inlamning")
    if rad["status"] not in ("VANTAR_AI", "BEDOMD"):
        raise Beslutad("Inlämningen är redan beslutad. Ladda om sidan.")
    return rad


def diarifor(conn, store, iid, aktor):
    """Filen registreras som en ny handling, som Skapa → Filer (L5). aktor: ("AI", "AI") när AI-stödet sa SPARA,
    ("ANVANDARE", id) när registratorn bestämde. Returnerar (handlingens id, sant om filen redan fanns i diariet)."""
    from . import skapa
    rad = _oppen(conn, iid)
    hid, fanns = skapa.registrera_fil(conn, store, rad["data"], rad["filnamn"], rad["mime"], None, rad["riktning"],
                                      rad["datum"], rad["kanal"] or "INLAMNING", aktor=aktor, orsak="Inlämnad på Personalingång")
    status = "REGISTRERAD" if hid else "FANNS"
    with conn:
        if hid:
            # Det personen skrev är en ledtråd till AI-stödet när det föreslår uppgifterna, som inlämningsmappens
            # beskrivning (kolumnen handling.inlamning). Den visas inte i diariet.
            conn.execute("UPDATE handling SET inlamning = ? WHERE id = ?",
                         (f"Personalen lämnade in filen på Personalingång och skrev: {rad['vad']}"[:1200], hid))
        n = conn.execute("UPDATE inlamning SET status = ?, handling_id = ?, data = NULL, beslut_av = ?, beslut_at = ? "
                         "WHERE id = ? AND status IN ('VANTAR_AI', 'BEDOMD')",
                         (status, hid or fanns, aktor[1], _nu().isoformat(timespec="seconds"), iid)).rowcount
        if not n:
            raise Beslutad("Inlämningen är redan beslutad. Ladda om sidan.")
        logg(conn, aktor[0], "UPDATE", "inlamning", iid, efter=json.dumps({"status": status, "handling_id": hid or fanns}),
             orsak="Diarieförd" if hid else "Filen fanns redan i diariet", kanal="inlamning", aktor_id=aktor[1])
    return hid or fanns, not hid


KVITTO_AMNE = "Kvitto: det du lämnade in har kommit"


def kvitto(conn, ids):
    """E9 (docs/plan/2026-11-19_en_sida_samtal_notiser.md): ett fast kvitto när filerna har kommit in. Ingen AI, inga
    filer i mejlet. Returnerar felet från e-postservern eller None."""
    from .eht import _mejla
    rader = conn.execute(f"SELECT epost, filnamn, inlamnad_at FROM inlamning WHERE id IN ({','.join('?' * len(ids))}) "
                         "ORDER BY id", ids).fetchall()
    if not rader:
        return "inget"
    namn = "\n".join(f"- {r['filnamn']}" for r in rader)
    tid = str(rader[0]["inlamnad_at"] or "")[:16].replace("T", " kl. ")
    text = (f"Hej!\n\nSkolan har tagit emot {'filen' if len(rader) == 1 else f'{len(rader)} filer'} som du lämnade in "
            f"{tid}:\n\n{namn}\n\nRegistratorn ser till att det som ska sparas kommer in i diariet. Behöver skolan veta "
            "mer får du ett mejl med en länk. Sparas en fil inte får du ett mejl med skälet.\n\nSvara inte på det här mejlet.")
    return _mejla(rader[0]["epost"], KVITTO_AMNE, text, "Personalingång")


def avvisa(conn, iid, skal, user):
    """Filen sparas inte i diariet (L7): personen får ett mejl med skälet, filen och texten tas bort. Returnerar
    (felet från e-postservern eller None, mejlets text)."""
    from .eht import _lank, _mejla
    skal = " ".join(str(skal or "").split())
    if not skal:
        raise ValueError("Skriv skälet. Det mejlas till den som lämnade in filen.")
    if len(skal) > 1000:
        raise ValueError("Skriv högst 1000 tecken.")
    rad = _oppen(conn, iid)
    dag = str(rad["inlamnad_at"] or rad["skapad_at"])[:10]
    text = (f"Hej!\n\nDu lämnade in filen \"{rad['filnamn']}\" till skolans diarium {dag}. Den sparas inte i diariet.\n\n"
            f"Skäl: {skal}\n\nKopian som du lämnade in är borttagen. Vad som ska lämnas in står i lathunden för lärare: "
            f"{_lank('/lamna-in?lathund=1#lathund')}\n\nSvara inte på det här mejlet. Har du frågor, prata med registratorn.")
    fel = _mejla(rad["epost"], AVVISAD_AMNE, text, "Personalingång")
    with conn:
        conn.execute("UPDATE inlamning SET status = 'AVVISAD', data = NULL, vad = NULL, beslut_skal = ?, beslut_av = ?, "
                     "beslut_at = ?, mejl_fel = ? WHERE id = ?",
                     (skal, str(user["id"]), _nu().isoformat(timespec="seconds"), fel, iid))
        logg(conn, "ANVANDARE", "UPDATE", "inlamning", iid, efter=json.dumps({"status": "AVVISAD", "mejlat": not fel}),
             orsak="Sparas inte i diariet", kanal="inlamning", aktor_id=str(user["id"]))
    return fel, text


def fil(conn, iid):
    """(data, filnamn, mime) för en fil som väntar på beslut, annars None."""
    rad = conn.execute("SELECT data, filnamn, mime FROM inlamning WHERE id = ? AND data IS NOT NULL", (iid,)).fetchone()
    return (rad["data"], rad["filnamn"], rad["mime"]) if rad else None


def for_handling(conn, hid):
    """Vem som lämnade in handlingen och vad hen skrev, för handlingens sida (registratorn), eller None."""
    r = conn.execute("SELECT namn, epost, vad, inlamnad_at, ai_forslag, ai_skal, beslut_av FROM inlamning "
                     "WHERE handling_id = ? AND status = 'REGISTRERAD' ORDER BY id LIMIT 1", (hid,)).fetchone()
    return dict(r) if r else None


def rensa(conn):
    """Utkast som har gått ut, och beslutade rader äldre än 90 dagar (L3). Returnerar antalet."""
    nu = _nu()
    with conn:
        n = conn.execute("DELETE FROM inlamning WHERE status = 'UTKAST' AND giltig_till < ?",
                         (nu.isoformat(timespec="seconds"),)).rowcount
        n += conn.execute("DELETE FROM inlamning WHERE status IN ('REGISTRERAD', 'AVVISAD', 'FANNS') AND beslut_at < ?",
                          ((nu - timedelta(days=SPARAS_DAGAR)).isoformat(timespec="seconds"),)).rowcount
    from . import porten, samtal
    samtal.rensa(conn, SPARAS_DAGAR)
    from . import tjanst
    tjanst.rensa(conn)  # tjänstebegäranden ett år efter beslutet (TJ3)
    porten.rensa(conn)  # länkar och sessioner till porten som har gått ut, med hjälpens meddelanden (P4, P7)
    return n
