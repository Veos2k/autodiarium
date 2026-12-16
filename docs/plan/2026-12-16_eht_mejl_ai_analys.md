# Plan: AI-analys och deltagarförslag för elevärenden från e-post/inkomna handlingar

**Datum:** 2026-12-16 (beslut av användaren 2026-12-16)
**Bakgrund:** När en kränkningsanmälan kommer in via e-post (t.ex. ärende `2026-0023` på demon) skapar `elevarende_fran_larm()` ett `KRANKNING`-ärende utan `anmalan_data`. Därför kördes aldrig `eht_ai.sortera_anmalan()`, avsändare och oregistrerade namn tappades bort, `allvar` förblev `NULL` och uppgifter/förslag saknades tills någon manuellt fyllde i allt.

## Regler
1. **Enhetligt flöde med `/anmal`:** `elevarende_fran_larm()` sparar underlaget i befintliga `arende.anmalan_data` (`original`, `kalla`, `avsandare`, `anmalare`, `roll`, `at`, `handling_id`) så att `eht_ai.sortera_anmalan()` kan analysera ärendet direkt.
2. **Inga externa kompletteringslänkar:** `epost` sätts *inte* i `anmalan_data` för externa mejl (om inte avsändaren är aktiv personal), så `eht_komplettera.kan_fraga()` skickar aldrig interna länkar till vårdnadshavare.
3. **Snabb sortering i agentens slinga:** `agent.py` kör `eht_ai.sortera_alla()` i den vanliga körslingan (inte bara kl. 02.00 i nattjobbet), och `sortera_alla()` fångar även redan skapade öppna `KRANKNING`-ärenden som har en inkommen handling med `ai_larm = 'krankning'` men saknar `anmalan_data` (bakåtkompatibelt med befintliga ärenden som `2026-0023`).
4. **Oregistrerade namn och avsändare (`ai_okopplade`):** Namn som AI-stödet hittar i texten (verifierade mot källtexten, aldrig påhittade) men som inte matchar någon i `person`-registret sparas i `anmalan_data["ai_okopplade"]` och visas under **Deltagare** med en 1-klicksknapp (**Lägg till som deltagare**) som skickar till `POST /api/arenden/{id}/deltagare` som inloggad människa (AI lägger aldrig till okopplade deltagare själv).
5. **Tydlig presentation i EHT:** `#anmalan` visar rubriken **Anmälan via e-post** (eller **Anmälan från inkommen handling**), visar **Inskickad av** i AI-sorteringen, och när `allvar` fylls i av AI-sorteringen aktiveras **Anmälan till huvudman** automatiskt.

## Status

| Del | Status |
|---|---|
| `elevarende_fran_larm` + `forbered_anmalan_fran_handling` i `eht.py` | Klar |
| `anmal_koppla_personer` (`ai_okopplade`) + `sortera_anmalan` / `sortera_alla` i `eht_ai.py` | Klar |
| Direkt sortering i `agent.py` | Klar |
| UI i `ui.py` + `eht_arende.html` | Klar |
| Tester + verifiering på `https://alien.1-up.se/eht/arenden/23` | Klar (`1853 passed`, verifierat live med Chrome-skärmbild) |
