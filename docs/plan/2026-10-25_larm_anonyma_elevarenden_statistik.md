# Larm vid registreringen, anonyma elevärenden för huvudman och revisor, statistiksidan (2026-10-25)

Användarens önskemål 2026-10-25 (efter natten H1–H10, [förra planen](2026-10-24_natt_huvudman_larm.md)).

## Lagen (kontrollerad 2026-10-25)

Skollagen 6 kap. 10 § i lydelse från 1 augusti 2026 (prop. 2025/26:196, Skolverket): personalen informerar rektorn om
*allvarlig eller upprepad* kränkning mellan elever, och om *all* kränkning från någon i personalen. En rektor som får
sådan information anmäler den till huvudmannen. Användaren: rektorn och huvudmannen får notiser bara när lagen kräver
det, och alltid när Larm har markerats vid registreringen.

## Punkter

- [x] K1 Larm flyttas till registreringen: en kryssruta Larm (med skäl) i Nytt elevärende. Rutan Larma på
  elevärendet och vägen `POST /api/eht/arenden/{id}/larm` tas bort. Ett larm ger rektorn notisen (märkt Larm) och
  huvudmannen ett larm (notis och mejl med bara länk). Elevärendet visar en symbol i rutan Anmälan till huvudmannen.
- [x] K2 Notiser bara när lagen kräver det: `arende.allvar` (Vad gäller det?) sätts vid registreringen, av
  AI-stödets sortering av /anmal och av steget Dokumentera. Rektorns notis och steget Anmäl till huvudmannen bara om
  allvarlig, upprepad, av personal, eller larm. Användarens svar 7: en kränkning från ett larmat mejl ger rektorn notisen.
- [x] K3 Elevlistan i elevhälsan: "Ingen elev än" blir ett streck i samma stil som elevernas namn.
- [x] K4 Anonyma elevärenden: när ett elevärende avslutas anonymiseras det (koden byter namn mot Elev A, Personal A;
  AI-stödet hittar fler namn, koden byter ut dem; utan AI-svar väntar anonymiseringen). Huvudmannen och revisorn
  ser då hela ärendet anonymiserat (`/elevarenden/{id}`). Innan dess: en egen lista med bara ärendenummer, rubrik
  (utan klass och namn) och datum. Revisorn hittar inte elevärenden eller deras handlingar i Sök, Bläddra eller
  CSV, och kommer inte åt ärendet, handlingarna eller filerna direkt.
- [x] K5 Statistiksidan: veckor heter v. 42 (inte W42); x-axelns texter flyter inte ihop; bättre utseende.
  Kontrolleras visuellt.
- [x] K6 Skadegörelseärendena tas bort ur demodatan (svar 5).

## Frågor

- Ska ett mejl som AI-stödet larmar på (inte personalen) också larma huvudmannen? Nu får bara rektorn notisen.
- Räcker rubriken med namn och klass bortskurna (bara kod, inget AI) i listan innan ärendet är anonymiserat?
- Ska rektorn godkänna den anonymiserade kopian innan huvudmannen och revisorn ser den? Nu publiceras den direkt när
  AI-stödet har svarat.

## Logg

- K1/K2: Larm är ett val (Inget larm eller ett skäl) i Nytt elevärende, bara för EHT, rektorn och skolsköterskan.
  `arende.allvar` sparas vid registreringen. `eht.folj_lagen` skickar rektorns notis och lägger steget Anmäl till
  huvudmannen när lagen kräver det. Steget skapas aldrig i förväg. Om kravet försvinner tas steget bort (användaren 2026-10-25, se K7). Rutan Anmälan
  till huvudmannen visar 🔔 Larm och om lagen kräver anmälan (ja, nej eller inte angivet än).
- K3: streck i stället för "Ingen elev än" i elevhälsans lista och på elevärendet.
- K4: `eht_anonym.py`. Kopian sparas i `arende.anonym` (JSON) och ändrar aldrig ärendet. Filer och dokumenttext kommer
  aldrig med. `/oppna` tar bort kopian. Revisorn får 404 (inte 403) på elevärendets vägar, så att hen inte ens vet att
  ärendet finns. Testerna som väntade 403 har fått en kommentar om det.
- K5: `diagram.py` omskriven. Perioder kort på svenska (okt, v. 42, K3) med året under när det byter, bara så många
  etiketter som får plats, kategorier på två rader. Sidan: nyckeltal, diagram i kort (två och två på bred skärm), siffror
  under Visa siffrorna. Kränkande behandling räknade förut en handling en gång per tagg; nu en gång.
- K6: ärende 2026-0016 (skadegörelse, skapat i demon) borttaget ur demons databas med sina 2 handlingar, filer,
  uppgifter och notiser. Granskningsloggen står kvar. Seed-datan har inga skadegörelseärenden.
- K7 (användaren 2026-10-25, efter d630963): "När ett ärende inte behöver anmälas till huvudmannen eller rektorn så ska
  det alternativet försvinna från listan med uppgifter." `eht.ta_bort_onodig_anmalan` tar bort ett steg Anmäl till
  huvudmannen som inte är gjort när lagen inte kräver anmälan (DELETE i granskningsloggen). Ett steg som rektorn har
  börjat skriva på står kvar. Äldre steg som hette Informera rektorn heter nu Dokumentera vad som hände (db.init_db).
  Demons gamla ärenden städades en gång.
- K8 (användaren 2026-10-25): "Ska de handlingarna ligga där om det ändå inte är något som rektorn kan göra åt dem?"
  Raden "N handlingar som du lade till väntar på att registratorn granskar dem" är borta ur Väntar på dig (guide.py),
  för alla roller. Väntar på dig visar bara det man själv kan göra. Handlingssidan visar fortfarande "inte godkänd än".
- K9 (användaren 2026-10-25, ärende 2026-0019): "om det kan tolkas ifrån beskrivning osv att ett samtal ägt rum ...
  så ska det plockas upp av AI och läggas in som ett samtal", och utredningen vid händelsen räknas: "Ingen ytterligare
  utredning behövs". `eht_ai`: SYSTEM säger att det personalen gjorde direkt är gjort arbete (samtal, första utredning,
  åtgärd). UTRED fyller i `samtal` (bara samtal som har ägt rum) och skriver aldrig att utredningen inte har börjat.
  ATGARDER får fylla i `inga` och föreslår inga nya åtgärder när händelsen löstes på plats.
- K10 (användaren 2026-10-25): "Du borde ta bort allt och fylla på med relevanta handlingar i systemet." Demon
  återställs med `tests/seed_demo.py`, som nu också kör `tests/seed_demo_eht.py`: sex elevärenden med dagens
  arbetsgång via HTTP (löst på plats och avslutat, upprepad med anmälan som väntar på rektorn, larm, kränkning från
  personal hela vägen, frånvaro, en webbanmälan som AI-stödet sorterar). Det gamla kränkningsärendet i diariet
  (2026-0004, från tiden före elevärendena) tas bort ur demon. Test: `test_seed_demo_eht.py`.
- L1–L6 (användaren 2026-10-26, ärende 2026-0014):
  - L1 "Ja, det går inte att avgöra": GRUND_RAD säger att "Det går inte att avgöra" gäller också när eleverna säger
    olika saker, när det inte framgår om någon kände sig kränkt, eller när underlaget bara är en kort anmälan.
  - L2 "OM AI-stödet redan har analyserat och fyllt i så ska den inte gå igenom det igen": `eht_ai.grund_nyckel`
    (SHA-256 av prompten utan dagens datum) sparas som `data.grund`; i bakgrunden fylls ett AI-förslag inte i igen med
    samma underlag. Sparas ett steg med det som stod ifyllt, utan ändring, fyller `fyll_arende(bara_tomma=True)` bara
    i steg som saknar förslag.
  - L3 "slå ihop alla tre rutorna": en ruta `.eht-ai-ruta` (läget, knappen, förklaringen ihopfälld i
    `details.eht-ai-mer`). Medan AI-stödet fyller i frågar rutan `/ai-lage` var 5:e sekund och sidan laddas om själv.
  - L4 tillsägelsen och samtalet "borde stå som åtgärd": åtgärdsraderna har Läge (`ATGARD_LAGE`: Ska göras, Redan
    gjord). En gjord åtgärd blir en uppgift som redan är klar (`eht.verkan`). ATGARD_RAD skriver det personalen gjorde
    vid händelsen som Redan gjord och "Ingen ytterligare åtgärd behövs" i `inga`. En elev blir aldrig "vem"
    (`_atgarder_utan_elever`).
  - L5 ledande frågor i `/anmal`: tips om vad som är bra att ta med, och tre frivilliga frågor (hur, samtal, löst)
    ihopfällda. Svaren läggs till anmälarens ord (`eht.anmal_text`).
  - L6 "skickar en länk till lärarens e-post ... på ett säkert sätt": `eht_komplettera.py`, tabellen
    `anmal_komplettering`. AI-stödet frågar (högst tre frågor, `saknas` i sorteringen) när anmälaren är personal och
    skrev sin e-post; elevhälsan kan också fråga i ärendet. Länken: 32 slumpade byte, bara SHA-256 sparas, 14 dagar,
    en gång, stängs när ärendet avslutas; sidan visar bara frågorna (namn utbytta). Svaret blir en inkommen handling.
  - Tester: `test_eht_ai_ruta.py`, `test_eht_komplettera.py`, `test_eht_formular.py` (åtgärderna).
- Fel under arbetet: mallar ändrades medan full71 körde. full71 räknas inte; full72 är den riktiga körningen.
- Q1–Q4 (användaren 2026-10-26, anmälan bara för personalen och anmälarens uppföljning):
  - Q1 "/anmal ligger bara på intranätet och är bara för anställda": Vem är du? och namnet är borta. I stället
    e-postadressen på jobbet, obligatorisk. Namnet tar koden (`eht.anmal_namn`): personen eller användaren med adressen
    i registret, annars `fornamn.efternamn@` med stor bokstav (också `-` i namnet).
  - Q2 kvittot skickas alltid (`eht.anmal_kvitto`), med ärendets nummer, och alla nummer när anmälan gäller flera
    elever. Inga namn eller detaljer i mejlet.
  - Q3 "Har kränkningen upphört, eller är frågan löst?" är obligatorisk och står utanför de frivilliga frågorna (Ja,
    det har upphört; Nej, det behöver följas upp; Vet inte). Ja: inget steg Följ upp (`_lagg_uppgiftsmall`), så att
    ärendet kan avslutas när det är dokumenterat. Annars väljer anmälaren en dag (förslag: om två veckor, högst fyra
    månader fram), och Följ upp är klart senast den dagen.
  - Q4 uppföljningen med anmälaren: kvittot har en säker länk (`anmal_komplettering.sort = UPPFOLJNING`, samma säkerhet
    som L6, giltig 30 dagar efter dagen). Agentens slinga påminner dagen före och dagen efter om svaret inte har kommit
    (`eht_komplettera.paminn`, högst en gång i kvarten); varje påminnelse har en ny länk och den förra slutar gälla.
    Svaret blir handlingen "Uppföljning från anmälaren" och förifyller Följ upp med kod, inte AI (`fungerar`,
    `eleven`). Sparar elevhälsan Följ upp får anmälaren inga fler påminnelser.
  - Tester: `test_eht_uppfoljning.py`; `test_eht_anmal.py`, `test_eht_ai_ruta.py` och `test_eht_komplettera.py`
    ändrade med skäl.
- Q5 (användaren 2026-10-28, "Ja, de ska godkännas automatiskt"): handlingar som elevhälsans formulär sparar i ett
  elevärende godkänns automatiskt när AI-stödet har klassat dem (`service.eht_formular_handling`), också när
  inställningen `auto_godkann` är av. Registratorn har dem inte under Att granska. Anmälan på webben och svaren från
  anmälaren granskas som förut, och det öppna diariet kräver fortfarande en människas godkännande. Test:
  `test_eht_auto_godkann.py`.
- R (användaren 2026-11-01, anmälan enligt skollagen 6 kap. 10 § från 2026-08-01, prop. 2025/26:196):
  - Felet: AI-stödets fråga till anmälaren skickades inte när kvittot hade en länk för uppföljningen (66a918e).
    Knappen "Be anmälaren om mer information" fungerar: provet 2026-11-01 22.20 kom fram (Gmail, Skickat). Före
    provet fanns ingen POST till knappen i webbens logg. Frågorna i Utreda ("Frågor att ställa") är anteckningar och
    skickas inte; hjälptexten säger det nu.
  - R1 två spår. Anmälaren väljer vad det är (`eht.ANMAL_ALLVAR`, obligatoriskt, med hjälptexten om allvarlig och
    upprepad ur förarbetena). En enstaka kränkning (`anmalan_data.spar = ANMALAREN`, `eht_vanlig.py`): anmälaren
    hanterar den själv; AI-stödet frågar efter det som saknas (högst två gånger). När allt finns och kränkningen har
    upphört avslutas ärendet av sig självt, utan att någon i elevhälsan granskar ("ingen granskning ... behövs").
    Registratorn granskar handlingen som förut. Allvarlig, upprepad, av personalen, osäker eller inte en kränkning:
    elevhälsan och rektorn, som förut (`spar = ELEVHALSAN`). Anmälarens val gäller; AI-stödet ändrar det inte.
    Säkerhetsnät: sorterar AI-stödet anmälan som något annat än en kränkning, eller som en kränkning från en vuxen, går
    den till elevhälsan. Svarar anmälaren inte (länken går ut) går den också till elevhälsan.
  - R2 upprepning: finns eleven i en annan anmälan om kränkning samma läsår varnar ärendets sida elevhälsan, och i
    spåret ANMALAREN får anmälaren frågan i ett mejl (`anmal_komplettering.sort = UPPREPAD`). Anmälaren avgör med
    hjälptexten ("Låt anmälaren avgöra"). Ja: elevhälsan och rektorn. Sidan visar bara antalet, inga andra uppgifter.
  - R3 uppföljningen i spåret ANMALAREN: har det inte slutat väljer anmälaren om rektorn ska få veta (upprepad eller
    allvarlig) eller en ny dag för uppföljningen.
  - R4 e-posten verifieras efter Skicka (tabellen `anmal_utkast`, `eht_utkast.py`): utkastet sparas högst 24 timmar
    som arbetsmaterial (användaren bekräftade: inte en handling), bara kodens SHA-256. Länken öppnar formuläret ifyllt
    med "Din e-postadress är verifierad"; anmälaren skickar som det är eller ändrar. Först då blir det en handling.
    Inställningen `eht_anmal_doman` (demon: exempelskolan.se) godtar bara adresser på domänen.
  - R5 efter verifieringen kan anmälaren välja elever och personal ur registret (samma sökning som Nytt elevärende);
    de blir deltagare. Utan verifierad länk går registret inte att söka.
  - R6 planen mot kränkande behandling (6 kap. 8 §) är ett styrdokument (`plan_krankande`, ses över varje år). Den
    gällande planen visas på `/plan-mot-krankande-behandling` och länkas från `/anmal` och elevhälsan. Elevhälsans
    sida varnar när planen saknas eller ska ses över.
  - R7 demons register: förskola, förskoleklass och årskurs 1–9.
