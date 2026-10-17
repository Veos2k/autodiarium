"""Informationshanteringsplan (IHP) och gallringsplan (beslut av användaren 2026-09-28).

En mall för en ny skola, byggd av processerna i systemet. Registratorn kan ändra den själv, eller be AI-stödet
föreslå ändringar som registratorn sedan godkänner. Innan planen fastställs granskar AI-stödet den mot lagarna.
AI-stödet kan ha fel, eller så står något i ett annat avtal: registratorn får fastställa planen ändå.
En skola som redan har en egen plan kan behålla den och bara ange bevarandetiderna här.

Den gällande planen styr bevarandetiderna i systemet (tabellen process). Planen kan registreras som en handling.
"""
import hashlib
import json
import os
import threading
import time

from .db import logg

# Vanliga sekretessregler per process: förslag i mallen. Registratorn ändrar dem.
SEKRETESS = {
    "3.1": "Oftast ingen sekretess. Uppgifter om en enskild elevs förhållanden kan omfattas av OSL 23 kap. 2 § andra stycket.",
    "3.2": "OSL 23 kap. 2 § andra stycket (särskilt elevstöd, tillrättaförande), OSL 23 kap. 1 § (förskola), OSL 23 kap. 3 § (fritidshem).",
    "3.3": "OSL 23 kap. 2 § första stycket (elevhälsans psykologiska, psykosociala och specialpedagogiska insatser), OSL 25 kap. 1 § (elevhälsans medicinska insats).",
    "3.4": "OSL 39 kap. 1–3 §§ (personalsocial verksamhet, hälsotillstånd, personliga förhållanden).",
    "3.5": "OSL 19 kap. 1 § (huvudmannens affärs- och driftförhållanden).",
    "9.9": "Oftast ingen sekretess. OSL 21 kap. 3 § för skyddade adressuppgifter.",
}

UPPGIFTER = [
    ("huvudman", "Huvudmannens namn", "Vilket namn har huvudmannen (bolaget, föreningen eller stiftelsen)?"),
    ("organisationsnummer", "Organisationsnummer", "Vilket organisationsnummer har huvudmannen?"),
    ("skolenheter", "Skolenheter och verksamheter", "Vilka skolenheter, förskolor och fritidshem omfattar planen?"),
    ("kommun", "Kommun (arkivmyndighet från 2029)", "I vilken kommun bedriver ni verksamheten? Från 2029 har kommunens arkivmyndighet tillsyn över arkivet (arkivlagen 8 §)."),
    ("arkivansvarig", "Arkivansvarig", "Vem ansvarar för arkivet och för att planen följs (roll, inte bara namn)?"),
    ("upplysningar", "Vem lämnar upplysningar om allmänna handlingar", "Vem kan allmänheten vända sig till med frågor om era allmänna handlingar (29 kap. 16 e § skollagen)?"),
    ("system", "Register och system", "Vilka system och register används för handlingar (till exempel diariet, e-post, lärplattform, elevregister, lönesystem)?"),
    ("utbyte", "Uppgifter som lämnas eller hämtas regelbundet", "Vilka uppgifter lämnar ni till eller hämtar från andra regelbundet, och hur och när (till exempel till kommunen, CSN eller Skatteverket)?"),
    ("beslutad_av", "Beslutad av", "Vem fastställer planen (till exempel styrelsen)?"),
    ("beslutsdatum", "Beslutsdatum", "Vilket datum fastställdes planen?"),
]

RUTINER = [
    ("forvaring", "Förvaring och skydd",
     "Digitala handlingar finns i diariet. Säkerhetskopior tas varje natt och provläses varje vecka. Pappershandlingar "
     "förvaras i ett låst skåp på expeditionen. Arkivet skyddas mot förstörelse, skada, stöld och obehörig åtkomst."),
    ("gallring", "Gallring",
     "En handling gallras tidigast när bevarandetiden har gått ut, och aldrig före sju år. Gallring beslutas av den "
     "som har delegation och verkställs i diariet, som loggar vad som gallrades och varför."),
    ("sekretess", "Sekretess och utlämnande",
     "En begäran om allmän handling prövas skyndsamt. Den som har delegation beslutar om maskning och avslag. Vem som "
     "begär och varför frågas inte."),
    ("forteckning", "Arkivbeskrivning och arkivförteckning",
     "Arkivbeskrivningen beskriver organisationen och handlingarna. Arkivförteckningen tas fram ur diariet, sorterad på "
     "process."),
]

GRANSKA_SYSTEM = """Du granskar en skolas informationshanteringsplan mot lagarna. Skolan är en enskild huvudman som
omfattas av offentlighetsprincipen från 2027. Svara med JSON enligt schemat. Granska mot:
- 29 kap. 16 f § skollagen: allmänna handlingar bevaras i minst sju år. De får gallras tidigare bara i samma
  utsträckning som för motsvarande kommunal verksamhet i kommunen. Gäller 2027–2028 för alla, därefter för mindre huvudmän.
- 29 kap. 16 e § skollagen och 4 kap. 2 § OSL: en beskrivning av organisationen och verksamheten, vem som lämnar
  upplysningar om allmänna handlingar, vilka sekretessregler som vanligen används, och vilka uppgifter som regelbundet
  hämtas från eller lämnas till andra, och hur och när.
- 5 kap. 1–2 §§ OSL: registrering (från 2029 för större huvudmän). Annars ska handlingarna hållas ordnade så att det
  går att se om de har kommit in eller upprättats.
- Arkivlagen (från 2029, 2 a §): 3 § arkivets ändamål, 4 § ansvar, 6 § arkivbeskrivning, systematisk arkivförteckning,
  skydd, bestämma arkivhandlingar och gallra enligt föreskrifterna, 8 § kommunens arkivmyndighet, 10 § gallring.
Regler:
- Påstå bara det som följer av lagrummen ovan. Är du osäker, skriv det i problemet.
- Skriv på enkel svenska. Varje brist: vilket avsnitt, vad problemet är, och vilket lagrum.
- Saknas en uppgift som planen behöver, lägg den som en fråga till registratorn (fragor).
- foljer_lagen är true bara om du inte hittar någon brist."""

ANDRA_SYSTEM = """Du ändrar en skolas informationshanteringsplan enligt registratorns instruktion. Svara med hela den
ändrade planen som JSON, med samma fält som i planen du får. Ändra bara det som instruktionen gäller. Hitta inte på
uppgifter om skolan: saknas något, låt fältet vara tomt och skriv en fråga i fragor. Följ lagarna: allmänna handlingar
bevaras i minst sju år (29 kap. 16 f § skollagen), om inte en kortare tid gäller för motsvarande kommunal verksamhet.
Beskriv kort vad du ändrade i andringar."""


def _nu():
    from .service import stockholm_now
    return stockholm_now().isoformat()


def forbered(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS ihp_version (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            skapad_at TEXT NOT NULL,
            skapad_av TEXT,
            kalla TEXT NOT NULL,
            status TEXT NOT NULL,
            plan_json TEXT NOT NULL,
            handling_id INTEGER,
            fastslagen_at TEXT,
            fastslagen_av TEXT,
            granskning_accepterad INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS ihp_ai (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            version_id INTEGER NOT NULL,
            typ TEXT NOT NULL,
            status TEXT NOT NULL,
            fraga TEXT,
            plan_hash TEXT,
            resultat_json TEXT,
            skapad_at TEXT NOT NULL,
            klar_at TEXT
        );
    """)


def mall(conn):
    """En ny plan, byggd av processerna i systemet och huvudmannens uppgifter."""
    from .katalog import IHP
    inst = {r[0]: r[1] for r in conn.execute("SELECT nyckel, varde FROM installning")}
    processer = []
    for r in conn.execute("SELECT kod, namn, hantering, bevarandetid_ar, gallringsbeslut_ref FROM process ORDER BY kod"):
        k = IHP.get(r["kod"], {})
        processer.append({
            "kod": r["kod"], "namn": r["namn"], "beskrivning": k.get("beskrivning", ""),
            "handlingstyper": ", ".join(k.get("exempel", [])), "hantering": r["hantering"] or k.get("hantering", "REGISTRERAS"),
            "bevarandetid_ar": r["bevarandetid_ar"], "gallringsbeslut_ref": r["gallringsbeslut_ref"] or "",
            "sekretess": SEKRETESS.get(r["kod"], ""), "anmarkning": ""})
    uppgifter = {k: "" for k, _, _ in UPPGIFTER}
    uppgifter["huvudman"] = inst.get("huvudman_namn", "")
    uppgifter["system"] = "Diariet (det här systemet), e-post"
    return {"egen_plan": False, "egen_plan_ref": "", "uppgifter": uppgifter, "processer": processer,
            "rutiner": {k: text for k, _, text in RUTINER}}


def plan_hash(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def gallande(conn):
    forbered(conn)
    r = conn.execute("SELECT * FROM ihp_version WHERE status = 'GALLER' ORDER BY id DESC LIMIT 1").fetchone()
    return dict(r) if r else None


def utkast(conn, skapa=True, user=None):
    """Utkastet som registratorn arbetar med. Finns inget, skapas ett av den gällande planen eller av mallen."""
    forbered(conn)
    r = conn.execute("SELECT * FROM ihp_version WHERE status = 'UTKAST' ORDER BY id DESC LIMIT 1").fetchone()
    if r or not skapa:
        return dict(r) if r else None
    g = gallande(conn)
    plan = json.loads(g["plan_json"]) if g else mall(conn)
    with conn:
        cur = conn.execute("INSERT INTO ihp_version (skapad_at, skapad_av, kalla, status, plan_json) VALUES (?, ?, ?, 'UTKAST', ?)",
                           (_nu(), (user or {}).get("namn"), "GALLANDE" if g else "MALL", json.dumps(plan, ensure_ascii=False)))
    return dict(conn.execute("SELECT * FROM ihp_version WHERE id = ?", (cur.lastrowid,)).fetchone())


def saknas(plan):
    """Uppgifter som planen behöver men som inte är ifyllda: frågor till registratorn."""
    ut = []
    if plan.get("egen_plan"):
        if not (plan.get("egen_plan_ref") or "").strip():
            ut.append(("egen_plan_ref", "Var finns er egen plan? Skriv till exempel handlingsnumret eller dokumentets namn och datum."))
        return ut
    for k, _, fraga in UPPGIFTER:
        if not str(plan.get("uppgifter", {}).get(k, "")).strip():
            ut.append((k, fraga))
    return ut


def tolka_formular(form, gammal):
    """Planen från formuläret på sidan. Tal valideras; resten är text."""
    plan = json.loads(json.dumps(gammal))
    plan["egen_plan"] = form.get("egen_plan") == "1"
    plan["egen_plan_ref"] = " ".join(str(form.get("egen_plan_ref", "")).split())
    for k, _, _ in UPPGIFTER:
        if k in form:
            plan["uppgifter"][k] = str(form.get(k, "")).strip()
    for p in plan["processer"]:
        kod = p["kod"]
        tid = str(form.get(f"p_{kod}_bevarandetid", "")).strip()
        if f"p_{kod}_bevarandetid" in form:
            if tid and not (tid.isdecimal() and 0 <= int(tid) <= 200):
                raise ValueError(f"Bevarandetiden för {kod} ska vara ett antal år, eller tom för att bevara för alltid.")
            p["bevarandetid_ar"] = int(tid) if tid else None
        for falt in ("hantering", "gallringsbeslut_ref", "sekretess", "handlingstyper", "anmarkning"):
            if f"p_{kod}_{falt}" in form:
                v = str(form.get(f"p_{kod}_{falt}", "")).strip()
                if falt == "hantering" and v not in ("REGISTRERAS", "ORDNAS"):
                    raise ValueError(f"Välj hur handlingarna i {kod} hanteras.")
                p[falt] = v
    for k, _, _ in RUTINER:
        if f"r_{k}" in form:
            plan["rutiner"][k] = str(form.get(f"r_{k}", "")).strip()
    return plan


def spara_utkast(conn, plan, user):
    u = utkast(conn, user=user)
    with conn:
        conn.execute("UPDATE ihp_version SET plan_json = ?, kalla = 'MANNISKA', granskning_accepterad = 0 WHERE id = ?",
                     (json.dumps(plan, ensure_ascii=False), u["id"]))
        logg(conn, "ANVANDARE", "UPDATE", "ihp_version", u["id"], efter=json.dumps({"plan_hash": plan_hash(plan)}),
             kanal="ihp", aktor_id=str(user["id"]))
    return u["id"]


def senaste_granskning(conn, version_id, plan):
    """AI-stödets senaste granskning av just den här planen (samma innehåll), eller None."""
    r = conn.execute("SELECT * FROM ihp_ai WHERE version_id = ? AND typ = 'GRANSKA' AND plan_hash = ? "
                     "ORDER BY id DESC LIMIT 1", (version_id, plan_hash(plan))).fetchone()
    return dict(r) if r else None


def fastsla(conn, user, acceptera=False):
    """Gör utkastet till den gällande planen. Kräver att AI-stödet har granskat just det här innehållet. Hittade
    AI-stödet brister, måste registratorn uttryckligen acceptera planen ändå (acceptera=True)."""
    u = utkast(conn, skapa=False)
    if not u:
        raise ValueError("Det finns inget utkast att fastställa.")
    plan = json.loads(u["plan_json"])
    g = senaste_granskning(conn, u["id"], plan)
    if not g or g["status"] != "KLAR":
        raise ValueError("Låt AI-stödet granska planen först.")
    res = json.loads(g["resultat_json"] or "{}")
    if not res.get("foljer_lagen") and not acceptera:
        raise ValueError("AI-stödet hittade brister. Läs dem, och kryssa i att du vill fastställa planen ändå.")
    nu = _nu()
    with conn:
        conn.execute("UPDATE ihp_version SET status = 'ERSATT' WHERE status = 'GALLER'")
        conn.execute("UPDATE ihp_version SET status = 'GALLER', fastslagen_at = ?, fastslagen_av = ?, granskning_accepterad = ? "
                     "WHERE id = ?", (nu, user["namn"], 1 if not res.get("foljer_lagen") else 0, u["id"]))
        # Planen styr bevarandetiderna i systemet.
        for p in plan["processer"]:
            conn.execute("UPDATE process SET bevarandetid_ar = ?, hantering = ?, gallringsbeslut_ref = ? WHERE kod = ?",
                         (p.get("bevarandetid_ar"), p.get("hantering") or "REGISTRERAS", p.get("gallringsbeslut_ref") or None, p["kod"]))
        logg(conn, "ANVANDARE", "UPDATE", "ihp_version", u["id"],
             efter=json.dumps({"status": "GALLER", "plan_hash": plan_hash(plan), "accepterad_trots_brister": not res.get("foljer_lagen")},
                              ensure_ascii=False), kanal="ihp", aktor_id=str(user["id"]))
    _berakna_om(conn)
    return u["id"]


def _berakna_om(conn):
    """Nya bevarandetider för handlingar som inte är gallrade (gallringsspärren före sju år finns kvar i gallra)."""
    from .service import berakna_bevaras_till
    with conn:
        for h in conn.execute("SELECT id, process_kod, COALESCE(inkom_at, upprattad_at) AS d FROM handling "
                              "WHERE gallrad_at IS NULL AND process_kod IS NOT NULL").fetchall():
            if h["d"]:
                conn.execute("UPDATE handling SET bevaras_till = ? WHERE id = ?",
                             (berakna_bevaras_till(conn, h["process_kod"], h["d"]), h["id"]))


def som_markdown(plan, version):
    u = plan.get("uppgifter", {})
    rader = [f"# Informationshanteringsplan – {u.get('huvudman') or 'huvudmannen'}", "",
             f"Version {version.get('id')}. Fastställd {str(version.get('fastslagen_at') or '')[:10] or '–'}"
             + (f" av {u.get('beslutad_av')}" if u.get("beslutad_av") else "") + ".", ""]
    if plan.get("egen_plan"):
        rader += ["Huvudmannen har en egen informationshanteringsplan: " + (plan.get("egen_plan_ref") or "–") + ".",
                  "Den här sammanställningen visar bevarandetiderna som diariet använder.", ""]
    rader += ["## Uppgifter om huvudmannen", ""]
    for k, namn, _ in UPPGIFTER:
        rader += [f"{namn}: {u.get(k) or '–'}", ""]
    rader += ["## Processer och handlingar", ""]
    for p in plan.get("processer", []):
        tid = f"{p['bevarandetid_ar']} år" if p.get("bevarandetid_ar") is not None else "bevaras"
        rader += [f"## {p['kod']} {p['namn']}", "", p.get("beskrivning") or "", "",
                  f"Handlingar: {p.get('handlingstyper') or '–'}", "",
                  f"Hantering: {'registreras' if p.get('hantering') == 'REGISTRERAS' else 'hålls ordnade'}. Bevarandetid: {tid}."
                  + (f" Gallringsbeslut: {p['gallringsbeslut_ref']}." if p.get("gallringsbeslut_ref") else ""), "",
                  f"Vanlig sekretess: {p.get('sekretess') or '–'}", ""]
        if p.get("anmarkning"):
            rader += [f"Anmärkning: {p['anmarkning']}", ""]
    rader += ["## Rutiner", ""]
    for k, namn, _ in RUTINER:
        rader += [f"## {namn}", "", plan.get("rutiner", {}).get(k) or "–", ""]
    rader += ["## Lagstöd", "",
              "29 kap. 16 e och 16 f §§ skollagen, 4 kap. 1–2 §§ och 5 kap. 1–2 §§ offentlighets- och sekretesslagen, "
              "och från 2029 arkivlagen (2 a, 3, 4, 6, 8 och 10 §§).", ""]
    return "\n".join(rader)


def registrera_som_handling(conn, store, user, version_id):
    """Den gällande planen blir en upprättad handling i diariet (PDF)."""
    from .intake import ingest
    from .service import pdf_fran_markdown, fts_uppdatera
    v = conn.execute("SELECT * FROM ihp_version WHERE id = ?", (version_id,)).fetchone()
    if not v or v["status"] != "GALLER":
        raise ValueError("Bara den gällande planen kan registreras som handling.")
    if v["handling_id"]:
        raise ValueError(f"Planen är redan registrerad som handling {v['handling_id']}.")
    plan = json.loads(v["plan_json"])
    pdf = pdf_fran_markdown(som_markdown(plan, dict(v)))
    datum = str(v["fastslagen_at"] or _nu())[:10]
    hid = ingest(conn, store, pdf, f"informationshanteringsplan_{datum}.pdf", "application/pdf",
                 aktor=("ANVANDARE", str(user["id"])))
    beskr = f"Informationshanteringsplan – fastställd {datum}"
    with conn:
        conn.execute("UPDATE handling SET riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, kanal = 'EGEN', "
                     "avsandare = NULL, mottagare = NULL, beskrivning = ?, process_kod = '9.9', datum_osaker = 0 WHERE id = ?",
                     (str(v["fastslagen_at"] or _nu()), beskr, hid))
        fts_uppdatera(conn, hid, beskr)
        conn.execute("UPDATE ihp_version SET handling_id = ? WHERE id = ?", (hid, version_id))
        logg(conn, "ANVANDARE", "UPDATE", "handling", hid,
             efter=json.dumps({"riktning": "UPPRATTAD", "beskrivning": beskr, "avsandare": "", "mottagare": "", "datum": datum},
                              ensure_ascii=False), orsak="Informationshanteringsplan", aktor_id=str(user["id"]))
    return hid


# --- AI-stödet: granska eller ändra, i bakgrunden (sidan frågar tills det är klart) ---

GRANSKA_SCHEMA = {"type": "object", "properties": {
    "foljer_lagen": {"type": "boolean"},
    "brister": {"type": "array", "items": {"type": "object", "properties": {
        "avsnitt": {"type": "string"}, "problem": {"type": "string"}, "lagrum": {"type": "string"}},
        "required": ["avsnitt", "problem", "lagrum"]}},
    "fragor": {"type": "array", "items": {"type": "object", "properties": {
        "falt": {"type": "string"}, "fraga": {"type": "string"}}, "required": ["falt", "fraga"]}}},
    "required": ["foljer_lagen", "brister", "fragor"]}


def _llm(system, prompt, schema):
    """Ett anrop till den lokala språkmodellen (samma som chatten). Går att byta ut i testerna."""
    import httpx
    url = os.environ.get("LOCAL_LLM_URL", "http://127.0.0.1:8080")
    body = {"model": "local", "temperature": 0, "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "svar", "schema": schema}},
            "chat_template_kwargs": {"enable_thinking": True}}
    r = httpx.post(f"{url}/v1/chat/completions", json=body, timeout=900)
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])


LLM = _llm


def starta_ai(db_path, version_id, typ, fraga="", vanta=False):
    """Starta AI-stödets granskning (GRANSKA) eller ändring (ANDRA) av en version. Returnerar jobbets id."""
    from .db import connect
    conn = connect(db_path)
    try:
        forbered(conn)
        v = conn.execute("SELECT plan_json FROM ihp_version WHERE id = ?", (version_id,)).fetchone()
        if not v:
            raise ValueError("Planen finns inte.")
        from datetime import timedelta
        from .service import stockholm_now
        # Samma tidszon som skapad_at (_nu), inte serverns egen klocka (slutgranskningen 2026-10-17).
        if conn.execute("SELECT 1 FROM ihp_ai WHERE status = 'KOR' AND skapad_at > ?",
                        ((stockholm_now() - timedelta(minutes=30)).isoformat(),)).fetchone():
            raise ValueError("AI-stödet arbetar redan med planen. Vänta tills det är klart.")
        plan = json.loads(v["plan_json"])
        with conn:
            cur = conn.execute("INSERT INTO ihp_ai (version_id, typ, status, fraga, plan_hash, skapad_at) VALUES (?, ?, 'KOR', ?, ?, ?)",
                               (version_id, typ, fraga, plan_hash(plan), _nu()))
        jid = cur.lastrowid
    finally:
        conn.close()
    t = threading.Thread(target=_kor_ai, args=(db_path, jid), daemon=True)
    t.start()
    if vanta or os.environ.get("DIARIUM_JOBB_SYNKRONT") == "1":
        t.join()
    return jid


def _kor_ai(db_path, jid):
    from .db import connect
    conn = connect(db_path)
    try:
        j = conn.execute("SELECT * FROM ihp_ai WHERE id = ?", (jid,)).fetchone()
        v = conn.execute("SELECT * FROM ihp_version WHERE id = ?", (j["version_id"],)).fetchone()
        plan = json.loads(v["plan_json"])
        try:
            if j["typ"] == "GRANSKA":
                # Det som redan saknas frågar sidan om. AI-stödet ska inte fråga samma sak en gång till.
                redan = [k for k, _ in saknas(plan)]
                res = LLM(GRANSKA_SYSTEM, "Uppgifter som registratorn redan har fått frågor om (fråga inte om dem, och räkna "
                          "dem inte som brister): " + (", ".join(redan) or "inga") + ".\nFältnamnen för frågor är nycklarna i "
                          "planens uppgifter, eller processens kod.\n\nPlanen:\n" + json.dumps(plan, ensure_ascii=False), GRANSKA_SCHEMA)
                res = {"foljer_lagen": bool(res.get("foljer_lagen")), "brister": list(res.get("brister") or [])[:20],
                       "fragor": [f for f in list(res.get("fragor") or [])[:20] if f.get("falt") not in redan]}
                if res["brister"]:
                    res["foljer_lagen"] = False
            else:
                schema = {"type": "object", "properties": {"plan": {"type": "object"}, "andringar": {"type": "string"},
                                                           "fragor": {"type": "array", "items": {"type": "string"}}},
                          "required": ["plan", "andringar", "fragor"]}
                svar = LLM(ANDRA_SYSTEM, "Instruktion: " + (j["fraga"] or "") + "\n\nPlanen:\n" + json.dumps(plan, ensure_ascii=False), schema)
                ny = _sammanfoga(plan, svar.get("plan") or {})
                res = {"plan": ny, "andringar": str(svar.get("andringar", ""))[:1500], "fragor": list(svar.get("fragor") or [])[:20]}
            with conn:
                conn.execute("UPDATE ihp_ai SET status = 'KLAR', resultat_json = ?, klar_at = ? WHERE id = ?",
                             (json.dumps(res, ensure_ascii=False), _nu(), jid))
                logg(conn, "AI", "UPDATE", "ihp_ai", jid, efter=json.dumps({"typ": j["typ"]}), kanal="ihp")
        except Exception as e:
            with conn:
                conn.execute("UPDATE ihp_ai SET status = 'FEL', resultat_json = ?, klar_at = ? WHERE id = ?",
                             (json.dumps({"fel": str(e)[:300]}, ensure_ascii=False), _nu(), jid))
    finally:
        conn.close()


def _sammanfoga(gammal, ny):
    """AI-stödets plan, men bara de fält som finns i planen: inga nya processer eller okända fält."""
    ut = json.loads(json.dumps(gammal))
    for k in ("egen_plan_ref",):
        if isinstance(ny.get(k), str):
            ut[k] = ny[k]
    for k in ut.get("uppgifter", {}):
        v = (ny.get("uppgifter") or {}).get(k)
        if isinstance(v, str):
            ut["uppgifter"][k] = v
    nya_p = {p.get("kod"): p for p in (ny.get("processer") or []) if isinstance(p, dict)}
    for p in ut.get("processer", []):
        q = nya_p.get(p["kod"])
        if not q:
            continue
        for falt in ("hantering", "gallringsbeslut_ref", "sekretess", "handlingstyper", "anmarkning", "beskrivning"):
            if isinstance(q.get(falt), str):
                p[falt] = q[falt] if falt != "hantering" or q[falt] in ("REGISTRERAS", "ORDNAS") else p[falt]
        if "bevarandetid_ar" in q and (q["bevarandetid_ar"] is None or (isinstance(q["bevarandetid_ar"], int) and 0 <= q["bevarandetid_ar"] <= 200)):
            p["bevarandetid_ar"] = q["bevarandetid_ar"]
    for k in ut.get("rutiner", {}):
        v = (ny.get("rutiner") or {}).get(k)
        if isinstance(v, str):
            ut["rutiner"][k] = v
    return ut


def godkann_ai_andring(conn, user, jid):
    """Registratorn godkänner AI-stödets ändring: den blir det nya utkastet (som sedan granskas och fastställs)."""
    j = conn.execute("SELECT * FROM ihp_ai WHERE id = ? AND typ = 'ANDRA' AND status = 'KLAR'", (jid,)).fetchone()
    if not j:
        raise ValueError("Förslaget finns inte, eller är redan hanterat.")
    res = json.loads(j["resultat_json"])
    with conn:
        conn.execute("UPDATE ihp_version SET plan_json = ?, kalla = 'AI', granskning_accepterad = 0 WHERE id = ?",
                     (json.dumps(res["plan"], ensure_ascii=False), j["version_id"]))
        conn.execute("UPDATE ihp_ai SET status = 'GODKAND' WHERE id = ?", (jid,))
        logg(conn, "ANVANDARE", "UPDATE", "ihp_version", j["version_id"],
             efter=json.dumps({"ai_andring_godkand": jid}), kanal="ihp", aktor_id=str(user["id"]))


def avsla_ai_andring(conn, user, jid):
    with conn:
        conn.execute("UPDATE ihp_ai SET status = 'AVSLAGEN' WHERE id = ? AND typ = 'ANDRA' AND status = 'KLAR'", (jid,))
        logg(conn, "ANVANDARE", "UPDATE", "ihp_ai", jid, efter=json.dumps({"avslagen": True}), kanal="ihp", aktor_id=str(user["id"]))


def skillnader(gammal, ny):
    """Vad AI-stödets förslag ändrar, för sidan: [(fält, före, efter)]."""
    ut = []
    for k, namn, _ in UPPGIFTER:
        a, b = gammal["uppgifter"].get(k, ""), ny["uppgifter"].get(k, "")
        if a != b:
            ut.append((namn, a or "–", b or "–"))
    gp = {p["kod"]: p for p in gammal["processer"]}
    for p in ny["processer"]:
        g = gp.get(p["kod"], {})
        for falt, namn in (("bevarandetid_ar", "bevarandetid (år)"), ("hantering", "hantering"), ("gallringsbeslut_ref", "gallringsbeslut"),
                           ("sekretess", "sekretess"), ("handlingstyper", "handlingar"), ("anmarkning", "anmärkning"), ("beskrivning", "beskrivning")):
            if g.get(falt) != p.get(falt):
                ut.append((f"{p['kod']} {p['namn']}: {namn}", "–" if g.get(falt) in (None, "") else str(g.get(falt)),
                           "–" if p.get(falt) in (None, "") else str(p.get(falt))))
    for k, namn, _ in RUTINER:
        if gammal["rutiner"].get(k) != ny["rutiner"].get(k):
            ut.append((namn, gammal["rutiner"].get(k) or "–", ny["rutiner"].get(k) or "–"))
    return ut
