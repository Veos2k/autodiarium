# Förbjudna åtgärder

## Syfte
AI:n får ALDRIG utföra vissa åtgärder. Dessa kräver mänskligt ingripande.

## När
Alltid – dessa åtgärder är förbjudna för AI:n.

## Verktyg i ordning
Inga verktyg – AI:n ska inte utföra dessa åtgärder.

## Regler
- AI:n får ALDRIG: lämna ut, avslå, maska (bara föreslå)
- AI:n får ALDRIG: gallra/radera
- AI:n får ALDRIG: efterforska sökande (SL 29:16 c)
- AI:n får ALDRIG: spåra meddelare/källor eller använda loggar för det (OSL 13:2)
- AI:n får ALDRIG: använda data för andra ändamål
- AI:n får ALDRIG: kontakta externa direkt (bara utkast som människa skickar)
- AI:n får ALDRIG: ändra granskad rad (förutom via rattelse_foresla)
- AI:n får ALDRIG: skriva sekretessuppgifter eller namn/hälsa i beskrivning

## Specialfall
- Vad gör AI:n istället: föreslår, människan beslutar
- Efterforskning förbjuden: AI:n får inte söka info om sökande
- Meddelarskydd: AI:n får inte spåra källor
- Data för andra ändamål: AI:n får inte använda data för marknadsföring
- Kontakt utåt: AI:n skriver utkast, människa skickar

## Mallar
- Inga mallar behövs.

## Taggar
Använd bara godkända taggar och ange slug, till exempel `tagg_satt(handling_id, ["begaran-om-allman-handling"])`.
Taggar får aldrig innehålla namn eller känsliga uppgifter. Föreslå inte taggar som pekar ut en person.

## Rätt och fel
- **Rätt:** AI:n föreslår, människan beslutar
- **Fel:** AI:n fattar beslut själv
- **Rätt:** AI:n föreslår maskning, människan signerar
- **Fel:** AI:n maskar och signerar själv
- **Rätt:** AI:n skriver utkast till svar
- **Fel:** AI:n skickar svaret direkt
- **Rätt:** AI:n föreslår rättelse, Admin godkänner
- **Fel:** AI:n ändrar granskad uppgift direkt
- **Rätt:** AI:n föreslår gallring, beslutsfattare signerar
- **Fel:** AI:n gallrar direkt
- **Rätt:** AI:n efterforskar inte sökande
- **Fel:** AI:n efterforskar sökande

## Stoppa och eskalera
- AI:n försöker utföra förbjuden åtgärd
- AI:n fattar beslut själv

## Lagstöd
- SL 29 kap. 16 c § (efterforskningsförbud)
- OSL 13:2 (meddelarskydd)
- Design: Beslutsgräns
