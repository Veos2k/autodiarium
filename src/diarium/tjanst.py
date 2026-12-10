"""Uppgifter ur diariet för arbetet: tjänstebegäran (TJ1–TJ12, docs/plan/2026-11-19_tjanstebehov.md).

En anställd som behöver uppgifter för sitt arbete gör ingen begäran enligt TF (prop. 1948:230 s. 122 f., JO 9586-2020).
Inom huvudmannen delas uppgifter i den utsträckning som är normalt och behövligt för arbetet (prop. 1988/89:67), och
bara den som behöver dem får dem (GDPR art. 5.1 c och 32). Personen ber om det på Lämna in, bakom porten. Registratorn,
rektorn eller elevhälsan prövar och lämnar ut i ett steg (beslut av användaren 2026-11-20: det ska gå snabbt). Den som
beslutar intygar behovet för allt som inte är öppet. En handling markerad 25 kap. OSL lämnas aldrig ut härifrån.
Det som lämnas ut visas bara i systemet, som bilder av sidorna, i 7 dagar: ingen nedladdning (beslut av användaren
2026-11-20, GDPR: en nedladdad fil kan synkas till en molntjänst). Varje beslut, läsning och visning loggas, utan namn
och adress. Juridiken med källor: docs/juridik/intern_atkomst.md."""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import timedelta

ARENDE_NR = re.compile(r"\d{4}-\d{4}")

OPPEN, BEHOV, ELEVHALSAN, SPARRAD = "OPPEN", "BEHOV", "ELEVHALSAN", "SPARRAD"
NIVA_NAMN = {OPPEN: "Öppen", BEHOV: "Behov", ELEVHALSAN: "Elevhälsan", SPARRAD: "Spärrad"}
NIVA_OM = {
    OPPEN: "Ingen sekretess. Kan lämnas ut.",
    BEHOV: "Lämnas ut om personen behöver uppgifterna för sitt arbete.",
    ELEVHALSAN: "Elevhälsans uppgifter. Lämna bara ut det som behövs, och inte om det kan skada eleven.",
    SPARRAD: "Markerad 25 kap. OSL. Lämnas inte ut här.",
}
ROLLER = ("ADMIN", "BESLUTSFATTARE", "EHT")   # de som prövar (beslut av användaren 2026-11-20)
# Väntar på svar. ELEVHALSAN finns bara i rader från före 2026-11-20 (elevhälsans andra steg); de prövas som nya.
VANTAR = ("NY", "ELEVHALSAN")
UPPDRAG = {"MENTOR": "Mentor till eleven", "FORSKOLA": "Förskollärare eller barnskötare",
           "FRITIDS": "Fritidspedagog eller personal i fritidshem",
           "SPECIALPEDAGOG": "Specialpedagog eller resurspersonal",
           "UNDERVISAR": "Undervisar eleven", "UTREDER": "Utreder en kränkning",
           "ELEVHALSAN": "Arbetar i elevhälsan", "LEDNING": "Rektor eller ledningen", "ANNAT": "Något annat"}
STATUS_TEXT = {"NY": "Väntar på svar", "ELEVHALSAN": "Väntar på svar", "KLAR": "Klar", "AVSLAGEN": "Nej"}
OPPEN_DAGAR = 7         # beslut av användaren 2026-11-20 (TJ7)
SPARAS_DAGAR = 365      # förslag (TJ3)
PER_DYGN = 10           # TJ2
MAX_TEXT = 2000
SPARRAD_FEL = "En handling markerad 25 kap. OSL lämnas inte ut här. Ta bort den ur urvalet."
BEGRANSAD_FEL = "Handlingen har begränsad behandling (artikel 18 dataskyddsförordningen) och kan inte lämnas ut här."
EHT_BEHORIGHET_FEL = "Elevhälsoteamet kan bara hantera handlingar i elevärenden eller markerade med elevhälsans sekretess (23 kap. 2 § OSL)."


def eht_far_se(arende_typ, sekretess_lagrum, process_kod=None):
    """Alternativ A (beslut 2026-11-22): EHT arbetar bara med elevärenden, process 3.3 (Elevhälsa) eller
    handlingar markerade med elevhälsans sekretess (23 kap. 2 § OSL) — aldrig det övriga diariet."""
    from .service import ELEVARENDE_TYPER
    if arende_typ in ELEVARENDE_TYPER or process_kod == "3.3":
        return True
    return niva(sekretess_lagrum, arende_typ) == ELEVHALSAN


_FALLBACK_NYCKEL = secrets.token_bytes(32)


def _signatur_nyckel():
    nyckel = os.environ.get("DIARIUM_KOD_NYCKEL", "")
    return nyckel.encode("utf-8") if nyckel else _FALLBACK_NYCKEL


def fil_signatur(user_id, tid, fil_id, _slot=None):
    """Kortlivad HMAC-signatur som binder en Läs-länk i sökresultatet till just den här användaren, begäran och filen."""
    slot = int(time.time() // 3600) if _slot is None else _slot
    msg = f"tjanst-fil:{user_id}:{tid}:{fil_id}:{slot}".encode("utf-8")
    return hmac.new(_signatur_nyckel(), msg, hashlib.sha256).hexdigest()[:24]


def fil_signatur_giltig(user_id, tid, fil_id, sig):
    if not sig or not isinstance(sig, str):
        return False
    nu = int(time.time() // 3600)
    return any(hmac.compare_digest(sig, fil_signatur(user_id, tid, fil_id, s)) for s in (nu, nu - 1))


def _nu():
    from .service import stockholm_now
    return stockholm_now()


def _tid(dt=None):
    return (dt or _nu()).isoformat(timespec="seconds")


def niva(lagrum, arende_typ=None):
    """Nivån för en handling efter dess sekretessmarkering (TJ5)."""
    from .service import BEGARAN_TYPER, ELEVARENDE_TYPER
    try:
        lag = set(json.loads(lagrum or "[]"))
    except (TypeError, ValueError):
        lag = {str(lagrum)}
    if any(re.match(r"^OSL\s+25(?::|\s*kap\b)", str(x).strip(), re.IGNORECASE) for x in lag):
        return SPARRAD
    if "OSL 23:2" in lag:
        return ELEVHALSAN
    if lag - {"OSL 23:2 st.3"} or arende_typ in ELEVARENDE_TYPER or arende_typ in BEGARAN_TYPER:
        return BEHOV
    return OPPEN


def las(form):
    """(v, fel, falt) för formuläret (TJ2)."""
    v = {k: str(form.get(k) or "").strip() for k in ("vad", "varfor", "uppdrag", "arende_nr")}
    if form.get("webbplats"):
        return v, "Begäran kunde inte skickas.", "vad"
    if not v["vad"]:
        return v, "Skriv vad du behöver.", "vad"
    if v["uppdrag"] not in UPPDRAG:
        return v, "Välj ditt uppdrag kring eleven.", "uppdrag"
    if not v["varfor"]:
        return v, "Skriv vad du ska använda uppgifterna till.", "varfor"
    for k in ("vad", "varfor"):
        if len(v[k]) > MAX_TEXT:
            return v, f"Skriv högst {MAX_TEXT} tecken.", k
    if v["arende_nr"] and not ARENDE_NR.fullmatch(v["arende_nr"]):
        return v, f"Skriv ärendenumret som {_nu().year}-0003, eller lämna rutan tom.", "arende_nr"
    return v, None, None


def for_manga(conn, epost):
    sedan = _tid(_nu() - timedelta(days=1))
    return conn.execute("SELECT COUNT(*) FROM tjanstebegaran WHERE epost = ? AND skapad_at > ?",
                        (epost, sedan)).fetchone()[0] >= PER_DYGN


def skapa(conn, epost, v):
    """Spara begäran och säg till rektorerna (notis). Ingen namn eller adress i loggen."""
    from .db import logg
    from .eht import _notis
    with conn:
        tid = conn.execute(
            "INSERT INTO tjanstebegaran (epost, uppdrag, vad, varfor, arende_nr, status, skapad_at) "
            "VALUES (?, ?, ?, ?, ?, 'NY', ?)",
            (epost, v["uppdrag"], v["vad"], v["varfor"], v["arende_nr"] or None, _tid())).lastrowid
        logg(conn, "SYSTEM", "CREATE", "tjanstebegaran", tid, kanal="WEBB",
             efter=json.dumps({"uppdrag": v["uppdrag"], "arende_nr": v["arende_nr"] or None}))
        for uid, roll in conn.execute("SELECT id, roll FROM anvandare WHERE roll IN ('ADMIN', 'BESLUTSFATTARE', 'EHT') "
                                      "AND aktiv = 1"):
            _notis(conn, uid, roll, "tjanst_ny", f"/tjanst/{tid}")
    return tid


def hamta(conn, tid):
    r = conn.execute("SELECT * FROM tjanstebegaran WHERE id = ?", (tid,)).fetchone()
    return dict(r) if r else None


def personen(conn, epost, arende_nr=None):
    """Personens titel ur skolregistret, och om hen är mentor för en elev i ärendet (stöd för rektorns prövning)."""
    p = conn.execute("SELECT id, titel FROM person WHERE typ = 'PERSONAL' AND lower(epost) = ? AND aktiv = 1",
                     (epost.lower(),)).fetchone()
    mentor = False
    if p and arende_nr:
        mentor = bool(conn.execute(
            "SELECT 1 FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id JOIN person_mentor m "
            "ON m.elev_id = d.person_id WHERE a.arende_nr = ? AND m.mentor_id = ?", (arende_nr, p["id"])).fetchone())
    return {"i_registret": bool(p), "titel": p["titel"] if p else None, "mentor": mentor}


def handlingar_i(conn, arende_nr, roll=None):
    """Ärendet och dess handlingar med nivå, eller (None, [])."""
    from .service import ELEVARENDE_TYPER
    a = conn.execute("SELECT id, arende_nr, rubrik, typ FROM arende WHERE arende_nr = ?", (arende_nr,)).fetchone()
    if not a:
        return None, []
    ut = []
    for h in conn.execute("SELECT id, lopnr, beskrivning, sekretess_lagrum, process_kod, inkom_at, upprattad_at FROM handling "
                          "WHERE arende_id = ? AND gallrad_at IS NULL AND makulerad_at IS NULL AND begransad_at IS NULL ORDER BY id",
                          (a["id"],)):
        if roll == "EHT" and not eht_far_se(a["typ"], h["sekretess_lagrum"], h["process_kod"]):
            continue
        n = niva(h["sekretess_lagrum"], a["typ"])
        ut.append({**dict(h), "niva": n, "niva_namn": NIVA_NAMN[n], "niva_om": NIVA_OM[n],
                   "datum": (h["inkom_at"] or h["upprattad_at"] or "")[:10], "filer": visningsfiler(conn, h["id"])})
    if roll == "EHT" and not ut and a["typ"] not in ELEVARENDE_TYPER:
        return None, []
    return dict(a), ut


def _valda(conn, ids, roll=None):
    """Handlingarna med sitt ärende och sin nivå. LookupError för en okänd, ValueError för begränsad, PermissionError för EHT."""
    ut = []
    for hid in ids:
        h = conn.execute("SELECT h.id, h.sekretess_lagrum, h.process_kod, h.begransad_at, a.typ FROM handling h "
                         "LEFT JOIN arende a ON a.id = h.arende_id "
                         "WHERE h.id = ? AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL", (hid,)).fetchone()
        if not h:
            raise LookupError("Handlingen finns inte.")
        if h["begransad_at"] is not None:
            raise ValueError(BEGRANSAD_FEL, "handling_id")
        if roll == "EHT" and not eht_far_se(h["typ"], h["sekretess_lagrum"], h["process_kod"]):
            raise PermissionError(EHT_BEHORIGHET_FEL)
        ut.append((h["id"], niva(h["sekretess_lagrum"], h["typ"])))
    return ut


def _svara(conn, t):
    """Mejlet till personen: bara en länk (inga namn, inga ärendenummer)."""
    from .eht import _lank, _mejla
    return _mejla(t["epost"], "Svar på din begäran om uppgifter",
           "Du har fått svar på din begäran om uppgifter ur diariet för ditt arbete.\n\n"
           f"Öppna Personalingång med din e-postadress och välj Dina begäranden: {_lank('/lamna-in/mina')}\n\n"
           f"Handlingarna visas bara där, i {OPPEN_DAGAR} dagar. De laddas inte ner.", avsandare="Diariet")


def besluta(conn, tid, user, atgard, ids, behov, skal):
    """Beslutet, i ett steg (TJ4–TJ6): registratorn, rektorn eller elevhälsan (beslut av användaren 2026-11-20).
    ValueError(text, falt) för fel, RuntimeError när beslutet redan är fattat."""
    from .db import logg
    t = hamta(conn, tid)
    if not t:
        raise LookupError("Begäran finns inte.")
    if t["status"] not in VANTAR:
        raise RuntimeError("Begäran är redan prövad.")
    nu = _tid()
    if atgard == "avsla":
        skal = (skal or "").strip()
        if not skal:
            raise ValueError("Skriv varför, kort. Personen får läsa det.", "skal")
        with conn:
            conn.execute("UPDATE tjanstebegaran SET status = 'AVSLAGEN', beslut_av = ?, beslut_at = ?, skal = ? WHERE id = ?",
                         (user["id"], nu, skal[:MAX_TEXT], tid))
            logg(conn, "ANVANDARE", "TJANST_AVSLAGEN", "tjanstebegaran", tid, kanal="WEBB", aktor_id=str(user["id"]))
        _svara(conn, t)
        return "AVSLAGEN"
    if atgard != "lamna":
        raise ValueError("Välj Lämna ut eller Avslå.", "atgard")
    valda = _valda(conn, ids, roll=user.get("roll"))
    if not valda:
        raise ValueError("Välj de handlingar som personen behöver.", "handling_id")
    if any(n == SPARRAD for _, n in valda):
        raise ValueError(SPARRAD_FEL, "handling_id")
    if any(n != OPPEN for _, n in valda) and not behov:
        raise ValueError("Kryssa i att personen behöver uppgifterna för sitt arbete.", "behov")
    with conn:
        for hid, n in valda:
            conn.execute(
                "INSERT OR REPLACE INTO tjanstebegaran_handling (tjanstebegaran_id, handling_id, niva, status, grund, "
                "beslut_av, beslut_at) VALUES (?, ?, ?, 'UTLAMNAD', ?, ?, ?)",
                (tid, hid, n, "OPPEN" if n == OPPEN else "BEHOV", user["id"], nu))
        conn.execute("UPDATE tjanstebegaran SET status = 'KLAR', beslut_av = ?, beslut_at = ?, oppen_till = ? WHERE id = ?",
                     (user["id"], nu, _tid(_nu() + timedelta(days=OPPEN_DAGAR)), tid))
        logg(conn, "ANVANDARE", "TJANST_BESLUT", "tjanstebegaran", tid, kanal="WEBB", aktor_id=str(user["id"]),
             efter=json.dumps({"handlingar": [h for h, _ in valda]}))
    _svara(conn, t)
    return "KLAR"


def visningsfiler(conn, handling_id):
    """Filerna som visas för en handling: inte OCR, och inte originalet när det finns en PDF gjord av det (ett mejl)."""
    filer = [dict(f) for f in conn.execute("SELECT id, ursprungsnamn, mime, roll, harledd_fran FROM fil WHERE "
                                          "handling_id = ? AND roll != 'OCR' ORDER BY id", (handling_id,))]
    har_pdf = {f["harledd_fran"] for f in filer if f["mime"] == "application/pdf" and f["harledd_fran"]}
    return [f for f in filer if f["id"] not in har_pdf]


def fil_att_lasa(conn, tid, fil_id, roll=None, godkand_traff=False):
    """Filen som den som prövar läser innan beslutet: bara medan begäran väntar på svar, bara om handlingen ingår i
    begärans urval/ärende (eller har en signerad träfflänk från sökningen), och aldrig spärrade (25 kap. OSL),
    begränsade (GDPR art. 18), gallrade eller makulerade handlingar. EHT ser bara elevärenden / 23 kap. 2 § OSL."""
    r = conn.execute(
        "SELECT f.*, h.sekretess_lagrum, h.process_kod, h.begransad_at, a.typ AS arende_typ, a.arende_nr, "
        "t.arende_nr AS beg_arende_nr "
        "FROM fil f JOIN handling h ON h.id = f.handling_id "
        "LEFT JOIN arende a ON a.id = h.arende_id JOIN tjanstebegaran t ON t.id = ? "
        "WHERE f.id = ? AND f.roll != 'OCR' AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
        "AND h.begransad_at IS NULL AND t.status IN ('NY', 'ELEVHALSAN')",
        (tid, fil_id)).fetchone()
    if not r or niva(r["sekretess_lagrum"], r["arende_typ"]) == SPARRAD:
        return None
    if roll == "EHT" and not eht_far_se(r["arende_typ"], r["sekretess_lagrum"], r["process_kod"]):
        return None
    if not godkand_traff:
        i_urval = conn.execute(
            "SELECT 1 FROM tjanstebegaran_urval WHERE tjanstebegaran_id = ? AND handling_id = ?",
            (tid, r["handling_id"]),
        ).fetchone() is not None
        i_arende = bool(r["beg_arende_nr"] and r["arende_nr"] == r["beg_arende_nr"])
        if not (i_urval or i_arende):
            return None
    return r


def rader(conn, tid, roll=None):
    """Handlingarna som lämnats ut. EHT ser bara sina egna, som i urval (säkerhetsgranskningen pass 03)."""
    ut = [dict(r) for r in conn.execute(
        "SELECT th.*, h.lopnr, h.beskrivning, h.sekretess_lagrum, h.process_kod, a.arende_nr, a.typ AS arende_typ"
        " FROM tjanstebegaran_handling th JOIN handling h "
        "ON h.id = th.handling_id LEFT JOIN arende a ON a.id = h.arende_id WHERE th.tjanstebegaran_id = ? ORDER BY h.id",
        (tid,))]
    if roll == "EHT":
        ut = [r for r in ut if eht_far_se(r["arende_typ"], r["sekretess_lagrum"], r["process_kod"])]
    for r in ut:
        r["filer"] = visningsfiler(conn, r["handling_id"])
    return ut


def mina(conn, epost):
    """Personens begäranden med handlingarna och filerna som går att öppna (TJ7)."""
    from .service import utgangen
    ut = []
    for t in conn.execute("SELECT * FROM tjanstebegaran WHERE epost = ? ORDER BY id DESC", (epost,)):
        t = dict(t)
        oppen = not utgangen(t["oppen_till"])
        hs = rader(conn, t["id"])
        for h in hs:
            if not (oppen and h["status"] == "UTLAMNAD"):
                h["filer"] = []
        ut.append({**t, "status_text": STATUS_TEXT[t["status"]], "handlingar": hs, "oppen": oppen,
                   "uppdrag_text": UPPDRAG.get(t["uppdrag"], "")})
    return ut


def _oppen(conn, epost, tid, handling_id):
    r = conn.execute(
        "SELECT th.handling_id, h.sekretess_lagrum, a.typ AS arende_typ FROM tjanstebegaran_handling th "
        "JOIN tjanstebegaran t ON t.id = th.tjanstebegaran_id "
        "JOIN handling h ON h.id = th.handling_id LEFT JOIN arende a ON a.id = h.arende_id "
        "WHERE t.id = ? AND th.handling_id = ? AND t.epost = ? AND th.status = 'UTLAMNAD' AND julianday(t.oppen_till) > julianday(?) "
        "AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND h.begransad_at IS NULL",
        (tid, handling_id, epost, _tid())).fetchone()
    return r is not None and niva(r["sekretess_lagrum"], r["arende_typ"]) != SPARRAD


def visning(conn, epost, tid, handling_id):
    """Handlingen med sidorna att visa, om personen har fått den och den fortfarande är öppen; annars None (TJ7).
    En fil som inte går att visa som bild (ett Word-dokument) visas som sin text."""
    if not _oppen(conn, epost, tid, handling_id):
        return None
    h = dict(conn.execute(
        "SELECT h.id, h.lopnr, h.beskrivning, h.riktning, COALESCE(h.inkom_at, h.upprattad_at) AS datum, "
        "h.process_kod, p.namn AS process_namn, a.arende_nr, t.oppen_till "
        "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
        "LEFT JOIN process p ON p.kod = h.process_kod "
        "JOIN tjanstebegaran t ON t.id = ? WHERE h.id = ?",
        (tid, handling_id),
    ).fetchone())
    h["riktning_namn"] = {"INKOMMEN": "Inkommen", "UPPRATTAD": "Upprättad"}.get(h.get("riktning") or "", h.get("riktning") or "")
    from .store import get_store
    h["filer"] = []
    for f in visningsfiler(conn, handling_id):
        rad = conn.execute("SELECT sha256, mime, extraherad_text FROM fil WHERE id = ?", (f["id"],)).fetchone()
        try:
            sidor = _antal_sidor(get_store().read(rad["sha256"]), rad["mime"])
        except FileNotFoundError:
            continue
        h["filer"].append({**f, "sidor": sidor, "text": None if sidor else (rad["extraherad_text"] or "")})
    return h


def fil_for(conn, epost, tid, fil_id):
    """Filen om den hör till en handling som personen har fått och som fortfarande är öppen; annars None (TJ7)."""
    f = conn.execute("SELECT * FROM fil WHERE id = ? AND roll != 'OCR'", (fil_id,)).fetchone()
    if not f or not _oppen(conn, epost, tid, f["handling_id"]):
        return None
    return f


def _bild_typ(mime):
    return {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpeg", "image/gif": "gif",
            "image/webp": "webp"}.get(mime or "")


def _antal_sidor(data, mime):
    """Antalet sidor som går att visa som bilder, 0 om filen inte går att visa så."""
    typ = _bild_typ(mime)
    if not typ:
        return 0
    import pymupdf
    try:
        with pymupdf.open(stream=data, filetype=typ) as doc:
            return doc.page_count
    except Exception:
        return 0


def sida_som_bild(data, mime, n):
    """Sidan n (från 1) som PNG i 150 dpi, högst 3000 punkter på längsta sidan. None om den inte finns."""
    typ = _bild_typ(mime)
    if not typ:
        return None
    import pymupdf
    try:
        with pymupdf.open(stream=data, filetype=typ) as doc:
            if not 1 <= n <= doc.page_count:
                return None
            sida = doc[n - 1]
            faktor = min(150 / 72, 3000 / max(sida.rect.width, sida.rect.height, 1))
            return sida.get_pixmap(matrix=pymupdf.Matrix(faktor, faktor)).tobytes("png")
    except Exception:
        return None


def oppnad(conn, tid, handling_id):
    """Personen visar handlingen. Loggas utan namn och adress (TJ8)."""
    from .db import logg
    with conn:
        conn.execute("UPDATE tjanstebegaran_handling SET oppnad_at = COALESCE(oppnad_at, ?) "
                     "WHERE tjanstebegaran_id = ? AND handling_id = ?", (_tid(), tid, handling_id))
        logg(conn, "SYSTEM", "TJANST_OPPNAD", "tjanstebegaran", tid, kanal="WEBB",
             efter=json.dumps({"handling_id": handling_id}))


def _dold_for_eht(conn, arende_nr):
    """Sant bara när begäran uttryckligen pekar på ett befintligt icke-elevärende med noll handlingar som EHT får se."""
    if not arende_nr:
        return False
    from .service import ELEVARENDE_TYPER
    a = conn.execute("SELECT id, typ FROM arende WHERE arende_nr = ?", (arende_nr,)).fetchone()
    if not a or a["typ"] in ELEVARENDE_TYPER:
        return False
    rader_h = conn.execute(
        "SELECT sekretess_lagrum, process_kod FROM handling WHERE arende_id = ? "
        "AND gallrad_at IS NULL AND makulerad_at IS NULL", (a["id"],)).fetchall()
    return not any(eht_far_se(a["typ"], h["sekretess_lagrum"], h["process_kod"]) for h in rader_h)


def lista(conn, roll=None):
    """/tjanst (TJ8): alla begäranden, det som har lämnats ut och när det visades."""
    ut = []
    for t in conn.execute("SELECT * FROM tjanstebegaran ORDER BY id DESC LIMIT 200"):
        t = dict(t)
        if roll == "EHT" and _dold_for_eht(conn, t["arende_nr"]):
            continue
        hs = rader(conn, t["id"])
        ut.append({**t, "status_text": STATUS_TEXT[t["status"]], "handlingar": hs,
                   "oppnade": [h for h in hs if h["oppnad_at"]]})
    return ut


def att_gora(conn, roll=None):
    """Begäranden som väntar på svar: under Väntar på dig hos alla tre (TJ4) och under Allt som pågår."""
    if roll is not None and roll not in ROLLER:
        return []
    ut = []
    for r in conn.execute(
            "SELECT t.id, t.epost, t.uppdrag, t.vad, t.arende_nr, t.skapad_at, "
            "a.klar_at AS ai_klar, a.avsla AS ai_avsla, a.fel AS ai_fel, "
            "(SELECT COUNT(*) FROM tjanstebegaran_urval u WHERE u.tjanstebegaran_id = t.id AND u.ai_lamna = 1) AS ai_antal "
            "FROM tjanstebegaran t LEFT JOIN tjanstebegaran_ai a ON a.tjanstebegaran_id = t.id "
            "WHERE t.status IN ('NY', 'ELEVHALSAN') ORDER BY t.id"):
        d = dict(r)
        if roll == "EHT" and _dold_for_eht(conn, d["arende_nr"]):
            continue
        d["uppdrag_text"] = UPPDRAG.get(d["uppdrag"], "")
        ut.append(d)
    return ut


def rensa(conn):
    """Begäranden ett år efter beslutet (TJ3). Loggen finns kvar."""
    gräns = _tid(_nu() - timedelta(days=SPARAS_DAGAR))
    with conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM tjanstebegaran WHERE COALESCE(beslut_at, skapad_at) < ?", (gräns,))]
        for tid in ids:
            for tabell in ("tjanstebegaran_handling", "tjanstebegaran_urval", "tjanstebegaran_ai"):
                conn.execute(f"DELETE FROM {tabell} WHERE tjanstebegaran_id = ?", (tid,))
            conn.execute("DELETE FROM tjanstebegaran WHERE id = ?", (tid,))
    return len(ids)


# AI-förslag och urval (TJ13–TJ19, användaren 2026-11-20). AI-stödet skriver bara ett förslag; det lämnar aldrig ut.
MAX_KANDIDATER = 30
MAX_TRAFFAR = 20
SPARRAD_SKAL = "Markerad 25 kap. OSL. Lämnas inte ut här."


def _niva_for(conn, hid):
    """Handlingens nivå, eller None om den inte finns eller är gallrad eller makulerad."""
    h = conn.execute("SELECT h.sekretess_lagrum, a.typ FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                     "WHERE h.id = ? AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL", (hid,)).fetchone()
    return niva(h["sekretess_lagrum"], h["typ"]) if h else None


def vantar_pa_ai(conn):
    """Begäranden som väntar och som AI-stödet inte har gått igenom (TJ13, TJ20). Vad, varför, uppdraget och
    ärendenumret. Aldrig e-postadressen. Kandidaterna tar verktyget tjanst_kandidater fram, efter namnen."""
    return [{"id": t["id"], "uppdrag": UPPDRAG.get(t["uppdrag"], t["uppdrag"]), "vad": t["vad"], "varfor": t["varfor"],
             "arende_nr": t["arende_nr"] or ""}
            for t in conn.execute("SELECT id, uppdrag, vad, varfor, arende_nr FROM tjanstebegaran WHERE status IN "
                                  "('NY', 'ELEVHALSAN') AND id NOT IN (SELECT tjanstebegaran_id FROM tjanstebegaran_ai) "
                                  "ORDER BY id LIMIT 5")]


def ai_klar(conn, tid, sokord=None, val=None, fel=None, personer=None, kommentar=None, avsla=False):
    """AI-stödets förslag (TJ14, TJ25): en gång per begäran, bara medan den väntar. val: [{handling_id, lamna, skal}].
    kommentar: AI-stödets korta kommentar till den som prövar (TJ28). avsla: AI-stödet föreslår nej; då kryssas inget
    i (TJ29).
    Servern tar fram kandidaterna igen med samma underlag (personer, sokord) och prövar svaret: ett id som inte är en
    kandidat hoppas över; ANNAN och OSAKER blir aldrig lämna ut (TJ23); en spärrad föreslås aldrig. Alla kandidater
    hamnar i urvalet, så att den som prövar ser också det som inte föreslås. Det en människa redan har valt skrivs inte
    över. Returnerar antalet rader i förslaget."""
    from .db import logg
    t = hamta(conn, tid)
    if not t:
        raise LookupError("Begäran finns inte.")
    if t["status"] not in VANTAR or conn.execute("SELECT 1 FROM tjanstebegaran_ai WHERE tjanstebegaran_id = ?",
                                                 (tid,)).fetchone():
        return 0
    k = kandidater(conn, tid, personer, sokord) if not fel else {"kandidater": [], "notering": ""}
    svar = {}
    for v in (val or [])[:MAX_KANDIDATER]:
        try:
            svar.setdefault(int(v.get("handling_id")), v)
        except (TypeError, ValueError, AttributeError):
            continue
    nu, lamna_ids = _tid(), []
    with conn:
        kommentar = " ".join(str(kommentar or "").split())[:500] or None
        avsla = bool(avsla) and not fel
        conn.execute("INSERT INTO tjanstebegaran_ai (tjanstebegaran_id, klar_at, sokord, fel, notering, kommentar, avsla) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (tid, nu, json.dumps([str(s)[:100] for s in (sokord or [])][:10], ensure_ascii=False),
                      str(fel)[:500] if fel else None, k["notering"][:1000] or None, kommentar, int(avsla)))
        for c in k["kandidater"]:
            hid, v = c["id"], svar.get(c["id"])
            if c["sparrad"]:
                lamna, skal = False, SPARRAD_SKAL
            elif c["styrka"] in (ANNAN, OSAKER):
                lamna, skal = False, c["koppling"]
            elif v is None:
                lamna, skal = False, "AI-stödet bedömde inte handlingen."
            else:
                lamna, skal = bool(v.get("lamna")) and not avsla, " ".join(str(v.get("skal") or "").split())[:300]
            if conn.execute("SELECT 1 FROM tjanstebegaran_urval WHERE tjanstebegaran_id = ? AND handling_id = ?",
                            (tid, hid)).fetchone():
                conn.execute("UPDATE tjanstebegaran_urval SET ai_lamna = ?, ai_skal = ? WHERE tjanstebegaran_id = ? "
                             "AND handling_id = ?", (int(lamna), skal, tid, hid))
            else:
                conn.execute("INSERT INTO tjanstebegaran_urval (tjanstebegaran_id, handling_id, kalla, ai_lamna, ai_skal, "
                             "vald, andrad_at) VALUES (?, ?, 'AI', ?, ?, ?, ?)", (tid, hid, int(lamna), skal, int(lamna), nu))
            if lamna:
                lamna_ids.append(hid)
        logg(conn, "AI", "TJANST_AI_FORSLAG", "tjanstebegaran", tid, kanal="MCP", aktor_id="AI",
             efter=json.dumps({"handlingar": sorted(c["id"] for c in k["kandidater"]), "lamna": lamna_ids, "fel": bool(fel),
                              "avsla": avsla}))
    return len(k["kandidater"])


def ai_lage(conn, tid):
    """{klar_at, fel, notering, kommentar, avsla} när AI-stödet har gått igenom begäran, annars None (TJ18, TJ28)."""
    r = conn.execute("SELECT klar_at, fel, notering, kommentar, avsla FROM tjanstebegaran_ai WHERE tjanstebegaran_id = ?", (tid,)).fetchone()
    return dict(r) if r else None


def urval(conn, tid, roll=None):
    """Urvalet på /tjanst/{id} (TJ15), i en fast ordning: förslaget först, sedan det som lagts till."""
    ut = []
    for r in conn.execute(
            "SELECT u.*, h.lopnr, h.beskrivning, h.sekretess_lagrum, h.process_kod, COALESCE(h.inkom_at, h.upprattad_at) AS datum, "
            "a.arende_nr, a.typ FROM tjanstebegaran_urval u JOIN handling h ON h.id = u.handling_id LEFT JOIN arende a "
            "ON a.id = h.arende_id WHERE u.tjanstebegaran_id = ? AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
            "AND h.begransad_at IS NULL "
            "ORDER BY u.kalla = 'MANNISKA', COALESCE(u.ai_lamna, 0) DESC, h.id", (tid,)):
        r = dict(r)
        if roll == "EHT" and not eht_far_se(r["typ"], r["sekretess_lagrum"], r["process_kod"]):
            continue
        n = niva(r["sekretess_lagrum"], r["typ"])
        ut.append({**r, "niva": n, "niva_namn": NIVA_NAMN[n], "niva_om": NIVA_OM[n], "datum": (r["datum"] or "")[:10],
                   "filer": visningsfiler(conn, r["handling_id"])})
    return ut


def _maste_vanta(conn, tid):
    t = hamta(conn, tid)
    if not t:
        raise LookupError("Begäran finns inte.")
    if t["status"] not in VANTAR:
        raise RuntimeError("Begäran är redan prövad.")


def _kontrollera_handling(conn, hid, roll=None):
    """Kontrollera att handlingen finns, inte är begränsad/spärrad och är tillåten för rollen."""
    h = conn.execute(
        "SELECT h.id, h.sekretess_lagrum, h.process_kod, h.begransad_at, a.typ FROM handling h "
        "LEFT JOIN arende a ON a.id = h.arende_id "
        "WHERE h.id = ? AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL",
        (hid,),
    ).fetchone()
    if not h:
        raise ValueError("Handlingen finns inte.", "handling_id")
    if h["begransad_at"] is not None:
        raise ValueError(BEGRANSAD_FEL, "handling_id")
    if roll == "EHT" and not eht_far_se(h["typ"], h["sekretess_lagrum"], h["process_kod"]):
        raise PermissionError(EHT_BEHORIGHET_FEL)
    if niva(h["sekretess_lagrum"], h["typ"]) == SPARRAD:
        raise ValueError(SPARRAD_FEL, "handling_id")


def lagg_till(conn, tid, ids, roll=None):
    """Lägg till handlingar från sökningen i urvalet, ikryssade (TJ16). ValueError(text, falt) för okänd/spärrad/begränsad."""
    _maste_vanta(conn, tid)
    if not ids:
        raise ValueError("Kryssa i de handlingar som ska läggas till.", "handling_id")
    for hid in ids:
        _kontrollera_handling(conn, hid, roll=roll)
    nu = _tid()
    with conn:
        for hid in ids:
            conn.execute("INSERT INTO tjanstebegaran_urval (tjanstebegaran_id, handling_id, kalla, vald, andrad_at) "
                         "VALUES (?, ?, 'MANNISKA', 1, ?) ON CONFLICT (tjanstebegaran_id, handling_id) DO UPDATE SET "
                         "vald = 1, andrad_at = excluded.andrad_at", (tid, hid, nu))
    return len(ids)


def markera(conn, tid, hid, vald, roll=None):
    """Kryssa i eller ur en handling i urvalet (TJ15). Ett utkast, inget beslut: loggas inte (TJ19)."""
    _maste_vanta(conn, tid)
    if not conn.execute("SELECT 1 FROM tjanstebegaran_urval WHERE tjanstebegaran_id = ? AND handling_id = ?",
                        (tid, hid)).fetchone():
        raise LookupError("Handlingen finns inte i urvalet.")
    if vald:
        _kontrollera_handling(conn, hid, roll=roll)
    elif roll == "EHT":
        h = conn.execute(
            "SELECT h.sekretess_lagrum, h.process_kod, a.typ FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = ?",
            (hid,),
        ).fetchone()
        if not h or not eht_far_se(h["typ"], h["sekretess_lagrum"], h["process_kod"]):
            raise PermissionError(EHT_BEHORIGHET_FEL)
    with conn:
        conn.execute("UPDATE tjanstebegaran_urval SET vald = ?, andrad_at = ? WHERE tjanstebegaran_id = ? AND handling_id = ?",
                     (int(bool(vald)), _tid(), tid, hid))


def _traff_rad(conn, r):
    n = niva(r["sekretess_lagrum"], r["arende_typ"])
    return {"id": r["id"], "lopnr": r["lopnr"], "beskrivning": r["beskrivning"], "datum": (r["datum"] or "")[:10],
            "arende_nr": r["arende_nr"], "niva": n, "niva_namn": NIVA_NAMN[n], "niva_om": NIVA_OM[n],
            "filer": visningsfiler(conn, r["id"])}


def handlingar_utan_arende(conn, roll=None):
    """Fristående handlingar som inte hör till något ärende, nyast först (användaren 2026-11-21)."""
    rader_ = conn.execute(
        "SELECT h.id, h.lopnr, h.beskrivning, h.sekretess_lagrum, h.process_kod, COALESCE(h.inkom_at, h.upprattad_at) AS datum, "
        "NULL AS arende_nr, NULL AS arende_typ FROM handling h "
        "WHERE h.arende_id IS NULL AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND h.begransad_at IS NULL "
        "ORDER BY h.id DESC LIMIT ?", (MAX_TRAFFAR * (4 if roll == "EHT" else 1),))
    ut = []
    for r in rader_:
        d = dict(r)
        if roll == "EHT" and not eht_far_se(None, d["sekretess_lagrum"], d["process_kod"]):
            continue
        ut.append(_traff_rad(conn, d))
        if len(ut) >= MAX_TRAFFAR:
            break
    return ut


def sok(conn, q, utan_arende=False, roll=None):
    """Diariets vanliga sökning (TJ16): för EHT avgränsad till elevärenden och elevhälsans sekretess (alternativ A)."""
    q = " ".join(str(q or "").split())[:200]
    if not q:
        return handlingar_utan_arende(conn, roll=roll) if utan_arende else []
    from .service import handling_for_diarienummer
    hid = handling_for_diarienummer(conn, q)
    if hid:
        r = conn.execute(
            "SELECT h.id, h.lopnr, h.beskrivning, h.sekretess_lagrum, h.process_kod, COALESCE(h.inkom_at, h.upprattad_at) AS datum, "
            "a.arende_nr, a.typ AS arende_typ FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
            "WHERE h.id = ? AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND h.begransad_at IS NULL", (hid,)).fetchone()
        if r and (not utan_arende or r["arende_nr"] is None):
            if roll == "EHT" and not eht_far_se(r["arende_typ"], r["sekretess_lagrum"], r["process_kod"]):
                return []
            return [_traff_rad(conn, dict(r))]
        return []
    if ARENDE_NR.fullmatch(q):
        return [] if utan_arende else handlingar_i(conn, q, roll=roll)[1]
    from .soklista import sok_lista
    ut = []
    begr_ids = {x[0] for x in conn.execute("SELECT id FROM handling WHERE begransad_at IS NOT NULL")}
    for r in sok_lista(conn, {"q": q}, per_sida=MAX_TRAFFAR * (4 if (utan_arende or roll == "EHT") else 1))["rader"]:
        if r.get("makulerad_at") or r["id"] in begr_ids:
            continue
        if utan_arende and r["arende_nr"]:
            continue
        if roll == "EHT" and not eht_far_se(r.get("arende_typ"), r.get("sekretess_lagrum"), r.get("process_kod")):
            continue
        ut.append(_traff_rad(conn, r))
        if len(ut) >= MAX_TRAFFAR:
            break
    return ut


# Kandidaterna utgår från eleven (TJ20–TJ26, användaren 2026-11-20 kväll: "inte hade något med Elsa att göra").
STARK, AMNE, ANNAN, OSAKER = "STARK", "AMNE", "ANNAN", "OSAKER"
TEXT_MAX = 6000   # tecken per handling som AI-stödet läser; agenten kortar mer när kandidaterna är många   # ANNAN och OSAKER föreslås aldrig (TJ23)
KLASS_RE = re.compile(r"(?<![\w-])(\d{1,2} ?[A-ZÅÄÖ])(?![\w-])")
ORD_RE = re.compile(r"[A-Za-zÅÄÖåäöÉéÜü]+(?:-[A-Za-zÅÄÖåäöÉéÜü]+)*")
# Förnamn som också är vanliga ord. Utan stor bokstav räknas de inte som namn när servern själv letar (TJ20).
VANLIGA_ORD = {"maj", "juni", "liv", "saga", "vide", "vilda", "gry", "frank", "hugo", "ture", "ylva", "noah", "kron",
               "malm", "berg", "nord", "sund", "thor", "west", "wahl", "dahl", "falk", "palm", "vik", "holm", "lind",
               "ek", "asp", "strand", "vinter", "alm", "fält", "borg"}


def _cf(s):
    return " ".join(str(s or "").split()).casefold()


def _klass(s):
    return _cf(s).replace(" ", "")


def _elever(conn):
    """Eleverna i skolregistret, med förnamnens första ord och efternamnens ord, för att känna igen dem i text."""
    ut = []
    for p in conn.execute("SELECT id, namn, fornamn, efternamn, klass FROM person WHERE typ = 'ELEV'"):
        fn = _cf(p["fornamn"] or (p["namn"] or "").split(" ")[0]).split(" ")
        en = _cf(p["efternamn"] or " ".join((p["namn"] or "").split(" ")[1:])).split(" ")
        if fn and fn[0]:
            ut.append({"id": p["id"], "namn": p["namn"], "klass": p["klass"] or "", "fornamn": fn[0],
                       "fornamn_alla": [x for x in fn if x], "efternamn": [x for x in en if x]})
    return ut


def _mentorns_elever(conn, epost):
    p = conn.execute("SELECT id FROM person WHERE lower(epost) = ?", (str(epost or "").lower(),)).fetchone()
    return {r[0] for r in conn.execute("SELECT elev_id FROM person_mentor WHERE mentor_id = ?", (p[0],))} if p else set()


def _namn_i_text(text, elever):
    """Elevernas förnamn som står i texten (TJ20): ett vanligt ord räknas bara med stor bokstav."""
    ord_ = ORD_RE.findall(str(text or ""))
    sma = {o.casefold() for o in ord_}
    stora = {o.casefold() for o in ord_ if o[:1].isupper()}
    ut = []
    for e in elever:
        fn = e["fornamn"]
        if fn in (stora if fn in VANLIGA_ORD else sma):
            efter = [x for x in e["efternamn"] if x in sma]
            ut.append(fn.capitalize() + (" " + " ".join(x.capitalize() for x in efter) if efter else ""))
    return sorted(set(ut))


def _losa(conn, personer, text, epost):
    """Namnen i begäran som elever (TJ21). Returnerar (elever, noteringar, olösta namn)."""
    elever = _elever(conn)
    namn = [(str(p.get("namn") or "").strip(), str(p.get("klass") or "").strip()) for p in (personer or [])
            if isinstance(p, dict) and str(p.get("namn") or "").strip()]
    sedda = {_cf(n).split(" ")[0] for n, _ in namn}
    namn += [(n, "") for n in _namn_i_text(text, elever) if _cf(n).split(" ")[0] not in sedda]
    klass_i_text = {_klass(k) for k in KLASS_RE.findall(str(text or ""))}
    mina = _mentorns_elever(conn, epost)
    valda, noter, olosta = {}, [], []
    for n, k in namn[:5]:
        delar = _cf(n).split(" ")
        fn, en = delar[0], delar[1:]
        traff = [e for e in elever if (e["fornamn"] == fn or fn in e["fornamn_alla"])
                 and all(any(x == y or y.startswith(x) for y in e["efternamn"] + e["fornamn_alla"]) for x in en)]
        if k:
            kl = {_klass(k)}
        else:
            # En klass vid namnet i begäran ("Oskar i 6C") gäller; annars en klass någon annanstans i texten som en av
            # eleverna med namnet går i.
            vid = [_narmaste_klass(text, m.start(), m.end()) for m in
                   re.finditer(r"(?<![\wåäöÅÄÖ])" + re.escape(fn) + r"(?![\wåäöÅÄÖ])", str(text or ""), re.I)]
            vid = [x for x in vid if x]
            kl = {vid[0]} if vid else {x for x in klass_i_text if any(_klass(e["klass"]) == x for e in traff)}
        if kl:
            med_klass = [e for e in traff if _klass(e["klass"]) in kl]
            if not med_klass and traff:
                noter.append(f"Ingen elev som heter {n} går i {', '.join(sorted(kl)).upper()} enligt skolregistret.")
            traff = med_klass
        mentor = bool(mina & {e["id"] for e in traff})
        if mentor:
            traff = [e for e in traff if e["id"] in mina]
        # TJ27 (användaren 2026-11-21): bara ett förnamn, ingen klass och inte mentorns elev: begäran säger inte vilken,
        # så förslaget gäller alla med namnet på skolan, också de som bara nämns i handlingarna.
        bred = not en and not kl and not mentor
        if not traff:
            olosta.append({"namn": n, "klass": k or (sorted(kl)[0].upper() if kl else ""), "noterad": bool(kl),
                           "bred": bred})
            continue
        if len(traff) > 1:
            noter.append(f"Flera elever heter {n}: " + ", ".join(f"{e['namn']} ({e['klass']})" for e in traff)
                         + ". Förslaget gäller alla. Fråga personen vilken elev det gäller.")
        for e in traff:
            valda[e["id"]] = {**e, "bred": bred}
    return list(valda.values()), noter, olosta


def _forekomster(text, e):
    """Hur texten nämner eleven: HELT (för- och efternamn), SAMMA (förnamnet med elevens klass), ANNAN (förnamnet med
    en annan klass) eller BARA (förnamnet utan klass). Med ett utdrag runt det första."""
    t = str(text or "")
    ut = []
    for m in re.finditer(r"(?<![\wåäöÅÄÖ])" + re.escape(e["fornamn"]) + r"(?![\wåäöÅÄÖ])", t, re.I):
        efter = _cf(t[m.end():m.end() + 40]).split(" ")[:3]
        efter = [re.sub(r"\W", "", x) for x in efter]
        if e["efternamn"] and any(x and x in e["efternamn"] for x in efter):
            ut.append(("HELT", m.start()))
            continue
        kl = _narmaste_klass(t, m.start(), m.end())
        if kl:
            ut.append(("SAMMA" if _klass(e["klass"]) == kl else "ANNAN", m.start()))
        else:
            ut.append(("BARA", m.start()))
    return ut


def _narmaste_klass(t, start, slut, n=30):
    """Klassen närmast ett namn i texten ("Wilma, 9B", "Elsa i 4B", "4B, Elsa"), eller None. Den närmaste gäller:
    "Wilma, 9B. Sekreterare: Ella, 8A" är Wilma i 9B."""
    bast = None
    for m in KLASS_RE.finditer(t, max(0, start - n), min(len(t), slut + n)):
        avst = start - m.end() if m.end() <= start else m.start() - slut
        if avst >= 0 and (bast is None or avst < bast[0]):
            bast = (avst, _klass(m.group(1)))
    return bast[1] if bast else None


def _utdrag(text, pos, n=160):
    t = " ".join(str(text or "")[max(0, pos - n):pos + n].split())
    return ("…" if pos > n else "") + t + "…"


def _handling_rad(conn, hid):
    return conn.execute(
        "SELECT h.id, h.lopnr, h.beskrivning, h.sekretess_lagrum, COALESCE(h.inkom_at, h.upprattad_at) AS datum, "
        "a.arende_nr, a.rubrik AS arende_rubrik, a.typ, a.status AS arende_status, f.extraherad_text AS text FROM handling h "
        "LEFT JOIN arende a ON a.id = h.arende_id LEFT JOIN fts_handling f ON f.rowid = h.id "
        "WHERE h.id = ? AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL", (hid,)).fetchone()


def kandidater(conn, tid, personer=None, sokord=None):
    """Kandidaterna för AI-stödets förslag (TJ20–TJ24): {elever, notering, kandidater}. Varje kandidat har styrka
    (STARK: gäller eleven eller ärendet säkert; AMNE: en träff utan elev; ANNAN och OSAKER: föreslås aldrig), koppling
    (varför den är med, utan namn på andra elever) och ett utdrag ur texten. Samma svar varje gång för samma underlag,
    så att ai_klar kan pröva modellens svar mot det."""
    from .service import begransade
    t = hamta(conn, tid)
    if not t:
        raise LookupError("Begäran finns inte.")
    text = f"{t['vad']}\n{t['varfor']}"
    elever, noter, olosta = _losa(conn, personer, text, t["epost"])
    begr = begransade(conn)
    kand, bredd = {}, {}

    def lagg(hid, styrka, koppling, utdrag=""):
        if hid in begr:
            return
        rang = {STARK: 0, AMNE: 1, OSAKER: 2, ANNAN: 3}
        if hid in kand and rang[kand[hid]["styrka"]] <= rang[styrka]:
            return
        h = _handling_rad(conn, hid)
        if not h:
            return
        n = niva(h["sekretess_lagrum"], h["typ"])
        sparrad = n == SPARRAD
        # 25 kap. OSL (medicinsk elevhälsa) skickas aldrig som utdrag eller text till AI-stödet / MCP.
        kand[hid] = {"id": hid, "lopnr": h["lopnr"], "beskrivning": h["beskrivning"] or "", "datum": (h["datum"] or "")[:10],
                     "arende_nr": h["arende_nr"] or "", "arende_rubrik": h["arende_rubrik"] or "", "niva": NIVA_NAMN[n],
                     "sparrad": sparrad, "styrka": styrka, "koppling": koppling,
                     "utdrag": "" if sparrad else (utdrag or _utdrag(h["text"], 0, 150)),
                     # Hela texten, så att AI-stödet läser handlingen innan det föreslår den (användaren 2026-11-20).
                     "text": "" if sparrad else " ".join(str(h["text"] or "").split())[:TEXT_MAX],
                     "arende_typ": h["typ"] or "", "arende_status": h["arende_status"] or ""}

    if t["arende_nr"]:
        for h in handlingar_i(conn, t["arende_nr"])[1]:
            lagg(h["id"], STARK, f"I ärendet {t['arende_nr']}, som personen angav.")
    for e in elever:
        arenden = conn.execute(
            "SELECT DISTINCT a.id, a.arende_nr, a.rubrik FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id "
            "WHERE d.person_id = ? OR (d.person_id IS NULL AND lower(d.namn) = ?)", (e["id"], _cf(e["namn"]))).fetchall()
        for a in arenden:
            # Också det som är länkat in i ärendet (handling_lank: anmälan som gäller hela händelsen).
            for h in conn.execute("SELECT id FROM handling WHERE arende_id = ? UNION SELECT handling_id FROM handling_lank "
                                  "WHERE arende_id = ?", (a["id"], a["id"])):
                lagg(h["id"], STARK, f"{e['namn']} ({e['klass']}) är med i ärendet {a['arende_nr']}, {a['rubrik']}.")
        try:
            traffar = [r[0] for r in conn.execute("SELECT rowid FROM fts_handling WHERE fts_handling MATCH ? LIMIT 200",
                                                  (f'"{e["fornamn"]}"',))]
        except Exception:
            traffar = []
        for hid in traffar:
            h = _handling_rad(conn, hid)
            if not h:
                continue
            fk = _forekomster(f"{h['beskrivning'] or ''}\n{h['text'] or ''}", e)
            sakra = [p for s, p in fk if s in ("HELT", "SAMMA")]
            alla = f"{h['beskrivning'] or ''}\n{h['text'] or ''}"
            fn_ = e["fornamn"].capitalize()
            if sakra:
                lagg(hid, STARK, f"Texten nämner {e['namn']} ({e['klass']}).", _utdrag(alla, sakra[0]))
            elif fk and e.get("bred"):
                # TJ27: begäran säger inte vilken, så också en annan med förnamnet är med.
                andra = sorted({_narmaste_klass(alla, p, p + len(fn_)) or "" for s, p in fk if s == "ANNAN"} - {""})
                for x in andra:
                    bredd.setdefault(fn_, set()).add(x.upper())
                vem = f"en elev som heter {fn_} i {', '.join(x.upper() for x in andra)}" if andra else f"förnamnet {fn_}"
                lagg(hid, STARK, f"Texten nämner {vem}. Begäran säger inte vilken {fn_}.", _utdrag(alla, fk[0][1]))
            elif fk and all(s == "ANNAN" for s, _ in fk):
                lagg(hid, ANNAN, f"Texten nämner en annan elev med förnamnet {e['fornamn'].capitalize()}, i en annan "
                                 f"klass än {e['klass']}. Lämnas inte ut.", _utdrag(alla, fk[0][1]))
            elif fk:
                lagg(hid, OSAKER, f"Texten nämner förnamnet {e['fornamn'].capitalize()} men inte vilken elev. "
                                  "Kontrollera innan du kryssar i.", _utdrag(alla, fk[0][1]))
    for o in olosta:
        # Ett namn som inte finns i skolregistret (TJ21): bara handlingar som nämner namnet. Med klass i begäran och
        # samma klass i texten gäller de eleven; annars föreslås de inte.
        n, delar = o["namn"], _cf(o["namn"]).split(" ")
        if not o["noterad"]:
            noter.append(f"Det finns ingen elev som heter {n} i skolregistret.")
        p = {"fornamn": delar[0], "efternamn": delar[1:], "klass": o["klass"], "namn": n}
        try:
            traffar = [r[0] for r in conn.execute("SELECT rowid FROM fts_handling WHERE fts_handling MATCH ? LIMIT 50",
                                                  ('"' + delar[0].replace('"', "") + '"',))]
        except Exception:
            traffar = []
        for hid in traffar:
            h = _handling_rad(conn, hid)
            if not h:
                continue
            alla = f"{h['beskrivning'] or ''}\n{h['text'] or ''}"
            fk = _forekomster(alla, p)
            sakra = [q for s, q in fk if s == "SAMMA" or (s == "HELT" and p["efternamn"])]
            if sakra and o["klass"]:
                lagg(hid, STARK, f"Texten nämner {n} i {o['klass']}. Eleven finns inte i skolregistret.", _utdrag(alla, sakra[0]))
            elif fk and o.get("bred"):
                lagg(hid, STARK, f"Texten nämner {n.split(' ')[0].capitalize()}. Begäran säger inte vilken; eleven finns "
                                 "inte i skolregistret.", _utdrag(alla, fk[0][1]))
            elif fk:
                lagg(hid, OSAKER, f"Texten nämner {n.split(' ')[0].capitalize()}, men det går inte att se vilken elev. "
                                  "Kontrollera innan du kryssar i.", _utdrag(alla, fk[0][1]))
    if not elever and not olosta and not t["arende_nr"]:
        # Ingen elev och inget ärende (TJ24): AI-stödets sökord, med diariets vanliga sökning.
        from .soklista import sok_lista
        for s in [str(x) for x in (sokord or []) if str(x).strip()][:5]:
            try:
                rader = sok_lista(conn, {"q": s}, per_sida=10)["rader"]
            except Exception:
                continue
            for r in rader:
                if len(kand) >= MAX_KANDIDATER:
                    break
                lagg(r["id"], AMNE, f"Träff på sökordet {s}.")
    galler = [f"{e['namn']} ({e['klass']})" for e in elever if not e.get("bred")]
    for fn_ in sorted({e["fornamn"].capitalize() for e in elever if e.get("bred")}):
        vilka = [f"{e['namn']} ({e['klass']})" for e in elever if e.get("bred") and e["fornamn"].capitalize() == fn_]
        vilka += [f"en {fn_} i {x} (finns inte i skolregistret)" for x in sorted(bredd.get(fn_, ()))]
        if len(vilka) > 1:
            noter.append(f"Begäran säger inte vilken {fn_}. Förslaget gäller alla som heter {fn_}: {', '.join(vilka)}. "
                         "Fråga personen om det gäller en av dem.")
            galler.append(f"alla som heter {fn_}, eftersom begäran inte säger vilken: {', '.join(vilka)}")
        else:
            galler += vilka
    if (elever or olosta) and not [k for k in kand.values() if k["styrka"] == STARK]:
        namn_ = list(dict.fromkeys([e["namn"] for e in elever] or [o["namn"] for o in olosta]))
        noter.append("Inga handlingar gäller säkert " + " eller ".join(namn_) + ".")
    ordning = {STARK: 0, AMNE: 1, OSAKER: 2, ANNAN: 3}
    lista = sorted(kand.values(), key=lambda k: (ordning[k["styrka"]], k["arende_nr"] == "", k["arende_nr"], k["id"]))
    return {"elever": [{"namn": e["namn"], "klass": e["klass"]} for e in elever], "notering": " ".join(noter),
            "galler": galler,  # vem förslaget gäller, för modellen (TJ27)
            "kandidater": lista[:MAX_KANDIDATER]}
