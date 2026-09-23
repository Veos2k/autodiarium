# Klassning (P1)

## Syfte
Klassa alla inkommande handlingar korrekt för att hålla diariet ordnat och
uppfylla lagkrav. Klassning sker direkt vid intag, inte i efterhand.

## Trigger
Ny handling i inkorgen (process_kod är NULL).

## Steg-för-steg

1. Hämta handlingen: `handling_hamta(id)`
2. Läs handlingens text (via filer i svaret)
3. Sök mallar för beskrivning: `mall_sok(fraga="beskrivning " + typ)`
4. Sök prejudikat (tidigare liknande klassningar): `prejudikat_sok(handling_id=id)`
5. Bestäm fälten enligt nedan
6. Kör torkörning: `klassa_kontrollera(...)` – rättar fel innan skrivning
7. Skriv: `handling_klassa(...)`
8. Sätt taggar: `tagg_satt(handling_id, [taggar])`
9. Om larmkriterier uppfyllda: `notifiera(roll, handling_id, skal)`

## Beslutsregler

### Avsikt
- **inkommen_handling**: Vanligt brev/mejl från vårdnadshavare, myndighet, leverantör
- **tf_begaran**: "Jag begär ut ...", "Jag vill ta del av ...", "Allmän handling"
- **gdpr_begaran**: "registerutdrag", "GDPR", "mina personuppgifter", "rättelse", "radering"
- **ej_allman**: Reklam, nyhetsbrev, privat mejl som inte rör verksamheten

### Allmän status
- **ALLMAN**: Standard. Allmän handling enligt 2 kap. 3 a § OSL.
- **RINGA_BETYDELSE**: Ringa betydelse. Exempel: SMS om hämtningstid,
  bokningsmejl för utvecklingssamtal, kvitto på betalning.
- **EJ_ALLMAN**: Privat, reklam, skräppost.
- **FORE_2027**: Kom in före 2027-01-01. Undantas från offentlighetsprincipen.

### Process kod (enligt IHP)
- 3.1 Undervisning
- 3.2 Växande och lärande
- 3.3 Elevhälsa
- 3.4 Personal
- 3.5 Ekonomi
- 9.9 Övrigt

### Sekretessmarkering
Använd sekretesskatalogen. Förskola = nästan allt sekretess (OSL 23:1).
Grundskola = namn oftast offentliga, men psykologiska uppgifter sekretess (OSL 23:2).

### Beskrivning (högst 80 tecken)
Mönster: `[Typ] – [ämne] – [enhet/årskurs]`
- Aldrig barns namn, hälsa, diagnoser eller händelsedetaljer
- Exempel: "Anmälan om kränkande behandling – åk 4"
- Exempel: "Klagomål på mat – fritidshem"
- Exempel: "Frånvaro – åk 7"

## Larmkriterier (notifiera direkt)
- **krankning**: Kränkande behandling (6 kap. 10 § skollagen)
- **hot**: Hot mot personal eller elev
- **vald**: Våld eller misshandel
- **oro**: Oro för ett barns säkerhet eller trivsel
- **skyddad_identitet**: Skyddad identitet nämns

## När ska du stoppa och eskalera?
- Handlingen är oklar – fråga ADMIN via `utkast_skapa`
- Sekretessmarkering känns osäker – markera och eskalera
- Begäran verkar komplex – eskalera till BESLUTSFATTARE

## Mallar att använda
Sök alltid först: `mall_sok(fraga="beskrivning " + dokumenttyp)`
- Beskrivningsmall per dokumenttyp finns i mallar/
- Beslutsformuleringar: `mall_sok(kategori="beslut")`

## Taggar
Sätt minst en tagg per facett som är relevant:
- dokumenttyp (t.ex. "anmalan", "klagomal")
- amne (t.ex. "krankning", "arbeta")
- verksamhet (t.ex. "forstola", "grunds kola")
- part (t.ex. "vardnadshavare", "personal")
- sekretessindikator (t.ex. "sekretess")
- larm (t.ex. "larm")
