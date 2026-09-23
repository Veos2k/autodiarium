# Beskrivning av huvudman (29 kap. 16 e § SL)

## Syfte
Enligt 29 kap. 16 e § SL ska huvudmannen ha en offentlig beskrivning som publiceras på hemsidan. Beskrivningen ska innehålla:
1. Organisationen (enheter)
2. Kontaktperson/kontaktväg för allmänna handlingar
3. Vanligen tillämpade sekretessregler
4. Regelbundna uppgiftsutbyten

## Trigger
- Årlig uppdatering (varje år).
- Vid organisationsförändring (ny enhet, stängd enhet, etc.).

## Datakällor (via MCP)
- **Enheter:** Från installningar (förskolor, grundskolor, fritidshem, central administration).
- **Sekretesskatalog:** Från katalog.LAGRUM.
- **Uppgiftsutbyten:** Från IHP-processer.

## Steg-för-steg
1. **Samla information om organisationen:**
   ```
   enheter = installningar.hämta()
   ```
   Listar alla enheter: förskolor, grundskolor, fritidshem, central administration.

2. **Identifiera kontaktperson/kontaktväg för allmänna handlingar:**
   - Vem hanterar begäranden om allmänna handlingar?
   - Vilken e-postadress/telefonnummer ska anges?

3. **Sammanställ vanligen tillämpade sekretessregler:**
   ```
   lagrum = katalog.LAGRUM
   ```
   - OSL 23:1 (förskola)
   - OSL 23:2 (skola)
   - OSL 25 (personuppgifter)
   - OSL 39 (kommunuppgifter)

4. **Identifiera regelbundna uppgiftsutbyten:**
   - Med kommunen
   - Med Skolverket
   - Med Försäkringskassan [kontrollera]

5. **Skapa utkast till beskrivningen:**
   ```
   utkast_skapa(
     typ="beskrivning_16e",
     text="..."
   )
   ```

6. **Beslutsfattare granskar och fastställer.**

7. **Publiceras på hemsidan.**

## Mall
- `beskrivning_16e` (med variabler för organisation, kontakt, sekretessregler, uppgiftsutbyten)

## Rätt/Fel-exempel
- **Rätt:** "Sekretess enligt 23 kap. 2 § OSL kan gälla uppgifter om elevers personliga förhållanden i elevhälsan."
- **Fel:** Lista över enskilda fall eller personnamn.

## Stoppa och eskalera när
- Information saknas (t.ex. okänt uppgiftsutbyte).
- Beskrivningen är osäker eller felaktig.

## Edge cases
- STOR huvudman: Från 2029 gäller även registreringsplikt (OSL 5 kap.).
- Vid organisationsförändring: Beskrivningen ska uppdateras omedelbart.

## Vanliga frågor

### Hur ofta ska beskrivningen uppdateras?
Årligen och vid organisationsförändringar.

### Vem fastställer beskrivningen?
Beslutsfattaren fastställer beskrivningen efter granskning.

### Vart publiceras beskrivningen?
Beskrivningen publiceras på huvudmannens hemsida.

## Exempel på beskrivning

### Organisation
Huvudmannen består av följande enheter:
- Förskolor: Förskolan A, Förskolan B
- Grundskolor: Skolan A, Skolan B
- Fritidshem: Fritidshemmet A
- Central administration

### Kontakt för allmänna handlingar
Kontaktperson: [Namn]
E-post: [epost]
Telefon: [telefon]

### Vanligen tillämpade sekretessregler
- OSL 23:1: Sekretess för uppgifter i förskolan.
- OSL 23:2: Sekretess för uppgifter i skolan.
- OSL 25: Sekretess för personuppgifter.
- OSL 39: Sekretess för kommunuppgifter.

### Regelbundna uppgiftsutbyten
- Med kommunen: [beskrivning]
- Med Skolverket: [beskrivning]
- Med Försäkringskassan [kontrollera]: [beskrivning]


## Tips
- Håll beskrivningen aktuell.
- Använd tydlig och enkel språkstil.
- Uppdatera vid varje organisationsförändring.

## Vanliga misstag
- Att glömma uppdatera vid organisationsförändring.
- Att ange felaktig kontaktinformation.
- Att lista enskilda fall eller personnamn.

## Så granskar du beskrivningen
1. Kontrollera att organisationen är korrekt.
2. Kontrollera att kontaktinformation är korrekt.
3. Kontrollera att sekretessregler är uppförda.
4. Kontrollera att uppgiftsutbyten är uppförda.

## Så uppdaterar du beskrivningen
1. Identifiera vad som har ändrats.
2. Uppdatera den relevanta delen.
3. Granska igen.
4. Publicera den uppdaterade versionen.

## Lagrum
- 29 kap. 16 e § SL: Beskrivning av huvudman.
- OSL 23:1: Sekretess för uppgifter i förskolan.
- OSL 23:2: Sekretess för uppgifter i skolan.

## Källor
- Skollagen (SL)
- Offentlighets- och sekretesslagen (OSL)

## Sammanfattning
Beskrivningen enligt 29 kap. 16 e § SL ska vara aktuell och innehålla information om organisation, kontakt, sekretessregler och uppgiftsutbyten. Uppdatera årligen och vid organisationsförändringar.

## Checklista
- [ ] Organisation är korrekt
- [ ] Kontaktinformation är korrekt
- [ ] Sekretessregler är uppförda
- [ ] Uppgiftsutbyten är uppförda

## Avslutande tanke
En aktuell och korrekt beskrivning enligt 29 kap. 16 e § SL är viktig för transparens och för att uppfylla lagkrav.

## Slutsats
Följ dessa steg för att skapa och underhålla beskrivningen.

## Källor (forts.)
- Lagtexter
