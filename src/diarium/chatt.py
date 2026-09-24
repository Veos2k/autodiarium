"""WP4: Hjälpchatt 'Fråga AI-handläggaren'.

Chatten får bara läsa, aldrig mer än användaren själv får se.
Frågor och svar sparas inte på servern (meddelarskydd) – bara metadata loggas.
"""
import json
import os

import httpx

from .katalog import wiki_sok, ladda_mallar, CONTENT_DIR
from .service import sok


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
                "description": "Sök i diarieförda handlingar.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "fraga": {"type": "string", "description": "Sökfråga"}
                    },
                    "required": ["fraga"]
                }
            }
        })
    return bas


def systemprompt(conn):
    """Läs systemprompten från content/chatt.md och fyll i kontaktperson."""
    path = os.path.join(CONTENT_DIR, "chatt.md")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    row = conn.execute("SELECT varde FROM installning WHERE nyckel = 'kontaktperson'").fetchone()
    kontaktperson = row["varde"] if row else "registratorn"
    return text.replace("{{kontaktperson}}", kontaktperson)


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


def get_llm_url():
    """Returnera LLM-basurl från miljövariabel."""
    return os.environ.get("LLM_BASE_URL", "http://localhost:8080")


async def svara(conn, user, fraga, historik):
    """Svara på en fråga med verktygsloop. Max 5 verktygsrundor."""
    roll = user["roll"]
    tillatna = {t["function"]["name"] for t in verktyg_for(roll)}
    
    # Systemmeddelande
    messages = [{"role": "system", "content": systemprompt(conn)}]
    
    # Historik: max 10 senaste user/assistant-meddelanden
    if historik:
        senaste = [h for h in historik if h.get("roll") in ("user", "assistant")]
        senaste = senaste[-10:]
        for h in senaste:
            messages.append({"role": h["roll"], "content": h["text"]})
    
    # Nuvarande fråga
    messages.append({"role": "user", "content": fraga})
    
    verktygsanrop = 0
    
    for runda in range(5):
        svar = await anropa_llm(messages, verktyg_for(roll))
        
        # Om modellen inte vill anropa verktyg
        if not svar.get("tool_calls"):
            return svar["content"], verktygsanrop
        
        # Anropa varje begärt verktyg
        for tc in svar["tool_calls"]:
            namn = tc["function"]["name"]
            args = json.loads(tc["function"]["arguments"])
            
            if namn not in tillatna:
                # Verktyget är inte tillåtet för denna roll
                result = json.dumps({"fel": "verktyget är inte tillåtet"}, ensure_ascii=False)
            else:
                verktygsanrop += 1
                result = run_verktyg(conn, namn, args)
            
            # Lägg till assistant-meddelande och tool-resultat
            messages.append({"role": "assistant", "content": None, "tool_calls": [tc]})
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result})
    
    # För många verktygsanrop – ge upp
    return "Jag vet inte – fråga registratorn.", verktygsanrop


def run_verktyg(conn, namn, args):
    """Kör ett verktyg och returnera resultat som JSON-text."""
    try:
        if namn == "wiki_sok":
            traffar = wiki_sok(args.get("fraga", ""))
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
            resultat = sok(conn, args.get("fraga", ""))
            # Bara metadata, aldrig filinnehåll
            meta = []
            for r in resultat[:10]:
                meta.append({
                    "id": r["id"],
                    "diarienummer": r.get("diarienummer"),
                    "datum": r.get("inkom_at"),
                    "beskrivning": r.get("beskrivning"),
                    "typ": r.get("typ"),
                    "sekretess_lagrum": r.get("sekretess_lagrum"),
                    "lank": f"/handlingar/{r['id']}"
                })
            return json.dumps(meta, ensure_ascii=False)
        
        else:
            return json.dumps({"fel": "okänt verktyg"}, ensure_ascii=False)
    
    except Exception as e:
        return json.dumps({"fel": str(e)}, ensure_ascii=False)


def hjalp_sok(fraga):
    """Sök i handbok, dokument, externa och onboarding."""
    import os
    traffar = []
    q = fraga.lower()
    
    # Sök i handbok, dokument, externa
    for mapp in ("handbok", "dokument", "externa"):
        path = os.path.join(CONTENT_DIR, mapp)
        if not os.path.isdir(path):
            continue
        for fn in os.listdir(path):
            if not fn.endswith(".md"):
                continue
            fp = os.path.join(path, fn)
            with open(fp, encoding="utf-8") as fh:
                content = fh.read()
            # Ta bort frontmatter
            if "\n---\n" in content:
                content = content.split("\n---\n", 1)[1]
            if q in content.lower():
                # Hitta titel
                titel = fn[:-3]
                lines = content.strip().split("\n")
                for line in lines:
                    if line.startswith("# "):
                        titel = line[2:].strip()
                        break
                traffar.append({
                    "titel": titel,
                    "lank": f"/hjalp/{mapp}/{fn[:-3]}",
                    "utdrag": content.strip()[:200]
                })
    
    # Sök i onboarding.md
    onboarding_path = os.path.join(CONTENT_DIR, "onboarding.md")
    if os.path.exists(onboarding_path):
        with open(onboarding_path, encoding="utf-8") as fh:
            content = fh.read()
        if q in content.lower():
            traffar.append({
                "titel": "Onboarding",
                "lank": "/hjalp/onboarding",
                "utdrag": content.strip()[:200]
            })
    
    return traffar[:5]
