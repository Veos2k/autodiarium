# Handbok för registrator – Kapitel 2: Begäran om allmän handling och GDPR

Det här kapitlet täcker begäran om allmän handling, sekretessprövning, överklaganden och dataskyddsärenden. Se även [Snabbguide (Dag 1)](/hjalp/handbok/snabbguide) och [översikten](/hjalp/handbok/admin).

## Begäran om allmän handling (29 kap. 16 a–16 c §§ skollagen)

1. **Anonymitet och efterforskningsförbud:** Den som begär ut en allmän handling behöver inte ange namn eller syfte (2 kap. 18 § tryckfrihetsförordningen). Fråga bara efter kontaktuppgifter om det behövs för att skicka kopior eller för sekretessprövningen.
2. **Myndighetsbegäran:** En myndighet eller kommun mejlar sin begäran. Formuläret `/oppet/begar` visas bara för inloggade och för personal bakom porten. Där kryssar du i att begäran görs för en myndighet och anger det externa diarienumret och lagstödet. Uppgifterna syns direkt på begäransidan.
3. **Skyndsamhet:** Skolans tidsmål visas på begäransidan (standard 2 arbetsdagar utan sekretessprövning). Läsa på plats är alltid gratis (29 kap. 16 b § skollagen).
4. **Samla handlingar:** Kontrollera AI-stödets förslag och gör egna sökningar på begäransidan. AI-stödet söker i flera varv och visar alla sina sökord. Det läser aldrig handlingar med begränsad behandling (GDPR artikel 18). Träffar en sådan handling sökorden, står det i rutan, med en länk. Pröva själv om den hör till begäran. Alla sökord du använder dokumenteras. När du är klar klickar du **Listan är klar – pröva nu**.

## Prövning, maskning, förbehåll och delegation

- **Allt offentligt:** Om ingen handling omfattas av sekretess kan registratorn själv besluta och lämna ut handlingarna.
- **Sekretess, maskning eller avslag:** Bara den som ingår i styrelsens underskrivna delegationsbeslut (6 kap. 3 § OSL) får fatta beslut om maskning, avslag eller förbehåll. Registratorn kan förbereda förslag till maskningar i förväg. Om en handling har flera lagrum går det att sätta eget lagrum på varje enskild maskningsruta med **Byt lagrum**.
- **Utlämnande med förbehåll (10 kap. 14 § OSL):** På `/beslut/{id}` finns en hopfälld ruta för utlämnande med förbehåll. Den används när risken för men kan undanröjas genom ett villkor till en namngiven mottagare, till exempel en forskare. Pröva först om maskning räcker. Utlämnandet kräver delegation, tre kontrollrutor och valfri AI-kontroll av utkastet. Det tvingar säker leverans och är alltid överklagbart.
- **Efter beslutet (beslutsfattaren klar med sin del):** En beslutsfattare kan fatta beslut på en begäran där skolan har aktiv registrator. Då blir beslutsfattaren klar med sin del. Begäran går då tillbaka till registratorn i steg 4 (**Skicka**).
- **Fyra ögon:** Om inställningen *Fyra ögon* är påslagen gäller en regel. Den som har ritat en maskningsruta får då inte själv fatta beslutet om den. Det krävs minst två beslutsfattare.

## Leverans, ombud och avgifter

- **Digital hämtlänk:** Svaret skickas med en tidsbegränsad hämtlänk (enskilda PDF-beslut kan laddas ner direkt, flera filer som ZIP). Under `/hamtlankar` ser du alla aktiva länkar. Länken visas bara en gång, när den görs, eftersom diariet inte sparar den i klartext. Skickar du svaret själv klickar du **Visa svaret med länken** när du ska skicka det. Då görs en ny länk och den förra slutar gälla. Behöver personen länken igen, gör en ny länk på begäran.
- **Ombud, fullmakt och säker leverans:** Kommer begäran via ett ombud laddar du upp fullmakten på begäransidan. Markera den som kontrollerad innan något beslutas eller lämnas ut. Det gäller bara den här begäran. Sekretessbelagda uppgifter lämnas bara ut mot legitimation på plats eller via rekommenderat brev med mottagningsbevis, aldrig vanlig e-post eller hämtlänk. Det gäller uppgifter till den enskilde själv (12 kap. 1 § OSL), till vårdnadshavare (12 kap. 3 § OSL) eller med förbehåll.
- **Avgifter och avgiftsöverklagande:** Räknas automatiskt från *Inställningar → Avgifter för kopior* (standard följer statens taxa) och betalning kan noteras på begäransidan. Anser sökanden att en betald avgift är oriktig kan hen inom 30 dagar begära ett särskilt skriftligt avgiftsbeslut. Det beslutet kan överklagas till **Skatteverket** (4 § förordning (2026:1760)).

## Överklagande till kammarrätten

Ett beslut om avslag, maskning eller **förbehåll** i en begäran om allmän handling kan överklagas till kammarrätten inom tre veckor (6 kap. 8 § OSL). Beslut om **registerutdrag enligt GDPR (art. 15)** kan däremot **inte** överklagas alls (7 kap. 2 § dataskyddslagen — se nedan). När ett överklagande kommer in:

1. Registrera överklagandet direkt på begäransidan under *Överklagande*. Ange kammarrättens målnummer när det kommer in. Pågående överklagande ger automatiskt **gallringsstopp** på berörda handlingar.
2. Beslutsfattaren gör en **rättidsprövning** (kom det in i tid?) och kan ompröva beslutet om det var uppenbart fel.
3. Vidhåller skolan beslutet skapar diariet ett samlat paket med följebrev, beslut och de maskerade handlingarna. Paketet skickas till kammarrätten. Omaskerade original skickas separat och säkert.

## Dataskydd: registerutdrag, radering, begränsning och incidenter

- **Registerutdrag (GDPR art. 15):** Skapas som begäran av typen *Registerutdrag*. Kontrollera alltid sökandens identitet innan personuppgifter lämnas ut. Svarstiden är en månad (kan förlängas med två månader vid behov). Eftersom skolan är en enskild huvudman kan beslut om registerutdrag inte överklagas (7 kap. 2 § dataskyddslagen). Beslutet hänvisar i stället till klagomål hos IMY (art. 77) och allmän domstol (art. 79).
- **Begäran om radering (GDPR art. 17):** Registreras som ärendetyp **Begäran om radering (`GDPR_RADERING`)** på `/skapa` eller direkt från det inkomna mejlet (1-månadsfrist). När allmänna handlingar måste bevaras enligt skollagen/arkivlagen, skapar ett klick ett förifyllt standardsvar (`gdpr_radering_avslag`). Sedan stängs ärendet.
- **Begränsning av behandling (GDPR art. 18) vs Gallringsstopp:** På handlingssidan, under **Ärende och åtgärder**, finns fliken **Begränsa behandlingen**. Där kan en handling begränsas enligt artikel 18. Handlingen döljs då för AI och stoppas från gallring och internt tjänsteutlämnande. Men den prövas fortfarande enligt TF. Behöver ni enbart stoppa gallring, till exempel vid tillsyn eller tvist, använd i stället **Gallringsstopp**.
- **Personuppgiftsincident (GDPR art. 33):** Registreras via *Skapa → Personuppgiftsincident*. En uppgift skapas automatiskt med 72-timmarsgräns för anmälan till IMY eller motivering till varför anmälan inte behövs.

## Uppgifter till personalen för deras arbete

När personal behöver uppgifter ur diariet för sitt tjänsteuppdrag (inte en TF-begäran) kommer ärendet in under **Uppgifter för arbetet** (`/tjanst`). Där prövar registratorn, rektorn eller elevhälsan behovet och delar bara de nödvändiga uppgifterna.
