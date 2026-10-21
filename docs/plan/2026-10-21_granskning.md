# Granskning av hela projektet 2026-10-21: rangordnad plan

Källor: fyra juniorgranskningar i `/tmp/natt/granskning/` (juridik: deepseek, säkerhet: glm, kod: mimo, produkt: beam)
och seniorns egen granskning. Varje punkt nedan är kontrollerad mot koden av seniorn. "Klar" = i master.

## Redan åtgärdat (i master)

| # | Fel | Commit |
|---|---|---|
| K1 | Ett elevärende gick aldrig att avsluta (krävde ett beslut som inte kan finnas). Nu R5: skrivet resultat, inga öppna uppgifter | d8cc6be |
| K2 | Begärans ärende stod dubbelt på Idag | d8cc6be |
| K3 | Deltagare och uppgifter försvann när ärendet avslutades; revisorn skyddades bara av en slump | 355ec2d |
| K4 | Ärendet fick alltid 7 års bevarandetid, också Elevhälsa (10 år i planen) | 355ec2d |
| K5 | Deltagare och uppgifter kunde läggas till i ett avslutat ärende via vägen; uppgift kunde markeras gjord där | f2eac11 |
| K6 | Revisorn eller en avstängd kunde få en uppgift via vägen (R4) | f2eac11 |
| K7 | Inlämningsmappen läste filer av vilken storlek som helst i minnet | f2eac11 |
| K8 | `DIARIUM_KOD_NYCKEL` saknades i `deploy/diarium.env.example` | f2eac11 |
| K9 | roles.md och http-api.md sa att revisorn inte får CSV eller ärenden; koden ger det sedan 8523fea | f2eac11 |

## Nästa, i ordning (tydliga fel, inget beslut behövs)

| # | Vad | Varför | Storlek |
|---|---|---|---|
| N1 | Tysta fel som rör sekretess ska loggas: PDF-kopian för maskning (`intake.py`, `service.py`), nattlig sekretessprövning utan lagtext ska avbrytas (`agent.py`), textförlust i intaget ska synas | En handling kan sakna maskningskopia eller text utan att någon märker det | M |
| N2 | Begärans fas räknas på fyra ställen och ger olika svar (`ui.begaran_nu`, `idag.py`, `guide.att_gora`, `guide.sidtext`). En källa | Idag kan lova ett steg som sidan nekar | M |
| N3 | Testsviten: kopiera en färdig demodatabas per test i stället för att bygga den (mätt 0,62 s → 0,005 s, cirka 6 min av 14) | Snabbare återkoppling | M |
| N4 | Avslutsanteckningen läses med `LIKE '%AVSLUTAD%'` ur loggen. Egen kolumn | Bräckligt: hänger på en textsökning i loggen, och anteckningen kan inte sekretessprövas | S |
| N5 | Död kod: 4 funktioner utan anropare, 21 oanvända importer | Brus | S |
| N6 | `OSL 21:3 a` (skyddad folkbokföring) saknas i sekretesskatalogen | AI-stödet kan välja fel lagrum | S |

## Elevärende P1 (redan i planen `2026-10-21_elevarende.md`)
P1.1 GDPR-sökning i deltagare, P1.2 gallring av deltagare, P1.3 uppgiftsmall KRANKNING, P1.4 tidsvakt,
P1.5 AI-uppdrag, P1.6 namnvakt i rubrik, P1.7 exporttester.

## Beslut 2026-10-21

Användaren beslutade om skyddad identitet själv. Övriga frågor lät användaren seniorn avgöra ("bästa praxis, MVP,
praktiskt och lätt att lära sig").

| Fråga | Beslut | Av vem | Gjort |
|---|---|---|---|
| Q2 Skyddad identitet | Ingen markering alls. Eleven har redan nytt namn och personnummer; en markering pekar ut hen. Kolumnen finns kvar, alltid 0 | **Användaren** | Ja |
| Q1 KRANKNING | Inga nya fält. Fasta uppgifter när ärendet skapas: informera rektorn (samma dag), anmäl till huvudmannen (1 arbetsdag), utred (5), åtgärder (10), uppföljning (25). R5 gör att ärendet inte kan avslutas förrän alla är gjorda | Seniorn | Ja |
| Q5 Andra typer | KLAGOMAL (4:8) och FRANVARO (7:19 a) får fasta uppgifter på samma sätt. ELEVHALSA (åtgärdsprogram är ett beslut som kan överklagas) och OLYCKA: P2 | Seniorn | Ja |
| Q3 Avslutsanteckningen | Sparas i ärendet (`arende.avslut_anteckning`). För elevärenden står texten inte i loggen. Gamla loggrader ändras inte (hashkedjan) | Seniorn | Ja |
| Q4 Revisorn och ärendesidor | Behålls som i dag: läsa, aldrig deltagare eller uppgifter | Seniorn | Ja |
| Q6 Revisorn och dolda fält | Fält som är dolda i diariet visas som `[sekretess]` för revisorn på handlingssidan, i Sök och i sok.csv | Seniorn | Ja |
| Q7 Demoläget | Ingen ändring: kräver en miljövariabel, varnar vid start och loggar bara in konton utan e-post | Seniorn | – |
| F1 SFS 2026:1096 | Ändringarna finns redan i `docs/lagkallor/skollag.txt`; uppgiftstexterna följer den | Seniorn | – |
| F2 BESLUTSFATTARE = rektor? | Ja, i en skola. Ingen egen markering; "Informera rektorn" är en uppgift | Seniorn | – |
| F3 Namn i arkivpaketet | Ja, med sekretessmarkering (arkivet ska vara fullständigt). P2 | Seniorn | – |
| F4 Registratorn ser namnen | Ja (registratorn arbetar i ärendet) | Seniorn | – |

## Juniorer efter granskningen
minimax ok, deepseek ok, mimo ok. glm bannlyst (rapport blev nonsens). beam bannlyst (gammal, okontrollerad produktrapport).
