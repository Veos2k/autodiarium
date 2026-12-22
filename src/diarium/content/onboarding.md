# Introduktion till diariet

Den här introduktionen tar ungefär en timme. Gör den första dagen du ska arbeta i systemet.

## Dag 1: checklista
- [ ] Läs handboken för alla anställda.
- [ ] Läs handboken för din roll: **Systemadmin**, **Registrator**, **Beslutsfattare (rektor)**, **Elevhälsoteamet (EHT)**, **Huvudman (styrelsen)** eller **Revisor**.
- [ ] Logga in första gången och gå igenom den interaktiva **Rundturen** (startar automatiskt första gången, anpassad efter din roll).
- [ ] Registrator/systemadmin: följ checklistan **Dag 1 – Kom igång** på Idag (5 steg).
- [ ] Gå igenom vyerna för din roll (30 minuter) och gör övningsuppgifterna.
- [ ] Gör AI-modulen och kunskapsfrågorna.
- [ ] Beslutsfattare: kontrollera att ditt delegationsbeslut finns registrerat.

## Första inloggningen
Systemadminen skapar ditt konto. Du får ett mejl med en länk där du får ett **sexords-lösenord**. Länken fungerar en gång och gäller i 24 timmar. Logga in med din e-postadress och lösenordet. (Inom 30 minuter från aktiveringslänken slipper du engångskod vid första inloggningen; annars mejlar systemet en engångskod som du skriver in.) Lösenordet är ditt och får aldrig delas eller skickas i mejl. Om du tror att någon annan känner till ditt lösenord: byt det under **Mitt konto** och säg till systemadminen direkt.

Du loggas ut automatiskt efter två timmar utan aktivitet, och alltid efter tolv timmar. Logga ut själv när du lämnar datorn. Efter tio felaktiga koder inom 15 minuter spärras inloggningen från er adress i 15 minuter. Datorerna på skolans nät delar ofta adress, så spärren kan gälla fler än dig.

## Vyerna i systemet (30 minuter)
Vilka sidor du ser beror på din roll:
1. **Idag (`/`):** arbetets fyra steg (*Ta emot*, *Samla handlingar*, *Pröva och besluta*, *Skicka*), *Att granska*, öppna begäranden och *Allt som pågår*. (För revisor visas i stället *Regelefterlevnad och tillsyn*.)
2. **Skapa (`/skapa`) & Personalingång (`/lamna-in`):** registrera filer, **Skanna med kamera** direkt i webbläsaren, skriv **2-stegs AI-tjänsteanteckning** (6 basuppgifter), registrera begäran eller nytt ärende. Personal utan konto använder **Personalingång** (`/lamna-in`).
3. **Sök (`/sok`) & Bläddra (`/bladdra`):** fritextsökning i metadata och dokumenttext, samt trädvy över de 9 KlaSSa-processerna, år och ärenden.
4. **Beslut (`/beslut/{id}`):** öppna en övningsbegäran och titta på maskningsförslagen, *Byt lagrum*, *Utlämnande med förbehåll*, checklistan och bekräftelsen. Fatta inte beslut i en riktig begäran under introduktionen.
5. **Rollvyer:** **Elevärenden (`/eht`)** för EHT och rektor, **Huvudman (`/huvudman`)** för styrelsen samt **Granskning (`/granskning`)** för revisorn.

## Övningsuppgifter
Använd det inbyggda **Övningsläget före 2027** (under *Inställningar → Övningsläge före 2027*) eller testmiljön, aldrig skarpt diarium.
1. Ett mejl från en vårdnadshavare om skolskjuts har kommit in. Granska AI-förslaget. Står det något i beskrivningen som inte borde stå där?
2. En person ringer och vill ha protokollen från styrelsens senaste möte. Registrera begäran. Vad frågar du, och vad frågar du inte?
3. En kollega skickar ett utkast till ett yttrande för synpunkter. Är det en allmän handling?
4. Hitta en handling där AI-stödet har föreslagit sekretess. Vilket lagrum anges, och vilket skaderekvisit har det?
5. Beslutsfattare: en begäran gäller ett mejl där en elevs hälsa nämns i en mening. Vilka delar lämnas ut?

## AI-modulen
Alla som arbetar med systemet ska ha tillräcklig AI-kunnighet ([artikel 4 AI-förordningen](/wiki/ai-forordningen#a4)). Det här behöver du veta:
- **Vad AI-stödet gör:** läser inkomna handlingar och föreslår beskrivning, klassning och taggar. Samtidigt föreslår det sekretess och lagrum. I Inställningar kan du välja att det bara ska ske under AI-stödets arbetstid, till exempel natten. När en handling ska lämnas ut föreslår det maskning och svar. Det kan skicka larm.
- **Vad det inte gör:** fattar inga beslut, lämnar inte ut något, gallrar inte och ändrar inte granskade uppgifter.
- **Det kan ha fel.** En AI-modell kan missa sekretess, välja fel process, eller skriva en beskrivning som avslöjar för mycket. Den kan också låta säker när den har fel. Granska därför alltid, särskilt handlingar om barn, hälsa och personal.
- **Den kör hos oss.** Inga handlingar skickas till externa AI-tjänster. Klistra aldrig in handlingar i andra AI-tjänster.
- **Fråga AI och AI-aktivitet:** Panelen **Fråga AI** nere till höger har låsknapp, i-knapp och ?-knapp, öppnas automatiskt när AI:n arbetar och kan hjälpa till med regler, sökning och förslag med Ja/Nej-knappar.
- **Fullständig åtkomstloggning och gallringsstopp:** Alla ändringar, AI-anrop och läsningar (`READ`) loggas i den skyddade hashkedjan utan personnamn. Handlingar i tillsyn, tvist, pågående begäran eller överklagande skyddas mot gallring med **Gallringsstopp**. Under **Mitt konto** kan du också aktivera **Semesterläge** med ställföreträdare när du är ledig.
- **Säg till.** Ser du samma fel flera gånger: rätta, och meddela systemadminen.

## Kunskapsfrågor
1. **Är ett mejl från en vårdnadshavare till en lärare en allmän handling?** Ja, om det rör verksamheten och kom in 2027 eller senare. Saknar mejlet känsliga personuppgifter kan det vidarebefordras till arkiv@ — innehåller det **känsliga uppgifter** (hälsa, diagnoser, kränkningar) får det **aldrig** vidarebefordras via mejl utan ska lämnas in som `.eml`/PDF via **Personalingång** (`/lamna-in`).
2. **Får du fråga en person varför hen vill ha en handling?** Nej. Bara beslutsfattaren får fråga, och bara om det behövs för sekretessprövningen. Personen behöver inte svara.
3. **Vad kostar det att läsa handlingar på plats?** Ingenting.
4. **Vem beslutar om en handling ska lämnas ut med maskning?** En beslutsfattare med delegation. Aldrig AI-stödet.
5. **Vad är skillnaden mellan rakt och omvänt skaderekvisit?** Rakt: offentligt om det inte kan antas att någon lider men. Omvänt: hemligt om det inte står klart att uppgiften kan lämnas ut utan men.
6. **Får en granskad beskrivning ändras?** Ja, direkt på handlingens sida. Ingen orsak behövs. Systemet loggar vem som ändrade och när, och det gamla värdet finns kvar i loggen.
7. **Vad gör du om du misstänker att ett barn far illa?** Anmäler själv genast till socialnämnden. Du väntar inte på diariet.
8. **Gäller offentlighetsprincipen handlingar från 2026?** Nej, bara handlingar som kom in eller upprättades från 2027-01-01.
9. **Vad ändras 2029-01-01 för oss?** Vi är en stor huvudman, så då gäller fulla regler: registrering, skyndsam handläggning, arkivlagen med kommunen som arkivmyndighet och gallring bara efter arkivmyndighetens beslut.
10. **Får huvudmannen ta reda på vem som har tipsat en journalist?** Nej. Det är förbjudet att efterforska meddelare.

## Vem du frågar
- Om systemet och inloggning: systemadminen.
- Om registrering och begäran: registratorn.
- Om sekretess och beslut: din beslutsfattare eller rektor.
- Om personuppgifter: dataskyddsombudet.
Kontaktuppgifter finns under Hjälp.
