"""En enstaka kränkning som anmälaren hanterar själv (användaren 2026-11-01).

Skollagen 6 kap. 10 § från 1 augusti 2026 (prop. 2025/26:196 s. 100–102): all personal ska se till att kränkningar
hanteras. Rektorn ska få veta när kränkningen är allvarlig eller upprepad, och alltid när någon i personalen har kränkt.
Det är personalen som avgör. Användaren 2026-11-01: en "vanlig kränkning" ska inte behöva godkännas av någon. Den ska
"skötas av AI-själv och anmälaren till dess att all information som krävs finns", och sedan sparas i elevhälsan "utan
att någon ytterligare personlig kontroll sker". Registratorn granskar handlingen som förut.

Spåret står i anmalan_data.spar: ANMALAREN (anmälaren valde en enstaka kränkning) eller ELEVHALSAN (allt annat, och när
ärendet går vidare). kontrollera tar nästa steg. Den körs när AI-stödet har sorterat anmälan, när anmälaren svarar och i
agentens slinga:

1. Sorterar AI-stödet anmälan som något annat än en kränkning, eller som en kränkning från en vuxen, går den till
   elevhälsan och rektorn (till_elevhalsan). Det gör den också när en länk till anmälaren går ut utan svar.
2. Finns eleven i en annan anmälan om kränkning samma läsår får anmälaren frågan om det är en upprepad kränkning
   (sort UPPREPAD i anmal_komplettering). Anmälaren avgör ("Låt anmälaren avgöra"). Ja: elevhälsan och rektorn.
3. Väntar en fråga på svar händer inget.
4. Har kränkningen upphört (i anmälan, eller när anmälaren följde upp) avslutas ärendet av sig självt (avsluta).
   Har den inte upphört väntar ärendet på uppföljningen. Har det inte slutat då väljer anmälaren om rektorn ska få veta,
   eller en ny dag (efter_uppfoljning).
"""
import json
import secrets
from datetime import date, datetime, timedelta

ANMALAREN, ELEVHALSAN = "ANMALAREN", "ELEVHALSAN"
FRAGA_RUNDOR = 2  # så många gånger frågar AI-stödet anmälaren efter det som saknas
# Svarar anmälaren inte inom så här många arbetsdagar går ärendet till elevhälsan (användaren 2026-11-03: förut väntade
# det tills länken gick ut, 14 dagar). Länken gäller ändå, och ett sent svar läggs in i ärendet.
VANTA_ARBETSDAGAR = 2
UPPREPAD_FRAGA = "Är det en upprepad kränkning?"
UPPREPAD_VAL = ("Ja, det är en upprepad kränkning", "Nej, det är inte en upprepad kränkning")
# Uppföljningen när det inte har slutat: rektorn ska få veta, eller anmälaren följer upp igen.
IGEN_VAL = ("Ja, det har hänt fler gånger (upprepad kränkning)", "Ja, det är allvarligt",
            "Nej, jag hanterar det själv och följer upp igen")
IGEN_ALLVAR = {IGEN_VAL[0]: "Upprepad kränkning", IGEN_VAL[1]: "Allvarlig kränkning"}


def _nu():
    from .service import stockholm_now
    return stockholm_now()


def _ids(conn, aid):
    from .service import handelse_arenden
    return [a["id"] for a in handelse_arenden(conn, aid)] or [aid]


def _anm(conn, aid):
    r = conn.execute("SELECT anmalan_data FROM arende WHERE id = ?", (aid,)).fetchone()
    return json.loads(r[0] or "{}") if r else {}


def _uppdatera(conn, aid, andra):
    """Ändra anmalan_data i alla ärenden i händelsen (en anmälan om flera elever är ett ärende per elev)."""
    with conn:
        for i in _ids(conn, aid):
            anm = _anm(conn, i)
            for k, v in andra.items():
                if isinstance(v, dict) and isinstance(anm.get(k), dict):
                    anm[k] = {**anm[k], **v}
                else:
                    anm[k] = v
            conn.execute("UPDATE arende SET anmalan_data = ? WHERE id = ?", (json.dumps(anm, ensure_ascii=False), i))


def ar_vanlig(conn, aid):
    """Hanterar anmälaren ärendet själv just nu (öppet, ingen ansvarig, spåret ANMALAREN)?"""
    a = conn.execute("SELECT status, tilldelad_id, anmalan_data FROM arende WHERE id = ?", (aid,)).fetchone()
    return bool(a) and a["status"] == "OPPEN" and not a["tilldelad_id"] and \
        json.loads(a["anmalan_data"] or "{}").get("spar") == ANMALAREN


def andra_anmalningar(conn, aid, hela_handelsen=False):
    """Andra ärenden om kränkning samma läsår där eleven i ärendet är med (inte samma händelse). Det är
    varningen om upprepning (användaren 2026-11-01: "upptäcka och flagga/varna när en elev utsätts för upprepade
    kränkningar automatiskt, även om en anmälare inte själv nämner det"). Rader: id, arende_nr, oppnad_at, status.
    Bara ärendets egna elever (genomgång 2026-12-05, G1): en annan elev i samma händelse har ett eget ärende.
    hela_handelsen: alla elever i händelsen, för frågan till anmälaren (en anmälan gäller hela händelsen)."""
    a = conn.execute("SELECT oppnad_at, COALESCE(handelse_id, id) AS h FROM arende WHERE id = ?", (aid,)).fetchone()
    if not a:
        return []
    egna = "COALESCE(x.handelse_id, x.id) = ?" if hela_handelsen else "x.id = ?"
    pids = [r[0] for r in conn.execute("SELECT DISTINCT d.person_id FROM arende_deltagare d JOIN arende x ON x.id = d.arende_id "
                                       f"WHERE {egna} AND d.roll = 'ELEV' AND d.person_id IS NOT NULL",
                                       (a["h"] if hela_handelsen else aid,))]
    if not pids:
        return []
    d = date.fromisoformat(str(a["oppnad_at"])[:10])
    ar = d.year if d.month >= 7 else d.year - 1  # läsåret börjar 1 juli (som eht_statistik.lasar_for)
    return [dict(r) for r in conn.execute(
        "SELECT DISTINCT a.id, a.arende_nr, a.oppnad_at, a.status FROM arende a JOIN arende_deltagare d ON d.arende_id = a.id "
        f"WHERE d.roll = 'ELEV' AND d.person_id IN ({','.join('?' * len(pids))}) AND a.typ = 'KRANKNING' "
        "AND COALESCE(a.handelse_id, a.id) <> ? AND a.oppnad_at >= ? AND a.oppnad_at < ? ORDER BY a.oppnad_at",
        (*pids, a["h"], f"{ar}-07-01", f"{ar + 1}-07-01"))]


def till_elevhalsan(conn, aid, orsak, allvar=None):
    """Ärendet går till elevhälsan och rektorn: notisen och mejlet om en ny anmälan, och rektorns notis när lagen
    kräver det (eht.folj_lagen). allvar: anmälarens bedömning (eht_mallar.ALLVAR). orsak står i loggen (inga namn)."""
    from . import eht
    from .db import logg
    redan = _anm(conn, aid).get("spar") == ELEVHALSAN  # ett sent svar på frågan om upprepning: ingen ny anmälan-notis
    andra = {} if redan else {"spar": ELEVHALSAN, "till_elevhalsan": {"at": _nu().isoformat(timespec="seconds"), "orsak": orsak}}
    if allvar:
        andra.update(allvar=allvar, allvar_av="ANMALAREN")
    _uppdatera(conn, aid, andra)
    ids = _ids(conn, aid)
    if redan:
        for i in ids:
            eht.folj_lagen(conn, i)
        return "TILL_EHT"
    with conn:
        logg(conn, "SYSTEM", "UPDATE", "arende", aid, efter=json.dumps({"spar": ELEVHALSAN}), orsak=orsak, kanal="eht_vanlig")
    eht.anmal_meddela(conn, ids)
    for i in ids:
        eht.folj_lagen(conn, i)
    return "TILL_EHT"


def ta_over(conn, aid):
    """Någon i elevhälsan tog ärendet: det är inte längre anmälarens."""
    if _anm(conn, aid).get("spar") == ANMALAREN:
        _uppdatera(conn, aid, {"spar": ELEVHALSAN, "till_elevhalsan": {"at": _nu().isoformat(timespec="seconds"),
                                                                      "orsak": "Elevhälsan tog över ärendet"}})


def anteckning(conn, aid):
    """Avslutet, med koden (inga namn): varför ärendet kunde avslutas utan att någon i elevhälsan granskade det."""
    from . import eht_komplettera
    anm = _anm(conn, aid)
    svar = anm.get("uppfoljning_svar") or {}
    delar = ["En enstaka kränkning som anmälaren hanterade själv (skollagen 6 kap. 10 §)."]
    if svar.get("fungerar"):
        delar.append(f"Anmälaren följde upp {str(svar.get('at'))[:10]}: {svar['fungerar']}.")
    else:
        delar.append("Anmälaren skrev i anmälan att det har upphört.")
    if (anm.get("upprepning") or {}).get("svar"):
        delar.append(f"Eleven fanns i en annan anmälan samma läsår; anmälaren bedömde: {anm['upprepning']['svar']}.")
    kompl = [k for k in eht_komplettera.lista(conn, aid) if k["sort"] == "KOMPLETTERING" and k["status"] == "BESVARAD"]
    delar.append("Vad som hände och vad som gjordes står i anmälan" + (" och i kompletteringen." if kompl else "."))
    delar.append("Ärendet avslutades av sig självt när allt fanns.")
    return " ".join(delar)


def avsluta(conn, aid):
    """Spara och avsluta: alla ärenden i händelsen avslutas med anteckningen, och länkarna slutar gälla. Den anonyma
    kopian gör agentens slinga (eht_anonym.vantande)."""
    from . import eht_komplettera
    from .service import arende_avsluta
    text = anteckning(conn, aid)
    for i in _ids(conn, aid):
        if conn.execute("SELECT status FROM arende WHERE id = ?", (i,)).fetchone()[0] == "OPPEN":
            arende_avsluta(conn, i, text, aktor=("SYSTEM", None))
    eht_komplettera.stang(conn, aid)
    _uppdatera(conn, aid, {"avslutad_av_sig_sjalv": _nu().isoformat(timespec="seconds")})
    return "AVSLUTAD"


def fraga_upprepning(conn, aid, antal):
    """Fråga anmälaren om det är en upprepad kränkning, med en säker länk (som eht_komplettera). Returnerar felet."""
    from . import eht_komplettera as K
    from .db import logg
    from .eht import _lank, _mejla
    anm = _anm(conn, aid)
    token = secrets.token_urlsafe(32)
    nu = _nu()
    with conn:
        cur = conn.execute(
            "INSERT INTO anmal_komplettering (arende_id, token_hash, fragor, skapad_at, skapad_av, giltig_till, status, sort) "
            "VALUES (?, ?, ?, ?, 'SYSTEM', ?, 'VANTAR', 'UPPREPAD')",
            (aid, K._hash(token), json.dumps([UPPREPAD_FRAGA], ensure_ascii=False), nu.isoformat(timespec="seconds"),
             (nu + timedelta(days=K.GILTIG_DAGAR)).isoformat(timespec="seconds")))
        logg(conn, "SYSTEM", "CREATE", "anmal_komplettering", cur.lastrowid, efter=json.dumps({"sort": "UPPREPAD"}),
             kanal="komplettering")
    _uppdatera(conn, aid, {"upprepning": {"antal": antal, "fragad_at": nu.isoformat(timespec="seconds")}})
    nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    fel = _mejla(anm.get("epost"), f"En fråga om din anmälan ({nr})",
                 f"Hej!\n\nEleven i din anmälan finns också i en annan anmälan om kränkande behandling det här läsåret. "
                 f"Du avgör om det är en upprepad kränkning. Svara här:\n\n{_lank('/komplettera/' + token)}\n\n"
                 f"Länken gäller i {K.GILTIG_DAGAR} dagar och går bara att använda en gång. Svara inte på det här mejlet.")
    if fel:
        with conn:
            conn.execute("UPDATE anmal_komplettering SET status = 'STANGD' WHERE id = ?", (cur.lastrowid,))
    return fel


def svara_upprepning(conn, k, val, varfor):
    """Anmälarens svar: upprepad eller inte. Ja går till elevhälsan och rektorn. Returnerar nästa steg."""
    from .db import logg
    nu = _nu().isoformat(timespec="seconds")
    with conn:
        if not conn.execute("UPDATE anmal_komplettering SET status = 'BESVARAD', besvarad_at = ? WHERE id = ? AND status = 'VANTAR'",
                            (nu, k["id"])).rowcount:
            return None
        logg(conn, "SYSTEM", "UPDATE", "anmal_komplettering", k["id"], efter=json.dumps({"status": "BESVARAD"}),
             kanal="komplettering")
    _uppdatera(conn, k["arende_id"], {"upprepning": {"svar": val, "varfor": varfor[:1000], "at": nu}})
    if val == UPPREPAD_VAL[0]:
        return till_elevhalsan(conn, k["arende_id"], "Anmälaren bedömde att det är en upprepad kränkning",
                               allvar="Upprepad kränkning")
    return kontrollera(conn, k["arende_id"])


def efter_uppfoljning(conn, aid, igen, ny_dag):
    """Anmälaren följde upp och det har inte slutat: rektorn ska få veta (igen i IGEN_ALLVAR), eller en ny uppföljning
    ny_dag (länken mejlas). Returnerar nästa steg."""
    from . import eht_komplettera
    from .eht import _lank, _mejla
    if igen in IGEN_ALLVAR:
        return till_elevhalsan(conn, aid, "Anmälaren följde upp: det har inte slutat, och rektorn ska få veta",
                               allvar=IGEN_ALLVAR[igen])
    _uppdatera(conn, aid, {"uppfoljning": ny_dag})
    token = eht_komplettera.skapa_uppfoljning(conn, aid, ny_dag)
    nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    _mejla(_anm(conn, aid).get("epost"), f"Ny uppföljning av din anmälan ({nr})",
           f"Du följer upp igen {ny_dag}. Du får en påminnelse dagen innan. Svara med den här länken (den går också att "
           f"använda tidigare, en gång):\n\n{_lank('/komplettera/' + token)}\n\nSvara inte på det här mejlet.")
    return "NY_UPPFOLJNING"


def kontrollera(conn, aid):
    """Nästa steg för en enstaka kränkning (se modulens text). Returnerar None (inget att göra nu), "FRAGA_UPPREPAD",
    "TILL_EHT" eller "AVSLUTAD"."""
    from . import eht_komplettera
    from .eht import UPPHORT
    from .eht_mallar import FUNGERAR
    if not ar_vanlig(conn, aid):
        return None
    a = conn.execute("SELECT typ FROM arende WHERE id = ?", (aid,)).fetchone()
    anm = _anm(conn, aid)
    if not anm.get("sorterad"):
        return None  # AI-stödet har inte läst anmälan än (sortera_alla försöker igen)
    if a["typ"] != "KRANKNING" or anm.get("sort_nyckel") == "VUXEN":
        return till_elevhalsan(conn, aid, "AI-stödet sorterade anmälan som något annat än en kränkning mellan elever")
    rader = eht_komplettera.lista(conn, aid)
    nu = _nu().isoformat(timespec="seconds")
    if any(k["status"] == "VANTAR" and k["giltig_till"] < nu for k in rader):
        eht_komplettera.stang(conn, aid)
        return till_elevhalsan(conn, aid, "Anmälaren svarade inte innan länken gick ut")
    from .service import arbetsdagar_fram
    idag = _nu().date()
    if any(k["status"] == "VANTAR" and k["sort"] in ("KOMPLETTERING", "UPPREPAD")
           and arbetsdagar_fram(datetime.fromisoformat(k["skapad_at"]), VANTA_ARBETSDAGAR) <= idag for k in rader):
        return till_elevhalsan(conn, aid, f"Anmälaren svarade inte på {VANTA_ARBETSDAGAR} arbetsdagar")
    if any(k["status"] == "VANTAR" and k["sort"] in ("KOMPLETTERING", "UPPREPAD") for k in rader):
        return None
    if not anm.get("upprepning"):
        andra = andra_anmalningar(conn, aid, hela_handelsen=True)
        if andra:
            if fraga_upprepning(conn, aid, len(andra)):
                return till_elevhalsan(conn, aid, "Frågan om upprepning kunde inte mejlas till anmälaren")
            return "FRAGA_UPPREPAD"
    svar = (anm.get("uppfoljning_svar") or {}).get("fungerar")
    if anm.get("lost") == UPPHORT or svar == FUNGERAR[0]:
        return avsluta(conn, aid)
    return None


def kontrollera_alla(conn):
    """Agentens slinga: varje öppen enstaka kränkning (en gång per händelse). Returnerar antalet som ändrades."""
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM arende WHERE status = 'OPPEN' AND tilldelad_id IS NULL AND json_extract(anmalan_data, '$.spar') = ? "
        "AND (handelse_id IS NULL OR handelse_id = id) ORDER BY id", (ANMALAREN,))]
    return sum(1 for aid in ids if kontrollera(conn, aid))


def lage_text(conn, aid):
    """Var en enstaka kränkning står, för elevhälsans lista och ärendets sida."""
    from . import eht_komplettera
    anm = _anm(conn, aid)
    if not anm.get("sorterad"):
        return "AI-stödet har inte läst anmälan än."
    rader = [k for k in eht_komplettera.lista(conn, aid) if k["status"] == "VANTAR"]
    if any(k["sort"] == "UPPREPAD" for k in rader):
        return "Eleven finns i en annan anmälan om kränkning. Anmälaren avgör om det är en upprepad kränkning."
    if any(k["sort"] == "KOMPLETTERING" for k in rader):
        return "AI-stödet har frågat anmälaren efter det som saknas och väntar på svar."
    uppf = next((k for k in rader if k["sort"] == "UPPFOLJNING"), None)
    if uppf:
        return f"Anmälaren följer upp {uppf['planerad']}. Har det upphört då sparas anmälan och ärendet avslutas."
    return "Anmälan sparas och ärendet avslutas när allt finns och det har upphört."
