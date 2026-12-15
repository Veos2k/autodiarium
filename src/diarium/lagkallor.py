"""Lagwikin hålls aktuell (önskemål från användaren 2026-09-28).

Diariet hämtar lagtexten från två officiella källor, en gång per år (eller två, eller för hand):
- data.riksdagen.se: Riksdagens öppna data med den konsoliderade texten ur Svensk författningssamling (från
  Regeringskansliets rättsdatabas). Den konsoliderade texten är inte den officiella publiceringen, men den är den
  källa som myndigheter och Lagrummet använder.
- publications.europa.eu (Cellar): EU:s publikationsbyrå, samma texter som EUR-Lex, med ett öppet gränssnitt.
  För en EU-förordning hämtas den senaste konsoliderade versionen, där alla ändrande akter är införda. Vilken version
  det är och vilka akter som har ändrat förordningen tas fram med publikationsbyråns öppna SPARQL-tjänst. EU skriver
  att konsoliderade texter inte har rättslig verkan: det är de publicerade akterna i EUT som gäller.

Säkerhet: bara HTTPS, bara de två värdarna, inga omdirigeringar till andra värdar, högst 8 MB och två minuter per
hämtning. Texten är data: AI-stödet föreslår bara en ny wikitext, och en människa godkänner den. Allt loggas.

Jämförelsen sker paragraf för paragraf. Har en paragraf som en wikisida bygger på ändrats, blir det ett förslag
för den sidan. AI-stödet skriver ett utkast till den nya sidan, och registratorn läser, ändrar och godkänner.
En godkänd sida sparas i databasen (tabellen wiki_uppdatering) och gäller före sidan som följde med programmet.
"""
import difflib
import hashlib
import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from html.entities import html5
from html.parser import HTMLParser
from urllib.parse import urlsplit

from .db import logg

LAGKALLOR_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "docs", "lagkallor")

KALLOR = {
    "tf": {"namn": "Tryckfrihetsförordningen (1949:105)", "url": "https://data.riksdagen.se/dokument/sfs-1949-105.text",
           "fil": "tf.txt", "prefix": "TF"},
    "osl": {"namn": "Offentlighets- och sekretesslagen (2009:400)", "url": "https://data.riksdagen.se/dokument/sfs-2009-400.text",
            "fil": "osl.txt", "prefix": "OSL"},
    "skollag": {"namn": "Skollagen (2010:800)", "url": "https://data.riksdagen.se/dokument/sfs-2010-800.text",
                "fil": "skollag.txt", "prefix": "SL"},
    "arkivlag": {"namn": "Arkivlagen (1990:782)", "url": "https://data.riksdagen.se/dokument/sfs-1990-782.text",
                 "fil": "arkivlag.txt", "prefix": "AL"},
    "dsl": {"namn": "Dataskyddslagen (2018:218)", "url": "https://data.riksdagen.se/dokument/sfs-2018-218.text",
            "fil": "dsl.txt", "prefix": "DSL"},
    "fl": {"namn": "Förvaltningslagen (2017:900)", "url": "https://data.riksdagen.se/dokument/sfs-2017-900.text",
           "fil": "fl.txt", "prefix": "FL"},
    "avgift_skola": {"namn": "Förordningen (2026:1760) om avgifter hos enskilda huvudmän inom skolväsendet",
                     "url": "https://data.riksdagen.se/dokument/sfs-2026-1760.text",
                     "fil": "avgiftsforordning-skola.txt", "prefix": "AVGF"},
    "gdpr": {"namn": "Dataskyddsförordningen (EU) 2016/679", "url": "https://publications.europa.eu/resource/celex/32016R0679",
             "fil": "gdpr.txt", "prefix": "GDPR", "eu": True},
    "aiakt": {"namn": "AI-förordningen (EU) 2024/1689", "url": "https://publications.europa.eu/resource/celex/32024R1689",
              "fil": "aiakt.txt", "prefix": "AI", "eu": True},
}
TILLATNA_VARDAR = {"data.riksdagen.se", "publications.europa.eu"}
MAX_STORLEK = 8_000_000
INTERVALL = {"AR": "En gång per år (i januari)", "HALVAR": "Två gånger per år (januari och juli)", "AV": "Bara när jag startar den"}


def forbered(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS lagkalla (
            kalla TEXT PRIMARY KEY,
            text TEXT,
            sha256 TEXT,
            andrad_tom TEXT,
            hamtad_at TEXT
        );
        CREATE TABLE IF NOT EXISTS lagkalla_koll (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            startad_at TEXT NOT NULL,
            klar_at TEXT,
            status TEXT NOT NULL,
            resultat_json TEXT
        );
        CREATE TABLE IF NOT EXISTS wiki_forslag (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            koll_id INTEGER,
            sida TEXT NOT NULL,
            kalla TEXT NOT NULL,
            andringar_json TEXT NOT NULL,
            gammal_text TEXT NOT NULL,
            ny_text TEXT,
            sammanfattning TEXT,
            status TEXT NOT NULL,
            skapad_at TEXT NOT NULL,
            hanterad_at TEXT,
            hanterad_av TEXT
        );
        CREATE TABLE IF NOT EXISTS wiki_uppdatering (
            sida TEXT PRIMARY KEY,
            text TEXT NOT NULL,
            godkand_at TEXT NOT NULL,
            godkand_av TEXT,
            forslag_id INTEGER
        );
    """)


def _nu():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- Hämta ---

def _hamta_riktigt(url, max_omdirigeringar=3):
    """Hämta en text över HTTPS från en tillåten värd. Omdirigeringar följs bara inom samma värd (och blir HTTPS)."""
    import httpx
    for _ in range(max_omdirigeringar + 1):
        delar = urlsplit(url)
        if delar.scheme != "https" or delar.hostname not in TILLATNA_VARDAR:
            raise ValueError(f"Otillåten adress: {url}")
        huvud = {"User-Agent": "diarium-lagwiki/1.0"}
        if delar.hostname == "publications.europa.eu":
            huvud.update({"Accept": "application/xhtml+xml", "Accept-Language": "swe"})
        with httpx.Client(timeout=httpx.Timeout(120, connect=20), follow_redirects=False) as c:
            with c.stream("GET", url, headers=huvud) as r:
                if r.status_code in (301, 302, 303, 307, 308):
                    nasta = r.headers.get("location", "")
                    nd = urlsplit(nasta)
                    if nd.hostname != delar.hostname:
                        raise ValueError(f"Omdirigering till en annan värd: {nasta}")
                    url = "https://" + nd.netloc + nd.path + (("?" + nd.query) if nd.query else "")
                    continue
                r.raise_for_status()
                data = b""
                for bit in r.iter_bytes():
                    data += bit
                    if len(data) > MAX_STORLEK:
                        raise ValueError("Texten är för stor.")
                text = data.decode(r.encoding or "utf-8", errors="replace")
                if "html" in r.headers.get("content-type", ""):
                    text = html_till_text(text)
                return text
    raise ValueError("För många omdirigeringar.")


def _tecken(tal):
    """Tecknet för en numerisk teckenreferens (HTML5: ogiltiga blir U+FFFD, 0x80–0x9F läses som Windows-1252)."""
    if tal == 0 or tal > 0x10FFFF or 0xD800 <= tal <= 0xDFFF:
        return "\ufffd"
    if 0x80 <= tal <= 0x9F:
        try:
            return bytes([tal]).decode("cp1252")
        except UnicodeDecodeError:
            pass
    return chr(tal)


_TOMMA_TAGGAR = {"area", "base", "br", "col", "embed", "hr", "img", "input", "keygen", "link", "menuitem", "meta",
                 "param", "source", "track", "wbr", "basefont", "bgsound", "command", "frame", "image", "isindex",
                 "nextid", "spacer"}
_INTE_TEXT = {"script", "style", "template", "rt", "rp"}
_BEHALL_BLANKSTEG = {"pre", "textarea"}


class _HtmlText(HTMLParser):
    """Texten i en HTML- eller XHTML-sida, en textbit per rad.

    Ger samma text som BeautifulSoup(html, "html.parser").get_text("\n"), som baslinjerna i docs/lagkallor gjordes
    med: annars skulle radbrytningarna (och därmed jämförelsen paragraf för paragraf) ändras. En textbit är texten
    mellan två taggar. En bit med bara blanksteg blir en radbrytning (eller ett mellanslag), utom i pre och textarea.
    Skript, stilar, mallar, kommentarer och deklarationer hoppas över."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.delar, self._bit, self._stack = [], [], []

    def _slut(self, cdata=False):
        if not self._bit:
            return
        bit, self._bit = "".join(self._bit), []
        if not _BEHALL_BLANKSTEG.intersection(self._stack) and not bit.strip(" \n\t\f\r"):
            bit = "\n" if "\n" in bit else " "
        if cdata or not _INTE_TEXT.intersection(self._stack):
            self.delar.append(bit)

    def handle_starttag(self, tag, attrs):
        self._slut()
        if tag not in _TOMMA_TAGGAR:
            self._stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self._slut()

    def handle_endtag(self, tag):
        self._slut()
        if tag in self._stack:
            while self._stack.pop() != tag:
                pass

    def handle_data(self, data):
        self._bit.append(data)

    def handle_charref(self, name):
        # "&#65" utan semikolon: html.parser ger ibland siffrorna och texten efter som ett namn. Talet blir ett tecken,
        # resten är vanlig text (som i BeautifulSoup).
        bas, siffror, monster = (16, name[1:], r"^([0-9a-f]+)(.*)") if name[:1] in "xX" else (10, name, r"^([0-9]+)(.*)")
        try:
            tal, resten = int(siffror, bas), ""
        except ValueError:
            m = re.search(monster, siffror)
            tal, resten = (int(m.group(1), bas), m.group(2)) if m else (None, name)
        if tal is not None:
            self._bit.append(_tecken(tal))
        self._bit.append(resten)

    def handle_entityref(self, name):
        self._bit.append(html5.get(name + ";") or html5.get(name) or "&" + name)

    def unknown_decl(self, data):
        self._slut()
        if data.upper().startswith("CDATA["):  # CDATA räknas som text
            self._bit.append(data[len("CDATA["):])
            self._slut(cdata=True)

    def handle_comment(self, data):
        self._slut()

    def handle_decl(self, decl):
        self._slut()

    def handle_pi(self, data):
        self._slut()


def html_till_text(html):
    p = _HtmlText()
    p.feed(html)
    p.close()
    p._slut()
    return "\n".join(p.delar)


def _hamta_med_omforsok(url):
    """EU:s tjänst svarar ibland långsamt: ett nytt försök efter en kort paus."""
    try:
        return _hamta_riktigt(url)
    except Exception as e:
        if "timed out" not in str(e) and "Timeout" not in type(e).__name__:
            raise
        time.sleep(5)
        return _hamta_riktigt(url)


HAMTA = _hamta_med_omforsok  # testerna byter ut den

SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"


def _sparql_riktig(fraga):
    """En fast fråga till EU:s publikationsbyrås öppna SPARQL-tjänst (samma värd som texterna)."""
    import httpx
    with httpx.Client(timeout=60, follow_redirects=False) as c:
        r = c.get(SPARQL, params={"query": fraga, "format": "application/sparql-results+json"},
                  headers={"User-Agent": "diarium-lagwiki/1.0"})
        r.raise_for_status()
        if len(r.content) > MAX_STORLEK:
            raise ValueError("Svaret är för stort.")
        return [{k: v["value"] for k, v in b.items()} for b in r.json()["results"]["bindings"]]


FRAGA = _sparql_riktig  # testerna byter ut den


def eu_senaste(celex, idag=None):
    """Den senaste konsoliderade versionen av en EU-akt (med alla ändringar införda) och de akter som har ändrat den.
    Returnerar (konsoliderad_celex, datum, [ändrande akter]) eller None om det inte finns någon."""
    if not re.fullmatch(r"3\d{4}[A-Z]\d{4}", celex):
        raise ValueError("Ogiltigt CELEX-nummer.")
    idag = idag or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    kons = FRAGA("""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
        SELECT DISTINCT ?celex ?date WHERE {
          ?base cdm:resource_legal_id_celex ?bc . FILTER(str(?bc) = "%s")
          ?cons cdm:act_consolidated_consolidates_resource_legal ?base .
          ?cons cdm:resource_legal_id_celex ?celex .
          OPTIONAL { ?cons cdm:act_consolidated_date ?date }
        } LIMIT 200""" % celex)
    prefix = "0" + celex[1:] + "-"
    versioner = sorted((str(k.get("date", ""))[:10], k["celex"]) for k in kons
                       if k["celex"].startswith(prefix) and str(k.get("date", ""))[:10] <= idag)
    if not versioner:
        return None
    datum, kc = versioner[-1]
    try:
        andrande = sorted({k["celex"] for k in FRAGA("""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
            SELECT DISTINCT ?celex WHERE {
              ?base cdm:resource_legal_id_celex ?bc . FILTER(str(?bc) = "%s")
              ?act cdm:resource_legal_amends_resource_legal ?base .
              ?act cdm:resource_legal_id_celex ?celex .
            } LIMIT 100""" % celex)})
    except Exception:
        andrande = []
    return kc, datum, andrande


def normalisera(text):
    # EU:s konsoliderade texter har markörer (▼B, ►M1, ◄) som visar var ändringarna kommer ifrån: de är inte lagtext.
    text = re.sub(r"[▼►][A-Z]\d*", "", text or "").replace("◄", "")
    return "\n".join(" ".join(r.split()) for r in text.splitlines() if r.strip())


def _samma(a, b):
    """Samma lagtext, oavsett hur raderna är brutna."""
    return " ".join((a or "").split()) == " ".join((b or "").split())


def _sha(text):
    return hashlib.sha256(" ".join(normalisera(text).split()).encode()).hexdigest()


def andrad_tom(text):
    m = re.search(r"Ändrad:\s*t\.o\.m\.\s*(SFS\s*\d{4}:\d+)", text or "")
    return m.group(1).replace("  ", " ") if m else ""


# --- Paragrafer ---

def paragrafer(text, eu=False):
    """Lagtexten uppdelad i paragrafer (svensk lag: 'kap:par', till exempel '29:16 f') eller artiklar (EU: 'art 17').
    Övergångsbestämmelserna blir en egen del."""
    ut, nyckel, rader, kap = {}, "inledning", [], ""
    for rad in normalisera(text).splitlines():
        if eu:
            m = re.match(r"^Artikel (\d+)\b", rad)
            if m:
                spara(ut, nyckel, rader); nyckel, rader = f"art {m.group(1)}", []
            rader.append(rad)
            continue
        if re.match(r"^Övergångsbestämmelser", rad):
            spara(ut, nyckel, rader); nyckel, rader = "övergång", []
            rader.append(rad)
            continue
        if nyckel == "övergång":
            rader.append(rad)
            continue
        # Kapitelrubrik: "29 kap. Övriga bestämmelser" (stor bokstav). Inte en hänvisning som "29 kap. rättegångsbalken".
        mk = re.match(r"^(\d+ ?[a-z]?) kap\. [A-ZÅÄÖ]", rad)
        if mk:
            kap = mk.group(1).replace(" ", " ").strip()
        # Paragraf: "16 f § En huvudman ...", inte "16 f §§." (en hänvisning som har brutits på raden).
        mp = re.match(r"^(\d+(?: [a-z])?) §(?![§.,])", rad)
        if mp:
            spara(ut, nyckel, rader)
            nyckel, rader = (f"{kap}:{mp.group(1)}" if kap else mp.group(1)), []
        rader.append(rad)
    spara(ut, nyckel, rader)
    return ut


def spara(ut, nyckel, rader):
    """En paragraf kan stå två gånger (en lydelse som upphör och en som träder i kraft): båda hör till paragrafen."""
    text = "\n".join(rader)
    ut[nyckel] = (ut[nyckel] + "\n" + text) if ut.get(nyckel) else text


def andrade_paragrafer(gammal, ny, eu=False):
    a, b = paragrafer(gammal, eu), paragrafer(ny, eu)
    ut = []
    for k in sorted(set(a) | set(b), key=lambda k: [int(x) if x.isdecimal() else x for x in re.split(r"(\d+)", k)]):
        if not _samma(a.get(k, ""), b.get(k, "")):
            ut.append({"paragraf": k, "fore": a.get(k, ""), "efter": b.get(k, "")})
    return ut


def _sidans_nycklar(sida, kalla):
    """Paragraferna som en wikisida bygger på, i samma form som paragrafer(). För EU-akter: artiklarna som sidan
    nämner (till exempel "artikel 17" eller "art. 4")."""
    prefix = KALLOR[kalla]["prefix"]
    ut = set()
    if KALLOR[kalla].get("eu") and (KALLOR[kalla]["url"].split("/")[-1] in (sida.get("kalla_url") or "")):
        ut |= {f"art {n}" for n in re.findall(r"\bart(?:ikel|\.)?\s*(\d+)", sida.get("text", ""), re.I)}
    for l in sida.get("lagrum", []):
        l = re.sub(r" st\.\d+$", "", l.strip())
        if not l.startswith(prefix + " "):
            continue
        ut.add(l[len(prefix) + 1:])
    return ut


def berorda_sidor(sidor, kalla, andringar):
    """Wikisidor som bygger på en ändrad paragraf. En sida utan lagrum men med källan som länk: alla ändringar."""
    url = KALLOR[kalla]["url"]
    ut = {}
    for id_, s in sidor.items():
        nycklar = _sidans_nycklar(s, kalla)
        kallan = url.split("/")[-1].split(".")[0] in (s.get("kalla_url") or "") or (KALLOR[kalla].get("eu") and
                 url.split("/")[-1] in (s.get("kalla_url") or ""))
        rel = [a for a in andringar if a["paragraf"] in nycklar or (a["paragraf"] == "övergång" and (nycklar or kallan))
               or (not nycklar and kallan)]
        if rel:
            ut[id_] = rel
    return ut


# --- Kontroll ---

def baslinje(kalla):
    """Texten som wikin skrevs mot (docs/lagkallor), om den finns."""
    p = os.path.join(LAGKALLOR_DIR, KALLOR[kalla]["fil"])
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def kontrollera(conn, llm=None):
    """Hämta alla källor, jämför med förra gången och skapa förslag för berörda wikisidor. Returnerar resultatet."""
    from .katalog import ladda_wiki
    forbered(conn)
    with conn:
        kid = conn.execute("INSERT INTO lagkalla_koll (startad_at, status) VALUES (?, 'KOR')", (_nu(),)).lastrowid
    sidor = ladda_wiki()
    resultat = {}
    for kalla, info in KALLOR.items():
        version = ""
        try:
            url = info["url"]
            if info.get("eu"):
                # Den senaste konsoliderade versionen har alla ändringar införda. Finns ingen, används grundakten.
                try:
                    senaste = eu_senaste(url.split("/")[-1])
                except Exception:
                    senaste = None
                if senaste:
                    url = "https://publications.europa.eu/resource/celex/" + senaste[0]
                    version = f"konsoliderad {senaste[1]}" + (f", ändrad genom {', '.join(senaste[2])}" if senaste[2] else "")
            ny = HAMTA(url)
        except Exception as e:
            resultat[kalla] = {"status": "FEL", "fel": str(e)[:200]}
            continue
        forra = conn.execute("SELECT text FROM lagkalla WHERE kalla = ?", (kalla,)).fetchone()
        gammal = forra["text"] if forra else None
        if gammal is None and not info.get("eu"):
            gammal = baslinje(kalla)  # svensk lag: samma format som wikin skrevs mot
        vers = version or andrad_tom(ny)
        with conn:
            conn.execute("INSERT OR REPLACE INTO lagkalla (kalla, text, sha256, andrad_tom, hamtad_at) VALUES (?, ?, ?, ?, ?)",
                         (kalla, ny, _sha(ny), vers, _nu()))
        if gammal is None:
            resultat[kalla] = {"status": "FORSTA", "andrad_tom": vers}
            continue
        if _sha(gammal) == _sha(ny):
            resultat[kalla] = {"status": "OFORANDRAD", "andrad_tom": vers}
            continue
        andringar = andrade_paragrafer(gammal, ny, info.get("eu", False))
        berorda = berorda_sidor(sidor, kalla, andringar)
        for sid, rel in berorda.items():
            with conn:
                conn.execute("INSERT INTO wiki_forslag (koll_id, sida, kalla, andringar_json, gammal_text, status, skapad_at) "
                             "VALUES (?, ?, ?, ?, ?, 'VANTAR', ?)",
                             (kid, sid, kalla, json.dumps(rel, ensure_ascii=False), sidor[sid]["text"], _nu()))
        resultat[kalla] = {"status": "ANDRAD", "andrad_tom": vers, "fore": andrad_tom(gammal),
                           "paragrafer": [a["paragraf"] for a in andringar][:60], "sidor": sorted(berorda)}
    with conn:
        conn.execute("UPDATE lagkalla_koll SET status = 'KLAR', klar_at = ?, resultat_json = ? WHERE id = ?",
                     (_nu(), json.dumps(resultat, ensure_ascii=False), kid))
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('lagwiki_senast_koll', ?)", (_nu(),))
        logg(conn, "SYSTEM", "UPDATE", "lagkalla_koll", kid, efter=json.dumps(
            {k: v["status"] for k, v in resultat.items()}), kanal="lagwiki")
    skriv_utkast(conn, llm)
    return kid


# --- AI-stödets utkast ---

UTKAST_SYSTEM = """Du uppdaterar en sida i en skolas lagwiki efter en lagändring. Du får sidan (markdown) och de
paragrafer som har ändrats, före och efter. Skriv om sidan så att den stämmer med den nya lagtexten.
Regler:
- Ändra bara det som ändringen kräver. Behåll rubriker, ankare ({#p...}), länkar och sidans stil: enkel svenska,
  korta meningar.
- Påstå bara det som står i den nya lagtexten. Är du osäker, skriv inte meningen. Nämn osäkerheten i sammanfattningen.
- Påverkar ändringen inte sidans innehåll, lämna sidan som den är och säg det i sammanfattningen.
Svara med JSON: {"text": hela den nya sidan, "sammanfattning": vad som ändrades i lagen och på sidan, på enkel svenska}."""


def _llm(system, prompt):
    import httpx
    from .agent import get_llm_url, llm_huvud, llm_modell, llm_sparrade
    url = get_llm_url()
    schema = {"type": "object", "properties": {"text": {"type": "string"}, "sammanfattning": {"type": "string"}},
              "required": ["text", "sammanfattning"]}
    body = {"model": llm_modell(), "temperature": 0, "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "svar", "schema": schema}},
            "chat_template_kwargs": {"enable_thinking": True}, **llm_sparrade()}
    r = httpx.post(f"{url}/v1/chat/completions", json=body, headers=llm_huvud(), timeout=900)
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])


LLM = _llm


def skriv_utkast(conn, llm=None):
    """AI-stödet skriver ett utkast för varje förslag som saknar ett. Går det inte, kan registratorn skriva själv."""
    llm = llm or LLM
    for f in conn.execute("SELECT * FROM wiki_forslag WHERE status = 'VANTAR' AND ny_text IS NULL").fetchall():
        andringar = json.loads(f["andringar_json"])
        prompt = ("Sidan:\n" + f["gammal_text"] + "\n\nÄndrade paragrafer i " + KALLOR[f["kalla"]]["namn"] + ":\n" +
                  "\n\n".join(f"{a['paragraf']}\nFÖRE:\n{a['fore'][:3000]}\nEFTER:\n{a['efter'][:3000]}" for a in andringar[:12]))
        try:
            svar = llm(UTKAST_SYSTEM, prompt)
            with conn:
                conn.execute("UPDATE wiki_forslag SET ny_text = ?, sammanfattning = ? WHERE id = ?",
                             (str(svar.get("text") or f["gammal_text"]), str(svar.get("sammanfattning") or "")[:2000], f["id"]))
        except Exception as e:
            with conn:
                conn.execute("UPDATE wiki_forslag SET ny_text = ?, sammanfattning = ? WHERE id = ?",
                             (f["gammal_text"], f"AI-stödet kunde inte skriva ett utkast ({str(e)[:120]}). Skriv om sidan själv.", f["id"]))


def godkann(conn, user, fid, text):
    f = conn.execute("SELECT * FROM wiki_forslag WHERE id = ? AND status = 'VANTAR'", (fid,)).fetchone()
    if not f:
        raise ValueError("Förslaget finns inte, eller är redan hanterat.")
    text = (text or "").strip()
    if len(text) < 50:
        raise ValueError("Sidan kan inte vara tom.")
    with conn:
        conn.execute("INSERT OR REPLACE INTO wiki_uppdatering (sida, text, godkand_at, godkand_av, forslag_id) VALUES (?, ?, ?, ?, ?)",
                     (f["sida"], text, _nu(), user["namn"], fid))
        conn.execute("UPDATE wiki_forslag SET status = 'GODKAND', ny_text = ?, hanterad_at = ?, hanterad_av = ? WHERE id = ?",
                     (text, _nu(), user["namn"], fid))
        logg(conn, "ANVANDARE", "UPDATE", "wiki", f["sida"], efter=json.dumps({"forslag": fid}), kanal="lagwiki",
             aktor_id=str(user["id"]))


def avsla(conn, user, fid):
    with conn:
        conn.execute("UPDATE wiki_forslag SET status = 'AVSLAGEN', hanterad_at = ?, hanterad_av = ? WHERE id = ? AND status = 'VANTAR'",
                     (_nu(), user["namn"], fid))
        logg(conn, "ANVANDARE", "UPDATE", "wiki_forslag", fid, efter=json.dumps({"avslagen": True}), kanal="lagwiki",
             aktor_id=str(user["id"]))


def skillnad(gammal, ny):
    """Radvis skillnad för sidan: [(typ, rad)] där typ är ' ', '-' eller '+'."""
    ut = []
    for r in difflib.ndiff(gammal.splitlines(), ny.splitlines()):
        if r.startswith("? "):
            continue
        ut.append((r[0], r[2:]))
    return ut


# --- Schema ---

_pagar = threading.Lock()


def starta(db_path, vanta=False):
    """Starta en kontroll i bakgrunden. False om en redan pågår."""
    if not _pagar.acquire(blocking=False):
        return False

    def kor():
        from .db import connect
        try:
            conn = connect(db_path)
            try:
                kontrollera(conn)
            finally:
                conn.close()
        except Exception as e:
            import sys
            print(f"lagwikin: {e}", file=sys.stderr)
        finally:
            _pagar.release()
    t = threading.Thread(target=kor, daemon=True)
    t.start()
    if vanta or os.environ.get("DIARIUM_JOBB_SYNKRONT") == "1":
        t.join()
    return True


def pagar():
    return _pagar.locked()


def dags(conn, nu=None):
    """Är det dags för en kontroll enligt inställningen? En gång per år i januari, eller i januari och juli."""
    nu = nu or datetime.now(timezone.utc)
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'lagwiki_intervall'").fetchone()
    intervall = rad[0] if rad else "AR"
    if intervall == "AV":
        return False
    manader = (1,) if intervall == "AR" else (1, 7)
    if nu.month not in manader:
        return False
    s = conn.execute("SELECT varde FROM installning WHERE nyckel = 'lagwiki_senast_koll'").fetchone()
    if not s:
        return True
    senast = datetime.fromisoformat(s[0].replace("Z", "+00:00"))
    return (nu - senast).days >= (300 if intervall == "AR" else 150)


def schema_tick(db_path, vanta=False):
    """Starta en kontroll om det är dags. vanta=True: vänta tills den är klar (diarium-sakerhetskopia --schema)."""
    from .db import connect
    conn = connect(db_path)
    try:
        forbered(conn)
        if dags(conn):
            starta(db_path, vanta=vanta)
    finally:
        conn.close()


def uppdateringar(conn):
    """Godkända sidor, för wikin: id -> text."""
    try:
        return {r["sida"]: r for r in conn.execute("SELECT * FROM wiki_uppdatering")}
    except Exception:
        return {}
