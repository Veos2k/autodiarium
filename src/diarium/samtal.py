"""Samtal med AI-assistenten i stället för frågeformulär (E5, docs/plan/2026-11-19_en_sida_samtal_notiser.md).

Användaren 2026-11-19: "all communication with the AI goes through the chat, so only one e-mail is needed". När
assistenten behöver veta mer får personen ett mejl med en länk. Resten sker på sidan, som ett samtal: personen svarar,
frågar och får hjälp. Två sorter:

- ANMALAN: en fråga om en anmälan (eht_komplettera, sort KOMPLETTERING). Länken är frågans (/komplettera/{kod}), så
  att länkar i mejl som redan är skickade fungerar. När samtalet är klart sparas det som kompletteringen i ärendet.
- FIL: frågor om filer som personalen lämnade in (inlamning). Länken är /samtal/{kod}. En inlämning får högst ett
  samtal och ett mejl, också när flera filer behöver frågor. När samtalet är klart följer det personen skrev med filen,
  och filen bedöms igen.

Säkert så här: diariet sparar bara kodens SHA-256. Länken gäller i GILTIG_DAGAR och tills samtalet är klart. Namn ur
skolans register visas som [namn] på sidan, eftersom den visas utan inloggning och mejl kan vidarebefordras. Högst
PER_TIMME meddelanden per timme och dator, och högst MAX_SVAR från personen per samtal. Assistenten vet bara frågorna
(och för en fil: filens namn, det personen skrev och lathunden), aldrig anmälan eller ärendet. Loggraderna har ingen
text, inga namn och inga adresser. Assistentens meddelanden är märkta med "(AI)" (E3, E6).
"""
import asyncio
import hashlib
import json
import secrets
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .db import logg

GILTIG_DAGAR = 14
MAX_SVAR = 12
PER_TIMME = 20
MAX_TEXT = 2000
FIL_AMNE = "En fråga om det du lämnade in"
_SENASTE = {}  # dator (ip) -> tidpunkter, i minnet
_SENASTE_LAS = threading.Lock()

SCHEMA = {"type": "object", "properties": {
    "svar": {"type": "string", "maxLength": 1200},
    "klar": {"type": "boolean"}}, "required": ["svar", "klar"]}


def _nu():
    return datetime.now(ZoneInfo("Europe/Stockholm"))


def _hash(kod):
    return hashlib.sha256((kod or "").encode("utf-8")).hexdigest()


def _tid():
    return _nu().isoformat(timespec="seconds")


def for_manga(ip):
    """Sant när datorn har skickat PER_TIMME meddelanden den senaste timmen. Annars räknas det här."""
    t = time.time()
    with _SENASTE_LAS:
        for k in [k for k, v_ in _SENASTE.items() if not v_ or t - v_[-1] >= 3600]:
            _SENASTE.pop(k, None)
        senaste = [x for x in _SENASTE.get(ip, []) if t - x < 3600]
        if len(senaste) >= PER_TIMME:
            _SENASTE[ip] = senaste
            return True
        _SENASTE[ip] = senaste + [t]
        return False


def rader(conn, sid):
    return [dict(r) for r in conn.execute("SELECT fran, text, skapad_at FROM samtal_rad WHERE samtal_id = ? ORDER BY id",
                                          (sid,))]


def _lagg_till(conn, sid, fran, text):
    with conn:
        cur = conn.execute("INSERT INTO samtal_rad (samtal_id, fran, text, skapad_at) VALUES (?, ?, ?, ?)",
                           (sid, fran, text, _tid()))
        if fran == "PERSON":
            conn.execute("UPDATE samtal SET svar = svar + 1 WHERE id = ?", (sid,))
        logg(conn, "AI" if fran == "AI" else "SYSTEM", "CREATE", "samtal_rad", cur.lastrowid,
             efter=json.dumps({"samtal_id": sid, "fran": fran}), kanal="samtal", aktor_id="AI" if fran == "AI" else None)


def _skapa(conn, sort, forsta, fran="AI", **kol):
    with conn:
        cur = conn.execute(
            "INSERT INTO samtal (sort, komplettering_id, token_hash, epost, status, skapad_at, giltig_till) "
            "VALUES (?, ?, ?, ?, 'OPPET', ?, ?)",
            (sort, kol.get("komplettering_id"), kol.get("token_hash"), kol.get("epost"), _tid(),
             kol.get("giltig_till") or (_nu() + timedelta(days=GILTIG_DAGAR)).isoformat(timespec="seconds")))
        logg(conn, "AI", "CREATE", "samtal", cur.lastrowid, efter=json.dumps({"sort": sort}), kanal="samtal", aktor_id="AI")
    _lagg_till(conn, cur.lastrowid, fran, forsta)
    return cur.lastrowid


def _rad(conn, sid):
    r = conn.execute("SELECT * FROM samtal WHERE id = ?", (sid,)).fetchone()
    return dict(r) if r else None


# ---- ANMALAN -------------------------------------------------------------------------------------------------------

def for_anmalan(conn, k):
    """Samtalet för en fråga om en anmälan (k från eht_komplettera.hitta, sort KOMPLETTERING). Skapas första gången
    länken öppnas, med frågorna som första meddelande: från assistenten, eller från elevhälsan när en människa frågade."""
    r = conn.execute("SELECT id FROM samtal WHERE komplettering_id = ?", (k["id"],)).fetchone()
    if r:
        return _rad(conn, r[0])
    ai = k.get("skapad_av") == "AI"
    inled = ("Hej! Jag har läst anmälan som du skickade" if ai else "Hej! Elevhälsan har läst anmälan som du skickade")
    inled += f" {k['anmald']}" if k.get("anmald") else ""
    inled += " och behöver veta lite mer:" if ai else " och vill veta lite mer:"
    text = (inled + "\n\n" + "\n".join(f"- {f}" for f in k["fragor_"]) +
            "\n\nSkriv här med egna ord. Vet du inte, skriv det. Klicka Jag är klar när du är färdig.")
    return _rad(conn, _skapa(conn, "ANMALAN", text, fran="AI" if ai else "SKOLAN", komplettering_id=k["id"],
                              giltig_till=k.get("giltig_till")))


# ---- FIL -----------------------------------------------------------------------------------------------------------

def _fil_giltigt(conn, r):
    from .service import utgangen
    if not r or r["status"] != "OPPET" or utgangen(r["giltig_till"]):
        return None
    # Har registratorn redan bestämt om alla filerna behövs inget samtal.
    if not conn.execute("SELECT 1 FROM inlamning WHERE samtal_id = ? AND status IN ('BEDOMD', 'VANTAR_AI')", (r["id"],)).fetchone():
        stang(conn, dict(r))
        return None
    return dict(r)


def hitta(conn, kod):
    """Ett öppet samtal om filer för en giltig länk, annars None."""
    if not kod or len(kod) > 100:
        return None
    r = conn.execute("SELECT * FROM samtal WHERE token_hash = ? AND sort = 'FIL'", (_hash(kod),)).fetchone()
    return _fil_giltigt(conn, r)


def hitta_for_epost(conn, sid, epost):
    """Ett öppet samtal om filer för den verifierade porten-adressen (P1-EXT-02), annars None."""
    if not epost:
        return None
    r = conn.execute("SELECT * FROM samtal WHERE id = ? AND sort = 'FIL' AND lower(epost) = ?",
                     (sid, epost.strip().lower())).fetchone()
    return _fil_giltigt(conn, r)


def oppna_fil_for_epost(conn, epost):
    """Öppna filsamtal för en verifierad e-postadress på /lamna-in/mina (P1-EXT-02)."""
    if not epost:
        return []
    rader_ = conn.execute(
        "SELECT id, skapad_at, giltig_till FROM samtal "
        "WHERE sort = 'FIL' AND lower(epost) = ? AND status = 'OPPET' AND julianday(giltig_till) >= julianday(?) ORDER BY id DESC",
        (epost.strip().lower(), _tid()),
    ).fetchall()
    ut = []
    for r in rader_:
        filer = [f["filnamn"] for f in conn.execute(
            "SELECT filnamn FROM inlamning WHERE samtal_id = ? AND status IN ('BEDOMD', 'VANTAR_AI') ORDER BY id",
            (r["id"],)).fetchall()]
        if not filer:
            continue
        ut.append(dict(r) | {"filer": filer})
    return ut


def fragor_om_fil(conn, iid, fraga, elev):
    """Assistenten behöver veta mer om en inlämnad fil (E4, E5). Finns redan ett öppet samtal om samma inlämning läggs
    frågan till där, utan ett nytt mejl. Annars ett nytt samtal och ett mejl med länken. Returnerar felet från
    e-postservern eller None."""
    from . import assistent
    from .eht import _lank, _mejla
    from .eht_komplettera import utan_namn
    rad = conn.execute("SELECT id, epost, filnamn, inlamnad_at, samtal_id FROM inlamning WHERE id = ?", (iid,)).fetchone()
    if not rad or rad["samtal_id"]:
        return None
    fraga = utan_namn(conn, " ".join(str(fraga or "").split()))[:600]
    if not fraga and not elev:
        fraga = "Kan du berätta lite mer om vad filen är, och varför den ska sparas?"
    text = f"Om filen \"{rad['filnamn']}\":" + (f" {fraga}" if fraga else "")
    if elev:
        text += (" Gäller det något som har hänt ett barn eller en elev, till exempel en kränkning eller oro? Då är det "
                 "bättre att anmäla det: välj Kränkning eller Oro för barn eller elev på Personalingång. Elevhälsan och rektorn får då veta.")
    oppet = conn.execute("SELECT s.id FROM samtal s JOIN inlamning i ON i.samtal_id = s.id WHERE s.status = 'OPPET' "
                         "AND s.sort = 'FIL' AND i.epost = ? AND i.inlamnad_at IS ? LIMIT 1",
                         (rad["epost"], rad["inlamnad_at"])).fetchone()
    if oppet:
        _lagg_till(conn, oppet[0], "AI", text)
        with conn:
            conn.execute("UPDATE inlamning SET samtal_id = ? WHERE id = ?", (oppet[0], iid))
        return None
    kod = secrets.token_urlsafe(32)
    sid = _skapa(conn, "FIL", "Hej! Tack för det du lämnade in. Jag behöver veta lite mer för att det ska hamna rätt.\n\n"
                 + text + "\n\nSkriv här med egna ord. Klicka Jag är klar när du är färdig.",
                 token_hash=_hash(kod), epost=rad["epost"])
    with conn:
        conn.execute("UPDATE inlamning SET samtal_id = ? WHERE id = ?", (sid, iid))
    fel = _mejla(rad["epost"], FIL_AMNE, assistent.signera(
        f"Hej!\n\nTack för det du lämnade in till skolans diarium. Jag behöver veta lite mer. Svara i samtalet här:\n\n"
        f"{_lank('/samtal/' + kod)}\n\nLänken gäller i {GILTIG_DAGAR} dagar. Svara inte på det här mejlet.", conn),
        assistent.avsandare(conn))
    return fel


# ---- Samtalet ------------------------------------------------------------------------------------------------------

def _system(conn, s):
    from . import assistent
    namn = assistent.visning(conn)
    grund = (f"Du är {namn}, AI-assistenten i skolans diarium. Du pratar med en anställd på skolan i ett samtal på en "
             "webbsida. Var vänlig, varm och personlig, och skriv kort på enkel svenska: högst tre meningar. Fråga en sak "
             "i taget. Skriv inga namn på elever eller andra personer: skriv eleven, läraren, föräldern. Lova ingenting "
             "och fatta inga beslut: en person på skolan bestämmer. Säg inte att du är en människa. ")
    if s["sort"] == "ANMALAN":
        fragor = conn.execute("SELECT fragor FROM anmal_komplettering WHERE id = ?", (s["komplettering_id"],)).fetchone()
        fr = "\n".join(f"- {f}" for f in json.loads(fragor[0] if fragor else "[]"))
        return (grund + "Personen har anmält något som har hänt en elev. Skolan behöver svar på de här frågorna:\n" + fr +
                "\nDu vet ingenting om anmälan utöver frågorna; påstå inget om den. Hjälp personen att svara. Svara på "
                "personens frågor om hur det går till: elevhälsan och rektorn läser svaret, och en person beslutar. Sätt "
                "klar till true när frågorna är besvarade, eller när personen säger att hen inte vet mer; tacka då och säg "
                "att svaret sparas i anmälan.")
    from .inlamning import lathund_md
    filer = conn.execute("SELECT filnamn, vad, ai_skal, ai_elev FROM inlamning WHERE samtal_id = ? ORDER BY id",
                         (s["id"],)).fetchall()
    # Din bedömning (ai_skal har inga namn, se inlamning.system_text), men aldrig filens text: sidan visas utan inloggning.
    fl = "\n".join(f"- {f['filnamn']}: personen skrev \"{(f['vad'] or '')[:300]}\". Din bedömning: {f['ai_skal'] or 'osäker'}"
                   + (" Du bedömde att filen kan gälla något som har hänt en elev; då ska personen anmäla det."
                      if f["ai_elev"] else "") for f in filer)
    return (grund + "Personen har lämnat in filer till skolans diarium, och du behöver veta mer om dem för att de ska "
            "hamna rätt. Filerna:\n" + fl + "\nSkolan följer den här lathunden för vad som ska sparas:\n\n" + lathund_md() +
            "\nHjälp personen och svara på frågor om lathunden. Gäller en fil något som har hänt ett barn eller en elev (en kränkning, "
            "oro för barn eller elev, en elevs hälsa) ska personen anmäla det på Personalingång under Kränkning eller Oro för barn eller elev; "
            "säg det vänligt. Registratorn bestämmer om filen sparas. Sätt klar till true när du vet det du behöver, "
            "eller när personen inte vet mer; tacka då.")


async def svara(conn, s, text, llm=None):
    """Personens meddelande och assistentens svar. Returnerar sant när samtalet är klart (assistenten vet det den
    behöver, eller personen har skrivit MAX_SVAR meddelanden)."""
    from . import agent
    from .eht_komplettera import utan_namn
    _lagg_till(conn, s["id"], "PERSON", text)
    historik = "\n".join(f"{'Personen' if r['fran'] == 'PERSON' else 'Du' if r['fran'] == 'AI' else 'Elevhälsan'}: {r['text']}"
                          for r in rader(conn, s["id"]))
    try:
        if llm is None:
            ut = await asyncio.wait_for(
                agent.ask_llm("Samtalet hittills:\n" + historik + "\n\nSkriv ditt nästa meddelande.",
                              _system(conn, s), SCHEMA, tank=False),
                timeout=25,
            )
        else:
            ut = await llm("Samtalet hittills:\n" + historik + "\n\nSkriv ditt nästa meddelande.",
                           _system(conn, s), SCHEMA)
    except Exception as e:  # noqa: BLE001 – utan assistentens svar sparas personens text ändå
        print(f"samtal {s['id']}: inget svar: {type(e).__name__}: {e}")
        ut = {}
    svar = utan_namn(conn, " ".join(str((ut or {}).get("svar") or "").split()))[:1200]
    klar = bool((ut or {}).get("klar"))
    n = conn.execute("SELECT svar FROM samtal WHERE id = ?", (s["id"],)).fetchone()[0]
    if not svar:
        svar = "Tack, jag har sparat det du skrev. Vill du lägga till något, skriv det. Annars klicka Jag är klar."
    if n >= MAX_SVAR and not klar:
        svar, klar = "Tack för alla svar. Nu sparar jag samtalet.", True
    _lagg_till(conn, s["id"], "AI", svar)
    return klar


def stang(conn, s):
    """Samtalet är klart: länken slutar gälla. Sant om det var just det här anropet som stängde det."""
    with conn:
        n = conn.execute("UPDATE samtal SET status = 'KLART', klart_at = ?, token_hash = NULL WHERE id = ? AND status = 'OPPET'",
                         (_tid(), s["id"])).rowcount
        if n:
            logg(conn, "SYSTEM", "UPDATE", "samtal", s["id"], efter=json.dumps({"status": "KLART"}), kanal="samtal")
    return bool(n)


def personens_text(conn, sid):
    return "\n\n".join(r["text"] for r in rader(conn, sid) if r["fran"] == "PERSON")


def klart_fil(conn, s):
    """Samtalet om filer är klart: det personen skrev följer med filerna som inte är beslutade, och de bedöms igen.
    Returnerar filernas id."""
    from .inlamning import MAX_TEXT
    if not stang(conn, s):
        return []
    text = personens_text(conn, s["id"])
    ids = []
    with conn:
        for r in conn.execute("SELECT id, vad FROM inlamning WHERE samtal_id = ? AND status = 'BEDOMD'", (s["id"],)).fetchall():
            vad = (r["vad"] or "") + (f"\n\nSvar i samtalet: {text}" if text else "")
            conn.execute("UPDATE inlamning SET vad = ?, status = 'VANTAR_AI', ai_forslag = NULL, ai_skal = NULL, ai_at = NULL "
                         "WHERE id = ?", (vad[:MAX_TEXT * 5], r["id"]))
            logg(conn, "SYSTEM", "UPDATE", "inlamning", r["id"], efter=json.dumps({"status": "VANTAR_AI"}), kanal="samtal",
                 orsak="Svar i samtalet")
            ids.append(r["id"])
    return ids


def klart_anmalan(conn, store, s, k):
    """Samtalet om en anmälan är klart: det sparas som kompletteringen (eht_komplettera.svara), och meddelandena tas
    bort här (de står i handlingen). Returnerar (ärendenas id, nej): nej när personen inte skrev något."""
    from . import eht_komplettera
    alla = rader(conn, s["id"])
    nej = not any(r["fran"] == "PERSON" for r in alla)
    if not stang(conn, s):
        return [], nej
    ids = eht_komplettera.svara(conn, store, k, [], "", nej, samtal=alla)
    with conn:
        conn.execute("DELETE FROM samtal_rad WHERE samtal_id = ?", (s["id"],))
    return ids, nej


def rensa(conn, dagar=90):
    """Klara samtal om filer: meddelandena tas bort efter dagar (som inlämningens rad, inlamning.SPARAS_DAGAR), och
    gamla öppna samtal stängs."""
    grans = (_nu() - timedelta(days=dagar)).isoformat(timespec="seconds")
    with conn:
        conn.execute("UPDATE samtal SET status = 'KLART', token_hash = NULL WHERE status = 'OPPET' AND giltig_till < ?", (_tid(),))
        conn.execute("DELETE FROM samtal_rad WHERE samtal_id IN (SELECT id FROM samtal WHERE status = 'KLART' AND "
                     "COALESCE(klart_at, giltig_till) < ?)", (grans,))


def sidans_ctx(conn, s, action, fel=None):
    """Det som sidan samtal.html behöver. Namn ur skolans register visas som [namn], också i personens egna
    meddelanden: sidan visas utan inloggning (det sparade är som personen skrev det)."""
    from .eht_komplettera import utan_namn
    elev = s["sort"] == "FIL" and bool(conn.execute(
        "SELECT 1 FROM inlamning WHERE samtal_id = ? AND ai_elev = 1", (s["id"],)).fetchone())
    return {"samtal": s, "action": action, "fel": fel, "elev": elev, "max_text": MAX_TEXT,
            "kvar": max(0, MAX_SVAR - s["svar"]), "giltig": str(s["giltig_till"] or "")[:10],
            "meddelanden": [{"fran": r["fran"], "vem": vem(conn, r["fran"]), "text": utan_namn(conn, r["text"])}
                            for r in rader(conn, s["id"])]}


def vem(conn, fran):
    from . import assistent
    return {"AI": assistent.visning(conn), "PERSON": "Du", "SKOLAN": "Elevhälsan"}.get(fran, fran)
