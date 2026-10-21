# Elevärendemodulen – plan, version 2

**Status:** Godkänd 2026-10-21 av seniorn (Opus) på användarens uppdrag. Ersätter version 1 (`/tmp/natt/mvp_elevarende.md`, 2026-10-20).
**Varför en ny version:** Användaren godkände version 1 trött och snabbt och bad seniorn att läsa den kritiskt, rätta den och godkänna den på nytt.
Version 1 hade fel som kom med in i koden (se "Fel i version 1").
**Ändra den här planen:** Bara efter beslut av användaren eller av en senior på en stark modell. Skriv datum och vem som beslutade.
En svagare modell får inte ändra regler (R1–R12) på egen hand, se `AGENTS.md`.

## Målet i en mening

En skola ska kunna ta emot en anmälan om en elev, diarieföra den som ett ärende med eleven och en ansvarig person, dela upp
arbetet i uppgifter med datum, se på Idag vad som är försenat, och avsluta ärendet med ett skrivet resultat – utan att elevens
namn någonsin syns för allmänheten.

## Fel i version 1 (och vad som gäller nu)

| # | Version 1 sa | Problem | Nu gäller |
|---|---|---|---|
| 1 | Statuskedja i fem led (OPPEN → VÄNTAR ÅTGÄRD → …) | En status som någon måste ställa om blir fel och ljuger. | Ingen statuskedja. Fasen räknas från det som finns (R7). |
| 2 | Ny tabell `arende_handelse` för händelser | En andra berättelse bredvid tjänsteanteckningar och revisionsloggen. | Ingen ny händelsetabell. Uppgifter (R4) bär arbetet. |
| 3 | Inga uppgifter | Utan uppgifter äger ingen ett steg; "mentorn får en uppgift" gick inte. | `arende_uppgift`: text, ansvarig, dag, gjord. |
| 4 | "Den juridiska kärnan fungerar för elevärenden från dag ett" | Fel. Namnen i deltagartabellen omfattas inte av GDPR-sökningen, gallringen eller rättelsen. | P1.1–P1.2 är krav före verklig användning. |
| 5 | "10 elevrelevanta ärendetyper" | Det finns 5. Avtal, personal, tillsyn och antagning är inte elevärenden. | `ELEVARENDE_TYPER` i `service.py` (R1). |
| 6 | "AI påminner och eskalerar" | En AI ska inte vara klockan. | Tiden är en fast regel i koden. AI skriver bara text (R8). |
| 7 | "6 kap. skollagen gäller från 2027-07-01" | Inte kontrollerat. 6 kap. gäller redan fristående huvudmän. Lagtexten i `docs/lagkallor/skollag.txt` är ändrad genom SFS 2026:1096; ikraftträdandet är inte kontrollerat. | Öppen fråga F1. |
| 8 | Lagen sammanfattades som "personal informerar rektorn" | Fel i detalj. Se "Juridisk ram". | Rätt regel nedan; påverkar P1.3. |

Fel som kom in i koden av version 1 och P0-arbetet, och som är rättade (commit `d8cc6be` och följande):
avslut krävde ett beslut som inte går att skapa för ett elevärende (ärendet gick aldrig att avsluta), begärandens ärenden
blev dubbletter på Idag, alla ärenden med typ behandlades som elevärenden, och ansvarig/tidsmål/gjord gick inte att sätta.

## Juridisk ram (kontrollerad mot `docs/lagkallor/skollag.txt` 2026-10-21)

- **6 kap. 10 § SL:** All personal ska motverka kränkande behandling. Personal ska informera rektorn när en elev anser sig
  utsatt för **allvarlig eller upprepad** kränkande behandling (2 st), eller för kränkande behandling **av någon i personalen** (3 st).
  Rektorn ska anmäla detta till huvudmannen (4 st).
- **6 kap. 10 a § SL:** Huvudmannen ska **skyndsamt utreda** och vid behov vidta skäliga åtgärder. Trakasserier: 2 kap. 7 § DL.
- **6 kap. 12 och 14 §§ SL:** Skadestånd, och omvänd bevisbörda. Därför måste utredning och åtgärder vara dokumenterade.
- **6 kap. 8 § SL:** Årlig plan mot kränkande behandling (styrdokument, inte ett ärende).
- **OSL 23 kap.:** Sekretess i elevärenden (finns i katalogen). Prövas när någon begär handlingen, som för andra handlingar.

## Regler (gäller alltid; varje regel har ett test)

| Regel | Innehåll | Test |
|---|---|---|
| R1 | Ett elevärende är ett ärende med typ i `ELEVARENDE_TYPER` (KRANKNING, KLAGOMAL, ELEVHALSA, FRANVARO, OLYCKA). | `test_p0_07c_*`, `test_p0_01_*` |
| R2 | En persons namn står bara i `arende_deltagare`. Aldrig i rubrik, beskrivning, revisionslogg eller något som allmänheten eller revisorn ser. | `test_p0_11_*`, `test_p0_13_*` |
| R3 | Bara en inloggad människa (ADMIN, BESLUTSFATTARE) lägger till deltagare. AI:n har inget verktyg för det. | `test_p0_10_*` |
| R4 | En uppgift kräver text, en ansvarig (aktiv, inte REVISOR) och en dag (ÅÅÅÅ-MM-DD). | `test_p0_08_*`, `test_p0_09_*`, `tests/test_elevarende_vagar.py` |
| R5 | Ett elevärende avslutas med ett skrivet resultat (minst 10 tecken, inga namn) och utan öppna uppgifter. Inget beslut krävs. Andra ärenden avslutas som förut. | `test_p0_06_*`, `test_p0_07_*` |
| R6 | Idag, Väntar på dig: ett tilldelat ärende (alla typer utom begäran) syns bara för den tilldelade. Ett otilldelat elevärende syns för alla som får besluta. Begärandens ärenden blir aldrig egna punkter. En öppen uppgift syns för den ansvarige, med försenad-markering i arbetsdagar. | `test_p0_02_*` … `test_p0_05_*`, `test_p0_07b_*`, `test_p0_07c_*`, `tests/test_att_gora_skicka.py` |
| R7 | Fasen räknas: 1 inget i ärendet, 2 något i ärendet, 3 beslut finns eller alla uppgifter är gjorda (dags att avsluta), 4 avslutat. | `test_p0_14_*` (+ P1-test) |
| R8 | AI:n skapar aldrig ett ärende, lägger aldrig till en deltagare, tilldelar aldrig, avslutar aldrig. AI:n skriver text (utkast, rubrik utan namn). | P1.5 |
| R9 | Skyddad identitet: i P0 en flagga med etikett. Namnet syns bara för ADMIN och BESLUTSFATTARE, aldrig för REVISOR eller allmänheten. | `test_p0_12_*`, `test_p0_13_*` |
| R10 | Alla ändringar loggas i revisionsloggen, utan namn. | `tests/test_elevarende_vagar.py` |
| R11 | Ett acceptanstest får inte skapa med SQL ett läge som användaren inte kan nå genom sidorna. Minst ett test per flöde går hela vägen genom HTTP. | granskning |
| R12 | Ett test som blir rött rättas inte genom att testet görs svagare, förrän någon har visat att testet var fel. Skriv varför i testet. | granskning |

## Faser

### P0 – minsta användbara (kod klar 2026-10-21. Steg 1–6 nedan gjorda av seniorn via HTTP mot demon, utan SQL, ärende 2026-0020. Kvar: en människa gör dem i webbläsaren)

| Del | Status |
|---|---|
| P0.1 Idag visar typade ärenden under Allt som pågår | Klar |
| P0.2 Schema: `arende.tilldelad_id`, `arende.tidsmal_at`, `arende_deltagare`, `arende_uppgift` + migration | Klar |
| P0.3 Deltagare: väg, formulär, lista | Klar |
| P0.4 Uppgifter: väg, formulär, lista | Klar |
| P0.5 Ansvarig och tidsmål på ärendet: väg + formulär | Klar (minimax, granskad av seniorn) |
| P0.6 Markera uppgift som gjord: väg + knapp | Klar (minimax, granskad av seniorn) |
| P0.7 Avslutsregel R5 | Klar |
| P0.8 Idag-punkter R6 | Klar |
| P0.9 Stegraden räknas (R7) | Klar |

**P0 är klar när:** alla tester i `tests/test_elevarende_p0.py` och `tests/test_elevarende_vagar.py` är gröna, hela sviten är grön,
och en människa har gjort detta på demon utan SQL:
1. Rita skapar ett ärende av typ Kränkande behandling (Skapa → Nytt ärende).
2. Rita lägger till eleven som deltagare och sätter Bo som ansvarig med ett datum.
3. Rita lägger till en uppgift till sig själv med gårdagens datum.
4. Bo ser ärendet i Väntar på dig. Rita ser uppgiften som försenad.
5. Rita markerar uppgiften som gjord, skriver resultatet och avslutar ärendet.
6. Rut (revisor) och Öppet diarium visar inte elevens namn någonstans.

### P1 – krävs innan en riktig skola använder modulen

| Del | Innehåll | Storlek |
|---|---|---|
| P1.1 | GDPR-registerutdrag (art. 15) hittar personen i `arende_deltagare`, och ärendena tas med i svaret. | M |
| P1.2 | Gallring raderar deltagarnas namn när ärendet gallras. En felregistrerad deltagare kan rättas eller tas bort (loggas). | M |
| P1.3 | Uppgiftsmall per typ (fast data, inte AI). KRANKNING: Rektor informerad, Anmält till huvudmannen, Utredning, Åtgärder, Uppföljning. Föreslås när ärendet skapas; en människa bekräftar. Fält "Gäller någon i personalen" (10 § 3 st). | M |
| P1.4 | Tidsvakt (fast regel): ett KRANKNING-ärende utan ansvarig efter 1 arbetsdag syns som försenat för alla som får besluta. | S |
| P1.5 | AI-uppdrag `content/uppdrag/elevarende.md` med en riktig krok i `agent.py`. AI föreslår rubrik utan namn. | M |
| P1.6 | Namnvakt: när rubrik eller beskrivning sparas varnar sidan om texten innehåller en deltagares namn. | S |
| P1.7 | E-arkivpaket och CSV-export: test att inga deltagarnamn följer med utom där arkivet ska ha dem (beslut F3). | S |

### P2 – senare
Flera ärenden per handling, statistik per typ, deltagare i E-ARK-paketet, portal för vårdnadshavare.

## Öppna frågor (användaren beslutar; blockerar inte P0)

- **F1** När träder SFS 2026:1096 (ändringarna i 6 kap.) i kraft? Påverkar texterna i P1.3.
- **F2** Är BESLUTSFATTARE samma som rektorn i en skola? Om ja: "Rektor informerad" kan bli en egen markering.
- **F3** Ska deltagarnas namn följa med i arkivpaketet till arkivmyndigheten? (Troligen ja, med sekretessmarkering.)
- **F4** Ska registratorn (ADMIN) se deltagarnas namn, eller bara rektorn och den ansvarige?

## Hur arbetet fortsätter
Läs `AGENTS.md` i repots rot först. Den säger hur man arbetar, testar och när en svagare modell ska stanna och fråga.
