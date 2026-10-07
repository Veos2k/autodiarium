# Övergång 2029

## Syfte
Från 2029-01-01 gäller fulla regler för oss, eftersom vi inte är mindre huvudman (29 kap. 15 § skollagen). Systemet byter själv läge. Den här sidan förklarar vad som ändras i ditt arbete, så att du gör rätt från första dagen.

## När
- Varje handling eller begäran med datum 2029-01-01 eller senare.
- Från 2028-07-01 visas en banderoll i systemet. Använd sidan då för att förbereda personalen.
- När en fråga gäller en handling från 2027–2028 som hanteras efter årsskiftet.

## Verktyg i ordning
1. Läs resursen `config://lage` och jämför med handlingens datum: före 2029-01-01 gäller lättnadsreglerna, från och med det datumet fullt läge. Anta aldrig läge.
2. `uppdrag_hamta` – hämta det uppdrag som gäller uppgiften (till exempel `begaran_tf` eller `gallring`).
3. `mall_sok` – välj mallar som gäller för läget. Mallar märkta 2027–2028 används inte i fullt läge.

## Regler
- **Registrering:** allmänna handlingar ska registreras när de har kommit in eller upprättats (5 kap. 1 § OSL). Att bara hålla dem ordnade räcker inte längre. Handlingar av ringa betydelse kan vara undantagna [kontrollera].
- **Skyndsamt:** den som begär en handling ska få ta del av den genast eller så snart det är möjligt (2 kap. 15 § TF) [kontrollera]. Skolans tidsmål i arbetsdagar gäller hela tiden och ändras inte av övergången.
- **Sammanställningar:** undantaget i 29 kap. 16 d § skollagen gäller inte längre. En sammanställning som kan tas fram med rutinbetonade åtgärder kan räknas som förvarad hos oss (2 kap. 6 § TF) [kontrollera].
- **Anonymitet och syfte:** skyddet följer av 2 kap. 18 § TF i stället för 29 kap. 16 c § skollagen. I praktiken samma sak.
- **Arkiv:** arkivlagen gäller. Arkivmyndighet är kommunen där verksamheten bedrivs. Har vi enheter i flera kommuner: den kommun där enhetens arkiv bildas.
- **Gallring:** bara med stöd av arkivmyndighetens föreskrifter eller beslut. Systemet stoppar gallring utan `gallringsbeslut_ref`. Sjuårsregeln i 29 kap. 16 f § skollagen gäller inte längre.
- **Beskrivning:** kraven på beskrivning av allmänna handlingar utökas enligt 4 kap. OSL [kontrollera].

## Specialfall
- **Handling från 2027–2028 som begärs ut 2029:** den är allmän och ska prövas på vanligt sätt. Vilka regler om registrering och gallring som gäller för den är oklart [kontrollera med jurist]. Tills vidare: gallra den inte utan beslut från arkivmyndigheten.
- **Begäran som kom in 2028-12-31 och besvaras 2029:** hantera enligt fullt läge. Svara skyndsamt.
- **Handling som inte registrerades 2027–2028:** systemet har redan registrerat allt som kommit in via diariet. Hittar du en handling utanför systemet: registrera den och eskalera.
- **Begäran om sammanställning 2029:** använd inte mallen `svar_sammanstallning_gors_inte`. Eskalera till beslutsfattaren.
- **Gallringsförslag utan gallringsbeslut:** föreslå inte gallring. Skriv till beslutsfattaren att gallringsbeslut från kommunen saknas.

## Mallar
Sök först med `mall_sok`, hämta med `mall_hamta`. Mallar som bara gäller 2027–2028 används inte i fullt läge:
- `svar_sammanstallning_gors_inte` (bara 2027–2028)
- `gallringsforslag`
- `internt_beslut_gallring`

## Taggar
Använd bara godkända taggar och ange slug, till exempel `tagg_satt(handling_id, ["begaran-om-allman-handling"])`.
- `arkiv-och-gallring`
- `offentlighet-och-sekretess`

## Rätt och fel
- **Rätt:** En begäran kommer in 2029-01-08. Tidsmålet sätts efter skolans mål i arbetsdagar, och begäran lämnas till beslutsfattaren direkt.
- **Fel:** Samma begäran får ett eget tidsmål som inte följer skolans mål.
- **Rätt:** Gallringsförslag 2029 innehåller `gallringsbeslut_ref` från kommunens beslut.
- **Fel:** Gallringsförslag 2029 hänvisar bara till sjuårsregeln i skollagen.
- **Rätt:** En begäran 2029 om en lista ur elevregistret skickas till beslutsfattaren för bedömning.
- **Fel:** Samma begäran besvaras med mallen om att sammanställningar inte görs.
- **Rätt:** Läget kontrolleras mot handlingens datum innan det nämns i ett svar.
- **Fel:** Svaret säger "fullt läge" för en handling från 2028 utan kontroll.
- **Rätt:** Frågan om hur en handling från 2027 ska gallras 2030 eskaleras.
- **Fel:** AI-stödet föreslår gallring av handlingen enligt sjuårsregeln.
- **Rätt:** Personal informeras under hösten 2028 om skyndsamhet och registrering.
- **Fel:** Informationen skickas först i januari 2029.

## Stoppa och eskalera
- Du vet inte vilken kommun som är arkivmyndighet för en enhet.
- Gallring eller bevarande av handlingar från 2027–2028.
- Begäran om sammanställning ur ett system.
- `config://lage` visar ett annat läge än du väntade dig utifrån datumet.

## Lagstöd
- 29 kap. 15 § skollagen: mindre huvudman (vi är det inte).
- Övergångsbestämmelser SFS 2026:714 punkt 3 och SFS 2026:716 punkt 3: lättnadsreglerna 2027–2028.
- 5 kap. 1 § och 5 kap. 2 § OSL: registrering.
- 2 kap. 15 § och 2 kap. 18 § TF: skyndsamhet, anonymitet [kontrollera].
- Arkivlagen 2 a § och 8 §: arkiv och arkivmyndighet.
