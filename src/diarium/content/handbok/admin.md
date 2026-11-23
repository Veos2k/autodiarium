# Handbok för registrator och systemadmin

Den här handboken är för dig som är registrator eller systemadmin. Du ser till att allt som kommer in blir registrerat eller ordnat, att begäran om handlingar hanteras i tid och att systemet fungerar.

## Så fungerar flödet
1. En handling kommer in via arkiv@, skannermappen eller sidan **Skapa**.
2. Systemet sparar filen oförändrad och räknar ut en kontrollsumma.
3. AI-stödet föreslår beskrivning, klassning, process och taggar direkt. Det kan också skicka larm. Direkt efteråt föreslår det sekretess och lagrum. Skriver du själv en rubrik, en beskrivning, en anteckning eller **Vad begärs?** formulerar AI-stödet om texten i diariets stil, utan namn och känsliga uppgifter. Pilen i fältet tar tillbaka din egen text, och stjärnan visar AI-stödets igen. En ruta överst på handlingen visar medan AI-stödet arbetar och vilket steg det är på. Vill skolan att sekretessen bara prövas under AI-stödets arbetstid, till exempel natten, väljer du det i **Inställningar → AI-stödets arbetstid**. Raden **Sekretess:** överst på handlingen säger vad AI-stödet har kommit fram till. Behöver du förslaget direkt, klicka **Pröva nu** där, klicka **Låt AI-stödet föreslå sekretess** på ärendet, eller be om det i chatten. Är handlingen redan granskad kommer förslaget som en rättelse att godkänna.
4. Du granskar förslaget. Först när du har godkänt det räknas uppgifterna som granskade.
5. På **Skapa** granskar du varje ny handling från listan och kommer tillbaka dit. När alla är godkända lägger du dem i ett ärende. AI-stödet föreslår ett öppet ärende eller en rubrik för ett nytt, utifrån liknande handlingar i diariet. Förslaget är ifyllt, och du ändrar det om det inte stämmer. Rubriken och processen går sedan att ändra på ärendesidan.
6. En handling som skolan har skrivit och inte har skickat får ingen avsändare eller mottagare. Skickas den senare, fyller du i mottagaren då.
7. Beslut om att lämna ut eller inte lämna ut fattas av en beslutsfattare, aldrig av dig i den rollen och aldrig av AI-stödet.

### Vägarna in i diariet

En handling kan komma in på flera sätt. Alla hamnar i samma inkorg och granskas på samma sätt, men kanalen skiljer dem åt i diariet. Under **Inställningar → Vägar in i diariet** ser du vilka vägar som är aktiva och vilka som inte är inställda än.

| Väg in | Kanal | Vad som händer |
|---|---|---|
| Skolans e-post, till exempel arkiv@ | MEJL | Vakten hämtar mejlet och bilagorna. Två kopior av samma mejl blir en handling, för mejlets eget id kontrolleras. |
| Skannermappen | SKANNER | Filer som skannern lägger där hämtas automatiskt. |
| Inlämningsmapparna | UPLOAD | Mappens beskrivning sparas som ledtråd till AI-stödet, till exempel "skannade brev". |
| Skolans egen mapp | EGEN | Dokument som skolan själv har lagt där. |
| **Skapa**, uppladdning | UPLOAD eller den kanal du väljer | Du väljer riktning, kanal och datum för filerna. |
| **Skapa**, tjänsteanteckning | EGEN | Anteckningen blir en upprättad handling, med dig som upprättad av. |
| **Personalingång** (`/lamna-in`) | Den kanal personen väljer | Personalen lämnar in filer utan konto (delen **Lämna in**), som i Skapa. Först öppnar de sidan med en länk till sin e-post på skolan; elevernas adresser (med elev@) får ingen länk. Ange skolans domän under **Inställningar → Elevhälsan**. Du stänger sidan under **Inställningar → Vägar in i diariet**. Samma sida har också vägen för en anmälan om något som har hänt en elev, och delen **Hämta uppgifter** där personalen ber om uppgifter för sitt arbete: personen väljer först. AI-stödet bedömer om filen ska sparas i diariet. Ja: den registreras och du granskar den som vanligt. Nej eller osäkert: du bestämmer på sidan **Inlämnade filer** (punkten står under Väntar på dig). En fil som kan gälla en elev registreras aldrig av sig själv. Behöver AI-assistenten veta mer frågar den personen i ett samtal (ett mejl med en länk), och du ser samtalet på sidan. Personen får alltid ett kvitto. **Spara inte** mejlar skälet till personen och tar bort filen. **Diarieför ändå** registrerar den. |
| Personalportal (webben) | PERSONALPORTAL | Personalens anmälningar (och bilagor/kompletteringar) registreras som upprättade handlingar med anmälaren som upprättare, deltagarna kopplas in och elevhälsan/rektorn får notis (olyckor sorteras till diariet). |
| Brev, telefon, besök, USB, Google Drive, Google Chat, Nextcloud, Infomentor | motsvarande kanal | Du registrerar själv och fyller i allt. |

### Numret och tiden sätts direkt

Handlingen får sitt diarienummer, ÅÅÅÅ-NNNNN, i samma stund den kommer in, innan någon har granskat den. Det är därför en felregistrering makuleras i stället för att tas bort: numret står kvar i diariet, märkt makulerad.

Datumet tas från mejlets egen datumrad när handlingen kommer med e-post, annars från serverns klocka. Går datumet inte att läsa märks handlingen **osäkert datum – kontrollera**, och då rättar du det.

## Daglig rutin

![Sidan Idag med listan Att granska och knappen Godkänn markerade](/static/hjalp/admin_idag.png)
Börja dagen i vyn **Idag**.
- **Att granska:** listan med AI-förslag. Läs beskrivningen och kontrollera att den inte innehåller namn, hälsouppgifter eller händelsedetaljer. Markera de som är rätt och klicka **Godkänn markerade**. Skolan kan välja att godkänna AI-stödets förslag automatiskt, under **Inställningar → AI-stödet → Godkänna automatiskt**. Då hamnar inget här. En automatiskt godkänd handling syns inte i det öppna diariet förrän du har granskat och godkänt den, och allt som lämnas ut prövas ändå av en beslutsfattare. Idag visar hur många handlingar ingen människa har granskat än.
- **Begäran:** alla öppna begäranden om allmän handling med tidsmål. Ta de äldsta först.
- Titta efter larm. Larm går till beslutsfattaren, men du ser dem också.

Massgranskning är tillåten för enkla handlingar, till exempel fakturor och kallelser. Granska handlingar med sekretessförslag eller larm en och en.

## Granska AI:ns förslag

![En handling med AI:ns förslag: beskrivning, sekretess med länk till lagrummet, taggar, där varje uppgift kan ändras direkt i tabellen](/static/hjalp/admin_handling.png)
AI-stödet läser varje ny handling av sig självt: filer, e-post och tjänsteanteckningar. Godkänner du innan AI-stödet är klart, ändrar AI-stödet inget. Fyller AI-stödet i förslag medan du arbetar, sparas det du själv har ändrat, men handlingen godkänns inte förrän du har sett förslagen. Medan det läser står det **AI-stödet läser handlingen** överst, och fälten fylls i när det är klart (oftast inom en minut). Det du själv har fyllt i, till exempel riktning, datum och rubriken på en tjänsteanteckning, ändrar AI-stödet aldrig. Står det **AI-stödet är inte igång**, fyller du i uppgifterna själv.

**Blev registreringen fel?** Det kan vara att samma handling har registrerats två gånger, att fel fil registrerades eller att det inte är en handling hos skolan (till exempel ett privat meddelande). Det kan också vara ett utkast som registrerades av misstag, eller en provregistrering. Öppna då **Makulera felregistrering** längst ned på handlingens sida. Välj skäl, eller **Annat skäl**, och skriv vad som blev fel. Efteråt visar sidan att registreringen är makulerad, när och av vem, skälet och vad som finns kvar. Numret står kvar i diariet, märkt makulerad, med skälet. Filen och personuppgifterna tas bort, och det går inte att ångra. En allmän handling som hör till skolan tar du aldrig bort: den bevaras och gallras bara enligt informationshanteringsplanen. En handling som är själva begäran, eller som har prövats i en begäran, går inte att makulera.

### Det här föreslår AI-stödet

AI-stödet fyller i samma uppgifter som du annars fyller i själv, och skriver aldrig över det du redan har skrivit.

| Uppgift | Vad förslaget bygger på |
|---|---|
| Riktning, och upprättad av | Vem som skrev, och ur vems perspektiv: "vi" och "eleven" betyder att personalen skrev den. |
| Datum, avsändare, mottagare | Mejlrubrikerna och texten. Ett osäkert datum märks. |
| Allmän eller inte | Om det är ett utkast, ett privat meddelande eller en handling från före 2027. |
| Process och typ av handling | Informationshanteringsplanen. Typen styr hur länge handlingen bevaras. |
| Beskrivning | Handlingens innehåll, skriven neutralt och utan namn. |
| Taggar | 1–8 taggar ur tagglistan. |
| Larm | Kränkning, hot, våld, oro, skyddad identitet, tillsyn eller delgivning. Ett larm är en påminnelse, inte ett beslut. |
| Sekretess och lagrum | Ett andra steg, som kan ske under AI-stödets arbetstid. Förslaget döljer bara avsändare och mottagare, aldrig beskrivningen. |

AI-stödet skriver också vilka uppgifter det är osäker på. Då tittar du extra på dem.

### Innan du godkänner

| Uppgift | Krav | Om det saknas |
|---|---|---|
| Datum | krävs | du kan inte spara |
| Riktning och kanal | krävs | du kan inte spara |
| Allmän eller inte | krävs | du kan inte spara |
| **Process** | inte formellt krävt, men välj den | utan process räknas ingen bevarandetid fram, och handlingen gallras då aldrig |
| Typ av handling | frivilligt | utan typ gäller processens längsta tid |
| Beskrivning | bör vara neutral | en tom beskrivning går igenom, men gör handlingen svår att hitta |
| Sekretess | ett ställningstagande | krävs bara när något ska döljas, och då med lagrum |
| Ärende | frivilligt | handlingen står ensam, utan samband med andra |

Två saker kan stoppa ett godkännande. Sidan sparar uppgifterna men godkänner inte förrän du har valt:

- **Handlingen saknar process.** Utan process räknas ingen bevarandetid fram. Välj process, eller klicka **Godkänn utan process**. Valet sparas i loggen.
- **AI-stödet har larmat men inte prövat sekretessen.** Då klickar du **Jag har prövat sekretessen själv**, och det sparas i loggen. Larmet självt går till rektorn, precis som förut.

Gäller båda sakerna finns en knapp som gör båda valen. De här handlingarna har ingen kryssruta i listan Att granska på **Idag**: du öppnar dem och godkänner dem på deras sida. **Godkänn markerade** hoppar över dem och säger varför. Automatiskt godkännande väntar också på dig när AI-stödet har larmat.

På **Idag**, ovanför listan Att granska, står hur många handlingar som väntar på AI-stödets förslag och hur länge sedan AI-stödet hörde av sig. Står det att AI-stödet inte är igång fyller du i uppgifterna själv.

Kontrollera:
- **Beskrivningen** följer mönstret i beskrivningsmallarna och avslöjar ingen sekretessbelagd uppgift.
- **Allmän eller inte:** utkast, privata meddelanden och handlingar från före 2027 är inte allmänna.
- **Process** enligt informationshanteringsplanen (till exempel 3.2 Växande och lärande).
- **Sekretessförslaget** är bara en markering. Det blir aldrig ett beslut.

Klicka på beskrivningen i listan för att öppna handlingen. Där ser du hela förslaget och kan öppna filen. Ändra direkt i tabellen det som är fel (nästa avsnitt) och klicka **Spara och godkänn**.

## Ändra uppgifter
Alla uppgifter står i tabellen på handlingens sida, och du ändrar dem direkt där. Ingen orsak behövs.
- **Inte granskad än:** ändra det som är fel och klicka **Spara och godkänn**. Det är en del av registreringen. **Spara utan att godkänna** sparar utan att godkänna, om du vill fortsätta senare.
- **Redan granskad:** ändra och klicka **Spara ändringar**. Ändringen gäller direkt. Systemet loggar vem som ändrade, när, och det gamla och det nya värdet. Ändringarna syns under **Ändringar efter granskning** på handlingens sida.

**Dölj … i diariet** finns under avsändare och mottagare. Rutan döljer bara det fältet i det offentliga diariet. Handlingen syns ändå där, med datum och diarienummer. Dölj så lite som möjligt. Beskrivningen kan inte döljas och visas alltid, så skriv den utan namn och utan känsliga uppgifter. Se [Dölj i diariet](/wiki/osl-5#dolj). Ange också lagrum under Sekretess. Beskrivningen får inte innehålla ord från ett dolt fält. Om handlingen inte är granskad visar sidan AI:ns skäl för förslaget.

**Ingen sekretess** är ikryssad när handlingen är prövad och inget lagrum är valt. Kryssar du i den tas alla lagrum och Dölj-rutor bort. Står det **Inte prövad än** har varken AI-stödet eller någon människa prövat sekretessen. Förklaringar finns bakom **?**-ikonerna.

**Ändrar du sekretessen** (lagrum eller Dölj … i diariet) visas rutan **Varför ändrar du sekretessen?** Skriv anledningen och klicka **Låt AI-stödet kontrollera**. AI-stödet jämför ändringen med sekretesskatalogen och svarar om det instämmer eller har en invändning. Du bestämmer. Klicka **Spara ändringen** om du vill spara. Din anledning och AI-stödets svar sparas i loggen. Kontrollen gäller bara just den ändringen, en gång och i högst en timme. Ändrar du markeringen igen kontrollerar AI-stödet på nytt. Svarar AI-stödet inte kan du ändå spara. Godkänner eller avslår du AI-stödets eget förslag behövs ingen kontroll. Samma sak gäller i chatten: säg varför, så kontrollerar AI-stödet innan frågan visas.

Har AI-stödet föreslagit en ändring i en granskad handling syns förslaget under **Rättelser att godkänna** på Idag. Godkänn eller avslå det.

Själva filen ändras aldrig.

**Zooma in i filen:** texten på handlingens sida kan vara liten. Ovanför filen finns knappar för att zooma in och ut (50–300 procent). Klicka på procentsiffran för att gå tillbaka till 100 procent.

### Ärendets bevarandetid, och att ta bort ett ärende

Ett ärende har ingen egen process. På ärendesidan står **Bevaras till**: den längsta bevarandetiden bland handlingarna i ärendet. Frågetecknet bredvid förklarar hur tiden räknades.

- En handling som bevaras, eller som saknar process, gör att ärendet bevaras för alltid.
- Ärendet sparas aldrig kortare än 7 år från att det öppnades.
- Ett elevhälsoärende sparas aldrig kortare än processen Elevhälsa i informationshanteringsplanen säger.
- Handlingarna som begärs ut i en begäran räknas inte. De hör till sina egna ärenden.

**Ta bort ärendet** längst ned på ärendesidan är till för ett ärende som skapades av misstag. Handlingarna ligger kvar i diariet, utan ärende. Numret används inte igen. Har ärendet egen dokumentation är knappen avstängd, och skälet står bredvid. Det gäller elevärenden, personuppgiftsincidenter, avslutade ärenden, ärenden med deltagare eller en gjord uppgift, ärenden som hör ihop med ett annat ärende, och klagomål som har börjat hanteras. Avsluta ett sådant ärende i stället.

### Två sorters klagomål

När du startar ett ärende om ett klagomål väljer du typ. Texten vid valet hjälper dig.

- **Klagomål till huvudman:** den som klagar vänder sig till huvudman eller styrelsen, klagomålet gäller rektorn eller ledningen, den som klagar är inte nöjd med skolans svar, eller det gäller en allvarlig brist, till exempel elevernas trygghet eller stöd. Styrelsen får klagomålet, med en notis och ett mejl.
- **Klagomål till skolan:** det som rektorn kan ta hand om direkt, till exempel maten, schemat, lokalerna eller parkeringen. Rektorn blir ansvarig och får två uppgifter: bekräfta och svara. Bara rektorn kan markera dem som gjorda, och klagomålet avslutas när de är gjorda. Styrelsen ser bara antalet i statistiken.

Välj också **Vad gäller klagomålet?**, till exempel *Måltider* eller *Undervisning och bedömning*. Styrelsens statistik räknar klagomålen per område. Ett klagomål till skolan kan bli ett klagomål till huvudman: byt typen under *Ändra rubrik och typ*.

### Klagomål till huvudman

Ett ärende av typen **Klagomål till huvudman** har en egen ruta på ärendesidan med stegen i klagomålet (skollagen 4 kap. 7 och 8 §§). Huvudman ser samma ruta på sin sida **Klagomål**.

| Steg | Vem gör det |
|---|---|
| Ta emot klagomålet och ge klaganden ett kvitto | huvudman, rektorn eller du |
| Utse den som bereder ärendet, kontrollera jäv | huvudman |
| Ställa frågor till rektorn och begära yttrande | huvudman |
| Svara på frågorna och skriva yttrandet | rektorn |
| Ta fram underlaget till styrelsen, fatta beslut | huvudman |
| Ge klaganden det skriftliga beskedet | huvudman, rektorn eller du |
| Åtgärda och återrapportera, när styrelsen har konstaterat en brist | rektorn |
| Bedöma återrapporten: räcker eller räcker inte | huvudman |
| Avsluta klagomålet | huvudman |

Du som registrator kan föra in styrelsens steg, till exempel efter ett styrelsemöte, och avsluta klagomålet åt styrelsen. Du kan också föra in rektorns yttrande och återrapport, till exempel när de kom på papper. Loggen visar att det var du. Styrelsen kan inte skriva rektorns svar. Kom rektorns yttrande på papper: skriv av det i rutan **Rektorns yttrande**, så att styrelsen kan läsa det. För du in styrelsens beslut står "Införd av" och ditt namn i beslutet. Rektorn kan inte göra styrelsens steg, och huvudman kan inte skriva rektorns svar.

Samma regel gäller anmälningar till huvudman om kränkning, frånvaro och larm. Har styrelsen något att göra, står **Styrelsen har … steg att göra** i **Väntar på dig**. Länken leder till styrelsens **Att göra** på sidan **Anmälningar och larm**. Där för du in styrelsens begäran till rektorn eller styrelsens bedömning, i samma formulär som styrelsen använder. Det blir en handling i ärendet, och det står att du förde in det. Skriver du en elevs namn, ser styrelsen ett alias i stället. Styrelsen ser att du förde in det ("Införd av registratorn"). Aliasen är bara text för dig: sidan **Personer** är styrelsens. Du behöver inte lägga in protokollet för hand.

- **Kom klagomålet till någon i styrelsen?** Ledamoten vidarebefordrar mejlet till diariet. Handlingen får datumet när originalet kom, inte när det vidarebefordrades (det står i mejlets huvud). Lägg handlingen i klagomålet: klagomålet får samma datum, och kanalen E-post. Står det *osäkert datum* på handlingen: kontrollera datumet i mejlet. Du ändrar klagomålets datum under **Uppgifterna om klagomålet**, *När kom klagomålet in?*. Ett datum som du har satt ändras inte av nya handlingar.
- **Dokument:** ladda upp filen i rutan **Dokument i klagomålet**, eller lägg en handling som redan finns i diariet i ärendet med dess diarienummer. Huvudman kan ladda upp, men inte hämta handlingar ur diariet.
- **Diarieutdraget:** avsändare och mottagare i klagomål står som [sekretess], som i elevärenden. Klaganden är oftast en vårdnadshavare, och namnet bredvid ärendets sort kan peka ut ett barn (23 kap. 2 § OSL). Den som får besluta kan pröva att visa dem.
- **Huvudman ser klagomålet utan namn.** Lägg till dem klagomålet gäller som deltagare i ärendet. Då byter diariet deras namn mot ett alias, till exempel Elev 17, i allt huvudman läser. Samma person har samma alias i alla ärenden, så huvudman ser när någon återkommer. AI-stödet kontrollerar texten innan huvudman ser den, och tar bort annat som kan peka ut någon. Huvudman ser aldrig hur klaganden nås, och öppnar inga handlingar utom underlaget.
- **Beslutet** går att ändra tills klaganden har fått beskedet. Sedan är det låst.
- **Underlaget** byggs av den kontrollerade texten, utan namn. Det går att skapa när AI-stödet har kontrollerat texten. Läs det ändå innan det delas.
- I ett avslutat ärende går inget att ändra. Öppna ärendet igen om något ska rättas.

## Taggar
Välj taggar i fältet **Taggar** på handlingen. Skriv några bokstäver i sökrutan, så visas bara taggar som innehåller just den texten. Mellanslag räknas. Klicka **Visa alla taggar** för att se alla taggar grupperade, till exempel Dokumenttyp, Ämne och Verksamhet. De valda taggarna syns överst. Klicka på × för att ta bort en tagg.

AI-stödet får föreslå nya taggar. De syns inte i listor förrän du har godkänt dem. Godkänn bara taggar som är allmänna ord och som inte pekar ut en person. Liknar förslaget en befintlig tagg: avslå det.
Förslagen finns under **Nya taggar att godkänna** på Idag, med knapparna **Godkänn** och **Avslå**.

## Sök och listor
Sidan **Sök** hittar handlingar på nästan allt: ord i beskrivningen eller i själva dokumentet, avsändare, diarienummer (till exempel 2026-0004-00017 eller bara 00017), ärendenummer, datum, tagg, lagrum och process.

**Diarienummer.** Varje handling får ett diarienummer när den registreras, till exempel 2026-0004-00017. Den första delen är ärendets nummer, 2026-0004. En handling som inte hör till något ärende har 0000 i stället för ärendets löpnummer, till exempel 2026-0000-00017, där 2026 är året då handlingen registrerades. De fem sista siffrorna är handlingens löpnummer. Det ändras aldrig och delas inte med någon annan handling, inte ens ett annat år. Kopplar du handlingen till ett ärende byter den första delen till ärendets nummer, men löpnumret är detsamma. Därför hittar du alltid handlingen på löpnumret. Skriver du flera ord visas handlingar med något av orden. De som har flest av orden kommer först. Skriv **+** före ett ord som måste finnas och **-** före ett ord som inte får finnas. En fras inom citattecken söks som hela frasen. Med **OCH**, **ELLER** och parenteser kan du kombinera, till exempel *kränkning OCH (4B ELLER 5A) -utkast*. Ett lagrum som *OSL 23:2* söks som ett ord. Ett ord hittar också längre ord som innehåller det: *protokoll* hittar *styrelseprotokoll*. Ett sammansatt ord hittar också sina delar: *styrelseprotokoll* hittar *protokoll från styrelsen*. AI:n i chatten kan också söka så.

- **Snabbval** ger vanliga listor med ett klick, till exempel **Att granska** och **Sekretessmarkerade**. Det valda snabbvalet är ifyllt och har ett ×. Klicka på det igen för att visa alla handlingar.
- **Filter** begränsar på datum, riktning, granskning, process, sekretess, kanal, ärende och taggar.
- Fliken **Ärenden** visar ärendena som en egen lista: nummer, rubrik, handlingarnas processer, när de öppnades, antal handlingar och status. Välj öppna eller avslutade, ärenden eller begäran, och process. Ett ärende har ingen egen process: filtret hittar ärenden som har en handling i processen. Idag visar hur många ärenden som är öppna.
- **Lägg till i ett ärende från ärendet.** Öppna ärendet. Där ser du alla handlingar som redan finns i det. Under **Lägg till i ärendet** laddar du upp nya filer, skriver en tjänsteanteckning, eller söker fram handlingar som redan finns i diariet och klickar **Lägg till** (eller **Flytta hit**, om handlingen ligger i ett annat ärende). Nya handlingar står i listan med knappen **Granska**. När du har godkänt en kommer du tillbaka till ärendet. Ligger en handling i fel ärende, klickar du på papperskorgen på raden. Då tas den bort ur ärendet, men den finns kvar i diariet, utan ärende, och kan läggas i ett annat. Begäran, beslut och svar i ett ärende går inte att ta bort ur det.
- Klicka på en kolumnrubrik för att sortera. Klicka igen för att vända ordningen.
- Listan visar 50 i taget. När du rullar ned till slutet hämtas nästa 50 av sig själv. Raden längst ned säger hur många som visas av hur många. Går du till en handling och sedan tillbaka, visas lika många som innan.
- **Ladda ner listan (CSV)** ger samma träffar som en fil för Excel. Nedladdningen loggas. Filen är för internt bruk. Den visar också uppgifter som är dolda i diariet.
- **Diarieutdrag för allmänheten (CSV)** använder du när någon begär att få se diariet, till exempel alla handlingar i mars. Filtrera fram rätt period först. I utdraget står det [sekretess] i stället för dolda uppgifter. Handlingar som inte är allmänna och interna kolumner som taggar är borttagna. Läs igenom filen innan du skickar den. Sök inte fram utdraget med ett namn eller en annan uppgift som är dold. Då kan själva urvalet avslöja uppgiften.
- Adressen till sidan sparar sökningen, så att du kan spara den som bokmärke.

E-post visas läsbart, med avkodade tecken. Originalfilen sparas alltid oförändrad och kan laddas ner från samma sida.

## Begäran om allmän handling
De pågående begärandena står på **Idag**: i **Väntar på dig**, i det steg där de är, och under **Allt som pågår**. En ny begäran som ingen ansvarar för står hos dig. Det mesta gör du själv: du samlar, lämnar ut det som är offentligt och svarar när inget finns. Rektorn och andra som får besluta får en begäran bara när du ber dem ta hand om den, eller när den behöver ett beslut som bara de får fatta (sekretess, maskning eller avslag). De ser ändå alla begäranden under **Allt som pågår**. Klara begäranden hittar du i **Sök** (Ärenden, typ Begäran).

1. **Registrera direkt**, även när begäran kommer per telefon eller vid besök. Öppna **Skapa → Någon vill ta del av handlingar** och skriv kort vad personen begär. Kom begäran med e-post eller brev som redan finns i diariet, men AI-stödet har inte sett att det är en begäran? Öppna handlingen och välj **Starta begäran**. Då följer brevet med. Ge personen ärendenumret.
2. **Fråga inte** vem personen är eller varför (29 kap. 16 c § skollagen). En kontaktuppgift får du be om om vi ska skicka något, men det är frivilligt. Fyll i det personen själv lämnar under **Uppgifter om den som begär**.
3. **Förstå begäran.** Överst på begäransidan står hela brevet: vem som skrev, när och vad. Under rubriken står när begäran kom in, när den ska vara klar och vem som har den. Instruktioner för sidan finns bakom frågetecknet vid rubriken. Längre ned, under **Tidigare kontakt**, ser du andra handlingar från samma adress och vilka ärenden de hör till. Rubriken visar hur många de är: klicka för att se dem. Där ser du ofta vem eller vilket ärende begäran gäller, till exempel vems barn.
4. **Samla handlingarna.** När en begäran kommer in söker AI-stödet efter handlingar som hör till den. Under **Handlingar i begäran** ser du det som AI-stödet eller någon av er har lagt till, och varför. I rutan **AI-stödet** ovanför listan står vad det sökte på och vad det hittade. Har AI-stödet ännu inte föreslagit sekretess för en handling, läser det handlingen nu. Annars utgår det från markeringen. Det föreslår också maskning. Ta bort det som inte hör dit med papperskorgen på raden. Sök fram fler under **Sök fler handlingar** och klicka **Lägg till**. Sökorden sparas, så att den som prövar ser vad ni har sökt på.
5. **Finns allt med?** Om en handling i begäran hör till ett ärende, visar sidan de andra handlingarna i samma ärende som inte är med. Rubriken visar hur många de är. Klicka och gå igenom dem. Har du letat på andra ställen, till exempel i någons e-post eller i en pärm? Skriv det i en kommentar.
6. **Pröva.** En öppen begäran med minst en handling prövas på sin sida **Beslut**. Du kommer dit från **Väntar på dig** på Idag. Alla som arbetar med begäran ser den där. Är allt offentligt lämnar du ut det själv: begäran står kvar hos dig. Finns det en sekretessmarkering, eller behövs maskning eller avslag, prövar någon med beslutsrätt, det vill säga någon som finns med i styrelsens delegationsbeslut. Har du själv beslutsrätt gör du det. Annars står begäran hos den som har det. Sidan **Beslut** visar vem det är. Du kan förbereda maskningen själv: lägga till och ta bort rutor. Sidorna kan vara små: ovanför dem finns knappar för att zooma in och ut (50–300 procent). Zoomen flyttar inte rutorna, de ligger kvar över samma text. När listan är klar kryssar du i var du har sökt i kortet **Nästa steg**, under listan, och klickar **Listan är klar – pröva nu**. Ska någon annan pröva, öppna **Vill du att någon annan prövar?**, välj vem och klicka **Skicka till prövning**. Hen får begäran i sin lista Väntar på dig och en notis, och du kommer till nästa sak i din lista. Du kan också klicka **Be … pröva** på sidan Beslut. När beslutet är fattat skickar den som beslutade, eller du, svaret och handlingarna till personen. Begäran visar nästa steg. Du kan fortsätta att ändra listan medan begäran är öppen.
7. **Kommentarer** är till för er som arbetar med begäran. Klicka **Skriv en kommentar** och skriv vad som återstår eller vad du har gjort. Vill du att någon annan tar över begäran väljer du personen i samma ruta: då sparas kommentaren och begäran flyttas dit, och den står bara hos den personen tills den är klar eller flyttad igen. Skriv inte fler uppgifter om den som begär än vad som behövs. Allt som skrivs sparas i loggen.
8. **Finns det inga handlingar?** Klicka **Inga handlingar finns** i kortet **Nästa steg**, under listan. Där finns en svarsmall som du kan kopiera till ditt svar. Fältet **Var har du letat?** är fyllt med det AI-stödet har letat: lägg till om du har letat på fler ställen, så uppdateras svaret. **Har du rätt att besluta** blir svaret ett beslut om avslag: handlingen finns inte. Klicka **Fatta beslut och skicka**. Beslutet säger var du har letat och hur personen överklagar, och det skickas direkt. **Har du inte rätt att besluta**, skriv svaret och klicka **Skicka svaret**. Då sparas svaret i ärendet, skickas till personen och begäran avslutas. Ingen annan behöver kontrollera det. Vill du skicka senare, klicka **Spara svaret**. Svaret säger att personen kan be att huvudman prövar begäran och då får ett skriftligt beslut, och att bara ett sådant beslut går att överklaga. Det kräver lagen (6 kap. 3 § OSL). Ditt svar är inget beslut av huvudman och kan inte överklagas. Ber personen om det, fattar någon med beslutsrätt ett beslut om avslag i samma kort. Gäller begäran egna personuppgifter (GDPR) och ni har inga uppgifter om personen, klickar du **Inga personuppgifter finns** och svarar med mallen **Vi har inga personuppgifter om dig**. Ett nej enligt GDPR överklagas inte. Personen kan i stället klaga hos IMY.
9. **Skicka svaret** när beslutet är fattat. I steget Skicka står svaret till personen. Kan diariet mejla det, klicka **Skicka svaret**. Annars klicka **Spara och avsluta**, och skicka svaret själv: texten och länken visas på sidan. Skickar du handlingarna på ett annat sätt, till exempel på ett USB-minne, öppna **Annat sätt** och klicka **Markera som skickad**. Innehåller handlingarna sekretess gäller särskilda regler: se Ombud, fullmakt och säker leverans nedan.
10. **Hämtlänkar.** Skickade du svaret med en länk, ser du alla länkar på sidan **Hämtlänkar**. Du kommer dit från **Allt som pågår** på Idag. Där står vad som finns i länken, hur många gånger den är hämtad och hur många dagar den gäller till. Öppna en rad för att se mer. Behöver personen mer tid eller fler hämtningar, välj **Fler dagar** eller **Fler hämtningar** och klicka **Förläng**. Länkar som är använda, har gått ut eller är stängda står kvar som **Inaktiv**. Hann personen inte hämta, klicka **Aktivera igen**. Begäran har bara en länk som fungerar åt gången. Överst står hur många länkar som är aktiva och hur många som har hämtats.

**Förslag till styrelsen:** låt registratorn besluta om avslag när handlingen inte finns. Då får personen alltid ett beslut som går att överklaga, direkt. Det är ett enkelt beslut, och då behövs rektorn bara när det gäller sekretess. Styrelsen skriver det i delegationsordningen. Lagen kräver inte att två personer är med, och inte att rektorn beslutar. Vem som beslutar för huvudman står i styrelsens delegationsbeslut.

**Tidsmål:** lagen säger att vi ska svara inom rimlig tid 2027–2028 (29 kap. 16 a § skollagen) och genast eller skyndsamt från 2029-01-01 (2 kap. 15–16 §§ TF). Skolans egna mål räknas i arbetsdagar, utan helger och helgdagar. Som standard är gränsen två arbetsdagar, med eller utan sekretessprövning. Vårt mål är ändå att lämna ut samma arbetsdag. Är det många handlingar eller en svår sekretessprövning kan det ta någon dag till: säg då till personen. Du kan sätta olika gränser för begäran med och utan sekretessprövning. Du ställer in målen under **Inställningar → Tidsmål för begäran**. Rutinen står under Hjälp, Dokumentmallar: Rutin för begäran om allmän handling.

**Hela diariet:** vill personen ha hela diariet, eller diariet för en period, klicka **Lägg till diarieutdraget** under **Vill personen ha hela diariet?** på begäran. Välj datum om personen bara vill ha en viss period. Utdraget blir en upprättad handling (en tabell) i begärans ärende. Det lämnas alltid ut som till vem som helst. Uppgifter som är dolda i diariet står som [sekretess], och handlingar som inte är allmänna är inte med. Avsändare och mottagare i elevärenden och i begäran om registerutdrag står också som [sekretess]. Döljs något, prövas utdraget som delvis sekretess: beslutet anger lagrummen för det som är dolt och hur personen överklagar. Det dolda finns inte i filen, så utdraget kan skickas med e-post. Den som får besluta kan kryssa i **Visa avsändare och mottagare i elevärenden**, när det inte kan antas att eleven eller någon närstående lider men. Valet sparas, också när någon annan uppdaterar utdraget. Står något som [sekretess] är det ett delvis avslag: då beslutar den som har beslutsrätt. Är inget dolt kan du själv lämna ut utdraget.

Har AI-stödet inte prövat sekretessen i alla handlingar gör det det nu, också utanför sin arbetstid. Då kan fler uppgifter behöva döljas. Rutan säger vad du gör:
- **AI-stödet kontrollerar …:** vänta med att lämna ut utdraget.
- **AI-stödet föreslår att fler uppgifter döljs …:** godkänn eller avslå förslagen under Rättelser att godkänna på Idag.
- **AI-stödet är klart:** klicka **Uppdatera diarieutdraget**. Det nya utdraget ersätter det gamla i begäran.
- **Diarieutdraget i begäran är aktuellt:** inget mer behövs.

**Handlingar utan maskning:** begär till exempel socialtjänsten eller polisen handlingar utan maskning, lägg till dem genom **Sök fler handlingar**. Sekretessen prövas då mot den som begär.

**Avgift:** läsa på plats är alltid gratis (29 kap. 16 b § skollagen). För kopior gäller den avgift som styrelsen har fastställt. Fyll i den under **Inställningar → Avgifter för kopior**. Fyll också i Swishnumret. Systemet räknar avgiften och skriver den, med Swishnumret, i beslutet och i svaret. Saknas avgiften tas ingen avgift ut, och beslutet och svaret säger det. Hitta aldrig på ett belopp.

### Om beslutet överklagas
Sökanden kan överklaga ett avslag, ett delvis avslag eller en maskning. Du registrerar överklagandet, och den som får besluta gör resten.
1. Öppna begäran och klicka **Registrera överklagande**. Klara begäranden hittar du i **Sök** (Ärenden, filtret **Beslut**).
2. Ladda upp överklagandet (PDF, JPG, PNG eller e-post). Skriv dagen då det kom in. Skriv också dagen då sökanden fick del av beslutet. Dagen är förifylld från begäran, och du kan ändra den.
3. Klicka **Registrera överklagandet**. Diariet gör ett nytt ärende med överklagandet som inkommen handling. Ärendena visar varandra under **Hör ihop med**. Beslutsfattaren som fattade beslutet och alla registratorer får en notis.
4. Ärendet visar om överklagandet kom in i tid. Sista dag är tre veckor efter dagen då sökanden fick beslutet. Är den dagen en helg, helgdag, midsommarafton, julafton eller nyårsafton blir det nästa vardag som inte är en sådan dag (lagen (1930:173) om beräkning av lagstadgad tid, 2 §). Kom det för sent kan du kryssa i ett av två undantag, och då avvisas det inte (45 § andra stycket förvaltningslagen). Undantagen är att besvärshänvisningen var fel eller saknades, eller att överklagandet kom in till kammarrätten inom tre veckor.
5. Den som får besluta kan ompröva beslutet och lämna ut mer, skriver yttrandet och gör paketet till kammarrätten, eller avvisar överklagandet om det kom in för sent. Lämnar skolan ut allt förfaller överklagandet, och du får en notis att skicka brevet och det nya beslutet. Har paketet redan gått visar ärendet en påminnelse att underrätta kammarrätten. Klicka **Kammarrätten är underrättad** när det är gjort. Du ser vad som väntar på Idag. Skicka paketet skyndsamt. Diariet skickar inget själv.
6. När domen kommer klickar du **Registrera domen** i överklagandets ärende. Ändrade kammarrätten beslutet visar begäran **lämna ut enligt domen**. Klicka **Skolan har gjort det domen kräver** när det är gjort.

**Kammarrätt för överklaganden** ställer du in under **Inställningar**. Som standard är den Kammarrätten i Stockholm: skolan ligger i Ekerö kommun, som hör till Förvaltningsrätten i Stockholms domkrets och därmed Kammarrätten i Stockholm (förordningen (1977:937) om allmänna förvaltningsdomstolars behörighet m.m.). Namnet står i besvärshänvisningen i varje beslut, i avvisningsbeslutet och i följebrevet. Ändringen står i loggen.

På varje ärende finns **Hör ihop med**. Där kan du också koppla ihop två ärenden som hör ihop på annat sätt: skriv det andra ärendets nummer och klicka **Koppla**. Du kan ta bort en sådan koppling igen. Kopplingen mellan ett överklagande och beslutet kan inte tas bort.

### Ombud, fullmakt och säker leverans
**Ombud.** Personen får anlita ett ombud, men måste inte. Anlitar hen inget ombud frågar du aldrig vem hen är (29 kap. 16 c § skollagen). Ombud är alltså frivilligt, och det tar inte bort rätten att vara anonym. Har personen själv valt ett ombud, fyller du i det under **Uppgifter om den som begär → Begäran via ombud**: ombudets namn och vem ombudet företräder, till exempel vårdnadshavare för elev. Skriv inget personnummer.

**Fullmakt.** Ladda upp fullmakten på samma ställe. Den sparas som en inkommen handling i begärans ärende. Kontrollera den och kryssa i **Fullmakten är kontrollerad: den är underskriven, gäller den här begäran och har inte gått ut**. Diariet loggar vem som kontrollerade och när. Fullmaktens giltighet kontrolleras alltid. Så länge ett ombud finns och fullmakten inte är kontrollerad visar Nästa steg en varning, och det går inte att fatta beslut eller lämna ut något. Byter du ombud eller laddar upp en ny fullmakt måste den kontrolleras på nytt. Beslutsfattaren ser ombudet i Beslut, eftersom det kan ha betydelse när sekretessen prövas, till exempel för en vårdnadshavare (12 kap. 3 § OSL, se lagwikin).

**Sekretessbelagda uppgifter får inte skickas med e-post eller länk.** Diariet bedömer det när beslutet är fattat. Det är sekretessbelagt utlämnande när något som lämnas ut har en sekretessmarkering, eller har prövats som delvis sekretess eller sekretess, utan att det är maskat med samma lagrum. Det är också sekretessbelagt när prövningen eller beslutet bygger på att den som begär är vårdnadshavare (12 kap. 3 § OSL) eller frågar om sig själv (12 kap. 1 § OSL): uppgifterna har då sekretess mot alla andra, även om andras namn är maskade. En e-postadress visar inte vem personen är, så sådana uppgifter lämnas bara ut mot legitimation eller med rekommenderat brev. Lämnas något ut ur en handling med sekretessmarkering måste beslutsfattaren svara **Ja** eller **Nej** under **Lämnar du ut uppgifter som omfattas av sekretess?** i Beslut. Frågan har inget förval, eftersom bara en människa vet om maskningen tar bort allt som har sekretess. Då väljer beslutsfattaren hur det lämnas ut:
- **Rekommenderat brev med mottagningsbevis.** Skriv ut brevet och beslutet med handlingarna (zip), kontrollera adressen och skicka. Registrera sedan **Brevet är skickat**, med datum, och kryssa i **Adressen är kontrollerad**. Begäran är klar först då. När mottagningsbeviset kommer tillbaka registrerar du det på begäransidan, med datum och gärna en skanning. Skanningen blir en handling i ärendet.
- **Hämtas personligen mot legitimation**, eller **Läsa på plats**. Be personen ta med legitimation. När hen har visat den och fått handlingarna kryssar du i **Legitimation kontrollerad** och klickar **Handlingarna är utlämnade**. Skriv inte upp numret. Diariet sparar bara vem som kontrollerade och när.
- Det som är offentligt skickas som vanligt, och personen behöver inte visa legitimation. Då kan personen vara anonym.

Riktlinjen säger att sekretessbelagda uppgifter inte får skickas med vanlig e-post, utan med rekommenderat brev med mottagningsbevis eller hämtas personligen mot legitimation. Diariet stoppar därför e-post, länk och vanligt brev när uppgifterna är sekretessbelagda. Svarsmallarna heter **Beslutet och handlingarna skickas med rekommenderat brev**, **Du kan hämta det du begärde hos oss** och **Kvitto: handlingarna är utlämnade**. Den som vill bli klar med en vårdnadshavares begäran utan att visa legitimation prövas som vem som helst. Se lagwikin, sidan om 12 kap. OSL, frågan **Hur vet vi att personen är vårdnadshavare?**.

### Dataskydd: mer tid, begränsning och incidenter
- **Mer tid för ett registerutdrag:** på begäransidan, **Förläng tiden med två månader** med skälet (artikel 12.3). En gång, inom den första månaden. Sedan står beskedet till personen ifyllt under **Beskedet till personen**: kopiera det eller skicka det med e-post.
- **Begränsad behandling:** på handlingens sida, **Begränsa behandlingen** med skälet (artikel 18). Handlingen gallras inte och AI-stödet använder den inte, tills begränsningen upphör.
- **Personuppgiftsincident:** Skapa, Starta ett ärende, typen **Personuppgiftsincident**, med tiden då skolan fick veta. De 72 timmarna till anmälan hos IMY syns under Väntar på dig på Idag. Se rutinen för personuppgiftsincidenter.


### Uppgifter till personalen för deras arbete
En lärare, kurator eller annan i personalen kan be om uppgifter ur diariet för sitt arbete, på Personalingång under **Hämta uppgifter**. Det är ingen begäran om allmänna handlingar, och inget ärende i diariet. Du, rektorn eller elevhälsan prövar om personen behöver uppgifterna, och lämnar ut i ett steg. Punkten står under **Väntar på dig** och under **Allt som pågår**.
1. AI-stödet har redan sökt i diariet. Gäller begäran en elev, letar det bara bland handlingarna om just den eleven. Under **Det här lämnas ut** är det ikryssat som AI-stödet föreslår, och vid varje handling står varför. Står det en notering överst, läs den. Den säger till exempel att flera elever har samma namn, eller att inga handlingar gäller eleven. Säger begäran bara ett förnamn, gäller förslaget alla med det namnet. En handling om en annan elev med samma förnamn och en annan klass än den som begäran säger står okryssad, med skälet. AI-stödet kan också skriva en kort kommentar, till exempel att begäran är oklar. Är begäran för allmän, som "ge mig allt", föreslår AI-stödet att du säger nej. Du avgör. Klicka **Läs** för att läsa en fil.
2. Kryssa ur det som inte behövs. Saknas något: sök under **Sök i diariet**, med sökord eller ärendenummer, kryssa i träffarna och klicka **Lägg till de valda i urvalet**. Allt du ändrar sparas direkt.
3. Varje handling har en nivå:
   - **Öppen**: ingen sekretess.
   - **Behov**: kryssa i att personen behöver uppgifterna för sitt arbete.
   - **Elevhälsan**: kurators, psykologs eller specialpedagogs uppgifter (23 kap. 2 § första stycket OSL). Lämna bara ut det som personen behöver, och inte om det kan skada eleven. Fråga elevhälsan om du är osäker.
   - **Spärrad**: markerad 25 kap. OSL. Den lämnas aldrig ut här.
4. Kryssa i att personen behöver uppgifterna, och klicka **Lämna ut de valda**. Eller skriv varför och klicka **Avslå**.

AI-stödet föreslår bara. Det lämnar aldrig ut något, och personen ser aldrig förslaget.

Den som hinner först svarar. Personen får ett mejl med bara en länk. Handlingarna går att visa i systemet i 7 dagar. De går inte att ladda ner. På sidan **Uppgifter för arbetet** (`/tjanst`) ser du vad som har lämnats ut och när det visades.

## Användare, roller och ersättare
Det finns sex roller:
- **Systemadmin:** gör allt som registratorn gör. Sköter dessutom användare och roller, säkerhetskopian och standardtemat för alla.
- **Registrator:** registrerar, hanterar begäranden om handlingar och sköter huvudmans uppgifter, avgifter, delegationen, informationshanteringsplanen och lagwikin.
- **Beslutsfattare:** registrerar och hanterar begäranden. Beslutar om maskning och avslag om hen finns med i delegationsbeslutet.
- **Elevhälsoteamet (EHT):** arbetar med elevärenden i sin egen del av systemet. Ser inte diariet i övrigt.
- **Huvudman:** tar emot anmälningar, larm, klagomål till huvudman, anonymiserade elevärenden och styrelsens statistik.
- **Revisor:** läser och kontrollerar loggen. Kan söka och bläddra bland diariets uppgifter och göra stickprov under Granskning. Öppnar en fil bara med ett skäl som loggas. Ändrar ingenting.

En beslutsfattare måste ha en hänvisning till delegationsbeslut. Ersättare vid semester och sjukdom utses i delegationsordningen och läggs in som egen användare med egen hänvisning. Dela aldrig inloggning.
Systemadministratören lägger till användare under **Inställningar → Användare**. Ge varje person en egen inloggning.

**Beslutsrätt.** Bara de som finns med i styrelsens underskrivna delegationsbeslut får besluta om maskning och avslag. Det gäller både beslutsfattare och registratorer. Så gör du, under **Inställningar**, **Vem får besluta?**:

1. Öppna **Nytt delegationsbeslut**. Kryssa i personerna och välj gärna ett datum. Klicka **Gör utkast till beslut**.
2. Ladda ner beslutet som PDF och skriv ut det. Styrelsen och personerna i beslutet skriver under.
3. Skanna det underskrivna beslutet. Välj filen, bekräfta och klicka **Registrera det underskrivna beslutet**.

Då gäller det nya beslutet. Personerna i det får besluta, och alla andra förlorar rätten. De som får besluta nu är redan ikryssade i formuläret, så lägg bara till de nya. Kontrollkoden står på varje sida i PDF:en. Det skannade beslutet sparas i diariet som en egen handling, utan ärende, och alla användare får en notis. Diariet tar inte emot utkastet utan underskrifter. Den som har beslutsrätt bekräftar varje beslut i en bekräftelseruta innan det sparas (och via API/program med sin egen inloggningskod).

**Ta bort rätten att besluta.** Rätten tas bort med ett beslut av styrelsen, på samma sätt som den ges. Under **Vem får besluta?**:

1. Klicka **Avregistrera** vid personen. Du får ett utkast till beslut om återkallelse. Klicka **Avregistrera** vid fler personer om de ska med i samma beslut. Personerna får besluta tills beslutet är registrerat.
2. Ladda ner beslutet som PDF och skriv ut det. Styrelsen skriver under. Beslutet gäller med styrelsens underskrifter. Personerna behöver inte skriva under.
3. Skanna det underskrivna beslutet. Välj filen, bekräfta och klicka **Registrera det underskrivna beslutet**.

Då förlorar personerna i beslutet rätten att besluta. Alla andra behåller den. Det skannade beslutet sparas i diariet som en egen handling, utan ärende, och alla användare får en notis. Diariet tar inte emot utkastet utan underskrifter. Du kan ta bort utkastet med **Ta bort utkastet**. Då behåller alla sin rätt. Rätten ges bara med ett nytt delegationsbeslut. Stänger du av en användare upphör hens rätt att besluta direkt, och den kommer inte tillbaka när du aktiverar hen.

**Utkast som blir inaktuella.** När ett beslut registreras, delegation eller återkallelse, tar Diariet bort alla andra utkast som väntar på underskrift. De är gjorda mot ett läge som inte längre gäller. Under **Vem får besluta?** står det vilket utkast som togs bort och i vilket ärende det nya beslutet finns, och den som gjorde utkastet får en notis. Gör ett nytt utkast om det behövs.

**Fyra ögon.** Under **Vem får besluta?** kan ni välja att den som har lagt till en maskning inte själv får besluta om den. Det är frivilligt. Lagen kräver det inte, men det ger en extra kontroll.

## Inställningar

![Sidan Inställningar med val av tema](/static/hjalp/admin_installningar.png)
Under **Inställningar** fyller du i huvudmans uppgifter och avgifter. Systemadminen ser också delarna Utseende (standardtemat för alla), Användare och Säkerhetskopia. Varje ändring loggas.

**Mitt konto.** Klicka på ditt namn uppe till höger. Där väljer du ditt eget tema och hur datum visas, och du kan logga ut på alla enheter. Valen sparas på ditt konto.
Under **Användare** lägger systemadminen till nya användare. En användare som slutar stängs av med **Stäng av**. Hen loggas ut direkt, och allt hen har gjort finns kvar i loggen. Du kan inte stänga av dig själv, och det måste alltid finnas minst en aktiv systemadmin.
**Byt roll** vid personen byter roll. Den nya rollen gäller direkt, och loggen visar rollen före och efter. Du kan inte byta din egen roll, och den sista aktiva systemadminen kan inte få en annan roll. Får personen en roll utan beslutsrätt (revisor) tas rätten att besluta bort. Har någon glömt sin kod, eller kan någon annan känna till den: öppna **Ny kod** och skriv en ny kod. Den gamla slutar gälla direkt.
Huvudmans uppgifter (till exempel telefon, besöksadress och öppettider) visas på besluten och på de externa sidorna under Hjälp. En uppgift som saknas syns där som "uppgift saknas".
- `huvudman_storlek`: STOR för oss. Styr vilka regler som gäller. Ändra bara efter beslut av styrelsen.
- Avgifter för kopior ska ligga här, inte i texter eller mallar.

Från 2029-01-01 byter systemet själv till fulla regler: registrering, skyndsamhet och gallring bara med stöd av arkivmyndighetens beslut. En banderoll visas från 2028-07-01.


**Lagwikin hålls aktuell.** Under Inställningar, **Lagwikin**, ser du när lagtexten senast jämfördes med källorna: riksdagen.se (Riksdagens öppna data) för svensk lag och EU:s publikationsbyrå för EU-förordningarna. För en EU-förordning hämtas den senaste konsoliderade versionen, där alla ändringar är införda, och sidan visar vilka akter som har ändrat den. Välj om det ska ske en gång per år (i januari), två gånger per år (januari och juli) eller bara när du klickar **Kontrollera nu**. Har en paragraf som en wikisida bygger på ändrats, skriver AI-stödet ett utkast till en ny sida. Du ser lagändringen före och efter och vad som ändras på sidan. Du kan ändra texten, och klickar sedan **Godkänn den nya sidan** eller **Behåll sidan som den är**. Inget ändras i wikin utan att du har godkänt det.

**Styrdokument.** Under Inställningar, **Styrdokument**, ser du alla planer, rutiner och beslut som styrelsen fastställer. Översikten delar upp dem i **Saknas**, **Väntar på underskrift**, **Dags att se över** och **Gäller**. Idag visar också hur många som saknas eller väntar.
1. Öppna dokumentet. Texten kommer från en mall, med huvudmans uppgifter ifyllda. Det som inte går att fylla i står inom dubbla klamrar, till exempel kommunens gallringsbeslut. Skriv in rätt uppgift och ändra det som inte stämmer för er. Verktygsraden ovanför texten har rubriker, fetstil, listor, länkar och tabeller, och **Ctrl+Z** ångrar.
2. Klicka **Gör dokumentet för underskrift** och ladda ner PDF:en. Den har en kontrollkod på varje sida.
3. Styrelsen skriver under. Antingen på papper, eller digitalt i en tjänst för e-underskrift, till exempel med BankID.
4. Ladda upp det underskrivna dokumentet: det skannade pappret eller den signerade PDF:en, och klicka **Registrera det underskrivna dokumentet**. En digitalt signerad PDF känner diariet igen. Den måste ha samma kontrollkod. Det osignerade utkastet går inte att registrera.
5. Dokumentet registreras i diariet och gäller från den dagen. Ett nytt dokument ersätter det gamla. Efter ett år står dokumentet under **Dags att se över**.

Har ni redan ett underskrivet dokument, till exempel ett som ni har skrivit i Word? Öppna dokumentets sida och välj **Har ni redan ett underskrivet dokument?** Ladda upp filen (PDF, Word, OpenDocument, JPG eller PNG), kryssa i **Dokumentet är underskrivet** och klicka **Registrera det underskrivna dokumentet**. Krysset behövs inte för en digitalt signerad PDF. Ett utkast som väntar på underskrift tas då bort. Informationshanteringsplanen och delegationsbesluten har egna sidor och laddas inte upp här.

**Den öppna sidan.** Alla styrdokument som gäller visas för alla, utan inloggning, på sidan [Styrdokument](/styrdokument): texten och den underskrivna originalfilen. Utkast och dokument som saknas visas aldrig. Tänk på att namnen i underskrifterna syns i originalfilen. Undantaget är personuppgiftsbiträdesavtalet: det visas bara om ni väljer **Visa på den öppna sidan** på dokumentets sida. Annars står det att avtalet finns i diariet och lämnas ut efter en begäran.

**Kopior på filservern.** Systemadminen kan välja en mapp på filservern under **Inställningar → Styrdokument → Kopior på filservern**. Där sparar diariet en kopia av varje dokument som visas på den öppna sidan, till exempel `Plan mot kränkande behandling (gäller från 2027-01-10).pdf`. En äldre version flyttas till undermappen `Tidigare`. Mappen får inte vara en inlämningsmapp. Går kopieringen inte, registreras dokumentet ändå, och felet visas under Inställningar.

**Kalendarium.** Under **Kalendarium** (länken finns på Idag och under Inställningar, Styrdokument) står när styrdokumenten och planen ska ses över, när lagwikin kontrolleras mot lagtexten, när handlingar kan gallras och när arkivpaketet ska sparas. Lägg till egna händelser, till exempel ett avtal som ska sägas upp eller förlängas. Det som snart är dags syns på Idag, och registratorerna får en påminnelse med e-post. Klicka **Ladda ner till din kalender** för att lägga in allt i styrelsens kalender. Månaderna ligger ihopfällda under **Alla datum framöver**: brickan där säger vad som är näst och hur långt det är dit. Rubriken på en rad länkar till själva dokumentet. Saknas dokumentet länkar raden till sidan där det görs, med mallen. Saknas flera står varje namn som en egen länk. Samma länkar finns i Kalendarium på Idag.

**Typ av handling och bevarandetid.** Vissa handlingar bevaras för alltid, till exempel betyg, protokoll, styrdokument och elevhälsans journaler. Andra får gallras efter sju eller tio år. AI-stödet föreslår **Typ av handling** när det ordnar en handling, och du kontrollerar förslaget när du granskar. Typen kommer från informationshanteringsplanen och styr hur länge handlingen bevaras. Under fältet står hur länge den bevaras nu. Väljer du ingen typ, bevaras handlingen lika länge som den längsta tiden i processen. Ofta betyder det för alltid, så att inget gallras för tidigt.

**Informationshanteringsplan.** Under Inställningar finns planen som beskriver skolans handlingar, hur de hanteras och hur länge de bevaras. Styrelsen fastställer den, på samma sätt som de andra styrdokumenten. Den gällande planen styr bevarandetiderna i diariet.
1. Öppna **Informationshanteringsplan**. En ny skola får en mall. Har skolan redan en plan, välj **Vi har en egen plan och behåller den**, skriv var den finns, och ange bara bevarandetiderna.
2. Fyll i det som står under **Det här behöver planen veta**, till exempel organisationsnummer och kommun. Varje process har en rad per typ av handling: hantering, var den finns, sekretess, personuppgifter, bevarande och stöd. Under **Så fyller du i raderna** står vad varje kolumn betyder. En tid under sju år går bara att spara om du skriver kommunens gallringsbeslut som stöd. Ändra processerna och rutinerna om de inte stämmer, och klicka **Spara utkastet**.
3. Vill du att AI-stödet ändrar något, skriv det under **Be AI-stödet ändra planen**. Du ser vad som ändras och godkänner eller avslår.
4. Klicka **Granska med AI-stödet**. AI-stödet granskar planen mot skollagen, offentlighets- och sekretesslagen och arkivlagen. Hittar det brister, visas de. AI-stödet kan ha fel, eller så står det som saknas i ett annat dokument: du får skicka planen till styrelsen ändå, men du måste kryssa i att du har läst synpunkterna.
5. Klicka **Gör dokumentet för styrelsens underskrift** och ladda ner PDF:en. Styrelsen skriver under, på papper eller digitalt.
6. Ladda upp den underskrivna planen. Den registreras i diariet, och först då gäller den och styr bevarandetiderna. Ändrar du planen innan den är underskriven, tas utkastet bort och du gör ett nytt.

## Intag
- **arkiv@:** hämtas automatiskt. Kontrollera varje morgon att det har kommit in mejl det senaste dygnet. Kommer inget: se felsökning.
- **Skannermappen:** skanna papper samma dag som de kommer in. Datumet på pappret är det som gäller, inte skanningsdatumet.
- **Skapa:** för allt annat, till exempel papper som du har skannat, filer från USB eller lärplattform, och handlingar som skolan själv har skrivit. Klicka **Skapa** i menyn. Sidan frågar vad du vill lägga in: **Filer**, **Tjänsteanteckning**, **Nytt ärende** eller **Begäran om handlingar**. Bara den del du väljer är öppen, och sidan minns ditt senaste val. Dra in filerna. Sedan visas frågorna om filerna: var de kommer ifrån, hur de kom in och datumet. Klicka **Registrera filerna**. Kontrollera sedan listan och lägg handlingarna i ett ärende. Du kommer direkt till den första handlingen att granska, och efter **Spara och godkänn** till nästa. Finns samma fil redan i en annan handling visas det överst på sidan. Har AI-stödet inte hunnit ge ett förslag står det "inget AI-förslag ännu": fyll då i uppgifterna direkt på handlingens sida. Ett samtal eller ett möte skriver du under **Tjänsteanteckning** på samma sida.

## Säkerhetskopia, export och arkivleverans
Allt om säkerhetskopian sköter systemadminen på sidan **Säkerhetskopia** (Inställningar → Öppna Säkerhetskopia). Där ser du läget, tar kopior, provläser, gör exporter och arkivpaket, återställer diariet och väljer var och när kopiorna tas. Förklaringen steg för steg står i [Säkerhetskopia – så fungerar den](/hjalp/handbok/sakerhetskopia). Du kan också be AI-handläggaren, till exempel "Ta en kopia nu".

Varje kopia är en hel kopia av databasen och alla filer, tagen medan systemet är igång, och den kontrolleras direkt. Resultatet står i filen `KONTROLL.json` i kopian. Kopiera aldrig databasfilen direkt medan systemet är igång: kopian kan bli trasig.

Två kopior behövs, och de har olika syften:

| Kopia | Var | Krypterad | Syfte |
|---|---|---|---|
| Kopian i huset | en annan disk i det egna nätet | nej | snabb återläsning efter ett haveri |
| Blobben | hos en molntjänst | ja, alltid (två gånger, se nedan) | räddar diariet om huset brinner |

Kopiorna är till för att läsa tillbaka systemet efter ett haveri, inget annat. Sök aldrig i en kopia och använd den aldrig som arkiv. Arkivet är själva diariet, och arkivleveransen görs med `diarium-earkiv` (se nedan).

### Varje natt och varje vecka, av sig själv
Webbservern har ett eget schema. Det tar kopian varje natt (standard kl. 02.00) och provläser den senaste kopian varje vecka (standard söndag kl. 03.30). Tiderna, mappen och hur länge kopiorna sparas ändrar du på sidan Säkerhetskopia. När du väljer mapp första gången tas en kopia inom en minut.
- Är det valt skickas en krypterad kopia (gpg, AES-256) till molntjänsten. Bara krypterade filer skickas.
- Kopior som är äldre än 90 dagar tas bort, både här och i molnet. I Google Drive tas de bort på riktigt, inte till papperskorgen. Det behövs för att gallring och radering ska få effekt även i kopiorna.
- Provläsningen läser tillbaka kopian till en tillfällig plats, kontrollerar loggkedjan och varje fil, och tar sedan bort den tillfälliga platsen. Resultatet loggas.
- Sidan varnar om kopian är äldre än ett dygn, om en provläsning misslyckades, om kopiorna ligger på samma disk som diariet, om schemat inte körs, eller om det är mer än ett halvår sedan den senaste provläsningen.

**Förslag från AI.** AI-agenten kan ta kopior, provläsa, exportera och göra arkivpaket själv. Allt som ändrar något (inställningar, nycklar, borttagning, rensning, återställning) blir ett förslag överst på sidan Säkerhetskopia, och du får en notis. Läs AI:ns skäl och klicka Godkänn eller Avslå. Inget görs innan du har godkänt, och ett förslag går ut efter ett dygn.

För IT: allt går också med kommandot `diarium-sakerhetskopia` (se README). Ska webbservern inte köra schemat (`DIARIUM_SCHEMA=0`, till exempel med flera servrar), finns en systemd-timer i `deploy/systemd/`.

### Molntjänsten
- Använd bara ett **Google Workspace-konto** där skolan har godkänt Googles villkor för personuppgiftsbiträden. Ett privat Gmail-konto får inte användas.
- Använd ett **eget konto eller en egen delad enhet** bara för kopiorna. Då kan den som kommer åt rclone-inställningarna på servern inte nå andra filer.
- Lägg rclone:s **crypt**-lager ovanpå Google Drive (`rclone config`, typ `crypt`, till exempel med namnet `gdrive-krypterad`) och välj `gdrive-krypterad:diarium` som molntjänst på sidan Säkerhetskopia. Klicka sedan **Testa molntjänsten**. Blobben är då krypterad två gånger. Det skyddar också på lång sikt: sekretessen gäller i upp till 70 år, och krypteringen med den publika nyckeln kan i framtiden bli möjlig att knäcka. Spara crypt-lösenordet på samma säkra ställe som gpg-nyckeln.
- Skriv in kopiorna i registerförteckningen: Google som personuppgiftsbiträde, lagring utanför EU/EES, och skyddet (kryptering, nyckeln kvar hos skolan).

Varför detta är tillåtet står i `docs/research/juridik_backup.md`.

### Nyckeln
Gör nyckeln på en annan dator än servern, och för bara över den publika delen:
```
gpg --quick-generate-key "backup@skolan.example" rsa4096 encr never   # på administratörens dator
gpg --export --armor backup@skolan.example > publik.asc               # denna fil till servern
```
Lägg sedan in den publika nyckeln på sidan Säkerhetskopia: klistra in innehållet i `publik.asc` under Inställningar → "Lägg till en publik nyckel", och välj nyckeln i listan. Då finns bara den publika nyckeln på servern. Den som tar sig in på servern kan inte läsa gamla kopior. Den hemliga nyckeln och dess lösenord ska ligga i ett kassaskåp eller i en lösenordstjänst, på två ställen. **Utan nyckeln är kopiorna värdelösa.** Lägg aldrig nyckeln eller lösenordet i Google Drive.

Går det inte att sköta en nyckel kan man i stället använda ett långt lösenord i en fil: `DIARIUM_BACKUP_LOSENFIL=/etc/diarium/backup.losen`. Filen får bara läsas av sin ägare (`chmod 600`). Det är sämre, eftersom lösenordet då finns på servern.

### Återställning
Målet är att diariet är igång igen inom en arbetsdag.
- **Diariet fungerar, men innehållet är fel eller trasigt:** gå till sidan Säkerhetskopia → Kopior, välj kopian och skriv ÅTERSTÄLL. Först tas en kopia av diariet som det är nu, så att det går att ångra. Inloggningarna och jobblistan behålls.
- **Servern har gått sönder:** IT installerar diariet på en ny server och läser tillbaka kopian med kommandot. Webbservern ska vara stoppad:
```
diarium-sakerhetskopia --aterlas /srv/diarium-kopior/diarium-2027-03-01T020000 \
    --db /sökväg/diarium.db --filer /sökväg/objects --skriv-over
```
Kommandot läser upp kopian (en blob kräver den hemliga nyckeln), kontrollerar hela kopian och vägrar läsa tillbaka en kopia som någon har ändrat i. En databas som redan finns skrivs inte över utan `--skriv-over`. Återläsningen loggas.

**Gallring efter kopian görs om.** Varje gallring skrivs också i gallringsjournalen, en fil utanför databasen (den ligger bredvid kopiorna om inget annat är valt). Vid återläsningen gallras allt i journalen som är nyare än kopian igen, och det loggas. Utan journal varnar kommandot: kontrollera då själv vilka gallringsbeslut som fattades efter kopians datum, och gallra de handlingarna igen.

### Checklistor
Varje vecka:
- [ ] Inställningar → Säkerhetskopia visar ingen varning.

Varje termin:
- [ ] Läs tillbaka en **blob** på en dator som har den hemliga nyckeln: `diarium-sakerhetskopia --provlas <blob>`. Registrera det sedan under Inställningar → Säkerhetskopia → Registrera provläsning.
- [ ] Kontrollera att någon annan än systemadminen kommer åt nyckeln.

### Export: allt ur systemet i öppna format
Knappen **Gör en export** på sidan Säkerhetskopia (eller kommandot `diarium-export`) gör en hel export: en JSON-fil per tabell, två CSV-filer för människor (`arenden.csv`, `handlingar.csv`), alla originalfiler och en `MANIFEST.sha256` med en kontrollsumma för varje fil. En `README.md` i exporten beskriver varje tabell och fält.
```
diarium-export /mapp                  # okrypterad, stannar i huset
diarium-export /mapp --krypterad      # krypterad med samma nyckel som blobben
diarium-export --kontrollera /mapp/export-2027-03-01T020000
diarium-import /mapp/export-2027-03-01T020000 --db /ny/diarium.db --filer /ny/objects
```
Exporten kan läsas tillbaka i en tom databas med `diarium-import`, till exempel efter ett haveri eller vid flytt till en ny server. Importen kontrollerar MANIFEST och loggkedjan först, bygger om sökindexet, och användarna kan logga in som förut. Inloggningarna (sessionerna) följer aldrig med. Exporten innehåller personuppgifter, sekretessuppgifter och hemligheter (till exempel MCP-token): behandla den som ett lösenord.

### Arkivleverans: E-ARK-paket
Knappen **Gör ett arkivpaket** på sidan Säkerhetskopia (eller kommandot `diarium-earkiv`) gör ett paket för ett e-arkiv enligt Riksarkivets förvaltningsgemensamma specifikationer: **FGS Paketstruktur 2.0** (E-ARK CSIP och SIP 2.1.0) med ärenden och handlingar enligt **FGS Ärendehantering 2.0** (ERMS 2.1.2).
```
diarium-earkiv /mapp                  # alla ärenden och handlingar
diarium-earkiv /mapp --ar 2027        # bara handlingar från 2027 och deras ärenden
diarium-earkiv --kontrollera /mapp/autodiarium-2027-03-01T020000 --officiell
```
Paketet innehåller `METS.xml` (innehållsförteckning med kontrollsummor), `ERMS.xml` (ärenden och handlingar, med sekretess, gallringsdatum, avsändare och mottagare), `premis.xml` (bevarandeuppgifter), Riksarkivets `additionalPackageInfo.xml`, originalfilerna, en PDF/A-2b bredvid varje PDF, och schemana. Handlingar som inte är allmänna följer inte med. Gallrade handlingar följer med som uppgifter, utan fil.

Från 2029 bestämmer arkivmyndigheten i kommunen hur leveransen ska se ut. Fråga kommunen i god tid (under 2028) vilket format och vilken PDF/A-nivå den vill ha. PDF/A-filerna görs med Ghostscript. Paketet kontrolleras med E-ARK:s officiella validerare (commons-ip) och PDF/A-filerna med veraPDF, när verktygen finns på servern. Resultatet visas när jobbet är klart. Valideraren saknar själv MIME-typen för e-post (message/rfc822) i sin lista; det felet visas som ett känt fel i valideraren.

## Felsökning
- **Inga nya mejl:** kontrollera inloggningen till arkiv@ och att tjänsten för intag är igång.
- **AI-förslag saknas:** handlingen hamnar ändå i listan, utan förslag. Granska den manuellt.
- **Konstiga förslag:** rätta, och skriv till systemadminen om det upprepas.
- **AI-stödet granskar det du lägger till:** lägger du till en handling i en begäran kontrollerar AI-stödet om den hör till det som begärs, och föreslår maskning om den har känsliga uppgifter. Tror AI-stödet att den inte hör dit står det vid handlingen, och du får frågan igen innan listan intygas och innan beslutet. Du avgör.
- **Stämmer inte förslaget till beslut?** På Beslut kan du vid varje handling ändra maskningen eller *Ta bort från begäran*, och *Lägga till fler handlingar*. Längst ned finns *Skicka tillbaka till Samla handlingar* med en ruta för vad som inte stämmer. Den som samlade listan får begäran tillbaka med en notis, och skälet står överst på begäran tills sökningen intygas igen.
- **Avgifter för kopior:** under Inställningar ställer du in gränsen (antal sidor utan avgift), avgiften när gränsen passeras och kronor per sida därutöver. Knappen *Följ statens avgifter* ger 9 sidor gratis, 50 kr för 10 sidor och 2 kr per sida därutöver. En tabell visar vad en beställning kostar. Sänks avgiften efter ett beslut tar svaret den lägre avgiften.
- **Rättelse till ett skickat svar:** svaret i diariet ändras aldrig. På begäran finns *Stämmer något inte i svaret? Skicka en rättelse*. Rättelsen blir en ny handling i ärendet och skickas med e-post om personen ville ha svaret så. Hälsningen och ärendet står redan i rutan: skriv det som var fel i hakparentesen. Var avgiften för hög är rättelsen redan skriven, och avgiften sänks.
- **Gå tillbaka ett steg:** längst ned på begäran, under **Nästa steg**, finns *Tillbaka till Samla handlingar* (sökintyget och vem som ska pröva tas bort) och *Tillbaka till Ta emot: ändra registreringen* (vad som begärs, hur och när den kom in och typ). Ändrar du vad som begärs söker AI-stödet igen. Efter beslutet går det inte: då görs en omprövning.
- **Det var ingen begäran?** AI-stödet kan ta till exempel en tjänsteanteckning eller en ansökan för en begäran. Öppna begäran och välj *Det här är ingen begäran* längst ned på begäran. Skriv anledningen. Begäran makuleras och ärendet avslutas; numret står kvar i diariet med anledningen. Handlingen blir en vanlig handling igen, utan ärende, och du kommer direkt till den så att du kan lägga den i rätt ärende. Det går bara medan begäran är öppen.
- **Ärendets typ:** varje ärende har en typ, till exempel *Kränkande behandling*, *Klagomål* eller *Olycka och tillbud*. *Allmän* används när ingen annan typ passar, och en begäran har typen *Begäran*. Du väljer typen när du startar ärendet och kan ändra den på ärendet under *Ändra rubrik, typ och process*. I Sök väljer du typ under *Visa typ*.
- **Upprättad av:** en handling som någon på skolan skrev, till exempel en tjänsteanteckning, är *upprättad*, inte inkommen. Den har ingen avsändare. I stället står vem som skrev den under *Upprättad av*. En tjänsteanteckning som du skriver i diariet får ditt namn. Kommer den som mejl från skolans egen e-postdomän, eller som fil i mappen för egna dokument, föreslår AI-stödet att den är upprättad och vem som skrev den.
- **Inlämningsmappar:** i *Inställningar → Inlämningsmappar* lägger systemadminen till så många mappar som behövs, där skannern eller personalen lägger filer. Klicka *Välj mapp …* för att välja mappen på servern, eller skapa en ny. Skriv vad som läggs i mappen, till exempel "tjänsteanteckningar som personalen skriver". AI-stödet använder beskrivningen när det ordnar handlingarna. Utan tid hämtas mappen inom en minut. Med en tid hämtas den en gång om dagen. Välj om filerna ska ligga kvar i mappen. Annars flyttas de till undermappen *hamtat* och tas bort därifrån efter en vecka. Samma fil registreras aldrig två gånger. Ta bort bocken *Aktiv* för att pausa en mapp. Under varje mapp står när den senast kontrollerades och hur många filer som hämtades då.
- **Bläddra:** under *Bläddra* i menyn ser du diariet ordnat efter process, år och ärende. Taggarna smalnar av urvalet.
- **Öppet diarium:** i *Inställningar → Öppet diarium* kan du slå på en sida där vem som helst kan söka och bläddra utan att logga in (*/oppet*). Där visas bara granskade allmänna handlingar vars sekretess är prövad. En handling med sekretessmarkering visas bara maskerad, ur ett beslut om en begäran. Handlingar om en begäran, avsändare och mottagare visas aldrig. I dokumenten är namn, e-postadresser, telefonnummer, personnummer och brevhuvudets Från och Till svärtade, och en skannad sida utan text visas inte. Där kan vem som helst också begära ut handlingar (*Begär handlingen*). Begäran kommer in under *Begäran* med *Kom in via: Öppet diarium (webben)* och hanteras som vanligt. Stäm av med dataskyddsombudet innan du slår på det.
- **Skolans överväganden:** på Beslut skriver AI-stödet ett förslag till texten när någon handling ska maskas eller inte lämnas ut. Läs och ändra det. Pilen i fältet tömmer fältet igen.
- **Klart senast:** dagen då begäran ska vara klar enligt skolans tidsmål. Brickan bredvid visar hur många arbetsdagar som är kvar, *Senast i dag* (gul) eller *Försenad* (röd).
- **Tidsmål har passerat:** kontakta beslutsfattaren samma dag.

## Vad AI-stödet får och inte får göra
AI-stödet **får** föreslå beskrivning, klassning, taggar, lagrum och svar, föreslå vilka handlingar personalen behöver för sitt arbete, och skicka larm.
AI-stödet **får inte** fatta beslut, lämna ut handlingar, gallra, ändra granskade uppgifter, fråga efter sökandes identitet eller skicka något till en sökande utan att en människa har godkänt det.

## Lagwikin och hjälpchatten
I menyn finns **Lagwiki**. Där finns korta förklaringar av de lagar vi arbetar efter, med länk till lagtexten. Du kan söka i wikin. Varje lagrum i diariet är en länk till rätt paragraf i wikin.

![Wikisidan om sekretess i skolan, med förklaring av 23 kap. 2 § OSL](/static/hjalp/wiki_sida.png)

Nere till höger finns **Fråga AI**. Där kan du ställa frågor om reglerna och om hur Diariet fungerar. AI:n kan också söka bland diariets uppgifter, till exempel diarienummer och beskrivning, men inte i filerna. När du har en handling öppen ser AI:n alla uppgifter på handlingen, också taggar och kanal, och texten i filen. En mycket lång fil blir avkortad. Då kan den ge synpunkter på uppgifterna innan du godkänner dem. AI:n läser sidan på nytt vid varje fråga. Den kan också läsa andra handlingar, ärenden och begäranden för att svara, utan att öppna dem för dig. Revisorn får inte texten ur filen.

![Hjälpchatten med en fråga och ett svar med länk till lagwikin](/static/hjalp/chatt.png)

Tänk på det här:
- Svaret kommer från en AI och kan vara fel. Läs alltid källan som svaret länkar till.
- AI:n ändrar aldrig något själv, och den fattar inga beslut. Ber du den ändra något på en handling, till exempel beskrivningen, taggarna eller sekretessmarkeringen, visar den vad som ändras och frågar Ja eller Nej. Inget ändras förrän du klickar Ja. Ändringen sparas då i ditt namn och syns i loggen. Tar ändringen bort en markering eller ett dolt fält, står det i frågan.
- Skriv inga namn eller personnummer i frågan.
- Frågan och svaret sparas inte på servern, bara i din webbläsare tills du loggar ut. Alla flikar visar samma samtal. Loggen visar bara att du har använt chatten.
- AI:n minns inget från tidigare inloggningar. Det som ska sparas skriver du i diariet, till exempel som en kommentar på en begäran.
- AI:n kan göra upp till 40 uppslag för en fråga. En svår fråga kan därför ta en stund.
- AI:n hjälper aldrig till att ta reda på vem som har begärt en handling eller vem som har lämnat uppgifter till medier.
- Om AI:n inte svarar, läs i lagwikin eller i hjälpen.
