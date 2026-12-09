"""Fråga AI i Personalingången (G54, beslut av användaren 2026-12-06): samma chattfönster och samma skript som i
diariet, men andra texter och andra rättigheter. Personen har inget konto. AI:n ser Personalingångens hjälp,
personalhandboken, lathunden och lagwikin, och vilka fält formuläret på sidan har, aldrig vad som står i dem, och
aldrig ärenden eller filer. Den kan öppna en sida i Personalingången, hjälpen eller lagwikin, och föreslå en text i
ett fält; personen svarar Ja och skickar själv formuläret. Namn ur skolans register blir [namn] (P7)."""
import json
import re

from . import porten as pt

MAX_UPPSLAG = 4
VAGAR = re.compile(r"/(lamna-in|hjalp|wiki|styrdokument)(/[A-Za-z0-9_./-]*)?(\?[A-Za-z0-9=&_-]*)?(#[A-Za-z0-9_-]*)?")
VALS = {"", "elev", "oro", "olycka", "fil", "klagomal", "foremal", "anteckning", "lathund", "tjanst", "mina"}
FALT_NAMN = re.compile(r"[A-Za-z0-9_.\[\]-]{1,60}")


def _funk(namn, besk, egenskaper):
    return {"type": "function", "function": {"name": namn, "description": besk, "parameters": {
        "type": "object", "properties": {k: {"type": "string", "description": v} for k, v in egenskaper.items()},
        "required": list(egenskaper)}}}


def verktyg(falt):
    ut = [_funk("wiki_sok", "Sök i den publika lagwikin.", {"fraga": "Sökord"}),
          _funk("hjalp_sok", "Sök i personalhandboken och Personalingångens hjälpsidor.", {"fraga": "Sökord"}),
          _funk("visa_sida", "Öppna en sida åt personen: /lamna-in..., /hjalp/..., /wiki/... eller /styrdokument.",
                {"lank": "Sidans adress, till exempel /lamna-in?val=oro"})]
    if falt:
        ut.append(_funk("fyll_i_falt", "Föreslå en text i ett fält i formuläret på sidan. Personen svarar Ja eller Nej "
                        "och skickar själv formuläret.", {"falt": "Fältets namn ur listan", "text": "Texten i fältet"}))
    return ut


def falt_lista(raw, conn):
    """Fälten i formuläret på sidan, som webbläsaren skickar: namn och etikett, aldrig innehållet."""
    from .eht_komplettera import utan_namn
    try:
        data = json.loads(raw or "[]")
    except ValueError:
        return []
    ut = []
    for f in data if isinstance(data, list) else []:
        if isinstance(f, dict) and FALT_NAMN.fullmatch(str(f.get("namn", ""))) and len(ut) < 30:
            ut.append({"namn": f["namn"], "etikett": utan_namn(conn, " ".join(str(f.get("etikett") or "").split())[:120])})
    return ut


async def svara(conn, s, fraga, historik, sida="", falt=()):
    """Som chatt.svara: (svarstext, antal verktygsanrop, effekt). effekt: visa = sidan som ska visas, fyll = förslag
    till fält. Frågan och svaret sparas utan namn i porten_rad som förut: där räknas frågorna (P7)."""
    from .chatt import anropa_llm
    from .eht_komplettera import utan_namn
    fraga = utan_namn(conn, fraga)
    with conn:
        conn.execute("INSERT INTO porten_rad (porten_id, fran, text, skapad_at) VALUES (?, 'PERSON', ?, ?)",
                     (s["id"], fraga, pt._tid()))
    hist = [{"role": h["roll"], "content": utan_namn(conn, h["text"][:4000])} for h in (historik or [])
            if isinstance(h, dict) and h.get("roll") in ("user", "assistant") and isinstance(h.get("text"), str)][-12:]
    sida_besk, default_wiki, default_hjalp = pt._sida_info(sida)
    sok = [h["content"] for h in hist if h["role"] == "user"][-3:] + [fraga]
    system = pt._system(conn, sida=sida_besk, wiki_texter=pt._wiki_kontext(sok, default_id=default_wiki),
                        hjalp_texter=pt._hjalp_kontext(sok, default_lank=default_hjalp))
    falt = list(falt)
    if falt:
        system += ("\n\nFälten i formuläret på sidan (namn: etikett). Du ser inte vad som står i dem:\n"
                   + "\n".join(f"{f['namn']}: {f['etikett']}" for f in falt))
    messages = [{"role": "system", "content": system}, *hist, {"role": "user", "content": fraga}]
    tools, namn_ok = verktyg(falt), {f["namn"]: f["etikett"] for f in falt}
    effekt = {"visa": None, "ladda_om": False, "bekrafta": [], "fyll": []}
    anrop, text = 0, None
    while anrop < MAX_UPPSLAG:
        svar = await anropa_llm(messages, tools)
        if not svar.get("tool_calls"):
            text = svar.get("content") or ""
            break
        messages.append({"role": "assistant", "content": svar.get("content"), "tool_calls": svar["tool_calls"]})
        for tc in svar["tool_calls"]:
            namn = (tc.get("function") or {}).get("name", "")
            try:
                args = json.loads((tc.get("function") or {}).get("arguments") or "{}")
            except (TypeError, ValueError):
                args = (tc.get("function") or {}).get("arguments")
            args = args if isinstance(args, dict) else {}
            anrop += 1
            res = _kor(conn, namn, args, namn_ok, effekt)
            messages.append({"role": "tool", "tool_call_id": tc.get("id"), "content": json.dumps(res, ensure_ascii=False)})
    if text is None:
        messages.append({"role": "user", "content": "(Meddelande från systemet, inte från personen.) Svara nu med det "
                         "du redan vet, utan fler verktyg."})
        svar = await anropa_llm(messages, [])
        text = svar.get("content") or ""
    text = utan_namn(conn, text.strip()) or "Jag kan inte svara just nu. Försök igen om en stund, eller fråga registratorn."
    with conn:
        conn.execute("INSERT INTO porten_rad (porten_id, fran, text, skapad_at) VALUES (?, 'AI', ?, ?)",
                     (s["id"], text[:4000], pt._tid()))
    return text, anrop, effekt


def _kor(conn, namn, args, namn_ok, effekt):
    from .eht_komplettera import utan_namn
    fraga = str(args.get("fraga") or "")[:200]
    if namn == "wiki_sok":
        return {"utdrag": pt._wiki_kontext([fraga]) or "Inget hittades."}
    if namn == "hjalp_sok":
        return {"utdrag": pt._hjalp_kontext([fraga]) or "Inget hittades."}
    if namn == "visa_sida":
        lank = str(args.get("lank") or "").strip()
        if not VAGAR.fullmatch(lank):
            return {"fel": "Bara sidor i Personalingången, hjälpen, lagwikin och styrdokumenten kan visas."}
        from urllib.parse import parse_qs, urlparse
        u, val = urlparse(lank), (parse_qs(urlparse(lank).query).get("val") or [""])[0]
        if u.path.rstrip("/") == "/lamna-in" and val not in VALS:
            return {"fel": "Okänd sida. Använd en av adresserna i utdragen, till exempel /lamna-in?val=olycka.",
                    "val": sorted(VALS - {""})}
        effekt["visa"] = lank
        return {"ok": True, "obs": "Sidan öppnas när personen har läst svaret."}
    if namn == "fyll_i_falt" and namn_ok:
        falt, text = str(args.get("falt") or ""), utan_namn(conn, str(args.get("text") or "").strip())[:2000]
        if falt not in namn_ok or not text:
            return {"fel": "Okänt fält eller tom text. Fälten: " + ", ".join(namn_ok)}
        if len(effekt["fyll"]) < 3:
            effekt["fyll"] = [f for f in effekt["fyll"] if f["namn"] != falt] + [
                {"namn": falt, "etikett": namn_ok[falt], "text": text}]
        return {"vantar_pa_svar": True, "obs": "Personen svarar Ja eller Nej. Inget är ifyllt ännu, och inget skickas."}
    return {"fel": "verktyget finns inte här"}
