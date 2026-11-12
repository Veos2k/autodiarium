# Begäran i nivåer: bara det som behövs nu (2026-11-12, eftermiddag)

Användaren 2026-11-12: steget Samla handlingar på sidan för en begäran är fortfarande rörigt. Visa bara det som behövs,
när det behövs. Fäll ihop långa och ovanliga delar. Framhäv det man gör oftast och nästa steg.

Bygger på `2026-11-12_samla_handlingar_ux.md` (regel U1–U6). Den här planen ändrar bara mallar, CSS och tester.
Inga regler för vem som får se eller göra något ändras. Inga data ändras.

## Regler

- **N1 Instruktionerna bakom ?-ikonen.** På sidan för en begäran står instruktionerna bakom ?-ikonen vid rubriken
  (som på elevhälsans sidor), inte som en rad över sidan. Länkarna till hjälpen och rutinen finns kvar i rutan.
- **N2 Kort faktarad.** Under rubriken står bara Kom in, Klart senast, Ansvarig (och Överklagande när det finns).
  Typen och länken till ärendet står i en liten rad under rubriken. Läge tas bort: stegraden visar redan var begäran är.
- **N3 Tabellen visar bara kolumner som har något.** Kolumnen Ärende visas bara när någon handling ligger i ett annat
  ärende än begäran.
- **N4 Nästa steg syns mest.** Kortet Nästa steg har en färgad kant i stegets färg. Kryssrutorna för var man har sökt
  står på en rad. "Fortsätt senare" är en liten länk.
- **N5 Hjälp för sökningen är hopfälld med antal.** "Tidigare kontakt" och "Finns allt med?" är hopfällda kort.
  Rubriken visar hur många handlingar det gäller. Allt innehåll finns kvar ett klick bort.
- **N6 Kommentarer: läsa först, skriva vid behov.** Kommentarerna syns. Formuläret för en ny kommentar ligger bakom
  "Skriv en kommentar".

## Tester (röda först)

`tests/test_begaran_niva.py`: N1–N6 över HTTP, som Rita (ADMIN), plus att REVISOR fortfarande får 403 på sidan.

## Läget

| Steg | Status |
|---|---|
| Plan | klar |
| Röda tester | klar: `tests/test_begaran_niva.py`, 7 tester, röda före ändringen |
| Mallar och CSS | klar: `base.html` (flaggan `instruktion_ikon`), `begaran.html`, `app.css`, handboken `admin.md` |
| Fokuserade tester | gröna: 7 nya + 273 i alla filer som öppnar en begäran |
| Fullständig körning | full136: 1716 gröna |
| Deploy och kontroll live | klar: 432166d deployad, fyra tjänster aktiva, /halsa ok. Live: Rita (begäran 1) och Bo (begäran 2) ser ?-ikonen, faktaraden Kom in/Klart senast/Ansvarig, typraden, färgad kant och hopfälld kommentar. Revisorn får 403. |
