# Plan: Förhandsgranskning, ändring och granskningsbekräftelse före anmälan till huvudman

**Datum:** 2026-12-16 (beslut av användaren 2026-12-16)
**Syfte:** Innan rektorn skickar en anmälan om kränkande behandling till huvudman (`/eht/arenden/{id}#huvudman-ruta`) ska rektorn tydligt se **exakt** vad styrelsen kommer att se (förhandsgranskning på samma sida, utan namn), kunna ändra uppgifterna eller ompröva om det inte ska anmälas, och aktivt bekräfta att anmälan är granskad före utskick.

## Regler
1. **Exakt förhandsgranskning på samma sida (`#huvudman-forhand`):** `eht.huvudman_forhand(conn, arende)` bygger samma fält, alias och skolans steg som `/huvudman/{id}` (`huvudman_rad`) så rektorn ser exakt vad huvudman ser — aldrig namn eller fritext. Saknas deltagare visas en tydlig påminnelse med länk till `#deltagare`.
2. **Ändra innan utskick (`#huvudman-andra`):** Rektorn kan ändra `datum`, `allvar` (bland `LAG_ALLVAR`) och `utredning_startad` (`Ja`/`Nej`) direkt i formuläret före utskick; de granskade värdena sparas i både handlingen och `huvudman_anmalan`.
3. **Ompröva om det inte ska anmälas (`#huvudman-ej-anmala`):** När inget larm finns och anmälan inte är skickad kan rektorn (via `POST /api/eht/arenden/{id}/allvar` med kort skäl) ändra bedömningen till en nivå utanför `LAG_ALLVAR`, vilket tar bort kravet på anmälan till huvudman (`folj_lagen` → `ta_bort_onodig_anmalan`).
4. **Kräv granskningsbekräftelse (`#huvudman-granskad`):** Formuläret kräver ikryssad ruta (`granska_krav=1`, `granskad=1`) både i webbläsaren (`required`) och på servern (`400` med `X-Fel-Falt: granskad` om rutan saknas). Servern kräver `granskad=1` för varje POST, även ett tomt formulär. Uppgiftstabellens åtgärd länkar till `#huvudman-ruta` (**Granska och skicka**) så att granskningssteget inte kan kringgås.

## Tillägg 2026-12-22 (AH1): huvudmannen får veta vad som har hänt

Användaren 2026-12-22: "If that is the only thing the huvudman sees a lot of information is missing, like what the anmälan is
actually about!?" Att utelämna texten var seniorns val 2026-10-24, med frågan ställd men aldrig besvarad. Huvudmannen ska
utreda (6 kap. 10 a §) och behöver veta vad som hände (`2026-11-12_huvudmannen_anonymt.md`, Varför). Detaljerna är förslag.

| Id | Regel |
|---|---|
| AH1 | Anmälan har också *Vad har hänt?*, *Vad har skolan gjort hittills?*, var och hur. Förslaget kommer ur steget Dokumentera (annars ur anmälan), med alias i stället för namn. Bara den text som rektorn själv har sett och skickat går till huvudman |
| AH2 | Koden stoppar en text som har ett namn ur ärendet eller registret, en klass, telefon, e-post eller personnummer. I regel H5 läser AI-stödet sist; här läser och godkänner rektorn den exakta texten i stället. Ett namn som varken står i ärendet eller i registret kan bara rektorn hitta |
| AH3 | Allt i rutan är det huvudmannen ser. Rektorns egna länkar står under rutan. I löpande text står "huvudmannen" i hela appen; knappar, rubriker och namn heter "huvudman" (beslut av användaren 2026-12-22, `docs/reference/ui-conventions.md`) |
| AH4 | Deltagare som inte finns i skolregistret står med bokstav (Elev A) i stället för att saknas (regel H4) |
| AH5 | Frånvaro: *Kort om läget*, som rektorn redan måste skriva, visas nu för huvudmannen, med samma kontroll |
| AH6 | Huvudmannen och revisorn får inte se elevens kön (användaren 2026-12-22: "any mention of gender should be avoided"). Koden byter orden i allt de läser (`eht_anonym.utan_kon`, i `tvatta`): han och hon blir hen, pojken blir eleven, son blir barn. Kopior från före beslutet byts när de visas. Skriver rektorn ett sådant ord i anmälan stoppas den. AI-stödet skriver så från början (`eht_ai.HEN`), också i elevhälsans egna formulär |
| AH7 | Rektorn kan ändra *Hur?* före utskicket. AI-stödet ombeds inte att skriva datum i stället för "i går": provat 2026-12-22, det räknade fel på år och dag. *När hände det?* räcker |
| AH8 | Samma sak i allt AI-stödet skriver i ett elevärende, i tjänsteanteckningar, anmälningar, klagomål och beskrivningar, inte bara det huvudmannen läser (användaren 2026-12-22: "for the entire description as it could reveal or be hard to mask in a begäran"). Koden byter orden innan texten sparas eller föreslås (`eht_anonym.utan_kon_ai`), också i citat. Namnen står kvar i skolans egna texter. Det en människa skriver själv ändras inte, och inte heller den ursprungliga anmälan eller texten i en begäran |
| AH9 | Skriver någon själv han, hon, son eller flicka i ett fält om en elev står en kort påminnelse under fältet (användaren 2026-12-22). Den stoppar ingenting och ändrar ingen text (`data-hen` i `app.js`, orden från `eht_anonym.KON_ORD`) |

Kvar för rektorn att se: ord som också betyder annat ("mor", "far", "modern", "man") byts inte.

## Status

| Del | Status |
|---|---|
| `huvudman_forhand`, overrides i `anmal_krankning`, nedåt-omprövning i `omprova_allvar` (`eht.py`) | Klar |
| Förhandsgranskning, ändringsdel, omprövning och kryssruta i `eht_arende.html` + `ui.py` + `app.css` + `app.js` | Klar |
| Tester (1866 passed) + visuell verifiering i Chrome på `https://alien.1-up.se/eht/arenden/23` | Klar |
| AH1–AH9 (2026-12-22) | Klar |
