# Samlad AI-närvaro i Fråga AI

Beslut av användaren 2026-12-02: alla meddelanden och indikationer om att AI-stödet arbetar flyttas in i chattrutan **Fråga AI** (`#chatt`), i stället för olika blinkande/pulserande fältytor, snurror, toppnotiser och sidbundna rutor.

## Regler (A1–A8)

- **A1 (En röst, en plats):** Allt pågående AI-arbete — snabba textomskrivningar, sekretesskontroller, intag/klassning, sökning i begäran, EHT-formulär, IHP-granskning, lagwiki-kontroll och huvudmans anonymisering — berättar vad det gör, varför och när det är klart genom `Fråga AI` (`#chatt`), med skolans valda AI-namn och avatar.
- **A2 (Ärlig väntetid och låsta fält):**
  - Snabba uppgifter (`kort`, ~2–15 s) ber personen vänta några sekunder. När ett textfält låses (`readOnly`) under omskrivning säger `Fråga AI` uttryckligen att fältet är låst en kort stund medan texten bearbetas.
  - Längre bakgrundsuppgifter (`lang`, ~1–5 min) säger tydligt att personen gärna kan fortsätta med annat på andra sidor och att AI:n säger till här när det är klart.
- **A3 (En bubbla per jobb, ren chatthistorik):** Varje uppgift har ett stabilt `jobbId` (t.ex. `handling:42`, `begaran:7`, `formulera:ant-text`) så bubblan uppdateras på plats i stället för att fylla chatten med dubbletter. Statusmeddelanden märks `fast: true` så de aldrig följer med som chatthistorik till språkmodellen.
- **A4 (Chatten går alltid att använda, artig minimering):** Bakgrundsarbete låser aldrig chattens frågeruta. Chatten öppnas automatiskt när en AI-uppgift startar eller när en lång uppgift blir klar; om användaren själv minimerar chatten under en pågående uppgift respekteras det och den minimerade knappen visar en diskret aktiv prick tills uppgiften är klar.
- **A5 (Tvärs över sidor):** Långa jobb bevakas via `localStorage` (`diarium-chatt-jobb-<inlogg>`) och en gemensam slutpunkt `GET /api/ai/aktivitet` som bara pollas när minst ett jobb bevakas. När ett jobb blir klart: på samma sida utan egna ändringar laddas sidan om mjukt; med osparade ändringar visas knappen **Visa förslagen** i chatten; på en annan sida visas en klickbar länk tillbaka.
- **A6 (Rollgränser och inga personnamn):** `GET /api/ai/aktivitet` filtrerar strikt efter roll (`ADMIN`/`BESLUTSFATTARE`, `EHT` bara egna EHT-jobb, `HUVUDMAN` bara klagomål/huvudmansvar, `REVISOR` tom lista) och returnerar aldrig personnamn.
  - Beslut av användaren 2026-12-02: rollen `HUVUDMAN` får samma chattruta nere till höger i **bara-status-läge** (utan fritt frågeformulär), så AI-indikationen är enhetlig utan att ändra huvudmannens behörighet.
- **A7 (Tillstånd stannar på sidan, aktivitet i chatten):** Fast lagrat tillstånd (t.ex. *"AI:ns förslag – ingen människa har godkänt än"*, säkerhetsfärger Grön/Gul/Röd, färdig söksammanfattning `.ai-ruta`, `.ai-invandning`, pilen `.formulera-vaxla` för att växla tillbaka text, och varningen när bakgrundstjänsten ligger nere) stannar på sidan. Icke-AI-laddare (Skolverket, provmejl, Google-hämtning, säkerhetskopieringsjobb) kopplas loss från AI-klasser och fortsätter fungera som förut.
- **A8 (Inga dubbla kvitton):** `KLART_API` behålls för `test_guide.py` och utan JS; AI-startande POST-vägar skickar `X-Ai-Jobb` så att `app.js` visar starten i `Fråga AI` i stället för en extra grön toppnotis.
- **A9 (Stabil öppning, nedräkning efter svar, lås och tillstånd över sidbyten — beslut av användaren 2026-12-07):**
  - När AI arbetar (analys av dokument, formulering, bakgrundsjobb) hålls `Fråga AI` öppen **så länge arbetet pågår** — ingen automatisk stängning får ske mitt under arbetet, och klick/skrivning utanför rutan får inte slå igen den eller få den att blinka till.
  - Automatisk stängning (`VISAS_MS`, 8 s) startar **först efter att allt pågående AI-arbete har blivit klart och svaret har kommit**. (Pausas medan muspekaren vilar över chatten.)
  - Om AI börjar arbeta igen **innan** chatten hunnit stänga sig avbryts nedräkningen och chatten fortsätter vara öppen utan flimmer.
  - Om chatten **redan var öppen** av användaren innan arbetet började (eller användaren interagerar med chattformuläret) förblir den öppen även efter att svaret kommit.
  - Om användaren **låst** chatten (`#chatt-las`) förblir den alltid öppen och stängs aldrig automatiskt.
  - Allt tillstånd (`oppen`, `las`, `auto` inkl. `lage`/`stangVid`, samt manuellt minimerade jobb `stangda`) lagras i webbläsarens `localStorage`/`sessionStorage` (rensas vid utloggning / porten-byte) och förs över sömlöst vid sidbyten, mjuk omladdning (`laddaOmUtanKlart`), bakåt/framåt (`pageshow`) och mellan flikar (`storage`).

## Status

| Del | Status | Notering |
|---|---|---|
| `src/diarium/ai_narvaro.py` + `GET /api/ai/aktivitet` + `auth.py` | Klart | Rollfiltrerad status-API (`ADMIN`, `BESLUTSFATTARE`, `EHT`, `HUVUDMAN`, `REVISOR` tom), själv-jäv-kontroll, `X-Ai-Jobb` |
| `app.js` + `app.css` + `base.html` (`aiChatt`, status-läge för `HUVUDMAN`) | Klart | Enhetlig chattmotor, låsta textfält utan pulsering, aktiv-prick vid minimering, tvärs över sidor |
| Snabba AI-flöden (`formulera`, `renskriv`, `mall`, `overvaganden`, `sekretess-kontroll`, `klagomal/analysera`) | Klart | Via `aiChatt`; berättar tydligt att textfältet låses en kort stund |
| Långa bakgrundsflöden (`_ai_lage`, `handling`, `skapa`, `begaran`, `eht_uppgift`, `eht_arende`, `ihp`, `lagwiki`, `idag`, `_klagomal`, `huvudman_anmalan`, `_huvudman_forslag`) | Klart | `data-ai-jobb` + `data-ai-knapp` + `X-Ai-Jobb`; icke-AI-laddare frikopplade till `.laddar` |
| Tester + dokumentation + visuell verifiering | Klart | `test_ai_narvaro.py`, uppdaterade testkontrakt (T2), full svit grön, Firefox-verifiering + live demo |
| A9: Tillståndsmaskin för öppen/auto-stäng/lås över sidbyten (`app.js`) | Klart | Håll öppen under arbete, stäng först efter svar, avbryt vid nytt jobb, bevara användaröppet/låst och för över tillstånd vid sidbyte (`test_ai_narvaro.py`) |
