"""Skolans behandlingar av personuppgifter och om var och en kräver en konsekvensbedömning (GDPR artikel 35).

Bedömningen följer IMY:s förteckning enligt artikel 35.4: minst två av nio kriterier betyder som huvudregel att en
konsekvensbedömning krävs. En behandling som kräver en konsekvensbedömning blir styrdokumentet dpia_<id>, med samma
flöde som de andra styrdokumenten. AI-stödet kan skriva ett utkast. Det som AI-stödet inte vet står som {{komplettera}},
så att en människa fyller i det innan styrelsen skriver under. Plan: docs/plan/2026-12-09_konsekvensbedomningar.md.
"""
import json
import os
import threading
from datetime import datetime, timedelta

from .db import logg
from .service import stockholm_now

MALL = "dokument/konsekvensbedomning_behandling"

KRITERIER = {
    1: "Utvärderar eller poängsätter människor",
    2: "Automatiska beslut med rättsliga eller liknande betydande följder",
    3: "Systematisk övervakning",
    4: "Känsliga uppgifter eller uppgifter av mycket personlig karaktär",
    5: "Stor omfattning",
    6: "Kombinerar uppgifter från flera behandlingar på ett oväntat sätt",
    7: "Personer i underläge, till exempel barn och anställda",
    8: "Ny teknik, till exempel AI",
    9: "Hindrar någon från en tjänst eller ett avtal",
}

# Diariet har den fasta konsekvensbedömningen (styrdokumentet konsekvensbedomning). Det står alltid först.
DIARIET = {"namn": "Diariet och AI-stödet (Autodiarium)", "system": "Autodiarium på skolans server, lokal språkmodell",
           "kriterier": [4, 6, 7, 8], "dpia": 1, "nyckel": "konsekvensbedomning",
           "motivering": "Diariet har elevärenden med känsliga uppgifter om barn, uppgifter från flera register förs samman, "
                         "och AI-stödet är ny teknik (kriterium 4, 6, 7 och 8)."}

# Vanliga behandlingar i en skola. Skolan fyller i systemet och ändrar det som inte stämmer (förslag, inte beslutat:
# dataskyddsombudet bekräftar, docs/plan/2026-12-09_konsekvensbedomningar.md).
FORSLAG = {
    "elevhalsa_dokumentation": {
        "namn": "Kurators och specialpedagogers dokumentation om elever",
        "beskrivning": "Anteckningar, kartläggningar och utredningar om enskilda elever: samtal, sociala förhållanden, "
                       "hälsa, stöd och anpassningar.",
        "kriterier": [4, 7], "dpia": 1,
        "motivering": "Uppgifterna är känsliga eller av mycket personlig karaktär och gäller barn (kriterium 4 och 7). "
                      "Två kriterier: enligt IMY:s förteckning krävs en konsekvensbedömning."},
    "skoladministration": {
        "namn": "Skoladministration och lärplattform",
        "beskrivning": "Elevregister, närvaro och frånvaro, omdömen och betyg, åtgärdsprogram och kontakt med vårdnadshavare.",
        "kriterier": [1, 4, 5, 7], "dpia": 1,
        "motivering": "Barns personuppgifter i skolverksamhet med ett större antal elever står i IMY:s förteckning "
                      "(kriterium 5 och 7). Systemet bedömer också elever och har känsliga uppgifter (kriterium 1 och 4). "
                      "IMY har gett en kommun sanktionsavgift för en skolplattform utan konsekvensbedömning (IMY-2023-1647)."},
    "kontorsverktyg_ai": {
        "namn": "E-post, dokument och AI-tjänster för elever och personal",
        "beskrivning": "Konton, e-post, delade dokument och AI-tjänster i en molntjänst, till exempel en AI-assistent "
                       "eller ett verktyg som sammanfattar dokument.",
        "kriterier": [5, 7, 8], "dpia": 1,
        "motivering": "Alla elever och all personal har konton (kriterium 5 och 7), och AI-tjänsterna är ny teknik "
                      "(kriterium 8). Bedöm också om uppgifter förs över till ett land utanför EU och vad leverantören "
                      "själv får använda uppgifterna till."},
    "digitala_prov": {
        "namn": "Digitala prov",
        "beskrivning": "Elever skriver prov i en webbtjänst. Lärare rättar och bedömer där.",
        "kriterier": [1, 5, 7], "dpia": 1,
        "motivering": "Proven bedömer elever (kriterium 1), många elever skriver dem (kriterium 5) och eleverna är barn "
                      "(kriterium 7). Risken är lägre när tjänsten inte övervakar eleverna med kamera eller AI."},
    "personal": {
        "namn": "Personaladministration och lön",
        "beskrivning": "Anställning, lön, sjukfrånvaro, rehabilitering och utvecklingssamtal.",
        "kriterier": [4, 7], "dpia": 1,
        "motivering": "Sjukfrånvaro och rehabilitering är uppgifter om hälsa (kriterium 4), och anställda är i "
                      "beroendeställning (kriterium 7)."},
    "visselblasning": {
        "namn": "Visselblåsning",
        "beskrivning": "En kanal där anställda rapporterar missförhållanden. Arbetsgivare med 50 eller fler anställda "
                       "ska ha en (lagen (2021:890) om skydd för personer som rapporterar om missförhållanden).",
        "kriterier": [4, 7], "dpia": 1,
        "motivering": "IMY:s förteckning nämner visselblåsarsystem som exempel (kriterium 4 och 7)."},
    "medicinsk_elevhalsa_extern": {
        "namn": "Elevhälsans medicinska och psykologiska insats hos en anlitad vårdgivare",
        "beskrivning": "Skolsköterska, skolläkare och psykolog kommer från ett företag. Journalerna förs i företagets system.",
        "kriterier": [4, 7], "dpia": 0,
        "motivering": "Krävs inte för skolan om avtalet säger att företaget är vårdgivare och personuppgiftsansvarigt för "
                      "journalerna. Då gör företaget sin egen bedömning. Det som skolan själv har, till exempel "
                      "anteckningar från elevhälsoteamet, ingår i bedömningen av kurators och specialpedagogers "
                      "dokumentation. Står skolan som vårdgivare i avtalet: ändra till Krävs."},
    "kamerabevakning": {
        "namn": "Kamerabevakning",
        "beskrivning": "Kameror i eller utanför skolan.",
        "kriterier": [3, 7], "dpia": 1,
        "motivering": "Systematisk övervakning (kriterium 3) av barn och anställda (kriterium 7). "
                      "Kamerabevakningslagen gäller också."},
}

AI_GRANS = timedelta(minutes=30)  # ett jobb som har kört längre än så har dött (till exempel vid en omstart)


def _nu():
    return stockholm_now().isoformat()


def _rad(r):
    if not r:
        return None
    b = dict(r)
    b["kriterier"] = json.loads(b["kriterier"] or "[]")
    b["nyckel"] = f"dpia_{b['id']}" if b["dpia"] else None
    return b


def hamta(conn, bid):
    return _rad(conn.execute("SELECT * FROM behandling WHERE id = ? AND borttagen_at IS NULL", (bid,)).fetchone())


def lista(conn):
    return [_rad(r) for r in conn.execute("SELECT * FROM behandling WHERE borttagen_at IS NULL ORDER BY id")]


def titel(b):
    return f"Konsekvensbedömning (DPIA): {b['namn']}"


def kriterier_text(b):
    return ", ".join(str(k) for k in b["kriterier"]) or "inga"


def varnar(b):
    """IMY:s huvudregel: två eller fler kriterier betyder att en konsekvensbedömning krävs."""
    return not b["dpia"] and len(b["kriterier"]) >= 2


def forslag_kvar(conn):
    tagna = {r[0] for r in conn.execute("SELECT forslag FROM behandling WHERE borttagen_at IS NULL AND forslag IS NOT NULL")}
    return {k: f for k, f in FORSLAG.items() if k not in tagna}


def _las(falt):
    namn = (falt.get("namn") or "").strip()[:200]
    if not namn:
        raise ValueError("namn", "Skriv vad behandlingen heter.")
    if falt.get("dpia") not in ("ja", "nej"):
        raise ValueError("dpia", "Välj om en konsekvensbedömning krävs.")
    motivering = (falt.get("motivering") or "").strip()[:2000]
    if not motivering:
        raise ValueError("motivering", "Skriv varför.")
    kriterier = sorted({int(k) for k in falt.get("kriterier") or [] if str(k).isdigit() and int(k) in KRITERIER})
    return {"namn": namn, "system": (falt.get("system") or "").strip()[:300],
            "beskrivning": (falt.get("beskrivning") or "").strip()[:4000], "kriterier": json.dumps(kriterier),
            "dpia": 1 if falt["dpia"] == "ja" else 0, "motivering": motivering}


def _logga(conn, user, bid, atgard, efter):
    logg(conn, "ANVANDARE", atgard, "behandling", bid, aktor_id=str(user["id"]), efter=json.dumps(efter, ensure_ascii=False))


def ny(conn, user, falt, forslag=None):
    """En ny behandling. falt: namn, system, beskrivning, kriterier (lista), dpia (ja/nej), motivering. Returnerar id."""
    v = _las(falt)
    with conn:
        bid = conn.execute("INSERT INTO behandling (namn, system, beskrivning, kriterier, dpia, motivering, forslag, skapad_at) "
                           "VALUES (:namn, :system, :beskrivning, :kriterier, :dpia, :motivering, :forslag, :nu)",
                           {**v, "forslag": forslag, "nu": _nu()}).lastrowid
        _logga(conn, user, bid, "CREATE", {"namn": v["namn"], "dpia": v["dpia"], "kriterier": v["kriterier"]})
    return bid


def lagg_till_forslag(conn, user, nyckel):
    f = forslag_kvar(conn).get(nyckel)
    if not f:
        raise LookupError("Förslaget finns inte.")
    return ny(conn, user, {**f, "dpia": "ja" if f["dpia"] else "nej"}, forslag=nyckel)


def andra(conn, user, bid, falt):
    from . import styrdokument
    b = hamta(conn, bid)
    if not b:
        raise LookupError("Behandlingen finns inte.")
    v = _las(falt)
    # Som ta_bort: en gällande konsekvensbedömning döljs inte genom att svaret blir nej (säkerhetsgranskningen pass 03).
    if b["nyckel"] and not v["dpia"] and styrdokument.gallande(conn, b["nyckel"]):
        raise RuntimeError("Konsekvensbedömningen för behandlingen gäller. Ändra bedömningen i stället för att svara nej.")
    with conn:
        conn.execute("UPDATE behandling SET namn = :namn, system = :system, beskrivning = :beskrivning, kriterier = :kriterier, "
                     "dpia = :dpia, motivering = :motivering, andrad_at = :nu WHERE id = :id", {**v, "nu": _nu(), "id": bid})
        _logga(conn, user, bid, "UPDATE", {"namn": v["namn"], "dpia": v["dpia"], "kriterier": v["kriterier"]})


def ta_bort(conn, user, bid):
    """Tar bort behandlingen ur listan. En konsekvensbedömning som gäller tas inte bort i det tysta: ändra den i stället."""
    from . import styrdokument
    b = hamta(conn, bid)
    if not b:
        raise LookupError("Behandlingen finns inte.")
    if b["nyckel"] and styrdokument.gallande(conn, b["nyckel"]):
        raise RuntimeError("Konsekvensbedömningen för behandlingen gäller. Ändra bedömningen i stället för att ta bort den.")
    with conn:
        conn.execute("UPDATE behandling SET borttagen_at = ? WHERE id = ?", (_nu(), bid))
        _logga(conn, user, bid, "DELETE", {"namn": b["namn"]})


def dokument(conn):
    """Styrdokumenten för behandlingarna som kräver en konsekvensbedömning, i samma form som styrdokument.DOKUMENT."""
    return [(b["nyckel"], titel(b), MALL, 2027, "Styrelsen", "GDPR art. 35") for b in lista(conn) if b["dpia"]]


def varden(b):
    """Uppgifterna om behandlingen som mallen för konsekvensbedömningen fyller i."""
    v = {"behandling": b["namn"], "behandling_system": b["system"], "behandling_beskrivning": b["beskrivning"],
         "behandling_kriterier": "; ".join(f"{k}. {KRITERIER[k].lower()}" for k in b["kriterier"]),
         "behandling_motivering": b["motivering"]}
    return {k: x for k, x in v.items() if x}


def bedomning_md(conn):
    """Alla behandlingar och bedömningen av dem, för styrdokumentet behov_konsekvensbedomning."""
    rader = []
    for n, b in enumerate([DIARIET] + lista(conn), 1):
        rader += [f"### {n}. {b['namn']}", ""]
        if b.get("system"):
            rader += [f"System: {b['system']}", ""]
        rader += [f"Kriterier: {kriterier_text(b)}", "",
                  "Konsekvensbedömning: " + ("krävs." if b["dpia"] else "krävs inte."), "",
                  f"Varför: {b['motivering']}", ""]
    return "\n".join(rader).strip()


# --- AI-stödet skriver ett utkast, i bakgrunden ---

# Fälten som AI-stödet fyller i mallen. Dataskyddsombudets råd och de registrerades synpunkter fyller en människa i.
FALT = {"andamal": "Ändamål", "registrerade": "Registrerade", "uppgifter": "Personuppgifter",
        "rattslig_grund": "Rättslig grund", "atkomst": "Vem som har åtkomst",
        "bitraden": "Personuppgiftsbiträden och var uppgifterna lagras", "lagringstid": "Hur länge uppgifterna sparas",
        "samlad_risk": "Samlad risk efter åtgärderna"}
_TEXT = {"type": "string", "maxLength": 1200}
SCHEMA = {"type": "object", "additionalProperties": False, "required": [*FALT, "risker"], "properties": {
    **{k: _TEXT for k in FALT},
    "risker": {"type": "array", "minItems": 3, "maxItems": 8, "items": {
        "type": "object", "additionalProperties": False, "required": ["risk", "vad", "atgarder"],
        "properties": {"risk": _TEXT, "vad": _TEXT, "atgarder": _TEXT}}}}}
OKAND = "KOMPLETTERA"

SYSTEM = ("Du hjälper en svensk skola att skriva ett utkast till en konsekvensbedömning avseende dataskydd (GDPR "
          "artikel 35) för en behandling av personuppgifter. Skriv på enkel och saklig svenska, med korta meningar. "
          "Fyll i varje fält för just den här behandlingen: " + "; ".join(f"{k} = {v}" for k, v in FALT.items()) + ". "
          "Under risker: de risker som är viktigast för just den här behandlingen och för de registrerade, vad som kan "
          "hända och vilka åtgärder som minskar risken. Utgå från behandlingen, systemet och bedömningen. Hitta inte på "
          "fakta om skolan, leverantören, avtalen, lagringstider eller lagrum. Där du inte vet något säkert, skriv "
          f"{OKAND} i stället, eller lägg till {OKAND} efter det som du föreslår, så fyller en människa i det.")


def _llm(system, prompt, schema):
    """Ett anrop till den lokala språkmodellen (samma som chatten). Går att byta ut i testerna."""
    import httpx
    from .agent import get_llm_url, llm_huvud, llm_modell, llm_sparrade
    body = {"model": llm_modell(), "temperature": 0.2,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "dpia", "schema": schema}},
            "chat_template_kwargs": {"enable_thinking": True}, **llm_sparrade()}
    r = httpx.post(f"{get_llm_url()}/v1/chat/completions", json=body, headers=llm_huvud(), timeout=1200)
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])


def _cell(s, etikett=""):
    s = " ".join(str(s or "").split())
    if etikett and s.lower().startswith(etikett.lower() + ":"):  # modellen upprepar ibland rubriken
        s = s[len(etikett) + 1:]
    return s.replace("|", "/").replace(OKAND, "{{komplettera}}").strip() or "{{komplettera}}"


def utkast_text(b, svar):
    """Mallen med behandlingen och AI-stödets svar. Riskerna i svaret ersätter de allmänna riskerna i mallen."""
    import re
    from . import styrdokument
    text = styrdokument.las_mall(MALL)
    for k, x in {**varden(b), **{k: _cell(svar.get(k), FALT[k]) for k in FALT}}.items():
        text = text.replace("{{" + k + "}}", x)
    rader = "\n".join(f"| {_cell(r.get('risk'))} | {_cell(r.get('vad'))} | {_cell(r.get('atgarder'))} |"
                       for r in svar.get("risker") or [])
    if rader:
        text = re.sub(r"(?m)^(\| Risk \|.*\n\|[-| ]+\|\n)(?:\|.*\n)+", lambda m: m[1] + rader + "\n", text, count=1)
    return text


LLM = _llm


def pagar(b):
    if b["ai_status"] != "KOR":
        return False
    try:
        return stockholm_now() - datetime.fromisoformat(b["ai_at"]) < AI_GRANS
    except (TypeError, ValueError):
        return False


def starta_ai(db_path, bid, user):
    """AI-stödet skriver ett utkast till konsekvensbedömningen. Ett jobb i taget, så att språkmodellen räcker till.
    Kontrollen och anspråket (ai_status = KOR) görs i en låst transaktion, så att två samtidiga klick inte startar
    två jobb (granskningen 2026-12-16, fynd 3)."""
    from .db import connect
    conn = connect(db_path)
    try:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        try:
            b = hamta(conn, bid)
            if not b or not b["dpia"]:
                raise LookupError("Behandlingen finns inte eller kräver ingen konsekvensbedömning.")
            if any(pagar(x) for x in lista(conn)):
                raise RuntimeError("AI-stödet skriver redan en konsekvensbedömning. Vänta tills den är klar.")
            conn.execute("UPDATE behandling SET ai_status = 'KOR', ai_fel = NULL, ai_at = ? WHERE id = ?", (_nu(), bid))
            _logga(conn, user, bid, "UPDATE", {"ai_utkast": "startat"})
            conn.commit()
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
    finally:
        conn.close()
    t = threading.Thread(target=_kor_ai, args=(db_path, bid), daemon=True)
    t.start()
    if os.environ.get("DIARIUM_JOBB_SYNKRONT") == "1":
        t.join()



def _kor_ai(db_path, bid):
    from .db import connect
    conn = connect(db_path)
    try:
        b = hamta(conn, bid)
        prompt = (f"Behandlingen: {b['namn']}\nSystem: {b['system'] or 'inte angivet'}\nBeskrivning: {b['beskrivning'] or '–'}\n"
                  f"Kriterier i IMY:s förteckning: {varden(b).get('behandling_kriterier', 'inga')}\n"
                  f"Bedömningen: {b['motivering']}")
        try:
            text = utkast_text(b, LLM(SYSTEM, prompt, SCHEMA)).strip()
            with conn:
                conn.execute("UPDATE behandling SET ai_status = 'KLAR', ai_text = ?, ai_at = ? WHERE id = ?", (text + "\n", _nu(), bid))
                logg(conn, "AI", "UPDATE", "behandling", bid, efter=json.dumps({"ai_utkast": "klart"}), kanal="dpia")
        except Exception as e:
            with conn:
                conn.execute("UPDATE behandling SET ai_status = 'FEL', ai_fel = ?, ai_at = ? WHERE id = ?", (str(e)[:300], _nu(), bid))
    finally:
        conn.close()
