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
- Ingen sekretessprövning vid registreringen (steg 1, användarens beslut 2026-10-08): du sätter inget lagrum och döljer inga fält här — steg 2 (`sekretess.md`) föreslår sekretessmarkering separat direkt efter klassningen, och den formella prövningen görs vid en begäran.
- Därför ska beskrivningen alltid kunna synas för vem som helst: neutral, utan namn och känsliga uppgifter (5 kap. 2 § OSL). Går det inte, skriv en mer allmän beskrivning, till exempel "Utredning enligt skollagen – elevärende".
- Ett larm (hot, våld, kränkande behandling, oro för barn, skyddad identitet) sätter du ändå. Larmet är till för att rektor ska agera, inte en sekretessmarkering.
- Koppla till ärende (befintligt, nytt eller samlingsärende)
- Process: processerna finns i informationshanteringsplanen (`manual://ihp`), med en beskrivning och exempel för varje process.
  - Välj processen efter vad handlingen handlar om, inte efter vem som skickade den eller hur den kom in.
  - Styrelse, skolans egna styrdokument, delegation, kvalitetsarbete och tillsyn (Skolinspektionen m.fl.) hör till 1.1 Ledning och styrning.
  - En begäran om allmän handling, ett överklagande och en begäran enligt GDPR hör till 1.2 Offentlighet och dataskydd. Den begärda handlingen behåller sin egen process.
  - Lokaler, fastighet (till exempel skolans parkering), brandskydd (SBA), IT-drift, skolskjuts och skolmåltider hör till
    2.1 Lokaler och service. Ett automatiskt meddelande från skolans IT-plattform om konto, inloggning eller lösenord är
    IT-drift (2.1), också när meddelandet har ringa betydelse.
    Skolskjuts är elevernas dagliga resa till och från skolan. En utflykt, också bussen dit, hör till 3.2.
  - Disciplinära åtgärder och omhändertagande av föremål (5 kap. skollagen), klagomål mot utbildningen (4 kap. 8 §) samt tillbud och olycksfall hör till 3.2 Trygghet och elevmiljö.
  - Kränkande behandling, trakasserier och oro för en enskild elev hör alltid till 3.3 Elevhälsa, också anmälan, utredning och åtgärder.
    Våld och hot mellan elever är kränkande behandling (3.3), inte ett tillbud. Skyddade personuppgifter för en elev: 3.3.
    Nedsättande ord från personal mot elever, till exempel att läraren kallar dem lata, kan vara kränkande behandling
    (6 kap. 3 § skollagen): larm krankning, och personalen ska informera rektorn (6 kap. 10 § skollagen). Det är inte ett tillbud.
  - Elevrådets protokoll är inte ledning och styrning: välj efter vad mötet handlar om.
  - En enkät eller en förfrågan om svar från en myndighet (till exempel Barnombudsmannen), som inte är tillsyn
    (Skolinspektionen m.fl.) och inte gäller en enskild elev, är 9.9 Övrigt (korrespondens av tillfällig betydelse),
    inte 1.1 eller 3.1. Information från en myndighet (till exempel Skolverket om nya kursplaner) klassas efter vad
    informationen handlar om: kursplaner och undervisningsinnehåll är 3.1 Undervisning.
  - En myndighet (socialtjänsten, polisen, Försäkringskassan) som begär uppgifter om en enskild elev: 3.3 Elevhälsa.
    Gäller det en anställd: 3.4 Personal.
  - Passar två processer: välj den med längst bevarandetid, eller den som skyddar eleven bäst.
  - Välj en handlingstyp ur processens lista i IHP:n; för vanliga rutinhandlingar utan specialtyp, välj processens uppsamlingstyp ("Övriga löpande …") så att handlingen inte bevaras för alltid av misstag.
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
Välj minst en tagg för dokumenttyp, ämne och verksamhet. Finns ingen passande tagg: föreslå en med `tagg_foresla` och ange `handling_id`, till exempel `tagg_foresla("Simundervisning", "amne", "Handlingen gäller simskola.", handling_id)`. Handlingen får taggen när registratorn godkänner den.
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
- **Rätt:** Anmälan om kränkande behandling av en namngiven elev: larm `krankning`, beskrivningen "Anmälan – kränkande behandling – åk 4B"
- **Fel:** Samma anmälan med elevens namn i beskrivningen
- **Rätt:** Förälder begär utredningen om sitt barn: beskrivningen "Begäran om allmän handling – utredning kränkande behandling"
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
- 5 kap. 1–2 §§ OSL (registrering och vad diariet visar), förklaring i lagwikin: /wiki/osl-5#p2
- Sekretess prövas vid en begäran, se uppdraget Prövning och maskning
- Design: P1 Intag och ordning
