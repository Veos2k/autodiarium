# Slutgranskningen 2026-10-17: uppföljning av det som inte var klart

Källa: kontrollen av alla MEDEL-fynd mot koden 2026-12-07 (HEAD c27e132). Rättat 21, delvis 6, inte rättat 1.
Användaren bad 2026-12-07 att de sista rättas "på vanligt sätt". Testerna står i `tests/test_slutgranskning_uppfoljning.py`.

| # | Fynd | Vad som var kvar | Rättelse | Status |
|---|---|---|---|---|
| M5 | Godkänn markerade skrev över en tidigare granskning | `granska()` saknade villkoret | Bara handlingar utan en människas granskning ändras (AI-stödets automatiska godkännande får tas över). Annars 400 "redan godkänd" | Klar |
| M7 | Framtida datum vid ändring | Kontrollen togs bort i e68221a (testdatan har datum 2027) | Kontrollen är tillbaka, som vid registreringen. Den gäller bara ett nytt datum, så handlingar som redan har ett datum 2027 kan fortfarande ändras. Fem äldre tester sparade 2027-03-01 som nytt datum; de ställer nu klockan i `service` till 2027-06-01 (inga kontroller är svagare) | Klar |
| M11 | Ett mejl som inte går att läsa in hoppas över efter tre försök utan larm | Bara en rad i loggfilen | Tiden sparas i `installning.imap_hoppade`. Systemadminen ser antalet på Idag i 7 dagar. Inget ur mejlet sparas | Klar |
| M15 | Kodnyckeln (`DIARIUM_KOD_NYCKEL`) saknades i demon och i nya installationer | Nyckeln är frivillig | Systemadminen ser en punkt på Idag tills nyckeln är satt. Demon har en nyckel | Klar |
| M17 | Zip-skyddet räknade bara `word/ xl/ ppt/ content.xml` | Andra filer i paketet räknades inte | Alla filer i paketet räknas | Klar |
| M22 | Låg kontrast på stegnumren i mörka teman | 40 %-ytorna gav 3,9:1 i nio teman, och tomma steg hade `opacity: .75` | 30 % (minst 5,2:1 i alla 46 teman). Tomma steg har grå rubrik i stället för genomskinlighet. Testet räknar alla blandningar i `app.css` | Klar |
| M23 | Sidledes rullning vid 320 px | Inte mätt | Mätt i Chromium, 320 px, alla sidor som går att nå med länkar för sex roller. Ett block i `app.css` för skärmar under 400 px: långa ord bryts, rutnät i en kolumn, `min-width: 0` där innehållet tryckte ut. Efter rättelsen: 520 sidvisningar utan sidledes rullning. Inget pytest-test (Playwright finns inte i projektets miljö); mätskriptet körs för hand | Klar |
