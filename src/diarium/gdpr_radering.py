"""Begäran om radering enligt GDPR (artikel 17 och artikel 12.3–12.4 dataskyddsförordningen).

Plan: docs/plan/2026-12-06_gdpr_radering.md (GR1–GR6).
Allmänna handlingar i skolans diarium ska bevaras enligt 29 kap. 16 f § skollagen (och från 2029 arkivlagen) och
kan inte raderas (artikel 17.3 b och d GDPR). Förfrågan och svaret ska ändå registreras i ett ärende. Den här
modulen gör hanteringen så enkel som möjligt: 1-månadstidsmål, automatiskt registrerad förfrågan och förifyllt
standardsvar som registreras som PDF, skickas (om e-post finns) och avslutar ärendet i ett enda klick.
"""
import json
import re

from . import epost as epost_mod
from .katalog import ladda_mallar
from .service import (
    ArendeStangt,
    _epost_adress,
    _namn_i_avsandare,
    arende_avsluta,
    arende_bevaras_till_uppdatera,
    berakna_bevaras_till,
    fts_uppdatera,
    gdpr_tidsmal,
    logg,
    pdf_fran_markdown,
    stockholm_now,
)

TYP = "GDPR_RADERING"
STANDARD_RUBRIK = "Begäran om radering enligt GDPR"
PROCESS_KOD = "1.2"
HANDLINGSTYP = "Registerutdrag och begäranden enligt GDPR"
STANDARD_UPPGIFTER = "de personuppgifter i skolans allmänna handlingar som din begäran gäller"
KANALER = {"MEJL": "E-post", "BREV": "Brev", "TELEFON": "Telefon", "BESOK": "Besök"}
SVAR_BESKRIVNING = "Svar på begäran om radering – GDPR"


class EpostFel(OSError):
    """E-postservern kunde inte skicka svaret."""


def _dso_text(conn):
    """Dataskyddsombudets namn och e-post från inställningarna, eller neutral fallback."""
    s = {r[0]: r[1] for r in conn.execute(
        "SELECT nyckel, varde FROM installning WHERE nyckel IN "
        "('huvudman_dso', 'huvudman_dso_namn', 'huvudman_dso_epost', 'huvudman_namn')")}
    dso_namn = (s.get("huvudman_dso") or s.get("huvudman_dso_namn") or "").strip()
    dso_epost = (s.get("huvudman_dso_epost") or "").strip()
    if dso_namn and "@" in dso_namn and not dso_epost:
        dso = dso_namn
    elif dso_namn and dso_epost:
        dso = f"{dso_namn}, {dso_epost}"
    else:
        dso = dso_namn or dso_epost or "skolans dataskyddsombud"
    return dso, (s.get("huvudman_namn") or "").strip()


def _ansvarig_for(conn, aktor):
    """Skaparen om den är ADMIN/BESLUTSFATTARE, annars första aktiva ADMIN."""
    if aktor and aktor[0] == "ANVANDARE" and str(aktor[1] or "").isdigit():
        u = conn.execute(
            "SELECT id, roll FROM anvandare WHERE id = ? AND aktiv = 1", (int(aktor[1]),)
        ).fetchone()
        if u and u["roll"] in ("ADMIN", "BESLUTSFATTARE"):
            return u["id"]
    r = conn.execute(
        "SELECT id FROM anvandare WHERE roll = 'ADMIN' AND aktiv = 1 ORDER BY id LIMIT 1"
    ).fetchone()
    return r["id"] if r else None


def initiera_arende(conn, arende_id, nu, aktor):
    """GR1: sätt 1-månadstidsmål (artikel 12.3–12.4 GDPR) och tilldela ansvarig. Körs i en transaktion."""
    a = conn.execute("SELECT tidsmal_at, tilldelad_id FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if not a:
        return
    tidsmal = a["tidsmal_at"] or gdpr_tidsmal(nu).strftime("%Y-%m-%d")
    ansvarig = a["tilldelad_id"] or _ansvarig_for(conn, aktor)
    nya = {}
    if a["tidsmal_at"] != tidsmal:
        nya["tidsmal_at"] = tidsmal
    if a["tilldelad_id"] != ansvarig:
        nya["tilldelad_id"] = ansvarig
    if not nya:
        return
    conn.execute(
        "UPDATE arende SET " + ", ".join(f"{k} = ?" for k in nya) + " WHERE id = ?",
        (*nya.values(), arende_id),
    )
    logg(conn, aktor[0], "UPDATE", "arende", arende_id,
         fore=json.dumps({k: a[k] for k in nya}),
         efter=json.dumps(nya),
         kanal="gdpr_radering", aktor_id=aktor[1])


def registrera_begaran(conn, store, arende_id, user, vad="", kontakt="", kanal="MEJL"):
    """GR2: registrera den inkomna begäran som en allmän handling (1.2, 7 år) i ärendet.

    Kontaktuppgifter sparas bara i handlingens avsändarfält (dold med OSL 21:7) och i själva dokumentet – aldrig i
    rubriken eller i revisionsloggen.
    """
    nu = stockholm_now()
    kanal = kanal if kanal in KANALER else "MEJL"
    vad_text = " ".join((vad or "").split())[:2000] or STANDARD_UPPGIFTER
    kontakt_text = " ".join((kontakt or "").split())[:200]
    a = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (arende_id,)).fetchone()
    anr = a["arende_nr"] if a else str(arende_id)
    md = (
        f"# Begäran om radering enligt GDPR\n\n"
        f"- **Ärendenummer:** {anr}\n"
        f"- **Mottagen:** {nu.strftime('%Y-%m-%d')}\n"
        f"- **Inkom via:** {KANALER[kanal]}\n"
        + (f"- **Kontakt:** {kontakt_text}\n" if kontakt_text else "")
        + f"\nBegäran gäller: {vad_text}\n"
    )
    pdf = pdf_fran_markdown(md)
    sha = store.write(pdf)
    bevaras = berakna_bevaras_till(conn, PROCESS_KOD, nu.isoformat(), typ=HANDLINGSTYP)
    lagrum = json.dumps(["OSL 21:7"]) if kontakt_text else None
    falt = json.dumps(["avsandare"]) if kontakt_text else None
    beskrivning = STANDARD_RUBRIK
    with conn:
        conn.execute(
            """INSERT INTO handling (riktning, allman_status, inkom_at, beskrivning, arende_id, process_kod,
                   handlingstyp, bevaras_till, avsandare, kanal, sekretess_lagrum, sekretess_falt,
                   granskad_av, granskad_at, ai_vantar)
               VALUES ('INKOMMEN', 'ALLMAN', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
            (nu.isoformat(), beskrivning, arende_id, PROCESS_KOD, HANDLINGSTYP, bevaras,
             kontakt_text or None, kanal, lagrum, falt, user.get("namn") or str(user["id"]), nu.isoformat()),
        )
        hid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            """INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at)
               VALUES (?, ?, 'application/pdf', ?, 'begaran_radering_gdpr.pdf', 'ORIGINAL', ?, ?)""",
            (hid, sha, len(pdf), md, nu.isoformat()),
        )
        fts_uppdatera(conn, hid, beskrivning)
        arende_bevaras_till_uppdatera(conn, arende_id)
        logg(conn, "ANVANDARE", "CREATE", "handling", hid, aktor_id=str(user["id"]),
             efter=json.dumps({"arende_id": arende_id, "typ": TYP, "kanal": kanal, "process_kod": PROCESS_KOD}))
    return hid


def klassa_inkommen_handling(conn, handling_id, arende_id, aktor):
    """GR2: om en inkommen handling kopplas som begäran om radering och saknar handlingstyp/process,
    sätt process 1.2 + handlingstyp Registerutdrag och begäranden enligt GDPR (7 år) så den inte sparas för evigt."""
    h = conn.execute(
        "SELECT process_kod, handlingstyp, inkom_at, upprattad_at FROM handling WHERE id = ?", (handling_id,)
    ).fetchone()
    if not h or (h["process_kod"] and h["handlingstyp"]):
        return
    datum = h["inkom_at"] or h["upprattad_at"] or stockholm_now().isoformat()
    bevaras = berakna_bevaras_till(conn, PROCESS_KOD, datum, typ=HANDLINGSTYP)
    with conn:
        conn.execute(
            "UPDATE handling SET process_kod = ?, handlingstyp = ?, bevaras_till = ?, ai_vantar = 0 WHERE id = ?",
            (PROCESS_KOD, HANDLINGSTYP, bevaras, handling_id),
        )
        arende_bevaras_till_uppdatera(conn, arende_id)
        logg(conn, aktor[0], "UPDATE", "handling", handling_id, aktor_id=aktor[1],
             fore=json.dumps({"process_kod": h["process_kod"], "handlingstyp": h["handlingstyp"]}),
             efter=json.dumps({"process_kod": PROCESS_KOD, "handlingstyp": HANDLINGSTYP, "bevaras_till": bevaras}),
             kanal="gdpr_radering")


def _uppgifter_fran_handling(conn, handling_id):
    """Plocka fram 'Begäran gäller: ...' från en handling registrerad via /skapa, annars neutral standardtext."""
    if not handling_id:
        return STANDARD_UPPGIFTER
    r = conn.execute(
        "SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL' ORDER BY id LIMIT 1",
        (handling_id,),
    ).fetchone()
    text = (r["extraherad_text"] or "") if r else ""
    m = re.search(r"Begäran gäller:\s*(.+)", text)
    return m.group(1).strip() if m and m.group(1).strip() else STANDARD_UPPGIFTER


def utkast(conn, arende_id, user):
    """GR3: vy-data och förifyllt standardsvar från mallen gdpr_radering_avslag för /arenden/{id}."""
    a = conn.execute("SELECT id, arende_nr, typ, status, oppnad_at, tidsmal_at FROM arende WHERE id = ?",
                     (arende_id,)).fetchone()
    if not a or a["typ"] != TYP:
        return None
    in_h = conn.execute(
        "SELECT id, avsandare, inkom_at, upprattad_at FROM handling "
        "WHERE arende_id = ? AND riktning = 'INKOMMEN' AND gallrad_at IS NULL AND makulerad_at IS NULL "
        "ORDER BY id ASC LIMIT 1", (arende_id,),
    ).fetchone()
    svar_h = conn.execute(
        "SELECT h.id, h.beskrivning, h.upprattad_at, "
        "(SELECT f.id FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL' ORDER BY f.id LIMIT 1) AS fil_id "
        "FROM handling h WHERE h.arende_id = ? AND h.riktning = 'UPPRATTAD' "
        "AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL ORDER BY h.id DESC LIMIT 1", (arende_id,),
    ).fetchone()
    avsandare = (in_h["avsandare"] or "") if in_h else ""
    epost_adr = _epost_adress(avsandare) or ""
    sokande_namn = _namn_i_avsandare(avsandare)
    begaran_datum = ((in_h["inkom_at"] or in_h["upprattad_at"]) if in_h else a["oppnad_at"] or "")[:10]
    uppgifter = _uppgifter_fran_handling(conn, in_h["id"] if in_h else None)
    dso, huvudman = _dso_text(conn)
    handlaggare = (user.get("namn") or "").strip()
    signatur = f"{handlaggare}, {huvudman}" if (handlaggare and huvudman) else (handlaggare or huvudman or "Skolan")
    idag = stockholm_now().strftime("%Y-%m-%d")

    mall = ladda_mallar()["gdpr_radering_avslag"]["text"]
    text = mall
    if sokande_namn:
        text = text.replace("{{sokande_eller_anonym}}", sokande_namn)
    else:
        text = text.replace("Hej {{sokande_eller_anonym}},", "Hej,").replace("{{sokande_eller_anonym}}", "du som lämnat begäran")
    for nyckel, varde in (
        ("arendenummer", a["arende_nr"]),
        ("begaran_datum", begaran_datum or idag),
        ("uppgifter", uppgifter),
        ("kontaktperson_dso", dso),
        ("beslutsfattare", signatur),
        ("beslutsdatum", idag),
    ):
        text = text.replace("{{" + nyckel + "}}", varde)

    return {
        "oppet": a["status"] == "OPPEN",
        "tidsmal_at": a["tidsmal_at"],
        "mottagare_epost": epost_adr,
        "epost_installd": epost_mod.installd(),
        "svar_text": text.strip(),
        "svar_handling": dict(svar_h) if svar_h else None,
    }


def besvara(conn, store, arende_id, user, svar_text, mottagare_epost="", skicka_epost=False, epost_fn=None):
    """GR3: registrera standardsvar som PDF-handling i ärendet, mejla om begärt och e-post är inställd, och avsluta.

    Vid SMTP-fel rullas databasändringen tillbaka så att inget halvfärdigt svar sparas och ärendet förblir öppet.
    """
    a = conn.execute("SELECT id, arende_nr, typ, status FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if not a:
        raise LookupError("Ärendet finns inte.")
    if a["typ"] != TYP:
        raise ArendeStangt("Ärendet är inte en begäran om radering enligt GDPR.")
    if a["status"] != "OPPEN":
        raise ArendeStangt("Ärendet är redan avslutat.")

    text = (svar_text or "").strip()
    if not text:
        raise ValueError("svar_text: Skriv svaret som ska skickas och registreras.")
    if len(text) > 20000:
        raise ValueError("svar_text: Svaret är för långt (högst 20 000 tecken).")

    mott = _epost_adress(mottagare_epost) if (mottagare_epost or "").strip() else None
    if skicka_epost and not mott:
        raise ValueError("mottagare_epost: Skriv en giltig e-postadress eller bocka ur att skicka med e-post.")

    nu = stockholm_now()
    user_id = str(user["id"])
    amne = f"Svar på din begäran om radering ({a['arende_nr']})"
    pdf = pdf_fran_markdown(text)
    sha = store.write(pdf)
    bevaras = berakna_bevaras_till(conn, PROCESS_KOD, nu.isoformat(), typ=HANDLINGSTYP)
    lagrum = json.dumps(["OSL 21:7"]) if mott else None
    falt = json.dumps(["mottagare"]) if mott else None
    kanal = "MEJL" if mott else "BREV"

    ska_mejla = bool(skicka_epost and mott and (epost_fn is not None or epost_mod.installd()))
    epost_skickad = False
    try:
        conn.execute(
            """INSERT INTO handling (riktning, allman_status, upprattad_at, beskrivning, arende_id, process_kod,
                   handlingstyp, bevaras_till, mottagare, kanal, sekretess_lagrum, sekretess_falt,
                   granskad_av, granskad_at, ai_vantar)
               VALUES ('UPPRATTAD', 'ALLMAN', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
            (nu.isoformat(), SVAR_BESKRIVNING, arende_id, PROCESS_KOD, HANDLINGSTYP, bevaras,
             mott, kanal, lagrum, falt, user.get("namn") or user_id, nu.isoformat()),
        )
        hid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            """INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at)
               VALUES (?, ?, 'application/pdf', ?, 'svar_radering_gdpr.pdf', 'ORIGINAL', ?, ?)""",
            (hid, sha, len(pdf), text, nu.isoformat()),
        )
        fts_uppdatera(conn, hid, SVAR_BESKRIVNING)
        arende_bevaras_till_uppdatera(conn, arende_id)
        logg(conn, "ANVANDARE", "CREATE", "handling", hid, aktor_id=user_id,
             efter=json.dumps({"arende_id": arende_id, "typ": TYP, "svar": True, "epost": ska_mejla}))
        if ska_mejla:
            skicka = epost_fn or (lambda t, a_, b_: epost_mod.skicka(t, a_, b_, avsandare="Svar på begäran"))
            try:
                skicka(mott, amne, text)
            except OSError as e:
                raise EpostFel(str(e)) from e
            epost_skickad = True
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    motivering = (
        "Standardsvar på begäran om radering enligt GDPR skickat med e-post och registrerat i ärendet."
        if epost_skickad
        else "Standardsvar på begäran om radering enligt GDPR registrerat i ärendet (skickas manuellt)."
    )
    arende_avsluta(conn, arende_id, motivering, aktor=("ANVANDARE", user_id))
    return {"handling_id": hid, "epost_skickad": epost_skickad, "arende_avslutat": True}
