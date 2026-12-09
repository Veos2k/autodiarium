# Handbok för registrator och systemadmin – Kapitel 4: Inställningar, säkerhetskopia och drift

Det här kapitlet riktar sig särskilt till dig som sköter konton, inställningar, e-post, säkerhetskopior och felsökning. Se även [Snabbguide (Dag 1)](/hjalp/handbok/snabbguide) och [översikten](/hjalp/handbok/admin).

## Inställningarna i fem steg

Du når **Inställningar** (`/installningar`) via ikonen med **tre horisontella reglage (sliders)** uppe till höger i toppmenyn (och ditt eget konto med **Utseende/tema**, e-postnotiser och semesterläge via ditt namn längst upp till höger → **Mitt konto**, `/mitt-konto`). Du kan också be *Fråga AI* läsa och föreslå ändringar av alla inställningar som din roll har behörighet till (alltid med Ja/Nej-bekräftelse).

Inställningssidan (`/installningar`) är ordnad i fem grupper för det som behövs från dag 1, plus en hopfälld del längst ned för **Avancerat**:

1. **Skola och kontakt:** Huvudmans uppgifter (kan hämtas med organisationsnummer via Skolverkets register) och val av kammarrätt.
2. **Användare och beslutsrätt:** Lägg till och hantera konton, byt roller och registrera styrelsens delegationsbeslut under *Vem får besluta?*.
3. **E-post och vägar in:** Personalingångens status och tillåtna e-postdomän, e-postserver (SMTP/IMAP) samt inlämningsmappar (registratorn ser status och dagens inläsningar även utan systemadmin-roll).
4. **Begäran, styrdokument och elevhälsa:** Tidsmål, avgifter, styrdokument, IHP, öppet diarium, huvudmans e-postadress för anmälningar och **Skolregister** (stöder Google-synk, **CSV/Excel-import utan Google** för förskola/fritidshem/skola, manuell hantering och InfoMentor-import av vårdnadshavare).
5. **Säkerhetskopia och övningsläge:** Översikt över säkerhetskopian och övningsläge inför skarpt bruk 2027.
6. **Avancerat (hopfälld):** Utseende och skolans logotyp (16 utvalda WCAG AA-teman visas direkt i väljaren, och övriga 30 under *Fler teman* – alla 46 teman bl.a. *Jul* kan även väljas via *Fråga AI*), AI-stödets inställningar och lagwikins uppdateringar.

## Användare, roller och ersättare

- **Systemadmin:** Sköter användare, säkerhetskopior, utseende och övningsläge – och kan i en liten skola även arbeta som registrator med arbetets fyra steg direkt på Idag.
- **Registrator:** Granskar handlingar, sköter diariet, begäranden, styrdokument och statistik.
- **Beslutsfattare (rektor):** Prövar sekretess, maskar och beslutar om avslag (med delegation), samt arbetar med elevärenden i EHT.
- **Elevhälsoteamet (EHT):** Arbetar enbart i elevärendena.
- **Huvudman (styrelsen):** Ser anmälningar, larm, klagomål till huvudman och styrelsestatistik utan personnamn.
- **Revisor:** Läsåtkomst till diarium, loggkedja, stickprovsgranskning och statistik.

Stäng alltid av konton för personer som slutar – deras historik finns kvar i loggen.

- **Semesterläge och ställföreträdare:** På *Mitt konto* (`/mitt-konto#franvaro`) kan registrator, beslutsfattare och EHT ange frånvarodatum och välja en kollega som ställföreträdare. Uppgifter och e-postnotiser styrs då till ersättaren **utan** att höja ersättarens roll eller delegation (beslutsrätt kräver alltid styrelsens delegationsbeslut). Systemadmin kan även ställa in eller avsluta semesterläge åt en kollega under *Inställningar → Användare*.

## Säkerhetskopia och övningsläge

Under **Säkerhetskopia** (`/sakerhetskopia`) sköter systemadministratören:

- **Daglig säkerhetskopia:** Välj en mapp på en annan disk än diariet. Kopior tas varje natt och provläses automatiskt varje vecka. Ställ gärna in krypterad kopia till molntjänst via `rclone` och PGP-nyckel.
- **2029 / Export (hopfälld):** Periodutdrag (Excel/CSV/JSON), full systemexport och E-ARK-arkivpaket inför 2029 eller systembyte.
- **Övningsläge före 2027:** Under *Inställningar → Övningsläge före 2027* kan skolan öva skarpt under 2026 och sedan nollställa all övningsdata samtidigt som användare, inställningar och fastställda styrdokument sparas.

## Felsökning, åtkomstlogg och AI-stödets gränser

- **Mejl kommer inte fram eller hoppades över:** Kontrollera *Inställningar → E-post (SMTP/IMAP)* och skicka ett provmejl. Överhoppade inkommande mejl och saknad krypteringsnyckel (`DIARIUM_KOD_NYCKEL`) visas som systempunkter direkt på *Idag* för systemadministratören.
- **Inlämningsmapp läser inte in filer:** Kontrollera statusraden under *Inlämningsmappar* (fel visas direkt i rubriken).
- **Fullständig åtkomstloggning (READ):** Varje visning av handlingar, ärenden, begäranden, elevärenden, elevkort och dokumentförhandsvisningar (även via Fråga AI) sparas i den kryptografiskt kedjade åtkomstloggen utan personnamn.
- **Fråga AI och AI-stödets gränser:** En notis på *Idag* visar om AI-stödet inte svarar; du kan alltid fylla i och godkänna själv. Panelen **Fråga AI** nere till höger har låsknapp, i-knapp och ?-knapp och visar pågående AI-arbete (öppnas under arbete och stängs efter svar om den inte är låst). AI-stödet föreslår bara texter, metadata och maskningar — det fattar aldrig beslut och ändrar aldrig något i diariet utan att en människa godkänner det.
- **Återställning på ny server:** För fullständig serveråterställning (bare-metal), se driftsguiden `docs/how-to/backup-restore.md` och [Handbok för säkerhetskopia](/hjalp/handbok/sakerhetskopia).
