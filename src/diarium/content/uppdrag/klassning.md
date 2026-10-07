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
- Fält som ska döljas (`sekretess_falt`): bara `avsandare` och `mottagare`, och så få som möjligt (5 kap. 2 § OSL). Beskrivningen döljs aldrig: du skriver den alltid neutral, utan namn och känsliga uppgifter, så att den kan synas. Går det inte, skriv en mer allmän beskrivning, till exempel "Utredning enligt skollagen – elevärende". Dölj avsändaren om namnet tillsammans med beskrivningen visar något känsligt om en elev eller anställd. Dölj inte fält bara för att filen är sekretessmarkerad.
- Skriv i `motivering` varför du markerar och varför du döljer varje fält. Registratorn ser skälet.
- Sätter du ett larm eller taggen `behover-sekretessprovning`, ange också minst ett lagrum i `sekretess_lagrum`. Markeringen är ingen sekretessprövning. Den visar att handlingen måste prövas om någon begär ut den.
- Välj lagrum efter handboken Sekretessmarkering (tabellen uppgift → lagrum). I korthet:
  - kränkande behandling, elevstöd eller disciplinära åtgärder mot en elev: `OSL 23:2 st.2`
  - hälsa hos en elev eller någon annan när ingen annan rad passar (diagnos, skada, allergi, läkarintyg): `OSL 21:1`
  - elevhälsans psykologiska, psykosociala eller specialpedagogiska insatser: `OSL 23:2`
  - skolsköterska eller skolläkare (medicinsk elevhälsa): `OSL 25:1`
  - förskola: `OSL 23:1`
  - fritidshem: `OSL 23:3`
  - en anställds sjukskrivning, rehabilitering, omplacering eller pensionering: `OSL 39:2`
  - skyddad adress eller hot mot en person: `OSL 21:3`
- Koppla till ärende (befintligt, nytt eller samlingsärende)
- Process: processerna finns i informationshanteringsplanen (`manual://ihp`), med en beskrivning och exempel för varje process.
  - Välj processen efter vad handlingen handlar om, inte efter vem som skickade den eller hur den kom in.
  - Kränkande behandling, trakasserier och oro för en enskild elev hör alltid till 3.3 Elevhälsa, också anmälan, utredning och åtgärder.
  - En begäran om allmän handling hör till 9.9 Övrigt. Den begärda handlingen behåller sin egen process.
  - En myndighet (socialtjänsten, polisen, Försäkringskassan) som begär uppgifter om en enskild elev: 3.3 Elevhälsa.
    Gäller det en anställd: 3.4 Personal.
  - Passar två processer: välj den med längst bevarandetid, eller den som skyddar eleven bäst.
  - Skriv i `motivering` en mening om varför du valde processen.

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
- Dokumenttyp: välj både formen och vad handlingen är. Ett mejl får alltid `e-postmeddelande`, och dessutom till exempel `anmalan`, `faktura` eller `begaran-om-allman-handling`. Ett brev på papper får `brev`. En ifylld blankett får `blankett`.
- Kanal: ett mejl får också `via-e-post`. Kanalen säger hur handlingen kom in, dokumenttypen säger vad den är.
- Larm: sätt en larmtagg bara när larmkriteriet är uppfyllt, till exempel `larm-krankning` när en elev kan ha blivit kränkt.
- facett `dokumenttyp`: hämta med `tagg_lista(facett="dokumenttyp")`
- facett `amne`: hämta med `tagg_lista(facett="amne")`
- facett `verksamhet`: hämta med `tagg_lista(facett="verksamhet")`
- facett `kanal`: hämta med `tagg_lista(facett="kanal")`

## Rätt och fel
- **Rätt:** "Begäran om utlämnande av protokoll 2025"
- **Fel:** "Mejl från Anna om elevens sjukdom" (innehåller namn + hälsa)
- **Rätt:** "Anmälan enligt 6 kap. 10 § skollagen"
- **Fel:** "Anna anmäler att elev X mobbas av elev Y" (detaljer i beskrivning)
- **Rätt:** Anmälan om kränkande behandling av en namngiven elev: larm `krankning` och `sekretess_lagrum: ["OSL 23:2 st.2"]`
- **Fel:** Larm `krankning` och taggen `behover-sekretessprovning`, men `sekretess_lagrum: []`
- **Rätt:** Remiss till skolpsykologen: `sekretess_lagrum: ["OSL 23:2"]`
- **Fel:** Sekretessmarkering utan lagrum
- **Rätt:** Förälder begär utredningen om sitt barn: `sekretess_falt: ["avsandare"]`, beskrivningen "Begäran om allmän handling – utredning kränkande behandling" syns
- **Fel:** Samma begäran med `sekretess_falt: ["avsandare", "beskrivning"]`: beskrivningen kan inte döljas, servern säger nej
- **Rätt:** Mejl med en anmälan om kränkande behandling: process `3.3`, taggar `e-postmeddelande`, `anmalan`, `krankande-behandling`, `larm-krankning`, `vardnadshavare`, `via-e-post`
- **Fel:** Samma mejl med process `3.2` och bara `anmalan` som dokumenttyp
- **Rätt:** Faktura som kom med e-post: process `3.5`, taggar `e-postmeddelande`, `faktura`, `leverantor`, `via-e-post`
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
- OSL 23:1 (förskola), 23:2 (elevhälsa och särskild elevstödjande verksamhet), 23:3 (fritidshem), 25:1 (elevhälsans medicinska insats), 21:3 (skyddade adresser), 39:2 (personalens hälsa, omplacering)
- Förklaring av varje lagrum: lagwikin, till exempel /wiki/osl-23#p2
- Design: P1 Intag och ordning
