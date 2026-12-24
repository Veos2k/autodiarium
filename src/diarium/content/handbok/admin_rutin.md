# Handbok för registrator – Kapitel 1: Daglig rutin, intag och granskning

Det här kapitlet beskriver det dagliga arbetet med inkommande och upprättade handlingar, ärenden och sökning. Se även [Snabbguide (Dag 1)](/hjalp/handbok/snabbguide) och [översikten](/hjalp/handbok/admin).

## Så fungerar flödet

Diariet arbetar i fyra tydliga steg som har samma färg och ordning överallt:

1. **Ta emot** – nya handlingar, mejl, inlämnade filer och inkomna begäranden.
2. **Samla handlingar** – ta fram alla handlingar som hör till en begäran.
3. **Pröva och besluta** – bedöm sekretess, maska och fatta beslut (kräver delegation vid maskning eller avslag).
4. **Skicka** – expediera svaret och avsluta ärendet.

Allt som ska göras hamnar på **Idag** (`/`), under **Väntar på dig**. Varje steg är en flik, och siffran på fliken säger hur många saker som väntar. Är siffran röd är något bråttom. Klicka på en flik för att se stegets saker, eller kryssa i **Visa alla** för att se alla steg samtidigt. Den femte fliken, **Elevärenden & personal**, har begäranden från personal som behöver uppgifter för sitt arbete.

## Vägarna in i diariet

- **E-post (IMAP):** Mejl till diariets adress registreras automatiskt med bilagor.
- **Inlämningsmappar:** Skannade papper och filer som läggs i övervakade mappar läses in utan dubbletter. En sida som ligger på sidan eller upp och ned vrids rätt i kopian. Originalet ändras inte.
- **Personalingång (`/lamna-in`):** Personal utan konto kan skicka in **Handling**, även med *Skanna med kamera*. De kan också skicka in **Tjänsteanteckning** (2-stegs AI med 6 basuppgifter och elevsök). Andra typer är **Kränkning**, **Oro för barn eller elev** och **Olycksfall**. En enstaka kränkning som läraren löste på plats sparas utan att någon får ett meddelande. De kan också skicka in **Klagomål** och **Omhändertaget föremål** (5 kap. 22–24 §§ skollagen). Där kan de också hämta uppgifter för arbetet och följa tilldelade uppgifter och ärenden på **Min sida** (`/lamna-in/mina`). Osäkra filer hamnar under **Inlämningar från personal** (`/inlamningar`) för registratorns bedömning.
- **Skapa (`/skapa`):** Här registrerar du pappersbrev och **Skanna med kamera** direkt i webbläsaren. Bilden fångas bara i arbetsminnet och sparas aldrig i telefonens bildbibliotek. Här finns också **tjänsteanteckningar** (2-stegs AI-formulär med elevsök och 6 basuppgifter), nya begäranden och nya ärenden.

## Granska AI-stödets förslag

Under **Att granska** på **Idag** visar varje ny handling en säkerhetsfärg:

- **Grön:** AI-stödet bedömer att uppgifterna stämmer. Även entydiga standardblanketter från Personalingången får grön färg. Gröna rader utan larm kan markeras och godkännas samlat via massåtgärder efter snabb kontroll.
- **Gul:** Kontrollera beskrivning, avsändare, datum och process mot originalfilen.
- **Röd:** Granska extra noga, särskilt sekretessmarkering och eventuella larm.
- **Pröva om:** Behöver du köra AI-bedömningen igen på en handling finns knappen **Pröva om** — den föreslår nya uppgifter men behåller alltid befintlig sekretessmarkering.

![En ny handling med stegen Lägg till och Granska, AI-stödets bedömning och fälten att kontrollera](/static/hjalp/admin_handling.png)

Kontrollera alltid innan du godkänner:

- **Beskrivning:** Högst 80 tecken, inga namn eller känsliga uppgifter.
- **Avsändare och mottagare:** Kryssa i *Dölj i diariet* om namnet kan röja en elev eller känslig uppgift.
- **Process och typ av handling:** Välj någon av de **9 KlaSSa-processerna** (`1.1`, `1.2`, `2.1`, `3.1`, `3.2`, `3.3`, `3.4`, `3.5`, `9.9`) först. Då filtreras *Typ av handling* automatiskt. Processen styr bevarandetiden (taggar styr aldrig bevarandetid).
- **Allmän handling:** Före 2027-01-01 märks nya handlingar i skarpt läge som *Från före 2027* (i övningsläge och för styrdokument gäller *Allmän*). Handlingar med *Från före 2027* sekretessmarkeras ändå på samma sätt som nyare handlingar.

## Ärenden, gallringsstopp och klagomål

På en handlings sida, under **Ärende och åtgärder** och fliken **Gallringsstopp**, kan du:

- **Lägg i ett ärende** för att koppla handlingen till ett befintligt öppet ärende.
- **Starta nytt ärende** direkt med handlingen utan att gå via Skapa (även `GDPR_RADERING` eller `TILLSYN`).
- **Det är en begäran** om AI-stödet inte redan startat en begäran.
- **Gallringsstopp:** Sätt manuellt gallringsstopp på en handling vid tillsyn, tvist eller utredning. Du kan också sätta det på hela ärendet under panelen *Gallringsstopp* på `/arenden/{id}`. Öppna `TILLSYN`-ärenden, pågående begäranden och aktiva överklaganden ger automatiskt gallringsstopp.
- **Makulera felregistrering** enbart om samma handling råkat registreras två gånger eller inte hör till skolan (en allmän handling som hör till skolan makuleras aldrig).

Skolan skiljer på två sorters klagomål:

- **Klagomål till skolan:** Gäller den dagliga verksamheten och handläggs av rektorn.
- **Klagomål till huvudman:** Gäller rektor, ledning eller allvarliga brister (4 kap. 7–8 §§ skollagen) och handläggs av styrelsen under *Huvudman*.

## Sök, bläddra, Fråga AI och åtkomstlogg

- **Sök (`/sok`):** Söker i beskrivningar, fulltext (även OCR-lästa skanningar), avsändare, diarienummer och taggar. Stöder `+ord`, `-ord`, `"exakt fras"`, `OCH` och `ELLER`, samt massåtgärder för registratorn.
- **Bläddra (`/bladdra`):** Visar diariet ordnat efter de 9 KlaSSa-processerna, år och ärende.
- **Taggar:** Godkänn bara allmänna, icke personutpekande ord under *Nya taggar att godkänna* på Idag (eller skapa/dölj taggar direkt via Fråga AI).
- **Fråga AI (nere till höger):** Panelen har **låsknapp**, som håller chatten öppen över sidor. Den har **i-knapp** (integritetsinfo) och **?-knapp** (*Hjälp med den här sidan*, fast text utan AI). Panelen öppnas automatiskt när AI:n arbetar med ett dokument eller utkast. Den stängs först en stund efter svaret, om den inte var öppen innan eller är låst.
- **Fullständig åtkomstloggning (READ):** Varje öppning av handlingar, ärenden, begäranden och dokumentförhandsvisningar loggas i åtkomstloggen. Det gäller även öppningar via Fråga AI. Loggen går inte att ändra i efterhand. Revisorn ser *Loggen för handlingen* (`#handlingslogg`), och hela loggen finns i loggexporten.
