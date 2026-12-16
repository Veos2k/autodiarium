# Plan: Snabb och robust AI-granskning av informationshanteringsplanen (IHP)

**Datum:** 2026-12-16 (beslut av användaren 2026-12-16)
**Bakgrund:** På en skarp installation tog AI-granskningen efter *Spara utkast* mycket lång tid och nådde till slut en tidsgräns vid omsparning, särskilt när bakgrundsagenten samtidigt klassade handlingar på samma lokala inferensmotor (t.ex. llamAmpere / llama.cpp).

## Grundorsaker
1. `ihp._llm()` saknade `max_tokens`, `reasoning_budget_tokens`, `DIARIUM_AI_TANK`/`DIARIUM_AI_NIVA` samt automatiskt omförsök utan tänkande (`enable_thinking: False`) vid `502`, tom `content` eller timeout (till skillnad från `agent.ask_llm()`).
2. `GRANSKA` skickade hela `plan` som ~34 000 tecken rå JSON (~11 000+ in-token med 88 handlingstyper och dubblettfält), vilket fick resonemangsmodellen att bränna budgeten i tankekedjan.
3. En ny sparning medan en gammal granskning fortfarande stod i `KOR` låste ut nya granskningar i 30 minuter i stället för att avbryta det föråldrade jobbet, och `httpx.ReadTimeout` sparade tomt felmeddelande (`""`).

## Regler
1. **Kompakt granskningssammanfattning (`ihp._kompakt_for_granskning`):** Bygg en koncis textversion av planen för `GRANSKA` (tar bort JSON-overhead, tomma fält och dubblettfältet `handlingstyper` när `typer` finns) så in-prompten krymper med ~38 % (34 915 → 21 750 tecken) utan att tappa lagkrav eller bevarandetider.
2. **Säkra gränser + automatiskt omförsök utan tänkande (`ihp._llm`):** Sätt `max_tokens = 8192`, `reasoning_budget_tokens = 2048` (GRANSKA) / `4096` (ANDRA), respektera `DIARIUM_AI_TANK`/`DIARIUM_AI_NIVA`, och använd ren OpenAI-kompatibel JSON (inga motorspecifika fält). Timeout `240 s` med tänkande; vid `502`, tom `content`, ogiltig JSON eller `httpx.TimeoutException` görs automatiskt ett omförsök med `enable_thinking: False` (`180 s`).
3. **Ersätt föråldrade jobb och rensa fastnade (`ihp.starta_ai`, `_kor_ai`, `ai_narvaro.jobb_ihp`):**
   - `KOR`-jobb äldre än 10 minuter markeras automatiskt `FEL` med tydlig svensk text.
   - När ett nytt `GRANSKA`-jobb startas för en ny `plan_hash` markeras eventuellt pågående `GRANSKA`-jobb med gammal `plan_hash` som `AVBRUTEN`.
   - `_kor_ai` skriver bara resultat om jobbet fortfarande är `KOR` och översätter timeout/nätverksfel till tydliga svenska felmeddelanden.

## Status

| Del | Status |
|---|---|
| Plan och röda tester (`tests/test_ihp_ai_robust.py`) | Klar |
| Kompakt granskningstext, robust `_llm()`, jobbhantering (`ihp.py`, `ai_narvaro.py`) | Klar |
| Full testsvit (1872 passed) + driftsättning + tagg `v2026.12.16.6` | Klar |
