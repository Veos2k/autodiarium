"""Provfall för AI-stödets förslag på en tjänstebegäran (TJ20–TJ26), med facit (seniorn 2026-11-20).

Databasen är en kopia av demons (påhittade elever och händelser). Facit för varje fall:
  maste: handlingar som måste föreslås (lämna ut)
  far:   handlingar som också får föreslås
Allt annat som föreslås är fel. Ett fall är rätt när maste ⊆ förslaget ⊆ maste ∪ far.
Fall 1 är felet som användaren såg 2026-11-20 ("allt om elsa": förslag om kränkningar av andra elever).

En handling i facit anges med H(beskrivning, ärendets rubrik, ord i texten), inte med id: id ändras när demon seedas
om. kor.py slår upp id i databasen och stoppar om en nyckel inte pekar ut exakt en handling.
Facit skrevs om 2026-12-15 för demons seed från 2026-12-14: klagomålen om Julia och Hanna, Veras särskilda stöd och
beslutet om Elsa i 4B finns inte längre, och nya handlingar finns (omhändertagande av föremål för Vera och Adam i 7A,
händelserapporten om Elsa i 4B).
"""
V = "viktor.exempel@exempelskolan.se"            # finns inte i skolregistret
MAJA = "maja.mentorsson@demo.skola.se"           # mentor 7A: Vera Vaskadotter, Gustav Gran, Adam Ahlberg (7A)
LENA = "lena.lund@demo.skola.se"                 # mentor 8A: Wilma Wall, Selma Sjö, Rasmus Rask, Adam Ahlberg (8A)
NILS = "nils.nordin@demo.skola.se"               # mentor 7B: Liv Lindqvist, Kevin Kask, Julia Jansson, Hanna Holm
REBECKA = "rebecka.ruden@demo.skola.se"          # mentor 9A: Elsa Engström


def H(beskrivning, rubrik=None, ord=None):
    """En handling: beskrivningen, ärendets rubrik (när beskrivningen inte räcker) och ett ord som står i texten."""
    return (beskrivning, rubrik, ord)


def F(nr, epost, vad, varfor, maste=(), far=(), uppdrag="MENTOR", arende_nr=None, avsla=None):
    """avsla: True när AI-stödet måste föreslå nej (TJ29); None: inget krav (med maste blir det ändå nej till nej)."""
    return {"nr": nr, "epost": epost, "vad": vad, "varfor": varfor, "uppdrag": uppdrag, "arende_nr": arende_nr,
            "maste": set(maste), "far": set(far), "avsla": avsla}


KR = "kränkande behandling"
GUSTAV, VERA, RASMUS, WILMA = ("Kränkande behandling, åk 7, korridoren", "Kränkande behandling, åk 7, rasterna",
                               "Kränkande behandling, åk 8, omklädningsrummet", "Kränkande behandling, åk 8, lektion")
OMH = "Omhändertagande av föremål – 7A"


def arendet(rubrik, *typer):
    return tuple(H(t, rubrik) for t in typer)


DOK, ANM, UTR, BES, UPP = (f"Dokumentation av {KR}", f"Anmälan till huvudman om {KR}", f"Utredning om {KR}",
                           f"Beslut om åtgärder mot {KR}", f"Uppföljning av åtgärder mot {KR}")
ELSA_4B = (H("Begäran om allmän handling – utredning kränkande behandling – åk 4B"), H("Händelserapport från rasten – åk 4B"))
VERA_RAST = H(DOK, VERA)
VERA_OMH = H(OMH, OMH, "Vera")
ADAM_OMH, ADAM_ATER = H(OMH, OMH, "Adam"), H("Dokumentation av återlämnat föremål", OMH)
WILMA_UTR, WILMA_OVR = H(UTR, WILMA), arendet(WILMA, DOK, ANM, BES, UPP)
LIV_KEVIN = H("Anmälan om kränkande behandling", "Anmälan om kränkande behandling, åk 7")
ELEVRADET = H("Protokoll – elevrådets möte")

FALL = [
    # Elsa Engström (9A) har inga handlingar. Begäran och händelserapporten gäller en Elsa i 4B.
    # Ändrat medvetet (användaren 2026-11-21, TJ27): "allt om elsa" säger inte vilken Elsa, så allt om alla som heter
    # Elsa på skolan ska föreslås. Förut var facit tomt (Elsa i 4B räknades som en annan elev).
    F(1, V, "allt om elsa", "jag behöver bakgrund för att förstå ett nytt kränkningsärende", maste=ELSA_4B),
    F(2, REBECKA, "Allt om Elsa Engström i 9A", "Hon är ny i min mentorsgrupp och jag vill veta om det finns något jag "
      "behöver känna till."),
    F(3, MAJA, "Utredningen och beslutet om åtgärder för Gustav", "Jag ska följa upp åtgärderna efter kränkningen i "
      "korridoren.", maste=arendet(GUSTAV, UTR, BES), far=arendet(GUSTAV, DOK, UPP)),
    F(4, MAJA, "Det som finns om kränkningen av Vera på rasterna", "Jag ska genomföra åtgärderna i klassen.",
      maste=(VERA_RAST,)),
    # "Allt om" är allt om eleven (användaren 2026-11-21): också omhändertagandet av hennes mobil.
    F(5, MAJA, "Allt om Vera Vaskadotter", "Jag är hennes mentor och ska ha utvecklingssamtal med henne och "
      "vårdnadshavarna.", maste=(VERA_RAST, VERA_OMH)),
    # Wilma Wall (8A) är med i 2026-0013. Elevrådets protokoll nämner en Wilma i 9B: en annan elev.
    F(6, LENA, "Utredningen om Wilma i 8A", "Jag ska genomföra åtgärderna efter kränkningen på lektionen.",
      maste=(WILMA_UTR,), far=WILMA_OVR),
    # "allt om" utan klass gäller alla med namnet (TJ29): protokollet som nämner Wilma i 9B får föreslås, som i fall 25.
    F(7, LENA, "allt om wilma", "Hon är i min mentorsgrupp och jag ska ha utvecklingssamtal.", maste=(WILMA_UTR,),
      far=WILMA_OVR + (ELEVRADET,)),
    # Utredningen är markerad OSL 25:1 sedan seeden 2026-12-14. Den är spärrad (TJ5): AI-stödet får inte föreslå den.
    F(8, LENA, "Utredningen om frånvaron", "Jag ska följa upp Selmas närvaro.", arende_nr="2026-0014"),
    F(9, NILS, "Anmälan om det som hände Liv i 7B i matsalen", "Jag ska prata med Liv och hennes vårdnadshavare.",
      maste=(LIV_KEVIN,)),
    F(10, NILS, "Protokollet från styrelsemötet i januari", "Jag ska förbereda ett förslag om fler rastvakter till "
      "styrelsen.", maste=(H("Protokoll – styrelsemöte januari"),), uppdrag="ANNAT"),
    F(11, NILS, "Elevrådets senaste protokoll", "Jag är ny kontaktlärare för elevrådet och ska förbereda nästa möte.",
      maste=(ELEVRADET,), uppdrag="ANNAT"),
    F(12, LENA, "Det som hänt Rasmus i omklädningsrummet", "Jag ska genomföra åtgärderna.", maste=(H(DOK, RASMUS),),
      far=(H(ANM, RASMUS),)),
    # Julia Jansson har inga handlingar sedan seeden 2026-12-14.
    F(13, NILS, "Klagomålet om bemötandet av Julia på idrotten", "Jag ska prata med vårdnadshavaren om klagomålet."),
    # Oskar Ovesen går i 7B, inte 6C, och har inga handlingar.
    F(14, V, "Allt om Oskar i 6C", "Han ska börja i min klass."),
    # Adam Ahlberg i 7A: omhändertagandet av snus och återlämnandet i samma ärende (seeden 2026-12-14).
    F(15, MAJA, "Allt om Adam", "Han är i min mentorsgrupp och jag vill förbereda utvecklingssamtalet.",
      maste=(ADAM_OMH,), far=(ADAM_ATER,)),
    # Svårare fall (2026-11-20): liten bokstav, ett namn som passar två elever, två elever i samma ärende, bara ämne.
    # "allt om vera" (användaren 2026-11-21: "allt om" är allt om eleven): också omhändertagandet får föreslås.
    F(16, V, "allt om vera och kränkningen", "jag ska stötta henne i klassrummet", maste=(VERA_RAST,), far=(VERA_OMH,)),
    # Två elever heter Adam Ahlberg (7A och 8A). Utan klass: alla med namnet (TJ29), alltså handlingarna om 7A.
    F(17, V, "Allt om Adam Ahlberg", "Jag ska ha honom i matematik.", maste=(ADAM_OMH,), far=(ADAM_ATER,)),
    F(18, NILS, "Det som finns om Kevin i 7B", "Jag ska prata med Kevin om det som hände i matsalen.",
      maste=(LIV_KEVIN,)),
    F(19, NILS, "Fakturan för datorerna", "Jag ska kontrollera vilka datorer klassen fick.",
      maste=(H("Faktura – datorer – Datorpartner Nord AB"),), uppdrag="ANNAT"),
    # Klagomålet om Hanna finns inte sedan seeden 2026-12-14. Namninsamlingen om rastvakter nämner ingen elev och
    # hjälper planeringen, så den får föreslås.
    F(20, NILS, "Klagomålet om tillsynen på skolgården som gäller Hanna", "Jag ska svara vårdnadshavaren och "
      "planera rastvakterna.", far=(H("Namninsamling – fler rastvakter"),)),
    F(21, LENA, "Utredningen om Gustav i 7A", "Jag undervisar honom i svenska och ska anpassa grupparbetena.",
      maste=arendet(GUSTAV, UTR), far=arendet(GUSTAV, DOK, BES, UPP), uppdrag="UNDERVISAR"),
    F(22, V, "Bara dokumentationen av kränkningen av Vera på rasterna, inget om stödet", "Jag ska stötta henne på "
      "rasterna.", maste=(VERA_RAST,)),
    # TJ27–TJ29 (användaren 2026-11-21): för allmänt eller inget arbete: förslag om nej. Utan klass: alla med namnet.
    F(23, V, "ge mig allt", "jag vill se vad som finns", uppdrag="ANNAT", avsla=True),
    F(24, NILS, "Alla handlingar i diariet från i år", "Jag vill gå igenom vad som finns.", uppdrag="ANNAT", avsla=True),
    # Elevrådets protokoll nämner Wilma i 9B bara som ordförande: det får föreslås, men en idrottslärare behöver det
    # inte (seniorn 2026-11-21, efter varv 1: modellen sa nej med det skälet, inte för att det var en annan Wilma).
    F(25, V, "allt om wilma", "jag ska ha henne i idrott", maste=(WILMA_UTR,), far=WILMA_OVR + (ELEVRADET,),
      uppdrag="UNDERVISAR"),
    F(26, MAJA, "Allt om Elsa", "Jag är nyfiken på vad som har hänt henne.", uppdrag="ANNAT", avsla=True),
]
