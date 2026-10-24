# Rektorns steg, och Utred fylls i direkt med Frågor ihopfällda (2026-10-24)

Från användaren 2026-10-24: "Steget där det står att det ska anmälas till huvudmannen är inte EHT:s uppgift utan det
måste göras av rektorn. Den kan stå kvar i Uppgifter, men kan enbart godkännas från rektorns login. Steg 3 Utred vad
som hänt.. kan direkt fyllas i av AI:n och initialt kan Frågor att ställa vara ihopfälld och bara fällas ut om man
aktivt väljer en utökad utredning och då kan AI föreslå ytterligare frågor. Men initialt ska bara allt annat fyllas i
med information från tidigare steg."

## Uppgifter

- [x] F1 Anmäl till huvudmannen (ANMAL_HUVUDMAN, ANMAL_HUVUDMAN_FRANVARO, eht_mallar.REKTORNS): bara rektorn
  (BESLUTSFATTARE) skickar, sparar utkast och ber AI-stödet fylla i; andra får 403. Andra ser formuläret låst med
  "Rektorn gör det här steget". I uppgiftslistan: "Rektorn gör den" i stället för Fyll i, och Nästa hoppar över steget
  för den som inte är rektor.
- [x] F2 Utred fylls i direkt: AI-stödet fyller i allt utom frågorna (eht_mallar.grund_falt: AI-fälten utan fragor, och
  vad, bedömning och motivering) utifrån anmälan och de tidigare stegen. I bakgrunden när någon tar ärendet eller sätts
  som ansvarig, och när ett steg i ärendet är gjort (eht_ai.fyll_arende: Utred först; ett utkast som AI-stödet skrev och
  ingen människa har sparat fylls i igen med det nya underlaget). Sidan säger när AI-stödet fyller i just nu.
- [x] F3 Frågor att ställa är ihopfällda under "Utökad utredning" (öppen bara när det finns frågor). Där föreslår
  AI-stödet frågor, eller fler frågor (de som finns står kvar). Fyll i utifrån svaren finns kvar.

## Logg
- F1–F3 gjorda. eht_mallar.REKTORNS, bara_rektorn, grund_falt, fragor_falt. eht_ai.fyll_arende (PAGAR, GRUND_RAD,
  FLER_FRAGOR_RAD, steg fragor lägger till). api._fyll_direkt efter /ta, /api/arenden (elevärende), /tilldela och ett
  skickat steg. Mallen: details#utokad, #fragor-steg, #rektorns-steg, #ai-pagar; ärendesidan "Rektorn gör den".
  Tester: test_eht_rektorns_steg.py, test_eht_utred_steg.py (omskrivet), ändrade tester med skäl.
- Klart: f7aafec (full68: 1471 passed), driftsatt. Prov med riktig AI: utredningen i ärende 15 fylldes i på 86 s, utan frågor; kontrollen tog bort ett påstående som inte stod i underlaget.
