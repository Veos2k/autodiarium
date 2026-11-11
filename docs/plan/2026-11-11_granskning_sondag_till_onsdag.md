# Granskning av ändringarna söndag–onsdag (2026-11-08 till 2026-11-11)

Den här filen är arbetsläget för granskningen. Den uppdateras efter varje steg, så att en annan agent kan ta över
om arbetet bryts. Läs avsnittet **Ta över** först.

Beställning (användaren 2026-11-11): granska alla kodändringar från söndag till i dag. Granskaren är samma agent som
skrev koden, nu på en starkare modell.

## Ta över

- Underlag: `git diff e1f9ed2..4e58443` (13 commits, 36 filer, +2177/−55). `e1f9ed2` är sista commit före söndagen.
- Ordning: läs källkoden rad för rad först, testerna sist. Kontrollera varje fynd mot koden, och pröva det mot en
  **kopia** av demodatabasen (`cp /tmp/diarium-demo/d.db /tmp/granska/t.db`). Rör inte den riktiga demodatabasen.
- **Granskningen är klar (2026-11-11).** Inget är ändrat i koden än. Nästa steg är rättningarna. Varje rättning följer AGENTS.md avsnitt 3
  (test som går rött först).
- Frågorna under **Frågor till användaren** får ingen agent avgöra själv. De rör bevarandetid och vad som får tas bort.
- Nästa lediga nummer: `/tmp/natt/v3/commit120.txt` och `/tmp/natt/v3/full128.log`.

## Läget

| Del | Rader | Läge |
|---|---|---|
| `service.py` (bevarandetid, ta bort ärende) | +120 | Granskad. Fynd F1–F8 |
| `db.py` (tabeller, migreringar) | +51 | Granskad. Inga egna fynd |
| `auth.py` (`HUVUDMAN_VAGAR`) | liten | Granskad. Ser rätt ut, se F9 om vad vägarna släpper in |
| `api.py` | +361 | Granskad och prövad. Fynd F9–F11, F17 |
| `ui.py`, `guide.py`, `eht.py`, mallar, `app.js`, `app.css` | cirka 400 | Granskad och prövad. Fynd F12–F14 |
| `klagomal.py` | 431 (ny) | Granskad och prövad. Fynd F18–F27 |
| `_klagomal.html`, `klagomal_lista.html`, `klagomal_sida.html` | cirka 250 | Granskad. Fynd F19, F21, F27 |
| `earkiv.py` och övriga små ändringar | små | Granskad. Fynd F28, F29 |
| Testerna (`test_klagomal.py`, `test_arende_gallring.py` med flera) | – | Granskad mot T1–T4. Fynd F16, F30 |
| Dokumentationen (`http-api.md`, `data-model.md`, `roles.md`, `admin.md`) | – | Granskad. Den beskriver koden som den är, också felen (F9, F20). Ändras med rättningarna. Fynd F29 |
| Rättningar | – | **Inte påbörjade.** Väntar på svar från användaren, se Förslag till ordning |

## Fynd

Allvar: **A** = kan förstöra eller visa uppgifter fel, rätta först. **B** = fel resultat. **C** = städning.
"Prövad" = jag har kört det mot en kopia av demodatabasen eller läst hela kodvägen.

| # | Allvar | Var | Fel | Prövad |
|---|---|---|---|---|
| F1 | A | `service.arende_ta_bort`, `POST /api/arenden/{id}/ta-bort` | Ett elevärende (KRANKNING, ELEVHALSA, FRANVARO) går att ta bort helt, med deltagare, elevnamn och ifyllda uppgifter. Det är dokumentation som skollagen kräver. Spärrarna gäller bara begäran, anmälan till huvudmannen och klagomål med beslut | Ja: 2026-0009 (KRANKNING, avslutat, 2 deltagare, 4 uppgifter) togs bort i kopian |
| F2 | A | samma | Ärendenumret återanvänds. När det nyaste ärendet tas bort får nästa ärende samma nummer. Loggen i demon visar det: 2026-0030 skapades (id 30), togs bort, och gavs till id 31. PLAN.md säger "never reused" | Ja, i demons logg |
| F3 | B | samma | `arende_lank` (`from_id`, `till_id`) finns inte i spärrlistan. Ett länkat ärende ger fel 500 i stället för ett svar, från båda hållen. `handelse_arende` i listan är ingen tabell | Ja, prov via HTTP |
| F4 | B | `service.arende_gallringstid` | Kontrollen "bevaras för alltid" körs bara i en gren. Ett ärende där alla handlingar bevaras för alltid får 7 år. En handling utan process (inget datum) räknas inte som bevarad, fast den aldrig gallras | Läst |
| F5 | B | `service.arende_bevaras_till_uppdatera` | Har ett eget `with conn:` inne i anroparens transaktion. Den yttre ändringen kan sparas innan loggraden är skriven | Läst |
| F6 | B | `service.arende_gallringstid`, commit 563a358 | En begäran får bevarandetid från de handlingar som begärs ut. De hör till andra ärenden. 2026-0029 visar "för alltid". `earkiv.py` räknar inte på samma sätt | Ja, i demon |
| F7 | B | elevärenden | Ärenden med process 3.3 (10 år, eller för alltid) visar nu 7 år, eftersom processen på ärendet inte längre räknas. I demon: 3 ARENDE, 1 ELEVHALSA, 1 PERSONAL. Granskningen 2026-10-21 (K4) rättade just detta | Ja, i demon. Se fråga 1 |
| F8 | C | `service.arende_andra` | Rester efter att processen togs bort: `process_kod = None` och kod som aldrig körs | Läst |
| F9 | A | `POST /api/arenden/{id}/bilaga`, `/koppla-handling`, `auth.HUVUDMAN_VAGAR` | Huvudmannen får lägga handlingar i **vilket ärende som helst**, och flytta **vilken handling som helst** med dess id. I provet flyttade huvudmannen handling 14 (kränkningsutredning, OSL 23:2 st.2) från ärende 4 till ett klagomål. Beskrivningen syntes sedan på huvudmannens sida och kom med i underlaget. Det gamla ärendets bevarandetid räknades inte om. Rättning: huvudmannen får bara ladda upp nya filer, och bara i klagomål. Att koppla en handling som redan finns kräver ADMIN eller BESLUTSFATTARE | Ja, prov via HTTP |
| F10 | B | `koppla-handling` | Fem siffror eller färre tolkas först som id, inte som löpnummer (`00070` ger handling med id 70). Diarienummer söks bara på de fem sista siffrorna, utan år, och den nyaste väljs. Med id utesluts inte gallrade och makulerade handlingar | Läst mot demodata (`lopnr` = `ÅÅÅÅ-NNNNN`) |
| F11 | C | `koppla-handling` | Texten "Ärendet är avslutad." ska vara "avslutat". Felsvaren i `bilaga` saknar `X-Fel-Falt` | Läst |
| F12 | C | `ui.py`, ärendesidan | `klagomal.oppna()` körs när sidan visas, om raden saknas. I normalfallet skapas raden när ärendet skapas, så en revisor som tittar skriver inget (prövat). Kvar att pröva: ärende som byter typ till eller från KLAGOMAL | Delvis |
| F13 | A | `arende.html` | Knappen **Ta bort ärendet** visas för ADMIN och SYSADMIN på alla ärendetyper, också KRANKNING, ELEVHALSA, FRANVARO och PERSONAL. Hör ihop med F1 | Ja, mot kopia av demon |
| F14 | B | `handling.html`, `api.handling_spara` | En handling som både saknar process och har ett AI-larm går inte att godkänna utan process: varje knapp skickar bara sitt eget fält, och den andra kontrollen stoppar. Enda vägen är att välja en process först | Läst hela kodvägen |
| F15 | – | `guide.ai_ko`, Idag | Inget fel. Kön räknar samma handlingar som AI-stödets egen kö (`service.inkorg_lista`). Varningen när AI-stödet aldrig har hörts av är beställd | Läst |
| F17 | A | `POST /api/granska` (Godkänn markerade på Idag), `service.auto_godkann` | Kravet från 2026-11-09 (ta ställning till sekretessen när AI-stödet har larmat, och varna när processen saknas) gäller bara knappen på handlingssidan. Idag visar kryssrutan också för en handling med larm och utan process, och **Godkänn markerade** godkänner den utan varning och utan loggrad om valet. Automatiskt godkännande går förbi på samma sätt | Ja, prov via HTTP (larmet sattes med SQL i provet; det riktiga testet ska gå genom AI-stödets väg) |
| F18 | A | `klagomal.py`: `oppna`, `uppdatera`, `jav_lagg_till`, `beslut`, `fraga_*`, `handelse` | Loggraderna innehåller namn och fri text: ledamotens namn och skälet till jävet, hur klaganden nås, motiveringen, frågor och svar. Loggen går inte att ändra, och revisorn läser den. Bryter mot regeln "inga personnamn i loggraden" (AGENTS.md avsnitt 5). Rättning: logga vilka fält som ändrades, inte innehållet | Ja, prov via HTTP |
| F19 | B | `_klagomal.html`, `auth.HUVUDMAN_VAGAR` | Huvudmannen kan inte öppna något dokument i klagomålet. Länkarna går till `/handlingar/{id}`, som huvudmannen inte får se (303). Det gäller också underlaget till styrelsen och rektorns yttrande. En funktion utan dörr. Rättning: en egen väg som bara visar filer i handlingar som ligger i klagomålet (kräver F9 först) | Ja, prov via HTTP |
| F20 | B, se fråga 4 | `api.py` `_KLAGOMAL_ROLES` | Alla fyra roller får göra alla steg. Rektorn kan spara styrelsens beslut om sin egen skola, ta bort styrelsens frågor och anteckna jäv. Huvudmannen kan skriva rektorns svar. `STEG` säger vem som gör vad, men inget kontrollerar det | Ja, prov via HTTP |
| F21 | B | `api.klagomal_steg` med flera | Inga kontroller av läget: beslutet går att spara en gång till (det gamla skrivs över, loggen saknar "före"), stegen går att göra i vilken ordning som helst, och allt går att ändra i ett avslutat ärende. I mallen är "Inga brister" förvalt och sparas med ett klick, utan fråga | Ja, prov via HTTP |
| F22 | B | `klagomal.skapa_underlag`, `underlag_markdown` | (1) Underlaget slutar med "innehåller inga namn på klagande, elever eller lärare", men det byggs av fri text: beskrivningar av handlingar, frågor, svar, motivering, händelser och jävsnamn. Påståendet kan inte hållas. (2) Handlingen får `ALLMAN`, process 9.9 och ingen bevarandetid (`bevaras_till` tomt), med SQL utan loggrad. I demon: handling 99 och 100. (3) Varje klick skapar en ny diarieförd handling; den gamla ligger kvar | Ja, i demon |
| F23 | B | `klagomal.fraga_svara`, `fraga_ta_bort`, `api.klagomal_jav_ta_bort` | Svar på en fråga som inte finns ger 200 och en loggrad. Ta bort jäv i ett ärende som inte är ett klagomål ger fel 500 | Ja, prov via HTTP |
| F24 | B | `klagomal.fraga_lagg_till` | Bokstaven räknas från antalet frågor. Efter en borttagen fråga får två frågor samma bokstav (a, c, d, d) | Ja, prov via HTTP |
| F25 | B | `klagomal.for_huvudman`, `att_gora_rektor` | Ett ärende som byter typ från Klagomål står kvar i huvudmannens lista och går att öppna där | Ja, prov via HTTP |
| F26 | B, se fråga 5 | `arende.html`, `eht.klagomal_sida` | Revisorn ser inget av klagomålsprocessen: inte på ärendesidan (rutan ligger i ett villkor för ADMIN och BESLUTSFATTARE) och inte på `/klagomal` (403) | Ja, prov via HTTP |
| F27 | C | `_klagomal.html`, `klagomal.py`, `api.py` | Småfel: `k.tider` finns inte, så raden med datum visas aldrig. Ett formulär ligger inne i en `<p>`. Kronologin visar datum utan filtret `dag`. Datum i händelser och "yttrandet senast" kontrolleras inte. `beredare_id` kontrolleras inte mot listan. Loggen har ärendets id för nya frågor men frågans id för svar. Fliken "Anmälningar och larm" visas för ADMIN, som inte får öppna den | Läst |
| F28 | B | `earkiv.skapa_sip` | Regeln för ärendets bevarandetid finns i en egen kopia här. Den ger andra svar än `service.arende_gallringstid`: här prövas "för alltid" först (rätt), och begärans handlingar räknas inte med. Arkivpaketet och ärendesidan kan visa olika datum. Rättning: en funktion, som båda använder | Läst |
| F29 | B | `soklista.py`, `_arende_rader.html`, `admin.md` rad 127, `service.arende_skapa`, `overklagande.py` rad 331 | Processen på ärendet är borttagen till hälften. Sök, fliken Ärenden, har kvar kolumnen Process, sorteringen och filtret. Nya ärenden har ingen process, så filtret hittar dem inte. Handboken beskriver kolumnen. `arende_skapa` räknar fortfarande en tid från en process. Hör ihop med fråga 1 | Läst |
| F30 | B | `tests/test_arende_gallring.py`, `tests/test_elevarende_granskning.py`, `tests/test_kalendarium_rubrik.py` | Regel T1: testerna för bevarandetiden lägger in handlingar med SQL. Inget test går genom sidorna (ladda upp, välj process, se ärendets datum ändras), så vägarna som räknar om tiden är inte prövade. "En gallrad handling kortar tiden" står i testets beskrivning men prövas inte. Rad 45 i `test_arende_gallring.py` kan aldrig bli falsk. Testerna för godkännande, larm och AI-kön ligger i `test_kalendarium_rubrik.py`, där ingen letar | Läst |
| F31 | C | `auth.HUVUDMAN_VAGAR`, `klagomal.py` | `api/klagomal/\d+/bilaga` i vägarna finns inte som väg. En rad i kronologin går inte att ta bort eller rätta | Läst |
| F16 | B | `tests/test_elevarende_granskning.py::test_elevhalsoarende_bevaras_lika_lange_som_sina_handlingar` | Testet lägger in en handling som bevaras för alltid och får svaret 7 år (felet F4). Kontrollen ändrades till `kalla == "minsta" or ...` så att den går igenom, utan anteckning (regel T2). Rätt kontroll: `ny is None` | Läst |

## Förslag till ordning för rättningarna

Varje punkt: test som går rött först, sedan koden, sedan de riktade testerna (AGENTS.md avsnitt 3).

1. **Behöver inget beslut, rätta först:** F18 (namn i loggen), F17 (godkännande förbi kravet), F3, F4, F5, F28, F16
   (bevarandetiden räknas fel), F10, F11, F14, F23, F24, F25, F27, F31.
2. **Efter svar på fråga 6:** F9 (huvudmannen och handlingarna), sedan F19 (huvudmannen ska kunna läsa dokumenten).
3. **Efter svar på fråga 2 och 3:** F1, F2, F13 (ta bort ärende).
4. **Efter svar på fråga 1:** F6, F7, F8, F29 (processen på ärendet).
5. **Efter svar på fråga 4 och 5:** F20, F21, F22, F26 (klagomålets roller och lägen).
6. Sist: F30 (tester genom sidorna), en hjälptext om klagomål i handboken, hela sviten, driftsättning.

Loggraderna som redan finns i demon (F18) går inte att ta bort: loggen är låst med en kedja. Demon har bara påhittade
uppgifter. Efter rättningen kan demon återställas, så försvinner de.

## Frågor till användaren (inte beslutade)

1. **Elevärenden och 7 år.** Du bestämde 2026-11-10 att ärendets tid kommer från handlingarna. Före det hade
   elevärenden en egen längre tid genom processen (10 år för elevhälsa). Förslag, inte beslutat: handlingarna styr,
   men ett elevärende får aldrig kortare tid än sin typ kräver.
2. **Vad får tas bort?** Förslag, inte beslutat: bara ärenden utan egen dokumentation går att ta bort (inga deltagare,
   inga ifyllda uppgifter, inget resultat, ingen anmälan). Elevärenden avslutas eller makuleras i stället.
3. **Numret efter ett borttaget ärende.** Förslag, inte beslutat: numret används aldrig igen. En rad står kvar som
   säger att ärendet är borttaget, när och av vilken roll.

4. **Vem får göra styrelsens steg i ett klagomål?** I dag får rektorn, registratorn, huvudmannen och
   systemadministratören göra allt. Förslag, inte beslutat: styrelsens steg (kvitto, beredare, jäv, frågor, begära
   yttrande, underlag, beslut, besked) görs av huvudmannen. Registratorn får föra in dem åt styrelsen, och det loggas.
   Rektorn gör bara sina egna steg (svaren, yttrandet, åtgärden).
5. **Ska revisorn se klagomålen?** I dag ser revisorn ingenting av processen. Förslag, inte beslutat: revisorn får
   läsa, utan att ändra, som i andra ärenden.

6. **Får huvudmannen koppla en handling som redan finns i diariet?** Du bad om det 2026-11-10 (ladda upp, eller koppla
   med diarienummer). Det öppnar felet F9: huvudmannen kan dra in vilken handling som helst. Förslag, inte beslutat:
   huvudmannen laddar bara upp nya filer, och bara i klagomål. Registratorn och rektorn kopplar handlingar som redan
   finns.

## Logg

- 2026-11-11: Modellnivå kontrollerad (STRONG). Underlaget avgränsat. `service.py`, `db.py`, `auth.py` granskade:
  F1–F8, F16. F1, F2, F6, F7 prövade mot kopian `/tmp/granska/t.db`.
- 2026-11-11: `api.py`, `ui.py`, `guide.py`, `eht.py`, mallarna utom klagomålets, `app.js`, `app.css` lästa: F9–F15
  noterade, inte prövade än. Den här filen skapad.
- 2026-11-11: F9, F12, F13 prövade via HTTP (tillfällig fil `tests/test_zz_prob.py`, inte incheckad, ska tas bort).
  F9 är bekräftad och allvarlig. F14 och F17 lästa i koden. F15 var inget fel. Nästa: `klagomal.py` och dess mallar.
- 2026-11-11: `klagomal.py`, klagomålets mallar och vägarna i `api.py` granskade och prövade via HTTP: F18–F27.
  F3 och F17 bekräftade via HTTP. Kvar: `earkiv.py`, `agent.py`, `idag.py`, småändringar, testerna, dokumentationen.
- 2026-11-11: `earkiv.py`, småändringarna, testerna och dokumentationen granskade: F28–F31, F16 preciserad.
  **Granskningen är klar: 30 fynd, 6 frågor.** Provfilen `tests/test_zz_prob.py` är borttagen. Inget i koden är ändrat.
