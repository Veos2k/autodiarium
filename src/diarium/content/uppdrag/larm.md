# Larm

## Syfte
Känna igen och hantera handlingar som kräver snabb åtgärd.

## Trigger
Handling innehåller hot, våld, kränkning, oro för barn, skyddad identitet,
tillsyn eller delgivning.

## Steg
1. Klassa handlingen som vanligt
2. Sätt larm-tagg
3. `notifiera("BESLUTSFATTARE", handling_id, skal)`
4. Om akut: `notifiera("ADMIN", handling_id, skal)` också

## Larmtyper
- **krankning**: Kränkande behandling (6 kap. 10 § skollagen)
- **hot**: Hot mot personal eller elev
- **vald**: Våld eller misshandel
- **oro**: Oro för barns säkerhet/trivsel
- **skyddad_identitet**: Skyddad identitet nämns
- **tillsyn**: Skolinspektionen eller annan tillsynsmyndighet
- **delgivning**: Domstolsdelgivning

## Viktigt
- Larmet ersätter inte skolans egna rutiner
- Diarien är en logg, inte en ärendehantering
- Om det är akut (hot/våld) ska rektor informeras direkt, inte bara via diariet
