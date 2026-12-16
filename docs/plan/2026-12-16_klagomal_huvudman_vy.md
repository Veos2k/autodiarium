# Plan: Tydlig beslutsvy för huvudman i klagomål + läsbar klagomålstext + skriftligt besked

**Datum:** 2026-12-16 (beslut av användaren 2026-12-16)
**Syfte:** När en styrelseledamot (`HUVUDMAN`) öppnar ett klagomål (`/klagomal/{id}`, t.ex. `/klagomal/21`) ska hen på några sekunder förstå:
1. Vad styrelsen ska göra just nu i klagomålet.
2. Vad **själva klagomålet** handlar om — inklusive den faktiska, tvättade klagomålstexten (inte bara kategorinamn).
3. Vad **skolan har gjort och svarat** (rektorns yttrande, frågor & svar, ev. återrapport).
4. Hur styrelsen **fattar beslut** och **skickar det skriftliga beskedet till klaganden** (skollagen 4 kap. 8 §).

## Regler
1. **Själva klagomålstexten synlig utan namn (`klagomal.py`, H1/H5/H6):**
   - `_klagomal_handling_texter(conn, arende_id)` extraherar beskrivningstexten ur inkomna/inlämnade klagomålshandlingar (inte `underlag_handling_id` eller `beslut_handling_id`). Avsändar- och kontaktrader i mallen (t.ex. `- Anmälare (personal): …`, `From:`) tas bort innan texten går in i `_kallor()` under nyckeln `t{handling_id}`.
   - För `HUVUDMAN` visas bara tvättad och registratorsgodkänd text (eller `VANTAR`), aldrig namn eller kontaktuppgifter (H1/H5/H6). För `REVISOR` visas ingen fritext (B5/P3-IMP-14). Texten ingår också i `underlag_markdown` under *Bakgrund*.
2. **Beslutsfokuserad omdesign av `/klagomal/{id}` (`_klagomal_huvudman.html`, `klagomal_sida.html`, `app.css`):**
   - **Överst (`#klagomal-fokus`):** Kompakt läges- och åtgärdskort som direkt säger vad som väntar på styrelsen nu med direktknapp + hopfällbar processtidslinje (`#klagomal-process`, innehåller `ol.klagomal-steg.steg-tidslinje`).
   - **1. Själva klagomålet (`#klagomal-innehall`, alltid öppet):** Faktarad (vad det gäller, enhet, årskurs, inkom, kanal, alias när deltagare finns) + själva klagomålstexten i en tydlig läsruta (`#klagomal-text`).
   - **2. Vad skolan har gjort och svarat (`#klagomal-skolan`):** Rektorns yttrande (alltid direkt läsbart när det finns), frågor & svar (synliga när de finns), begäran om yttrande / anteckning av muntligt yttrande samt ev. återrapport & bedömning.
   - **3. Styrelsens beslut och besked (`#klagomal-beslut-sektion`):** Underlag, beslut, skriftligt besked till klaganden och avslut samlade i direkt ordning.
   - **4. Beredning, jäv och handlingar (`#klagomal-forvaltning`):** Hopfällda kort för Beredare, Jäv, Dokument och Kronologi (öppnas bara när just det steget står på tur).
3. **Skriftligt besked till klaganden (`aterkoppla`, `besked_text`, `besked_satt`, beslut av användaren 2026-12-16):**
   - Nya kolumner i `klagomal`: `besked_text TEXT`, `besked_satt TEXT` (`'EPOST'`, `'REGISTRATOR'`, `'MANUELL'`).
   - Styrelsen kan granska/redigera en förifylld beskedstext i formuläret `#klagomal-besked-form`:
     - Om klaganden har e-post i `klagomal.kontakt` (aldrig synlig för `HUVUDMAN`, H6) och e-post är inställd kan styrelsen välja att **Autodiarium mejlar beskedet direkt till klaganden**. Misslyckas utskicket eller saknas e-post faller det tillbaka på registratorn.
     - Styrelsen kan välja **Spara besked och meddela registratorn att skicka** (notis `klagomal_besked_skicka` till `ADMIN`).
     - Styrelsen kan markera **Klaganden har redan fått beskedet på annat sätt** (bakåtkompatibelt med befintligt `steg=aterkoppling`).
   - Beskedstexten sparas i beslutshandlingen (`beslut_handling`) och tvättas via `_kallor()` (nyckel `"besked"`). Aldrig personnamn eller e-post i `audit_logg`.

## Status

| Del | Status |
|---|---|
| Plan och röda acceptanstester (`tests/test_klagomal_huvudman_vy.py`) | Klar |
| Schema, migrering, extrahering/tvätt av klagomålstext och `aterkoppla` (`db.py`, `klagomal.py`, `klagomal_rutter.py`, `service.py`, `data-model.md`) | Klar |
| Omdesignad styrelsevy (`_klagomal_huvudman.html`, `klagomal_sida.html`, `_klagomal.html`, `app.css`) | Klar |
| Tester (1868 passed) + driftsättning + Chrome-kontroll på `/klagomal/21` | Klar |
