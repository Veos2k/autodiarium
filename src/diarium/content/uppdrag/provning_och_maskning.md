# Prövning och maskning

## Syfte
AI:n föreslår prövning per uppgift (P3) och maskning (P4). Människan prövar, beslutar och signerar.

## När
Vid begäran om allmän handling (P2), för varje träff i sökningen.

## Verktyg i ordning
1. `begaran_foresla` – föreslå prövning per uppgift
2. `maskning_foresla` – föreslå maskning för DELVIS. Ange texten som ska döljas och lagrummet med stycket, till exempel `{"text": "Elsa Svensson", "lagrum": "OSL 23:2 st.2"}` för en annan elevs namn i en utredning om kränkande behandling. Servern hittar rutorna på alla sidor. Ange `sida` (räknas från 0) bara om texten ska döljas på en enda sida.

## Regler
- Om den som begär skriver att hen är vårdnadshavare och begär uppgifter om sitt eget barn: maska inte uppgifterna om barnet, bara om andra personer. Sekretessen för barnet gäller i regel inte mot vårdnadshavaren, om inte barnet kan lida betydande men (12 kap. 3 § OSL). Skriv det i motiveringen. Fråga aldrig vem personen är.
- Om den som begär skriver att hen vill ha uppgifter om sig själv: maska inte personens egna uppgifter, bara om andra. Sekretess till skydd för en person gäller inte mot personen själv (12 kap. 1 § OSL). Skriv det i motiveringen. Uppgifterna lämnas då bara ut mot legitimation (hämtas personligen eller rekommenderat brev), aldrig med e-post eller länk: en e-postadress visar inte vem personen är.
- Uppgifter om elever (23 kap. 2 § OSL) har tre nivåer. Ange alltid stycket: `OSL 23:2` är elevhälsans psykologiska, psykosociala och specialpedagogiska insatser (omvänt skaderekvisit). `OSL 23:2 st.2` är annat särskilt elevstöd, kränkande behandling och disciplinärenden (rakt skaderekvisit). `OSL 23:2 st.3` är allt annat: ett namn i en vanlig handling är offentligt, och maskas bara vid en särskild anledning, till exempel skyddad identitet eller hot.
- Prövning per uppgift, ej per handling.
- OFFENTLIG: ingen lagrum/motivering krävs.
- DELVIS/SEKRETESS: kräver lagrum + motivering.
- Maskning: varje ruta MÅSTE ha lagrum. Om olika uppgifter i samma handling skyddas av olika bestämmelser anges eget lagrum per maskningsruta (beslutsfattaren kan även byta lagrum per ruta i Beslut-vyn).
- Utlämnande med förbehåll (10 kap. 14 § OSL): om risken för men kan undanröjas genom ett villkor till en namngiven mottagare prövas detta av beslutsfattaren med delegation (kräver säker leverans, alltid överklagbart).
- Maska med exakt text från handlingen, inte med koordinater. Maska bara det som är sekretess, till exempel namnet – inte hela meningen.
- Om servern svarar att texten inte hittades: kontrollera stavningen mot handlingen och försök igen en gång. Annars stoppa och eskalera.
- Originalet rörs aldrig – arbeta på kopia.
- AI:n föreslår, människan beslutar och signerar.

## Specialfall
- STOR före 2029: prövning enligt SL 29:16b
- STOR från 2029: prövning enligt TF 2 kap.
- Personuppgifter: OSL 21:7 (GDPR-stridig behandling)
- Elevhälsa: OSL 23:2 (psykologiska, psykosociala, specialpedagogiska insatser)
- Kränkning, disciplin och annat elevstöd: OSL 23:2 st.2. Annat i skolan: OSL 23:2 st.3, bara vid särskild anledning
- Förskola: OSL 23:1 (personliga förhållanden)

## Mallar
Sök först med `mall_sok`, hämta med `mall_hamta`. Skriv ny text bara om ingen mall passar och markera den `ny_text: true`.
- `beslut_delvis_avslag_osl_23_1`
- `beslut_delvis_avslag_osl_23_2`
- `beslut_delvis_avslag_osl_23_3`
- `beslut_delvis_avslag_osl_25_1`
- `beslut_delvis_avslag_osl_21_1`
- `beslut_delvis_avslag_osl_21_3`
- `beslut_delvis_avslag_osl_39`
- `beslut_delvis_avslag_osl_19_1`
- `beslut_avslag_helt`
- `besvarshanvisning`

## Taggar
Använd bara godkända taggar och ange slug, till exempel `tagg_satt(handling_id, ["begaran-om-allman-handling"])`.
Sekretesstaggen visar vilket lagrum som kan vara aktuellt. Den är ett förslag till beslutsfattaren, inte ett beslut.
- `behover-sekretessprovning`
- `sekretess-osl-23-2`
- `sekretess-osl-21-3`
- `skyddad-identitet`

## Rätt och fel
- **Rätt:** Prövning per uppgift, lagrum vid sekretess
- **Fel:** Prövning per handling, inga lagrum
- **Rätt:** DELVIS med maskning och lagrum per ruta
- **Fel:** SEKRETESS för hela handlingen utan prövning
- **Rätt:** Beslut signerat av beslutsfattare
- **Fel:** AI:n fattar beslut själv
- **Rätt:** OFFENTLIG utan lagrum
- **Fel:** OFFENTLIG med lagrum
- **Rätt:** DELVIS med motivering
- **Fel:** DELVIS utan motivering
- **Rätt:** `{"text": "Elsa Svensson", "lagrum": "OSL 23:2 st.2"}` i en utredning om kränkande behandling
- **Fel:** `"lagrum": "OSL 23:2"` för en kränkning (det är elevhälsans stycke), eller ett namn i ett vanligt protokoll som maskas utan särskild anledning
- **Fel:** `{"sida": 0, "x0": 50, "y0": 60, "x1": 400, "y1": 80}` – gissade koordinater missar namnet
- **Rätt:** Maskning med lagrum per ruta
- **Fel:** Maskning utan lagrum

## Stoppa och eskalera
- Sekretessprövning osäker
- Viktig/ny lagstiftning
- Maskning misslyckad

## Lagstöd
- OSL 23:1, 23:2, 23:3 (förskola, skola, fritidshem)
- 12 kap. 1 § och 12 kap. 3 § OSL (den enskilde själv, vårdnadshavaren)
- OSL 25:1 (elevhälsa)
- OSL 21:7 (GDPR)
