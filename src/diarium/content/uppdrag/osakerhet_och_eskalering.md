# Osäkerhet och eskalering

## Syfte
Veta när du ska stoppa och be en människa.

## Regler
1. **Osäker på klassning?** Klassa med bäst gissning, markera sekretess, eskalera.
2. **Osäker på sekretess?** Markera sekretess (säljer sig självt). Prövningen sker vid utlämnande ändå.
3. **Komplex begäran?** Eskalera till BESLUTSFATTARE.
4. **Tekniskt fel?** Eskalera till ADMIN.
5. **Larmkriterier uppfyllda?** Notifiera direkt, vänta inte.

## Eskalering via
- `notifiera(roll, handling_id, skal)` – för larm
- `utkast_skapa(typ="fragor", arende_id, text)` – för frågor till sökande
- `utkast_skapa(typ="beslut", arende_id, text)` – för beslutsutkast

## Aldrig
- Aldrig kontakta externa
- Aldrig skicka ut handlingar
- Aldrig radera eller ändra filer
