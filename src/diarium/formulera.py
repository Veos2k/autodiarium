"""AI-stödet formulerar om text som en person har skrivit, direkt i formuläret (användaren 2026-10-09).

Rubriker och beskrivningar blir korta och neutrala, i diariets stil, utan namn och känsliga uppgifter. Anteckningens
text och "Vad begärs?" behåller alla fakta. Personen kan alltid växla tillbaka till sin egen text (ikonen i fältet).
Det sker i formuläret, före sparandet: en sparad tjänsteanteckning är en PDF, och filer går inte att byta (append-only).
"""
import re

KORT = 80  # rubriker och beskrivningar i diariet

_DIARIET = ("Texten står i diariet, som vem som helst kan läsa. Skriv den kort och neutral, i diariets stil, till "
            "exempel \"Anmälan om kränkande behandling – åk 4\" eller \"Samtal med vårdnadshavare om skolskjuts\". "
            "Ta bort namn på elever, vårdnadshavare och andra privatpersoner, personnummer, adresser, telefonnummer, "
            "e-postadresser och känsliga uppgifter (till exempel hälsa, diagnoser, sociala förhållanden). Skriv i "
            "stället \"elev\", \"vårdnadshavare\", \"personal\" eller årskurs och klass. Myndigheters, skolors och "
            "företags namn får stå kvar. Börja med stor bokstav, ingen punkt på slutet, högst 80 tecken.")

FALT = {
    "beskrivning": ("beskrivningen av en handling", _DIARIET),
    "anteckning_rubrik": ("rubriken på en tjänsteanteckning", _DIARIET + " Använd anteckningens text (nedan) så att "
                          "rubriken säger vad samtalet eller mötet gällde."),
    "arende_rubrik": ("rubriken på ett ärende", _DIARIET),
    # Användaren 2026-10-24: rubriken på ett nytt elevärende renskrivs, så att registret blir snyggt och enhetligt och
    # går att läsa också för den i elevhälsoteamet som har svårt med svenska.
    "elevarende_rubrik": ("rubriken på ett elevärende i elevhälsans register", _DIARIET + " Skriv rubriken enhetligt: "
                          "först vad ärendet gäller, sedan ett tankstreck och årskurs eller klass om den står i texten, "
                          "till exempel \"Kränkande behandling i omklädningsrummet – 7A\", \"Hög frånvaro – åk 8\" eller "
                          "\"Oro för elevens mående – 9B\". Använd vanliga, enkla ord som är lätta att förstå också för den "
                          "som inte har svenska som modersmål: inga förkortningar, ingen slang, inga svåra fackord. "
                          "Behåll vad det gäller; lägg inte till något som inte står i texten."),
    "anteckning": ("texten i en tjänsteanteckning", "Skriv om till en saklig tjänsteanteckning på korrekt svenska: "
                   "kort, tydlig och opersonlig, det viktigaste först, i den ordning det hände. Behåll alla fakta: vem "
                   "som sade vad, namn, datum, tider och vad man kom överens om. Skriv ut talspråk och sms-förkortningar "
                   "(o = och, va = var, tbx = tillbaka). Ta inte bort och lägg inte till något. Står texten under rubriker "
                   "(rader som slutar med kolon), behåll rubrikerna och deras ordning, och ta bort en rubrik som inget "
                   "står under. "
                   "Inga värderingar eller gissningar."),
    "begaran": ("texten Vad begärs? i en begäran om allmän handling", "Skriv om till en tydlig och standardiserad "
                "formulering av vad personen begär: vilka handlingar, vilket ämne och vilken tid. Till exempel "
                "\"Kopior av styrelsens protokoll från januari–mars 2027\". Behåll alla uppgifter som behövs för att "
                "hitta handlingarna, också namn och datum. Lägg inte till något."),
    "overvaganden": ("skolans överväganden i ett beslut om att inte lämna ut eller att maska allmänna handlingar",
                     "Skriv i myndighetsstil, sakligt och kort: vilken skada eller vilket men som kan uppstå om "
                     "uppgifterna röjs, och varför maskning räcker eller varför ett delvis utlämnande inte räcker. "
                     "Behåll personens bedömning och alla lagrum. Inga namn eller uppgifter som omfattas av sekretess."),
    "makulering": ("förklaringen till varför en registrering makuleras", "Förklaringen står kvar i diariet. Skriv "
                   "en kort och saklig förklaring av vad som blev fel vid registreringen. Inga namn eller känsliga "
                   "uppgifter. Högst 500 tecken."),
}

SYSTEM = ("Du hjälper en skola att formulera texter i sitt diarium. Du svarar bara med JSON: {\"text\": \"...\"}. "
          "text är den omskrivna texten. Är texten redan bra, svara med samma text.")


def _lika(a, b):
    n = lambda s: re.sub(r"[\s.]+", " ", s or "").strip().lower()
    return n(a) == n(b)


VANTA = 45  # sekunder; fältet och Spara är låsta så länge, så hellre personens egen text än en lång väntan


async def _llm(prompt, system, schema, vanta=VANTA):
    """Ett anrop till AI-stödet som ger upp efter `vanta` sekunder (när den lokala modellen är upptagen, 2026-10-10)."""
    import asyncio
    from .agent import ask_llm
    return await asyncio.wait_for(ask_llm(prompt, system, schema, tank=False), vanta)


async def formulera(falt, text, sammanhang=""):
    """Föreslå en omskriven text. Returnerar den nya texten, eller None när den är bra som den är, när förslaget
    bryter mot reglerna eller när AI-stödet inte svarar."""
    from .service import validate_beskrivning
    text = (text or "").strip()
    sammanhang = (sammanhang or "").strip()
    # En tom rubrik på en anteckning skrivs utifrån anteckningens text (användaren 2026-10-10).
    ny_rubrik = falt == "anteckning_rubrik" and len(text) < 3 and len(sammanhang) >= 3
    if falt not in FALT or (len(text) < 3 and not ny_rubrik):
        return None
    vad, regler = FALT[falt]
    maxlangd = KORT if falt.endswith("rubrik") or falt == "beskrivning" else 4000
    if ny_rubrik:
        prompt = f"Skriv {vad}.\n\nRegler: {regler}\n\nAnteckningens text:\n{sammanhang[:3000]}"
    else:
        prompt = (f"Formulera om {vad}.\n\nRegler: {regler}\n\nTexten som personen skrev:\n{text[:4000]}"
                  + (f"\n\nSammanhang (skriv inte om det, använd det bara för att förstå):\n{sammanhang[:3000]}"
                     if sammanhang else ""))
    schema = {"type": "object", "properties": {"text": {"type": "string", "maxLength": maxlangd}}, "required": ["text"]}
    try:
        svar = await _llm(prompt, SYSTEM, schema)
    except Exception as e:  # AI-stödet är inte igång eller svarade fel: personens text gäller
        print("formulera misslyckades: " + str(e))
        return None
    ny = " ".join(str(svar.get("text") or "").split()) if maxlangd == KORT else str(svar.get("text") or "").strip()
    if maxlangd == KORT:
        ny = ny.rstrip(".")
    if not ny or _lika(ny, text) or len(ny) > maxlangd:
        return None
    if maxlangd == KORT and validate_beskrivning(ny):
        return None
    return ny


async def overvaganden(conn, begaran_id):
    """Ett förslag till skolans överväganden i beslutet, utifrån prövningen av varje handling (användaren
    2026-10-09). None när allt lämnas ut, eller när AI-stödet inte svarar. Inget sparas."""
    from .katalog import LAGRUM
    rader = conn.execute("""
        SELECT h.beskrivning, bh.status, bh.lagrum, bh.motivering,
               (SELECT COUNT(*) FROM maskning m JOIN fil f ON f.id = m.fil_id
                WHERE f.handling_id = h.id AND m.status = 'FORSLAG') AS rutor
        FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id
        WHERE bh.begaran_id = ? ORDER BY h.id""", (begaran_id,)).fetchall()
    ej_ut = [r for r in rader if r["status"] in ("DELVIS", "SEKRETESS")]
    if not ej_ut:
        return None
    b = conn.execute("SELECT begaran_text FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    lista = "\n".join(
        f"- {r['beskrivning'] or 'Handling'}: "
        + ("lämnas ut med maskning" + (f" ({r['rutor']} maskade ställen)" if r["rutor"] else "") if r["status"] == "DELVIS"
           else "lämnas inte ut")
        + (f", {r['lagrum']} – skyddar {LAGRUM.get(r['lagrum'], {}).get('skyddar', '')}" if r["lagrum"] else "")
        + (f". Bedömning: {r['motivering']}" if r["motivering"] else "")
        for r in ej_ut)
    prompt = ("Skriv skolans överväganden i ett beslut om en begäran att få ta del av allmänna handlingar. Texten står "
              "i beslutet under rubriken Skolans överväganden. Lagrummen står redan under Skäl.\n\n"
              f"Det som begärs: {(b['begaran_text'] if b else '') or 'okänt'}\n\nPrövningen:\n{lista}\n\n"
              "Skriv 3–6 meningar i myndighetsstil: vilka slags uppgifter som döljs (allmänt, aldrig själva "
              "uppgifterna eller namn), vilken skada eller vilket men som kan uppstå om de röjs, och varför maskning "
              "räcker eller varför ett delvis utlämnande inte räcker. Ingen hälsning, ingen rubrik.")
    schema = {"type": "object", "properties": {"text": {"type": "string", "maxLength": 1500}}, "required": ["text"]}
    try:
        svar = await _llm(prompt, SYSTEM, schema, vanta=120)  # längre text; fältet är tomt, inget hindrar att spara
    except Exception as e:
        print("overvaganden misslyckades: " + str(e))
        return None
    text = str(svar.get("text") or "").strip()
    return text or None
