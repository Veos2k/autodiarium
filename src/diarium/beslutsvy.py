"""Data för beslutsvyn ("Redaction Studio lite"): begäran, AI:ns prövning, sidor och maskningsrutor."""
import json

from .soklista import handlingar_i_arendet

PROVNING = {
    "OFFENTLIG": "Offentlig – kan lämnas ut",
    "DELVIS": "Delvis sekretess – lämnas ut med maskning",
    "SEKRETESS": "Sekretess – lämnas inte ut",
}


def _forslag(statusar):
    """AI:ns förslag till beslutstyp utifrån prövningen av varje handling."""
    if statusar and all(s == "SEKRETESS" for s in statusar):
        return "AVSLAG"
    if any(s in ("DELVIS", "SEKRETESS") for s in statusar):
        return "DELVIS_AVSLAG"
    return "UTLAMNANDE"


def _sidor(store, fil, rutor):
    """Sidor som [{nr, rutor:[{id, lagrum, left, top, width, height}]}] med procent av sidans mått."""
    if not fil or fil["mime"] != "application/pdf":
        return []
    import pymupdf as fitz
    try:
        doc = fitz.open(stream=store.read(fil["sha256"]))
    except Exception:
        return []
    sidor = []
    for nr in range(1, doc.page_count + 1):
        w, h = doc[nr - 1].rect.width, doc[nr - 1].rect.height
        pa_sidan = []
        for r in rutor:
            if (r["sida"] or 0) + 1 != nr or None in (r["x0"], r["y0"], r["x1"], r["y1"]):
                continue
            # Texten under rutan, så att listan visar vad som maskas (ett namn över en radbrytning får två rutor).
            try:
                # Samma regel som maskningen: tecken med mittpunkten i rutan (get_textbox tog med grannraden).
                from .redact import _text_inuti
                r["text"] = _text_inuti(doc[nr - 1], fitz.Rect(r["x0"], r["y0"], r["x1"], r["y1"]))[:80]
            except Exception:
                r["text"] = ""
            visas = fitz.Rect(r["x0"], r["y0"], r["x1"], r["y1"]) * doc[nr - 1].rotation_matrix
            pa_sidan.append({
                "id": r["id"], "nr": r.get("nr"), "lagrum": r["lagrum"] or "", "kalla": r.get("kalla"),
                "left": round(100 * visas.x0 / w, 2), "top": round(100 * visas.y0 / h, 2),
                "width": round(100 * visas.width / w, 2), "height": round(100 * visas.height / h, 2),
            })
        # Skannad sida: texten är maskinläst (kan vara fel), eller saknas helt (bara ritade rutor går).
        from .skanning import maskinlast
        sidor.append({"nr": nr, "rutor": pa_sidan, "w": round(w, 1), "h": round(h, 1),
                      "maskinlast": maskinlast(doc[nr - 1]), "utan_text": not doc[nr - 1].get_text().strip()})
    return sidor


def _bilagor_i_mejlet(store, sha):
    from .ui import las_epost
    try:
        return las_epost(store.read(sha))["bilagor"]
    except (FileNotFoundError, ValueError):
        return []  # gallrad eller makulerad


def _omprovning(conn, begaran_id):
    """Om skolan prövar begärans beslut på nytt efter ett överklagande: det som sidan Beslut visar om det, annars None."""
    from . import overklagande as ov
    o = ov.omprovning_pagar(conn, begaran_id)
    if not o:
        return None
    gammalt = ov._gallande_beslut(conn, o)
    om = json.loads(gammalt["omfattning"] or "{}") if gammalt else {}
    return {"id": o["id"], "arende_id": o["arende_id"], "arende_nr": ov._arendenr(conn, o["arende_id"]),
            "overlamnad": o["status"] == "OVERLAMNAD", "kammarratt": o["kammarratt"] or ov.kammarratt(conn),
            "beslut_typ": ov.BESLUT_TYPNAMN.get(gammalt["typ"], gammalt["typ"]), "beslut_datum": gammalt["beslutat_at"][:10],
            "forbehall": (om.get("forbehall") or "").strip(),
            "lagrum": json.loads(gammalt["lagrum"] or "[]") if gammalt else []}



def begaran_via_registrator(conn, begaran_id, sokning_intygad_av=None):
    """Har begäran granskats eller lämnats över av registrator (ADMIN)?
    Beslut av användaren 2026-12-15: när registratorn har intygat sökningen eller tilldelat/lämnat över
    begäran övertar registratorn ansvaret för AI-förslagen, så beslutsfattaren (BESLUTSFATTARE) ser
    inga AI-förslagstaggar eller AI-notiser (bara när beslutsfattaren är första människa efter AI:n)."""
    if sokning_intygad_av is None:
        row = conn.execute("SELECT sokning_intygad_av FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
        sokning_intygad_av = row["sokning_intygad_av"] if row else None
    if sokning_intygad_av:
        r = conn.execute("SELECT roll FROM anvandare WHERE id = ?", (sokning_intygad_av,)).fetchone()
        if r and r["roll"] == "ADMIN":
            return True
    return conn.execute(
        "SELECT 1 FROM begaran_kommentar k JOIN anvandare a ON a.id = k.anvandare_id "
        "WHERE k.begaran_id = ? AND a.roll = 'ADMIN' AND k.tilldelad_id IS NOT NULL LIMIT 1",
        (begaran_id,),
    ).fetchone() is not None


def beslut_data(conn, store, user=None, begaran_id=None):
    """Begäranden som väntar på beslut. begaran_id: bara den (sidan Beslut visar ett ärende i taget)."""
    ut = []
    user_id = user["id"] if user else None
    # Öppna begäran (status NY) med minst en handling, sorterade så att
    # de som är tilldelade mig kommer först, sedan efter tidsmål.
    for b in conn.execute(
            "SELECT b.id, b.status, a.typ, a.arende_nr, b.arende_id, b.mottagen_at, b.tidsmal_at, "
            "b.begaran_text, b.tilldelad_id, b.ai_sokord, b.sokning_intygad_av, b.sokning_intygad_at, b.sokning_platser, "
            + handlingar_i_arendet("b.arende_id") + " AS antal_i_arendet "  # samma antal som i Sök (2026-10-11)
            "FROM begaran b "
            "LEFT JOIN arende a ON a.id = b.arende_id "
            "WHERE (b.status = 'NY' OR EXISTS (SELECT 1 FROM overklagande o WHERE o.begaran_id = b.id AND o.omprovning_pagar = 1 "
            "AND o.status IN ('OVERKLAGAD', 'OVERLAMNAD'))) "
            "AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) AND (? IS NULL OR b.id = ?) "
            "ORDER BY CASE WHEN b.tilldelad_id = ? THEN 0 ELSE 1 END, b.tidsmal_at", (begaran_id, begaran_id, user_id)):
        b = dict(b)
        b["omprovning"] = _omprovning(conn, b["id"])
        # Vem är begäran tilldelad?
        if b["tilldelad_id"]:
            u = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (b["tilldelad_id"],)).fetchone()
            b["tilldelad_namn"] = u["namn"] if u else ""
        else:
            b["tilldelad_namn"] = ""
        # Sökintyg
        if b.get("sokning_intygad_av"):
            u = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (b["sokning_intygad_av"],)).fetchone()
            b["sokning_intygad_av_namn"] = u["namn"] if u else ""
        else:
            b["sokning_intygad_av_namn"] = ""
        b["via_registrator"] = begaran_via_registrator(conn, b["id"], b.get("sokning_intygad_av"))
        if b.get("sokning_platser"):
            b["sokning_platser_text"] = ", ".join(json.loads(b["sokning_platser"])) or "bara i diariet"
        else:
            b["sokning_platser_text"] = ""
        # Räkna handlingar lagda till efter sökningen
        if b.get("sokning_intygad_at"):
            b["tillagda_efter"] = conn.execute(
                "SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = ? AND tillagd_at > ?",
                (b["id"], b["sokning_intygad_at"])).fetchone()[0]
        else:
            b["tillagda_efter"] = 0
        # De tre senaste kommentarerna (gammla först)
        kommentarer = []
        for k in conn.execute(
                "SELECT k.text, k.skapad_at, a.namn, k.tilldelad_id FROM begaran_kommentar k "
                "LEFT JOIN anvandare a ON a.id = k.anvandare_id WHERE k.begaran_id = ? ORDER BY k.id DESC LIMIT 3",
                (b["id"],)):
            t = k["tilldelad_id"]
            t_namn = ""
            if t:
                tu = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (t,)).fetchone()
                t_namn = tu["namn"] if tu else ""
            kommentarer.append({"namn": k["namn"], "skapad_at": k["skapad_at"], "text": k["text"],
                                "tilldelad_namn": t_namn})
        b["kommentarer"] = kommentarer[::-1]
        handlingar, nummer = [], 0
        for h in conn.execute(
                "SELECT h.id, h.beskrivning, bh.status, bh.lagrum, bh.motivering, h.sekretess_lagrum, h.allman_status, "
                "bh.kalla, bh.ai_granskad_at, bh.ai_passar, bh.ai_kommentar "
                "FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
                "WHERE bh.begaran_id = ? ORDER BY h.id", (b["id"],)):
            h = dict(h)
            h_lagrum = json.loads(h["sekretess_lagrum"] or "[]")
            h["mask_lagrum"] = h["lagrum"] or (h_lagrum[0] if h_lagrum else "")
            h["provning"] = PROVNING.get(h["status"], h["status"])
            # Mejlet och varje bilaga för sig: allt som lämnas ut ska synas och gå att maska (användaren 2026-12-24).
            h["filer"], bilaga = [], 0
            for original in conn.execute("SELECT id, sha256, mime, roll, ursprungsnamn FROM fil WHERE handling_id = ? "
                                         "AND roll IN ('ORIGINAL', 'BILAGA') ORDER BY id", (h["id"],)).fetchall():
                # Maskning görs i en PDF-kopia när originalet inte är en PDF eller har skannade sidor. Originalet
                # ändras aldrig (se pdfkopia.py).
                from .pdfkopia import ar_mejl, pdf_kopia
                kid = pdf_kopia(conn, store, original["id"]) or original["id"]
                fil = dict(conn.execute("SELECT id, sha256, mime FROM fil WHERE id = ?", (kid,)).fetchone())
                fil["namn"] = original["ursprungsnamn"] or "fil"
                fil["pdf_kopia"] = kid != original["id"] and original["mime"] != "application/pdf"
                if original["roll"] == "BILAGA":
                    bilaga += 1
                    fil["bilaga"] = bilaga
                if original["roll"] == "ORIGINAL" and ar_mejl(original["mime"], original["ursprungsnamn"]):
                    h["bilagor_i_mejlet"] = _bilagor_i_mejlet(store, original["sha256"])
                fil["rutor"] = [dict(r) for r in conn.execute(
                    "SELECT id, sida, x0, y0, x1, y1, lagrum, kalla, skapad_av FROM maskning WHERE fil_id = ? "
                    "AND status = 'FORSLAG' AND publik = 0 ORDER BY sida, y0", (kid,))]
                for r in fil["rutor"]:
                    nummer += 1
                    r["nr"], r["bilaga"] = nummer, fil.get("bilaga")
                fil["sidor"] = _sidor(store, fil, fil["rutor"])
                h["filer"].append(fil)
            h["rutor"] = [r for f in h["filer"] for r in f["rutor"]]
            h["bilagor_saknas"] = [n for n in h.get("bilagor_i_mejlet", ()) if n not in {f["namn"] for f in h["filer"]}]
            handlingar.append(h)
        b["handlingar"] = handlingar
        # Skolans diarieutdrag: diariet gjorde det, och det dolda står inte i filen (L1). Ingen AI-granskning och ingen
        # maskning; lagrummen står i motiveringen (B2, B6, B7 i genomgången 2026-11-15).
        from .service import diarieutdrag_i_begaran, utdrag_lagrum
        utdrag = diarieutdrag_i_begaran(conn, b["id"])
        for h in handlingar:
            h["utdrag"] = h["id"] in utdrag
            h["utdrag_lagrum"] = utdrag_lagrum(h["motivering"]) if h["utdrag"] else []
        # AI-stödets invändningar mot handlingar som någon lade till (användaren 2026-10-09): frågas före beslutet.
        b["invandningar"] = [h for h in handlingar if h["kalla"] != "AI" and h["ai_passar"] in ("NEJ", "OSAKER")]
        b["ogranskade"] = [h for h in handlingar if h["kalla"] != "AI" and not h["ai_granskad_at"] and not h["utdrag"]]
        b["forslag"] = _forslag([h["status"] for h in handlingar])
        # Ombud (kan ha betydelse för sekretessprövningen) och om något kan komma att lämnas ut trots sekretess:
        # då visas valet av hur det lämnas ut. Servern avgör sedan (leverans.kanslig_utlamning).
        from .leverans import ombud_info
        b["ombud"] = ombud_info(conn, b["id"])
        # Diarieutdraget räknas inte: det som är dolt i det står inte i filen (L1).
        b["kanslig_mojlig"] = any(h["status"] != "OFFENTLIG" or json.loads(h["sekretess_lagrum"] or "[]")
                                  for h in handlingar if h["id"] not in utdrag)
        # Prövningen bygger på vem som begär (vårdnadshavare, 12 kap. 3 § OSL, eller personen själv, 12 kap. 1 § OSL):
        # frågan om sekretess har svaret ja förvalt.
        from .leverans import till_mottagaren
        b["till_mottagaren"] = b["kanslig_mojlig"] and any(till_mottagaren(h["motivering"]) for h in handlingar)
        b["rutor"] = [r for h in handlingar for r in h["rutor"]]
        from .service import utdrag_delvis
        b["utdrag_delvis"] = utdrag_delvis(conn, b["id"])
        ut.append(b)
    return ut


def senaste_beslut(conn, antal=20):
    """De senaste besluten med ärendenummer, beslutsfattarens namn och begäran (för nästa steg: skicka)."""
    return [dict(r) for r in conn.execute(
        "SELECT b.id, b.typ, b.beslutat_at, b.dokument_fil_id, b.beslutsfattare, a.arende_nr, u.namn, "
        "bg.id AS begaran_id, bg.status AS begaran_status, bg.expedierad_at "
        "FROM beslut b LEFT JOIN arende a ON a.id = b.arende_id "
        "LEFT JOIN anvandare u ON CAST(u.id AS TEXT) = b.beslutsfattare "
        "LEFT JOIN begaran bg ON bg.arende_id = b.arende_id "
        "ORDER BY b.id DESC LIMIT ?", (antal,))]
