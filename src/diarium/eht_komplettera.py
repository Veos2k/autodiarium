"""Komplettering av en anmälan från personal, med en säker länk (användaren 2026-10-26: "Skulle man kunna göra så att
AI, om den tycker det saknas information, skickar en länk till lärarens e-post så att läraren kan gå till systemet för
att komplettera eller avslå begäran, men på ett säkert sätt?").

Personalen har inget eget konto. När AI-stödet sorterar en anmälan från personal (eht_ai.sortera_anmalan) och något
viktigt saknas, får anmälaren ett mejl med en länk. Elevhälsan kan också be om det själv, i ärendet. Säkert så här:

- Länken bär en slumpad kod (32 byte). Diariet sparar bara kodens SHA-256, så den som läser databasen kan inte bygga
  länken. Den gäller i 14 dagar, kan bara användas en gång och slutar gälla när ärendet avslutas.
- Sidan bakom länken visar bara frågorna, datumet och ärendets nummer, aldrig anmälan eller ärendet. Namn ur skolans
  register i frågorna byts mot [namn], eftersom sidan visas utan inloggning och mejl kan vidarebefordras.
- Mejlet innehåller bara länken (som alla mejl från elevhälsan).
- Svaret blir en inkommen handling i ärendet (och i händelsens andra ärenden), som anmälan. Nekar anmälaren sparas
  bara det. Elevhälsan får en notis, och AI-stödet fyller i formulären igen med det nya underlaget.
"""
import hashlib
import json
import re
import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

GILTIG_DAGAR = 14
FRAGOR_MAX = 4
LAGE = {"VANTAR": "väntar på svar", "BESVARAD": "svarade", "AVBOJD": "hade inget mer att lägga till",
        "STANGD": "länken stängdes"}


def _nu():
    return datetime.now(ZoneInfo("Europe/Stockholm"))


def _hash(token):
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def _handelse(conn, aid):
    from .service import handelse_arenden
    return [a["id"] for a in handelse_arenden(conn, aid)] or [aid]


def utan_namn(conn, text):
    """Namn ur skolans register byts mot [namn] (längst först)."""
    namn = set()
    for p in conn.execute("SELECT namn, fornamn, efternamn FROM person"):
        for x in [p["namn"], p["fornamn"], p["efternamn"]] + (p["namn"] or "").split():
            if x and len(x) >= 2 and x[:1].isupper():
                namn.add(x.strip())
    for x in sorted(namn, key=len, reverse=True):
        text = re.sub(rf"(?<![\wåäöÅÄÖ]){re.escape(x)}(?![\wåäöÅÄÖ])", "[namn]", text)
    return text


def lista(conn, aid):
    """Begäranden om komplettering i händelsen, nyast först."""
    ids = _handelse(conn, aid)
    return [dict(r) | {"fragor_": json.loads(r["fragor"]), "lage": LAGE.get(r["status"], r["status"])} for r in conn.execute(
        f"SELECT * FROM anmal_komplettering WHERE arende_id IN ({','.join('?' * len(ids))}) ORDER BY id DESC", ids)]


def kan_fraga(conn, aid):
    """(epost, hinder): anmälarens e-post om elevhälsan kan be om en komplettering, annars varför inte."""
    a = conn.execute("SELECT status, anmalan_data FROM arende WHERE id = ?", (aid,)).fetchone()
    anm = json.loads(a["anmalan_data"] or "{}") if a else {}
    if not anm.get("original"):
        return None, "Ärendet kom inte in som en anmälan på webben."
    if not anm.get("epost"):
        return None, "Anmälaren skrev ingen e-postadress, eller är inte personal."
    if a["status"] != "OPPEN":
        return None, "Ärendet är avslutat."
    if any(k["status"] == "VANTAR" for k in lista(conn, aid)):
        return None, "Anmälaren har redan fått en fråga som väntar på svar."
    return anm["epost"], None


def skapa(conn, aid, fragor, av="AI", aktor_id=None):
    """Skicka anmälaren en länk med frågorna. Returnerar (token, hinder). av: AI eller ANVANDARE."""
    from .db import logg
    from .eht import _lank, _mejla
    epost, hinder = kan_fraga(conn, aid)
    if hinder:
        return None, hinder
    fragor = [utan_namn(conn, " ".join(str(f).split()))[:300] for f in fragor if str(f or "").strip()][:FRAGOR_MAX]
    if not fragor:
        return None, "Skriv minst en fråga."
    token = secrets.token_urlsafe(32)
    nu = _nu()
    with conn:
        cur = conn.execute(
            "INSERT INTO anmal_komplettering (arende_id, token_hash, fragor, skapad_at, skapad_av, giltig_till, status) "
            "VALUES (?, ?, ?, ?, ?, ?, 'VANTAR')",
            (aid, _hash(token), json.dumps(fragor, ensure_ascii=False), nu.isoformat(timespec="seconds"),
             "AI" if av == "AI" else str(aktor_id), (nu + timedelta(days=GILTIG_DAGAR)).isoformat(timespec="seconds")))
        logg(conn, av, "CREATE", "anmal_komplettering", cur.lastrowid, efter=json.dumps({"fragor": len(fragor)}),
             kanal="komplettering", aktor_id="AI" if av == "AI" else str(aktor_id))
    a = conn.execute("SELECT arende_nr, anmalan_data FROM arende WHERE id = ?", (aid,)).fetchone()
    datum = str(json.loads(a["anmalan_data"] or "{}").get("at") or "")[:10]
    fel = _mejla(epost, f"Elevhälsan undrar om din anmälan ({a['arende_nr']})",
                 f"Hej!\n\nElevhälsan har läst anmälan du skickade {datum} och vill veta lite mer. Svara på det du vet, "
                 f"eller säg att du inte har mer att lägga till:\n\n{_lank('/komplettera/' + token)}\n\n"
                 f"Länken gäller i {GILTIG_DAGAR} dagar och går bara att använda en gång. Svara inte på det här mejlet.")
    if fel:
        with conn:
            conn.execute("UPDATE anmal_komplettering SET status = 'STANGD' WHERE id = ?", (cur.lastrowid,))
        return None, f"Mejlet kunde inte skickas: {fel}"
    return token, None


def hitta(conn, token):
    """Raden för en giltig länk (väntar på svar, inte för gammal, ärendet öppet), annars None."""
    if not token or len(token) > 100:
        return None
    r = conn.execute("SELECT k.*, a.arende_nr, a.status AS arende_status, a.anmalan_data FROM anmal_komplettering k "
                     "JOIN arende a ON a.id = k.arende_id WHERE k.token_hash = ?", (_hash(token),)).fetchone()
    if not r or r["status"] != "VANTAR" or r["arende_status"] != "OPPEN" or r["giltig_till"] < _nu().isoformat(timespec="seconds"):
        return None
    return dict(r) | {"fragor_": json.loads(r["fragor"]),
                      "anmald": str(json.loads(r["anmalan_data"] or "{}").get("at") or "")[:10]}


def _meddela(conn, aid, skal):
    from .eht import _notis
    ansvarig = conn.execute("SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    mottagare = [ansvarig] if ansvarig else [r[0] for r in conn.execute(
        "SELECT id FROM anvandare WHERE aktiv = 1 AND roll = 'EHT'")]
    for m in mottagare:
        _notis(conn, m, "EHT", skal, f"/eht/arenden/{aid}#anmalan")


def svara(conn, store, k, svar, ovrigt, nej):
    """Spara svaret (en inkommen handling i händelsens ärenden) eller att anmälaren inte har mer att säga. Returnerar
    ärendenas id."""
    from .db import logg
    from .intake import ingest
    from .service import fts_uppdatera, handling_koppla, pdf_fran_markdown
    nu = _nu()
    ids = _handelse(conn, k["arende_id"])
    if nej:
        with conn:
            n = conn.execute("UPDATE anmal_komplettering SET status = 'AVBOJD', besvarad_at = ? WHERE id = ? AND status = 'VANTAR'",
                             (nu.isoformat(timespec="seconds"), k["id"])).rowcount
            if n:
                logg(conn, "SYSTEM", "UPDATE", "anmal_komplettering", k["id"], efter=json.dumps({"status": "AVBOJD"}),
                     kanal="komplettering")
                _meddela(conn, k["arende_id"], "eht_komplettering_nej")
        return ids if n else []
    md = [f"# Komplettering av anmälan\n\nKom in via länken från elevhälsan {nu.strftime('%Y-%m-%d %H.%M')}.\n"]
    for i, f in enumerate(k["fragor_"]):
        md.append(f"## {f}\n\n{svar[i] if i < len(svar) and svar[i] else '(inget svar)'}\n")
    if ovrigt:
        md.append(f"## Något mer\n\n{ovrigt}\n")
    with conn:
        # Bara en gång: raden låses först, så att två samtidiga svar inte blir två handlingar.
        if not conn.execute("UPDATE anmal_komplettering SET status = 'BESVARAD', besvarad_at = ? WHERE id = ? AND status = 'VANTAR'",
                            (nu.isoformat(timespec="seconds"), k["id"])).rowcount:
            return []
    rubrik = "Komplettering av anmälan"
    hid = ingest(conn, store, pdf_fran_markdown("\n".join(md)), f"komplettering_{nu.strftime('%Y-%m-%d')}.pdf",
                 "application/pdf", aktor=("SYSTEM", None), kanal="WEBB")
    with conn:
        conn.execute("UPDATE handling SET riktning = 'INKOMMANDE', inkom_at = ?, beskrivning = ?, avsandare = ?, "
                     "datum_osaker = 0 WHERE id = ?", (nu.isoformat(timespec="seconds"), rubrik, "Länken för komplettering", hid))
        fts_uppdatera(conn, hid, rubrik)
        conn.execute("UPDATE anmal_komplettering SET handling_id = ? WHERE id = ?", (hid, k["id"]))
        logg(conn, "SYSTEM", "UPDATE", "anmal_komplettering", k["id"], efter=json.dumps({"status": "BESVARAD", "handling_id": hid}),
             kanal="komplettering")
    handling_koppla(conn, hid, ids[0])
    with conn:
        for aid in ids[1:]:
            conn.execute("INSERT OR IGNORE INTO handling_lank (handling_id, arende_id, lankad_at) VALUES (?, ?, ?)",
                         (hid, aid, nu.isoformat(timespec="seconds")))
        _meddela(conn, k["arende_id"], "eht_komplettering")
    return ids


def stang(conn, aid):
    """Ärendet avslutades: länkarna som väntar slutar gälla."""
    with conn:
        conn.execute("UPDATE anmal_komplettering SET status = 'STANGD' WHERE arende_id = ? AND status = 'VANTAR'", (aid,))
