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

Uppföljningen (sort UPPFOLJNING, användaren 2026-10-26): skriver anmälaren att det inte har upphört, väljer hen en dag
för uppföljningen. Kvittot har länken; anmälaren svarar "Har kränkningen upphört, eller är frågan löst?". Påminnelse
dagen före och dagen efter om svaret inte har kommit (paminn, agentens slinga). Diariet har bara kodens hash, så en
påminnelse har en ny länk och den gamla slutar gälla. Svaret förifyller steget Följ upp.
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
UPPF_FRAGA = "Har kränkningen upphört, eller är frågan löst?"
UPPF_EFTER_DAGAR = 30  # länken för uppföljningen gäller så länge efter den planerade dagen
# Användaren 2026-11-03: en vecka eller två är för länge att vänta. Svaret är alltid extra underlag och hindrar aldrig
# arbetet. Påminnelse efter en arbetsdag utan svar. Länken gäller ändå i GILTIG_DAGAR, och efter att ärendet har
# avslutats i EFTER_AVSLUT_DAGAR till: svaret diarieförs i det avslutade ärendet, och den ansvariga avgör om det ska
# öppnas igen (val A).
PAMINN_ARBETSDAGAR = 1
EFTER_AVSLUT_DAGAR = 14


def _nu():
    return datetime.now(ZoneInfo("Europe/Stockholm"))


def _hash(token):
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def _handelse(conn, aid):
    from .service import handelse_arenden
    return [a["id"] for a in handelse_arenden(conn, aid)] or [aid]


def utan_namn(conn, text):
    """Namn ur skolans register byts mot [namn] (längst först). Fångar bindestrecksnamn, genitiv (-s),
    VERSALER och skiftlägesokänsliga hela flerordsnamn utan att skada vanliga gemena ord."""
    namn = set()
    for p in conn.execute("SELECT namn, fornamn, efternamn FROM person"):
        for x in [p["namn"], p["fornamn"], p["efternamn"]] + re.split(r"[\s-]+", p["namn"] or ""):
            if x and len(x) >= 2 and x[:1].isupper():
                namn.add(x.strip())
    for x in sorted(namn, key=len, reverse=True):
        genitiv = r"(?:[:']?[sS])?" if x[-1].lower() not in "sxz" else ""
        varianter = [re.escape(x)]
        if x.upper() != x:
            varianter.append(re.escape(x.upper()))
        flaggor = re.IGNORECASE if " " in x else 0
        text = re.sub(
            rf"(?<![\wåäöÅÄÖ])(?:{'|'.join(varianter)}){genitiv}(?![\wåäöÅÄÖ])",
            "[namn]",
            text,
            flags=flaggor,
        )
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
    if any(k["status"] == "VANTAR" and k["sort"] == "KOMPLETTERING" for k in lista(conn, aid)):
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
    # E5 och E8 (docs/plan/2026-11-19_en_sida_samtal_notiser.md): frågan besvaras i ett samtal på sidan bakom länken.
    # Frågar AI-assistenten är mejlet från assistenten, märkt och undertecknat. Frågar elevhälsan är det inte märkt.
    from . import assistent
    oppet = f"\n\n{_lank('/komplettera/' + token)}\n\nLänken gäller i {GILTIG_DAGAR} dagar. Svara inte på det här mejlet."
    if av == "AI":
        fel = _mejla(epost, f"En fråga om din anmälan ({a['arende_nr']})", assistent.signera(
            f"Hej!\n\nJag har läst anmälan som du skickade {datum} och behöver veta lite mer. Svara i samtalet här:" + oppet,
            conn), assistent.avsandare(conn))
    else:
        fel = _mejla(epost, f"Elevhälsan undrar om din anmälan ({a['arende_nr']})",
                     f"Hej!\n\nElevhälsan har läst anmälan som du skickade {datum} och vill veta lite mer. Svara här:" + oppet)
    if fel:
        with conn:
            conn.execute("UPDATE anmal_komplettering SET status = 'STANGD' WHERE id = ?", (cur.lastrowid,))
        return None, f"Mejlet kunde inte skickas: {fel}"
    return token, None


def _bygg_hitta(conn, r):
    """Berika en giltig rad från anmal_komplettering + arende (gemensamt för token-länk och porten-session)."""
    oppet = r and (r["arende_status"] == "OPPEN" or r["sort"] == "KOMPLETTERING")  # frågorna: också efter avslutet
    from .service import utgangen
    if not r or r["status"] != "VANTAR" or not oppet or utgangen(r["giltig_till"]):
        return None
    from . import eht_vanlig
    anm = json.loads(r["anmalan_data"] or "{}")
    return dict(r) | {"fragor_": json.loads(r["fragor"]), "anmald": str(anm.get("at") or "")[:10],
                      "nr_lista": nummer(conn, r["arende_id"]),
                      # En enstaka kränkning som anmälaren hanterar själv (eht_vanlig, användaren 2026-11-01).
                      "vanlig": eht_vanlig.ar_vanlig(conn, r["arende_id"]),
                      "andra": len(eht_vanlig.andra_anmalningar(conn, r["arende_id"], hela_handelsen=True)) if r["sort"] == "UPPREPAD" else 0}


def hitta(conn, token):
    """Raden för en giltig länk (väntar på svar, inte för gammal, ärendet öppet), annars None."""
    if not token or len(token) > 100:
        return None
    r = conn.execute("SELECT k.*, a.arende_nr, a.status AS arende_status, a.anmalan_data FROM anmal_komplettering k "
                     "JOIN arende a ON a.id = k.arende_id WHERE k.token_hash = ?", (_hash(token),)).fetchone()
    return _bygg_hitta(conn, r)


def hitta_for_epost(conn, kid, epost):
    """Raden för en väntande komplettering/uppföljning åt den verifierade porten-adressen (P1-EXT-02), annars None."""
    if not epost:
        return None
    r = conn.execute(
        "SELECT k.*, a.arende_nr, a.status AS arende_status, a.anmalan_data FROM anmal_komplettering k "
        "JOIN arende a ON a.id = k.arende_id "
        "WHERE k.id = ? AND lower(json_extract(a.anmalan_data, '$.epost')) = ?",
        (kid, epost.strip().lower()),
    ).fetchone()
    return _bygg_hitta(conn, r)


def oppna_for_epost(conn, epost):
    """Väntande frågor och uppföljningar för en verifierad e-postadress på /lamna-in/mina (P1-EXT-02).
    Visar aldrig elevnamn eller anmälningens fritext — bara ärendenummer, sort och datum."""
    if not epost:
        return []
    nu = _nu().isoformat(timespec="seconds")
    rader = conn.execute(
        "SELECT MIN(k.id) AS id, MIN(a.id) AS arende_id, k.sort, k.skapad_at, k.giltig_till, k.planerad, MIN(a.arende_nr) AS arende_nr "
        "FROM anmal_komplettering k JOIN arende a ON a.id = k.arende_id "
        "WHERE k.status = 'VANTAR' AND k.giltig_till >= ? "
        "AND (a.status = 'OPPEN' OR k.sort = 'KOMPLETTERING') "
        "AND lower(json_extract(a.anmalan_data, '$.epost')) = ? "
        "GROUP BY k.sort, k.skapad_at, k.fragor ORDER BY id DESC",
        (nu, epost.strip().lower()),
    ).fetchall()
    etikett = {
        "KOMPLETTERING": "Fråga om din anmälan",
        "UPPFOLJNING": "Uppföljning av din anmälan",
        "UPPREPAD": "Fråga om upprepad kränkning",
    }
    return [dict(r) | {"sort_text": etikett.get(r["sort"], "Fråga om din anmälan")} for r in rader]


def nummer(conn, aid):
    """Ärendenumren i händelsen (en anmälan om flera elever är ett ärende per elev)."""
    ids = _handelse(conn, aid)
    return [r[0] for r in conn.execute(f"SELECT arende_nr FROM arende WHERE id IN ({','.join('?' * len(ids))}) ORDER BY id", ids)]


def _anmalaren(conn, aid):
    """Avsändaren av svaret: anmälaren (användaren 2026-11-03), som i anmälan."""
    from .eht import anmalare_text
    r = conn.execute("SELECT anmalan_data FROM arende WHERE id = ?", (aid,)).fetchone()
    return anmalare_text(json.loads((r and r[0]) or "{}"))


def _meddela(conn, aid, skal):
    """Notisen till den ansvariga, annars till alla i elevhälsan."""
    from .eht import _notis
    ansvarig = conn.execute("SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    mottagare = [ansvarig] if ansvarig else [r[0] for r in conn.execute(
        "SELECT id FROM anvandare WHERE aktiv = 1 AND roll = 'EHT'")]
    for m in mottagare:
        _notis(conn, m, "EHT", skal, f"/eht/arenden/{aid}#anmalan")


def svara(conn, store, k, svar, ovrigt, nej, samtal=None):
    """Spara svaret (en inkommen handling i händelsens ärenden) eller att anmälaren inte har mer att säga. Returnerar
    ärendenas id. samtal: meddelandena när svaret kom i ett samtal (samtal.py, E5); de blir handlingens text."""
    from .db import logg
    from .intake import ingest
    from .service import arv_fran_arendet, fts_uppdatera, handling_koppla, pdf_fran_markdown
    nu = _nu()
    ids = _handelse(conn, k["arende_id"])
    if k.get("sort") == "UPPFOLJNING":
        return _svara_uppfoljning(conn, store, k, svar, ovrigt, nu, ids)
    if nej:
        with conn:
            n = conn.execute("UPDATE anmal_komplettering SET status = 'AVBOJD', besvarad_at = ? WHERE id = ? AND status = 'VANTAR'",
                             (nu.isoformat(timespec="seconds"), k["id"])).rowcount
            if n:
                logg(conn, "SYSTEM", "UPDATE", "anmal_komplettering", k["id"], efter=json.dumps({"status": "AVBOJD"}),
                     kanal="komplettering")
                if json.loads(k.get("anmalan_data") or "{}").get("spar") != "ANMALAREN":
                    _meddela(conn, k["arende_id"], "eht_komplettering_nej")
        return ids if n else []
    md = [f"# Komplettering av anmälan\n\nKom in via länken från elevhälsan {nu.strftime('%Y-%m-%d %H.%M')}.\n"]
    if samtal:
        from .samtal import vem
        md[0] = f"# Komplettering av anmälan\n\nSamtal via länken från elevhälsan, klart {nu.strftime('%Y-%m-%d %H.%M')}.\n"
        md.append("## Frågorna\n\n" + "\n".join(f"- {f}" for f in k["fragor_"]) + "\n")
        md.append("## Samtalet\n\n" + "\n\n".join(
            f"**{'Anmälaren' if r['fran'] == 'PERSON' else vem(conn, r['fran'])}:** {r['text']}" for r in samtal) + "\n")
        svar = ["\n\n".join(r["text"] for r in samtal if r["fran"] == "PERSON")]
    for i, f in enumerate([] if samtal else k["fragor_"]):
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
                 "application/pdf", aktor=("SYSTEM", None), kanal="PERSONALPORTAL")
    with conn:
        # Personal i tjänst upprättar kompletteringen (2 kap. 10–11 §§ TF, beslut av användaren 2026-11-23).
        conn.execute("UPDATE handling SET riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, "
                     "beskrivning = ?, avsandare = NULL, upprattad_av = ?, datum_osaker = 0 WHERE id = ?",
                     (nu.isoformat(timespec="seconds"), rubrik, _anmalaren(conn, ids[0]), hid))
        fts_uppdatera(conn, hid, rubrik)
        conn.execute("UPDATE anmal_komplettering SET handling_id = ? WHERE id = ?", (hid, k["id"]))
        logg(conn, "SYSTEM", "UPDATE", "anmal_komplettering", k["id"], efter=json.dumps({"status": "BESVARAD", "handling_id": hid}),
             kanal="komplettering")
    handling_koppla(conn, hid, ids[0])
    arv_fran_arendet(conn, hid, ids[0])  # ärendets process, status och sekretess (användaren 2026-11-02)
    with conn:
        for aid in ids[1:]:
            conn.execute("INSERT OR IGNORE INTO handling_lank (handling_id, arende_id, lankad_at) VALUES (?, ?, ?)",
                         (hid, aid, nu.isoformat(timespec="seconds")))
        # Svaren står också i anmalan_data, så att AI-stödet läser dem när det sorterar igen och inte frågar samma sak
        # två gånger (UX-genomgången 2026-11-02: andra frågan var samma som den första).
        for aid in ids:
            r = conn.execute("SELECT anmalan_data FROM arende WHERE id = ?", (aid,)).fetchone()
            anm = json.loads(r[0] or "{}") if r else {}
            anm["svar"] = list(anm.get("svar") or []) + [{
                "fragor": list(k["fragor_"]), "svar": [str(x) for x in svar], "ovrigt": ovrigt,
                "at": nu.isoformat(timespec="seconds")}]
            conn.execute("UPDATE arende SET anmalan_data = ? WHERE id = ?", (json.dumps(anm, ensure_ascii=False), aid))
        if json.loads(k.get("anmalan_data") or "{}").get("spar") != "ANMALAREN" or k.get("arende_status") == "AVSLUTAD":
            _meddela(conn, k["arende_id"], skal_for_svar(conn, ids, nu.isoformat(timespec="seconds")))
    return ids


def skal_for_svar(conn, ids, nu):
    """Notisen när anmälaren har svarat: ärendet är avslutat, ett steg är redan gjort (se över det), eller vanlig."""
    q = ",".join("?" * len(ids))
    if conn.execute(f"SELECT 1 FROM arende WHERE id IN ({q}) AND status = 'AVSLUTAD'", ids).fetchone():
        return "eht_komplettering_avslutat"
    if conn.execute(f"SELECT 1 FROM arende_uppgift WHERE arende_id IN ({q}) AND mall IS NOT NULL AND klar_at IS NOT NULL "
                    "AND klar_at <= ?", (*ids, nu)).fetchone():
        return "eht_komplettering_efter_steg"
    return "eht_komplettering"


def nytt_underlag(conn, aid, uppgifter):
    """Gjorda steg som anmälarens svar kom efter (användaren 2026-11-03): {uppgift-id: svarets datum}. Steget står
    som gjort; människan ser över det. Borta när någon har markerat steget som genomgånget efter svaret."""
    svar = [k["besvarad_at"] for k in lista(conn, aid) if k["sort"] == "KOMPLETTERING" and k["status"] == "BESVARAD"
            and k["besvarad_at"]]
    ut = {}
    for u in uppgifter:
        if not u.get("klar_at") or not u.get("mall"):
            continue
        d = u.get("data_") if isinstance(u.get("data_"), dict) else json.loads(u.get("data") or "{}")
        sett = d.get("underlag_sett_at") or ""
        senare = [s for s in svar if s > u["klar_at"] and s > sett]
        if senare:
            ut[u["id"]] = max(senare)
    return ut


def stang(conn, aid, sort=None, avslut=False):
    """Länkarna som väntar i händelsen slutar gälla: ärendet avslutades (alla), eller elevhälsan har gjort steget Följ
    upp (sort UPPFOLJNING), så att anmälaren inte får fler påminnelser. avslut: ärendet avslutades av en människa;
    frågorna till anmälaren gäller då i EFTER_AVSLUT_DAGAR till (val A, användaren 2026-11-03), resten slutar gälla."""
    ids = _handelse(conn, aid)
    if avslut and sort is None:
        till = (_nu() + timedelta(days=EFTER_AVSLUT_DAGAR)).isoformat(timespec="seconds")
        q = ",".join("?" * len(ids))
        with conn:
            conn.execute(f"UPDATE anmal_komplettering SET giltig_till = MAX(giltig_till, ?) WHERE arende_id IN ({q}) "
                         "AND status = 'VANTAR' AND sort = 'KOMPLETTERING'", (till, *ids))
            conn.execute(f"UPDATE anmal_komplettering SET status = 'STANGD' WHERE arende_id IN ({q}) "
                         "AND status = 'VANTAR' AND sort <> 'KOMPLETTERING'", ids)
        return
    with conn:
        conn.execute(f"UPDATE anmal_komplettering SET status = 'STANGD' WHERE arende_id IN ({','.join('?' * len(ids))}) "
                     "AND status = 'VANTAR'" + (" AND sort = ?" if sort else ""), ids + ([sort] if sort else []))


def skapa_uppfoljning(conn, aid, planerad):
    """Länken till anmälarens uppföljning planerad dag. Returnerar koden (den står i kvittot), eller None."""
    from .db import logg
    anm = json.loads(conn.execute("SELECT anmalan_data FROM arende WHERE id = ?", (aid,)).fetchone()[0] or "{}")
    if not anm.get("epost") or not planerad:
        return None
    token = secrets.token_urlsafe(32)
    nu = _nu()
    giltig = (datetime.strptime(planerad, "%Y-%m-%d") + timedelta(days=UPPF_EFTER_DAGAR)).strftime("%Y-%m-%dT23:59:59")
    with conn:
        cur = conn.execute(
            "INSERT INTO anmal_komplettering (arende_id, token_hash, fragor, skapad_at, skapad_av, giltig_till, status, sort, "
            "planerad) VALUES (?, ?, ?, ?, 'SYSTEM', ?, 'VANTAR', 'UPPFOLJNING', ?)",
            (aid, _hash(token), json.dumps([UPPF_FRAGA], ensure_ascii=False), nu.isoformat(timespec="seconds"), giltig,
             planerad))
        logg(conn, "SYSTEM", "CREATE", "anmal_komplettering", cur.lastrowid,
             efter=json.dumps({"sort": "UPPFOLJNING", "planerad": planerad}), kanal="komplettering")
    return token


def _svara_uppfoljning(conn, store, k, svar, ovrigt, nu, ids):
    """Anmälarens uppföljning: svaret (eht_mallar.FUNGERAR) och hur det är nu. En handling i händelsens ärenden, och
    det förifyller steget Följ upp (eht.forifyll)."""
    from .db import logg
    from .intake import ingest
    from .service import arv_fran_arendet, fts_uppdatera, handling_koppla, pdf_fran_markdown
    fungerar = svar[0] if svar else ""
    with conn:
        if not conn.execute("UPDATE anmal_komplettering SET status = 'BESVARAD', besvarad_at = ? WHERE id = ? AND status = 'VANTAR'",
                            (nu.isoformat(timespec="seconds"), k["id"])).rowcount:
            return []
    md = (f"# Uppföljning från anmälaren\n\nKom in via länken i kvittot {nu.strftime('%Y-%m-%d %H.%M')} "
          f"(planerad uppföljning {k['planerad']}).\n\n## {UPPF_FRAGA}\n\n{fungerar}\n"
          + (f"\n## Hur det är nu\n\n{ovrigt}\n" if ovrigt else ""))
    rubrik = "Uppföljning från anmälaren"
    hid = ingest(conn, store, pdf_fran_markdown(md), f"uppfoljning_{nu.strftime('%Y-%m-%d')}.pdf", "application/pdf",
                 aktor=("SYSTEM", None), kanal="PERSONALPORTAL")
    with conn:
        # Personal i tjänst upprättar uppföljningen (2 kap. 10–11 §§ TF, beslut av användaren 2026-11-23).
        conn.execute("UPDATE handling SET riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, "
                     "beskrivning = ?, avsandare = NULL, upprattad_av = ?, datum_osaker = 0 WHERE id = ?",
                     (nu.isoformat(timespec="seconds"), rubrik, _anmalaren(conn, ids[0]), hid))
        fts_uppdatera(conn, hid, rubrik)
        conn.execute("UPDATE anmal_komplettering SET handling_id = ? WHERE id = ?", (hid, k["id"]))
        logg(conn, "SYSTEM", "UPDATE", "anmal_komplettering", k["id"], efter=json.dumps({"status": "BESVARAD", "handling_id": hid}),
             kanal="komplettering")
    handling_koppla(conn, hid, ids[0])
    arv_fran_arendet(conn, hid, ids[0])  # ärendets process, status och sekretess (användaren 2026-11-02)
    with conn:
        for aid in ids:
            if aid != ids[0]:
                conn.execute("INSERT OR IGNORE INTO handling_lank (handling_id, arende_id, lankad_at) VALUES (?, ?, ?)",
                             (hid, aid, nu.isoformat(timespec="seconds")))
            anm = json.loads(conn.execute("SELECT anmalan_data FROM arende WHERE id = ?", (aid,)).fetchone()[0] or "{}")
            anm["uppfoljning_svar"] = {"fungerar": fungerar, "text": ovrigt, "at": nu.isoformat(timespec="seconds")}
            conn.execute("UPDATE arende SET anmalan_data = ? WHERE id = ?", (json.dumps(anm, ensure_ascii=False), aid))
        if anm.get("spar") != "ANMALAREN":  # en enstaka kränkning sköter anmälaren själv (eht_vanlig)
            _meddela(conn, k["arende_id"], "eht_uppfoljning_svar")
    return ids


_SENAST_PAMINT = [0.0]


def paminn(conn, nu=None, tvinga=False):
    """Påminn anmälaren dagen före den planerade uppföljningen, och dagen efter om den inte är gjord. Körs i agentens
    slinga (högst en gång i kvarten). Varje påminnelse har en ny länk; den förra slutar gälla. Returnerar antalet mejl."""
    import time
    from .eht import _lank, _mejla
    if not tvinga and time.monotonic() - _SENAST_PAMINT[0] < 900:
        return 0
    _SENAST_PAMINT[0] = time.monotonic()
    nu = nu or _nu()
    idag = nu.date()
    n = paminn_fragor(conn, nu)
    for r in conn.execute("SELECT k.*, a.arende_nr, a.anmalan_data FROM anmal_komplettering k JOIN arende a "
                          "ON a.id = k.arende_id WHERE k.sort = 'UPPFOLJNING' AND k.status = 'VANTAR' "
                          "AND a.status = 'OPPEN' AND k.planerad IS NOT NULL").fetchall():
        dag = datetime.strptime(r["planerad"], "%Y-%m-%d").date()
        fore = (not r["paminnelse_fore_at"] and dag - timedelta(days=1) <= idag <= dag
                and r["skapad_at"][:10] < (dag - timedelta(days=1)).isoformat())
        efter = not r["paminnelse_efter_at"] and idag >= dag + timedelta(days=1)
        if not (fore or efter):
            continue
        epost = json.loads(r["anmalan_data"] or "{}").get("epost")
        token = secrets.token_urlsafe(32)
        if efter:
            amne = f"Uppföljningen av din anmälan är inte gjord ({r['arende_nr']})"
            inled = f"Uppföljningen av din anmälan ({r['arende_nr']}) var planerad {r['planerad']}, och elevhälsan har inte fått svar än."
        else:
            amne = f"Påminnelse: följ upp din anmälan {r['planerad']} ({r['arende_nr']})"
            inled = f"I {'morgon' if dag > idag else 'dag'} ({r['planerad']}) är uppföljningen av din anmälan {r['arende_nr']} planerad."
        fel = _mejla(epost, amne, f"Hej!\n\n{inled} Svara på en fråga: {UPPF_FRAGA.lower()}\n\n"
                     f"{_lank('/komplettera/' + token)}\n\nDen här länken ersätter länken i kvittot. Den går bara att "
                     "använda en gång. Svara inte på det här mejlet.", "Elevhälsan")
        if fel:
            continue
        kol = "paminnelse_efter_at" if efter else "paminnelse_fore_at"
        with conn:
            conn.execute(f"UPDATE anmal_komplettering SET token_hash = ?, {kol} = ? WHERE id = ?",
                         (_hash(token), nu.isoformat(timespec="seconds"), r["id"]))
        n += 1
    return n


def paminn_fragor(conn, nu=None):
    """En påminnelse om frågorna (och frågan om upprepning) efter PAMINN_ARBETSDAGAR arbetsdagar utan svar, en gång,
    medan ärendet är öppet (användaren 2026-11-03). Ny länk; den förra slutar gälla, giltig_till är densamma.
    paminnelse_fore_at är när påminnelsen gick. Returnerar antalet mejl."""
    from .eht import _lank, _mejla
    from .service import arbetsdagar_fram
    nu = nu or _nu()
    n = 0
    for r in conn.execute("SELECT k.*, a.arende_nr, a.anmalan_data FROM anmal_komplettering k JOIN arende a "
                          "ON a.id = k.arende_id WHERE k.sort IN ('KOMPLETTERING', 'UPPREPAD') AND k.status = 'VANTAR' "
                          "AND a.status = 'OPPEN' AND k.paminnelse_fore_at IS NULL AND k.giltig_till > ?",
                          (nu.isoformat(timespec="seconds"),)).fetchall():
        skapad = datetime.fromisoformat(r["skapad_at"])
        if arbetsdagar_fram(skapad, PAMINN_ARBETSDAGAR) > nu.date() or (nu - skapad).total_seconds() < 12 * 3600:
            continue
        token = secrets.token_urlsafe(32)
        datum = str(json.loads(r["anmalan_data"] or "{}").get("at") or "")[:10]
        fel = _mejla(json.loads(r["anmalan_data"] or "{}").get("epost"), f"Påminnelse: en fråga om din anmälan ({r['arende_nr']})",
                     f"Hej!\n\nElevhälsan har frågat om något i anmälan du skickade {datum} och har inte fått svar än. "
                     f"Ärendet går vidare ändå, men ditt svar hjälper. Svara på det du vet, eller säg att du inte har mer "
                     f"att lägga till:\n\n{_lank('/komplettera/' + token)}\n\nDen här länken ersätter den förra och går "
                     "bara att använda en gång. Svara inte på det här mejlet.")
        if fel:
            continue
        with conn:
            conn.execute("UPDATE anmal_komplettering SET token_hash = ?, paminnelse_fore_at = ? WHERE id = ?",
                         (_hash(token), nu.isoformat(timespec="seconds"), r["id"]))
        n += 1
    return n
