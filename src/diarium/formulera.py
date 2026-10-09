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
    "anteckning": ("texten i en tjänsteanteckning", "Skriv om till en saklig tjänsteanteckning på korrekt svenska: "
                   "kort, tydlig och opersonlig, det viktigaste först, i den ordning det hände. Behåll alla fakta: vem "
                   "som sade vad, namn, datum, tider och vad man kom överens om. Skriv ut talspråk och sms-förkortningar "
                   "(o = och, va = var, tbx = tillbaka). Ta inte bort och lägg inte till något. "
                   "Inga värderingar eller gissningar."),
    "begaran": ("texten Vad begärs? i en begäran om allmän handling", "Skriv om till en tydlig och standardiserad "
                "formulering av vad personen begär: vilka handlingar, vilket ämne och vilken tid. Till exempel "
                "\"Kopior av styrelsens protokoll från januari–mars 2027\". Behåll alla uppgifter som behövs för att "
                "hitta handlingarna, också namn och datum. Lägg inte till något."),
    "makulering": ("förklaringen till varför en registrering makuleras", "Förklaringen står kvar i diariet. Skriv "
                   "en kort och saklig förklaring av vad som blev fel vid registreringen. Inga namn eller känsliga "
                   "uppgifter. Högst 500 tecken."),
}

SYSTEM = ("Du hjälper en skola att formulera texter i sitt diarium. Du svarar bara med JSON: {\"text\": \"...\"}. "
          "text är den omskrivna texten. Är texten redan bra, svara med samma text.")


def _lika(a, b):
    n = lambda s: re.sub(r"[\s.]+", " ", s or "").strip().lower()
    return n(a) == n(b)


async def _llm(prompt, system, schema):
    from .agent import ask_llm
    return await ask_llm(prompt, system, schema, tank=False)


async def formulera(falt, text, sammanhang=""):
    """Föreslå en omskriven text. Returnerar den nya texten, eller None när den är bra som den är, när förslaget
    bryter mot reglerna eller när AI-stödet inte svarar."""
    from .service import validate_beskrivning
    text = (text or "").strip()
    if falt not in FALT or len(text) < 3:
        return None
    vad, regler = FALT[falt]
    maxlangd = KORT if falt.endswith("rubrik") or falt == "beskrivning" else 4000
    prompt = (f"Formulera om {vad}.\n\nRegler: {regler}\n\nTexten som personen skrev:\n{text[:4000]}"
              + (f"\n\nSammanhang (skriv inte om det, använd det bara för att förstå):\n{sammanhang[:3000]}"
                 if sammanhang and sammanhang.strip() else ""))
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
