# Plan: Ärendetyp och 1-klicksflöde för begäran om radering enligt GDPR (2026-12-06)

Beslut: användaren 2026-12-06 (*"lägg till ett ärende som är att någon begär att ens personliga handlingar ska tas bort enligt gdpr. Eftersom vi inte kan det då de måste bevaras så ska det vara väldigt automatiserat svar på en sådan begäran. men förfrågan och svaret måste ändå registreras i ett ärende. Men gör det så enkelt som möjligt att hantera en sån förfrågan."*).

## Lagstöd (ur `docs/lagkallor/`)

- **29 kap. 16 f § skollagen** (`docs/lagkallor/skollag.txt`, rad 17476–17482, träder i kraft 2027-01-01):
  > *"En huvudman som avses i 15 § ska bevara och vårda allmänna handlingar så att rätten att ta del av dem kan tillgodoses i minst sju år. Handlingarna får dock gallras tidigare i samma utsträckning som är föreskrivet för motsvarande kommunal verksamhet i den kommun där huvudmannens verksamhet bedrivs."* (Från 2029 gäller arkivlagen.)
- **Artikel 17.3 b och d dataskyddsförordningen (GDPR)** (`docs/lagkallor/gdpr.txt`, rad 1549–1566):
  > Rätten till radering gäller inte i den utsträckning behandlingen är nödvändig *"för att uppfylla en rättslig förpliktelse som kräver behandling enligt unionsrätten eller enligt en medlemsstats nationella rätt … eller för att utföra en uppgift av allmänt intresse eller som är ett led i myndighetsutövning"* (17.3 b) eller *"för arkivändamål av allmänt intresse … enligt artikel 89.1"* (17.3 d).
- **Artikel 12.3 och 12.4 GDPR** (`docs/lagkallor/gdpr.txt`, rad 1283–1285):
  > Svar ska lämnas *"utan onödigt dröjsmål och under alla omständigheter senast en månad efter att ha mottagit begäran"*. Om den personuppgiftsansvarige inte vidtar åtgärder (avslår radering) ska den registrerade inom en månad informeras om (1) **orsaken till att åtgärder inte vidtagits**, (2) **möjligheten att lämna in ett klagomål till en tillsynsmyndighet (IMY)** och (3) **möjligheten att begära rättslig prövning**.
- **21 kap. 7 § OSL / `wiki/gdpr.md`:** Ärendets rubrik och revisionsloggen (`audit_logg`) får aldrig innehålla personnamn eller e-postadresser. Människan (registrator eller beslutsfattare) skickar alltid svaret med ett klick — AI:n fattar aldrig beslut (artikel 22 GDPR) och registratorn kan snabbt redigera svaret om begäran även berör uppgifter utanför allmänna handlingar (t.ex. samtyckesbaserade foton på webben).

## Regler (GR1–GR6)

- **GR1 — Ny ärendetyp `GDPR_RADERING` ("Begäran om radering (GDPR)"):**
  - Läggs till i `service.ARENDE_TYPER` (`src/diarium/service.py`), `handling.html` (*Starta nytt ärende*), `docs/reference/data-model.md`.
  - Vid skapande (`arende_skapa`) eller byte till `GDPR_RADERING` (`arende_andra`) sätts automatiskt tidsmål 1 kalendermånad framåt (`service.gdpr_tidsmal`) och `tilldelad_id` till skapande användare (eller första aktiva `ADMIN`).
  - Döljs i det öppna diariet (`/oppet`) på samma sätt som `BEGARAN_GDPR`: `GDPR_RADERING` läggs i `bladdra._DOLD_RUBRIK` och exkluderas i `bladdra._INTE_BEGARAN`.
- **GR2 — Två snabba vägar in (båda registrerar förfrågan i ärendet):**
  - **Väg A (från `/handlingar/{id}` → *Starta nytt ärende* → `Begäran om radering (GDPR)`):** Kopplar den inkomna handlingen direkt till det nya ärendet. Saknar handlingen ännu handlingstyp/process sätts process `1.2` och handlingstyp `Registerutdrag och begäranden enligt GDPR` (7 års bevarandetid enligt IHP) så att den aldrig hamnar på *"sparas för evigt"*. Omdirigerar till `/arenden/{id}#gdpr-radering` där avsändarens e-post och svaret redan är förifyllda.
  - **Väg B (från `/skapa` → *Nytt ärende* → `Begäran om radering (GDPR)`):** Visar tre enkla fält (`radering_kanal`, `radering_kontakt`, `radering_vad`). Lämnas rubriken tom används `"Begäran om radering enligt GDPR"`. Skapar ärendet OCH registrerar automatiskt förfrågan som en `INKOMMEN`, `ALLMAN` PDF-handling i ärendet (`process_kod = "1.2"`, `handlingstyp = "Registerutdrag och begäranden enligt GDPR"`, 7 år, `granskad_av` satt, `ai_vantar = 0`, neutral beskrivning, eventuell kontakt i `avsandare` med `OSL 21:7` på `avsandare`). Omdirigerar direkt till `/arenden/{id}#gdpr-radering`.
- **GR3 — 1-klicks förifyllt standardsvar på `/arenden/{id}`:**
  - Kortet `#gdpr-radering` visas högst upp på `/arenden/{id}` för `ADMIN` och `BESLUTSFATTARE` (aldrig `REVISOR` eller `EHT`).
  - Förifyller svaret direkt från `src/diarium/content/mallar/gdpr_radering_avslag.md` med ärendenummer, inkommet datum, begärda uppgifter, skolans dataskyddsombud (`_dso_text`), inloggad handläggare + huvudman och dagens datum, samt hämtar eventuell e-postadress ur den inkomna handlingens `avsandare`.
  - **`POST /api/arenden/{id}/gdpr-radering/besvara`** (`ADMIN`, `BESLUTSFATTARE`; 400 med `X-Fel-Falt` vid fel indata, 404 okänt ärende, 409 fel ärendetyp eller redan avslutat):
    1. Genererar PDF (`pdf_fran_markdown`) och registrerar svaret som `UPPRATTAD`, `ALLMAN`, `granskad_av = user["namn"]`, `ai_vantar = 0`, `process_kod = "1.2"`, `handlingstyp = "Registerutdrag och begäranden enligt GDPR"`, 7 års `bevaras_till`, neutral beskrivning `"Svar på begäran om radering – GDPR"`, eventuell mottagare skyddad med `OSL 21:7` på `mottagare`.
    2. Om `skicka_epost=1` och e-postservern är inställd (`epost.installd()`): skickar mejlet direkt via `epost.skicka` (vid sändfel rullas transaktionen tillbaka så användaren kan försöka igen eller ladda ner PDF:en manuellt). Om e-post inte är inställd registreras svaret ändå som PDF med ärligt kvitto om att ladda ner och skicka manuellt.
    3. Avslutar ärendet via `arende_avsluta` med neutral anteckning utan personuppgifter.
    4. Skriver endast PII-fria rader i `audit_logg`.
  - Efter avslut visar kortet en länk till den registrerade svarshandlingen och en direktknapp för att hämta svars-PDF:en.
- **GR4 — Juridisk mall (`gdpr_radering_avslag.md`):**
  - Kompletteras med artikel 17.3 d (arkivändamål av allmänt intresse) och artikel 12.4 (rätten att begära rättslig prövning i allmän domstol vid sidan av klagomål till IMY).
- **GR5 — Synlighet på Idag (`guide.py`):**
  - Öppet `GDPR_RADERING`-ärende visas i *Väntar på dig* som *"Begäran om radering `<nr>`: skicka standardsvar och avsluta"* med direktlänk till `/arenden/{id}#gdpr-radering`, och försvinner direkt när svaret skickas och ärendet avslutas.
- **GR6 — Konventioner & Dokumentation (`AGENTS.md` §5):**
  - Ny modul `src/diarium/gdpr_radering.py` registreras i `docs/reference/code-map.md`.
  - `POST /api/arenden/{id}/gdpr-radering/besvara` registreras i `guide.KLART_API` och `docs/reference/http-api.md`.
  - `GDPR_RADERING` dokumenteras i `docs/reference/data-model.md`.
  - Ingen inline-JS (liten platshållar-/standardrubrik-hantering i `src/diarium/static/app.js`).

## Status

| Del | Status | Anteckning |
|---|---|---|
| GR1: Ärendetyp `GDPR_RADERING`, tidsmål, tilldelning, `/oppet`-skydd | Klar | `service.py`, `bladdra.py`, `gdpr_radering.py` |
| GR2: Intag via `/skapa` och `/handlingar/{id}` | Klar | `api.py`, `skapa.html`, `handling.html`, `app.js` |
| GR3: Modul `gdpr_radering.py`, kort på `/arenden/{id}`, `POST .../besvara` | Klar | `gdpr_radering.py`, `api.py`, `ui.py`, `arende.html` |
| GR4: Mall `gdpr_radering_avslag.md` (art. 17.3 b/d, art. 12.4) | Klar | `content/mallar/gdpr_radering_avslag.md` |
| GR5: Idag-rad (`guide.py`) | Klar | `guide.py` (`att_gora`, `KLART_API`) |
| GR6: Tester (`tests/test_gdpr_radering.py`), docs, full svit, deploy | Klar | 2 463 tester gröna, driftsatt till demot |
