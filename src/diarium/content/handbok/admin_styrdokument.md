# Handbok för registrator – Kapitel 3: Styrdokument, IHP och gallring

Det här kapitlet beskriver hur skolan håller styrdokument, informationshanteringsplan, kalendarium och gallring i ordning inför 2027 och 2029. Se även [Snabbguide (Dag 1)](/hjalp/handbok/snabbguide) och [översikten](/hjalp/handbok/admin).

## Styrdokument och styrelsepaket

Under **Inställningar → Styrdokument** (`/installningar/styrdokument`) ser du skolans planer, rutiner och beslut:

- **Obligatoriska 2027-dokument:** Delegationsbeslut, informationshanteringsplan, verksamhetsbeskrivning (29 kap. 16 e § skollagen), rutin för begäran och avgiftsbeslut. Dit hör också plan mot kränkande behandling (6 kap. 8 § skollagen) och dataskyddspolicy. Dit hör också registerförteckning (GDPR art. 30), konsekvensbedömning/DPIA (GDPR art. 35) samt rutiner för incidenter och registrerades rättigheter.
- **Vid behov:** *Beslut om gallring* behövs bara om ni vill gallra snabbare än sju år enligt kommunens gallringsbeslut. *Personuppgiftsbiträdesavtal* behövs när en extern leverantör behandlar personuppgifter åt skolan.
- **Från 2029 (arkivlagen):** *Arkivbeskrivning* och *Systematisk arkivförteckning* gäller först från 2029-01-01 och räknas inte som saknade före 2028-07-01.

Använd knappen **Ladda ner styrelsepaket (ZIP)** på styrdokumentsidan för att samla alla aktuella 2027-utkast och ifyllda mallar i ett enda paket inför styrelsemötet.

## Så fastställs ett styrdokument

Styrelsen (ordföranden och ledamoten) arbetar med styrdokumenten i diariet, och du gör samma saker som de. Ett dokument ändras bara av den som har checkat ut det.

1. Öppna dokumentet. Klicka **Checka ut och redigera**, fyll i det som saknas i mallen, skriv en rad om vad du ändrade och klicka **Checka in**. Då blir ändringarna en ny version. Har styrelsen skrivit i Word laddar du upp filen som en ny version på redigeringssidan.
2. Styrelsen och du kommenterar under **Kommentarer**. *Alla versioner* visar vad som har ändrats.
3. När texten är klar: klicka **Klar för beslut**. Versionen fryses, och PDF:en får en kontrollkod.
4. Styrelsen beslutar på sitt sammanträde, och ordföranden och ledamoten skriver under i diariet med sammanträdets datum och paragraf. När båda har skrivit under registreras dokumentet och gäller, och visas på `/styrdokument`.
5. Ladda upp protokollet under **Idag för styrelsen → Protokoll** när det är justerat. Det blir en handling i ärendet *Styrelseprotokoll* för året. Granska det som andra handlingar.

Skriver styrelsen hellre under på papper eller med BankID: ladda ner PDF:en under *Skriva under på papper eller med BankID i stället*, och ladda upp den underskrivna filen där. Rektorns plan mot kränkande behandling och personuppgiftsbiträdesavtalet skrivs alltid under så, med **Gör dokumentet för underskrift**.

Har någon annan dokumentet utcheckat? Klicka **Be om att få dokumentet**. Hen får ett mejl. Systemadministratören kan släppa låset om det behövs.

Har skolan redan ett färdigt underskrivet dokument (t.ex. från Word) kan det laddas upp direkt under *Har ni redan ett underskrivet dokument?*.

## Informationshanteringsplan (IHP)

Informationshanteringsplanen (`/installningar/ihp`, publik vy på `/ihp`) beskriver skolans processer, handlingstyper och bevarandetider enligt 29 kap. 16 e–16 f §§ skollagen:

- **9 KlaSSa-processer och 88 handlingstyper:** Planen bygger på SKR:s KlaSSa-struktur. Den har 9 processer: `1.1`, `1.2`, `2.1`, `3.1`, `3.2 Trygghet och elevmiljö`, `3.3`, `3.4`, `3.5` och `9.9`. Planen har 88 handlingstyper, med den bevarandetid som planen anger. Varje process har också en uppsamlingstyp (*"Övriga …"*). Det är alltid **Process** och **Typ av handling**, aldrig taggar, som styr bevarandetiden.
- **Uppgifter om huvudman** synkas automatiskt från *Inställningar → Skola och kontakt*.
- Varje process visar först en läsbar översiktstabell över sina handlingstyper. Öppna **Redigera processen och typer av handlingar** när du vill ändra bevarandetider eller lägga till nya typer.
- **Sjuårsregeln:** Under 2027–2028 ska allmänna handlingar bevaras i minst sju år, om inte kommunens gallringsbeslut tillåter kortare tid för motsvarande verksamhet.
- **Skolregistret** har två rader i process 3.1: namn och klass, och kontaktuppgifter med mera. Saknar er plan dem lägger du till dem med en knapp överst på sidan. Inget tas bort ur registret förrän styrelsen har fastställt planen.
- **Standardrutiner** är hopfällda som standard och kan anpassas vid behov.
- När du sparar utkastet granskar AI-stödet planen mot lagarna innan du tar fram underskrifts-PDF:en för styrelsen.

## Kalendarium, gallring och gallringsstopp

- **Kalendarium (`/kalendarium`):** Samlar årliga översyner av styrdokument, informationshanteringsplan och egna avtal med påminnelser, samt tre riktade efterlevnadspåminnelser:
  - **Samråd med kommunens arkivmyndighet inför 2029 (`#arkivmyndighet`):** Visas tills ni har fört samråd med kommunen och klarmarkerat punkten med ett klick (går att ångra).
  - **Personuppgiftsbiträdesavtal (PUB):** Visas villkorligt. Det syns bara när extern e-postserver (SMTP/IMAP) eller extern molnkopia är inställd. Det syns också bara om inget PUB-avtal har registrerats.
  - **Konsekvensbedömning (DPIA):** Påminner och länkar direkt till DPIA-utkastet så länge det inte är underskrivet.
- **Gallring (`/gallring`):** Visar handlingar vars bevarandetid har löpt ut, och personer i skolregistret som har slutat och vars tid har gått ut. Gallring sker aldrig automatiskt och kräver **styrelsens delegation** (och underskrivet gallringsbeslut). Den som har delegation granskar och verkställer gallringen. Allt skrivs i gallringsjournalen och loggas utan personuppgifter.
- **Gallringsstopp (`#stoppade-gallring`):** Både registrator och beslutsfattare kan sätta manuellt gallringsstopp. Det kan gälla en enskild handling (fliken *Gallringsstopp*) eller ett helt ärende (panelen *Gallringsstopp*), till exempel vid tillsyn, tvist eller utredning. Systemet lägger också automatiskt gallringsstopp på vissa handlingar. Det gäller handlingar i öppna `TILLSYN`-ärenden, pågående begäranden, aktiva överklaganden och handlingar med begränsad behandling (GDPR art. 18). En handling med gallringshinder kan inte gallras förrän hindret upphör. När bevarandetiden har gått ut står den under *Hålls kvar av gallringsstopp eller pågående ärende* på `/gallring`.
