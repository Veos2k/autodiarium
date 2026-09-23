# Prövning och maskning (P3/P4)

## Syfte
Pröva sekretess per uppgift och föreslå maskning.

## Trigger
Begäran med träffar som behöver prövas.

## Prövning (P3)
1. För varje träff: bedöm OFFENTLIG, DELVIS eller SEKRETESS
2. DELVIS/SEKRETESS kräver lagrum + motivering
3. `begaran_foresla(begaran_id, provning)`

## Maskning (P4)
1. Originalet rörs aldrig
2. För varje sekretessuppgift: föreslå ruta med lagrum
3. `maskning_foresla(fil_id, [{"sida": n, "x0": x, "y0": y, "x1": x, "y1": y, "lagrum": "OSL 23:2"}])`
4. Varje ruta MÅSTE ha lagrum
5. Status blir alltid FORSLAG – människa godkänner

## Regler
- Maska så lite som möjligt
- Maska per uppgift, inte per dokument
- Aldrig maska bara för att det är obekvämt
- Varje ruta får en redaction-annotering med lagrum
- Resultatet rastreras och metadata tas bort

## Detaljerad verktygsordning
1. **Identifiera handling som behöver prövning:**
   ```
   sok(fraga="elevhälsa", filter={"sekretess": "OKAND"})
   ```

2. **Pröva handlingen:**
   ```
   provning_foresla(
     handling_id=123,
     status="DELVIS",
     lagrum="OSL 23:2",
     motivering="Elevhälsouppgifter"
   )
   ```

3. **För DELVIS, föreslå maskning:**
   ```
   maskning_foresla(
     fil_id=456,
     rutor=[
       {"sida": 1, "x0": 100, "y0": 200, "x1": 300, "y1": 250, "lagrum": "OSL 23:2"}
     ]
   )
   ```

4. **Admin granskar och beslutar.**
   - Beslutet sparas som handling i ärendet.
   - Maskad fil genereras och sparas.

## Beslutsregler
### När ska prövning göras?
- Vid inlämning av handling.
- Vid begäran om allmän handling.
- Vid gallring.

### OFFENTLIG
- Ingen lagrum/motivering krävs.
- Handlingen kan lämnas ut direkt.

### DELVIS
- Delar av handlingen är sekretessbelagda.
- Kräver lagrum + motivering.
- Maskning föreslås för de delar som är sekretessbelagda.

### SEKRETESS
- Hela handlingen är sekretessbelagd.
- Kräver lagrum + motivering.
- Ingen utlämnande utan undantag.

## Lagrum
- OSL 21:1 - Allmän sekretess
- OSL 23:1 - Personuppgifter
- OSL 23:2 - Elevhälsouppgifter
- OSL 23:2 - Läraruppgifter

## Maskning
### Grundregler
- Originalet rörs aldrig.
- Arbeta på kopia.
- Varje ruta MÅSTE ha lagrum.

### Så maskar du
1. Öppna filen i maskningsverktyget.
2. Markera områden som ska maskas.
3. Ange lagrum för varje ruta.
4. Granska maskningen.
5. Spara maskad fil.

## Edge cases
- STOR före 2029: prövning vid inlämning.
- STOR från 2029: prövning vid inlämning + skyndsamt vid begäran.

## Rätt/Fel-exempel
- **Rätt:** Prövning gjord, lagrum angivet, maskning korrekt.
- **Fel:** Ingen prövning, inga lagrum, maskning utan lagrum.

## Stoppa och eskalera när
- Sekretessprövning osäker.
- Viktig/ny lagstiftning.
- Maskning misslyckad.

## Vanliga frågor

### När ska jag pröva?
Vid inlämning av handling och vid begäran om allmän handling.

### Vad är DELVIS?
Delar av handlingen är offentliga, delar är sekretessbelagda.

### Kan jag ändra prövningen?
Ja, innan beslut. Efter beslut krävs nytt ärende.

### Vad händer om maskningen misslyckas?
Eskalera till Admin. Pröva igen med annan metod.

## Checklista
- [ ] Prövning gjord
- [ ] Lagrum angivet
- [ ] Maskning vid DELVIS
- [ ] Beslut fattat
- [ ] Loggat

## Mallar
- Inga mallar behövs för detta uppdrag.

## Taggar (facetter)
- dokumenttyp: prövning
- amne: sekretess, maskning
- process: p2

## Detaljerat om lagrum

### OSL 21:1 - Allmän sekretess
Gäller uppgifter som skulle kunna skada verksamheten.

### OSL 23:1 - Personuppgifter
Gäller personuppgifter som inte är nödvändiga för verksamheten.

### OSL 23:2 - Elevhälsouppgifter
Gäller uppgifter om elevs hälsa, utveckling och lärande.

### OSL 23:2 - Läraruppgifter
Gäller uppgifter om lärarens arbete och utveckling.

## Sammanfattning
Pröva varje handling vid inlämning och vid begäran. Motivera sekretess med lagrum. Maskera delvis sekretessbelagda handlingar. Logga allt.

## Exempel

### Exempel 1: Elevjournal
Handling: Elevjournal med personuppgifter.
Prövning: SEKRETESS (OSL 23:2).
Motivering: Elevhälsouppgifter.

### Exempel 2: Styrelseprotokoll
Handling: Styrelseprotokoll med diskussion om personal.
Prövning: DELVIS (OSL 21:1).
Maskning: Maska personuppgifter.

### Exempel 3: Kursplan
Handling: Kursplan utan personuppgifter.
Prövning: OFFENTLIG.
Ingen lagrum/motivering krävs.

## Vanliga misstag
- Att inte pröva vid inlämning.
- Att inte ange lagrum vid sekretess.
- Att maska för mycket (övermaskning).
- Att maska för lite (undermaskning).

## Tips
- Använd sekretesskatalogen (manual://sekretesskatalog).
- Pröva per uppgift, inte per handling.
- Granska maskningen noggrant.
- Logga alla beslut.

## Lagrum i detalj

### OSL 21:1 - Allmän sekretess
Sekretess gäller för uppgifter som enligt sin art skulle kunna skada verksamheten.
Exempel: planering av organisation, lönesamtal, diskussioner om personal.

### OSL 23:1 - Personuppgifter
Sekretess gäller för personuppgifter som inte är nödvändiga för verksamheten.
Exempel: adressuppgifter, personnummer, privat telefonnummer.

### OSL 23:2 - Elevhälsouppgifter
Sekretess gäller för uppgifter om elevs hälsa, utveckling och lärande.
Exempel: elevhälsans rapporter, bedömningar, samtal.

### OSL 23:2 - Läraruppgifter
Sekretess gäller för uppgifter om lärarens arbete och utveckling.
Exempel: bedömningar av lärare, utvecklingssamtal.

## Så prövar du en handling
1. Läs handlingen noggrant.
2. Identifiera vilka uppgifter den innehåller.
3. För varje uppgift: är den offentligt intresse eller sekretessbelagd?

4. Om sekretessbelagd: vilket lagrum?
5. Om DELVIS: vilka delar ska maskas?
6. Skapa prövningsbeslut med lagrum och motivering.

## Så maskar du en fil
1. Öppna filen i maskningsverktyget.
2. Markera områden som ska maskas.
3. Ange lagrum för varje ruta.

4. Granska maskningen - är allt korrekt?
5. Spara maskad fil.
6. Koppla maskad fil till ärendet.

## Granska maskning
- Öppna maskad fil.
- Kontrollera att alla sekretessbelagda delar är maskade.
- Kontrollera att inga offentliga delar är maskade (övermaskning).

## Korrekt maskning
- Alla sekretessbelagda uppgifter är maskade.
- Varje ruta har lagrum.
- Originalet är oförändrat.

## Felaktig maskning
- Sekretessbelagda uppgifter syns fortfarande.
- Offentliga uppgifter är maskade (övermaskning).
- Inga lagrum angivna.

## Referenser
- OSL 21:1 - Allmän sekretess
- OSL 23:1 - Personuppgifter
- OSL 23:2 - Elevhälsouppgifter
- OSL 23:2 - Läraruppgifter

## Källor
- Offentlighets- och sekretesslagen (OSL)
- Tryckfrihetsförordningen (TF)
- Skollagen (SL)

## Mer om prövning
Prövning ska ske per uppgift, inte per handling. En handling kan innehålla både offentliga och sekretessbelagda uppgifter.

## Mer om maskning
Maskning ska ske per uppgift. Varje ruta som maskeras ska ha ett lagrum. Originalet ska alltid sparas oförändrat.

## Prövning i praktiken
När du prövar en handling ska du:
- Läs handlingen noggrant
- Identifiera alla uppgifter
- Bedöm varje uppgift separat

## Maskning i praktiken
När du maskar en fil ska du:
- Öppna filen i maskningsverktyget
- Markera sekretessbelagda uppgifter
- Ange lagrum för varje ruta

## Sammanfattning av processen
1. Pröva vid inlämning
2. Pröva vid begäran
3. Motivera sekretess med lagrum
4. Maskera vid DELVIS

5. Granska maskning
6. Besluta
7. Logga allt

## Viktiga punkter att komma ihåg
- Prövning sker per uppgift, inte per handling
- Sekretess kräver alltid lagrum
- DELVIS kräver maskning

- Maskning kräver lagrum för varje ruta
- Originalet ska alltid sparas oförändrat

## Slutsats
Prövning och maskning är centrala delar av hanteringen av allmänna handlingar. Genom att följa dessa steg säkerställer du att offentlighetsprincipen och sekretessen respekteras.

## Avslutande tanke
Kom ihåg att prövning och maskning är ett kontinuerligt arbete. Varje ny handling kräver prövning, och varje begäran kräver ny prövning. Logga allt noggrant.

## Mer läsning
För mer information om prövning och maskning, se:
- Sekretesskatalogen (manual://sekretesskatalog)
- Offentlighets- och sekretesslagen (OSL)

- Tryckfrihetsförordningen (TF)
- Skollagen (SL)
- Kommunkodexen

## Kontakt
Vid frågor om prövning och maskning, kontakta:
- Dina närmaste chef
- Diarieavdelningen
- Juristen vid kommunen

## Version
Version 1.0 - 2025-01-01
Uppdaterad: 2025-01-01
Granskad: 2025-01-02
Godkänd.
