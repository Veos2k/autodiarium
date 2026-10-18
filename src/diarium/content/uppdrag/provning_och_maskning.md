# Prövning och maskning

## Syfte
AI:n föreslår prövning per uppgift (P3) och maskning (P4). Människan prövar, beslutar och signerar.

## När
Vid begäran om allmän handling (P2), för varje träff i sökningen.

## Verktyg i ordning
1. `begaran_foresla` – föreslå prövning per uppgift
2. `maskning_foresla` – föreslå maskning för DELVIS. Ange texten som ska döljas, till exempel `{"text": "Elsa Svensson", "lagrum": "OSL 23:2"}`. Servern hittar rutorna på alla sidor. Ange `sida` (räknas från 0) bara om texten ska döljas på en enda sida.

## Regler
- Om den som begär skriver att hen är vårdnadshavare och begär uppgifter om sitt eget barn: maska inte uppgifterna om barnet, bara om andra personer. Sekretessen för barnet gäller i regel inte mot vårdnadshavaren, om inte barnet kan lida betydande men (12 kap. 3 § OSL) [kontrollera]. Skriv det i motiveringen. Fråga aldrig vem personen är.
- Prövning per uppgift, ej per handling.
- OFFENTLIG: ingen lagrum/motivering krävs.
- DELVIS/SEKRETESS: kräver lagrum + motivering.
- Maskning: varje ruta MÅSTE ha lagrum.
- Maska med exakt text från handlingen, inte med koordinater. Maska bara det som är sekretess, till exempel namnet – inte hela meningen.
- Om servern svarar att texten inte hittades: kontrollera stavningen mot handlingen och försök igen en gång. Annars stoppa och eskalera.
- Originalet rörs aldrig – arbeta på kopia.
- AI:n föreslår, människan beslutar och signerar.

## Specialfall
- STOR före 2029: prövning enligt SL 29:16b
- STOR från 2029: prövning enligt TF 2 kap.
- Personuppgifter: OSL 21:7 (GDPR-stridig behandling)
- Elevhälsa: OSL 23:2 (psykologiska, psykosociala, specialpedagogiska insatser)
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
- **Rätt:** `{"text": "Elsa Svensson", "lagrum": "OSL 23:2"}`
- **Fel:** `{"sida": 0, "x0": 50, "y0": 60, "x1": 400, "y1": 80}` – gissade koordinater missar namnet
- **Rätt:** Maskning med lagrum per ruta
- **Fel:** Maskning utan lagrum

## Stoppa och eskalera
- Sekretessprövning osäker
- Viktig/ny lagstiftning
- Maskning misslyckad

## Lagstöd
- OSL 23:1, 23:2, 23:3 (förskola, skola, fritidshem)
- OSL 25:1 (elevhälsa)
- OSL 21:7 (GDPR)
