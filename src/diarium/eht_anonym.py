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
KLASS = "[klass]"
KLASS_VISAS = "klass dold"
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
    """Byt ut ord_ (helt ord) mot med. Fångar svensk genitiv (-s / 's / :s), VERSALER och hela flerordsnamn
    skiftlägesokänsligt, utan att råka byta ut korta gemena vanliga ord som 'bo', 'hans' eller 'klara'."""
    genitiv = r"(?:[:']?[sS])?" if ord_ and ord_[-1].lower() not in "sxz" else ""
    varianter = [re.escape(ord_)]
    if ord_.upper() != ord_:
        varianter.append(re.escape(ord_.upper()))
    flaggor = re.IGNORECASE if " " in ord_ else 0
    monster = r"(?<![\wÅÄÖåäö])(?:" + "|".join(varianter) + r")(" + genitiv + r")(?![\wÅÄÖåäö])"
    if not genitiv:
        return re.sub(monster, med, text, flags=flaggor)

    def _byt(m):
        if m.group(1):
            return f"{med}:s" if not med.startswith("[") else med
        return med
    return re.sub(monster, _byt, text, flags=flaggor)


def _deltagar_karta(conn, aid):
    """{namn eller namndel: pseudonym} för ärendets egna deltagare."""
    karta = {}
    for d, pseudo in _med_pseudo(conn, aid):
        delar = [d["namn"].strip()] + [x for x in re.split(r"[\s-]+", d["namn"].strip()) if len(x) >= 2]
        delar += [x for x in (d["fornamn"], d["efternamn"]) if x and len(x) >= 2]
        for x in delar:
            karta.setdefault(x, pseudo)
    return karta


def pseudonymer(conn, aid):
    """{namn eller namndel: pseudonym}: ärendets deltagare får Elev A, Personal A osv. (samma bokstav för hela namnet,
    förnamnet och efternamnet), alla andra i skolregistret [namn]. Längst först, så att hela namn byts före delar."""
    karta = _deltagar_karta(conn, aid)
    for p in conn.execute("SELECT namn, fornamn, efternamn FROM person"):
        for x in [p["namn"]] + [y for y in (p["fornamn"], p["efternamn"]) if y] + re.split(r"[\s-]+", p["namn"] or ""):
            if x and len(x) >= 2 and x[:1].isupper():
                karta.setdefault(x.strip(), "[namn]")
    # Klassnamn ur skolregistret ("Förskola Ekorren") kan peka ut en elev, som 7A. De blir [klass] i all anonymisering
    # (K13, granskningen 2026-11-18, F5). _KLASS hittar bara klasser som 7A och åk 7.
    for k in _klassnamn(conn):
        if k and len(k.strip()) >= 2:
            karta.setdefault(k.strip(), KLASS)
    return _langst_forst(karta)


def _klassnamn(conn):
    """Klasserna i registret och i ärendena: en klass som ingen går i längre står kvar i de gamla ärendena."""
    return [r[0] for r in conn.execute("SELECT klass FROM person WHERE klass IS NOT NULL UNION "
                                       "SELECT enhet FROM arende_deltagare WHERE roll IN ('ELEV', 'KLASS') AND enhet IS NOT NULL")]


def _langst_forst(karta):
    return dict(sorted(karta.items(), key=lambda kv: -len(kv[0])))


def utan_klass_och_kon(conn, varde):
    """En sparad kopia (anonymiserat elevärende, tvättad klagomålstext) från före K13 kan ha kvar ett klassnamn ur
    registret, och en från före 2026-12-22 ord som visar kön. De byts när kopian visas: inget sparat skrivs om och AI-stödet behövs inte (granskningen
    2026-11-18). Strängar, listor och dict, som json.loads ger dem."""
    klasser = sorted({k.strip() for k in _klassnamn(conn)
                      if k and len(k.strip()) >= 2}, key=len, reverse=True)
    # Bara hela ord: klassen "FA" gjorde "knuffade" till "knuf[klass]de" (genomgången 2026-12-05, G9).
    monster = re.compile(r"(?<![\wÅÄÖåäö])(?:" + "|".join(re.escape(k) for k in klasser) + r")(?![\wÅÄÖåäö])",
                         re.IGNORECASE) if klasser else None

    def byt(v):
        if isinstance(v, str):
            return utan_kon(monster.sub(KLASS, v) if monster else v)
        if isinstance(v, list):
            return [byt(x) for x in v]
        if isinstance(v, dict):
            return {k: byt(x) for k, x in v.items()}
        return v
    return byt(varde)


_ORD = re.compile(r"\w+")
_BOKSTAVER = re.compile(r"[^\W\d]+")


def _ord_i(text):
    """Orden i texten med små bokstäver, också utan genitivens s ("Lindas" ger lindas och linda), och utan siffror som
    sitter ihop med ordet (tvatta() tar bort ett telefonnummer före namnen)."""
    t = str(text or "")
    ut = {o.lower() for o in _ORD.findall(t) + _BOKSTAVER.findall(t)}
    return ut | {o[:-1] for o in ut if o.endswith("s")}


def namnindex(karta):
    """{första ordet i namnet: [(plats i kartan, namn)]}, för _kan_finnas."""
    ut = {}
    for plats, namn in enumerate(karta):
        m = _ORD.match(namn)
        ut.setdefault(m.group().lower() if m else None, []).append((plats, namn))
    return ut


def _kan_finnas(ord_, karta, index):
    """De namn ur kartan som kan stå i en text med orden ord_, i kartans ordning. tvatta() byter bara hela ord, så ett
    namn vars första ord inte finns i texten kan inte ge någon träff. En lista med tusentals rubriker och ett helt
    skolregister gick annars igenom varje namn för varje rubrik (P7, 2026-12-22)."""
    # Orden som bytena själva sätter in räknas med, så att resultatet är exakt som med hela kartan.
    ord_ = ord_ | {n.lower() for n in _ROLL_NAMN.values()} | {"namn", "klass", "borttaget", None}
    return {namn: karta[namn] for _, namn in sorted(x for o in ord_ for x in index.get(o, ()))}


# Kön pekar ut en elev i en liten klass (beslut av användaren 2026-12-22, AH6 i docs/plan/2026-12-16_huvudman_forhand.md).
# Orden byts så att meningen fortfarande går att läsa. "modern", "mor", "far" och "man" betyder också annat och står inte
# med. "barn" och "syskon" är ett-ord: "min son" blir "mitt barn".
_ETT = {"min": "mitt", "din": "ditt", "sin": "sitt", "en": "ett", "vår": "vårt", "er": "ert"}
KON_ORD = {
    "han": "hen", "hon": "hen", "honom": "hen", "henne": "hen", "hans": "hens", "hennes": "hens",
    **{f"{o}{a}": f"elev{b}" for o in ("pojk", "flick", "kill", "tjej")
       for a, b in (("ar", "er"), ("or", "er"), ("arna", "erna"), ("orna", "erna"), ("er", "er"), ("erna", "erna"))},
    "pojke": "elev", "pojken": "eleven", "flicka": "elev", "flickan": "eleven", "kille": "elev", "killen": "eleven",
    "tjej": "elev", "tjejen": "eleven",
    "son": "barn", "sonen": "barnet", "söner": "barn", "sönerna": "barnen",
    "dotter": "barn", "dottern": "barnet", "döttrar": "barn", "döttrarna": "barnen",
    **{f"{p}{o}": "syskon" for p in ("", "lille", "stor", "små", "tvilling") for o in ("bror", "bröder")},
    **{f"{p}{o}": "syskon" for p in ("", "lilla", "stora", "små", "tvilling") for o in ("syster", "systrar")},
    "storebror": "syskon", "brodern": "syskonet", "systern": "syskonet", "lillebrodern": "syskonet", "storebrodern": "syskonet",
    "lillasystern": "syskonet", "storasystern": "syskonet", "bröderna": "syskonen", "systrarna": "syskonen",
    "mamma": "förälder", "mamman": "föräldern", "pappa": "förälder", "pappan": "föräldern", "fadern": "föräldern",
    "pojkvän": "partner", "pojkvännen": "partnern", "flickvän": "partner", "flickvännen": "partnern",
    "kvinna": "person", "kvinnan": "personen", "mannen": "personen",
}
_KON = re.compile(r"\b(?:(min|din|sin|en|vår|er) (?=(?:son|dotter|\w*bror|\w*syster)\b))?(?:(han|hon)(?: ?/ ?| eller )(?:han|hon)|"
                  r"(honom|henne)(?: ?/ ?| eller )(?:honom|henne)|(hans|hennes)(?: ?/ ?| eller )(?:hans|hennes)|("
                  + "|".join(sorted(KON_ORD, key=len, reverse=True)) + r")(s?))\b", re.IGNORECASE)


def utan_kon(text):
    """Texten utan ord som visar någons kön: han och hon blir hen, pojken och flickan blir eleven."""
    def byt(m):
        ett, *par, ord_, s = m.groups()
        bas = ord_ or next(p for p in par if p)
        ny = KON_ORD[bas.lower()] + (s or "")
        if ett:
            ny = f"{_ETT[ett.lower()]} {ny}"
        return ny[0].upper() + ny[1:] if m.group()[0].isupper() else ny
    return _KON.sub(byt, text)


# "Hans" mitt i en mening, eller följt av ett efternamn, är ett namn.
_HANS_NAMN = re.compile(r"(?<=[\w,:] )Hans\b|\bHans (?=[A-ZÅÄÖ])")


def utan_kon_ai(varde, kalla=""):
    """Det AI-stödet har skrivit (text, lista eller dict) utan ord som visar kön, innan det sparas eller föreslås. Kön
    avslöjar vem det gäller och är svårt att maska i en begäran (användaren 2026-12-22). Till skillnad från tvatta() står
    namnen kvar här, så heter någon i texten eller kalla Hans byts inte Hans."""
    if isinstance(varde, dict):
        return {k: utan_kon_ai(v, kalla) for k, v in varde.items()}
    if isinstance(varde, list):
        return [utan_kon_ai(v, kalla) for v in varde]
    if not isinstance(varde, str):
        return varde
    if _HANS_NAMN.search(varde) or _HANS_NAMN.search(kalla or ""):
        return "Hans".join(utan_kon(d) for d in re.split(r"\bHans\b", varde))
    return utan_kon(varde)


def kon_kvar(text):
    """Orden i texten som visar någons kön, varje ord en gång."""
    return list(dict.fromkeys(m.group() for m in _KON.finditer(str(text or ""))))


def tvatta(text, karta):
    """Steg 1: koden byter namn, klasser, e-post, telefon och personnummer, och ord som visar kön."""
    t = str(text or "")
    t = _EPOST.sub(BORTTAGET, t)
    t = _PNR.sub(BORTTAGET, t)
    t = _TEL.sub(BORTTAGET, t)
    for namn, pseudo in karta.items():
        t = _ersatt_ord(t, namn, pseudo)
    # Ett annat förnamn framför ett efternamn som en deltagare har: en annan person i samma familj ("Lena Rask" blev
    # "[namn] Elev 3", H4 i genomgången 2026-11-15). Hela namnet blir [namn].
    egna = set(karta.values()) - {"[namn]", KLASS}
    t = re.sub(r"\[namn\] (?:" + "|".join(re.escape(p) for p in sorted(egna, key=len, reverse=True))
               + r")(?![\wÅÄÖåäö])", "[namn]", t) if egna else t
    # Förnamn och efternamn som bytts var för sig blir ett [namn], inte "[namn] [namn]" (genomgången 2026-11-15, K1).
    t = re.sub(r"\[namn\](?: \[namn\])+", "[namn]", t)
    return utan_kon(_KLASS.sub("[klass]", t))


def tvatta_rubrik(conn, rubrik):
    """Rubriken i listan över elevärenden som inte är anonymiserade än: utan klass och namn ur skolregistret."""
    karta = pseudonymer(conn, 0)  # utan ärende: bara [namn] och [klass] (K13)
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
    rader = [dict(d) for d in conn.execute("SELECT d.id, d.roll, d.del_roll, d.namn, d.person_id, p.fornamn, p.efternamn FROM arende_deltagare d "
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
    if a["rubrik"]:
        ut.append(("rubrik", "Rubrik", a["rubrik"]))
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


async def _ai_strangar(texter, llm=None, vad="ett avslutat elevärende"):
    """Steg 2: AI-stödet listar text som fortfarande kan peka ut någon. None om det inte svarade.
    Långa ärenden delas upp i bitar om högst 12 000 tecken så att slutet aldrig hoppas över."""
    import asyncio
    if not texter:
        return []
    inledning = (f"Texten nedan är ur {vad}. Namn på deltagarna är redan utbytta mot Elev A, Elev 17, Personal A, "
                 "[namn] och liknande. Lista varje ord eller fras som fortfarande kan peka ut en person: namn, smeknamn, "
                 "initialer med namn, klass, adress, telefon, en namngiven plats utanför skolan, eller en ovanlig detalj "
                 "som bara gäller en person. Skriv varje sak exakt som den står i texten. Lista inte Elev A, Elev 17, Personal A, "
                 "[namn], [klass], vanliga ord, datum eller platser i skolan (matsalen, skolgården). Tom lista om inget "
                 "finns.\n\n")
    rader = []
    for _, _, v in texter:
        rad = f"- {v}"
        for i in range(0, len(rad), 12000):
            rader.append(rad[i:i + 12000])
    bitar, aktuell, langd = [], [], 0
    for rad in rader:
        if aktuell and langd + len(rad) + 1 > 12000:
            bitar.append("\n".join(aktuell))
            aktuell, langd = [], 0
        aktuell.append(rad)
        langd += len(rad) + 1
    if aktuell:
        bitar.append("\n".join(aktuell))
    schema = {"type": "object", "properties": {"strangar": {"type": "array", "items": {"type": "string"}}},
              "required": ["strangar"]}
    if llm is None:
        from .agent import ask_llm
        llm = lambda p, s, sc: ask_llm(p, s, sc, tank=False)  # noqa: E731
    hittade, sedda = [], set()
    for bit in bitar:
        try:
            svar = await asyncio.wait_for(llm(inledning + bit, SYSTEM, schema), VANTA)
            if isinstance(svar, str):
                svar = json.loads(svar)
        except Exception as e:  # noqa: BLE001 – utan AI-svar väntar anonymiseringen
            print(f"eht_anonym: inget svar: {type(e).__name__}: {e}", file=sys.stderr)
            return None
        if not isinstance(svar, dict):
            return None
        for s in svar.get("strangar") or []:
            if isinstance(s, str) and len(s.strip()) >= 2 and s.strip() not in sedda:
                sedda.add(s.strip())
                hittade.append(s.strip())
    return hittade[:max(200, 200 * len(bitar))]


def _rensare(strangar, skydd, okanslig=False):
    """Funktionen som tar bort det AI-stödet hittade. Varje sak byts ut, och dess ord med stor bokstav var för sig:
    koden kan redan ha bytt en del av den (till exempel efternamnet), och då hittas resten bara som ett eget ord.
    skydd: pseudonymerna och märkena som ska stå kvar. okanslig=True används när en människa själv anger ord i dolj."""
    ord_ = {w for s in strangar for w in re.findall(r"[A-ZÅÄÖ][\wåäöÅÄÖ-]{2,}", s)}
    skydd_ord = {w for p in skydd for w in p.split()}

    def rensa(t):
        for s in sorted(set(strangar), key=len, reverse=True):
            if s not in skydd:
                if okanslig:
                    t = re.sub(re.escape(s), BORTTAGET, t, flags=re.IGNORECASE)
                else:
                    t = t.replace(s, BORTTAGET)
        for w in sorted(ord_ - skydd_ord, key=len, reverse=True):
            if okanslig:
                genitiv = r"(?:[:']?[sS])?" if w and w[-1].lower() not in "sxz" else ""
                t = re.sub(rf"(?<![\wÅÄÖåäö]){re.escape(w)}({genitiv})(?![\wÅÄÖåäö])",
                           lambda m: BORTTAGET + (m.group(1) or ""), t, flags=re.IGNORECASE)
            else:
                t = _ersatt_ord(t, w, BORTTAGET)
        return t
    return rensa


def huvudmannens_namn(conn):
    """Huvudmannens namn och enheter (Inställningar). De pekar inte ut någon person, och styrelsen behöver veta vilken
    enhet saken gäller: AI-stödet får inte ta bort dem (demon 2026-11-12, "[borttaget], årskurs 7")."""
    ut = []
    for nyckel in ("huvudman_namn", "huvudman_enheter"):
        r = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()
        ut += [d.strip() for d in ((r[0] if r else "") or "").split(",") if d.strip()]
    return ut


async def tvatta_texter(texter, karta, llm=None, vad="ett avslutat elevärende", skydd=()):
    """De två stegen för fritext som huvudmannen ska läsa (regel H5): koden byter namnen i karta och tar bort klasser och
    kontaktuppgifter, AI-stödet listar det som fortfarande kan peka ut någon, och koden tar bort det. texter:
    [(nyckel, etikett, text)]. skydd: det som ska stå kvar även om AI-stödet listar det (huvudmannens_namn).
    Returnerar {nyckel: tvättad text}, eller None när AI-stödet inte svarade: då visas ingen text."""
    tvattat = [(k, e, tvatta(v, karta)) for k, e, v in texter]
    strangar = await _ai_strangar(tvattat, llm, vad)
    if strangar is None:
        return None
    rensa = _rensare(strangar, set(karta.values()) | {"[klass]", BORTTAGET, "[namn]"} | set(skydd))
    return {k: rensa(v) for k, _, v in tvattat}


def alias_karta(conn, aid):
    """Som pseudonymer(), men deltagarna som finns i skolregistret får sitt alias för huvudmannen (Elev 17) i stället
    för bokstaven som bara gäller i ärendet. De andra deltagarna behåller bokstaven, och övriga namn i registret blir
    [namn]."""
    byt = _pseudo_till_alias(conn, aid)
    return {namn: byt.get(p, p) for namn, p in pseudonymer(conn, aid).items()}


def utan_namn(conn, aid, text):
    """Ett förslag till en text som huvudman får läsa: alias i stället för namn, och utan klass, telefon och e-post."""
    t = tvatta(text, _karta_for(conn, aid, text))
    return re.sub(r"\s+(?:i|från|ur|på)\s+\[klass\]", "", t).strip()


def namn_kvar(conn, aid, text):
    """Det i texten som kan peka ut någon (namn ur ärendet eller registret, klass, telefon, e-post, personnummer)."""
    karta = _karta_for(conn, aid, text)
    if tvatta(text, karta) == str(text or ""):
        return []
    hittat = [m.group() for r in (_EPOST, _PNR, _TEL, _KLASS) for m in r.finditer(text)]
    for namn in karta:  # längst först: hela namnet räcker, inte också delarna
        if _ersatt_ord(text, namn, "") != text and not any(namn in h for h in hittat):
            hittat.append(namn)
    return hittat


def _karta_for(conn, aid, text):
    karta = alias_karta(conn, aid)
    return _kan_finnas(_ord_i(text), karta, namnindex(karta))


def alla_alias(conn, aid):
    """Som arende_alias, men också deltagarna som inte finns i skolregistret, med bokstaven som bara gäller i ärendet
    (regel H4). Förut stod "Inga deltagare" för huvudman när ingen av dem fanns i registret."""
    ut = arende_alias(conn, [aid])[aid]
    kopplade = {r[0] for r in conn.execute("SELECT person_id FROM huvudman_alias")}
    return ut + [{"text": pseudo, "kod": "", "del": _DEL.get(d.get("del_roll") or "", "")}
                 for d, pseudo in _med_pseudo(conn, aid) if d.get("person_id") not in kopplade]


def egna_alias(conn, aid):
    """Ärendets egna deltagare ur alias_karta(), utan resten av skolregistret."""
    byt = _pseudo_till_alias(conn, aid)
    return {namn: byt.get(p, p) for namn, p in _deltagar_karta(conn, aid).items()}


def _pseudo_till_alias(conn, aid):
    alias = {r["person_id"]: _alias(r["typ"], r["nr"])["text"] for r in conn.execute("SELECT * FROM huvudman_alias")}
    return {pseudo: alias[d["person_id"]] for d, pseudo in _med_pseudo(conn, aid) if d.get("person_id") in alias}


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
    rensa = _rensare(strangar, skydd)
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
        # En ny kopia är inte godkänd: en person kontrollerar den innan någon annan ser den (godkann).
        conn.execute("UPDATE arende SET anonym = ?, anonymiserad_at = ?, anonym_godkand_at = NULL, "
                     "anonym_godkand_av = NULL WHERE id = ?",
                     (json.dumps(kopia, ensure_ascii=False), _nu().isoformat(timespec="seconds"), aid))
        logg(conn, "AI", "UPDATE", "arende", aid, efter=json.dumps({"anonymiserad": True}), kanal="anonym", aktor_id="AI")
    return True


def godkand(r):
    """Får huvudmannen och revisorn se kopian? Bara när en person har godkänt den (säkerhetsgranskningen pass 03,
    punkt 34: AI-stödets lista kan vara tom, till exempel när texten är skriven för att lura det)."""
    return bool(r["anonymiserad_at"] and r["anonym_godkand_at"])


GODKAND_SQL = "anonymiserad_at IS NOT NULL AND anonym_godkand_at IS NOT NULL"


def kopia_summa(anonym):
    import hashlib
    return hashlib.sha256((anonym or "").encode("utf-8")).hexdigest()[:32]


def dolj_lista(text):
    """Orden som en person vill ta bort ur en tvättad kopia: en per rad eller med komma emellan."""
    return [d.strip() for d in re.split(r"[,\n]", text or "") if len(d.strip()) >= 2]


def _dolj_i(varde, rensa):
    if isinstance(varde, str):
        return rensa(varde)
    if isinstance(varde, list):
        return [_dolj_i(v, rensa) for v in varde]
    if isinstance(varde, dict):
        return {k: _dolj_i(v, rensa) for k, v in varde.items()}
    return varde


_GODKANN_ROLLER = ("BESLUTSFATTARE", "EHT")


def att_granska(conn, user):
    """Avslutade elevärenden vars anonyma kopia väntar på att användaren läser och godkänner den: den som ansvarade
    för ärendet (eller hens aktiva ställföreträdare), och rektorn när ingen aktiv behörig användare ansvarade."""
    from .service import ELEVARENDE_TYPER
    if user.get("roll") not in _GODKANN_ROLLER:
        return []
    rader = conn.execute(
        f"SELECT id, arende_nr FROM arende "
        f"WHERE status = 'AVSLUTAD' AND anonymiserad_at IS NOT NULL AND anonym_godkand_at IS NULL "
        f"AND typ IN ({','.join('?' * len(ELEVARENDE_TYPER))}) ORDER BY id",
        ELEVARENDE_TYPER).fetchall()
    return [dict(r) for r in rader if far_godkanna(conn, r["id"], user)]


def far_godkanna(conn, aid, user):
    """Får personen godkänna den anonyma kopian? Enligt planen (säkerhetsgranskningen pass 03, punkt 34) gör den
    som ansvarar för ärendet (eller hens aktiva ställföreträdare med behörig roll) det, och rektorn när ingen aktiv
    behörig användare är ansvarig (fynd 2, 2026-12-16)."""
    from . import auth, semesterlage
    if user.get("roll") not in _GODKANN_ROLLER:
        return False
    r = conn.execute(
        "SELECT a.tilldelad_id, COALESCE(u.aktiv, 0) AS aktiv, u.roll AS ansv_roll FROM arende a "
        "LEFT JOIN anvandare u ON u.id = a.tilldelad_id WHERE a.id = ?", (aid,)).fetchone()
    if not r:
        return False
    tid = r["tilldelad_id"]
    if tid == user.get("id"):
        return True
    if tid:
        ers = semesterlage.aktiv_ersattare(conn, tid)
        if ers and ers["id"] == user.get("id"):
            return True
    har_ansvarig = bool(tid and r["aktiv"] and (set(auth.anvandarens_roller(conn, tid, r["ansv_roll"])) & set(_GODKANN_ROLLER)))
    return user.get("roll") == "BESLUTSFATTARE" and not har_ansvarig


class Andrad(Exception):
    """Kopian har ändrats sedan sidan visades: personen har inte sett det som skulle godkännas."""


def godkann(conn, aid, user, summa, dolj=""):
    """En person i elevhälsan eller rektorn har läst kopian. Med dolj tas orden bort ur kopian, och den behöver
    godkännas igen (personen ska ha sett det som visas). Returnerar True när kopian är godkänd.

    Kontrollen av behörighet och kontrollsumma görs i samma låsta transaktion som skrivningen, så att en samtidig
    ändring av kopian inte kan godkännas med en gammal summa (granskningen 2026-12-17, H2)."""
    from .db import logg
    from .service import ELEVARENDE_TYPER
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    try:
        a = conn.execute("SELECT typ, anonym, anonymiserad_at FROM arende WHERE id = ?", (aid,)).fetchone()
        if not a or a["typ"] not in ELEVARENDE_TYPER or not a["anonymiserad_at"]:
            raise LookupError("Det finns ingen anonym kopia av ärendet.")
        if not far_godkanna(conn, aid, user):
            raise PermissionError("Kopian godkänns av den som ansvarar för ärendet, eller av rektorn när ingen "
                                  "aktiv ansvarig finns.")
        if summa != kopia_summa(a["anonym"]):
            raise Andrad("Kopian har ändrats sedan du öppnade sidan. Läs den igen innan du godkänner den.")
        ord_ = dolj_lista(dolj)
        if ord_:
            skydd = set(pseudonymer(conn, aid).values()) | {KLASS, BORTTAGET, "[namn]"}
            ny = _dolj_i(json.loads(a["anonym"]), _rensare(ord_, skydd, okanslig=True))
            conn.execute("UPDATE arende SET anonym = ?, anonym_godkand_at = NULL, anonym_godkand_av = NULL WHERE id = ?",
                         (json.dumps(ny, ensure_ascii=False), aid))
            logg(conn, "ANVANDARE", "UPDATE", "arende", aid, efter=json.dumps({"anonym_dolt": len(ord_)}),
                 kanal="anonym", aktor_id=str(user["id"]))
            conn.commit()
            return False
        conn.execute("UPDATE arende SET anonym_godkand_at = ?, anonym_godkand_av = ? WHERE id = ?",
                     (_nu().isoformat(timespec="seconds"), user["id"], aid))
        logg(conn, "ANVANDARE", "UPDATE", "arende", aid, efter=json.dumps({"anonym_godkand": True}),
             kanal="anonym", aktor_id=str(user["id"]))
        conn.commit()
        return True
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise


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


def lista(conn, alias=False):
    """Elevärendena för huvudmannen och revisorn: (anonymiserade, övriga). De övriga bara med nummer, tvättad rubrik,
    typ och datum. alias: för huvudmannen, personernas alias i varje ärende (regel H2), och rubriken med alias."""
    from .service import ARENDE_TYPER, ELEVARENDE_TYPER
    karta = pseudonymer(conn, 0)  # utan ärende: bara [namn] och [klass] (K13)
    rader = conn.execute(f"SELECT id, arende_nr, rubrik, typ, status, oppnad_at, avslutad_at, anonymiserad_at, anonym, "
                         f"anonym_godkand_at, COALESCE(handelse_id, id) AS handelse "
                         f"FROM arende WHERE typ IN ({','.join('?' * len(ELEVARENDE_TYPER))}) ORDER BY id DESC",
                         ELEVARENDE_TYPER).fetchall()
    klara, ovriga = [], []
    index = namnindex(karta)
    # Orden i deltagarnas namn för varje händelse: bara en rubrik som har något av dem behöver ärendets egen karta.
    namnord = {}
    for d in conn.execute("SELECT COALESCE(a.handelse_id, a.id) AS h, d.namn, p.fornamn, p.efternamn FROM arende_deltagare d "
                          "JOIN arende a ON a.id = d.arende_id LEFT JOIN person p ON p.id = d.person_id"):
        namnord.setdefault(d["h"], set()).update(*(_ord_i(x) for x in (d["namn"], d["fornamn"], d["efternamn"])))
    personer_i = arende_alias(conn, [r["id"] for r in rader]) if alias else {}
    for r in rader:
        rad = {"id": r["id"], "arende_nr": r["arende_nr"], "typ": ARENDE_TYPER.get(r["typ"], r["typ"]), "typ_kod": r["typ"],
               "inkom": (r["oppnad_at"] or "")[:10], "avslutad": (r["avslutad_at"] or "")[:10],
               "oppet": r["status"] == "OPPEN", "personer": personer_i.get(r["id"], [])}
        if godkand(r):
            klara.append({**rad, "rubrik": (json.loads(r["anonym"]) or {}).get("rubrik", "")})
        else:
            # Också mot ärendets egna deltagare, som i anonymisera (säkerhetsgranskningen pass 03).
            rad["granskas"] = bool(r["anonymiserad_at"])  # kopian finns men väntar på en person (pass 03, punkt 34)
            ord_ = _ord_i(r["rubrik"])
            egna = _deltagar_karta(conn, r["id"]) if ord_ & namnord.get(r["handelse"], set()) else {}
            ovriga.append({**rad, "rubrik": tvatta(r["rubrik"], _langst_forst({**_kan_finnas(ord_, karta, index), **egna}))})
    for rad, rubrik in zip(klara, utan_klass_och_kon(conn, [k["rubrik"] for k in klara])):
        # Bara en rubrik med en bokstav ur ärendet ("Elev A") har något att byta mot ett alias.
        rad["rubrik"] = (med_alias(conn, rad["id"], {"rubrik": rubrik})["rubrik"]
                         if alias and any(n in (rubrik or "") for n in _ROLL_NAMN.values()) else rubrik)
    for rad in klara + ovriga:
        rad["rubrik"] = visa_rubrik(rad["rubrik"])
    return klara, ovriga


def visa_rubrik(text):
    """En rubrik på skärmen: "[klass]" såg ut som en mall som inte fyllts i, och visas som "klass dold" (G29 i
    genomgången 2026-12-05). Det sparade skrivs inte om."""
    return (text or "").replace(KLASS, KLASS_VISAS)


# --- Alias för huvudmannen (användaren 2026-11-12, docs/plan/2026-11-12_huvudmannen_anonymt.md) ----------------------
# Huvudmannen ser aldrig namn, men ska känna igen samma person i flera ärenden över tid. Varje person i skolregistret
# som finns i ett ärende har därför ett alias (tabellen huvudman_alias): Elev 17, Personal 4. Samma alias på alla
# huvudmannens sidor. Revisorn får inga alias (regel H8), och ingen annan roll ser dem (H9).
ALIAS_TYP = {"ELEV": "Elev", "PERSONAL": "Personal", "VARDNADSHAVARE": "Vårdnadshavare"}
_ALIAS_KOD = {"ELEV": "elev", "PERSONAL": "personal", "VARDNADSHAVARE": "vardnadshavare"}
# Personens del i ärendet, som huvudmannen ser den.
_DEL = {"UTSATT": "Utsatt", "UTOVARE": "Utsatte någon", "ANNAN": "Såg det eller var med", "MED": "Med i händelsen"}


def huvudmannens_typer():
    """Ärendena som huvudmannen ser något av: elevärendena (/elevarenden) och klagomålen (/klagomal)."""
    from .service import ELEVARENDE_TYPER
    return (*ELEVARENDE_TYPER, "KLAGOMAL")


def _alias(typ, nr):
    return {"text": f"{ALIAS_TYP.get(typ, 'Person')} {nr}", "kod": f"{_ALIAS_KOD.get(typ, 'person')}-{nr}"}


def arende_alias(conn, arende_ids):
    """{ärendets id: [alias]} för deltagarna som finns i skolregistret, i den ordning de lades in. En person en gång.
    En deltagare utan koppling till registret har inget alias (regel H4)."""
    ids = [int(i) for i in arende_ids]
    ut = {i: [] for i in ids}
    if not ids:
        return ut
    for r in conn.execute(
            f"SELECT d.arende_id, a.typ, a.nr, d.roll, d.del_roll FROM arende_deltagare d JOIN huvudman_alias a "
            f"ON a.person_id = d.person_id WHERE d.arende_id IN ({','.join('?' * len(ids))}) ORDER BY d.id", ids):
        al = {**_alias(r["typ"], r["nr"]), "del": _DEL.get(r["del_roll"] or "", "") if r["roll"] in ("ELEV", "PERSONAL") else ""}
        if al["kod"] not in [x["kod"] for x in ut[r["arende_id"]]]:
            ut[r["arende_id"]].append(al)
    return ut


def personer(conn):
    """Sidan Personer: varje alias som finns i ett ärende som huvudmannen ser, med antalet ärenden och det senaste
    datumet. Flest ärenden först, så att den som återkommer syns (regel H3)."""
    typer = huvudmannens_typer()
    rader = conn.execute(
        f"SELECT a.typ, a.nr, COUNT(DISTINCT d.arende_id) AS antal, MAX(ar.oppnad_at) AS senast, "
        f"SUM(ar.status = 'OPPEN') > 0 AS oppet FROM huvudman_alias a JOIN arende_deltagare d ON d.person_id = a.person_id "
        f"JOIN arende ar ON ar.id = d.arende_id WHERE ar.typ IN ({','.join('?' * len(typer))}) "
        f"GROUP BY a.person_id ORDER BY antal DESC, senast DESC", typer).fetchall()
    return [{**_alias(r["typ"], r["nr"]), "antal": r["antal"], "senast": (r["senast"] or "")[:10], "oppet": bool(r["oppet"])}
            for r in rader]


def alias_person(conn, kod):
    """Personens id för ett alias i en adress (elev-17), eller None."""
    m = re.fullmatch(r"([a-z]+)-(\d{1,9})", kod or "")
    typ = {v: k for k, v in _ALIAS_KOD.items()}.get(m.group(1)) if m else None
    if not typ:
        return None
    r = conn.execute("SELECT person_id FROM huvudman_alias WHERE typ = ? AND nr = ?", (typ, int(m.group(2)))).fetchone()
    return r[0] if r else None


def person_arenden(conn, person_id):
    """Ärendena där personen finns, som huvudmannen ser dem: nummer, sort, personens del, datum, läge, och länkar till
    det huvudmannen får öppna (det anonymiserade elevärendet, klagomålet, anmälningarna till huvudmannen). Nyast först.
    Aldrig rubriken: den kan ha namn, och står tvättad på ärendets egen sida."""
    from .service import ARENDE_TYPER
    typer = huvudmannens_typer()
    ut = []
    for r in conn.execute(
            f"SELECT ar.id, ar.arende_nr, ar.typ, ar.status, ar.oppnad_at, ar.avslutad_at, ar.anonymiserad_at, "
            f"ar.anonym_godkand_at, "
            f"MIN(d.roll) AS roll, MIN(d.del_roll) AS del_roll FROM arende_deltagare d JOIN arende ar ON ar.id = d.arende_id "
            f"WHERE d.person_id = ? AND ar.typ IN ({','.join('?' * len(typer))}) GROUP BY ar.id ORDER BY ar.oppnad_at DESC",
            (person_id, *typer)):
        klagomal = r["typ"] == "KLAGOMAL"
        ut.append({
            "arende_nr": r["arende_nr"], "typ": ARENDE_TYPER.get(r["typ"], r["typ"]),
            "del": (_DEL.get(r["del_roll"] or "", "Den ärendet gäller") if r["roll"] == "ELEV" and not klagomal else ""),
            "inkom": (r["oppnad_at"] or "")[:10], "oppet": r["status"] == "OPPEN", "avslutad": (r["avslutad_at"] or "")[:10],
            "lank": f"/klagomal/{r['id']}" if klagomal else (f"/elevarenden/{r['id']}" if godkand(r) else None),
            "anmalningar": [{"id": h["id"], "larm": h["sort"] == "LARM"} for h in conn.execute(
                "SELECT id, sort FROM huvudman_anmalan WHERE arende_id = ? ORDER BY id", (r["id"],))],
        })
    return ut

# Titlar på steg som tar emot det som hände (blått, Ta emot). Övriga steg är utredning och åtgärder (bärnsten, Pröva),
# som på elevhälsans ärendesida (regel F1 i docs/plan/2026-11-14_utseende.md).
_TA_EMOT = {M.MALLAR[k]["titel"] for k in ("INFORMERA_REKTOR", "DOKUMENTERA_SKADA", "BEKRAFTA") if k in M.MALLAR}
_RAD = re.compile(r"^(.+? \d+): (.+)$")
_KORT_SVAR = 60
# Kopior gjorda före 2026-11-15 har den gamla etiketten. Sidan visar den nya; kopian ändras inte.
_NY_ETIKETT = {"Vem gör det": "Ansvarig", "Vem ser till att den görs": "Ansvarig"}


def _delar(falt):
    """Fälten i grupper: numrerade rader ("Samtal 1: Med vem") under "Samtal 1", korta svar i rutor, långa som text."""
    delar = []
    for etikett, varde in falt or []:
        m = _RAD.match(etikett)
        rubrik, etikett = (m.group(1), m.group(2)) if m else (None, etikett)
        etikett = _NY_ETIKETT.get(etikett, etikett)
        if not delar or delar[-1]["rubrik"] != rubrik:
            delar.append({"rubrik": rubrik, "korta": [], "langa": []})
        lang = len(str(varde)) > _KORT_SVAR or "\n" in str(varde)
        delar[-1]["langa" if lang else "korta"].append((etikett, varde))
    return delar


def visning(kopia):
    """Kopian ordnad för sidan (U13, U15). Uppgifter utan text i kopian (till exempel åtgärder som blev egna uppgifter;
    deras text kan ha namn och följer inte med) står inte som steg utan räknas. Ändrar inte vad som visas."""
    steg, utan = [], {"antal": 0, "gjorda": 0}
    for s in kopia.get("steg") or []:
        if not s.get("falt") and s["titel"] == "Uppgift":
            utan["antal"] += 1
            utan["gjorda"] += 1 if s.get("klar") else 0
            continue
        steg.append({"titel": s["titel"], "klar": s.get("klar"), "delar": _delar(s.get("falt")),
                     "fas": "in" if s["titel"] in _TA_EMOT else "prova"})
    return {"steg": steg, "anmalan": _delar(kopia.get("anmalan")), "utan_text": utan}


def med_alias(conn, aid, kopia):
    """Den anonymiserade kopian som huvudmannen ser den: bokstäverna som bara gäller i ärendet (Elev A) byts mot
    personens alias (Elev 17), för de deltagare som finns i skolregistret. Kopian i databasen ändras inte, så revisorn
    ser bokstäverna som förut (regel H8). Bytet görs i ett svep, så att ett nytt alias aldrig byts en gång till."""
    alias = {r["person_id"]: _alias(r["typ"], r["nr"])["text"] for r in conn.execute("SELECT * FROM huvudman_alias")}
    karta = {pseudo: alias[d["person_id"]] for d, pseudo in _med_pseudo(conn, aid)
             if d.get("person_id") in alias}
    if not karta:
        return kopia
    monster = re.compile(r"(?<![\wÅÄÖåäö])(" + "|".join(re.escape(p) for p in sorted(karta, key=len, reverse=True))
                         + r")(?![\wÅÄÖåäö])")

    def byt(v):
        if isinstance(v, str):
            return monster.sub(lambda m: karta[m.group(1)], v)
        if isinstance(v, (list, tuple)):
            return [byt(x) for x in v]
        if isinstance(v, dict):
            return {k: byt(x) for k, x in v.items()}
        return v
    return byt(kopia)
