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
- Frågorna är avgjorda, se **Beslut 2026-11-11**. Följ dem. Ändra dem bara om användaren säger det.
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
| Rättningar | – | **Klara och driftsatta** (steg A–F). Fortsättning: `docs/plan/2026-11-12_huvudmannen_anonymt.md` |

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
| F10 | C | `koppla-handling` | **Delvis fel fynd.** Löpnumret (de fem sista siffrorna) är unikt för alla år (`service.diarienummer`), så sökningen kan inte ta fel år. Kvar: fem siffror eller färre togs först som handlingens id, och gallrade och makulerade handlingar uteslöts inte | Läst mot `service.diarienummer` 2026-11-11 |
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

## Ordning för rättningarna

Varje steg: test som går rött först, sedan koden, sedan de riktade testerna (AGENTS.md avsnitt 3). En commit per steg.

| Steg | Fynd | Läge |
|---|---|---|
| A. Bevarandetiden | F4, F5, F6, F7, F8, F16, F28, F29 | **Klar** (commit120). Riktade tester gröna, hela sviten inte körd än |
| B. Ta bort ärende | F1, F2, F3, F13 | **Klar** (commit121). Riktade tester gröna |
| C. Godkännande | F14, F17 | **Klar** (commit122). Riktade tester gröna |
| D. Klagomålet: åtkomst och logg | F9, F10, F11, F18, F19, F31 | **Klar** (commit124). Riktade tester gröna |
| E. Klagomålet: roller och lägen | F20, F21, F22, F23, F24, F25, F26, F27 | **Klar** (commit125). Riktade tester gröna |
| F. Tester genom sidorna, handbok, hela sviten, driftsättning | F30 | **Klar.** full129: 1682 passed, driftsatt ff09205 och kontrollerat på demon |

Loggraderna som redan finns i demon (F18) går inte att ta bort: loggen är låst med en kedja. Demon har bara påhittade
uppgifter. Efter rättningen kan demon återställas, så försvinner de.

## Beslut 2026-11-11

Användaren fick de sex frågorna och svarade 2026-11-11: "Do what you think is best." Besluten nedan är alltså
**seniorns beslut på användarens uppdrag**, inte användarens egna ord. Användaren kan ändra vart och ett.

| # | Fråga | Beslut (seniorn) | Varför |
|---|---|---|---|
| B1 | Elevärenden och 7 år | Handlingarna styr ärendets tid, som användaren bestämde 2026-11-10. Men ärendet får ett golv: ett elevhälsoärende (typ ELEVHALSA) får aldrig kortare tid än process 3.3 ger, och ett ärende som redan har en sparad process får aldrig kortare tid än den processen ger. Golvet går inte att välja på sidan | Ärendet har egen dokumentation (deltagare, uppgifter, resultat). Granskningen 2026-10-21 (K4) rättade just att elevhälsa fick 7 år. Ingen tid som redan gällde ska bli kortare utan beslut |
| B2 | Vad får tas bort? | Bara ett ärende utan egen dokumentation. Det går inte att ta bort ett elevärende (KRANKNING, ELEVHALSA, FRANVARO), en personuppgiftsincident, ett avslutat ärende, ett ärende med deltagare, med en uppgift som är gjord, med ett skrivet resultat, med en koppling till ett annat ärende, eller ett klagomål där något steg är gjort | Skollagen kräver dokumentationen. Att ta bort är till för ärenden som skapades fel |
| B3 | Numret efter ett borttaget ärende | Numret används aldrig igen. Tabellen `arende_borttaget` sparar numret, när det togs bort och vilken roll som gjorde det. Sidan för ett borttaget ärende säger att det är borttaget | PLAN.md: numret återanvänds aldrig. Två ärenden med samma nummer gör diariet tvetydigt |
| B4 | Vem gör styrelsens steg? | Rektorn (BESLUTSFATTARE) får inte göra styrelsens steg: utse beredare, jäv, frågor, begära yttrande, underlag och beslut. Huvudmannen får inte skriva rektorns svar. Registratorn och systemadministratören får föra in båda sidornas steg; loggen visar vem. Beslutet går att ändra tills klaganden har fått beskedet, sedan är det låst. Inget går att ändra i ett avslutat ärende | Rektorn ska inte kunna besluta i ett klagomål mot sin egen skola. Ett besked som är lämnat ska inte kunna skrivas om |
| B5 | Ska revisorn se klagomålen? | Ja, läsa: stegen, datumen och beslutet på ärendesidan. Inga formulär, och inte hur klaganden nås | Som i andra ärenden (beslut Q4 2026-10-21) |
| B6 | Huvudmannen och handlingarna | Huvudmannen laddar bara upp nya filer, och bara i klagomål. Att koppla en handling som redan finns kräver ADMIN eller BESLUTSFATTARE, och går bara i klagomål. En handling i ett elevärende går inte att flytta den vägen. Huvudmannen får en egen väg för att läsa filerna i klagomålets handlingar, och varje läsning loggas | Rättar F9. Huvudmannen ska kunna läsa underlaget och yttrandet (F19), men inget annat i diariet |
| B7 | Begärans bevarandetid (F6) | En begäran får inte tid från de handlingar som begärs ut. Bara handlingarna i begärans eget ärende räknas. Commit 563a358 backas i den delen | De begärda handlingarna hör till andra ärenden och sparas där. Begäran har sökandens namn och adress, och ska inte sparas för alltid av den anledningen (katalog.py: "Den begärda handlingen behåller sin egen process") |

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
- 2026-11-11: Användaren överlät frågorna ("Do what you think is best"). Besluten B1–B7 skrivna. Rättningarna börjar med steg A.
- 2026-11-11: Steg A klart (F4, F5, F6, F7, F8, F16, F28, F29). `service.arende_gallringstid` är den enda källan: ärendesidan, det sparade datumet och arkivpaketet. Golv enligt B1 (`ARENDE_GOLV_PROCESS`), begärans handlingar räknas inte (B7). Sök, fliken Ärenden: kolumnen och filtret Process gäller handlingarnas processer. Nya tester genom sidorna i `tests/test_arende_gallring.py`. Nästa: steg B.
- 2026-11-11: Steg B klart (F1, F2, F3, F13). `service.arende_ta_bort_hinder` avgör vad som får tas bort (B2); knappen visas bara då. Ny tabell `arende_borttaget`: numret används aldrig igen (B3), och sidan för ett borttaget ärende säger det. Loggraden har inte rubriken längre. Ny testfil `tests/test_arende_ta_bort.py` (8 tester, via HTTP). Kvar i demon: 2026-0030 har redan använts två gånger (går inte att rätta i efterhand). Nästa: steg C.
- 2026-11-11: Steg C klart (F14, F17). `service.godkann_hinder` är regeln på alla tre vägarna: handlingssidan, Godkänn markerade (`/api/granska` hoppar över och säger varför, 409 om ingen gick) och automatiskt godkännande (larm väntar på en människa; formulären i elevärenden godkänns som förut). Idag visar ingen kryssruta för sådana handlingar. En knapp gör båda valen när både process och prövad sekretess saknas. Testerna flyttade till `tests/test_godkann_larm_process.py`. Hela sviten körs nu (full128). Nästa: steg D.
- 2026-11-11: **Eget fel i steg C, rättat.** `tests/test_godkannande.py` fanns redan (12 tester för säkerhetskopians godkännande) och skrevs över av de nya testerna i commit a957157. Hela sviten (full128: 1652 passed) visade det genom att antalet var för lågt. Filen är återställd ur 4e58443, och de nya testerna heter `tests/test_godkann_larm_process.py`. Lärdom: kontrollera att filnamnet är ledigt innan en ny fil skrivs.
- 2026-11-11: Användaren: knappen Ta bort ärendet ska synas men vara avstängd, och säga varför. Gjort: rutan visas alltid för registratorn; får ärendet inte tas bort är knappen avstängd och skälet står i text (och som knappens titel). F10 rättad i tabellen: löpnumret är unikt för alla år.
- 2026-11-11: Steg D klart (F9, F10, F11, F18, F19, F31 första delen). Huvudmannen laddar bara upp, bara i klagomål; koppla en befintlig handling kräver ADMIN eller BESLUTSFATTARE, går bara i klagomål och aldrig ur ett elevärende. Ny väg `GET /klagomal/{id}/fil/{fil_id}` så att huvudmannen kan läsa klagomålets dokument (loggas). Loggraderna i `klagomal.py` har inga namn och ingen fritext längre. Ny testfil `tests/test_klagomal_atkomst.py` (6 tester). Nästa: steg E.
- 2026-11-11: Steg E påbörjat. Testerna är skrivna och röda: `tests/test_klagomal_roller.py` (11 tester). Kvar: koden i `klagomal.py`, vägarna i `api.py`, mallen `_klagomal.html`, `ui.py`/`eht.py` (flaggorna `far_styrelse`, `far_rektor`), migreringen i `db.py` för gamla klagomål utan rad.
- 2026-11-11: Steg E klart (F12, F20–F27, F31). Roller enligt B4 i `klagomal.py` (`STYRELSE`, `REKTOR`, `ALLA`); lägena kontrolleras där (`Last` ger 409, `Fel` ger 400 med fältet). Beslutet går att ändra tills beskedet är givet. Avslutat ärende: 409. Revisorn läser stegen och beslutet på ärendesidan (B5). Processen skapas i `service.arende_skapa` och `arende_andra`, och för äldre ärenden av migreringen i `db.init_db`; sidan skriver inget längre. Underlaget går samma väg som andra upprättade handlingar (`overklagande._upprattad`) och lovar inte längre att det saknar namn. Mallen `_klagomal.html` är omskriven efter flaggorna `far_styrelse` och `far_rektor`. Ny testfil `tests/test_klagomal_roller.py` (12 tester). Nästa: steg F (handbok, hela sviten, driftsättning, kontroll på demon).
- 2026-11-11: Handboken: registratorns del om ärendets bevarandetid, att ta bort ett ärende och klagomål; rektorns del om klagomål. Hela sviten körs (full129). Sedan driftsättning och kontroll på demon.
- 2026-11-12: Hela sviten full129: 1682 passed. Driftsatt på demon (ff09205) och kontrollerat som alla fyra rollerna via HTTP: bevarandetid, avstängd knapp med skäl, huvudmannens filväg (200) och spärrar (403/404), rektorns 403 på styrelsens steg, låst beslut (409), revisorns läsvy. Efter en skärmbild: stegen i klagomålet fick stil (klasserna saknade CSS), och huvudmannen fick Klagomål i menyn i stället för flikar på sidan.
- 2026-11-12: **Nytt krav från användaren:** allt huvudmannen (styrelsen) ser ska vara anonymiserat, men samma person ska gå att känna igen i olika ärenden över tid. Det ändrar steg D (huvudmannen läser i dag klagomålets filer i klartext). Egen plan: `docs/plan/2026-11-12_huvudmannen_anonymt.md`.
