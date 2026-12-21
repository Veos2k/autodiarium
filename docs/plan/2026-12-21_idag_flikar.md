# Plan: Flikar i "Väntar på dig" på Idag med extra flik och sparad "Visa alla"-kryssruta

**Datum:** 2026-12-21  
**Beslut:** Beslut av användaren 2026-12-21.

## Syfte
Göra **Väntar på dig** (`#att-gora`) på Idag lugnare och mindre överväldigande genom att låta stegen i rubrikraden fungera som flikar där bara **ett steg i taget** visas, med en diskret sparad kryssruta för den som vill fälla ut alla steg samtidigt.

## Beslutade regler (IF1–IF6)

| ID | Regel |
|---|---|
| **IF1** | **Flikar i `#att-gora`:** De fyra stegen (`1 Ta emot`, `2 Samla handlingar`, `3 Pröva och besluta`, `4 Skicka`) samt en femte extra flik (**`Elevärenden & personal`**) fungerar som WAI-ARIA-flikar (`role="tablist"` / `role="tab"` / `role="tabpanel"`). Bara en flikpanel är synlig åt gången som standard (övriga har `hidden`). |
| **IF2** | **Standardflik:** Första icke-tomma steget i ordningen `in → samla → prova → skicka → ovrigt` öppnas automatiskt (eller `?fas=<nyckel>` om angivet i URL:en). Varje flik visar antal uppgifter (`.fasflode-raknare`) och en tydlig varningsmarkering (`.sen`) om fliken har någon `Försenad`- eller `Senast i dag`-uppgift, så inget brådskande missas bakom en inaktiv flik. |
| **IF3** | **Extra flik för Elevärenden & personal:** `tjanst_kort` (`#fas-tjanst`) och `Elevärenden` (`#fas-eht`) samlas i panelen `#fas-ovrigt` under den femte fliken i samma flikrad. (`#fas-system` visas fortfarande bara för `SYSADMIN`.) |
| **IF4** | **Diskret sparad kryssruta "Visa alla":** En diskret kryssruta `#idag-visa-alla` i huvudet på `#att-gora` fäller ut alla icke-tomma paneler samtidigt när den är ikryssad och fäller ihop till en flik igen när den bockas ur. Läget sparas per användare i databasen (`anvandare.idag_visa_alla`, `POST /api/konto/idag-visa-alla`, roller `ADMIN`, `BESLUTSFATTARE`, `SYSADMIN`) tills användaren bockar ur den. |
| **IF5** | **Progressiv förbättring & tillgänglighet:** Klick på flik växlar omedelbart via `app.js` (`data-idag-flikar`, uppdaterar `?fas=` med `history.replaceState` och stöder piltangenter), men fungerar även utan JavaScript via vanliga `/?fas=...`-länkar. Tomma flikar är klickbara och visar en lugn tomtext (`#fas-tom-flik`) utan att duplicera tomma lådor i sidans HTML. |
| **IF6** | **Arbetsytorna direkt i sin flik (beslut av användaren 2026-12-21):** För `ADMIN` flyttas `Att granska` (`#granska-kort`), `Bortsorterad e-post` (`#epost-karantan`), `Rättelser att godkänna` (`#rattelser`) och `Nya taggar att godkänna` (`#taggforslag`) direkt in i fliken **`1 Ta emot`** (`#fas-in`), utan duplicerade hopplänkar. För `BESLUTSFATTARE` flyttas `Att anmäla till huvudman` (`#huvudman-kort`) direkt in i femte fliken **`Elevärenden & personal`** (`#fas-ovrigt` / `#fas-eht`), utan duplicerad hopplänk. Ankarlänkar som `/#granska-kort` och `/#huvudman-kort` aktiverar automatiskt rätt flik i `app.js`. |

## Filer som berörs
- Schema & migration: `src/diarium/db.py`, `docs/reference/data-model.md`
- API & kvitto: `src/diarium/api.py`, `src/diarium/guide.py`, `docs/reference/http-api.md`
- Idag-vy, mall, CSS, JS: `src/diarium/ui.py`, `src/diarium/templates/idag.html`, `src/diarium/static/app.css`, `src/diarium/static/app.js`, `docs/reference/ui-conventions.md`
- Tester: `tests/test_idag_flikar.py` samt medveten uppdatering av äldre 4-fliks-antaganden i `tests/test_guide.py`, `tests/test_genomgang_visual.py`, `tests/test_installningar_grupper.py`.

## Status

| Del | Status | Kommentar |
|---|---|---|
| Plan & misslyckade tester | Klart | `tests/test_idag_flikar.py` |
| DB, API, UI, CSS & JS | Klart | `db.py`, `api.py`, `guide.py`, `ui.py`, `idag.html`, `app.css`, `app.js`, referensdocs |
| Visuell kontroll (Chrome + `gemini-helium`), full testsvit & demo | Klart | 5/5 visuella kontroller OK (desktop + mobil 390 px), full testsvit grön, driftsatt på demo |
| IF6: `Ta emot`-korten och `Att anmäla till huvudman` i sina flikar | Klart | `#granska-kort`, `#epost-karantan`, `#rattelser`, `#taggforslag` i `#fas-in`; `#huvudman-kort` i `#fas-ovrigt`; ankaröppning i `app.js`; visuellt verifierat med Chrome + `gemini-helium` |
