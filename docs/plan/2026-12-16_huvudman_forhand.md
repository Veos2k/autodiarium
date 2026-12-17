# Plan: Förhandsgranskning, ändring och granskningsbekräftelse före anmälan till huvudman

**Datum:** 2026-12-16 (beslut av användaren 2026-12-16)
**Syfte:** Innan rektorn skickar en anmälan om kränkande behandling till huvudman (`/eht/arenden/{id}#huvudman-ruta`) ska rektorn tydligt se **exakt** vad styrelsen kommer att se (förhandsgranskning på samma sida, utan namn), kunna ändra uppgifterna eller ompröva om det inte ska anmälas, och aktivt bekräfta att anmälan är granskad före utskick.

## Regler
1. **Exakt förhandsgranskning på samma sida (`#huvudman-forhand`):** `eht.huvudman_forhand(conn, arende)` bygger samma fält, alias och skolans steg som `/huvudman/{id}` (`huvudman_rad`) så rektorn ser exakt vad huvudman ser — aldrig namn eller fritext. Saknas deltagare visas en tydlig påminnelse med länk till `#deltagare`.
2. **Ändra innan utskick (`#huvudman-andra`):** Rektorn kan ändra `datum`, `allvar` (bland `LAG_ALLVAR`) och `utredning_startad` (`Ja`/`Nej`) direkt i formuläret före utskick; de granskade värdena sparas i både handlingen och `huvudman_anmalan`.
3. **Ompröva om det inte ska anmälas (`#huvudman-ej-anmala`):** När inget larm finns och anmälan inte är skickad kan rektorn (via `POST /api/eht/arenden/{id}/allvar` med kort skäl) ändra bedömningen till en nivå utanför `LAG_ALLVAR`, vilket tar bort kravet på anmälan till huvudman (`folj_lagen` → `ta_bort_onodig_anmalan`).
4. **Kräv granskningsbekräftelse (`#huvudman-granskad`):** Formuläret kräver ikryssad ruta (`granska_krav=1`, `granskad=1`) både i webbläsaren (`required`) och på servern (`400` med `X-Fel-Falt: granskad` om rutan saknas). Servern kräver `granskad=1` för varje POST, även ett tomt formulär. Uppgiftstabellens åtgärd länkar till `#huvudman-ruta` (**Granska och skicka**) så att granskningssteget inte kan kringgås.

## Status

| Del | Status |
|---|---|
| `huvudman_forhand`, overrides i `anmal_krankning`, nedåt-omprövning i `omprova_allvar` (`eht.py`) | Klar |
| Förhandsgranskning, ändringsdel, omprövning och kryssruta i `eht_arende.html` + `ui.py` + `app.css` + `app.js` | Klar |
| Tester (1866 passed) + visuell verifiering i Chrome på `https://alien.1-up.se/eht/arenden/23` | Klar |
