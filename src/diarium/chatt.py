"""WP4: Hjälpchatt 'Fråga AI-handläggaren'.

Chatten får bara läsa, aldrig mer än användaren själv får se.
Frågor och svar sparas inte på servern (meddelarskydd) – bara metadata loggas.
"""
import json
import os
import re

import httpx

from .katalog import wiki_sok, ladda_mallar, ladda_wiki, CONTENT_DIR
from . import service
from .agent import get_llm_url


def verktyg_for(roll):
    """Returnera tillåtna verktyg i OpenAI-format per roll."""
    bas = [
        {
            "type": "function",
            "function": {
                "name": "wiki_sok",
                "description": "Sök i lagwikin för att hitta relevanta lagrum och förklaringar.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "fraga": {"type": "string", "description": "Sökfråga"}
                    },
                    "required": ["fraga"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "hjalp_sok",
                "description": "Sök i handbok, dokument och externa länkar.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "fraga": {"type": "string", "description": "Sökfråga"}
                    },
                    "required": ["fraga"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "mall_sok",
                "description": "Sök efter mallar (beslut, utkast, etc.).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "fraga": {"type": "string", "description": "Sökfråga"}
                    },
                    "required": ["fraga"]
                }
            }
        }
    ]
    if roll in ("ADMIN", "BESLUTSFATTARE"):
        bas.append({
            "type": "function",
            "function": {
                "name": "sok",
                "description": ("Sök bland diarieförda handlingar. Träfflistan visas på sidan för personen. "
                                "Du får antalet och uppgifter ur diariet, aldrig innehållet i filerna."),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "fraga": {"type": "string", "description": "Sökord, till exempel protokoll eller 2027-0003"},
                        "fran": {"type": "string", "description": "Från och med datum, ÅÅÅÅ-MM-DD"},
                        "till": {"type": "string", "description": "Till och med datum, ÅÅÅÅ-MM-DD"},
                        "riktning": {"type": "string", "enum": ["INKOMMEN", "UPPRATTAD"]},
                        "granskning": {"type": "string", "enum": ["ogranskad", "granskad"]},
                        "sekretess": {"type": "string", "enum": ["med", "utan"]},
                        "arende": {"type": "string", "enum": ["med", "utan"]},
                    },
                }
            }
        })
    if roll == "ADMIN":
        bas.append({
            "type": "function",
            "function": {
                "name": "andra_handling",
                "description": ("Ändra uppgifter i den handling som personen tittar på nu. Ändringen sparas direkt "
                                "i personens namn och loggas. Skicka bara de fält som ska ändras."),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "beskrivning": {"type": "string", "description": "Högst 80 tecken, utan personnummer"},
                        "datum": {"type": "string", "description": "ÅÅÅÅ-MM-DD TT:MM"},
                        "avsandare": {"type": "string"},
                        "mottagare": {"type": "string"},
                        "process_kod": {"type": "string", "description": "Processkod, till exempel 3.5"},
                    },
                }
            }
        })
    return bas


def systemprompt(conn):
    """Läs systemprompten från content/chatt.md och fyll i kontaktperson."""
    path = os.path.join(CONTENT_DIR, "chatt.md")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    return text.replace("{{kontaktperson}}", kontaktperson(conn))


def kontaktperson(conn):
    row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'kontaktperson'").fetchone()
    return row["varde"] if row and row["varde"] else "registratorn"


async def anropa_llm(messages, tools):
    """Anropa lokal LLM via OpenAI-kompatibel API."""
    url = get_llm_url()
    async with httpx.AsyncClient(timeout=300) as client:
        r = await client.post(
            f"{url}/v1/chat/completions",
            json={
                "model": "local",
                "temperature": 0,
                "messages": messages,
                "tools": tools,
            }
        )
        r.raise_for_status()
        data = r.json()
        return data["choices"][0]["message"]


async def svara(conn, user, fraga, historik, sida=None):
    """Svara på en fråga med verktygsloop. Max 5 verktygsrundor.

    Returnerar (svarstext, antal verktygsanrop, lista, andrat). lista är söksidan som ska visas, eller None.
    andrat är True om chatten har ändrat något, så att sidan laddas om.
    """
    roll = user["roll"]
    tillatna = {t["function"]["name"] for t in verktyg_for(roll)}
    
    # Systemmeddelande
    messages = [{"role": "system", "content": systemprompt(conn)}]
    plats = sida_text(sida)
    if plats:
        messages[0]["content"] += f"\n\n## Sidan som personen tittar på nu\n{plats}"
        m = re.fullmatch(r"/handlingar/(\d+)", sida.split("?")[0])
        if m and roll in ("ADMIN", "BESLUTSFATTARE"):
            uppg = handling_text(conn, int(m.group(1)))
            if uppg:
                messages[0]["content"] += f"\nUppgifter i diariet: {uppg}"
    lista, andrat = None, False
    
    # Historik: max 10 senaste user/assistant-meddelanden
    if isinstance(historik, list):
        senaste = [h for h in historik if isinstance(h, dict) and h.get("roll") in ("user", "assistant")
                   and isinstance(h.get("text"), str)][-10:]
        for h in senaste:
            messages.append({"role": h["roll"], "content": h["text"][:4000]})
    
    # Nuvarande fråga
    messages.append({"role": "user", "content": fraga})
    
    verktygsanrop = 0
    
    for runda in range(5):
        svar = await anropa_llm(messages, verktyg_for(roll))
        
        # Om modellen inte vill anropa verktyg
        if not svar.get("tool_calls"):
            return svar.get("content") or "", verktygsanrop, lista, andrat

        messages.append({"role": "assistant", "content": svar.get("content"), "tool_calls": svar["tool_calls"]})
        for tc in svar["tool_calls"]:
            namn = tc.get("function", {}).get("name", "")
            args = tc.get("function", {}).get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            if not isinstance(args, dict):
                args = {}
            
            if namn not in tillatna:
                # Verktyget är inte tillåtet för denna roll
                result = json.dumps({"fel": "verktyget är inte tillåtet"}, ensure_ascii=False)
            else:
                verktygsanrop += 1
                if namn == "andra_handling":
                    res = andra_handling(conn, user, sida, args)
                    andrat = andrat or bool(res.get("andrat"))
                    result = json.dumps(res, ensure_ascii=False)
                else:
                    result = run_verktyg(conn, namn, args)
                if namn == "sok" and '"lista"' in result:
                    lista = sok_lank(args)[1]
            
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result})
    
    # För många verktygsanrop – ge upp
    return f"Jag vet inte – fråga {kontaktperson(conn)}.", verktygsanrop, lista, andrat


def run_verktyg(conn, namn, args):
    """Kör ett verktyg och returnera resultat som JSON-text."""
    try:
        if namn == "wiki_sok":
            traffar = wiki_traffar(str(args.get("fraga", "")))
            return json.dumps([{"id": t["id"], "titel": t["titel"], "utdrag": t["utdrag"], "lank": t["lank"]} for t in traffar[:5]], ensure_ascii=False)
        
        elif namn == "hjalp_sok":
            traffar = hjalp_sok(args.get("fraga", ""))
            return json.dumps(traffar[:5], ensure_ascii=False)
        
        elif namn == "mall_sok":
            mallar = ladda_mallar()
            fraga = args.get("fraga", "").lower()
            traffar = []
            for id_, m in mallar.items():
                if fraga in m.get("titel", "").lower() or fraga in m.get("nar_anvands", "").lower():
                    traffar.append({"id": id_, "titel": m["titel"], "nar_anvands": m.get("nar_anvands", "")})
            return json.dumps(traffar[:5], ensure_ascii=False)
        
        elif namn == "sok":
            from .soklista import sok_lista
            params, lank = sok_lank(args)
            res = sok_lista(conn, params, per_sida=10)
            # Bara uppgifter ur diariet, aldrig filinnehåll. Listan visas på sidan.
            traffar = [{"id": r["id"], "diarienummer": r.get("arende_nr"), "datum": r.get("datum"),
                        "beskrivning": r.get("beskrivning"), "sekretess_lagrum": r.get("lagrum"),
                        "lank": f"/handlingar/{r['id']}"} for r in res["rader"]]
            return json.dumps({"antal": res["antal"], "lista": lank, "visas_pa_sidan": True,
                               "forsta": traffar}, ensure_ascii=False)

        else:
            return json.dumps({"fel": "okänt verktyg"}, ensure_ascii=False)
    
    except Exception as e:
        return json.dumps({"fel": str(e)}, ensure_ascii=False)


SOK_VAL = {"riktning": ("INKOMMEN", "UPPRATTAD"), "granskning": ("ogranskad", "granskad"),
           "sekretess": ("med", "utan"), "arende": ("med", "utan")}


def sok_lank(args):
    """Verktygsargument -> (parametrar för sok_lista, länk till söksidan). Okända värden tas bort."""
    from urllib.parse import urlencode
    p = {"q": " ".join(str(args.get("fraga") or "").split())[:200]}
    for k in ("fran", "till"):
        v = str(args.get(k) or "").strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            p[k] = v
    for k, tillatna in SOK_VAL.items():
        if args.get(k) in tillatna:
            p[k] = args[k]
    return p, "/sok?" + urlencode({k: v for k, v in p.items() if v})


CHATT_FALT = ("beskrivning", "datum", "avsandare", "mottagare", "process_kod")


def andra_handling(conn, user, sida, args):
    """Ändra handlingen på sidan som personen står på. Bara vissa fält; aldrig allmän/sekretess."""
    from urllib.parse import urlsplit
    m = re.fullmatch(r"/handlingar/(\d+)", urlsplit(sida).path) if isinstance(sida, str) else None
    if user.get("roll") != "ADMIN":
        return {"fel": "verktyget är inte tillåtet"}
    if not m:
        return {"fel": "Öppna handlingen först. Du kan bara ändra den handling som personen tittar på."}
    nya = {k: str(args[k]) for k in CHATT_FALT if isinstance(args.get(k), (str, int, float))}
    if not nya:
        return {"fel": "Inga fält att ändra."}
    if "datum" in nya:
        nya["datum"] = nya["datum"].strip().replace(" ", "T", 1)
    try:
        andrat = service.handling_andra(conn, int(m.group(1)), nya, aktor=("ANVANDARE", str(user["id"])),
                                        via="chatten")
    except ValueError as e:
        return {"fel": str(e)}
    return {"andrat": {k: {"fore": v[0], "efter": v[1]} for k, v in andrat.items()}}


def handling_text(conn, hid):
    """Uppgifter ur diariet om en handling (aldrig filinnehåll)."""
    h = conn.execute("SELECT h.id, h.beskrivning, COALESCE(h.inkom_at, NULLIF(h.upprattad_at, '')) AS datum, "
                     "h.riktning, h.avsandare, h.mottagare, h.process_kod, h.granskad_av, a.arende_nr "
                     "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                     "WHERE h.id = ? AND h.gallrad_at IS NULL", (hid,)).fetchone()
    return json.dumps({k: h[k] for k in h.keys()}, ensure_ascii=False) if h else None


SIDOR = [
    (r"/", "Idag (det som väntar på personen)"),
    (r"/sok", "Sök (listan med handlingar)"),
    (r"/begaran", "Begäran (listan med alla begäran)"),
    (r"/begaran/(\d+)", "begäran {0}"),
    (r"/beslut", "Beslut (begäran som ska prövas)"),
    (r"/handlingar/(\d+)", "handling {0}"),
    (r"/arenden/(\d+)", "ärende {0}"),
    (r"/installningar", "Inställningar"),
    (r"/wiki(?:/([\w-]+))?", "lagwikin {0}"),
    (r"/hjalp(?:/.*)?", "hjälpen"),
]


def sida_text(sida):
    """Beskriv sidan som personen står på, med sökningen om det är söksidan. Bara adressen används."""
    from urllib.parse import urlsplit, parse_qsl
    if not isinstance(sida, str) or not sida.startswith("/") or sida.startswith("//") or len(sida) > 500:
        return None
    u = urlsplit(sida)
    for monster, text in SIDOR:
        m = re.fullmatch(monster, u.path)
        if m:
            t = text.format(*(g or "" for g in m.groups())).strip()
            if u.path == "/sok":
                sokt = {k: v for k, v in parse_qsl(u.query) if k in ("q", "fran", "till", *SOK_VAL) and v}
                if sokt:
                    t += ", med sökningen " + json.dumps(sokt, ensure_ascii=False)
            return t
    return None


def ord_i(fraga):
    """Sökord: ord med minst 4 tecken, grovt stammade (namnet -> namn), annars hela frågan."""
    ord_ = [w[:max(4, len(w) - 3)] for w in re.findall(r"\w+", fraga.lower()) if len(w) >= 4]
    return list(dict.fromkeys(ord_)) or [fraga.lower().strip()]


def _rubriker(text):
    """Rubriker och frågor i fetstil – där ord väger tyngst."""
    return [r for r in text.splitlines() if r.startswith("#") or (r.startswith("**") and r.rstrip().endswith("?**"))]


def poang(text, ord_):
    """Tre poäng per ord i en rubrik eller fråga, ett poäng per ord i texten."""
    lag, rub = text.lower(), " ".join(_rubriker(text)).lower()
    return sum(3 if w in rub else 1 if w in lag else 0 for w in ord_)


def wiki_traffar(fraga):
    """Wikisidor efter poäng. Utdraget börjar vid den rubrik eller fråga som passar bäst."""
    ord_ = ord_i(fraga)
    traffar = []
    for id_, s in ladda_wiki().items():
        p = poang(s["titel"] + "\n# " + s["titel"] + "\n" + s["text"], ord_)
        if p:
            traffar.append((p, {"id": id_, "titel": s["titel"], "utdrag": _utdrag(s["text"], ord_), "lank": f"/wiki/{id_}"}))
    traffar.sort(key=lambda t: -t[0])
    return [t for _, t in traffar]


def flera_ord(sokfn, fraga):
    """Sök på hela frågan; utan träff, på varje ord. Flest träffade ord först."""
    traffar = sokfn(fraga)
    if traffar:
        return traffar
    poang_, rad = {}, {}
    for w in ord_i(fraga):
        for t in sokfn(w):
            poang_[t["lank"]] = poang_.get(t["lank"], 0) + 1
            rad.setdefault(t["lank"], t)
    return [rad[k] for k in sorted(poang_, key=lambda k: -poang_[k])]


def _utdrag(text, ord_):
    """Cirka 400 tecken, från den rubrik eller fråga som har flest sökord."""
    rader = [r for r in text.splitlines() if not r.startswith(("# ", ">"))]
    bast, start = 0, 0
    for i, r in enumerate(rader):
        if r in _rubriker(text):
            n = sum(1 for w in ord_ if w in r.lower())
            if n > bast:
                bast, start = n, i
    brod = " ".join(rader[start:]) if bast else " ".join(rader)
    brod = " ".join(re.sub(r"\{#[^}]*\}|[#*`|]", "", brod).split())
    idx = 0 if bast else max(min([i for i in (brod.lower().find(w) for w in ord_) if i >= 0] or [0]) - 80, 0)
    return brod[idx:idx + 400]


def hjalp_sok(fraga):
    """Sök i handbok, dokument, externa och introduktionen. Flest träffade ord först."""
    ord_ = ord_i(fraga)
    kallor = [(mapp, fn[:-3], os.path.join(CONTENT_DIR, mapp, fn))
              for mapp in ("handbok", "dokument", "externa") if os.path.isdir(os.path.join(CONTENT_DIR, mapp))
              for fn in sorted(os.listdir(os.path.join(CONTENT_DIR, mapp))) if fn.endswith(".md")]
    kallor.append(("onboarding", "onboarding", os.path.join(CONTENT_DIR, "onboarding.md")))
    traffar = []
    for mapp, namn, fp in kallor:
        if not os.path.exists(fp):
            continue
        with open(fp, encoding="utf-8") as fh:
            text = fh.read()
        if text.startswith("---\n") and "\n---\n" in text[4:]:
            text = text[4:].split("\n---\n", 1)[1]
        lag = text.lower()
        antal = poang(text, ord_)
        if not antal:
            continue
        rubrik = next((r[2:].strip() for r in text.splitlines() if r.startswith("# ")), namn)
        traffar.append((antal, {"titel": rubrik, "lank": f"/hjalp/{mapp}/{namn}", "utdrag": _utdrag(text, ord_)}))
    traffar.sort(key=lambda t: -t[0])
    return [t for _, t in traffar[:5]]
