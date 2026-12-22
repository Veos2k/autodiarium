"""Introduktionen: en interaktiv rundtur i Autodiarium, en för varje roll (användaren 2026-10-23: "extremt tydlig och
välgjord ... så att verkligen ALLA typer av människor kan följa den och lära sig hur man använder systemet utifrån sin
roll"). Plan och logg: docs/plan/2026-10-23_natt_tutorial.md.

Den startar av sig själv första gången någon loggar in (anvandare.tur_klar_at är tom) och kan startas igen från
Mitt konto, kontomenyn och Hjälp. Motorn är app.js (sökordet "Introduktionen"); stegen står här, så att texterna går
att läsa och ändra på ett ställe och testas.

Ett steg: sida (adressen där steget visas; motorn går dit själv), mal (CSS-väljare för delen som lyses upp; None
eller en del som inte finns på sidan: rutan står mitt på skärmen), rubrik och text. Skrivregler: en sak per steg,
korta meningar, vanliga ord, säg vad man ser och vad man gör ("Klicka …"), inga förkortningar.
"""

ROLL_NAMN = {"ADMIN": "registrator", "SYSADMIN": "systemadministratör", "BESLUTSFATTARE": "rektor (beslutsfattare)",
             "REVISOR": "revisor", "EHT": "elevhälsoteamet", "HUVUDMAN": "huvudman"}


def roll_fras(roll):
    """Fras efter 'för dig ' i rundturens välkomsttext och på Mitt konto."""
    return f"i {ROLL_NAMN[roll]}" if roll == "EHT" else f"som {ROLL_NAMN[roll]}"


def _s(sida, mal, rubrik, text):
    return {"sida": sida, "mal": mal, "rubrik": rubrik, "text": text}


def _valkommen(roll, tid):
    return _s(None, None, "Välkommen till Autodiarium",
              f"Den här korta rundturen visar det viktigaste för dig {roll_fras(roll)}. Den tar ungefär {tid} minuter.\n"
              "Klicka Börja för att starta, och sedan Nästa för att gå vidare. Du kan också använda piltangenterna.\n"
              "Du kan avsluta när du vill och starta rundturen igen under Mitt konto.")


_FRAGA_AI = _s(None, "#chatt > summary", "Fråga AI",
               "Här finns AI-stödet. Skriv en fråga med vanliga ord, till exempel \"Vilka begäranden ska vara klara i dag?\".\n"
               "Panelen har låsknapp (håller den öppen över sidor), i-knapp och ?-knapp (sidhjälp utan AI), och öppnas "
               "när AI:n arbetar. AI-stödet ser bara det du själv får se och frågar alltid Ja/Nej innan något ändras.")
_HJALP = _s(None, ".nav.ikoner a[href=\"/hjalp\"]", "Hjälp när du behöver den",
            "Frågetecknet öppnar hjälpen: korta guider för allt du gör. Boken bredvid är lagwikin, med lagarna "
            "förklarade på enkel svenska.\nPå sidorna finns också små ?-ikoner. Klicka på dem när något är oklart.")
_SAMMANFATTNING = "Rubriken på varje sida säger var du är, och knappen överst till vänster tar dig tillbaka."


def _klart(konto_mal):
    return _s(None, konto_mal, "Klart! Nu kan du börja",
              "Rundturen finns kvar här, under ditt namn: Mitt konto, Visa rundturen igen.\n"
              "Lycka till! Börja gärna med det som står överst på första sidan.")


TURER = {
    "ADMIN": [
        _valkommen("ADMIN", 3),
        _s("/", ".nav[aria-label=Huvudmeny]", "Menyn",
           "Menyn finns överst på varje sida.\nIdag: det du ska göra nu. Skapa: registrera något nytt. Sök och "
           "Bläddra: hitta handlingar och ärenden."),
        _s("/", "#att-gora", "Väntar på dig",
           "Här står det du ska göra, det viktigaste först. Varje rad säger vad som ska göras och när det senast "
           "ska vara klart.\nKlicka på en rad för att börja."),
        _s("/", "#granska-kort", "Att granska",
           "När en handling kommer in läser AI-stödet den och föreslår beskrivning, process och sekretess.\nDu "
           "kontrollerar förslaget och klickar Godkänn. Inget blir klart utan att en människa har tittat.\nRubriken visar hur "
           "många som är gröna, gula och röda. Klicka på rubriken för att fälla ut listan."),
        _s("/", "#sedan-sist", "Sedan sist",
           "Här ser du vad andra har gjort sedan du var inloggad senast. Klicka på rubriken för att fälla ut listan."),
        _s("/skapa", "#steg1", "Skapa: registrera en handling",
           "Har du fått ett brev eller ett papper? Ladda upp filen eller använd Skanna med kamera direkt här (bilden "
           "sparas inte i telefonens fotobibliotek). Längre ner finns även 2-stegs AI-tjänsteanteckning.\nMejl till "
           "skolans adress registreras av sig själva."),
        _s("/skapa", "#nytt-arende", "Skapa: ett nytt ärende",
           "Ett ärende samlar allt som hör till samma sak, till exempel en anmälan och svaret på den."),
        _s("/sok", "#sok-q", "Sök",
           "Skriv det du letar efter: ett ord, ett namn eller ett diarienummer. Sökningen letar också i texten i "
           "dokumenten."),
        _s("/bladdra", "#bladdra-q", "Bläddra",
           "Vet du inte exakt vad du letar efter? Bläddra i diariet efter process, år och ärende."),
        _FRAGA_AI, _HJALP,
        _klart("a.anvandare"),
    ],
    "BESLUTSFATTARE": [
        _valkommen("BESLUTSFATTARE", 3),
        _s("/", ".nav[aria-label=Huvudmeny]", "Menyn",
           "Idag: det du ska göra nu. Elevhälsoteamet (EHT): elevärenden. Skapa, Sök och Bläddra: diariet. "
           "Statistik: hur arbetet går."),
        _s("/", "#att-gora", "Väntar på dig",
           "Här står det som väntar på ditt beslut, det brådskande först. Det kan vara en begäran om allmän handling "
           "som registratorn har förberett.\nKlicka på en rad, läs förslaget och fatta beslutet."),
        _s("/", "#att-gora", "Så fattar du ett beslut",
           "AI-stödet och registratorn har förberett vad som lämnas ut, maskeras eller förses med förbehåll.\nDu läser, "
           "ändrar om du vill och klickar Fatta beslut. Beslutet sparas och din del är klar – registratorn skickar "
           "svaret (eller du själv om du vill)."),
        _s("/eht", "#vantar", "Elevärenden",
           "Här arbetar elevhälsoteamet med elevärenden, till exempel kränkande behandling. Som rektor får du "
           "uppgifter här när lagen kräver det, till exempel att anmäla till huvudmannen."),
        _s("/statistik", "form.stat-urval", "Statistik",
           "Hur många handlingar och begäranden som kommer in, och hur många som blir klara i tid. Välj period här."),
        _FRAGA_AI, _HJALP,
        _klart("a.anvandare"),
    ],
    "REVISOR": [
        _valkommen("REVISOR", 2),
        _s("/", ".nav[aria-label=Huvudmeny]", "Menyn",
           "Som revisor kan du läsa men inte ändra. Sök: diariet. Statistik: hur arbetet går. "
           "Granskning: stickprov av handlingar. Elevärenden: avslutade elevärenden, utan namn."),
        _s("/sok", "#sok-q", "Sök",
           "Sök på ord, namn eller diarienummer. Du ser diariets uppgifter. En handlings fil öppnar du bara när du "
           "skriver ett skäl, och skälet loggas."),
        _s("/statistik", "form.stat-urval", "Statistik",
           "Välj en period. Du ser hur många handlingar och begäranden som har kommit in, och om de blev klara inom "
           "tidsmålen."),
        _s("/granskning", "#dra-rubrik", "Granskning",
           "Här drar du slumpade stickprov med förhandsgranskning och granskar dem en i taget.\nPå startsidan Idag "
           "ser du Regelefterlevnad och tillsyn samt verifierar loggkedjan, och varje handling har Loggen för handlingen."),
        _HJALP,
        _klart("a.anvandare"),
    ],
    "EHT": [
        _valkommen("EHT", 3),
        _s("/eht", ".nav[aria-label=Huvudmeny]", "Menyn",
           "Elevärenden: ärendena du arbetar med. Sök: alla elevärenden, öppna och avslutade, handlingarna i dem och "
           "skolans register med elever, personal, klasser och mentorer. Statistik: hur många ärenden som kommer in, och om lagens steg görs i tid."),
        _s("/eht", "#vantar", "Väntar på dig",
           "Här står dina uppgifter, den som ska göras först överst. Varje uppgift är ett steg som lagen kräver, till "
           "exempel att utreda eller följa upp.\nKlicka på en uppgift för att öppna dess formulär."),
        _s("/eht", "#ny", "Nytt elevärende",
           "Klicka här när du får veta något om en elev, till exempel en kränkning. Välj vad det gäller och vilken "
           "elev det gäller. Uppgifterna läggs till av sig själva."),
        _s("/eht", "#arenden", "Alla elevärenden",
           "Sök på ärende, rubrik eller elev. Vet du inte vad eleven heter? Bläddra per klass med knapparna."),
        _s("/eht", None, "Formulären: AI-stödet hjälper till",
           "Varje uppgift har ett formulär. AI-stödet fyller i det som redan står i ärendet. Det som bara du vet, "
           "till exempel vad som sades i ett samtal, skriver du själv.\nSkriv med stödord och klicka Formulera om "
           "med AI-stödet. Då blir det hela, sakliga meningar."),
        _s("/eht/sok", "#klasser", "Sök",
           "Sök på ärendenummer, en elev, någon i personalen eller ett ord i handlingarna. Eller klicka på en klass för "
           "att se eleverna och ärendena där. Elevkortet visar mentor, vårdnadshavare "
           "och elevens tidigare ärenden."),
        _s(None, "#chatt > summary", "Fråga AI",
           "AI-stödet kan söka, läsa och skriva i elevärendena, precis som du. Det frågar dig innan något ändras. "
           "Kontrollera alltid svaren."),
        _s(None, None, "Allt här är sekretess",
           "Elevärendena omfattas av sekretess. Bara elevhälsoteamet och rektorn ser dem, och varje gång någon öppnar "
           "ett ärende loggas det. Skriv aldrig namn i en rubrik."),
        _klart("a.anvandare"),
    ],
}
# Huvudmannen (2026-11-04): bara anmälningarna, larmen och de anonymiserade elevärendena. Förut fick rollen
# registratorns rundtur, med sidor som huvudmannen inte får öppna.
TURER["HUVUDMAN"] = [
    _valkommen("HUVUDMAN", 2),
    _s("/huvudman", ".nav[aria-label=Huvudmeny]", "Menyn",
       "Idag: anmälningar, larm och klagomål. Skapa: nytt klagomål till huvudman. Sök: leta bland det styrelsen ser. "
       "Personer: återkommande personer med alias. Elevärenden: avslutade ärenden utan namn. Statistik: siffror för styrelsemötet."),
    _s("/huvudman", "#huvudman-rubrik", "Idag: anmälningar, larm och klagomål",
       "Här kommer rektorns anmälningar, larm och klagomål till huvudman.\n"
       "Du ser vad det gäller, när och hur långt skolan har kommit. Namn står inte här. Klicka på en rad för att "
       "läsa, följa upp eller anmäla eget jäv om du har en personlig koppling."),
    # Styrelsens rum (docs/plan/2026-12-14_styrelsens_rum.md, S7 och S11).
    _s("/huvudman", "#att-gora", "Att göra",
       "Allt som väntar på styrelsen i en lista: anmälningar, klagomål och styrdokument att skriva under. Det äldsta står först.\n"
       "Öppna ett dokument för att läsa, kommentera eller checka ut och ändra det. När texten är klar markerar ni den "
       "Klar för beslut, och ordföranden och ledamoten skriver under i diariet med sammanträdets datum och paragraf."),
    _s("/elevarenden", "#anonyma-rubrik", "Elevärenden",
       "När ett elevärende är avslutat byts namnen ut mot fasta alias som Elev 17 och Personal 4. Då kan du läsa hela "
       "ärendet och känna igen om samma person återkommer, utan att se vem det gällde."),
    _klart("a.anvandare"),
]
# Systemadministratören: systemhälsan på Idag, registratorns diarium, inställningarna och Visa som.
_SYSADMIN_SYSTEM = _s(
    "/", "#att-gora", "Systemet",
    "Här ser du det som rör driften: e-post, säkerhetskopia, konton som inte har aktiverats än och AI-stödet.\n"
    "Klicka på en punkt för att gå direkt till rätt inställning.",
)
TURER["SYSADMIN"] = [_valkommen("SYSADMIN", 4), TURER["ADMIN"][1], _SYSADMIN_SYSTEM] + TURER["ADMIN"][3:-3] + [
    _s("/installningar", "#grupp-skolan", "Inställningar",
       "Här ställer du in skolans uppgifter, tidsmål, avgifter, e-post, säkerhetskopior och diariemappen. Allt sparas och "
       "loggas.\nUnder Huvudman kan AI-stödet hämta skolans uppgifter från organisationsnumret."),
    _s("/", "details.kontomeny > summary", "Visa som",
       "Klicka på ditt namn. Under Visa som kan du se Autodiarium som en annan användare, till exempel för att hjälpa "
       "någon. Du kan inte ändra något medan du gör det."),
    _FRAGA_AI, _HJALP,
    _klart("details.kontomeny > summary"),
]


def roll_for(user):
    if user.get("sysadmin") or user.get("roll") == "SYSADMIN":
        return "SYSADMIN"
    return user.get("roll") if user.get("roll") in TURER else "ADMIN"


def tur(user):
    """Stegen för användarens roll. Stegen utan sida visas på sidan där personen redan är."""
    return TURER[roll_for(user)]


def ska_starta(conn, user):
    """Starta av sig själv? Bara första gången (tur_klar_at är tom), och inte när systemadministratören ser
    Autodiarium som någon annan."""
    if not user or user.get("visa_som_av"):
        return False
    r = conn.execute("SELECT tur_klar_at FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
    return bool(r) and not r[0]
