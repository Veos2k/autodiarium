# Begäran om allmän handling (P2)

## Syfte
Hantera begäran enligt tryckfrihetsförordningen (TF).


### 7. Expediera
- På stället: utan avgift.
- Papper/epost: mot avgift (5 kr/kopia).
- Maskerade
/sekretesshanterad: utan avgift (lämnas som är).\n
### 8. Logga
- Alla steg loggas i ärendet.

## Edge cases

- STOR före 2029: 1 dag (enkel), 5 dagar (omfattande).
- STOR från 2029: skyndsamt (samma dag).
- Anonym sökande: efterforskning förbjuden (16 c § SL).
- Begäran om handling som inte finns: meddela att den saknas.

## Mallar
- begaran_beslut (OFFENTLIG/DELVIS/SEKRETESS)
- begaran_svar_utlanmande
- begaran_svar_avslag

## Taggar (facetter)
- dokumenttyp: begäran
- amne: tf, allmän-handling
- process: p2

## Rätt/Fel-exempel
- **Rätt:** Begäran registrerad, alla system sökt, prövning per uppgift, lagrum vid sekretess.
- **Fel:** Begäran ignorerad, ingen prövning, inga lagrum, maskning utan lagrum.

## Stoppa och eskalera när
- Tidsmålet passerat utan beslut.
- Sekretessprövning osäker (viktig/ny lagstiftning).
- Begäran omverkar vara klandervärd (t.ex. massiv begäran).

## Detaljerade steg

### Identifiera begäran
En begäran om allmän handling kan vara uttryckt på många sätt:
- "Jag vill ta del av..."
- "Begär ut..."
- "Vad kostar det att..."
- "Vilka protokoll finns från..."

### Skapa ärende
1. Skapa begäran med rätt kanal och typ.
2. Systemet sätter tidsmål automatiskt.
3. Systemet skapar ärende om det inte finns ett.

### Sök handlingar
1. Använd `sok` med relevanta sökord.
2. Sök i alla system (lärplattform, journalsystem, ekonomi).
3. Bocka av i checklista att alla system kontrollerats.

### Pröva per uppgift
1. För varje träff: bedöm OFFENTLIG, DELVIS eller SEKRETESS.
2. OFFENTLIG: ingen lagrum/motivering krävs.
3. DELVIS/SEKRETESS: kräver lagrum + motivering.
4. Använd sekretesskatalogen (manual://sekretesskatalog).

### Maskning
1. För DELVIS: föreslå maskning per uppgift.
2. Varje ruta MÅSTE ha lagrum.
3. Originalet rörs aldrig – arbeta på kopia.

### Beslut
1. Om allt offentligt: Admin lämnar ut direkt.
2. Om maskning/avslag: Beslutsfattare signerar.
3. Beslutet sparas som handling i ärendet.
4. Besvärshänvisning: överklaga till kammarrätten inom 3 veckor.
3. Maskerade

## Lagrum

- 2 kap. 8 § TF: Offentlighetsprincipen.
- 2 kap. 10 § TF: Sekretess.
- 2 kap. 11 § TF: Delvis sekretess.

- 2 kap. 13 § TF: Tidsmål.
- 2 kap. 17 § TF: Besvär.

## Checklista

- [ ] Begäran registrerad
- [ ] Tidsmål satt
- [ ] Alla system sökt
- [ ] Prövning per uppgift gjord
- [ ] Lagrum vid sekretess
- [ ] Maskning vid DELVIS
- [ ] Beslut fattat
- [ ] Expedierat
- [ ] Loggat

## Vanliga frågor

### Kan jag neka utlämnande?
Ja, om handlingen är sekretessbelagd (2 kap. 10 § TF). Då ska du motivera med lagrum.

### Kan jag ta ut avgift?
Ja, för papper/epost (5 kr/kopia). På stället är det gratis.

### Vad händer om jag inte hinner?
Systemet larmar vid 50% och 100% av tidsmålet. Eskalera till Admin.

## Exempel

### Exempel 1: Enkel begäran
Citizen: "Jag vill ta del av styrelseprotokollen från 2025."
AI: Skapar begäran, söker protokoll, prövar (alla offentliga), Admin lämnar ut.

## Detaljerad verktygsordning
1. **Kontrollera om begäran redan finns:**
   ```
   sok(fraga="styrelseprotokoll 2025", filter={"typ": "TF"})
   ```
   Om träff: hänvisa till det befintliga ärendet.
   Om ingen träff: skapa nytt ärende.

2. **Skapa begäran:**
   ```
   begaran_skapa(
     kalla_handling_id=123,
     text="Begäran om utlämnande av styrelseprotokoll 2025",
     kanal="MEJL",
     typ="TF"
   )
   ```
3. **Sök relevanta handlingar:**
   ```
   sok(fraga="styrelseprotokoll", filter={"ar": 2025})
   ```
   Sök även i:
   - Lärplattform (t.ex. Skolplattformen)
   - Journalsystem (elevjournal, personaljournal)
   - Ekonomisystem (fakturer, köp)
4. **För varje träff, föreslå prövning:**
   ```
   begaran_foresla(
     begaran_id=456,
     provning=[
       {"handling_id": 1, "status": "OFFENTLIG"},
       {"handling_id": 2, "status": "DELVIS", "lagrum": "OSL 23:2"}
     ]
   )
   ```
5. **För DELVIS/SEKRETESS, föreslå maskning:**
   ```
   maskning_foresla(
     fil_id=789,
     rutor=[
       {"sida": 1, "x0": 100, "y0": 200, "x1": 300, "y1": 250, "lagrum": "OSL 23:2"}
     ]
   )
   ```
6. **Skapa utkast till svar:**
   ```
   utkast_skapa(
     typ="svar",
     arende_id=789,
     text="Vi har mottagit din begäran..."
   )
   ```
7. **Admin granskar och beslutar (via UI).**
   - Beslutet sparas som handling i ärendet.
   - Besvärshänvisning: överklaga till kammarrätten inom 3 veckor.
8. **Expediera:**
   - På stället: gratis.
   - Papper/epost: 5 kr/kopia.
9. **Logga alla steg i ärendet.**
   - Begäran registrerad
   - Sök genomförd
   - Prövning gjord
   - Beslut fattat
   - Expedierat

## Tidsmål i detalj
- **MINDRE (före 2029):**
  - Enkel begäran (färre än 10 handlingar): 1 arbetsdag.
  - Omfattande begäran (fler än 10 handlingar): 5 arbetsdagar.
- **FULL (från 2029):**
  - Skyndsamt (samma arbetsdag).

## Systemlarm
- Vid 50% av tidsmålet: påminnelse till Admin.
- Vid 100% av tidsmålet: larm till Admin och chef.
- Vid 150% av tidsmålet: larm till kommunalråd.

## Beslutsregler i detalj
### Identifiera begäran
- Sökord: "begär ut", "vill ta del av", "allmän handling", "TF".
- Begäran kan vara implicit: "Jag vill se protokollet" = begäran.

### Skapa begäran
- Använd `begaran_skapa` med rätt kanal.
- Kanaler: MEJL, BREV, TELEFON, BESOIK, MEJL.
- Spara kalla_handling_id (den inkommande handlingen).

### Sök handlingar
- Använd `sok` med relevanta sökord.
- Sök även i andra system (lärplattform, journalsystem, ekonomi).
- Checklista: bocka av att alla system kontrollerats.

### Pröva per uppgift
- För varje träff: bedöm OFFENTLIG, DELVIS eller SEKRETESS.
- OFFENTLIG: ingen lagrum/motivering krävs.
- DELVIS/SEKRETESS: kräver lagrum + motivering.
- Använd sekretesskatalogen (manual://sekretesskatalog).

### Maskning
- För DELVIS: föreslå maskning per uppgift.
- Varje ruta MÅSTE ha lagrum.
- Originalet rörs aldrig – arbeta på kopia.

### Beslut
- Om allt offentligt: Admin lämnar ut direkt.
- Om maskning/avslag: Beslutsfattare signerar.
- Beslutet sparas som handling i ärendet.
- Besvärshänvisning: överklaga till kammarrätten inom 3 veckor.

### Expediera
- På stället: utan avgift.
- Papper/epost: mot avgift (5 kr/kopia).

## Edge cases
- STOR före 2029: 1 dag (enkel), 5 dagar (omfattande).
- STOR från 2029: skyndsamt (samma dag).
- Anonym sökande: efterforskning förbjuden (16 c § SL).
- Begäran om handling som inte finns: meddela att den saknas.
- Begäran omverkar vara klandervärd: eskalera till chef.

## Mallar
- begaran_beslut (OFFENTLIG/DELVIS/SEKRETESS)
- begaran_svar_utlanmande
- begaran_svar_avslag

## Taggar (facetter)
- dokumenttyp: begäran
- amne: tf, allmän-handling
- process: p2

## Rätt/Fel-exempel
- **Rätt:** Begäran registrerad, alla system sökt, prövning per uppgift, lagrum vid sekretess.
- **Fel:** Begäran ignorerad, ingen prövning, inga lagrum, maskning utan lagrum.

## Stoppa och eskalera när
- Tidsmålet passerat utan beslut.
- Sekretessprövning osäker (viktig/ny lagstiftning).
- Begäran omverkar vara klandervärd.

## Vanliga frågor

### Kan jag neka utlämnande?
Ja, om handlingen är sekretessbelagd (2 kap. 10 § TF). Då ska du motivera med lagrum.

### Kan jag ta ut avgift?
Ja, för papper/epost (5 kr/kopia). På stället är det gratis.

### Vad händer om jag inte hinner?
Systemet larmar vid 50% och 100% av tidsmålet. Eskalera till Admin.

### Kan sökande vara anonym?
Ja. Efterforskning av sökande är förbjuden (16 c § SL).

## Checklista
- [ ] Begäran registrerad
- [ ] Tidsmål satt
- [ ] Alla system sökt
- [ ] Prövning per uppgift gjord
- [ ] Lagrum vid sekretess
- [ ] Maskning vid DELVIS
- [ ] Beslut fattat
- [ ] Expedierat
- [ ] Loggat

## Sammanfattning
Hantera begäran enligt TF. Sök alla system, pröva per uppgift, motivera sekretess med lagrum. Håll tidsmålet. Logga allt.

## Referenser
- 2 kap. 8 § TF: Offentlighetsprincipen.
- 2 kap. 10 § TF: Sekretess.
- 2 kap. 11 § TF: Delvis sekretess.
- 2 kap. 13 § TF: Tidsmål.
