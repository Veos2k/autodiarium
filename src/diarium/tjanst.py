"""Uppgifter ur diariet för arbetet: tjänstebegäran (TJ1–TJ12, docs/plan/2026-11-19_tjanstebehov.md).

En anställd som behöver uppgifter för sitt arbete gör ingen begäran enligt TF (prop. 1948:230 s. 122 f., JO 9586-2020).
Inom huvudmannen delas uppgifter i den utsträckning som är normalt och behövligt för arbetet (prop. 1988/89:67), och
bara den som behöver dem får dem (GDPR art. 5.1 c och 32). Personen ber om det på Lämna in, bakom porten. Registratorn,
rektorn eller elevhälsan prövar och lämnar ut i ett steg (beslut av användaren 2026-11-20: det ska gå snabbt). Den som
beslutar intygar behovet för allt som inte är öppet. En handling markerad 25 kap. OSL lämnas aldrig ut härifrån.
Det som lämnas ut visas bara i systemet, som bilder av sidorna, i 7 dagar: ingen nedladdning (beslut av användaren
2026-11-20, GDPR: en nedladdad fil kan synkas till en molntjänst). Varje beslut, läsning och visning loggas, utan namn
och adress. Juridiken med källor: docs/juridik/intern_atkomst.md."""
import json
import re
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
UPPDRAG = {"MENTOR": "Mentor till eleven", "UNDERVISAR": "Undervisar eleven", "UTREDER": "Utreder en kränkning",
           "ELEVHALSAN": "Arbetar i elevhälsan", "LEDNING": "Rektor eller ledningen", "ANNAT": "Något annat"}
STATUS_TEXT = {"NY": "Väntar på svar", "ELEVHALSAN": "Väntar på svar", "KLAR": "Klar", "AVSLAGEN": "Nej"}
OPPEN_DAGAR = 7         # beslut av användaren 2026-11-20 (TJ7)
SPARAS_DAGAR = 365      # förslag (TJ3)
PER_DYGN = 10           # TJ2
MAX_TEXT = 2000
SPARRAD_FEL = "En handling markerad 25 kap. OSL lämnas inte ut här. Ta bort den ur urvalet."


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
    if any(str(x).startswith("OSL 25:") for x in lag):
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
        return v, "Skriv ärendenumret som 2027-0003, eller lämna rutan tom.", "arende_nr"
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


def handlingar_i(conn, arende_nr):
    """Ärendet och dess handlingar med nivå, eller (None, [])."""
    a = conn.execute("SELECT id, arende_nr, rubrik, typ FROM arende WHERE arende_nr = ?", (arende_nr,)).fetchone()
    if not a:
        return None, []
    ut = []
    for h in conn.execute("SELECT id, lopnr, beskrivning, sekretess_lagrum, inkom_at, upprattad_at FROM handling "
                          "WHERE arende_id = ? AND gallrad_at IS NULL ORDER BY id", (a["id"],)):
        n = niva(h["sekretess_lagrum"], a["typ"])
        ut.append({**dict(h), "niva": n, "niva_namn": NIVA_NAMN[n], "niva_om": NIVA_OM[n],
                   "datum": (h["inkom_at"] or h["upprattad_at"] or "")[:10], "filer": visningsfiler(conn, h["id"])})
    return dict(a), ut


def _valda(conn, ids):
    """Handlingarna med sitt ärende och sin nivå. LookupError för en okänd."""
    ut = []
    for hid in ids:
        h = conn.execute("SELECT h.id, h.sekretess_lagrum, a.typ FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                         "WHERE h.id = ? AND h.gallrad_at IS NULL", (hid,)).fetchone()
        if not h:
            raise LookupError("Handlingen finns inte.")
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
    valda = _valda(conn, ids)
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


def fil_att_lasa(conn, tid, fil_id):
    """Filen som den som prövar läser innan beslutet (också elevhälsan, som annars inte ser diariet): bara medan begäran
    väntar på svar. Annars None."""
    return conn.execute(
        "SELECT f.* FROM fil f JOIN handling h ON h.id = f.handling_id JOIN tjanstebegaran t ON t.id = ? "
        "WHERE f.id = ? AND f.roll != 'OCR' AND h.gallrad_at IS NULL AND t.status IN ('NY', 'ELEVHALSAN')",
        (tid, fil_id)).fetchone()


def rader(conn, tid):
    ut = [dict(r) for r in conn.execute(
        "SELECT th.*, h.lopnr, h.beskrivning, a.arende_nr FROM tjanstebegaran_handling th JOIN handling h "
        "ON h.id = th.handling_id LEFT JOIN arende a ON a.id = h.arende_id WHERE th.tjanstebegaran_id = ? ORDER BY h.id",
        (tid,))]
    for r in ut:
        r["filer"] = visningsfiler(conn, r["handling_id"])
    return ut


def mina(conn, epost):
    """Personens begäranden med handlingarna och filerna som går att öppna (TJ7)."""
    nu = _tid()
    ut = []
    for t in conn.execute("SELECT * FROM tjanstebegaran WHERE epost = ? ORDER BY id DESC", (epost,)):
        t = dict(t)
        oppen = bool(t["oppen_till"] and t["oppen_till"] > nu)
        hs = rader(conn, t["id"])
        for h in hs:
            if not (oppen and h["status"] == "UTLAMNAD"):
                h["filer"] = []
        ut.append({**t, "status_text": STATUS_TEXT[t["status"]], "handlingar": hs, "oppen": oppen,
                   "uppdrag_text": UPPDRAG.get(t["uppdrag"], "")})
    return ut


def _oppen(conn, epost, tid, handling_id):
    return conn.execute(
        "SELECT th.handling_id FROM tjanstebegaran_handling th JOIN tjanstebegaran t ON t.id = th.tjanstebegaran_id "
        "WHERE t.id = ? AND th.handling_id = ? AND t.epost = ? AND th.status = 'UTLAMNAD' AND t.oppen_till > ?",
        (tid, handling_id, epost, _tid())).fetchone() is not None


def visning(conn, epost, tid, handling_id):
    """Handlingen med sidorna att visa, om personen har fått den och den fortfarande är öppen; annars None (TJ7).
    En fil som inte går att visa som bild (ett Word-dokument) visas som sin text."""
    if not _oppen(conn, epost, tid, handling_id):
        return None
    h = dict(conn.execute("SELECT h.id, h.lopnr, h.beskrivning, a.arende_nr FROM handling h LEFT JOIN arende a ON "
                          "a.id = h.arende_id WHERE h.id = ?", (handling_id,)).fetchone())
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
        return pymupdf.open(stream=data, filetype=typ).page_count
    except Exception:
        return 0


def sida_som_bild(data, mime, n):
    """Sidan n (från 1) som PNG i 150 dpi, högst 3000 punkter på längsta sidan. None om den inte finns."""
    typ = _bild_typ(mime)
    if not typ:
        return None
    import pymupdf
    try:
        doc = pymupdf.open(stream=data, filetype=typ)
    except Exception:
        return None
    if not 1 <= n <= doc.page_count:
        return None
    sida = doc[n - 1]
    faktor = min(150 / 72, 3000 / max(sida.rect.width, sida.rect.height, 1))
    return sida.get_pixmap(matrix=pymupdf.Matrix(faktor, faktor)).tobytes("png")


def oppnad(conn, tid, handling_id):
    """Personen visar handlingen. Loggas utan namn och adress (TJ8)."""
    from .db import logg
    with conn:
        conn.execute("UPDATE tjanstebegaran_handling SET oppnad_at = COALESCE(oppnad_at, ?) "
                     "WHERE tjanstebegaran_id = ? AND handling_id = ?", (_tid(), tid, handling_id))
        logg(conn, "SYSTEM", "TJANST_OPPNAD", "tjanstebegaran", tid, kanal="WEBB",
             efter=json.dumps({"handling_id": handling_id}))


def lista(conn):
    """/tjanst (TJ8): alla begäranden, det som har lämnats ut och när det visades."""
    ut = []
    for t in conn.execute("SELECT * FROM tjanstebegaran ORDER BY id DESC LIMIT 200"):
        t = dict(t)
        hs = rader(conn, t["id"])
        ut.append({**t, "status_text": STATUS_TEXT[t["status"]], "handlingar": hs,
                   "oppnade": [h for h in hs if h["oppnad_at"]]})
    return ut


def att_gora(conn, roll=None):
    """Begäranden som väntar på svar: under Väntar på dig hos alla tre (TJ4) och under Allt som pågår."""
    if roll is not None and roll not in ROLLER:
        return []
    return [dict(r) for r in conn.execute("SELECT id, uppdrag, vad, skapad_at FROM tjanstebegaran WHERE status IN "
                                          "('NY', 'ELEVHALSAN') ORDER BY id")]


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
    """Begäranden som väntar och som AI-stödet inte har gått igenom (TJ13). Vad, varför, uppdraget och ärendet, och
    ärendets handlingar som kandidater. Aldrig e-postadressen."""
    from .service import begransade
    begr = begransade(conn)
    ut = []
    for t in conn.execute("SELECT id, uppdrag, vad, varfor, arende_nr FROM tjanstebegaran WHERE status IN ('NY', 'ELEVHALSAN') "
                          "AND id NOT IN (SELECT tjanstebegaran_id FROM tjanstebegaran_ai) ORDER BY id LIMIT 5"):
        _, hs = handlingar_i(conn, t["arende_nr"]) if t["arende_nr"] else (None, [])
        kand = [{"id": h["id"], "beskrivning": h["beskrivning"] or "", "datum": h["datum"], "niva": h["niva_namn"]}
                for h in hs if h["niva"] != SPARRAD and h["id"] not in begr]
        ut.append({"id": t["id"], "uppdrag": UPPDRAG.get(t["uppdrag"], t["uppdrag"]), "vad": t["vad"],
                   "varfor": t["varfor"], "arende_nr": t["arende_nr"] or "", "kandidater": kand[:MAX_KANDIDATER]})
    return ut


def ai_klar(conn, tid, sokord=None, val=None, fel=None):
    """AI-stödets förslag (TJ14): en gång per begäran, bara medan den väntar. val: [{handling_id, lamna, skal}].
    Ett påhittat id, en gallrad handling och en med begränsad behandling hoppas över; en spärrad föreslås aldrig.
    Det en människa redan har valt skrivs inte över. Returnerar antalet rader i förslaget."""
    from .db import logg
    from .service import begransade
    t = hamta(conn, tid)
    if not t:
        raise LookupError("Begäran finns inte.")
    if t["status"] not in VANTAR or conn.execute("SELECT 1 FROM tjanstebegaran_ai WHERE tjanstebegaran_id = ?",
                                                 (tid,)).fetchone():
        return 0
    begr, nu, sedda, lamna_ids = begransade(conn), _tid(), set(), []
    with conn:
        conn.execute("INSERT INTO tjanstebegaran_ai (tjanstebegaran_id, klar_at, sokord, fel) VALUES (?, ?, ?, ?)",
                     (tid, nu, json.dumps([str(s)[:100] for s in (sokord or [])][:10], ensure_ascii=False),
                      str(fel)[:500] if fel else None))
        for v in (val or [])[:MAX_KANDIDATER]:
            try:
                hid = int(v.get("handling_id"))
            except (TypeError, ValueError, AttributeError):
                continue
            n = _niva_for(conn, hid)
            if n is None or hid in sedda or hid in begr:
                continue
            sedda.add(hid)
            lamna = bool(v.get("lamna")) and n != SPARRAD
            skal = SPARRAD_SKAL if n == SPARRAD else " ".join(str(v.get("skal") or "").split())[:300]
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
             efter=json.dumps({"handlingar": sorted(sedda), "lamna": lamna_ids, "fel": bool(fel)}))
    return len(sedda)


def ai_lage(conn, tid):
    """{klar_at, fel} när AI-stödet har gått igenom begäran, annars None (TJ18)."""
    r = conn.execute("SELECT klar_at, fel FROM tjanstebegaran_ai WHERE tjanstebegaran_id = ?", (tid,)).fetchone()
    return dict(r) if r else None


def urval(conn, tid):
    """Urvalet på /tjanst/{id} (TJ15), i en fast ordning: förslaget först, sedan det som lagts till."""
    ut = []
    for r in conn.execute(
            "SELECT u.*, h.lopnr, h.beskrivning, h.sekretess_lagrum, COALESCE(h.inkom_at, h.upprattad_at) AS datum, "
            "a.arende_nr, a.typ FROM tjanstebegaran_urval u JOIN handling h ON h.id = u.handling_id LEFT JOIN arende a "
            "ON a.id = h.arende_id WHERE u.tjanstebegaran_id = ? AND h.gallrad_at IS NULL "
            "ORDER BY u.kalla = 'MANNISKA', h.id", (tid,)):
        r = dict(r)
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


def lagg_till(conn, tid, ids):
    """Lägg till handlingar från sökningen i urvalet, ikryssade (TJ16). ValueError(text, falt) för en okänd eller spärrad."""
    _maste_vanta(conn, tid)
    if not ids:
        raise ValueError("Kryssa i de handlingar som ska läggas till.", "handling_id")
    for hid in ids:
        n = _niva_for(conn, hid)
        if n is None:
            raise ValueError("Handlingen finns inte.", "handling_id")
        if n == SPARRAD:
            raise ValueError(SPARRAD_FEL, "handling_id")
    nu = _tid()
    with conn:
        for hid in ids:
            conn.execute("INSERT INTO tjanstebegaran_urval (tjanstebegaran_id, handling_id, kalla, vald, andrad_at) "
                         "VALUES (?, ?, 'MANNISKA', 1, ?) ON CONFLICT (tjanstebegaran_id, handling_id) DO UPDATE SET "
                         "vald = 1, andrad_at = excluded.andrad_at", (tid, hid, nu))
    return len(ids)


def markera(conn, tid, hid, vald):
    """Kryssa i eller ur en handling i urvalet (TJ15). Ett utkast, inget beslut: loggas inte (TJ19)."""
    _maste_vanta(conn, tid)
    if not conn.execute("SELECT 1 FROM tjanstebegaran_urval WHERE tjanstebegaran_id = ? AND handling_id = ?",
                        (tid, hid)).fetchone():
        raise LookupError("Handlingen finns inte i urvalet.")
    if vald and _niva_for(conn, hid) in (None, SPARRAD):
        raise ValueError(SPARRAD_FEL, "handling_id")
    with conn:
        conn.execute("UPDATE tjanstebegaran_urval SET vald = ?, andrad_at = ? WHERE tjanstebegaran_id = ? AND handling_id = ?",
                     (int(bool(vald)), _tid(), tid, hid))


def sok(conn, q):
    """Diariets vanliga sökning (TJ16): samma sökspråk och samma begränsningar för rollen som på Sök. Ett ärendenummer
    visar ärendets handlingar. Varje träff med nivå och filer."""
    q = " ".join(str(q or "").split())[:200]
    if not q:
        return []
    if ARENDE_NR.fullmatch(q):
        return handlingar_i(conn, q)[1]
    from .soklista import sok_lista
    ut = []
    for r in sok_lista(conn, {"q": q}, per_sida=MAX_TRAFFAR)["rader"]:
        if r.get("makulerad_at"):
            continue
        n = niva(r["sekretess_lagrum"], r["arende_typ"])
        ut.append({"id": r["id"], "lopnr": r["lopnr"], "beskrivning": r["beskrivning"], "datum": (r["datum"] or "")[:10],
                   "arende_nr": r["arende_nr"], "niva": n, "niva_namn": NIVA_NAMN[n], "niva_om": NIVA_OM[n],
                   "filer": visningsfiler(conn, r["id"])})
    return ut
