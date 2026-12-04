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
  - När `valda` inte är tomt skriver `anmal_markdown()` avsnittet `## Berörda personer (angivna i anmälan)` med namn, roll (`elev`/`personal`) och klass/titel direkt efter anmälarens metadata och före `## Anmälarens egna ord` (som förblir ordagrant).
  - Gäller alla tre vägarna i `anmal_skapa()` (`Kränkning`, `Oro för barn eller elev`, `Olycksfall`).
  - `handling.beskrivning` och revisionsloggen innehåller fortsatt aldrig elevnamn (R2, R10).
  - I `anmal.html` och `app.js` förklarar hjälptexten under *Vilka gäller det?* att valda personer skrivs med i själva anmälan (handlingen), och sammanfattningen under *Stämmer det?* påminner om ingen person är vald ur registret.
  - Befintliga arkiverade PDF:er (t.ex. `handling 61` och `handling 69`) skrivs aldrig över (append-only).

- **PT2 Korrekt sekretesskontroll (`granska_sekretessandring`, `api.py`, `chatt.py`, `content/chatt.md`, `service.py`).**
  - Gemensam hjälpfunktion `agent.sekretess_kontroll_underlag(conn, handling_id)` som både `POST /api/handlingar/{id}/sekretess-kontroll` (`api.py`) och `chatt.py` använder: skickar alltid **dokumentets faktiska text** (`fil.extraherad_text` för `ORIGINAL`/`BILAGA`/`OCR`/`BESLUT`, inte bara beskrivningen!) samt hela katalogposten inklusive **skaderekvisit** (`rakt` / `omvänt`) och `galler_inte`.
  - `agent.granska_sekretessandring()` läser upp till 5 000 tecken ur underlaget, har `maxLength: 900` (så svaret aldrig huggs av mitt i ett ord som *"Rätt lagr"*), och instrueras tydligt: sekretess gäller en identifierbar enskild (inte ämnet i sig); saknar texten uppgifter som pekar ut en elev/enskild ska AI:n instämma när markeringen tas bort; OSL 23:2 st. 2 har rakt skaderekvisit (offentlighet är huvudregeln).
  - `content/chatt.md` får samma tydliga regel under *Bedöma fält & sekretess* så `Fråga AI` inte påstår att en anonym text (*"två elever i korridoren"*) måste vara sekretessbelagd.
  - `service.sekretess_forslag_spara()` tar bort tidigare `TVEKSAM_MARKERING` ur `ai_sakerhet_skal` när en ny sekretessprövning hittar ett lagrum.

- **PT3 AI-granskning och förslag på saklig formulering i Personalingångens anmälningsformulär (`formulera.py`, `eht.py`, `guide.py`, `anmal.html`, `app.js`, `app.css`, `docs/reference/http-api.md`).**
  - Ny funktion `formulera.anmalan_granska(text, sort="KRANKNING", samtal="")`: kör deterministiska kontroller (kort/otydlig text, misstänkt fel väg t.ex. olycka under kränkning, påminnelse om omedelbar orosanmälan till socialtjänsten vid misstanke om att barn far illa) plus valfri lokal språkmodell som granskar saklighet, värdeord/gissningar och saknade fakta (vem, när, var, vad som hände, vad vuxna gjorde) samt föreslår en saklig omformulering utan att hitta på fakta eller ta bort namn.
  - Ny väg `POST /lamna-in/anmal/granska`: kräver giltig Porten-session (`lamna_in`-kaka) eller giltig utkast-token (`token`), annars `403`. Hastighetsbegränsad per verifierad e-postadress (30/timme → `429`). Läser ingen databasinformation om elever eller ärenden och sparar ingenting. `400` med `X-Fel-Falt: vad` om texten är tom/för kort.
  - I `anmal.html` under `#anmal-vad`: knappen **Kontrollera och föreslå formulering (AI)** (`#btn-anmal-granska`, tydligt märkt som AI enligt AI-förordningen art. 50.1 — medvetet dokumenterat undantag från E3 precis som P6, uppdaterat i `tests/test_en_sida.py`), svarsruta `#anmal-granska-svar` med punkter att kontrollera, föreslagen formulering, **Använd förslaget** och **Återställ min text**. Blockerar aldrig inlämning om AI-stödet inte svarar.

- **PT4 Kompakt tabell *Nya taggar att godkänna* på Idag (`idag.html`, `app.css`).**
  - Kolumnen **Grupp** tas bort helt ur `#taggforslag` (4 kolumner kvar: *Tagg*, *AI:ns motivering*, *Får taggen*, *Åtgärd*).
  - **Får taggen** får betydligt mer bredd så handlingslänkarna blir läsbara utan smal radbrytning.
  - **Godkänn** och **Avslå** ligger alltid på samma rad (`white-space: nowrap` + `inline-flex; flex-wrap: nowrap`), aldrig uppdelade på två rader.

- **PT5 Linjerad datumväljare med `?`-hjälp på ärendesidan (`arende.html`).**
  - På `/arenden/{id}` flyttas hjälptexten under `Datum (tomt = i dag)` (och `Klart senast`) från `<small>` under datumfältet till en `?`-ikon till höger om etiketten i `.etikett-rad` (precis som på `/skapa`), så att fälten bredvid varandra i `.tvakol` linjerar jämnt.

## Läget

| Steg | Status |
|---|---|
| Plan och Hindsight-initiativ | klar (`kp-a95bb8fa7c9d4eecae38d377fa38e54a`) |
| Röda tester (`tests/test_portal_handling_och_taggar.py`) | klar: 6 tester (PT1–PT5), röda före ändringen |
| Kod, mallar, CSS, JS och dokumentation (`PT1`–`PT5`) | klar (`eht.py`, `agent.py`, `api.py`, `chatt.py`, `content/chatt.md`, `service.py`, `formulera.py`, `guide.py`, `anmal.html`, `idag.html`, `arende.html`, `app.css`, `app.js`, `http-api.md`, `test_en_sida.py`) |
| Full testsvit och verklig Firefox-kontroll | klar (`2 356 passed`, Firefox PT1–PT5 + live Strata LLM gröna, 0 JS-fel) |
| Commit, push, deploy och live-kontroll | klar |
