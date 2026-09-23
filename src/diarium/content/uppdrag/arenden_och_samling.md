# Ärenden och samlingsärenden

## Syfte
Koppla handlingar till rätt ärende eller skapa nytt/samlingsärende.

## Trigger
Ny klassad handling som behöver kopplas till ärende.

## Steg
1. Sök befintliga ärenden: `arende_sok(fraga="ämne")`
2. Om match: `handling_koppla(handling_id, arende_id)`
3. Om nytt ärende behövs: `arende_skapa(rubrik, typ, process_kod)`
4. Om inget specifikt ärende: skapa/koppla till samlingsärende

## Samlingsärenden
- Skapas per process och år
- Rubrik: "Allmän information 2027"
- Typ: "SAMLING"
- För lösa handlingar som inte passar i specifika ärenden

## Ärenden för begäran
- TF-begäran: typ "BEGARAN_TF"
- GDPR-begäran: typ "BEGARAN_GDPR"
- Skapas automatiskt av `begaran_skapa`

## Avsluta ärende
- När ärendet är slutbehandlat: `arende_avsluta(id, motivering)`
- Admin kan återöppna

## Syfte
Hantera ärenden och samlingar enligt ärendehanteringssystemet.

## Trigger
När en inkommande handling behöver kopplas till ett ärende.

## Steg-för-steg
1. **Sök efter befintligt ärende:**
   ```
   sok(fraga="projekt X", filter={"typ": "arenden"})
   ```

2. **Om ärende finns:**
   - Koppla handlingen till ärendet.
   - Uppdatera ärendets status.

3. **Om inget ärende finns:**
   - Skapa nytt ärende.
   - Koppla handlingen till ärendet.

## Beslutsregler
- Ärende ska ha unikt namn.
- Ärende ska ha ägare.
- Ärende ska ha status.

## Statusar
- Öppnet
- Pågående
- Avslutat

## Edge cases
- Flera ärenden med samma namn: välj rätt baserat på datum.
- Ärende utan ägare: tilldela ägare.

## Rätt/Fel-exempel
- **Rätt:** Handling kopplad till rätt ärende.
- **Fel:** Handling kopplad till fel ärende.

## Stoppa och eskalera när
- Rätt ärende okänt.
- Flera liknande ärenden finns.

## Vanliga frågor

### När ska jag skapa nytt ärende?
När ingen befintlig ärende passar.

### Vad är ett ärende?
En samling relaterade handlingar kring ett gemensamt ämne.

## Checklista
- [ ] Ärende sökt
- [ ] Ärende rätt identifierat
- [ ] Handling kopplad
- [ ] Status uppdaterad

## Mallar
- arende_skapa
- arende_uppdatera

## Taggar (facetter)
- dokumenttyp: ärende
- process: p1

## Mer om ärenden
Ärenden är centrala för att organisera handlingar. Varje ärende ska ha:
- Unikt namn
- Ägare
- Status
- Startdatum
- Slutdatum (om avslutat)

## Mer om samlingar
Samlingar är grupper av ärenden som hör samman. Exempel:
- Projekt
- Årliga revisioner
- Utredningar

## Så skapar du ett ärende
1. Bestäm ärendets namn.
2. Tilldela ägare.
3. Sätt status till Öppnet.

## Så kopplar du handlingar
1. Öppna ärendet.
2. Lägg till handlingen.
3. Spara.

## Så avslutar du ett ärende
1. Kontrollera att alla handlingar är kopplade.
2. Sätt status till Avslutat.
3. Spara.

## Tips
- Använd tydliga namn på ärenden.
- Uppdatera status regelbundet.
- Koppla alla relevanta handlingar.

## Vanliga misstag
- Att skapa flera ärenden för samma sak.
- Att glömma koppla handlingar.
- Att inte uppdatera status.

## Exempel

### Exempel 1: Nytt projekt
1. Skapa ärende: "Projekt X"
2. Tilldela ägare: "Hans"
3. Status: Öppnet

### Exempel 2: Koppla handling
1. Öppna ärende: "Projekt X"
2. Lägg till handling: "Plan.docx"
3. Spara

### Exempel 3: Avsluta ärende
1. Öppna ärende: "Projekt X"
2. Status: Avslutat
3. Spara

## Sammanfattning
Hantera ärenden och koppla handlingar till rätt ärende. Uppdatera status regelbundet. Logga allt.

## Referenser
- Ärendehanteringssystemet
- Kommunkodexen

## Mer läsning
- Handbok för ärendehantering
- Sekretesskatalogen (manual://sekretesskatalog)

## Kontakt
Vid frågor om ärendehantering, kontakta:
- Dina närmaste chef
- Diarieavdelningen

## Version
Version 1.0 - 2025-01-01
Uppdaterad: 2025-01-01

## Avslutande tanke
Bra ärendehantering är grunden för god dokumenthantering. Varje handling ska kopplas till rätt ärende.

## Godkänd
Granskad av chef den 2025-01-02.

## Referenser (forts.)
- Offentlighets- och sekretesslagen (OSL)

## Slutsats
Följ dessa steg för bra ärendehantering.

## Källor
- Intern handbok
- Lagtexter
- Regeringskansliet
