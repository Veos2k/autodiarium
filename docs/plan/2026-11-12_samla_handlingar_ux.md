# Begäran, steget Samla handlingar: tydligare sida (2026-11-12)

Användaren 2026-11-12, efter att ha öppnat en begäran som rektorn: "både text från AI och även själva sidan är dåligt
designad. Den behöver vara tydligare vad som ska göras nu, vilken text som tillhör vad och vad texterna beskriver samt
hur beskrivande texter visas. Nu blir det mycket text och det är svårt för användaren att följa rent grafiskt vad som
ska göras."

Gäller `src/diarium/templates/begaran.html` och `static/app.css`. Inga regler eller data ändras.

## Vad sidan visade (begäran 2026-0003, rektorn, inga handlingar hittade)

Uppifrån och ned, på en skärm som är 1280 punkter bred:

1. Rubriken "Ärende 2026-0003": säger inte att det är en begäran.
2. "Vad begär personen?" med AI-stödets sammanfattning, utan att det står att den är AI-stödets. Samma sammanfattning
   står en gång till när rutan fälls ut ("AI:ns sammanfattning: …").
3. Två länkar för ovanliga saker före uppgiften: "← Stämmer något inte? Tillbaka till Samla handlingar" (fel: begäran
   ÄR i Samla handlingar; länken visades för att registratorn hade bett rektorn ta hand om den) och "Det här är ingen
   begäran".
4. Nästa steg: "AI-stödet har letat men hittade inga handlingar", en knapp "Sök efter handlingar" som hoppar långt ned,
   och rutan "Inga handlingar finns" öppen, i fylld knappstil, med två textrutor "Var har du letat?", ett svarsbrev och
   ett beslut. Undantaget såg ut som huvudvägen.
5. Tidsgränsen (2 arbetsdagar kvar) och vem som är ansvarig: under Nästa steg, utan ram.
6. "Uppgifter om den som begär", utfällt med formulär och ombud: en hel skärm som inte behövs för att samla.
7. Handlingarna i begäran och sökningen: först på andra skärmen. AI-stödets sökning beskrivs här en gång till, med
   andra ord, i liten text.
8. Kommentarer sist. Där stod registratorns meddelande till rektorn ("Jag har också letat i rektors e-post …").

## Regler för sidan

- U1. Det man ska göra nu står först: handlingarna och sökningen, sedan hur man går vidare. Ovanliga vägar (tillbaka,
  ingen begäran, inga handlingar) är stängda tills man väljer dem, och står efter huvudvägen.
- U2. Det som AI-stödet har skrivit eller gjort står i en egen ruta med etiketten "AI-stödet", på ett ställe.
- U3. Fakta om begäran (sort, när den kom, tidsgränsen, ansvarig) står under rubriken, på en rad.
- U4. Ett meddelande från en kollega står nära rubriken, inte bara sist på sidan.
- U5. Förklarande text står i liten grå text direkt under det den förklarar, kort. Längre förklaringar bakom ?-ikonen.
- U6. Ett fält finns en gång. "Var har du letat?" fylls i på ett ställe och följer med både svaret och beslutet.

Tidigare beslut som står kvar: Vad begär personen först (2026-10-15), listan före Nästa steg (2026-10-09), båda
vägarna synliga (2026-09-27: "Inga handlingar finns" syns som knapp), en fylld knapp i taget (2026-10-20), raden
Nästa steg längst ned (2026-09-27), uppgifterna om personen sparas direkt (2026-09-27).

## Ändringar

| # | Ändring | Läge |
|---|---|---|
| 1 | Rubriken "Begäran 2026-0003". Raden med fakta (U3) under stegen | Klar |
| 2 | Kollegans senaste kommentar under Vad begär personen (U4) | Klar |
| 3 | AI-stödets sammanfattning märkt; dubbletten borta (U2) | Klar |
| 4 | I Samla handlingar står listan och sökningen alltid före Nästa steg, också när listan är tom (U1) | Klar |
| 5 | AI-stödets sökning i en ruta med etikett, en gång (U2). Raden i Nästa steg och knappen "Sök efter handlingar" borta | Klar |
| 6 | "Inga handlingar finns" stängd tills man väljer den eller ett svar är sparat (U1) | Klar |
| 7 | En ruta "Var har du letat?" för svaret och beslutet (U6) | Klar |
| 8 | Uppgifter om den som begär: stängd utom i Skicka; sammanfattningen visar namn och sätt (U1) | Klar |
| 9 | Tillbaka, ändra registreringen och Ingen begäran efter Nästa steg. "Tillbaka till Samla handlingar" visas inte när begäran redan är där | Klar |
| 10 | CSS: AI-rutan, faktaraden, meddelandet, hjälptexten | Klar |

## Läget

- 2026-11-12: alla ändringar klara. Nya tester i `tests/test_begaran_samla_ux.py` (8). `test_visuala_besked.py`:
  rutan Inga handlingar är stängd tills man väljer den (ändrat medvetet, regel U1). Granskat med skärmbilder: rektorn
  på 2026-0003 (Samla, ingen träff) och 2026-0001 (Pröva), registratorn på 2026-0002 (GDPR). Sidan i Samla är nu
  ungefär en och en halv skärm, förut mer än tre.
- 2026-11-12: hela sviten 1702 gröna (full134). Committad som 42a30eb, pushad, deployad på demon. Kontrollerat live
  som Bo på 2026-0003 och 2026-0001, som Rita på 2026-0002 och 2026-0003. Revisorn får 403 (oförändrat). Alla fyra
  tjänsterna aktiva, /halsa 200, inga fel i loggen.
