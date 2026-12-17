# Plan: E-postfilter och karantän ("Bortsorterad e-post") före diariet

**Datum:** 2026-12-16 (beslut av användaren 2026-12-16)
**Lagstöd:** 29 kap. 16 e § skollagen (Lag 2026:716) och 5 kap. 1 § fjärde stycket OSL — allmänna handlingar som uppenbart är av ringa betydelse för verksamheten behöver varken registreras eller hållas ordnade.

## Bakgrund
Skolans diarieadress fungerar samtidigt som inläsningsadress (IMAP) och finns ibland i system som Nextcloud eller i skolans e-postlistor (`alla@…`). I dag registrerar `watch.py` varje sådant mejl direkt som en numrerad `handling`, vilket tvingar registratorn att använda *Makulera felregistrering* (med obligatorisk 10-teckensmotivering och permanenta rader i diarium, logg och gallringsjournal).

## Regler
- **EF1 — Ignoreringsregler före diarieföring (`epost_ignorera`):** Registrator (ADMIN) och systemadmin (SYSADMIN) kan lägga till och ta bort regler för:
  - `avsandare` (exakt e-postadress, t.ex. `nextcloud@skolan.se`)
  - `doman` (avsändardomän, t.ex. `notify.example.com`)
  - `mottagare` (adress i `To`, `Cc`, `Delivered-To` eller `List-Id`, t.ex. `alla@skolan.se` eller listdomänen `alla.skolan.se`; List-Id normaliseras utan `<...>` och en e-postregel matchar även listformen `alla.skolan.se`)
  - `amne` (ord/fras i ämnesraden, skiftlägesokänsligt, t.ex. `[Nextcloud]`)
  Matchande mejl hoppas över **före** `ingest()`, får inget diarienummer, markeras lästa i IMAP och räknas bara i en enkel totalsiffra (`epost_ignorerade_antal`).
- **EF2 — Automatisk karantän före diariet (`epost_karantan`):** När `epost_karantan_pa` är aktivt (standard: på) fångas mejl som *inte* matchar en ignoreringsregel men har tydliga tecken på automatiska systemmejl eller massutskick (`Auto-Submitted`, `Precedence: bulk/list/junk/auto_reply`, `List-Id`/`List-Unsubscribe`, `X-Auto-Response-Suppress`, eller automatisk avsändaradress som `noreply@`, `no-reply@`, `nextcloud@`, `notifications@`, `mailer-daemon@`) upp i tabellen `epost_karantan` (rå `.eml` i `Store`, inget diarienummer). Vanliga mejl från människor går rakt in i diariet som förut.
- **EF3 — Enkel hantering på Idag för ADMIN och SYSADMIN:**
  - Väntande karantänmejl syns i *Väntar på dig* (fas `Ta emot`) och i kortet **Bortsorterad e-post** (`#epost-karantan`, öppet när något väntar, ihopfällt när tomt) på **Idag**.
  - Tre en-klicksåtgärder per mejl (plus *Släng alla* vid 2+ mejl):
    1. **Släng** — raderar karantänraden och filen ur `Store` (om ingen `fil`-rad använder den), inget diarienummer, ingen makulering.
    2. **Släng och ignorera avsändaren** — slänger mejlet och lägger automatiskt till `avsandare`-regeln så avsändaren hoppas över framöver.
    3. **Ta in i diariet** — diarieför mejlet via `intake.ingest()` med ursprunglig `inkom_at` (IMAP `INTERNALDATE`) bevarad.
  - Direkt i samma kort på Idag finns en utfällbar panel **Ignorerade avsändare och regler** (`#epost-regler`) där ADMIN/SYSADMIN kan lägga till och ta bort regler utan att lämna Idag. Samma karantän-inställning och snabblänk finns under *Inställningar → E-post*.
- **EF4 — Behörighet och logg utan personuppgifter:** Alla 6 `/api/epost-filter/...`-vägar kräver `ADMIN` eller `SYSADMIN` (403 för BESLUTSFATTARE, REVISOR, EHT, HUVUDMAN; 401 för oinloggad). `audit_logg` registrerar åtgärden utan personnamn, e-postadresser eller ämnesrader från slängda mejl.

## Status

| Del | Status |
|---|---|
| Plan och röda tester (`tests/test_epost_filter.py`) | Klar |
| Schema (`epost_karantan`) och `src/diarium/epost_filter.py` | Klar |
| Koppling i `watch.py` (`_imap_hamta` och `poll_imap`) | Klar |
| API-vägar, `guide.py`, Idag-kort (`idag.html`) och *Inställningar → E-post* | Klar |
| Referensdokumentation (`http-api.md`, `code-map.md`, `data-model.md`) + full testsvit (`1875 passed`) + deploy + tagg `v2026.12.16.8` | Klar |
