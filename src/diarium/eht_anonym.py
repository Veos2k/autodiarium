"""Anonyma elevärenden (användaren 2026-10-25, docs/plan/2026-10-25_larm_anonyma_elevarenden_statistik.md).

Huvudmannen har ansvar för verksamheten och ska kunna följa vad som händer, och revisorn granskar. Båda ser ett avslutat
elevärende först när det är anonymiserat: "När elevärendet är klart och anonymiserat kan huvudmannen klicka in och se
hela ärendet." Fram till dess syns bara ärendenummer, rubrik (utan klass och namn) och datum, i en egen lista.

Anonymiseringen sparas som en kopia i arende.anonym (JSON), aldrig i själva ärendet:
1. Koden byter deltagarnas namn mot Elev A, Personal A, Vårdnadshavare A osv., och för- och efternamn i skolregistret
   mot [namn]. Klasser (7A), e-postadresser, telefonnummer och personnummer tas bort.
2. AI-stödet läser det som är kvar och listar det som fortfarande kan peka ut någon (namn, smeknamn, platser,
   ovanliga detaljer). Koden byter ut varje sådan text mot [borttaget]. AI-stödet skriver aldrig om texten.
3. Svarar inte AI-stödet väntar anonymiseringen och görs senare (agentens slinga, vantande). Hellre ingen kopia än en
   med namn.
Filerna och handlingarnas text följer aldrig med: bara hur många handlingar ärendet har."""
import json
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from . import eht_mallar as M

VANTA = 240  # sekunder för AI-stödets svar
BORTTAGET = "[borttaget]"
_KLASS = re.compile(r"\b(?:(?:åk|årskurs|klass)\s?)?\d{1,2}\s?[A-ZÅÄÖ]{1,2}\b")
_EPOST = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PNR = re.compile(r"\b(?:19|20)?\d{6}[-+]?\d{4}\b")
_TEL = re.compile(r"(?<!\d)(?:\+46|0)[\d\s-]{7,13}\d(?!\d)")
_ROLL_NAMN = {"ELEV": "Elev", "PERSONAL": "Personal", "VARDNADSHAVARE": "Vårdnadshavare", "MOTPART": "Motpart"}
_FLERTAL = {"Elev": "elever", "Personal": "personal", "Vårdnadshavare": "vårdnadshavare", "Motpart": "motparter"}
SYSTEM = ("Du hjälper en skola att anonymisera ett avslutat elevärende innan huvudmannen och revisorn läser det. "
          "Svara bara med JSON.")


def _nu():
    return datetime.now(ZoneInfo("Europe/Stockholm"))


def _ersatt_ord(text, ord_, med):
    """Byt ut ord_ (helt ord, samma stavning) mot med."""
    return re.sub(r"(?<![\wÅÄÖåäö])" + re.escape(ord_) + r"(?![\wÅÄÖåäö])", med, text)


def pseudonymer(conn, aid):
    """{namn eller namndel: pseudonym}: ärendets deltagare får Elev A, Personal A osv. (samma bokstav för hela namnet,
    förnamnet och efternamnet), alla andra i skolregistret [namn]. Längst först, så att hela namn byts före delar."""
    karta = {}
    for d, pseudo in _med_pseudo(conn, aid):
        delar = [d["namn"].strip()] + [x for x in re.split(r"[\s-]+", d["namn"].strip()) if len(x) >= 2]
        delar += [x for x in (d["fornamn"], d["efternamn"]) if x and len(x) >= 2]
        for x in delar:
            karta.setdefault(x, pseudo)
    for p in conn.execute("SELECT namn, fornamn, efternamn FROM person"):
        for x in [p["namn"]] + [y for y in (p["fornamn"], p["efternamn"]) if y] + re.split(r"\s+", p["namn"] or ""):
            if x and len(x) >= 2 and x[:1].isupper():
                karta.setdefault(x.strip(), "[namn]")
    return dict(sorted(karta.items(), key=lambda kv: -len(kv[0])))


def tvatta(text, karta):
    """Steg 1: koden byter namn, klasser, e-post, telefon och personnummer."""
    t = str(text or "")
    t = _EPOST.sub(BORTTAGET, t)
    t = _PNR.sub(BORTTAGET, t)
    t = _TEL.sub(BORTTAGET, t)
    for namn, pseudo in karta.items():
        t = _ersatt_ord(t, namn, pseudo)
    return _KLASS.sub("[klass]", t)


def tvatta_rubrik(conn, rubrik):
    """Rubriken i listan över elevärenden som inte är anonymiserade än: utan klass och namn ur skolregistret."""
    karta = {k: "[namn]" for k in pseudonymer(conn, 0)}
    return tvatta(rubrik, karta)


def _deltagar_pseudo(conn, aid):
    """{deltagarens id: pseudonym}, i samma ordning som pseudonymer(). Fältet Vilka är inblandade? sparar deltagarnas
    id; utan detta stod "1, 2" i den anonymiserade kopian (2026-10-25)."""
    return {str(i): pseudo for d, pseudo in _med_pseudo(conn, aid) for i in d["ids"]}


def _med_pseudo(conn, aid):
    """[(deltagaren, pseudonym)]: ärendets deltagare i tur och ordning, sedan de andra inblandade i händelsen (eleverna
    som utsatte någon eller såg det står i den utsatta elevens ärende, användaren 2026-11-02). Samma person en gång."""
    if not aid:
        return []
    from .eht import handelse_inblandade
    andra = {i: d for d in handelse_inblandade(conn, aid) for i in d["ids"]}
    ut, raknare, sedda = [], {}, set()
    rader = [dict(d) for d in conn.execute("SELECT d.id, d.roll, d.namn, d.person_id, p.fornamn, p.efternamn FROM arende_deltagare d "
                                           "LEFT JOIN person p ON p.id = d.person_id WHERE d.arende_id = ? ORDER BY d.id", (aid,))]
    for d in handelse_inblandade(conn, aid):
        if d["arende_id"] != aid:
            p = conn.execute("SELECT fornamn, efternamn FROM person WHERE id = ?", (d["person_id"],)).fetchone() if d["person_id"] else None
            rader.append({**d, "fornamn": p["fornamn"] if p else None, "efternamn": p["efternamn"] if p else None})
    for d in rader:
        if d["roll"] not in _ROLL_NAMN or not (d["namn"] or "").strip():
            continue
        ids = andra[d["id"]]["ids"] if d["id"] in andra else [d["id"]]
        if any(i in sedda for i in ids):
            continue
        sedda.update(ids)
        n = raknare[d["roll"]] = raknare.get(d["roll"], 0) + 1
        ut.append(({**d, "ids": ids}, f"{_ROLL_NAMN[d['roll']]} {chr(64 + n) if n <= 26 else n}"))
    return ut


def _texter(conn, a):
    """Allt i ärendet som huvudmannen och revisorn får läsa, som (nyckel, etikett, värde)."""
    from .service import ARENDE_TYPER
    ut = []
    pseudo = _deltagar_pseudo(conn, a["id"])
    if a["anmalan_data"]:
        d = json.loads(a["anmalan_data"]) or {}
        if d.get("sort"):
            ut.append(("anmalan.sort", "Sort", d["sort"]))
        if d.get("sammanfattning"):
            ut.append(("anmalan.sammanfattning", "Anmälan i korthet", d["sammanfattning"]))
    for u in conn.execute("SELECT id, mall, text, klar_at, data FROM arende_uppgift WHERE arende_id = ? ORDER BY id", (a["id"],)):
        varden = (json.loads(u["data"]) if u["data"] else {}).get("varden") or {}
        if u["mall"] not in M.MALLAR or not varden:
            continue
        for f in M.MALLAR[u["mall"]]["falt"]:
            v = varden.get(f["namn"])
            if f["typ"] == "rader":
                for i, rad in enumerate(v or []):
                    for uf in f["falt"]:
                        if (rad or {}).get(uf["namn"]):
                            ut.append((f"u{u['id']}.{f['namn']}.{i}.{uf['namn']}", f"{f.get('rad', f['etikett'])} {i + 1}: "
                                       f"{uf['etikett']}", rad[uf["namn"]]))
            elif isinstance(v, list) and v and f["typ"] == "deltagare":
                ut.append((f"u{u['id']}.{f['namn']}", f["etikett"],
                           ", ".join(pseudo.get(str(x), "en deltagare") for x in v)))
            elif isinstance(v, list) and v:
                ut.append((f"u{u['id']}.{f['namn']}", f["etikett"], ", ".join(str(x) for x in v)))
            elif v:
                ut.append((f"u{u['id']}.{f['namn']}", f["etikett"], str(v)))
    if a["avslut_anteckning"]:
        ut.append(("avslut", "Vad som utreddes och gjordes", a["avslut_anteckning"]))
    return ut


async def _ai_strangar(texter, llm=None):
    """Steg 2: AI-stödet listar text som fortfarande kan peka ut någon. None om det inte svarade."""
    import asyncio
    if not texter:
        return []
    prompt = ("Texten nedan är ur ett avslutat elevärende. Namn på deltagarna är redan utbytta mot Elev A, Personal A, "
              "[namn] och liknande. Lista varje ord eller fras som fortfarande kan peka ut en person: namn, smeknamn, "
              "initialer med namn, klass, adress, telefon, en namngiven plats utanför skolan, eller en ovanlig detalj "
              "som bara gäller en person. Skriv varje sak exakt som den står i texten. Lista inte Elev A, Personal A, "
              "[namn], [klass], vanliga ord, datum eller platser i skolan (matsalen, skolgården). Tom lista om inget "
              "finns.\n\n" + "\n".join(f"- {v}" for _, _, v in texter)[:12000])
    schema = {"type": "object", "properties": {"strangar": {"type": "array", "items": {"type": "string"}}},
              "required": ["strangar"]}
    if llm is None:
        from .agent import ask_llm
        llm = lambda p, s, sc: ask_llm(p, s, sc, tank=False)  # noqa: E731
    try:
        svar = await asyncio.wait_for(llm(prompt, SYSTEM, schema), VANTA)
        if isinstance(svar, str):
            svar = json.loads(svar)
    except Exception as e:  # noqa: BLE001 – utan AI-svar väntar anonymiseringen
        print(f"eht_anonym: inget svar: {type(e).__name__}: {e}", file=sys.stderr)
        return None
    if not isinstance(svar, dict):
        return None
    return [s.strip() for s in svar.get("strangar") or [] if isinstance(s, str) and len(s.strip()) >= 2][:200]


async def anonymisera(conn, aid, llm=None):
    """Gör den anonyma kopian av ett avslutat elevärende. Returnerar True när den är sparad, False när AI-stödet inte
    svarade (då görs det senare)."""
    from .service import ARENDE_TYPER, ELEVARENDE_TYPER
    a = conn.execute("SELECT * FROM arende WHERE id = ?", (aid,)).fetchone()
    if not a or a["typ"] not in ELEVARENDE_TYPER or a["status"] != "AVSLUTAD":
        return False
    karta = pseudonymer(conn, aid)
    texter = [(k, e, tvatta(v, karta)) for k, e, v in _texter(conn, a)]
    strangar = await _ai_strangar(texter, llm)
    if strangar is None:
        return False
    skydd = set(karta.values()) | {"[klass]", BORTTAGET, "[namn]"}
    # Varje sak AI-stödet hittade byts ut, och dess ord med stor bokstav var för sig: koden kan redan ha bytt en del av
    # den (till exempel efternamnet), och då hittas resten bara som ett eget ord.
    ord_ = {w for s in strangar for w in re.findall(r"[A-ZÅÄÖ][\wåäöÅÄÖ-]{2,}", s)}
    skydd_ord = {w for p in skydd for w in p.split()}

    def rensa(t):
        for s in sorted(set(strangar), key=len, reverse=True):
            if s not in skydd:
                t = t.replace(s, BORTTAGET)
        for w in sorted(ord_ - skydd_ord, key=len, reverse=True):
            t = _ersatt_ord(t, w, BORTTAGET)
        return t
    rensat = {k: rensa(v) for k, _, v in texter}
    etiketter = {k: e for k, e, _ in texter}
    steg = []
    for u in conn.execute("SELECT id, mall, text, klar_at FROM arende_uppgift WHERE arende_id = ? ORDER BY id", (aid,)):
        titel = M.MALLAR[u["mall"]]["titel"] if u["mall"] in M.MALLAR else "Uppgift"
        falt = [(etiketter[k], rensat[k]) for k in rensat if k.startswith(f"u{u['id']}.")]
        steg.append({"titel": titel, "klar": (u["klar_at"] or "")[:10] or None, "falt": falt})
    roller = {}
    for d in conn.execute("SELECT roll FROM arende_deltagare WHERE arende_id = ? ORDER BY id", (aid,)):
        if d["roll"] in _ROLL_NAMN:
            roller[_ROLL_NAMN[d["roll"]]] = roller.get(_ROLL_NAMN[d["roll"]], 0) + 1
    from .soklista import handlingar_i_arendet
    kopia = {
        "arende_nr": a["arende_nr"], "typ": ARENDE_TYPER.get(a["typ"], a["typ"]), "rubrik": rensa(tvatta(a["rubrik"], karta)),
        "inkom": (a["oppnad_at"] or "")[:10], "avslutad": (a["avslutad_at"] or "")[:10],
        "anmalan": [(etiketter[k], rensat[k]) for k in rensat if k.startswith("anmalan.")],
        "deltagare": [f"{n} {_FLERTAL.get(r, r.lower()) if n > 1 else r.lower()}" for r, n in roller.items()],
        "steg": steg, "avslut": rensat.get("avslut", ""),
        "handlingar": conn.execute("SELECT " + handlingar_i_arendet(str(int(aid)))).fetchone()[0],
        "ai_fann": len(set(strangar) - skydd),
    }
    from .db import logg
    with conn:
        conn.execute("UPDATE arende SET anonym = ?, anonymiserad_at = ? WHERE id = ?",
                     (json.dumps(kopia, ensure_ascii=False), _nu().isoformat(timespec="seconds"), aid))
        logg(conn, "AI", "UPDATE", "arende", aid, efter=json.dumps({"anonymiserad": True}), kanal="anonym", aktor_id="AI")
    return True


_SENAST = {}


async def vantande(conn, llm=None, max_antal=2):
    """Avslutade elevärenden utan anonym kopia (agentens slinga, och efter avslutet). Ett ärende som AI-stödet inte
    svarade för väntar 10 minuter innan nästa försök. Returnerar antalet som blev klara."""
    import time
    from .service import ELEVARENDE_TYPER
    klara = 0
    for (aid,) in conn.execute(f"SELECT id FROM arende WHERE status = 'AVSLUTAD' AND anonymiserad_at IS NULL AND typ IN "
                               f"({','.join('?' * len(ELEVARENDE_TYPER))}) ORDER BY id", ELEVARENDE_TYPER).fetchall():
        if klara >= max_antal or time.monotonic() - _SENAST.get(aid, -1e9) < 600:
            continue
        _SENAST[aid] = time.monotonic()
        if await anonymisera(conn, aid, llm):
            klara += 1
    return klara


def nollstall(conn, aid):
    """Ärendet öppnades igen: kopian gäller inte längre."""
    with conn:
        conn.execute("UPDATE arende SET anonym = NULL, anonymiserad_at = NULL WHERE id = ?", (aid,))


def lista(conn):
    """Elevärendena för huvudmannen och revisorn: (anonymiserade, övriga). De övriga bara med nummer, tvättad rubrik,
    typ och datum."""
    from .service import ARENDE_TYPER, ELEVARENDE_TYPER
    karta = {k: "[namn]" for k in pseudonymer(conn, 0)}
    rader = conn.execute(f"SELECT id, arende_nr, rubrik, typ, status, oppnad_at, avslutad_at, anonymiserad_at, anonym "
                         f"FROM arende WHERE typ IN ({','.join('?' * len(ELEVARENDE_TYPER))}) ORDER BY id DESC",
                         ELEVARENDE_TYPER).fetchall()
    klara, ovriga = [], []
    for r in rader:
        rad = {"id": r["id"], "arende_nr": r["arende_nr"], "typ": ARENDE_TYPER.get(r["typ"], r["typ"]),
               "inkom": (r["oppnad_at"] or "")[:10], "avslutad": (r["avslutad_at"] or "")[:10],
               "oppet": r["status"] == "OPPEN"}
        if r["anonymiserad_at"]:
            klara.append({**rad, "rubrik": (json.loads(r["anonym"]) or {}).get("rubrik", "")})
        else:
            ovriga.append({**rad, "rubrik": tvatta(r["rubrik"], karta)})
    return klara, ovriga
