"""Läsårets klasslistor som en handling i diariet (beslut av användaren 2026-12-23, KL1 i
docs/plan/2026-12-23_elevregister_lasar_och_gallring.md). Skolregistret visar bara hur det är nu: när eleverna byter klass
i augusti finns det gamla ingenstans. SKR:s gallringsråd 2 säger att slutgiltiga klasslistor bör bevaras."""
from .eht_statistik import lasar_text

PROCESS, TYP = "3.1", "Elevförteckningar och klasslistor"


def lasar(d):
    """Läsåret som klasserna i registret gäller. Nya klasser läggs in i augusti, så juli hör till det gamla."""
    return d.year if d.month >= 8 else d.year - 1


def _beskrivning(ar, forskola):
    return f"Klasslistor {'förskolan ' if forskola else ''}– läsåret {lasar_text(ar)}"


def sparade(conn, ar):
    """Handlingarna med läsårets klasslistor: [{"id", "beskrivning", "datum"}], den senaste först."""
    return [dict(r) for r in conn.execute(
        "SELECT id, beskrivning, substr(upprattad_at, 1, 10) AS datum FROM handling WHERE beskrivning IN (?, ?) "
        "AND handlingstyp = ? AND gallrad_at IS NULL AND makulerad_at IS NULL ORDER BY id DESC",
        (_beskrivning(ar, False), _beskrivning(ar, True), TYP))]


def _klasser(conn):
    """({klass: {"mentorer", "elever"}} för skolan, samma för förskolan). Skyddade personuppgifter följer aldrig med."""
    from .skolregister import ar_forskola, klass_ordning
    delar = ({}, {})
    rader = conn.execute(
        "SELECT p.namn, p.efternamn, p.klass, p.enhet, (SELECT GROUP_CONCAT(m.namn, ', ') FROM person_mentor pm JOIN person m "
        "ON m.id = pm.mentor_id WHERE pm.elev_id = p.id AND m.aktiv = 1 AND m.skydd = 0) AS mentorer FROM person p "
        "WHERE p.typ = 'ELEV' AND p.aktiv = 1 AND p.skydd = 0 AND COALESCE(p.klass, '') != ''").fetchall()
    svensk = str.maketrans("åäö", "{|}")  # å, ä, ö sist och i den ordningen
    efternamn = lambda r: ((r["efternamn"] or r["namn"].split()[-1]) + " " + r["namn"]).lower().translate(svensk)  # noqa: E731
    for r in sorted(rader, key=lambda r: (klass_ordning(r["klass"], r["enhet"]), efternamn(r))):
        k = delar[ar_forskola(r["klass"], r["enhet"], conn)].setdefault(r["klass"], {"mentorer": set(), "elever": []})
        k["mentorer"].update(x for x in (r["mentorer"] or "").split(", ") if x)
        k["elever"].append(r["namn"])
    return delar


def behovs(conn, idag):
    """Läsåret vars klasslistor ska sparas innan eleverna byter klass, eller None. Från juni till och med juli."""
    ar = lasar(idag)
    if idag.month not in (6, 7) or sparade(conn, ar):
        return None
    return ar if any(_klasser(conn)) else None


def spara(conn, store, user, nu=None):
    """Spara läsårets klasslistor: en handling för skolan och en för förskolan, som har strängare sekretess. Returnerar
    handlingarnas id."""
    import json
    from . import service
    from .db import logg
    from .intake import ingest
    nu = nu or service.stockholm_now()
    ar = lasar(nu.date())
    delar = _klasser(conn)
    if not any(delar):
        raise ValueError("Skolregistret har inga elever med en klass. Hämta eller importera det först.")
    huvudman = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'").fetchone()
    ut = []
    for forskola, klasser in enumerate(delar):
        if not klasser:
            continue
        beskrivning = _beskrivning(ar, forskola)
        text = [f"# {beskrivning}", "", *([huvudman[0], ""] if huvudman and huvudman[0] else []),
                f"Från skolregistret {nu:%Y-%m-%d}. Elever med skyddade personuppgifter står aldrig med i listan.", ""]
        for klass, k in klasser.items():
            text += [f"## {klass}", "", *([f"Mentor: {', '.join(sorted(k['mentorer']))}", ""] if k["mentorer"] else [])]
            for namn in k["elever"]:
                text += [f"- {namn}"]
            text += [""]
        hid = ingest(conn, store, service.pdf_fran_markdown("\n".join(text), sidfot=beskrivning),
                     f"klasslistor{'_forskolan' if forskola else ''}_{ar}-{ar + 1}.pdf", "application/pdf",
                     aktor=("ANVANDARE", str(user["id"])))
        with conn:
            # Markeringen i skolans lista håller den borta från det öppna diariet: alla elevers namn ska inte ligga på
            # webben. Någon som begär ut listan får den efter en vanlig prövning.
            conn.execute(
                "UPDATE handling SET riktning = 'UPPRATTAD', allman_status = 'ALLMAN', kanal = 'EGEN', inkom_at = NULL, "
                "upprattad_at = ?, avsandare = NULL, upprattad_av = ?, beskrivning = ?, process_kod = ?, handlingstyp = ?, "
                "bevaras_till = ?, sekretess_lagrum = ?, granskad_av = ?, granskad_at = ?, ai_vantar = 0 WHERE id = ?",
                (nu.isoformat(), user["namn"], beskrivning, PROCESS, TYP,
                 service.berakna_bevaras_till(conn, PROCESS, nu.isoformat(), TYP),
                 json.dumps(["OSL 23:1" if forskola else "OSL 23:2 st.3"]), user["namn"], nu.isoformat(), hid))
            logg(conn, "ANVANDARE", "UPDATE", "handling", hid, aktor_id=str(user["id"]),
                 efter=json.dumps({"beskrivning": beskrivning, "klasser": len(klasser)}, ensure_ascii=False))
            service.fts_uppdatera(conn, hid, beskrivning)
        ut.append(hid)
    return ut
