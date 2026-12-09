# Handbok för registrator – Kapitel 3: Styrdokument, IHP och gallring

Det här kapitlet beskriver hur skolan håller styrdokument, informationshanteringsplan, kalendarium och gallring i ordning inför 2027 och 2029. Se även [Snabbguide (Dag 1)](/hjalp/handbok/snabbguide) och [översikten](/hjalp/handbok/admin).

## Styrdokument och styrelsepaket

Under **Inställningar → Styrdokument** (`/installningar/styrdokument`) ser du skolans planer, rutiner och beslut:

- **Obligatoriska 2027-dokument:** Delegationsbeslut, informationshanteringsplan, verksamhetsbeskrivning (29 kap. 16 e § skollagen), rutin för begäran och avgiftsbeslut. Dit hör också plan mot kränkande behandling (6 kap. 8 § skollagen) och dataskyddspolicy. Dit hör också registerförteckning (GDPR art. 30), konsekvensbedömning/DPIA (GDPR art. 35) samt rutiner för incidenter och registrerades rättigheter.
- **Vid behov:** *Beslut om gallring* behövs bara om ni vill gallra snabbare än sju år enligt kommunens gallringsbeslut. *Personuppgiftsbiträdesavtal* behövs när en extern leverantör behandlar personuppgifter åt skolan.
- **Från 2029 (arkivlagen):** *Arkivbeskrivning* och *Systematisk arkivförteckning* gäller först från 2029-01-01 och räknas inte som saknade före 2028-07-01.

Använd knappen **Ladda ner styrelsepaket (ZIP)** på styrdokumentsidan för att samla alla aktuella 2027-utkast och ifyllda mallar i ett enda paket inför styrelsemötet.

## Så fastställs ett styrdokument

1. Öppna dokumentet och kontrollera den förifyllda mallen. Fyll i eventuella återstående uppgifter.
2. Klicka **Gör dokumentet för underskrift** och ladda ner PDF:en med kontrollkod.
3. Styrelsen skriver under på papper eller digitalt (till exempel med BankID).
4. Ladda upp den underskrivna filen och klicka **Registrera det underskrivna dokumentet**. Först då gäller dokumentet och visas publikt på `/styrdokument`.

Har skolan redan ett färdigt underskrivet dokument (t.ex. från Word) kan det laddas upp direkt under *Har ni redan ett underskrivet dokument?*.

## Informationshanteringsplan (IHP)

Informationshanteringsplanen (`/installningar/ihp`, publik vy på `/ihp`) beskriver skolans processer, handlingstyper och bevarandetider enligt 29 kap. 16 e–16 f §§ skollagen:

- **9 KlaSSa-processer och 88 handlingstyper:** Planen bygger på SKR:s KlaSSa-struktur. Den har 9 processer: `1.1`, `1.2`, `2.1`, `3.1`, `3.2 Trygghet och elevmiljö`, `3.3`, `3.4`, `3.5` och `9.9`. Planen har 88 handlingstyper, med den bevarandetid som planen anger. Varje process har också en uppsamlingstyp (*"Övriga …"*). Det är alltid **Process** och **Typ av handling**, aldrig taggar, som styr bevarandetiden.
- **Uppgifter om huvudman** synkas automatiskt från *Inställningar → Skola och kontakt*.
- Varje process visar först en läsbar översiktstabell över sina handlingstyper. Öppna **Redigera processen och typer av handlingar** när du vill ändra bevarandetider eller lägga till nya typer.
- **Sjuårsregeln:** Under 2027–2028 ska allmänna handlingar bevaras i minst sju år, om inte kommunens gallringsbeslut tillåter kortare tid för motsvarande verksamhet.
- **Standardrutiner** är hopfällda som standard och kan anpassas vid behov.
- När du sparar utkastet granskar AI-stödet planen mot lagarna innan du tar fram underskrifts-PDF:en för styrelsen.

## Kalendarium, gallring och gallringsstopp

- **Kalendarium (`/kalendarium`):** Samlar årliga översyner av styrdokument, informationshanteringsplan och egna avtal med påminnelser, samt tre riktade efterlevnadspåminnelser:
  - **Samråd med kommunens arkivmyndighet inför 2029 (`#arkivmyndighet`):** Visas tills ni har fört samråd med kommunen och klarmarkerat punkten med ett klick (går att ångra).
  - **Personuppgiftsbiträdesavtal (PUB):** Visas villkorligt. Det syns bara när extern e-postserver (SMTP/IMAP) eller extern molnkopia är inställd. Det syns också bara om inget PUB-avtal har registrerats.
  - **Konsekvensbedömning (DPIA):** Påminner och länkar direkt till DPIA-utkastet så länge det inte är underskrivet.
- **Gallring (`/gallring`):** Visar handlingar vars bevarandetid har löpt ut. Gallring sker aldrig automatiskt och kräver **styrelsens delegation** (och underskrivet gallringsbeslut). Den som har delegation granskar och verkställer gallringen. Allt skrivs i gallringsjournalen och loggas utan personuppgifter.
- **Gallringsstopp (`#stoppade-gallring`):** Både registrator och beslutsfattare kan sätta manuellt gallringsstopp. Det kan gälla en enskild handling (fliken *Gallringsstopp*) eller ett helt ärende (panelen *Gallringsstopp*), till exempel vid tillsyn, tvist eller utredning. Systemet lägger också automatiskt gallringsstopp på vissa handlingar. Det gäller handlingar i öppna `TILLSYN`-ärenden, pågående begäranden, aktiva överklaganden och handlingar med begränsad behandling (GDPR art. 18). En handling med gallringshinder kan inte gallras förrän hindret upphör. När bevarandetiden har gått ut står den under *Hålls kvar av gallringsstopp eller pågående ärende* på `/gallring`.
