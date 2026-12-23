# Handbok för registrator och systemadmin – Kapitel 4: Inställningar, säkerhetskopia och drift

Det här kapitlet riktar sig särskilt till dig som sköter konton, inställningar, e-post, säkerhetskopior och felsökning. Se även [Snabbguide (Dag 1)](/hjalp/handbok/snabbguide) och [översikten](/hjalp/handbok/admin).

## Inställningarna i fem steg

Du når **Inställningar** (`/installningar`) via ikonen med **tre horisontella reglage** uppe till höger i toppmenyn. Ditt eget konto når du via ditt namn längst upp till höger → **Mitt konto** (`/mitt-konto`). Där finns **Utseende/tema**, e-postnotiser och semesterläge. Du kan också be *Fråga AI* läsa och föreslå ändringar av alla inställningar som din roll har behörighet till. Det sker alltid med Ja/Nej-bekräftelse.

Inställningssidan (`/installningar`) är ordnad i fem grupper för det som behövs från dag 1, plus en hopfälld del längst ned för **Avancerat**:

![Inställningar med de första grupperna: Skola och kontakt, och Användare och beslutsrätt](/static/hjalp/admin_installningar.png)

1. **Skola och kontakt:** Huvudmannens uppgifter (kan hämtas med organisationsnummer via Skolverkets register) och val av kammarrätt.
2. **Användare och beslutsrätt:** Lägg till och hantera konton, byt roller och registrera styrelsens delegationsbeslut under *Vem får besluta?*.
3. **E-post och vägar in:** Personalingångens status och tillåtna e-postdomän, e-postserver (SMTP/IMAP) samt inlämningsmappar (registratorn ser status och dagens inläsningar även utan systemadmin-roll).
4. **Begäran, styrdokument och elevhälsa:** Här finns tidsmål, avgifter, styrdokument, IHP, öppet diarium och huvudmannens e-postadress för anmälningar. Här finns också **Skolregister**. Det stöder Google-synk, **CSV/Excel-import utan Google** för förskola/fritidshem/skola och manuell hantering. Det stöder också InfoMentor-import av vårdnadshavare. I juni lägger registratorn läsårets klasslistor i diariet med ett klick, innan eleverna byter klass. Idag påminner om det. När du importerar en ny fil känns en elev som har gått upp en årskurs igen. Kan det vara någon annan med samma namn frågar diariet. Svara rätt: eleven får då rätt ärenden.
5. **Säkerhetskopia, diariemapp och övningsläge:** Översikt över säkerhetskopian, diariemappen på filservern och övningsläge inför skarpt bruk 2027.
6. **Avancerat (hopfälld):** Här finns utseende och skolans logotyp. 16 utvalda WCAG AA-teman visas direkt i väljaren, och övriga 30 finns under *Fler teman*. Alla 46 teman, bland annat *Jul*, kan även väljas via *Fråga AI*. Med **Visa temats bild bara på startsidorna** syns bilden inte på de andra sidorna. Här finns också AI-stödets inställningar och lagwikins uppdateringar.

## Användare, roller och ersättare

- **Systemadmin:** Sköter användare, säkerhetskopior, utseende och övningsläge. I en liten skola kan rollen även arbeta som registrator med arbetets fyra steg direkt på Idag.
- **Registrator:** Granskar handlingar, sköter diariet, begäranden, styrdokument och statistik.
- **Beslutsfattare (rektor):** Prövar sekretess, maskar och beslutar om avslag (med delegation), samt arbetar med elevärenden i EHT.
- **Elevhälsoteamet (EHT):** Arbetar enbart i elevärendena.
- **Huvudman (styrelsen):** Ser anmälningar, larm, klagomål till huvudman och styrelsestatistik utan personnamn.
- **Revisor:** Läsåtkomst till diarium, loggkedja, stickprovsgranskning och statistik.

Stäng alltid av konton för personer som slutar – deras historik finns kvar i loggen.

- **Semesterläge och ställföreträdare:** På *Mitt konto* (`/mitt-konto#franvaro`) kan registrator, beslutsfattare och EHT ange frånvarodatum och välja en kollega som ställföreträdare. Uppgifter och e-postnotiser styrs då till ersättaren **utan** att höja ersättarens roll eller delegation. Beslutsrätt kräver alltid styrelsens delegationsbeslut. Systemadmin kan även ställa in eller avsluta semesterläge åt en kollega under *Inställningar → Användare*.

## Säkerhetskopia och övningsläge

Under **Säkerhetskopia** (`/sakerhetskopia`) sköter systemadministratören:

- **Daglig säkerhetskopia:** Välj en mapp på en annan disk än diariet. Kopior tas varje natt och provläses automatiskt varje vecka. Ställ gärna in krypterad kopia till molntjänst via `rclone` och PGP-nyckel.
- **2029 / Export (hopfälld):** Periodutdrag (Excel/CSV/JSON), full systemexport och E-ARK-arkivpaket inför 2029 eller systembyte.
- **Övningsläge före 2027:** Under *Inställningar → Övningsläge före 2027* kan skolan öva skarpt under 2026. Sedan kan skolan nollställa all övningsdata. Användare, inställningar och fastställda styrdokument sparas.

## Diariemapp på filserver

Autodiarium kan hålla en kopia av hela diariet i en mapp på skolans filserver (Nextcloud). Rektor, registrator och systemadministratör kan läsa mappen. Ingen kan ändra i den så länge Autodiarium sköter den. Om Autodiarium slutar fungera finns allt kvar där, och ni kan diarieföra för hand i samma mapp.

- **Var:** *Inställningar → 5. Säkerhetskopia, diariemapp och övningsläge → Diariemapp på filserver*. Systemadministratören ändrar. Registratorn ser läget.
- **Läge:** *Av* (inget skrivs), *På* (Autodiarium uppdaterar mappen var femte minut och kontrollerar den varje natt) eller *Manuellt* (Autodiarium skriver ingenting, och ni diarieför för hand). När du byter till *Av* tas ingenting bort i mappen.
- **Filserver:** adress, användare (ett eget konto för Autodiarium), mapp och ett lösenord för appen. Lösenordet visas aldrig igen. Klicka **Bekräfta ändringarna** och sedan **Testa anslutningen**.
- **Bara egna filer:** Autodiarium ändrar och tar bara bort filer som det själv har skrivit. En fil som någon annan har lagt dit eller ändrat rörs inte. Den står under *Att se över* på sidan Diariemappen (länken finns i inställningarna) tills någon flyttar bort den.
- **Gallring:** en gallrad eller makulerad handling tas bort ur mappen också, med papperskorgen och gamla versioner. Raden i förteckningen står kvar.
- **Namnen:** mappar och filer har bara offentliga rubriker. Elevärenden, klagomål och dolda beskrivningar får sorten eller handlingstypen som namn. Allt står i *Ärende.md* och i *Diarieförteckning.xlsx*.
- **Vakten:** en vakt på filservern öppnar skrivrätten när läget är *Manuellt*, eller när Autodiarium inte har svarat på några timmar (*Öppna skrivrätten efter*). Den stänger den igen när allt som förts in för hand är inläst. Status: "Vakten på filservern hörde senast av sig".
- **Uppdatera nu** och **Full kontroll nu** gör samma sak som schemat, med detsamma.
- **Diarieföring för hand:** se [rutinen](/hjalp/handbok/diarieforing_for_hand). När Autodiarium är tillbaka: ställ läget på *På* och välj **Läs in handlingar som förts in för hand**. Varje rad med M-nummer blir en ny handling med rätt datum, och registratorn granskar den på *Idag*.
- **På Idag** ser systemadministratören om mappen inte uppdateras, om något behöver ses över och om vakten är tyst. Registratorn ser när handlingar som förts in för hand väntar på att läsas in.

## Felsökning, åtkomstlogg och AI-stödets gränser

- **Mejl kommer inte fram eller hoppades över:** Kontrollera *Inställningar → E-post (SMTP)* och skicka ett provmejl. Mejlen in står under *Vägar in i diariet*. Överhoppade inkommande mejl och saknad krypteringsnyckel (`DIARIUM_KOD_NYCKEL`) visas som systempunkter direkt på *Idag* för systemadministratören.
- **Inlämningsmapp läser inte in filer:** Kontrollera statusraden under *Inlämningsmappar* (fel visas direkt i rubriken).
- **Fullständig åtkomstloggning (READ):** Varje visning av handlingar, ärenden, begäranden, elevärenden, elevkort och dokumentförhandsvisningar sparas i åtkomstloggen. Det gäller även visningar via Fråga AI. Åtkomstloggen är kryptografiskt kedjad och har inga personnamn.
- **Fråga AI och AI-stödets gränser:** En notis på *Idag* visar om AI-stödet inte svarar; du kan alltid fylla i och godkänna själv. Panelen **Fråga AI** nere till höger har låsknapp, i-knapp och ?-knapp. Den visar pågående AI-arbete och öppnas under arbetet. Den stängs efter svaret om den inte är låst. AI-stödet föreslår bara texter, metadata och maskningar. Det fattar aldrig beslut och ändrar aldrig något i diariet utan att en människa godkänner det.
- **Återställning på ny server:** För fullständig serveråterställning på en ny, tom server, se driftsguiden `docs/how-to/backup-restore.md` och [Handbok för säkerhetskopia](/hjalp/handbok/sakerhetskopia).

## Styrelsens rum (för systemadmin)

- **Styrelsens konton:** Styrelsen har två konton med rollen Huvudman, ordföranden och en ledamot. Under **Användare** öppnar du *Uppdrag i styrelsen* på kontot och skriver till exempel *Ordförande*. Uppdraget står vid underskrifterna.
- **Antal underskrifter:** Under **Inställningar → Styrdokument → Underskrift i diariet** väljer du om 1 eller 2 av styrelsens konton ska skriva under innan ett dokument registreras. Standard är 2.
- **Ett lås som har fastnat:** Har någon ett styrdokument utcheckat och kan inte checka in det, öppnar du dokumentet och väljer **Tvinga fram frisläppning**. Skriv varför. Skälet står i loggen och i mejlet till den som hade dokumentet. Det hen inte hade checkat in sparas inte.
