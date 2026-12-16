"""Samlad AI-närvaro i Fråga AI (docs/plan/2026-12-02_ai_status_i_fraga_ai.md, A1–A8).

En enda, rollfiltrerad slutpunkt (`GET /api/ai/aktivitet`) som webbläsaren bara pollar medan användaren
bevakar minst ett pågående AI-jobb. Returnerar aldrig personnamn och läcker aldrig jobb över rollgränser.
"""
import json
import re
from datetime import datetime, timezone

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

MAX_BEVAKA = 25
_JOBB_RE = re.compile(r"^[a-z0-9-]+(?::[0-9]+){1,2}$")


def ai_igang(conn) -> bool:
    """Är bakgrundstjänsten (diarium-agent) igång (puls inom AI_PULS_GRANS)?"""
    from .guide import AI_PULS_GRANS
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'ai_puls'").fetchone()
    if not rad or not rad[0]:
        return False
    try:
        d = datetime.fromisoformat(rad[0])
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - d < AI_PULS_GRANS
    except ValueError:
        return False


def _diarienr(conn, hid: int) -> str:
    from .service import diarienummer
    r = conn.execute(
        "SELECT h.lopnr, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = ?",
        (hid,),
    ).fetchone()
    if not r:
        return f"#{hid}"
    return diarienummer(r[0], r[1]) or f"#{hid}"


def jobb_handling(conn, hid: int, roll: str, form: str = "uppgifter"):
    """AI-jobbstatus för en handling (intag steg 1 -> sekretess steg 2 -> klar). Bara ADMIN/BESLUTSFATTARE."""
    from .guide import _sekretess_pagar
    if roll not in ("ADMIN", "BESLUTSFATTARE"):
        return None
    h = conn.execute(
        "SELECT id, process_kod, ai_vantar, granskad_av, gallrad_at, makulerad_at, sekretess_ai_at, sekretess_ai_begard_at "
        "FROM handling WHERE id = ?",
        (hid,),
    ).fetchone()
    if not h:
        return None
    h = dict(h)
    nr = _diarienr(conn, hid)
    bas = {"id": f"handling:{hid}", "tid": "lang", "url": f"/handlingar/{hid}", "lank_text": f"Handling {nr}", "form": form}
    if h["gallrad_at"] or h["makulerad_at"]:
        return {**bas, "status": "klar", "text": f"Handling {nr} är inte längre i AI-kön."}
    igang = ai_igang(conn)
    if h["granskad_av"]:
        if h["sekretess_ai_begard_at"]:
            if igang:
                return {**bas, "status": "pagar", "steg": 2,
                        "text": f"Jag prövar sekretessen för handling {nr} nu. Det tar ungefär en minut — fortsätt gärna med annat under tiden, så säger jag till här när det är klart."}
            return {**bas, "status": "av", "text": f"Bakgrundstjänsten är inte igång just nu, så jag kan inte pröva sekretessen för handling {nr} automatiskt."}
        return {**bas, "status": "klar", "text": f"Klart! Jag har prövat sekretessen för handling {nr}."}
    if h["process_kod"] and not h.get("ai_vantar"):
        if _sekretess_pagar(conn, h):
            if igang:
                return {**bas, "status": "pagar", "steg": 2,
                        "text": f"Jag har fyllt i förslagen för handling {nr} och prövar nu sekretessen. Det tar ungefär en minut — du kan arbeta vidare under tiden."}
            return {**bas, "status": "av", "text": f"Bakgrundstjänsten är inte igång just nu, så jag kan inte pröva sekretessen för handling {nr}."}
        return {**bas, "status": "klar", "text": f"Klart! Jag har föreslagit uppgifter för handling {nr}. Kontrollera dem mot filen."}
    if igang:
        return {**bas, "status": "pagar", "steg": 1,
                "text": f"Jag läser handling {nr} och tar fram förslag på uppgifter. Det tar oftast 1–2 minuter, så fortsätt gärna med annat under tiden — jag säger till här när det är klart."}
    av_text = (
        f"Bakgrundstjänsten för AI-stödet är inte igång just nu, så jag kan inte läsa handling {nr} automatiskt. Fyll i uppgifterna själv."
        if roll == "ADMIN"
        else f"Bakgrundstjänsten för AI-stödet är inte igång just nu. Registratorn fyller i uppgifterna för handling {nr}."
    )
    return {**bas, "status": "av", "text": av_text}


def jobb_begaran(conn, bid: int, roll: str):
    """AI-jobbstatus för AI-sökning i en begäran. Bara ADMIN/BESLUTSFATTARE."""
    if roll not in ("ADMIN", "BESLUTSFATTARE"):
        return None
    b = conn.execute(
        "SELECT b.id, b.status, b.ai_forslag_at, b.ai_fel, a.arende_nr "
        "FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id WHERE b.id = ?",
        (bid,),
    ).fetchone()
    if not b:
        return None
    nr = b["arende_nr"] or f"#{bid}"
    bas = {"id": f"begaran:{bid}", "tid": "lang", "url": f"/begaran/{bid}", "lank_text": f"Begäran {nr}"}
    if b["status"] != "NY" or b["ai_forslag_at"]:
        return {**bas, "status": "klar", "text": f"Klart! Jag har sökt efter handlingar till begäran {nr}."}
    if b["ai_fel"]:
        return {**bas, "status": "fel", "text": f"Jag kunde inte söka klart för begäran {nr}: {b['ai_fel']}"}
    if ai_igang(conn):
        return {**bas, "status": "pagar",
                "text": f"Jag söker igenom diariet efter handlingar till begäran {nr}. Det kan ta några minuter, så lämna gärna sidan och jobba med annat under tiden — jag säger till här när jag är klar."}
    return {**bas, "status": "av", "text": f"Bakgrundstjänsten för AI-stödet är inte igång just nu, så sökningen för begäran {nr} har inte startat."}


def jobb_begaran_gransk(conn, bid: int, roll: str):
    """AI-jobbstatus för granskning av manuellt tillagda handlingar i en begäran."""
    if roll not in ("ADMIN", "BESLUTSFATTARE"):
        return None
    b = conn.execute(
        "SELECT b.id, b.status, a.arende_nr FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id WHERE b.id = ?",
        (bid,),
    ).fetchone()
    if not b:
        return None
    nr = b["arende_nr"] or f"#{bid}"
    kvar = conn.execute(
        "SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = ? AND kalla != 'AI' AND ai_granskad_at IS NULL",
        (bid,),
    ).fetchone()[0]
    bas = {"id": f"begaran-gransk:{bid}", "tid": "lang", "url": f"/begaran/{bid}", "lank_text": f"Begäran {nr}"}
    if b["status"] == "NY" and kvar > 0 and ai_igang(conn):
        ord_h = "handlingen" if kvar == 1 else "handlingarna"
        return {**bas, "status": "pagar",
                "text": f"Jag granskar {ord_h} som lades till i begäran {nr} (om {('den hör' if kvar == 1 else 'de hör')} hit och om något ska maskas). Det tar någon minut — du kan arbeta vidare under tiden."}
    return {**bas, "status": "klar", "text": f"Klart! Jag har granskat handlingarna som lades till i begäran {nr}."}


def jobb_begaran_utdrag(conn, bid: int, roll: str):
    """AI-jobbstatus för sekretesskontroll inför diarieutdrag i en begäran."""
    if roll not in ("ADMIN", "BESLUTSFATTARE"):
        return None
    b = conn.execute(
        "SELECT b.id, a.arende_nr FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id WHERE b.id = ?",
        (bid,),
    ).fetchone()
    if not b:
        return None
    nr = b["arende_nr"] or f"#{bid}"
    vantar = conn.execute(
        "SELECT COUNT(*) FROM handling WHERE sekretess_ai_begard_at IS NOT NULL AND gallrad_at IS NULL"
    ).fetchone()[0]
    bas = {"id": f"begaran-utdrag:{bid}", "tid": "lang", "url": f"/begaran/{bid}#diarieutdrag", "lank_text": f"Begäran {nr}"}
    if vantar > 0 and ai_igang(conn):
        ord_h = "handling" if vantar == 1 else "handlingar"
        return {**bas, "status": "pagar",
                "text": f"Jag kontrollerar om fler uppgifter ska döljas i {vantar} {ord_h} inför diarieutdraget i begäran {nr}. Vänta med att lämna ut det — jag säger till här när det är klart."}
    return {**bas, "status": "klar", "text": f"Klart! Kontrollen för diarieutdraget i begäran {nr} är färdig."}


def jobb_eht_uppgift(conn, aid: int, uid: int, roll: str):
    """AI-jobbstatus för AI-ifyllnad av ett EHT-uppgiftsformulär. Bara EHT och BESLUTSFATTARE."""
    from . import eht_ai
    from .service import ELEVARENDE_TYPER
    if roll not in ("EHT", "BESLUTSFATTARE"):
        return None
    a = conn.execute("SELECT id, arende_nr, typ FROM arende WHERE id = ?", (aid,)).fetchone()
    if not a or a["typ"] not in ELEVARENDE_TYPER:
        return None
    u = conn.execute("SELECT id, klar_at FROM arende_uppgift WHERE id = ? AND arende_id = ?", (uid, aid)).fetchone()
    if not u:
        return None
    nr = a["arende_nr"] or f"#{aid}"
    bas = {
        "id": f"eht-u:{aid}:{uid}",
        "tid": "lang",
        "url": f"/eht/arenden/{aid}/uppgifter/{uid}",
        "lank_text": f"Formuläret i {nr}",
        "form": "eht-formular",
    }
    if uid in eht_ai.PAGAR:
        return {**bas, "status": "pagar",
                "text": f"Jag läser elevärende {nr} och fyller i ett förslag i formuläret. Det tar 1–2 minuter, så fortsätt gärna med annat under tiden — jag säger till här när förslaget är klart."}
    if u["klar_at"]:
        # Steget sparades innan AI-stödet blev klart; förslaget skriver inte över det (eva-U6 i genomgången 2026-12-05).
        return {**bas, "status": "klar",
                "text": f"AI-stödet är klart med elevärende {nr}. Du hade redan sparat steget, så formuläret ändrades inte."}
    # Samma när människan sparade ett utkast medan AI-stödet arbetade (G43).
    rad = conn.execute("SELECT data FROM arende_uppgift WHERE id = ?", (uid,)).fetchone()
    d = json.loads(rad["data"]) if rad["data"] else {}
    if d.get("varden") or d.get("utkast_av") != "AI":
        return {**bas, "status": "klar",
                "text": f"AI-stödet är klart med elevärende {nr}. Du hade redan sparat formuläret, så det ändrades inte."}
    return {**bas, "status": "klar",
            "text": f"Klart! Jag har fyllt i ett förslag i formuläret för elevärende {nr}. Läs igenom det och ändra det som inte stämmer."}


def jobb_ihp(conn, jid: int, roll: str):
    """AI-jobbstatus för granskning/ändring av informationshanteringsplanen. Bara ADMIN."""
    if roll != "ADMIN":
        return None
    from . import ihp
    ihp.forbered(conn)
    j = conn.execute("SELECT typ, status, resultat_json FROM ihp_ai WHERE id = ?", (jid,)).fetchone()
    if not j or j["status"] == "AVBRUTEN":
        return None
    bas = {"id": f"ihp:{jid}", "tid": "lang", "url": "/installningar/ihp", "lank_text": "Informationshanteringsplanen", "form": "ihp-form"}
    if j["status"] == "KOR":
        vad = "granskar informationshanteringsplanen mot lagarna" if j["typ"] == "GRANSKA" else "arbetar med dina ändringar i informationshanteringsplanen"
        return {**bas, "status": "pagar",
                "text": f"Jag {vad}. Det kan ta några minuter, så fortsätt gärna med annat under tiden — jag säger till här när det är klart."}
    if j["status"] == "FEL":
        try:
            fel = (json.loads(j["resultat_json"] or "{}")).get("fel") or ""
        except ValueError:
            fel = ""
        text = f"Jag kunde inte slutföra arbetet med informationshanteringsplanen: {fel}" if fel else "Jag kunde inte slutföra arbetet med informationshanteringsplanen. Försök gärna igen."
        return {**bas, "status": "fel", "text": text}
    return {**bas, "status": "klar", "text": "Klart! Arbetet med informationshanteringsplanen är färdigt."}


def jobb_dpia(conn, bid: int, roll: str):
    """AI-jobbstatus för ett utkast till konsekvensbedömning (dpia.py). Bara ADMIN."""
    if roll != "ADMIN":
        return None
    from . import dpia
    b = dpia.hamta(conn, bid)
    if not b or not b["ai_status"]:
        return None
    bas = {"id": f"dpia:{bid}", "tid": "lang", "url": f"/installningar/styrdokument/dpia_{bid}",
           "lank_text": "Konsekvensbedömningen", "form": "sd-text"}
    if dpia.pagar(b):
        return {**bas, "status": "pagar",
                "text": "Jag skriver ett utkast till konsekvensbedömningen. Det tar några minuter, så fortsätt gärna med "
                        "annat under tiden — jag säger till här när utkastet är klart."}
    if b["ai_status"] != "KLAR":
        return {**bas, "status": "fel", "text": "Jag kunde inte skriva utkastet till konsekvensbedömningen. Försök gärna igen."}
    return {**bas, "status": "klar", "text": "Klart! Utkastet till konsekvensbedömningen finns i textrutan. Läs det och fyll i det som saknas."}


def jobb_lagwiki(roll: str):
    """AI-jobbstatus för kontroll av lagwikin mot lagtexterna. Bara ADMIN."""
    if roll != "ADMIN":
        return None
    from . import lagkallor
    bas = {"id": "lagwiki:1", "tid": "lang", "url": "/installningar/lagwiki", "lank_text": "Lagwikin", "form": "lagwiki-form"}
    if lagkallor.pagar():
        return {**bas, "status": "pagar",
                "text": "Jag hämtar lagtexten och jämför den med lagwikin. Det tar någon minut — du kan arbeta vidare under tiden, så säger jag till här när kontrollen är klar."}
    return {**bas, "status": "klar", "text": "Klart! Kontrollen av lagwikin mot lagtexterna är färdig."}


def jobb_klagomal(conn, aid: int, user):
    """AI-jobbstatus för anonymisering/tvätt av klagomål för HUVUDMAN (A6)."""
    if user.get("roll") != "HUVUDMAN":
        return None
    from . import huvudman_ansvar, klagomal
    if huvudman_ansvar.har_sjalv_jav(conn, user["id"], "KLAGOMAL", aid):
        return None
    a = conn.execute("SELECT id, arende_nr, typ FROM arende WHERE id = ?", (aid,)).fetchone()
    if not a or a["typ"] != klagomal.TYP:
        return None
    nr = a["arende_nr"] or f"#{aid}"
    _tv, vantar = klagomal.tvattad(conn, aid)
    bas = {"id": f"klagomal:{aid}", "tid": "lang", "url": f"/klagomal/{aid}", "lank_text": f"Klagomål {nr}"}
    if vantar and not klagomal.tvattad(conn, aid, godkand=False)[1]:
        return {**bas, "status": "pagar",
                "text": f"Texten i klagomål {nr} är kontrollerad. Den visas när registratorn har läst och godkänt den."}
    if vantar:
        return {**bas, "status": "pagar",
                "text": f"Jag kontrollerar texten i klagomål {nr} så att inga personnamn syns. Det tar oftast någon minut — du kan göra annat under tiden, så säger jag till här när allt är klart."}
    return {**bas, "status": "klar", "text": f"Klart! Texten i klagomål {nr} är kontrollerad och redo att läsa."}


def jobb_huvudman_svar(conn, rid: int, user):
    """AI-jobbstatus för anonymisering av rektorns svar till huvudman (A6)."""
    roll = user.get("roll")
    if roll not in ("HUVUDMAN", "ADMIN"):
        return None
    from . import huvudman_ansvar
    if roll == "HUVUDMAN" and huvudman_ansvar.har_sjalv_jav(conn, user["id"], "ANMALAN", rid):
        return None
    r = conn.execute("SELECT h.id, a.arende_nr FROM huvudman_anmalan h JOIN arende a ON a.id = h.arende_id "
                     "WHERE h.id = ?", (rid,)).fetchone()
    if not r:
        return None
    nr = r["arende_nr"] or f"#{rid}"
    vantar = huvudman_ansvar._vantar_svar(conn, rid)
    # app.js skriver "Öppna " framför lank_text (hugo-V8: "Öppna Öppna anmälan").
    bas = {"id": f"huvudman-svar:{rid}", "tid": "lang", "url": f"/huvudman/{rid}#uppfoljning", "lank_text": f"Anmälan {nr}"}
    if vantar:
        return {**bas, "status": "pagar",
                "text": f"Jag kontrollerar rektorns svar i ärende {nr} så att inga personnamn visas. Det tar oftast någon minut — du kan göra annat under tiden, så säger jag till här när du kan skriva din bedömning."}
    return {**bas, "status": "klar", "text": f"Klart! Rektorns svar i ärende {nr} är kontrollerat och redo för din bedömning."}


def jobb_ai_ko(conn, roll: str):
    """AI-jobbstatus för pågående kö på Idag och vid bulkuppladdning (bara ADMIN när AI-tjänsten är igång)."""
    if roll != "ADMIN":
        return None
    from .guide import ai_aktivitet, ai_ko, ai_ko_sekretess
    ko = ai_ko(conn)
    sekr_kvar = ai_ko_sekretess(conn)
    bas = {"id": "ai-ko:1", "tid": "lang", "url": "/#granska-kort", "lank_text": "Att granska"}
    if not ko and sekr_kvar == 0:
        return {**bas, "status": "klar", "text": "Klart! Alla handlingar i kön har nu fått förslag."}
    if not ai_igang(conn):
        return None
    akt = ai_aktivitet(conn)
    steg = f" Just nu arbetar jag med: {akt['steg']}." if akt and akt.get("steg") else ""
    if ko:
        n = ko["antal"]
        ord_h = "handling väntar" if n == 1 else "handlingar väntar"
        sekr_del = f" Dessutom väntar {sekr_kvar} på sekretessprövning." if sekr_kvar else ""
        return {**bas, "status": "pagar",
                "text": f"Jag jobbar igenom kön: {n} {ord_h} på förslag.{sekr_del}{steg} Du kan arbeta med annat under tiden — jag säger till här när kön är klar."}
    ord_s = "handling" if sekr_kvar == 1 else "handlingar"
    return {**bas, "status": "pagar",
            "text": f"Klassningen är klar — nu prövar jag sekretessen för {sekr_kvar} {ord_s}.{steg} Du kan arbeta med annat under tiden — jag säger till här när allt är klart."}


def _tolka_och_hamta(conn, user, spec: str):
    """Lös upp ett enskilt jobb-id enligt användarens roll. Okänt eller otillåtet -> None."""
    if not _JOBB_RE.fullmatch(spec):
        return None
    delar = spec.split(":")
    typ = delar[0]
    roll = user["roll"]
    try:
        if typ == "handling" and len(delar) == 2:
            return jobb_handling(conn, int(delar[1]), roll)
        if typ == "begaran" and len(delar) == 2:
            return jobb_begaran(conn, int(delar[1]), roll)
        if typ == "begaran-gransk" and len(delar) == 2:
            return jobb_begaran_gransk(conn, int(delar[1]), roll)
        if typ == "begaran-utdrag" and len(delar) == 2:
            return jobb_begaran_utdrag(conn, int(delar[1]), roll)
        if typ == "eht-u" and len(delar) == 3:
            return jobb_eht_uppgift(conn, int(delar[1]), int(delar[2]), roll)
        if typ == "ihp" and len(delar) == 2:
            return jobb_ihp(conn, int(delar[1]), roll)
        if typ == "dpia" and len(delar) == 2:
            return jobb_dpia(conn, int(delar[1]), roll)
        if typ == "lagwiki" and len(delar) == 2:
            return jobb_lagwiki(roll)
        if typ == "klagomal" and len(delar) == 2:
            return jobb_klagomal(conn, int(delar[1]), user)
        if typ == "huvudman-svar" and len(delar) == 2:
            return jobb_huvudman_svar(conn, int(delar[1]), user)
        if typ == "ai-ko" and len(delar) == 2:
            return jobb_ai_ko(conn, roll)
    except ValueError:
        return None
    return None


def hamta_aktivitet(conn, user, bevakade):
    """Bygg JSON-svaret för GET /api/ai/aktivitet med strikt rollfiltrering."""
    from .guide import ai_aktivitet
    roll = user["roll"]
    igang = ai_igang(conn)
    akt = ai_aktivitet(conn) if roll in ("ADMIN", "BESLUTSFATTARE") else None
    ko_steg = (akt or {}).get("steg") or ""
    if roll == "REVISOR":
        return {"ai_igang": igang, "ko_steg": "", "jobb": []}
    jobb = []
    sedda = set()
    for spec in bevakade[:MAX_BEVAKA]:
        spec = spec.strip()
        if not spec or spec in sedda:
            continue
        sedda.add(spec)
        j = _tolka_och_hamta(conn, user, spec)
        if j is not None:
            jobb.append(j)
    return {"ai_igang": igang, "ko_steg": ko_steg, "jobb": jobb}


def jobb_json(jobb_eller_lista) -> str:
    """Serialisera ett jobb eller en lista av jobb för data-ai-jobb i HTML-mallar."""
    if not jobb_eller_lista:
        return ""
    lista = jobb_eller_lista if isinstance(jobb_eller_lista, list) else [jobb_eller_lista]
    lista = [j for j in lista if j]
    if not lista:
        return ""
    return json.dumps(lista, ensure_ascii=False, separators=(",", ":"))


def jobb_header(jobb_eller_lista, tyst_kvitto: bool = False) -> dict:
    """Bygg säker ASCII-rubrik X-Ai-Jobb för AI-startande POST-svar (A8)."""
    if not jobb_eller_lista:
        return {}
    lista = jobb_eller_lista if isinstance(jobb_eller_lista, list) else [jobb_eller_lista]
    lista = [dict(j) for j in lista if j]
    if not lista:
        return {}
    if tyst_kvitto:
        for j in lista:
            j["tyst_kvitto"] = True
    return {"X-Ai-Jobb": json.dumps(lista, ensure_ascii=True, separators=(",", ":"))}


def registrera_rutter(app):
    """Registrera GET /api/ai/aktivitet på FastAPI-appen."""
    from .api import get_db, get_user

    @app.get("/api/ai/aktivitet")
    async def ai_aktivitet_endpoint(request: Request):
        """Pågående och nyligen klara AI-jobb för användarens bevakade objekt (rollfiltrerat, inga personnamn)."""
        user = get_user(request)
        if not user:
            raise HTTPException(401, "Du är inte inloggad.")
        ra = request.query_params.get("bevaka", "")
        bevakade = [s for s in ra.split(",") if s.strip()]
        conn = get_db()
        try:
            data = hamta_aktivitet(conn, user, bevakade)
            return JSONResponse(data, headers={"Cache-Control": "no-store"})
        finally:
            conn.close()
