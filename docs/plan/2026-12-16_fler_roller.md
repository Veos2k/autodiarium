# Plan: Flera roller per användare och snabbt rollbyte i menyn

**Datum:** 2026-12-16 (beslut av användaren 2026-12-16)
**Syfte:** En och samma person på en liten skola kan ha flera roller (t.ex. systemadmin + huvudman, eller registrator + EHT). Systemadministratören ska kunna lägga till och ta bort roller för en användare under Inställningar, och en användare med flera roller ska snabbt kunna växla aktiv roll direkt från sidhuvudet (på samma sätt som systemadminens *Visa som*) med en tydlig markering av vilken roll som är aktiv.

## Regler
1. **Datamodell (`db.py`, `data-model.md`):**
   - `anvandare.roll` behålls som primär roll (100 % bakåtkompatibelt).
   - Ny tabell `anvandare_roll(anvandare_id, roll)` lagrar användarens extra roller.
   - Ny kolumn `session.aktiv_roll TEXT` lagrar vald aktiv roll i pågående webbläsarsession (`NULL` = primär roll).
   - `auth.anvandarens_roller(conn, anvandare_id, primar_roll)` returnerar alla unika roller i fast ordning (`SYSADMIN`, `ADMIN`, `BESLUTSFATTARE`, `REVISOR`, `EHT`, `HUVUDMAN`).
2. **Hantera roller under Inställningar (`api.py`, `ui.py`, `installningar.html`):**
   - Endast `SYSADMIN` (`require_sysadmin`):
     - `POST /api/anvandare/{id}/roller/lagg-till` (fält `roll`): lägger till en extra roll på användaren; `400` om ogiltig eller redan tilldelad.
     - `POST /api/anvandare/{id}/roller/ta-bort` (fält `roll`): tar bort en roll; `400` om bara 1 roll finns kvar eller om man försöker ta bort sin egen `SYSADMIN`-roll; `409` om det är sista aktiva systemadminen. Om primärrollen tas bort befordras första kvarvarande rollen till `anvandare.roll` och `far_besluta` uppdateras vid behov. Pågående sessioner med den borttagna `aktiv_roll` nollställs direkt.
   - All ändring loggas i `audit_logg` utan personnamn.
3. **Snabbt rollbyte och tydlig aktiv-roll-markering (`auth.py`, `api.py`, `base.html`, `app.css`):**
   - `POST /api/byta-roll` (fält `roll`): tillgänglig för inloggade användare i alla roller (tillåten i `EHT_VAGAR`, `HUVUDMAN_VAGAR`, passerar `revisor_grind`, stoppad i `visa-som`-läge). Kontrollerar att användaren har rollen (annars `403`), sparar `session.aktiv_roll`, loggar bytet och skickar `HX-Redirect: /` (som leder vidare till `/eht` resp. `/huvudman` för de rollerna).
   - När användaren har fler än en roll (`user.roller | length > 1`) och inte är i `visa-som`-läge:
     - Sidhuvudets kontopill visar aktiv roll (`#aktiv-roll-etikett`) och öppnar kontomenyn med listan **Byt roll** (`#byt-roll-rubrik`).
     - Överst i huvudinnehållet syns en kompakt, tydlig rad (`#aktiv-roll-notis`): **Aktiv roll: `<Roll>`** med direktknappar för att byta till övriga roller.
   - Behörighetsgränser (`require_role`, `require_sysadmin`, `eht_grind`, `revisor_grind`) följer alltid den **aktiva** rollen.

## Status

| Del | Status |
|---|---|
| Plan och röda acceptanstester (`tests/test_fler_roller.py`) | Klar |
| Schema, migrering, `auth.py`, API-rutter, `guide.py`, referensdokument | Klar |
| UI i `installningar.html`, `base.html`, `app.css` | Klar |
| Tester (1869 passed) + driftsättning + Chrome-kontroll + tagg | Klar |
