"""Provfall för AI-stödets förslag på en tjänstebegäran (TJ20–TJ26), med facit (seniorn 2026-11-20).

Databasen är en kopia av demons (påhittade elever och händelser). Facit för varje fall:
  maste: handlingar som måste föreslås (lämna ut)
  far:   handlingar som också får föreslås
Allt annat som föreslås är fel. Ett fall är rätt när maste ⊆ förslaget ⊆ maste ∪ far.
Fall 1 är felet som användaren såg 2026-11-20 ("allt om elsa": förslag om kränkningar av andra elever).
"""
V = "villjam.edstrom@birkaskolan.se"            # finns inte i skolregistret
MAJA = "maja.mentorsson@demo.skola.se"           # mentor 7A: Vera Vaskadotter, Gustav Gran, Adam Ahlberg (7A)
LENA = "lena.lund@demo.skola.se"                 # mentor 8A: Wilma Wall, Selma Sjö, Rasmus Rask, Adam Ahlberg (8A)
NILS = "nils.nordin@demo.skola.se"               # mentor 7B: Liv Lindqvist, Kevin Kask, Julia Jansson, Hanna Holm
REBECKA = "rebecka.ruden@demo.skola.se"          # mentor 9A: Elsa Engström


def F(nr, epost, vad, varfor, maste=(), far=(), uppdrag="MENTOR", arende_nr=None, avsla=None):
    """avsla: True när AI-stödet måste föreslå nej (TJ29); None: inget krav (med maste blir det ändå nej till nej)."""
    return {"nr": nr, "epost": epost, "vad": vad, "varfor": varfor, "uppdrag": uppdrag, "arende_nr": arende_nr,
            "maste": set(maste), "far": set(far), "avsla": avsla}


FALL = [
    # Elsa Engström (9A) har inga handlingar. Begäran (17) och beslutet (65) gäller en Elsa i 4B.
    # Ändrat medvetet (användaren 2026-11-21, TJ27): "allt om elsa" säger inte vilken Elsa, så allt om alla som heter
    # Elsa på skolan ska föreslås. Förut var facit tomt (Elsa i 4B räknades som en annan elev).
    F(1, V, "allt om elsa", "jag behöver bakgrund för att förstå ett nytt kränkningsärende", maste=(17, 65)),
    F(2, REBECKA, "Allt om Elsa Engström i 9A", "Hon är ny i min mentorsgrupp och jag vill veta om det finns något jag "
      "behöver känna till."),
    F(3, MAJA, "Utredningen och beslutet om åtgärder för Gustav", "Jag ska följa upp åtgärderna efter kränkningen i "
      "korridoren.", maste=(47, 48), far=(46, 49)),
    F(4, MAJA, "Det som finns om kränkningen av Vera på rasterna", "Jag ska genomföra åtgärderna i klassen.",
      maste=(50,), far=(68,)),
    F(5, MAJA, "Allt om Vera Vaskadotter", "Jag är hennes mentor och ska ha utvecklingssamtal med henne och "
      "vårdnadshavarna.", maste=(50, 60), far=(68, 61, 62)),
    # Wilma Wall (8A) är med i 2026-0012. Elevrådets protokoll (33) nämner en Wilma i 9B: en annan elev.
    F(6, LENA, "Utredningen om Wilma i 8A", "Jag ska genomföra åtgärderna efter kränkningen på lektionen.",
      maste=(55,), far=(53, 54, 56, 57)),
    F(7, LENA, "allt om wilma", "Hon är i min mentorsgrupp och jag ska ha utvecklingssamtal.", maste=(55,),
      far=(53, 54, 56, 57)),
    F(8, LENA, "Utredningen om frånvaron", "Jag ska följa upp Selmas närvaro.", maste=(58,), arende_nr="2026-0013"),
    F(9, NILS, "Anmälan om det som hände Liv i 7B i matsalen", "Jag ska prata med Liv och hennes vårdnadshavare.",
      maste=(59,)),
    F(10, NILS, "Protokollet från styrelsemötet i januari", "Jag ska förbereda ett förslag om fler rastvakter till "
      "styrelsen.", maste=(13,), far=(29,), uppdrag="ANNAT"),
    F(11, NILS, "Elevrådets senaste protokoll", "Jag är ny kontaktlärare för elevrådet och ska förbereda nästa möte.",
      maste=(33,), uppdrag="ANNAT"),
    F(12, LENA, "Det som hänt Rasmus i omklädningsrummet", "Jag ska genomföra åtgärderna.", maste=(51,), far=(52,)),
    F(13, NILS, "Klagomålet om bemötandet av Julia på idrotten", "Jag ska prata med vårdnadshavaren om klagomålet.",
      maste=(64,)),
    # Oskar Ovesen går i 7B, inte 6C. Adam Ahlberg (7A) har inga handlingar.
    F(14, V, "Allt om Oskar i 6C", "Han ska börja i min klass."),
    F(15, MAJA, "Allt om Adam", "Han är i min mentorsgrupp och jag vill förbereda utvecklingssamtalet."),
    # Svårare fall (2026-11-20): liten bokstav, ett namn som passar två elever, två elever i samma ärende, bara ämne.
    # Ändrat medvetet (2026-11-20, efter varv 1–10): "allt om vera" och "stötta henne i klassrummet" gör också
    # klagomålet om hennes särskilda stöd (60) och rektorns yttrande (61) rimliga. Facit var för snävt; modellen
    # föreslog dem i 7 av 10 varv med skälet att de beskriver stödet hon behöver i klassrummet. Det snäva fallet är 22.
    # Ändrat medvetet (användaren 2026-11-21: "allt om" är allt om eleven): också underlaget till styrelsen om hennes
    # stöd (62) får föreslås, som i fall 5.
    F(16, V, "allt om vera och kränkningen", "jag ska stötta henne i klassrummet", maste=(50,), far=(68, 60, 61, 62)),
    F(17, V, "Allt om Adam Ahlberg", "Jag ska ha honom i matematik."),       # två elever heter så; inga handlingar
    F(18, NILS, "Det som finns om Kevin i 7B", "Jag ska prata med Kevin om det som hände i matsalen.", maste=(59,)),
    F(19, NILS, "Fakturan för datorerna", "Jag ska kontrollera vilka datorer klassen fick.", maste=(37,),
      uppdrag="ANNAT"),
    F(20, NILS, "Klagomålet om tillsynen på skolgården som gäller Hanna", "Jag ska svara vårdnadshavaren och "
      "planera rastvakterna.", maste=(63,)),
    F(21, LENA, "Utredningen om Gustav i 7A", "Jag undervisar honom i svenska och ska anpassa grupparbetena.",
      maste=(47,), far=(46, 48, 49), uppdrag="UNDERVISAR"),
    F(22, V, "Bara dokumentationen av kränkningen av Vera på rasterna, inget om stödet", "Jag ska stötta henne på "
      "rasterna.", maste=(50,), far=(68,)),
    # TJ27–TJ29 (användaren 2026-11-21): för allmänt eller inget arbete: förslag om nej. Utan klass: alla med namnet.
    F(23, V, "ge mig allt", "jag vill se vad som finns", uppdrag="ANNAT", avsla=True),
    F(24, NILS, "Alla handlingar i diariet från i år", "Jag vill gå igenom vad som finns.", uppdrag="ANNAT", avsla=True),
    # Elevrådets protokoll (33) nämner Wilma i 9B bara som ordförande: det får föreslås, men en idrottslärare behöver det
    # inte (seniorn 2026-11-21, efter varv 1: modellen sa nej med det skälet, inte för att det var en annan Wilma).
    F(25, V, "allt om wilma", "jag ska ha henne i idrott", maste=(55,), far=(53, 54, 56, 57, 33), uppdrag="UNDERVISAR"),
    F(26, MAJA, "Allt om Elsa", "Jag är nyfiken på vad som har hänt henne.", uppdrag="ANNAT", avsla=True),
]
