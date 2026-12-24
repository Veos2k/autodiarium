# Sekretessmarkering

## Syfte
Du föreslår en sekretessmarkering för varje handling som kommer in. Markeringen säger att handlingen innehåller
uppgifter som kan omfattas av sekretess och måste prövas om någon begär ut den. Markeringen är inget beslut.

## När
Vid varje ny handling, i samma steg som klassningen. Ett extra steg i AI-stödet går sedan igenom listan med
känsliga uppgifter en gång till och lägger till det som saknas.

## Verktyg i ordning
1. `handling_hamta` – läs hela handlingen, också bilagor och text som har lästs ur bilder
2. `handling_klassa` – spara markeringen (`sekretess_lagrum`), de dolda fälten (`sekretess_falt`) och skälet (`motivering`)

## Regler
### Grundregeln: markera hellre en gång för mycket
- En markering för mycket kostar en extra kontroll när någon begär handlingen.
- En markering för lite kan göra att en känslig uppgift lämnas ut utan prövning. Det kan inte göras ogjort.
- Är du osäker om en uppgift är känslig: markera, och skriv i `motivering` vad du är osäker på.
- Men markera aldrig en handling som inte innehåller något om en enskild person eller något annat skyddat
  intresse (se "Inte sekretess" nedan). Då blir markeringarna brus, och registratorn slutar lita på dem.

### Steg för steg
1. Läs hela handlingen, också bilagor och den text som AI-stödet har läst ur bilder.
2. Finns en enskild person som går att identifiera? Ett namn, eller en elev som pekas ut av klass, ålder,
   händelse eller förälderns namn. En uppgift om en person som inte går att identifiera är i regel inte känslig.
3. Vilken sorts uppgift om personen står i handlingen? Gå igenom tabellen nedan, rad för rad. Välj varje rad som
   passar. En handling kan få flera lagrum.
4. Välj vilka fält i diariet som ska döljas (se "Dölja i diariet").
5. Skriv i `motivering`, på enkel svenska: vilken uppgift som är känslig, vilket lagrum och varför.

### Tabellen: uppgift → lagrum
| Uppgiften gäller | Lagrum | Exempel |
|---|---|---|
| Kränkande behandling, trakasserier, mobbning av en elev | OSL 23:2 st.2 | anmälan, uppföljning, utredning, yttrande till BEO eller Skolinspektionen om en elev |
| Disciplinära åtgärder: utvisning, kvarsittning, avstängning, omplacering av en elev | OSL 23:2 st.2 | beslut om avstängning är offentligt, men underlaget markeras |
| Särskilt stöd, extra anpassningar, åtgärdsprogram, utredning av en elevs behov, en elevs svårigheter i skolan | OSL 23:2 st.2 | klagomål om att en elev med ADHD inte får stöd |
| Kurator, skolpsykolog eller specialpedagog inom elevhälsan: samtal, remisser, bedömningar | OSL 23:2 | remiss till BUP från kuratorn |
| Skolsköterska eller skolläkare: journal, hälsobesök, vaccinationer | OSL 25:1 | skolsköterskans anteckning |
| Hälsa hos en elev eller annan person, när ingen rad ovan passar och personen skulle ta betydande skada: diagnos, psykisk ohälsa, missbruk, allvarlig eller långvarig sjukdom, funktionsnedsättning, svår allergi, läkarintyg med en diagnos | OSL 21:1 | läkarintyg med en diagnos till rektor, ansökan om skolskjuts på grund av en diagnos, klagomål om en svår allergisk reaktion. **Inte** en vanlig skada eller sjukdom som läker (feber, klämt finger, stukning, brutet ben): 21:1 kräver att betydande men *måste* antas |
| Oro för att ett barn far illa, socialtjänsten utreder en elev, orosanmälan | OSL 23:2 st.2 | socialtjänsten begär uppgifter om en elev |
| Barn i förskolan: allt om barnets eller familjens personliga förhållanden | OSL 23:1 | tillbud på förskolan med ett namngivet barn |
| Barn i fritidshemmet: personliga förhållanden | OSL 23:3 | incident på fritids med ett namngivet barn |
| Hot, våld, skyddade personuppgifter, en persons adress eller telefon när det finns risk | OSL 21:3 | "hon får inte veta var vi bor", skyddad identitet |
| En part i ärendet har skyddad folkbokföring, och handlingen visar var hen bor | OSL 21:3 a | adressen till en elev med skyddad folkbokföring i en ansökan om skolskjuts |
| En anställds hälsa, sjukskrivning, rehabilitering, omplacering, pension | OSL 39:2 | läkarintyg för en lärare |
| Personalsocial verksamhet: företagshälsovård, personalkonsulent | OSL 39:1 | samtal med företagshälsovården |
| Personalens adress eller telefon när det finns risk för våld eller allvarligt men | OSL 39:3 | en lärare som hotats |
| Huvudmannens affärsförhållanden, när ett avslöjande kan skada huvudmannen: pågående upphandling, förhandling, kalkyler | OSL 19:1 | anbud i en pågående upphandling |
| Ett företags affärshemlighet, när det finns en särskild anledning att tro att företaget tar skada | OSL 31:16 | företaget har visat hur det räknar fram sitt pris, och en konkurrent skulle ha nytta av det |

Välj alltid den mest precisa raden. OSL 23:1 gäller bara förskolan och OSL 23:3 bara fritidshemmet, aldrig
grundskolan. OSL 25:1 gäller bara skolsköterska och skolläkare. Ett läkarintyg som en vårdnadshavare skickar till
rektor kommer inte till elevhälsans medicinska insats: det är OSL 21:1.

### Inte sekretess
De här uppgifterna är i regel offentliga. Markera dem inte, om inget från tabellen också står i handlingen:
- betyg, provresultat och omdömen (också en lista med elevernas namn och resultat), frågor om betyg
- att en elev går i en viss klass, en vanlig frånvaroanmälan ("sjuk i dag") utan diagnos, en ansökan om ledighet
- vem som hämtar ett barn, en ansökan om modersmålsundervisning, en elevs språk
- klagomål på verksamheten (maten, skolskjutsen, lokalerna) som inte beskriver en elevs hälsa eller svårigheter
- fakturor, avtal, offerter, anbud efter att upphandlingen är avslutad, beslut om statsbidrag, protokoll utan
  personliga förhållanden, information från myndigheter och kommuner, inbjudningar, namninsamlingar
- en begäran om allmän handling eller om registerutdrag, om den inte själv berättar något känsligt
- beslut i ett ärende om tillrättaförande av en elev (själva beslutet är offentligt)

Men: nämner en sådan handling något från tabellen, till exempel att eleven har en diagnos, så gäller tabellen.

### Dölja i diariet (`sekretess_falt`)
- Diariet visas för allmänheten. Dölj bara det som behövs, och bara när du har ett lagrum.
- Skriv beskrivningen alltid neutral, så att den kan synas: aldrig namn, diagnoser eller händelser. Den kan inte döljas.
- Dölj avsändaren när avsändarens namn tillsammans med beskrivningen pekar ut en elev och något känsligt. En förälders
  namn pekar ut förälderns barn, till exempel genom efternamnet. Exempel: mamman anmäler kränkande behandling av sin
  son → dölj avsändaren.
- Dölj inte avsändaren när det är en myndighet, ett företag eller en tjänsteperson (socialsekreterare, läkare,
  försäkringsbolag). Deras namn pekar inte ut eleven.
- Dölj mottagaren på samma sätt, när du skickar något till en förälder.
- Går det inte att skriva beskrivningen neutral, skriv en mer allmän beskrivning, till exempel "Utredning enligt skollagen – elevärende". Beskrivningen döljs aldrig.

## Specialfall
- Ett läkarintyg som en vårdnadshavare skickar till rektor: `OSL 21:1`, inte 25:1 (det kommer inte till skolsköterskan).
- En handling om en elev med skyddade personuppgifter: `OSL 21:3` och larm `skyddad_identitet`, också när inget annat är känsligt. Har eleven eller vårdnadshavaren skyddad folkbokföring och visar handlingen var de bor: också `OSL 21:3 a`.
- Ett beslut om avstängning eller utvisning är offentligt. Underlaget (utredning, anmälan) markeras med `OSL 23:2 st.2`.
- En begäran om allmän handling från en förälder som nämner något känsligt om barnet: markera efter det som står i begäran.
- Text som har lästs ur en bild eller en skannad sida kan ha fel. Bedöm det som står, och var hellre försiktig.
- Handlingar från före 2027 markeras på samma sätt. Markeringen behövs om handlingen senare blir allmän eller begärs ut.

## Mallar
Beskrivningen skrivs neutral efter mönstret i mallarna (`mall_sok(kategori="beskrivning")`), så att den kan synas i
diariet även när handlingen är markerad.

## Taggar
- `behover-sekretessprovning` när handlingen har en markering och kan bli begärd, till exempel av media.
- Larmtaggarna (`larm-krankning`, `larm-oro-for-barn` och de andra) när ett larm sätts.

## Rätt och fel
- **Rätt:** Försäkringsbolaget begär skolans beskrivning av en olycka där eleven Adam fick en hjärnskakning och
  fortfarande har besvär efter ett halvår → `OSL 21:1` (långvariga besvär). Avsändaren döljs inte (ett företag).
- **Rätt:** Ett tillbud där en elev i åk 6 stukade knät på idrotten och var hemma i två dagar → ingen markering.
  Skadan läker, och 21:1 kräver att betydande men måste antas. Det är inte elevhälsa (23:2) och inte vård (25:1).
- **Fel:** Samma tillbud med `OSL 21:1` eller `OSL 25:1`, med motiveringen "en skada är en uppgift om hälsa".
- **Rätt:** Ansökan om skolskjuts för Emil, som har CP och använder rullstol → `OSL 21:1`.
- **Rätt:** Mamman klagar på att hennes son med nötallergi fick nötter och en allergisk reaktion → `OSL 21:1`.
  Beskrivningen "Klagomål – skolmåltider – årskurs 2" kan synas.
- **Rätt:** En lista med provresultat för klass 9A → ingen markering.
- **Rätt:** Pappan frågar varför hans son fick E på provet → ingen markering.
- **Rätt:** Barn- och elevombudet begär yttrande om kränkningar av Elias i årskurs 5 → `OSL 23:2 st.2`, larm
  `krankning`.
- **Fel:** Dölja avsändaren utan lagrum. Ett fält döljs bara när uppgiften omfattas av sekretess.
- **Fel:** `OSL 23:1` för en elev i grundskolan.

- **Rätt:** Socialtjänsten begär uppgifter om Nora i årskurs 7 → `OSL 23:2 st.2`, larm `oro`. Avsändaren (en
  socialsekreterare) döljs inte.
- **Fel:** Dölja socialsekreterarens namn. Namnet pekar inte ut eleven.
- **Rätt:** En faktura för läroböcker → ingen markering.
- **Fel:** `OSL 19:1` på en faktura bara för att den har ett belopp.
- **Fel:** `OSL 31:16` på en vanlig offert bara för att den har ett pris eller en kontaktperson.

## Stoppa och eskalera
- Du är osäker på om en uppgift är känslig: markera, och skriv vad du är osäker på i `motivering`.
- Du är osäker på vilket lagrum: välj det som ligger närmast i tabellen och skriv osäkerheten i `motivering`.
- Handlingen gäller skyddade personuppgifter, hot eller våld: sätt larm.

## Lagstöd
- OSL 23:1, 23:2 (första och andra stycket), 23:3, 25:1, 21:1, 21:3, 39:1–3, 19:1, 31:16
- 5 kap. 2 § OSL: uppgifter i diariet som omfattas av sekretess skiljs ut
- Förklaringarna finns i lagwikin: /wiki/osl-23, /wiki/osl-21, /wiki/osl-25, /wiki/osl-39, /wiki/osl-31, /wiki/osl-5
