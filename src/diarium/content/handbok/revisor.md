# Handbok för revisor och dataskyddsombud

Den här handboken är för dig som har rollen REVISOR. Du granskar att systemet används rätt och att personuppgifter behandlas lagligt. Du kan läsa loggen men inte ändra något.

Du kan också bläddra och söka i diariet, läsa [informationshanteringsplanen](/ihp) och göra stickprov under **Granskning**. Där ser du för varje handling när den kom in och när den registrerades, vilken process den har, exakt hur den visas i Öppet diarium (och varför om den inte visas), samt en direkt förhandsgranskning av innehållet när handlingen inte är sekretesskyddad eller när det finns en allmänt maskerad version (varje visning loggas). För sekretessmarkerade handlingar utan maskerad version visar systemet inte originalinnehållet av hänsyn till OSL och dataskyddsförordningen — en kontroll som kräver läsning av filen eller maskning markerar du då **Ej relevant** (eller ber registratorn om genomgång). Listan visar alla handlingar i stickprovet. Makulerade handlingar är inte med. Du granskar en handling i taget: klicka **Spara bedömningen och gå till nästa**, eller **Föregående** och **Nästa**. I listan står vilka som är bedömda. Klickar du på **Granskning** i menyn igen öppnas ditt senaste stickprov, om det inte är färdigt, och du börjar på den första handlingen som inte är bedömd. **Dra ett nytt stickprov** har alltid ett nytt slumpat **Seed** förifyllt — vill du göra om ett tidigare stickprov skriver du i dess seed i fältet. Handlingarna har samma nummer som i Sök.

## Startsidan: Regelefterlevnad och tillsyn

På din startsida **Idag** (`/`) finns översikten **Regelefterlevnad och tillsyn** som samlar läget i ett ögonkast: hashkedjans status, antal AI-anrop och att AI-stödet har noll beslut, försenade TF/GDPR-begäranden och öppna personuppgiftsincidenter, handlingar redo för gallring och ogranskade handlingar äldre än två arbetsdagar, status för obligatoriska styrdokument, inaktiva användarkonton (> 90 dagar) samt hur många stickprov du genomfört i år.

På enskilda handlingar i Sök och Granskning finns dessutom fliken **Loggen för handlingen** (`#handlingslogg`), som visar när, vem och vilka fält som ändrats på handlingen (utan att visa sekretesskyddade värden).

## Vad loggen innehåller

![Startsidan för revisorn med knapparna Verifiera loggen nu och Ladda ner loggen](/static/hjalp/revisor_start.png)
Varje händelse i systemet loggas: vem eller vad som gjorde något (människa, AI-stödet eller systemet), vad som ändrades, före och efter, och när. Det gäller också varje anrop som AI-stödet gör till systemet samt **fullständig åtkomstloggning (`READ`)** av elevärenden, uppgiftsformulär, Elevkort, PDF-sidförhandsvisningar (med 60 sekunders dedubblering), handlingar, ärenden, begäranden och API-läsningar — alltid utan personnamn i loggraden.

Loggen går inte att ändra eller radera. Varje rad innehåller en kontrollsumma (hash) som bygger på föregående rad. Om någon ändrar en gammal rad går kedjan sönder, och det syns vid verifiering.

## Exportera loggen
Klicka **Ladda ner loggen (CSV)** på startsidan. Öppna den i ett kalkylprogram. I filen står "ändrad" i stället för värdet där ett fält kan ha en persons namn, till exempel avsändare, mottagare och beskrivning. Namn ur skolans register i annan text står som [namn], och e-postadresser som [e-post]. Loggen i diariet har allt kvar. Spara exporten på ett säkert ställe: den kan ändå innehålla uppgifter som omfattas av sekretess.

### Kolumnerna i loggen
- **ts:** tid (UTC). **aktor_typ:** ANVANDARE (en människa), AI (AI-stödet) eller SYSTEM. **aktor_id:** användarens nummer (se Inställningar hos registratorn).
- **atgard:** vad som hände. CREATE = ny rad, UPDATE = ändring, DELETE = borttagen koppling, READ = läsning, DECIDE = beslut, EXPORT = export, CALL = AI-anrop, CHATT = hjälpchatten användes, INLOGG och UTLOGG = in- och utloggning, INLOGG_SPARRAD = för många felaktiga inloggningsförsök.
- **tabell** och **rad_id:** vad händelsen gällde. **fore** och **efter:** värdet före och efter ändringen. **orsak:** frivillig förklaring.
- **prev_hash** och **hash:** kontrollsummorna för kedjan.

En cell som börjar med `=`, `+`, `-` eller `@` får en apostrof först i exporten. Det hindrar kalkylprogrammet från att tolka texten som en formel. Din export loggas också.

## Verifiera kedjan
Klicka **Verifiera loggen nu** på startsidan. Svaret visar antal rader och om kedjan är hel. Systemadminen kan också köra kommandot `diarium-verifiera`.
- **Loggen är hel:** inget har ändrats i efterhand.
- **Kedjan är bruten:** skriv ned radnumren som visas, kontakta systemadminen och styrelsen samma dag. Behandla det som en möjlig säkerhetsincident.

Verifiera minst en gång i månaden och alltid efter återläsning av säkerhetskopia.

## Förbud att spåra källor
Du får aldrig använda loggen för att ta reda på vem som har lämnat uppgifter till media eller vem som har begärt ut handlingar. Huvudman får inte efterforska meddelare (13 kap. 2 § OSL) och inte heller den som begär en handling, mer än vad som behövs för sekretessprövningen (29 kap. 16 c § skollagen). Det gäller också dig. Om någon ber dig om en sådan sökning: säg nej och dokumentera frågan.

## Kontroller enligt dataskyddsförordningen
Gå igenom detta minst en gång per termin. De gällande styrdokumenten (registerförteckningen, konsekvensbedömningen, policyn och rutinerna) finns på den öppna sidan [Styrdokument](/styrdokument), med den underskrivna originalfilen.
- [ ] **Registerförteckningen** (artikel 30) stämmer med hur systemet faktiskt används.
- [ ] **Konsekvensbedömningen** (artikel 35) är uppdaterad efter byte av AI-modell eller nya funktioner.
- [ ] **GDPR-begäran** har besvarats inom en månad, eller förlängts med skäl (artikel 12.3).
- [ ] **Behörigheter:** bara de som behöver en roll har den. Avslutade anställningar är avstängda. Be registratorn visa användarlistan under Inställningar: kolumnen *Senast inloggad* visar konton som inte används.
- [ ] **Personuppgiftsincidenter** har bedömts och vid behov anmälts till IMY inom 72 timmar (artikel 33).
- [ ] **Gallring och gallringsstopp:** Gallring har bara skett med delegation och enligt beslut, och handlingar under **Gallringsstopp** (manuellt eller automatiskt vid tillsyn, överklagande, öppen begäran eller GDPR art. 18 — se `#stoppade-gallring` på `/gallring`) har inte gallrats.
- [ ] **AI-stödet** har inte fattat beslut eller lämnat ut något. Sök i loggen efter händelser där aktören är AI.
- [ ] **Personuppgiftsbiträden** för drift och säkerhetskopior har giltiga avtal.

## Offentlighet och dataskydd
Allmänna handlingar får inte raderas bara för att någon begär radering enligt dataskyddsförordningen. Rätten till radering gäller inte när vi måste bevara uppgiften enligt lag (artikel 17.3 b). Kontrollera att begäranden om radering (`GDPR_RADERING`) har besvarats inom en månad med rätt motivering (`gdpr_radering_avslag`).

Observera också att beslut om **registerutdrag (GDPR art. 15)** hos en enskild huvudman **inte** kan överklagas (7 kap. 2 § dataskyddslagen gäller bara myndigheter) — beslutet ska i stället hänvisa till IMY (artikel 77) och allmän domstol (artikel 79) via `besvarshanvisning_gdpr`.

## Rapportera
Skriv en kort rapport efter varje granskning: vad du kontrollerade, vad du hittade och vad som behöver åtgärdas. Rapporten diarieförs.

## Lagwikin och hjälpchatten
I menyn finns **Lagwiki**. Där finns korta förklaringar av de lagar vi arbetar efter, med länk till lagtexten. Du kan söka i wikin. Varje lagrum i diariet är en länk till rätt paragraf i wikin.

![Wikisidan om sekretess i skolan, med förklaring av 23 kap. 2 § OSL](/static/hjalp/wiki_sida.png)

Nere till höger finns **Fråga AI**. Panelen har **låsknapp** (håller chatten öppen över sidor), **i-knapp** (integritetsinfo) och **?-knapp** (*Hjälp med den här sidan*, fast text utan AI). Där kan du ställa frågor om reglerna, dina egna inställningar på Mitt konto och om hur Diariet fungerar. AI:n kan inte söka i eller öppna diariets handlingar åt dig — använd i stället dina läsvyer i toppmenyn.

![Hjälpchatten med en fråga och ett svar med länk till lagwikin](/static/hjalp/chatt.png)

Tänk på det här:
- Svaret kommer från en AI och kan vara fel. Läs alltid källan som svaret länkar till.
- AI:n ändrar aldrig något i diariet, och den fattar inga beslut.
- Skriv inga namn eller personnummer i frågan.
- Frågan och svaret sparas inte på servern, bara i din webbläsare tills du loggar ut. Alla flikar visar samma samtal. Loggen visar bara att du har använt chatten.
- AI:n minns inget från tidigare inloggningar. Det som ska sparas skriver du i diariet.
- AI:n kan göra upp till 40 uppslag för en fråga. En svår fråga kan därför ta en stund.
- AI:n hjälper aldrig till att ta reda på vem som har begärt en handling eller vem som har lämnat uppgifter till medier.
- Om AI:n inte svarar, läs i lagwikin eller i hjälpen.

## Mitt konto

Klicka på ditt namn uppe till höger (`/mitt-konto`). Där kan du starta **Rundturen** igen, byta **Utseende/tema** (16 utvalda direkt och totalt 46 under *Fler teman* eller via Fråga AI), skapa nytt sexords-lösenord och logga ut på alla enheter.
