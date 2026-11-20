"""Uppgifter ur diariet för arbetet: tjänstebegäran (TJ1–TJ12, docs/plan/2026-11-19_tjanstebehov.md).

En anställd som behöver uppgifter för sitt arbete gör ingen begäran enligt TF (prop. 1948:230 s. 122 f., JO 9586-2020).
Inom huvudmannen delas uppgifter i den utsträckning som är normalt och behövligt för arbetet (prop. 1988/89:67), och
bara den som behöver dem får dem (GDPR art. 5.1 c och 32). Personen ber om det på Lämna in, bakom porten; rektorn
prövar behovet, elevhälsan prövar sina egna uppgifter (23 kap. 2 § första stycket OSL), och elevhälsans medicinska del
(25 kap. 1 § OSL, patientdatalagen 4 kap.) lämnas aldrig ut härifrån. Varje beslut och varje öppning loggas, utan namn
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
    ELEVHALSAN: "Elevhälsans egna uppgifter. Elevhälsan prövar och lämnar ut.",
    SPARRAD: "Elevhälsans medicinska del. Lämnas inte ut här: personen frågar skolsköterskan eller skolläkaren.",
}
UPPDRAG = {"MENTOR": "Mentor till eleven", "UNDERVISAR": "Undervisar eleven", "UTREDER": "Utreder en kränkning",
           "ELEVHALSAN": "Arbetar i elevhälsan", "LEDNING": "Rektor eller ledningen", "ANNAT": "Något annat"}
GRUNDER = {"MEN": "Personen behöver uppgifterna, och de kan lämnas utan men för eleven",
           "SAMTYCKE": "Eleven eller vårdnadshavaren har samtyckt", "NEJ": "Lämnas inte ut"}
STATUS_TEXT = {"NY": "Väntar på rektorn", "ELEVHALSAN": "Väntar på elevhälsan", "KLAR": "Klar", "AVSLAGEN": "Nej"}
OPPEN_DAGAR = 14        # förslag (TJ7)
SPARAS_DAGAR = 365      # förslag (TJ3)
PER_DYGN = 10           # TJ2
MAX_TEXT = 2000
SPARRAD_FEL = ("Uppgifter från elevhälsans medicinska del lämnas inte ut här. Personen får fråga skolsköterskan eller "
               "skolläkaren, som prövar själv.")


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
        for (uid,) in conn.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1"):
            _notis(conn, uid, "BESLUTSFATTARE", "tjanst_ny", f"/tjanst/{tid}")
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
                   "datum": (h["inkom_at"] or h["upprattad_at"] or "")[:10]})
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
           f"Öppna Lämna in med din e-postadress och välj Dina begäranden: {_lank('/lamna-in/mina')}\n\n"
           "Handlingarna går att öppna i " + str(OPPEN_DAGAR) + " dagar.", avsandare="Diariet")


def besluta(conn, tid, user, atgard, ids, behov, skal):
    """Rektorns beslut (TJ4–TJ6). ValueError(text, falt) för fel, RuntimeError när beslutet redan är fattat."""
    from .db import logg
    from .eht import _notis
    t = hamta(conn, tid)
    if not t:
        raise LookupError("Begäran finns inte.")
    if t["status"] != "NY":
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
    vantar = any(n == ELEVHALSAN for _, n in valda)
    status = "ELEVHALSAN" if vantar else "KLAR"
    with conn:
        for hid, n in valda:
            conn.execute(
                "INSERT OR REPLACE INTO tjanstebegaran_handling (tjanstebegaran_id, handling_id, niva, status, grund, "
                "beslut_av, beslut_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (tid, hid, n, "VANTAR" if n == ELEVHALSAN else "UTLAMNAD", None if n == ELEVHALSAN else
                 ("OPPEN" if n == OPPEN else "BEHOV"), None if n == ELEVHALSAN else user["id"],
                 None if n == ELEVHALSAN else nu))
        conn.execute("UPDATE tjanstebegaran SET status = ?, beslut_av = ?, beslut_at = ?, oppen_till = ? WHERE id = ?",
                     (status, user["id"], nu, _tid(_nu() + timedelta(days=OPPEN_DAGAR)), tid))
        logg(conn, "ANVANDARE", "TJANST_BESLUT", "tjanstebegaran", tid, kanal="WEBB", aktor_id=str(user["id"]),
             efter=json.dumps({"handlingar": [h for h, _ in valda], "status": status}))
        if vantar:
            for (uid,) in conn.execute("SELECT id FROM anvandare WHERE roll = 'EHT' AND aktiv = 1"):
                _notis(conn, uid, "EHT", "tjanst_elevhalsan", f"/tjanst/{tid}")
    if not vantar:
        _svara(conn, t)
    return status


def elevhalsan(conn, tid, user, form):
    """Elevhälsans prövning av sina egna uppgifter (TJ5, TJ6): MEN, SAMTYCKE eller NEJ för varje handling som väntar."""
    from .db import logg
    t = hamta(conn, tid)
    if not t:
        raise LookupError("Begäran finns inte.")
    if t["status"] != "ELEVHALSAN":
        raise RuntimeError("Begäran väntar inte på elevhälsan.")
    vantar = [r[0] for r in conn.execute("SELECT handling_id FROM tjanstebegaran_handling WHERE tjanstebegaran_id = ? "
                                         "AND status = 'VANTAR'", (tid,))]
    val = {}
    for hid in vantar:
        g = str(form.get(f"grund-{hid}") or "")
        if g not in GRUNDER:
            raise ValueError("Välj ja eller nej för varje handling.", f"grund-{hid}")
        val[hid] = g
    nu = _tid()
    with conn:
        for hid, g in val.items():
            conn.execute("UPDATE tjanstebegaran_handling SET status = ?, grund = ?, beslut_av = ?, beslut_at = ? "
                         "WHERE tjanstebegaran_id = ? AND handling_id = ?",
                         ("NEJ" if g == "NEJ" else "UTLAMNAD", g, user["id"], nu, tid, hid))
        conn.execute("UPDATE tjanstebegaran SET status = 'KLAR', oppen_till = ? WHERE id = ?",
                     (_tid(_nu() + timedelta(days=OPPEN_DAGAR)), tid))
        logg(conn, "ANVANDARE", "TJANST_ELEVHALSAN", "tjanstebegaran", tid, kanal="WEBB", aktor_id=str(user["id"]),
             efter=json.dumps(val))
    _svara(conn, t)


def for_elevhalsan(conn, tid):
    """Sant när begäran väntar på elevhälsan eller har handlingar på nivån Elevhälsan (TJ9: annars rektorns)."""
    return bool(conn.execute("SELECT 1 FROM tjanstebegaran t WHERE t.id = ? AND (t.status = 'ELEVHALSAN' OR EXISTS "
                             "(SELECT 1 FROM tjanstebegaran_handling th WHERE th.tjanstebegaran_id = t.id AND "
                             "th.niva = 'ELEVHALSAN'))", (tid,)).fetchone())


def rader(conn, tid):
    ut = [dict(r) for r in conn.execute(
        "SELECT th.*, h.lopnr, h.beskrivning, a.arende_nr FROM tjanstebegaran_handling th JOIN handling h "
        "ON h.id = th.handling_id LEFT JOIN arende a ON a.id = h.arende_id WHERE th.tjanstebegaran_id = ? ORDER BY h.id",
        (tid,))]
    for r in ut:
        r["filer"] = [dict(f) for f in conn.execute(
            "SELECT id, ursprungsnamn FROM fil WHERE handling_id = ? AND roll != 'OCR' ORDER BY id", (r["handling_id"],))]
    return ut


def fil_for_provning(conn, tid, fil_id):
    """Filen som elevhälsan läser innan den prövar (TJ6): bara i en handling som rektorn skickade till elevhälsan i den
    här begäran. Annars None."""
    return conn.execute(
        "SELECT f.* FROM fil f JOIN tjanstebegaran_handling th ON th.handling_id = f.handling_id "
        "WHERE f.id = ? AND f.roll != 'OCR' AND th.tjanstebegaran_id = ? AND th.niva = 'ELEVHALSAN'", (fil_id, tid)).fetchone()


def mina(conn, epost):
    """Personens begäranden med handlingarna och filerna som går att öppna (TJ7)."""
    nu = _tid()
    ut = []
    for t in conn.execute("SELECT * FROM tjanstebegaran WHERE epost = ? ORDER BY id DESC", (epost,)):
        t = dict(t)
        oppen = bool(t["oppen_till"] and t["oppen_till"] > nu)
        hs = rader(conn, t["id"])
        for h in hs:
            h["filer"] = [dict(f) for f in conn.execute(
                "SELECT id, ursprungsnamn, mime FROM fil WHERE handling_id = ? AND roll != 'OCR' ORDER BY id",
                (h["handling_id"],))] if (oppen and h["status"] == "UTLAMNAD") else []
        ut.append({**t, "status_text": STATUS_TEXT[t["status"]], "handlingar": hs, "oppen": oppen,
                   "uppdrag_text": UPPDRAG.get(t["uppdrag"], "")})
    return ut


def fil_for(conn, epost, fil_id):
    """Filen om personen har fått den och den fortfarande är öppen; annars None (TJ7)."""
    return conn.execute(
        "SELECT f.*, t.id AS tid FROM fil f JOIN tjanstebegaran_handling th ON th.handling_id = f.handling_id "
        "JOIN tjanstebegaran t ON t.id = th.tjanstebegaran_id WHERE f.id = ? AND f.roll != 'OCR' AND t.epost = ? "
        "AND th.status = 'UTLAMNAD' AND t.oppen_till > ? ORDER BY t.id DESC LIMIT 1",
        (fil_id, epost, _tid())).fetchone()


def oppnad(conn, tid, handling_id, fil_id):
    from .db import logg
    with conn:
        conn.execute("UPDATE tjanstebegaran_handling SET oppnad_at = COALESCE(oppnad_at, ?) "
                     "WHERE tjanstebegaran_id = ? AND handling_id = ?", (_tid(), tid, handling_id))
        logg(conn, "SYSTEM", "TJANST_OPPNAD", "tjanstebegaran", tid, kanal="WEBB",
             efter=json.dumps({"handling_id": handling_id, "fil_id": fil_id}))


def lista(conn, user):
    """/tjanst: rektorn ser alla, elevhälsan de som väntar på den eller som den har prövat (TJ8)."""
    sql = "SELECT * FROM tjanstebegaran"
    if user["roll"] == "EHT":
        sql += (" WHERE status = 'ELEVHALSAN' OR id IN (SELECT tjanstebegaran_id FROM tjanstebegaran_handling "
                "WHERE niva = 'ELEVHALSAN')")
    ut = []
    for t in conn.execute(sql + " ORDER BY id DESC LIMIT 200"):
        t = dict(t)
        hs = rader(conn, t["id"])
        ut.append({**t, "status_text": STATUS_TEXT[t["status"]], "handlingar": hs,
                   "oppnade": [h for h in hs if h["oppnad_at"]]})
    return ut


def att_gora(conn, roll):
    """Punkterna under Väntar på dig: rektorn de nya, elevhälsan de som väntar på den."""
    status = {"BESLUTSFATTARE": "NY", "EHT": "ELEVHALSAN"}.get(roll)
    if not status:
        return []
    return [dict(r) for r in conn.execute("SELECT id, uppdrag, skapad_at FROM tjanstebegaran WHERE status = ? ORDER BY id",
                                          (status,))]


def rensa(conn):
    """Begäranden ett år efter beslutet (TJ3). Loggen finns kvar."""
    gräns = _tid(_nu() - timedelta(days=SPARAS_DAGAR))
    with conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM tjanstebegaran WHERE COALESCE(beslut_at, skapad_at) < ?", (gräns,))]
        for tid in ids:
            conn.execute("DELETE FROM tjanstebegaran_handling WHERE tjanstebegaran_id = ?", (tid,))
            conn.execute("DELETE FROM tjanstebegaran WHERE id = ?", (tid,))
    return len(ids)
