# Personalingångens handlingar, sekretesskontext, AI-granskning och taggkö på Idag — 2026-12-04

Beslut av användaren 2026-12-04 utifrån verkliga fynd i demon (`handling 61`, Idag-tabellen *Nya taggar att godkänna* och anmälan via Personalingång).

## Juridisk grund (kontrollerad mot `docs/lagkallor/`)

- **27 § förvaltningslagen (`fl.txt`):** *"En myndighet som får uppgifter på något annat sätt än genom en handling ska snarast dokumentera dem, om de kan ha betydelse för ett beslut i ärendet."*
- **3 § arkivlagen (`arkivlag.txt`):** Myndigheternas arkiv ska bevaras, hållas ordnade och vårdas så att de tillgodoser rätten att ta del av allmänna handlingar, behovet av information för rättskipningen och förvaltningen samt forskningens behov.
- **6 kap. 10, 10 a, 12 och 14 §§ skollagen (`skollag.txt`):** Anmälnings- och utredningsskyldighet med omvänd bevisbörda — anmälningshandlingen måste bära vilka barn/elever och personal som anmälaren har angett.
- **23 kap. 2 § OSL (`osl.txt`):** Sekretess gäller uppgift om en **enskilds personliga förhållanden**. Stycke 2 (annat särskilt elevstöd, kränkande behandling, disciplin) har **rakt skaderekvisit** — offentlighet är huvudregeln, och sekretess gäller bara om det kan antas att en identifierbar enskild eller närstående lider men. Saknar en handling helt uppgifter som gör en person identifierbar (t.ex. bara *"två elever i korridoren"*) är själva handlingen offentlig.
- **AI-förordningen art. 50.1:** AI-stöd vid formulering och granskning på Personalingång ska tydligt märkas som AI.

## Regler (PT1–PT5)

- **PT1 Berörda personer från Personalingångens UI in i själva anmälningshandlingen (`eht.py`, `anmal.html`, `app.js`).**
  - I `eht.anmal_skapa()` hämtas `valda` från `person` med `id, namn, typ, klass, titel` (i anmälarens ordning) och skickas vidare till `anmal_markdown(v, nu, valda=valda_personer)`.
  - När `valda` inte är tomt skriver `anmal_markdown()` avsnittet `## Berörda personer (angivna i anmälan)` med namn, roll (`elev`/`personal`) och klass/titel direkt efter anmälarens metadata och före `## Anmälarens egna ord` (som förblir ordagrant). Ändrat 2026-12-11 (D1 i `2026-12-11_nyckelstatus_och_namngivna_elever.md`): avsnittet heter nu `## Bilaga: berörda personer` och står sist.
  - Gäller alla tre vägarna i `anmal_skapa()` (`Kränkning`, `Oro för barn eller elev`, `Olycksfall`).
  - `handling.beskrivning` och revisionsloggen innehåller fortsatt aldrig elevnamn (R2, R10).
  - I `anmal.html` och `app.js` förklarar hjälptexten under *Vilka gäller det?* att valda personer skrivs med i själva anmälan (handlingen), och sammanfattningen under *Stämmer det?* påminner om ingen person är vald ur registret.
  - Befintliga arkiverade PDF:er (t.ex. `handling 61` och `handling 69`) skrivs aldrig över (append-only).

- **PT2 Korrekt sekretesskontroll (`granska_sekretessandring`, `api.py`, `chatt.py`, `content/chatt.md`, `service.py`).**
  - Gemensam hjälpfunktion `agent.sekretess_kontroll_underlag(conn, handling_id)` som både `POST /api/handlingar/{id}/sekretess-kontroll` (`api.py`) och `chatt.py` använder: skickar alltid **dokumentets faktiska text** (`fil.extraherad_text` för `ORIGINAL`/`BILAGA`/`OCR`/`BESLUT`, inte bara beskrivningen!) samt hela katalogposten inklusive **skaderekvisit** (`rakt` / `omvänt`) och `galler_inte`.
  - `agent.granska_sekretessandring()` läser upp till 5 000 tecken ur underlaget, har `maxLength: 900` (så svaret aldrig huggs av mitt i ett ord som *"Rätt lagr"*), och instrueras tydligt: sekretess gäller en identifierbar enskild (inte ämnet i sig); saknar texten uppgifter som pekar ut en elev/enskild ska AI:n instämma när markeringen tas bort; OSL 23:2 st. 2 har rakt skaderekvisit (offentlighet är huvudregeln).
  - **PT2b (beslut av användaren 2026-12-06 efter fynd på `handling 17`):** `granska_sekretessandring()` extraherar först strukturerade fakta i JSON-schemat (`identifierande_uppgifter`, `identifierbar_person`, `kansligt_innehall`, `har_kansligt_innehall`, `skal_stammer_med_handlingen`) **innan** `instammer` och `kommentar`. Reglerna i `SEKRETESS_ANDRING_SYSTEM`, `GRANSKNING_SYSTEM` och `content/chatt.md` klargör uttryckligen: (a) indirekt/kombinerad identifierbarhet (förnamn + klass eller förnamn + vårdnadshavarens namn/e-post = identifierbar elev), (b) även en *begäran om allmän handling* eller ett mejl omfattas av sekretess (t.ex. `OSL 23:2 st. 2`) när själva texten avslöjar kränkning/mobbning/utredning om en identifierbar elev, (c) personens skäl ska alltid prövas kritiskt mot handlingen — aldrig tas för gott, och (d) borttagande av `sekretess_falt` (`avsandare`/`mottagare`, 5 kap. 2 § OSL) när föräldranamn står bredvid känslig diarierubrik ska avstyrkas. Deterministisk skyddsspärr: om modellen själv konstaterat `identifierbar_person=true` + `har_kansligt_innehall=true` + `skal_stammer_med_handlingen=false` när all sekretess tas bort kan `instammer` aldrig bli `true`.
  - `content/chatt.md` får samma tydliga regel under *Bedöma fält & sekretess* så `Fråga AI` varken påstår att en anonym text (*"två elever i korridoren"*) måste vara sekretessbelagd eller släpper igenom en identifierbar kränkningsbegäran (`handling 17`).
  - `service.sekretess_forslag_spara()` tar bort tidigare `TVEKSAM_MARKERING` ur `ai_sakerhet_skal` när en ny sekretessprövning hittar ett lagrum.

- **PT3 AI-granskning och förslag på saklig formulering i Personalingångens anmälningsformulär (`formulera.py`, `eht.py`, `guide.py`, `anmal.html`, `app.js`, `app.css`, `docs/reference/http-api.md`).**
  - Ny funktion `formulera.anmalan_granska(text, sort="KRANKNING", samtal="")`: kör deterministiska kontroller (kort/otydlig text, misstänkt fel väg t.ex. olycka under kränkning, påminnelse om omedelbar orosanmälan till socialtjänsten vid misstanke om att barn far illa) plus valfri lokal språkmodell som granskar saklighet, värdeord/gissningar och saknade fakta (vem, när, var, vad som hände, vad vuxna gjorde) samt föreslår en saklig omformulering utan att hitta på fakta eller ta bort namn.
  - Ny väg `POST /lamna-in/anmal/granska`: kräver giltig Porten-session (`lamna_in`-kaka) eller giltig utkast-token (`token`), annars `403`. Hastighetsbegränsad per verifierad e-postadress (30/timme → `429`). Läser ingen databasinformation om elever eller ärenden och sparar ingenting. `400` med `X-Fel-Falt: vad` om texten är tom/för kort.
  - I `anmal.html` under `#anmal-vad`: knappen **Kontrollera och föreslå formulering (AI)** (`#btn-anmal-granska`, tydligt märkt som AI enligt AI-förordningen art. 50.1 — medvetet dokumenterat undantag från E3 precis som P6, uppdaterat i `tests/test_en_sida.py`), svarsruta `#anmal-granska-svar` med punkter att kontrollera, föreslagen formulering, **Använd förslaget** och **Återställ min text**. Blockerar aldrig inlämning om AI-stödet inte svarar.

- **PT4 Kompakt tabell *Nya taggar att godkänna* på Idag (`idag.html`, `app.css`).**
  - Kolumnen **Grupp** tas bort helt ur `#taggforslag` (4 kolumner kvar: *Tagg*, *AI:ns motivering*, *Får taggen*, *Åtgärd*).
  - **AI:ns motivering** är den bredaste kolumnen (`48 %`, `min-width: 18rem`) eftersom motiveringen oftast är den längsta texten; **Får taggen** är smalare och lagom kompakt (`26 %`, `min-width: 12rem`, beslut av användaren 2026-12-04).
  - **Godkänn** och **Avslå** ligger alltid på samma rad (`white-space: nowrap` + `inline-flex; flex-wrap: nowrap`), aldrig uppdelade på två rader.

- **PT5 Linjerad datumväljare med `?`-hjälp på ärendesidan (`arende.html`).**
  - På `/arenden/{id}` flyttas hjälptexten under `Datum (tomt = i dag)` (och `Klart senast`) från `<small>` under datumfältet till en `?`-ikon till höger om etiketten i `.etikett-rad` (precis som på `/skapa`), så att fälten bredvid varandra i `.tvakol` linjerar jämnt.

- **PT6 Mindre petig AI-granskning med hänsyn till valda elever (`formulera.py`, `eht.py`, beslut av användaren 2026-12-04).**
  - `formulera.anmalan_granska(text, sort, samtal, valda_namn=())`: prompten säger uttryckligen att ungefärlig tid alltid räcker (*"3 dec efter lunch"*, *"efter rasten"*, *"vid händelsen och efteråt"*) — kräv aldrig exakt klockslag — och att en plats som redan står i texten (t.ex. *"i korridoren på högstadiet"*) aldrig får kritiseras som saknad.
  - Redan valda elever (`valda_namn`) följer med in i kontrollen så att AI:n inte klagar på saknade elever när de redan är valda, men kan tipsa om att förtydliga *vem som gjorde vad* om flera elever är valda utan att skiljas åt i texten.

- **PT7 Skydd mot inaktuella AI-förslag utan sidlåsande popup (`app.js`, `app.css`, beslut av användaren 2026-12-04).**
  - Så fort användaren redigerar `#anmal-vad` (eller `#anmal-samtal`) efter en AI-kontroll märks det gamla svaret som inaktuellt (`.inaktuell`), knappen **Använd förslaget** inaktiveras så den aldrig kan skriva över nyskriven text, och en diskret inline-rad visar **Kontrollera din ändrade text (AI)**.
  - Om användaren redan kört AI-kontroll, sedan redigerat texten utan att kontrollera igen och klickar **Nästa / Fortsätt**, visas en lätt inline-fråga vid knappraden (**Kontrollera igen (AI)** eller **Gå vidare ändå**) — ingen sidlåsande popup vid `blur`.

- **PT8 Elev- och personalval direkt på steg 1 (bakom Porten) + AI-matchning + infoga namn i texten (`eht.py`, `anmal.html`, `app.js`, `app.css`, `docs/reference/http-api.md`, beslut av användaren 2026-12-04).**
  - Ny Porten-skyddad sökväg `GET /lamna-in/anmal/personer` (kräver Porten-session → `403` utan; döljer `skydd = 1`; max 60 sökningar/timme per verifierad e-post; loggar `READ` på `person` utan namn — samma säkerhetsregler som `/anmal/bekrafta/{token}/personer`).
  - På steg 1 (`Vad har hänt?`, bakom Porten) finns `<details id="anmal-person-ruta">` direkt under textrutan med sökning, klassknappar och valda personer. Beskrivningsrutan ovanför förblir alltid öppen och redigerbar.
  - Varje vald person-bricka har en knapp **`+ i texten`** som infogar namnet vid markören i `#anmal-vad`.
  - `POST /lamna-in/anmal/granska` matchar samtidigt fullständiga namn i `vad` mot aktiva icke-skyddade (`COALESCE(skydd, 0) = 0`) personer i skolregistret (`matchade_personer`) och returnerar `saknar_personer`. Matchade personer visas som snabbknappar `[Välj]` i AI-svaret; när inga personer valts eller matchats fälls `#anmal-person-ruta` ut automatiskt.
  - Valda `person_id` på steg 1 sparas i utkastet (`anmal_utkast` → `v["valda"]`) och följer med förifyllda till steg 2 (`/anmal/bekrafta/{token}`) och in i PDF-handlingen (PT1).

## Läget

| Steg | Status |
|---|---|
| Plan och Hindsight-initiativ | klar (`kp-a95bb8fa7c9d4eecae38d377fa38e54a`) |
| Röda tester (`tests/test_portal_handling_och_taggar.py`) | klar: 6 tester (PT1–PT5), röda före ändringen |
| Kod, mallar, CSS, JS och dokumentation (`PT1`–`PT5`) | klar (`eht.py`, `agent.py`, `api.py`, `chatt.py`, `content/chatt.md`, `service.py`, `formulera.py`, `guide.py`, `anmal.html`, `idag.html`, `arende.html`, `app.css`, `app.js`, `http-api.md`, `test_en_sida.py`) |
| Full testsvit och verklig Firefox-kontroll | klar (`2 356 passed`, Firefox PT1–PT5 + live Strata LLM gröna, 0 JS-fel) |
| Commit, push, deploy och live-kontroll (PT1–PT5) | klar (`1bd05aa`) |
| Röda tester + implementation (`PT6`–`PT8` + PT4 kolumnbredd) | klar (`formulera.py`, `eht.py`, `anmal.html`, `app.js`, `app.css`, `http-api.md`, `test_portal_handling_och_taggar.py`, `test_eht_anmal.py`) |
| Full testsvit och verklig Firefox-kontroll (`PT6`–`PT8` + PT4) | klar (`2 359 passed`, Firefox + live Strata LLM gröna, 0 JS-fel) |
| Commit, push, deploy och live-kontroll (`PT6`–`PT8` + PT4) | klar (`21c1432`) |
| PT2b: Skärpt sekretesskontroll (strukturerat faktautdrag före omdöme, indirekt identifierbarhet, begäran med känsligt innehåll, skyddsspärr) | klar (`agent.py`, `content/chatt.md`, `test_portal_handling_och_taggar.py`, `2 405 passed`, 6/6 live Strata-fall gröna) |
