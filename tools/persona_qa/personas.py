"""Autodiarium QA-personas för autonom webbläsartestning med Gemini Computer Use.

Varje persona motsvarar en verklig roll på demon (DIARIUM_DEMO=1), med realistiska
mål och minst två medvetna kantfall / behörighetskontroller.
"""
from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class Persona:
    id: str
    namn: str
    roll: str
    start_path: str
    demo_knapp: str | None  # Knappetikett på /inlogg, eller None för public/personal
    uppdrag: Tuple[str, ...]
    kantfall: Tuple[str, ...]
    kraver_porten: bool = False


PERSONAS: Tuple[Persona, ...] = (
    Persona(
        id="public",
        namn="Allmänheten (oautentiserad)",
        roll="PUBLIC",
        start_path="/hjalp",
        demo_knapp=None,
        uppdrag=(
            "Granska /hjalp och öppna de publika sidorna (/wiki/skollagen-5, /klagomal/lamna och om länken finns även /oppet).",
            "Kontrollera att inga elevnamn eller känsliga uppgifter syns på öppna sidor.",
            "Öppna /oppet/begar och testa formuläret för begäran om allmän handling.",
        ),
        kantfall=(
            "Försök skicka /oppet/begar med tomma obligatoriska fält och kontrollera tydligt svenskt felmeddelande.",
            "Navigera direkt till /, /installningar och /handlingar/1 och bekräfta att du blockeras/skickas till /inlogg.",
        ),
    ),
    Persona(
        id="personal",
        namn="Skolpersonal (Personalingången)",
        roll="PERSONAL",
        start_path="/lamna-in",
        demo_knapp=None,
        kraver_porten=True,
        uppdrag=(
            "Kontrollera startsidan /lamna-in (6 kort under Registrera uppgifter + Hämta uppgifter med 'Min sida — uppgifter och ärenden' som visar antal uppgifter att göra).",
            "Öppna Min sida (/lamna-in/mina), granska snabböversikten överst samt sektionerna 'Att göra', 'Dina pågående ärenden', 'Det du har bett om', 'Dina inlämnade filer' och 'Historik'. Kontrollera att omhändertaget föremål visar vilket föremål det gäller (t.ex. Mobiltelefon), klicka på 'Visa din dokumentation' för att se handlingen som sidbild (utan nedladdning) och gå tillbaka till Min sida.",
            "Klicka på 'Be om handlingar i ärendet' på en öppen uppgift i ett annat ärende och bekräfta att ärendenumret är förifyllt på /lamna-in?val=tjanst. Gå tillbaka till Min sida och markera det omhändertagna föremålet som återlämnat med en kort anteckning och verifiera att det flyttas till Historik.",
        ),
        kantfall=(
            "Försök skicka /lamna-in?val=foremal eller /lamna-in?val=klagomal utan obligatoriska fält och verifiera felmeddelande.",
            "Navigera direkt till / och /installningar och bekräfta att en Porten-session inte ger tillgång till inloggade diariet.",
        ),
    ),
    Persona(
        id="rita",
        namn="Rita Registrator",
        roll="ADMIN",
        start_path="/",
        demo_knapp="Rita Registrator",
        uppdrag=(
            "Granska listan på Idag (/) och öppna antingen en obehandlad handling, en GDPR-raderingsbegäran eller en begäran om allmän handling.",
            "Öppna ett öppet ärende, expandera 'Uppgifter i ärendet' och kontrollera att personal från skolregistret ('Personal (via Personalingång)') finns valbar i listan 'Vem gör den?' tillsammans med fältet för instruktion.",
            "Kontrollera /inlamningar (inkomna filer från Personalingången) och /tjanst och verifiera att layout, badges och knappar fungerar utan överlapp.",
        ),
        kantfall=(
            "Försök skicka ett formulär med saknat obligatoriskt fält och verifiera tydligt felmeddelande.",
            "Kontrollera om sidorna har trasiga knappar, överlappande text eller oväntade konsolfel.",
        ),
    ),
    Persona(
        id="bo",
        namn="Bo Beslutsfattare",
        roll="BESLUTSFATTARE",
        start_path="/",
        demo_knapp="Bo Beslutsfattare",
        uppdrag=(
            "Öppna Idag (/) och inspektera poster under 'Väntar på dig' och 'Allt som pågår'.",
            "Öppna ett elevärende eller en handling för sekretessprövning och kontrollera knappar, rubriker och nästa steg.",
            "Kontrollera att Fråga AI-chatten går att öppna och stänga utan layoutfel.",
        ),
        kantfall=(
            "Testa att klicka igenom ett ärendesteg och gå tillbaka via tillbaka-länken; se att listor inte tappar kontext eller dubblerar rader.",
            "Navigera direkt till /installningar och verifiera att rektor inte kommer åt administratörsinställningar (403).",
        ),
    ),
    Persona(
        id="eva",
        namn="Eva Elevhälsa",
        roll="EHT",
        start_path="/eht",
        demo_knapp="Eva Elevhälsa",
        uppdrag=(
            "Kontrollera /eht som Elevhälsa och öppna ett elevärende som Eva har behörighet till.",
            "Kontrollera att menyn och hjälpsidan är anpassade för Elevhälsan.",
        ),
        kantfall=(
            "Navigera direkt till /installningar, /huvudman och /inlamningar och verifiera att EHT nekas tillgång (403).",
            "Försök skicka en tom kommentar/anteckning på ett ärende och verifiera felhantering.",
        ),
    ),
    Persona(
        id="hugo",
        namn="Hugo Huvudman",
        roll="HUVUDMAN",
        start_path="/huvudman",
        demo_knapp="Hugo Huvudman",
        uppdrag=(
            "Granska /huvudman, /klagomal och /huvudman/personer och öppna ett ärende eller klagomål.",
            "Kontrollera att elevnamn är korrekt avidentifierade (alias) i styrelseunderlag och översikter.",
        ),
        kantfall=(
            "Navigera direkt till /installningar, /eht och /handlingar/1 och verifiera att behörighetsgränsen håller (403).",
            "Testa ett formulär med saknade obligatoriska uppgifter och verifiera tydligt felmeddelande.",
        ),
    ),
    Persona(
        id="rut",
        namn="Rut Revisor",
        roll="REVISOR",
        start_path="/",
        demo_knapp="Rut Revisor",
        uppdrag=(
            "Inspektera diariet och loggarna i läsläge (/, /sok och /logg/verifiera) och kontrollera att allt är lättläst.",
            "Verifiera att inga ändrings-, raderings- eller beslutsknappar visas för revisor.",
        ),
        kantfall=(
            "Navigera direkt till /installningar och /inlamningar och verifiera att revisor blockeras (403).",
            "Öppna en handling och kontrollera vad revisor ser resp. inte kan ändra.",
        ),
    ),
    Persona(
        id="sam",
        namn="Sam Systemadmin",
        roll="SYSADMIN",
        start_path="/installningar",
        demo_knapp="Sam Systemadmin",
        uppdrag=(
            "Kontrollera /installningar: navigera mellan sektioner/användarhantering och verifiera ren layout.",
            "Kontrollera drift-/statusvyer och att hjälplänkar fungerar.",
        ),
        kantfall=(
            "Testa att skicka en ogiltig/tom användar- eller inställningsinmatning (utan att förstöra systemet) och kontrollera validering.",
            "Kontrollera att inga oväntade fel eller 5xx uppstår i systemadminvyerna.",
        ),
    ),
)

PERSONA_BY_ID = {p.id: p for p in PERSONAS}


def bygg_uppdrag_prompt(persona: Persona, base_url: str, max_steps: int) -> str:
    mal = "\n".join(f"  {i}. {g}" for i, g in enumerate(persona.uppdrag, 1))
    kant = "\n".join(f"  {i}. {k}" for i, k in enumerate(persona.kantfall, 1))
    return (
        f"Du testar webbapplikationen Autodiarium på {base_url} som persona: {persona.namn} (roll: {persona.roll}).\n"
        f"Du är redan inloggad/autentiserad i webbläsaren och står på startsidan ({base_url}{persona.start_path}).\n"
        f"Du har högst {max_steps} steg. Avsluta i god tid så du hinner skriva din slutrapport.\n\n"
        f"Mål att genomföra:\n{mal}\n\n"
        f"Kantfall & behörighetskontroller att testa:\n{kant}\n\n"
        "Regler:\n"
        f"- Stanna alltid på {base_url}. Navigera aldrig till externa webbplatser.\n"
        "- Leta efter verkliga buggar: trasiga flöden, 500/404-fel, tomma sidor, knappar som inte gör något, "
        "layoutproblem (klippta knappar, överlapp, horisontell skroll), felaktiga behörigheter (t.ex. att en roll ser "
        "eller kan ändra något den inte borde), läckta elevnamn i öppna vyer, eller oklara svenska texter.\n"
        "- Skriv inga riktiga personuppgifter — använd bara påhittade testtexter.\n"
        "- När du är klar med målen och kantfallen (eller stöter på en blockering), sluta kalla verktyg och skriv "
        "en koncis, strukturerad buggrapport i Markdown på svenska med avsnitten:\n"
        "  1. Sammanfattning (OK / Fynd)\n"
        "  2. Genomförda steg och URL:er\n"
        "  3. Upptäckta buggar & UX-brister (för varje fynd: Allvarlighetsgrad [Hög/Medel/Låg], URL, Exakta steg, "
        "Förväntat, Observerat)\n"
        "  Om inga buggar hittades, skriv tydligt 'Inga buggar hittade' under punkt 3."
    )
