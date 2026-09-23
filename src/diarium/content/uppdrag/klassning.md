# Klassning

## Syfte
AI:n klassar inkommande handlingar enligt P1 i designen. Klassningen avgör hur handlingen hanteras resten av processen.

## När
Vid varje inkommande handling via e-post, brev, skanning eller uppladdning i UI.

## Verktyg i ordning
1. `klassa_kontrollera` – verifiera att AI:n klassat korrekt
2. `tagg_foresla` – föreslå taggar baserat på klassning

## Regler
- Avsikt: inkommen handling, TF-begäran (→ P2), GDPR-begäran (→ P8) eller ej allmän handling
- Status: allmän handling, ringa betydelse eller före 2027
- Beskrivning: sekretessfri, max 80 tecken, inga namn eller hälsouppgifter
- Sekretessmarkering med lagrum och fält som ska döljas
- Koppla till ärende (befintligt, nytt eller samlingsärende)

## Specialfall
- Larmkriterier (hot, våld, kränkande behandling, oro för barn): notifiera rektor direkt, aldrig detaljer i beskrivning
- Ej allmän handling: karantän 30 dagar, sedan raderas
- Ringa betydelse (sms om hämtningstid, bokningsmejl): raderas när Admin bekräftat
- Osäkert inkomstdatum: sätts flagga
- Handling före 2027: annan reglering (SL 29:16-16f)
- Vidarebefordrad e-post: använd originalets Date, ej vidarebefordringsdatum

## Mallar
Beskrivningen skrivs efter ett mönster. Sök med `mall_sok(kategori="beskrivning", fraga=...)` och följ mönstret och reglerna i mallen. Exempel:
- `beskrivning_anmalan_krankning`
- `beskrivning_elevhalsa`
- `beskrivning_personalarende`
- `beskrivning_begaran_allman_handling`
- `beskrivning_ovrigt` (sista utväg)

## Taggar
Använd bara godkända taggar och ange slug, till exempel `tagg_satt(handling_id, ["begaran-om-allman-handling"])`.
Välj minst en tagg för dokumenttyp, ämne och verksamhet. Finns ingen passande tagg: föreslå en med `tagg_foresla`.
- facett `dokumenttyp`: hämta med `tagg_lista(facett="dokumenttyp")`
- facett `amne`: hämta med `tagg_lista(facett="amne")`
- facett `verksamhet`: hämta med `tagg_lista(facett="verksamhet")`
- facett `kanal`: hämta med `tagg_lista(facett="kanal")`

## Rätt och fel
- **Rätt:** "Begäran om utlämnande av protokoll 2025"
- **Fel:** "Mejl från Anna om elevens sjukdom" (innehåller namn + hälsa)
- **Rätt:** "Anmälan enligt 6 kap. 10 § skollagen"
- **Fel:** "Anna anmäler att elev X mobbas av elev Y" (detaljer i beskrivning)
- **Rätt:** Sekretessmarkering OSL 23:2 för elevhälsoupplägg
- **Fel:** Sekretessmarkering utan lagrum
- **Rätt:** "Svar till begäran 1234"
- **Fel:** "Svar till Anna" (namn i beskrivning)
- **Rätt:** "Protokoll styrelse 2025-03-15"
- **Fel:** "Protokoll med diskussion om personal" (för mycket detalj)
- **Rätt:** Status "ringa betydelse" för sms om hämtningstid
- **Fel:** Status "allmän handling" för sms om hämtningstid

## Stoppa och eskalera
- AI:n är osäker på klassning (konfians < tröskelvärde)
- Larmkriterier uppfyllda
- Osäkert inkomstdatum
- Många ej-allmänna handlingar ackumuleras

## Lagstöd
- SL 29 kap. 16 a § (rimlig tid)
- OSL 23:1, 23:2, 23:3: Sekretess för förskola, skola, fritidshem
- Design: P1 Intag och ordning
