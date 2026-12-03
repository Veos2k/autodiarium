# Handbok för registrator och systemadmin – Kapitel 4: Inställningar, säkerhetskopia och drift

Det här kapitlet riktar sig särskilt till dig som sköter konton, inställningar, e-post, säkerhetskopior och felsökning. Se även [Snabbguide (Dag 1)](/hjalp/handbok/snabbguide) och [översikten](/hjalp/handbok/admin).

## Inställningarna i fem steg

Du når **Inställningar** (`/installningar`) via ikonen med **tre horisontella reglage (sliders)** uppe till höger i toppmenyn (och ditt eget konto med **Utseende/tema**, e-postnotiser och semesterläge via ditt namn längst upp till höger → **Mitt konto**, `/mitt-konto`). Du kan också be *Fråga AI* läsa och föreslå ändringar av alla inställningar som din roll har behörighet till (alltid med Ja/Nej-bekräftelse).

Inställningssidan (`/installningar`) är ordnad i fem grupper för det som behövs från dag 1, plus en hopfälld del längst ned för **Avancerat**:

1. **Skola och kontakt:** Huvudmans uppgifter (kan hämtas med organisationsnummer via Skolverkets register) och val av kammarrätt.
2. **Användare och beslutsrätt:** Lägg till och hantera konton, byt roller och registrera styrelsens delegationsbeslut under *Vem får besluta?*.
3. **E-post och vägar in:** Personalingångens status och tillåtna e-postdomän, e-postserver (SMTP/IMAP) samt inlämningsmappar (registratorn ser status och dagens inläsningar även utan systemadmin-roll).
4. **Begäran, styrdokument och elevhälsa:** Tidsmål, avgifter, styrdokument, IHP, öppet diarium, huvudmans e-postadress för anmälningar och skolregister.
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

## Säkerhetskopia och övningsläge

Under **Säkerhetskopia** (`/sakerhetskopia`) sköter systemadministratören:

- **Daglig säkerhetskopia:** Välj en mapp på en annan disk än diariet. Kopior tas varje natt och provläses automatiskt varje vecka. Ställ gärna in krypterad kopia till molntjänst via `rclone` och PGP-nyckel.
- **2029 / Export (hopfälld):** Periodutdrag (Excel/CSV/JSON), full systemexport och E-ARK-arkivpaket inför 2029 eller systembyte.
- **Övningsläge före 2027:** Under *Inställningar → Övningsläge före 2027* kan skolan öva skarpt under 2026 och sedan nollställa all övningsdata samtidigt som användare, inställningar och fastställda styrdokument sparas.

## Felsökning och AI-stödets gränser

- **Mejl kommer inte fram:** Kontrollera *Inställningar → E-post (SMTP)* och skicka ett provmejl.
- **Inlämningsmapp läser inte in filer:** Kontrollera statusraden under *Inlämningsmappar* (fel visas direkt i rubriken).
- **AI-stödet svarar inte:** En notis på *Idag* visar hur många handlingar som väntar. Du kan alltid fylla i uppgifter och godkänna handlingar själv.
- **AI-stödets gränser:** AI-stödet föreslår bara texter, metadata och maskningar. Det fattar aldrig beslut och ändrar aldrig något i diariet utan att en människa godkänner det.
