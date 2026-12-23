# Skolregistret: nya läsår, elever som slutar, gallring och säkerhetskopior

Användaren 2026-12-23. Autodiarium är ett allmänt system: ingen skola och ingen kommun står i koden. Skolans kommun och
kommunens gallringsbeslut fylls i av skolan (`{{kommun}}`, `{{gallringsbeslut_kommun}}`, fältet Stöd i planen).

## Beslutat av användaren 2026-12-23

| Id | Regel | Status |
|---|---|---|
| SK1 | En återställning ändrar innehållet, inte vem som får logga in. Konton, roller och skyddade personuppgifter är som de är nu, eller som gallringsjournalen säger när servern är förlorad. En beslutsrätt tas bort men ges aldrig | Klar |
| SK2 | Kopians inloggningar, betrodda webbläsare, engångslänkar och hämtlänkar gäller inte efter en återläsning. På sidan behålls de som gäller nu | Klar |
| SK3 | Exporter, utdrag och arkivpaket tas bort efter lika många dagar som kopiorna (standard 90) | Klar |
| SK4 | En rad i journalen gäller bara det diarium som skrev den, så en flytt till en ny server behåller exportens konton | Klar |
| KL1 | Läsårets klasslistor läggs i diariet av registratorn, med påminnelse på Idag i juni och juli. En handling för skolan och en för förskolan. Elever med skyddade personuppgifter står inte med. Listan ligger aldrig i det öppna diariet | Klar |

Kod: `service.journal_lage`, `sakerhetskopia.aterspela_journal`, `backup._satt_atkomst`, `backup._rensa_paket`,
`klasslistor.py`. Tester: `test_aterlasning_atkomst.py`, `test_klasslistor.py`.

## Luckan: skolregistret står inte i informationshanteringsplanen

Registret (tabellen `person`) har namn, klass, e-post, telefon, vårdnadshavare, mentor och kön. Före 2026-12-23 sa
planen, gallringsbeslutet och registerförteckningen inte hur länge, och ingen person togs bort.

### Vad källorna säger

| Källa | Säger |
|---|---|
| TF 2 kap. 10 § andra stycket 1 | Ett register som förs fortlöpande är upprättat när det är färdigt att föras in i. Registret är därför troligen en allmän handling |
| TF 2 kap. 13 § andra stycket | En säkerhetskopia är inte en allmän handling |
| 29 kap. 16 f § skollagen | Minst sju år, eller kortare om kommunens egna regler tillåter det. Gäller alla enskilda huvudmän 2027–2028, sedan de mindre |
| Arkivlagen 2 a § och 10 § | Från 2029 för större huvudmän. Gallring kräver stöd, och det som bevaras ska räcka för insyn, rättskipning och forskning |
| Dataskyddsförordningen 5.1 e och 17.3 | Inte längre än det behövs, men arkivändamål av allmänt intresse får spara längre |
| SKR:s gallringsråd 2, Elevregistrering | Bevaras: elevhistorik (klasstillhörighet) och slutgiltiga klasslistor. Vid inaktualitet: anhörigblanketter, underlag för registrering, blanketten om skydd av personuppgift |
| Malmö stad, gallringsframställan för elevregistret (GRF-2024-20462, ett förslag) | Bevaras: elevregister med historik, klass- och grupplistor. Vid inaktualitet: närmast anhörig, personuppgifter utan koppling till övrig information |
| Kumla kommun, dokumenthanteringsplan | Slutgiltig klasslista bevaras. Arbetslistan i InfoMentor och anhörigblanketter gallras vid inaktualitet |
| Säters kommun, informationshanteringsplan | Klasslistor och olycksfall bevaras. Vårdnadshavarnas kontaktuppgifter gallras tre år efter |

Källorna är eniga: **vem som gick i vilken klass bevaras, och kontaktuppgifterna tas bort när de inte behövs.** Att ta
bort uppgifter ur ett register är gallring och kräver ett beslut.

### Beslutat av användaren 2026-12-23, klart samma dag

| Id | Förslag |
|---|---|
| GR1 | Tre nya rader i mallen för planen, process 3.1. **Skolregistret i diariet – namn och klass:** 7 år efter att personen har slutat (klasslistan bevaras för alltid). **Skolregistret i diariet – kontaktuppgifter, vårdnadshavare, mentor och kön:** 7 år, med anmärkningen att kommuner gallrar vid inaktualitet och att skolan kan skriva en kortare tid med kommunens beslut under Stöd. **Klasslistor per läsår i diariet:** bevaras |
| GR2 | Diariet läser tiden ur den fastställda planen, som för handlingar. Utan fastställd plan tas inget bort |
| GR3 | När en person slutar slutar uppgifterna att användas direkt: kontaktuppgifterna visas inte, och personen finns inte i sökningar och val. Det är inte gallring och kan göras utan beslut |
| GR4 | När tiden har gått ut och personen inte är med i något ärende som finns kvar: raden tas bort. Är hen med i ett ärende: bara namn, senaste klass och id står kvar, så att ärenden om samma person hittas vid ett registerutdrag och två med samma namn inte blandas ihop |
| GR5 | Den som har delegation gallrar på sidan Gallring, med samma stopp som handlingar. Journalen får personens id, så att en kopia inte tar tillbaka hen |
| GR6 | En punkt om registret i styrelsens gallringsbeslut och en lagringstid i registerförteckningen |
| GR7 | Enklare olycksfall: mallen säger 7 år. SKR och Säter säger bevaras, och ett krav på skadestånd preskriberas efter tio år (preskriptionslagen 2 §). Ändra mallen till Bevaras |

GR1, GR6 och GR7 ändrar mallar som varje skolas styrelse fastställer. En skola som redan har fastställt sin plan
påverkas inte förrän den uppdaterar den.

**Så blev det:**
- Dagen personen slutade sparas (`person.slutade_at`). De som redan var inaktiva fick dagen för uppdateringen.
- Kontaktuppgifterna visas så länge personen är med i ett öppet elevärende: skolan måste kunna nå hemmet. En
  vårdnadshavares uppgifter visas så länge något av barnen går kvar.
- Vårdnadshavaren gallras med sitt sista barn i registret. Klasslistan har redan raden "Elevförteckningar och klasslistor".
- Ett öppet ärende, ett gallringsstopp eller en öppen begäran som nämner personen stoppar gallringen.
- Registratorn ser inte på sidan Gallring vilka elever som är med i ett ärende. Rektorn ser det.
- En skola med en fastställd plan lägger till raderna med en knapp på planens sida. Raden om olycksfall ändrar den själv.

Kod: `skolregister_gallring.py`, `ihp.SKOLREGISTER`, utlösarna i `db._utlosare_skolregister`. Tester: `test_skolregister_gallring.py`.

**Behöver en jurist eller kommunens arkiv:** om registret verkligen är en egen allmän handling när källan är Google eller
InfoMentor, och om det räcker att uppgifterna finns kvar där. Förslaget håller i båda fallen: det väntar i sju år om
skolan inte har ett beslut som säger något annat.

## Ny klass varje år: beslutat av användaren 2026-12-23, klart samma dag

| Id | Förslag |
|---|---|
| LA1 | Ett ärende visar klassen från när det hände (den är redan sparad i `arende_deltagare.enhet`), med läsåret |
| LA2 | Statistik och filter använder den klassen och läsåret, så att 9A 2026/27 och 9A 2029/30 är olika |
| LA3 | Filimporten känner igen en elev som har gått upp en årskurs. Passar flera frågar den. I dag blir eleven en ny person när filen saknar e-post |
| LA4 | En elev som har slutat märks ut: "Alma Asp, 9A, slutade 2029" |

LA1: klassen och enheten sparas i ärendet när eleven läggs till (`arende_deltagare.enhet` och `klass_enhet`). Ett
förskoleärende är kvar under OSL 23:1 när barnet börjar skolan. LA2: läsåret står med när det inte är årets. Sökningen på
en klass hittar också ärenden för elever som går där nu. LA3: en elev och en rad med samma namn, en årskurs upp, är samma elev.
Annars frågar importen (`skolregister_import._samma_elev`). Det gäller också en ny elev med samma namn och klass som någon
som slutade ett tidigare läsår: förut fick hen den gamla elevens ärenden. Tester: `test_lasar_klasser.py`.
