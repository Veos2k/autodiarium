# Klassning (P1)

## Syfte
Klassa alla inkommande handlingar korrekt för att hålla diariet ordnat och uppfylla lagkrav. Klassning sker direkt vid intag, inte i efterhand. Korrekt klassning är grunden för all efterföljande hantering: begäran, sekretessprövning, gallring.

## Trigger
Ny handling i inkorgen (process_kod är NULL). Agenten processar inkorgen vid varje körning.

## Steg-för-steg med verktygsanrop

1. **Hämta listan över obearbetade handlingar:**
   ```
   inkorg_lista()
   ```
   Returnerar: lista av objekt med id, inkom_at, beskrivning, avsandare.

2. **För varje handling, hämta detaljer:**
   ```
   handling_hamta(id=123)
   ```
   Returnerar: metadata + filer (med extraherad text).

3. **Sök mallar för beskrivning:**
   ```
   mall_sok(fraga="beskrivning anmalan")
   ```
   Returnerar: lista av mallar som matchar. Om en mall passar, använd den.

4. **Sök prejudikat (tidigare liknande klassningar):**
   ```
   prejudikat_sok(handling_id=123)
   ```
   Returnerar: upp till 5 tidigare granskade handlingar med liknande innehåll.

5. **Kör torkörning av klassningen:**
   ```
   klassa_kontrollera(
     id=123,
     avsikt="inkommen_handling",
     allman_status="ALLMAN",
     process_kod="3.2",
     riktning="INKOMMEN",
     datum="2027-02-15T09:30:00",
     avsandare="Vårdnadshavare",
     mottagare="Rektor",
     beskrivning="Anmälan om kränkande behandling – åk 4",
     sekretess_lagrum=["OSL 23:2"],
     sekretess_falt=["avsandare"],
     motivering="Uppgifter om elevs personliga förhållanden"
   )
   ```
   Returnerar: {"fel": [], "ok": true} eller {"fel": ["..."], "ok": false}.
   Om fel: korrigera och kör igen.

6. **Skriv klassningen:**
   ```
   handling_klassa(
     id=123,
     avsikt="inkommen_handling",
     allman_status="ALLMAN",
     process_kod="3.2",
     riktning="INKOMMEN",
     datum="2027-02-15T09:30:00",
     avsandare="Vårdnadshavare",
     mottagare="Rektor",
     beskrivning="Anmälan om kränkande behandling – åk 4",
     sekretess_lagrum=["OSL 23:2"],
     sekretess_falt=["avsandare"],
     motivering="Uppgifter om elevs personliga förhållanden"
   )
   ```

7. **Sätt taggar:**
   ```
   tagg_satt(handling_id=123, taggar=["anmalan", "krankning", "grunds kola"])
   ```

8. **Om larmkriterier uppfyllda, notifiera:**
   ```
   notifiera(roll="BESLUTSFATTARE", handling_id=123, skal="krankning")
   ```

## Beslutsregler

### 1. Avsikt
Bestäm vad handlingen är:
- **inkommen_handling**: Vanligt brev/mejl från vårdnadshavare, myndighet, leverantör.
- **tf_begaran**: Innehåller begäran om allmän handling. Sökord: "begär ut", "vill ta del av", "allmän handling", "TF".
- **gdpr_begaran**: Innehåller begäran enligt GDPR. Sökord: "registerutdrag", "GDPR", "mina personuppgifter", "rättelse", "radering".
- **ej_allman**: Privat, reklam, skräppost, nyhetsbrev som inte rör verksamheten.

### 2. Allmän status
Bestäm om handlingen är allmän:
- **ALLMAN**: Standard. Allmän handling enligt 2 kap. 3 a § OSL.
- **RINGA_BETYDELSE**: Ringa betydelse. Exempel: SMS om hämtningstid, bokningsmejl för utvecklingssamtal, kvitto på betalning.
- **EJ_ALLMAN**: Privat, reklam, skräppost.
- **FORE_2027**: Kom in före 2027-01-01. Undantas från offentlighetsprincipen.

### 3. Process kod (enligt IHP)
- 3.1 Undervisning
- 3.2 Växande och lärande
- 3.3 Elevhälsa
- 3.4 Personal
- 3.5 Ekonomi
- 9.9 Övrigt

### 4. Riktning
- **INKOMMEN**: Handling som kom in till huvudmannen.
- **UPPRATTAD**: Handling som huvudmannen skapat och skickat ut.

### 5. Datum
- Använd originalets datum.
- Vid vidarebefordran: använd originalets Date, inte vidarebefordringsdatumet.
- För papper: använd datumstämpeln.
- Om datumet är osäkert: sätt datum_osaker flagga och eskalera.

### 6. Avsändare och mottagare
- **Avsändare**: Vem som skickade handlingen. Använd roll, inte namn (t.ex. "Vårdnadshavare", "Rektor", "Leverantör").
- **Mottagare**: Vem handlingen är adresserad till. Använd roll, inte namn.

### 7. Beskrivning
Mönster: `[Typ] – [ämne] – [enhet/årskurs]`
- Högst 80 tecken.
- Aldrig barns namn, hälsa, diagnoser eller händelsedetaljer.
- Aldrig personnummer eller e-postadresser.
- Aldrig sekretessbelagda uppgifter.

**Rätt/Fel-exempel:**

| Rätt | Fel |
|------|-----|
| "Anmälan om kränkande behandling – åk 4" | "Elsa är mobbad av Johan i åk 4" |
| "Klagomål på mat – fritidshem" | "Maten var dålig idag, barnen var missnöjda" |
| "Frånvaro – åk 7" | "Sara var frånvarande på grund av migrän" |
| "Ansökan om skolskjuts" | "Johan behöver skjuts för att han har ADHD" |
| "Tillbud – förskola" | "Ett barn föll ner på leken och skadade sig" |
| "Faktura från Elkem AB" | "Elkem AB fakturerar 15 000 kr för el" |
| "Tillsynsrapport Skolinspektionen" | "Skolinspektionen hittade brister i säkerheten" |
| "Protokoll – styrelsemöte" | "Styrelsen beslöt att anställa ny rektor" |

### 8. Sekretessmarkering
Använd sekretesskatalogen (manual://sekretesskatalog).
- Förskola: nästan allt är sekretess (OSL 23:1).
- Grundskola: namn oftast offentliga, men psykologiska uppgifter sekretess (OSL 23:2).
- Skyddade personuppgifter (adress, hälsa) maskas alltid och larmas.

**Rätt/Fel-exempel för sekretess:**

| Rätt | Fel |
|------|-----|
| OSL 23:2 för elevhälsouppgifter | Ingen markering för elevhälsouppgifter |
| OSL 23:1 för förskolebarns uppgifter | OSL 23:2 för förskolebarns uppgifter |
| OSL 21:1 för adressuppgifter | Ingen markering för adressuppgifter |
| sekretess_falt=["avsandare"] när avsändare är sekretessbelagd | Ingen markering när avsändare är sekretessbelagd |

## Mallar att använda
Sök alltid först: `mall_sok(fraga="beskrivning " + dokumenttyp)`
- Beskrivningsmall per dokumenttyp finns i mallar/
- Beslutsformuleringar: `mall_sok(kategori="beslut")`

## Taggar
Sätt minst en tagg per facett som är relevant:
- **dokumenttyp**: anmalan, klagomal, ansokan, beslut, protokoll, rapport, faktura, avtal, kvittens, svar, fragor, notis, utkast, delgivning, tillsyn, registerutdrag, sammanstallning, beskrivning, gallring
- **amne**: krankning, hot, vald, oro, arbeta, undervisning, prova, mat, transport, fastighet, it, ekonomic, bokforing, budget, bokslut, placering, avstangning, tillbud, arbetsmiljo, sjukdom, semester, utbildning, lon, anstalld, elevhalta, utsedd, forvaltningsbeslut, samhallskontakt, foraldradag, skolskjuts
- **verksamhet**: forstola, fklass, grundskola, fritidshem, ak_1, ak_2, ..., ak_9
- **part**: vardnadshavare, elev, personal, myndighet, leverantor, skolverket, skolinspektionen, kommunen, polisen, domstol, forening, media
- **sekretessindikator**: sekretess, offentlig, delvis_sekretess, osaker, ny_text
- **larm**: larm, larm_krankning, larm_hot, larm_vald, larm_oro, larm_tillsyn, larm_delgivning
- **axtard**: att_granska, granskad, avslutad, oppend, forslag, godkand, avvisad
- **process**: p1_intag, p2_begaran, p3_sekretess, p4_maskning, p5_rattelse, p6_upprattad, p7_gallring, p8_gdpr

## Edge cases

### Vidarebefordrat mejl
- Använd originalets datum, inte vidarebefordringsdatumet.
- Använd originalets avsändare, inte vidarebefordraren.
- Beskriv handlingen utifrån originalet, inte vidarebefordranstexten.

### Flera bilagor
- Varje bilaga blir en egen fil.
- Klassa hela handlingen (mejl + bilagor) tillsammans.
- Om bilagor har olika ämnen: klassa utifrån huvudärendet.

### Papper med osäkert datum
- Sätt datum_osaker flagga.
- Eskalera till ADMIN för bekräftelse.

### Mejl till personlig inkorg
- Om mejlet rör verksamheten: klassa som inkommen handling.
- Om mejlet är privat: klassa som EJ_ALLMAN.

### Förskola vs grundskola
- Förskola: nästan allt sekretess (OSL 23:1).
- Grundskola: namn oftast offentliga (OSL 23:2 undantag).

### Vårdnadshavare om eget barn
- Vårdnadshavare har rätt till uppgifter om sitt eget barn.
- Men uppgifter om ANDRA barn är sekretess.

### Skyddade personuppgifter
- Adress, hälsa, diagnoser: alltid sekretess.
- Markera med rätt lagrum (OSL 21:1, 23:2, 25:1).
- Larma alltid.

### Handling före 2027
- Allman_status = FORE_2027.
- Undantas från offentlighetsprincipen.

### STOR huvudman före/efter 2029
- Före 2029: lättnadsregler (MINDRE-läge).
- Från 2029: FULL-läge (registrering, skyndsamhet, arkivlagen).
- Systemet hanterar detta automatiskt via effektivt_lage().

## Stoppa och eskalera när
- Beskrivningen känns osäker.
- Sekretessmarkering känns osäker.
- Datum är osäkert.
- Handlingen är oklar.
- Begäran verkar komplex.
- Sekretessmarkering krävs men du är osäker på lagrum.
- Handlingen rör flera processer.
- Handlingen är akut (hot/våld).
- Servern returnerar fel.
- Du har kört torkörning och den misslyckades fler än 2 gånger.


## Ytterligare exempel på klassning

### Exempel 1: Anmälan om kränkande behandling
- Avsikt: inkommen_handling
- Allman_status: ALLMAN
- Process_kod: 3.2
- Riktning: INKOMMEN
- Avsandare: Vårdnadshavare
- Mottagare: Rektor
- Beskrivning: "Anmälan om kränkande behandling – åk 4"
- Sekretess_lagrum: ["OSL 23:2"]
- Sekretess_falt: ["avsandare"]
- Taggar: ["anmalan", "krankning", "grunds kola"]
- Larm: ja (krankning)

### Exempel 2: Begäran om allmän handling
- Avsikt: tf_begaran
- Allman_status: ALLMAN
- Process_kod: 9.9
- Riktning: INKOMMEN
- Avsandare: Allmänhet
- Mottagare: Huvudman
- Beskrivning: "Begäran om allmän handling"
- Sekretess_lagrum: []
- Sekretess_falt: []
- Taggar: ["tf_begaran"]
- Larm: nej

### Exempel 3: GDPR-registerutdragsbegäran
- Avsikt: gdpr_begaran
- Allman_status: ALLMAN
- Process_kod: 9.9
- Riktning: INKOMMEN
- Avsandare: Sökande
- Mottagare: Huvudman
- Beskrivning: "GDPR-registerutdragsbegäran"
- Sekretess_lagrum: []
- Sekretess_falt: []
- Taggar: ["gdpr_begaran"]
- Larm: nej

### Exempel 4: Tillsynsrapport
- Avsikt: inkommen_handling
- Allman_status: ALLMAN
- Process_kod: 3.1
- Riktning: INKOMMEN
- Avsandare: Myndighet
- Mottagare: Rektor
- Beskrivning: "Tillsynsrapport Skolinspektionen"
- Sekretess_lagrum: []
- Sekretess_falt: []
- Taggar: ["tillsyn", "myndighet"]
- Larm: ja (tillsyn)

### Exempel 5: Privat mejl
- Avsikt: ej_allman
- Allman_status: EJ_ALLMAN
- Process_kod: null
- Riktning: INKOMMEN
- Avsandare: Allmänhet
- Mottagare: Huvudman
- Beskrivning: "Reklam"
- Sekretess_lagrum: []
- Sekretess_falt: []
- Taggar: []
- Larm: nej

### Exempel 6: Skyddade personuppgifter
- Avsikt: inkommen_handling
- Allman_status: ALLMAN
- Process_kod: 3.3
- Riktning: INKOMMEN
- Avsandare: Vårdnadshavare
- Mottagare: Elevhälsan
- Beskrivning: "Hälsoupplysningar – elev"
- Sekretess_lagrum: ["OSL 25:1"]
- Sekretess_falt: ["avsandare", "beskrivning"]
- Taggar: ["elevhalta", "sekretess"]
- Larm: ja (oro)
