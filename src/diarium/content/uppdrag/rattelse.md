# Rättelse

## Syfte
AI:n föreslår rättelse av granskad uppgift. Människan godkänner med orsak (P5).

## När
När en granskad uppgift behöver rättas (fel beskrivning, fel klassning, etc.).

## Verktyg i ordning
1. `rattelse_foresla` – föreslå rättelse med orsak

## Regler
- AI:n får ALDRIG ändra granskad uppgift direkt.
- AI:n föreslår, människan godkänner.
- Orsak MÅSTE anges.
- Ändring loggas i journalen.

## Specialfall
- Sekretessmarkering: ändra bara via rättelseprocess
- Beskrivning: ändra bara via rättelseprocess
- Klassning: ändra bara via rättelseprocess
- Många rättelser: granska varför
- Rättelse av beslut: eskalera till beslutsfattare
- Rättelse av ärendeavslut: Admin godkänner

## Mallar
Sök först med `mall_sok`, hämta med `mall_hamta`. Skriv ny text bara om ingen mall passar och markera den `ny_text: true`.
- `rattelseorsak`
- `internt_beslut_rattelse`

## Taggar
Använd bara godkända taggar och ange slug, till exempel `tagg_satt(handling_id, ["begaran-om-allman-handling"])`.
Felaktiga taggar rättas som andra fält, med orsak.

## Rätt och fel
- **Rätt:** Rättelse föreslagen med orsak, godkänd av Admin
- **Fel:** AI:n ändrar granskad uppgift direkt
- **Rätt:** Orsak angiven: "Felaktig data"
- **Fel:** Inget orsak angivet
- **Rätt:** Ändring loggad i journalen
- **Fel:** Ändring utan logg
- **Rätt:** Rättelse av beskrivning via rättelseprocess
- **Fel:** Rättelse av beskrivning direkt
- **Rätt:** Rättelse av klassning via rättelseprocess
- **Fel:** Rättelse av klassning direkt
- **Rätt:** Rättelse av sekretessmarkering via rättelseprocess
- **Fel:** Rättelse av sekretessmarkering direkt

## Stoppa och eskalera
- Många rättelser på kort tid
- Rättelse av sekretessmarkering
- Rättelse av beslut

## Lagstöd
- Design: Beslutsgräns (AI:n föreslår, människan godkänner)
