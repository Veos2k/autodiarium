# Säkerhetskopia – så fungerar den

Den här sidan förklarar säkerhetskopian för dig som är systemadmin. Allt sköts på sidan **Säkerhetskopia** (Inställningar → Öppna Säkerhetskopia). Bara systemadminen kan öppna sidan. Du kan också fråga i **Fråga AI**, till exempel "Är diariet säkerhetskopierat?" eller "Ta en kopia nu".

## Kort sagt
- Varje natt tar servern en **kopia** av hela diariet: databasen och alla filer.
- Kopian sparas på en disk i huset. En **krypterad** kopia skickas också till en molntjänst, om det är valt.
- Varje vecka **provläser** servern den senaste kopian: den läses tillbaka på en tillfällig plats och kontrolleras. Då vet du att kopian går att använda.
- Kopior som är äldre än 90 dagar tas bort (du kan ändra antalet dagar).
- På sidan Säkerhetskopia ser du direkt om allt är i ordning. Är något fel står det vad du ska göra.

## Sidan Säkerhetskopia
Sidan har fem delar:
1. **Läget just nu.** Grönt betyder att allt är i ordning. Annars står det vad som saknas, till exempel att ingen kopia har tagits det senaste dygnet. Här ser du också när nästa kopia och nästa provläsning görs.
2. **Gör nu.** Knappar för att ta en kopia, provläsa, testa molntjänsten och ta bort gamla kopior. Export och arkivpaket ligger hopfällda under **2029 / Export**. Medan ett jobb pågår ser du vad det gör. Bara ett jobb körs åt gången.
3. **Kopior.** Alla kopior, med datum, storlek och om kopian är hel. Här kan du provläsa en viss kopia eller återställa diariet från den.
4. **Exporter och arkivpaket.** Det du har exporterat. Här laddar du ner eller tar bort.
5. **Inställningar.** Var kopiorna sparas, när de tas, hur länge de sparas, vilken molntjänst och vilken nyckel som används. Ändringar sparas direkt.

## Var och när
- **Mapp för kopiorna.** Välj en mapp på en **annan disk** än diariet, till exempel en extra disk i servern eller en nätverksdisk i huset. Ligger kopiorna på samma disk som diariet varnar sidan: går disken sönder förlorar du båda.
- **Klockslag.** Standard är 02.00, när ingen arbetar. Provläsningen görs på söndagar kl. 03.30.
- **Hur länge.** Standard är 90 dagar. Äldre kopior tas bort, både i huset och i molnet. Det behövs för att gallring och radering ska få effekt även i kopiorna.
- Är schemat avstängt tas ingen kopia av sig själv. Du kan alltid ta en kopia med knappen.

## Molntjänsten och nyckeln
- Kopian som lämnar huset är alltid **krypterad**. Molntjänsten kan inte läsa den.
- Krypteringen görs med en **publik nyckel**. Den hemliga nyckeln, som behövs för att läsa kopian, finns **inte** på servern. Den ska ligga på två säkra ställen, till exempel i ett kassaskåp och i en lösenordstjänst. Lägg aldrig den hemliga nyckeln i molntjänsten.
- Den publika nyckeln lägger du till på sidan: klistra in den under Inställningar → "Lägg till en publik nyckel", och välj den i listan.
- Molntjänsten läggs upp en gång av IT med programmet rclone. Använd bara ett Google Workspace-konto där skolan har godkänt Googles villkor för personuppgiftsbiträden. Använd aldrig ett privat Gmail-konto, och helst ett konto som bara används för kopiorna. Be IT lägga ett extra krypteringslager (rclone crypt) ovanpå, så att kopian är krypterad två gånger. Välj sedan molntjänstens namn under Inställningar och klicka **Testa molntjänsten**.
- Varför det är tillåtet att lägga kopian hos Google står i rapporten om säkerhetskopian (docs/research/juridik_backup.md).

## Provläsning
- En provläsning läser tillbaka kopian på en tillfällig plats, kontrollerar databasen, loggen och varje fil, och tar sedan bort den tillfälliga platsen. Diariet ändras inte.
- Servern kan bara provläsa kopian **i huset**. Den krypterade kopian kan bara läsas på en dator som har den hemliga nyckeln. En gång per termin ska någon göra det och sedan registrera det på sidan Säkerhetskopia, under **Kopior** → **Provläsning gjord för hand**.

## Återställ diariet från en kopia
Gör så här om diariet har gått sönder eller om något stort blev fel:
1. Öppna sidan Säkerhetskopia och gå till **Kopior**.
2. Välj den senaste kopian som är hel, öppna "Återställ diariet från den här kopian" och skriv **ÅTERSTÄLL**.
3. Först tas en ny kopia av diariet som det är nu. Det går alltså att ångra.
4. Sedan läses den valda kopian in. Allt som hände i diariet efter kopian försvinner. Kontona, inloggningarna, jobblistan, förslagen från AI och inställningarna för säkerhetskopian (mapp, tider, molntjänst och nyckel) behålls. Ett konto som stängdes efter kopian öppnas alltså inte igen, och en elev som har fått skyddade personuppgifter behåller markeringen. Ett delegationsbeslut som registrerades efter kopian måste registreras igen. Det som gallrades efter kopian gallras igen, med hjälp av gallringsjournalen.
5. Skriv ner vad som hände efter kopians datum och registrera det igen, till exempel mejl som kom in samma dag.

Diariet signerar varje kopia och export med en nyckel som bara servern har. En kopia som någon har ändrat, eller som inte gjordes av det här diariet, läses inte in. Då står det under **Gör nu** varför. Välj en annan kopia. En export från en annan server laddar du upp på sidan först. Då kontrolleras och signeras den.

Under **Kopior** står serverns publika nyckel, en rad med 44 tecken. Den är inte hemlig. Spara den på två ställen, till exempel utskriven i pärmen och hos huvudmannen. Går servern förlorad lägger IT den i mappen `betrodda-nycklar` på den nya servern. Då går de gamla kopiorna att läsa in. Nycklar läggs till bara på servern, inte på sidan.

Återställningen görs bara på sidan, aldrig av AI:n. Har servern själv gått sönder, så att webbsidan inte fungerar, behöver IT läsa tillbaka kopian på en ny server. Hur det går till står i driftsguiden `docs/how-to/backup-restore.md`.

## Gallringsjournalen
Varje gallring skrivs också i en fil utanför databasen, gallringsjournalen. Den ligger bredvid kopiorna. När en kopia läses tillbaka gallras allt i journalen som är nyare än kopian igen. Så kommer gallrade handlingar aldrig tillbaka av misstag. Journalen säger också vilka konton som gäller och vilka personer som har skyddade personuppgifter, bara med nummer. Det används om servern har gått förlorad.

## Export och arkivpaket
- En **export** är allt i diariet i öppna format: en fil per tabell (JSON), två listor för människor (CSV) och alla originalfiler. Exporten kan läsas tillbaka i ett tomt diarium, till exempel vid flytt till en ny server. Välj helst krypterad export.
- Ett **arkivpaket** är ett E-ARK-paket enligt Riksarkivets förvaltningsgemensamma specifikationer (FGS Paketstruktur och FGS Ärendehantering). Det är till för att lämna diariet till ett e-arkiv. Du kan välja ett år. Varje PDF får en PDF/A-kopia bredvid originalet. Paketet kontrolleras med E-ARK:s officiella validerare och veraPDF, och resultatet visas när jobbet är klart.
- Från 2029 bestämmer arkivmyndigheten i kommunen hur leveransen ska se ut. Samråd med kommunen i god tid — på [Kalendarium](/kalendarium#arkivmyndighet) finns en påminnelse med 1-klicks klarmarkering när samrådet är genomfört.
- En export och ett arkivpaket innehåller personuppgifter och uppgifter som omfattas av sekretess. Ladda bara ner dem till en skyddad dator, och ta bort dem när de inte behövs. Exporter, utdrag och arkivpaket tas bort av sig själva efter lika många dagar som kopiorna.

## Fråga AI
AI-stödet i chatten kan:
- säga hur läget är: när den senaste kopian togs, om något behöver åtgärdas och när nästa kopia tas
- ta en kopia, provläsa, göra en export eller ett arkivpaket, testa molntjänsten och ta bort gamla kopior
- ändra en inställning, till exempel klockslaget eller hur många dagar kopiorna sparas

Allt som gör något får frågan **Ja eller Nej** i chatten. Inget händer förrän du klickar Ja. I chatten kan AI:n inte återställa diariet och inte lägga till nycklar. Det gör du på sidan.

## Förslag från AI-agenten
AI-agenten, som arbetar i bakgrunden, kan också sköta säkerhetskopian. Den kan läsa läget och ta en kopia, provläsa, göra en export eller ett arkivpaket och testa molntjänsten direkt. Allt som **ändrar** något blir i stället ett **förslag** som du måste godkänna:
- ändra en inställning, till exempel mappen, klockslaget eller molntjänsten
- lägga till en publik nyckel
- ta bort en export eller ett arkivpaket
- ta bort gamla kopior utanför schemat
- återställa diariet från en kopia

Förslagen visas överst på sidan Säkerhetskopia, under **Förslag från AI**, och du får en notis. Där står vad som händer om du godkänner och AI:ns skäl. Klicka **Godkänn** eller **Avslå**. Inget görs förrän du har godkänt, och ändringen görs då i ditt namn. En återställning kräver dessutom att du skriver ÅTERSTÄLL. Ett förslag som ingen har tagit ställning till inom ett dygn går ut. Förslag godkänns bara på sidan, aldrig i chatten.

Varför så? En handling som kommer in kan innehålla text som försöker styra AI:n. Därför gör AI:n aldrig en ändring själv.

## Vanliga frågor
**Det står att ingen kopia har tagits det senaste dygnet.** Klicka "Ta en kopia nu". Står det samtidigt att schemat inte körs, har webbservern inte startat sitt schema: be IT starta om den, eller läs i hjälpen för IT (deploy/systemd/README.md).

**Provläsningen misslyckades.** Ta en ny kopia och provläs den. Misslyckas det igen, kontakta IT: disken med kopiorna kan vara trasig.

**Molntjänsten svarar inte.** Klicka "Testa molntjänsten" och läs felet. Ofta har inloggningen till molntjänsten gått ut. Be IT logga in igen med rclone.

**Vi har bytt nyckel.** Lägg till den nya publika nyckeln och välj den. Behåll den gamla hemliga nyckeln så länge det finns kopior som är krypterade med den (90 dagar).

**Hur vet revisorn att kopiorna tas?** Varje kopia, uppladdning, provläsning, export, nedladdning och återställning står i loggen.
