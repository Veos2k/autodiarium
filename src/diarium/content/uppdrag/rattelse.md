# Rättelse (P5)

## Syfte
Rätta uppgifter i granskade handlingar.

## Trigger
Fel i en granskad handling upptäcks.

## Steg
1. AI eller Admin föreslår rättelse: `rattelse_foresla(handling_id, falt, nytt_varde, orsak)`
2. Admin godkänner med obligatorisk orsak
3. Gammalt värde finns kvar i loggen
4. Filer rättas aldrig – nya filer skapas vid behov

## Regler
- Rättelse kräver granskad handling
- Orsak är obligatorisk
- Bara vissa fält kan rättas: avsandare, mottagare, beskrivning, process_kod, riktning, sekretess_lagrum, sekretess_falt, allman_status
- Allt loggas i audit_logg
