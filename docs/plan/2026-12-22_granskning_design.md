# Plan: produktgranskningens förslag

**Datum:** 2026-12-22
**Beslut:** Användaren sa 2026-12-22 ja till alla förslag i produktgranskningen ("do all that you suggest"), med de ändringar
som står under GD1–GD4. Allt annat i tabellen är granskningens förslag i den form det beskrivs här.

## Regler

| ID | Regel |
|---|---|
| **GD1** | **Förhandsgranskningen bredvid uppgifterna** (beslut av användaren): bara om den blir mycket lättare att läsa, också för äldre. Den låg förut till höger och var för liten, och zoom och rullning var svåra att förstå (2026-11-22). Därför: knappar med ord, sidnummer, dra med musen för att flytta, och ett stort läsläge över hela fönstret. Bredvid bara när dokumentet får minst 700 px. Annars under, som nu. |
| **GD2** | **?-ikonen svarar i chatten** (användarens idé): den färdiga texten visas direkt i chatten, utan AI. Personen kan sedan fråga vidare, och AI-stödet vet vilken förklaring som visades. Utan JavaScript, utan chatt på sidan, eller på en liten skärm öppnas rutan vid ikonen som förut. |
| **GD3** | **Mindre förklarande text** (beslut av användaren): texter som bara säger det som redan syns tas bort. Texter som behövs ibland flyttas till ?. Det som skyddar mot ett fel som inte går att ångra, och det lagen kräver, står kvar. Detta görs före sammanslagningen av hjälpen (D6). |
| **GD4** | **Temats bild** (beslut av användaren): som nu, med en inställning som visar den bara på startsidorna. |
| **D1** | **En enstaka kränkning som löses på plats** kan sparas tyst igen: valet ENSTAKA i anmälan. Ingen får ett meddelande. Upprepas det säger systemet till (eht_vanlig finns kvar sedan 2026-11-01). Ersätter det borttagna valet från 2026-11-23. |
| **P0** | Den öppna demon har ingen systemadministratör och byter inte e-postserver (`auth.demo_last`). |

## Gör det här nu (användaren 2026-12-22)

Rektorn, som inte är van vid datorer, öppnade ett försenat ärende och förstod inte vad som var försenat, var det stod
eller vilken knapp som gällde. Beslut av användaren: sidan ska förklara sig själv. Detaljerna är förslag.

| Id | Regel |
|---|---|
| NS1 | Överst på ett ärende (`/arenden/{id}`) står rutan **Gör det här nu** för den som har något att göra där: en fråga, vad man gör om svaret är nej, och knappen. En sak i taget: nästa visas när knappen är klickad, sist Avsluta ärendet och Du är klar här. Knappen lyser till när sidan öppnas (inte när datorn är inställd på mindre rörelse). |
| NS2 | Tiden sägs med ett datum ("Det skulle ha varit klart 17 december"), inte bara "Försenad 2 arbetsdagar". |
| NS3 | Ett omhändertaget föremål som lyfts till rektorn: rektorn får lärarens två frågor. När föremålet är tillbaka blir också rektorns egen uppgift klar, som när läraren själv markerar det. |
| NS4 | På en granskad handling i ett sådant ärende står att man inte behöver göra något där, och en knapp tillbaka. ?-hjälpen på båda sidorna säger samma sak som rutan. |
| NS5 | Idag visar ett ärende en gång, med det som ska göras i klartext. |
| NS6 | Uppgiftslistan: knappen **Markera som gjord** på samma rad (ordet Gjord lästes som ett märke, användaren 2026-12-22). Raden för det som ska göras nu är markerad, och dess knapp är fylld och lyser till när man rullar till den. Försenad i rött, och formuläret för en ny uppgift hopfällt under listan. |
| NS7 | **Ångra** (beslut av användaren 2026-12-22): i rutan för det man själv nyss svarade (i en egen grå remsa som börjar med Förra frågan och själva frågan, så att svaret inte läses som ett svar på frågan ovanför), och på raden för en gjord uppgift. Bara i ett öppet ärende och för det som klickades i diariet. Ett avslutat ärende öppnas av registratorn, som förut. |
| NS8 | Bilderna i handböckerna tas av `tools/hjalpbilder.py` ur demon, så att de går att ta om när sidorna ändras (användaren 2026-12-22). |
| NS9 | **Fliken Elevärenden & personal på Idag visar samma kort som /eht** (beslut av användaren 2026-12-22): ett kort per ärende med det som ska göras, brickan med tiden och Jag tar ärendet. Förut stod en länk och en tabell om varandra, och anmälan till huvudman visade inte att den var försenad. En källa: `eht_vantar.py`. Siffran på fliken är antalet rader. |
| NS10 | Ställföreträdaren ser den frånvarandes elevärenden på /eht (förut bara i mejlet). Registratorn får inga elevärenden på Idag: hen kan inte öppna dem. |

## Status

| Del | Vad | Status |
|---|---|---|
| P0 | Den öppna demon | Klart, driftsatt |
| P1 | Samma diarienummer överallt i det öppna diariet, och sökningen hittar det | Klart. Ett sekretessmarkerat ärendes nummer syntes också i portalen: rättat |
| P2 | Översta knappen på en begäran går till bekräftelsen | Klart |
| P3 | Anmälan: en stegrad, och vilka det gäller en gång | Klart |
| P4 | Huvudmannens klagomål: ett besked medan texten kontrolleras | Klart. Ordningen: kvitto, jäv, beredare |
| P5 | Elevkortet och styrdokumentsidan på mobilen | Klart |
| P6 | Så arbetar vi för huvudmannen | Klart |
| P7 | Huvudmannens sökning, och andra långsamma ställen | Klart: 3,6 s till 0,16 s med 3 000 ärenden, samma text |
| P8 | Ett besked efter beslutet, inte två | Klart |
| P9 | Dela de längsta funktionerna | Efter lanseringen |
| D1 | Enstaka kränkning | Klart |
| D2 | Elevhälsan: nästa uppgift per ärende | Klart |
| D3 | Idag: arbetet först | Klart |
| D4 | Förhandsgranskningen (GD1) | Klart |
| D5 | Sekretessvalen med vanliga ord | Klart |
| D6 | Hjälpen: ? i chatten (GD2), mindre text (GD3), färre ställen | Klart. GD3: alla arbetssidor genomgångna. Handböcker, lagwikin och styrdokumenten är orörda: de är till för att läsas |
| D7 | Beslut: en stegrad, en handling i taget | Klart |
| D8 | Personalingång: det som väntar först | Klart. Olycksfall står kvar bland de vanliga valen |
| D9 | Styrelsen: en lista inför nästa möte | Klart. Rubriken heter Att göra |
| D10 | Temats bild (GD4) | Klart |
| NS1–NS8 | Gör det här nu, Ångra, bilderna i handböckerna | Klart |
| NS9–NS10 | Samma kort för elevärenden på Idag och /eht. Alla handböcker lästa mot sidorna och rättade | Klart |
